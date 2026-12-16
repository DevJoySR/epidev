"""Lecture des cours et des leçons par un élève, et validation d'une leçon."""

import logging
import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, replace
from enum import Enum

from flask import current_app

from backend.services.course_media import render_lesson_html
from common.data_query import load_query
from common.database import get_connection

logger = logging.getLogger(__name__)

# Type d'un bloc ou d'une leçon spéciale (`steps/list_course_journey_…`).
LESSON_STEP = "lesson"
QUIZ_STEP = "quiz"
# État d'une étape du parcours pour l'élève : Validée, En cours ou
# Verrouillée pour un bloc ; Terminée ou Débloquée pour une leçon spéciale.
DONE_STATUS = "done"
CURRENT_STATUS = "current"
LOCKED_STATUS = "locked"


class LessonReadingProblem(Enum):
    """Raison pour laquelle une leçon ou un cours est refusé à l'élève."""

    NOT_FOUND = "not_found"
    STORAGE = "storage"


class LessonReadingError(Exception):
    """Lecture ou validation refusée ; rien n'a été écrit."""

    def __init__(self, problem: LessonReadingProblem) -> None:
        """Garde la raison du refus, que la route traduit en page.

        Le service ne connaît que la raison : le texte affiché vient de
        `messages.py`, choisi par la route.

        Args:
            problem: Raison du refus.

        Returns:
            None
        """
        super().__init__(problem.name)
        self.problem = problem
        logger.debug("Lesson reading error created: %s", problem.name)


@dataclass(frozen=True)
class JourneyStep:
    """Étape du parcours d'un cours, telle que l'élève la voit."""

    # None pour une leçon spéciale (rattrapage, bonus), hors des blocs
    position: int | None
    # lesson, quiz, remedial ou bonus
    step_type: str
    lesson_id: int | None
    quiz_id: int | None
    title: str
    is_final_quiz: bool
    status: str
    best_score_percent: int | None
    pass_threshold: int | None


@dataclass(frozen=True)
class CourseJourney:
    """Cours accessible à l'élève, son avancement et son parcours."""

    course: sqlite3.Row
    progress: sqlite3.Row
    steps: tuple[JourneyStep, ...]
    # prochaine étape à faire, selon la règle unique de `list_next_steps`
    # (None si tout est fait ou si le cours n'a pas de bloc)
    next_step: JourneyStep | None


@dataclass(frozen=True)
class NextStep:
    """Prochaine étape à faire dans un cours accessible à l'élève."""

    course_id: int
    course_title: str
    # lesson (leçon normale ou spéciale) ou quiz
    step_type: str
    lesson_id: int | None
    quiz_id: int | None
    title: str
    # None pour un bloc du parcours ; « bonus » ou « remedial » pour une leçon spéciale
    lesson_kind: str | None = None


@dataclass(frozen=True)
class LessonPage:
    """Leçon ouverte à l'élève, prête à afficher, dans son parcours."""

    lesson: sqlite3.Row
    html: str
    journey: CourseJourney
    # dans l'ordre de `_neighbours` : étape d'avant, de la leçon, d'après
    previous_step: JourneyStep | None
    step: JourneyStep
    following_step: JourneyStep | None


def load_course_journey(user_id: int, course_id: int) -> CourseJourney:
    """Charge le parcours d'un cours accessible à l'élève.

    Le cours doit être publié, attribué au groupe de l'élève et ouvert ;
    sinon, il est introuvable, sans dire s'il existe.

    Args:
        user_id: Identifiant de l'élève connecté.
        course_id: Identifiant du cours, venu de l'adresse.

    Returns:
        Le cours, son avancement, ses étapes dans l'ordre et la prochaine
        étape (règle unique de `list_next_steps`).

    Raises:
        LessonReadingError: NOT_FOUND si le cours n'est pas accessible.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        journey = _read_journey(connection, user_id, course_id)
        if journey is not None:
            journey = _with_next_step(connection, user_id, course_id, journey)
    if journey is None:
        logger.info("Course %d is not accessible to the student", course_id)
        raise LessonReadingError(LessonReadingProblem.NOT_FOUND)
    else:
        logger.info("Course %d journey loaded", course_id)
    return journey


def _with_next_step(
    connection: sqlite3.Connection,
    user_id: int,
    course_id: int,
    journey: CourseJourney,
) -> CourseJourney:
    """Complète un parcours déjà lu avec sa prochaine étape.

    Règle unique de `list_next_steps` : partagée par la page du cours et
    celle d'une leçon, pour que la même étape soit mise en avant partout.

    Args:
        connection: Connexion ouverte sur la base.
        user_id: Identifiant de l'élève connecté.
        course_id: Identifiant du cours du parcours.
        journey: Parcours déjà lu, sans sa prochaine étape.

    Returns:
        Le même parcours, avec `next_step` renseigné.
    """
    next_steps = _read_next_steps(connection, user_id)
    return replace(
        journey,
        next_step=_matching_step(journey.steps, next_steps.get(course_id)),
    )


def load_lesson_page(
    user_id: int, lesson_id: int, media_url: Callable[[str], str]
) -> LessonPage:
    """Charge une leçon ouverte à l'élève, avec son HTML assaini.

    La leçon doit être un bloc ouvert d'un cours accessible, ou une leçon
    spéciale débloquée. Son HTML passe par `render_lesson_html` (assaini
    une seconde fois, médias du cours remplacés par leur adresse).

    Args:
        user_id: Identifiant de l'élève connecté.
        lesson_id: Identifiant de la leçon, venu de l'adresse.
        media_url: Donne l'adresse d'un média d'après son nom sur disque.

    Returns:
        La leçon, son HTML, le parcours du cours (avec sa prochaine étape,
        pour la mettre en évidence dans le sommaire) et les étapes voisines.

    Raises:
        LessonReadingError: NOT_FOUND si la leçon n'est pas ouverte.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        lesson = _read_open_lesson(connection, user_id, lesson_id)
        journey = _read_journey(connection, user_id, lesson["course_id"])
        if journey is not None:
            journey = _with_next_step(
                connection, user_id, lesson["course_id"], journey
            )
    neighbours = None if journey is None else _neighbours(journey, lesson_id)
    if neighbours is None:
        logger.warning("Lesson %d missing from its journey", lesson_id)
        raise LessonReadingError(LessonReadingProblem.NOT_FOUND)
    else:
        logger.info("Lesson %d page loaded", lesson_id)
    html = render_lesson_html(
        lesson["course_id"], lesson["html_content"], media_url
    )
    return LessonPage(lesson, html, journey, *neighbours)


def complete_lesson(user_id: int, lesson_id: int) -> bool:
    """Marque une leçon comme terminée par l'élève, une seule fois.

    L'insertion ne se fait que si la leçon est ouverte à l'élève (contrôle
    dans la requête) et ignore une validation déjà enregistrée : un double
    clic, un second onglet ou un rechargement ne créent aucun doublon.

    Args:
        user_id: Identifiant de l'élève connecté, jamais venu du formulaire.
        lesson_id: Identifiant de la leçon, venu de l'adresse.

    Returns:
        True si la leçon vient d'être terminée, False si elle l'était déjà.

    Raises:
        LessonReadingError: NOT_FOUND si la leçon n'est pas ouverte à
            l'élève, STORAGE si la base refuse l'écriture.
    """
    try:
        with closing(
            get_connection(current_app.config["DATABASE"])
        ) as connection:
            with connection:
                outcome = _insert_completion(connection, user_id, lesson_id)
    except sqlite3.Error as err:
        logger.exception("Lesson %d completion could not be saved", lesson_id)
        raise LessonReadingError(LessonReadingProblem.STORAGE) from err
    if outcome is None:
        logger.warning("Completion of a closed lesson %d refused", lesson_id)
        raise LessonReadingError(LessonReadingProblem.NOT_FOUND)
    else:
        logger.info("Lesson %d completion handled", lesson_id)
    return outcome


def list_next_steps(user_id: int) -> dict[int, NextStep]:
    """Donne la prochaine étape à faire dans chaque cours de l'élève.

    C'est la seule règle de « prochaine étape » de l'espace élève (tableau
    de bord, « Mes cours », page du cours) : le premier bloc ouvert et pas
    encore fait, sinon la première leçon spéciale débloquée et non faite.

    Args:
        user_id: Identifiant de l'élève connecté.

    Returns:
        La prochaine étape par identifiant de cours ; un cours dont tout
        est fait n'y figure pas.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        next_steps = _read_next_steps(connection, user_id)
    logger.debug("%d next step(s) listed", len(next_steps))
    return next_steps


def _read_journey(
    connection: sqlite3.Connection, user_id: int, course_id: int
) -> CourseJourney | None:
    """Lit un cours accessible à l'élève, son avancement et ses étapes.

    Les lectures passent par les vues de l'espace élève : un cours d'un
    autre groupe, non publié ou pas encore ouvert n'est pas lu.

    Args:
        connection: Connexion ouverte sur la base.
        user_id: Identifiant de l'élève connecté.
        course_id: Identifiant du cours.

    Returns:
        Le parcours, ou None si le cours n'est pas accessible à l'élève.
    """
    parameters = {"user_id": user_id, "course_id": course_id}
    course = connection.execute(
        load_query("courses/get_course_by_id_and_user"),
        {"id": course_id, "user_id": user_id},
    ).fetchone()
    progress = connection.execute(
        load_query("progress/get_course_progress_by_course_and_user"),
        parameters,
    ).fetchone()
    if course is None or progress is None:
        logger.debug("Course %d journey not readable", course_id)
        journey = None
    else:
        rows = connection.execute(
            load_query("steps/list_course_journey_by_course_and_user"),
            parameters,
        ).fetchall()
        steps = tuple(_journey_step(row) for row in rows)
        # la prochaine étape est ajoutée ensuite par _with_next_step, une
        # fois le parcours lu (elle a besoin de ses étapes pour s'y relier)
        journey = CourseJourney(course, progress, steps, None)
        logger.debug("Course %d journey read", course_id)
    return journey


def _read_open_lesson(
    connection: sqlite3.Connection, user_id: int, lesson_id: int
) -> sqlite3.Row:
    """Lit une leçon seulement si elle est ouverte à l'élève.

    Une leçon verrouillée, d'un autre groupe, d'un cours non publié ou
    inconnue est introuvable, sans distinction.

    Args:
        connection: Connexion ouverte sur la base.
        user_id: Identifiant de l'élève connecté.
        lesson_id: Identifiant de la leçon.

    Returns:
        La leçon, avec son cours et son contenu HTML stocké.

    Raises:
        LessonReadingError: NOT_FOUND si la leçon n'est pas ouverte.
    """
    lesson = connection.execute(
        load_query("lessons/get_lesson_by_id_and_user"),
        {"id": lesson_id, "user_id": user_id},
    ).fetchone()
    if lesson is None:
        logger.info("Lesson %d is not open to the student", lesson_id)
        raise LessonReadingError(LessonReadingProblem.NOT_FOUND)
    else:
        logger.debug("Open lesson %d read", lesson_id)
    return lesson


def _insert_completion(
    connection: sqlite3.Connection, user_id: int, lesson_id: int
) -> bool | None:
    """Insère la validation d'une leçon ouverte, sans doublon.

    La requête ne crée rien si la leçon est fermée à l'élève ou déjà
    terminée ; la relecture de la leçon distingue ces deux cas.

    Args:
        connection: Connexion ouverte, dans une transaction.
        user_id: Identifiant de l'élève connecté.
        lesson_id: Identifiant de la leçon.

    Returns:
        True si la validation est créée, False si elle existait déjà, None
        si la leçon n'est pas ouverte à l'élève.
    """
    inserted = connection.execute(
        load_query("lessons/insert_lesson_completion"),
        {"user_id": user_id, "lesson_id": lesson_id},
    ).rowcount
    if inserted == 1:
        logger.debug("Lesson %d completion inserted", lesson_id)
        outcome = True
    else:
        is_open = connection.execute(
            load_query("lessons/get_lesson_by_id_and_user"),
            {"id": lesson_id, "user_id": user_id},
        ).fetchone() is not None
        logger.debug("Lesson %d not inserted, open: %s", lesson_id, is_open)
        outcome = False if is_open else None
    return outcome


def _journey_step(row: sqlite3.Row) -> JourneyStep:
    """Convertit une ligne du parcours en étape affichable.

    Un bloc est Validé (fait), En cours (ouvert) ou Verrouillé ; une leçon
    spéciale listée est toujours débloquée, donc Terminée ou En cours.

    Args:
        row: Ligne de `steps/list_course_journey_by_course_and_user`.

    Returns:
        L'étape, avec son état.
    """
    if row["is_done"]:
        status = DONE_STATUS
    elif row["is_open"]:
        status = CURRENT_STATUS
    else:
        status = LOCKED_STATUS
    logger.debug("Journey step built with status %s", status)
    return JourneyStep(
        position=row["position"],
        step_type=row["step_type"],
        lesson_id=row["lesson_id"],
        quiz_id=row["quiz_id"],
        title=row["title"],
        is_final_quiz=bool(row["is_final_quiz"]),
        status=status,
        best_score_percent=row["best_score_percent"],
        pass_threshold=row["pass_threshold"],
    )


def _read_next_steps(
    connection: sqlite3.Connection, user_id: int
) -> dict[int, NextStep]:
    """Lit la prochaine étape de chaque cours accessible à l'élève.

    La règle est dans `dashboard/list_next_steps_by_student`, lue par les
    vues de l'espace élève : un cours d'un autre groupe n'y figure pas.

    Args:
        connection: Connexion ouverte sur la base.
        user_id: Identifiant de l'élève connecté.

    Returns:
        La prochaine étape par identifiant de cours.
    """
    rows = connection.execute(
        load_query("dashboard/list_next_steps_by_student"),
        {"user_id": user_id},
    ).fetchall()
    logger.debug("Next steps read for %d course(s)", len(rows))
    return {
        row["course_id"]: NextStep(
            course_id=row["course_id"],
            course_title=row["course_title"],
            step_type=row["step_type"],
            lesson_id=row["lesson_id"],
            quiz_id=row["quiz_id"],
            title=row["step_title"],
            lesson_kind=row["lesson_kind"],
        )
        for row in rows
    }


def _matching_step(
    steps: tuple[JourneyStep, ...], next_step: NextStep | None
) -> JourneyStep | None:
    """Retrouve dans le parcours l'étape désignée comme prochaine étape.

    Args:
        steps: Étapes du parcours du cours.
        next_step: Prochaine étape du cours, ou None.

    Returns:
        L'étape du parcours correspondante, ou None.
    """
    if next_step is None:
        logger.debug("No next step in this course")
        matching = None
    else:
        matching = next(
            (
                step
                for step in steps
                if (step.lesson_id, step.quiz_id)
                == (next_step.lesson_id, next_step.quiz_id)
            ),
            None,
        )
        logger.debug("Next step found in journey: %s", matching is not None)
    return matching


def _neighbours(
    journey: CourseJourney, lesson_id: int
) -> tuple[JourneyStep | None, JourneyStep, JourneyStep | None] | None:
    """Situe une leçon dans son parcours, entre l'étape d'avant et d'après.

    Les voisines sont prises dans l'ordre affiché : blocs, puis leçons
    spéciales débloquées.

    Args:
        journey: Parcours du cours de la leçon.
        lesson_id: Identifiant de la leçon.

    Returns:
        L'étape précédente, celle de la leçon et la suivante, ou None si la
        leçon n'est pas dans le parcours.
    """
    steps = journey.steps
    index = next(
        (i for i, step in enumerate(steps) if step.lesson_id == lesson_id),
        None,
    )
    if index is None:
        logger.debug("Lesson %d not found in its journey", lesson_id)
        neighbours = None
    else:
        logger.debug("Lesson %d found at index %d", lesson_id, index)
        neighbours = (
            steps[index - 1] if index > 0 else None,
            steps[index],
            steps[index + 1] if index + 1 < len(steps) else None,
        )
    return neighbours
