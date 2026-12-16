"""Vérifie les lectures du professeur (`services/teacher_space.py`)."""

import sqlite3

import pytest

from backend.security import UserLevel
from backend.services import teacher_space


@pytest.fixture
def teacher_of(app, create_user, assign_teacher_group):
    # crée un professeur et lui attribue les groupes donnés
    emails = iter(f"prof{i}@epitech.eu" for i in range(1, 10))

    def create_teacher(*group_ids):
        teacher_id = create_user(email=next(emails), level=UserLevel.TEACHER)
        for group_id in group_ids:
            assign_teacher_group(teacher_id, group_id)
        return teacher_id

    return create_teacher


def test_dashboard_counts_only_the_students_of_its_groups(
    app, teaching_data, teacher_of
):
    teacher_id = teacher_of(teaching_data["group_a"])

    with app.app_context():
        dashboard = teacher_space.load_dashboard(teacher_id)

    assert dashboard.summary["student_count"] == 1
    assert dashboard.summary["group_count"] == 1
    assert [row["first_name"] for row in dashboard.recent_results] == ["Alice"]


def test_dashboard_of_a_teacher_without_group_is_empty(app, teacher_of):
    teacher_id = teacher_of()

    with app.app_context():
        dashboard = teacher_space.load_dashboard(teacher_id)

    assert dashboard.summary["student_count"] == 0
    assert dashboard.recent_results == ()
    assert dashboard.group_progress == ()


def test_lists_cover_every_assigned_group(app, teaching_data, teacher_of):
    teacher_id = teacher_of(teaching_data["group_a"], teaching_data["group_b"])

    with app.app_context():
        groups = teacher_space.list_teacher_groups(teacher_id)
        students = teacher_space.list_students(teacher_id)
        results = teacher_space.list_results(teacher_id)

    assert [group["name"] for group in groups] == ["Web A", "Web B"]
    assert {row["first_name"] for row in students} == {"Alice", "Bob"}
    assert {(row["first_name"], row["status"]) for row in results} == {
        ("Alice", "passed"),
        ("Bob", "failed"),
    }


def test_students_of_another_group_are_never_read(
    app, teaching_data, teacher_of
):
    teacher_id = teacher_of(teaching_data["group_a"])

    with app.app_context():
        students = teacher_space.list_students(teacher_id)
        filtered = teacher_space.list_students(
            teacher_id, teaching_data["group_b"]
        )
        results = teacher_space.list_results(teacher_id)

    assert {row["first_name"] for row in students} == {"Alice"}
    assert filtered == []
    assert {row["first_name"] for row in results} == {"Alice"}


def test_group_courses_include_drafts_and_progress_only_published(
    app, teaching_data, teacher_of
):
    teacher_id = teacher_of(teaching_data["group_a"])

    with app.app_context():
        courses = teacher_space.list_group_courses(teacher_id)
        progress = teacher_space.list_group_progress(teacher_id)

    assert {row["course_title"] for row in courses} == {"Python", "Brouillon"}
    assert {
        row["course_id"]: row["average_progress_percent"] for row in progress
    } == {teaching_data["python"]: 100}


def test_groups_with_student_count_only_cover_the_assigned_groups(
    app, teaching_data, teacher_of
):
    teacher_id = teacher_of(teaching_data["group_a"])

    with app.app_context():
        groups = teacher_space.list_teacher_groups_with_student_count(
            teacher_id
        )

    assert [(group["name"], group["student_count"]) for group in groups] == [
        ("Web A", 1)
    ]


def test_search_filters_the_rows_by_student_or_course_without_case(
    app, teaching_data, teacher_of
):
    teacher_id = teacher_of(teaching_data["group_a"], teaching_data["group_b"])

    with app.app_context():
        rows = teacher_space.list_students(teacher_id)
    found = {
        search: [
            row["first_name"]
            for row in teacher_space.filter_students_by_search(rows, search)
        ]
        for search in ("  ALICE ", "bob", "python", "", "zzz")
    }

    assert found == {
        "  ALICE ": ["Alice"],
        "bob": ["Bob"],
        "python": ["Alice", "Bob"],
        "": ["Alice", "Bob"],
        "zzz": [],
    }


def test_a_database_error_is_propagated(app, teacher_of, monkeypatch):
    teacher_id = teacher_of()

    def broken_connection(*args, **kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(
        "backend.services.teacher_space.get_connection", broken_connection
    )
    with app.app_context(), pytest.raises(sqlite3.OperationalError):
        teacher_space.list_teacher_groups(teacher_id)
