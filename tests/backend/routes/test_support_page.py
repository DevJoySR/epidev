"""Vérifie la page d'assistance commune (`backend/routes/support_page.py`)."""

import re
from contextlib import closing
from pathlib import Path

import pytest

from backend.routes.support_page import SupportSpace
from backend.security import UserLevel
from common.data_query import load_query
from common.database import get_connection

# Dates de la base (UTC) d'un ticket ouvert en été et résolu juste avant minuit
# UTC en hiver : l'heure de Paris change l'heure, puis le jour.
TICKET_OPENED_AT = "2026-07-10 09:05:00"
TICKET_RESOLVED_AT = "2026-12-12 23:30:00"
OPENED_IN_PARIS = "10/07/2026 à 11:05"
RESOLVED_IN_PARIS = "13/12/2026 à 00:30"


def offered_categories(app, template_name):
    # valeurs des options de la liste « Catégorie » du formulaire
    template = Path(app.template_folder) / template_name
    select = re.search(
        r'<select[^>]*name="category".*?</select>',
        template.read_text(encoding="utf-8"),
        re.S,
    ).group(0)
    return set(re.findall(r'<option value="([^"]+)"', select))


@pytest.mark.parametrize("space", list(SupportSpace))
def test_each_space_accepts_exactly_the_categories_of_its_form(app, space):
    # une option du gabarit refusée par la vue rendrait le formulaire
    # inutilisable ; une catégorie hors formulaire viendrait d'une requête
    # fabriquée
    assert (
        offered_categories(app, space.value.list_template)
        == space.value.categories
    )


@pytest.mark.parametrize("space", list(SupportSpace))
def test_each_space_form_carries_a_csrf_token(app, space):
    template = Path(app.template_folder) / space.value.list_template
    assert 'name="csrf_token" value="{{ get_csrf_token() }}"' in (
        template.read_text(encoding="utf-8")
    )


def write_resolved_ticket(database_file, user_id):
    with closing(get_connection(database_file)) as connection:
        with connection:
            ticket_id = connection.execute(
                load_query("tickets/insert_ticket"),
                {"user_id": user_id, "subject": "Certificat", "category": "autre"},
            ).lastrowid
            connection.execute(
                load_query("tickets/insert_ticket_message"),
                {"ticket_id": ticket_id, "author_id": user_id, "message": "Bonjour"},
            )
            connection.execute(
                "UPDATE tickets SET status = 'resolved', created_at = ?,"
                " resolved_at = ? WHERE id = ?",
                (TICKET_OPENED_AT, TICKET_RESOLVED_AT, ticket_id),
            )
            connection.execute(
                "UPDATE ticket_messages SET created_at = ? WHERE ticket_id = ?",
                (TICKET_OPENED_AT, ticket_id),
            )
    return ticket_id


@pytest.mark.parametrize(
    "level, detail_url",
    [
        (UserLevel.STUDENT, "/assistance/{}"),
        (UserLevel.TEACHER, "/professeur/assistance/{}"),
    ],
)
def test_ticket_dates_read_the_same_for_the_owner_and_the_admin(
    app, log_in, database_file, level, detail_url
):
    owner = app.test_client()
    ticket_id = write_resolved_ticket(database_file, log_in(owner, level=level))
    admin = app.test_client()
    log_in(admin, level=UserLevel.ADMIN)

    owner_page = owner.get(detail_url.format(ticket_id)).get_data(as_text=True)
    admin_page = admin.get(f"/admin/tickets/{ticket_id}").get_data(as_text=True)

    for page in (owner_page, admin_page):
        assert f"Ouvert le {OPENED_IN_PARIS}" in page
        assert f"<time>{OPENED_IN_PARIS}</time>" in page
        assert f"résolu depuis le {RESOLVED_IN_PARIS}" in page
        assert "2026-07-10" not in page
        assert "2026-12-12" not in page
