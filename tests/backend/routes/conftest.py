"""Fixtures communes aux tests des pages (`backend/routes/`)."""
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

import pytest

from backend.security import UserLevel
from common.database import get_connection

LOGGER_PREFIX = "backend.routes"
# Tables que les pages peuvent modifier : un accès refusé ne doit changer
# aucune de leurs lignes.
WATCHED_TABLES = (
    "users",
    "user_groups",
    "teacher_groups",
    "courses",
    "group_courses",
    "course_steps",
    "quizzes",
    "questions",
    "options",
    "lesson_completions",
    "tickets",
    "ticket_messages",
    "notifications",
)
SPACE_MODULES = ("auth", "student", "public", "support_page")


@pytest.fixture
def rendered_pages(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict]]:
    # Un espion remplace render_template dans chaque module d'espace et note
    # le gabarit demandé avec ses variables : les tests vérifient ce que la
    # vue envoie au gabarit.
    pages: list[tuple[str, dict]] = []

    def record_page(template_name: str, **context) -> str:
        pages.append((template_name, context))
        return f"page {template_name}"

    for module_name in SPACE_MODULES:
        monkeypatch.setattr(
            f"backend.routes.{module_name}.render_template", record_page
        )
    return pages


@pytest.fixture
def client(app, rendered_pages):
    return app.test_client()


@pytest.fixture
def student_client(client, log_in):
    log_in(client, level=UserLevel.STUDENT)
    return client


@pytest.fixture
def teacher_client(client, log_in):
    log_in(client, level=UserLevel.TEACHER)
    return client


@pytest.fixture
def admin_client(client, log_in):
    log_in(client, level=UserLevel.ADMIN)
    return client


@pytest.fixture
def routes_log_messages(
    caplog: pytest.LogCaptureFixture,
) -> Callable[[], list[str]]:
    def collect_messages() -> list[str]:
        return [
            record.getMessage()
            for record in caplog.records
            if record.name.startswith(LOGGER_PREFIX)
        ]

    return collect_messages


@pytest.fixture
def database_content(
    database_file: Path,
) -> Callable[[], dict[str, list[tuple]]]:
    def read_tables() -> dict[str, list[tuple]]:
        with closing(get_connection(database_file)) as connection:
            return {
                table: [
                    tuple(row)
                    for row in connection.execute(
                        f"SELECT * FROM {table} ORDER BY rowid"
                    )
                ]
                for table in WATCHED_TABLES
            }

    return read_tables
