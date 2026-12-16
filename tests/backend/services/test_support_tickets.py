"""Vérifie les tickets de leur auteur (`services/support_tickets.py`)."""

import sqlite3
from contextlib import closing

import pytest

from backend.security import UserLevel
from backend.services import support_tickets
from backend.services.support_tickets import SupportTicketError
from common.data_query import load_query
from common.database import get_connection

VALID_TICKET = (
    "Accès au groupe",
    "groupe",
    "Je ne vois pas mon groupe Web A.",
)


def count_tickets(database_file):
    with closing(get_connection(database_file)) as connection:
        return [
            connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("tickets", "ticket_messages")
        ]


@pytest.mark.parametrize(
    ("subject", "category", "description", "expected"),
    [
        (*VALID_TICKET, True),
        ("Aide", "groupe", "Description suffisante.", False),
        ("S" * 151, "groupe", "Description suffisante.", False),
        ("Sujet valide", "pirate", "Description suffisante.", False),
        ("Sujet valide", "groupe", "D" * 10, True),
        ("Sujet valide", "groupe", "   court   ", False),
        ("Sujet valide", "groupe", "D" * 5001, False),
    ],
)
def test_is_valid_ticket_checks_lengths_and_category(
    subject, category, description, expected
):
    assert (
        support_tickets.is_valid_ticket(
            subject,
            category,
            description,
            support_tickets.TEACHER_TICKET_CATEGORIES,
        )
        is expected
    )


@pytest.mark.parametrize(
    ("category", "categories", "expected"),
    [
        ("certificat", "STUDENT_TICKET_CATEGORIES", True),
        ("groupe", "STUDENT_TICKET_CATEGORIES", False),
        ("groupe", "TEACHER_TICKET_CATEGORIES", True),
        ("certificat", "TEACHER_TICKET_CATEGORIES", False),
    ],
)
def test_each_space_accepts_only_the_categories_of_its_form(
    category, categories, expected
):
    # catégories des formulaires de Louann : élève et professeur diffèrent
    allowed = getattr(support_tickets, categories)
    assert (
        support_tickets.is_valid_ticket(
            "Sujet valide", category, "Description suffisante.", allowed
        )
        is expected
    )


@pytest.mark.parametrize("level", [UserLevel.STUDENT, UserLevel.TEACHER])
def test_create_ticket_stores_the_ticket_and_its_first_message(
    app, create_user, level
):
    author_id = create_user(email="auteur@epitech.eu", level=level)

    with app.app_context():
        ticket_id = support_tickets.create_ticket(author_id, *VALID_TICKET)
        own_ticket = support_tickets.load_own_ticket(author_id, ticket_id)
        tickets = support_tickets.list_own_tickets(author_id)

    assert own_ticket.ticket["subject"] == "Accès au groupe"
    assert [message["message"] for message in own_ticket.messages] == [
        "Je ne vois pas mon groupe Web A."
    ]
    assert [ticket["ticket_number"] for ticket in tickets] == [
        f"TK-{ticket_id:03d}"
    ]


def test_create_ticket_refuses_an_admin_and_writes_nothing(
    app, create_user, database_file
):
    admin_id = create_user(email="admin@epitech.eu", level=UserLevel.ADMIN)

    with app.app_context(), pytest.raises(SupportTicketError):
        support_tickets.create_ticket(admin_id, *VALID_TICKET)

    assert count_tickets(database_file) == [0, 0]


def test_create_ticket_rolls_back_the_ticket_if_the_message_fails(
    app, create_user, database_file, monkeypatch
):
    author_id = create_user(email="prof@epitech.eu", level=UserLevel.TEACHER)
    real_load_query = support_tickets.load_query

    def failing_message_query(name):
        if name == "tickets/insert_ticket_message":
            return "INSERT INTO table_inconnue VALUES (:ticket_id)"
        return real_load_query(name)

    monkeypatch.setattr(
        "backend.services.support_tickets.load_query", failing_message_query
    )
    with app.app_context(), pytest.raises(SupportTicketError):
        support_tickets.create_ticket(author_id, *VALID_TICKET)

    assert count_tickets(database_file) == [0, 0]


def test_the_ticket_of_another_user_is_never_read(
    app, create_user, database_file
):
    owner_id = create_user(email="prof@epitech.eu", level=UserLevel.TEACHER)
    other_id = create_user(email="autre@epitech.eu", level=UserLevel.TEACHER)
    with app.app_context():
        ticket_id = support_tickets.create_ticket(owner_id, *VALID_TICKET)
        foreign = support_tickets.load_own_ticket(other_id, ticket_id)
        unknown = support_tickets.load_own_ticket(owner_id, ticket_id + 1)
        other_tickets = support_tickets.list_own_tickets(other_id)

    assert (foreign, unknown, other_tickets) == (None, None, [])


def test_admin_replies_are_shown_to_the_author(
    app, create_user, database_file
):
    owner_id = create_user(email="prof@epitech.eu", level=UserLevel.TEACHER)
    admin_id = create_user(email="admin@epitech.eu", level=UserLevel.ADMIN)
    with app.app_context():
        ticket_id = support_tickets.create_ticket(owner_id, *VALID_TICKET)
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                load_query("tickets/insert_ticket_message"),
                {
                    "ticket_id": ticket_id,
                    "author_id": admin_id,
                    "message": "Groupe attribué.",
                },
            )

    with app.app_context():
        own_ticket = support_tickets.load_own_ticket(owner_id, ticket_id)

    assert [message["author_level"] for message in own_ticket.messages] == [
        UserLevel.TEACHER,
        UserLevel.ADMIN,
    ]


def test_a_database_error_on_read_is_propagated(app, monkeypatch):
    def broken_connection(*args, **kwargs):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(
        "backend.services.support_tickets.get_connection", broken_connection
    )
    with app.app_context(), pytest.raises(sqlite3.OperationalError):
        support_tickets.list_own_tickets(1)
