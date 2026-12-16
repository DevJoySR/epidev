"""Pages de l'espace étudiant : tableau de bord, cours, notifications, aide."""

import logging
import sqlite3
from contextlib import closing
from http import HTTPStatus
from pathlib import Path
from typing import TypedDict

from flask import (
    current_app,
    flash,
    get_flashed_messages,
    make_response,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.exceptions import HTTPException, NotFound
from werkzeug.wrappers import Response

from backend.messages import (
    LESSON_COMPLETED_MESSAGE,
    LESSON_COMPLETION_CSRF_ERROR,
    LESSON_COMPLETION_STORAGE_ERROR,
    QUIZ_ATTEMPT_CLOSED_ERROR,
    QUIZ_ATTEMPT_CSRF_ERROR,
    QUIZ_ATTEMPT_INVALID_ANSWER_ERROR,
    QUIZ_ATTEMPT_NOT_STARTABLE_ERROR,
    QUIZ_ATTEMPT_STORAGE_ERROR,
)
from backend.routes import support_page
from backend.routes.certificate_download import (
    build_pdf_response,
    refuse_certificate,
)
from backend.routes.support_page import SupportSpace
from backend.security import (
    CSRF_FORM_FIELD,
    UserLevel,
    base_layout_script_hashes,
    csrf_protected,
    get_csrf_token,
    get_current_user,
    is_csrf_token_valid,
    role_required,
)
from backend.services.certificates import (
    CERTIFIED_STATUS,
    CertificateError,
    award_certificates,
    list_course_certificates,
    list_earned_certificates,
    load_student_certificate,
)
from backend.services.lesson_reading import (
    QUIZ_STEP,
    LessonReadingError,
    LessonReadingProblem,
    NextStep,
    complete_lesson,
    list_next_steps,
    load_course_journey,
    load_lesson_page,
)
from backend.services.quiz_attempts import (
    AttemptResult,
    CourseQuizStep,
    QuestionPage,
    QuizAttemptError,
    QuizAttemptProblem,
    QuizOverview,
    list_course_quiz_steps,
    load_attempt_result,
    load_question_page,
    load_quiz_overview,
    save_answer,
    start_attempt,
    submit_attempt,
)
from backend.services.administration import (
    AdminActionError,
    announce_due_openings,
)
from common.data_query import load_query
from common.database import get_connection

logger = logging.getLogger(__name__)

NOTIFICATION_LIST_LIMIT = 100
QUIZ_TEMPLATE = "qcm.html"
QUIZ_QUESTION_TEMPLATE = "qcm_question.html"
QUIZ_SUBMISSION_TEMPLATE = "qcm_terminer.html"
QUIZ_RESULT_TEMPLATE = "qcm_resultat.html"
QUIZ_ATTEMPT_FIELD = "attempt_id"
QUIZ_OPTION_FIELD = "option_id"
QUIZ_ACTION_FIELD = "action"
QUIZ_PREVIOUS_ACTION = "previous"
QUIZ_NEXT_ACTION = "next"
QUIZ_FINISH_ACTION = "finish"
FIRST_QUESTION_POSITION = 1
# les pages d'une tentative et sa correction ne restent pas dans le cache
# d'un ordinateur partagé
QUIZ_NO_STORE_HEADERS = {"Cache-Control": "no-store", "Pragma": "no-cache"}
COURSE_TEMPLATE = "cours.html"
LESSON_TEMPLATE = "lecon.html"
MEDIA_ENDPOINT = "course_media"
# message flash posé par la validation d'une leçon, lu par la page suivante
LESSON_COMPLETED_CATEGORY = "lesson_completed"
# ancre de la carte « Suite du parcours » : après la validation, la page
# s'ouvre sur la confirmation et la prochaine action, sans défilement à faire
LESSON_ACTIONS_ANCHOR = "suite-du-parcours"
# le HTML d'une leçon est assaini, mais la page n'exécute en plus que les
# scripts du site et ceux de base.html (mode sombre), par leur empreinte
LESSON_CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'{script_hashes}; "
    "object-src 'none'; frame-src 'none'; base-uri 'none'; "
    "form-action 'self'"
)
# refus affichés sur la page du QCM : motif et code HTTP
# Couleur de la pastille d'un cours (student.css, --tile-*) : l'identifiant du
# cours choisit toujours la même couleur dans la liste, pour le reconnaître
# d'un coup d'œil d'une page à l'autre ; la couleur est seulement décorative,
# jamais un indicateur de statut.
COURSE_TILE_COLORS = ("blue", "green", "orange", "purple", "gold")

QUIZ_REFUSAL_PAGES = {
    QuizAttemptProblem.NOT_STARTABLE: (
        QUIZ_ATTEMPT_NOT_STARTABLE_ERROR,
        HTTPStatus.CONFLICT,
    ),
    QuizAttemptProblem.CLOSED: (
        QUIZ_ATTEMPT_CLOSED_ERROR,
        HTTPStatus.CONFLICT,
    ),
    QuizAttemptProblem.INVALID_ANSWER: (
        QUIZ_ATTEMPT_INVALID_ANSWER_ERROR,
        HTTPStatus.BAD_REQUEST,
    ),
    QuizAttemptProblem.STORAGE: (
        QUIZ_ATTEMPT_STORAGE_ERROR,
        HTTPStatus.INTERNAL_SERVER_ERROR,
    ),
}


def _get_student_dashboard_data(user_id: int) -> dict:
    """Récupère les données réelles du tableau de bord étudiant."""

    db_path = Path(current_app.config["DATABASE"])

    with closing(get_connection(db_path)) as connection:
        student = connection.execute(
            load_query("users/get_student_by_id"),
            {"user_id": user_id},
        ).fetchone()

        if student is None:
            return {}

        course_rows = connection.execute(
            load_query("dashboard/list_student_courses"),
            {"user_id": user_id},
        ).fetchall()

        next_steps = {
            course_id: _next_step_card(step)
            for course_id, step in list_next_steps(user_id).items()
        }

        courses = [
            {
                "id": row["course_id"],
                "titre": row["course_title"],
                "categorie": row["category"] or "",
                "description": row["description"] or "",
                "icone": "code",
                "couleur": COURSE_TILE_COLORS[
                    row["course_id"] % len(COURSE_TILE_COLORS)
                ],
                "lecons_terminees": row["done_step_count"],
                "total_lecons": row["step_count"],
                "progression": row["progress_percent"],
                "etat": _course_card_state(row),
                "prochaine_etape": next_steps.get(row["course_id"]),
            }
            for row in course_rows
        ]

        last_lesson = connection.execute(
            load_query("dashboard/get_last_completed_lesson_by_student"),
            {"user_id": user_id},
        ).fetchone()

        activity_rows = connection.execute(
            load_query("dashboard/list_recent_activities_by_student"),
            {"user_id": user_id},
        ).fetchall()

    activities = []

    for row in activity_rows:
        if row["activity_type"] == "lesson":
            icon = "circle-check"
            text = (
                f"Leçon terminée : {row['activity_title']} "
                f"— {row['course_title']}"
            )
        elif row["activity_type"] == "quiz_started":
            icon = "play"
            text = (
                f"QCM commencé : {row['activity_title']} "
                f"— {row['course_title']}"
            )
        else:
            icon = "checklist"
            result = "Réussi" if row["passed"] else "À retenter"
            text = (
                f"QCM terminé : {row['activity_title']} "
                f"— {row['score_percent']:g} % · {result}"
            )

        activities.append({
            "icone": icon,
            "texte": text,
        })

    logger.debug("Student dashboard data loaded")
    return {
        "prenom": student["first_name"],
        **_resume_card(last_lesson, next_steps, courses),
        "cours": courses,
        "activites": activities,
    }


def _resume_card(
    last_lesson: sqlite3.Row | None, next_steps: dict, courses: list[dict]
) -> dict:
    """Choisit le cours de la carte « Continue sur ta lancée ».

    Titre, dernière leçon, avancement et prochaine étape viennent toujours
    du même cours. Un bloc à faire passe avant une leçon spéciale (bonus ou
    rattrapage), facultative : d'abord le cours de la dernière leçon
    terminée s'il lui reste un bloc, sinon le premier cours qui en a un ;
    à défaut seulement, une leçon spéciale (dans le même ordre), puis le
    cours de la dernière leçon (terminé, sans étape).

    Args:
        last_lesson: Dernière leçon terminée et son cours, ou None.
        next_steps: Prochaine étape de chaque cours, par identifiant.
        courses: Cartes des cours accessibles, dans l'ordre affiché.

    Returns:
        Les variables `dernier_cours`, `derniere_lecon`, `lecons_terminees`,
        `total_lecons` et `prochaine_etape` du gabarit.
    """
    last_step = (
        next_steps.get(last_lesson["course_id"]) if last_lesson else None
    )
    pending = [course for course in courses if course["prochaine_etape"]]
    pending_blocks = [
        course
        for course in pending
        if course["prochaine_etape"]["genre"] == "bloc"
    ]
    if last_step and last_step["genre"] == "bloc":
        logger.debug("Resume card on the course of the last lesson")
        card = _resume_card_of_last_lesson(last_lesson, last_step)
    elif pending_blocks:
        logger.debug("Resume card on the first course with a pending block")
        card = _resume_card_of_course(pending_blocks[0])
    elif last_step:
        logger.debug("Resume card on the special lesson of the last course")
        card = _resume_card_of_last_lesson(last_lesson, last_step)
    elif pending:
        logger.debug("Resume card on the first course with a special lesson")
        card = _resume_card_of_course(pending[0])
    elif last_lesson:
        logger.debug("Resume card on a finished course")
        card = _resume_card_of_last_lesson(last_lesson, None)
    else:
        logger.debug("Resume card without any course activity")
        card = {
            "dernier_cours": None,
            "derniere_lecon": None,
            "lecons_terminees": 0,
            "total_lecons": 0,
            "prochaine_etape": None,
        }
    return card


def _resume_card_of_last_lesson(
    last_lesson: sqlite3.Row, next_step: dict | None
) -> dict:
    """Prépare la carte de reprise sur le cours de la dernière leçon.

    Args:
        last_lesson: Dernière leçon terminée et son cours.
        next_step: Prochaine étape de ce cours, ou None s'il est terminé.

    Returns:
        Les variables de la carte de reprise du gabarit.
    """
    logger.debug("Resume card built from the last completed lesson")
    return {
        "dernier_cours": last_lesson["course_title"],
        "derniere_lecon": last_lesson["lesson_title"],
        "lecons_terminees": last_lesson["done_step_count"],
        "total_lecons": last_lesson["step_count"],
        "prochaine_etape": next_step,
    }


def _resume_card_of_course(course: dict) -> dict:
    """Prépare la carte de reprise sur un cours qui a encore une étape.

    La dernière leçon terminée n'est pas celle de ce cours : la carte
    n'en cite aucune et propose de commencer par l'étape à faire.

    Args:
        course: Carte du cours, avec sa prochaine étape.

    Returns:
        Les variables de la carte de reprise du gabarit.
    """
    logger.debug("Resume card built from course %d", course["id"])
    return {
        "dernier_cours": course["titre"],
        "derniere_lecon": None,
        "lecons_terminees": course["lecons_terminees"],
        "total_lecons": course["total_lecons"],
        "prochaine_etape": course["prochaine_etape"],
    }


@role_required(UserLevel.STUDENT)
def show_dashboard() -> str:
    """Affiche le tableau de bord avec les vraies données de l'étudiant.

    Les certificats des cours déjà terminés sont délivrés au passage
    (rattrapage), puis chaque carte de cours indique son certificat.

    Returns:
        La page du tableau de bord.
    """

    user_id = _current_student_id()
    _announce_due_openings_quietly()
    _award_certificates_quietly(user_id)

    dashboard_data = _get_student_dashboard_data(user_id)

    if not dashboard_data:
        session.clear()
        return redirect(url_for("login"))

    certificate_ids = _certificate_ids_by_course(user_id)
    for course in dashboard_data["cours"]:
        course["certificat_id"] = certificate_ids.get(course["id"])

    logger.info("Student dashboard displayed")

    return render_template(
        "tableau_de_bord.html",
        **dashboard_data,
    )


@role_required(UserLevel.STUDENT)
def redirect_legacy_lesson(lesson_id: int) -> Response:
    """Renvoie l'ancienne adresse d'une leçon vers l'adresse canonique.

    `/etudiante/lecons/<id>` a été publiée avant la réunion des deux
    versions de SCRUM-15 : un favori ou un ancien lien mène à la même
    page, `/lecons/<id>`, qui fait tous les contrôles d'accès.

    Args:
        lesson_id: Identifiant de la leçon, venu de l'adresse.

    Returns:
        Une redirection 308 vers la page de la leçon.
    """
    logger.info("Legacy lesson URL redirected for lesson %d", lesson_id)
    return redirect(
        url_for("lecon", lesson_id=lesson_id), HTTPStatus.PERMANENT_REDIRECT
    )


@role_required(UserLevel.STUDENT)
def redirect_legacy_lesson_completion(lesson_id: int) -> Response:
    """Renvoie l'ancienne validation d'une leçon vers l'adresse canonique.

    La redirection 308 garde la méthode POST et le corps du formulaire : le
    navigateur renvoie le jeton CSRF à `/lecons/<id>/terminer`, seule vue
    qui le vérifie et qui écrit en base. Rien n'est écrit ici.

    Args:
        lesson_id: Identifiant de la leçon, venu de l'adresse.

    Returns:
        Une redirection 308 vers la validation canonique.
    """
    logger.info("Legacy lesson completion redirected for lesson %d", lesson_id)
    return redirect(
        url_for("submit_lesson_completion", lesson_id=lesson_id),
        HTTPStatus.PERMANENT_REDIRECT,
    )


@role_required(UserLevel.STUDENT)
def show_my_courses() -> str:
    """Affiche les cours accessibles, leur parcours et leur reprise.

    Les étapes verrouillées restent visibles, sans lien ; états,
    autorisations et prochaine étape sont lus en base.

    Returns:
        La page « Mes cours ».

    Raises:
        sqlite3.Error: Si les données du parcours ne peuvent pas être lues.
    """
    user_id = _current_student_id()
    db_path = Path(current_app.config["DATABASE"])
    with closing(get_connection(db_path)) as connection:
        course_rows = connection.execute(
            load_query("progress/list_course_progress_by_user"),
            {"user_id": user_id, "search": None},
        ).fetchall()
        lesson_rows = connection.execute(
            load_query("lessons/list_lesson_progress_by_user"),
            {"user_id": user_id},
        ).fetchall()

    lessons_by_course = _group_accessible_lessons(lesson_rows)
    quiz_steps = list_course_quiz_steps(user_id)
    next_steps = list_next_steps(user_id)
    courses = [
        _build_course_card(
            row,
            lessons_by_course.get(row["course_id"], []),
            quiz_steps.get(row["course_id"], []),
            next_steps.get(row["course_id"]),
        )
        for row in course_rows
    ]

    logger.info("My courses and lesson paths displayed")
    return render_template("mes_cours.html", cours=courses)


class LessonCard(TypedDict):
    """Données d'affichage d'une étape de leçon dans « Mes cours »."""

    id: int
    position: int | None
    titre: str
    is_completed: bool
    is_open: bool
    kind: str
    url: str | None


def _group_accessible_lessons(
    lesson_rows: list[sqlite3.Row],
) -> dict[int, list[LessonCard]]:
    """Regroupe les leçons visibles par cours et ajoute leurs liens sûrs.

    Les leçons verrouillées restent sans URL ; les leçons spéciales ne
    proviennent de la requête que lorsqu'elles sont débloquées.

    Args:
        lesson_rows: Lignes filtrées par l'identifiant de l'élève.

    Returns:
        Les étapes de leçon rangées par cours.
    """
    lessons_by_course: dict[int, list[LessonCard]] = {}
    for row in lesson_rows:
        is_open = bool(row["is_open"])
        lesson: LessonCard = {
            "id": row["id"],
            "position": row["position"],
            "titre": row["title"],
            "is_completed": bool(row["is_completed"]),
            "is_open": is_open,
            "kind": row["kind"],
            "url": (
                url_for("lecon", lesson_id=row["id"])
                if is_open
                else None
            ),
        }
        lessons_by_course.setdefault(row["course_id"], []).append(lesson)
    logger.debug("%d accessible course lesson(s) grouped", len(lesson_rows))
    return lessons_by_course


def _course_resume_target(
    course_id: int, next_step: NextStep | None
) -> tuple[str, str]:
    """Choisit la cible du bouton de reprise d'une carte de « Mes cours ».

    La prochaine étape vient de la règle unique `list_next_steps` ; quand
    tout est fait (ou que le cours n'a pas d'étape), le bouton ouvre la
    page du cours pour le revoir. Une leçon spéciale (bonus ou rattrapage)
    garde son genre, pour que le bouton la nomme.

    Args:
        course_id: Identifiant du cours de la carte.
        next_step: Prochaine étape du cours, ou None.

    Returns:
        L'URL de la cible et son type : lesson, quiz, bonus, remedial ou
        course.
    """
    if next_step is None:
        logger.debug("Course %d resumes on its course page", course_id)
        resume_target = (url_for("cours", course_id=course_id), "course")
    else:
        logger.debug("Course %d resumes on its next step", course_id)
        resume_target = (
            _next_step_url(next_step),
            next_step.lesson_kind or next_step.step_type,
        )
    return resume_target


def _build_course_card(
    row: sqlite3.Row,
    lessons: list[LessonCard],
    quizzes: list[CourseQuizStep],
    next_step: NextStep | None,
) -> dict[str, object]:
    """Construit les données d'une carte de cours et de son parcours.

    Args:
        row: Progression SQL du cours accessible.
        lessons: Étapes de leçon du cours.
        quizzes: Étapes de QCM du cours.
        next_step: Prochaine étape du cours, ou None si tout est fait.

    Returns:
        Les données prêtes pour le gabarit « Mes cours ».
    """
    resume_url, resume_type = _course_resume_target(
        row["course_id"], next_step
    )
    learning_path = [
        {
            "type": "lesson",
            "position": lesson["position"],
            "title": lesson["titre"],
            "url": lesson["url"],
            "is_open": lesson["is_open"],
            "is_completed": lesson["is_completed"],
            "kind": lesson["kind"],
            "status": None,
            "quiz_id": None,
            "is_final": False,
        }
        for lesson in lessons
    ]
    learning_path.extend(
        {
            "type": "quiz",
            "position": quiz.position,
            "title": quiz.title,
            "url": (
                url_for("qcm", quiz_id=quiz.quiz_id)
                if quiz.is_open
                else None
            ),
            "is_open": quiz.is_open,
            "is_completed": quiz.status == "passed",
            "kind": "normal",
            "status": quiz.status,
            "quiz_id": quiz.quiz_id,
            "is_final": quiz.is_final,
        }
        for quiz in quizzes
    )
    learning_path.sort(
        key=lambda step: (
            step["position"] is None,
            step["position"] if step["position"] is not None else 0,
        )
    )
    course = {
        "id": row["course_id"],
        "titre": row["title"],
        "description": row["description"] or "",
        "categorie": row["category"] or "FORMATION",
        "couleur": COURSE_TILE_COLORS[row["course_id"] % len(COURSE_TILE_COLORS)],
        "total_lecons": row["lesson_count"],
        "lecons_terminees": row["completed_lesson_count"],
        "total_etapes": row["step_count"],
        "etapes_terminees": row["done_step_count"],
        "progression": row["progress_percent"],
        "etat": _course_card_state(row),
        "lecons": lessons,
        "qcm": quizzes,
        "parcours": learning_path,
        "url_reprise": resume_url,
        "type_reprise": resume_type,
    }
    logger.debug("Course card %d built", row["course_id"])
    return course


def _course_card_state(row: sqlite3.Row) -> str:
    """Donne l'état d'un cours pour « Mes cours » : une seule source de vérité.

    Le même champ commande le badge, le libellé du bouton et le filtre de
    la page : ils ne peuvent donc pas se contredire. Un cours jamais commencé
    n'est pas « en cours ».

    Args:
        row: Progression SQL du cours accessible.

    Returns:
        « not_started », « in_progress » ou « completed ».
    """
    if row["is_completed"]:
        state = "completed"
    elif row["done_step_count"] == 0:
        state = "not_started"
    else:
        state = "in_progress"
    return state


@role_required(UserLevel.STUDENT)
def show_progress() -> str:
    """Affiche la progression de l'étudiant et le certificat de chaque cours.

    Les certificats des cours déjà terminés sont délivrés au passage
    (rattrapage). Chaque cours a un seul état, partagé avec « Mes
    certificats » : certificat obtenu, terminé ou en cours.

    Returns:
        La page « Ma progression ».

    Raises:
        werkzeug.exceptions.InternalServerError: Si la base ne peut pas être
            lue.
    """

    user_id = _current_student_id()
    _award_certificates_quietly(user_id)
    try:
        course_certificates = list_course_certificates(user_id)
    except CertificateError as err:
        raise refuse_certificate(err) from err

    total_steps = sum(course.step_count for course in course_certificates)
    completed_steps = sum(
        course.done_step_count for course in course_certificates
    )
    courses = [
        {
            "id": course.course_id,
            "titre": course.title,
            "categorie": course.category or "FORMATION",
            "progression": course.progress_percent,
            "statut": course.status,
            "date_certificat": course.issued_on,
            "certificat_obtenu": course.certificate_id is not None,
            "certificat_id": course.certificate_id,
            "certificat_numero": course.certificate_number,
        }
        for course in course_certificates
    ]

    if total_steps > 0:
        global_progress = round(
            completed_steps / total_steps * 100
        )
    else:
        global_progress = 0

    logger.info("Student progress page displayed")

    return render_template(
        "progression.html",
        cours=courses,
        progression_globale=global_progress,
    )


@role_required(UserLevel.STUDENT)
def show_notifications() -> str:
    """Affiche les notifications réelles de l'étudiant."""

    user_id = _current_student_id()
    _announce_due_openings_quietly()
    with closing(
        get_connection(current_app.config["DATABASE"])
    ) as connection:
        notification_rows = connection.execute(
            load_query("notifications/list_notifications_by_user"),
            {"user_id": user_id, "limit": NOTIFICATION_LIST_LIMIT},
        ).fetchall()

    notifications = []

    for row in notification_rows:
        notifications.append({
            "id": row["id"],
            "type": row["type"],
            "titre": row["title"],
            "message": row["message"],
            "lue": bool(row["is_read"]),
            "date": row["created_at"],
        })

    logger.info("Student notifications page displayed")

    return render_template(
        "notifications.html",
        notifications=notifications,
    )


@role_required(UserLevel.STUDENT)
@csrf_protected
def mark_notification_read(notification_id: int) -> Response:
    """Marque comme lue une notification appartenant à l'étudiant connecté.

    L'appartenance est vérifiée dans la requête ; un identifiant d'un autre
    utilisateur n'est donc jamais modifié.

    Args:
        notification_id: Identifiant de notification venu de l'adresse.

    Returns:
        Une redirection vers la liste des notifications.

    Raises:
        sqlite3.Error: Si la mise à jour ne peut pas être écrite.
    """
    user_id = _current_student_id()
    with closing(
        get_connection(current_app.config["DATABASE"])
    ) as connection:
        with connection:
            updated_count = connection.execute(
                load_query("notifications/update_notification_read"),
                {"id": notification_id, "user_id": user_id},
            ).rowcount
    if updated_count == 1:
        logger.info("Student notification marked as read")
    else:
        logger.info("Unknown student notification read request")
    return redirect(url_for("notifications"), HTTPStatus.SEE_OTHER)


@role_required(UserLevel.STUDENT)
def show_certificates() -> str:
    """Affiche les certificats obtenus et ceux qui restent à débloquer.

    Les certificats des cours déjà terminés sont délivrés au passage
    (rattrapage). Un certificat obtenu reste listé même si le cours n'est
    plus accessible à l'élève.

    Returns:
        La page « Mes certificats ».

    Raises:
        werkzeug.exceptions.InternalServerError: Si la base ne peut pas être
            lue.
    """

    user_id = _current_student_id()
    _award_certificates_quietly(user_id)
    try:
        earned = list_earned_certificates(user_id)
        course_certificates = list_course_certificates(user_id)
    except CertificateError as err:
        raise refuse_certificate(err) from err

    earned_courses = [
        {
            "id": certificate.course_id,
            "titre": certificate.course_title,
            "categorie": certificate.category or "FORMATION",
            "date_certificat": certificate.issued_on,
            "certificat_id": certificate.certificate_id,
            "certificat_numero": certificate.certificate_number,
            "score_qcm_final": certificate.final_score_percent,
        }
        for certificate in earned
    ]
    locked_courses = [
        {
            "id": course.course_id,
            "titre": course.title,
            "categorie": course.category or "FORMATION",
            "progression": course.progress_percent,
            "statut": course.status,
        }
        for course in course_certificates
        if course.status != CERTIFIED_STATUS
    ]

    logger.info("Student certificates page displayed")

    return render_template(
        "certificats.html",
        prenom=get_current_user()["first_name"],
        certificats=earned_courses,
        cours_a_debloquer=locked_courses,
        nombre_certificats=len(earned_courses),
        nombre_a_debloquer=len(locked_courses),
        nombre_parcours=len(earned_courses) + len(locked_courses),
    )


@role_required(UserLevel.STUDENT)
def download_certificate(certificate_id: int) -> Response:
    """Télécharge le PDF d'un certificat de l'élève connecté.

    Le certificat est cherché pour l'élève de la session : celui d'un autre
    élève, comme un identifiant inconnu, répond 404 sans révéler s'il
    existe. La requête ne modifie rien (GET).

    Args:
        certificate_id: Identifiant du certificat, venu de l'adresse.

    Returns:
        Le PDF, en pièce jointe.

    Raises:
        werkzeug.exceptions.HTTPException: 404 si le certificat n'est pas à
            l'élève, 500 si la base ou le PDF échoue.
    """
    try:
        download = load_student_certificate(
            _current_student_id(), certificate_id
        )
    except CertificateError as err:
        logger.warning(
            "Certificate download refused: %s", err.problem.name
        )
        raise refuse_certificate(err) from err
    logger.info("Certificate PDF downloaded")
    return build_pdf_response(download)


def _award_certificates_quietly(user_id: int) -> None:
    """Délivre les certificats des cours terminés, sans bloquer la page.

    Appelée après chaque étape faite et à l'ouverture des pages de
    l'élève. Un échec est journalisé mais n'empêche jamais la page de
    s'afficher ni l'étape d'être enregistrée : le certificat sera délivré
    au prochain affichage.

    Args:
        user_id: Identifiant de l'élève connecté.

    Returns:
        None
    """
    try:
        awarded = award_certificates(user_id)
    except CertificateError:
        logger.exception("Certificates not awarded, page kept")
    else:
        logger.debug("Certificates checked: %d awarded", len(awarded))


def _certificate_ids_by_course(user_id: int) -> dict[int, int]:
    """Donne le certificat obtenu pour chaque cours de l'élève.

    Un échec de lecture est journalisé : le tableau de bord s'affiche sans
    lien de téléchargement plutôt qu'en erreur.

    Args:
        user_id: Identifiant de l'élève connecté.

    Returns:
        Les identifiants de certificat, par identifiant de cours.
    """
    try:
        earned = list_earned_certificates(user_id)
    except CertificateError:
        logger.exception("Certificates not listed, dashboard kept")
        certificate_ids = {}
    else:
        certificate_ids = {
            certificate.course_id: certificate.certificate_id
            for certificate in earned
        }
    logger.debug("Certificate ids read: %d", len(certificate_ids))
    return certificate_ids


@role_required(UserLevel.STUDENT)
def show_support() -> str:
    """Affiche les tickets de l'élève et le formulaire d'un nouveau ticket.

    Seuls ses propres tickets sont lus, chacun avec un lien vers son
    détail ; la page est commune avec l'espace professeur (SCRUM-37).

    Returns:
        La page d'assistance.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    logger.debug("Student support page requested")
    return support_page.show_support_page(SupportSpace.STUDENT)


@role_required(UserLevel.STUDENT)
@csrf_protected
def submit_support_ticket() -> Response:
    """Ouvre un ticket d'assistance au nom de l'élève connecté.

    Le jeton anti-CSRF est vérifié avant tout (400 sinon) ; l'auteur est le
    compte relu en base. Une redirection 303 suit la création, pour
    qu'actualiser la page ne crée pas de doublon.

    Returns:
        Une redirection 303 vers « Assistance », ou la page (400) si un
        champ est invalide.

    Raises:
        werkzeug.exceptions.HTTPException: Page 500 si la base refuse
            l'écriture (rien n'est enregistré).
    """
    logger.debug("Student support ticket submitted")
    return support_page.submit_support_ticket(SupportSpace.STUDENT)


@role_required(UserLevel.STUDENT)
def show_support_ticket(ticket_id: int) -> str:
    """Affiche l'un de ses tickets avec les réponses de l'administrateur.

    La propriété est vérifiée dans le SQL : le ticket d'un autre
    utilisateur répond 404, comme un ticket inexistant. L'élève ne peut
    ni y répondre en administrateur, ni le résoudre.

    Args:
        ticket_id: Identifiant du ticket, venu de l'adresse.

    Returns:
        La page du ticket.

    Raises:
        werkzeug.exceptions.NotFound: Si le ticket n'est pas le sien.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    logger.debug("Student ticket %d requested", ticket_id)
    return support_page.show_ticket_detail(SupportSpace.STUDENT, ticket_id)


@role_required(UserLevel.STUDENT)
def show_course(course_id: int) -> str:
    """Affiche le parcours d'un cours accessible à l'élève.

    La page donne la description, l'avancement et chaque étape dans
    l'ordre (Validée, En cours ou Verrouillée). Un cours d'un autre groupe,
    non publié, pas encore ouvert ou inconnu répond 404.

    Args:
        course_id: Identifiant du cours, venu de l'adresse.

    Returns:
        La page du cours.

    Raises:
        werkzeug.exceptions.NotFound: Si le cours n'est pas accessible.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    try:
        journey = load_course_journey(_current_student_id(), course_id)
    except LessonReadingError as err:
        logger.info("Course %d page refused", course_id)
        raise NotFound() from err
    logger.info("Course %d page displayed", course_id)
    return render_template(COURSE_TEMPLATE, journey=journey)


@role_required(UserLevel.STUDENT)
def show_lesson(lesson_id: int) -> Response:
    """Affiche une leçon ouverte à l'élève, avec le sommaire de son cours.

    Le HTML est assaini à l'affichage et la page n'exécute aucun script
    venu de la leçon (en-tête CSP). Une leçon verrouillée, d'un autre
    groupe, d'un cours non publié ou inconnue répond 404.

    Args:
        lesson_id: Identifiant de la leçon, venu de l'adresse.

    Returns:
        La page de la leçon.

    Raises:
        werkzeug.exceptions.NotFound: Si la leçon n'est pas ouverte.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    flashed = get_flashed_messages(category_filter=[LESSON_COMPLETED_CATEGORY])
    logger.info("Lesson %d page requested", lesson_id)
    return _lesson_response(
        lesson_id,
        flashed[0] if flashed else None,
        None,
        HTTPStatus.OK,
    )


@role_required(UserLevel.STUDENT)
def submit_lesson_completion(lesson_id: int) -> Response:
    """Marque la leçon comme terminée par l'élève, puis la réaffiche.

    L'élève est toujours celui de la session, jamais un champ du
    formulaire. Une leçon déjà terminée n'est pas validée deux fois
    (double clic, autre onglet, rechargement) : la page revient sans erreur.
    La redirection vise la carte « Suite du parcours », où la confirmation et
    la prochaine action sont affichées.

    Args:
        lesson_id: Identifiant de la leçon, venu de l'adresse.

    Returns:
        Une redirection 303 vers la carte d'actions de la leçon.

    Raises:
        werkzeug.exceptions.HTTPException: Page 400 (jeton CSRF invalide),
            404 (leçon fermée à l'élève) ou 500 (écriture refusée).
    """
    _refuse_invalid_lesson_csrf_token(lesson_id)
    try:
        completed_now = complete_lesson(_current_student_id(), lesson_id)
    except LessonReadingError as err:
        logger.warning(
            "Lesson %d completion refused: %s", lesson_id, err.problem.name
        )
        raise _lesson_refusal(err, lesson_id) from err
    if completed_now:
        _award_certificates_quietly(_current_student_id())
        flash(LESSON_COMPLETED_MESSAGE, LESSON_COMPLETED_CATEGORY)
        logger.info("Lesson %d completed", lesson_id)
    else:
        logger.info("Lesson %d was already completed", lesson_id)
    return redirect(
        url_for("lecon", lesson_id=lesson_id, _anchor=LESSON_ACTIONS_ANCHOR),
        HTTPStatus.SEE_OTHER,
    )


@role_required(UserLevel.STUDENT)
def show_quiz(quiz_id: int) -> Response:
    """Présente un QCM ouvert à l'élève, avant ou pendant une tentative.

    La page montre le seuil, le nombre de questions, le statut, la
    tentative en cours et l'historique, jamais les bonnes réponses. Un QCM
    verrouillé, d'un autre groupe ou d'un cours non publié répond 404.

    Args:
        quiz_id: Identifiant du QCM, venu de l'adresse.

    Returns:
        La page de présentation du QCM.

    Raises:
        werkzeug.exceptions.NotFound: Si le QCM n'est pas ouvert à l'élève.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    logger.info("Quiz %d page requested", quiz_id)
    return _quiz_page(quiz_id, None, HTTPStatus.OK)


@role_required(UserLevel.STUDENT)
def submit_quiz_start(quiz_id: int) -> Response:
    """Démarre une tentative, ou reprend celle en cours, puis la question 1.

    La base n'insère la tentative que si l'élève peut commencer le QCM :
    deux clics ou deux onglets aboutissent à la même tentative.

    Args:
        quiz_id: Identifiant du QCM, venu de l'adresse.

    Returns:
        Une redirection 303 vers la première question.

    Raises:
        werkzeug.exceptions.HTTPException: Page 400 (jeton CSRF invalide),
            404 (QCM fermé à l'élève), 409 (QCM non repassable déjà
            soumis) ou 500 (écriture refusée).
    """
    _refuse_invalid_quiz_csrf_token(quiz_id)
    try:
        start_attempt(_current_student_id(), quiz_id)
    except QuizAttemptError as err:
        logger.warning("Quiz %d start refused: %s", quiz_id, err.problem.name)
        raise _quiz_refusal(err, quiz_id) from err
    logger.info("Quiz %d started or resumed", quiz_id)
    return redirect(
        url_for(
            "qcm_question",
            quiz_id=quiz_id,
            position=FIRST_QUESTION_POSITION,
        ),
        HTTPStatus.SEE_OTHER,
    )


@role_required(UserLevel.STUDENT)
def show_quiz_question(quiz_id: int, position: int) -> Response:
    """Affiche une question de la tentative en cours, avec ses choix cochés.

    Sans tentative en cours (déjà soumise, jamais commencée), l'élève est
    renvoyé vers la présentation du QCM. La page n'est jamais mise en cache.

    Args:
        quiz_id: Identifiant du QCM, venu de l'adresse.
        position: Numéro de la question, à partir de 1.

    Returns:
        La page de la question.

    Raises:
        werkzeug.exceptions.HTTPException: Page 404 (QCM fermé, question
            inconnue) ou redirection 303 vers la présentation.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    try:
        page = load_question_page(_current_student_id(), quiz_id, position)
    except QuizAttemptError as err:
        logger.info("Quiz %d question refused: %s", quiz_id, err.problem.name)
        raise _quiz_refusal(err, quiz_id) from err
    logger.info("Quiz %d question page displayed", quiz_id)
    return _question_response(page, None, HTTPStatus.OK)


@role_required(UserLevel.STUDENT)
def submit_quiz_answer(quiz_id: int, position: int) -> Response:
    """Enregistre la réponse à une question, puis va où l'élève a demandé.

    La réponse est enregistrée pour « Précédent », « Suivant » comme pour
    « Terminer » : revenir en arrière ne perd aucun choix. Une réponse
    refusée réaffiche la question avec le motif, l'ancienne réponse gardée.

    Args:
        quiz_id: Identifiant du QCM, venu de l'adresse.
        position: Numéro de la question, venu de l'adresse.

    Returns:
        Une redirection 303 vers la question demandée ou le récapitulatif.

    Raises:
        werkzeug.exceptions.HTTPException: Page 400 (jeton CSRF, action ou
            réponse invalide), 404, 409 (tentative déjà soumise) ou 500.
    """
    _refuse_invalid_quiz_csrf_token(quiz_id)
    action = request.form.get(QUIZ_ACTION_FIELD)
    _refuse_invalid_navigation(quiz_id, position, action)
    try:
        save_answer(
            _current_student_id(),
            quiz_id,
            position,
            request.form.get(QUIZ_ATTEMPT_FIELD),
            request.form.getlist(QUIZ_OPTION_FIELD),
        )
    except QuizAttemptError as err:
        logger.warning("Quiz %d answer refused: %s", quiz_id, err.problem.name)
        raise _answer_refusal(err, quiz_id, position) from err
    logger.info("Quiz %d answer saved", quiz_id)
    return redirect(
        _navigation_target(quiz_id, position, action), HTTPStatus.SEE_OTHER
    )


@role_required(UserLevel.STUDENT)
def show_quiz_submission(quiz_id: int) -> Response:
    """Récapitule la tentative en cours avant sa soumission.

    Les questions sans réponse sont listées, avec un lien vers chacune :
    elles compteront comme fausses. Sans tentative en cours, l'élève est
    renvoyé vers la présentation du QCM.

    Args:
        quiz_id: Identifiant du QCM, venu de l'adresse.

    Returns:
        La page de récapitulatif, ou une redirection 303.

    Raises:
        werkzeug.exceptions.NotFound: Si le QCM n'est pas ouvert à l'élève.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    overview = _load_overview(quiz_id)
    if overview.attempt_in_progress is None:
        logger.info("Quiz %d recap without attempt in progress", quiz_id)
        response = redirect(
            url_for("qcm", quiz_id=quiz_id), HTTPStatus.SEE_OTHER
        )
    else:
        page = render_template(
            QUIZ_SUBMISSION_TEMPLATE,
            overview=overview,
            csrf_field=CSRF_FORM_FIELD,
            csrf_token=get_csrf_token(),
        )
        response = make_response(page, HTTPStatus.OK, QUIZ_NO_STORE_HEADERS)
        logger.info("Quiz %d recap displayed", quiz_id)
    return response


@role_required(UserLevel.STUDENT)
def submit_quiz_attempt(quiz_id: int) -> Response:
    """Soumet la tentative en cours ; le score est calculé par le serveur.

    Une tentative déjà soumise (double clic, autre onglet) n'est pas
    modifiée : l'élève arrive sur le même résultat.

    Args:
        quiz_id: Identifiant du QCM, venu de l'adresse.

    Returns:
        Une redirection 303 vers le résultat de la tentative.

    Raises:
        werkzeug.exceptions.HTTPException: Page 400 (jeton CSRF ou
            tentative malformée), 404 ou 500 (écriture refusée).
    """
    _refuse_invalid_quiz_csrf_token(quiz_id)
    try:
        attempt_id = submit_attempt(
            _current_student_id(),
            quiz_id,
            request.form.get(QUIZ_ATTEMPT_FIELD),
        )
    except QuizAttemptError as err:
        logger.warning(
            "Quiz %d submission refused: %s", quiz_id, err.problem.name
        )
        raise _quiz_refusal(err, quiz_id) from err
    _award_certificates_quietly(_current_student_id())
    logger.info("Quiz %d attempt submitted", quiz_id)
    return redirect(
        url_for("qcm_resultat", attempt_id=attempt_id), HTTPStatus.SEE_OTHER
    )


@role_required(UserLevel.STUDENT)
def show_quiz_result(attempt_id: int) -> Response:
    """Affiche le résultat et la correction d'une tentative soumise.

    Seul l'élève qui a passé la tentative la voit ; une tentative en cours,
    inconnue ou d'un autre élève répond 404. La page n'est jamais mise en
    cache, car elle contient les bonnes réponses. Une réussite au QCM final
    d'un cours dont le certificat est délivré propose « Voir mon
    certificat ».

    Args:
        attempt_id: Identifiant de la tentative, venu de l'adresse.

    Returns:
        La page du résultat.

    Raises:
        werkzeug.exceptions.NotFound: Si la tentative n'est pas visible.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    try:
        result = load_attempt_result(_current_student_id(), attempt_id)
    except QuizAttemptError as err:
        logger.info("Attempt %d result refused", attempt_id)
        raise NotFound() from err
    page = render_template(
        QUIZ_RESULT_TEMPLATE,
        result=result,
        certificate_id=_result_certificate_id(result),
    )
    logger.info("Attempt %d result page displayed", attempt_id)
    return make_response(page, HTTPStatus.OK, QUIZ_NO_STORE_HEADERS)


def _result_certificate_id(result: AttemptResult) -> int | None:
    """Donne le certificat lié à un résultat, s'il existe pour l'élève.

    Seule une réussite au QCM final du cours est liée au certificat du
    cours : un QCM intermédiaire réussi, ou un échec, n'en propose pas. Le
    certificat est celui de l'élève connecté (jamais d'un autre élève).

    Args:
        result: Tentative soumise de l'élève et sa correction.

    Returns:
        L'identifiant du certificat du cours de la tentative, ou None
        si la tentative n'y donne pas droit ou s'il n'est pas (encore)
        délivré.
    """
    attempt = result.attempt
    if attempt["passed"] and attempt["is_final_quiz"]:
        certificate_id = _certificate_ids_by_course(
            _current_student_id()
        ).get(attempt["course_id"])
        logger.debug("Certificate of the result looked up")
    else:
        certificate_id = None
        logger.debug("The result is not linked to a certificate")
    return certificate_id


def _current_student_id() -> int:
    """Donne l'identifiant de l'élève connecté, relu en base par la sécurité.

    `role_required` a déjà vérifié le compte et son niveau : l'identifiant
    ne vient jamais d'un champ de formulaire.

    Returns:
        L'identifiant de l'élève connecté.
    """
    student_id = get_current_user()["id"]
    logger.debug("Current student read")
    return student_id


def _lesson_response(
    lesson_id: int,
    success_message: str | None,
    error: str | None,
    status: HTTPStatus,
) -> Response:
    """Construit la page d'une leçon ouverte, avec un message éventuel.

    Le HTML vient de `render_lesson_html` (assaini, médias servis par leur
    route) ; la réponse n'autorise que les scripts du site (CSP).

    Args:
        lesson_id: Identifiant de la leçon, venu de l'adresse.
        success_message: Confirmation à afficher, ou None.
        error: Motif d'un refus à afficher, ou None.
        status: Code HTTP de la réponse.

    Returns:
        La réponse HTML.

    Raises:
        werkzeug.exceptions.NotFound: Si la leçon n'est pas ouverte.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    student_id = _current_student_id()
    try:
        page = load_lesson_page(student_id, lesson_id, _course_media_url)
    except LessonReadingError as err:
        logger.info("Lesson %d page refused", lesson_id)
        raise NotFound() from err
    rendered = render_template(
        LESSON_TEMPLATE,
        page=page,
        success_message=success_message,
        error=error,
        csrf_field=CSRF_FORM_FIELD,
        csrf_token=get_csrf_token(),
    )
    logger.debug("Lesson page rendered with status %d", status)
    return make_response(rendered, status, _lesson_security_headers())


def _course_media_url(stored_name: str) -> str:
    """Donne l'adresse d'un média de cours, servi après contrôle d'accès.

    Args:
        stored_name: Nom du média sur le disque (`course_assets`).

    Returns:
        L'adresse de la route des médias.
    """
    logger.debug("Course media URL built")
    return url_for(MEDIA_ENDPOINT, stored_name=stored_name)


def _lesson_security_headers() -> dict[str, str]:
    """Construit les en-têtes de sécurité de la page d'une leçon.

    La CSP n'autorise que les scripts du site et ceux de base.html, par
    leur empreinte : un script resté dans le HTML d'une leçon malgré
    l'assainissement ne s'exécuterait pas.

    Returns:
        Les en-têtes CSP et nosniff de la réponse.

    Raises:
        jinja2.TemplateNotFound: Si le gabarit base.html est introuvable.
    """
    script_hashes = "".join(
        f" {script_hash}" for script_hash in base_layout_script_hashes()
    )
    logger.debug("Lesson security headers built")
    return {
        "Content-Security-Policy": LESSON_CONTENT_SECURITY_POLICY.format(
            script_hashes=script_hashes
        ),
        "X-Content-Type-Options": "nosniff",
    }


def _refuse_invalid_lesson_csrf_token(lesson_id: int) -> None:
    """Refuse une validation de leçon dont le jeton anti-CSRF est faux.

    Le refus répond 400 avec la page de la leçon et son motif, le 403
    restant réservé aux rôles ; rien n'est écrit.

    Args:
        lesson_id: Identifiant de la leçon, venu de l'adresse.

    Returns:
        None

    Raises:
        werkzeug.exceptions.HTTPException: Page 400, ou 404 si la leçon
            n'est pas ouverte à l'élève.
    """
    if is_csrf_token_valid(request.form.get(CSRF_FORM_FIELD)):
        logger.debug("Lesson CSRF token accepted")
    else:
        logger.warning("Lesson %d form refused: invalid CSRF token", lesson_id)
        raise HTTPException(
            response=_lesson_response(
                lesson_id,
                None,
                LESSON_COMPLETION_CSRF_ERROR,
                HTTPStatus.BAD_REQUEST,
            )
        )


def _lesson_refusal(err: LessonReadingError, lesson_id: int) -> HTTPException:
    """Traduit le refus d'une validation de leçon en réponse HTTP.

    Une leçon fermée répond 404, sans dire si elle existe ; une écriture
    refusée réaffiche la leçon avec un message, en 500.

    Args:
        err: Refus levé par le service.
        lesson_id: Identifiant de la leçon, venu de l'adresse.

    Returns:
        L'exception HTTP à lever.

    Raises:
        ValueError: Si la raison du refus est inconnue.
    """
    match err.problem:
        case LessonReadingProblem.NOT_FOUND:
            logger.debug("Lesson refusal: not found")
            refusal = NotFound()
        case LessonReadingProblem.STORAGE:
            logger.debug("Lesson refusal: storage error")
            refusal = HTTPException(
                response=_lesson_response(
                    lesson_id,
                    None,
                    LESSON_COMPLETION_STORAGE_ERROR,
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                )
            )
        case _:
            logger.error("Unknown lesson refusal: %s", err.problem)
            raise ValueError(f"Unknown lesson refusal: {err.problem}")
    return refusal


def _next_step_url(step: NextStep) -> str:
    """Donne l'adresse d'une prochaine étape : sa leçon ou son QCM.

    Args:
        step: Prochaine étape d'un cours.

    Returns:
        L'adresse canonique de la leçon ou du QCM.
    """
    if step.step_type == QUIZ_STEP:
        logger.debug("Next step is a quiz")
        url = url_for("qcm", quiz_id=step.quiz_id)
    else:
        logger.debug("Next step is a lesson")
        url = url_for("lecon", lesson_id=step.lesson_id)
    return url


def _next_step_card(step: NextStep) -> dict[str, str]:
    """Prépare une prochaine étape pour le tableau de bord.

    Args:
        step: Prochaine étape d'un cours.

    Returns:
        Son titre (`titre`), son cours (`cours`), son type (`type` : lesson
        ou quiz), son genre (`genre` : bloc, bonus ou remedial) et son
        adresse (`url`).
    """
    logger.debug("Next step card built")
    return {
        "titre": step.title,
        "cours": step.course_title,
        "type": step.step_type,
        "genre": step.lesson_kind or "bloc",
        "url": _next_step_url(step),
    }


def _announce_due_openings_quietly() -> None:
    """Annonce les cours dont la date d'ouverture vient d'être atteinte.

    Sans tâche planifiée, l'avis « nouveau cours » est créé au chargement
    des pages de l'élève. Un échec est journalisé mais n'empêche jamais la
    page de s'afficher : l'annonce sera retentée au prochain chargement.

    Returns:
        None
    """
    try:
        announce_due_openings()
    except AdminActionError:
        logger.exception("Due course openings not announced, page kept")
    else:
        logger.debug("Due course openings checked")


def _refuse_invalid_quiz_csrf_token(quiz_id: int) -> None:
    """Refuse un formulaire du QCM dont le jeton anti-CSRF manque ou est faux.

    Le refus répond 400, le 403 restant réservé aux rôles ; rien n'est
    écrit.

    Args:
        quiz_id: Identifiant du QCM, venu de l'adresse.

    Returns:
        None

    Raises:
        werkzeug.exceptions.HTTPException: Page 400, ou 404 si le QCM n'est
            pas ouvert à l'élève.
    """
    if is_csrf_token_valid(request.form.get(CSRF_FORM_FIELD)):
        logger.debug("Quiz CSRF token accepted")
    else:
        logger.warning("Quiz %d form refused: invalid CSRF token", quiz_id)
        raise HTTPException(
            response=_quiz_page(
                quiz_id, QUIZ_ATTEMPT_CSRF_ERROR, HTTPStatus.BAD_REQUEST
            )
        )


def _refuse_invalid_navigation(
    quiz_id: int, position: int, action: str | None
) -> None:
    """Refuse une action de navigation inconnue, avant toute écriture.

    « Précédent » n'existe pas sur la première question. L'action est
    contrôlée avant l'enregistrement : une requête refusée n'écrit rien.

    Args:
        quiz_id: Identifiant du QCM.
        position: Numéro de la question répondue.
        action: Bouton cliqué : précédent, suivant ou terminer.

    Returns:
        None

    Raises:
        werkzeug.exceptions.HTTPException: Page 400 si l'action est
            inconnue ou sort du QCM par le début.
    """
    if action in (QUIZ_NEXT_ACTION, QUIZ_FINISH_ACTION) or (
        action == QUIZ_PREVIOUS_ACTION and position > FIRST_QUESTION_POSITION
    ):
        logger.debug("Quiz navigation action accepted")
    else:
        logger.warning("Unknown quiz navigation action")
        raise HTTPException(
            response=_quiz_page(
                quiz_id,
                QUIZ_ATTEMPT_INVALID_ANSWER_ERROR,
                HTTPStatus.BAD_REQUEST,
            )
        )


def _navigation_target(quiz_id: int, position: int, action: str) -> str:
    """Donne l'adresse où aller une fois la réponse enregistrée.

    Appelée seulement après l'enregistrement, qui a vérifié que la question
    existe : le numéro est donc petit, et l'adresse voisine se construit
    sans risque (un nombre démesuré ferait échouer `url_for`).

    Args:
        quiz_id: Identifiant du QCM.
        position: Numéro de la question répondue, existante.
        action: Bouton cliqué, déjà validé.

    Returns:
        L'adresse de la question voisine ou du récapitulatif.
    """
    if action == QUIZ_PREVIOUS_ACTION:
        target = url_for(
            "qcm_question", quiz_id=quiz_id, position=position - 1
        )
    elif action == QUIZ_NEXT_ACTION:
        target = url_for(
            "qcm_question", quiz_id=quiz_id, position=position + 1
        )
    else:
        target = url_for("qcm_terminer", quiz_id=quiz_id)
    logger.debug("Quiz navigation target chosen")
    return target


def _answer_refusal(
    err: QuizAttemptError, quiz_id: int, position: int
) -> HTTPException:
    """Traduit le refus d'une réponse en réponse HTTP.

    Une réponse invalide réaffiche la question avec le motif (400) ; les
    autres refus suivent la règle commune de `_quiz_refusal`.

    Args:
        err: Refus levé par le service.
        quiz_id: Identifiant du QCM.
        position: Numéro de la question.

    Returns:
        L'exception HTTP à lever.

    Raises:
        werkzeug.exceptions.HTTPException: Si la question ne peut plus être
            réaffichée (QCM fermé, tentative soumise entre-temps).
    """
    if err.problem is QuizAttemptProblem.INVALID_ANSWER:
        try:
            page = load_question_page(_current_student_id(), quiz_id, position)
        except QuizAttemptError as reload_err:
            logger.info("Refused question could not be shown again")
            raise _quiz_refusal(reload_err, quiz_id) from reload_err
        refusal = HTTPException(
            response=_question_response(
                page,
                QUIZ_ATTEMPT_INVALID_ANSWER_ERROR,
                HTTPStatus.BAD_REQUEST,
            )
        )
        logger.debug("Question shown again with the refusal")
    else:
        refusal = _quiz_refusal(err, quiz_id)
        logger.debug("Answer refusal translated")
    return refusal


def _quiz_refusal(err: QuizAttemptError, quiz_id: int) -> HTTPException:
    """Traduit un refus du service en réponse HTTP pour l'élève.

    Un QCM fermé répond 404 et une tentative absente renvoie vers la
    présentation ; les autres refus réaffichent la présentation avec leur
    motif.

    Args:
        err: Refus levé par le service.
        quiz_id: Identifiant du QCM.

    Returns:
        L'exception HTTP à lever : 404, redirection 303, ou la page du QCM
        avec le motif (400, 409 ou 500).

    Raises:
        ValueError: Si la raison du refus est inconnue.
    """
    match err.problem:
        case QuizAttemptProblem.NOT_FOUND:
            refusal = NotFound()
        case QuizAttemptProblem.NO_ATTEMPT_IN_PROGRESS:
            refusal = HTTPException(
                response=redirect(
                    url_for("qcm", quiz_id=quiz_id), HTTPStatus.SEE_OTHER
                )
            )
        case problem if problem in QUIZ_REFUSAL_PAGES:
            refusal = _quiz_page_refusal(quiz_id, *QUIZ_REFUSAL_PAGES[problem])
        case _:
            logger.error("Unknown quiz refusal: %s", err.problem)
            raise ValueError(f"unknown quiz refusal: {err.problem}")
    logger.debug("Quiz refusal translated: %s", err.problem.name)
    return refusal


def _quiz_page_refusal(
    quiz_id: int, message: str, status: HTTPStatus
) -> HTTPException:
    """Prépare la page du QCM avec un motif, à lever comme exception HTTP.

    La page est celle de la présentation du QCM, qui affiche le motif au
    lieu de la perdre dans une page d'erreur.

    Args:
        quiz_id: Identifiant du QCM.
        message: Motif affiché à l'élève.
        status: Code HTTP de la réponse.

    Returns:
        L'exception HTTP portant la page.
    """
    logger.debug("Quiz page prepared with status %d", status)
    return HTTPException(response=_quiz_page(quiz_id, message, status))


def _load_overview(quiz_id: int) -> QuizOverview:
    """Charge la présentation d'un QCM, ou répond 404 s'il est fermé.

    Un QCM verrouillé, inconnu ou d'un autre groupe donne la même page 404 :
    son existence n'est pas révélée.

    Args:
        quiz_id: Identifiant du QCM.

    Returns:
        La présentation du QCM.

    Raises:
        werkzeug.exceptions.NotFound: Si le QCM n'est pas ouvert à l'élève.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    try:
        overview = load_quiz_overview(_current_student_id(), quiz_id)
    except QuizAttemptError as err:
        logger.info("Quiz %d is not open to the student", quiz_id)
        raise NotFound() from err
    logger.debug("Quiz %d overview ready", quiz_id)
    return overview


def _quiz_page(
    quiz_id: int, error: str | None, status: HTTPStatus
) -> Response:
    """Rend la présentation du QCM, avec un éventuel motif de refus.

    La page n'est jamais mise en cache, comme toutes celles d'une
    tentative.

    Args:
        quiz_id: Identifiant du QCM.
        error: Motif affiché, ou None.
        status: Code HTTP de la réponse.

    Returns:
        La réponse HTTP de la page.

    Raises:
        werkzeug.exceptions.NotFound: Si le QCM n'est pas ouvert à l'élève.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    page = render_template(
        QUIZ_TEMPLATE,
        overview=_load_overview(quiz_id),
        error=error,
        csrf_field=CSRF_FORM_FIELD,
        csrf_token=get_csrf_token(),
    )
    logger.debug("Quiz %d page rendered with status %d", quiz_id, status)
    return make_response(page, status, QUIZ_NO_STORE_HEADERS)


def _question_response(
    page: QuestionPage, error: str | None, status: HTTPStatus
) -> Response:
    """Rend la page d'une question, avec un éventuel motif de refus.

    Les noms des actions de navigation viennent des constantes de la vue,
    pour que le gabarit et la vue ne divergent pas.

    Args:
        page: Question, choix et choix cochés, préparés par le service.
        error: Motif affiché, ou None.
        status: Code HTTP de la réponse.

    Returns:
        La réponse HTTP de la page, jamais mise en cache.
    """
    rendered = render_template(
        QUIZ_QUESTION_TEMPLATE,
        page=page,
        error=error,
        csrf_field=CSRF_FORM_FIELD,
        csrf_token=get_csrf_token(),
        actions={
            "previous": QUIZ_PREVIOUS_ACTION,
            "next": QUIZ_NEXT_ACTION,
            "finish": QUIZ_FINISH_ACTION,
        },
    )
    logger.debug("Question page rendered with status %d", status)
    return make_response(rendered, status, QUIZ_NO_STORE_HEADERS)


ROUTES = (
    ("/tableau-de-bord", "tableau_de_bord", show_dashboard, ["GET"]),
    # anciennes adresses de la lecture d'une leçon : redirections 308 vers
    # les routes canoniques /lecons/<id> (voir redirect_legacy_lesson)
    (
        "/etudiante/lecons/<int:lesson_id>",
        "student_lesson",
        redirect_legacy_lesson,
        ["GET"],
    ),
    (
        "/etudiante/lecons/<int:lesson_id>/terminer",
        "complete_student_lesson",
        redirect_legacy_lesson_completion,
        ["POST"],
    ),
    ("/mes-cours", "mes_cours", show_my_courses, ["GET"]),
    ("/progression", "progression", show_progress, ["GET"]),
    ("/notifications", "notifications", show_notifications, ["GET"]),
    (
        "/notifications/<int:notification_id>/lue",
        "mark_notification_read",
        mark_notification_read,
        ["POST"],
    ),
    ("/certificats", "certificats", show_certificates, ["GET"]),
    (
        "/certificats/<int:certificate_id>/telecharger",
        "certificat_pdf",
        download_certificate,
        ["GET"],
    ),
    ("/assistance", "assistance", show_support, ["GET"]),
    (
        "/assistance",
        "submit_support_ticket",
        submit_support_ticket,
        ["POST"],
    ),
    (
        "/assistance/<int:ticket_id>",
        "assistance_ticket",
        show_support_ticket,
        ["GET"],
    ),
    ("/cours/<int:course_id>", "cours", show_course, ["GET"]),
    ("/lecons/<int:lesson_id>", "lecon", show_lesson, ["GET"]),
    (
        "/lecons/<int:lesson_id>/terminer",
        "submit_lesson_completion",
        submit_lesson_completion,
        ["POST"],
    ),
    ("/qcm/<int:quiz_id>", "qcm", show_quiz, ["GET"]),
    ("/qcm/<int:quiz_id>", "submit_qcm_start", submit_quiz_start, ["POST"]),
    (
        "/qcm/<int:quiz_id>/questions/<int:position>",
        "qcm_question",
        show_quiz_question,
        ["GET"],
    ),
    (
        "/qcm/<int:quiz_id>/questions/<int:position>",
        "submit_qcm_answer",
        submit_quiz_answer,
        ["POST"],
    ),
    (
        "/qcm/<int:quiz_id>/terminer",
        "qcm_terminer",
        show_quiz_submission,
        ["GET"],
    ),
    (
        "/qcm/<int:quiz_id>/terminer",
        "submit_qcm_attempt",
        submit_quiz_attempt,
        ["POST"],
    ),
    (
        "/qcm/tentatives/<int:attempt_id>",
        "qcm_resultat",
        show_quiz_result,
        ["GET"],
    ),
)