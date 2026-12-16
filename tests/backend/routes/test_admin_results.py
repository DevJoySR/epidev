"""Vérifie la page « Notes et résultats » de l'administrateur (SCRUM-17, `routes/admin.py`)."""

from contextlib import closing
from http import HTTPStatus

import pytest

from backend.security import UserLevel
from common.data_query import load_query
from common.database import get_connection

RESULTS_PAGE = "/admin/notes-resultats"


@pytest.fixture
def class_results(database_file, create_user):
    # Web A : un cours publié et ouvert de deux QCM (seuil 70), trois élèves
    with closing(get_connection(database_file)) as connection, connection:

        def run(name, values):
            return connection.execute(load_query(name), values)

        group_id = run("groups/insert_group", {"name": "Web A"}).lastrowid
        course_id = run(
            "courses/insert_course",
            {"title": "Python", "description": None, "category": None},
        ).lastrowid
        run("courses/update_course_publication",
            {"id": course_id, "is_published": 1})
        run("courses/insert_group_course",
            {"group_id": group_id, "course_id": course_id,
             "available_at": None})
        quiz_ids = []
        for position, title in enumerate(("QCM 1", "QCM final"), start=1):
            quiz_id = run(
                "qcm/insert_quiz",
                {"course_id": course_id, "title": title,
                 "pass_threshold": 70, "is_retakable": 1},
            ).lastrowid
            run("steps/insert_course_step",
                {"course_id": course_id, "position": position,
                 "lesson_id": None, "quiz_id": quiz_id})
            quiz_ids.append(quiz_id)
    students = {}
    for email in ("alice@epitech.eu", "bruno@epitech.eu", "chloe@epitech.eu"):
        student_id = create_user(email=email)
        students[email.split("@")[0]] = student_id
        with closing(get_connection(database_file)) as connection, connection:
            connection.execute(
                load_query("users/update_user_group"),
                {"id": student_id, "group_id": group_id},
            )
            connection.execute(
                "UPDATE users SET first_name = ?, last_name = ? WHERE id = ?",
                (email.split("@")[0].capitalize(), "Test", student_id),
            )
    return {"quizzes": quiz_ids, **students}


def add_attempt(database_file, user_id, quiz_id, score, submitted_at):
    # tentative soumise (score et réussite figés) ou en cours (submitted_at None)
    passed = None if submitted_at is None else int(score >= 70)
    with closing(get_connection(database_file)) as connection, connection:
        connection.execute(
            "INSERT INTO attempts (user_id, quiz_id, started_at, submitted_at, "
            "score_percent, passed, pass_threshold_at_submission) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                user_id,
                quiz_id,
                submitted_at or "2026-11-20 09:00:00",
                submitted_at,
                None if submitted_at is None else score,
                passed,
                None if submitted_at is None else 70,
            ),
        )


@pytest.fixture
def results_page(app, log_in, monkeypatch):
    # l'espion note ce que la vue envoie au gabarit
    pages = []

    def record_page(template_name, **context):
        pages.append((template_name, context))
        return f"page {template_name}"

    monkeypatch.setattr("backend.routes.admin.render_template", record_page)
    test_client = app.test_client()
    log_in(test_client, level=UserLevel.ADMIN)

    def open_page(**arguments):
        response = test_client.get(RESULTS_PAGE, query_string=arguments)
        assert response.status_code == HTTPStatus.OK
        return pages[-1][1]

    return open_page


def lines(context):
    return [
        (row["first_name"], row["quiz_title"], row["status"],
         row["best_score_percent"])
        for row in context["results"]
    ]


def test_failed_then_passed_is_passed_with_the_best_score(
    results_page, class_results, database_file
):
    first_quiz = class_results["quizzes"][0]
    add_attempt(database_file, class_results["alice"], first_quiz, 40,
                "2026-11-20 10:00:00")
    add_attempt(database_file, class_results["alice"], first_quiz, 90,
                "2026-11-21 10:00:00")

    assert ("Alice", "QCM 1", "passed", 90) in lines(results_page())


def test_passed_then_failed_stays_passed_with_the_best_score(
    results_page, class_results, database_file
):
    first_quiz = class_results["quizzes"][0]
    add_attempt(database_file, class_results["alice"], first_quiz, 85,
                "2026-11-20 10:00:00")
    add_attempt(database_file, class_results["alice"], first_quiz, 20,
                "2026-11-21 10:00:00")

    assert ("Alice", "QCM 1", "passed", 85) in lines(results_page())


def test_attempt_in_progress_and_no_attempt(
    results_page, class_results, database_file
):
    add_attempt(database_file, class_results["bruno"],
                class_results["quizzes"][0], 0, None)

    rows = lines(results_page())

    assert ("Bruno", "QCM 1", "in_progress", None) in rows
    assert ("Chloe", "QCM 1", "not_started", None) in rows


def test_course_with_two_quizzes_gives_two_lines_per_student(
    results_page, class_results
):
    rows = lines(results_page())

    assert [(name, quiz) for name, quiz, _, _ in rows] == [
        ("Alice", "QCM 1"), ("Alice", "QCM final"),
        ("Bruno", "QCM 1"), ("Bruno", "QCM final"),
        ("Chloe", "QCM 1"), ("Chloe", "QCM final"),
    ]


@pytest.fixture
def mixed_results(class_results, database_file):
    first_quiz, final_quiz = class_results["quizzes"]
    add_attempt(database_file, class_results["alice"], first_quiz, 90,
                "2026-11-20 10:00:00")
    add_attempt(database_file, class_results["alice"], final_quiz, 30,
                "2026-11-20 11:00:00")
    add_attempt(database_file, class_results["bruno"], first_quiz, 0, None)
    return class_results


def test_counters_are_computed_from_the_lines(results_page, mixed_results):
    assert results_page()["stats"] == {
        "total_results": 6,
        "passed": 1,
        "failed": 1,
        "in_progress": 1,
    }


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("passed", [("Alice", "QCM 1")]),
        ("failed", [("Alice", "QCM final")]),
        ("in_progress", [("Bruno", "QCM 1")]),
        ("not_started", [("Bruno", "QCM final"), ("Chloe", "QCM 1"),
                         ("Chloe", "QCM final")]),
    ],
)
def test_status_filter_keeps_only_that_status(
    results_page, mixed_results, status, expected
):
    context = results_page(status=status)

    assert [(name, quiz) for name, quiz, _, _ in lines(context)] == expected
    assert context["selected_status"] == status
    assert context["stats"]["total_results"] == 6


@pytest.mark.parametrize("status", ["unknown", "", "PASSED"])
def test_unknown_status_shows_everything(results_page, mixed_results, status):
    context = results_page(status=status)

    assert len(context["results"]) == 6
    assert context["selected_status"] == "all"


def test_search_by_name(results_page, mixed_results):
    context = results_page(q="  bruno ")

    assert {name for name, _, _, _ in lines(context)} == {"Bruno"}
    assert context["search"] == "bruno"


def test_overlong_search_is_cut(results_page, mixed_results):
    context = results_page(q="x" * 5000)

    assert len(context["search"]) == 100
    assert context["results"] == []


def test_page_shows_group_quiz_and_french_labels(
    app, log_in, mixed_results
):
    test_client = app.test_client()
    log_in(test_client, level=UserLevel.ADMIN)

    page = test_client.get(RESULTS_PAGE).get_data(as_text=True)

    for text in ("Groupe", "QCM final", "Web A", "90 %", "Réussi", "Échoué",
                 "En cours", "Non commencé", 'name="q"'):
        assert text in page


@pytest.mark.parametrize("level", [None, UserLevel.STUDENT, UserLevel.TEACHER])
def test_results_page_is_refused_to_the_other_roles(app, log_in, level):
    test_client = app.test_client()
    if level is not None:
        log_in(test_client, level=level)

    response = test_client.get(RESULTS_PAGE)

    assert response.status_code in (HTTPStatus.FOUND, HTTPStatus.FORBIDDEN)
    if level is None:
        assert "/login" in response.headers["Location"]
    else:
        assert response.status_code == HTTPStatus.FORBIDDEN


def test_page_shows_the_counters_and_labels_each_cell_for_mobile(
    app, log_in, mixed_results
):
    test_client = app.test_client()
    log_in(test_client, level=UserLevel.ADMIN)

    page = test_client.get(RESULTS_PAGE).get_data(as_text=True)

    assert 'class="results-counters"' in page
    for label in ("Étudiant", "Groupe", "Cours", "QCM", "Score", "Statut"):
        assert f'data-label="{label}"' in page
