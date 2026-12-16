"""Vérifie l'import d'un cours (`services/course_import.py`)."""

import re
import sqlite3
import threading
from contextlib import closing
from pathlib import Path

import pytest

from backend import messages
from backend.services import course_import
from backend.services.course_import import (
    MAX_HTML_BYTES,
    MAX_MEDIA_FILES,
    MEDIA_FORMATS,
    CourseForm,
    CourseImportForbiddenError,
    CourseImportStorageError,
    Importer,
    MediaFormat,
    UploadedFile,
    course_directory,
    import_course,
    list_importable_groups,
)
from common.data_query import load_query
from common.database import get_connection

STUDENT, TEACHER, ADMIN = 0, 1, 2
STORED_NAME = re.compile(r"[0-9a-f]{32}\.(png|mp4)")
LESSONS_HTML = (
    "<!DOCTYPE html><html><head><title>Cours</title></head><body>"
    '<section data-lesson="Les variables"><p>Texte</p>'
    '<img src="schema.png" alt="Schéma"></section>'
    '<section data-lesson="En vidéo"><video '
    'src="demo.mp4" poster="affiche.png"></video></section>'
    "</body></html>"
)


@pytest.fixture
def admin_importer(create_user):
    return Importer(create_user(email="admin@epitech.eu", level=ADMIN), ADMIN)


@pytest.fixture
def run_import(app):
    def run(
        importer,
        html=None,
        media=(),
        title="Python",
        group_values=(),
        html_name="cours.html",
    ):
        html_file = (
            None
            if html is None
            else UploadedFile(
                html_name, html.encode() if isinstance(html, str) else html
            )
        )
        form = CourseForm(
            title, "Description", "PROGRAMMATION", tuple(group_values)
        )
        with app.app_context():
            return import_course(
                importer,
                form,
                html_file,
                [UploadedFile(*item) for item in media],
            )

    return run


@pytest.fixture
def read_rows(database_file):
    def read(sql, parameters=()):
        with closing(get_connection(database_file)) as connection:
            return [dict(row) for row in connection.execute(sql, parameters)]

    return read


def stored_files(upload_folder: Path) -> list[Path]:
    return sorted(path for path in upload_folder.rglob("*") if path.is_file())


@pytest.fixture
def all_media(make_png, make_mp4):
    return [
        ("schema.png", make_png(1)),
        ("affiche.png", make_png(2)),
        ("demo.mp4", make_mp4(1)),
    ]


def reasons_of(report, name):
    return [
        reason
        for verdict in report.files
        if verdict.name == name
        for reason in verdict.reasons
    ]


def assert_nothing_created(count_rows, upload_folder):
    assert count_rows() == {
        "courses": 0,
        "lessons": 0,
        "course_steps": 0,
        "course_assets": 0,
        "group_courses": 0,
        "notifications": 0,
    }
    assert stored_files(upload_folder) == []


# Fonctionnel


def test_valid_html_without_media_creates_a_draft_course(
    run_import, admin_importer, read_rows, upload_folder
):
    report = run_import(
        admin_importer, "<h1>Bienvenue</h1><p>Premier cours.</p>"
    )

    assert report.course_id is not None
    assert all(not verdict.reasons for verdict in report.files)
    assert read_rows(
        "SELECT title, description, category, is_published FROM courses"
    ) == [
        {
            "title": "Python",
            "description": "Description",
            "category": "PROGRAMMATION",
            "is_published": 0,
        }
    ]
    assert read_rows("SELECT title, html_content, kind FROM lessons") == [
        {
            "title": "Python",
            "html_content": "<h1>Bienvenue</h1><p>Premier cours.</p>",
            "kind": "normal",
        }
    ]
    assert read_rows("SELECT position, quiz_id FROM course_steps") == [
        {"position": 1, "quiz_id": None}
    ]
    assert stored_files(upload_folder) == []


def test_html_with_a_png_stores_the_image_outside_the_database(
    run_import, admin_importer, read_rows, upload_folder, make_png
):
    png = make_png()
    report = run_import(
        admin_importer, '<p>x</p><img src="schema.png">', [("schema.png", png)]
    )

    assets = read_rows(
        "SELECT course_id, kind, file_name, stored_name, "
        "mime_type, size_bytes FROM course_assets"
    )
    assert [
        (a["kind"], a["file_name"], a["mime_type"], a["size_bytes"])
        for a in assets
    ] == [("image", "schema.png", "image/png", len(png))]
    stored_path = (
        course_directory(upload_folder, report.course_id)
        / assets[0]["stored_name"]
    )
    assert STORED_NAME.fullmatch(assets[0]["stored_name"])
    assert stored_files(upload_folder) == [stored_path]
    assert stored_path.read_bytes() == png


def test_html_with_an_mp4_stores_the_video(
    run_import, admin_importer, read_rows, upload_folder, make_mp4
):
    mp4 = make_mp4()
    report = run_import(
        admin_importer, '<video src="demo.mp4"></video>', [("demo.mp4", mp4)]
    )

    assert report.course_id is not None
    assets = read_rows(
        "SELECT kind, mime_type, stored_name FROM course_assets"
    )
    assert [(a["kind"], a["mime_type"]) for a in assets] == [
        ("video", "video/mp4")
    ]
    assert assets[0]["stored_name"].endswith(".mp4")
    assert stored_files(upload_folder)[0].read_bytes() == mp4


def test_several_lessons_and_media_are_imported_and_matched(
    run_import, admin_importer, read_rows, upload_folder, all_media
):
    report = run_import(admin_importer, LESSONS_HTML, all_media)

    assert report.lesson_titles == ("Les variables", "En vidéo")
    lessons = read_rows(
        "SELECT l.title, l.html_content, cs.position FROM lessons l "
        "JOIN course_steps cs ON cs.lesson_id = l.id ORDER BY cs.position"
    )
    assert [(lesson["position"], lesson["title"]) for lesson in lessons] == [
        (1, "Les variables"),
        (2, "En vidéo"),
    ]
    # le HTML stocké cite les noms d'origine, résolus à l'affichage
    assert '<img src="schema.png" alt="Schéma">' in lessons[0]["html_content"]
    assert (
        '<video src="demo.mp4" poster="affiche.png" controls></video>'
        == lessons[1]["html_content"]
    )
    assets = read_rows(
        "SELECT file_name, kind, stored_name "
        "FROM course_assets ORDER BY file_name"
    )
    assert [(a["file_name"], a["kind"]) for a in assets] == [
        ("affiche.png", "image"),
        ("demo.mp4", "video"),
        ("schema.png", "image"),
    ]
    contents = dict(all_media)
    for asset in assets:
        stored_path = (
            course_directory(upload_folder, report.course_id)
            / asset["stored_name"]
        )
        assert stored_path.read_bytes() == contents[asset["file_name"]]


def test_a_media_cited_twice_is_stored_once(
    run_import, admin_importer, read_rows, make_png
):
    report = run_import(
        admin_importer,
        '<img src="a.png"><p>x</p><img src="a.png">',
        [("a.png", make_png())],
    )
    assert report.course_id is not None
    assert len(read_rows("SELECT id FROM course_assets")) == 1


def test_missing_media_refuses_the_whole_import(
    run_import, admin_importer, count_rows, upload_folder, make_png, make_mp4
):
    report = run_import(
        admin_importer,
        LESSONS_HTML,
        [("schema.png", make_png()), ("demo.mp4", make_mp4())],
    )

    assert report.course_id is None
    assert reasons_of(report, "cours.html") == [
        messages.COURSE_IMPORT_MISSING_MEDIA_REASON.format(
            reference="affiche.png"
        )
    ]
    assert reasons_of(report, "schema.png") == []
    assert_nothing_created(count_rows, upload_folder)


def test_reference_is_case_sensitive(run_import, admin_importer, make_png):
    report = run_import(
        admin_importer, '<img src="Schema.png">', [("schema.png", make_png())]
    )
    assert messages.COURSE_IMPORT_MISSING_MEDIA_REASON.format(
        reference="Schema.png"
    ) in reasons_of(report, "cours.html")
    assert reasons_of(report, "schema.png") == [
        messages.COURSE_IMPORT_UNREFERENCED_MEDIA_REASON
    ]


def test_unreferenced_media_refuses_the_import(
    run_import, admin_importer, count_rows, upload_folder, make_png
):
    report = run_import(
        admin_importer,
        '<img src="a.png">',
        [("a.png", make_png(1)), ("oubli.png", make_png(2))],
    )

    assert report.course_id is None
    assert reasons_of(report, "oubli.png") == [
        messages.COURSE_IMPORT_UNREFERENCED_MEDIA_REASON
    ]
    assert reasons_of(report, "a.png") == []
    assert_nothing_created(count_rows, upload_folder)


@pytest.mark.parametrize("second_name", ["a.png", "A.PNG"])
def test_duplicate_names_refuse_every_copy(
    run_import,
    admin_importer,
    count_rows,
    upload_folder,
    second_name,
    make_png,
):
    report = run_import(
        admin_importer,
        '<img src="a.png">',
        [("a.png", make_png(1)), (second_name, make_png(2))],
    )

    assert report.course_id is None
    duplicate_verdicts = [
        verdict for verdict in report.files if verdict.role == "image"
    ]
    assert len(duplicate_verdicts) == 2
    assert all(
        messages.COURSE_IMPORT_DUPLICATE_NAME_REASON in verdict.reasons
        for verdict in duplicate_verdicts
    )
    assert_nothing_created(count_rows, upload_folder)


def test_same_content_under_two_names_is_refused(
    run_import, admin_importer, make_png
):
    png = make_png()
    report = run_import(
        admin_importer,
        '<img src="a.png"><img src="b.png">',
        [("a.png", png), ("b.png", png)],
    )

    assert report.course_id is None
    assert reasons_of(report, "a.png") == []
    assert reasons_of(report, "b.png") == [
        messages.COURSE_IMPORT_DUPLICATE_CONTENT_REASON.format(
            other_name="a.png"
        )
    ]


@pytest.mark.parametrize(
    ("html", "expected_reason"),
    [
        (b"", messages.COURSE_IMPORT_EMPTY_FILE_REASON),
        (
            "<html><body>  </body></html>",
            messages.COURSE_IMPORT_EMPTY_HTML_REASON,
        ),
        (
            "<script>alert(1)</script>",
            messages.COURSE_IMPORT_EMPTY_HTML_REASON,
        ),
        (
            "<p>caf\xe9</p>".encode("latin-1"),
            messages.COURSE_IMPORT_NOT_UTF8_REASON,
        ),
        (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00",
            messages.COURSE_IMPORT_NOT_UTF8_REASON,
        ),
        (b"<p>x</p>\x00\x01", messages.COURSE_IMPORT_BINARY_HTML_REASON),
        (
            "<p>a</p><section data-lesson='A'>x</section>",
            messages.COURSE_IMPORT_CONTENT_OUTSIDE_LESSON_REASON,
        ),
        (
            "<section data-lesson='Vide'></section>",
            messages.COURSE_IMPORT_EMPTY_LESSON_REASON.format(detail="Vide"),
        ),
        (
            "<section data-lesson='A'><p>x</p>"
            "<iframe src='a'><p>y</p></section>",
            messages.COURSE_IMPORT_UNCLOSED_REMOVED_ELEMENT_REASON.format(
                detail="<iframe>"
            ),
        ),
    ],
)
def test_empty_or_invalid_html_is_refused(
    run_import,
    admin_importer,
    count_rows,
    upload_folder,
    html,
    expected_reason,
):
    report = run_import(admin_importer, html)

    assert report.course_id is None
    assert reasons_of(report, "cours.html") == [expected_reason]
    assert_nothing_created(count_rows, upload_folder)


def test_utf8_with_a_byte_order_mark_is_accepted(
    run_import, admin_importer, read_rows
):
    report = run_import(
        admin_importer, "\ufeff<p>Leçon accentuée</p>".encode("utf-8")
    )
    assert report.course_id is not None
    assert read_rows("SELECT html_content FROM lessons") == [
        {"html_content": "<p>Leçon accentuée</p>"}
    ]


def test_missing_html_file_is_refused(run_import, admin_importer):
    report = run_import(admin_importer, None)
    assert report.course_id is None
    assert report.files[0].reasons == (
        messages.COURSE_IMPORT_MISSING_HTML_REASON,
    )


@pytest.mark.parametrize(
    ("html_name", "expected_reason"),
    [
        ("cours.htm", messages.COURSE_IMPORT_NOT_HTML_REASON),
        ("cours.txt", messages.COURSE_IMPORT_NOT_HTML_REASON),
        ("../cours.html", messages.COURSE_IMPORT_UNSAFE_NAME_REASON),
        ("/etc/cours.html", messages.COURSE_IMPORT_UNSAFE_NAME_REASON),
        ("C:\\cours.html", messages.COURSE_IMPORT_UNSAFE_NAME_REASON),
    ],
)
def test_html_file_name_is_checked(
    run_import, admin_importer, html_name, expected_reason
):
    report = run_import(admin_importer, "<p>x</p>", html_name=html_name)
    assert report.course_id is None
    assert report.files[0].reasons == (expected_reason,)


def test_too_large_html_is_refused(run_import, admin_importer):
    oversized = b"<p>" + b"a" * MAX_HTML_BYTES + b"</p>"
    report = run_import(admin_importer, oversized)
    assert report.files[0].reasons == (
        messages.COURSE_IMPORT_FILE_TOO_LARGE_REASON.format(max_megabytes=1),
    )


def test_too_large_media_is_refused(
    run_import,
    admin_importer,
    monkeypatch,
    count_rows,
    upload_folder,
    make_png,
):
    png = make_png()
    png_format = MEDIA_FORMATS[".png"]
    monkeypatch.setitem(
        MEDIA_FORMATS,
        ".png",
        MediaFormat(
            "image", "image/png", len(png) - 1, png_format.matches_content
        ),
    )

    report = run_import(admin_importer, '<img src="a.png">', [("a.png", png)])

    assert reasons_of(report, "a.png") == [
        messages.COURSE_IMPORT_FILE_TOO_LARGE_REASON.format(max_megabytes=0)
    ]
    assert_nothing_created(count_rows, upload_folder)


@pytest.mark.parametrize(
    "name",
    [
        "photo.jpg",
        "photo.jpeg",
        "photo.webp",
        "anim.gif",
        "logo.svg",
        "page.html",
        "film.mov",
        "sans_extension",
    ],
)
def test_unsupported_media_formats_are_refused(
    run_import, admin_importer, name, make_png, make_mp4
):
    report = run_import(admin_importer, "<p>x</p>", [(name, make_png())])
    assert report.course_id is None
    assert messages.COURSE_IMPORT_UNSUPPORTED_MEDIA_REASON in reasons_of(
        report, name
    )


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("image.png", b"<script>alert(1)</script>"),
        ("image.png", "mp4"),
        ("image.png", "truncated png"),
        ("video.mp4", "png"),
        # QuickTime (.mov renommé) et boîte ftyp plus longue que le fichier
        ("video.mp4", b"\x00\x00\x00\x14ftypqt  \x00\x00\x00\x00qt  "),
        ("video.mp4", b"\x00\x00\x01\x00ftypisom\x00\x00\x00\x00"),
    ],
)
def test_media_whose_real_type_differs_from_its_extension_is_refused(
    run_import, admin_importer, make_png, make_mp4, name, content
):
    samples = {
        "mp4": make_mp4(),
        "png": make_png(),
        "truncated png": make_png()[:20],
    }
    content = samples.get(content, content)
    report = run_import(
        admin_importer,
        f'<img src="{name}"><video src="{name}"></video>',
        [(name, content)],
    )
    extension = name[name.rindex(".") :]
    assert messages.COURSE_IMPORT_TYPE_MISMATCH_REASON.format(
        extension=extension
    ) in reasons_of(report, name)


def test_empty_media_is_refused(run_import, admin_importer):
    report = run_import(admin_importer, '<img src="a.png">', [("a.png", b"")])
    assert reasons_of(report, "a.png") == [
        messages.COURSE_IMPORT_EMPTY_FILE_REASON
    ]


def test_image_tag_citing_a_video_is_refused(
    run_import, admin_importer, make_mp4
):
    report = run_import(
        admin_importer, '<img src="demo.mp4">', [("demo.mp4", make_mp4())]
    )
    assert reasons_of(report, "cours.html") == [
        messages.COURSE_IMPORT_IMAGE_EXPECTED_REASON.format(
            reference="demo.mp4"
        )
    ]


def test_too_many_media_are_refused(
    run_import, admin_importer, count_rows, upload_folder, make_png
):
    media = [(f"m{i}.png", make_png(i)) for i in range(MAX_MEDIA_FILES + 1)]
    html = "".join(f'<img src="m{i}.png">' for i in range(MAX_MEDIA_FILES + 1))

    report = run_import(admin_importer, html, media)

    assert report.form_errors == (
        messages.COURSE_IMPORT_TOO_MANY_MEDIA_ERROR.format(
            max_media=MAX_MEDIA_FILES
        ),
    )
    assert_nothing_created(count_rows, upload_folder)


def test_exactly_the_maximum_number_of_media_is_accepted(
    run_import, admin_importer, make_png
):
    media = [(f"m{i}.png", make_png(i)) for i in range(MAX_MEDIA_FILES)]
    html = "".join(f'<img src="m{i}.png">' for i in range(MAX_MEDIA_FILES))
    assert run_import(admin_importer, html, media).course_id is not None


@pytest.mark.parametrize(
    ("title", "expected_error"),
    [
        ("   ", messages.COURSE_IMPORT_MISSING_TITLE_ERROR),
        (
            "t" * 201,
            messages.COURSE_IMPORT_TITLE_TOO_LONG_ERROR.format(max_length=200),
        ),
    ],
)
def test_course_title_is_checked(
    run_import,
    admin_importer,
    count_rows,
    upload_folder,
    title,
    expected_error,
):
    report = run_import(admin_importer, "<p>x</p>", title=title)
    assert report.form_errors == (expected_error,)
    assert_nothing_created(count_rows, upload_folder)


def test_import_never_publishes_nor_notifies(
    run_import,
    admin_importer,
    create_group,
    database_file,
    read_rows,
    count_rows,
):
    group_id = create_group("Web A")
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                load_query("users/insert_user"),
                {
                    "email": "eleve@epitech.eu",
                    "first_name": "E",
                    "last_name": "L",
                    "password_hash": "x",
                    "level": STUDENT,
                    "group_id": group_id,
                },
            )

    report = run_import(
        admin_importer, "<p>x</p>", group_values=[str(group_id)]
    )

    assert report.group_names == ("Web A",)
    assert read_rows("SELECT is_published FROM courses") == [
        {"is_published": 0}
    ]
    assert read_rows(
        "SELECT group_id, available_at, opening_notified_at FROM group_courses"
    ) == [
        {
            "group_id": group_id,
            "available_at": None,
            "opening_notified_at": None,
        }
    ]
    assert count_rows()["notifications"] == 0
    # un brouillon n'est jamais visible par l'élève, même attribué à son groupe
    assert read_rows("SELECT course_id FROM student_courses") == []
    assert read_rows("SELECT * FROM open_group_courses") == []


def test_removed_dangerous_items_are_reported(
    run_import, admin_importer, read_rows
):
    report = run_import(
        admin_importer, '<p onclick="x()">ok</p><script>alert(1)</script>'
    )

    assert dict(report.removed_items) == {"<script>": 1, "@onclick": 1}
    assert read_rows("SELECT html_content FROM lessons") == [
        {"html_content": "<p>ok</p>"}
    ]


# Références dangereuses


@pytest.mark.parametrize(
    ("tag", "expected_reason"),
    [
        (
            '<img src="https://evil.example/x.png">',
            messages.COURSE_IMPORT_EXTERNAL_REFERENCE_REASON.format(
                reference="https://evil.example/x.png"
            ),
        ),
        (
            '<img src="//evil.example/x.png">',
            messages.COURSE_IMPORT_EXTERNAL_REFERENCE_REASON.format(
                reference="//evil.example/x.png"
            ),
        ),
        (
            '<img src="data:image/png;base64,AAAA">',
            messages.COURSE_IMPORT_EXTERNAL_REFERENCE_REASON.format(
                reference="data:image/png;base64,AAAA"
            ),
        ),
        (
            '<img src="javascript:alert(1)">',
            messages.COURSE_IMPORT_EXTERNAL_REFERENCE_REASON.format(
                reference="javascript:alert(1)"
            ),
        ),
        (
            '<video src="../../etc/passwd"></video>',
            messages.COURSE_IMPORT_INVALID_REFERENCE_REASON.format(
                reference="../../etc/passwd"
            ),
        ),
        (
            '<img src="/var/www/a.png">',
            messages.COURSE_IMPORT_INVALID_REFERENCE_REASON.format(
                reference="/var/www/a.png"
            ),
        ),
        (
            '<img src="C:\\a.png">',
            messages.COURSE_IMPORT_INVALID_REFERENCE_REASON.format(
                reference="C:\\a.png"
            ),
        ),
        (
            '<img src="">',
            messages.COURSE_IMPORT_INVALID_REFERENCE_REASON.format(
                reference=""
            ),
        ),
    ],
)
def test_external_or_path_references_refuse_the_import(
    run_import, admin_importer, count_rows, upload_folder, tag, expected_reason
):
    report = run_import(admin_importer, f"<p>x</p>{tag}")

    assert report.course_id is None
    assert reasons_of(report, "cours.html") == [expected_reason]
    assert_nothing_created(count_rows, upload_folder)


@pytest.mark.parametrize(
    "name",
    [
        "../evil.png",
        "..\\evil.png",
        "/tmp/evil.png",
        "sub/evil.png",
        ".htaccess.png",
    ],
)
def test_path_traversal_in_media_names_is_refused(
    run_import,
    admin_importer,
    count_rows,
    upload_folder,
    tmp_path,
    name,
    make_png,
):
    report = run_import(
        admin_importer, f'<img src="{name}">', [(name, make_png())]
    )

    assert report.course_id is None
    assert messages.COURSE_IMPORT_UNSAFE_NAME_REASON in reasons_of(
        report, name
    )
    assert_nothing_created(count_rows, upload_folder)
    assert not (tmp_path / "evil.png").exists()


# Droits


def test_admin_can_choose_any_group_and_unknown_groups_are_refused(
    run_import, admin_importer, create_group
):
    group_id = create_group("Web A")

    accepted = run_import(
        admin_importer, "<p>x</p>", group_values=[str(group_id), str(group_id)]
    )
    refused = run_import(admin_importer, "<p>x</p>", group_values=["999"])

    assert accepted.group_names == ("Web A",)
    assert refused.course_id is None
    assert refused.form_errors == (messages.COURSE_IMPORT_UNKNOWN_GROUP_ERROR,)


def test_admin_may_import_without_any_group(
    run_import, admin_importer, count_rows
):
    assert run_import(admin_importer, "<p>x</p>").course_id is not None
    assert count_rows()["group_courses"] == 0


@pytest.fixture
def teacher_with_group(create_user, create_group, assign_teacher_group):
    teacher_id = create_user(email="prof@epitech.eu", level=TEACHER)
    own_group = create_group("Groupe du prof")
    other_group = create_group("Autre groupe")
    assign_teacher_group(teacher_id, own_group)
    return Importer(teacher_id, TEACHER), own_group, other_group


def test_teacher_imports_for_an_assigned_group(
    run_import, teacher_with_group, read_rows
):
    teacher, own_group, _ = teacher_with_group

    report = run_import(teacher, "<p>x</p>", group_values=[str(own_group)])

    assert report.course_id is not None
    assert read_rows("SELECT group_id FROM group_courses") == [
        {"group_id": own_group}
    ]


@pytest.mark.parametrize(
    "extra_values", [["{other}"], ["{own}", "{other}"], ["abc"], ["-1"]]
)
def test_teacher_cannot_import_for_another_group(
    run_import,
    teacher_with_group,
    count_rows,
    upload_folder,
    extra_values,
    make_png,
):
    teacher, own_group, other_group = teacher_with_group
    values = [
        value.format(own=own_group, other=other_group)
        for value in extra_values
    ]

    with pytest.raises(CourseImportForbiddenError):
        run_import(
            teacher,
            '<img src="a.png">',
            [("a.png", make_png())],
            group_values=values,
        )

    assert_nothing_created(count_rows, upload_folder)


def test_teacher_must_choose_one_of_his_groups(
    run_import, teacher_with_group, count_rows, upload_folder
):
    teacher, _, _ = teacher_with_group

    report = run_import(teacher, "<p>x</p>")

    assert report.form_errors == (messages.COURSE_IMPORT_MISSING_GROUP_ERROR,)
    assert_nothing_created(count_rows, upload_folder)


def test_teacher_without_any_group_cannot_import(
    run_import, create_user, create_group, count_rows, upload_folder
):
    group_id = create_group("Web A")
    teacher = Importer(
        create_user(email="prof@epitech.eu", level=TEACHER), TEACHER
    )

    with pytest.raises(CourseImportForbiddenError):
        run_import(teacher, "<p>x</p>", group_values=[str(group_id)])

    assert_nothing_created(count_rows, upload_folder)


def test_student_cannot_import(
    run_import, create_user, count_rows, upload_folder
):
    student = Importer(
        create_user(email="eleve@epitech.eu", level=STUDENT), STUDENT
    )

    with pytest.raises(CourseImportForbiddenError):
        run_import(student, "<p>x</p>")

    assert_nothing_created(count_rows, upload_folder)


def test_importable_groups_follow_the_role(
    app, admin_importer, teacher_with_group
):
    teacher, own_group, other_group = teacher_with_group
    with app.app_context():
        # tous les groupes pour l'administrateur, par nom
        assert [
            group["id"] for group in list_importable_groups(admin_importer)
        ] == [other_group, own_group]
        assert [group["id"] for group in list_importable_groups(teacher)] == [
            own_group
        ]


# Intégrité : base et disque


def staging_entries(upload_folder: Path) -> list[Path]:
    staging = upload_folder / course_import.STAGING_DIRECTORY
    return list(staging.iterdir()) if staging.exists() else []


def test_successful_import_leaves_no_temporary_file(
    run_import, admin_importer, upload_folder, all_media
):
    run_import(admin_importer, LESSONS_HTML, all_media)
    assert staging_entries(upload_folder) == []


def test_sql_error_during_import_creates_nothing(
    run_import,
    admin_importer,
    monkeypatch,
    count_rows,
    upload_folder,
    all_media,
):
    real_load_query = course_import.load_query

    def broken_asset_query(name):
        return (
            "INSERT INTO missing_table VALUES (1)"
            if name == "assets/insert_course_asset"
            else real_load_query(name)
        )

    monkeypatch.setattr(course_import, "load_query", broken_asset_query)

    with pytest.raises(CourseImportStorageError):
        run_import(admin_importer, LESSONS_HTML, all_media)

    assert_nothing_created(count_rows, upload_folder)
    assert staging_entries(upload_folder) == []


def test_media_write_error_creates_nothing(
    run_import,
    admin_importer,
    monkeypatch,
    count_rows,
    upload_folder,
    all_media,
):
    written = []

    def failing_open(path, mode):
        if written:
            raise OSError("disque plein")
        written.append(path)
        return open(path, mode)

    monkeypatch.setattr(course_import, "open", failing_open, raising=False)

    with pytest.raises(CourseImportStorageError):
        run_import(admin_importer, LESSONS_HTML, all_media)

    assert written
    assert_nothing_created(count_rows, upload_folder)
    assert staging_entries(upload_folder) == []


def test_error_while_moving_media_rolls_back_and_removes_moved_files(
    run_import,
    admin_importer,
    monkeypatch,
    count_rows,
    upload_folder,
    all_media,
):
    real_rename = course_import.os.rename
    moved = []

    def failing_rename(source, target):
        if moved:
            raise OSError("déplacement impossible")
        moved.append(target)
        real_rename(source, target)

    monkeypatch.setattr(course_import.os, "rename", failing_rename)

    with pytest.raises(CourseImportStorageError):
        run_import(admin_importer, LESSONS_HTML, all_media)

    assert moved
    assert_nothing_created(count_rows, upload_folder)
    assert not (upload_folder / course_import.COURSES_DIRECTORY / "1").exists()


def test_failed_import_never_deletes_files_already_in_the_course_directory(
    run_import,
    admin_importer,
    monkeypatch,
    upload_folder,
    count_rows,
    all_media,
):
    # dossier laissé par un import interrompu, pour l'identifiant que la base
    # va redonner : ses fichiers ne sont ni écrasés ni effacés
    leftover = course_directory(upload_folder, 1) / "ancien.png"
    leftover.parent.mkdir(parents=True)
    leftover.write_bytes(b"ancien")
    monkeypatch.setattr(
        course_import.os,
        "rename",
        lambda source, target: (_ for _ in ()).throw(OSError("x")),
    )

    with pytest.raises(CourseImportStorageError):
        run_import(admin_importer, LESSONS_HTML, all_media)

    assert leftover.read_bytes() == b"ancien"
    assert count_rows()["courses"] == 0


def test_stored_name_collision_never_overwrites_another_course(
    run_import, admin_importer, monkeypatch, read_rows, upload_folder, make_png
):
    monkeypatch.setattr(
        course_import.secrets, "token_hex", lambda size: "a" * 32
    )
    first_png = make_png(1)
    first = run_import(
        admin_importer, '<img src="a.png">', [("a.png", first_png)]
    )

    with pytest.raises(CourseImportStorageError):
        run_import(
            admin_importer,
            '<img src="b.png">',
            [("b.png", make_png(2))],
            title="Autre",
        )

    assert read_rows("SELECT id FROM courses") == [{"id": first.course_id}]
    first_file = course_directory(upload_folder, first.course_id) / (
        "a" * 32 + ".png"
    )
    assert first_file.read_bytes() == first_png
    assert stored_files(upload_folder) == [first_file]


def test_existing_file_on_disk_is_never_overwritten(
    run_import,
    admin_importer,
    monkeypatch,
    upload_folder,
    count_rows,
    make_png,
):
    monkeypatch.setattr(
        course_import.secrets, "token_hex", lambda size: "b" * 32
    )
    squatter = course_directory(upload_folder, 1) / ("b" * 32 + ".png")
    squatter.parent.mkdir(parents=True)
    squatter.write_bytes(b"fichier d'un autre import")

    with pytest.raises(CourseImportStorageError):
        run_import(
            admin_importer, '<img src="a.png">', [("a.png", make_png())]
        )

    assert squatter.read_bytes() == b"fichier d'un autre import"
    assert count_rows()["course_assets"] == 0


def test_concurrent_imports_create_distinct_courses_and_files(
    app, admin_importer, read_rows, upload_folder, make_png
):
    errors = []
    import_count = 6

    def import_one(index):
        form = CourseForm(f"Cours {index}", "", "", ())
        html_file = UploadedFile("cours.html", b'<p>x</p><img src="a.png">')
        try:
            with app.app_context():
                import_course(
                    admin_importer,
                    form,
                    html_file,
                    [UploadedFile("a.png", make_png(index))],
                )
        except (CourseImportStorageError, sqlite3.Error) as err:
            errors.append(err)

    threads = [
        threading.Thread(target=import_one, args=(index,))
        for index in range(import_count)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assets = read_rows("SELECT course_id, stored_name FROM course_assets")
    assert len({asset["course_id"] for asset in assets}) == import_count
    for asset in assets:
        stored_path = (
            course_directory(upload_folder, asset["course_id"])
            / asset["stored_name"]
        )
        assert stored_path.is_file()
    assert len(stored_files(upload_folder)) == import_count
    assert staging_entries(upload_folder) == []


# Correctifs de la revue de code


@pytest.mark.parametrize(
    ("description", "category", "expected_error"),
    [
        (
            "d" * 2001,
            "",
            messages.COURSE_IMPORT_DESCRIPTION_TOO_LONG_ERROR.format(
                max_length=2000
            ),
        ),
        (
            "",
            "c" * 101,
            messages.COURSE_IMPORT_CATEGORY_TOO_LONG_ERROR.format(
                max_length=100
            ),
        ),
    ],
)
def test_description_and_category_lengths_are_checked(
    app,
    admin_importer,
    count_rows,
    upload_folder,
    description,
    category,
    expected_error,
):
    form = CourseForm("Python", description, category, ())
    with app.app_context():
        report = import_course(
            admin_importer, form, UploadedFile("cours.html", b"<p>x</p>"), []
        )
    assert report.form_errors == (expected_error,)
    assert_nothing_created(count_rows, upload_folder)


def test_video_tag_citing_an_image_is_refused(
    run_import, admin_importer, make_png
):
    report = run_import(
        admin_importer, '<video src="a.png"></video>', [("a.png", make_png())]
    )
    assert reasons_of(report, "cours.html") == [
        messages.COURSE_IMPORT_VIDEO_EXPECTED_REASON.format(reference="a.png")
    ]


@pytest.mark.parametrize(
    "reference", ["http://[oops", "https://[evil.example]/x.png"]
)
def test_malformed_external_reference_is_refused_without_crashing(
    run_import, admin_importer, reference
):
    report = run_import(
        admin_importer,
        f'<p>x</p><img src="{reference}"><a href="{reference}">l</a>',
    )
    assert report.course_id is None
    assert reasons_of(report, "cours.html") == [
        messages.COURSE_IMPORT_EXTERNAL_REFERENCE_REASON.format(
            reference=reference
        )
    ]


def test_non_ascii_digits_are_not_taken_for_a_group(
    run_import, admin_importer, create_group, teacher_with_group
):
    # « ١ » (chiffre arabe) serait converti en 1 par int() : refusé
    create_group("Web A")
    refused = run_import(admin_importer, "<p>x</p>", group_values=["\u0661"])
    assert refused.form_errors == (messages.COURSE_IMPORT_UNKNOWN_GROUP_ERROR,)
    teacher, own_group, _ = teacher_with_group
    with pytest.raises(CourseImportForbiddenError):
        run_import(
            teacher, "<p>x</p>", group_values=[str(own_group), "\u0661"]
        )


@pytest.mark.parametrize("digits", ["9" * 19, "9" * 5000])
def test_oversized_group_identifier_is_refused_without_conversion(
    run_import, admin_importer, teacher_with_group, digits
):
    # au-delà de 4 300 chiffres, int() lèverait ValueError (erreur 500)
    refused = run_import(admin_importer, "<p>x</p>", group_values=[digits])
    assert refused.form_errors == (messages.COURSE_IMPORT_UNKNOWN_GROUP_ERROR,)
    teacher, own_group, _ = teacher_with_group
    with pytest.raises(CourseImportForbiddenError):
        run_import(teacher, "<p>x</p>", group_values=[str(own_group), digits])


def test_structure_problem_and_media_problems_are_reported_together(
    run_import, admin_importer, make_png
):
    report = run_import(
        admin_importer,
        '<section data-lesson="A"></section><section '
        'data-lesson="B"><img src="a.png"></section>',
        [("a.png", make_png()), ("oubli.png", make_png(2))],
    )
    assert reasons_of(report, "cours.html") == [
        messages.COURSE_IMPORT_EMPTY_LESSON_REASON.format(detail="A")
    ]
    assert reasons_of(report, "oubli.png") == [
        messages.COURSE_IMPORT_UNREFERENCED_MEDIA_REASON
    ]


def test_cleanup_failure_is_logged_and_reported_never_ignored(
    run_import,
    admin_importer,
    monkeypatch,
    count_rows,
    upload_folder,
    all_media,
    caplog,
):
    real_rename = course_import.os.rename
    moved = []

    def rename_then_fail(source, target):
        if moved:
            raise OSError("déplacement impossible")
        moved.append(Path(target))
        real_rename(source, target)

    def refuse_unlink(path, missing_ok=False):
        raise PermissionError("suppression refusée")

    monkeypatch.setattr(course_import.os, "rename", rename_then_fail)
    monkeypatch.setattr(course_import.Path, "unlink", refuse_unlink)

    with caplog.at_level("ERROR", logger="backend.services.course_import"):
        with pytest.raises(CourseImportStorageError) as error:
            run_import(admin_importer, LESSONS_HTML, all_media)

    # la base est annulée ; le fichier impossible à effacer est signalé
    assert count_rows()["courses"] == 0
    assert isinstance(error.value.__cause__, PermissionError)
    assert isinstance(error.value.__context__.__context__, OSError)
    assert any(
        str(moved[0]) in record.getMessage() for record in caplog.records
    )
    assert staging_entries(upload_folder) == []


# Leçons de rattrapage et bonus (SCRUM-23)


def special_course_html(*sections):
    return "<body>" + "".join(
        f"<section data-lesson=\"{title}\"{attributes}><p>Texte</p></section>"
        for title, attributes in sections
    ) + "</body>"


def test_remedial_and_bonus_lessons_are_stored_outside_the_course_steps(
    run_import, admin_importer, read_rows
):
    report = run_import(
        admin_importer,
        special_course_html(
            ("Variables", ""),
            ("Rattrapage", ' data-kind="remedial" data-unlock-threshold="50"'),
            ("Boucles", ""),
            ("Bonus", ' data-kind="bonus" data-unlock-threshold="100"'),
        ),
    )

    assert report.course_id is not None
    assert read_rows(
        "SELECT title, kind, unlock_threshold FROM lessons ORDER BY id"
    ) == [
        {"title": "Variables", "kind": "normal", "unlock_threshold": None},
        {"title": "Rattrapage", "kind": "remedial", "unlock_threshold": 50},
        {"title": "Boucles", "kind": "normal", "unlock_threshold": None},
        {"title": "Bonus", "kind": "bonus", "unlock_threshold": 100},
    ]
    assert read_rows(
        "SELECT cs.position, l.title FROM course_steps cs "
        "JOIN lessons l ON l.id = cs.lesson_id ORDER BY cs.position"
    ) == [
        {"position": 1, "title": "Variables"},
        {"position": 2, "title": "Boucles"},
    ]


@pytest.mark.parametrize("threshold", ["0", "100", "070"])
def test_unlock_threshold_bounds_are_accepted(
    run_import, admin_importer, read_rows, threshold
):
    report = run_import(
        admin_importer,
        special_course_html(
            ("Variables", ""),
            ("Bonus", f' data-kind="bonus" data-unlock-threshold="{threshold}"'),
        ),
    )

    assert report.course_id is not None
    assert read_rows(
        "SELECT unlock_threshold FROM lessons WHERE kind = 'bonus'"
    ) == [{"unlock_threshold": int(threshold)}]


@pytest.mark.parametrize(
    ("attributes", "expected_reason"),
    [
        (' data-kind="rattrapage" data-unlock-threshold="50"',
         messages.COURSE_IMPORT_INVALID_LESSON_KIND_REASON),
        (' data-kind="" data-unlock-threshold="50"',
         messages.COURSE_IMPORT_INVALID_LESSON_KIND_REASON),
        (' data-kind="Remedial" data-unlock-threshold="50"',
         messages.COURSE_IMPORT_INVALID_LESSON_KIND_REASON),
        (' data-kind="remedial"',
         messages.COURSE_IMPORT_MISSING_UNLOCK_THRESHOLD_REASON),
        (' data-kind="bonus" data-unlock-threshold="101"',
         messages.COURSE_IMPORT_INVALID_UNLOCK_THRESHOLD_REASON),
        (' data-kind="bonus" data-unlock-threshold="-1"',
         messages.COURSE_IMPORT_INVALID_UNLOCK_THRESHOLD_REASON),
        (' data-kind="bonus" data-unlock-threshold="50.5"',
         messages.COURSE_IMPORT_INVALID_UNLOCK_THRESHOLD_REASON),
        (' data-kind="bonus" data-unlock-threshold=""',
         messages.COURSE_IMPORT_INVALID_UNLOCK_THRESHOLD_REASON),
        (' data-kind="bonus" data-unlock-threshold="cinquante"',
         messages.COURSE_IMPORT_INVALID_UNLOCK_THRESHOLD_REASON),
        (' data-unlock-threshold="50"',
         messages.COURSE_IMPORT_UNEXPECTED_UNLOCK_THRESHOLD_REASON),
    ],
)
def test_invalid_special_lesson_attributes_refuse_the_import(
    run_import, admin_importer, count_rows, upload_folder,
    attributes, expected_reason,
):
    report = run_import(
        admin_importer,
        special_course_html(("Variables", ""), ("Spéciale", attributes)),
    )

    assert report.course_id is None
    assert reasons_of(report, "cours.html") == [
        expected_reason.format(detail="Spéciale")
    ]
    assert_nothing_created(count_rows, upload_folder)


def test_course_without_a_normal_lesson_is_refused(
    run_import, admin_importer, count_rows, upload_folder
):
    report = run_import(
        admin_importer,
        special_course_html(
            ("Rattrapage", ' data-kind="remedial" data-unlock-threshold="50"'),
            ("Bonus", ' data-kind="bonus" data-unlock-threshold="100"'),
        ),
    )

    assert report.course_id is None
    assert reasons_of(report, "cours.html") == [
        messages.COURSE_IMPORT_NO_NORMAL_LESSON_REASON
    ]
    assert_nothing_created(count_rows, upload_folder)


def test_two_lessons_of_the_same_special_kind_are_refused(
    run_import, admin_importer, count_rows, upload_folder
):
    report = run_import(
        admin_importer,
        special_course_html(
            ("Variables", ""),
            ("Bonus 1", ' data-kind="bonus" data-unlock-threshold="80"'),
            ("Bonus 2", ' data-kind="bonus" data-unlock-threshold="100"'),
        ),
    )

    assert report.course_id is None
    assert reasons_of(report, "cours.html") == [
        messages.COURSE_IMPORT_DUPLICATE_SPECIAL_LESSON_REASON.format(
            detail="bonus"
        )
    ]
    assert_nothing_created(count_rows, upload_folder)
