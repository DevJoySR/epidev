"""Aperçu administrateur d'un QCM importé, bonnes réponses comprises."""

import logging
import sqlite3
from contextlib import closing
from dataclasses import dataclass

from flask import current_app

from common.data_query import load_query
from common.database import get_connection

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PreviewOption:
    """Choix d'une question, avec l'indication de bonne réponse."""

    position: int
    text: str
    is_correct: bool


@dataclass(frozen=True)
class PreviewQuestion:
    """Question d'un QCM, dans l'ordre, avec ses choix."""

    position: int
    text: str
    code_snippet: str | None
    is_multiple: bool
    lesson_title: str | None
    options: tuple[PreviewOption, ...]


@dataclass(frozen=True)
class QuizPreview:
    """QCM, cours, place dans le parcours et questions avec leurs choix."""

    quiz: sqlite3.Row
    course: sqlite3.Row
    # Position du bloc du QCM dans le parcours (None s'il n'en a pas).
    position: int | None
    is_final: bool
    questions: tuple[PreviewQuestion, ...]


def load_quiz_preview(quiz_id: int) -> QuizPreview | None:
    """Charge un QCM avec ses questions et ses bonnes réponses.

    Réservé à l'administrateur : les requêtes lues ici exposent
    `is_correct` et n'ont aucun contrôle d'accès. Côté élève, seules les
    requêtes `_and_user` sont utilisées, qui ne renvoient jamais
    `is_correct`.

    Args:
        quiz_id: Identifiant du QCM, venu de l'adresse.

    Returns:
        L'aperçu du QCM, ou None s'il n'existe pas.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        quiz = connection.execute(
            load_query("qcm/get_quiz_by_id"), {"id": quiz_id}
        ).fetchone()
        if quiz is None:
            logger.info("Preview of an unknown quiz")
            preview = None
        else:
            preview = _build_preview(connection, quiz)
    return preview


def list_course_quizzes(course_id: int) -> list[sqlite3.Row]:
    """Liste les QCM d'un cours, dans l'ordre de leurs blocs.

    Elle sert à relier l'aperçu d'un cours à l'aperçu de chacun de ses QCM.
    Seuls le titre, la position, le seuil et le caractère repassable sont
    lus, jamais les réponses.

    Args:
        course_id: Identifiant du cours.

    Returns:
        Les QCM du cours (`id`, `position`, `title`, `pass_threshold`,
        `is_retakable`).

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        quizzes = connection.execute(
            load_query("qcm/list_quizzes_by_course"), {"course_id": course_id}
        ).fetchall()
    logger.debug("Quizzes of course %d listed: %d", course_id, len(quizzes))
    return quizzes


def _build_preview(
    connection: sqlite3.Connection, quiz: sqlite3.Row
) -> QuizPreview:
    """Rassemble le cours, la place du QCM et ses questions.

    Le QCM final est celui du dernier bloc du parcours : un QCM placé plus
    tôt est un QCM intermédiaire.

    Args:
        connection: Connexion ouverte sur la base.
        quiz: Ligne du QCM.

    Returns:
        L'aperçu du QCM.
    """
    course = connection.execute(
        load_query("courses/get_course_by_id"), {"id": quiz["course_id"]}
    ).fetchone()
    positions = [
        step["position"]
        for step in connection.execute(
            load_query("steps/list_course_steps_by_course"),
            {"course_id": quiz["course_id"]},
        ).fetchall()
        if step["position"] is not None
    ]
    quiz_positions = [
        step["position"]
        for step in connection.execute(
            load_query("qcm/list_quizzes_by_course"),
            {"course_id": quiz["course_id"]},
        ).fetchall()
        if step["id"] == quiz["id"]
    ]
    position = quiz_positions[0] if quiz_positions else None
    logger.info("Quiz %d preview loaded", quiz["id"])
    return QuizPreview(
        quiz=quiz,
        course=course,
        position=position,
        is_final=position is not None and position == max(positions),
        questions=_preview_questions(connection, quiz["id"]),
    )


def _preview_questions(
    connection: sqlite3.Connection, quiz_id: int
) -> tuple[PreviewQuestion, ...]:
    """Lit les questions d'un QCM et leurs choix, dans l'ordre.

    Les choix sont lus en une requête pour tout le QCM, puis rangés sous
    leur question.

    Args:
        connection: Connexion ouverte sur la base.
        quiz_id: Identifiant du QCM.

    Returns:
        Les questions, chacune avec ses choix.
    """
    questions = connection.execute(
        load_query("qcm/list_questions_by_quiz"), {"quiz_id": quiz_id}
    ).fetchall()
    options = connection.execute(
        load_query("qcm/list_options_with_is_correct_by_quiz"),
        {"quiz_id": quiz_id},
    ).fetchall()
    logger.debug("Quiz %d: %d questions read", quiz_id, len(questions))
    return tuple(
        PreviewQuestion(
            position=question["position"],
            text=question["text"],
            code_snippet=question["code_snippet"],
            is_multiple=bool(question["is_multiple"]),
            lesson_title=question["lesson_title"],
            options=tuple(
                PreviewOption(
                    option["position"],
                    option["text"],
                    bool(option["is_correct"]),
                )
                for option in options
                if option["question_id"] == question["id"]
            ),
        )
        for question in questions
    )
