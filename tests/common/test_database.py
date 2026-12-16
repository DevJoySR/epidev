"""Vérifie les connexions SQLite et la création du schéma de la base."""
import inspect
import logging
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest

from common.data_query import load_query
from common.database import DEFAULT_DB_FILE, create_schema, get_connection

LOGGER_NAME = "common.database"
EXPECTED_TABLES = {
    "user_groups", "users", "teacher_groups", "courses", "group_courses",
    "lessons", "quizzes", "course_steps", "course_assets", "questions", "options", "lesson_completions",
    "attempts", "attempt_answers", "certificates", "tickets",
    "ticket_messages", "notifications", "login_failures",
}
LIST_TABLES_SQL = (
    "SELECT name FROM sqlite_master "
    "WHERE type = 'table' AND name != 'sqlite_sequence'"
)
INVALID_SCHEMA_SQL = "CREATE TABLE ;"
INSERT_GROUP_SQL = "INSERT INTO user_groups (name) VALUES ('Web A')"
SELECT_GROUP_NAMES_SQL = "SELECT name FROM user_groups"
CREATE_USERS_SQL = "CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT)"
INSERT_USER_SQL = "INSERT INTO users (email) VALUES ('emma@epidev.fr')"
SELECT_USER_SQL = "SELECT id, email FROM users"
COUNT_USERS_SQL = "SELECT COUNT(*) FROM users"
CREATE_PARENT_SQL = "CREATE TABLE parent (id INTEGER PRIMARY KEY)"
CREATE_CHILD_SQL = (
    "CREATE TABLE child ("
    "id INTEGER PRIMARY KEY, parent_id INTEGER REFERENCES parent(id))"
)
INSERT_ORPHAN_SQL = "INSERT INTO child (parent_id) VALUES (999)"


@pytest.fixture
def db_file(tmp_path: Path) -> Path:
    return tmp_path / "epidev.db"


@pytest.fixture
def connection(db_file: Path) -> Iterator[sqlite3.Connection]:
    opened_connection = get_connection(db_file)
    yield opened_connection
    opened_connection.close()


@pytest.fixture
def db_file_with_linked_tables(db_file: Path) -> Path:
    # Tables créées avec `sqlite3` directement : seul `get_connection` doit
    # activer les clés étrangères dans les tests qui l'utilisent.
    with closing(sqlite3.connect(db_file)) as plain_connection:
        plain_connection.execute(CREATE_PARENT_SQL)
        plain_connection.execute(CREATE_CHILD_SQL)
        plain_connection.commit()
    return db_file


def messages_at_level(
    caplog: pytest.LogCaptureFixture, level: int
) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == LOGGER_NAME and record.levelno == level
    ]


def test_default_db_file_is_epidev_db_at_repository_root() -> None:
    default_value = inspect.signature(get_connection).parameters[
        "db_file"
    ].default

    assert default_value == DEFAULT_DB_FILE
    assert DEFAULT_DB_FILE.name == "epidev.db"
    assert (DEFAULT_DB_FILE.parent / "src" / "common").is_dir()


def test_get_connection_creates_empty_database_file(db_file: Path) -> None:
    assert not db_file.exists()

    with closing(get_connection(db_file)):
        assert db_file.is_file()
        assert db_file.stat().st_size == 0


def test_get_connection_creates_only_the_database_file(
    tmp_path: Path, db_file: Path, connection: sqlite3.Connection
) -> None:
    assert list(tmp_path.iterdir()) == [db_file]


def test_get_connection_returns_open_sqlite_connection(
    connection: sqlite3.Connection,
) -> None:
    assert isinstance(connection, sqlite3.Connection)
    assert connection.execute("SELECT 1").fetchone()[0] == 1


def test_get_connection_reads_rows_by_column_name(
    connection: sqlite3.Connection,
) -> None:
    connection.execute(CREATE_USERS_SQL)
    connection.execute(INSERT_USER_SQL)

    row = connection.execute(SELECT_USER_SQL).fetchone()

    assert row["email"] == "emma@epidev.fr"
    assert dict(row) == {"id": 1, "email": "emma@epidev.fr"}


def test_get_connection_enables_foreign_keys(
    connection: sqlite3.Connection,
) -> None:
    assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_get_connection_rejects_row_with_missing_parent(
    db_file_with_linked_tables: Path,
) -> None:
    with closing(get_connection(db_file_with_linked_tables)) as connection:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(INSERT_ORPHAN_SQL)


def test_get_connection_enables_foreign_keys_on_every_connection(
    db_file: Path,
) -> None:
    with closing(get_connection(db_file)) as first_connection:
        first_value = first_connection.execute("PRAGMA foreign_keys")
        first_enabled = first_value.fetchone()[0]
    with closing(get_connection(db_file)) as second_connection:
        second_value = second_connection.execute("PRAGMA foreign_keys")
        second_enabled = second_value.fetchone()[0]

    assert (first_enabled, second_enabled) == (1, 1)


def test_get_connection_keeps_data_of_existing_database(
    db_file: Path,
) -> None:
    with closing(get_connection(db_file)) as first_connection:
        first_connection.execute(CREATE_USERS_SQL)
        first_connection.execute(INSERT_USER_SQL)
        first_connection.commit()

    with closing(get_connection(db_file)) as second_connection:
        user_count = second_connection.execute(COUNT_USERS_SQL).fetchone()[0]

    assert user_count == 1


def test_get_connection_does_not_create_missing_parent_folder(
    tmp_path: Path,
) -> None:
    db_file_in_missing_folder = tmp_path / "missing" / "epidev.db"

    with pytest.raises(sqlite3.OperationalError):
        get_connection(db_file_in_missing_folder)

    assert not db_file_in_missing_folder.parent.exists()


def test_get_connection_raises_operational_error_when_path_is_a_folder(
    tmp_path: Path,
) -> None:
    with pytest.raises(sqlite3.OperationalError):
        get_connection(tmp_path)


def test_get_connection_logs_debug_with_path_on_success(
    db_file: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        get_connection(db_file).close()

    debug_messages = messages_at_level(caplog, logging.DEBUG)
    assert any(str(db_file) in message for message in debug_messages)
    assert messages_at_level(caplog, logging.ERROR) == []


def test_get_connection_logs_error_with_path_on_failure(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME), pytest.raises(
        sqlite3.OperationalError
    ):
        get_connection(tmp_path)

    error_messages = messages_at_level(caplog, logging.ERROR)
    assert len(error_messages) == 1
    assert "Failed to open database" in error_messages[0]
    assert str(tmp_path) in error_messages[0]
    assert messages_at_level(caplog, logging.DEBUG) == []


class UnconfigurableConnection:
    """Fausse connexion dont la configuration échoue (`PRAGMA` refusé)."""

    row_factory = None

    def __init__(self) -> None:
        self.closed = False

    def execute(self, sql: str) -> None:
        raise sqlite3.OperationalError("configuration refused")

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def unconfigurable_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> UnconfigurableConnection:
    fake_connection = UnconfigurableConnection()
    monkeypatch.setattr(
        "common.database.sqlite3.connect", lambda path: fake_connection
    )
    return fake_connection


def test_get_connection_closes_the_connection_when_configuration_fails(
    db_file: Path, unconfigurable_connection: UnconfigurableConnection
) -> None:
    with pytest.raises(sqlite3.OperationalError):
        get_connection(db_file)

    assert unconfigurable_connection.closed


def test_get_connection_logs_error_with_path_when_configuration_fails(
    db_file: Path,
    unconfigurable_connection: UnconfigurableConnection,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME), pytest.raises(
        sqlite3.OperationalError
    ):
        get_connection(db_file)

    error_messages = messages_at_level(caplog, logging.ERROR)
    assert len(error_messages) == 1
    assert "Failed to configure database" in error_messages[0]
    assert str(db_file) in error_messages[0]
    assert "configuration refused" in error_messages[0]
    assert messages_at_level(caplog, logging.DEBUG) == []


def table_names(db_file: Path) -> set[str]:
    with closing(get_connection(db_file)) as opened_connection:
        rows = opened_connection.execute(LIST_TABLES_SQL).fetchall()
    return {row["name"] for row in rows}


def test_create_schema_default_db_file_is_the_project_database() -> None:
    default_value = inspect.signature(create_schema).parameters[
        "db_file"
    ].default

    assert default_value == DEFAULT_DB_FILE


def test_create_schema_creates_the_nineteen_tables(db_file: Path) -> None:
    create_schema(db_file)

    assert table_names(db_file) == EXPECTED_TABLES


def test_create_schema_uses_the_given_database_file(
    tmp_path: Path, db_file: Path
) -> None:
    create_schema(db_file)

    assert list(tmp_path.iterdir()) == [db_file]


def test_create_schema_can_be_run_twice(db_file: Path) -> None:
    create_schema(db_file)
    create_schema(db_file)

    assert table_names(db_file) == EXPECTED_TABLES


def test_create_schema_keeps_existing_data(db_file: Path) -> None:
    create_schema(db_file)
    with closing(get_connection(db_file)) as opened_connection:
        opened_connection.execute(INSERT_GROUP_SQL)
        opened_connection.commit()

    create_schema(db_file)

    with closing(get_connection(db_file)) as opened_connection:
        rows = opened_connection.execute(SELECT_GROUP_NAMES_SQL).fetchall()
    assert [row["name"] for row in rows] == ["Web A"]


def test_create_schema_migrates_existing_ticket_table(
    db_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    schema_with_old_ticket_table = load_query(
        "schema/create_tables"
    ).replace("    archived_at TEXT,\n", "")
    monkeypatch.setattr(
        "common.database.load_query",
        lambda name: (
            schema_with_old_ticket_table
            if name == "schema/create_tables"
            else load_query(name)
        ),
    )
    monkeypatch.setattr(
        "common.database._ensure_ticket_archive_column",
        lambda connection: None,
    )
    create_schema(db_file)
    with closing(get_connection(db_file)) as opened_connection:
        opened_connection.execute(
            "INSERT INTO user_groups (name) VALUES ('Groupe conservé')"
        )
        opened_connection.commit()

    monkeypatch.undo()
    create_schema(db_file)

    with closing(get_connection(db_file)) as opened_connection:
        ticket_columns = {
            row["name"]
            for row in opened_connection.execute("PRAGMA table_info(tickets)")
        }
        groups = opened_connection.execute(
            "SELECT name FROM user_groups"
        ).fetchall()

    assert "archived_at" in ticket_columns
    assert [row["name"] for row in groups] == ["Groupe conservé"]


def test_ticket_migration_keeps_tickets_and_messages_and_allows_archiving(
    db_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # base créée avant US27 (sans archived_at), avec un ticket résolu et
    # son message : la migration les garde, puis l'archivage fonctionne
    old_schema = load_query("schema/create_tables").replace(
        "    archived_at TEXT,\n", ""
    )
    monkeypatch.setattr(
        "common.database.load_query",
        lambda name: (
            old_schema if name == "schema/create_tables" else load_query(name)
        ),
    )
    monkeypatch.setattr(
        "common.database._ensure_ticket_archive_column",
        lambda connection: None,
    )
    create_schema(db_file)
    with closing(get_connection(db_file)) as connection, connection:
        connection.execute(
            "INSERT INTO users (email, first_name, last_name, password_hash,"
            " level) VALUES ('eleve@epidev.fr', 'Emma', 'Martin', 'x', 0)"
        )
        connection.execute(
            "INSERT INTO tickets (user_id, subject, category, status,"
            " resolved_at) VALUES (1, 'Leçon', 'cours', 'resolved',"
            " CURRENT_TIMESTAMP)"
        )
        connection.execute(
            "INSERT INTO ticket_messages (ticket_id, author_id, message)"
            " VALUES (1, 1, 'Historique')"
        )

    monkeypatch.undo()
    create_schema(db_file)
    create_schema(db_file)
    with closing(get_connection(db_file)) as connection, connection:
        before = connection.execute(
            "SELECT subject, status, archived_at FROM tickets"
        ).fetchall()
        archived = connection.execute(
            load_query("tickets/archive_ticket"), {"id": 1}
        ).rowcount
        after = connection.execute(
            "SELECT archived_at IS NOT NULL FROM tickets"
        ).fetchone()[0]
        messages = connection.execute(
            "SELECT message FROM ticket_messages"
        ).fetchall()

    assert [tuple(row) for row in before] == [("Leçon", "resolved", None)]
    assert (archived, after) == (1, 1)
    assert [row["message"] for row in messages] == ["Historique"]


def test_create_schema_migrates_existing_notifications_table(db_file: Path) -> None:
    create_schema(db_file)
    with closing(get_connection(db_file)) as connection:
        connection.execute(
            "DROP INDEX idx_notifications_new_course_once"
        )
        connection.execute(
            "ALTER TABLE notifications DROP COLUMN related_course_id"
        )
        connection.commit()

    create_schema(db_file)

    with closing(get_connection(db_file)) as connection:
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(notifications)")
        }
        indexes = {
            row["name"]
            for row in connection.execute(
                "PRAGMA index_list(notifications)"
            )
        }
    assert "related_course_id" in columns
    assert "idx_notifications_new_course_once" in indexes


def test_create_schema_migrates_existing_certificates_and_keeps_them(
    db_file: Path,
) -> None:
    # base créée avant le score figé des certificats : la migration ajoute
    # la colonne, garde les certificats (score vide) et se relance sans erreur
    create_schema(db_file)
    with closing(get_connection(db_file)) as connection, connection:
        connection.execute(
            "INSERT INTO users (email, first_name, last_name, password_hash,"
            " level) VALUES ('eleve@epidev.fr', 'Emma', 'Martin', 'x', 0)"
        )
        connection.execute(
            "INSERT INTO courses (title) VALUES ('Python')"
        )
        connection.execute("ALTER TABLE certificates DROP COLUMN final_score_percent")
        connection.execute(
            "INSERT INTO certificates (user_id, course_id, issued_at)"
            " VALUES (1, 1, '2026-10-20 10:00:00')"
        )

    create_schema(db_file)
    create_schema(db_file)

    with closing(get_connection(db_file)) as connection, connection:
        columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(certificates)")
        }
        legacy = connection.execute(
            "SELECT user_id, course_id, issued_at, final_score_percent"
            " FROM certificates"
        ).fetchall()
        # la colonne migrée accepte un score, borné de 0 à 100
        connection.execute(
            "UPDATE certificates SET final_score_percent = 85"
        )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "UPDATE certificates SET final_score_percent = 101"
            )
    assert "final_score_percent" in columns
    assert [tuple(row) for row in legacy] == [
        (1, 1, "2026-10-20 10:00:00", None)
    ]


def test_create_schema_logs_info_with_path_on_success(
    db_file: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        create_schema(db_file)

    info_messages = messages_at_level(caplog, logging.INFO)
    assert len(info_messages) == 1
    assert "Database schema applied" in info_messages[0]
    assert str(db_file) in info_messages[0]
    assert messages_at_level(caplog, logging.ERROR) == []


def test_create_schema_raises_when_the_schema_is_invalid(
    db_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr(
        "common.database.load_query", lambda name: INVALID_SCHEMA_SQL
    )

    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME), pytest.raises(
        sqlite3.OperationalError
    ):
        create_schema(db_file)

    error_messages = messages_at_level(caplog, logging.ERROR)
    assert len(error_messages) == 1
    assert "Failed to apply the schema" in error_messages[0]
    assert str(db_file) in error_messages[0]
    assert messages_at_level(caplog, logging.INFO) == []


def test_create_schema_raises_when_the_database_cannot_be_opened(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME), pytest.raises(
        sqlite3.OperationalError
    ):
        create_schema(tmp_path)

    error_messages = messages_at_level(caplog, logging.ERROR)
    assert len(error_messages) == 1
    assert "Failed to open database" in error_messages[0]
    assert str(tmp_path) in error_messages[0]
    assert messages_at_level(caplog, logging.INFO) == []


def test_create_schema_reads_the_schema_before_opening_the_database(
    tmp_path: Path, db_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing_schema(name: str) -> str:
        raise FileNotFoundError(name)

    monkeypatch.setattr("common.database.load_query", missing_schema)

    with pytest.raises(FileNotFoundError):
        create_schema(db_file)

    assert list(tmp_path.iterdir()) == []


def test_create_schema_does_not_catch_unrelated_errors(
    db_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    monkeypatch.setattr("common.database.load_query", lambda name: None)

    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME), pytest.raises(
        (TypeError, ValueError)
    ):
        create_schema(db_file)

    assert messages_at_level(caplog, logging.ERROR) == []
    assert messages_at_level(caplog, logging.INFO) == []
