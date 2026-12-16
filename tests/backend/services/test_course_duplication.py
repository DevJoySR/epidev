"""Vérifie la copie d'une leçon : brouillon seulement, contrôle sous le verrou d'écriture."""

import threading
import time
from contextlib import closing

import pytest

from backend.services.course_duplication import (
    LessonDuplicationOutcome,
    duplicate_lesson,
)
from common.data_query import load_query
from common.database import get_connection

# le temps laissé à la copie pour démarrer et buter sur le verrou
LOCK_HOLD_SECONDS = 0.5


@pytest.fixture
def draft_lessons(database_file):
    # brouillon : L1 puis L2 dans le parcours
    with closing(get_connection(database_file)) as connection:
        with connection:
            course_id = connection.execute(
                load_query("courses/insert_course"),
                {"title": "Brouillon", "description": None, "category": None},
            ).lastrowid
            lesson_ids = []
            for position, title in enumerate(("L1", "L2"), start=1):
                lesson_id = connection.execute(
                    load_query("lessons/insert_lesson"),
                    {
                        "course_id": course_id,
                        "title": title,
                        "html_content": "<p>x</p>",
                        "kind": "normal",
                        "unlock_threshold": None,
                    },
                ).lastrowid
                connection.execute(
                    load_query("steps/insert_course_step"),
                    {
                        "course_id": course_id,
                        "position": position,
                        "lesson_id": lesson_id,
                        "quiz_id": None,
                    },
                )
                lesson_ids.append(lesson_id)
    return {"course": course_id, "lessons": lesson_ids}


def lesson_rows(database_file, course_id):
    with closing(get_connection(database_file)) as connection:
        return [
            tuple(row)
            for row in connection.execute(
                "SELECT l.id, l.title, s.position FROM lessons l "
                "LEFT JOIN course_steps s ON s.lesson_id = l.id "
                "WHERE l.course_id = ? ORDER BY l.id",
                (course_id,),
            )
        ]


def duplicate_while_another_writer_commits(app, database_file, lesson_id, write):
    # Une autre connexion prend le verrou d'écriture et prépare `write` ; la
    # copie démarre pendant ce temps, puis l'autre transaction est validée.
    results = []
    blocker = get_connection(database_file)
    try:
        blocker.execute("BEGIN IMMEDIATE")
        write(blocker)

        def copy():
            with app.app_context():
                results.append(duplicate_lesson(lesson_id))

        worker = threading.Thread(target=copy)
        worker.start()
        time.sleep(LOCK_HOLD_SECONDS)
        assert results == []
        blocker.commit()
        worker.join(timeout=10)
    finally:
        blocker.close()
    return results[0]


def test_copy_in_a_draft_is_inserted_after_its_source(app, database_file, draft_lessons):
    with app.app_context():
        duplication = duplicate_lesson(draft_lessons["lessons"][0])

    assert duplication.outcome is LessonDuplicationOutcome.DONE
    assert duplication.course_id == draft_lessons["course"]
    assert [row[1:] for row in lesson_rows(database_file, draft_lessons["course"])] == [
        ("L1", 1),
        ("L2", 3),
        ("L1 (copie)", 2),
    ]


def test_publication_committed_during_the_copy_makes_it_refused(
    app, database_file, draft_lessons
):
    before = lesson_rows(database_file, draft_lessons["course"])

    duplication = duplicate_while_another_writer_commits(
        app,
        database_file,
        draft_lessons["lessons"][0],
        lambda connection: connection.execute(
            load_query("courses/update_course_publication"),
            {"id": draft_lessons["course"], "is_published": 1},
        ),
    )

    assert duplication.outcome is LessonDuplicationOutcome.PUBLISHED_COURSE
    assert lesson_rows(database_file, draft_lessons["course"]) == before


def test_first_completion_committed_during_the_copy_makes_it_refused(
    app, database_file, draft_lessons, create_user
):
    student_id = create_user(email="eleve@epitech.eu")
    before = lesson_rows(database_file, draft_lessons["course"])

    duplication = duplicate_while_another_writer_commits(
        app,
        database_file,
        draft_lessons["lessons"][1],
        # complétion écrite avant la dépublication du cours : la requête de
        # l'élève refuserait une leçon de brouillon
        lambda connection: connection.execute(
            "INSERT INTO lesson_completions (user_id, lesson_id) VALUES (?, ?)",
            (student_id, draft_lessons["lessons"][0]),
        ),
    )

    assert duplication.outcome is LessonDuplicationOutcome.STARTED_COURSE
    assert lesson_rows(database_file, draft_lessons["course"]) == before


def test_special_and_unknown_lessons_are_not_copied(app, database_file, draft_lessons):
    with closing(get_connection(database_file)) as connection:
        with connection:
            bonus_id = connection.execute(
                load_query("lessons/insert_lesson"),
                {
                    "course_id": draft_lessons["course"],
                    "title": "Bonus",
                    "html_content": "<p>b</p>",
                    "kind": "bonus",
                    "unlock_threshold": 100,
                },
            ).lastrowid
    before = lesson_rows(database_file, draft_lessons["course"])

    with app.app_context():
        special = duplicate_lesson(bonus_id)
        unknown = duplicate_lesson(999999)

    assert special.outcome is LessonDuplicationOutcome.SPECIAL_LESSON
    assert unknown.outcome is LessonDuplicationOutcome.NOT_FOUND
    assert lesson_rows(database_file, draft_lessons["course"]) == before
