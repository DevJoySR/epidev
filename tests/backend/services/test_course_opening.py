"""Vérifie l'ouverture d'un cours par groupe (SCRUM-31, `services/administration.py`)."""

from contextlib import closing

import pytest

from backend.security import UserLevel
from backend.services.administration import (
    AdminOutcome,
    announce_due_openings,
    assign_course_to_group,
    list_course_openings,
    set_course_publication,
    update_group_course_schedule,
)
from common.data_query import load_query
from common.database import get_connection

FUTURE_OPENING = "2099-06-01T10:00"
FUTURE_OPENING_UTC = "2099-06-01 08:00:00"
PAST_OPENING = "2020-01-01T10:00"


@pytest.fixture
def act(app):
    def call(function, *args):
        with app.app_context():
            return function(*args)

    return call


@pytest.fixture
def campus(database_file, create_user):
    # deux groupes avec un élève chacun, un cours en brouillon d'une leçon
    student_a = create_user(email="a@epitech.eu")
    student_b = create_user(email="b@epitech.eu")
    create_user(email="admin@epitech.eu", level=UserLevel.ADMIN)
    with closing(get_connection(database_file)) as connection, connection:

        def run(name, values):
            return connection.execute(load_query(name), values)

        group_a = run("groups/insert_group", {"name": "Web A"}).lastrowid
        group_b = run("groups/insert_group", {"name": "Web B"}).lastrowid
        run("users/update_user_group", {"id": student_a, "group_id": group_a})
        run("users/update_user_group", {"id": student_b, "group_id": group_b})
        course = run(
            "courses/insert_course",
            {"title": "Python", "description": None, "category": None},
        ).lastrowid
        lesson = run(
            "lessons/insert_lesson",
            {
                "course_id": course,
                "title": "Variables",
                "html_content": "<p>Bases</p>",
                "kind": "normal",
                "unlock_threshold": None,
            },
        ).lastrowid
        run(
            "steps/insert_course_step",
            {"course_id": course, "position": 1, "lesson_id": lesson,
             "quiz_id": None},
        )
    return {
        "group_a": group_a,
        "group_b": group_b,
        "student_a": student_a,
        "student_b": student_b,
        "course": course,
        "lesson": lesson,
    }


def rows(database_file, sql, values=()):
    with closing(get_connection(database_file)) as connection:
        return [tuple(row) for row in connection.execute(sql, values)]


def visible_courses(database_file, student_id):
    with closing(get_connection(database_file)) as connection:
        return [
            row["title"]
            for row in connection.execute(
                load_query("courses/list_courses_by_student"),
                {"user_id": student_id},
            )
        ]


def readable_lesson(database_file, lesson_id, student_id):
    with closing(get_connection(database_file)) as connection:
        return connection.execute(
            load_query("lessons/get_lesson_by_id_and_user"),
            {"id": lesson_id, "user_id": student_id},
        ).fetchone()


def opening_dates(database_file):
    return rows(
        database_file,
        "SELECT group_id, available_at FROM group_courses ORDER BY group_id",
    )


def notifications(database_file, notification_type):
    return rows(
        database_file,
        "SELECT user_id FROM notifications WHERE type = ? ORDER BY user_id",
        (notification_type,),
    )


def assign(act, campus, group_key, opening=None):
    return act(
        assign_course_to_group,
        str(campus[group_key]),
        str(campus["course"]),
        opening,
    )


def reschedule(act, campus, group_key, opening):
    return act(
        update_group_course_schedule,
        str(campus[group_key]),
        str(campus["course"]),
        opening,
    )


def test_future_opening_hides_the_course_and_its_lessons_from_the_group(
    act, campus, database_file
):
    assert act(set_course_publication, campus["course"], True) is (
        AdminOutcome.PUBLISHED
    )
    assert assign(act, campus, "group_a", FUTURE_OPENING) is AdminOutcome.DONE
    assert assign(act, campus, "group_b") is AdminOutcome.DONE

    assert visible_courses(database_file, campus["student_a"]) == []
    assert readable_lesson(
        database_file, campus["lesson"], campus["student_a"]
    ) is None
    assert visible_courses(database_file, campus["student_b"]) == ["Python"]
    assert readable_lesson(
        database_file, campus["lesson"], campus["student_b"]
    ) is not None


def test_course_becomes_visible_once_its_opening_date_is_past(
    act, campus, database_file
):
    act(set_course_publication, campus["course"], True)
    assign(act, campus, "group_a", FUTURE_OPENING)
    with closing(get_connection(database_file)) as connection, connection:
        connection.execute(
            "UPDATE group_courses SET available_at = '2000-01-01 00:00:00'"
        )

    assert visible_courses(database_file, campus["student_a"]) == ["Python"]
    assert readable_lesson(
        database_file, campus["lesson"], campus["student_a"]
    ) is not None


def test_two_groups_get_two_different_opening_hours(
    act, campus, database_file
):
    assign(act, campus, "group_a", "2099-06-01T10:00")
    assign(act, campus, "group_b", "2099-06-01T14:00")

    # heure d'été : Paris = UTC+2
    assert opening_dates(database_file) == [
        (campus["group_a"], "2099-06-01 08:00:00"),
        (campus["group_b"], "2099-06-01 12:00:00"),
    ]


def test_opening_date_can_be_changed_then_cleared(
    act, campus, database_file
):
    assign(act, campus, "group_a", FUTURE_OPENING)

    assert reschedule(act, campus, "group_a", "2099-12-01T09:30") is (
        AdminOutcome.DONE
    )
    # heure d'hiver : Paris = UTC+1
    assert opening_dates(database_file) == [
        (campus["group_a"], "2099-12-01 08:30:00")
    ]
    assert reschedule(act, campus, "group_a", "") is AdminOutcome.DONE
    assert opening_dates(database_file) == [(campus["group_a"], None)]


def test_change_of_an_unknown_association_is_not_found(act, campus):
    assert reschedule(act, campus, "group_a", FUTURE_OPENING) is (
        AdminOutcome.NOT_FOUND
    )


@pytest.mark.parametrize("opening", ["demain", "2099-06-01 10:00", "2150-01-01T10:00"])
def test_invalid_opening_date_is_refused_without_writing(
    act, campus, database_file, opening
):
    assert assign(act, campus, "group_a", opening) is AdminOutcome.INVALID
    assert opening_dates(database_file) == []
    assign(act, campus, "group_b", FUTURE_OPENING)

    assert reschedule(act, campus, "group_b", opening) is AdminOutcome.INVALID
    assert opening_dates(database_file) == [
        (campus["group_b"], FUTURE_OPENING_UTC)
    ]


def test_publication_announces_only_the_groups_already_open(
    act, campus, database_file
):
    assign(act, campus, "group_a", FUTURE_OPENING)
    assign(act, campus, "group_b")

    act(set_course_publication, campus["course"], True)

    assert notifications(database_file, "new_course") == [
        (campus["student_b"],)
    ]


def test_opening_is_announced_once_even_when_called_again(
    act, campus, database_file
):
    act(set_course_publication, campus["course"], True)
    assign(act, campus, "group_a", FUTURE_OPENING)
    assert act(announce_due_openings) == 0
    with closing(get_connection(database_file)) as connection, connection:
        connection.execute(
            "UPDATE group_courses SET available_at = '2000-01-01 00:00:00'"
        )

    assert act(announce_due_openings) == 1
    assert act(announce_due_openings) == 0
    assert act(announce_due_openings) == 0
    assert notifications(database_file, "new_course") == [
        (campus["student_a"],)
    ]


def test_assignment_of_a_published_course_without_date_is_announced_at_once(
    act, campus, database_file
):
    act(set_course_publication, campus["course"], True)

    assign(act, campus, "group_a")

    assert notifications(database_file, "new_course") == [
        (campus["student_a"],)
    ]


def test_postponed_published_course_sends_a_schedule_change_in_paris_time(
    act, campus, database_file
):
    act(set_course_publication, campus["course"], True)
    assign(act, campus, "group_a")

    reschedule(act, campus, "group_a", "2099-12-01T09:30")

    assert rows(
        database_file,
        "SELECT user_id, message FROM notifications "
        "WHERE type = 'schedule_change'",
    ) == [
        (
            campus["student_a"],
            "Le cours « Python » ouvrira le 01/12/2099 à 09:30.",
        )
    ]


def test_past_or_empty_new_date_announces_the_opening_without_duplicate(
    act, campus, database_file
):
    act(set_course_publication, campus["course"], True)
    assign(act, campus, "group_a", FUTURE_OPENING)

    reschedule(act, campus, "group_a", PAST_OPENING)
    reschedule(act, campus, "group_a", "")

    assert notifications(database_file, "new_course") == [
        (campus["student_a"],)
    ]
    assert notifications(database_file, "schedule_change") == []


def test_draft_course_never_notifies(act, campus, database_file):
    assign(act, campus, "group_a")
    reschedule(act, campus, "group_a", FUTURE_OPENING)
    act(announce_due_openings)

    assert rows(database_file, "SELECT COUNT(*) FROM notifications") == [(0,)]


def test_openings_are_listed_with_their_state_in_paris_time(
    act, campus, database_file
):
    assign(act, campus, "group_a", FUTURE_OPENING)
    assign(act, campus, "group_b")
    assert [opening["state"] for opening in act(list_course_openings)] == [
        "draft",
        "draft",
    ]

    act(set_course_publication, campus["course"], True)
    openings = act(list_course_openings)

    assert [
        (
            opening["group_name"],
            opening["state"],
            opening["opening_date"],
            opening["opening_input"],
        )
        for opening in openings
    ] == [
        ("Web A", "scheduled", "01/06/2099 à 10:00", FUTURE_OPENING),
        ("Web B", "open", None, ""),
    ]
