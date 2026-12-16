"""Vérifie la route des médias des cours (`routes/media.py`)."""

import io
from contextlib import closing
from http import HTTPStatus

import pytest

from backend.routes.course_import_page import (
    IMPORT_TOKEN_FIELD,
    SESSION_IMPORT_TOKENS_KEY,
)
from backend.security import UserLevel
from common.data_query import load_query
from common.database import get_connection

STUDENT, TEACHER, ADMIN = UserLevel.STUDENT, UserLevel.TEACHER, UserLevel.ADMIN
CSRF_FIELD = "csrf_token"


@pytest.fixture
def imported_course(
    app, database_file, log_in, create_group, make_png, make_mp4
):
    # vrai parcours : un administrateur importe le cours par le formulaire
    group_id = create_group("Web A")
    admin = app.test_client()
    log_in(admin, level=ADMIN)
    admin.get("/admin/cours/import")
    with admin.session_transaction() as session:
        token = session[CSRF_FIELD]
        import_token = session[SESSION_IMPORT_TOKENS_KEY][-1]
    png, mp4 = make_png(), make_mp4()
    response = admin.post(
        "/admin/cours/import",
        data={
            CSRF_FIELD: token,
            IMPORT_TOKEN_FIELD: import_token,
            "title": "Python",
            "group_ids": str(group_id),
            "html_file": (
                _bytes_io(
                    b'<img src="schema.png"><video src="demo.mp4"></video>'
                ),
                "cours.html",
            ),
            "media_files": [
                (_bytes_io(png), "schema.png"),
                (_bytes_io(mp4), "demo.mp4"),
            ],
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == HTTPStatus.CREATED
    with closing(get_connection(database_file)) as connection:
        course_id = connection.execute("SELECT id FROM courses").fetchone()[
            "id"
        ]
        stored = {
            row["file_name"]: row["stored_name"]
            for row in connection.execute(
                "SELECT file_name, stored_name FROM course_assets"
            )
        }

    def publish():
        with closing(get_connection(database_file)) as connection:
            with connection:
                connection.execute(
                    load_query("courses/update_course_publication"),
                    {"id": course_id, "is_published": 1},
                )

    return {
        "group_id": group_id,
        "stored": stored,
        "png": png,
        "mp4": mp4,
        "publish": publish,
    }


def _bytes_io(content):
    return io.BytesIO(content)


def student_of(database_file, client, log_in, group_id):
    user_id = log_in(client, level=STUDENT)
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                load_query("users/update_user_group"),
                {"id": user_id, "group_id": group_id},
            )
    return client


def media_url(stored_name):
    return f"/medias/cours/{stored_name}"


def test_admin_gets_the_media_with_safe_headers(admin_client, imported_course):
    response = admin_client.get(
        media_url(imported_course["stored"]["schema.png"])
    )

    assert response.status_code == HTTPStatus.OK
    assert response.data == imported_course["png"]
    assert response.mimetype == "image/png"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert "sandbox" in response.headers["Content-Security-Policy"]


def test_media_keeps_its_policy_and_cannot_be_framed(
    admin_client, imported_course
):
    response = admin_client.get(
        media_url(imported_course["stored"]["schema.png"])
    )

    assert response.headers["Content-Security-Policy"] == (
        "default-src 'none'; sandbox; frame-ancestors 'none'"
    )
    assert response.headers["X-Frame-Options"] == "DENY"


def test_video_can_be_read_by_ranges(admin_client, imported_course):
    response = admin_client.get(
        media_url(imported_course["stored"]["demo.mp4"]),
        headers={"Range": "bytes=0-7"},
    )
    assert response.status_code == HTTPStatus.PARTIAL_CONTENT
    assert response.data == imported_course["mp4"][:8]
    assert response.mimetype == "video/mp4"


def test_student_cannot_read_the_media_of_a_draft_course(
    client, database_file, log_in, imported_course
):
    student = student_of(
        database_file, client, log_in, imported_course["group_id"]
    )
    assert (
        student.get(
            media_url(imported_course["stored"]["schema.png"])
        ).status_code
        == HTTPStatus.NOT_FOUND
    )


def test_student_reads_the_media_once_the_course_is_published(
    client, database_file, log_in, imported_course
):
    imported_course["publish"]()
    student = student_of(
        database_file, client, log_in, imported_course["group_id"]
    )

    response = student.get(media_url(imported_course["stored"]["schema.png"]))

    assert response.status_code == HTTPStatus.OK
    assert response.data == imported_course["png"]


def test_student_of_another_group_cannot_read_the_media(
    client, database_file, log_in, create_group, imported_course
):
    imported_course["publish"]()
    student = student_of(database_file, client, log_in, create_group("Autre"))
    assert (
        student.get(
            media_url(imported_course["stored"]["schema.png"])
        ).status_code
        == HTTPStatus.NOT_FOUND
    )


def test_teacher_reads_only_the_media_of_his_groups(
    client, log_in, create_group, assign_teacher_group, imported_course
):
    teacher_id = log_in(client, level=TEACHER)
    url = media_url(imported_course["stored"]["schema.png"])
    assign_teacher_group(teacher_id, create_group("Autre"))
    assert client.get(url).status_code == HTTPStatus.NOT_FOUND

    assign_teacher_group(teacher_id, imported_course["group_id"])
    assert client.get(url).status_code == HTTPStatus.OK


def test_anonymous_visitor_is_sent_to_the_login(client, imported_course):
    response = client.get(media_url(imported_course["stored"]["schema.png"]))
    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == "/login"


@pytest.mark.parametrize(
    "url",
    [
        "/medias/cours/..%2F..%2Fepidev.db",
        "/medias/cours/%2e%2e%2fsecret.png",
        "/medias/cours/../../epidev.db",
        "/medias/cours/" + "0" * 32 + ".png",
        "/medias/cours/cours.html",
    ],
)
def test_unknown_or_forged_media_names_are_not_found(
    admin_client, imported_course, url
):
    assert admin_client.get(url).status_code == HTTPStatus.NOT_FOUND


def test_media_files_are_not_served_as_static_files(
    admin_client, imported_course
):
    stored_name = imported_course["stored"]["schema.png"]
    assert (
        admin_client.get(f"/static/{stored_name}").status_code
        == HTTPStatus.NOT_FOUND
    )
    assert (
        admin_client.get(f"/uploads/courses/1/{stored_name}").status_code
        == HTTPStatus.NOT_FOUND
    )
