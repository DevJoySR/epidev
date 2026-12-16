"""Vérifie les requêtes SQL du domaine users sur une base temporaire."""

import re
import sqlite3
from contextlib import closing

import pytest

from common.data_query import load_query
from common.database import get_connection

LUCAS = {
    "email": "lucas@epitech.eu",
    "first_name": "Lucas",
    "last_name": "Martin",
    "password_hash": "hash-lucas",
    "level": 0,
    "group_id": None,
}


@pytest.fixture
def connection(tmp_path):
    with closing(get_connection(tmp_path / "test.db")) as connection:
        connection.executescript(load_query("schema/create_tables"))
        yield connection


def insert_user(connection, **changes):
    params = {**LUCAS, **changes}
    return connection.execute(load_query("users/insert_user"), params).lastrowid


def test_insert_user_returns_new_id_and_defaults(connection):
    user_id = insert_user(connection)
    user = connection.execute(load_query("users/get_user_by_id"), {"id": user_id}).fetchone()
    assert user["email"] == "lucas@epitech.eu"
    assert user["level"] == 0
    assert user["must_change_password"] == 1


def test_insert_user_rejects_duplicate_email(connection):
    insert_user(connection)
    with pytest.raises(sqlite3.IntegrityError):
        insert_user(connection)


def test_get_user_with_password_hash_by_email_returns_the_hash(connection):
    insert_user(connection)
    user = connection.execute(
        load_query("users/get_user_with_password_hash_by_email"), {"email": "lucas@epitech.eu"}
    ).fetchone()
    assert user["password_hash"] == "hash-lucas"


def test_get_user_with_password_hash_by_email_unknown_returns_none(connection):
    user = connection.execute(
        load_query("users/get_user_with_password_hash_by_email"), {"email": "nobody@epitech.eu"}
    ).fetchone()
    assert user is None


def test_get_user_with_password_hash_by_email_is_safe_against_sql_injection(connection):
    insert_user(connection)
    user = connection.execute(
        load_query("users/get_user_with_password_hash_by_email"), {"email": "' OR '1'='1"}
    ).fetchone()
    assert user is None


def test_get_user_by_id_does_not_expose_password_hash(connection):
    user_id = insert_user(connection)
    user = connection.execute(load_query("users/get_user_by_id"), {"id": user_id}).fetchone()
    assert "password_hash" not in user.keys()


def test_get_user_by_email_finds_the_account_whatever_the_case(connection):
    user_id = insert_user(connection)
    user = connection.execute(load_query("users/get_user_by_email"), {"email": "LUCAS@Epitech.EU"}).fetchone()
    assert tuple(user) == (user_id,)


def test_get_user_by_email_returns_none_for_an_unknown_or_injected_email(connection):
    insert_user(connection)
    for email in ("nobody@epitech.eu", "' OR '1'='1"):
        assert connection.execute(load_query("users/get_user_by_email"), {"email": email}).fetchone() is None


def test_update_user_password_clears_must_change_password(connection):
    user_id = insert_user(connection)
    connection.execute(load_query("users/update_user_password"), {"id": user_id, "password_hash": "new-hash"})
    user = connection.execute(
        load_query("users/get_user_with_password_hash_by_email"), {"email": "lucas@epitech.eu"}
    ).fetchone()
    assert user["password_hash"] == "new-hash"
    assert user["must_change_password"] == 0


def test_update_user_temporary_password_forces_a_password_change(connection):
    user_id = insert_user(connection)
    connection.execute(load_query("users/update_user_password"), {"id": user_id, "password_hash": "chosen-hash"})
    connection.execute(
        load_query("users/update_user_temporary_password"), {"id": user_id, "password_hash": "temporary-hash"}
    )
    user = connection.execute(
        load_query("users/get_user_with_password_hash_by_email"), {"email": "lucas@epitech.eu"}
    ).fetchone()
    assert user["password_hash"] == "temporary-hash"
    assert user["must_change_password"] == 1


def test_get_user_with_password_hash_by_id_returns_hash_and_flag_only(connection):
    user_id = insert_user(connection)
    other_id = insert_user(connection, email="autre@epitech.eu", password_hash="hash-autre")
    user = connection.execute(load_query("users/get_user_with_password_hash_by_id"), {"id": user_id}).fetchone()
    assert dict(user) == {"id": user_id, "password_hash": "hash-lucas", "must_change_password": 1}
    other = connection.execute(load_query("users/get_user_with_password_hash_by_id"), {"id": other_id}).fetchone()
    assert other["password_hash"] == "hash-autre"


def test_get_user_with_password_hash_by_id_unknown_or_injected_returns_none(connection):
    insert_user(connection)
    for user_id in (999, "1 OR 1=1"):
        assert connection.execute(load_query("users/get_user_with_password_hash_by_id"), {"id": user_id}).fetchone() is None


def test_get_user_and_password_hash_by_id_returns_the_profile_and_the_hash(connection):
    user_id = insert_user(connection)
    insert_user(connection, email="autre@epitech.eu", password_hash="hash-autre")
    user = connection.execute(load_query("users/get_user_and_password_hash_by_id"), {"id": user_id}).fetchone()
    assert set(user.keys()) == {
        "id", "public_id", "email", "first_name", "last_name", "level", "group_id",
        "must_change_password", "password_hash",
    }
    assert (user["email"], user["password_hash"], user["level"]) == ("lucas@epitech.eu", "hash-lucas", 0)
    for unknown in (999, "1 OR 1=1"):
        assert connection.execute(load_query("users/get_user_and_password_hash_by_id"), {"id": unknown}).fetchone() is None


def test_update_user_first_password_replaces_the_hash_and_clears_the_flag_together(connection):
    user_id = insert_user(connection)
    cursor = connection.execute(
        load_query("users/update_user_first_password"),
        {"id": user_id, "password_hash": "chosen-hash", "expected_password_hash": "hash-lucas"},
    )
    user = connection.execute(load_query("users/get_user_with_password_hash_by_id"), {"id": user_id}).fetchone()
    assert cursor.rowcount == 1
    assert (user["password_hash"], user["must_change_password"]) == ("chosen-hash", 0)


def test_update_user_first_password_leaves_the_other_users_alone(connection):
    user_id = insert_user(connection)
    other_id = insert_user(connection, email="autre@epitech.eu", password_hash="hash-autre")
    connection.execute(
        load_query("users/update_user_first_password"),
        {"id": user_id, "password_hash": "chosen-hash", "expected_password_hash": "hash-lucas"},
    )
    other = connection.execute(load_query("users/get_user_with_password_hash_by_id"), {"id": other_id}).fetchone()
    assert (other["password_hash"], other["must_change_password"]) == ("hash-autre", 1)


def test_update_user_first_password_does_nothing_once_the_flag_is_cleared(connection):
    user_id = insert_user(connection)
    connection.execute(load_query("users/update_user_password"), {"id": user_id, "password_hash": "chosen-hash"})
    cursor = connection.execute(
        load_query("users/update_user_first_password"),
        {"id": user_id, "password_hash": "other-hash", "expected_password_hash": "chosen-hash"},
    )
    user = connection.execute(load_query("users/get_user_with_password_hash_by_id"), {"id": user_id}).fetchone()
    assert cursor.rowcount == 0
    assert user["password_hash"] == "chosen-hash"


def test_update_user_first_password_does_nothing_if_the_hash_changed_since_it_was_read(connection):
    user_id = insert_user(connection)
    cursor = connection.execute(
        load_query("users/update_user_first_password"),
        {"id": user_id, "password_hash": "chosen-hash", "expected_password_hash": "hash-lu-avant"},
    )
    user = connection.execute(load_query("users/get_user_with_password_hash_by_id"), {"id": user_id}).fetchone()
    assert cursor.rowcount == 0
    assert (user["password_hash"], user["must_change_password"]) == ("hash-lucas", 1)


def test_list_users_includes_group_name_and_sorts_by_name(connection):
    connection.execute("INSERT INTO user_groups (name) VALUES ('Promo A')")
    insert_user(connection, email="zoe@epitech.eu", first_name="Zoé", last_name="Bernard", group_id=1)
    insert_user(connection, email="adam@epitech.eu", first_name="Adam", last_name="Aubert", level=1)
    rows = connection.execute(load_query("users/list_users"), {"search": None}).fetchall()
    assert [row["last_name"] for row in rows] == ["Aubert", "Bernard"]
    assert rows[0]["group_name"] is None
    assert rows[1]["group_name"] == "Promo A"


def insert_group(connection, name):
    return connection.execute(load_query("groups/insert_group"), {"name": name}).lastrowid


def update_group(connection, user_id, group_id):
    params = {"id": user_id, "group_id": group_id}
    return connection.execute(load_query("users/update_user_group"), params).rowcount


def get_group_id(connection, user_id):
    return connection.execute(load_query("users/get_user_by_id"), {"id": user_id}).fetchone()["group_id"]


def test_list_teachers_only_lists_teachers_with_their_group_count_sorted_by_name(connection):
    group_a = insert_group(connection, "Promo A")
    group_b = insert_group(connection, "Promo B")
    insert_user(connection, email="student@epitech.eu", group_id=group_a)
    insert_user(connection, email="admin@epitech.eu", level=2)
    zola_id = insert_user(connection, email="zola@epitech.eu", last_name="Zola", level=1)
    insert_user(connection, email="aubert@epitech.eu", last_name="Aubert", level=1)
    for group_id in (group_a, group_b):
        connection.execute(load_query("groups/insert_teacher_group"), {"user_id": zola_id, "group_id": group_id})
    rows = connection.execute(load_query("users/list_teachers")).fetchall()
    assert [(row["last_name"], row["group_count"]) for row in rows] == [("Aubert", 0), ("Zola", 2)]


def test_update_user_group_moves_a_student_to_another_group(connection):
    new_group_id = insert_group(connection, "Promo B")
    student_id = insert_user(connection, group_id=insert_group(connection, "Promo A"))
    assert update_group(connection, student_id, new_group_id) == 1
    assert get_group_id(connection, student_id) == new_group_id


def test_update_user_group_does_nothing_for_a_teacher(connection):
    teacher_id = insert_user(connection, level=1)
    assert update_group(connection, teacher_id, insert_group(connection, "Promo A")) == 0
    assert get_group_id(connection, teacher_id) is None


def test_update_user_group_refuses_a_null_group(connection):
    group_id = insert_group(connection, "Promo A")
    student_id = insert_user(connection, group_id=group_id)
    assert update_group(connection, student_id, None) == 0
    assert get_group_id(connection, student_id) == group_id


def test_update_user_group_refuses_an_unknown_group(connection):
    student_id = insert_user(connection, group_id=insert_group(connection, "Promo A"))
    with pytest.raises(sqlite3.IntegrityError):
        update_group(connection, student_id, 999)


def list_users(connection, search=None):
    return connection.execute(load_query("users/list_users"), {"search": search}).fetchall()


@pytest.mark.parametrize("search", ["luc", "MART", "lucas@", "promo a"])
def test_list_users_search_matches_first_name_last_name_email_or_group(connection, search):
    insert_user(connection, group_id=insert_group(connection, "Promo A"))
    insert_user(connection, email="zoe@epitech.eu", first_name="Zoé", last_name="Bernard", level=1)
    assert [row["email"] for row in list_users(connection, search)] == ["lucas@epitech.eu"]


def test_list_users_without_search_returns_every_user(connection):
    insert_user(connection)
    insert_user(connection, email="zoe@epitech.eu", first_name="Zoé", last_name="Bernard")
    assert len(list_users(connection)) == 2


def test_list_users_returns_must_change_password(connection):
    user_id = insert_user(connection)
    connection.execute(load_query("users/update_user_password"), {"id": user_id, "password_hash": "chosen-hash"})
    insert_user(connection, email="zoe@epitech.eu", first_name="Zoé", last_name="Bernard")
    rows = list_users(connection)
    assert [(row["email"], row["must_change_password"]) for row in rows] == [
        ("zoe@epitech.eu", 1), ("lucas@epitech.eu", 0)
    ]


def test_list_users_search_is_treated_as_text(connection):
    insert_user(connection)
    assert list_users(connection, "' OR '1'='1") == []


PUBLIC_ID_PATTERN = re.compile(r"[0-9a-f]{32}")


def get_public_id(connection, user_id):
    return connection.execute(load_query("users/get_user_by_id"), {"id": user_id}).fetchone()["public_id"]


def get_user_by_public_id(connection, public_id):
    return connection.execute(load_query("users/get_user_by_public_id"), {"public_id": public_id}).fetchone()


def test_insert_user_generates_a_32_character_hexadecimal_public_id(connection):
    assert PUBLIC_ID_PATTERN.fullmatch(get_public_id(connection, insert_user(connection)))


def test_two_users_get_different_public_ids(connection):
    first_public_id = get_public_id(connection, insert_user(connection))
    second_public_id = get_public_id(connection, insert_user(connection, email="emma@epitech.eu"))
    assert first_public_id != second_public_id


def test_get_user_by_public_id_returns_the_user(connection):
    insert_user(connection, email="emma@epitech.eu", first_name="Emma")
    user_id = insert_user(connection)
    user = get_user_by_public_id(connection, get_public_id(connection, user_id))
    assert (user["id"], user["email"]) == (user_id, "lucas@epitech.eu")


def test_get_user_by_public_id_returns_none_for_an_unknown_public_id(connection):
    insert_user(connection)
    assert get_user_by_public_id(connection, "0" * 32) is None


def test_get_user_by_public_id_does_not_expose_password_hash(connection):
    user = get_user_by_public_id(connection, get_public_id(connection, insert_user(connection)))
    assert "password_hash" not in user.keys()


def test_list_users_returns_public_id(connection):
    user_id = insert_user(connection)
    [row] = list_users(connection)
    assert row["public_id"] == get_public_id(connection, user_id)


def test_list_teachers_returns_public_id(connection):
    teacher_id = insert_user(connection, level=1)
    [row] = connection.execute(load_query("users/list_teachers")).fetchall()
    assert row["public_id"] == get_public_id(connection, teacher_id)
