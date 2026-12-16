"""Vérifie l'aperçu administrateur d'un QCM (`services/quiz_preview.py`)."""

import json
from contextlib import closing

import pytest

from backend.services.quiz_import import import_quiz
from backend.services.quiz_preview import (
    PreviewOption,
    list_course_quizzes,
    load_quiz_preview,
)
from common.data_query import load_query
from common.database import get_connection


@pytest.fixture
def course_id(database_file):
    with closing(get_connection(database_file)) as connection:
        with connection:
            new_course_id = connection.execute(
                load_query("courses/insert_course"),
                {"title": "Python", "description": None, "category": None},
            ).lastrowid
            for position, title in enumerate(("L1", "L2"), start=1):
                lesson_id = connection.execute(
                    load_query("lessons/insert_lesson"),
                    {
                        "course_id": new_course_id,
                        "title": title,
                        "html_content": "<p>x</p>",
                        "kind": "normal",
                        "unlock_threshold": None,
                    },
                ).lastrowid
                connection.execute(
                    load_query("steps/insert_course_step"),
                    {
                        "course_id": new_course_id,
                        "position": position,
                        "lesson_id": lesson_id,
                        "quiz_id": None,
                    },
                )
    return new_course_id


@pytest.fixture
def import_document(app, course_id):
    def run(**fields):
        document = {
            "title": "QCM",
            "questions": [
                {
                    "question": "Q1 ?",
                    "answers": ["a", "b"],
                    "correct": ["b"],
                    "lesson": "L2",
                },
                {
                    "question": "Q2 ?",
                    "multiple": True,
                    "code": "print(1)",
                    "answers": ["x", "y", "z"],
                    "correct": ["x", "z"],
                },
            ],
            **fields,
        }
        with app.app_context():
            report = import_quiz(
                str(course_id), "qcm.json", json.dumps(document).encode()
            )
        return report.quiz_id

    return run


def test_preview_lists_questions_and_correct_answers_in_order(
    app, import_document
):
    quiz_id = import_document()

    with app.app_context():
        preview = load_quiz_preview(quiz_id)

    assert (preview.quiz["title"], preview.course["title"]) == (
        "QCM",
        "Python",
    )
    assert (preview.position, preview.is_final) == (3, True)
    assert [
        (q.position, q.text, q.is_multiple, q.code_snippet, q.lesson_title)
        for q in preview.questions
    ] == [
        (1, "Q1 ?", False, None, "L2"),
        (2, "Q2 ?", True, "print(1)", None),
    ]
    assert preview.questions[1].options == (
        PreviewOption(1, "x", True),
        PreviewOption(2, "y", False),
        PreviewOption(3, "z", True),
    )


def test_intermediate_quiz_is_not_the_final_quiz(app, import_document):
    quiz_id = import_document(after_lesson="L1")
    with app.app_context():
        preview = load_quiz_preview(quiz_id)
    assert (preview.position, preview.is_final) == (2, False)


def test_unknown_quiz_has_no_preview(app):
    with app.app_context():
        assert load_quiz_preview(999) is None


def test_course_quizzes_are_listed_in_journey_order(
    app, import_document, course_id
):
    final_id = import_document(title="Final")
    first_id = import_document(title="Intermédiaire", after_lesson="L1")

    with app.app_context():
        quizzes = list_course_quizzes(course_id)

    assert [(quiz["id"], quiz["position"]) for quiz in quizzes] == [
        (first_id, 2),
        (final_id, 4),
    ]
    assert all("is_correct" not in quiz.keys() for quiz in quizzes)
