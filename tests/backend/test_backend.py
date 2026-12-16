"""Vérifie la fabrique d'application `create_app` (`backend/__init__.py`)."""
import ast
import logging
from pathlib import Path

import pytest
from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix

from backend import (
    DEFAULT_MAX_REQUEST_BYTES,
    DEFAULT_UPLOAD_FOLDER,
    MIN_SECRET_KEY_LENGTH,
    SESSION_LIFETIME,
    UPLOADS_PATH_VARIABLE,
    create_app,
)
from common.database import DEFAULT_DB_FILE

LOGGER_NAME = "backend"
SECRET_KEY_VARIABLE = "SECRET_KEY"
DATABASE_PATH_VARIABLE = "DATABASE_PATH"
# 32 caractères au moins : la clé de l'environnement plus courte est refusée
ENVIRONMENT_SECRET = "environment-secret-of-32-chars-min"
# parents[0] = tests/backend/, parents[1] = tests/, parents[2] = la racine
SRC_DIR = Path(__file__).resolve().parents[2] / "src"
FRONTEND_DIR = SRC_DIR / "frontend"


@pytest.fixture
def secret_in_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(SECRET_KEY_VARIABLE, ENVIRONMENT_SECRET)


@pytest.fixture
def no_secret_in_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(SECRET_KEY_VARIABLE, raising=False)


@pytest.fixture
def no_database_path_in_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(DATABASE_PATH_VARIABLE, raising=False)


def test_create_app_returns_flask_application(secret_in_environment):
    assert isinstance(create_app(), Flask)


def test_create_app_is_the_only_place_that_builds_a_flask_application():
    # Une deuxième application (comme l'ancien backend/app.py) aurait ses
    # propres routes, sans SECRET_KEY ni base configurée.
    builders = []
    for source_file in SRC_DIR.rglob("*.py"):
        tree = ast.parse(source_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "Flask"
            ):
                builders.append(source_file.relative_to(SRC_DIR).as_posix())
    assert builders == ["backend/__init__.py"]


def test_secret_key_is_read_from_environment(secret_in_environment):
    assert create_app().config["SECRET_KEY"] == ENVIRONMENT_SECRET


def test_missing_secret_key_raises(no_secret_in_environment):
    with pytest.raises(RuntimeError, match=SECRET_KEY_VARIABLE):
        create_app()


def test_empty_secret_key_raises(monkeypatch):
    monkeypatch.setenv(SECRET_KEY_VARIABLE, "")
    with pytest.raises(RuntimeError, match=SECRET_KEY_VARIABLE):
        create_app()


def test_blank_secret_key_raises(monkeypatch):
    monkeypatch.setenv(SECRET_KEY_VARIABLE, "   ")
    with pytest.raises(RuntimeError, match=SECRET_KEY_VARIABLE):
        create_app()


def test_secret_key_is_stripped(monkeypatch):
    monkeypatch.setenv(SECRET_KEY_VARIABLE, f"  {ENVIRONMENT_SECRET}\n")
    assert create_app().config["SECRET_KEY"] == ENVIRONMENT_SECRET


def test_session_cookie_is_samesite_lax_and_httponly(secret_in_environment):
    # une page d'un autre site ne peut pas envoyer ce cookie avec un
    # formulaire (défense en plus du jeton CSRF), ni le lire en JavaScript
    config = create_app().config

    assert config["SESSION_COOKIE_SAMESITE"] == "Lax"
    assert config["SESSION_COOKIE_HTTPONLY"] is True


def test_secret_key_shorter_than_the_minimum_is_refused(monkeypatch, caplog):
    short_key = "k" * (MIN_SECRET_KEY_LENGTH - 1)
    monkeypatch.setenv(SECRET_KEY_VARIABLE, short_key)

    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        with pytest.raises(RuntimeError, match=SECRET_KEY_VARIABLE) as error:
            create_app()

    assert short_key not in str(error.value)
    assert short_key not in caplog.text


def test_secret_key_of_the_minimum_length_is_accepted(monkeypatch):
    monkeypatch.setenv(SECRET_KEY_VARIABLE, "k" * MIN_SECRET_KEY_LENGTH)
    assert len(create_app().config["SECRET_KEY"]) == MIN_SECRET_KEY_LENGTH


def test_every_request_body_is_limited_by_default(secret_in_environment):
    # sans plafond, Flask lit en entier le corps d'un POST envoyé par un
    # visiteur sans compte
    assert create_app().config["MAX_CONTENT_LENGTH"] == DEFAULT_MAX_REQUEST_BYTES


def test_session_cookie_expires_after_the_session_lifetime(
    secret_in_environment,
):
    # sans réglage, Flask accepte un cookie de session pendant 31 jours
    config = create_app().config
    assert config["PERMANENT_SESSION_LIFETIME"] == SESSION_LIFETIME
    assert SESSION_LIFETIME.total_seconds() <= 24 * 3600


def test_test_config_secret_key_replaces_environment(secret_in_environment):
    app = create_app({"SECRET_KEY": "test-secret"})
    assert app.config["SECRET_KEY"] == "test-secret"


def test_test_config_secret_key_allows_missing_environment(
    no_secret_in_environment,
):
    app = create_app({"SECRET_KEY": "test-secret"})
    assert app.config["SECRET_KEY"] == "test-secret"


def test_empty_secret_key_in_test_config_raises(secret_in_environment):
    with pytest.raises(RuntimeError, match=SECRET_KEY_VARIABLE):
        create_app({"SECRET_KEY": ""})


def test_test_config_adds_other_settings(secret_in_environment):
    app = create_app({"TESTING": True})
    assert app.testing is True


def test_database_defaults_to_project_database(
    secret_in_environment, no_database_path_in_environment
):
    assert create_app().config["DATABASE"] == str(DEFAULT_DB_FILE)


def test_database_path_is_read_from_the_environment(
    secret_in_environment, monkeypatch, tmp_path
):
    database_file = str(tmp_path / "data" / "epidev.db")
    monkeypatch.setenv(DATABASE_PATH_VARIABLE, f"  {database_file}\n")
    assert create_app().config["DATABASE"] == database_file


@pytest.mark.parametrize("blank_value", ["", "   "])
def test_blank_database_path_uses_the_default(
    secret_in_environment, monkeypatch, blank_value
):
    monkeypatch.setenv(DATABASE_PATH_VARIABLE, blank_value)
    assert create_app().config["DATABASE"] == str(DEFAULT_DB_FILE)


def test_test_config_database_replaces_the_environment(
    secret_in_environment, monkeypatch, tmp_path
):
    monkeypatch.setenv(DATABASE_PATH_VARIABLE, str(tmp_path / "env.db"))
    test_database = str(tmp_path / "test.db")
    app = create_app({"DATABASE": test_database})
    assert app.config["DATABASE"] == test_database


def test_database_path_is_logged_at_debug_level_only(
    secret_in_environment, monkeypatch, caplog, tmp_path
):
    monkeypatch.setenv(DATABASE_PATH_VARIABLE, str(tmp_path / "epidev.db"))
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        create_app()
    path_logs = [
        record
        for record in caplog.records
        if DATABASE_PATH_VARIABLE in record.getMessage()
    ]
    assert [record.levelno for record in path_logs] == [logging.DEBUG]


def test_test_config_replaces_database(secret_in_environment, tmp_path):
    database_file = str(tmp_path / "test.db")
    app = create_app({"DATABASE": database_file})
    assert app.config["DATABASE"] == database_file


def test_templates_come_from_frontend_folder(secret_in_environment):
    app = create_app()
    assert Path(app.template_folder) == FRONTEND_DIR / "templates"


def test_static_files_come_from_frontend_folder(secret_in_environment):
    app = create_app()
    assert Path(app.static_folder) == FRONTEND_DIR / "static"


def test_unknown_url_returns_404(secret_in_environment):
    response = create_app().test_client().get("/does-not-exist")
    assert response.status_code == 404


def test_each_call_returns_an_independent_application(
    no_secret_in_environment,
):
    first_app = create_app({"SECRET_KEY": "first"})
    second_app = create_app({"SECRET_KEY": "second"})
    assert first_app is not second_app
    assert first_app.config["SECRET_KEY"] == "first"
    assert second_app.config["SECRET_KEY"] == "second"


def test_creation_is_logged(secret_in_environment, caplog):
    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        create_app()
    created = [
        record
        for record in caplog.records
        if record.name == LOGGER_NAME and record.levelno == logging.INFO
    ]
    assert [record.getMessage() for record in created] == [
        "Flask application created"
    ]


def test_missing_secret_key_is_logged_as_critical(
    no_secret_in_environment, caplog
):
    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        with pytest.raises(RuntimeError):
            create_app()
    critical = [
        record
        for record in caplog.records
        if record.name == LOGGER_NAME and record.levelno == logging.CRITICAL
    ]
    assert [record.getMessage() for record in critical] == [
        "SECRET_KEY is not set"
    ]


def test_upload_folder_defaults_to_the_uploads_folder_of_the_repository(
    secret_in_environment, monkeypatch
):
    monkeypatch.delenv(UPLOADS_PATH_VARIABLE, raising=False)
    assert create_app().config["UPLOAD_FOLDER"] == str(DEFAULT_UPLOAD_FOLDER)
    assert DEFAULT_UPLOAD_FOLDER == SRC_DIR.parent / "uploads"


def test_upload_folder_is_outside_the_static_files(secret_in_environment):
    # un média importé n'est jamais servi directement par /static
    upload_folder = Path(create_app().config["UPLOAD_FOLDER"])
    assert not upload_folder.is_relative_to(FRONTEND_DIR)


def test_upload_folder_is_read_from_the_environment(
    secret_in_environment, monkeypatch, tmp_path
):
    monkeypatch.setenv(UPLOADS_PATH_VARIABLE, f"  {tmp_path}\n")
    assert create_app().config["UPLOAD_FOLDER"] == str(tmp_path)


@pytest.mark.parametrize("blank_value", ["", "   "])
def test_blank_uploads_path_uses_the_default(
    secret_in_environment, monkeypatch, blank_value
):
    monkeypatch.setenv(UPLOADS_PATH_VARIABLE, blank_value)
    assert create_app().config["UPLOAD_FOLDER"] == str(DEFAULT_UPLOAD_FOLDER)


THROTTLE_VARIABLES = {
    "LOGIN_THROTTLE_WINDOW_SECONDS": 900,
    "LOGIN_MAX_FAILURES_PER_ACCOUNT_AND_IP": 5,
    "LOGIN_MAX_FAILURES_PER_IP": 30,
    "LOGIN_MAX_FAILURES_PER_ACCOUNT": 10,
    "LOGIN_TRUSTED_DEVICE_DAYS": 30,
    "TRUSTED_PROXY_COUNT": 0,
}


@pytest.fixture
def no_throttle_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    for variable in THROTTLE_VARIABLES:
        monkeypatch.delenv(variable, raising=False)


def test_login_throttle_defaults(secret_in_environment, no_throttle_variables):
    config = create_app().config
    assert {name: config[name] for name in THROTTLE_VARIABLES} == THROTTLE_VARIABLES


@pytest.mark.parametrize("variable", THROTTLE_VARIABLES)
def test_login_throttle_settings_are_read_from_the_environment(
    secret_in_environment, no_throttle_variables, monkeypatch, variable
):
    monkeypatch.setenv(variable, " 7 ")
    assert create_app().config[variable] == 7


def test_blank_login_throttle_setting_uses_the_default(
    secret_in_environment, no_throttle_variables, monkeypatch
):
    monkeypatch.setenv("LOGIN_MAX_FAILURES_PER_IP", "  ")
    assert create_app().config["LOGIN_MAX_FAILURES_PER_IP"] == 30


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("LOGIN_MAX_FAILURES_PER_ACCOUNT_AND_IP", "0"),
        ("LOGIN_THROTTLE_WINDOW_SECONDS", "-5"),
        ("LOGIN_MAX_FAILURES_PER_IP", "beaucoup"),
        ("LOGIN_MAX_FAILURES_PER_ACCOUNT", "2.5"),
        ("LOGIN_TRUSTED_DEVICE_DAYS", "-1"),
        ("TRUSTED_PROXY_COUNT", "un"),
    ],
)
def test_invalid_login_throttle_setting_stops_the_start(
    secret_in_environment, no_throttle_variables, monkeypatch, caplog,
    variable, value,
):
    monkeypatch.setenv(variable, value)
    with caplog.at_level(logging.CRITICAL, logger=LOGGER_NAME):
        with pytest.raises(RuntimeError, match=variable):
            create_app()
    assert f"{variable} must be an integer" in caplog.text


def test_zero_trusted_days_is_accepted(
    secret_in_environment, no_throttle_variables, monkeypatch
):
    monkeypatch.setenv("LOGIN_TRUSTED_DEVICE_DAYS", "0")
    assert create_app().config["LOGIN_TRUSTED_DEVICE_DAYS"] == 0


def test_without_trusted_proxy_the_forwarded_address_is_ignored(
    secret_in_environment, no_throttle_variables
):
    app = create_app()
    assert not isinstance(app.wsgi_app, ProxyFix)


def test_trusted_proxies_wrap_the_application_in_proxy_fix(
    secret_in_environment, no_throttle_variables, monkeypatch
):
    monkeypatch.setenv("TRUSTED_PROXY_COUNT", "2")
    app = create_app()
    assert isinstance(app.wsgi_app, ProxyFix)
    assert app.wsgi_app.x_for == 2
    # seule l'adresse du client est reprise, ni le schéma ni l'hôte
    assert (app.wsgi_app.x_proto, app.wsgi_app.x_host) == (0, 0)


@pytest.fixture
def no_secure_cookie_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SESSION_COOKIE_SECURE", raising=False)


def test_session_cookie_is_not_secure_by_default_for_local_http(
    secret_in_environment, no_secure_cookie_variable
):
    config = create_app().config
    assert config["SESSION_COOKIE_SECURE"] is False
    # HttpOnly et SameSite ne dépendent pas de ce réglage
    assert config["SESSION_COOKIE_HTTPONLY"] is True
    assert config["SESSION_COOKIE_SAMESITE"] == "Lax"


@pytest.mark.parametrize(
    ("value", "expected"),
    [("true", True), ("TRUE", True), (" 1 ", True), ("false", False), ("0", False), ("  ", False)],
)
def test_session_cookie_secure_is_read_from_the_environment(
    secret_in_environment, monkeypatch, value, expected
):
    monkeypatch.setenv("SESSION_COOKIE_SECURE", value)
    config = create_app().config
    assert config["SESSION_COOKIE_SECURE"] is expected
    assert config["SESSION_COOKIE_HTTPONLY"] is True
    assert config["SESSION_COOKIE_SAMESITE"] == "Lax"


@pytest.mark.parametrize("value", ["ture", "yes", "on", "2", "vrai", "true false"])
def test_invalid_session_cookie_secure_stops_the_start(
    secret_in_environment, monkeypatch, caplog, value
):
    monkeypatch.setenv("SESSION_COOKIE_SECURE", value)
    with caplog.at_level(logging.CRITICAL, logger=LOGGER_NAME):
        with pytest.raises(RuntimeError, match="SESSION_COOKIE_SECURE"):
            create_app()
    assert "SESSION_COOKIE_SECURE must be true, false, 1 or 0" in caplog.text


def test_secure_cookies_do_not_make_any_proxy_trusted(
    secret_in_environment, no_throttle_variables, monkeypatch
):
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "true")
    app = create_app()
    assert app.config["TRUSTED_PROXY_COUNT"] == 0
    assert not isinstance(app.wsgi_app, ProxyFix)
