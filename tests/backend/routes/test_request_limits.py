"""Plafond global des requêtes (128 Kio) face aux envois légitimes du LMS.

Chaque fonctionnalité a sa propre limite (CSV, QCM, cours, leçon). Ces tests
envoient, avec des données fictives, les plus gros fichiers que chacune
accepte : un plafond global qui en bloquerait un répondrait 413 à la place du
résultat attendu.
"""
import io
import json
import struct
import zlib
from contextlib import closing
from http import HTTPStatus

import pytest

from backend import DEFAULT_MAX_REQUEST_BYTES
from backend.routes.admin import (
    LESSON_EDIT_MAX_FIELD_BYTES,
    LESSON_EDIT_MAX_REQUEST_BYTES,
    QUIZ_IMPORT_MAX_REQUEST_BYTES,
    USER_IMPORT_MAX_REQUEST_BYTES,
)
from backend.routes.course_import_page import (
    IMPORT_TOKEN_FIELD,
    SESSION_IMPORT_TOKENS_KEY,
)
from backend.security import SESSION_CSRF_TOKEN_KEY, UserLevel
from backend.services.course_import import (
    MAX_HTML_BYTES,
    MAX_IMAGE_BYTES,
    MAX_IMPORT_REQUEST_BYTES,
    MAX_VIDEO_BYTES,
)
from backend.services.quiz_import import MAX_QUIZ_FILE_BYTES
from backend.services.administration import MAX_TICKET_REPLY_LENGTH
from backend.services.support_tickets import (
    MAX_DESCRIPTION_LENGTH,
    MAX_SUBJECT_LENGTH,
)
from backend.services.user_import import MAX_CSV_DATA_ROWS, MAX_CSV_FILE_BYTES
from common.data_query import load_query
from common.database import get_connection

KIBIBYTE = 1024
# 4 octets en UTF-8, 12 caractères une fois encodé dans un formulaire
# (« %F0%9F%98%80 ») : le pire cas d'un champ texte
EMOJI = "\U0001F600"


def page_tokens(test_client, url):
    # le formulaire affiché donne le jeton CSRF et le jeton d'envoi
    test_client.get(url)
    with test_client.session_transaction() as session:
        import_tokens = session.get(SESSION_IMPORT_TOKENS_KEY) or [""]
        return session[SESSION_CSRF_TOKEN_KEY], import_tokens[-1]


def sized_png(make_png, size):
    # PNG valide (signature, IHDR en tête, IEND en fin) rempli par une
    # boîte `tEXt` jusqu'à la taille voulue
    base = make_png()
    padding = size - len(base) - 12
    data = b"x" * padding
    chunk = (
        struct.pack(">I", padding)
        + b"tEXt"
        + data
        + struct.pack(">I", zlib.crc32(b"tEXt" + data))
    )
    return base[:-12] + chunk + base[-12:]


def sized_mp4(make_mp4, size):
    # en-tête MP4 réel suivi d'octets de remplissage
    base = make_mp4()
    return base + b"\x00" * (size - len(base))


def course_html(lessons, bytes_per_lesson=0):
    sections = []
    for number in range(1, lessons + 1):
        media = ""
        if number == 1:
            media = '<img src="schema.png" alt="Schéma">'
        elif number == 2:
            media = '<video src="demo.mp4"></video>'
        text = "Paragraphe de la leçon. " * (bytes_per_lesson // 24)
        sections.append(
            f'<section data-lesson="Leçon {number}"><p>{text}</p>{media}'
            "</section>"
        )
    return "".join(sections).encode("utf-8")


@pytest.fixture
def admin_client(app, log_in):
    test_client = app.test_client()
    log_in(test_client, level=UserLevel.ADMIN)
    return test_client


def post_course_import(test_client, url, group_id, html, png, mp4):
    csrf_token, import_token = page_tokens(test_client, url)
    return test_client.post(
        url,
        data={
            "csrf_token": csrf_token,
            IMPORT_TOKEN_FIELD: import_token,
            "title": "Cours volumineux",
            "category": "WEB",
            "description": "Cours fictif",
            "group_ids": str(group_id),
            "html_file": (io.BytesIO(html), "cours.html"),
            "media_files": [
                (io.BytesIO(png), "schema.png"),
                (io.BytesIO(mp4), "demo.mp4"),
            ],
        },
        content_type="multipart/form-data",
    )


def test_each_upload_route_keeps_its_own_explicit_cap_above_the_global_one():
    caps = {
        "csv": USER_IMPORT_MAX_REQUEST_BYTES,
        "quiz": QUIZ_IMPORT_MAX_REQUEST_BYTES,
        "lesson": LESSON_EDIT_MAX_REQUEST_BYTES,
        "course": MAX_IMPORT_REQUEST_BYTES,
    }
    for name, cap in caps.items():
        assert cap > DEFAULT_MAX_REQUEST_BYTES, name
    # le plafond d'un envoi couvre son plus gros fichier et l'enveloppe
    assert USER_IMPORT_MAX_REQUEST_BYTES > MAX_CSV_FILE_BYTES
    assert QUIZ_IMPORT_MAX_REQUEST_BYTES > MAX_QUIZ_FILE_BYTES
    assert MAX_IMPORT_REQUEST_BYTES > (
        MAX_HTML_BYTES + MAX_IMAGE_BYTES + MAX_VIDEO_BYTES
    )
    # le champ de texte d'une leçon couvre le HTML maximal d'un import, sans
    # être illimité
    assert MAX_HTML_BYTES < LESSON_EDIT_MAX_FIELD_BYTES < 2 * MAX_HTML_BYTES


def test_course_import_of_the_largest_files_is_not_blocked_by_the_global_cap(
    admin_client, create_group, make_png, make_mp4, count_rows
):
    group_id = create_group("Web A")
    html = course_html(lessons=45, bytes_per_lesson=20 * KIBIBYTE)
    png = sized_png(make_png, MAX_IMAGE_BYTES - KIBIBYTE)
    mp4 = sized_mp4(make_mp4, MAX_VIDEO_BYTES - KIBIBYTE)
    assert MAX_HTML_BYTES // 2 < len(html) <= MAX_HTML_BYTES

    response = post_course_import(
        admin_client, "/admin/cours/import", group_id, html, png, mp4
    )

    assert response.status_code == HTTPStatus.CREATED
    counts = count_rows()
    assert counts["courses"] == 1
    assert counts["lessons"] == 45
    assert counts["course_assets"] == 2


def test_teacher_imports_a_course_for_his_group_above_the_global_cap(
    app,
    log_in,
    create_group,
    assign_teacher_group,
    make_png,
    make_mp4,
    count_rows,
):
    teacher_client = app.test_client()
    teacher_id = log_in(teacher_client, level=UserLevel.TEACHER)
    group_id = create_group("Web A")
    assign_teacher_group(teacher_id, group_id)
    html = course_html(lessons=10, bytes_per_lesson=10 * KIBIBYTE)
    png = sized_png(make_png, 3 * 1024 * KIBIBYTE)
    mp4 = sized_mp4(make_mp4, 10 * 1024 * KIBIBYTE)

    response = post_course_import(
        teacher_client, "/professeur/cours/import", group_id, html, png, mp4
    )

    assert response.status_code == HTTPStatus.CREATED
    assert count_rows()["courses"] == 1


def test_course_import_above_its_own_cap_is_still_refused(
    admin_client, create_group, make_png, make_mp4, count_rows
):
    # le plafond explicite de la route tient toujours : le corps annoncé
    # dépasse 200 Mo, rien n'est lu ni enregistré
    group_id = create_group("Web A")
    csrf_token, import_token = page_tokens(admin_client, "/admin/cours/import")

    response = admin_client.post(
        "/admin/cours/import",
        data={"csrf_token": csrf_token, IMPORT_TOKEN_FIELD: import_token},
        content_type="multipart/form-data",
        environ_overrides={"CONTENT_LENGTH": str(MAX_IMPORT_REQUEST_BYTES + 1)},
    )

    assert response.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE
    assert count_rows()["courses"] == 0


def test_user_import_of_the_largest_valid_csv_is_accepted(
    admin_client, fast_import_hash, database_file
):
    rows = ["email,prenom,nom,groupe,niveau"]
    for number in range(MAX_CSV_DATA_ROWS):
        email = f"{number:03d}{'a' * 61}@{'b' * 63}.{'c' * 63}.{'d' * 50}.eu"
        # niveau 1 (professeur) : pas de groupe obligatoire
        rows.append(f"{email},{'P' * 100},{'N' * 100},,1")
    content = "\n".join(rows).encode("utf-8")
    assert len(content) <= MAX_CSV_FILE_BYTES
    csrf_token, _ = page_tokens(admin_client, "/admin/utilisateurs/import")

    response = admin_client.post(
        "/admin/utilisateurs/import",
        data={
            "csrf_token": csrf_token,
            "csv_file": (io.BytesIO(content), "comptes.csv"),
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == HTTPStatus.OK
    assert f"{MAX_CSV_DATA_ROWS} compte(s) créé(s)" in response.get_data(
        as_text=True
    )


def test_user_import_body_above_the_global_cap_reaches_the_import_checks(
    admin_client,
):
    # 200 Kio : au-dessus du plafond global, sous celui de l'import ; c'est le
    # contrôle du fichier qui répond (page d'import), pas le plafond global
    padded = b"email,prenom,nom,groupe,niveau\n" + b"#" * (200 * KIBIBYTE)
    csrf_token, _ = page_tokens(admin_client, "/admin/utilisateurs/import")

    response = admin_client.post(
        "/admin/utilisateurs/import",
        data={
            "csrf_token": csrf_token,
            "csv_file": (io.BytesIO(padded), "comptes.csv"),
        },
        content_type="multipart/form-data",
    )

    assert len(padded) > DEFAULT_MAX_REQUEST_BYTES
    assert response.status_code != HTTPStatus.REQUEST_ENTITY_TOO_LARGE
    assert "csv_file" in response.get_data(as_text=True)


def test_quiz_import_of_a_large_valid_file_is_accepted(
    admin_client, database_file
):
    with closing(get_connection(database_file)) as connection:
        with connection:
            course_id = connection.execute(
                load_query("courses/insert_course"),
                {"title": "Cours QCM", "description": None, "category": None},
            ).lastrowid
    questions = [
        {
            "question": f"Question {number} " + "énoncé " * 220,
            "answers": ["Réponse A " * 8, "Réponse B " * 8, "Réponse C"],
            "correct": ["Réponse A " * 8],
        }
        for number in range(100)
    ]
    content = json.dumps(
        {"title": "QCM volumineux", "questions": questions},
        ensure_ascii=False,
    ).encode("utf-8")
    assert DEFAULT_MAX_REQUEST_BYTES < len(content) <= MAX_QUIZ_FILE_BYTES
    csrf_token, _ = page_tokens(admin_client, "/admin/qcm/import")

    response = admin_client.post(
        "/admin/qcm/import",
        data={
            "csrf_token": csrf_token,
            "course_id": str(course_id),
            "quiz_file": (io.BytesIO(content), "qcm.json"),
        },
        content_type="multipart/form-data",
    )

    assert response.status_code != HTTPStatus.REQUEST_ENTITY_TOO_LARGE
    with closing(get_connection(database_file)) as connection:
        question_count = connection.execute(
            "SELECT COUNT(*) FROM questions"
        ).fetchone()[0]
    assert question_count == 100


@pytest.fixture
def lesson_id(database_file):
    with closing(get_connection(database_file)) as connection:
        with connection:
            course_id = connection.execute(
                load_query("courses/insert_course"),
                {"title": "Cours", "description": None, "category": None},
            ).lastrowid
            lesson_id = connection.execute(
                load_query("lessons/insert_lesson"),
                {
                    "course_id": course_id,
                    "title": "Leçon",
                    "html_content": "<p>x</p>",
                    "kind": "normal",
                    "unlock_threshold": None,
                },
            ).lastrowid
            connection.execute(
                load_query("steps/insert_course_step"),
                {
                    "course_id": course_id,
                    "position": 1,
                    "lesson_id": lesson_id,
                    "quiz_id": None,
                },
            )
    return lesson_id


def post_lesson_edit(test_client, lesson_id, html_content, png=None):
    csrf_token, _ = page_tokens(test_client, "/admin/cours-groupes")
    form = {
        "csrf_token": csrf_token,
        "title": "Leçon modifiée",
        "html_content": html_content,
    }
    if png is not None:
        form["media_files"] = (io.BytesIO(png), "schema.png")
    return test_client.post(
        f"/admin/lecons/{lesson_id}/modifier",
        data=form,
        content_type="multipart/form-data",
    )


def test_lesson_edit_with_a_large_text_and_a_large_image_is_accepted(
    admin_client, lesson_id, make_png
):
    html_content = '<p>Texte.</p><img src="schema.png" alt="S">' + (
        "<p>Paragraphe de la leçon.</p>" * 10000
    )
    png = sized_png(make_png, MAX_IMAGE_BYTES - KIBIBYTE)
    assert len(html_content) > DEFAULT_MAX_REQUEST_BYTES

    response = post_lesson_edit(admin_client, lesson_id, html_content, png)

    assert response.status_code == HTTPStatus.FOUND


def test_lesson_edit_accepts_a_text_up_to_the_html_limit_of_an_import(
    admin_client, lesson_id
):
    # un cours importé peut peser jusqu'à MAX_HTML_BYTES : sa leçon doit
    # pouvoir être enregistrée de nouveau par le formulaire de modification
    html_content = "<p>Paragraphe de la leçon.</p>" * 25000
    assert 700 * KIBIBYTE < len(html_content.encode("utf-8")) <= MAX_HTML_BYTES

    response = post_lesson_edit(admin_client, lesson_id, html_content)

    assert response.status_code == HTTPStatus.FOUND


def test_longest_text_forms_stay_under_the_global_cap_even_with_emojis(
    app, log_in, database_file
):
    # pire cas d'un champ texte : 12 octets par caractère une fois encodé
    # (5 000 caractères pour la description d'un ticket ou une réponse)
    student_client = app.test_client()
    student_id = log_in(student_client, level=UserLevel.STUDENT)
    admin_client = app.test_client()
    log_in(admin_client, level=UserLevel.ADMIN)
    csrf_token, _ = page_tokens(student_client, "/assistance")

    created = student_client.post(
        "/assistance",
        data={
            "csrf_token": csrf_token,
            "subject": EMOJI * MAX_SUBJECT_LENGTH,
            "category": "cours",
            "description": EMOJI * MAX_DESCRIPTION_LENGTH,
        },
    )
    with closing(get_connection(database_file)) as connection:
        ticket_id = connection.execute(
            "SELECT id FROM tickets WHERE user_id = ?", (student_id,)
        ).fetchone()[0]
    admin_token, _ = page_tokens(admin_client, "/admin/tickets")
    replied = admin_client.post(
        f"/admin/tickets/{ticket_id}/repondre",
        data={
            "csrf_token": admin_token,
            "message": EMOJI * MAX_TICKET_REPLY_LENGTH,
        },
    )

    assert created.status_code == HTTPStatus.SEE_OTHER
    assert replied.status_code == HTTPStatus.FOUND


def test_lesson_edit_text_above_its_explicit_field_cap_is_refused(
    admin_client, lesson_id, database_file
):
    html_content = "x" * (LESSON_EDIT_MAX_FIELD_BYTES + 1)

    response = post_lesson_edit(admin_client, lesson_id, html_content)

    assert response.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE
    with closing(get_connection(database_file)) as connection:
        title = connection.execute(
            "SELECT title FROM lessons WHERE id = ?", (lesson_id,)
        ).fetchone()[0]
    assert title == "Leçon"


def test_other_text_forms_keep_the_default_field_limit(admin_client):
    # la limite d'un champ de texte n'est relevée que pour la leçon : un
    # champ de 600 Ko envoyé à une autre vue est refusé par le plafond global
    csrf_token, _ = page_tokens(admin_client, "/admin/cours-groupes")

    response = admin_client.post(
        "/admin/groupes/creer",
        data={"csrf_token": csrf_token, "name": "x" * (600 * KIBIBYTE)},
    )

    assert response.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE
