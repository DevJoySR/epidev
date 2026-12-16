"""Vérifie les commandes `flask` enregistrées par `backend.cli`."""
import logging
import socket
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from click.testing import Result
from flask import Flask
from werkzeug.security import check_password_hash

from backend import create_app
from common.database import create_schema, get_connection

LOGGER_NAME = "backend.cli"
COMMAND_NAME = "init-db"
SUCCESS_MESSAGE = "Base de données initialisée."
HELP_SUMMARY = "Crée les tables de la base de données."
EXPECTED_TABLE_COUNT = 19
LIST_TABLES_SQL = (
    "SELECT name FROM sqlite_master "
    "WHERE type = 'table' AND name != 'sqlite_sequence'"
)
INSERT_GROUP_SQL = "INSERT INTO user_groups (name) VALUES ('Web A')"
SELECT_GROUP_NAMES_SQL = "SELECT name FROM user_groups"

ADMIN_COMMAND_NAME = "create-admin"
ADMIN_VARIABLES = (
    "ADMIN_EMAIL",
    "ADMIN_FIRST_NAME",
    "ADMIN_LAST_NAME",
    "ADMIN_PASSWORD",
    "ADMIN_LEVEL",
)
TYPED_EMAIL = "  Admin@Epitech.EU "
STORED_EMAIL = "admin@epitech.eu"
FIRST_NAME = "Ada"
LAST_NAME = "Lovelace"
PASSWORD = "Secret-pass-123"
EXPECTED_ADMIN_LEVEL = 2
ADMIN_CREATED_MESSAGE = "Compte administrateur créé."
DUPLICATE_EMAIL_MESSAGE = "Cette adresse e-mail existe déjà."
INIT_DB_HINT = "flask --app src/wsgi init-db"
ADMIN_OPTIONS = ("--email", "--first-name", "--last-name", "--password")
ADMIN_ENVIRONMENT = {
    "ADMIN_EMAIL": TYPED_EMAIL,
    "ADMIN_FIRST_NAME": FIRST_NAME,
    "ADMIN_LAST_NAME": LAST_NAME,
    "ADMIN_PASSWORD": PASSWORD,
}
SELECT_USERS_SQL = (
    "SELECT email, first_name, last_name, password_hash, level, group_id "
    "FROM users"
)


@pytest.fixture
def db_file(tmp_path: Path) -> Path:
    return tmp_path / "test.db"


@pytest.fixture
def app(db_file: Path) -> Flask:
    return create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret",
            "DATABASE": str(db_file),
        }
    )


def run_init_db(app: Flask, *extra_args: str) -> Result:
    return app.test_cli_runner().invoke(args=[COMMAND_NAME, *extra_args])


def table_names(db_file: Path) -> set[str]:
    with closing(get_connection(db_file)) as connection:
        rows = connection.execute(LIST_TABLES_SQL).fetchall()
    return {row["name"] for row in rows}


def messages_at_level(
    caplog: pytest.LogCaptureFixture, level: int
) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == LOGGER_NAME and record.levelno == level
    ]


@pytest.fixture(autouse=True)
def no_admin_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    # le terminal du développeur ne doit pas fausser les tests
    for variable_name in ADMIN_VARIABLES:
        monkeypatch.delenv(variable_name, raising=False)


@pytest.fixture(autouse=True)
def opened_databases(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    # `get_connection()` sans argument ouvrirait le vrai `epidev.db` : cette
    # version exige un chemin, donc un appel sans argument échoue au lieu de
    # toucher la vraie base.
    received_paths: list[Path] = []

    def spying_get_connection(db_file: Path | str) -> sqlite3.Connection:
        received_paths.append(Path(db_file))
        return get_connection(db_file)

    monkeypatch.setattr("backend.cli.get_connection", spying_get_connection)
    return received_paths


@pytest.fixture
def ready_app(app: Flask, db_file: Path) -> Flask:
    create_schema(db_file)
    return app


def run_create_admin(
    app: Flask,
    typed_answers: str = "",
    args: tuple[str, ...] = (),
    environment: dict[str, str] | None = None,
) -> Result:
    return app.test_cli_runner().invoke(
        args=[ADMIN_COMMAND_NAME, *args],
        input=typed_answers,
        env=environment,
    )


def typed_answers(email: str = TYPED_EMAIL) -> str:
    # les cinq questions dans l'ordre : e-mail, prénom, nom, mot de passe et
    # sa confirmation
    return f"{email}\n{FIRST_NAME}\n{LAST_NAME}\n{PASSWORD}\n{PASSWORD}\n"


def stored_users(db_file: Path) -> list[sqlite3.Row]:
    with closing(get_connection(db_file)) as connection:
        return connection.execute(SELECT_USERS_SQL).fetchall()


def test_init_db_command_is_registered(app: Flask) -> None:
    assert COMMAND_NAME in app.cli.commands


def test_init_db_creates_the_tables_in_the_configured_database(
    app: Flask, db_file: Path
) -> None:
    result = run_init_db(app)

    assert result.exit_code == 0
    assert len(table_names(db_file)) == EXPECTED_TABLE_COUNT
    assert "users" in table_names(db_file)


def test_init_db_prints_the_success_message(app: Flask) -> None:
    result = run_init_db(app)

    assert result.output.strip() == SUCCESS_MESSAGE


def test_init_db_passes_the_configured_path_to_create_schema(
    app: Flask, db_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    received_paths: list[object] = []
    monkeypatch.setattr(
        "backend.cli.create_schema", lambda path: received_paths.append(path)
    )

    result = run_init_db(app)

    assert result.exit_code == 0
    assert received_paths == [db_file]
    assert isinstance(received_paths[0], Path)


def test_init_db_does_not_touch_the_default_database(
    app: Flask, tmp_path: Path, db_file: Path
) -> None:
    run_init_db(app)

    assert list(tmp_path.iterdir()) == [db_file]


def test_init_db_uses_the_database_path_of_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # comme dans Docker : la base est dans un dossier monté (un volume)
    mounted_folder = tmp_path / "data"
    mounted_folder.mkdir()
    database_file = mounted_folder / "epidev.db"
    monkeypatch.setenv("DATABASE_PATH", str(database_file))
    environment_app = create_app({"SECRET_KEY": "test-secret"})

    result = run_init_db(environment_app)

    assert result.exit_code == 0
    assert len(table_names(database_file)) == EXPECTED_TABLE_COUNT
    assert list(tmp_path.iterdir()) == [mounted_folder]


def test_init_db_fails_clearly_when_the_database_folder_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # sans le dossier monté, SQLite ne peut pas créer le fichier
    database_file = tmp_path / "missing-folder" / "epidev.db"
    monkeypatch.setenv("DATABASE_PATH", str(database_file))
    environment_app = create_app({"SECRET_KEY": "test-secret"})

    result = run_init_db(environment_app)

    assert result.exit_code != 0
    assert isinstance(result.exception, sqlite3.OperationalError)
    assert not database_file.exists()


def test_init_db_can_be_run_twice(app: Flask, db_file: Path) -> None:
    first_result = run_init_db(app)
    second_result = run_init_db(app)

    assert first_result.exit_code == 0
    assert second_result.exit_code == 0
    assert len(table_names(db_file)) == EXPECTED_TABLE_COUNT


def test_init_db_keeps_existing_data(app: Flask, db_file: Path) -> None:
    run_init_db(app)
    with closing(get_connection(db_file)) as connection:
        connection.execute(INSERT_GROUP_SQL)
        connection.commit()

    run_init_db(app)

    with closing(get_connection(db_file)) as connection:
        rows = connection.execute(SELECT_GROUP_NAMES_SQL).fetchall()
    assert [row["name"] for row in rows] == ["Web A"]


def test_init_db_logs_info_once_on_success(
    app: Flask, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        run_init_db(app)

    info_messages = messages_at_level(caplog, logging.INFO)
    assert info_messages == ["init-db command done"]
    assert messages_at_level(caplog, logging.ERROR) == []


def test_init_db_takes_no_argument(app: Flask) -> None:
    result = run_init_db(app, "unexpected")

    assert result.exit_code != 0
    assert SUCCESS_MESSAGE not in result.output


def test_init_db_help_shows_the_summary(app: Flask) -> None:
    result = run_init_db(app, "--help")

    assert result.exit_code == 0
    assert HELP_SUMMARY in result.output


def test_init_db_lets_a_schema_error_through(
    app: Flask,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def failing_create_schema(path: Path) -> None:
        raise sqlite3.OperationalError("schema failed")

    monkeypatch.setattr("backend.cli.create_schema", failing_create_schema)

    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        result = run_init_db(app)

    assert result.exit_code != 0
    assert isinstance(result.exception, sqlite3.OperationalError)
    assert SUCCESS_MESSAGE not in result.output
    assert messages_at_level(caplog, logging.INFO) == []


def test_register_commands_logs_debug_once(
    db_file: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        create_app(
            {
                "TESTING": True,
                "SECRET_KEY": "test-secret",
                "DATABASE": str(db_file),
            }
        )

    assert messages_at_level(caplog, logging.DEBUG) == [
        "CLI command registered"
    ]


def test_create_admin_command_is_registered(app: Flask) -> None:
    assert ADMIN_COMMAND_NAME in app.cli.commands


def test_create_admin_creates_one_account_from_the_typed_answers(
    ready_app: Flask, db_file: Path
) -> None:
    result = run_create_admin(ready_app, typed_answers())

    assert result.exit_code == 0
    assert len(stored_users(db_file)) == 1


def test_create_admin_prints_the_success_message(ready_app: Flask) -> None:
    result = run_create_admin(ready_app, typed_answers())

    assert ADMIN_CREATED_MESSAGE in result.output


def test_create_admin_stores_the_typed_identity(
    ready_app: Flask, db_file: Path
) -> None:
    run_create_admin(ready_app, typed_answers())

    (user,) = stored_users(db_file)
    assert user["email"] == STORED_EMAIL
    assert user["first_name"] == FIRST_NAME
    assert user["last_name"] == LAST_NAME


@pytest.mark.parametrize(
    "typed_email",
    [
        pytest.param("  admin@epitech.eu  ", id="surrounding-spaces"),
        pytest.param("ADMIN@EPITECH.EU", id="uppercase"),
    ],
)
def test_create_admin_normalizes_the_email(
    ready_app: Flask, db_file: Path, typed_email: str
) -> None:
    run_create_admin(ready_app, typed_answers(typed_email))

    (user,) = stored_users(db_file)
    assert user["email"] == STORED_EMAIL


def test_create_admin_creates_an_administrator_without_group(
    ready_app: Flask, db_file: Path
) -> None:
    run_create_admin(ready_app, typed_answers())

    (user,) = stored_users(db_file)
    assert user["level"] == EXPECTED_ADMIN_LEVEL
    assert user["group_id"] is None


def test_create_admin_ignores_an_admin_level_variable(
    ready_app: Flask, db_file: Path
) -> None:
    run_create_admin(
        ready_app, typed_answers(), environment={"ADMIN_LEVEL": "0"}
    )

    (user,) = stored_users(db_file)
    assert user["level"] == EXPECTED_ADMIN_LEVEL


def test_create_admin_stores_a_hash_of_the_password(
    ready_app: Flask, db_file: Path
) -> None:
    run_create_admin(ready_app, typed_answers())

    (user,) = stored_users(db_file)
    assert user["password_hash"] != PASSWORD
    assert PASSWORD not in user["password_hash"]
    assert check_password_hash(user["password_hash"], PASSWORD)


def test_create_admin_never_prints_the_password(ready_app: Flask) -> None:
    result = run_create_admin(ready_app, typed_answers())

    assert PASSWORD not in result.output


def test_create_admin_reads_the_environment_variables(
    ready_app: Flask, db_file: Path
) -> None:
    result = run_create_admin(ready_app, environment=ADMIN_ENVIRONMENT)

    assert result.exit_code == 0
    assert result.output.strip() == ADMIN_CREATED_MESSAGE
    (user,) = stored_users(db_file)
    assert user["email"] == STORED_EMAIL
    assert user["first_name"] == FIRST_NAME
    assert user["last_name"] == LAST_NAME
    assert check_password_hash(user["password_hash"], PASSWORD)


def test_create_admin_asks_only_for_the_missing_values(
    ready_app: Flask, db_file: Path
) -> None:
    environment = {"ADMIN_EMAIL": STORED_EMAIL, "ADMIN_PASSWORD": PASSWORD}

    result = run_create_admin(
        ready_app, f"{FIRST_NAME}\n{LAST_NAME}\n", environment=environment
    )

    assert result.exit_code == 0
    assert "Prénom" in result.output
    assert "Nom: " in result.output
    assert "E-mail" not in result.output
    assert "Mot de passe" not in result.output
    (user,) = stored_users(db_file)
    assert (user["first_name"], user["last_name"]) == (FIRST_NAME, LAST_NAME)


def test_create_admin_accepts_the_values_as_options(
    ready_app: Flask, db_file: Path
) -> None:
    result = run_create_admin(
        ready_app,
        f"{PASSWORD}\n{PASSWORD}\n",
        args=(
            "--email", STORED_EMAIL,
            "--first-name", FIRST_NAME,
            "--last-name", LAST_NAME,
        ),
    )

    assert result.exit_code == 0
    (user,) = stored_users(db_file)
    assert user["email"] == STORED_EMAIL
    assert (user["first_name"], user["last_name"]) == (FIRST_NAME, LAST_NAME)


def test_create_admin_help_lists_the_options(app: Flask) -> None:
    result = run_create_admin(app, args=("--help",))

    assert result.exit_code == 0
    for option_name in ADMIN_OPTIONS:
        assert option_name in result.output


def test_create_admin_rejects_a_duplicate_email(
    ready_app: Flask, db_file: Path
) -> None:
    run_create_admin(ready_app, typed_answers())

    result = run_create_admin(ready_app, typed_answers())

    assert result.exit_code == 1
    assert DUPLICATE_EMAIL_MESSAGE in result.output
    assert ADMIN_CREATED_MESSAGE not in result.output
    assert "Traceback" not in result.output
    assert len(stored_users(db_file)) == 1


def test_create_admin_rejects_the_same_email_with_another_case(
    ready_app: Flask, db_file: Path
) -> None:
    run_create_admin(ready_app, typed_answers(STORED_EMAIL))

    result = run_create_admin(ready_app, typed_answers(STORED_EMAIL.upper()))

    assert result.exit_code == 1
    assert len(stored_users(db_file)) == 1


def test_create_admin_asks_to_initialize_the_database(
    app: Flask, db_file: Path
) -> None:
    result = run_create_admin(app, typed_answers())

    assert result.exit_code == 1
    assert INIT_DB_HINT in result.output
    assert ADMIN_CREATED_MESSAGE not in result.output
    assert "Traceback" not in result.output
    assert table_names(db_file) == set()


def test_create_admin_fails_when_the_confirmation_differs(
    ready_app: Flask, db_file: Path
) -> None:
    answers = f"{TYPED_EMAIL}\n{FIRST_NAME}\n{LAST_NAME}\n{PASSWORD}\nother\n"

    result = run_create_admin(ready_app, answers)

    assert result.exit_code != 0
    assert ADMIN_CREATED_MESSAGE not in result.output
    assert stored_users(db_file) == []


def test_create_admin_opens_the_configured_database(
    ready_app: Flask, db_file: Path, opened_databases: list[Path]
) -> None:
    run_create_admin(ready_app, typed_answers())

    assert opened_databases == [db_file]


def test_create_admin_logs_info_once_on_success(
    ready_app: Flask, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        run_create_admin(ready_app, typed_answers())

    assert messages_at_level(caplog, logging.INFO) == [
        "Admin account created"
    ]
    assert messages_at_level(caplog, logging.ERROR) == []


def test_create_admin_logs_one_error_for_a_duplicate_email(
    ready_app: Flask, caplog: pytest.LogCaptureFixture
) -> None:
    run_create_admin(ready_app, typed_answers())
    caplog.clear()

    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        run_create_admin(ready_app, typed_answers())

    error_messages = messages_at_level(caplog, logging.ERROR)
    assert len(error_messages) == 1
    assert error_messages[0].startswith("Admin not created")
    assert "UNIQUE" in error_messages[0]
    assert messages_at_level(caplog, logging.INFO) == []


def test_create_admin_logs_one_error_when_the_database_is_empty(
    app: Flask, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        run_create_admin(app, typed_answers())

    error_messages = messages_at_level(caplog, logging.ERROR)
    assert len(error_messages) == 1
    assert error_messages[0].startswith("Admin not created")
    assert "no such table" in error_messages[0]
    assert messages_at_level(caplog, logging.INFO) == []


def test_create_admin_logs_contain_no_personal_data(
    ready_app: Flask, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        run_create_admin(ready_app, typed_answers())
        run_create_admin(ready_app, typed_answers())

    logged_text = " ".join(
        record.getMessage().lower()
        for record in caplog.records
        if record.name == LOGGER_NAME
    )
    assert logged_text
    for private_value in (STORED_EMAIL, FIRST_NAME, LAST_NAME, PASSWORD):
        assert private_value.lower() not in logged_text


WEAK_PASSWORDS = [
    pytest.param("a", id="one-character"),
    pytest.param("court1A", id="too-short"),
    pytest.param("seulement-des-lettres", id="no-digit"),
    pytest.param("1234567890123", id="no-letter"),
]
STUDENT_COMMAND_NAME = "create-student"
EXPECTED_STUDENT_LEVEL = 0


def run_create_student(app: Flask, password: str) -> Result:
    return app.test_cli_runner().invoke(
        args=[STUDENT_COMMAND_NAME, "--email", " Emma@Epitech.EU "],
        input=f"{password}\n{password}\n",
    )


@pytest.mark.parametrize("weak_password", WEAK_PASSWORDS)
def test_create_admin_refuses_a_password_below_the_policy(
    ready_app: Flask, db_file: Path, weak_password: str
) -> None:
    # le compte le plus privilégié suit la même règle que le premier mot de
    # passe choisi par un utilisateur
    answers = (
        f"{TYPED_EMAIL}\n{FIRST_NAME}\n{LAST_NAME}\n"
        f"{weak_password}\n{weak_password}\n"
    )

    result = run_create_admin(ready_app, answers)

    assert result.exit_code != 0
    assert ADMIN_CREATED_MESSAGE not in result.output
    assert stored_users(db_file) == []


def test_refused_password_is_never_logged(
    ready_app: Flask, caplog: pytest.LogCaptureFixture
) -> None:
    refused_password = "mot-de-passe-sans-chiffre"
    answers = (
        f"{TYPED_EMAIL}\n{FIRST_NAME}\n{LAST_NAME}\n"
        f"{refused_password}\n{refused_password}\n"
    )

    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        result = run_create_admin(ready_app, answers)

    assert result.exit_code != 0
    assert refused_password not in caplog.text
    assert refused_password not in result.output


def test_create_admin_refuses_a_weak_password_from_the_environment(
    ready_app: Flask, db_file: Path
) -> None:
    result = run_create_admin(
        ready_app, environment={**ADMIN_ENVIRONMENT, "ADMIN_PASSWORD": "a"}
    )

    assert result.exit_code != 0
    assert stored_users(db_file) == []


def test_create_student_creates_a_student_without_group(
    ready_app: Flask, db_file: Path
) -> None:
    result = run_create_student(ready_app, PASSWORD)

    assert result.exit_code == 0
    (user,) = stored_users(db_file)
    assert user["email"] == "emma@epitech.eu"
    assert user["level"] == EXPECTED_STUDENT_LEVEL
    assert user["group_id"] is None
    assert check_password_hash(user["password_hash"], PASSWORD)


@pytest.mark.parametrize("weak_password", WEAK_PASSWORDS)
def test_create_student_refuses_a_password_below_the_policy(
    ready_app: Flask, db_file: Path, weak_password: str
) -> None:
    result = run_create_student(ready_app, weak_password)

    assert result.exit_code != 0
    assert stored_users(db_file) == []


def test_create_student_asks_to_initialize_the_database_with_the_right_app(
    app: Flask,
) -> None:
    result = run_create_student(app, PASSWORD)

    assert result.exit_code != 0
    assert INIT_DB_HINT in result.output


def test_deliver_notifications_sends_nothing_even_with_a_webhook(
    ready_app: Flask, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse_connection(*args: object, **kwargs: object) -> None:
        raise AssertionError("connexion réseau sortante interdite")

    monkeypatch.setattr(socket, "create_connection", refuse_connection)
    ready_app.config["TEAMS_WEBHOOK_URL"] = (
        "https://tenant.webhook.office.com/webhookb2/secret"
    )

    result = ready_app.test_cli_runner().invoke(args=["deliver-notifications"])

    assert result.exit_code == 0
    assert "désactivé" in result.output
    assert "secret" not in result.output
