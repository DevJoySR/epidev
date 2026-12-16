"""Vérifie le chargement des requêtes SQL par `common.data_query`."""
import logging
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from common.data_query import QUERIES_DIR, load_query

LOGGER_NAME = "common.data_query"
GET_USER_BY_EMAIL_SQL = (
    "-- Retourne un utilisateur à partir de son adresse e-mail.\n"
    "SELECT id, email FROM users WHERE email = :email;"
)
INVALID_QUERY_NAMES = [
    pytest.param("../secret", id="parent-folder"),
    pytest.param("users/../../secret", id="parent-folder-in-subfolder"),
    pytest.param("/etc/passwd", id="absolute-path"),
    pytest.param("users/get_user_by_email.sql", id="with-extension"),
    pytest.param("Users/Get_User_By_Email", id="uppercase"),
    pytest.param("users/get user by email", id="space"),
    pytest.param("users/", id="trailing-slash"),
    pytest.param("/users", id="leading-slash"),
    pytest.param("users//get_user_by_email", id="double-slash"),
    pytest.param("élève", id="accent"),
    pytest.param("", id="empty"),
]


@pytest.fixture
def queries_dir(tmp_path: Path) -> Path:
    queries_root = tmp_path / "queries"
    (queries_root / "users").mkdir(parents=True)
    (queries_root / "users" / "get_user_by_email.sql").write_text(
        f"{GET_USER_BY_EMAIL_SQL}\n\n", encoding="utf-8"
    )
    (queries_root / "ping.sql").write_text("  SELECT 1;  \n", encoding="utf-8")
    (queries_root / "accents.sql").write_text(
        "-- Résumé des élèves\nSELECT 1;", encoding="utf-8"
    )
    (queries_root / "folder_named_like_query.sql").mkdir()
    # Ce fichier existe hors du dossier des requêtes : seule la validation
    # du nom empêche `../secret` de le lire.
    (tmp_path / "secret.sql").write_text("SELECT 'secret';", encoding="utf-8")
    return queries_root


def messages_at_level(
    caplog: pytest.LogCaptureFixture, level: int
) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == LOGGER_NAME and record.levelno == level
    ]


def test_default_queries_dir_is_repository_queries_folder() -> None:
    assert QUERIES_DIR.name == "queries"
    assert (QUERIES_DIR.parent / "src" / "common").is_dir()


def test_load_query_reads_query_in_subfolder(queries_dir: Path) -> None:
    sql = load_query("users/get_user_by_email", queries_dir=queries_dir)

    assert sql == GET_USER_BY_EMAIL_SQL


def test_load_query_strips_surrounding_whitespace(queries_dir: Path) -> None:
    sql = load_query("ping", queries_dir=queries_dir)

    assert sql == "SELECT 1;"


def test_load_query_reads_accents_as_utf8(queries_dir: Path) -> None:
    sql = load_query("accents", queries_dir=queries_dir)

    assert "Résumé des élèves" in sql


def test_load_query_uses_the_given_queries_dir(
    queries_dir: Path, tmp_path: Path
) -> None:
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()

    with pytest.raises(FileNotFoundError):
        load_query("ping", queries_dir=empty_dir)


def test_loaded_sql_runs_in_sqlite_with_named_parameter(
    queries_dir: Path,
) -> None:
    sql = load_query("users/get_user_by_email", queries_dir=queries_dir)

    with closing(sqlite3.connect(":memory:")) as connection:
        connection.execute(
            "CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT)"
        )
        connection.execute(
            "INSERT INTO users (email) VALUES ('emma@epidev.fr')"
        )
        rows = connection.execute(sql, {"email": "emma@epidev.fr"}).fetchall()

    assert rows == [(1, "emma@epidev.fr")]


@pytest.mark.parametrize("invalid_name", INVALID_QUERY_NAMES)
def test_load_query_rejects_invalid_name(
    queries_dir: Path, invalid_name: str
) -> None:
    with pytest.raises(ValueError, match="Invalid query name"):
        load_query(invalid_name, queries_dir=queries_dir)


def test_load_query_raises_file_not_found_for_missing_query(
    queries_dir: Path,
) -> None:
    with pytest.raises(FileNotFoundError):
        load_query("users/missing", queries_dir=queries_dir)


def test_load_query_logs_and_raises_os_error_when_path_is_a_folder(
    queries_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME), pytest.raises(
        OSError
    ):
        load_query("folder_named_like_query", queries_dir=queries_dir)

    error_messages = messages_at_level(caplog, logging.ERROR)
    assert len(error_messages) == 1
    assert "Failed to read query file" in error_messages[0]


def test_load_query_logs_error_for_invalid_name(
    queries_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME), pytest.raises(
        ValueError
    ):
        load_query("../secret", queries_dir=queries_dir)

    error_messages = messages_at_level(caplog, logging.ERROR)
    assert len(error_messages) == 1
    assert "Invalid query name" in error_messages[0]
    assert "../secret" in error_messages[0]


def test_load_query_logs_error_for_missing_query(
    queries_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME), pytest.raises(
        FileNotFoundError
    ):
        load_query("users/missing", queries_dir=queries_dir)

    error_messages = messages_at_level(caplog, logging.ERROR)
    assert len(error_messages) == 1
    assert "Failed to read query file" in error_messages[0]
    assert "missing" in error_messages[0]


def test_load_query_logs_debug_with_name_on_success(
    queries_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        load_query("ping", queries_dir=queries_dir)

    debug_messages = messages_at_level(caplog, logging.DEBUG)
    assert any("ping" in message for message in debug_messages)
    assert messages_at_level(caplog, logging.ERROR) == []
