"""Vérifie la configuration des logs par `common.logger`."""
import inspect
import logging
import os
import re
import stat
from collections.abc import Iterator
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

import pytest

from common.logger import (
    ACCESS_LOGGER_NAME,
    DEFAULT_LOG_FILE,
    LOG_FILE_MODE,
    LOG_FOLDER_MODE,
    AccessLineFilter,
    PrivateTimedRotatingFileHandler,
    setup_logging,
)

LOGGER_NAME = "common.logger"
DEMO_LOGGER_NAME = "tests.demo"
LOG_LINE_PATTERN = (
    r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} \| WARNING \| tests\.demo \| hello"
)
EXPECTED_BACKUP_COUNT = 30
LOG_LABELS = ("debug", "info", "warning")
LEVEL_CASES = [
    pytest.param(logging.DEBUG, {"debug", "info", "warning"}, id="debug"),
    pytest.param(logging.INFO, {"info", "warning"}, id="info"),
    pytest.param(logging.WARNING, {"warning"}, id="warning"),
    pytest.param(logging.ERROR, set(), id="error"),
]


@pytest.fixture(autouse=True)
def restore_root_logger() -> Iterator[None]:
    root_logger = logging.getLogger()
    initial_level = root_logger.level
    yield
    # Les handlers de pytest sont des sous-classes : seuls ceux créés par
    # `setup_logging` (type exact) sont retirés.
    created_handlers = [
        handler
        for handler in root_logger.handlers
        if type(handler)
        in (logging.StreamHandler, PrivateTimedRotatingFileHandler)
    ]
    for handler in created_handlers:
        root_logger.removeHandler(handler)
        handler.close()
    root_logger.setLevel(initial_level)
    access_logger = logging.getLogger(ACCESS_LOGGER_NAME)
    for log_filter in list(access_logger.filters):
        if isinstance(log_filter, AccessLineFilter):
            access_logger.removeFilter(log_filter)


@pytest.fixture
def log_file(tmp_path: Path) -> Path:
    return tmp_path / "logs" / "epidev.log"


@pytest.fixture
def blocked_log_file(tmp_path: Path) -> Path:
    not_a_folder = tmp_path / "not_a_folder"
    not_a_folder.write_text("", encoding="utf-8")
    return not_a_folder / "epidev.log"


def get_file_handlers() -> list[TimedRotatingFileHandler]:
    return [
        handler
        for handler in logging.getLogger().handlers
        if isinstance(handler, TimedRotatingFileHandler)
    ]


def get_console_handlers() -> list[logging.Handler]:
    return [
        handler
        for handler in logging.getLogger().handlers
        if type(handler) is logging.StreamHandler
    ]


def test_setup_logging_writes_message_to_console(
    log_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    setup_logging(log_file=log_file)

    logging.getLogger(DEMO_LOGGER_NAME).warning("hello")

    assert "hello" in capsys.readouterr().out


def test_setup_logging_writes_message_to_file(log_file: Path) -> None:
    setup_logging(log_file=log_file)

    logging.getLogger(DEMO_LOGGER_NAME).warning("hello")

    assert "hello" in log_file.read_text(encoding="utf-8")


def test_setup_logging_writes_accents_to_file_as_utf8(log_file: Path) -> None:
    setup_logging(log_file=log_file)

    logging.getLogger(DEMO_LOGGER_NAME).warning("élève")

    assert "élève" in log_file.read_text(encoding="utf-8")


def test_setup_logging_formats_console_and_file_lines(
    log_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    setup_logging(log_file=log_file)

    logging.getLogger(DEMO_LOGGER_NAME).warning("hello")

    console_line = capsys.readouterr().out.splitlines()[-1]
    file_line = log_file.read_text(encoding="utf-8").splitlines()[-1]
    assert re.fullmatch(LOG_LINE_PATTERN, console_line)
    assert re.fullmatch(LOG_LINE_PATTERN, file_line)


def test_setup_logging_default_level_is_info(
    log_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    setup_logging(log_file=log_file)
    demo_logger = logging.getLogger(DEMO_LOGGER_NAME)

    demo_logger.debug("hidden")
    demo_logger.info("shown")

    console_output = capsys.readouterr().out
    assert "hidden" not in console_output
    assert "shown" in console_output


@pytest.mark.parametrize(("level", "expected_labels"), LEVEL_CASES)
def test_setup_logging_applies_the_given_level(
    log_file: Path,
    capsys: pytest.CaptureFixture[str],
    level: int,
    expected_labels: set[str],
) -> None:
    setup_logging(log_file=log_file, level=level)
    demo_logger = logging.getLogger(DEMO_LOGGER_NAME)

    demo_logger.debug("debug-message")
    demo_logger.info("info-message")
    demo_logger.warning("warning-message")

    console_output = capsys.readouterr().out
    visible_labels = {
        label for label in LOG_LABELS if f"{label}-message" in console_output
    }
    assert visible_labels == expected_labels


@pytest.mark.parametrize(
    ("level", "level_name"),
    [
        pytest.param(logging.INFO, "INFO", id="info"),
        pytest.param(logging.DEBUG, "DEBUG", id="debug"),
    ],
)
def test_setup_logging_logs_the_configuration(
    log_file: Path,
    capsys: pytest.CaptureFixture[str],
    level: int,
    level_name: str,
) -> None:
    setup_logging(log_file=log_file, level=level)

    assert f"Logs configured (level {level_name})" in capsys.readouterr().out


def test_setup_logging_creates_missing_parent_folder(log_file: Path) -> None:
    assert not log_file.parent.exists()

    setup_logging(log_file=log_file)

    assert log_file.parent.is_dir()
    assert log_file.exists()


def test_default_log_file_is_epidev_log_at_repository_root() -> None:
    assert DEFAULT_LOG_FILE.is_absolute()
    assert DEFAULT_LOG_FILE.name == "epidev.log"
    assert DEFAULT_LOG_FILE.parent.name == "logs"
    assert (DEFAULT_LOG_FILE.parent.parent / "src" / "common").is_dir()


def test_setup_logging_default_log_file_is_the_project_log_file() -> None:
    default_value = inspect.signature(setup_logging).parameters[
        "log_file"
    ].default

    assert default_value == DEFAULT_LOG_FILE


def test_setup_logging_rotates_file_daily_at_midnight(log_file: Path) -> None:
    setup_logging(log_file=log_file)

    (file_handler,) = get_file_handlers()

    assert file_handler.when == "MIDNIGHT"
    assert file_handler.backupCount == EXPECTED_BACKUP_COUNT
    assert file_handler.encoding == "utf-8"
    assert Path(file_handler.baseFilename) == log_file


def test_setup_logging_called_twice_does_not_duplicate_lines(
    log_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    setup_logging(log_file=log_file)
    setup_logging(log_file=log_file)
    capsys.readouterr()

    logging.getLogger(DEMO_LOGGER_NAME).warning("hello")

    assert capsys.readouterr().out.count("hello") == 1
    assert log_file.read_text(encoding="utf-8").count("hello") == 1
    assert len(get_console_handlers()) == 1
    assert len(get_file_handlers()) == 1


def test_setup_logging_called_twice_closes_previous_file_handler(
    tmp_path: Path,
) -> None:
    setup_logging(log_file=tmp_path / "first.log")
    (first_handler,) = get_file_handlers()

    setup_logging(log_file=tmp_path / "second.log")

    assert first_handler.stream is None


def test_setup_logging_called_twice_switches_to_the_new_file(
    tmp_path: Path,
) -> None:
    first_file = tmp_path / "first.log"
    second_file = tmp_path / "second.log"
    setup_logging(log_file=first_file)
    setup_logging(log_file=second_file)

    logging.getLogger(DEMO_LOGGER_NAME).warning("hello")

    assert "hello" not in first_file.read_text(encoding="utf-8")
    assert "hello" in second_file.read_text(encoding="utf-8")


def test_setup_logging_raises_os_error_when_file_cannot_be_created(
    blocked_log_file: Path,
) -> None:
    with pytest.raises(OSError):
        setup_logging(log_file=blocked_log_file)


def test_setup_logging_logs_error_when_file_cannot_be_created(
    blocked_log_file: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME), pytest.raises(
        OSError
    ):
        setup_logging(log_file=blocked_log_file)

    error_messages = [
        record.getMessage()
        for record in caplog.records
        if record.name == LOGGER_NAME and record.levelno == logging.ERROR
    ]
    assert len(error_messages) == 1
    assert "Invalid log file" in error_messages[0]
    assert "not_a_folder" in error_messages[0]


def test_setup_logging_keeps_configuration_when_file_cannot_be_created(
    blocked_log_file: Path,
) -> None:
    handlers_before = list(logging.getLogger().handlers)

    with pytest.raises(OSError):
        setup_logging(log_file=blocked_log_file)

    assert logging.getLogger().handlers == handlers_before


def test_log_file_is_readable_by_its_owner_only(log_file: Path) -> None:
    setup_logging(log_file)

    assert stat.S_IMODE(log_file.stat().st_mode) == LOG_FILE_MODE


def test_log_file_stays_private_whatever_the_umask(
    log_file: Path,
) -> None:
    previous_umask = os.umask(0o000)
    try:
        setup_logging(log_file)
    finally:
        os.umask(previous_umask)

    assert stat.S_IMODE(log_file.stat().st_mode) == LOG_FILE_MODE


def test_rotated_log_file_stays_private(log_file: Path) -> None:
    setup_logging(log_file)
    file_handler = get_file_handlers()[0]

    file_handler.doRollover()
    logging.getLogger(DEMO_LOGGER_NAME).warning("after the rollover")

    assert stat.S_IMODE(log_file.stat().st_mode) == LOG_FILE_MODE


def test_created_log_folder_is_private(log_file: Path) -> None:
    setup_logging(log_file)

    assert stat.S_IMODE(log_file.parent.stat().st_mode) == LOG_FOLDER_MODE


def test_server_access_lines_are_not_written(
    log_file: Path, capfd: pytest.CaptureFixture
) -> None:
    # l'adresse IP et la recherche d'un e-mail sont des données personnelles
    setup_logging(log_file)
    server_logger = logging.getLogger(ACCESS_LOGGER_NAME)

    server_logger.info(
        '127.0.0.1 - - [15/Dec/2026 10:32:21] "%s" %s %s\n',
        "GET /admin/utilisateurs?q=emma.dupont%40exemple.fr HTTP/1.1",
        "200",
        "-",
    )
    server_logger.info(" * Running on http://127.0.0.1:5000")
    server_logger.warning("This is a development server.")

    written = log_file.read_text(encoding="utf-8")
    assert "emma.dupont" not in written
    assert "127.0.0.1 - -" not in written
    assert "emma.dupont" not in capfd.readouterr().out
    assert "Running on http://127.0.0.1:5000" in written
    assert "This is a development server." in written


def test_access_line_filter_is_added_only_once(log_file: Path) -> None:
    setup_logging(log_file)
    setup_logging(log_file)

    access_filters = [
        log_filter
        for log_filter in logging.getLogger(ACCESS_LOGGER_NAME).filters
        if isinstance(log_filter, AccessLineFilter)
    ]
    assert len(access_filters) == 1


def test_log_file_that_cannot_be_made_private_stops_the_configuration(
    log_file: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    # un journal resté lisible par tous ne doit pas être utilisé en silence
    def refuse_chmod(path: object, mode: int) -> None:
        raise PermissionError("chmod refused")

    monkeypatch.setattr("common.logger.os.chmod", refuse_chmod)

    with caplog.at_level(logging.ERROR, logger=LOGGER_NAME):
        with pytest.raises(OSError):
            setup_logging(log_file)

    assert "Log file permissions not set" in caplog.text
