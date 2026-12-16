"""Vérifie la lecture des cours importés (`services/course_media.py`)."""

import logging
from contextlib import closing

import pytest

from backend.services.course_import import (
    CourseForm,
    Importer,
    UploadedFile,
    course_directory,
    import_course,
)
from backend.services.course_media import (
    find_media_for_user,
    load_course_preview,
    render_lesson_html,
)
from common.data_query import load_query
from common.database import get_connection

STUDENT, TEACHER, ADMIN = 0, 1, 2


def media_url(stored_name):
    return f"/medias/cours/{stored_name}"


@pytest.fixture
def school(
    app,
    database_file,
    create_user,
    create_group,
    assign_teacher_group,
    make_png,
    make_mp4,
):
    # un cours importé (brouillon) attribué au groupe A, avec une image et
    # une vidéo ; un élève et un professeur dans chaque groupe
    group_a, group_b = create_group("A"), create_group("B")
    admin_id = create_user(email="admin@epitech.eu", level=ADMIN)
    teacher_a = create_user(email="prof.a@epitech.eu", level=TEACHER)
    teacher_b = create_user(email="prof.b@epitech.eu", level=TEACHER)
    assign_teacher_group(teacher_a, group_a)
    assign_teacher_group(teacher_b, group_b)
    with closing(get_connection(database_file)) as connection:
        with connection:
            students = {
                name: connection.execute(
                    load_query("users/insert_user"),
                    {
                        "email": f"{name}@epitech.eu",
                        "first_name": "E",
                        "last_name": "L",
                        "password_hash": "x",
                        "level": STUDENT,
                        "group_id": group_id,
                    },
                ).lastrowid
                for name, group_id in (
                    ("eleve_a", group_a),
                    ("eleve_b", group_b),
                )
            }
    html = UploadedFile(
        "cours.html",
        b'<section data-lesson="Un"><img src="schema.png" alt="S"></section>'
        b'<section data-lesson="Deux"><video '
        b'src="demo.mp4"></video></section>',
    )
    with app.app_context():
        report = import_course(
            Importer(admin_id, ADMIN),
            CourseForm("Cours", "", "", (str(group_a),)),
            html,
            [
                UploadedFile("schema.png", make_png()),
                UploadedFile("demo.mp4", make_mp4()),
            ],
        )
    with closing(get_connection(database_file)) as connection:
        assets = {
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
                    {"id": report.course_id, "is_published": 1},
                )

    return {
        "course_id": report.course_id,
        "assets": assets,
        "admin": admin_id,
        "teacher_a": teacher_a,
        "teacher_b": teacher_b,
        "publish": publish,
        **students,
    }


def find(app, stored_name, user_id, level):
    with app.app_context():
        return find_media_for_user(stored_name, user_id, level)


def test_admin_reads_the_media_of_a_draft_course(app, school, upload_folder):
    media = find(app, school["assets"]["schema.png"], school["admin"], ADMIN)
    assert media.mime_type == "image/png"
    assert (
        media.path
        == (
            course_directory(upload_folder, school["course_id"])
            / school["assets"]["schema.png"]
        ).resolve()
    )


def test_teacher_reads_only_the_media_of_his_groups(app, school):
    stored_name = school["assets"]["demo.mp4"]
    assert (
        find(app, stored_name, school["teacher_a"], TEACHER).mime_type
        == "video/mp4"
    )
    assert find(app, stored_name, school["teacher_b"], TEACHER) is None


def test_student_never_reads_the_media_of_a_draft(app, school):
    assert (
        find(app, school["assets"]["schema.png"], school["eleve_a"], STUDENT)
        is None
    )


def test_student_reads_the_media_of_a_published_course_of_his_group_only(
    app, school
):
    school["publish"]()
    stored_name = school["assets"]["schema.png"]
    assert find(app, stored_name, school["eleve_a"], STUDENT) is not None
    assert find(app, stored_name, school["eleve_b"], STUDENT) is None


@pytest.mark.parametrize(
    "stored_name",
    [
        "../../epidev.db",
        "cours.html",
        "a" * 32 + ".html",
        "A" * 32 + ".png",
        "a" * 31 + ".png",
        "",
    ],
)
def test_names_that_import_never_produces_are_refused_before_the_database(
    app, school, monkeypatch, stored_name
):
    monkeypatch.setattr(
        "backend.services.course_media.get_connection",
        lambda *args: pytest.fail("la base ne doit pas être lue"),
    )
    assert find(app, stored_name, school["admin"], ADMIN) is None


def test_media_missing_on_disk_is_not_found_and_logged(
    app, school, upload_folder, caplog
):
    stored_name = school["assets"]["schema.png"]
    (
        course_directory(upload_folder, school["course_id"]) / stored_name
    ).unlink()

    with caplog.at_level(
        logging.ERROR, logger="backend.services.course_media"
    ):
        assert find(app, stored_name, school["admin"], ADMIN) is None

    assert [record.getMessage() for record in caplog.records] == [
        f"Media of course {school['course_id']} missing on disk"
    ]


def test_unknown_level_is_an_error(app, school):
    with pytest.raises(ValueError):
        find(app, school["assets"]["schema.png"], school["admin"], 7)


def test_lesson_html_is_rendered_with_media_urls(app, school):
    with app.app_context():
        html = render_lesson_html(
            school["course_id"],
            '<p>x</p><img src="schema.png"><img '
            'src="demo.mp4"><img src="autre.png">',
            media_url,
        )
    assert html == (
        "<p>x</p><img "
        f'src="/medias/cours/{school["assets"]["schema.png"]}">'
    )


def test_media_of_another_course_is_never_resolved(app, school):
    with app.app_context():
        assert (
            render_lesson_html(
                school["course_id"] + 1, '<img src="schema.png">', media_url
            )
            == ""
        )


def test_preview_lists_the_lessons_in_order_with_their_media(app, school):
    with app.app_context():
        preview = load_course_preview(school["course_id"], media_url)

    assert preview.course["is_published"] == 0
    assert [
        (lesson.title, lesson.html_content) for lesson in preview.lessons
    ] == [
        (
            "Un",
            f'<img src="/medias/cours/{school["assets"]["schema.png"]}" '
            'alt="S">',
        ),
        (
            "Deux",
            f'<video src="/medias/cours/{school["assets"]["demo.mp4"]}" '
            "controls></video>",
        ),
    ]
    assert sorted(asset["file_name"] for asset in preview.assets) == [
        "demo.mp4",
        "schema.png",
    ]


def test_preview_of_an_unknown_course_is_none(app, school):
    with app.app_context():
        assert load_course_preview(999, media_url) is None
