"""Vérifie qu'aucune notification ne part vers Microsoft Teams, même avec un webhook configuré."""

import http.server
import logging
import socket
import threading
from contextlib import closing

import pytest

from backend.services.administration import (
    AdminOutcome,
    reply_to_ticket,
    set_course_publication,
)
from backend.services.notification_delivery import deliver_pending_notifications
from common.data_query import load_query
from common.database import get_connection

WEBHOOK_SECRET = "secret-du-webhook-a-ne-jamais-journaliser"
TEAMS_WEBHOOK_URL = f"https://tenant.webhook.office.com/webhookb2/{WEBHOOK_SECRET}"
STUDENT_EMAIL = "alice.privee@epitech.eu"
PRIVATE_REPLY = (
    "Bonjour Alice (alice.privee@epitech.eu), votre note est 35 % ; "
    "mot de passe temporaire : Tmp-Secret-2026."
)


class RecordingTeamsHandler(http.server.BaseHTTPRequestHandler):
    """Faux webhook Teams local : note chaque requête reçue."""

    received: list[bytes] = []

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        self.received.append(self.rfile.read(length))
        self.send_response(200)
        self.end_headers()

    def log_message(self, format, *args):
        pass


@pytest.fixture
def fake_teams():
    RecordingTeamsHandler.received = []
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), RecordingTeamsHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}/webhookb2/{WEBHOOK_SECRET}", RecordingTeamsHandler.received
    server.shutdown()
    server.server_close()


@pytest.fixture
def no_outgoing_connection(monkeypatch):
    # toute connexion sortante ouverte par l'application fait échouer le test
    attempts = []

    def refuse(*args, **kwargs):
        attempts.append(args)
        raise AssertionError("connexion réseau sortante interdite")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    return attempts


@pytest.fixture
def private_notifications(app, database_file, create_user):
    # notifications réelles : publication d'un cours et réponse à un ticket,
    # plus un avis de QCM portant un score individuel
    student_id = create_user(email=STUDENT_EMAIL)
    admin_id = create_user(email="admin.notif@epitech.eu", level=2)
    with closing(get_connection(database_file)) as connection:
        with connection:

            def run(name, values):
                return connection.execute(load_query(name), values).lastrowid

            group_id = run("groups/insert_group", {"name": "Web A"})
            connection.execute(
                load_query("users/update_user_group"),
                {"id": student_id, "group_id": group_id},
            )
            course_id = run(
                "courses/insert_course",
                {"title": "Python", "description": None, "category": None},
            )
            run(
                "courses/insert_group_course",
                {"group_id": group_id, "course_id": course_id, "available_at": None},
            )
            ticket_id = run(
                "tickets/insert_ticket",
                {"user_id": student_id, "subject": "Aide", "category": None},
            )
            run(
                "notifications/insert_notification",
                {
                    "user_id": student_id,
                    "type": "quiz_added",
                    "title": "Résultat de QCM",
                    "message": "Alice a obtenu 35 % au QCM final.",
                },
            )
    with app.app_context():
        assert set_course_publication(course_id, True) is AdminOutcome.PUBLISHED
        assert reply_to_ticket(ticket_id, admin_id, PRIVATE_REPLY) is AdminOutcome.DONE
    return student_id


def notification_rows(database_file):
    with closing(get_connection(database_file)) as connection:
        return [
            tuple(row)
            for row in connection.execute(
                "SELECT user_id, type, is_read, pushed_at FROM notifications ORDER BY id"
            )
        ]


def test_internal_notifications_stay_in_epidev_and_nothing_reaches_teams(
    app, database_file, private_notifications, fake_teams
):
    webhook_url, received = fake_teams
    app.config["TEAMS_WEBHOOK_URL"] = webhook_url
    before = notification_rows(database_file)

    with app.app_context():
        delivered_count = deliver_pending_notifications()

    assert delivered_count == 0
    assert received == []
    assert notification_rows(database_file) == before
    assert sorted(row[1] for row in before) == ["new_course", "quiz_added", "ticket_reply"]
    assert all(row[0] == private_notifications and row[3] is None for row in before)


@pytest.mark.parametrize(
    "webhook_url",
    [
        "",
        "   ",
        "pas une adresse",
        "http://tenant.webhook.office.com/webhook",
        TEAMS_WEBHOOK_URL,
        # port fermé : Teams indisponible
        "https://127.0.0.1:9/webhookb2/indisponible",
    ],
)
def test_no_webhook_configuration_opens_a_connection_or_raises(
    app, private_notifications, no_outgoing_connection, webhook_url
):
    app.config["TEAMS_WEBHOOK_URL"] = webhook_url

    with app.app_context():
        assert deliver_pending_notifications() == 0

    assert no_outgoing_connection == []


def test_reply_and_delivery_log_neither_the_webhook_secret_nor_private_data(
    app, database_file, private_notifications, caplog
):
    app.config["TEAMS_WEBHOOK_URL"] = TEAMS_WEBHOOK_URL
    with closing(get_connection(database_file)) as connection:
        with connection:
            ticket_id = connection.execute(
                load_query("tickets/insert_ticket"),
                {"user_id": private_notifications, "subject": "Note", "category": None},
            ).lastrowid
        admin_id = connection.execute(
            "SELECT id FROM users WHERE level = 2"
        ).fetchone()[0]
    caplog.set_level(logging.DEBUG)

    with app.app_context():
        reply_to_ticket(ticket_id, admin_id, PRIVATE_REPLY)
        deliver_pending_notifications()

    logged = "\n".join(record.getMessage() for record in caplog.records)
    for private_value in (WEBHOOK_SECRET, STUDENT_EMAIL, "Tmp-Secret-2026", "35 %"):
        assert private_value not in logged
    assert "external delivery" in logged
