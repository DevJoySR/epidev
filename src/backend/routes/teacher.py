"""Routes de l'espace professeur, limitées aux groupes attribués."""

import logging
from http import HTTPStatus

from flask import abort, render_template, request, url_for
from werkzeug.wrappers import Response

from backend.routes import course_import_page, support_page
from backend.routes.course_import_page import CourseImportSpace
from backend.routes.support_page import SupportSpace
from backend.security import (
    UserLevel,
    csrf_protected,
    get_current_user,
    role_required,
)
from backend.services.teacher_space import (
    filter_students_by_search,
    get_average_progress,
    list_group_courses,
    list_group_progress,
    list_results,
    list_students,
    list_teacher_groups,
    list_teacher_groups_with_student_count,
    load_dashboard,
)

logger = logging.getLogger(__name__)

# Paramètres d'adresse de « Mes élèves » : un seul de ses groupes, et le texte
# cherché dans le nom des élèves ou le titre des cours.
GROUP_FILTER_PARAMETER = "groupe"
SEARCH_PARAMETER = "recherche"
MAX_SEARCH_LENGTH = 100
MAX_IDENTIFIER_DIGITS = 18
# Statut de `student_quiz_results` -> classe CSS de la page « Résultats ».
RESULT_STATUS_CLASSES = {
    "passed": "success",
    "failed": "failure",
    "in_progress": "in-progress",
    "not_started": "not-started",
}
SUBMITTED_STATUSES = frozenset({"passed", "failed"})
NO_OPEN_COURSE_LABEL = "Aucun cours ouvert"


@role_required(UserLevel.TEACHER)
def teacher_dashboard() -> str:
    """Affiche le tableau de bord du professeur, limité à ses groupes.

    Indicateurs, derniers résultats soumis et progression de chaque groupe
    viennent de la base ; un professeur sans groupe voit des zéros.

    Returns:
        La page du tableau de bord.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    teacher_id = _current_teacher_id()
    dashboard = load_dashboard(teacher_id)
    summary = dashboard.summary
    logger.info("Teacher dashboard displayed")
    return render_template(
        "teacher/dashboard.html",
        statistiques={
            "eleves": summary["student_count"],
            "groupes": summary["group_count"],
            "qcm": summary["submitted_quiz_count_this_month"],
            "progression": summary["average_progress_percent"] or 0,
        },
        eleves=[
            _follow_up_row(row)
            for row in dashboard.recent_results
            if row["status"] in SUBMITTED_STATUSES
        ],
        groupes=_group_averages(
            list_teacher_groups(teacher_id), dashboard.group_progress
        ),
    )


@role_required(UserLevel.TEACHER)
def teacher_results() -> str:
    """Affiche le statut et le meilleur score de ses élèves à chaque QCM.

    Seuls les élèves de ses groupes et les QCM de leurs cours accessibles
    sont listés ; les bonnes réponses ne sont jamais lues.

    Returns:
        La page des résultats.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    rows = list_results(_current_teacher_id())
    logger.info("Teacher results displayed: %d", len(rows))
    return render_template(
        "teacher/results.html",
        resultats=[
            {
                "etudiant": _full_name(row),
                "cours": f"{row['course_title']} · {row['quiz_title']}",
                "score": (
                    None
                    if row["best_score_percent"] is None
                    else int(row["best_score_percent"])
                ),
                "statut": RESULT_STATUS_CLASSES.get(
                    row["status"], "not-started"
                ),
            }
            for row in rows
        ],
    )


@role_required(UserLevel.TEACHER)
def teacher_groups() -> str:
    """Affiche une carte par groupe attribué au professeur, avec ses cours.

    Chaque carte donne le nombre d'élèves, la liste des cours associés au
    groupe (brouillons compris, signalés) et un seul lien « Voir les
    élèves » vers la page des élèves limitée à ce groupe. Un groupe sans
    cours reste affiché, avec un message.

    Returns:
        La page des groupes (état vide s'il n'en a aucun).

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    teacher_id = _current_teacher_id()
    courses_by_group: dict[int, list[dict]] = {}
    for row in list_group_courses(teacher_id):
        courses_by_group.setdefault(row["group_id"], []).append(
            {
                "titre": row["course_title"],
                "lecons": row["lesson_count"],
                "brouillon": not row["is_published"],
            }
        )
    cards = [
        {
            "nom": group["name"],
            "eleves": group["student_count"],
            "cours": courses_by_group.get(group["id"], []),
            "eleves_url": url_for(
                "teacher_students", **{GROUP_FILTER_PARAMETER: group["id"]}
            ),
        }
        for group in list_teacher_groups_with_student_count(teacher_id)
    ]
    logger.info("Teacher groups displayed: %d card(s)", len(cards))
    return render_template("teacher/groups.html", groupes=cards)


@role_required(UserLevel.TEACHER)
def teacher_students() -> str:
    """Affiche les élèves de ses groupes et leur avancement par cours.

    Le paramètre `groupe` limite la liste à l'un de ses groupes (vide : tous
    ses groupes) ; un groupe qui n'est pas le sien, inconnu ou malformé
    répond 404. Le paramètre `recherche` garde les lignes dont l'élève ou
    le cours contient le texte, en plus du groupe. L'e-mail des élèves
    n'est pas affiché. La liste a une ligne par élève et par cours ;
    l'indicateur « Élèves suivis » compte les élèves distincts du groupe
    demandé (sans tenir compte de la recherche), comme le tableau de bord.

    Returns:
        La page des élèves, avec le groupe et la recherche demandés.

    Raises:
        werkzeug.exceptions.NotFound: Si le groupe demandé n'est pas le sien.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    teacher_id = _current_teacher_id()
    groups = list_teacher_groups(teacher_id)
    group_id = _requested_group_id(groups)
    group_rows = list_students(teacher_id, group_id)
    student_count = len({row["student_public_id"] for row in group_rows})
    search = _requested_search()
    rows = filter_students_by_search(group_rows, search)
    logger.info(
        "Teacher students displayed: %d student(s), %d row(s)",
        student_count,
        len(rows),
    )
    return render_template(
        "teacher/students.html",
        nombre_eleves=student_count,
        eleves=[
            {
                "nom": _full_name(row),
                "groupe": row["group_name"],
                "cours": row["course_title"] or NO_OPEN_COURSE_LABEL,
                "progression": row["progress_percent"] or 0,
            }
            for row in rows
        ],
        groupes=[
            {
                "id": group["id"],
                "nom": group["name"],
                "selectionne": group["id"] == group_id,
            }
            for group in groups
        ],
        recherche=search,
    )


@role_required(UserLevel.TEACHER)
def teacher_courses() -> str:
    """Affiche les cours de ses groupes et leur progression moyenne.

    La progression d'un cours en brouillon, invisible des élèves, vaut 0 ;
    la moyenne générale est celle du tableau de bord, calculée en SQL sur
    les seuls cours ouverts. La page donne accès à l'import d'un cours.

    Returns:
        La page des cours suivis.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    teacher_id = _current_teacher_id()
    averages = {
        (row["group_id"], row["course_id"]): row["average_progress_percent"]
        for row in list_group_progress(teacher_id)
    }
    rows = list_group_courses(teacher_id)
    logger.info("Teacher courses displayed: %d", len(rows))
    return render_template(
        "teacher/courses.html",
        progression_moyenne=get_average_progress(teacher_id),
        cours=[
            {
                "nom": row["course_title"],
                "groupe": row["group_name"],
                "lecons": row["lesson_count"],
                "eleves": row["student_count"],
                "progression": (
                    averages.get((row["group_id"], row["course_id"])) or 0
                ),
            }
            for row in rows
        ],
        groupes=[
            {"nom": group["name"]} for group in list_teacher_groups(teacher_id)
        ],
    )


@role_required(UserLevel.TEACHER)
def show_teacher_course_import() -> Response:
    """Affiche le formulaire d'import d'un cours, limité à ses groupes.

    C'est la page de l'administrateur (SCRUM-13), avec la barre latérale
    du professeur et seulement ses groupes ; sans groupe, il ne peut rien
    importer.

    Returns:
        La page d'import.

    Raises:
        sqlite3.Error: Si les groupes ne peuvent pas être lus.
    """
    logger.info("Teacher course import form requested")
    return course_import_page.show_course_import_form(
        CourseImportSpace.TEACHER
    )


@role_required(UserLevel.TEACHER)
def submit_teacher_course_import() -> Response:
    """Importe un cours pour un ou plusieurs de ses groupes.

    Le service relit ses groupes en base : un groupe qui n'est pas le sien,
    même ajouté à la main au formulaire, refuse tout l'import (403). Le
    cours est créé en brouillon, publié ensuite par un administrateur.

    Returns:
        La page avec le bilan : 201 si le cours est créé, 400 s'il est
        refusé.

    Raises:
        werkzeug.exceptions.HTTPException: Page 400 (jeton CSRF invalide),
            403 (groupe interdit ou aucun groupe), 413 ou 500.
        sqlite3.Error: Si la page ne peut pas relire les groupes.
    """
    logger.info("Teacher course import submitted")
    return course_import_page.submit_course_import(CourseImportSpace.TEACHER)


@role_required(UserLevel.TEACHER)
def teacher_assistance() -> str:
    """Affiche les tickets du professeur et le formulaire d'un nouveau ticket.

    Seuls ses propres tickets sont lus ; chacun ouvre son détail, avec les
    réponses de l'administrateur. La confirmation d'un ticket créé arrive
    par flash, après la redirection de l'envoi.

    Returns:
        La page d'assistance.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    logger.debug("Teacher assistance requested")
    return support_page.show_support_page(SupportSpace.TEACHER)


@role_required(UserLevel.TEACHER)
@csrf_protected
def submit_teacher_support_ticket() -> Response:
    """Ouvre un ticket d'assistance au nom du professeur connecté.

    L'auteur est le compte relu en base, jamais un champ du formulaire ; le
    ticket et son premier message sont écrits ensemble. Après la création,
    une redirection (303) évite qu'actualiser la page crée un doublon.

    Returns:
        Une redirection 303 vers la page d'assistance si le ticket est
        créé, ou la page d'assistance (400) si un champ est invalide.

    Raises:
        werkzeug.exceptions.HTTPException: Page 500 si la base refuse
            l'écriture (rien n'est enregistré).
    """
    logger.debug("Teacher support ticket submitted")
    return support_page.submit_support_ticket(SupportSpace.TEACHER)


@role_required(UserLevel.TEACHER)
def teacher_ticket_detail(ticket_id: int) -> str:
    """Affiche l'un de ses tickets, ses messages et les réponses reçues.

    La propriété est vérifiée dans le SQL : le ticket d'un autre
    utilisateur répond 404, comme un ticket inexistant. Le professeur ne
    peut ni y répondre en administrateur, ni le résoudre.

    Args:
        ticket_id: Identifiant du ticket, venu de l'adresse.

    Returns:
        La page du ticket.

    Raises:
        werkzeug.exceptions.NotFound: Si le ticket n'est pas le sien.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    logger.debug("Teacher ticket %d requested", ticket_id)
    return support_page.show_ticket_detail(SupportSpace.TEACHER, ticket_id)


def _current_teacher_id() -> int:
    """Donne l'identifiant du professeur connecté, relu en base.

    `role_required` a déjà relu le compte : l'identifiant ne vient jamais
    d'un paramètre de la requête.

    Returns:
        L'identifiant du professeur.
    """
    teacher_id = get_current_user()["id"]
    logger.debug("Current teacher read")
    return teacher_id


def _requested_group_id(groups: list) -> int | None:
    """Lit le groupe demandé par l'adresse, s'il est l'un de ses groupes.

    Le paramètre doit être un identifiant en chiffres ASCII (18 au plus)
    d'un groupe attribué au professeur. Absent ou vide (l'option « Tous les
    groupes » du formulaire), tous ses groupes sont affichés.

    Args:
        groups: Groupes du professeur, relus en base.

    Returns:
        L'identifiant du groupe demandé, ou None si aucun.

    Raises:
        werkzeug.exceptions.NotFound: Si le paramètre est malformé ou
            désigne un groupe qui n'est pas le sien.
    """
    value = request.args.get(GROUP_FILTER_PARAMETER)
    if not value:
        group_id = None
        logger.debug("No group filter")
    elif (
        value.isascii()
        and value.isdigit()
        and len(value) <= MAX_IDENTIFIER_DIGITS
        and int(value) in {group["id"] for group in groups}
    ):
        group_id = int(value)
        logger.debug("Group filter accepted")
    else:
        logger.warning("Teacher asked for a group that is not assigned")
        abort(HTTPStatus.NOT_FOUND)
    return group_id


def _requested_search() -> str:
    """Lit le texte cherché par l'adresse, pour « Mes élèves ».

    Le texte est nettoyé de ses espaces de bord et limité à
    `MAX_SEARCH_LENGTH` caractères ; il ne sert qu'à filtrer et à remplir le
    champ (Jinja l'échappe).

    Returns:
        Le texte cherché, vide s'il n'y en a pas.
    """
    search = request.args.get(SEARCH_PARAMETER, "").strip()[:MAX_SEARCH_LENGTH]
    logger.debug("Student search read")
    return search


def _follow_up_row(row) -> dict:
    """Prépare une ligne de « Suivi de mes élèves » du tableau de bord.

    La progression est celle de l'élève dans le cours (étapes terminées sur
    étapes du cours, comme sur sa page) et la note est le meilleur score au
    QCM : ce sont deux colonnes distinctes. Sans tentative soumise, la note
    est None.

    Args:
        row: Ligne de `load_dashboard(...).recent_results`.

    Returns:
        Le nom, le cours, la progression, les étapes, la note et le résultat.
    """
    note = row["best_score_percent"]
    logger.debug("Dashboard follow-up row built")
    return {
        "nom": _full_name(row),
        "cours": f"{row['course_title']} · {row['quiz_title']}",
        "progression": int(row["progress_percent"]),
        "etapes_faites": row["done_step_count"],
        "etapes": row["step_count"],
        "note": None if note is None else int(note),
        "reussi": row["status"] == "passed",
    }


def _full_name(row) -> str:
    """Donne le prénom et le nom d'un élève, pour l'affichage.

    Seuls le prénom et le nom sont montrés au professeur, jamais l'e-mail.

    Args:
        row: Ligne avec `first_name` et `last_name`.

    Returns:
        Le nom complet.
    """
    logger.debug("Student name formatted")
    return f"{row['first_name']} {row['last_name']}"


def _group_averages(groups: list, progress_rows) -> list[dict]:
    """Calcule la progression moyenne de chaque groupe sur ses cours publiés.

    Un groupe sans cours ouvert affiche 0 %.

    Args:
        groups: Groupes du professeur.
        progress_rows: Progression moyenne par groupe et par cours.

    Returns:
        Le nom et la progression arrondie de chaque groupe.
    """
    averages: dict[int, list[int]] = {}
    for row in progress_rows:
        if row["average_progress_percent"] is not None:
            averages.setdefault(row["group_id"], []).append(
                row["average_progress_percent"]
            )
        else:
            logger.debug("Course not open yet for a group")
    logger.debug("Group averages computed")
    return [
        {
            "nom": group["name"],
            "progression": (
                round(sum(averages[group["id"]]) / len(averages[group["id"]]))
                if averages.get(group["id"])
                else 0
            ),
        }
        for group in groups
    ]


ROUTES = (
    (
        "/professeur/tableau-de-bord",
        "teacher_dashboard",
        teacher_dashboard,
        ["GET"],
    ),
    (
        "/professeur/resultats",
        "teacher_results",
        teacher_results,
        ["GET"],
    ),
    (
        "/professeur/groupes",
        "teacher_groups",
        teacher_groups,
        ["GET"],
    ),
    (
        "/professeur/etudiants",
        "teacher_students",
        teacher_students,
        ["GET"],
    ),
    (
        "/professeur/cours",
        "teacher_courses",
        teacher_courses,
        ["GET"],
    ),
    (
        "/professeur/cours/import",
        "teacher_import_course",
        show_teacher_course_import,
        ["GET"],
    ),
    (
        "/professeur/cours/import",
        "submit_teacher_import_course",
        submit_teacher_course_import,
        ["POST"],
    ),
    (
        "/professeur/assistance",
        "teacher_assistance",
        teacher_assistance,
        ["GET"],
    ),
    (
        "/professeur/assistance",
        "submit_teacher_support_ticket",
        submit_teacher_support_ticket,
        ["POST"],
    ),
    (
        "/professeur/assistance/<int:ticket_id>",
        "teacher_ticket_detail",
        teacher_ticket_detail,
        ["GET"],
    ),
)
