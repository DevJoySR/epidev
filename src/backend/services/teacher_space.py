"""Lectures de l'espace professeur, limitées aux groupes attribués."""

import logging
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone

from flask import current_app

from common.data_query import load_query
from common.database import get_connection

logger = logging.getLogger(__name__)

# Nombre de résultats récents du tableau de bord (« Suivi de mes élèves »).
RECENT_RESULTS_LIMIT = 5
# Mois courant tel que l'attend `dashboard/get_dashboard_summary_by_teacher`.
MONTH_FORMAT = "%Y-%m"


@dataclass(frozen=True)
class TeacherDashboard:
    """Indicateurs, derniers résultats et progression des groupes."""

    summary: sqlite3.Row
    recent_results: tuple[sqlite3.Row, ...]
    group_progress: tuple[sqlite3.Row, ...]


def load_dashboard(teacher_id: int) -> TeacherDashboard:
    """Lit le tableau de bord d'un professeur, limité à ses groupes.

    Chaque requête joint `teacher_groups` : un professeur sans groupe
    obtient des indicateurs à zéro et des listes vides.

    Args:
        teacher_id: Identifiant du professeur connecté, relu en base.

    Returns:
        Les indicateurs, les derniers résultats et la progression des
        groupes dans leurs cours publiés.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    month = datetime.now(timezone.utc).strftime(MONTH_FORMAT)
    with _connection() as connection:
        summary = connection.execute(
            load_query("dashboard/get_dashboard_summary_by_teacher"),
            {"user_id": teacher_id, "month": month},
        ).fetchone()
        recent_results = connection.execute(
            load_query("results/list_recent_results_by_teacher"),
            {"user_id": teacher_id, "limit": RECENT_RESULTS_LIMIT},
        ).fetchall()
        group_progress = connection.execute(
            load_query("dashboard/list_group_progress_by_teacher"),
            {"user_id": teacher_id},
        ).fetchall()
    logger.info("Teacher dashboard read")
    return TeacherDashboard(
        summary, tuple(recent_results), tuple(group_progress)
    )


def get_average_progress(teacher_id: int) -> int | None:
    """Donne la progression moyenne des élèves du professeur.

    C'est la valeur du tableau de bord (moyenne sur chaque couple élève ×
    cours ouvert de ses groupes) : toutes les pages l'affichent à
    l'identique, au lieu de recalculer une moyenne différente.

    Args:
        teacher_id: Identifiant du professeur connecté, relu en base.

    Returns:
        Le pourcentage arrondi, ou None sans élève ni cours ouvert.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    month = datetime.now(timezone.utc).strftime(MONTH_FORMAT)
    with _connection() as connection:
        summary = connection.execute(
            load_query("dashboard/get_dashboard_summary_by_teacher"),
            {"user_id": teacher_id, "month": month},
        ).fetchone()
    logger.debug("Teacher average progress read")
    return summary["average_progress_percent"]


def list_teacher_groups(teacher_id: int) -> list[sqlite3.Row]:
    """Liste les groupes attribués au professeur par l'administrateur.

    C'est la seule source des groupes d'un professeur : il ne peut ni s'en
    attribuer un, ni voir les autres.

    Args:
        teacher_id: Identifiant du professeur connecté.

    Returns:
        Les groupes (`id`, `name`), par nom ; vide s'il n'en a aucun.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with _connection() as connection:
        groups = connection.execute(
            load_query("groups/list_groups_by_teacher"),
            {"user_id": teacher_id},
        ).fetchall()
    logger.debug("%d teacher group(s) read", len(groups))
    return groups


def list_teacher_groups_with_student_count(
    teacher_id: int,
) -> list[sqlite3.Row]:
    """Liste les groupes du professeur avec leur nombre d'élèves.

    Comme `list_teacher_groups`, c'est limité aux groupes attribués ; un
    groupe sans cours ou sans élève est compris.

    Args:
        teacher_id: Identifiant du professeur connecté.

    Returns:
        Les groupes (`id`, `name`, `student_count`), par nom ; vide s'il
        n'en a aucun.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with _connection() as connection:
        groups = connection.execute(
            load_query("groups/list_groups_with_student_count_by_teacher"),
            {"user_id": teacher_id},
        ).fetchall()
    logger.debug("%d teacher group(s) with student count read", len(groups))
    return groups


def list_group_courses(teacher_id: int) -> list[sqlite3.Row]:
    """Liste chaque cours de chaque groupe du professeur.

    Les cours en brouillon de ses groupes sont compris, avec leur état de
    publication ; un groupe sans cours n'apparaît pas.

    Args:
        teacher_id: Identifiant du professeur connecté.

    Returns:
        Une ligne par groupe et par cours, avec leçons, QCM et élèves.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with _connection() as connection:
        rows = connection.execute(
            load_query("courses/list_group_courses_by_teacher"),
            {"user_id": teacher_id},
        ).fetchall()
    logger.debug("%d group course(s) read", len(rows))
    return rows


def list_group_progress(teacher_id: int) -> list[sqlite3.Row]:
    """Liste la progression moyenne de chaque groupe dans ses cours publiés.

    Les élèves qui n'ont pas commencé un cours comptent pour 0 %.

    Args:
        teacher_id: Identifiant du professeur connecté.

    Returns:
        Une ligne par groupe et par cours publié.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with _connection() as connection:
        rows = connection.execute(
            load_query("dashboard/list_group_progress_by_teacher"),
            {"user_id": teacher_id},
        ).fetchall()
    logger.debug("%d group progress row(s) read", len(rows))
    return rows


def list_students(
    teacher_id: int, group_id: int | None = None
) -> list[sqlite3.Row]:
    """Liste les élèves des groupes du professeur, avec leur avancement.

    Un groupe qui n'est pas au professeur ne renvoie aucun élève : la
    requête joint `teacher_groups`. L'e-mail n'est pas lu.

    Args:
        teacher_id: Identifiant du professeur connecté.
        group_id: Groupe demandé, ou None pour tous ses groupes.

    Returns:
        Une ligne par élève et par cours accessible.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with _connection() as connection:
        rows = connection.execute(
            load_query("progress/list_student_progress_by_teacher"),
            {"user_id": teacher_id, "group_id": group_id},
        ).fetchall()
    logger.debug("%d student progress row(s) read", len(rows))
    return rows


def filter_students_by_search(
    rows: list[sqlite3.Row], search: str
) -> list[sqlite3.Row]:
    """Garde les lignes dont l'élève ou le cours contient la recherche.

    La comparaison ignore la casse et porte sur « prénom nom cours », comme
    le filtre instantané de la page. Une recherche vide garde tout. Elle se
    combine avec le filtre de groupe, déjà appliqué par `list_students`.

    Args:
        rows: Lignes de `list_students`.
        search: Texte cherché (espaces de bord ignorés).

    Returns:
        Les lignes qui correspondent, dans leur ordre d'origine.
    """
    needle = search.strip().casefold()
    kept = [row for row in rows if needle in _student_search_text(row)]
    logger.debug(
        "%d of %d student row(s) match the search", len(kept), len(rows)
    )
    return kept


def list_results(teacher_id: int) -> list[sqlite3.Row]:
    """Liste les résultats des élèves du professeur à chaque QCM.

    Le statut et le meilleur score viennent de `student_quiz_results`,
    limitée aux groupes du professeur.

    Args:
        teacher_id: Identifiant du professeur connecté.

    Returns:
        Une ligne par élève et par QCM de ses cours accessibles.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with _connection() as connection:
        rows = connection.execute(
            load_query("results/list_results_by_teacher"),
            {"user_id": teacher_id, "status": None, "search": None},
        ).fetchall()
    logger.debug("%d teacher result(s) read", len(rows))
    return rows


def _student_search_text(row: sqlite3.Row) -> str:
    """Donne le texte sur lequel porte la recherche d'une ligne d'élève.

    Args:
        row: Ligne de `list_students`.

    Returns:
        « prénom nom cours » en minuscules ; sans cours, le prénom et le nom.
    """
    course_title = row["course_title"] or ""
    text = f"{row['first_name']} {row['last_name']} {course_title}"
    logger.debug("Student search text built")
    return text.casefold()


def _connection() -> closing:
    """Ouvre la base configurée, à fermer par l'appelant (`with`).

    La base est toujours celle de `app.config["DATABASE"]`.

    Returns:
        La connexion, enveloppée pour être fermée en sortie de bloc.

    Raises:
        sqlite3.Error: Si la base ne peut pas être ouverte.
    """
    logger.debug("Teacher space connection opened")
    return closing(get_connection(current_app.config["DATABASE"]))
