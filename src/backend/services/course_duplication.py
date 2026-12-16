"""Duplication des cours et des leçons pour l'administration."""

import logging
import secrets
import shutil
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from flask import current_app

from backend.course_html import MAX_LESSON_TITLE_LENGTH
from backend.services.course_import import course_directory
from common.data_query import load_query
from common.database import get_connection

logger = logging.getLogger(__name__)

COPY_SUFFIX = " (copie)"
NORMAL_LESSON_KIND = "normal"
SUPPORTED_MEDIA_SUFFIXES = frozenset({".png", ".mp4"})
LESSON_COPY_QUERY = "lessons/insert_lesson_copy_unless_course_published_or_started"


class CourseDuplicationStorageError(RuntimeError):
    """Copie d'un cours ou d'une leçon impossible à enregistrer."""


class LessonDuplicationOutcome(Enum):
    """Issue d'une demande de copie de leçon, traduite en message."""

    DONE = "done"
    NOT_FOUND = "not_found"
    SPECIAL_LESSON = "special_lesson"
    PUBLISHED_COURSE = "published_course"
    STARTED_COURSE = "started_course"


@dataclass(frozen=True)
class LessonDuplication:
    """Résultat d'une copie de leçon : issue et cours de la leçon source."""

    outcome: LessonDuplicationOutcome
    course_id: int | None = None


def duplicate_course(course_id: int) -> int | None:
    """Copie un cours, son parcours, ses QCM et ses médias en brouillon.

    Les groupes, les tentatives, les certificats et les progressions ne sont
    pas copiés ; le nouveau cours reste donc invisible aux étudiants.

    Args:
        course_id: Identifiant du cours source.

    Returns:
        Identifiant du cours créé, ou None si le cours source est inconnu.

    Raises:
        CourseDuplicationStorageError: Si SQLite ou le disque refuse la copie.
    """
    copy_directory: Path | None = None
    try:
        with closing(
            get_connection(current_app.config["DATABASE"])
        ) as connection:
            with connection:
                source = connection.execute(
                    load_query("courses/get_course_by_id"), {"id": course_id}
                ).fetchone()
                if source is None:
                    copied_course_id = None
                else:
                    copied_course_id = _insert_course_copy(
                        connection, course_id
                    )
                    copy_directory = _copy_course_assets(
                        connection, course_id, copied_course_id
                    )
                    lesson_ids = _copy_lessons(
                        connection, course_id, copied_course_id
                    )
                    quiz_ids = _copy_quizzes(
                        connection, course_id, copied_course_id, lesson_ids
                    )
                    _copy_course_steps(
                        connection, course_id, copied_course_id,
                        lesson_ids, quiz_ids,
                    )
        if copied_course_id is None:
            logger.info("Course duplication requested for an unknown course")
        else:
            logger.info(
                "Course %d duplicated as course %d",
                course_id,
                copied_course_id,
            )
        return copied_course_id
    except (OSError, sqlite3.Error) as err:
        logger.exception("Course %d duplication failed", course_id)
        try:
            _remove_partial_copy(copy_directory)
        except OSError as cleanup_error:
            raise CourseDuplicationStorageError(
                "La copie a échoué et ses fichiers temporaires n'ont pas pu "
                "être supprimés."
            ) from cleanup_error
        raise CourseDuplicationStorageError(
            "La copie du cours n'a pas pu être enregistrée."
        ) from err


def duplicate_lesson(lesson_id: int) -> LessonDuplication:
    """Copie une leçon normale à la suite de son bloc, dans un brouillon.

    La copie est refusée si le cours est publié, ou s'il est en brouillon
    mais déjà commencé par un élève (cours dépublié) : insérer un bloc dans
    un parcours suivi ferait régresser la progression et verrouillerait des
    QCM déjà réussis. Le contrôle et l'écriture se font sous le même verrou
    d'écriture. Les leçons spéciales sont exclues (une de chaque type).

    Args:
        lesson_id: Identifiant de la leçon source.

    Returns:
        L'issue de la demande et le cours de la leçon source.

    Raises:
        CourseDuplicationStorageError: Si SQLite refuse la copie.
    """
    try:
        with closing(
            get_connection(current_app.config["DATABASE"])
        ) as connection:
            with connection:
                duplication = _duplicate_lesson_in_transaction(
                    connection, lesson_id
                )
    except sqlite3.Error as err:
        logger.exception("Lesson %d duplication failed", lesson_id)
        raise CourseDuplicationStorageError(
            "La copie de la leçon n'a pas pu être enregistrée."
        ) from err
    logger.info(
        "Lesson %d duplication: %s", lesson_id, duplication.outcome.name
    )
    return duplication


def _duplicate_lesson_in_transaction(
    connection: sqlite3.Connection, lesson_id: int
) -> LessonDuplication:
    """Vérifie la leçon et son cours, puis insère sa copie et son bloc.

    Args:
        connection: Connexion dans une transaction ouverte.
        lesson_id: Identifiant de la leçon source.

    Returns:
        L'issue de la demande et le cours de la leçon source.

    Raises:
        sqlite3.Error: Si SQLite refuse une lecture ou une écriture.
    """
    source = connection.execute(
        load_query("lessons/get_lesson_by_id"), {"id": lesson_id}
    ).fetchone()
    if source is None:
        duplication = LessonDuplication(LessonDuplicationOutcome.NOT_FOUND)
    elif source["kind"] != NORMAL_LESSON_KIND:
        duplication = LessonDuplication(
            LessonDuplicationOutcome.SPECIAL_LESSON, source["course_id"]
        )
    else:
        copied_lesson_id = _insert_lesson_copy(connection, source)
        if copied_lesson_id is None:
            duplication = LessonDuplication(
                _lesson_copy_refusal(connection, source["course_id"]),
                source["course_id"],
            )
        else:
            _insert_copied_lesson_step(connection, source, copied_lesson_id)
            duplication = LessonDuplication(
                LessonDuplicationOutcome.DONE, source["course_id"]
            )
    logger.debug("Lesson duplication checked: %s", duplication.outcome.name)
    return duplication


def _lesson_copy_refusal(
    connection: sqlite3.Connection, course_id: int
) -> LessonDuplicationOutcome:
    """Donne le motif d'une copie refusée, relu sous le verrou d'écriture.

    Args:
        connection: Connexion dont la transaction détient le verrou.
        course_id: Identifiant du cours de la leçon source.

    Returns:
        PUBLISHED_COURSE si le cours est publié, STARTED_COURSE sinon (un
        élève a déjà terminé une leçon ou tenté un QCM du cours).
    """
    course = connection.execute(
        load_query("courses/get_course_by_id"), {"id": course_id}
    ).fetchone()
    if course["is_published"]:
        refusal = LessonDuplicationOutcome.PUBLISHED_COURSE
    else:
        refusal = LessonDuplicationOutcome.STARTED_COURSE
    logger.info("Lesson copy refused in course %d: %s", course_id, refusal.name)
    return refusal


def _insert_course_copy(
    connection: sqlite3.Connection, course_id: int
) -> int:
    """Crée la ligne du nouveau cours à partir du cours source.

    Args:
        connection: Connexion dans une transaction.
        course_id: Identifiant du cours source.

    Returns:
        Identifiant de la copie créée.
    """
    cursor = connection.execute(
        load_query("courses/insert_course_copy"), {"id": course_id}
    )
    logger.debug("Copied course row inserted")
    return int(cursor.lastrowid)


def _copy_course_assets(
    connection: sqlite3.Connection, course_id: int, copied_course_id: int
) -> Path | None:
    """Copie les médias physiques et leurs lignes de métadonnées.

    Args:
        connection: Connexion dans la transaction.
        course_id: Identifiant du cours source.
        copied_course_id: Identifiant du nouveau cours.

    Returns:
        Dossier de destination, ou None si aucun média n'existe.

    Raises:
        OSError: Si un média manque ou ne peut pas être copié.
        sqlite3.Error: Si les métadonnées ne peuvent pas être insérées.
    """
    assets = connection.execute(
        load_query("assets/list_course_assets_by_course"),
        {"course_id": course_id},
    ).fetchall()
    if not assets:
        copy_directory = None
    else:
        upload_folder = Path(current_app.config["UPLOAD_FOLDER"])
        source_directory = course_directory(upload_folder, course_id).resolve()
        copy_directory = course_directory(
            upload_folder, copied_course_id
        ).resolve()
        copy_directory.mkdir(parents=True, exist_ok=False)
        _copy_asset_rows(
            connection, assets, source_directory, copy_directory,
            copied_course_id,
        )
    logger.debug("Copied %d course asset(s)", len(assets))
    return copy_directory


def _copy_asset_rows(
    connection: sqlite3.Connection,
    assets: list[sqlite3.Row],
    source_directory: Path,
    copy_directory: Path,
    copied_course_id: int,
) -> None:
    """Copie chaque fichier avec un nouveau nom opaque.

    Args:
        connection: Connexion dans la transaction.
        assets: Métadonnées des médias source.
        source_directory: Dossier résolu du cours original.
        copy_directory: Dossier résolu de la copie.
        copied_course_id: Identifiant du nouveau cours.

    Returns:
        None

    Raises:
        OSError: Si un chemin source ou une écriture est invalide.
        sqlite3.Error: Si une métadonnée ne peut pas être enregistrée.
    """
    for asset in assets:
        suffix = Path(asset["stored_name"]).suffix.lower()
        if suffix not in SUPPORTED_MEDIA_SUFFIXES:
            logger.error("Unsupported stored media suffix during duplication")
            raise OSError("Un média du cours a un format non pris en charge.")
        source_path = (source_directory / asset["stored_name"]).resolve()
        if not source_path.is_relative_to(source_directory) or not source_path.is_file():
            logger.error("Course media missing during duplication")
            raise OSError("Un média source du cours est introuvable.")
        copied_name = f"{secrets.token_hex(16)}{suffix}"
        shutil.copyfile(source_path, copy_directory / copied_name)
        connection.execute(
            load_query("assets/insert_course_asset"),
            {
                "course_id": copied_course_id,
                "kind": asset["kind"],
                "file_name": asset["file_name"],
                "stored_name": copied_name,
                "mime_type": asset["mime_type"],
                "size_bytes": asset["size_bytes"],
            },
        )
    logger.debug("Course media files and metadata copied")


def _copy_lessons(
    connection: sqlite3.Connection, course_id: int, copied_course_id: int
) -> dict[int, int]:
    """Copie les leçons et retourne la correspondance de leurs identifiants.

    Args:
        connection: Connexion dans la transaction.
        course_id: Identifiant du cours source.
        copied_course_id: Identifiant du nouveau cours.

    Returns:
        Correspondance identifiant source vers identifiant copié.
    """
    lessons = connection.execute(
        load_query("lessons/list_lessons_by_course"),
        {"course_id": course_id},
    ).fetchall()
    lesson_ids = {}
    for lesson in lessons:
        cursor = connection.execute(
            load_query("lessons/insert_lesson"),
            {
                "course_id": copied_course_id,
                "title": lesson["title"],
                "html_content": lesson["html_content"],
                "kind": lesson["kind"],
                "unlock_threshold": lesson["unlock_threshold"],
            },
        )
        lesson_ids[lesson["id"]] = int(cursor.lastrowid)
    logger.debug("Copied %d lesson(s)", len(lesson_ids))
    return lesson_ids


def _copy_quizzes(
    connection: sqlite3.Connection,
    course_id: int,
    copied_course_id: int,
    lesson_ids: dict[int, int],
) -> dict[int, int]:
    """Copie les QCM, questions, choix et leurs références aux leçons.

    Args:
        connection: Connexion dans une transaction.
        course_id: Identifiant du cours source.
        copied_course_id: Identifiant du nouveau cours.
        lesson_ids: Correspondance des identifiants de leçons.

    Returns:
        Correspondance identifiant de QCM source vers copie.
    """
    quizzes = connection.execute(
        load_query("qcm/list_quizzes_by_course"),
        {"course_id": course_id},
    ).fetchall()
    quiz_ids = {}
    for quiz in quizzes:
        cursor = connection.execute(
            load_query("qcm/insert_quiz"),
            {
                "course_id": copied_course_id,
                "title": quiz["title"],
                "pass_threshold": quiz["pass_threshold"],
                "is_retakable": quiz["is_retakable"],
            },
        )
        copied_quiz_id = int(cursor.lastrowid)
        quiz_ids[quiz["id"]] = copied_quiz_id
        _copy_quiz_questions(
            connection, quiz["id"], copied_quiz_id, lesson_ids
        )
    logger.debug("Copied %d quiz(zes)", len(quiz_ids))
    return quiz_ids


def _copy_quiz_questions(
    connection: sqlite3.Connection,
    quiz_id: int,
    copied_quiz_id: int,
    lesson_ids: dict[int, int],
) -> None:
    """Copie les questions et leurs choix sans les réponses d'élèves.

    Args:
        connection: Connexion dans une transaction.
        quiz_id: Identifiant du QCM source.
        copied_quiz_id: Identifiant du QCM copié.
        lesson_ids: Correspondance des identifiants de leçons.

    Returns:
        None
    """
    questions = connection.execute(
        load_query("qcm/list_questions_by_quiz"), {"quiz_id": quiz_id}
    ).fetchall()
    options = connection.execute(
        load_query("qcm/list_options_with_is_correct_by_quiz"),
        {"quiz_id": quiz_id},
    ).fetchall()
    options_by_question: dict[int, list[sqlite3.Row]] = {}
    for option in options:
        options_by_question.setdefault(option["question_id"], []).append(option)
    for question in questions:
        cursor = connection.execute(
            load_query("qcm/insert_question"),
            {
                "quiz_id": copied_quiz_id,
                "position": question["position"],
                "text": question["text"],
                "code_snippet": question["code_snippet"],
                "is_multiple": question["is_multiple"],
                "lesson_id": lesson_ids.get(question["lesson_id"]),
            },
        )
        _copy_question_options(
            connection, cursor.lastrowid,
            options_by_question.get(question["id"], []),
        )
    logger.debug("Copied %d question(s)", len(questions))


def _copy_question_options(
    connection: sqlite3.Connection,
    copied_question_id: int,
    options: list[sqlite3.Row],
) -> None:
    """Copie les propositions et leur indicateur de bonne réponse.

    Args:
        connection: Connexion dans une transaction.
        copied_question_id: Identifiant de la question copiée.
        options: Propositions de la question source.

    Returns:
        None
    """
    for option in options:
        connection.execute(
            load_query("qcm/insert_option"),
            {
                "question_id": copied_question_id,
                "position": option["position"],
                "text": option["text"],
                "is_correct": option["is_correct"],
            },
        )
    logger.debug("Copied %d answer option(s)", len(options))


def _copy_course_steps(
    connection: sqlite3.Connection,
    course_id: int,
    copied_course_id: int,
    lesson_ids: dict[int, int],
    quiz_ids: dict[int, int],
) -> None:
    """Reconstruit l'ordre des blocs dans le cours dupliqué.

    Args:
        connection: Connexion dans une transaction.
        course_id: Identifiant du cours source.
        copied_course_id: Identifiant du nouveau cours.
        lesson_ids: Correspondance des identifiants de leçons.
        quiz_ids: Correspondance des identifiants de QCM.

    Returns:
        None
    """
    steps = connection.execute(
        load_query("steps/list_course_steps_by_course"),
        {"course_id": course_id},
    ).fetchall()
    for step in steps:
        if step["position"] is not None:
            connection.execute(
                load_query("steps/insert_course_step"),
                {
                    "course_id": copied_course_id,
                    "position": step["position"],
                    "lesson_id": lesson_ids.get(step["lesson_id"]),
                    "quiz_id": quiz_ids.get(step["quiz_id"]),
                },
            )
    logger.debug("Copied %d course step(s)", len(steps))


def _insert_lesson_copy(
    connection: sqlite3.Connection, source: sqlite3.Row
) -> int | None:
    """Insère une leçon normale avec un titre distinctif, dans un brouillon.

    Première écriture de la transaction, l'insertion prend le verrou
    d'écriture de SQLite puis vérifie que le cours est un brouillon sans
    activité d'élève : une publication concurrente ne peut pas s'intercaler.

    Args:
        connection: Connexion dans une transaction.
        source: Leçon normale lue depuis SQLite.

    Returns:
        Identifiant de la nouvelle leçon, ou None si le cours est publié ou
        déjà commencé par un élève (rien n'est écrit).
    """
    existing_titles = {
        row["title"]
        for row in connection.execute(
            load_query("lessons/list_lessons_by_course"),
            {"course_id": source["course_id"]},
        ).fetchall()
    }
    title = _available_copy_title(source["title"], existing_titles)
    cursor = connection.execute(
        load_query(LESSON_COPY_QUERY),
        {
            "course_id": source["course_id"],
            "title": title,
            "html_content": source["html_content"],
        },
    )
    if cursor.rowcount == 1:
        copied_lesson_id = int(cursor.lastrowid)
        logger.debug("Lesson copy row inserted")
    else:
        copied_lesson_id = None
        logger.debug("Lesson copy refused by the course state")
    return copied_lesson_id


def _available_copy_title(title: str, existing_titles: set[str]) -> str:
    """Construit un titre disponible qui respecte la taille maximale.

    Args:
        title: Titre de la leçon source.
        existing_titles: Titres déjà utilisés dans le cours.

    Returns:
        Titre de copie disponible.
    """
    base = title[: MAX_LESSON_TITLE_LENGTH - len(COPY_SUFFIX)].rstrip()
    candidate = f"{base}{COPY_SUFFIX}"
    copy_number = 2
    while candidate in existing_titles:
        numbered_suffix = f" (copie {copy_number})"
        candidate = (
            f"{title[: MAX_LESSON_TITLE_LENGTH - len(numbered_suffix)].rstrip()}"
            f"{numbered_suffix}"
        )
        copy_number += 1
    logger.debug("Unique lesson copy title prepared")
    return candidate


def _insert_copied_lesson_step(
    connection: sqlite3.Connection,
    source: sqlite3.Row,
    copied_lesson_id: int,
) -> None:
    """Insère la copie après son origine sans déplacer le QCM final.

    Args:
        connection: Connexion dans une transaction.
        source: Leçon à copier.
        copied_lesson_id: Identifiant de la copie.

    Returns:
        None
    """
    steps = connection.execute(
        load_query("steps/list_course_steps_by_course"),
        {"course_id": source["course_id"]},
    ).fetchall()
    copied_steps = [
        (row["lesson_id"], row["quiz_id"])
        for row in steps
        if row["position"] is not None
    ]
    source_step = (source["id"], None)
    insertion_index = copied_steps.index(source_step) + 1
    copied_steps.insert(insertion_index, (copied_lesson_id, None))
    connection.execute(
        load_query("steps/delete_course_steps_by_course"),
        {"course_id": source["course_id"]},
    )
    for position, (lesson_id, quiz_id) in enumerate(copied_steps, start=1):
        connection.execute(
            load_query("steps/insert_course_step"),
            {
                "course_id": source["course_id"],
                "position": position,
                "lesson_id": lesson_id,
                "quiz_id": quiz_id,
            },
        )
    logger.debug("Copied lesson inserted after its source step")


def _remove_partial_copy(copy_directory: Path | None) -> None:
    """Supprime les médias d'une copie dont la transaction a été annulée.

    Args:
        copy_directory: Dossier créé pour les médias, éventuellement absent.

    Returns:
        None

    Raises:
        OSError: Si le dossier temporaire ne peut pas être nettoyé.
    """
    if copy_directory is not None and copy_directory.exists():
        try:
            shutil.rmtree(copy_directory)
        except OSError:
            logger.exception("Partial course media cleanup failed")
            raise
    else:
        logger.debug("No partial course media to remove")
