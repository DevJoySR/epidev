"""Vérifie les requêtes SQL du domaine login_throttle (limiteur de la connexion) sur une base temporaire."""

from contextlib import closing

import pytest

from common.data_query import load_query
from common.database import get_connection

PAIR = {"source_key": "cle-source-a", "account_key": "cle-compte-a"}


@pytest.fixture
def connection(tmp_path):
    with closing(get_connection(tmp_path / "test.db")) as connection:
        connection.executescript(load_query("schema/create_tables"))
        yield connection


def insert_failure(connection, failed_at, source_key="cle-source-a", account_key="cle-compte-a"):
    return connection.execute(
        load_query("login_throttle/insert_login_failure"),
        {"source_key": source_key, "account_key": account_key, "failed_at": failed_at},
    ).lastrowid


def times(connection, query, since=0, limit=10, **keys):
    rows = connection.execute(
        load_query(f"login_throttle/{query}"), {**PAIR, **keys, "since": since, "limit": limit}
    ).fetchall()
    return [row["failed_at"] for row in rows]


def remaining(connection):
    return [row["failed_at"] for row in connection.execute("SELECT failed_at FROM login_failures ORDER BY failed_at")]


def test_failure_times_of_a_pair_are_listed_newest_first_and_limited(connection):
    for failed_at in (100, 300, 200, 400):
        insert_failure(connection, failed_at)
    insert_failure(connection, 500, account_key="autre-compte")
    assert times(connection, "list_login_failure_times_by_source_and_account", limit=3) == [400, 300, 200]


def test_failure_times_only_count_those_after_since(connection):
    for failed_at in (100, 200, 300):
        insert_failure(connection, failed_at)
    # « après » :since, strictement
    assert times(connection, "list_login_failure_times_by_source_and_account", since=200) == [300]


def test_failure_times_by_source_cover_every_account_of_the_source(connection):
    insert_failure(connection, 100)
    insert_failure(connection, 200, account_key="autre-compte")
    insert_failure(connection, 300, source_key="autre-source")
    assert times(connection, "list_login_failure_times_by_source") == [200, 100]


def test_failure_times_by_account_cover_every_source_of_the_account(connection):
    insert_failure(connection, 100)
    insert_failure(connection, 200, source_key="autre-source")
    insert_failure(connection, 300, account_key="autre-compte")
    assert times(connection, "list_login_failure_times_by_account") == [200, 100]


def test_expired_and_far_future_failures_are_deleted(connection):
    for failed_at in (100, 200, 300, 1000):
        insert_failure(connection, failed_at)
    connection.execute(
        load_query("login_throttle/delete_expired_login_failures"), {"cutoff": 200, "latest": 999}
    )
    assert remaining(connection) == [300]


def test_one_failure_is_deleted_by_its_id(connection):
    kept = insert_failure(connection, 100)
    removed = insert_failure(connection, 200)
    connection.execute(load_query("login_throttle/delete_login_failure_by_id"), {"id": removed})
    assert [row["id"] for row in connection.execute("SELECT id FROM login_failures")] == [kept]


def test_failures_of_a_pair_are_deleted_without_touching_the_others(connection):
    insert_failure(connection, 100)
    insert_failure(connection, 200, source_key="autre-source")
    insert_failure(connection, 300, account_key="autre-compte")
    connection.execute(load_query("login_throttle/delete_login_failures_by_source_and_account"), PAIR)
    assert remaining(connection) == [200, 300]


def test_keys_are_treated_as_plain_text(connection):
    insert_failure(connection, 100, source_key="x' OR '1'='1")
    assert times(connection, "list_login_failure_times_by_source") == []


def test_schema_upgrade_adds_the_table_to_an_existing_database(tmp_path):
    # une base créée avant le limiteur reçoit sa table par init-db, sans
    # perdre ses données
    with closing(get_connection(tmp_path / "old.db")) as connection:
        connection.executescript(load_query("schema/create_tables"))
        connection.executescript("DROP TABLE login_failures;")
        connection.execute(
            load_query("users/insert_user"),
            {"email": "a@b.eu", "first_name": "A", "last_name": "B", "password_hash": "h", "level": 0, "group_id": None},
        )
        connection.commit()
        connection.executescript(load_query("schema/create_tables"))
        assert insert_failure(connection, 100) == 1
        assert connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
