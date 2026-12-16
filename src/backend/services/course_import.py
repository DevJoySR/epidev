"""Import d'un cours : fichier HTML, médias PNG et MP4, groupes, brouillon."""

import hashlib
import logging
import os
import re
import secrets
import shutil
import sqlite3
from collections import Counter
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, field
from enum import IntEnum
from pathlib import Path

from flask import current_app

from backend import messages
from backend.course_html import (
    AUTHORITY_PREFIX,
    IMAGE_KIND,
    MAX_LESSON_TITLE_LENGTH,
    MAX_LESSONS,
    VIDEO_KIND,
    HtmlProblem,
    HtmlStructureProblem,
    MediaReference,
    ParsedCourseHtml,
    ParsedLesson,
    is_media_file_name,
    parse_course_html,
    url_scheme,
)
from common.data_query import load_query
from common.database import get_connection

logger = logging.getLogger(__name__)

MEGABYTE = 1024 * 1024
MAX_HTML_BYTES = 1 * MEGABYTE
MAX_IMAGE_BYTES = 5 * MEGABYTE
MAX_VIDEO_BYTES = 50 * MEGABYTE
MAX_MEDIA_FILES = 20
# Corps maximal d'une requête d'import, enveloppe multipart comprise.
MAX_IMPORT_REQUEST_BYTES = 200 * MEGABYTE
MAX_TITLE_LENGTH = 200
MAX_DESCRIPTION_LENGTH = 2000
MAX_CATEGORY_LENGTH = 100
# Plus long identifiant de groupe lu : au-delà, ce n'est pas un entier SQLite
# (et `int()` refuse plus de 4 300 chiffres).
MAX_GROUP_ID_DIGITS = 18
HTML_EXTENSION = ".html"
HTML_ROLE = "html"
UNKNOWN_ROLE = "unknown"
NORMAL_LESSON_KIND = "normal"
# Dossiers sous UPLOAD_FOLDER : un dossier par cours, et un dossier de
# préparation par import, supprimé à la fin de l'import.
COURSES_DIRECTORY = "courses"
STAGING_DIRECTORY = "staging"
# Nom sur le disque : 32 caractères hexadécimaux aléatoires et l'extension.
STORED_NAME_BYTES = 16
STAGING_NAME_BYTES = 16
BINARY_MARKER = "\x00"
# Octets invalides en UTF-8, tels que les décode `surrogateescape`.
INVALID_UTF8_PATTERN = re.compile("[\udc80-\udcff]")
UTF8_WITH_OPTIONAL_BOM = "utf-8-sig"
# PNG : signature, puis le premier bloc (IHDR) et le dernier (IEND), dont le
# type occupe les octets 12 à 15 et les 8e à 5e octets avant la fin.
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG_FIRST_CHUNK = b"IHDR"
PNG_FIRST_CHUNK_TYPE = slice(12, 16)
PNG_LAST_CHUNK = b"IEND"
PNG_LAST_CHUNK_TYPE = slice(-8, -4)
# Signature (8) + bloc IHDR (25) + bloc IEND (12).
PNG_MIN_BYTES = 45
# MP4 (ISO BMFF) : boîte `ftyp` en tête, taille sur 4 octets, puis marque.
MP4_FILE_TYPE_BOX = b"ftyp"
MP4_BOX_SIZE = slice(0, 4)
MP4_BOX_TYPE = slice(4, 8)
MP4_BRAND = slice(8, 12)
MP4_HEADER_BYTES = 12
# Marques MP4 acceptées : ni QuickTime (`qt  `) ni 3GP.
MP4_BRANDS = frozenset(
    {
        b"isom",
        b"iso2",
        b"iso3",
        b"iso4",
        b"iso5",
        b"iso6",
        b"mp41",
        b"mp42",
        b"avc1",
        b"M4V ",
    }
)
EXPECTED_KIND_MESSAGES = {
    IMAGE_KIND: messages.COURSE_IMPORT_IMAGE_EXPECTED_REASON,
    VIDEO_KIND: messages.COURSE_IMPORT_VIDEO_EXPECTED_REASON,
}
HTML_PROBLEM_MESSAGES = {
    HtmlProblem.EMPTY: messages.COURSE_IMPORT_EMPTY_HTML_REASON,
    HtmlProblem.CONTENT_OUTSIDE_LESSON: (
        messages.COURSE_IMPORT_CONTENT_OUTSIDE_LESSON_REASON
    ),
    HtmlProblem.NESTED_LESSON: messages.COURSE_IMPORT_NESTED_LESSON_REASON,
    HtmlProblem.MISSING_LESSON_TITLE: (
        messages.COURSE_IMPORT_MISSING_LESSON_TITLE_REASON
    ),
    HtmlProblem.LESSON_TITLE_TOO_LONG: (
        messages.COURSE_IMPORT_LESSON_TITLE_TOO_LONG_REASON
    ),
    HtmlProblem.EMPTY_LESSON: messages.COURSE_IMPORT_EMPTY_LESSON_REASON,
    HtmlProblem.TOO_MANY_LESSONS: (
        messages.COURSE_IMPORT_TOO_MANY_LESSONS_REASON
    ),
    HtmlProblem.UNCLOSED_REMOVED_ELEMENT: (
        messages.COURSE_IMPORT_UNCLOSED_REMOVED_ELEMENT_REASON
    ),
    HtmlProblem.INVALID_LESSON_KIND: (
        messages.COURSE_IMPORT_INVALID_LESSON_KIND_REASON
    ),
    HtmlProblem.MISSING_UNLOCK_THRESHOLD: (
        messages.COURSE_IMPORT_MISSING_UNLOCK_THRESHOLD_REASON
    ),
    HtmlProblem.INVALID_UNLOCK_THRESHOLD: (
        messages.COURSE_IMPORT_INVALID_UNLOCK_THRESHOLD_REASON
    ),
    HtmlProblem.UNEXPECTED_UNLOCK_THRESHOLD: (
        messages.COURSE_IMPORT_UNEXPECTED_UNLOCK_THRESHOLD_REASON
    ),
    HtmlProblem.DUPLICATE_SPECIAL_LESSON: (
        messages.COURSE_IMPORT_DUPLICATE_SPECIAL_LESSON_REASON
    ),
    HtmlProblem.NO_NORMAL_LESSON: (
        messages.COURSE_IMPORT_NO_NORMAL_LESSON_REASON
    ),
}


class AccountLevel(IntEnum):
    """Niveaux de la colonne `users.level`, tels que les lisent les services.

    Mêmes valeurs que `security.UserLevel`, que les services ne peuvent pas
    importer (dépendances `routes` → `security` → `services`).
    """

    STUDENT = 0
    TEACHER = 1
    ADMIN = 2


class CourseImportForbiddenError(PermissionError):
    """Import refusé : l'utilisateur n'a pas le droit d'importer ce cours."""


class CourseImportStorageError(RuntimeError):
    """Écriture du cours impossible : rien n'a été enregistré."""


def _is_png(content: bytes) -> bool:
    """Reconnaît une image PNG complète, à ses premiers et derniers octets.

    Le fichier doit commencer par la signature PNG et le bloc IHDR, et se
    terminer par le bloc IEND. Une image tronquée ou un autre format
    renommé en `.png` est refusé.

    Args:
        content: Contenu brut du fichier.

    Returns:
        True si le fichier est une image PNG.
    """
    is_png = (
        len(content) >= PNG_MIN_BYTES
        and content.startswith(PNG_SIGNATURE)
        and content[PNG_FIRST_CHUNK_TYPE] == PNG_FIRST_CHUNK
        and content[PNG_LAST_CHUNK_TYPE] == PNG_LAST_CHUNK
    )
    logger.debug("PNG signature found: %s", is_png)
    return is_png


def _is_mp4(content: bytes) -> bool:
    """Reconnaît une vidéo MP4 à sa boîte `ftyp` de tête.

    La boîte doit avoir une taille cohérente avec le fichier et une marque
    MP4 connue. Une vidéo QuickTime ou 3GP renommée en `.mp4` est refusée.

    Args:
        content: Contenu brut du fichier.

    Returns:
        True si le fichier commence comme une vidéo MP4.
    """
    box_size = int.from_bytes(content[MP4_BOX_SIZE], "big")
    is_mp4 = (
        len(content) >= MP4_HEADER_BYTES
        and content[MP4_BOX_TYPE] == MP4_FILE_TYPE_BOX
        and MP4_HEADER_BYTES <= box_size <= len(content)
        and content[MP4_BRAND] in MP4_BRANDS
    )
    logger.debug("MP4 header found: %s", is_mp4)
    return is_mp4


@dataclass(frozen=True)
class MediaFormat:
    """Format de média accepté : type, type MIME, taille et contrôle réel."""

    kind: str
    mime_type: str
    max_bytes: int
    # Vérifie, sur les octets du fichier, qu'il est bien de ce format.
    matches_content: Callable[[bytes], bool]


MEDIA_FORMATS = {
    ".png": MediaFormat(IMAGE_KIND, "image/png", MAX_IMAGE_BYTES, _is_png),
    ".mp4": MediaFormat(VIDEO_KIND, "video/mp4", MAX_VIDEO_BYTES, _is_mp4),
}
# Taille lue au plus pour un média, quel que soit son format.
MAX_MEDIA_FILE_BYTES = max(
    media_format.max_bytes for media_format in MEDIA_FORMATS.values()
)


@dataclass(frozen=True)
class Importer:
    """Utilisateur qui importe, relu en base par la route."""

    user_id: int
    level: int


@dataclass(frozen=True)
class CourseForm:
    """Champs du formulaire d'import, tels qu'envoyés."""

    title: str
    description: str
    category: str
    group_values: tuple[str, ...]


@dataclass(frozen=True)
class UploadedFile:
    """Fichier envoyé : nom donné par le navigateur et contenu."""

    name: str
    content: bytes


@dataclass(frozen=True)
class FileVerdict:
    """Bilan d'un fichier envoyé : accepté si aucun motif de refus."""

    role: str
    name: str
    size_bytes: int
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class CourseImportReport:
    """Bilan d'un import ; `course_id` vaut None si rien n'a été créé."""

    course_id: int | None
    title: str
    form_errors: tuple[str, ...]
    files: tuple[FileVerdict, ...]
    lesson_titles: tuple[str, ...]
    group_names: tuple[str, ...]
    removed_items: tuple[tuple[str, int], ...]


@dataclass
class _MediaCandidate:
    """Média en cours de contrôle (motifs ajoutés au fil des contrôles)."""

    upload: UploadedFile
    media_format: MediaFormat | None
    reasons: list[str] = field(default_factory=list)
    stored_name: str = ""


@dataclass(frozen=True)
class _ValidatedCourse:
    """Cours entièrement contrôlé, prêt à être enregistré."""

    form: CourseForm
    group_ids: tuple[int, ...]
    lessons: tuple[ParsedLesson, ...]
    media: tuple[_MediaCandidate, ...]


# Bilan de chaque fichier, HTML analysé (ou None) et médias contrôlés.
_CheckedFiles = tuple[
    tuple[FileVerdict, ...],
    ParsedCourseHtml | None,
    tuple[_MediaCandidate, ...],
]


@dataclass
class _MovedMedia:
    """Médias mis dans le dossier du cours, à effacer si l'import échoue."""

    files: list[Path] = field(default_factory=list)
    created_directory: Path | None = None


def import_course(
    importer: Importer,
    form: CourseForm,
    html_file: UploadedFile | None,
    media_files: list[UploadedFile],
) -> CourseImportReport:
    """Contrôle puis enregistre un cours importé, en brouillon.

    Les droits sur les groupes, le formulaire, le HTML, les médias et leur
    correspondance sont tous vérifiés avant la moindre écriture, et au
    moindre refus rien n'est créé. Le cours enregistré reste en brouillon,
    sans aucune notification.

    Args:
        importer: Utilisateur connecté, relu en base.
        form: Champs du formulaire.
        html_file: Fichier HTML du cours, ou None s'il manque.
        media_files: Médias envoyés à part.

    Returns:
        Le bilan, avec l'identifiant du cours s'il a été créé.

    Raises:
        CourseImportForbiddenError: Si l'utilisateur ne peut pas importer,
            ou pas pour l'un des groupes demandés.
        CourseImportStorageError: Si la base ou le disque refuse la lecture
            des groupes ou l'écriture (rien n'est alors enregistré).
        ValueError: Si le niveau de l'utilisateur est inconnu.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        allowed_groups = _read_authorized_groups(connection, importer)
        group_ids, form_errors = _check_form(form, importer, allowed_groups)
        verdicts, parsed_html, candidates = _check_files(
            form.title, html_file, media_files, form_errors
        )
        if form_errors or any(verdict.reasons for verdict in verdicts):
            course_id = None
            logger.info("Course import refused, nothing created")
        else:
            course_id = _store_course(
                connection,
                _ValidatedCourse(
                    form, group_ids, parsed_html.lessons, candidates
                ),
            )
    return _build_report(
        course_id,
        form,
        form_errors,
        verdicts,
        parsed_html,
        tuple(allowed_groups[group_id] for group_id in group_ids),
    )


def list_importable_groups(importer: Importer) -> list[dict[str, int | str]]:
    """Liste les groupes pour lesquels l'utilisateur peut importer un cours.

    Ce sont les cases à cocher du formulaire. La même règle est appliquée de
    nouveau à l'envoi : la liste affichée ne protège de rien.

    Args:
        importer: Utilisateur connecté, relu en base.

    Returns:
        Les groupes (`id`, `name`), par nom.

    Raises:
        CourseImportForbiddenError: Si l'utilisateur ne peut pas importer.
        ValueError: Si le niveau de l'utilisateur est inconnu.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        allowed_groups = _authorized_groups(connection, importer)
    logger.debug("Importable groups listed: %d", len(allowed_groups))
    return [
        {"id": group_id, "name": name}
        for group_id, name in allowed_groups.items()
    ]


def course_directory(upload_folder: str | Path, course_id: int) -> Path:
    """Donne le dossier des médias d'un cours.

    Le chemin ne dépend que du dossier configuré et de l'identifiant entier
    du cours, jamais d'un nom envoyé par l'utilisateur.

    Args:
        upload_folder: Dossier racine des médias (`UPLOAD_FOLDER`).
        course_id: Identifiant du cours.

    Returns:
        Le chemin `<UPLOAD_FOLDER>/courses/<course_id>`.
    """
    logger.debug("Course directory computed for course %d", course_id)
    return Path(upload_folder) / COURSES_DIRECTORY / str(int(course_id))


def _read_authorized_groups(
    connection: sqlite3.Connection, importer: Importer
) -> dict[int, str]:
    """Lit les groupes autorisés, en traduisant une erreur de la base.

    Une base illisible devient une `CourseImportStorageError`, que la route
    affiche comme une erreur d'enregistrement. Un refus de droit est
    propagé tel quel.

    Args:
        connection: Connexion ouverte sur la base.
        importer: Utilisateur connecté.

    Returns:
        Le nom de chaque groupe autorisé, par identifiant.

    Raises:
        CourseImportForbiddenError: Si l'utilisateur ne peut pas importer.
        CourseImportStorageError: Si la base ne peut pas être lue.
        ValueError: Si le niveau de l'utilisateur est inconnu.
    """
    try:
        allowed_groups = _authorized_groups(connection, importer)
    except sqlite3.Error as err:
        logger.error("Course import: groups could not be read: %s", err)
        raise CourseImportStorageError(str(err)) from err
    logger.debug("Authorized groups read: %d", len(allowed_groups))
    return allowed_groups


def _authorized_groups(
    connection: sqlite3.Connection, importer: Importer
) -> dict[int, str]:
    """Donne les groupes pour lesquels l'utilisateur peut importer.

    L'administrateur peut importer pour tous les groupes, un professeur
    seulement pour ceux que l'administrateur lui a attribués. Un élève ne
    peut jamais importer.

    Args:
        connection: Connexion ouverte sur la base.
        importer: Utilisateur connecté.

    Returns:
        Le nom de chaque groupe autorisé, par identifiant.

    Raises:
        CourseImportForbiddenError: Si l'utilisateur ne peut pas importer.
        ValueError: Si le niveau de l'utilisateur est inconnu.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    match importer.level:
        case AccountLevel.ADMIN:
            rows = connection.execute(
                load_query("groups/list_groups")
            ).fetchall()
        case AccountLevel.TEACHER:
            rows = _teacher_groups(connection, importer.user_id)
        case AccountLevel.STUDENT:
            logger.warning("Course import refused: student account")
            raise CourseImportForbiddenError("student account")
        case _:
            logger.error(
                "Unknown user level for course import: %r", importer.level
            )
            raise ValueError(
                f"Niveau d'utilisateur inconnu : {importer.level!r}"
            )
    logger.debug("Groups allowed for level %d read", importer.level)
    return {row["id"]: row["name"] for row in rows}


def _teacher_groups(
    connection: sqlite3.Connection, user_id: int
) -> list[sqlite3.Row]:
    """Lit les groupes attribués à un professeur, au moins un.

    Les groupes viennent de `teacher_groups`, relus en base à chaque import.
    Un professeur sans groupe n'a le droit d'importer aucun cours.

    Args:
        connection: Connexion ouverte sur la base.
        user_id: Identifiant du professeur (session).

    Returns:
        Les groupes du professeur (`id`, `name`).

    Raises:
        CourseImportForbiddenError: Si le professeur n'a aucun groupe.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    rows = connection.execute(
        load_query("groups/list_groups_by_teacher"), {"user_id": user_id}
    ).fetchall()
    if rows:
        logger.debug("Teacher has %d groups", len(rows))
    else:
        logger.warning("Course import refused: teacher without group")
        raise CourseImportForbiddenError("teacher without group")
    return rows


def _check_form(
    form: CourseForm, importer: Importer, allowed_groups: dict[int, str]
) -> tuple[tuple[int, ...], list[str]]:
    """Contrôle le titre, la description, la catégorie et les groupes.

    Les identifiants de groupe du formulaire ne sont jamais crus : chacun
    doit être un groupe autorisé, relu en base. Un professeur qui demande
    un autre groupe que les siens est refusé, comme une requête fabriquée.

    Args:
        form: Champs du formulaire.
        importer: Utilisateur connecté.
        allowed_groups: Groupes autorisés, par identifiant.

    Returns:
        Les groupes demandés et autorisés (sans doublon), et les erreurs du
        formulaire.

    Raises:
        CourseImportForbiddenError: Si un professeur demande un groupe qui
            n'est pas le sien.
    """
    errors = _text_field_errors(form)
    group_ids, has_invalid_value = _requested_group_ids(form.group_values)
    is_outside_allowed = has_invalid_value or any(
        group_id not in allowed_groups for group_id in group_ids
    )
    is_teacher = importer.level == AccountLevel.TEACHER
    if is_outside_allowed and is_teacher:
        logger.warning("Course import refused: group not assigned")
        raise CourseImportForbiddenError("group not assigned to the teacher")
    elif is_outside_allowed:
        errors.append(messages.COURSE_IMPORT_UNKNOWN_GROUP_ERROR)
    elif not group_ids and is_teacher:
        errors.append(messages.COURSE_IMPORT_MISSING_GROUP_ERROR)
    else:
        logger.debug("Requested groups accepted: %d", len(group_ids))
    allowed_ids = tuple(
        group_id for group_id in group_ids if group_id in allowed_groups
    )
    return allowed_ids, errors


def _requested_group_ids(
    group_values: tuple[str, ...],
) -> tuple[list[int], bool]:
    """Lit les identifiants de groupe cochés, sans doublon.

    Seuls des chiffres ASCII sont acceptés, 18 au plus : une autre valeur
    vient d'une requête fabriquée et est signalée, jamais convertie.

    Args:
        group_values: Valeurs des cases cochées, telles qu'envoyées.

    Returns:
        Les identifiants lus, dans l'ordre et sans doublon, et True si une
        valeur n'était pas un identifiant.
    """
    group_ids: list[int] = []
    has_invalid_value = False
    for value in group_values:
        digits = value.strip()
        if (
            digits.isascii()
            and digits.isdecimal()
            and len(digits) <= MAX_GROUP_ID_DIGITS
        ):
            group_ids.append(int(digits))
        else:
            has_invalid_value = True
    logger.debug("Group values read, invalid: %s", has_invalid_value)
    return list(dict.fromkeys(group_ids)), has_invalid_value


def _text_field_errors(form: CourseForm) -> list[str]:
    """Contrôle les champs texte du formulaire.

    Le titre est obligatoire ; le titre, la description et la catégorie ont
    chacun une longueur maximale, comptée sans les espaces autour.

    Args:
        form: Champs du formulaire.

    Returns:
        Les erreurs, dans l'ordre des champs (liste vide si tout est bon).
    """
    errors = []
    if form.title.strip():
        logger.debug("Course title present")
    else:
        errors.append(messages.COURSE_IMPORT_MISSING_TITLE_ERROR)
    for value, max_length, message in (
        (
            form.title,
            MAX_TITLE_LENGTH,
            messages.COURSE_IMPORT_TITLE_TOO_LONG_ERROR,
        ),
        (
            form.description,
            MAX_DESCRIPTION_LENGTH,
            messages.COURSE_IMPORT_DESCRIPTION_TOO_LONG_ERROR,
        ),
        (
            form.category,
            MAX_CATEGORY_LENGTH,
            messages.COURSE_IMPORT_CATEGORY_TOO_LONG_ERROR,
        ),
    ):
        if len(value.strip()) > max_length:
            errors.append(message.format(max_length=max_length))
        else:
            logger.debug("Text field within its limit")
    return errors


def _check_files(
    course_title: str,
    html_file: UploadedFile | None,
    media_files: list[UploadedFile],
    form_errors: list[str],
) -> _CheckedFiles:
    """Contrôle le fichier HTML, les médias et leur correspondance.

    Chaque fichier reçoit son bilan, même quand un autre est déjà refusé :
    l'administrateur voit tout ce qu'il doit corriger en une fois. Un trop
    grand nombre de médias est une erreur du formulaire.

    Args:
        course_title: Titre du cours saisi.
        html_file: Fichier HTML envoyé, ou None.
        media_files: Médias envoyés.
        form_errors: Erreurs du formulaire, complétées si les médias sont
            trop nombreux.

    Returns:
        Le bilan de chaque fichier (HTML d'abord), le HTML analysé (None
        s'il est refusé avant l'analyse) et les médias contrôlés.
    """
    html_verdict, parsed_html = _check_html(course_title, html_file)
    candidates = _check_media_files(media_files)
    if len(media_files) > MAX_MEDIA_FILES:
        form_errors.append(
            messages.COURSE_IMPORT_TOO_MANY_MEDIA_ERROR.format(
                max_media=MAX_MEDIA_FILES
            )
        )
    else:
        logger.debug("Media count within the limit")
    if parsed_html is None:
        logger.debug("No parsed HTML, references not matched")
    else:
        html_verdict = _match_references(
            html_verdict, parsed_html.references, candidates
        )
    verdicts = (html_verdict, *map(_freeze, candidates))
    return verdicts, parsed_html, candidates


def _check_html(
    course_title: str, html_file: UploadedFile | None
) -> tuple[FileVerdict, ParsedCourseHtml | None]:
    """Contrôle le fichier HTML, puis l'assainit et le découpe en leçons.

    Un fichier absent ou illisible n'est pas analysé. Un défaut de
    structure (leçon vide, contenu hors des leçons…) devient un motif de
    refus du fichier.

    Args:
        course_title: Titre du cours (titre de la leçon unique d'un fichier
            sans section `data-lesson`).
        html_file: Fichier HTML envoyé, ou None.

    Returns:
        Le bilan du fichier et son contenu analysé (None s'il est refusé
        avant l'analyse).
    """
    if html_file is None:
        logger.info("Course import without HTML file")
        reasons = [messages.COURSE_IMPORT_MISSING_HTML_REASON]
        name, size_bytes, parsed_html = "", 0, None
    else:
        reasons = _html_file_reasons(html_file)
        name, size_bytes = html_file.name, len(html_file.content)
        parsed_html = None if reasons else _parse_html(course_title, html_file)
    if parsed_html is None or parsed_html.structure_problem is None:
        logger.debug("No HTML structure problem to report")
    else:
        reasons.append(_html_problem_message(parsed_html.structure_problem))
    return (
        FileVerdict(HTML_ROLE, name, size_bytes, tuple(reasons)),
        parsed_html,
    )


def _parse_html(
    course_title: str, html_file: UploadedFile
) -> ParsedCourseHtml:
    """Décode le fichier HTML déjà contrôlé, puis l'assainit.

    Le fichier est en UTF-8, avec ou sans BOM : son encodage a été vérifié
    par `_html_file_reasons`. Le titre du cours sert de titre à la leçon
    unique d'un fichier sans section `data-lesson`.

    Args:
        course_title: Titre du cours saisi.
        html_file: Fichier HTML accepté par `_html_file_reasons`.

    Returns:
        Le HTML analysé, avec son éventuel défaut de structure.
    """
    text = html_file.content.decode(UTF8_WITH_OPTIONAL_BOM)
    logger.debug("HTML file decoded: %d characters", len(text))
    return parse_course_html(text, course_title.strip())


def _html_file_reasons(html_file: UploadedFile) -> list[str]:
    """Contrôle le nom, la taille et l'encodage du fichier HTML.

    Le nom doit être simple et finir par `.html` ; le contenu ne doit être
    ni vide, ni trop gros, ni binaire, et doit être en UTF-8.

    Args:
        html_file: Fichier HTML envoyé.

    Returns:
        Les motifs de refus (liste vide si le fichier peut être analysé).
    """
    reasons = []
    if not is_media_file_name(html_file.name):
        reasons.append(messages.COURSE_IMPORT_UNSAFE_NAME_REASON)
    elif not html_file.name.lower().endswith(HTML_EXTENSION):
        reasons.append(messages.COURSE_IMPORT_NOT_HTML_REASON)
    else:
        logger.debug("HTML file name accepted")
    if not html_file.content:
        reasons.append(messages.COURSE_IMPORT_EMPTY_FILE_REASON)
    elif len(html_file.content) > MAX_HTML_BYTES:
        reasons.append(
            messages.COURSE_IMPORT_FILE_TOO_LARGE_REASON.format(
                max_megabytes=MAX_HTML_BYTES // MEGABYTE
            )
        )
    else:
        reasons.extend(_html_encoding_reasons(html_file.content))
    return reasons


def _html_encoding_reasons(content: bytes) -> list[str]:
    """Vérifie que le contenu est du texte UTF-8, pas un fichier binaire.

    Les octets invalides sont décodés en « surrogates » (`surrogateescape`)
    au lieu de lever une erreur : leur présence suffit à refuser le fichier.

    Args:
        content: Contenu brut du fichier HTML.

    Returns:
        Le motif de refus, ou une liste vide.
    """
    text = content.decode(UTF8_WITH_OPTIONAL_BOM, errors="surrogateescape")
    if INVALID_UTF8_PATTERN.search(text):
        logger.info("HTML file is not UTF-8")
        reasons = [messages.COURSE_IMPORT_NOT_UTF8_REASON]
    elif BINARY_MARKER in text:
        logger.info("HTML file contains binary data")
        reasons = [messages.COURSE_IMPORT_BINARY_HTML_REASON]
    else:
        logger.debug("HTML file is UTF-8 text")
        reasons = []
    return reasons


def _html_problem_message(structure_problem: HtmlStructureProblem) -> str:
    """Traduit un défaut de structure du HTML en message affiché.

    Le message cite le détail du défaut (titre de leçon, balise, nombre) et
    les limites en vigueur.

    Args:
        structure_problem: Défaut relevé par `parse_course_html`.

    Returns:
        Le message en français.
    """
    logger.debug("HTML problem message built: %s", structure_problem.problem)
    return HTML_PROBLEM_MESSAGES[structure_problem.problem].format(
        detail=structure_problem.detail,
        max_length=MAX_LESSON_TITLE_LENGTH,
        max_lessons=MAX_LESSONS,
    )


def _check_media_files(
    media_files: list[UploadedFile],
) -> tuple[_MediaCandidate, ...]:
    """Contrôle chaque média, puis les doublons de nom et de contenu.

    Deux noms identiques sans tenir compte de la casse font refuser les
    deux fichiers ; deux contenus identiques font refuser le second.

    Args:
        media_files: Médias envoyés.

    Returns:
        Un candidat par média, avec ses motifs de refus.
    """
    candidates = tuple(map(_check_media_file, media_files))
    name_counts = Counter(
        candidate.upload.name.casefold() for candidate in candidates
    )
    first_name_by_digest: dict[str, str] = {}
    for candidate in candidates:
        if name_counts[candidate.upload.name.casefold()] > 1:
            candidate.reasons.append(
                messages.COURSE_IMPORT_DUPLICATE_NAME_REASON
            )
        else:
            logger.debug("Media name is unique")
        digest = hashlib.sha256(candidate.upload.content).hexdigest()
        if digest in first_name_by_digest and candidate.upload.content:
            candidate.reasons.append(
                messages.COURSE_IMPORT_DUPLICATE_CONTENT_REASON.format(
                    other_name=first_name_by_digest[digest]
                )
            )
        else:
            first_name_by_digest.setdefault(digest, candidate.upload.name)
    logger.debug("Media files checked: %d", len(candidates))
    return candidates


def _check_media_file(upload: UploadedFile) -> _MediaCandidate:
    """Contrôle le nom, le format, la taille et le type réel d'un média.

    Le format vient de l'extension, puis les octets du fichier doivent
    correspondre à ce format. Les doublons sont contrôlés à part.

    Args:
        upload: Média envoyé.

    Returns:
        Le candidat, avec ses motifs de refus.
    """
    extension = os.path.splitext(upload.name)[1].lower()
    media_format = MEDIA_FORMATS.get(extension)
    candidate = _MediaCandidate(upload, media_format)
    if is_media_file_name(upload.name):
        logger.debug("Media name accepted")
    else:
        candidate.reasons.append(messages.COURSE_IMPORT_UNSAFE_NAME_REASON)
    if media_format is None:
        candidate.reasons.append(
            messages.COURSE_IMPORT_UNSUPPORTED_MEDIA_REASON
        )
    elif not upload.content:
        candidate.reasons.append(messages.COURSE_IMPORT_EMPTY_FILE_REASON)
    elif len(upload.content) > media_format.max_bytes:
        candidate.reasons.append(
            messages.COURSE_IMPORT_FILE_TOO_LARGE_REASON.format(
                max_megabytes=media_format.max_bytes // MEGABYTE
            )
        )
    elif not media_format.matches_content(upload.content):
        candidate.reasons.append(
            messages.COURSE_IMPORT_TYPE_MISMATCH_REASON.format(
                extension=extension
            )
        )
    else:
        logger.debug("Media content matches its extension")
    return candidate


def _match_references(
    html_verdict: FileVerdict,
    references: tuple[MediaReference, ...],
    candidates: tuple[_MediaCandidate, ...],
) -> FileVerdict:
    """Vérifie que médias cités et médias envoyés se correspondent.

    Chaque référence du HTML doit être le nom exact d'un média envoyé, du
    type attendu par sa balise, sinon le HTML est refusé. Un média envoyé
    que le HTML ne cite pas est refusé à son tour.

    Args:
        html_verdict: Bilan du fichier HTML, avant ce contrôle.
        references: Médias cités par le HTML.
        candidates: Médias envoyés (leurs motifs sont complétés ici).

    Returns:
        Le bilan du fichier HTML, complété (chaque motif une seule fois).
    """
    candidates_by_name = {
        candidate.upload.name: candidate for candidate in candidates
    }
    referenced_names = set()
    reasons = list(html_verdict.reasons)
    for reference in references:
        reason = _reference_problem(reference, candidates_by_name)
        if reason is None:
            referenced_names.add(reference.value)
        else:
            reasons.append(reason)
    _refuse_unreferenced_media(candidates, referenced_names)
    logger.debug("References matched: %d", len(references))
    return FileVerdict(
        html_verdict.role,
        html_verdict.name,
        html_verdict.size_bytes,
        tuple(dict.fromkeys(reasons)),
    )


def _refuse_unreferenced_media(
    candidates: tuple[_MediaCandidate, ...], referenced_names: set[str]
) -> None:
    """Refuse chaque média envoyé que le HTML ne cite nulle part.

    Un média jamais cité ne serait jamais affiché : c'est presque toujours
    une erreur de nom ou un fichier oublié dans la sélection.

    Args:
        candidates: Médias envoyés (leurs motifs sont complétés ici).
        referenced_names: Noms cités par le HTML et trouvés.

    Returns:
        None
    """
    for candidate in candidates:
        if candidate.upload.name in referenced_names:
            logger.debug("Media is referenced by the HTML")
        else:
            candidate.reasons.append(
                messages.COURSE_IMPORT_UNREFERENCED_MEDIA_REASON
            )


def _reference_problem(
    reference: MediaReference, candidates_by_name: dict[str, _MediaCandidate]
) -> str | None:
    """Donne le motif de refus d'un média cité, ou None s'il est trouvé.

    Une adresse externe, un chemin, un nom absent des médias envoyés ou un
    média du mauvais type sont refusés. Une lettre seule avant « : » est un
    lecteur Windows (`C:`), traité comme un chemin.

    Args:
        reference: Média cité par le HTML.
        candidates_by_name: Médias envoyés, par nom exact.

    Returns:
        Le motif de refus, ou None si le média cité est accepté.
    """
    value = reference.value
    candidate = candidates_by_name.get(value)
    if len(url_scheme(value)) > 1 or value.startswith(AUTHORITY_PREFIX):
        problem = messages.COURSE_IMPORT_EXTERNAL_REFERENCE_REASON.format(
            reference=value
        )
    elif not is_media_file_name(value):
        problem = messages.COURSE_IMPORT_INVALID_REFERENCE_REASON.format(
            reference=value
        )
    elif candidate is None:
        problem = messages.COURSE_IMPORT_MISSING_MEDIA_REASON.format(
            reference=value
        )
    elif (
        candidate.media_format is None
        or candidate.media_format.kind != reference.kind
    ):
        problem = EXPECTED_KIND_MESSAGES[reference.kind].format(
            reference=value
        )
    else:
        problem = None
    logger.debug("Media reference checked, found: %s", problem is None)
    return problem


def _freeze(candidate: _MediaCandidate) -> FileVerdict:
    """Transforme un média contrôlé en bilan de fichier.

    Le rôle affiché est le type du format reconnu, ou « inconnu ». Un motif
    répété n'apparaît qu'une fois.

    Args:
        candidate: Média contrôlé.

    Returns:
        Son bilan, figé.
    """
    role = (
        candidate.media_format.kind if candidate.media_format else UNKNOWN_ROLE
    )
    logger.debug("Media verdict built, accepted: %s", not candidate.reasons)
    return FileVerdict(
        role,
        candidate.upload.name,
        len(candidate.upload.content),
        tuple(dict.fromkeys(candidate.reasons)),
    )


def _build_report(
    course_id: int | None,
    form: CourseForm,
    form_errors: list[str],
    verdicts: tuple[FileVerdict, ...],
    parsed_html: ParsedCourseHtml | None,
    group_names: tuple[str, ...],
) -> CourseImportReport:
    """Rassemble le bilan affiché après l'import.

    Le bilan est le même que le cours soit créé ou refusé ; seul
    `course_id` les distingue.

    Args:
        course_id: Cours créé, ou None si l'import est refusé.
        form: Champs du formulaire.
        form_errors: Erreurs du formulaire.
        verdicts: Bilan de chaque fichier.
        parsed_html: HTML analysé, ou None.
        group_names: Noms des groupes autorisés et demandés.

    Returns:
        Le bilan de l'import.
    """
    lessons = parsed_html.lessons if parsed_html else ()
    logger.debug("Course import report built")
    return CourseImportReport(
        course_id=course_id,
        title=form.title.strip(),
        form_errors=tuple(form_errors),
        files=verdicts,
        lesson_titles=tuple(lesson.title for lesson in lessons),
        group_names=group_names,
        removed_items=parsed_html.removed_items if parsed_html else (),
    )


def _store_course(
    connection: sqlite3.Connection, course: _ValidatedCourse
) -> int:
    """Enregistre le cours, ses leçons, ses médias et ses groupes.

    Les médias sont d'abord écrits dans un dossier de préparation ; puis,
    dans une seule transaction, les lignes sont insérées et les médias
    déplacés dans le dossier du cours, avant la validation. En cas
    d'erreur, la transaction est annulée et les médias déplacés effacés ;
    le dossier de préparation est supprimé dans tous les cas.

    Args:
        connection: Connexion ouverte sur la base.
        course: Cours entièrement contrôlé.

    Returns:
        L'identifiant du cours créé.

    Raises:
        CourseImportStorageError: Si la base ou le disque refuse l'écriture.
    """
    upload_folder = Path(current_app.config["UPLOAD_FOLDER"])
    staging_dir = (
        upload_folder
        / STAGING_DIRECTORY
        / secrets.token_hex(STAGING_NAME_BYTES)
    )
    moved_media = _MovedMedia()
    try:
        _stage_media(staging_dir, course.media)
        with connection:
            course_id = _insert_course_rows(connection, course)
            _move_media(
                staging_dir,
                course_directory(upload_folder, course_id),
                course.media,
                moved_media,
            )
    except (sqlite3.Error, OSError) as err:
        logger.error("Course import failed, rolled back: %s", err)
        _remove_moved_media(moved_media)
        raise CourseImportStorageError(str(err)) from err
    finally:
        _remove_directory(staging_dir)
    logger.info("Course %d imported as a draft", course_id)
    return course_id


def _stage_media(
    staging_dir: Path, candidates: tuple[_MediaCandidate, ...]
) -> None:
    """Écrit les médias dans un dossier de préparation, sous un nom aléatoire.

    Le dossier est neuf et chaque fichier est créé en mode exclusif : aucun
    fichier existant n'est jamais écrasé. Le nom choisi ici est celui du
    fichier dans le dossier du cours.

    Args:
        staging_dir: Dossier de préparation de cet import (inexistant).
        candidates: Médias acceptés ; leur `stored_name` est choisi ici.

    Returns:
        None

    Raises:
        OSError: Si le dossier ou un fichier ne peut pas être écrit.
    """
    staging_dir.mkdir(parents=True)
    for candidate in candidates:
        extension = os.path.splitext(candidate.upload.name)[1].lower()
        candidate.stored_name = (
            secrets.token_hex(STORED_NAME_BYTES) + extension
        )
        with open(staging_dir / candidate.stored_name, "xb") as media_file:
            media_file.write(candidate.upload.content)
    logger.debug("Media staged: %d", len(candidates))


def _insert_course_rows(
    connection: sqlite3.Connection, course: _ValidatedCourse
) -> int:
    """Insère le cours (brouillon), ses leçons et blocs, médias et groupes.

    `courses/insert_course` crée le cours avec `is_published` à 0, et
    l'attribution aux groupes ne crée aucune notification : l'annonce
    d'ouverture ne concerne que les cours publiés.

    Args:
        connection: Connexion, dans la transaction de l'import.
        course: Cours entièrement contrôlé, médias déjà nommés.

    Returns:
        L'identifiant du cours.

    Raises:
        sqlite3.Error: Si une insertion échoue.
    """
    course_id = connection.execute(
        load_query("courses/insert_course"),
        {
            "title": course.form.title.strip(),
            "description": course.form.description.strip() or None,
            "category": course.form.category.strip() or None,
        },
    ).lastrowid
    _insert_lessons(connection, course_id, course.lessons)
    connection.executemany(
        load_query("assets/insert_course_asset"),
        [_asset_parameters(course_id, media) for media in course.media],
    )
    _insert_group_courses(connection, course_id, course.group_ids)
    logger.debug("Course rows inserted for course %d", course_id)
    return course_id


def _insert_group_courses(
    connection: sqlite3.Connection,
    course_id: int,
    group_ids: tuple[int, ...],
) -> None:
    """Attribue le cours importé à ses groupes, ouvert tout de suite.

    `available_at` reste vide : le cours s'ouvrira à la publication. Comme
    il est en brouillon, aucun élève ne le voit et aucune annonce n'est
    faite pour l'instant.

    Args:
        connection: Connexion, dans la transaction de l'import.
        course_id: Cours créé.
        group_ids: Groupes autorisés et demandés.

    Returns:
        None

    Raises:
        sqlite3.Error: Si une attribution échoue.
    """
    connection.executemany(
        load_query("courses/insert_group_course"),
        [
            {
                "group_id": group_id,
                "course_id": course_id,
                "available_at": None,
            }
            for group_id in group_ids
        ],
    )
    logger.debug("Course %d given to %d groups", course_id, len(group_ids))


def _insert_lessons(
    connection: sqlite3.Connection,
    course_id: int,
    lessons: tuple[ParsedLesson, ...],
) -> None:
    """Insère les leçons du cours, et le bloc de chaque leçon normale.

    La première leçon normale du fichier prend la position 1 du parcours,
    la suivante la position 2, et ainsi de suite. Une leçon de rattrapage
    ou bonus garde son type et son seuil, et reste hors du parcours.

    Args:
        connection: Connexion, dans la transaction de l'import.
        course_id: Cours créé.
        lessons: Leçons assainies, dans l'ordre du fichier.

    Returns:
        None

    Raises:
        sqlite3.Error: Si une insertion échoue.
    """
    position = 0
    for lesson in lessons:
        lesson_id = connection.execute(
            load_query("lessons/insert_lesson"),
            {
                "course_id": course_id,
                "title": lesson.title,
                "html_content": lesson.html_content,
                "kind": lesson.kind,
                "unlock_threshold": lesson.unlock_threshold,
            },
        ).lastrowid
        if lesson.kind == NORMAL_LESSON_KIND:
            position += 1
            connection.execute(
                load_query("steps/insert_course_step"),
                {
                    "course_id": course_id,
                    "position": position,
                    "lesson_id": lesson_id,
                    "quiz_id": None,
                },
            )
        else:
            logger.debug("Special lesson kept out of the course steps")
    logger.debug("Lessons inserted: %d, in steps: %d", len(lessons), position)


def _asset_parameters(
    course_id: int, candidate: _MediaCandidate
) -> dict[str, int | str]:
    """Prépare les paramètres de `assets/insert_course_asset` d'un média.

    Le nom d'origine est celui que cite le HTML ; le nom sur le disque est
    celui choisi par `_stage_media`.

    Args:
        course_id: Cours créé.
        candidate: Média accepté, avec son nom sur le disque.

    Returns:
        Les paramètres nommés de la requête.
    """
    logger.debug("Asset parameters prepared")
    return {
        "course_id": course_id,
        "kind": candidate.media_format.kind,
        "file_name": candidate.upload.name,
        "stored_name": candidate.stored_name,
        "mime_type": candidate.media_format.mime_type,
        "size_bytes": len(candidate.upload.content),
    }


def _move_media(
    staging_dir: Path,
    target_dir: Path,
    candidates: tuple[_MediaCandidate, ...],
    moved_media: _MovedMedia,
) -> None:
    """Déplace les médias préparés dans le dossier du cours.

    Un fichier déjà présent sous le même nom n'est jamais écrasé : l'import
    échoue. Chaque fichier déplacé et le dossier créé sont notés au fur et
    à mesure, pour être effacés si la suite échoue.

    Args:
        staging_dir: Dossier de préparation.
        target_dir: Dossier du cours.
        candidates: Médias, avec leur nom sur le disque.
        moved_media: Complété avec les fichiers déplacés et le dossier créé.

    Returns:
        None

    Raises:
        FileExistsError: Si un fichier du même nom existe déjà.
        OSError: Si le dossier ou un fichier ne peut pas être créé.
    """
    if target_dir.exists():
        logger.warning("Course media directory already exists, files kept")
    else:
        target_dir.mkdir(parents=True)
        moved_media.created_directory = target_dir
    for candidate in candidates:
        target_file = target_dir / candidate.stored_name
        # le nom est aléatoire et unique en base (inséré avant ce déplacement)
        if target_file.exists():
            logger.error("Stored media name already used on disk")
            raise FileExistsError(str(target_file))
        else:
            os.rename(staging_dir / candidate.stored_name, target_file)
            moved_media.files.append(target_file)
    logger.debug("Media moved: %d", len(moved_media.files))


def _remove_moved_media(moved_media: _MovedMedia) -> None:
    """Efface les médias d'un import annulé et le dossier qu'il a créé.

    Seuls les fichiers déplacés par cet import sont effacés : un dossier
    qui existait déjà, et ses fichiers, sont laissés tels quels. Un fichier
    impossible à effacer est signalé, sans jamais être ignoré.

    Args:
        moved_media: Fichiers déplacés et dossier créé par l'import annulé.

    Returns:
        None

    Raises:
        CourseImportStorageError: Si un fichier déplacé ne peut pas être
            effacé (il reste orphelin, son chemin est journalisé).
    """
    for moved_file in moved_media.files:
        try:
            moved_file.unlink(missing_ok=True)
        except OSError as err:
            logger.error("Orphan media left on disk: %s (%s)", moved_file, err)
            raise CourseImportStorageError(str(err)) from err
    if moved_media.created_directory is None:
        logger.debug("No course directory created by the import")
    else:
        _remove_directory(moved_media.created_directory)
    logger.info("Cancelled import cleaned: %d files", len(moved_media.files))


def _remove_directory(directory: Path) -> None:
    """Supprime un dossier et son contenu, sans masquer l'erreur d'origine.

    Il sert au nettoyage, souvent pendant le traitement d'une autre erreur :
    un échec de suppression est journalisé en erreur, avec le chemin du
    dossier orphelin, au lieu de remplacer l'erreur en cours.

    Args:
        directory: Dossier à supprimer (absent : rien à faire).

    Returns:
        None
    """
    shutil.rmtree(directory, ignore_errors=True)
    if directory.exists():
        logger.error("Temporary directory could not be removed: %s", directory)
    else:
        logger.debug("Directory removed: %s", directory.name)
