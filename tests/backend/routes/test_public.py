"""Vérifie les pages publiques (`backend/routes/public.py`)."""
import html
import logging
import re
from http import HTTPStatus

import pytest

from backend.routes.public import INFORMATION_TEMPLATES
from backend.security import UserLevel

LOGGER_NAME = "backend.routes.public"
SECTIONS = list(INFORMATION_TEMPLATES)
PAGE_TITLES = {
    "confidentialite": "Politique de confidentialité",
    "mentions-legales": "Mentions légales",
    "aide": "Aide et contact",
    "securite": "Sécurité et règles d'utilisation",
}
UNDEFINED_CONTACT = "à définir avant la mise en production"


def rendered_text(app, section: str) -> str:
    response = app.test_client().get(f"/informations/{section}")
    assert response.status_code == HTTPStatus.OK
    return html.unescape(response.get_data(as_text=True))


def test_information_pages_are_the_four_expected_sections():
    assert SECTIONS == list(PAGE_TITLES)


def test_help_page_linked_from_the_notifications_page_exists():
    assert "aide" in INFORMATION_TEMPLATES


@pytest.mark.parametrize("section", SECTIONS)
def test_section_name_can_be_used_in_an_address(section):
    assert re.fullmatch(r"[a-z]+(-[a-z]+)*", section)


@pytest.mark.parametrize("section", SECTIONS)
def test_information_page_is_served_with_its_template(
    client, rendered_pages, section
):
    response = client.get(f"/informations/{section}")
    assert response.status_code == HTTPStatus.OK
    assert rendered_pages == [(INFORMATION_TEMPLATES[section], {})]


def test_unknown_information_page_returns_404(
    client, rendered_pages, caplog, routes_log_messages
):
    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        response = client.get("/informations/inconnue")
    assert response.status_code == HTTPStatus.NOT_FOUND
    assert rendered_pages == [("404.html", {"dashboard_endpoint": "login"})]
    assert routes_log_messages() == [
        "Unknown information page: 'inconnue'",
        "Page not found: '/informations/inconnue'",
    ]


def test_unknown_address_shows_the_404_page(
    client, rendered_pages, caplog, routes_log_messages
):
    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        response = client.get("/n-existe-pas")
    assert response.status_code == HTTPStatus.NOT_FOUND
    assert rendered_pages == [("404.html", {"dashboard_endpoint": "login"})]
    assert routes_log_messages() == ["Page not found: '/n-existe-pas'"]


@pytest.mark.parametrize("section", SECTIONS)
def test_information_page_shows_its_title_and_introduction(app, section):
    page = rendered_text(app, section)
    title = PAGE_TITLES[section]
    assert f"<title>{title} - EpiDev</title>" in page
    # le gabarit place le titre sur sa propre ligne, entre des retours à la
    # ligne : seuls les espaces autour du texte sont tolérés
    assert re.search(rf"<h1>\s*{re.escape(title)}\s*</h1>", page)
    header = re.search(
        r'<header class="information-header">(.*?)</header>', page, re.S
    )
    assert header
    assert re.search(r"<p>\s*\S[^<]*</p>", header.group(1))


@pytest.mark.parametrize("section", SECTIONS)
def test_information_page_has_titled_sections_with_text(app, section):
    page = rendered_text(app, section)
    sections = re.findall(
        r'<section class="information-section">(.*?)</section>', page, re.S
    )
    assert sections
    for content in sections:
        assert re.search(r"<h2>\S[^<]*</h2>", content)
        paragraphs = re.findall(r"<p>(.*?)</p>", content, re.S)
        assert paragraphs
        assert all(paragraph.strip() for paragraph in paragraphs)


def test_legal_notice_publishes_no_personal_contact(app):
    page = rendered_text(app, "mentions-legales")
    assert page.count(UNDEFINED_CONTACT) == 3
    for personal_data in ("@", "adrien", "Rennes"):
        assert personal_data not in page


def test_404_page_renders_with_the_real_template(app):
    response = app.test_client().get("/n-existe-pas")
    assert response.status_code == HTTPStatus.NOT_FOUND
    assert "Page introuvable" in response.get_data(as_text=True)


@pytest.mark.parametrize(
    ("level", "dashboard_url"),
    [
        (None, "/login"),
        (UserLevel.STUDENT, "/tableau-de-bord"),
        (UserLevel.TEACHER, "/professeur/tableau-de-bord"),
        (UserLevel.ADMIN, "/admin/tableau-de-bord"),
    ],
)
def test_404_page_leads_back_to_the_space_of_the_user(
    app, log_in, level, dashboard_url
):
    # audit E2E (B-09) : le lien « Retour à l'accueil » menait à /login,
    # même pour un compte connecté (la page 403 menait déjà à son espace)
    test_client = app.test_client()
    if level is not None:
        log_in(test_client, level=level)

    response = test_client.get("/adresse-inconnue")

    page = response.get_data(as_text=True)
    assert response.status_code == HTTPStatus.NOT_FOUND
    assert re.search(
        rf'href="{dashboard_url}"\s*>\s*Retour à l\'accueil', page
    )


def test_forbidden_page_links_to_the_dashboard_of_the_user(
    teacher_client, rendered_pages, caplog, routes_log_messages
):
    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        response = teacher_client.get("/mes-cours")
    assert response.status_code == HTTPStatus.FORBIDDEN
    assert rendered_pages == [
        ("403.html", {"dashboard_endpoint": "teacher_dashboard"})
    ]
    assert routes_log_messages() == ["Access forbidden: '/mes-cours'"]


@pytest.mark.parametrize(
    ("level", "dashboard_url", "forbidden_url"),
    [
        (UserLevel.STUDENT, "/tableau-de-bord", "/admin/tableau-de-bord"),
        (UserLevel.TEACHER, "/professeur/tableau-de-bord", "/mes-cours"),
        (UserLevel.ADMIN, "/admin/tableau-de-bord", "/professeur/groupes"),
    ],
)
def test_forbidden_page_renders_with_the_real_template(
    app, log_in, level, dashboard_url, forbidden_url
):
    test_client = app.test_client()
    log_in(test_client, level=level)

    response = test_client.get(forbidden_url)

    page = response.get_data(as_text=True)
    assert response.status_code == HTTPStatus.FORBIDDEN
    assert "Accès refusé" in page
    assert f'href="{dashboard_url}"' in page
    # l'utilisateur est connecté : pas de lien vers la connexion
    assert 'href="/login"' not in page


def test_forbidden_page_does_not_leak_the_requested_page(app, log_in):
    test_client = app.test_client()
    log_in(test_client, level=UserLevel.STUDENT)

    page = test_client.get("/admin/utilisateurs").get_data(as_text=True)

    assert "Utilisateurs" not in page.replace("Accès refusé", "")


def test_help_page_shows_no_placeholder_and_points_to_the_support_page(app):
    page = rendered_text(app, "aide")
    assert "à compléter" not in page
    assert "Assistance" in page
