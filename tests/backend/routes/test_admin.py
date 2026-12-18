"""Vérifie les pages de l'espace administrateur (`routes/admin.py`)."""
import base64
import hashlib
import io
import json
import logging
import re
from contextlib import closing
from http import HTTPStatus

import pytest
from markupsafe import escape

from backend import DEFAULT_MAX_REQUEST_BYTES, messages
from backend.routes.course_import_page import (
    IMPORT_TOKEN_FIELD,
    MAX_PENDING_IMPORT_TOKENS,
    SESSION_IMPORT_TOKENS_KEY,
)
from backend.routes.admin import LESSON_EDIT_MAX_REQUEST_BYTES
from backend.security import SESSION_CSRF_TOKEN_KEY, UserLevel
from backend.services.user_import import MAX_CSV_FILE_BYTES
from common.data_query import load_query
from common.database import get_connection

LOGGER_NAME = "backend.security"
STUDENT, TEACHER, ADMIN = UserLevel.STUDENT, UserLevel.TEACHER, UserLevel.ADMIN
LOGIN_URL = "/login"
LISTING_PAGES = [
    "/admin/tableau-de-bord",
    "/admin/cours-groupes",
    "/admin/utilisateurs",
    "/admin/utilisateurs/import",
    "/admin/lecons-qcm",
    "/admin/notes-resultats",
    "/admin/tickets",
]
ANONYMOUS = None
# Les rôles qui n'ont pas accès à l'espace administrateur.
OTHER_ROLES = [ANONYMOUS, STUDENT, TEACHER]
ACTION_NAMES = [
    "create_group",
    "delete_group",
    "assign_course",
    "assign_teacher",
    "remove_teacher",
    "toggle_course",
    "update_course",
    "reply_ticket",
    "resolve_ticket",
    "archive_ticket",
    "restore_ticket",
]
TICKET_SUBJECT = "Leçon introuvable"


@pytest.fixture
def seeded_ids(database_file, create_user):
    # un groupe, un cours et un ticket d'élève existants : cibles des actions
    student_id = create_user(email="eleve.ticket@epitech.eu", level=STUDENT)
    teacher_id = create_user(email="prof.groupe@epitech.eu", level=TEACHER)
    with closing(get_connection(database_file)) as connection:
        with connection:
            group_id = connection.execute(
                load_query("groups/insert_group"), {"name": "Groupe cible"}
            ).lastrowid
            course_id = connection.execute(
                load_query("courses/insert_course"),
                {"title": "Cours cible", "description": "d", "category": "c"},
            ).lastrowid
            ticket_id = connection.execute(
                load_query("tickets/insert_ticket"),
                {
                    "user_id": student_id,
                    "subject": TICKET_SUBJECT,
                    "category": "cours",
                },
            ).lastrowid
            teacher_public_id = connection.execute(
                load_query("users/get_user_by_id"), {"id": teacher_id}
            ).fetchone()["public_id"]
    return {
        "group": group_id,
        "course": course_id,
        "ticket": ticket_id,
        "student": student_id,
        "teacher": teacher_id,
        "teacher_public_id": teacher_public_id,
    }


def admin_actions(ids):
    # chaque action qui modifie la base : adresse et formulaire valide
    return {
        "create_group": ("/admin/groupes/creer", {"name": "Groupe pirate"}),
        "delete_group": (f"/admin/groupes/{ids['group']}/supprimer", {}),
        "assign_course": (
            "/admin/groupes/associer-cours",
            {"group_id": ids["group"], "course_id": ids["course"]},
        ),
        "update_course_schedule": (
            "/admin/groupes/horaire-cours",
            {
                "group_id": ids["group"],
                "course_id": ids["course"],
                "available_at": "",
            },
        ),
        "assign_teacher": (
            "/admin/groupes/attribuer-professeur",
            {
                "teacher_public_id": ids["teacher_public_id"],
                "group_id": ids["group"],
            },
        ),
        "remove_teacher": (
            "/admin/groupes/retirer-professeur",
            {
                "teacher_public_id": ids["teacher_public_id"],
                "group_id": ids["group"],
            },
        ),
        "toggle_course": (
            f"/admin/cours/{ids['course']}/statut",
            {"is_published": "1"},
        ),
        "update_course": (
            f"/admin/cours/{ids['course']}/modifier",
            {"title": "Titre pirate", "category": "X", "description": "x"},
        ),
        "reply_ticket": (
            f"/admin/tickets/{ids['ticket']}/repondre",
            {"message": "Réponse pirate"},
        ),
        "resolve_ticket": (f"/admin/tickets/{ids['ticket']}/resoudre", {}),
        "archive_ticket": (f"/admin/tickets/{ids['ticket']}/archiver", {}),
        "restore_ticket": (f"/admin/tickets/{ids['ticket']}/restaurer", {}),
    }


def read_rows(database_file, sql):
    with closing(get_connection(database_file)) as connection:
        return [tuple(row) for row in connection.execute(sql)]


def with_csrf(test_client, form=None):
    # Jeton de la session, tel que le place le champ caché des formulaires.
    # Un autre rôle n'ouvre pas la page : on lui pose un jeton valide, pour
    # montrer que c'est bien le rôle qui est refusé, pas le jeton.
    test_client.get("/admin/cours-groupes")
    with test_client.session_transaction() as session:
        token = session.setdefault(SESSION_CSRF_TOKEN_KEY, "jeton-valide")
    return {**(form or {}), "csrf_token": token}


def client_as(app, log_in, level):
    test_client = app.test_client()
    if level is not ANONYMOUS:
        log_in(test_client, level=level)
    return test_client


@pytest.mark.parametrize("page", LISTING_PAGES)
def test_admin_pages_are_shown_to_an_admin(app, log_in, page):
    response = client_as(app, log_in, ADMIN).get(page)

    assert response.status_code == HTTPStatus.OK


def test_admin_opens_the_detail_of_a_ticket(app, log_in, seeded_ids):
    response = client_as(app, log_in, ADMIN).get(
        f"/admin/tickets/{seeded_ids['ticket']}"
    )

    assert response.status_code == HTTPStatus.OK
    assert TICKET_SUBJECT in response.get_data(as_text=True)


@pytest.mark.parametrize("level", OTHER_ROLES)
@pytest.mark.parametrize("page", LISTING_PAGES)
def test_admin_pages_are_refused_to_the_other_roles(
    app, log_in, page, level
):
    response = client_as(app, log_in, level).get(page)

    if level is ANONYMOUS:
        assert response.status_code == HTTPStatus.FOUND
        assert response.headers["Location"] == LOGIN_URL
    else:
        assert response.status_code == HTTPStatus.FORBIDDEN


@pytest.mark.parametrize("level", OTHER_ROLES)
def test_ticket_detail_is_refused_to_the_other_roles(
    app, log_in, seeded_ids, level
):
    # le ticket d'un élève n'est lisible ni par un autre élève, ni par un
    # professeur, ni par un visiteur : seul l'administrateur le consulte
    response = client_as(app, log_in, level).get(
        f"/admin/tickets/{seeded_ids['ticket']}"
    )

    if level is ANONYMOUS:
        assert response.status_code == HTTPStatus.FOUND
    else:
        assert response.status_code == HTTPStatus.FORBIDDEN
    assert TICKET_SUBJECT not in response.get_data(as_text=True)


def login_form_with_token(test_client, email, password):
    # le formulaire de connexion porte le jeton anti-CSRF de la session,
    # placé par la vraie page dans un champ caché
    test_client.get(LOGIN_URL)
    with test_client.session_transaction() as session:
        token = session[SESSION_CSRF_TOKEN_KEY]
    return {"email": email, "password": password, "csrf_token": token}


def test_the_owner_of_a_ticket_cannot_read_it_in_the_admin_space(
    app, seeded_ids
):
    # même le propriétaire du ticket est refusé : sa vue est /assistance
    owner = app.test_client()
    owner.post(
        "/login",
        data=login_form_with_token(
            owner, "eleve.ticket@epitech.eu", "Mot-de-passe-test-1"
        ),
    )

    response = owner.get(f"/admin/tickets/{seeded_ids['ticket']}")

    assert response.status_code == HTTPStatus.FORBIDDEN


@pytest.mark.parametrize("level", OTHER_ROLES)
@pytest.mark.parametrize("action_name", ACTION_NAMES)
def test_admin_actions_do_not_write_anything_for_the_other_roles(
    app, log_in, seeded_ids, database_content, level, action_name
):
    # formulaire valide, jeton CSRF valide, requête fabriquée à la main :
    # c'est le rôle qui est refusé, et la base reste intacte
    url, form = admin_actions(seeded_ids)[action_name]
    test_client = client_as(app, log_in, level)
    form = with_csrf(test_client, form)
    content_before = database_content()

    response = test_client.post(url, data=form)

    assert response.status_code in (HTTPStatus.FOUND, HTTPStatus.FORBIDDEN)
    assert database_content() == content_before


@pytest.mark.parametrize("level", OTHER_ROLES)
def test_refused_admin_action_is_logged_for_a_logged_in_user(
    app, log_in, caplog, level
):
    test_client = client_as(app, log_in, level)

    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        test_client.post("/admin/groupes/creer", data={"name": "Pirate"})

    refused = [
        message
        for message in caplog.messages
        if "refused on admin_create_group" in message
    ]
    assert len(refused) == (0 if level is ANONYMOUS else 1)


def test_admin_creates_a_group(app, log_in, database_content):
    test_client = client_as(app, log_in, ADMIN)

    response = test_client.post(
        "/admin/groupes/creer", data=with_csrf(test_client, {"name": "Web A"})
    )

    assert response.status_code == HTTPStatus.FOUND
    assert [row[1] for row in database_content()["user_groups"]] == ["Web A"]


def test_admin_updates_a_course(app, log_in, seeded_ids, database_file):
    # remplace les tests de création et de suppression de cours : ces routes
    # ont été retirées de `develop`
    test_client = client_as(app, log_in, ADMIN)

    response = test_client.post(
        f"/admin/cours/{seeded_ids['course']}/modifier",
        data=with_csrf(
            test_client,
            {"title": "Python", "category": "Code", "description": "Bases"},
        ),
    )

    assert response.status_code == HTTPStatus.FOUND
    assert read_rows(
        database_file, "SELECT title, category, description FROM courses"
    ) == [("Python", "Code", "Bases")]


def test_admin_publishes_a_course(app, log_in, seeded_ids, database_file):
    test_client = client_as(app, log_in, ADMIN)
    with closing(get_connection(database_file)) as connection, connection:
        connection.execute(
            "UPDATE users SET group_id = ? WHERE id = ?",
            (seeded_ids["group"], seeded_ids["student"]),
        )
        connection.execute(
            load_query("courses/insert_group_course"),
            {
                "group_id": seeded_ids["group"],
                "course_id": seeded_ids["course"],
                "available_at": None,
            },
        )
    published = "SELECT is_published FROM courses"
    assert read_rows(database_file, published) == [(0,)]

    test_client.post(
        f"/admin/cours/{seeded_ids['course']}/statut",
        data=with_csrf(test_client, {"is_published": "1"}),
    )
    test_client.post(
        f"/admin/cours/{seeded_ids['course']}/statut",
        data=with_csrf(test_client, {"is_published": "1"}),
    )

    assert read_rows(database_file, published) == [(1,)]
    assert read_rows(
        database_file,
        "SELECT user_id, type, related_course_id FROM notifications",
    ) == [(seeded_ids["student"], "new_course", seeded_ids["course"])]


def test_admin_assigns_a_course_to_a_group(
    app, log_in, seeded_ids, database_content
):
    test_client = client_as(app, log_in, ADMIN)

    test_client.post(
        "/admin/groupes/associer-cours",
        data=with_csrf(
            test_client,
            {
                "group_id": seeded_ids["group"],
                "course_id": seeded_ids["course"],
            },
        ),
    )

    assigned = database_content()["group_courses"]
    assert [row[:2] for row in assigned] == [
        (seeded_ids["group"], seeded_ids["course"])
    ]


def test_admin_deletes_a_group(app, log_in, seeded_ids, database_content):
    test_client = client_as(app, log_in, ADMIN)

    test_client.post(
        f"/admin/groupes/{seeded_ids['group']}/supprimer",
        data=with_csrf(test_client),
    )

    assert database_content()["user_groups"] == []


def test_admin_replies_to_a_ticket_and_notifies_its_owner(
    app, log_in, seeded_ids, database_file
):
    test_client = client_as(app, log_in, ADMIN)

    response = test_client.post(
        f"/admin/tickets/{seeded_ids['ticket']}/repondre",
        data=with_csrf(test_client, {"message": "Voici la solution."}),
    )

    assert response.status_code == HTTPStatus.FOUND
    # le message est écrit par l'administrateur connecté, jamais par un
    # identifiant envoyé dans le formulaire
    [(author_id, message)] = read_rows(
        database_file, "SELECT author_id, message FROM ticket_messages"
    )
    assert message == "Voici la solution."
    assert author_id != seeded_ids["student"]
    assert read_rows(
        database_file, "SELECT user_id, type FROM notifications"
    ) == [(seeded_ids["student"], "ticket_reply")]


def test_admin_reply_cannot_be_written_in_the_name_of_someone_else(
    app, log_in, seeded_ids, database_file
):
    test_client = client_as(app, log_in, ADMIN)

    test_client.post(
        f"/admin/tickets/{seeded_ids['ticket']}/repondre",
        data=with_csrf(
            test_client,
            {"message": "Réponse", "author_id": seeded_ids["student"]},
        ),
    )

    authors = read_rows(database_file, "SELECT author_id FROM ticket_messages")
    assert (seeded_ids["student"],) not in authors


def test_admin_resolves_a_ticket(app, log_in, seeded_ids, database_file):
    test_client = client_as(app, log_in, ADMIN)

    response = test_client.post(
        f"/admin/tickets/{seeded_ids['ticket']}/resoudre",
        data=with_csrf(test_client),
    )

    assert response.status_code == HTTPStatus.FOUND
    assert read_rows(
        database_file,
        "SELECT status, resolved_at IS NOT NULL FROM tickets",
    ) == [("resolved", 1)]


def test_admin_cannot_use_the_pages_of_the_other_spaces(app, log_in):
    test_client = client_as(app, log_in, ADMIN)

    other_spaces = (
        "/tableau-de-bord",
        "/professeur/tableau-de-bord",
        "/assistance",
    )

    statuses = [test_client.get(url).status_code for url in other_spaces]

    assert statuses == [HTTPStatus.FORBIDDEN] * 3


IMPORT_URL = "/admin/utilisateurs/import"
IMPORT_CSV = (
    "email,prenom,nom,groupe,niveau\n"
    "lea.martin@epitech.eu,Léa,Martin,Groupe cible,0\n"
    "paul.durand@epitech.eu,Paul,Durand,,1\n"
    "admin.pirate@epitech.eu,Ad,Min,,2\n"
).encode("utf-8")


def post_import(test_client, content=IMPORT_CSV, file_name="comptes.csv"):
    return test_client.post(
        IMPORT_URL,
        data=with_csrf(
            test_client, {"csv_file": (io.BytesIO(content), file_name)}
        ),
        content_type="multipart/form-data",
    )


def imported_users(database_file):
    return read_rows(
        database_file,
        "SELECT email, level, group_id, must_change_password FROM users"
        " WHERE email IN ('lea.martin@epitech.eu', 'paul.durand@epitech.eu',"
        " 'admin.pirate@epitech.eu') ORDER BY email",
    )


def test_user_import_form_is_linked_from_the_users_page(app, log_in):
    test_client = client_as(app, log_in, ADMIN)

    users_page = test_client.get("/admin/utilisateurs").get_data(as_text=True)
    form_page = test_client.get(IMPORT_URL).get_data(as_text=True)

    assert f'href="{IMPORT_URL}"' in users_page
    assert 'enctype="multipart/form-data"' in form_page
    assert 'name="csv_file"' in form_page


def test_admin_imports_a_csv_and_sees_the_report_once(
    app, log_in, seeded_ids, database_file, fast_import_hash
):
    test_client = client_as(app, log_in, ADMIN)

    response = post_import(test_client)

    page = response.get_data(as_text=True)
    assert response.status_code == HTTPStatus.OK
    assert response.headers["Cache-Control"] == "no-store"
    assert "2 compte(s) créé(s)" in page
    assert "1 ligne(s) refusée(s)" in page
    assert str(escape(messages.USER_IMPORT_ADMIN_LEVEL_REASON)) in page
    assert imported_users(database_file) == [
        ("lea.martin@epitech.eu", 0, seeded_ids["group"], 1),
        ("paul.durand@epitech.eu", 1, None, 1),
    ]
    # le mot de passe temporaire n'apparaît plus sur la liste des comptes
    assert "Modification requise" in test_client.get(
        "/admin/utilisateurs"
    ).get_data(as_text=True)


def test_imported_account_sets_its_own_password_after_the_temporary_one(
    app,
    log_in,
    seeded_ids,
    database_file,
    fast_import_hash,
    fast_first_password_hash,
    monkeypatch,
):
    # SCRUM-9 puis SCRUM-12 : le compte importé se connecte avec son mot de
    # passe temporaire, ne peut ouvrir que le formulaire, puis choisit le sien
    monkeypatch.setattr(
        "backend.services.user_import.secrets.token_urlsafe",
        lambda size: "Temporaire-123456",
    )
    post_import(client_as(app, log_in, ADMIN))
    imported_client = app.test_client()

    response = imported_client.post(
        "/login",
        data=login_form_with_token(
            imported_client, "paul.durand@epitech.eu", "Temporaire-123456"
        ),
    )

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == "/premier-mot-de-passe"
    pending_state = (
        "SELECT must_change_password FROM users"
        " WHERE email = 'paul.durand@epitech.eu'"
    )
    assert read_rows(database_file, pending_state) == [(1,)]
    teacher_dashboard = "/professeur/tableau-de-bord"
    assert imported_client.get(teacher_dashboard).headers["Location"] == (
        "/premier-mot-de-passe"
    )
    imported_client.get("/premier-mot-de-passe")
    with imported_client.session_transaction() as session:
        token = session[SESSION_CSRF_TOKEN_KEY]
    saved = imported_client.post(
        "/premier-mot-de-passe",
        data={
            "csrf_token": token,
            "new_password": "Mot-de-passe-perso-2026",
            "confirm_password": "Mot-de-passe-perso-2026",
        },
    )
    assert saved.headers["Location"] == teacher_dashboard
    assert read_rows(database_file, pending_state) == [(0,)]
    assert imported_client.get(teacher_dashboard).status_code == HTTPStatus.OK


def test_imported_values_are_escaped_in_the_report(
    app, log_in, seeded_ids, fast_import_hash
):
    content = (
        "email,prenom,nom,groupe,niveau\n"
        "x@epitech.eu,<script>alert(1)</script>,Nom,,1\n"
    ).encode("utf-8")

    page = post_import(client_as(app, log_in, ADMIN), content).get_data(
        as_text=True
    )

    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page


@pytest.mark.parametrize(
    ("content", "file_name", "status", "message"),
    [
        (b"", "", HTTPStatus.BAD_REQUEST,
         messages.USER_IMPORT_MISSING_FILE_ERROR),
        (b"", "comptes.csv", HTTPStatus.BAD_REQUEST,
         messages.USER_IMPORT_EMPTY_FILE_ERROR),
        (b"email,prenom\nx@y.fr,X\n", "comptes.csv", HTTPStatus.BAD_REQUEST,
         messages.USER_IMPORT_MISSING_COLUMNS_ERROR.format(
             columns="nom, groupe"
         )),
        (b"x" * (MAX_CSV_FILE_BYTES + 1), "comptes.csv",
         HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
         messages.USER_IMPORT_TOO_LARGE_ERROR.format(
             max_kilobytes=MAX_CSV_FILE_BYTES // 1024
         )),
        (b"x" * (2 * MAX_CSV_FILE_BYTES), "comptes.csv",
         HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
         messages.USER_IMPORT_TOO_LARGE_ERROR.format(
             max_kilobytes=MAX_CSV_FILE_BYTES // 1024
         )),
    ],
)
def test_refused_import_file_shows_its_message_and_creates_nothing(
    app, log_in, database_content, content, file_name, status, message
):
    test_client = client_as(app, log_in, ADMIN)
    content_before = database_content()

    response = post_import(test_client, content, file_name)

    assert response.status_code == status
    assert response.headers["Cache-Control"] == "no-store"
    assert str(escape(message)) in response.get_data(as_text=True)
    assert database_content() == content_before


def test_import_without_any_form_field_is_a_bad_request(app, log_in):
    response = client_as(app, log_in, ADMIN).post(IMPORT_URL)

    assert response.status_code == HTTPStatus.BAD_REQUEST


@pytest.mark.parametrize("level", OTHER_ROLES)
def test_import_is_refused_to_the_other_roles_without_any_write(
    app, log_in, seeded_ids, database_content, fast_import_hash, level
):
    # requête POST fabriquée à la main, avec un fichier valide
    test_client = client_as(app, log_in, level)
    content_before = database_content()

    response = post_import(test_client)

    if level is ANONYMOUS:
        assert response.status_code == HTTPStatus.FOUND
        assert response.headers["Location"] == LOGIN_URL
    else:
        assert response.status_code == HTTPStatus.FORBIDDEN
    assert "lea.martin" not in response.get_data(as_text=True)
    assert database_content() == content_before


def test_get_on_the_import_address_never_imports(
    app, log_in, database_content
):
    test_client = client_as(app, log_in, ADMIN)
    content_before = database_content()

    response = test_client.get(
        IMPORT_URL, query_string={"csv_file": "lea@epitech.eu,Léa,M,,1"}
    )

    assert response.status_code == HTTPStatus.OK
    assert database_content() == content_before


def test_import_logs_contain_no_personal_data_nor_password(
    app, log_in, seeded_ids, fast_import_hash, caplog, monkeypatch
):
    monkeypatch.setattr(
        "backend.services.user_import.secrets.token_urlsafe",
        lambda size: "Temporaire-123456",
    )
    test_client = client_as(app, log_in, ADMIN)

    with caplog.at_level(logging.DEBUG):
        post_import(test_client)

    logged = " ".join(caplog.messages)
    assert "User import done: 2 created, 1 rejected" in logged
    for private_value in (
        "lea.martin", "paul.durand", "Léa", "Durand", "Temporaire-123456"
    ):
        assert private_value not in logged


def test_temporary_password_is_shown_only_in_the_report_and_never_stored(
    app, log_in, seeded_ids, database_file, fast_import_hash, monkeypatch
):
    test_client = client_as(app, log_in, ADMIN)
    # le formulaire place d'abord le jeton CSRF dans la session, avant que
    # `secrets.token_urlsafe` (module partagé) ne soit remplacé
    test_client.get(IMPORT_URL)
    monkeypatch.setattr(
        "backend.services.user_import.secrets.token_urlsafe",
        lambda size: "Temporaire-123456",
    )
    with test_client.session_transaction() as session_before:
        keys_before = set(session_before)

    report = post_import(test_client)

    assert "Temporaire-123456" in report.get_data(as_text=True)
    assert report.headers["Cache-Control"] == "no-store"
    assert report.headers["Pragma"] == "no-cache"
    # ni dans le fichier SQLite (texte brut), ni dans la session
    assert b"Temporaire-123456" not in database_file.read_bytes()
    with test_client.session_transaction() as session_after:
        assert set(session_after) == keys_before
        assert "Temporaire-123456" not in str(dict(session_after))
    # aucune autre page ne le réaffiche
    for page in ("/admin/utilisateurs", IMPORT_URL):
        assert "Temporaire-123456" not in test_client.get(page).get_data(
            as_text=True
        )


# Import d'un cours HTML et de ses médias (SCRUM-13).
COURSE_IMPORT_URL = "/admin/cours/import"
VALID_COURSE_HTML = (
    b'<section data-lesson="Les variables"><p>'
    b'Texte</p><img src="schema.png" alt="S"></section>'
    b'<section data-lesson="En vid\xc3\xa9o">'
    b'<video src="demo.mp4"></video></section>'
)


def csrf_token_of(test_client):
    test_client.get(COURSE_IMPORT_URL)
    with test_client.session_transaction() as session:
        return session[SESSION_CSRF_TOKEN_KEY]


def course_import_form(
    token, make_png, make_mp4, html=VALID_COURSE_HTML, **fields
):
    form = {
        "title": "Python débutant",
        "category": "PROGRAMMATION",
        "description": "Premiers pas.",
        "html_file": (io.BytesIO(html), "cours.html"),
        "media_files": [
            (io.BytesIO(make_png()), "schema.png"),
            (io.BytesIO(make_mp4()), "demo.mp4"),
        ],
    }
    if token is not None:
        form["csrf_token"] = token
    form.update(fields)
    return form


def latest_import_token(test_client):
    # jeton d'envoi du dernier formulaire d'import affiché dans la session
    with test_client.session_transaction() as session:
        return (session.get(SESSION_IMPORT_TOKENS_KEY) or [""])[-1]


def post_course_import(test_client, form):
    # comme le navigateur : le formulaire renvoie le jeton d'envoi affiché
    form.setdefault(IMPORT_TOKEN_FIELD, latest_import_token(test_client))
    return test_client.post(
        COURSE_IMPORT_URL, data=form, content_type="multipart/form-data"
    )


def test_course_import_form_carries_a_csrf_token_and_the_groups(
    admin_client, create_group
):
    create_group("Web A")

    response = admin_client.get(COURSE_IMPORT_URL)

    page = response.get_data(as_text=True)
    assert response.status_code == HTTPStatus.OK
    with admin_client.session_transaction() as session:
        assert (
            f'name="csrf_token" value="{session[SESSION_CSRF_TOKEN_KEY]}"'
            in page
        )
    assert 'name="group_ids"' in page and "Web A" in page
    assert 'enctype="multipart/form-data"' in page


def test_courses_page_links_to_the_course_import(admin_client):
    assert COURSE_IMPORT_URL in admin_client.get(
        "/admin/cours-groupes"
    ).get_data(as_text=True)


def test_valid_course_import_creates_a_draft_and_shows_the_report(
    admin_client, create_group, make_png, make_mp4, count_rows, upload_folder
):
    group_id = create_group("Web A")
    form = course_import_form(
        csrf_token_of(admin_client),
        make_png,
        make_mp4,
        group_ids=str(group_id),
    )

    response = post_course_import(admin_client, form)

    page = response.get_data(as_text=True)
    assert response.status_code == HTTPStatus.CREATED
    assert "brouillon" in page and "/admin/cours/1/apercu" in page
    assert page.count("Accepté") == 3
    assert count_rows() == {
        "courses": 1,
        "lessons": 2,
        "course_steps": 2,
        "course_assets": 2,
        "group_courses": 1,
        "notifications": 0,
    }
    assert (
        len([path for path in upload_folder.rglob("*") if path.is_file()]) == 2
    )


def stored_file_count(upload_folder):
    return len([path for path in upload_folder.rglob("*") if path.is_file()])


def test_reloading_the_import_report_does_not_create_a_second_course(
    admin_client, make_png, make_mp4, count_rows, upload_folder
):
    # F5 sur le bilan : le navigateur renvoie le même formulaire, jeton
    # d'envoi compris (défaut de l'audit E2E, B-03 : deux brouillons)
    form = course_import_form(csrf_token_of(admin_client), make_png, make_mp4)
    form[IMPORT_TOKEN_FIELD] = latest_import_token(admin_client)
    first = post_course_import(admin_client, dict(form))
    rows_after_first = count_rows()
    resent = course_import_form(
        form["csrf_token"], make_png, make_mp4,
        **{IMPORT_TOKEN_FIELD: form[IMPORT_TOKEN_FIELD]},
    )

    second = post_course_import(admin_client, resent)

    assert first.status_code == HTTPStatus.CREATED
    assert second.status_code == HTTPStatus.CONFLICT
    page = second.get_data(as_text=True)
    assert str(escape(messages.COURSE_IMPORT_ALREADY_SUBMITTED_ERROR)) in page
    assert count_rows() == rows_after_first
    assert rows_after_first["courses"] == 1
    assert stored_file_count(upload_folder) == 2


@pytest.mark.parametrize("import_token", ["", "jeton-inconnu"])
def test_course_import_without_a_pending_import_token_writes_nothing(
    admin_client, make_png, make_mp4, count_rows, upload_folder, import_token
):
    form = course_import_form(
        csrf_token_of(admin_client), make_png, make_mp4,
        **{IMPORT_TOKEN_FIELD: import_token},
    )

    response = post_course_import(admin_client, form)

    assert response.status_code == HTTPStatus.CONFLICT
    assert count_rows()["courses"] == 0
    assert stored_file_count(upload_folder) == 0


def test_course_import_page_gives_a_new_token_after_each_import(
    admin_client, make_png, make_mp4, count_rows
):
    csrf_token = csrf_token_of(admin_client)
    first_token = latest_import_token(admin_client)
    post_course_import(
        admin_client, course_import_form(csrf_token, make_png, make_mp4)
    )
    second_token = latest_import_token(admin_client)

    response = post_course_import(
        admin_client,
        course_import_form(csrf_token, make_png, make_mp4, title="Autre"),
    )

    assert second_token not in ("", first_token)
    assert f'value="{second_token}"' not in response.get_data(as_text=True)
    assert response.status_code == HTTPStatus.CREATED
    assert count_rows()["courses"] == 2


def test_refused_course_import_consumes_its_token_and_offers_a_new_one(
    admin_client, make_png, make_mp4, count_rows
):
    csrf_token = csrf_token_of(admin_client)
    refused_form = course_import_form(csrf_token, make_png, make_mp4)
    refused_form["media_files"].append((io.BytesIO(b"GIF89a"), "anim.gif"))
    used_token = latest_import_token(admin_client)
    refused = post_course_import(admin_client, refused_form)

    resent = post_course_import(
        admin_client,
        course_import_form(
            csrf_token, make_png, make_mp4, **{IMPORT_TOKEN_FIELD: used_token}
        ),
    )
    corrected = post_course_import(
        admin_client, course_import_form(csrf_token, make_png, make_mp4)
    )

    assert refused.status_code == HTTPStatus.BAD_REQUEST
    assert resent.status_code == HTTPStatus.CONFLICT
    assert corrected.status_code == HTTPStatus.CREATED
    assert count_rows()["courses"] == 1


def test_two_open_import_forms_can_each_be_sent_once(
    admin_client, make_png, make_mp4, count_rows
):
    csrf_token = csrf_token_of(admin_client)
    first_tab = latest_import_token(admin_client)
    admin_client.get(COURSE_IMPORT_URL)
    second_tab = latest_import_token(admin_client)

    statuses = [
        post_course_import(
            admin_client,
            course_import_form(
                csrf_token, make_png, make_mp4, title=title,
                **{IMPORT_TOKEN_FIELD: token},
            ),
        ).status_code
        for title, token in (("Onglet 1", first_tab), ("Onglet 2", second_tab))
    ]

    assert statuses == [HTTPStatus.CREATED, HTTPStatus.CREATED]
    assert count_rows()["courses"] == 2


def test_only_the_most_recent_import_forms_stay_valid(
    admin_client, make_png, make_mp4, count_rows
):
    csrf_token = csrf_token_of(admin_client)
    oldest = latest_import_token(admin_client)
    for _ in range(MAX_PENDING_IMPORT_TOKENS):
        admin_client.get(COURSE_IMPORT_URL)
    with admin_client.session_transaction() as session:
        pending = session[SESSION_IMPORT_TOKENS_KEY]

    response = post_course_import(
        admin_client,
        course_import_form(
            csrf_token, make_png, make_mp4, **{IMPORT_TOKEN_FIELD: oldest}
        ),
    )

    assert len(pending) == MAX_PENDING_IMPORT_TOKENS
    assert oldest not in pending
    assert response.status_code == HTTPStatus.CONFLICT
    assert count_rows()["courses"] == 0


def test_course_import_pages_are_never_cached(
    admin_client, make_png, make_mp4
):
    form_page = admin_client.get(COURSE_IMPORT_URL)

    report = post_course_import(
        admin_client,
        course_import_form(csrf_token_of(admin_client), make_png, make_mp4),
    )

    assert form_page.headers["Cache-Control"] == "no-store"
    assert report.status_code == HTTPStatus.CREATED
    assert report.headers["Cache-Control"] == "no-store"


def test_refused_course_import_shows_each_file_and_its_reasons(
    admin_client, make_png, make_mp4, count_rows
):
    form = course_import_form(csrf_token_of(admin_client), make_png, make_mp4)
    form["media_files"].append((io.BytesIO(b"GIF89a"), "anim.gif"))

    response = post_course_import(admin_client, form)

    page = response.get_data(as_text=True)
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert str(escape(messages.COURSE_IMPORT_UNSUPPORTED_MEDIA_REASON)) in page
    assert "Refusé" in page and "anim.gif" in page
    assert count_rows()["courses"] == 0


@pytest.mark.parametrize("token", [None, "", "jeton-forge"])
def test_course_import_without_a_valid_csrf_token_writes_nothing(
    admin_client, make_png, make_mp4, count_rows, upload_folder, token
):
    csrf_token_of(admin_client)

    response = post_course_import(
        admin_client, course_import_form(token, make_png, make_mp4)
    )

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert str(escape(messages.COURSE_IMPORT_CSRF_ERROR)) in response.get_data(
        as_text=True
    )
    assert count_rows()["courses"] == 0
    assert not upload_folder.exists()


def test_course_import_token_of_another_session_is_refused(
    app, admin_client, log_in, make_png, make_mp4, count_rows
):
    other_admin = app.test_client()
    log_in(other_admin, level=ADMIN)
    foreign_token = csrf_token_of(other_admin)
    csrf_token_of(admin_client)

    response = post_course_import(
        admin_client, course_import_form(foreign_token, make_png, make_mp4)
    )

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert count_rows()["courses"] == 0


@pytest.mark.parametrize("role", [STUDENT, TEACHER])
def test_other_roles_cannot_import_a_course_even_with_a_token(
    client, log_in, make_png, make_mp4, count_rows, role
):
    log_in(client, level=role)
    with client.session_transaction() as session:
        session[SESSION_CSRF_TOKEN_KEY] = "jeton"

    response = post_course_import(
        client, course_import_form("jeton", make_png, make_mp4)
    )

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert count_rows()["courses"] == 0


def test_anonymous_course_import_is_sent_to_the_login(
    client, make_png, make_mp4, count_rows
):
    response = post_course_import(
        client, course_import_form("x", make_png, make_mp4)
    )
    assert response.headers["Location"] == LOGIN_URL
    assert count_rows()["courses"] == 0


def test_too_large_course_import_is_refused_before_reading(
    admin_client, monkeypatch, make_png, make_mp4, count_rows
):
    form = course_import_form(csrf_token_of(admin_client), make_png, make_mp4)
    monkeypatch.setattr("backend.routes.course_import_page.MAX_IMPORT_REQUEST_BYTES", 100)

    response = post_course_import(admin_client, form)

    assert response.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE
    assert count_rows()["courses"] == 0


def test_storage_failure_is_reported_and_creates_nothing(
    admin_client, monkeypatch, make_png, make_mp4, count_rows, upload_folder
):
    def failing_rename(source, target):
        raise OSError("disque indisponible")

    form = course_import_form(csrf_token_of(admin_client), make_png, make_mp4)
    monkeypatch.setattr(
        "backend.services.course_import.os.rename", failing_rename
    )

    response = post_course_import(admin_client, form)

    assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
    assert str(
        escape(messages.COURSE_IMPORT_STORAGE_ERROR)
    ) in response.get_data(as_text=True)
    assert count_rows()["courses"] == 0
    assert [path for path in upload_folder.rglob("*") if path.is_file()] == []


def test_course_import_page_never_reflects_the_uploaded_html(
    admin_client, make_png, make_mp4
):
    html = (
        b'<section data-lesson="&lt;script&gt;alert(1)&lt;/script&gt;">'
        b"<p>x</p></section><script>alert(2)</script>"
    )
    form = course_import_form(
        csrf_token_of(admin_client),
        make_png,
        make_mp4,
        html=html,
        media_files=[],
    )

    page = post_course_import(admin_client, form).get_data(as_text=True)

    assert "<script>alert" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page


def test_course_preview_shows_sanitized_lessons_with_media_urls(
    admin_client, database_file, make_png, make_mp4
):
    post_course_import(
        admin_client,
        course_import_form(csrf_token_of(admin_client), make_png, make_mp4),
    )
    with closing(get_connection(database_file)) as connection:
        stored = dict(
            connection.execute(
                "SELECT file_name, stored_name FROM course_assets"
            ).fetchall()
        )
        with connection:
            # contenu modifié en base après l'import : neutralisé à l'affichage
            connection.execute(
                "UPDATE lessons SET html_content = html_content || "
                "'<img src=x onerror=alert(1)><script>alert(1)</script>'"
            )

    response = admin_client.get("/admin/cours/1/apercu")

    page = response.get_data(as_text=True)
    assert response.status_code == HTTPStatus.OK
    assert f'<img src="/medias/cours/{stored["schema.png"]}" alt="S">' in page
    assert (
        f'<video src="/medias/cours/{stored["demo.mp4"]}" controls></video>'
        in page
    )
    assert "onerror" not in page and "<script>alert" not in page
    assert "Brouillon" in page
    assert "script-src 'self'" in response.headers["Content-Security-Policy"]
    assert (
        "frame-ancestors 'none'"
        in response.headers["Content-Security-Policy"]
    )
    assert response.headers["X-Frame-Options"] == "DENY"


def test_course_preview_offers_lesson_editing(admin_client, draft_course_id):
    page = admin_client.get(
        f"/admin/cours/{draft_course_id}/apercu"
    ).get_data(as_text=True)

    assert 'href="/admin/lecons/' in page
    assert "Modifier cette leçon" in page


def test_course_preview_loads_dark_mode_from_a_site_script(
    admin_client, draft_course_id
):
    # sa CSP interdit tout script en ligne : le bouton « Mode sombre » doit
    # donc venir d'un fichier du site, sans le script en ligne de base.html
    response = admin_client.get(f"/admin/cours/{draft_course_id}/apercu")

    page = response.get_data(as_text=True)
    assert "/static/js/theme.js" in page
    assert "/static/css/ui.css" in page
    assert re.findall(r"<script>(.*?)</script>", page, re.DOTALL) == []


def test_lesson_edit_page_loads_dark_mode_from_a_site_script(
    admin_client, database_file, draft_course_id
):
    lesson_id = read_rows(
        database_file,
        "SELECT id FROM lessons"
        f" WHERE course_id = {draft_course_id} ORDER BY id LIMIT 1",
    )[0][0]

    page = admin_client.get(f"/admin/lecons/{lesson_id}/modifier").get_data(
        as_text=True
    )

    assert "/static/js/theme.js" in page
    assert re.findall(r"<script>(.*?)</script>", page, re.DOTALL) == []


def test_course_copy_keeps_the_lessons_in_their_order(
    admin_client, database_file, draft_course_id
):
    response = admin_client.post(
        f"/admin/cours/{draft_course_id}/dupliquer",
        data=with_csrf(admin_client),
    )

    assert response.status_code == HTTPStatus.SEE_OTHER
    copied_course = read_rows(
        database_file,
        "SELECT id, title, is_published FROM courses "
        "WHERE id != " + str(draft_course_id),
    )[0]
    assert copied_course[1:] == ("Cours QCM (copie)", 0)
    assert read_rows(
        database_file,
        f"SELECT title FROM lessons WHERE course_id = {copied_course[0]} "
        "ORDER BY id",
    ) == [("L1",), ("L2",)]
    assert read_rows(
        database_file,
        f"SELECT COUNT(*) FROM group_courses "
        f"WHERE course_id = {copied_course[0]}",
    ) == [(0,)]


def test_admin_can_preview_a_single_sanitized_lesson(
    admin_client, database_file, draft_course_id
):
    lesson_id = read_rows(
        database_file,
        "SELECT id FROM lessons "
        f"WHERE course_id = {draft_course_id} ORDER BY id LIMIT 1",
    )[0][0]

    response = admin_client.get(f"/admin/lecons/{lesson_id}/apercu")

    assert response.status_code == HTTPStatus.OK
    assert "<p>x</p>" in response.get_data(as_text=True)
    assert response.headers["X-Frame-Options"] == "DENY"


def test_admin_can_duplicate_a_lesson_after_its_source(
    admin_client, database_file, draft_course_id
):
    lesson_id = read_rows(
        database_file,
        "SELECT id FROM lessons "
        f"WHERE course_id = {draft_course_id} ORDER BY id LIMIT 1",
    )[0][0]

    response = admin_client.post(
        f"/admin/lecons/{lesson_id}/dupliquer",
        data=with_csrf(admin_client),
    )

    assert response.status_code == HTTPStatus.SEE_OTHER
    assert read_rows(
        database_file,
        "SELECT l.title FROM course_steps s "
        "JOIN lessons l ON l.id = s.lesson_id "
        f"WHERE s.course_id = {draft_course_id} ORDER BY s.position",
    ) == [("L1",), ("L1 (copie)",), ("L2",)]


def test_lesson_edit_form_loads_existing_values(
    admin_client, database_file, draft_course_id
):
    lesson_id = read_rows(
        database_file,
        "SELECT id FROM lessons"
        f" WHERE course_id = {draft_course_id} ORDER BY id LIMIT 1",
    )[0][0]

    response = admin_client.get(f"/admin/lecons/{lesson_id}/modifier")
    page = response.get_data(as_text=True)

    assert response.status_code == HTTPStatus.OK
    assert 'value="L1"' in page
    assert "&lt;p&gt;x&lt;/p&gt;" in page
    assert 'name="csrf_token"' in page


def test_admin_can_update_lesson_and_add_a_media_file(
    admin_client, database_file, draft_course_id, make_png, upload_folder
):
    lesson_id = read_rows(
        database_file,
        "SELECT id FROM lessons"
        f" WHERE course_id = {draft_course_id} ORDER BY id LIMIT 1",
    )[0][0]
    token = csrf_token_of(admin_client)
    png = make_png()
    response = admin_client.post(
        f"/admin/lecons/{lesson_id}/modifier",
        data={
            "csrf_token": token,
            "title": "Leçon mise à jour",
            "html_content": (
                "<h2>Nouveau contenu</h2>"
                "<script>alert(1)</script>"
                '<img src="schema-revu.png" alt="Schéma">'
            ),
            "media_files": (io.BytesIO(png), "schema-revu.png"),
        },
        content_type="multipart/form-data",
    )

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == (
        f"/admin/cours/{draft_course_id}/apercu"
    )
    saved = read_rows(
        database_file,
        "SELECT title, html_content FROM lessons"
        f" WHERE id = {lesson_id}",
    )[0]
    assert saved == (
        "Leçon mise à jour",
        '<h2>Nouveau contenu</h2><img src="schema-revu.png" alt="Schéma">',
    )
    asset = read_rows(
        database_file,
        "SELECT stored_name, size_bytes FROM course_assets"
        f" WHERE course_id = {draft_course_id}"
        " AND file_name = 'schema-revu.png'",
    )[0]
    assert (
        upload_folder / "courses" / str(draft_course_id) / asset[0]
    ).is_file()
    assert asset[1] == len(png)


def test_lesson_edit_rejects_an_unknown_media_reference_without_changes(
    admin_client, database_file, draft_course_id
):
    lesson_id = read_rows(
        database_file,
        "SELECT id FROM lessons"
        f" WHERE course_id = {draft_course_id} ORDER BY id LIMIT 1",
    )[0][0]
    before = read_rows(
        database_file,
        "SELECT title, html_content FROM lessons"
        f" WHERE id = {lesson_id}",
    )

    response = admin_client.post(
        f"/admin/lecons/{lesson_id}/modifier",
        data={
            "csrf_token": csrf_token_of(admin_client),
            "title": "Titre refusé",
            "html_content": '<img src="absent.png">',
        },
    )

    assert response.status_code == HTTPStatus.FOUND
    assert read_rows(
        database_file,
        "SELECT title, html_content FROM lessons"
        f" WHERE id = {lesson_id}",
    ) == before


def first_lesson_id(database_file, course_id):
    return read_rows(
        database_file,
        "SELECT id FROM lessons"
        f" WHERE course_id = {course_id} ORDER BY id LIMIT 1",
    )[0][0]


def test_lesson_edit_refuses_an_oversized_body_before_reading_the_form(
    admin_client, database_file, draft_course_id
):
    # le jeton CSRF lit le formulaire : la limite doit être posée avant,
    # sinon un corps énorme serait lu en entier puis refusé pour son jeton
    lesson_id = first_lesson_id(database_file, draft_course_id)
    before = read_rows(
        database_file,
        f"SELECT title, html_content FROM lessons WHERE id = {lesson_id}",
    )

    response = admin_client.post(
        f"/admin/lecons/{lesson_id}/modifier",
        data={"csrf_token": "jeton-faux", "title": "Trop gros"},
        environ_overrides={
            "CONTENT_LENGTH": str(LESSON_EDIT_MAX_REQUEST_BYTES + 1)
        },
    )

    assert response.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE
    assert read_rows(
        database_file,
        f"SELECT title, html_content FROM lessons WHERE id = {lesson_id}",
    ) == before


def test_lesson_edit_accepts_a_body_above_the_global_limit(
    admin_client, database_file, draft_course_id
):
    # le plafond global des requêtes (128 Kio) ne doit pas empêcher d'enregistrer
    # une longue leçon : la vue relève sa propre limite
    lesson_id = first_lesson_id(database_file, draft_course_id)
    long_content = "<p>Paragraphe de la leçon.</p>" * 8000
    assert len(long_content) > DEFAULT_MAX_REQUEST_BYTES

    response = admin_client.post(
        f"/admin/lecons/{lesson_id}/modifier",
        data={
            "csrf_token": csrf_token_of(admin_client),
            "title": "Longue leçon",
            "html_content": long_content,
        },
    )

    assert response.status_code == HTTPStatus.FOUND
    assert read_rows(
        database_file, f"SELECT title FROM lessons WHERE id = {lesson_id}"
    ) == [("Longue leçon",)]


def test_preview_of_an_unknown_course_is_not_found(admin_client):
    assert (
        admin_client.get("/admin/cours/999/apercu").status_code
        == HTTPStatus.NOT_FOUND
    )


def test_imported_course_appears_as_a_draft_in_the_course_list(
    admin_client, make_png, make_mp4
):
    post_course_import(
        admin_client,
        course_import_form(csrf_token_of(admin_client), make_png, make_mp4),
    )

    page = admin_client.get("/admin/cours-groupes").get_data(as_text=True)

    assert "Python débutant" in page and "Brouillon" in page
    assert "/admin/cours/1/apercu" in page


# Import d'un QCM (SCRUM-14).
QUIZ_IMPORT_URL = "/admin/qcm/import"


@pytest.fixture
def draft_course_id(database_file):
    # cours en brouillon avec deux leçons du parcours
    with closing(get_connection(database_file)) as connection:
        with connection:
            course_id = connection.execute(
                load_query("courses/insert_course"),
                {"title": "Cours QCM", "description": None, "category": None},
            ).lastrowid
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
    return course_id


def quiz_json(**fields):
    document = {
        "title": "QCM <b>gras</b>",
        "questions": [
            {
                "question": "Que vaut <script>alert(1)</script> ?",
                "answers": ["Bonne <i>réponse</i>", "Mauvaise"],
                "correct": ["Bonne <i>réponse</i>"],
            }
        ],
        **fields,
    }
    return json.dumps(document).encode()


def quiz_csrf_token(test_client):
    test_client.get(QUIZ_IMPORT_URL)
    with test_client.session_transaction() as session:
        return session[SESSION_CSRF_TOKEN_KEY]


def post_quiz(test_client, course_id, content, token, file_name="qcm.json"):
    form = {
        "course_id": str(course_id),
        "quiz_file": (io.BytesIO(content), file_name),
    }
    if token is not None:
        form["csrf_token"] = token
    return test_client.post(
        QUIZ_IMPORT_URL, data=form, content_type="multipart/form-data"
    )


def quiz_rows(database_file):
    with closing(get_connection(database_file)) as connection:
        return [
            connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("quizzes", "questions", "options")
        ]


def test_quiz_import_form_lists_draft_and_published_courses(
    admin_client, draft_course_id, database_file
):
    with closing(get_connection(database_file)) as connection:
        with connection:
            published_id = connection.execute(
                load_query("courses/insert_course"),
                {
                    "title": "Cours publié",
                    "description": None,
                    "category": None,
                },
            ).lastrowid
            connection.execute(
                load_query("courses/update_course_publication"),
                {"id": published_id, "is_published": 1},
            )

    response = admin_client.get(QUIZ_IMPORT_URL)

    page = response.get_data(as_text=True)
    assert response.status_code == HTTPStatus.OK
    assert "Cours QCM (brouillon)" in page
    assert f'value="{published_id}"' in page
    assert "Cours publié (publié)" in page
    with admin_client.session_transaction() as session:
        assert (
            f'name="csrf_token" value="{session[SESSION_CSRF_TOKEN_KEY]}"'
            in page
        )
    assert 'enctype="multipart/form-data"' in page


def test_learning_content_page_links_to_the_quiz_import(admin_client):
    page = admin_client.get("/admin/lecons-qcm").get_data(as_text=True)
    assert QUIZ_IMPORT_URL in page


def test_valid_quiz_import_shows_the_report_and_the_preview_link(
    admin_client, draft_course_id, database_file
):
    response = post_quiz(
        admin_client,
        draft_course_id,
        quiz_json(after_lesson="L1"),
        quiz_csrf_token(admin_client),
    )

    page = response.get_data(as_text=True)
    assert response.status_code == HTTPStatus.CREATED
    assert "/admin/qcm/1/apercu" in page
    assert "bloc n° 2" in page and "QCM intermédiaire" in page
    assert quiz_rows(database_file) == [1, 1, 2]
    # le bilan ne révèle jamais les bonnes réponses
    assert "Bonne &lt;i&gt;réponse&lt;/i&gt;" not in page


def test_refused_quiz_import_locates_each_issue(
    admin_client, draft_course_id, database_file
):
    content = json.dumps(
        {
            "title": "QCM",
            "questions": [
                {"question": "Q ?", "answers": ["a", "b"], "correct": ["c"]}
            ],
        }
    ).encode()

    response = post_quiz(
        admin_client, draft_course_id, content, quiz_csrf_token(admin_client)
    )

    page = response.get_data(as_text=True)
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert "Question 1" in page and "<code>correct</code>" in page
    assert "élément 1" in page
    assert (
        str(
            escape(
                messages.QUIZ_IMPORT_UNKNOWN_CORRECT_ISSUE.format(answer="c")
            )
        )
        in page
    )
    assert quiz_rows(database_file) == [0, 0, 0]


@pytest.mark.parametrize(
    ("content", "file_name", "expected_status", "expected_message"),
    [
        (
            b"{",
            "qcm.json",
            HTTPStatus.BAD_REQUEST,
            messages.QUIZ_IMPORT_INVALID_JSON_ERROR.format(line=1, column=2),
        ),
        (
            b"",
            "qcm.json",
            HTTPStatus.BAD_REQUEST,
            messages.QUIZ_IMPORT_EMPTY_FILE_ERROR,
        ),
        (
            b"{}",
            "qcm.csv",
            HTTPStatus.BAD_REQUEST,
            messages.QUIZ_IMPORT_NOT_JSON_ERROR,
        ),
        (
            b"{" + b" " * (256 * 1024) + b"}",
            "qcm.json",
            HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
            messages.QUIZ_IMPORT_TOO_LARGE_ERROR.format(max_kilobytes=256),
        ),
    ],
)
def test_unreadable_quiz_file_is_refused_without_server_error(
    admin_client,
    draft_course_id,
    database_file,
    content,
    file_name,
    expected_status,
    expected_message,
):
    response = post_quiz(
        admin_client,
        draft_course_id,
        content,
        quiz_csrf_token(admin_client),
        file_name,
    )

    assert response.status_code == expected_status
    assert str(escape(expected_message)) in response.get_data(as_text=True)
    assert quiz_rows(database_file) == [0, 0, 0]


def test_quiz_request_too_large_is_refused_before_reading(
    admin_client, draft_course_id, monkeypatch, database_file
):
    token = quiz_csrf_token(admin_client)
    monkeypatch.setattr(
        "backend.routes.admin.QUIZ_IMPORT_MAX_REQUEST_BYTES", 100
    )

    response = post_quiz(admin_client, draft_course_id, quiz_json(), token)

    assert response.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE
    assert quiz_rows(database_file) == [0, 0, 0]


@pytest.mark.parametrize("token", [None, "", "jeton-forge"])
def test_quiz_import_without_a_valid_csrf_token_writes_nothing(
    admin_client, draft_course_id, database_file, token
):
    quiz_csrf_token(admin_client)

    response = post_quiz(admin_client, draft_course_id, quiz_json(), token)

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert str(escape(messages.QUIZ_IMPORT_CSRF_ERROR)) in response.get_data(
        as_text=True
    )
    assert quiz_rows(database_file) == [0, 0, 0]


@pytest.mark.parametrize("role", [STUDENT, TEACHER])
def test_other_roles_cannot_import_a_quiz_even_with_a_token(
    client, log_in, draft_course_id, database_file, role
):
    log_in(client, level=role)
    with client.session_transaction() as session:
        session[SESSION_CSRF_TOKEN_KEY] = "jeton"

    response = post_quiz(client, draft_course_id, quiz_json(), "jeton")

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert quiz_rows(database_file) == [0, 0, 0]


def test_anonymous_quiz_import_is_sent_to_the_login(
    client, draft_course_id, database_file
):
    response = post_quiz(client, draft_course_id, quiz_json(), "x")
    assert response.headers["Location"] == LOGIN_URL
    assert quiz_rows(database_file) == [0, 0, 0]


def test_quiz_storage_failure_is_reported_without_details(
    admin_client, draft_course_id, monkeypatch, database_file
):
    token = quiz_csrf_token(admin_client)
    real_load_query = load_query

    def broken_query(name):
        if name == "qcm/insert_option":
            return "INSERT INTO missing_table VALUES (1)"
        return real_load_query(name)

    monkeypatch.setattr(
        "backend.services.quiz_import.load_query", broken_query
    )

    response = post_quiz(admin_client, draft_course_id, quiz_json(), token)

    page = response.get_data(as_text=True)
    assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
    assert str(escape(messages.QUIZ_IMPORT_STORAGE_ERROR)) in page
    assert "missing_table" not in page
    assert quiz_rows(database_file) == [0, 0, 0]


def test_quiz_preview_shows_escaped_questions_and_correct_answers(
    admin_client, draft_course_id
):
    post_quiz(
        admin_client,
        draft_course_id,
        quiz_json(),
        quiz_csrf_token(admin_client),
    )

    response = admin_client.get("/admin/qcm/1/apercu")

    page = response.get_data(as_text=True)
    assert response.status_code == HTTPStatus.OK
    assert "Que vaut &lt;script&gt;alert(1)&lt;/script&gt; ?" in page
    assert "<script>alert(1)" not in page
    assert "Bonne &lt;i&gt;réponse&lt;/i&gt;" in page
    assert page.count("</svg> Bonne réponse</span>") == 1
    assert response.headers["Cache-Control"] == "no-store"
    # page harmonisée avec base.html : le mode sombre y fonctionne
    assert 'getElementById("theme-toggle")' in page


def test_quiz_preview_csp_allows_only_the_layout_script(
    admin_client, draft_course_id
):
    post_quiz(
        admin_client,
        draft_course_id,
        quiz_json(),
        quiz_csrf_token(admin_client),
    )

    response = admin_client.get("/admin/qcm/1/apercu")

    policy = response.headers["Content-Security-Policy"]
    inline_scripts = re.findall(
        r"<script>(.*?)</script>", response.get_data(as_text=True), re.DOTALL
    )
    script_hashes = [
        "'sha256-"
        + base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        + "'"
        for script in inline_scripts
    ]
    [script_directive] = [
        directive.split()
        for directive in policy.split("; ")
        if directive.startswith("script-src ")
    ]
    # les deux scripts du mode sombre de base.html (thème appliqué tôt, bouton), et eux seuls, sont autorisés
    assert len(inline_scripts) == 2
    assert any("theme-toggle" in script for script in inline_scripts)
    assert any("prefers-color-scheme" in script and "theme-toggle" not in script for script in inline_scripts)
    assert script_directive == ["script-src", "'self'", *script_hashes]
    assert "unsafe" not in policy
    assert "object-src 'none'" in policy
    assert "base-uri 'none'" in policy
    assert response.headers["X-Content-Type-Options"] == "nosniff"


@pytest.mark.parametrize(
    "url", [QUIZ_IMPORT_URL, "/admin/qcm/1/apercu"]
)
def test_quiz_pages_use_the_shared_admin_layout(
    admin_client, draft_course_id, url
):
    post_quiz(
        admin_client,
        draft_course_id,
        quiz_json(),
        quiz_csrf_token(admin_client),
    )

    page = admin_client.get(url).get_data(as_text=True)

    assert 'id="theme-toggle"' in page
    assert 'getElementById("theme-toggle")' in page


def test_unknown_quiz_preview_is_not_found(admin_client):
    assert admin_client.get("/admin/qcm/999/apercu").status_code == 404


def test_course_preview_links_to_its_quizzes(admin_client, draft_course_id):
    post_quiz(
        admin_client,
        draft_course_id,
        quiz_json(),
        quiz_csrf_token(admin_client),
    )

    page = admin_client.get(
        f"/admin/cours/{draft_course_id}/apercu"
    ).get_data(as_text=True)

    assert "/admin/qcm/1/apercu" in page
    assert "QCM &lt;b&gt;gras&lt;/b&gt;" in page


@pytest.mark.parametrize("role", [STUDENT, TEACHER])
def test_correct_answers_never_reach_another_role(
    app, client, log_in, draft_course_id, database_file, role
):
    # le QCM est publié et ouvert à l'élève : l'aperçu reste refusé, et
    # aucune page de l'élève ne contient les bonnes réponses
    admin = app.test_client()
    log_in(admin, level=ADMIN)
    post_quiz(admin, draft_course_id, quiz_json(), quiz_csrf_token(admin))
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                load_query("courses/update_course_publication"),
                {"id": draft_course_id, "is_published": 1},
            )
    log_in(client, level=role)

    response = client.get("/admin/qcm/1/apercu")

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert "Bonne" not in response.get_data(as_text=True)


def test_lone_surrogate_in_a_quiz_file_is_a_clean_400(
    admin_client, draft_course_id, database_file
):
    response = post_quiz(
        admin_client,
        draft_course_id,
        b'{"\\ud800": 1, "title": "T\\ud800", "questions": []}',
        quiz_csrf_token(admin_client),
    )

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert str(escape(messages.QUIZ_IMPORT_LONE_SURROGATE_ERROR)) in (
        response.get_data(as_text=True)
    )
    assert quiz_rows(database_file) == [0, 0, 0]


def test_imported_quiz_counts_in_the_student_courses_page(
    app, client, log_in, draft_course_id, database_file, rendered_pages
):
    # page « Mes cours » de l'espace élève : le bloc du QCM importé compte
    # dans le parcours, à côté des deux leçons du cours
    admin = app.test_client()
    log_in(admin, level=ADMIN)
    post_quiz(admin, draft_course_id, quiz_json(), quiz_csrf_token(admin))
    student_id = log_in(client, level=STUDENT)
    with closing(get_connection(database_file)) as connection:
        with connection:
            group_id = connection.execute(
                load_query("groups/insert_group"), {"name": "Groupe QCM"}
            ).lastrowid
            connection.execute(
                load_query("users/update_user_group"),
                {"id": student_id, "group_id": group_id},
            )
            connection.execute(
                load_query("courses/insert_group_course"),
                {
                    "group_id": group_id,
                    "course_id": draft_course_id,
                    "available_at": None,
                },
            )
            connection.execute(
                load_query("courses/update_course_publication"),
                {"id": draft_course_id, "is_published": 1},
            )
            first_lesson_id = connection.execute(
                "SELECT lesson_id FROM course_steps"
                " WHERE course_id = ? AND position = 1",
                (draft_course_id,),
            ).fetchone()[0]
            connection.execute(
                load_query("lessons/insert_lesson_completion"),
                {"user_id": student_id, "lesson_id": first_lesson_id},
            )

    response = client.get("/mes-cours")

    assert response.status_code == HTTPStatus.OK
    [(template_name, context)] = [
        page for page in rendered_pages if page[0] == "mes_cours.html"
    ]
    [course] = context["cours"]
    assert (
        course["total_lecons"],
        course["total_etapes"],
        course["etapes_terminees"],
        course["progression"],
    ) == (2, 3, 1, 33)


# Permissions de l'administrateur (SCRUM-36)
@pytest.mark.parametrize("csrf_token", [None, "jeton-faux"])
@pytest.mark.parametrize("action_name", ACTION_NAMES)
def test_admin_actions_without_a_valid_csrf_token_write_nothing(
    app, log_in, seeded_ids, database_content, action_name, csrf_token
):
    # un administrateur connecté, piégé par un formulaire d'un autre site
    url, form = admin_actions(seeded_ids)[action_name]
    test_client = client_as(app, log_in, ADMIN)
    with_csrf(test_client)
    if csrf_token is not None:
        form = {**form, "csrf_token": csrf_token}
    content_before = database_content()

    response = test_client.post(url, data=form)

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert str(escape(messages.CSRF_FORM_ERROR)) in response.get_data(
        as_text=True
    )
    assert database_content() == content_before


@pytest.mark.parametrize("csrf_token", [None, "jeton-faux"])
def test_user_import_without_a_valid_csrf_token_creates_no_account(
    app, log_in, database_content, fast_import_hash, csrf_token
):
    test_client = client_as(app, log_in, ADMIN)
    test_client.get(IMPORT_URL)
    form = {"csv_file": (io.BytesIO(IMPORT_CSV), "comptes.csv")}
    if csrf_token is not None:
        form["csrf_token"] = csrf_token
    content_before = database_content()

    response = test_client.post(
        IMPORT_URL, data=form, content_type="multipart/form-data"
    )

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert response.headers["Cache-Control"] == "no-store"
    assert str(escape(messages.CSRF_FORM_ERROR)) in response.get_data(
        as_text=True
    )
    assert database_content() == content_before


@pytest.mark.parametrize(
    "page",
    ["/admin/cours-groupes", "/admin/tickets/{ticket}", IMPORT_URL],
)
def test_admin_forms_carry_the_csrf_token_of_the_session(
    app, log_in, seeded_ids, page
):
    test_client = client_as(app, log_in, ADMIN)

    html = test_client.get(page.format(ticket=seeded_ids["ticket"])).get_data(
        as_text=True
    )

    with test_client.session_transaction() as session:
        token = session[SESSION_CSRF_TOKEN_KEY]
    forms = re.findall(r"<form\b.*?</form>", html, re.DOTALL)
    post_forms = [form for form in forms if 'method="POST"' in form]
    assert post_forms
    for form in post_forms:
        assert f'name="csrf_token" value="{token}"' in form


def test_admin_assigns_then_removes_a_group_of_a_teacher(
    app, log_in, seeded_ids, database_file
):
    test_client = client_as(app, log_in, ADMIN)
    url, form = admin_actions(seeded_ids)["assign_teacher"]
    teacher_groups = "SELECT user_id, group_id FROM teacher_groups"

    response = test_client.post(url, data=with_csrf(test_client, form))

    assert response.status_code == HTTPStatus.FOUND
    assert read_rows(database_file, teacher_groups) == [
        (seeded_ids["teacher"], seeded_ids["group"])
    ]
    page = test_client.get("/admin/cours-groupes").get_data(as_text=True)
    assert str(escape(messages.ADMIN_TEACHER_ASSIGNED_MESSAGE)) in page
    # le professeur est désigné par son identifiant public, jamais son id
    assert f'value="{seeded_ids["teacher_public_id"]}"' in page

    url, form = admin_actions(seeded_ids)["remove_teacher"]
    test_client.post(url, data=with_csrf(test_client, form))

    assert read_rows(database_file, teacher_groups) == []


@pytest.mark.parametrize(
    "teacher_key", ["student_public_id", "unknown", "internal_id", "malformed"]
)
def test_only_a_teacher_account_can_receive_a_group(
    app, log_in, seeded_ids, database_file, teacher_key
):
    test_client = client_as(app, log_in, ADMIN)
    student_public_id = read_rows(
        database_file,
        f"SELECT public_id FROM users WHERE id = {seeded_ids['student']}",
    )[0][0]
    teacher_value = {
        "student_public_id": student_public_id,
        "unknown": "0" * 32,
        "internal_id": str(seeded_ids["teacher"]),
        "malformed": "' OR 1=1 --",
    }[teacher_key]

    response = test_client.post(
        "/admin/groupes/attribuer-professeur",
        data=with_csrf(
            test_client,
            {
                "teacher_public_id": teacher_value,
                "group_id": seeded_ids["group"],
            },
        ),
    )

    assert response.status_code == HTTPStatus.FOUND
    assert read_rows(database_file, "SELECT * FROM teacher_groups") == []


@pytest.mark.parametrize(
    ("method", "url"),
    [
        ("GET", "/admin/tickets/{big}"),
        ("POST", "/admin/tickets/{big}/repondre"),
        ("POST", "/admin/tickets/{big}/resoudre"),
        ("POST", "/admin/cours/{big}/modifier"),
        ("POST", "/admin/cours/{big}/statut"),
        ("POST", "/admin/groupes/{big}/supprimer"),
        ("GET", "/admin/cours/{big}/apercu"),
        ("GET", "/admin/qcm/{big}/apercu"),
    ],
)
@pytest.mark.parametrize("big", ["9" * 19, "9" * 25, "9" * 5000])
def test_oversized_identifiers_in_admin_urls_are_not_found(
    app, log_in, seeded_ids, database_content, method, url, big
):
    test_client = client_as(app, log_in, ADMIN)
    form = with_csrf(test_client, {"title": "T", "message": "M"})
    content_before = database_content()

    response = test_client.open(url.format(big=big), method=method, data=form)

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert database_content() == content_before


@pytest.mark.parametrize(
    ("group_id", "course_id"),
    [
        ("9" * 25, "1"),
        ("-1", "1"),
        ("1.0", "1"),
        ("١", "1"),
        ("", ""),
        (" 1", "1"),
        ("999", "1"),
    ],
)
def test_malformed_or_unknown_assignment_writes_nothing(
    app, log_in, seeded_ids, database_content, group_id, course_id
):
    test_client = client_as(app, log_in, ADMIN)
    content_before = database_content()

    response = test_client.post(
        "/admin/groupes/associer-cours",
        data=with_csrf(
            test_client, {"group_id": group_id, "course_id": course_id}
        ),
    )

    assert response.status_code == HTTPStatus.FOUND
    assert database_content() == content_before


@pytest.mark.parametrize(
    ("action_name", "form", "message"),
    [
        ("create_group", {"name": "x" * 101}, None),
        ("create_group", {"name": "   "}, None),
        ("update_course", {"title": " "}, messages.ADMIN_COURSE_TITLE_ERROR),
        (
            "update_course",
            {"title": "T", "category": "x" * 101},
            messages.ADMIN_COURSE_TITLE_ERROR,
        ),
        ("reply_ticket", {"message": "x" * 5001}, None),
        ("reply_ticket", {"message": "  "}, None),
    ],
)
def test_invalid_admin_forms_are_refused_with_a_message(
    app, log_in, seeded_ids, database_content, action_name, form, message
):
    test_client = client_as(app, log_in, ADMIN)
    url, _ = admin_actions(seeded_ids)[action_name]
    content_before = database_content()

    response = test_client.post(url, data=with_csrf(test_client, form))

    assert response.status_code == HTTPStatus.FOUND
    assert database_content() == content_before
    page = test_client.get(response.headers["Location"]).get_data(as_text=True)
    # l'erreur s'affiche dans une alerte « destructive » (composant Basecoat, role="alert")
    assert 'class="alert" data-variant="destructive" role="alert"' in page
    if message is not None:
        assert str(escape(message)) in page


def test_messages_in_the_address_are_no_longer_displayed(app, log_in):
    # un lien piégé ne fait plus afficher de faux message à l'administrateur
    test_client = client_as(app, log_in, ADMIN)
    fake = "Session expirée : renvoyez votre mot de passe à pirate.example"

    for page in (
        "/admin/cours-groupes",
        "/admin/tickets",
        "/admin/lecons-qcm",
    ):
        html = test_client.get(
            page, query_string={"error": fake, "success": fake}
        ).get_data(as_text=True)
        assert "pirate.example" not in html


def test_resolving_a_ticket_twice_keeps_its_first_date(
    app, log_in, seeded_ids, database_file
):
    test_client = client_as(app, log_in, ADMIN)
    url, _ = admin_actions(seeded_ids)["resolve_ticket"]
    test_client.post(url, data=with_csrf(test_client))
    first = read_rows(database_file, "SELECT resolved_at FROM tickets")

    response = test_client.post(url, data=with_csrf(test_client))

    assert read_rows(database_file, "SELECT resolved_at FROM tickets") == first
    page = test_client.get(response.headers["Location"]).get_data(as_text=True)
    assert str(escape(messages.ADMIN_TICKET_RESOLVED_ERROR)) in page


def test_admin_archives_only_resolved_tickets_and_preserves_history(
    app, log_in, seeded_ids, database_file
):
    test_client = client_as(app, log_in, ADMIN)
    ticket_id = seeded_ids["ticket"]
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                load_query("tickets/insert_ticket_message"),
                {
                    "ticket_id": ticket_id,
                    "author_id": seeded_ids["student"],
                    "message": "Description conservée",
                },
            )
    actions = admin_actions(seeded_ids)

    active_response = test_client.post(
        actions["archive_ticket"][0], data=with_csrf(test_client)
    )
    assert str(escape(messages.ADMIN_TICKET_ARCHIVE_NOT_RESOLVED_ERROR)) in (
        test_client.get(active_response.headers["Location"]).get_data(
            as_text=True
        )
    )

    test_client.post(
        actions["resolve_ticket"][0], data=with_csrf(test_client)
    )
    archive_response = test_client.post(
        actions["archive_ticket"][0], data=with_csrf(test_client)
    )

    assert archive_response.status_code == HTTPStatus.FOUND
    assert read_rows(
        database_file,
        "SELECT status, archived_at IS NOT NULL FROM tickets",
    ) == [("resolved", 1)]
    assert read_rows(
        database_file, "SELECT message FROM ticket_messages"
    ) == [("Description conservée",)]

    archived_detail = test_client.get(
        archive_response.headers["Location"]
    ).get_data(as_text=True)
    archived_page = test_client.get(
        "/admin/tickets", query_string={"status": "archived"}
    ).get_data(as_text=True)
    resolved_page = test_client.get(
        "/admin/tickets", query_string={"status": "resolved"}
    ).get_data(as_text=True)
    assert "Description conservée" in archived_detail
    assert "Son historique est conservé." in archived_detail
    # un ticket archivé ne propose plus que sa restauration (US27)
    assert re.findall(r'action="/admin/tickets/[^"]*"', archived_detail) == [
        f'action="/admin/tickets/{ticket_id}/restaurer"'
    ]
    assert "Leçon introuvable" in archived_page
    assert "Leçon introuvable" not in resolved_page


def test_admin_cannot_archive_a_ticket_twice(
    app, log_in, seeded_ids, database_file
):
    test_client = client_as(app, log_in, ADMIN)
    actions = admin_actions(seeded_ids)
    test_client.post(actions["resolve_ticket"][0], data=with_csrf(test_client))
    archive_url = actions["archive_ticket"][0]
    test_client.post(archive_url, data=with_csrf(test_client))

    response = test_client.post(archive_url, data=with_csrf(test_client))

    assert response.status_code == HTTPStatus.FOUND
    page = test_client.get(response.headers["Location"]).get_data(as_text=True)
    assert str(escape(messages.ADMIN_TICKET_ALREADY_ARCHIVED_ERROR)) in page
    assert read_rows(
        database_file,
        "SELECT COUNT(*) FROM tickets WHERE archived_at IS NOT NULL",
    ) == [(1,)]


def archived_ticket(test_client, seeded_ids, database_file):
    # ticket de l'élève, avec un message, résolu puis archivé
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                load_query("tickets/insert_ticket_message"),
                {
                    "ticket_id": seeded_ids["ticket"],
                    "author_id": seeded_ids["student"],
                    "message": "Description conservée",
                },
            )
    actions = admin_actions(seeded_ids)
    for name in ("resolve_ticket", "archive_ticket"):
        test_client.post(actions[name][0], data=with_csrf(test_client))
    return read_rows(
        database_file,
        "SELECT id, user_id, subject, category, status, created_at,"
        " resolved_at FROM tickets",
    )


def test_admin_restores_an_archived_ticket_as_resolved_with_its_history(
    app, log_in, seeded_ids, database_file
):
    test_client = client_as(app, log_in, ADMIN)
    ticket_before = archived_ticket(test_client, seeded_ids, database_file)
    detail_url = f"/admin/tickets/{seeded_ids['ticket']}"
    assert "Restaurer le ticket" in test_client.get(detail_url).get_data(
        as_text=True
    )

    response = test_client.post(
        admin_actions(seeded_ids)["restore_ticket"][0],
        data=with_csrf(test_client),
    )

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == detail_url
    detail = test_client.get(detail_url).get_data(as_text=True)
    assert str(escape(messages.ADMIN_TICKET_RESTORED_MESSAGE)) in detail
    assert "Description conservée" in detail
    # statut, dates, auteur et sujet intacts ; seul l'archivage est défait
    assert read_rows(
        database_file,
        "SELECT id, user_id, subject, category, status, created_at,"
        " resolved_at FROM tickets",
    ) == ticket_before
    assert read_rows(
        database_file, "SELECT archived_at FROM tickets"
    ) == [(None,)]
    assert read_rows(
        database_file, "SELECT message FROM ticket_messages"
    ) == [("Description conservée",)]
    # il revient dans les tickets résolus, et peut être archivé de nouveau
    resolved_page = test_client.get(
        "/admin/tickets", query_string={"status": "resolved"}
    ).get_data(as_text=True)
    archived_page = test_client.get(
        "/admin/tickets", query_string={"status": "archived"}
    ).get_data(as_text=True)
    assert "Leçon introuvable" in resolved_page
    assert "Leçon introuvable" not in archived_page
    assert "Archiver le ticket" in detail


@pytest.mark.parametrize("state", ["active", "resolved", "unknown"])
def test_only_an_archived_ticket_can_be_restored(
    app, log_in, seeded_ids, database_file, database_content, state
):
    test_client = client_as(app, log_in, ADMIN)
    actions = admin_actions(seeded_ids)
    if state == "resolved":
        test_client.post(
            actions["resolve_ticket"][0], data=with_csrf(test_client)
        )
    url = (
        "/admin/tickets/999/restaurer"
        if state == "unknown"
        else actions["restore_ticket"][0]
    )
    content_before = database_content()

    response = test_client.post(url, data=with_csrf(test_client))

    assert response.status_code == HTTPStatus.FOUND
    assert database_content() == content_before
    page = test_client.get(response.headers["Location"]).get_data(as_text=True)
    expected = (
        messages.ADMIN_TICKET_NOT_FOUND_ERROR
        if state == "unknown"
        else messages.ADMIN_TICKET_NOT_ARCHIVED_ERROR
    )
    assert str(escape(expected)) in page


def test_restore_requires_the_csrf_token_and_a_post(
    app, log_in, seeded_ids, database_file
):
    test_client = client_as(app, log_in, ADMIN)
    archived_ticket(test_client, seeded_ids, database_file)
    url = admin_actions(seeded_ids)["restore_ticket"][0]

    missing = test_client.post(url)
    wrong = test_client.post(url, data={"csrf_token": "faux"})
    get = test_client.get(url)

    assert (missing.status_code, wrong.status_code) == (
        HTTPStatus.BAD_REQUEST, HTTPStatus.BAD_REQUEST
    )
    assert get.status_code == HTTPStatus.METHOD_NOT_ALLOWED
    assert read_rows(
        database_file, "SELECT archived_at IS NOT NULL FROM tickets"
    ) == [(1,)]


def test_student_keeps_seeing_a_restored_ticket_as_resolved(
    app, log_in, seeded_ids, database_file
):
    # la vue de l'auteur ne change pas : son ticket reste « Résolu »
    admin = client_as(app, log_in, ADMIN)
    archived_ticket(admin, seeded_ids, database_file)
    admin.post(
        admin_actions(seeded_ids)["restore_ticket"][0], data=with_csrf(admin)
    )
    owner = app.test_client()
    owner.post(
        LOGIN_URL,
        data=login_form_with_token(owner, "eleve.ticket@epitech.eu", "Mot-de-passe-test-1"),
    )

    page = owner.get("/assistance").get_data(as_text=True)

    assert "Leçon introuvable" in page


def test_reply_to_a_resolved_ticket_writes_nothing(
    app, log_in, seeded_ids, database_content
):
    test_client = client_as(app, log_in, ADMIN)
    actions = admin_actions(seeded_ids)
    test_client.post(actions["resolve_ticket"][0], data=with_csrf(test_client))
    content_before = database_content()

    test_client.post(
        actions["reply_ticket"][0],
        data=with_csrf(test_client, {"message": "Trop tard"}),
    )

    assert database_content() == content_before


def test_deleting_an_empty_group_detaches_its_teachers_and_courses(
    app, log_in, seeded_ids, database_file
):
    test_client = client_as(app, log_in, ADMIN)
    actions = admin_actions(seeded_ids)
    for name in ("assign_teacher", "assign_course"):
        url, form = actions[name]
        test_client.post(url, data=with_csrf(test_client, form))

    test_client.post(actions["delete_group"][0], data=with_csrf(test_client))

    assert read_rows(
        database_file,
        "SELECT (SELECT COUNT(*) FROM user_groups),"
        " (SELECT COUNT(*) FROM teacher_groups),"
        " (SELECT COUNT(*) FROM group_courses),"
        " (SELECT COUNT(*) FROM users)",
    ) == [(0, 0, 0, 3)]


def test_deleting_a_group_with_a_student_is_refused_and_changes_nothing(
    app, log_in, seeded_ids, database_file, database_content
):
    test_client = client_as(app, log_in, ADMIN)
    actions = admin_actions(seeded_ids)
    for name in ("assign_teacher", "assign_course"):
        url, form = actions[name]
        test_client.post(url, data=with_csrf(test_client, form))
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                load_query("users/update_user_group"),
                {"id": seeded_ids["student"], "group_id": seeded_ids["group"]},
            )
    before = database_content()

    response = test_client.post(
        actions["delete_group"][0], data=with_csrf(test_client)
    )

    assert response.status_code == HTTPStatus.FOUND
    page = test_client.get(response.headers["Location"]).get_data(as_text=True)
    assert str(escape(messages.ADMIN_GROUP_NOT_EMPTY_ERROR.format(count=1))) in page
    assert database_content() == before


def test_storage_failure_rolls_back_and_shows_a_message(
    app, log_in, seeded_ids, database_content, monkeypatch
):
    from backend.services import administration

    def failing_load_query(name):
        if name == "groups/delete_group":
            return "DELETE FROM missing_table"
        else:
            return load_query(name)

    test_client = client_as(app, log_in, ADMIN)
    url, form = admin_actions(seeded_ids)["delete_group"]
    form = with_csrf(test_client, form)
    content_before = database_content()
    monkeypatch.setattr(administration, "load_query", failing_load_query)

    response = test_client.post(url, data=form)

    assert response.status_code == HTTPStatus.FOUND
    assert database_content() == content_before
    page = test_client.get(response.headers["Location"]).get_data(as_text=True)
    assert str(escape(messages.ADMIN_STORAGE_ERROR)) in page


def test_admin_pages_read_the_configured_database(app, log_in, seeded_ids):
    # plus aucun remplacement de get_connection dans les tests : les vues
    # lisent la base de app.config["DATABASE"], pas epidev.db
    test_client = client_as(app, log_in, ADMIN)

    pages = [
        test_client.get(url).get_data(as_text=True)
        for url in ("/admin/cours-groupes", "/admin/tickets")
    ]

    assert "Groupe cible" in pages[0] and "Cours cible" in pages[0]
    assert TICKET_SUBJECT in pages[1]


def test_very_long_user_search_is_truncated_instead_of_failing(app, log_in):
    test_client = client_as(app, log_in, ADMIN)

    response = test_client.get(
        "/admin/utilisateurs", query_string={"q": "a" * 50010}
    )

    assert response.status_code == HTTPStatus.OK


def test_admin_dashboard_has_no_stray_text_before_the_page(app, log_in):
    # audit E2E (B-17) : « html » s'affichait avant la mise en page
    test_client = app.test_client()
    log_in(test_client, level=UserLevel.ADMIN)

    page = test_client.get("/admin/tableau-de-bord").get_data(as_text=True)

    assert page.lstrip().startswith("<!DOCTYPE html>")


def test_admin_dashboard_shows_whole_percentages(app, log_in, teaching_data):
    # audit E2E (B-14) : « 50.0 % » au lieu de « 50 % » comme ailleurs
    test_client = app.test_client()
    log_in(test_client, level=UserLevel.ADMIN)

    page = test_client.get("/admin/tableau-de-bord").get_data(as_text=True)

    assert re.search(r":\s*80 %", page) and re.search(r":\s*40 %", page)
    assert "80.0" not in page and "40.0" not in page


def test_admin_dashboard_reads_the_current_profile_and_database_data(
    app, log_in, teaching_data, database_file
):
    test_client = app.test_client()
    admin_id = log_in(test_client, level=UserLevel.ADMIN)
    with closing(get_connection(database_file)) as connection, connection:
        connection.execute(
            "UPDATE users SET first_name = ? WHERE id = ?",
            ("Administratrice actuelle", admin_id),
        )
        connection.execute(
            load_query("tickets/insert_ticket"),
            {
                "user_id": teaching_data["alice"],
                "subject": "Ticket depuis la base",
                "category": "cours",
            },
        )

    page = test_client.get("/admin/tableau-de-bord").get_data(as_text=True)

    assert "Bienvenue Administratrice actuelle" in page
    assert "Alice" in page and "Bob" in page
    assert "QCM final" in page
    assert "Ticket depuis la base" in page


def test_admin_dashboard_shows_lesson_progress_by_group_without_counting_quizzes(
    app, log_in, teaching_data
):
    test_client = app.test_client()
    log_in(test_client, level=UserLevel.ADMIN)

    page = test_client.get("/admin/tableau-de-bord").get_data(as_text=True)

    assert "Progression des leçons par groupe et par cours" in page
    assert "Web A" in page and "Python" in page
    assert re.search(r">\s*100 %\s*<", page)
    assert re.search(r">\s*0 %\s*<", page)
    assert "les QCM ne sont pas comptés" in page


def test_admin_dashboard_shows_role_course_and_qcm_chart_statistics(
    app, log_in, teaching_data
):
    test_client = app.test_client()
    log_in(test_client, level=UserLevel.ADMIN)

    page = test_client.get("/admin/tableau-de-bord").get_data(as_text=True)

    assert "Professeurs" in page
    assert "Administrateurs" in page
    assert "Utilisateurs au total" in page
    assert "Cours publiés" in page
    assert "Cours en brouillon" in page
    assert "Groupes" in page
    assert "Graphiques des résultats QCM" in page
    assert "Résultats des QCM" in page
    assert "Répartition des notes" in page
    assert re.search(r"Réussis\s*:\s*1\s*\(\s*50\s*%\s*\)", page)
    assert re.search(r"Échoués\s*:\s*1\s*\(\s*50\s*%\s*\)", page)
    assert "40–59 %" in page and "80–89 %" in page


def test_admin_can_duplicate_a_course_as_an_unassigned_draft(
    admin_client, draft_course_id, database_file
):
    response = admin_client.post(
        f"/admin/cours/{draft_course_id}/dupliquer",
        data=with_csrf(admin_client),
    )

    assert response.status_code == HTTPStatus.SEE_OTHER
    copied_course_id = int(response.headers["Location"].rsplit("/", 2)[1])
    assert read_rows(
        database_file,
        "SELECT title, is_published FROM courses "
        f"WHERE id = {copied_course_id}",
    ) == [("Cours QCM (copie)", 0)]
    assert read_rows(
        database_file,
        "SELECT COUNT(*) FROM lessons "
        f"WHERE course_id = {copied_course_id}",
    ) == [(2,)]
    assert read_rows(
        database_file,
        "SELECT COUNT(*) FROM group_courses "
        f"WHERE course_id = {copied_course_id}",
    ) == [(0,)]


def test_admin_can_preview_and_duplicate_a_lesson(
    admin_client, draft_course_id, database_file
):
    lesson_id = read_rows(
        database_file,
        "SELECT id FROM lessons "
        f"WHERE course_id = {draft_course_id} ORDER BY id LIMIT 1",
    )[0][0]
    preview = admin_client.get(f"/admin/lecons/{lesson_id}/apercu")

    assert preview.status_code == HTTPStatus.OK
    assert "L1" in preview.get_data(as_text=True)

    response = admin_client.post(
        f"/admin/lecons/{lesson_id}/dupliquer",
        data=with_csrf(admin_client),
    )

    assert response.status_code == HTTPStatus.SEE_OTHER
    assert read_rows(
        database_file,
        "SELECT title FROM lessons "
        f"WHERE course_id = {draft_course_id} ORDER BY id",
    ) == [("L1",), ("L2",), ("L1 (copie)",)]
    assert read_rows(
        database_file,
        "SELECT cs.position, COALESCE(l.title, q.title) "
        "FROM course_steps cs "
        "LEFT JOIN lessons l ON l.id = cs.lesson_id "
        "LEFT JOIN quizzes q ON q.id = cs.quiz_id "
        f"WHERE cs.course_id = {draft_course_id} "
        "ORDER BY cs.position",
    ) == [(1, "L1"), (2, "L1 (copie)"), (3, "L2")]


@pytest.fixture
def followed_course(database_file, create_group):
    # cours publié d'un groupe : L1, L2 puis un QCM d'une question
    group_id = create_group("Groupe suivi")
    with closing(get_connection(database_file)) as connection:
        with connection:

            def run(name, values):
                return connection.execute(load_query(name), values).lastrowid

            course_id = run(
                "courses/insert_course",
                {"title": "Cours suivi", "description": None, "category": None},
            )
            run(
                "courses/insert_group_course",
                {"group_id": group_id, "course_id": course_id, "available_at": None},
            )
            lesson_ids = [
                run(
                    "lessons/insert_lesson",
                    {
                        "course_id": course_id,
                        "title": title,
                        "html_content": "<p>x</p>",
                        "kind": "normal",
                        "unlock_threshold": None,
                    },
                )
                for title in ("L1", "L2")
            ]
            quiz_id = run(
                "qcm/insert_quiz",
                {
                    "course_id": course_id,
                    "title": "QCM final",
                    "pass_threshold": 70,
                    "is_retakable": 1,
                },
            )
            question_id = run(
                "qcm/insert_question",
                {
                    "quiz_id": quiz_id,
                    "position": 1,
                    "text": "Bonne réponse ?",
                    "code_snippet": None,
                    "is_multiple": 0,
                    "lesson_id": None,
                },
            )
            good_option_id = run(
                "qcm/insert_option",
                {"question_id": question_id, "position": 1, "text": "Oui", "is_correct": 1},
            )
            run(
                "qcm/insert_option",
                {"question_id": question_id, "position": 2, "text": "Non", "is_correct": 0},
            )
            for position, (lesson_id, step_quiz) in enumerate(
                [(lesson_ids[0], None), (lesson_ids[1], None), (None, quiz_id)],
                start=1,
            ):
                run(
                    "steps/insert_course_step",
                    {
                        "course_id": course_id,
                        "position": position,
                        "lesson_id": lesson_id,
                        "quiz_id": step_quiz,
                    },
                )
            connection.execute(
                load_query("courses/update_course_publication"),
                {"id": course_id, "is_published": 1},
            )
    return {
        "group": group_id,
        "course": course_id,
        "lessons": lesson_ids,
        "quiz": quiz_id,
        "good_option": good_option_id,
    }


def student_of_group(app, log_in, database_file, group_id):
    test_client = app.test_client()
    student_id = log_in(test_client, level=STUDENT)
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                load_query("users/update_user_group"),
                {"id": student_id, "group_id": group_id},
            )
    return test_client, student_id


def finish_followed_course(test_client, database_file, course, student_id):
    # vrai parcours de l'élève : deux leçons terminées puis le QCM réussi
    for lesson_id in course["lessons"]:
        response = test_client.post(
            f"/lecons/{lesson_id}/terminer", data=with_csrf(test_client)
        )
        assert response.status_code == HTTPStatus.SEE_OTHER
    quiz_url = f"/qcm/{course['quiz']}"
    assert test_client.post(quiz_url, data=with_csrf(test_client)).status_code == (
        HTTPStatus.SEE_OTHER
    )
    [(attempt_id,)] = read_rows(
        database_file,
        f"SELECT id FROM attempts WHERE user_id = {student_id}",
    )
    answer = {
        "attempt_id": attempt_id,
        "option_id": course["good_option"],
        "action": "next",
    }
    test_client.post(f"{quiz_url}/questions/1", data=with_csrf(test_client, answer))
    test_client.post(
        f"{quiz_url}/terminer",
        data=with_csrf(test_client, {"attempt_id": attempt_id}),
    )
    return attempt_id


def course_state(database_file, course, student_id):
    return {
        "progress": read_rows(
            database_file,
            "SELECT progress_percent FROM student_course_progress "
            f"WHERE user_id = {student_id} AND course_id = {course['course']}",
        ),
        "steps": read_rows(
            database_file,
            "SELECT position, lesson_id, quiz_id FROM course_steps "
            f"WHERE course_id = {course['course']} ORDER BY position",
        ),
        "lessons": read_rows(
            database_file,
            f"SELECT id, title FROM lessons WHERE course_id = {course['course']}",
        ),
        "attempts": read_rows(
            database_file,
            "SELECT id, score_percent, passed FROM attempts ORDER BY id",
        ),
        "completions": read_rows(
            database_file,
            "SELECT user_id, lesson_id FROM lesson_completions ORDER BY lesson_id",
        ),
    }


def test_audit_a01_lesson_copy_is_refused_and_the_finished_course_stays_at_100(
    app, log_in, database_file, followed_course
):
    student, student_id = student_of_group(
        app, log_in, database_file, followed_course["group"]
    )
    attempt_id = finish_followed_course(
        student, database_file, followed_course, student_id
    )
    before = course_state(database_file, followed_course, student_id)
    assert before["progress"] == [(100,)]
    assert before["attempts"] == [(attempt_id, 100.0, 1)]
    admin = client_as(app, log_in, ADMIN)

    response = admin.post(
        f"/admin/lecons/{followed_course['lessons'][0]}/dupliquer",
        data=with_csrf(admin),
    )

    assert response.status_code == HTTPStatus.SEE_OTHER
    page = admin.get(response.headers["Location"]).get_data(as_text=True)
    assert str(escape(messages.LESSON_DUPLICATION_PUBLISHED_COURSE_ERROR)) in page
    assert course_state(database_file, followed_course, student_id) == before
    assert student.get(f"/qcm/{followed_course['quiz']}").status_code == HTTPStatus.OK
    assert student.get(f"/qcm/tentatives/{attempt_id}").status_code == HTTPStatus.OK
    assert (
        student.get(f"/cours/{followed_course['course']}").status_code
        == HTTPStatus.OK
    )


def test_lesson_copy_is_refused_in_a_published_course_without_any_student(
    admin_client, database_file, followed_course, database_content
):
    before = database_content()

    response = admin_client.post(
        f"/admin/lecons/{followed_course['lessons'][1]}/dupliquer",
        data=with_csrf(admin_client),
    )

    assert response.status_code == HTTPStatus.SEE_OTHER
    assert response.headers["Location"].endswith(
        f"/admin/cours/{followed_course['course']}/apercu"
    )
    assert database_content() == before
    assert read_rows(
        database_file,
        f"SELECT COUNT(*) FROM lessons WHERE course_id = {followed_course['course']}",
    ) == [(2,)]


def test_lesson_copy_is_refused_once_students_started_an_unpublished_course(
    app, log_in, database_file, followed_course
):
    # contournement de l'audit : dépublier, copier, republier
    student, student_id = student_of_group(
        app, log_in, database_file, followed_course["group"]
    )
    student.post(
        f"/lecons/{followed_course['lessons'][0]}/terminer",
        data=with_csrf(student),
    )
    admin = client_as(app, log_in, ADMIN)
    admin.post(
        f"/admin/cours/{followed_course['course']}/statut",
        data=with_csrf(admin, {"is_published": "0"}),
    )
    before = course_state(database_file, followed_course, student_id)

    response = admin.post(
        f"/admin/lecons/{followed_course['lessons'][0]}/dupliquer",
        data=with_csrf(admin),
    )

    assert response.status_code == HTTPStatus.SEE_OTHER
    page = admin.get(response.headers["Location"]).get_data(as_text=True)
    assert str(escape(messages.LESSON_DUPLICATION_STARTED_COURSE_ERROR)) in page
    assert course_state(database_file, followed_course, student_id) == before


def test_lesson_copy_in_a_draft_keeps_the_final_quiz_last_and_says_so(
    admin_client, database_file, followed_course
):
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                load_query("courses/update_course_publication"),
                {"id": followed_course["course"], "is_published": 0},
            )

    response = admin_client.post(
        f"/admin/lecons/{followed_course['lessons'][1]}/dupliquer",
        data=with_csrf(admin_client),
    )

    page = admin_client.get(response.headers["Location"]).get_data(as_text=True)
    assert str(escape(messages.LESSON_DUPLICATED_MESSAGE)) in page
    assert read_rows(
        database_file,
        "SELECT cs.position, COALESCE(l.title, q.title) FROM course_steps cs "
        "LEFT JOIN lessons l ON l.id = cs.lesson_id "
        "LEFT JOIN quizzes q ON q.id = cs.quiz_id "
        f"WHERE cs.course_id = {followed_course['course']} ORDER BY cs.position",
    ) == [(1, "L1"), (2, "L2"), (3, "L2 (copie)"), (4, "QCM final")]


def test_lesson_copy_without_csrf_token_writes_nothing(
    admin_client, draft_course_id, database_content, database_file
):
    lesson_id = read_rows(
        database_file,
        f"SELECT MIN(id) FROM lessons WHERE course_id = {draft_course_id}",
    )[0][0]
    before = database_content()

    response = admin_client.post(f"/admin/lecons/{lesson_id}/dupliquer")

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert database_content() == before


@pytest.mark.parametrize("level", [ANONYMOUS, STUDENT, TEACHER])
def test_only_an_admin_can_copy_a_lesson(
    app, log_in, level, draft_course_id, database_content, database_file
):
    lesson_id = read_rows(
        database_file,
        f"SELECT MIN(id) FROM lessons WHERE course_id = {draft_course_id}",
    )[0][0]
    test_client = client_as(app, log_in, level)
    before = database_content()

    response = test_client.post(
        f"/admin/lecons/{lesson_id}/dupliquer", data=with_csrf(test_client)
    )

    expected = HTTPStatus.FOUND if level is ANONYMOUS else HTTPStatus.FORBIDDEN
    assert response.status_code == expected
    assert database_content() == before


def test_unknown_lesson_copy_answers_404(admin_client):
    response = admin_client.post(
        "/admin/lecons/999999/dupliquer", data=with_csrf(admin_client)
    )

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_audit_a02_group_of_four_students_is_kept_with_their_access(
    app, log_in, database_file, followed_course, assign_teacher_group,
    database_content,
):
    students = [
        student_of_group(app, log_in, database_file, followed_course["group"])
        for _ in range(4)
    ]
    teacher = app.test_client()
    teacher_id = log_in(teacher, level=TEACHER)
    assign_teacher_group(teacher_id, followed_course["group"])
    admin = client_as(app, log_in, ADMIN)
    before = database_content()

    response = admin.post(
        f"/admin/groupes/{followed_course['group']}/supprimer",
        data=with_csrf(admin),
    )

    assert response.status_code == HTTPStatus.FOUND
    page = admin.get(response.headers["Location"]).get_data(as_text=True)
    assert str(escape(messages.ADMIN_GROUP_NOT_EMPTY_ERROR.format(count=4))) in page
    assert database_content() == before
    for student, _ in students:
        assert (
            student.get(f"/cours/{followed_course['course']}").status_code
            == HTTPStatus.OK
        )
        assert (
            student.get(f"/lecons/{followed_course['lessons'][0]}").status_code
            == HTTPStatus.OK
        )
    teacher_page = teacher.get("/professeur/groupes").get_data(as_text=True)
    assert "Groupe suivi" in teacher_page
    assert all(
        "Cours suivi" in student.get("/mes-cours").get_data(as_text=True)
        for student, _ in students
    )


@pytest.mark.parametrize("level", [ANONYMOUS, STUDENT, TEACHER])
def test_only_an_admin_can_try_to_delete_a_group_with_students(
    app, log_in, level, database_file, followed_course, database_content
):
    student_of_group(app, log_in, database_file, followed_course["group"])
    test_client = client_as(app, log_in, level)
    before = database_content()

    response = test_client.post(
        f"/admin/groupes/{followed_course['group']}/supprimer",
        data=with_csrf(test_client),
    )

    expected = HTTPStatus.FOUND if level is ANONYMOUS else HTTPStatus.FORBIDDEN
    assert response.status_code == expected
    assert database_content() == before


def add_special_lessons(database_file, course_id):
    # rattrapage sous 50 % et bonus à 100 % au QCM final, hors du parcours
    with closing(get_connection(database_file)) as connection:
        with connection:
            return {
                kind: connection.execute(
                    load_query("lessons/insert_lesson"),
                    {
                        "course_id": course_id,
                        "title": title,
                        "html_content": "<p>s</p>",
                        "kind": kind,
                        "unlock_threshold": threshold,
                    },
                ).lastrowid
                for kind, title, threshold in (
                    ("remedial", "Révisions", 50),
                    ("bonus", "Pour aller plus loin", 100),
                )
            }


def pedagogical_data(database_file):
    return {
        table: read_rows(database_file, f"SELECT * FROM {table} ORDER BY rowid")
        for table in (
            "quizzes",
            "questions",
            "options",
            "course_steps",
            "lessons",
            "lesson_completions",
            "attempts",
            "attempt_answers",
            "notifications",
        )
    }


def test_audit_quiz_import_is_refused_once_a_student_finished_the_course(
    app, log_in, database_file, followed_course
):
    special = add_special_lessons(database_file, followed_course["course"])
    student, student_id = student_of_group(
        app, log_in, database_file, followed_course["group"]
    )
    attempt_id = finish_followed_course(
        student, database_file, followed_course, student_id
    )
    pages = {
        "qcm": f"/qcm/{followed_course['quiz']}",
        "tentative": f"/qcm/tentatives/{attempt_id}",
        "cours": f"/cours/{followed_course['course']}",
        "L2": f"/lecons/{followed_course['lessons'][1]}",
        "bonus": f"/lecons/{special['bonus']}",
        "rattrapage": f"/lecons/{special['remedial']}",
    }
    access_before = {name: student.get(url).status_code for name, url in pages.items()}
    assert access_before["bonus"] == HTTPStatus.OK
    assert access_before["rattrapage"] == HTTPStatus.NOT_FOUND
    state_before = course_state(database_file, followed_course, student_id)
    assert state_before["progress"] == [(100,)]
    data_before = pedagogical_data(database_file)
    admin = client_as(app, log_in, ADMIN)

    response = post_quiz(
        admin,
        followed_course["course"],
        quiz_json(title="QCM ajouté"),
        quiz_csrf_token(admin),
    )

    page = response.get_data(as_text=True)
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert str(escape(messages.QUIZ_IMPORT_STARTED_COURSE_ISSUE)) in page
    assert pedagogical_data(database_file) == data_before
    assert course_state(database_file, followed_course, student_id) == state_before
    assert {
        name: student.get(url).status_code for name, url in pages.items()
    } == access_before


def test_quiz_import_in_a_published_course_nobody_started_notifies_its_students(
    app, log_in, database_file, followed_course
):
    _, student_id = student_of_group(
        app, log_in, database_file, followed_course["group"]
    )
    admin = client_as(app, log_in, ADMIN)

    response = post_quiz(
        admin,
        followed_course["course"],
        quiz_json(title="QCM ajouté"),
        quiz_csrf_token(admin),
    )

    assert response.status_code == HTTPStatus.CREATED
    assert read_rows(
        database_file, "SELECT user_id, type FROM notifications"
    ) == [(student_id, "quiz_added")]


def test_resubmitting_the_same_quiz_form_creates_it_only_once(
    admin_client, database_file, draft_course_id
):
    token = quiz_csrf_token(admin_client)

    first = post_quiz(admin_client, draft_course_id, quiz_json(), token)
    second = post_quiz(admin_client, draft_course_id, quiz_json(), token)

    assert (first.status_code, second.status_code) == (
        HTTPStatus.CREATED,
        HTTPStatus.BAD_REQUEST,
    )
    assert quiz_rows(database_file) == [1, 1, 2]


def test_student_starting_the_course_during_the_import_answers_409(
    app, log_in, database_file, followed_course, monkeypatch
):
    from backend.services import quiz_import

    student_id = log_in(app.test_client(), level=STUDENT)
    real_store = quiz_import._store_quiz

    def first_completion_then_store(connection, course_id, quiz):
        with closing(get_connection(database_file)) as other:
            with other:
                other.execute(
                    "INSERT INTO lesson_completions (user_id, lesson_id) "
                    "VALUES (?, ?)",
                    (student_id, followed_course["lessons"][0]),
                )
        return real_store(connection, course_id, quiz)

    monkeypatch.setattr(quiz_import, "_store_quiz", first_completion_then_store)
    admin = client_as(app, log_in, ADMIN)
    quizzes_before = quiz_rows(database_file)

    response = post_quiz(
        admin,
        followed_course["course"],
        quiz_json(title="QCM ajouté"),
        quiz_csrf_token(admin),
    )

    assert response.status_code == HTTPStatus.CONFLICT
    page = response.get_data(as_text=True)
    assert str(escape(messages.QUIZ_IMPORT_COURSE_STARTED_MEANWHILE_ERROR)) in page
    assert quiz_rows(database_file) == quizzes_before


@pytest.mark.parametrize("level", [ANONYMOUS, STUDENT, TEACHER])
def test_only_an_admin_can_import_a_quiz_into_a_course(
    app, log_in, level, followed_course, database_content
):
    test_client = client_as(app, log_in, level)
    before = database_content()

    response = post_quiz(
        test_client,
        followed_course["course"],
        quiz_json(title="QCM pirate"),
        with_csrf(test_client)["csrf_token"],
    )

    expected = HTTPStatus.FOUND if level is ANONYMOUS else HTTPStatus.FORBIDDEN
    assert response.status_code == expected
    assert database_content() == before


def test_quiz_import_into_a_started_course_without_csrf_token_writes_nothing(
    app, log_in, database_file, followed_course, database_content
):
    student, _ = student_of_group(
        app, log_in, database_file, followed_course["group"]
    )
    student.post(
        f"/lecons/{followed_course['lessons'][0]}/terminer",
        data=with_csrf(student),
    )
    admin = client_as(app, log_in, ADMIN)
    before = database_content()

    response = post_quiz(
        admin, followed_course["course"], quiz_json(title="QCM ajouté"), None
    )

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert database_content() == before


def test_quiz_import_form_disables_a_started_course(
    app, log_in, database_file, followed_course, draft_course_id
):
    student, _ = student_of_group(
        app, log_in, database_file, followed_course["group"]
    )
    student.post(
        f"/lecons/{followed_course['lessons'][0]}/terminer",
        data=with_csrf(student),
    )
    admin = client_as(app, log_in, ADMIN)

    page = admin.get(QUIZ_IMPORT_URL).get_data(as_text=True)

    started = re.search(
        rf'<option value="{followed_course["course"]}"[^>]*>[^<]*', page
    ).group(0)
    free = re.search(rf'<option value="{draft_course_id}"[^>]*>[^<]*', page).group(0)
    assert "disabled" in started and "import impossible" in started
    assert "disabled" not in free


# Réinitialisation du mot de passe par l'administrateur (A09).
RESET_URL = "/admin/utilisateurs/reinitialiser-mot-de-passe"
OLD_PASSWORD = "Ancien-mot-de-passe-1"
TEMPORARY_PASSWORD = "Temporaire-123456"


@pytest.fixture
def reset_target(create_user, database_file, fast_reset_hash):
    # un élève dont le mot de passe est défini (compte déjà initialisé)
    user_id = create_user(email="emma.martin@epitech.eu", password=OLD_PASSWORD)
    [(public_id,)] = read_rows(
        database_file, f"SELECT public_id FROM users WHERE id = {user_id}"
    )
    return {"id": user_id, "public_id": public_id, "email": "emma.martin@epitech.eu"}


def post_reset(test_client, public_id, **form):
    return test_client.post(
        RESET_URL,
        data=with_csrf(test_client, {"user_public_id": public_id, **form}),
    )


def account_state(database_file, user_id):
    return read_rows(
        database_file,
        "SELECT password_hash, must_change_password FROM users"
        f" WHERE id = {user_id}",
    )


def test_users_page_offers_a_reset_form_for_each_listed_account(
    app, log_in, reset_target
):
    test_client = client_as(app, log_in, ADMIN)

    page = test_client.get("/admin/utilisateurs").get_data(as_text=True)

    assert f'action="{RESET_URL}"' in page
    assert f'name="user_public_id" value="{reset_target["public_id"]}"' in page
    assert 'name="csrf_token"' in page
    assert "Réinitialiser le mot de passe" in page


def test_admin_resets_a_password_and_sees_the_temporary_one_once(
    app, log_in, reset_target, database_file, monkeypatch
):
    test_client = client_as(app, log_in, ADMIN)
    form = with_csrf(test_client, {"user_public_id": reset_target["public_id"]})
    monkeypatch.setattr(
        "backend.services.password_reset.secrets.token_urlsafe",
        lambda size: TEMPORARY_PASSWORD,
    )
    with test_client.session_transaction() as session_before:
        keys_before = set(session_before)

    response = test_client.post(RESET_URL, data=form)

    page = response.get_data(as_text=True)
    assert response.status_code == HTTPStatus.OK
    assert TEMPORARY_PASSWORD in page
    assert "Emma Martin" in page
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["Pragma"] == "no-cache"
    assert account_state(database_file, reset_target["id"])[0][1] == 1
    # ni dans le fichier SQLite (texte brut), ni dans la session
    assert TEMPORARY_PASSWORD.encode() not in database_file.read_bytes()
    with test_client.session_transaction() as session_after:
        assert set(session_after) == keys_before
        assert TEMPORARY_PASSWORD not in str(dict(session_after))
    # aucune autre page ne le réaffiche, et il n'est pas dans une adresse
    assert TEMPORARY_PASSWORD not in response.request.url
    for other_page in ("/admin/utilisateurs", "/admin/tableau-de-bord"):
        assert TEMPORARY_PASSWORD not in test_client.get(other_page).get_data(
            as_text=True
        )


def test_reset_account_must_choose_its_own_password_like_an_imported_one(
    app, log_in, reset_target, database_file, fast_first_password_hash,
    monkeypatch,
):
    # SCRUM-12 : le compte réinitialisé ne peut ouvrir que le formulaire du
    # premier mot de passe, avec le mot de passe temporaire
    test_client = client_as(app, log_in, ADMIN)
    form = with_csrf(test_client, {"user_public_id": reset_target["public_id"]})
    monkeypatch.setattr(
        "backend.services.password_reset.secrets.token_urlsafe",
        lambda size: TEMPORARY_PASSWORD,
    )
    test_client.post(RESET_URL, data=form)
    student = app.test_client()

    old_login = student.post(
        LOGIN_URL,
        data=login_form_with_token(student, reset_target["email"], OLD_PASSWORD),
    )
    temporary_login = student.post(
        LOGIN_URL,
        data=login_form_with_token(
            student, reset_target["email"], TEMPORARY_PASSWORD
        ),
    )

    assert old_login.status_code == HTTPStatus.UNAUTHORIZED
    assert temporary_login.headers["Location"] == "/premier-mot-de-passe"
    assert student.get("/tableau-de-bord").headers["Location"] == (
        "/premier-mot-de-passe"
    )
    student.get("/premier-mot-de-passe")
    with student.session_transaction() as session:
        token = session[SESSION_CSRF_TOKEN_KEY]
    reused = student.post(
        "/premier-mot-de-passe",
        data={"csrf_token": token, "new_password": TEMPORARY_PASSWORD,
              "confirm_password": TEMPORARY_PASSWORD},
    )
    saved = student.post(
        "/premier-mot-de-passe",
        data={"csrf_token": token, "new_password": "Mot-de-passe-perso-2026",
              "confirm_password": "Mot-de-passe-perso-2026"},
    )
    assert reused.status_code == HTTPStatus.BAD_REQUEST
    assert saved.headers["Location"] == "/tableau-de-bord"
    assert account_state(database_file, reset_target["id"])[0][1] == 0
    assert student.get("/tableau-de-bord").status_code == HTTPStatus.OK


def test_reset_without_csrf_token_is_refused_and_changes_nothing(
    app, log_in, reset_target, database_file
):
    test_client = client_as(app, log_in, ADMIN)
    before = account_state(database_file, reset_target["id"])

    missing = test_client.post(
        RESET_URL, data={"user_public_id": reset_target["public_id"]}
    )
    wrong = test_client.post(
        RESET_URL,
        data={"user_public_id": reset_target["public_id"],
              "csrf_token": "jeton-faux"},
    )

    assert (missing.status_code, wrong.status_code) == (
        HTTPStatus.BAD_REQUEST, HTTPStatus.BAD_REQUEST
    )
    assert account_state(database_file, reset_target["id"]) == before


@pytest.mark.parametrize("role", OTHER_ROLES)
def test_reset_is_refused_to_the_other_roles_without_any_write(
    app, log_in, reset_target, database_file, role
):
    test_client = client_as(app, log_in, role)
    before = account_state(database_file, reset_target["id"])

    response = post_reset(test_client, reset_target["public_id"])

    assert response.status_code == (
        HTTPStatus.FOUND if role is ANONYMOUS else HTTPStatus.FORBIDDEN
    )
    assert TEMPORARY_PASSWORD not in response.get_data(as_text=True)
    assert account_state(database_file, reset_target["id"]) == before


def test_get_on_the_reset_address_never_resets(
    app, log_in, reset_target, database_file
):
    test_client = client_as(app, log_in, ADMIN)
    before = account_state(database_file, reset_target["id"])

    response = test_client.get(
        f"{RESET_URL}?user_public_id={reset_target['public_id']}"
    )

    assert response.status_code == HTTPStatus.METHOD_NOT_ALLOWED
    assert account_state(database_file, reset_target["id"]) == before


@pytest.mark.parametrize(
    ("public_id", "message"),
    [
        ("0" * 32, messages.ADMIN_PASSWORD_RESET_NOT_FOUND_ERROR),
        ("n'importe quoi", messages.ADMIN_INVALID_FORM_ERROR),
        ("", messages.ADMIN_INVALID_FORM_ERROR),
    ],
)
def test_unknown_or_malformed_account_is_refused_with_a_message(
    app, log_in, reset_target, database_file, public_id, message
):
    test_client = client_as(app, log_in, ADMIN)
    before = account_state(database_file, reset_target["id"])

    response = post_reset(test_client, public_id)

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == "/admin/utilisateurs"
    assert str(escape(message)) in test_client.get(
        "/admin/utilisateurs"
    ).get_data(as_text=True)
    assert account_state(database_file, reset_target["id"]) == before


def test_administrator_accounts_cannot_be_reset_not_even_the_own_one(
    app, log_in, create_user, database_file, reset_target
):
    test_client = client_as(app, log_in, ADMIN)
    other_admin_id = create_user(email="autre.admin@epitech.eu", level=ADMIN)
    own_id = read_rows(
        database_file, "SELECT id FROM users WHERE email = 'compte1@epitech.eu'"
    )[0][0]
    for admin_id in (other_admin_id, own_id):
        [(public_id,)] = read_rows(
            database_file, f"SELECT public_id FROM users WHERE id = {admin_id}"
        )
        before = account_state(database_file, admin_id)

        response = post_reset(test_client, public_id)

        assert response.status_code == HTTPStatus.FOUND
        assert account_state(database_file, admin_id) == before
    assert str(
        escape(messages.ADMIN_PASSWORD_RESET_NOT_RESETTABLE_ERROR)
    ) in test_client.get("/admin/utilisateurs").get_data(as_text=True)


def test_a_database_error_keeps_the_old_password(
    app, log_in, reset_target, database_file, monkeypatch
):
    test_client = client_as(app, log_in, ADMIN)
    form = with_csrf(test_client, {"user_public_id": reset_target["public_id"]})
    original_load_query = load_query

    def broken_update(name):
        if name == "users/update_user_temporary_password":
            return "UPDATE missing_table SET x = 1"
        return original_load_query(name)

    monkeypatch.setattr(
        "backend.services.password_reset.load_query", broken_update
    )
    before = account_state(database_file, reset_target["id"])

    response = test_client.post(RESET_URL, data=form)

    assert response.status_code == HTTPStatus.FOUND
    assert str(escape(messages.ADMIN_STORAGE_ERROR)) in test_client.get(
        "/admin/utilisateurs"
    ).get_data(as_text=True)
    assert account_state(database_file, reset_target["id"]) == before


def test_reset_logs_contain_no_password_nor_personal_data(
    app, log_in, reset_target, caplog, monkeypatch
):
    test_client = client_as(app, log_in, ADMIN)
    form = with_csrf(test_client, {"user_public_id": reset_target["public_id"]})
    monkeypatch.setattr(
        "backend.services.password_reset.secrets.token_urlsafe",
        lambda size: TEMPORARY_PASSWORD,
    )

    with caplog.at_level(logging.DEBUG):
        test_client.post(RESET_URL, data=form)

    logged = " ".join(caplog.messages)
    assert "Password reset for user" in logged
    for private_value in (
        TEMPORARY_PASSWORD, "emma.martin", "Emma", reset_target["public_id"]
    ):
        assert private_value not in logged


# Téléchargement d'un certificat par l'administrateur (A03).
def admin_certificate_url(certificate_id):
    return f"/admin/certificats/{certificate_id}/telecharger"


def test_admin_downloads_the_certificate_of_any_student(
    app, log_in, certificate_school
):
    school = certificate_school
    school.finish_course(school.student_id)
    with app.app_context():
        from backend.services.certificates import award_certificates

        award_certificates(school.student_id)
    test_client = client_as(app, log_in, ADMIN)

    response = test_client.get(admin_certificate_url(1))

    assert response.status_code == HTTPStatus.OK
    assert response.mimetype == "application/pdf"
    assert response.headers["Content-Disposition"] == (
        "attachment; filename=certificat-CERT-001.pdf"
    )
    assert b"(Emma Martin)" in response.data


def test_admin_certificate_download_of_an_unknown_certificate_is_not_found(
    app, log_in
):
    test_client = client_as(app, log_in, ADMIN)

    assert test_client.get(admin_certificate_url(999)).status_code == (
        HTTPStatus.NOT_FOUND
    )


STUDENT_PREVIEW_URLS = [
    "/admin/apercu-etudiant",
    "/admin/apercu-etudiant/mes-cours",
]


@pytest.mark.parametrize("url", STUDENT_PREVIEW_URLS)
def test_admin_opens_the_student_preview_with_the_banner_and_fictional_data(
    admin_client, url
):
    page = admin_client.get(url).get_data(as_text=True)

    assert "Aperçu étudiant — données fictives" in page
    assert 'href="/admin/tableau-de-bord"' in page
    assert "Exemple — Python pour débutants" in page
    assert "Exemple — Développement web" in page
    assert "Exemple — Bases de données" in page


def test_student_preview_courses_show_the_three_states(admin_client):
    page = admin_client.get("/admin/apercu-etudiant/mes-cours").get_data(
        as_text=True
    )

    assert "Non commencé" in page and "En cours" in page and "Terminé" in page


@pytest.mark.parametrize("url", STUDENT_PREVIEW_URLS)
def test_student_preview_links_to_no_real_student_page(admin_client, url):
    page = admin_client.get(url).get_data(as_text=True)
    hrefs = re.findall(r'href="([^"]*)"', page)

    assert 'aria-disabled="true"' in page
    forbidden_prefixes = (
        "/cours/", "/lecons/", "/qcm/", "/assistance", "/certificats",
        "/progression", "/notifications", "/mes-cours", "/tableau-de-bord",
    )
    assert not [h for h in hrefs if h.startswith(forbidden_prefixes)]


@pytest.mark.parametrize("url", STUDENT_PREVIEW_URLS)
@pytest.mark.parametrize("level", OTHER_ROLES)
def test_student_preview_is_refused_to_other_roles(
    app, log_in, level, url
):
    test_client = app.test_client()
    if level is not ANONYMOUS:
        log_in(test_client, level=level)

    response = test_client.get(url)

    assert response.status_code == (
        HTTPStatus.FOUND if level is ANONYMOUS else HTTPStatus.FORBIDDEN
    )


@pytest.mark.parametrize("url", STUDENT_PREVIEW_URLS)
def test_student_preview_is_read_only(admin_client, url):
    for method in (admin_client.post, admin_client.put, admin_client.delete):
        assert method(url).status_code == HTTPStatus.METHOD_NOT_ALLOWED


def test_navigating_the_student_preview_keeps_the_admin_session(admin_client):
    with admin_client.session_transaction() as session:
        before = dict(session)

    for url in STUDENT_PREVIEW_URLS:
        assert admin_client.get(url).status_code == HTTPStatus.OK

    with admin_client.session_transaction() as session:
        assert dict(session) == before
    assert admin_client.get("/admin/tableau-de-bord").status_code == (
        HTTPStatus.OK
    )
    assert admin_client.get("/tableau-de-bord").status_code == (
        HTTPStatus.FORBIDDEN
    )


def test_admin_sidebar_offers_the_student_preview(admin_client):
    page = admin_client.get("/admin/tableau-de-bord").get_data(as_text=True)

    assert 'href="/admin/apercu-etudiant"' in page
