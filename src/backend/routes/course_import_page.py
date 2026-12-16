"""Page d'import d'un cours HTML et de ses médias (admin et professeur)."""

import logging
import secrets
from enum import Enum
from http import HTTPStatus

from flask import abort, make_response, render_template, request, session
from werkzeug.exceptions import Forbidden, HTTPException
from werkzeug.wrappers import Response

from backend.course_html import MAX_LESSONS
from backend.messages import (
    COURSE_IMPORT_ALREADY_SUBMITTED_ERROR,
    COURSE_IMPORT_CSRF_ERROR,
    COURSE_IMPORT_REQUEST_TOO_LARGE_ERROR,
    COURSE_IMPORT_STORAGE_ERROR,
)
from backend.security import (
    CSRF_FORM_FIELD,
    get_csrf_token,
    get_current_user,
    is_csrf_token_valid,
)
from backend.services.course_import import (
    MAX_CATEGORY_LENGTH,
    MAX_DESCRIPTION_LENGTH,
    MAX_HTML_BYTES,
    MAX_IMAGE_BYTES,
    MAX_IMPORT_REQUEST_BYTES,
    MAX_MEDIA_FILE_BYTES,
    MAX_MEDIA_FILES,
    MAX_TITLE_LENGTH,
    MAX_VIDEO_BYTES,
    MEGABYTE,
    CourseForm,
    CourseImportForbiddenError,
    CourseImportReport,
    CourseImportStorageError,
    Importer,
    UploadedFile,
    import_course,
    list_importable_groups,
)

logger = logging.getLogger(__name__)

COURSE_IMPORT_TEMPLATE = "admin/import_cours.html"
COURSE_HTML_FIELD = "html_file"
COURSE_MEDIA_FIELD = "media_files"
COURSE_GROUPS_FIELD = "group_ids"
# Jeton d'envoi à usage unique : chaque formulaire affiché en reçoit un,
# gardé en session, que l'envoi consomme. Recharger la page du bilan
# renvoie le même jeton, déjà consommé : aucun second cours n'est créé.
IMPORT_TOKEN_FIELD = "import_token"
SESSION_IMPORT_TOKENS_KEY = "course_import_tokens"
IMPORT_TOKEN_BYTES = 16
# Formulaires ouverts en même temps (onglets) : au-delà, le plus ancien
# jeton est oublié, pour garder un cookie de session petit.
MAX_PENDING_IMPORT_TOKENS = 10
NO_STORE_HEADERS = {"Cache-Control": "no-store", "Pragma": "no-cache"}
# Limites rappelées par la page, en mégaoctets ou en nombre.
COURSE_IMPORT_LIMITS = {
    "html_megabytes": MAX_HTML_BYTES // MEGABYTE,
    "image_megabytes": MAX_IMAGE_BYTES // MEGABYTE,
    "video_megabytes": MAX_VIDEO_BYTES // MEGABYTE,
    "request_megabytes": MAX_IMPORT_REQUEST_BYTES // MEGABYTE,
    "media_files": MAX_MEDIA_FILES,
    "lessons": MAX_LESSONS,
    "title_length": MAX_TITLE_LENGTH,
    "description_length": MAX_DESCRIPTION_LENGTH,
    "category_length": MAX_CATEGORY_LENGTH,
}


class CourseImportSpace(Enum):
    """Espace qui affiche l'import : sa barre latérale et sa route d'envoi."""

    ADMIN = "submit_admin_import_course"
    TEACHER = "submit_teacher_import_course"


def show_course_import_form(space: CourseImportSpace) -> Response:
    """Affiche le formulaire d'import, sans bilan, dans l'espace demandé.

    Le formulaire porte le jeton anti-CSRF de la session et les seuls
    groupes auxquels l'utilisateur peut attribuer le cours.

    Args:
        space: Espace de la page (administrateur ou professeur).

    Returns:
        La page d'import, sans bilan.

    Raises:
        werkzeug.exceptions.HTTPException: Page sans formulaire (200) pour
            un professeur à qui aucun groupe n'est attribué.
        sqlite3.Error: Si les groupes ne peuvent pas être lus.
    """
    logger.info("Course import form displayed in the %s space", space.name)
    return course_import_response(space, None, None, HTTPStatus.OK)


def submit_course_import(space: CourseImportSpace) -> Response:
    """Importe le cours envoyé et affiche le bilan de chaque fichier.

    La taille, le jeton anti-CSRF, l'existence d'au moins un groupe
    autorisé puis le jeton d'envoi à usage unique sont vérifiés avant tout
    traitement des fichiers ; les groupes autorisés sont relus en base par
    le service (tous pour l'administrateur, les siens pour un professeur).

    Args:
        space: Espace de la page (administrateur ou professeur).

    Returns:
        La page avec le bilan : 201 si le cours est créé, 400 s'il est
        refusé.

    Raises:
        werkzeug.exceptions.Forbidden: Si un groupe demandé n'est pas
            autorisé, ou si le professeur n'a aucun groupe (page 403).
        werkzeug.exceptions.HTTPException: Page 400 (jeton CSRF invalide),
            409 (formulaire déjà envoyé), 413 (envoi trop gros) ou 500
            (écriture impossible, rien n'est enregistré).
        sqlite3.Error: Si la page ne peut pas relire les groupes.
    """
    _refuse_oversized_course_import(space)
    _refuse_invalid_csrf_token(space)
    _refuse_importer_without_group()
    _consume_import_token(space)
    report = _run_course_import(space)
    if report.course_id is None:
        status = HTTPStatus.BAD_REQUEST
    else:
        status = HTTPStatus.CREATED
    logger.info("Course import report displayed with status %d", status)
    return course_import_response(space, report, None, status)


def _run_course_import(space: CourseImportSpace) -> CourseImportReport:
    """Lit le formulaire et ses fichiers puis lance l'import du cours.

    Les refus du service deviennent des pages d'erreur : 403 pour un
    groupe interdit, 500 si l'écriture échoue (rien n'est enregistré).

    Args:
        space: Espace de la page (administrateur ou professeur).

    Returns:
        Le bilan de l'import, cours créé ou refusé.

    Raises:
        werkzeug.exceptions.Forbidden: Si un groupe demandé n'est pas
            autorisé, ou si le professeur n'a aucun groupe.
        werkzeug.exceptions.HTTPException: Page 500 si l'écriture échoue.
    """
    html_file, media_files = _read_course_files()
    try:
        report = import_course(
            current_importer(), _read_course_form(), html_file, media_files
        )
    except CourseImportForbiddenError as err:
        logger.warning("Course import forbidden: %s", err)
        raise Forbidden() from err
    except CourseImportStorageError as err:
        logger.error("Course import could not be stored: %s", err)
        raise HTTPException(
            response=course_import_response(
                space,
                None,
                COURSE_IMPORT_STORAGE_ERROR,
                HTTPStatus.INTERNAL_SERVER_ERROR,
            )
        ) from err
    logger.debug("Course import service answered")
    return report


def current_importer() -> Importer:
    """Donne l'utilisateur qui importe, relu en base (jamais la session).

    `role_required` a déjà relu le compte pendant la requête : cette
    lecture vient du cache de `get_current_user`, sans nouvel accès à la
    base.

    Returns:
        Son identifiant et son niveau.
    """
    user = get_current_user()
    logger.debug("Importer read from the database")
    return Importer(user["id"], user["level"])


def course_import_response(
    space: CourseImportSpace,
    report: CourseImportReport | None,
    error: str | None,
    status: int,
) -> Response:
    """Construit la page d'import avec le bilan ou l'erreur.

    La page porte toujours le formulaire, avec le jeton anti-CSRF et les
    groupes autorisés, sauf pour un professeur sans groupe : elle explique
    alors qu'il ne peut rien importer.

    Args:
        space: Espace de la page (administrateur ou professeur).
        report: Bilan de l'import, ou None.
        error: Message d'erreur général, ou None.
        status: Code HTTP de la réponse.

    Returns:
        La réponse HTTP.

    Raises:
        werkzeug.exceptions.HTTPException: Page sans formulaire, avec le
            même code et la même erreur, pour un professeur à qui aucun
            groupe n'est attribué.
        sqlite3.Error: Si les groupes ne peuvent pas être lus.
    """
    try:
        groups = list_importable_groups(current_importer())
    except CourseImportForbiddenError as err:
        logger.info("Course import page without any importable group")
        raise HTTPException(
            response=make_response(
                _render_page(space, None, error, None),
                status,
                NO_STORE_HEADERS,
            )
        ) from err
    page = _render_page(space, report, error, groups)
    logger.debug("Course import page rendered with status %d", status)
    # le bilan ne doit pas être resservi depuis le cache (retour arrière)
    return make_response(page, status, NO_STORE_HEADERS)


def _render_page(
    space: CourseImportSpace,
    report: CourseImportReport | None,
    error: str | None,
    groups: list[dict[str, int | str]] | None,
) -> str:
    """Rend le gabarit d'import, commun aux deux espaces.

    `groups` vaut None quand l'utilisateur ne peut importer pour aucun
    groupe : le gabarit n'affiche alors pas le formulaire, qui ne reçoit
    donc pas de jeton d'envoi.

    Args:
        space: Espace de la page (barre latérale et route d'envoi).
        report: Bilan de l'import, ou None.
        error: Message d'erreur général, ou None.
        groups: Groupes autorisés, ou None si aucun.

    Returns:
        Le HTML de la page.
    """
    import_token = None if groups is None else _new_import_token()
    logger.debug("Course import template rendered")
    return render_template(
        COURSE_IMPORT_TEMPLATE,
        import_token=import_token,
        import_token_field=IMPORT_TOKEN_FIELD,
        report=report,
        error=error,
        groups=groups,
        space=space.name.lower(),
        submit_endpoint=space.value,
        csrf_token=get_csrf_token(),
        csrf_field=CSRF_FORM_FIELD,
        limits=COURSE_IMPORT_LIMITS,
        admin_name=session.get("user_first_name", "Administrateur"),
    )


def _refuse_oversized_course_import(space: CourseImportSpace) -> None:
    """Refuse un envoi trop gros avant de le lire, et borne sa lecture.

    Une taille annoncée trop grande est refusée tout de suite ; pour un
    envoi sans taille annoncée, la limite posée sur la requête arrête la
    lecture au-delà du maximum.

    Args:
        space: Espace de la page (administrateur ou professeur).

    Returns:
        None

    Raises:
        werkzeug.exceptions.HTTPException: Page 413 si la taille annoncée
            dépasse la limite.
    """
    if (request.content_length or 0) > MAX_IMPORT_REQUEST_BYTES:
        logger.warning("Course import refused: request too large")
        abort(
            course_import_response(
                space,
                None,
                COURSE_IMPORT_REQUEST_TOO_LARGE_ERROR.format(
                    max_megabytes=MAX_IMPORT_REQUEST_BYTES // MEGABYTE
                ),
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            )
        )
    else:
        # protège aussi d'un envoi sans taille annoncée
        request.max_content_length = MAX_IMPORT_REQUEST_BYTES


def _refuse_invalid_csrf_token(space: CourseImportSpace) -> None:
    """Refuse l'envoi si le jeton anti-CSRF est absent ou faux.

    Le jeton est celui de la session, placé dans un champ caché du
    formulaire ; il reste en session pour les imports suivants.

    Args:
        space: Espace de la page (administrateur ou professeur).

    Returns:
        None

    Raises:
        werkzeug.exceptions.HTTPException: Page 400 avec le message du
            jeton invalide ; rien n'est lu ni écrit.
    """
    if is_csrf_token_valid(request.form.get(CSRF_FORM_FIELD)):
        logger.debug("Course import CSRF token accepted")
    else:
        logger.warning("Course import refused: invalid CSRF token")
        abort(
            course_import_response(
                space, None, COURSE_IMPORT_CSRF_ERROR, HTTPStatus.BAD_REQUEST
            )
        )


def _refuse_importer_without_group() -> None:
    """Refuse l'envoi d'un professeur à qui aucun groupe n'est attribué.

    Sa page n'a pas de formulaire, donc pas de jeton d'envoi : le refus
    d'autorisation (403) passe avant le contrôle du jeton (409), comme
    avant l'ajout de ce jeton. L'administrateur a toujours le droit.

    Returns:
        None

    Raises:
        werkzeug.exceptions.Forbidden: Si l'utilisateur ne peut importer
            pour aucun groupe ; rien n'est lu ni écrit.
        sqlite3.Error: Si les groupes ne peuvent pas être lus.
    """
    try:
        list_importable_groups(current_importer())
    except CourseImportForbiddenError as err:
        logger.warning("Course import refused: no importable group")
        raise Forbidden() from err
    else:
        logger.debug("Course importer has at least one group")


def _new_import_token() -> str:
    """Crée le jeton d'envoi à usage unique d'un formulaire d'import.

    Le jeton est ajouté aux jetons en attente de la session ; seuls les
    `MAX_PENDING_IMPORT_TOKENS` plus récents sont gardés (un formulaire
    plus ancien devra être rechargé).

    Returns:
        Le jeton, à placer dans le champ caché du formulaire.
    """
    token = secrets.token_urlsafe(IMPORT_TOKEN_BYTES)
    pending = session.get(SESSION_IMPORT_TOKENS_KEY, [])
    session[SESSION_IMPORT_TOKENS_KEY] = [*pending, token][
        -MAX_PENDING_IMPORT_TOKENS:
    ]
    logger.debug("Course import token created")
    return token


def _consume_import_token(space: CourseImportSpace) -> None:
    """Consomme le jeton d'envoi du formulaire, ou refuse l'envoi.

    Un jeton absent, inconnu ou déjà consommé (page du bilan rechargée,
    formulaire renvoyé) refuse l'import avant toute lecture des fichiers :
    aucun second cours n'est créé. Un jeton valide est retiré de la session
    avant l'import, qu'il réussisse ou non.

    Args:
        space: Espace de la page (administrateur ou professeur).

    Returns:
        None

    Raises:
        werkzeug.exceptions.HTTPException: Page 409 avec le message du
            formulaire déjà envoyé ; rien n'est lu ni écrit.
    """
    token = request.form.get(IMPORT_TOKEN_FIELD, "")
    pending = session.get(SESSION_IMPORT_TOKENS_KEY, [])
    if token and token in pending:
        session[SESSION_IMPORT_TOKENS_KEY] = [
            pending_token
            for pending_token in pending
            if pending_token != token
        ]
        logger.debug("Course import token consumed")
    else:
        logger.warning("Course import refused: form already submitted")
        abort(
            course_import_response(
                space,
                None,
                COURSE_IMPORT_ALREADY_SUBMITTED_ERROR,
                HTTPStatus.CONFLICT,
            )
        )


def _read_course_form() -> CourseForm:
    """Lit les champs texte et les groupes cochés du formulaire d'import.

    Les valeurs sont transmises telles quelles : le service les contrôle,
    groupes compris.

    Returns:
        Les champs, tels qu'envoyés.
    """
    logger.debug("Course import form read")
    return CourseForm(
        title=request.form.get("title", ""),
        description=request.form.get("description", ""),
        category=request.form.get("category", ""),
        group_values=tuple(request.form.getlist(COURSE_GROUPS_FIELD)),
    )


def _read_course_files() -> tuple[UploadedFile | None, list[UploadedFile]]:
    """Lit le fichier HTML et les médias, sans dépasser leur taille maximale.

    Un octet de plus que la limite est lu, pour que le service détecte un
    fichier trop gros. Un champ de fichier laissé vide (sans nom) est
    ignoré.

    Returns:
        Le fichier HTML (None s'il manque) et les médias.
    """
    html_upload = request.files.get(COURSE_HTML_FIELD)
    if html_upload is None or not html_upload.filename:
        logger.debug("No HTML file in the course import form")
        html_file = None
    else:
        html_file = UploadedFile(
            html_upload.filename, html_upload.read(MAX_HTML_BYTES + 1)
        )
    media_files = [
        UploadedFile(upload.filename, upload.read(MAX_MEDIA_FILE_BYTES + 1))
        for upload in request.files.getlist(COURSE_MEDIA_FIELD)
        if upload.filename
    ]
    logger.debug("Course files read: %d media", len(media_files))
    return html_file, media_files
