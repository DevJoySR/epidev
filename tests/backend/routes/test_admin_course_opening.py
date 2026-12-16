"""Vérifie les formulaires d'ouverture d'un cours par groupe (SCRUM-31, `routes/admin.py`)."""

from contextlib import closing
from http import HTTPStatus

import pytest

from backend.security import SESSION_CSRF_TOKEN_KEY, UserLevel
from common.data_query import load_query
from common.database import get_connection

ASSIGN_URL = "/admin/groupes/associer-cours"
SCHEDULE_URL = "/admin/groupes/horaire-cours"
COURSES_PAGE = "/admin/cours-groupes"


@pytest.fixture
def opening_data(database_file):
    # un groupe et un cours publié d'une leçon, pas encore associés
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
        lesson_id = run(
            "lessons/insert_lesson",
            {
                "course_id": course_id,
                "title": "Variables",
                "html_content": "<p>Bases</p>",
                "kind": "normal",
                "unlock_threshold": None,
            },
        ).lastrowid
        run(
            "steps/insert_course_step",
            {"course_id": course_id, "position": 1, "lesson_id": lesson_id,
             "quiz_id": None},
        )
    return {"group": group_id, "course": course_id, "lesson": lesson_id}


def client_as(app, log_in, level):
    test_client = app.test_client()
    if level is not None:
        log_in(test_client, level=level)
    return test_client


def with_csrf(test_client, form):
    with test_client.session_transaction() as session:
        token = session.setdefault(SESSION_CSRF_TOKEN_KEY, "jeton-valide")
    return {**form, "csrf_token": token}


def opening_dates(database_file):
    with closing(get_connection(database_file)) as connection:
        return [
            tuple(row)
            for row in connection.execute(
                "SELECT group_id, course_id, available_at FROM group_courses"
            )
        ]


def assignment_form(opening_data, available_at):
    return {
        "group_id": opening_data["group"],
        "course_id": opening_data["course"],
        "available_at": available_at,
    }


def test_admin_assigns_a_course_with_an_opening_date_in_paris_time(
    app, log_in, opening_data, database_file
):
    test_client = client_as(app, log_in, UserLevel.ADMIN)

    response = test_client.post(
        ASSIGN_URL,
        data=with_csrf(
            test_client, assignment_form(opening_data, "2099-06-01T10:00")
        ),
    )

    assert response.status_code == HTTPStatus.FOUND
    assert opening_dates(database_file) == [
        (opening_data["group"], opening_data["course"], "2099-06-01 08:00:00")
    ]


def test_admin_page_shows_the_opening_in_paris_time(
    app, log_in, opening_data
):
    test_client = client_as(app, log_in, UserLevel.ADMIN)
    test_client.post(
        ASSIGN_URL,
        data=with_csrf(
            test_client, assignment_form(opening_data, "2099-06-01T10:00")
        ),
    )

    page = test_client.get(COURSES_PAGE).get_data(as_text=True)

    assert "Ouverture des cours par groupe" in page
    assert "Ouvre le 01/06/2099 à 10:00" in page
    assert 'value="2099-06-01T10:00"' in page


def test_admin_changes_then_clears_the_opening_date(
    app, log_in, opening_data, database_file
):
    test_client = client_as(app, log_in, UserLevel.ADMIN)
    test_client.post(
        ASSIGN_URL,
        data=with_csrf(test_client, assignment_form(opening_data, "")),
    )

    test_client.post(
        SCHEDULE_URL,
        data=with_csrf(
            test_client, assignment_form(opening_data, "2099-12-01T09:30")
        ),
    )
    assert opening_dates(database_file)[0][2] == "2099-12-01 08:30:00"
    test_client.post(
        SCHEDULE_URL,
        data=with_csrf(test_client, assignment_form(opening_data, "")),
    )
    assert opening_dates(database_file)[0][2] is None


def test_invalid_opening_date_is_refused_with_a_message(
    app, log_in, opening_data, database_file
):
    test_client = client_as(app, log_in, UserLevel.ADMIN)

    response = test_client.post(
        ASSIGN_URL,
        data=with_csrf(test_client, assignment_form(opening_data, "demain")),
        follow_redirects=True,
    )

    assert response.status_code == HTTPStatus.OK
    assert opening_dates(database_file) == []


@pytest.mark.parametrize("level", [None, UserLevel.STUDENT, UserLevel.TEACHER])
@pytest.mark.parametrize("url", [ASSIGN_URL, SCHEDULE_URL])
def test_opening_forms_are_refused_to_the_other_roles(
    app, log_in, opening_data, database_file, level, url
):
    test_client = client_as(app, log_in, level)

    response = test_client.post(
        url,
        data=with_csrf(
            test_client, assignment_form(opening_data, "2099-06-01T10:00")
        ),
    )

    assert response.status_code in (HTTPStatus.FOUND, HTTPStatus.FORBIDDEN)
    assert opening_dates(database_file) == []


@pytest.mark.parametrize("url", [ASSIGN_URL, SCHEDULE_URL])
def test_opening_forms_without_csrf_token_are_refused(
    app, log_in, opening_data, database_file, url
):
    test_client = client_as(app, log_in, UserLevel.ADMIN)

    response = test_client.post(
        url, data=assignment_form(opening_data, "2099-06-01T10:00")
    )

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert opening_dates(database_file) == []


def student_in_group(app, log_in, database_file, group_id):
    test_client = app.test_client()
    student_id = log_in(test_client, level=UserLevel.STUDENT)
    with closing(get_connection(database_file)) as connection, connection:
        connection.execute(
            load_query("users/update_user_group"),
            {"id": student_id, "group_id": group_id},
        )
    return test_client, student_id


def test_student_cannot_open_a_lesson_before_the_opening_date(
    app, log_in, opening_data, database_file
):
    admin_client = client_as(app, log_in, UserLevel.ADMIN)
    admin_client.post(
        ASSIGN_URL,
        data=with_csrf(
            admin_client, assignment_form(opening_data, "2099-06-01T10:00")
        ),
    )
    test_client, _ = student_in_group(
        app, log_in, database_file, opening_data["group"]
    )

    response = test_client.get(f"/lecons/{opening_data['lesson']}")

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_student_dashboard_announces_a_course_whose_date_is_reached(
    app, log_in, opening_data, database_file
):
    admin_client = client_as(app, log_in, UserLevel.ADMIN)
    admin_client.post(
        ASSIGN_URL,
        data=with_csrf(
            admin_client, assignment_form(opening_data, "2099-06-01T10:00")
        ),
    )
    test_client, student_id = student_in_group(
        app, log_in, database_file, opening_data["group"]
    )
    with closing(get_connection(database_file)) as connection, connection:
        connection.execute(
            "UPDATE group_courses SET available_at = '2000-01-01 00:00:00'"
        )

    assert test_client.get("/tableau-de-bord").status_code == HTTPStatus.OK
    assert test_client.get("/notifications").status_code == HTTPStatus.OK
    assert test_client.get(
        f"/lecons/{opening_data['lesson']}"
    ).status_code == HTTPStatus.OK
    with closing(get_connection(database_file)) as connection:
        assert [
            tuple(row)
            for row in connection.execute(
                "SELECT user_id, type FROM notifications"
            )
        ] == [(student_id, "new_course")]
