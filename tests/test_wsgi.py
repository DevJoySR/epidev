"""Vérifie le point d'entrée `wsgi`."""
import importlib
import sys
from collections.abc import Iterator

import pytest
from flask import Flask

SECRET_KEY_VARIABLE = "SECRET_KEY"
ENVIRONMENT_SECRET = "environment-secret-of-32-chars-min"


@pytest.fixture
def secret_in_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(SECRET_KEY_VARIABLE, ENVIRONMENT_SECRET)


@pytest.fixture
def no_secret_in_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(SECRET_KEY_VARIABLE, raising=False)


@pytest.fixture
def setup_logging_calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
    # `wsgi` configure les logs à l'import : on remplace la fonction pour que
    # le test n'écrive jamais dans `logs/`.
    calls: list[tuple] = []
    monkeypatch.setattr(
        "common.logger.setup_logging",
        lambda *args, **kwargs: calls.append((args, kwargs)),
    )
    return calls


@pytest.fixture
def fresh_wsgi_import() -> Iterator[None]:
    sys.modules.pop("wsgi", None)
    yield
    sys.modules.pop("wsgi", None)


def test_wsgi_exposes_flask_application(
    secret_in_environment, setup_logging_calls, fresh_wsgi_import
):
    wsgi = importlib.import_module("wsgi")
    assert isinstance(wsgi.app, Flask)
    assert wsgi.app.config["SECRET_KEY"] == ENVIRONMENT_SECRET


def test_wsgi_configures_logging_once(
    secret_in_environment, setup_logging_calls, fresh_wsgi_import
):
    importlib.import_module("wsgi")
    assert len(setup_logging_calls) == 1


def test_wsgi_without_secret_key_raises_after_logging_setup(
    no_secret_in_environment, setup_logging_calls, fresh_wsgi_import
):
    with pytest.raises(RuntimeError, match=SECRET_KEY_VARIABLE):
        importlib.import_module("wsgi")
    assert len(setup_logging_calls) == 1
