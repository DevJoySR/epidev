"""Routes de l'espace administrateur."""

import logging
import sqlite3
from collections import Counter
from collections.abc import Callable
from contextlib import closing
from datetime import datetime, timezone
from http import HTTPStatus
from typing import TypeVar

from flask import (
    abort,
    current_app,
    flash,
    get_flashed_messages,
    make_response,
    render_template,
    session,
    redirect,
    url_for,
    request,
)
from werkzeug.exceptions import HTTPException
from werkzeug.wrappers import Response

from backend.messages import (
    ADMIN_ASSIGNMENT_DONE_MESSAGE,
    ADMIN_ASSIGNMENT_DUPLICATE_ERROR,
    ADMIN_ASSIGNMENT_NOT_FOUND_ERROR,
    ADMIN_SCHEDULE_NOT_FOUND_ERROR,
    ADMIN_SCHEDULE_UPDATED_MESSAGE,
    ADMIN_COURSE_REMOVED_MESSAGE,
    ADMIN_STUDENT_GROUP_CHANGED_MESSAGE,
    ADMIN_STUDENT_GROUP_NOT_FOUND_ERROR,
    ADMIN_STUDENT_GROUP_UNCHANGED_MESSAGE,
    ADMIN_COURSE_NOT_FOUND_ERROR,
    ADMIN_COURSE_DUPLICATED_MESSAGE,
    ADMIN_COURSE_PUBLISHED_MESSAGE,
    ADMIN_COURSE_TITLE_ERROR,
    ADMIN_COURSE_UNPUBLISHED_MESSAGE,
    ADMIN_COURSE_UPDATED_MESSAGE,
    ADMIN_GROUP_CREATED_MESSAGE,
    ADMIN_GROUP_DELETED_MESSAGE,
    ADMIN_GROUP_DUPLICATE_ERROR,
    ADMIN_GROUP_NAME_ERROR,
    ADMIN_GROUP_NOT_EMPTY_ERROR,
    ADMIN_GROUP_NOT_FOUND_ERROR,
    ADMIN_INVALID_FORM_ERROR,
    ADMIN_PASSWORD_RESET_NOT_FOUND_ERROR,
    ADMIN_PASSWORD_RESET_NOT_RESETTABLE_ERROR,
    ADMIN_STORAGE_ERROR,
    ADMIN_TEACHER_ALREADY_ASSIGNED_ERROR,
    ADMIN_TEACHER_ASSIGNED_MESSAGE,
    ADMIN_TEACHER_NOT_ASSIGNED_ERROR,
    ADMIN_TEACHER_NOT_FOUND_ERROR,
    ADMIN_TEACHER_REMOVED_MESSAGE,
    ADMIN_TICKET_ALREADY_ARCHIVED_ERROR,
    ADMIN_TICKET_ARCHIVE_NOT_RESOLVED_ERROR,
    ADMIN_TICKET_ARCHIVED_MESSAGE,
    ADMIN_TICKET_NOT_ARCHIVED_ERROR,
    ADMIN_TICKET_RESTORED_MESSAGE,
    ADMIN_TICKET_NOT_FOUND_ERROR,
    ADMIN_TICKET_REPLIED_MESSAGE,
    ADMIN_TICKET_REPLY_ERROR,
    ADMIN_TICKET_RESOLVED_ERROR,
    ADMIN_TICKET_RESOLVED_MESSAGE,
    LESSON_EDIT_SUCCESS_MESSAGE,
    LESSON_DUPLICATED_MESSAGE,
    LESSON_DUPLICATION_ERROR,
    LESSON_DUPLICATION_PUBLISHED_COURSE_ERROR,
    LESSON_DUPLICATION_STARTED_COURSE_ERROR,
    CSRF_FORM_ERROR,
    QUIZ_IMPORT_CSRF_ERROR,
    QUIZ_IMPORT_TOO_LARGE_ERROR,
    USER_IMPORT_TOO_LARGE_ERROR,
)
from backend.security import (
    CSRF_FORM_FIELD,
    UserLevel,
    base_layout_script_hashes,
    csrf_protected,
    get_csrf_token,
    get_current_user,
    is_csrf_token_valid,
    max_request_bytes,
    role_required,
)
from backend.routes import course_import_page
from backend.routes.certificate_download import (
    build_pdf_response,
    refuse_certificate,
)
from backend.routes.course_import_page import CourseImportSpace
from backend.services.certificates import CertificateError, load_certificate
from backend.services.password_reset import (
    PasswordResetError,
    PasswordResetProblem,
    reset_user_password,
)
from backend.services.administration import (
    MAX_GROUP_NAME_LENGTH,
    MAX_TICKET_REPLY_LENGTH,
    AdminActionError,
    AdminOutcome,
    TicketListState,
    assign_course_to_group,
    assign_teacher_to_group,
    archive_ticket,
    change_student_group,
    count_admin_tickets,
    create_group,
    delete_group,
    list_admin_tickets,
    list_course_openings,
    list_quiz_results,
    list_teacher_assignments,
    parse_ticket_list_state,
    remove_course_from_group,
    remove_teacher_from_group,
    reply_to_ticket,
    resolve_ticket,
    restore_ticket,
    set_course_publication,
    update_course_details,
    update_group_course_schedule,
)
from backend.services.course_import import (
    MAX_HTML_BYTES,
    MAX_IMPORT_REQUEST_BYTES,
    MAX_MEDIA_FILE_BYTES,
)
from backend.services.course_media import load_course_preview
from backend.services.course_duplication import (
    CourseDuplicationStorageError,
    LessonDuplicationOutcome,
    duplicate_course,
    duplicate_lesson,
)
from backend.services.lesson_edit import (
    LessonEditStorageError,
    LessonEditValidationError,
    LessonMediaUpload,
    load_lesson_edit_page,
    update_lesson,
)
from backend.services.quiz_import import (
    MAX_ANSWERS,
    MAX_QUESTIONS,
    MAX_QUIZ_FILE_BYTES,
    MIN_ANSWERS,
    QuizImportConflictError,
    QuizImportFileError,
    QuizImportProblem,
    QuizImportReport,
    QuizImportStorageError,
    import_quiz,
    list_quiz_courses,
)
from backend.services.quiz_preview import (
    list_course_quizzes,
    load_quiz_preview,
)
from backend.services.student_preview import (
    build_preview_courses_page,
    build_preview_dashboard_page,
)
from backend.services.user_import import (
    LEVEL_COLUMN,
    MAX_CSV_DATA_ROWS,
    MAX_CSV_FILE_BYTES,
    REQUIRED_COLUMNS,
    ImportFileProblem,
    UserImportFileError,
    UserImportReport,
    import_users_from_csv,
)
from common.data_query import load_query
from common.data_query import load_query
from common.database import get_connection

logger = logging.getLogger(__name__)
ActionResult = TypeVar("ActionResult")

# Catégories des messages flash, lues par les pages après la redirection.
SUCCESS_CATEGORY = "success"
ERROR_CATEGORY = "error"
COURSES_ENDPOINT = "admin_courses"
USERS_ENDPOINT = "admin_users"
STUDENT_FIELD = "student_public_id"
TICKETS_ENDPOINT = "admin_tickets"
TICKET_DETAIL_ENDPOINT = "admin_ticket_detail"
TEACHER_FIELD = "teacher_public_id"
MAX_USER_SEARCH_LENGTH = 100
MAX_RESULTS_SEARCH_LENGTH = 100
# Statuts de `student_quiz_results`, et valeur du filtre « Tous les statuts ».
PASSED_STATUS = "passed"
FAILED_STATUS = "failed"
IN_PROGRESS_STATUS = "in_progress"
NOT_STARTED_STATUS = "not_started"
ALL_RESULTS = "all"
RESULT_STATUSES = (
    ALL_RESULTS,
    PASSED_STATUS,
    FAILED_STATUS,
    IN_PROGRESS_STATUS,
    NOT_STARTED_STATUS,
)
NOT_FOUND_COURSE = (ERROR_CATEGORY, ADMIN_COURSE_NOT_FOUND_ERROR)
NOT_FOUND_TICKET = (ERROR_CATEGORY, ADMIN_TICKET_NOT_FOUND_ERROR)
INVALID_FORM = (ERROR_CATEGORY, ADMIN_INVALID_FORM_ERROR)
TICKET_CLOSED = (ERROR_CATEGORY, ADMIN_TICKET_RESOLVED_ERROR)
# Message (catégorie et texte) de chaque issue, pour chaque action.
COURSE_UPDATE_MESSAGES = {
    AdminOutcome.DONE: (SUCCESS_CATEGORY, ADMIN_COURSE_UPDATED_MESSAGE),
    AdminOutcome.INVALID: (ERROR_CATEGORY, ADMIN_COURSE_TITLE_ERROR),
    AdminOutcome.NOT_FOUND: NOT_FOUND_COURSE,
}
COURSE_TOGGLE_MESSAGES = {
    AdminOutcome.PUBLISHED: (SUCCESS_CATEGORY, ADMIN_COURSE_PUBLISHED_MESSAGE),
    AdminOutcome.UNPUBLISHED: (
        SUCCESS_CATEGORY,
        ADMIN_COURSE_UNPUBLISHED_MESSAGE,
    ),
    AdminOutcome.NOT_FOUND: NOT_FOUND_COURSE,
    AdminOutcome.INVALID: INVALID_FORM,
}
GROUP_CREATION_MESSAGES = {
    AdminOutcome.DONE: (SUCCESS_CATEGORY, ADMIN_GROUP_CREATED_MESSAGE),
    AdminOutcome.INVALID: (
        ERROR_CATEGORY,
        ADMIN_GROUP_NAME_ERROR.format(max_length=MAX_GROUP_NAME_LENGTH),
    ),
    AdminOutcome.DUPLICATE: (ERROR_CATEGORY, ADMIN_GROUP_DUPLICATE_ERROR),
}
# la copie inconnue (NOT_FOUND) n'a pas de message : elle répond 404
LESSON_DUPLICATION_MESSAGES = {
    LessonDuplicationOutcome.DONE: (
        SUCCESS_CATEGORY, LESSON_DUPLICATED_MESSAGE
    ),
    LessonDuplicationOutcome.SPECIAL_LESSON: (
        ERROR_CATEGORY, LESSON_DUPLICATION_ERROR
    ),
    LessonDuplicationOutcome.PUBLISHED_COURSE: (
        ERROR_CATEGORY, LESSON_DUPLICATION_PUBLISHED_COURSE_ERROR
    ),
    LessonDuplicationOutcome.STARTED_COURSE: (
        ERROR_CATEGORY, LESSON_DUPLICATION_STARTED_COURSE_ERROR
    ),
}
GROUP_DELETION_MESSAGES = {
    AdminOutcome.DONE: (SUCCESS_CATEGORY, ADMIN_GROUP_DELETED_MESSAGE),
    AdminOutcome.NOT_FOUND: (ERROR_CATEGORY, ADMIN_GROUP_NOT_FOUND_ERROR),
}
COURSE_ASSIGNMENT_MESSAGES = {
    AdminOutcome.DONE: (SUCCESS_CATEGORY, ADMIN_ASSIGNMENT_DONE_MESSAGE),
    AdminOutcome.INVALID: INVALID_FORM,
    AdminOutcome.NOT_FOUND: (ERROR_CATEGORY, ADMIN_ASSIGNMENT_NOT_FOUND_ERROR),
    AdminOutcome.DUPLICATE: (ERROR_CATEGORY, ADMIN_ASSIGNMENT_DUPLICATE_ERROR),
}
COURSE_SCHEDULE_MESSAGES = {
    AdminOutcome.DONE: (SUCCESS_CATEGORY, ADMIN_SCHEDULE_UPDATED_MESSAGE),
    AdminOutcome.INVALID: INVALID_FORM,
    AdminOutcome.NOT_FOUND: (ERROR_CATEGORY, ADMIN_SCHEDULE_NOT_FOUND_ERROR),
}
STUDENT_GROUP_MESSAGES = {
    AdminOutcome.DONE: (SUCCESS_CATEGORY, ADMIN_STUDENT_GROUP_CHANGED_MESSAGE),
    AdminOutcome.UNCHANGED: (
        SUCCESS_CATEGORY,
        ADMIN_STUDENT_GROUP_UNCHANGED_MESSAGE,
    ),
    AdminOutcome.INVALID: INVALID_FORM,
    AdminOutcome.NOT_FOUND: (
        ERROR_CATEGORY,
        ADMIN_STUDENT_GROUP_NOT_FOUND_ERROR,
    ),
}
COURSE_REMOVAL_MESSAGES = {
    AdminOutcome.DONE: (SUCCESS_CATEGORY, ADMIN_COURSE_REMOVED_MESSAGE),
    AdminOutcome.INVALID: INVALID_FORM,
    AdminOutcome.NOT_FOUND: (ERROR_CATEGORY, ADMIN_SCHEDULE_NOT_FOUND_ERROR),
}
TEACHER_ASSIGNMENT_MESSAGES = {
    AdminOutcome.DONE: (SUCCESS_CATEGORY, ADMIN_TEACHER_ASSIGNED_MESSAGE),
    AdminOutcome.INVALID: INVALID_FORM,
    AdminOutcome.NOT_FOUND: (ERROR_CATEGORY, ADMIN_TEACHER_NOT_FOUND_ERROR),
    AdminOutcome.DUPLICATE: (
        ERROR_CATEGORY,
        ADMIN_TEACHER_ALREADY_ASSIGNED_ERROR,
    ),
}
TEACHER_REMOVAL_MESSAGES = {
    AdminOutcome.DONE: (SUCCESS_CATEGORY, ADMIN_TEACHER_REMOVED_MESSAGE),
    AdminOutcome.INVALID: INVALID_FORM,
    AdminOutcome.NOT_FOUND: (ERROR_CATEGORY, ADMIN_TEACHER_NOT_FOUND_ERROR),
    AdminOutcome.NOT_ASSIGNED: (
        ERROR_CATEGORY,
        ADMIN_TEACHER_NOT_ASSIGNED_ERROR,
    ),
}
TICKET_REPLY_MESSAGES = {
    AdminOutcome.DONE: (SUCCESS_CATEGORY, ADMIN_TICKET_REPLIED_MESSAGE),
    AdminOutcome.INVALID: (
        ERROR_CATEGORY,
        ADMIN_TICKET_REPLY_ERROR.format(max_length=MAX_TICKET_REPLY_LENGTH),
    ),
    AdminOutcome.NOT_FOUND: NOT_FOUND_TICKET,
    AdminOutcome.CLOSED: TICKET_CLOSED,
}
TICKET_RESOLUTION_MESSAGES = {
    AdminOutcome.DONE: (SUCCESS_CATEGORY, ADMIN_TICKET_RESOLVED_MESSAGE),
    AdminOutcome.NOT_FOUND: NOT_FOUND_TICKET,
    AdminOutcome.CLOSED: TICKET_CLOSED,
}
TICKET_ARCHIVE_MESSAGES = {
    AdminOutcome.DONE: (SUCCESS_CATEGORY, ADMIN_TICKET_ARCHIVED_MESSAGE),
    AdminOutcome.NOT_FOUND: NOT_FOUND_TICKET,
    AdminOutcome.NOT_RESOLVED: (
        ERROR_CATEGORY,
        ADMIN_TICKET_ARCHIVE_NOT_RESOLVED_ERROR,
    ),
    AdminOutcome.ALREADY_ARCHIVED: (
        ERROR_CATEGORY,
        ADMIN_TICKET_ALREADY_ARCHIVED_ERROR,
    ),
}
TICKET_RESTORE_MESSAGES = {
    AdminOutcome.DONE: (SUCCESS_CATEGORY, ADMIN_TICKET_RESTORED_MESSAGE),
    AdminOutcome.NOT_FOUND: NOT_FOUND_TICKET,
    AdminOutcome.NOT_ARCHIVED: (
        ERROR_CATEGORY,
        ADMIN_TICKET_NOT_ARCHIVED_ERROR,
    ),
}
USER_IMPORT_TEMPLATE = "admin/import_utilisateurs.html"
USER_IMPORT_FILE_FIELD = "csv_file"
# Réinitialisation du mot de passe : le compte est désigné par son
# identifiant public, jamais par son e-mail ni son identifiant interne.
PASSWORD_RESET_FIELD = "user_public_id"
PASSWORD_RESET_TEMPLATE = "admin/mot_de_passe_reinitialise.html"
PASSWORD_RESET_ERRORS = {
    PasswordResetProblem.INVALID: ADMIN_INVALID_FORM_ERROR,
    PasswordResetProblem.NOT_FOUND: ADMIN_PASSWORD_RESET_NOT_FOUND_ERROR,
    PasswordResetProblem.NOT_RESETTABLE: (
        ADMIN_PASSWORD_RESET_NOT_RESETTABLE_ERROR
    ),
    PasswordResetProblem.STORAGE: ADMIN_STORAGE_ERROR,
}
# Corps maximal d'une requête d'import : le fichier et l'enveloppe multipart.
USER_IMPORT_MAX_REQUEST_BYTES = MAX_CSV_FILE_BYTES + 64 * 1024
# Le bilan contient des mots de passe temporaires : ni cache ni historique.
NO_STORE_HEADERS = {"Cache-Control": "no-store", "Pragma": "no-cache"}
COURSE_PREVIEW_TEMPLATE = "admin/apercu_cours.html"
LESSON_EDIT_TEMPLATE = "admin/modifier_lecon.html"
MEDIA_ENDPOINT = "course_media"
LESSON_EDIT_MEDIA_FIELD = "media_files"
LESSON_EDIT_MAX_REQUEST_BYTES = MAX_IMPORT_REQUEST_BYTES
# Le contenu HTML d'une leçon est un champ de texte : il peut peser jusqu'à
# `MAX_HTML_BYTES` comme à l'import, alors que Werkzeug refuse un champ de
# plus de 500 000 octets. La marge couvre le titre et l'enveloppe.
LESSON_EDIT_MAX_FIELD_BYTES = MAX_HTML_BYTES + 64 * 1024
QUIZ_IMPORT_TEMPLATE = "admin/import_qcm.html"
QUIZ_PREVIEW_TEMPLATE = "admin/apercu_qcm.html"
QUIZ_FILE_FIELD = "quiz_file"
QUIZ_COURSE_FIELD = "course_id"
# Corps maximal d'une requête d'import de QCM : le fichier et l'enveloppe.
QUIZ_IMPORT_MAX_REQUEST_BYTES = MAX_QUIZ_FILE_BYTES + 64 * 1024
# Aperçu d'un cours importé : en plus de l'assainissement, le navigateur
# n'exécute aucun script en ligne ni venu d'ailleurs, et ne charge aucun
# objet ni cadre (défense en profondeur).
PREVIEW_SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; object-src 'none'; "
        "frame-src 'none'; base-uri 'none'; form-action 'self'"
    ),
    "X-Content-Type-Options": "nosniff",
}
QUIZ_PREVIEW_CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'{script_hashes}; "
    "object-src 'none'; frame-src 'none'; base-uri 'none'; "
    "form-action 'self'"
)
ADMIN_DASHBOARD_LIST_LIMIT = 5
ADMIN_DASHBOARD_MONTH_FORMAT = "%Y-%m"


@role_required(UserLevel.ADMIN)
def admin_dashboard():
    """Affiche les indicateurs récents et le profil actuel de l'administrateur.

    Les indicateurs et l'activité sont relus dans la base à chaque requête.

    Returns:
        La page du tableau de bord avec les données actualisées.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    administrator = get_current_user()
    if administrator is None:
        abort(HTTPStatus.FORBIDDEN)
    else:
        dashboard_data = _load_admin_dashboard_data()
        logger.info("Admin dashboard displayed with current database data")
        return render_template(
            "admin/dashboard.html",
            **dashboard_data,
            admin_name=administrator["first_name"],
        )


@role_required(UserLevel.ADMIN)
def show_student_preview_dashboard():
    """Affiche le tableau de bord d'un élève fictif, en lecture seule.

    La page réutilise le gabarit de l'élève avec des données inventées : ni
    la base ni le compte de l'administrateur ne sont lus, et sa session ne
    change pas.

    Returns:
        La page du tableau de bord de l'élève, en mode aperçu.
    """
    logger.info("Student preview dashboard displayed")
    return render_template(
        "tableau_de_bord.html", preview=True, **build_preview_dashboard_page()
    )


@role_required(UserLevel.ADMIN)
def show_student_preview_courses():
    """Affiche « Mes cours » d'un élève fictif, en lecture seule.

    Trois cours inventés (non commencé, en cours, terminé) montrent les trois
    états de la page ; aucune action n'est active.

    Returns:
        La page « Mes cours » de l'élève, en mode aperçu.
    """
    logger.info("Student preview courses displayed")
    return render_template(
        "mes_cours.html", preview=True, **build_preview_courses_page()
    )


def _load_admin_dashboard_data() -> dict:
    """Relit les indicateurs et les listes récentes de l'administration.

    Les requêtes utilisent la base configurée et un mois UTC recalculé à
    chaque affichage pour que les compteurs évoluent avec les données.

    Returns:
        Les statistiques, élèves, résultats et tickets récents.

    Raises:
        sqlite3.Error: Si une lecture échoue.
    """
    current_month = datetime.now(timezone.utc).strftime(
        ADMIN_DASHBOARD_MONTH_FORMAT
    )
    list_parameters = {"limit": ADMIN_DASHBOARD_LIST_LIMIT}
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        summary = connection.execute(
            load_query("dashboard/get_dashboard_summary"),
            {"month": current_month},
        ).fetchone()
        platform_statistics = connection.execute(
            load_query("dashboard/get_admin_dashboard_statistics")
        ).fetchone()
        quiz_outcomes = connection.execute(
            load_query("dashboard/get_admin_quiz_outcomes")
        ).fetchone()
        quiz_score_bands = connection.execute(
            load_query("dashboard/list_admin_quiz_score_bands")
        ).fetchall()
        learners = connection.execute(
            load_query("dashboard/list_recent_learners"),
            list_parameters,
        ).fetchall()
        recent_results = connection.execute(
            load_query("dashboard/list_recent_submissions"),
            list_parameters,
        ).fetchall()
        recent_tickets = connection.execute(
            load_query("dashboard/list_recent_tickets"),
            list_parameters,
        ).fetchall()
        lesson_progress = connection.execute(
            load_query("dashboard/list_group_lesson_progress")
        ).fetchall()
    dashboard_data = {
        "stats": {
            "learners": summary["student_count"],
            "all_users": platform_statistics["user_count"],
            "teachers": platform_statistics["teacher_count"],
            "administrators": platform_statistics["admin_count"],
            "active_courses": summary["active_course_count"],
            "total_courses": platform_statistics["course_count"],
            "draft_courses": platform_statistics["draft_course_count"],
            "groups": platform_statistics["group_count"],
            "completed_quizzes": summary["completed_quiz_count"],
            "active_tickets": summary["active_ticket_count"],
        },
        "quiz_outcomes": _build_quiz_outcome_chart(quiz_outcomes),
        "quiz_score_bands": _build_quiz_score_chart(quiz_score_bands),
        "learners": learners,
        "recent_results": recent_results,
        "recent_tickets": recent_tickets,
        "lesson_progress": lesson_progress,
    }
    logger.debug("Admin dashboard database data loaded")
    return dashboard_data


def _build_quiz_outcome_chart(outcomes: sqlite3.Row) -> dict[str, int]:
    """Construit les pourcentages du graphique réussite/échec des QCM.

    Les tentatives en cours sont exclues par la requête ; un tableau vide
    produit des pourcentages à zéro.

    Args:
        outcomes: Comptes des tentatives soumises lus en base.

    Returns:
        Les comptes et parts arrondies à afficher dans le graphique.
    """
    submitted_count = outcomes["submitted_count"]
    if submitted_count:
        passed_percent = round(100 * outcomes["passed_count"] / submitted_count)
        failed_percent = 100 - passed_percent
    else:
        passed_percent = 0
        failed_percent = 0
    chart = {
        "submitted_count": submitted_count,
        "passed_count": outcomes["passed_count"],
        "failed_count": outcomes["failed_count"],
        "passed_percent": passed_percent,
        "failed_percent": failed_percent,
    }
    logger.debug("Quiz outcome chart data prepared")
    return chart


def _build_quiz_score_chart(
    score_bands: list[sqlite3.Row],
) -> list[dict[str, int | str]]:
    """Prépare les barres de distribution des notes soumises.

    Chaque barre est rapportée au nombre maximal de tentatives d'une tranche,
    sans normaliser les nombres affichés.

    Args:
        score_bands: Comptes des tranches lus en base.

    Returns:
        Tranches avec compte et largeur relative pour le rendu HTML.
    """
    highest_count = max(
        (band["attempt_count"] for band in score_bands), default=0
    )
    chart = [
        {
            "label": band["label"],
            "count": band["attempt_count"],
            "width_percent": (
                round(100 * band["attempt_count"] / highest_count)
                if highest_count
                else 0
            ),
        }
        for band in score_bands
    ]
    logger.debug("Quiz score chart data prepared: %d band(s)", len(chart))
    return chart


@role_required(UserLevel.ADMIN)
def admin_courses():
    """Affiche les cours et les groupes."""

    connection = get_connection(current_app.config["DATABASE"])

    try:
        stats = connection.execute("""
            SELECT
                (SELECT COUNT(*) FROM courses) AS courses,
                (SELECT COUNT(*) FROM courses
                 WHERE is_published = 1) AS published,
                (SELECT COUNT(*) FROM user_groups) AS groups,
                (SELECT COUNT(*) FROM users
                 WHERE level = 0) AS learners
        """).fetchone()

        courses = connection.execute("""
            SELECT
                c.id,
                c.title,
                c.category,
                c.description,
                c.is_published,

                (SELECT COUNT(*)
                 FROM lessons l
                 WHERE l.course_id = c.id) AS lesson_count,

                (SELECT COUNT(*)
                 FROM quizzes q
                 WHERE q.course_id = c.id) AS quiz_count,

                (SELECT COUNT(*)
                 FROM group_courses gc
                 WHERE gc.course_id = c.id) AS group_count

            FROM courses c
            ORDER BY c.created_at DESC, c.id DESC
        """).fetchall()

        groups = connection.execute("""
            SELECT
                g.id,
                g.name,

                (SELECT COUNT(*)
                 FROM users u
                 WHERE u.group_id = g.id
                   AND u.level = 0) AS learner_count,

                (SELECT COUNT(*)
                 FROM group_courses gc
                 WHERE gc.group_id = g.id) AS course_count

            FROM user_groups g
            ORDER BY g.name
        """).fetchall()
        openings = list_course_openings()

        teachers, teacher_groups = list_teacher_assignments()

        return render_template(
            "admin/gestion_cours.html",
            stats=stats,
            courses=courses,
            groups=groups,
            openings=openings,
            teachers=teachers,
            teacher_groups=teacher_groups,
            admin_name=session.get("user_first_name", "Administrateur"),
            **_flashed_feedback(),
        )

    finally:
        connection.close()


@role_required(UserLevel.ADMIN)
@csrf_protected
def admin_update_course(course_id: int) -> Response:
    """Modifie le titre, la catégorie et la description d'un cours.

    Le formulaire vient de « Cours & groupes » ; le résultat y est affiché
    par un message flash, jamais par l'adresse.

    Args:
        course_id: Identifiant du cours, venu de l'adresse.

    Returns:
        Une redirection vers « Cours & groupes ».

    Raises:
        werkzeug.exceptions.HTTPException: Redirection avec un message
            d'erreur si la base refuse l'écriture.
    """
    outcome = _perform(
        url_for(COURSES_ENDPOINT),
        update_course_details,
        course_id,
        request.form.get("title", ""),
        request.form.get("category", ""),
        request.form.get("description", ""),
    )
    logger.info("Course update answered: %s", outcome.name)
    return _flash_outcome(outcome, COURSE_UPDATE_MESSAGES, COURSES_ENDPOINT)


@role_required(UserLevel.ADMIN)
@csrf_protected
def admin_toggle_course(course_id: int) -> Response:
    """Publie ou dépublie un cours selon l'action demandée.

    Un cours dépublié redevient un brouillon invisible des élèves ; leurs
    tentatives et leur progression sont conservées.

    Args:
        course_id: Identifiant du cours, venu de l'adresse.

    Returns:
        Une redirection vers « Cours & groupes ».

    Raises:
        werkzeug.exceptions.HTTPException: Redirection avec un message
            d'erreur si la base refuse l'écriture.
    """
    publication_value = request.form.get("is_published")
    if publication_value in {"0", "1"}:
        outcome = _perform(
            url_for(COURSES_ENDPOINT),
            set_course_publication,
            course_id,
            publication_value == "1",
        )
    else:
        outcome = AdminOutcome.INVALID
    logger.info("Course publication answered: %s", outcome.name)
    return _flash_outcome(outcome, COURSE_TOGGLE_MESSAGES, COURSES_ENDPOINT)


@role_required(UserLevel.ADMIN)
@csrf_protected
def admin_create_group() -> Response:
    """Crée un groupe au nom unique.

    Le nom est obligatoire et limité à MAX_GROUP_NAME_LENGTH caractères.

    Returns:
        Une redirection vers « Cours & groupes ».

    Raises:
        werkzeug.exceptions.HTTPException: Redirection avec un message
            d'erreur si la base refuse l'écriture.
    """
    outcome = _perform(
        url_for(COURSES_ENDPOINT), create_group, request.form.get("name", "")
    )
    logger.info("Group creation answered: %s", outcome.name)
    return _flash_outcome(outcome, GROUP_CREATION_MESSAGES, COURSES_ENDPOINT)


@role_required(UserLevel.ADMIN)
@csrf_protected
def admin_delete_group(group_id: int) -> Response:
    """Supprime un groupe vide ; refuse tant qu'il a des élèves.

    Le refus affiche le nombre d'élèves à changer de groupe d'abord ; rien
    n'est alors modifié. Un groupe vide perd ses professeurs et ses cours
    dans la même transaction que sa suppression.

    Args:
        group_id: Identifiant du groupe, venu de l'adresse.

    Returns:
        Une redirection vers « Cours & groupes ».

    Raises:
        werkzeug.exceptions.HTTPException: Redirection avec un message
            d'erreur si la base refuse l'écriture.
    """
    deletion = _perform(url_for(COURSES_ENDPOINT), delete_group, group_id)
    logger.info("Group deletion answered: %s", deletion.outcome.name)
    if deletion.outcome is AdminOutcome.NOT_EMPTY:
        flash(
            ADMIN_GROUP_NOT_EMPTY_ERROR.format(count=deletion.student_count),
            ERROR_CATEGORY,
        )
        response = redirect(url_for(COURSES_ENDPOINT))
    else:
        response = _flash_outcome(
            deletion.outcome, GROUP_DELETION_MESSAGES, COURSES_ENDPOINT
        )
    return response


@role_required(UserLevel.ADMIN)
@csrf_protected
def admin_assign_course() -> Response:
    """Associe un cours à un groupe, avec une date d'ouverture facultative.

    Les identifiants et la date (heure de Paris) du formulaire sont
    contrôlés par le service : un identifiant malformé, inconnu ou déjà
    associé, ou une date invalide, est refusé.

    Returns:
        Une redirection vers « Cours & groupes ».

    Raises:
        werkzeug.exceptions.HTTPException: Redirection avec un message
            d'erreur si la base refuse l'écriture.
    """
    outcome = _perform(
        url_for(COURSES_ENDPOINT),
        assign_course_to_group,
        request.form.get("group_id"),
        request.form.get("course_id"),
        request.form.get("available_at"),
    )
    logger.info("Course assignment answered: %s", outcome.name)
    return _flash_outcome(
        outcome, COURSE_ASSIGNMENT_MESSAGES, COURSES_ENDPOINT
    )


@role_required(UserLevel.ADMIN)
@csrf_protected
def admin_update_course_schedule() -> Response:
    """Modifie l'horaire d'ouverture d'un cours pour un groupe.

    Seul l'administrateur peut changer cette association ; le service valide
    les identifiants et écrit les notifications dans la même transaction.

    Returns:
        Une redirection vers « Cours & groupes ».

    Raises:
        werkzeug.exceptions.HTTPException: Redirection avec un message
            d'erreur si la base refuse l'écriture.
    """
    outcome = _perform(
        url_for(COURSES_ENDPOINT),
        update_group_course_schedule,
        request.form.get("group_id"),
        request.form.get("course_id"),
        request.form.get("available_at"),
    )
    logger.info("Course schedule update answered: %s", outcome.name)
    return _flash_outcome(
        outcome, COURSE_SCHEDULE_MESSAGES, COURSES_ENDPOINT
    )


@role_required(UserLevel.ADMIN)
@csrf_protected
def admin_assign_teacher() -> Response:
    """Attribue un groupe à un professeur, désigné par son identifiant public.

    C'est le seul moyen de donner un groupe à un professeur : il ne voit
    que les groupes attribués par l'administrateur.

    Returns:
        Une redirection vers « Cours & groupes ».

    Raises:
        werkzeug.exceptions.HTTPException: Redirection avec un message
            d'erreur si la base refuse l'écriture.
    """
    outcome = _perform(
        url_for(COURSES_ENDPOINT),
        assign_teacher_to_group,
        request.form.get(TEACHER_FIELD),
        request.form.get("group_id"),
    )
    logger.info("Teacher assignment answered: %s", outcome.name)
    return _flash_outcome(
        outcome, TEACHER_ASSIGNMENT_MESSAGES, COURSES_ENDPOINT
    )


@role_required(UserLevel.ADMIN)
@csrf_protected
def admin_remove_teacher() -> Response:
    """Retire un groupe à un professeur.

    Le professeur ne voit plus ce groupe ; ses élèves et leurs résultats
    ne changent pas.

    Returns:
        Une redirection vers « Cours & groupes ».

    Raises:
        werkzeug.exceptions.HTTPException: Redirection avec un message
            d'erreur si la base refuse l'écriture.
    """
    outcome = _perform(
        url_for(COURSES_ENDPOINT),
        remove_teacher_from_group,
        request.form.get(TEACHER_FIELD),
        request.form.get("group_id"),
    )
    logger.info("Teacher removal answered: %s", outcome.name)
    return _flash_outcome(outcome, TEACHER_REMOVAL_MESSAGES, COURSES_ENDPOINT)


@role_required(UserLevel.ADMIN)
@csrf_protected
def admin_remove_course_from_group() -> Response:
    """Retire un cours d'un groupe.

    Seule l'association est supprimée : les tentatives, la progression et
    les notes des élèves restent en base.

    Returns:
        Une redirection vers « Cours & groupes ».

    Raises:
        werkzeug.exceptions.HTTPException: Redirection avec un message
            d'erreur si la base refuse l'écriture.
    """
    outcome = _perform(
        url_for(COURSES_ENDPOINT),
        remove_course_from_group,
        request.form.get("group_id"),
        request.form.get("course_id"),
    )
    logger.info("Course removal from group answered: %s", outcome.name)
    return _flash_outcome(outcome, COURSE_REMOVAL_MESSAGES, COURSES_ENDPOINT)


@role_required(UserLevel.ADMIN)
@csrf_protected
def admin_change_student_group() -> Response:
    """Place un élève, désigné par son identifiant public, dans un groupe.

    Ses tentatives, sa progression et ses notes ne changent pas.

    Returns:
        Une redirection vers « Utilisateurs ».

    Raises:
        werkzeug.exceptions.HTTPException: Redirection avec un message
            d'erreur si la base refuse l'écriture.
    """
    outcome = _perform(
        url_for(USERS_ENDPOINT),
        change_student_group,
        request.form.get(STUDENT_FIELD),
        request.form.get("group_id"),
    )
    logger.info("Student group change answered: %s", outcome.name)
    return _flash_outcome(outcome, STUDENT_GROUP_MESSAGES, USERS_ENDPOINT)


def _perform(
    fallback_url: str, action: Callable[..., ActionResult], *args: object
) -> ActionResult:
    """Exécute une action du service, ou revient sur la page en cas d'erreur.

    Une écriture refusée par la base est annulée par le service ; la page
    est réaffichée avec le message d'erreur d'enregistrement.

    Args:
        fallback_url: Adresse où revenir si la base refuse l'écriture.
        action: Fonction du service à appeler.
        *args: Arguments de l'action.

    Returns:
        L'issue de l'action.

    Raises:
        werkzeug.exceptions.HTTPException: Redirection vers `fallback_url`
            avec le message d'erreur d'enregistrement.
    """
    try:
        outcome = action(*args)
    except AdminActionError as err:
        logger.error("Admin action could not be stored")
        flash(ADMIN_STORAGE_ERROR, ERROR_CATEGORY)
        raise HTTPException(response=redirect(fallback_url)) from err
    logger.debug("Admin action performed: %s", action.__name__)
    return outcome


def _flash_outcome(
    outcome: AdminOutcome,
    outcome_messages: dict[AdminOutcome, tuple[str, str]],
    endpoint: str,
    **values: object,
) -> Response:
    """Affiche le message de l'issue par flash, puis redirige.

    Le message ne passe jamais par l'adresse : un lien piégé ne peut pas
    faire afficher un faux message sur une page d'administration.

    Args:
        outcome: Issue de l'action.
        outcome_messages: Catégorie et texte du message de chaque issue.
        endpoint: Page où revenir.
        **values: Valeurs de l'adresse de cette page.

    Returns:
        Une redirection vers la page.

    Raises:
        ValueError: Si l'issue n'a pas de message prévu pour cette action.
    """
    if outcome in outcome_messages:
        category, message = outcome_messages[outcome]
        flash(message, category)
        logger.debug("Admin outcome flashed: %s", outcome.name)
    else:
        logger.error("No message for the admin outcome %s", outcome.name)
        raise ValueError(f"Issue sans message : {outcome.name}")
    return redirect(url_for(endpoint, **values))


def _flashed_feedback() -> dict[str, str | None]:
    """Lit les messages flash de la page : dernier succès et dernière erreur.

    Les gabarits de Louann affichent les variables `success` et `error` :
    elles viennent maintenant de la session, plus de l'adresse.

    Returns:
        Les variables `success` et `error` du gabarit (None si absentes).
    """
    feedback: dict[str, str | None] = {
        SUCCESS_CATEGORY: None,
        ERROR_CATEGORY: None,
    }
    for category, message in get_flashed_messages(with_categories=True):
        if category in feedback:
            feedback[category] = message
        else:
            logger.warning("Flashed message with an unknown category ignored")
    logger.debug("Flashed feedback read")
    return feedback


@role_required(UserLevel.ADMIN)
def admin_users():
    """Affiche les utilisateurs enregistrés dans la base de données."""

    # recherche bornée : SQLite refuse un motif LIKE de plus de 50 000
    # octets (erreur 500 sinon)
    search = request.args.get("q", "").strip()[:MAX_USER_SEARCH_LENGTH]
    connection = get_connection(current_app.config["DATABASE"])

    try:
        users = connection.execute("""
            SELECT
                u.id,
                u.first_name,
                u.last_name,
                u.email,
                u.must_change_password,
                u.public_id,
                u.level,
                u.group_id,
                g.name AS group_name
            FROM users u
            LEFT JOIN user_groups g ON g.id = u.group_id
            WHERE u.level IN (0, 1)
              AND (
                    u.first_name LIKE ?
                    OR u.last_name LIKE ?
                    OR u.email LIKE ?
                    OR COALESCE(g.name, '') LIKE ?
              )
            ORDER BY u.last_name COLLATE NOCASE,
                     u.first_name COLLATE NOCASE
        """, (
            f"%{search}%",
            f"%{search}%",
            f"%{search}%",
            f"%{search}%",
        )).fetchall()

        stats = connection.execute("""
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN level = 0 THEN 1 ELSE 0 END) AS learners,
                SUM(CASE WHEN level = 1 THEN 1 ELSE 0 END) AS teachers
            FROM users
            WHERE level IN (0, 1)
        """).fetchone()

        groups = connection.execute(
            load_query("groups/list_groups")
        ).fetchall()

        return render_template(
            "admin/utilisateurs.html",
            users=users,
            stats=stats,
            groups=groups,
            search=search,
            admin_name=session.get("user_first_name", "Administrateur"),
            **_flashed_feedback(),
        )

    finally:
        connection.close()


@role_required(UserLevel.ADMIN)
@csrf_protected
def admin_reset_user_password() -> Response:
    """Réinitialise le mot de passe d'un étudiant ou d'un professeur.

    Le compte reçoit un mot de passe temporaire aléatoire et doit le
    remplacer à sa prochaine connexion (SCRUM-12). Ce mot de passe est
    affiché une seule fois, dans la réponse de ce POST : il ne passe ni par
    l'adresse, ni par un message flash (stocké dans le cookie de session),
    ni par un journal, et la réponse n'est jamais mise en cache. Un refus
    (compte inconnu, administrateur, base en panne) revient sur la liste
    avec un message ; rien n'a été modifié.

    Returns:
        La page du mot de passe temporaire (200), ou une redirection vers la
        liste des utilisateurs en cas de refus.
    """
    try:
        reset = reset_user_password(request.form.get(PASSWORD_RESET_FIELD))
    except PasswordResetError as err:
        logger.warning("Password reset refused: %s", err.problem.name)
        flash(PASSWORD_RESET_ERRORS[err.problem], ERROR_CATEGORY)
        response = redirect(url_for(USERS_ENDPOINT))
    else:
        page = render_template(
            PASSWORD_RESET_TEMPLATE,
            reset=reset,
            admin_name=session.get("user_first_name", "Administrateur"),
        )
        response = make_response(page, HTTPStatus.OK, NO_STORE_HEADERS)
        logger.info("Password reset page displayed")
    return response


@role_required(UserLevel.ADMIN)
def admin_download_certificate(certificate_id: int) -> Response:
    """Télécharge le PDF du certificat de n'importe quel élève.

    Seul l'administrateur peut lire un certificat sans en être le titulaire
    (voir `certificates/get_certificate_by_id`). La requête ne modifie rien.

    Args:
        certificate_id: Identifiant du certificat, venu de l'adresse.

    Returns:
        Le PDF, en pièce jointe.

    Raises:
        werkzeug.exceptions.HTTPException: 404 si le certificat n'existe
            pas, 500 si la base ou le PDF échoue.
    """
    try:
        download = load_certificate(certificate_id)
    except CertificateError as err:
        logger.warning(
            "Admin certificate download refused: %s", err.problem.name
        )
        raise refuse_certificate(err) from err
    logger.info("Certificate PDF downloaded by an administrator")
    return build_pdf_response(download)


@role_required(UserLevel.ADMIN)
def show_user_import_form() -> str:
    """Affiche le formulaire d'import CSV des utilisateurs, sans bilan.

    La page rappelle le format attendu du fichier. Les comptes ne se
    créent que par cet import : il n'y a pas d'inscription publique.

    Returns:
        La page d'import.
    """
    logger.info("User import form displayed")
    return _render_user_import_page(report=None, error=None)


@role_required(UserLevel.ADMIN)
def submit_user_import() -> Response:
    """Importe le fichier CSV envoyé et affiche le bilan ligne par ligne.

    La taille puis le jeton anti-CSRF sont vérifiés avant de lire le
    fichier. Le bilan affiche une seule fois le mot de passe temporaire de
    chaque compte créé : la réponse n'est donc jamais mise en cache.

    Returns:
        La page avec le bilan (200), ou avec l'erreur du fichier (400, ou
        413 s'il est trop volumineux).

    Raises:
        werkzeug.exceptions.HTTPException: Réponse d'erreur, si le fichier
            est refusé en entier ou si le jeton CSRF manque ou est faux.
        sqlite3.Error: Si la base ne peut pas être lue ou écrite.
    """
    _refuse_oversized_user_import()
    _refuse_invalid_user_import_csrf_token()
    file_name, file_content = _read_uploaded_csv()
    try:
        report = import_users_from_csv(file_name, file_content)
    except UserImportFileError as err:
        logger.warning("User import refused: %s", err.problem.name)
        abort(_user_import_error_response(err))
    page = _render_user_import_page(report=report, error=None)
    logger.info("User import report displayed")
    return make_response(page, HTTPStatus.OK, NO_STORE_HEADERS)


def _refuse_oversized_user_import() -> None:
    """Refuse un import annoncé trop gros, puis borne la lecture du corps.

    Une requête annoncée trop grosse est refusée avant d'être lue ; la
    limite posée sur la requête protège aussi d'un envoi sans taille
    annoncée.

    Returns:
        None

    Raises:
        werkzeug.exceptions.HTTPException: Page 413 si la requête dépasse
            la taille autorisée.
    """
    if (request.content_length or 0) > USER_IMPORT_MAX_REQUEST_BYTES:
        logger.warning("User import refused: request too large")
        abort(_user_import_error_response(UserImportFileError(
            ImportFileProblem.TOO_LARGE,
            USER_IMPORT_TOO_LARGE_ERROR.format(
                max_kilobytes=MAX_CSV_FILE_BYTES // 1024
            ),
        )))
    else:
        request.max_content_length = USER_IMPORT_MAX_REQUEST_BYTES
        logger.debug("User import request size accepted")


def _refuse_invalid_user_import_csrf_token() -> None:
    """Refuse l'import si le jeton anti-CSRF du formulaire manque ou est faux.

    Le refus répond 400 avec la page d'import et son message ; le fichier
    n'est pas lu et aucun compte n'est créé.

    Returns:
        None

    Raises:
        werkzeug.exceptions.HTTPException: Page 400 si le jeton est
            invalide.
    """
    if is_csrf_token_valid(request.form.get(CSRF_FORM_FIELD)):
        logger.debug("User import CSRF token accepted")
    else:
        logger.warning("User import refused: invalid CSRF token")
        page = _render_user_import_page(report=None, error=CSRF_FORM_ERROR)
        abort(make_response(page, HTTPStatus.BAD_REQUEST, NO_STORE_HEADERS))


def _read_uploaded_csv() -> tuple[str, bytes]:
    """Lit le fichier envoyé, dont la taille a déjà été bornée.

    Un octet de plus que la limite est lu, pour que le service détecte un
    fichier trop gros.

    Returns:
        Le nom du fichier (vide si aucun fichier) et son contenu.
    """
    uploaded_file = request.files.get(USER_IMPORT_FILE_FIELD)
    if uploaded_file is None:
        logger.debug("No file in the user import form")
        file_name, file_content = "", b""
    else:
        file_name = uploaded_file.filename or ""
        file_content = uploaded_file.read(MAX_CSV_FILE_BYTES + 1)
        logger.debug("User import file received")
    return file_name, file_content


def _user_import_error_response(error: UserImportFileError) -> Response:
    """Construit la page d'erreur d'un fichier d'import refusé.

    Args:
        error: Erreur du fichier, avec sa raison et son message.

    Returns:
        La page d'import avec le message, et le code HTTP adapté.

    Raises:
        ValueError: Si la raison du refus est inconnue.
    """
    match error.problem:
        case ImportFileProblem.TOO_LARGE:
            status = HTTPStatus.REQUEST_ENTITY_TOO_LARGE
        case (
            ImportFileProblem.MISSING_FILE
            | ImportFileProblem.NOT_CSV
            | ImportFileProblem.EMPTY
            | ImportFileProblem.NOT_UTF8
            | ImportFileProblem.MALFORMED
            | ImportFileProblem.BAD_HEADER
            | ImportFileProblem.NO_ROWS
            | ImportFileProblem.TOO_MANY_ROWS
        ):
            status = HTTPStatus.BAD_REQUEST
        case _:
            logger.error("Unknown user import problem: %r", error.problem)
            raise ValueError(f"Raison de refus inconnue : {error.problem!r}")
    logger.debug("User import error answered with status %d", status)
    page = _render_user_import_page(report=None, error=error.message)
    return make_response(page, status, NO_STORE_HEADERS)


def _render_user_import_page(
    report: UserImportReport | None, error: str | None
) -> str:
    """Rend la page d'import avec le format attendu, le bilan ou l'erreur.

    Args:
        report: Bilan de l'import, ou None avant tout envoi.
        error: Message d'erreur du fichier, ou None.

    Returns:
        Le HTML de la page.
    """
    logger.debug("User import page rendered")
    return render_template(
        USER_IMPORT_TEMPLATE,
        report=report,
        error=error,
        required_columns=REQUIRED_COLUMNS,
        level_column=LEVEL_COLUMN,
        max_rows=MAX_CSV_DATA_ROWS,
        max_kilobytes=MAX_CSV_FILE_BYTES // 1024,
        admin_name=session.get("user_first_name", "Administrateur"),
    )


@role_required(UserLevel.ADMIN)
def show_course_import_form() -> Response:
    """Affiche le formulaire d'import d'un cours HTML et de ses médias.

    La page, commune avec l'espace professeur (`course_import_page`), propose
    tous les groupes : l'administrateur importe pour tous.

    Returns:
        La page d'import, sans bilan.

    Raises:
        sqlite3.Error: Si les groupes ne peuvent pas être lus.
    """
    logger.info("Admin course import form requested")
    return course_import_page.show_course_import_form(CourseImportSpace.ADMIN)


@role_required(UserLevel.ADMIN)
def submit_course_import() -> Response:
    """Importe le cours envoyé et affiche le bilan de chaque fichier.

    Taille, jeton anti-CSRF et droits sur les groupes sont contrôlés par la
    page commune (`course_import_page`) puis par le service. Le cours est
    créé en brouillon, sans notification.

    Returns:
        La page avec le bilan : 201 si le cours est créé, 400 s'il est
        refusé.

    Raises:
        werkzeug.exceptions.HTTPException: Page 400 (jeton CSRF invalide),
            403, 413 (envoi trop gros) ou 500 (écriture impossible).
        sqlite3.Error: Si la page ne peut pas relire les groupes.
    """
    logger.info("Admin course import submitted")
    return course_import_page.submit_course_import(CourseImportSpace.ADMIN)


@role_required(UserLevel.ADMIN)
def show_course_preview(course_id: int) -> Response:
    """Affiche un cours, brouillon compris, avec ses leçons et ses médias.

    Le HTML des leçons est assaini une seconde fois à l'affichage et la
    page interdit tout script en ligne (en-tête Content-Security-Policy).

    Args:
        course_id: Identifiant du cours, venu de l'adresse.

    Returns:
        La page d'aperçu.

    Raises:
        werkzeug.exceptions.NotFound: Si le cours n'existe pas.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    preview = load_course_preview(
        course_id,
        lambda stored_name: url_for(MEDIA_ENDPOINT, stored_name=stored_name),
    )
    if preview is None:
        logger.info("Preview of unknown course %d", course_id)
        abort(HTTPStatus.NOT_FOUND)
    else:
        page = render_template(
            COURSE_PREVIEW_TEMPLATE,
            preview=preview,
            quizzes=list_course_quizzes(course_id),
            lesson_only_id=None,
            admin_name=session.get("user_first_name", "Administrateur"),
            **_flashed_feedback(),
        )
    logger.info("Course %d preview displayed", course_id)
    return make_response(page, HTTPStatus.OK, PREVIEW_SECURITY_HEADERS)


@role_required(UserLevel.ADMIN)
def show_lesson_preview(lesson_id: int) -> Response:
    """Affiche séparément une leçon assainie avec ses médias du cours.

    La lecture passe par le même aperçu sécurisé que le cours complet.

    Args:
        lesson_id: Identifiant de la leçon demandé.

    Returns:
        La page d'aperçu centrée sur la leçon.

    Raises:
        werkzeug.exceptions.NotFound: Si la leçon ou son cours n'existe pas.
        sqlite3.Error: Si les données ne peuvent pas être lues.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        lesson = connection.execute(
            load_query("lessons/get_lesson_by_id"), {"id": lesson_id}
        ).fetchone()
    if lesson is None:
        logger.info("Preview requested for an unknown lesson")
        abort(HTTPStatus.NOT_FOUND)
    else:
        preview = load_course_preview(
            lesson["course_id"],
            lambda stored_name: url_for(
                MEDIA_ENDPOINT, stored_name=stored_name
            ),
        )
    if preview is None:
        logger.info("Lesson preview course not found")
        abort(HTTPStatus.NOT_FOUND)
    else:
        page = render_template(
            COURSE_PREVIEW_TEMPLATE,
            preview=preview,
            quizzes=list_course_quizzes(lesson["course_id"]),
            lesson_only_id=lesson_id,
            admin_name=session.get("user_first_name", "Administrateur"),
        )
    logger.info("Lesson %d preview displayed", lesson_id)
    return make_response(page, HTTPStatus.OK, PREVIEW_SECURITY_HEADERS)


@role_required(UserLevel.ADMIN)
@csrf_protected
def admin_duplicate_course(course_id: int) -> Response:
    """Crée une copie brouillon d'un cours et de son contenu pédagogique.

    La copie ne récupère ni les groupes, ni les progressions ni les résultats.

    Args:
        course_id: Identifiant du cours source.

    Returns:
        Une redirection vers l'aperçu du cours copié.

    Raises:
        werkzeug.exceptions.NotFound: Si le cours source est inconnu.
    """
    try:
        copied_course_id = duplicate_course(course_id)
    except CourseDuplicationStorageError:
        logger.error("Course duplication failed")
        flash(ADMIN_STORAGE_ERROR, ERROR_CATEGORY)
        return redirect(url_for(COURSES_ENDPOINT), HTTPStatus.SEE_OTHER)
    if copied_course_id is None:
        logger.info("Unknown course duplication requested")
        abort(HTTPStatus.NOT_FOUND)
    else:
        flash(ADMIN_COURSE_DUPLICATED_MESSAGE, SUCCESS_CATEGORY)
        response = redirect(
            url_for("admin_course_preview", course_id=copied_course_id),
            HTTPStatus.SEE_OTHER,
        )
    logger.info("Course %d duplicated", course_id)
    return response


@role_required(UserLevel.ADMIN)
@csrf_protected
def admin_duplicate_lesson(lesson_id: int) -> Response:
    """Copie une leçon normale après son bloc, dans un cours en brouillon.

    Un refus du service (cours publié ou commencé, leçon spéciale) est
    affiché dans l'aperçu du cours ; rien n'est alors écrit.

    Args:
        lesson_id: Identifiant de la leçon source.

    Returns:
        Une redirection vers l'aperçu de son cours.

    Raises:
        werkzeug.exceptions.NotFound: Si la leçon est inconnue.
    """
    try:
        duplication = duplicate_lesson(lesson_id)
    except CourseDuplicationStorageError:
        logger.error("Lesson duplication failed")
        flash(ADMIN_STORAGE_ERROR, ERROR_CATEGORY)
        return redirect(url_for(COURSES_ENDPOINT), HTTPStatus.SEE_OTHER)
    if duplication.outcome in LESSON_DUPLICATION_MESSAGES:
        category, message = LESSON_DUPLICATION_MESSAGES[duplication.outcome]
        flash(message, category)
        response = redirect(
            url_for(
                "admin_course_preview", course_id=duplication.course_id
            ),
            HTTPStatus.SEE_OTHER,
        )
    else:
        logger.info("Unknown lesson duplication requested")
        abort(HTTPStatus.NOT_FOUND)
    logger.info(
        "Lesson %d duplication answered: %s",
        lesson_id,
        duplication.outcome.name,
    )
    return response


@role_required(UserLevel.ADMIN)
def show_lesson_edit_form(lesson_id: int) -> Response:
    """Affiche le formulaire d'édition avec les valeurs actuelles.

    Les champs sont chargés depuis la base et la page ne s'ouvre qu'à
    l'administrateur.

    Args:
        lesson_id: Identifiant de la leçon demandé.

    Returns:
        Le formulaire d'édition ou une page 404.

    Raises:
        werkzeug.exceptions.NotFound: Si la leçon n'existe pas.
        sqlite3.Error: Si les données du formulaire ne peuvent pas être lues.
    """
    edit_page = load_lesson_edit_page(lesson_id)
    if edit_page is None:
        logger.info("Edit form requested for unknown lesson")
        abort(HTTPStatus.NOT_FOUND)
    else:
        feedback = _flashed_feedback()
        page = render_template(
            LESSON_EDIT_TEMPLATE,
            lesson=edit_page.lesson,
            assets=edit_page.assets,
            csrf_token=get_csrf_token(),
            success=feedback[SUCCESS_CATEGORY],
            error=feedback[ERROR_CATEGORY],
            admin_name=session.get("user_first_name", "Administrateur"),
        )
    logger.info("Lesson %d edit form displayed", lesson_id)
    return make_response(page, HTTPStatus.OK, PREVIEW_SECURITY_HEADERS)


@role_required(UserLevel.ADMIN)
@max_request_bytes(
    LESSON_EDIT_MAX_REQUEST_BYTES, field_bytes=LESSON_EDIT_MAX_FIELD_BYTES
)
@csrf_protected
def submit_lesson_edit(lesson_id: int) -> Response:
    """Enregistre le contenu modifié et les nouveaux médias validés.

    La taille de l'envoi (limite posée avant que le jeton CSRF ne lise le
    formulaire) et le jeton sont vérifiés avant la lecture des fichiers. Les
    remplacements de noms de médias existants sont refusés.

    Args:
        lesson_id: Identifiant de la leçon à modifier.

    Returns:
        Une redirection vers le formulaire ou l'aperçu du cours.

    Raises:
        werkzeug.exceptions.HTTPException: 400 pour un jeton invalide, 404
            si la leçon n'existe pas, 413 si l'envoi dépasse la limite.
    """
    media_uploads = _read_lesson_edit_media()
    try:
        course_id = update_lesson(
            lesson_id,
            request.form.get("title", ""),
            request.form.get("html_content", ""),
            media_uploads,
        )
    except LessonEditValidationError as err:
        flash(str(err), ERROR_CATEGORY)
        logger.info("Lesson edit refused by validation")
        return redirect(url_for("admin_edit_lesson", lesson_id=lesson_id))
    except LessonEditStorageError:
        flash(ADMIN_STORAGE_ERROR, ERROR_CATEGORY)
        logger.error("Lesson edit could not be stored")
        return redirect(url_for("admin_edit_lesson", lesson_id=lesson_id))
    if course_id is None:
        logger.info("Update requested for unknown lesson")
        abort(HTTPStatus.NOT_FOUND)
    else:
        flash(LESSON_EDIT_SUCCESS_MESSAGE, SUCCESS_CATEGORY)
        response = redirect(
            url_for("admin_course_preview", course_id=course_id)
        )
    logger.info("Lesson %d update submitted", lesson_id)
    return response


def _read_lesson_edit_media() -> list[LessonMediaUpload]:
    """Lit les fichiers média joints au formulaire d'édition.

    Les fichiers vides non sélectionnés sont ignorés ; les fichiers
    sélectionnés sont limités en lecture pour éviter de les charger sans fin.

    Returns:
        Les médias envoyés avec leur nom d'origine et leur contenu.
    """
    uploads = []
    for uploaded_file in request.files.getlist(LESSON_EDIT_MEDIA_FIELD):
        if uploaded_file.filename:
            uploads.append(
                LessonMediaUpload(
                    uploaded_file.filename,
                    uploaded_file.stream.read(MAX_MEDIA_FILE_BYTES + 1),
                )
            )
        else:
            logger.debug("Empty lesson media input ignored")
    logger.debug("Lesson edit media received: %d", len(uploads))
    return uploads


@role_required(UserLevel.ADMIN)
def show_quiz_import_form() -> Response:
    """Affiche le formulaire d'import d'un QCM (fichier JSON).

    Le formulaire propose les cours en brouillon, seuls à pouvoir recevoir
    un QCM, et porte le jeton anti-CSRF de la session.

    Returns:
        La page d'import, sans bilan.

    Raises:
        sqlite3.Error: Si les cours ne peuvent pas être lus.
    """
    logger.info("Quiz import form displayed")
    return _quiz_import_response(None, None, HTTPStatus.OK)


@role_required(UserLevel.ADMIN)
def submit_quiz_import() -> Response:
    """Importe le QCM envoyé et affiche le bilan, avec ses erreurs situées.

    La taille de l'envoi et le jeton anti-CSRF sont vérifiés avant tout
    traitement du fichier. Le cours choisi est relu et contrôlé par le
    service : il doit exister et n'avoir été commencé par aucun élève.

    Returns:
        La page avec le bilan : 201 si le QCM est créé, 400 s'il est
        refusé.

    Raises:
        werkzeug.exceptions.HTTPException: Page 400 (fichier illisible ou
            jeton CSRF invalide), 409 (cours commencé pendant l'import), 413
            (fichier trop gros) ou 500 (écriture refusée), rien n'est créé.
        sqlite3.Error: Si la page ne peut pas relire les cours.
    """
    _refuse_oversized_quiz_import()
    _refuse_invalid_quiz_csrf_token()
    file_name, file_content = _read_quiz_file()
    try:
        report = import_quiz(
            request.form.get(QUIZ_COURSE_FIELD, ""), file_name, file_content
        )
    except QuizImportFileError as err:
        logger.warning("Quiz import refused: %s", err.problem.name)
        raise HTTPException(
            response=_quiz_import_response(
                None, err.message, _quiz_file_error_status(err.problem)
            )
        ) from err
    except QuizImportStorageError as err:
        logger.error("Quiz import could not be stored")
        raise HTTPException(
            response=_quiz_import_response(
                None, err.message, _quiz_storage_error_status(err)
            )
        ) from err
    status = HTTPStatus.CREATED if report.quiz_id else HTTPStatus.BAD_REQUEST
    logger.info("Quiz import report displayed with status %d", status)
    return _quiz_import_response(report, None, status)


def _quiz_storage_error_status(error: QuizImportStorageError) -> HTTPStatus:
    """Choisit le statut d'un import de QCM refusé à l'écriture.

    Un élève qui commence le cours pendant l'import est un conflit (409),
    pas une panne : rien n'est créé et l'administrateur sait pourquoi.

    Args:
        error: Erreur levée par le service d'import.

    Returns:
        409 pour un conflit, 500 pour un autre refus de la base.
    """
    if isinstance(error, QuizImportConflictError):
        status = HTTPStatus.CONFLICT
    else:
        status = HTTPStatus.INTERNAL_SERVER_ERROR
    logger.debug("Quiz import storage error status: %d", status)
    return status


@role_required(UserLevel.ADMIN)
def show_quiz_preview(quiz_id: int) -> Response:
    """Affiche un QCM importé, ses questions et ses bonnes réponses.

    Réservé à l'administrateur (403 pour un autre rôle) : c'est la seule
    page qui montre les bonnes réponses. Elle n'est jamais mise en cache,
    et sa CSP n'autorise que le script du mode sombre de base.html.

    Args:
        quiz_id: Identifiant du QCM, venu de l'adresse.

    Returns:
        La page d'aperçu du QCM.

    Raises:
        werkzeug.exceptions.NotFound: Si le QCM n'existe pas.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    preview = load_quiz_preview(quiz_id)
    if preview is None:
        logger.info("Preview of unknown quiz %d", quiz_id)
        abort(HTTPStatus.NOT_FOUND)
    else:
        page = render_template(
            QUIZ_PREVIEW_TEMPLATE,
            preview=preview,
            admin_name=session.get("user_first_name", "Administrateur"),
        )
    logger.info("Quiz %d preview displayed", quiz_id)
    return make_response(
        page, HTTPStatus.OK, _quiz_preview_security_headers()
    )


def _quiz_preview_security_headers() -> dict[str, str]:
    """Construit les en-têtes de sécurité de l'aperçu d'un QCM.

    La CSP n'autorise que les scripts du site et ceux de base.html, par
    leur empreinte : le mode sombre fonctionne sans 'unsafe-inline', et un
    script injecté resterait bloqué. La page n'est jamais mise en cache.

    Returns:
        Les en-têtes CSP, nosniff et no-store de la réponse.

    Raises:
        jinja2.TemplateNotFound: Si le gabarit base.html est introuvable.
    """
    script_hashes = "".join(
        f" {script_hash}" for script_hash in base_layout_script_hashes()
    )
    logger.debug("Quiz preview security headers built")
    return {
        "Content-Security-Policy": QUIZ_PREVIEW_CONTENT_SECURITY_POLICY.format(
            script_hashes=script_hashes
        ),
        "X-Content-Type-Options": "nosniff",
        **NO_STORE_HEADERS,
    }


def _refuse_oversized_quiz_import() -> None:
    """Refuse un envoi de QCM trop gros avant de le lire, et borne sa lecture.

    Une taille annoncée trop grande est refusée tout de suite ; pour un
    envoi sans taille annoncée, la limite posée sur la requête arrête la
    lecture au-delà du maximum.

    Returns:
        None

    Raises:
        werkzeug.exceptions.HTTPException: Page 413 si la taille annoncée
            dépasse la limite.
    """
    if (request.content_length or 0) > QUIZ_IMPORT_MAX_REQUEST_BYTES:
        logger.warning("Quiz import refused: request too large")
        abort(
            _quiz_import_response(
                None,
                QUIZ_IMPORT_TOO_LARGE_ERROR.format(
                    max_kilobytes=MAX_QUIZ_FILE_BYTES // 1024
                ),
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            )
        )
    else:
        request.max_content_length = QUIZ_IMPORT_MAX_REQUEST_BYTES


def _refuse_invalid_quiz_csrf_token() -> None:
    """Refuse l'envoi du QCM si le jeton anti-CSRF est absent ou faux.

    Le jeton est celui de la session, placé dans un champ caché du
    formulaire ; un refus répond 400, le 403 restant réservé aux rôles.

    Returns:
        None

    Raises:
        werkzeug.exceptions.HTTPException: Page 400 ; rien n'est lu ni
            écrit.
    """
    if is_csrf_token_valid(request.form.get(CSRF_FORM_FIELD)):
        logger.debug("Quiz import CSRF token accepted")
    else:
        logger.warning("Quiz import refused: invalid CSRF token")
        abort(
            _quiz_import_response(
                None, QUIZ_IMPORT_CSRF_ERROR, HTTPStatus.BAD_REQUEST
            )
        )


def _read_quiz_file() -> tuple[str, bytes]:
    """Lit le fichier du QCM envoyé, sans dépasser sa taille maximale.

    Un octet de plus que la limite est lu, pour que le service détecte un
    fichier trop gros. Un champ de fichier absent ou vide donne un nom vide.

    Returns:
        Le nom du fichier (vide si aucun fichier) et son contenu.
    """
    uploaded_file = request.files.get(QUIZ_FILE_FIELD)
    if uploaded_file is None or not uploaded_file.filename:
        logger.debug("No file in the quiz import form")
        file_name, file_content = "", b""
    else:
        file_name = uploaded_file.filename
        file_content = uploaded_file.read(MAX_QUIZ_FILE_BYTES + 1)
    return file_name, file_content


def _quiz_file_error_status(problem: QuizImportProblem) -> int:
    """Donne le code HTTP d'un fichier de QCM refusé en entier.

    Un fichier trop gros répond 413 ; tout autre refus (format, encodage,
    JSON invalide) répond 400.

    Args:
        problem: Raison du refus.

    Returns:
        Le code HTTP.

    Raises:
        ValueError: Si la raison du refus est inconnue.
    """
    match problem:
        case QuizImportProblem.TOO_LARGE:
            status = HTTPStatus.REQUEST_ENTITY_TOO_LARGE
        case (
            QuizImportProblem.MISSING_FILE
            | QuizImportProblem.NOT_JSON
            | QuizImportProblem.EMPTY
            | QuizImportProblem.NOT_UTF8
            | QuizImportProblem.INVALID_JSON
            | QuizImportProblem.TOO_DEEP
            | QuizImportProblem.DUPLICATE_KEY
            | QuizImportProblem.NOT_A_NUMBER
            | QuizImportProblem.NUMBER_TOO_LONG
            | QuizImportProblem.LONE_SURROGATE
            | QuizImportProblem.NOT_OBJECT
        ):
            status = HTTPStatus.BAD_REQUEST
        case _:
            logger.error("Unknown quiz import problem: %r", problem)
            raise ValueError(f"Raison de refus inconnue : {problem!r}")
    logger.debug("Quiz file error answered with status %d", status)
    return status


def _quiz_import_response(
    report: QuizImportReport | None, error: str | None, status: int
) -> Response:
    """Construit la page d'import de QCM avec le bilan ou l'erreur.

    La page porte toujours le formulaire, avec le jeton anti-CSRF et les
    cours en brouillon, pour corriger puis renvoyer le fichier.

    Args:
        report: Bilan de l'import, ou None.
        error: Message d'erreur du fichier entier, ou None.
        status: Code HTTP de la réponse.

    Returns:
        La réponse HTTP.

    Raises:
        sqlite3.Error: Si les cours ne peuvent pas être lus.
    """
    page = render_template(
        QUIZ_IMPORT_TEMPLATE,
        report=report,
        error=error,
        courses=list_quiz_courses(),
        selected_course=request.form.get(QUIZ_COURSE_FIELD, ""),
        csrf_token=get_csrf_token(),
        csrf_field=CSRF_FORM_FIELD,
        limits={
            "file_kilobytes": MAX_QUIZ_FILE_BYTES // 1024,
            "questions": MAX_QUESTIONS,
            "min_answers": MIN_ANSWERS,
            "max_answers": MAX_ANSWERS,
        },
        admin_name=session.get("user_first_name", "Administrateur"),
    )
    logger.debug("Quiz import page rendered with status %d", status)
    return make_response(page, status)


@role_required(UserLevel.ADMIN)
def admin_learning_content():
    """Affiche la page de gestion des leçons et des QCM."""

    connection = get_connection(current_app.config["DATABASE"])

    try:
        courses = connection.execute("""
            SELECT
                c.id,
                c.title,
                c.category,

                (SELECT COUNT(*)
                 FROM lessons l
                 WHERE l.course_id = c.id) AS lesson_count,

                (SELECT COUNT(*)
                 FROM quizzes q
                 WHERE q.course_id = c.id) AS quiz_count

            FROM courses c
            ORDER BY c.title COLLATE NOCASE
        """).fetchall()

        stats = connection.execute("""
            SELECT
                (SELECT COUNT(*) FROM lessons) AS total_lessons,
                (SELECT COUNT(*) FROM quizzes) AS total_quizzes,
                (SELECT COUNT(*) FROM questions) AS total_questions
        """).fetchone()

        return render_template(
            "admin/lecons_qcm.html",
            courses=courses,
            stats=stats,
            admin_name=session.get(
                "user_first_name",
                "Administrateur"
            ),
            **_flashed_feedback(),
        )

    finally:
        connection.close()

@role_required(UserLevel.ADMIN)
def admin_results() -> str:
    """Affiche le statut et le meilleur score de chaque élève à chaque QCM.

    Les lignes viennent de `results/list_results` (vue
    `student_quiz_results`) : « Réussi » dès qu'une tentative soumise est
    réussie, score = meilleur score soumis. Le filtre de statut et les
    compteurs sont calculés ici, à partir des lignes lues.

    Returns:
        La page « Notes et résultats ».

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    selected_status = request.args.get("status", ALL_RESULTS)
    if selected_status not in RESULT_STATUSES:
        logger.debug("Unknown result status filter, all results shown")
        selected_status = ALL_RESULTS
    else:
        logger.debug("Result status filter applied")
    # recherche bornée, comme celle des utilisateurs (motif LIKE de SQLite)
    search = request.args.get("q", "").strip()[:MAX_RESULTS_SEARCH_LENGTH]
    rows = list_quiz_results(search or None)
    status_counts = Counter(row["status"] for row in rows)
    stats = {
        "total_results": len(rows),
        "passed": status_counts[PASSED_STATUS],
        "failed": status_counts[FAILED_STATUS],
        "in_progress": status_counts[IN_PROGRESS_STATUS],
    }
    results = [
        row
        for row in rows
        if selected_status == ALL_RESULTS or row["status"] == selected_status
    ]
    logger.info("Admin results displayed: %d", len(results))
    return render_template(
        "admin/notes_resultats.html",
        results=results,
        stats=stats,
        admin_name=session.get("user_first_name", "Administrateur"),
        selected_status=selected_status,
        search=search,
    )


@role_required(UserLevel.ADMIN)
def admin_tickets():
    """Affiche les tickets envoyés par les élèves et les professeurs.

    La liste se filtre par statut (`status`) et par recherche (`q` : référence,
    sujet ou demandeur) ; les compteurs de chaque statut suivent la recherche.

    Returns:
        La page des tickets.
    """
    state = _ticket_list_state()
    tickets = list_admin_tickets(state)
    counts = count_admin_tickets(state)
    logger.info("Admin tickets displayed: %d", len(tickets))
    return render_template(
        "admin/tickets.html",
        tickets=tickets,
        counts=counts,
        list_state=state,
        **_flashed_feedback(),
    )


@role_required(UserLevel.ADMIN)
def admin_ticket_detail(ticket_id):
    """Affiche les messages d'un ticket.

    L'adresse peut porter le filtre et la recherche de la liste d'où l'on
    vient : le retour à la liste et les actions les gardent.

    Args:
        ticket_id: Identifiant du ticket, venu de l'adresse.

    Returns:
        La page du ticket, ou une redirection vers la liste s'il n'existe pas.
    """
    state = _ticket_list_state()
    connection = get_connection(current_app.config["DATABASE"])

    try:
        ticket = connection.execute(
            load_query("tickets/get_ticket_by_id"), {"id": ticket_id}
        ).fetchone()

        if ticket is None:
            flash(ADMIN_TICKET_NOT_FOUND_ERROR, ERROR_CATEGORY)
            return redirect(
                url_for(TICKETS_ENDPOINT, **state.as_arguments())
            )

        messages = connection.execute(
            load_query("tickets/list_ticket_messages_by_ticket"),
            {"ticket_id": ticket_id},
        ).fetchall()

        return render_template(
            "admin/ticket_detail.html",
            ticket=ticket,
            messages=messages,
            list_state=state,
            **_flashed_feedback(),
        )

    finally:
        connection.close()


@role_required(UserLevel.ADMIN)
@csrf_protected
def admin_reply_ticket(ticket_id: int) -> Response:
    """Enregistre la réponse de l'administrateur et notifie l'auteur.

    L'auteur du message est l'administrateur connecté, relu en base ; la
    réponse et la notification sont écrites dans une même transaction.

    Args:
        ticket_id: Identifiant du ticket, venu de l'adresse.

    Returns:
        Une redirection vers le détail du ticket, ou vers la liste s'il
        n'existe pas.

    Raises:
        werkzeug.exceptions.HTTPException: Redirection avec un message
            d'erreur si la base refuse l'écriture.
    """
    state = _ticket_list_state()
    outcome = _perform(
        url_for(
            TICKET_DETAIL_ENDPOINT, ticket_id=ticket_id, **state.as_arguments()
        ),
        reply_to_ticket,
        ticket_id,
        get_current_user()["id"],
        request.form.get("message", ""),
    )
    logger.info("Ticket reply answered: %s", outcome.name)
    return _flash_ticket_outcome(
        outcome, TICKET_REPLY_MESSAGES, ticket_id, state
    )


@role_required(UserLevel.ADMIN)
@csrf_protected
def admin_resolve_ticket(ticket_id: int) -> Response:
    """Marque un ticket comme résolu.

    Un ticket déjà résolu garde sa date de résolution.

    Args:
        ticket_id: Identifiant du ticket, venu de l'adresse.

    Returns:
        Une redirection vers le détail du ticket, ou vers la liste s'il
        n'existe pas.

    Raises:
        werkzeug.exceptions.HTTPException: Redirection avec un message
            d'erreur si la base refuse l'écriture.
    """
    state = _ticket_list_state()
    outcome = _perform(
        url_for(
            TICKET_DETAIL_ENDPOINT, ticket_id=ticket_id, **state.as_arguments()
        ),
        resolve_ticket,
        ticket_id,
    )
    logger.info("Ticket resolution answered: %s", outcome.name)
    return _flash_ticket_outcome(
        outcome, TICKET_RESOLUTION_MESSAGES, ticket_id, state
    )


@role_required(UserLevel.ADMIN)
@csrf_protected
def admin_archive_ticket(ticket_id: int) -> Response:
    """Archive un ticket résolu, en conservant son historique.

    L'archivage est une action distincte de la résolution et n'efface
    aucune donnée.

    Args:
        ticket_id: Identifiant du ticket, venu de l'adresse.

    Returns:
        Une redirection vers le détail du ticket ou la liste s'il n'existe pas.

    Raises:
        werkzeug.exceptions.HTTPException: Redirection avec un message
            d'erreur si la base refuse l'écriture.
    """
    state = _ticket_list_state()
    outcome = _perform(
        url_for(
            TICKET_DETAIL_ENDPOINT, ticket_id=ticket_id, **state.as_arguments()
        ),
        archive_ticket,
        ticket_id,
    )
    logger.info("Ticket archive answered: %s", outcome.name)
    return _flash_ticket_outcome(
        outcome, TICKET_ARCHIVE_MESSAGES, ticket_id, state
    )


@role_required(UserLevel.ADMIN)
@csrf_protected
def admin_restore_ticket(ticket_id: int) -> Response:
    """Restaure un ticket archivé parmi les tickets résolus (US27).

    Seul l'archivage est défait : statut, dates, auteur et messages restent
    tels quels, rien n'est supprimé.

    Args:
        ticket_id: Identifiant du ticket, venu de l'adresse.

    Returns:
        Une redirection vers le détail du ticket ou la liste s'il n'existe pas.

    Raises:
        werkzeug.exceptions.HTTPException: Redirection avec un message
            d'erreur si la base refuse l'écriture.
    """
    state = _ticket_list_state()
    outcome = _perform(
        url_for(
            TICKET_DETAIL_ENDPOINT, ticket_id=ticket_id, **state.as_arguments()
        ),
        restore_ticket,
        ticket_id,
    )
    logger.info("Ticket restore answered: %s", outcome.name)
    return _flash_ticket_outcome(
        outcome, TICKET_RESTORE_MESSAGES, ticket_id, state
    )


def _ticket_list_state() -> TicketListState:
    """Lit le filtre et la recherche de la liste des tickets dans l'adresse.

    Les mêmes arguments `status` et `q` portent l'état de la liste jusqu'au
    détail d'un ticket et à ses actions (dans l'adresse du formulaire).

    Returns:
        L'état de la liste, borné et validé.
    """
    state = parse_ticket_list_state(
        request.args.get("status"), request.args.get("q")
    )
    logger.debug("Ticket list state read from the address")
    return state


def _flash_ticket_outcome(
    outcome: AdminOutcome,
    outcome_messages: dict[AdminOutcome, tuple[str, str]],
    ticket_id: int,
    state: TicketListState,
) -> Response:
    """Affiche le message d'une action sur un ticket, puis redirige.

    Un ticket introuvable renvoie vers la liste des tickets ; sinon le
    détail du ticket est réaffiché. Dans les deux cas, le filtre et la
    recherche de la liste d'origine sont conservés.

    Args:
        outcome: Issue de l'action.
        outcome_messages: Catégorie et texte du message de chaque issue.
        ticket_id: Identifiant du ticket.
        state: Filtre et recherche de la liste d'où vient l'administrateur.

    Returns:
        Une redirection vers la liste ou le détail du ticket.

    Raises:
        ValueError: Si l'issue n'a pas de message prévu pour cette action.
    """
    if outcome is AdminOutcome.NOT_FOUND:
        response = _flash_outcome(
            outcome, outcome_messages, TICKETS_ENDPOINT, **state.as_arguments()
        )
    else:
        response = _flash_outcome(
            outcome,
            outcome_messages,
            TICKET_DETAIL_ENDPOINT,
            ticket_id=ticket_id,
            **state.as_arguments(),
        )
    logger.debug("Ticket outcome redirected")
    return response


ROUTES = (
    (
        "/admin/tableau-de-bord",
        "admin_dashboard",
        admin_dashboard,
        ["GET"],
    ),
    (
        "/admin/apercu-etudiant",
        "admin_student_preview",
        show_student_preview_dashboard,
        ["GET"],
    ),
    (
        "/admin/apercu-etudiant/mes-cours",
        "admin_student_preview_courses",
        show_student_preview_courses,
        ["GET"],
    ),
    (
        "/admin/cours-groupes",
        "admin_courses",
        admin_courses,
        ["GET"],
    ),
    (
        "/admin/cours/import",
        "admin_import_course",
        show_course_import_form,
        ["GET"],
    ),
    (
        "/admin/cours/import",
        "submit_admin_import_course",
        submit_course_import,
        ["POST"],
    ),
    (
        "/admin/cours/<int:course_id>/apercu",
        "admin_course_preview",
        show_course_preview,
        ["GET"],
    ),
    (
        "/admin/lecons/<int:lesson_id>/apercu",
        "admin_lesson_preview",
        show_lesson_preview,
        ["GET"],
    ),
    (
        "/admin/cours/<int:course_id>/dupliquer",
        "admin_duplicate_course",
        admin_duplicate_course,
        ["POST"],
    ),
    (
        "/admin/lecons/<int:lesson_id>/dupliquer",
        "admin_duplicate_lesson",
        admin_duplicate_lesson,
        ["POST"],
    ),
    (
        "/admin/lecons/<int:lesson_id>/modifier",
        "admin_edit_lesson",
        show_lesson_edit_form,
        ["GET"],
    ),
    (
        "/admin/lecons/<int:lesson_id>/modifier",
        "submit_admin_edit_lesson",
        submit_lesson_edit,
        ["POST"],
    ),
    (
        "/admin/qcm/import",
        "admin_import_quiz",
        show_quiz_import_form,
        ["GET"],
    ),
    (
        "/admin/qcm/import",
        "submit_admin_import_quiz",
        submit_quiz_import,
        ["POST"],
    ),
    (
        "/admin/qcm/<int:quiz_id>/apercu",
        "admin_quiz_preview",
        show_quiz_preview,
        ["GET"],
    ),
    (
        "/admin/cours/<int:course_id>/modifier",
        "admin_update_course",
        admin_update_course,
        ["POST"],
    ),
    (
        "/admin/cours/<int:course_id>/statut",
        "admin_toggle_course",
        admin_toggle_course,
        ["POST"],
    ),
    (
        "/admin/groupes/creer",
        "admin_create_group",
        admin_create_group,
        ["POST"],
    ),
    (
        "/admin/groupes/<int:group_id>/supprimer",
        "admin_delete_group",
        admin_delete_group,
        ["POST"],
    ),
    (
        "/admin/groupes/associer-cours",
        "admin_assign_course",
        admin_assign_course,
        ["POST"],
    ),
    (
        "/admin/groupes/horaire-cours",
        "admin_update_course_schedule",
        admin_update_course_schedule,
        ["POST"],
    ),
    (
        "/admin/groupes/attribuer-professeur",
        "admin_assign_teacher",
        admin_assign_teacher,
        ["POST"],
    ),
    (
        "/admin/groupes/retirer-cours",
        "admin_remove_course_from_group",
        admin_remove_course_from_group,
        ["POST"],
    ),
    (
        "/admin/utilisateurs/changer-groupe",
        "admin_change_student_group",
        admin_change_student_group,
        ["POST"],
    ),
    (
        "/admin/groupes/retirer-professeur",
        "admin_remove_teacher",
        admin_remove_teacher,
        ["POST"],
    ),
    (
        "/admin/utilisateurs",
        "admin_users",
        admin_users,
        ["GET"],
    ),
    (
        "/admin/utilisateurs/reinitialiser-mot-de-passe",
        "admin_reset_user_password",
        admin_reset_user_password,
        ["POST"],
    ),
    (
        "/admin/certificats/<int:certificate_id>/telecharger",
        "admin_certificat_pdf",
        admin_download_certificate,
        ["GET"],
    ),
    (
        "/admin/utilisateurs/import",
        "admin_import_users",
        show_user_import_form,
        ["GET"],
    ),
    (
        "/admin/utilisateurs/import",
        "submit_admin_import_users",
        submit_user_import,
        ["POST"],
    ),
        (
        "/admin/lecons-qcm",
        "admin_learning_content",
        admin_learning_content,
        ["GET"],
    ),
    (
    "/admin/notes-resultats",
    "admin_results",
    admin_results,
    ["GET"],
),
    (
        "/admin/tickets",
        "admin_tickets",
        admin_tickets,
        ["GET"],
    ),
    (
        "/admin/tickets/<int:ticket_id>",
        "admin_ticket_detail",
        admin_ticket_detail,
        ["GET"],
    ),
    (
        "/admin/tickets/<int:ticket_id>/repondre",
        "admin_reply_ticket",
        admin_reply_ticket,
        ["POST"],
    ),
    (
        "/admin/tickets/<int:ticket_id>/resoudre",
        "admin_resolve_ticket",
        admin_resolve_ticket,
        ["POST"],
    ),
    (
        "/admin/tickets/<int:ticket_id>/archiver",
        "admin_archive_ticket",
        admin_archive_ticket,
        ["POST"],
    ),
    (
        "/admin/tickets/<int:ticket_id>/restaurer",
        "admin_restore_ticket",
        admin_restore_ticket,
        ["POST"],
    ),
)