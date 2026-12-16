"""Vérifie les requêtes SQL du domaine tickets (assistance) sur une base temporaire."""

import sqlite3
from contextlib import closing

import pytest

from common.data_query import load_query
from common.database import get_connection

TICKET_LIMIT = 50
STAFF_LEVEL = 2


@pytest.fixture
def connection(tmp_path):
    with closing(get_connection(tmp_path / "test.db")) as connection:
        connection.executescript(load_query("schema/create_tables"))
        yield connection


def insert_user(connection, email, level=0, first_name="Test", last_name="User"):
    params = {
        "email": email,
        "first_name": first_name,
        "last_name": last_name,
        "password_hash": "hash",
        "level": level,
        "group_id": None,
    }
    return connection.execute(load_query("users/insert_user"), params).lastrowid


def insert_ticket(connection, user_id, subject="Accès au cours"):
    params = {"user_id": user_id, "subject": subject, "category": "Technique"}
    cursor = connection.execute(load_query("tickets/insert_ticket"), params)
    return cursor.lastrowid if cursor.rowcount == 1 else None


def insert_message(connection, ticket_id, author_id, message="Bonjour"):
    params = {"ticket_id": ticket_id, "author_id": author_id, "message": message}
    return connection.execute(load_query("tickets/insert_ticket_message"), params).rowcount


def update_status(connection, ticket_id, status):
    params = {"id": ticket_id, "status": status}
    return connection.execute(load_query("tickets/update_ticket_status"), params).rowcount


def get_ticket(connection, ticket_id):
    return connection.execute(load_query("tickets/get_ticket_by_id"), {"id": ticket_id}).fetchone()


def list_messages(connection, ticket_id):
    return connection.execute(
        load_query("tickets/list_ticket_messages_by_ticket"), {"ticket_id": ticket_id}
    ).fetchall()


def list_tickets(connection, status=None, limit=TICKET_LIMIT):
    return connection.execute(load_query("tickets/list_tickets"), {"status": status, "limit": limit}).fetchall()


def set_ticket_created_at(connection, ticket_id, created_at):
    connection.execute("UPDATE tickets SET created_at = ? WHERE id = ?", (created_at, ticket_id))


@pytest.fixture
def student_id(connection):
    return insert_user(connection, "lucas@epitech.eu", first_name="Lucas", last_name="Martin")


@pytest.fixture
def admin_id(connection):
    return insert_user(connection, "admin@epitech.eu", level=STAFF_LEVEL, first_name="Alice", last_name="Admin")


@pytest.fixture
def ticket_id(connection, student_id):
    return insert_ticket(connection, student_id)


def test_insert_ticket_opens_an_active_dated_ticket_for_a_student(connection, ticket_id):
    ticket = get_ticket(connection, ticket_id)
    assert (ticket["status"], ticket["resolved_at"]) == ("active", None)
    assert ticket["created_at"] is not None


def test_insert_ticket_opens_a_ticket_for_a_teacher(connection):
    # SCRUM-37 : le professeur ouvre ses propres tickets
    teacher_id = insert_user(connection, "prof@epitech.eu", level=1)
    assert get_ticket(connection, insert_ticket(connection, teacher_id))["user_id"] == teacher_id


def test_insert_ticket_refuses_an_admin(connection):
    # l'administrateur répond aux tickets, il n'en ouvre pas
    assert insert_ticket(connection, insert_user(connection, "admin@epitech.eu", level=2)) is None


def test_get_ticket_returns_its_number_and_its_student(connection, ticket_id):
    ticket = get_ticket(connection, ticket_id)
    assert ticket["ticket_number"] == f"TK-{ticket_id:03d}"
    assert (ticket["first_name"], ticket["last_name"], ticket["email"]) == ("Lucas", "Martin", "lucas@epitech.eu")


def test_get_unknown_ticket_returns_none(connection):
    assert get_ticket(connection, 999) is None


def test_insert_ticket_message_accepts_the_ticket_owner(connection, student_id, ticket_id):
    assert insert_message(connection, ticket_id, student_id) == 1


def test_insert_ticket_message_accepts_an_admin(connection, admin_id, ticket_id):
    assert insert_message(connection, ticket_id, admin_id) == 1


def test_insert_ticket_message_refuses_another_student(connection, ticket_id):
    assert insert_message(connection, ticket_id, insert_user(connection, "emma@epitech.eu")) == 0


def test_insert_ticket_message_refuses_a_teacher(connection, ticket_id):
    assert insert_message(connection, ticket_id, insert_user(connection, "teacher@epitech.eu", level=1)) == 0


def test_insert_ticket_message_refuses_an_unknown_ticket(connection, student_id):
    assert insert_message(connection, 999, student_id) == 0


def test_insert_ticket_message_refuses_a_resolved_ticket(connection, student_id, admin_id, ticket_id):
    update_status(connection, ticket_id, "resolved")
    assert insert_message(connection, ticket_id, student_id) == 0
    assert insert_message(connection, ticket_id, admin_id) == 0


def test_insert_ticket_message_accepts_a_message_after_reopening(connection, student_id, ticket_id):
    update_status(connection, ticket_id, "resolved")
    update_status(connection, ticket_id, "active")
    assert insert_message(connection, ticket_id, student_id) == 1


def test_list_ticket_messages_is_in_chronological_order(connection, student_id, admin_id, ticket_id):
    insert_message(connection, ticket_id, student_id, "Description du problème")
    insert_message(connection, ticket_id, admin_id, "Réponse du support")
    connection.execute(
        "UPDATE ticket_messages SET created_at = '2026-10-26 09:00:00' WHERE message = 'Description du problème'"
    )
    connection.execute(
        "UPDATE ticket_messages SET created_at = '2026-10-26 10:00:00' WHERE message = 'Réponse du support'"
    )
    assert [row["message"] for row in list_messages(connection, ticket_id)] == [
        "Description du problème", "Réponse du support"
    ]


def test_list_ticket_messages_gives_the_author_level(connection, student_id, admin_id, ticket_id):
    insert_message(connection, ticket_id, student_id)
    insert_message(connection, ticket_id, admin_id)
    rows = list_messages(connection, ticket_id)
    assert [(row["author_first_name"], row["author_level"]) for row in rows] == [("Lucas", 0), ("Alice", STAFF_LEVEL)]


def test_list_tickets_by_user_only_returns_the_student_tickets_newest_first(connection, student_id, ticket_id):
    newer_ticket_id = insert_ticket(connection, student_id, "Certificat")
    insert_ticket(connection, insert_user(connection, "emma@epitech.eu"), "Autre élève")
    set_ticket_created_at(connection, ticket_id, "2026-10-20 10:00:00")
    set_ticket_created_at(connection, newer_ticket_id, "2026-10-26 10:00:00")
    rows = connection.execute(load_query("tickets/list_tickets_by_user"), {"user_id": student_id}).fetchall()
    assert [row["subject"] for row in rows] == ["Certificat", "Accès au cours"]


def test_list_tickets_filters_on_status(connection, student_id, ticket_id):
    resolved_ticket_id = insert_ticket(connection, student_id, "Résolu")
    update_status(connection, resolved_ticket_id, "resolved")
    assert [row["id"] for row in list_tickets(connection, status="resolved")] == [resolved_ticket_id]


def test_list_tickets_without_status_filter_returns_every_ticket(connection, student_id, ticket_id):
    update_status(connection, insert_ticket(connection, student_id, "Résolu"), "resolved")
    assert len(list_tickets(connection, status=None)) == 2


def test_list_tickets_stops_at_the_limit(connection, student_id):
    for i in range(5):
        insert_ticket(connection, student_id, f"Ticket {i}")
    assert len(list_tickets(connection, limit=3)) == 3


def test_get_ticket_status_counts_counts_each_status(connection, student_id, ticket_id):
    insert_ticket(connection, student_id, "Deuxième")
    update_status(connection, insert_ticket(connection, student_id, "Résolu"), "resolved")
    summary = connection.execute(load_query("tickets/get_ticket_status_counts")).fetchone()
    assert (summary["active_count"], summary["resolved_count"]) == (2, 1)


def test_get_ticket_status_counts_returns_zero_without_ticket(connection):
    summary = connection.execute(load_query("tickets/get_ticket_status_counts")).fetchone()
    assert (summary["active_count"], summary["resolved_count"]) == (0, 0)


def test_update_ticket_status_to_resolved_fills_resolved_at(connection, ticket_id):
    assert update_status(connection, ticket_id, "resolved") == 1
    ticket = get_ticket(connection, ticket_id)
    assert (ticket["status"], ticket["resolved_at"] is not None) == ("resolved", True)


def test_update_ticket_status_reopening_clears_resolved_at(connection, ticket_id):
    update_status(connection, ticket_id, "resolved")
    assert update_status(connection, ticket_id, "active") == 1
    ticket = get_ticket(connection, ticket_id)
    assert (ticket["status"], ticket["resolved_at"]) == ("active", None)


def test_update_ticket_status_keeps_the_first_resolution_date(connection, ticket_id):
    update_status(connection, ticket_id, "resolved")
    connection.execute("UPDATE tickets SET resolved_at = '2026-10-20 10:00:00' WHERE id = ?", (ticket_id,))
    assert update_status(connection, ticket_id, "resolved") == 0
    assert get_ticket(connection, ticket_id)["resolved_at"] == "2026-10-20 10:00:00"


def test_update_ticket_status_refuses_an_unknown_status(connection, ticket_id):
    with pytest.raises(sqlite3.IntegrityError):
        update_status(connection, ticket_id, "closed")


def get_public_id(connection, user_id):
    return connection.execute("SELECT public_id FROM users WHERE id = ?", (user_id,)).fetchone()[0]


def test_get_ticket_returns_the_public_id_of_its_student(connection, student_id, ticket_id):
    assert get_ticket(connection, ticket_id)["user_public_id"] == get_public_id(connection, student_id)


def test_list_tickets_returns_the_public_id_of_each_student(connection, student_id, ticket_id):
    assert [row["user_public_id"] for row in list_tickets(connection)] == [get_public_id(connection, student_id)]


def test_list_ticket_messages_returns_the_public_id_of_each_author(connection, student_id, admin_id, ticket_id):
    insert_message(connection, ticket_id, student_id)
    insert_message(connection, ticket_id, admin_id)
    rows = list_messages(connection, ticket_id)
    assert [row["author_public_id"] for row in rows] == [get_public_id(connection, student_id), get_public_id(connection, admin_id)]


def get_own_ticket(connection, ticket_id, user_id):
    return connection.execute(load_query("tickets/get_ticket_by_id_and_user"), {"id": ticket_id, "user_id": user_id}).fetchone()


def list_own_messages(connection, ticket_id, user_id):
    params = {"ticket_id": ticket_id, "user_id": user_id}
    return connection.execute(load_query("tickets/list_ticket_messages_by_ticket_and_user"), params).fetchall()


def test_get_ticket_by_id_and_user_returns_the_ticket_of_its_student(connection):
    student_id = insert_user(connection, "student@epitech.eu")
    ticket_id = insert_ticket(connection, student_id)
    ticket = get_own_ticket(connection, ticket_id, student_id)
    assert (ticket["ticket_number"], ticket["subject"], ticket["status"]) == ("TK-001", "Accès au cours", "active")


def test_get_ticket_by_id_and_user_hides_the_ticket_of_another_student(connection):
    ticket_id = insert_ticket(connection, insert_user(connection, "student@epitech.eu"))
    assert get_own_ticket(connection, ticket_id, insert_user(connection, "other@epitech.eu")) is None


def test_list_ticket_messages_by_ticket_and_user_lists_the_messages_of_its_student(connection):
    student_id = insert_user(connection, "student@epitech.eu")
    admin_id = insert_user(connection, "admin@epitech.eu", level=STAFF_LEVEL)
    ticket_id = insert_ticket(connection, student_id)
    insert_message(connection, ticket_id, student_id, "Bonjour")
    insert_message(connection, ticket_id, admin_id, "Réponse")
    rows = list_own_messages(connection, ticket_id, student_id)
    assert [(row["message"], row["author_level"]) for row in rows] == [("Bonjour", 0), ("Réponse", STAFF_LEVEL)]


def test_list_ticket_messages_by_ticket_and_user_hides_the_messages_of_another_student(connection):
    student_id = insert_user(connection, "student@epitech.eu")
    ticket_id = insert_ticket(connection, student_id)
    insert_message(connection, ticket_id, student_id)
    assert list_own_messages(connection, ticket_id, insert_user(connection, "other@epitech.eu")) == []


def restore(connection, ticket_id):
    return connection.execute(
        load_query("tickets/update_ticket_restored_from_archive"), {"id": ticket_id}
    ).rowcount


def test_restore_ticket_only_unarchives_an_archived_resolved_ticket(connection):
    student_id = insert_user(connection, "restore@epitech.eu")
    ticket_id = insert_ticket(connection, student_id)
    assert restore(connection, ticket_id) == 0
    connection.execute(
        "UPDATE tickets SET status = 'resolved', resolved_at = '2026-11-20 10:00:00',"
        " archived_at = '2026-11-21 10:00:00' WHERE id = ?",
        (ticket_id,),
    )
    other_id = insert_ticket(connection, student_id)
    connection.execute(
        "UPDATE tickets SET status = 'resolved', resolved_at = '2026-11-19 10:00:00',"
        " archived_at = '2026-11-21 10:00:00' WHERE id = ?",
        (other_id,),
    )

    assert restore(connection, ticket_id) == 1
    assert restore(connection, ticket_id) == 0
    rows = connection.execute(
        "SELECT id, status, resolved_at, archived_at FROM tickets ORDER BY id"
    ).fetchall()
    assert [tuple(row) for row in rows] == [
        (ticket_id, "resolved", "2026-11-20 10:00:00", None),
        (other_id, "resolved", "2026-11-19 10:00:00", "2026-11-21 10:00:00"),
    ]


def admin_tickets(connection, status="all", search=None):
    params = {"status": status, "search": search}
    return connection.execute(load_query("tickets/list_admin_tickets"), params).fetchall()


def admin_counts(connection, search=None):
    return tuple(connection.execute(load_query("tickets/get_admin_ticket_status_counts"), {"search": search}).fetchone())


@pytest.fixture
def admin_book(connection, student_id):
    # trois tickets : un actif de Lucas Martin, un résolu et un archivé de Zoé Durand
    zoe_id = insert_user(connection, "zoe@epitech.eu", first_name="Zoé", last_name="Durand")
    active_id = insert_ticket(connection, student_id, "Accès au cours")
    resolved_id = insert_ticket(connection, zoe_id, "Facture 50% erronée")
    archived_id = insert_ticket(connection, zoe_id, "Certificat manquant")
    for ticket_id in (resolved_id, archived_id):
        update_status(connection, ticket_id, "resolved")
    connection.execute(load_query("tickets/archive_ticket"), {"id": archived_id})
    return {"active": active_id, "resolved": resolved_id, "archived": archived_id}


def test_list_admin_tickets_filters_by_status_and_gives_the_reference(connection, admin_book):
    by_status = {status: [row["id"] for row in admin_tickets(connection, status)] for status in ("active", "resolved", "archived", "all")}

    assert by_status["active"] == [admin_book["active"]]
    assert by_status["resolved"] == [admin_book["resolved"]]
    assert by_status["archived"] == [admin_book["archived"]]
    assert sorted(by_status["all"]) == sorted(admin_book.values())
    assert admin_tickets(connection, "active")[0]["ticket_number"] == f"TK-{admin_book['active']:03d}"


@pytest.mark.parametrize(
    ("search", "expected"),
    [
        (None, {"active", "resolved", "archived"}),
        ("%cours%", {"active"}),
        ("%CERTIFICAT%", {"archived"}),
        ("%durand%", {"resolved", "archived"}),
        ("%Zoé Durand%", {"resolved", "archived"}),
        ("%Durand Zoé%", {"resolved", "archived"}),
        ("%lucas martin%", {"active"}),
        ("%TK-00{active}%", {"active"}),
        ("%tk-00{resolved}%", {"resolved"}),
        ("%50\\%%", {"resolved"}),
        ("%\\_%", set()),
        ("%zzz%", set()),
    ],
)
def test_list_admin_tickets_searches_reference_subject_and_requester(connection, admin_book, search, expected):
    pattern = search.format(**admin_book) if search else None

    found = {row["id"] for row in admin_tickets(connection, "all", pattern)}

    assert found == {admin_book[key] for key in expected}


def test_list_admin_tickets_combines_the_search_with_each_status(connection, admin_book):
    assert [row["id"] for row in admin_tickets(connection, "active", "%durand%")] == []
    assert [row["id"] for row in admin_tickets(connection, "resolved", "%durand%")] == [admin_book["resolved"]]
    assert [row["id"] for row in admin_tickets(connection, "archived", "%durand%")] == [admin_book["archived"]]


def test_admin_ticket_counters_count_what_the_search_finds_and_are_never_null(connection, admin_book):
    assert admin_counts(connection) == (3, 1, 1, 1)
    assert admin_counts(connection, "%durand%") == (2, 0, 1, 1)
    assert admin_counts(connection, "%cours%") == (1, 1, 0, 0)
    assert admin_counts(connection, "%zzz%") == (0, 0, 0, 0)
