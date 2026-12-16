"""Frontières entre comptes : chaque compte n'atteint que ses propres données.

Six comptes fictifs distincts : Emma (propriétaire des données), Lucas (même
groupe et même cours qu'Emma), Noa (autre groupe), Mme Leroy (professeure du
groupe d'Emma), M. Petit (professeur d'un autre groupe) et un administrateur.
Chaque ressource d'Emma est demandée par tous les comptes : seuls son
propriétaire (et l'administrateur, quand sa page existe) y accèdent.
"""
from contextlib import closing
from http import HTTPStatus
from types import SimpleNamespace

import pytest

from backend.security import SESSION_CSRF_TOKEN_KEY, UserLevel
from common.database import get_connection

PDF_MIME_TYPE = "application/pdf"
EMMA_LAST_NAME = "Durand"
LUCAS_LAST_NAME = "Moreau"
NOA_LAST_NAME = "Garnier"
STUDENT_EMAILS = ("emma@epitech.eu", "lucas@epitech.eu", "noa@epitech.eu")
TEACHER_PAGES = (
    "/professeur/tableau-de-bord",
    "/professeur/groupes",
    "/professeur/etudiants",
    "/professeur/resultats",
    "/professeur/cours",
)


def set_name(database_file, user_id, first_name, last_name):
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                "UPDATE users SET first_name = ?, last_name = ? WHERE id = ?",
                (first_name, last_name, user_id),
            )


def read_value(database_file, sql, parameters=()):
    with closing(get_connection(database_file)) as connection:
        return connection.execute(sql, parameters).fetchone()[0]


@pytest.fixture
def world(
    app,
    database_file,
    certificate_school,
    create_user,
    create_group,
    assign_teacher_group,
    log_in_as,
):
    school = certificate_school
    emma_id, lucas_id = school.student_id, school.classmate_id
    set_name(database_file, emma_id, "Emma", EMMA_LAST_NAME)
    set_name(database_file, lucas_id, "Lucas", LUCAS_LAST_NAME)
    other_group_id = create_group("Web B")
    noa_id = create_user(email="noa@epitech.eu")
    set_name(database_file, noa_id, "Noa", NOA_LAST_NAME)
    school.run(
        "users/update_user_group", {"id": noa_id, "group_id": other_group_id}
    )
    leroy_id = create_user(email="leroy@epitech.eu", level=UserLevel.TEACHER)
    petit_id = create_user(email="petit@epitech.eu", level=UserLevel.TEACHER)
    create_user(email="admin@epitech.eu", level=UserLevel.ADMIN)
    assign_teacher_group(leroy_id, school.group_id)
    assign_teacher_group(petit_id, other_group_id)

    # Emma termine le cours Python : tentatives soumises et certificat
    school.finish_course(emma_id)
    certificate_id = school.run(
        "certificates/insert_certificate",
        {"user_id": emma_id, "course_id": school.course_id},
    )
    attempt_id = read_value(
        database_file,
        "SELECT id FROM attempts WHERE user_id = ? AND quiz_id = ?",
        (emma_id, school.final_quiz_id),
    )
    ticket_id = school.run(
        "tickets/insert_ticket",
        {"user_id": emma_id, "subject": "Question privée", "category": "cours"},
    )
    notification_id = school.run(
        "notifications/insert_notification",
        {
            "user_id": emma_id,
            "type": "ticket_reply",
            "title": "Notification privée",
            "message": "Message",
        },
    )

    clients = {}
    for name, email in (
        ("emma", "emma@epitech.eu"),
        ("lucas", "lucas@epitech.eu"),
        ("noa", "noa@epitech.eu"),
        ("leroy", "leroy@epitech.eu"),
        ("petit", "petit@epitech.eu"),
        ("admin", "admin@epitech.eu"),
    ):
        clients[name] = app.test_client()
        log_in_as(clients[name], email)
    clients["visitor"] = app.test_client()
    return SimpleNamespace(
        school=school,
        clients=clients,
        group_id=school.group_id,
        other_group_id=other_group_id,
        emma_id=emma_id,
        attempt_id=attempt_id,
        certificate_id=certificate_id,
        ticket_id=ticket_id,
        notification_id=notification_id,
        database_file=database_file,
    )


def csrf_token(test_client):
    test_client.get("/tableau-de-bord")
    with test_client.session_transaction() as session:
        return session[SESSION_CSRF_TOKEN_KEY]


OWNER_ONLY_RESOURCES = [
    ("result", "/qcm/tentatives/{attempt_id}"),
    ("certificate", "/certificats/{certificate_id}/telecharger"),
    ("ticket", "/assistance/{ticket_id}"),
]
# compte -> code attendu pour une ressource que seule Emma possède
EXPECTED_FOR_OTHERS = {
    "lucas": HTTPStatus.NOT_FOUND,
    "noa": HTTPStatus.NOT_FOUND,
    "leroy": HTTPStatus.FORBIDDEN,
    "petit": HTTPStatus.FORBIDDEN,
    "admin": HTTPStatus.FORBIDDEN,
}


@pytest.mark.parametrize(
    "url_template", [url for _, url in OWNER_ONLY_RESOURCES],
    ids=[name for name, _ in OWNER_ONLY_RESOURCES],
)
def test_owner_reads_her_own_resource(world, url_template):
    url = url_template.format(**vars(world))

    response = world.clients["emma"].get(url)

    assert response.status_code == HTTPStatus.OK


@pytest.mark.parametrize(
    "url_template", [url for _, url in OWNER_ONLY_RESOURCES],
    ids=[name for name, _ in OWNER_ONLY_RESOURCES],
)
@pytest.mark.parametrize("account", sorted(EXPECTED_FOR_OTHERS))
def test_nobody_else_reads_the_resource_of_a_student(
    world, url_template, account
):
    # même groupe, autre groupe, professeurs et administrateur : refusé, et
    # un identifiant d'un autre élève ne se distingue pas d'un inconnu (404)
    url = url_template.format(**vars(world))

    response = world.clients[account].get(url)

    assert response.status_code == EXPECTED_FOR_OTHERS[account]
    assert "Question privée" not in response.get_data(as_text=True)


@pytest.mark.parametrize(
    "url_template", [url for _, url in OWNER_ONLY_RESOURCES],
    ids=[name for name, _ in OWNER_ONLY_RESOURCES],
)
def test_visitor_is_sent_to_the_login(world, url_template):
    url = url_template.format(**vars(world))

    response = world.clients["visitor"].get(url)

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == "/login"


def test_certificate_pdf_is_the_one_of_its_owner(world):
    response = world.clients["emma"].get(
        f"/certificats/{world.certificate_id}/telecharger"
    )

    assert response.mimetype == PDF_MIME_TYPE
    assert response.data.startswith(b"%PDF")
    assert response.headers["Cache-Control"].startswith("private")


def test_admin_alone_reads_a_certificate_and_a_ticket_in_his_own_space(world):
    admin = world.clients["admin"]

    certificate = admin.get(
        f"/admin/certificats/{world.certificate_id}/telecharger"
    )
    ticket = admin.get(f"/admin/tickets/{world.ticket_id}")

    assert certificate.status_code == HTTPStatus.OK
    assert certificate.mimetype == PDF_MIME_TYPE
    assert ticket.status_code == HTTPStatus.OK
    for account in ("emma", "lucas", "noa", "leroy", "petit"):
        for url in (
            f"/admin/certificats/{world.certificate_id}/telecharger",
            f"/admin/tickets/{world.ticket_id}",
        ):
            assert (
                world.clients[account].get(url).status_code
                == HTTPStatus.FORBIDDEN
            ), (account, url)


def test_classmate_reads_the_shared_course_but_not_the_work_of_emma(world):
    # le contenu du cours est commun au groupe : c'est un parcours légitime
    lucas = world.clients["lucas"]
    school = world.school

    assert lucas.get(f"/cours/{school.course_id}").status_code == HTTPStatus.OK
    assert (
        lucas.get(f"/lecons/{school.lesson_id}").status_code == HTTPStatus.OK
    )
    # le QCM n'est ouvert qu'après la leçon qui le précède : Lucas ne l'a pas
    # encore terminée, Emma si
    quiz_url = f"/qcm/{school.first_quiz_id}"
    assert lucas.get(quiz_url).status_code == HTTPStatus.NOT_FOUND
    assert world.clients["emma"].get(quiz_url).status_code == HTTPStatus.OK
    assert (
        lucas.get(f"/qcm/tentatives/{world.attempt_id}").status_code
        == HTTPStatus.NOT_FOUND
    )


@pytest.mark.parametrize(
    "url_template",
    ["/cours/{course_id}", "/lecons/{lesson_id}", "/qcm/{quiz_id}"],
)
def test_student_of_another_group_cannot_open_the_course_of_a_group(
    world, url_template
):
    school = world.school
    url = url_template.format(
        course_id=school.course_id,
        lesson_id=school.lesson_id,
        quiz_id=school.first_quiz_id,
    )

    owner = world.clients["emma"].get(url)
    foreigner = world.clients["noa"].get(url)

    assert owner.status_code == HTTPStatus.OK
    assert foreigner.status_code == HTTPStatus.NOT_FOUND


def test_a_student_cannot_mark_the_notification_of_another_as_read(world):
    url = f"/notifications/{world.notification_id}/lue"
    unread_sql = "SELECT is_read FROM notifications WHERE id = ?"

    for account in ("lucas", "noa"):
        client = world.clients[account]
        client.post(url, data={"csrf_token": csrf_token(client)})
        assert read_value(
            world.database_file, unread_sql, (world.notification_id,)
        ) == 0, account

    owner = world.clients["emma"]
    owner.post(url, data={"csrf_token": csrf_token(owner)})
    assert read_value(
        world.database_file, unread_sql, (world.notification_id,)
    ) == 1


def test_a_student_of_another_group_cannot_complete_a_lesson(world):
    noa = world.clients["noa"]
    lesson_id = world.school.lessons_only_ids[0]

    response = noa.post(
        f"/lecons/{lesson_id}/terminer", data={"csrf_token": csrf_token(noa)}
    )

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert read_value(
        world.database_file,
        "SELECT COUNT(*) FROM lesson_completions WHERE lesson_id = ?",
        (lesson_id,),
    ) == 0


@pytest.mark.parametrize("page", TEACHER_PAGES)
def test_a_teacher_sees_only_the_students_of_his_groups(world, page):
    leroy = world.clients["leroy"].get(page).get_data(as_text=True)
    petit = world.clients["petit"].get(page).get_data(as_text=True)

    assert NOA_LAST_NAME not in leroy
    assert EMMA_LAST_NAME not in petit
    assert LUCAS_LAST_NAME not in petit


def test_the_teacher_of_the_group_does_see_its_students(world):
    # le refus ci-dessus n'a de sens que si l'accès légitime fonctionne
    page = world.clients["leroy"].get("/professeur/etudiants").get_data(
        as_text=True
    )

    assert EMMA_LAST_NAME in page
    assert LUCAS_LAST_NAME in page


@pytest.mark.parametrize("page", TEACHER_PAGES)
@pytest.mark.parametrize("teacher", ["leroy", "petit"])
def test_teacher_pages_never_show_a_student_email(world, page, teacher):
    page_text = world.clients[teacher].get(page).get_data(as_text=True)

    for email in STUDENT_EMAILS:
        assert email not in page_text


def test_a_teacher_cannot_ask_for_the_group_of_another_teacher(world):
    own = world.clients["leroy"].get(
        f"/professeur/etudiants?groupe={world.group_id}"
    )
    foreign = world.clients["leroy"].get(
        f"/professeur/etudiants?groupe={world.other_group_id}"
    )

    assert own.status_code == HTTPStatus.OK
    assert foreign.status_code == HTTPStatus.NOT_FOUND
    assert NOA_LAST_NAME not in foreign.get_data(as_text=True)


@pytest.mark.parametrize("teacher", ["leroy", "petit"])
def test_a_teacher_cannot_read_the_ticket_of_a_student(world, teacher):
    response = world.clients[teacher].get(
        f"/professeur/assistance/{world.ticket_id}"
    )

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert "Question privée" not in response.get_data(as_text=True)
