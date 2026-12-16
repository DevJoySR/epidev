"""Pages accessibles à tous : pages d'information et pages d'erreur."""

import logging
from http import HTTPStatus

from flask import abort, render_template, request
from werkzeug.exceptions import Forbidden, NotFound

from backend.security import current_dashboard_endpoint

logger = logging.getLogger(__name__)

# Section de l'adresse (/informations/<section>) et gabarit de la page.
INFORMATION_TEMPLATES = {
    "confidentialite": "informations/confidentialite.html",
    "mentions-legales": "informations/mentions_legales.html",
    "aide": "informations/aide.html",
    "securite": "informations/securite.html",
}


def show_information_page(section: str) -> str:
    """Affiche une page d'information (confidentialité, aide…).

    Chaque page est un gabarit HTML de `templates/informations/`, associé à
    sa section dans `INFORMATION_TEMPLATES`. Une section inconnue répond par
    une erreur 404.

    Args:
        section: Nom de la page dans l'adresse, par exemple `aide`.

    Returns:
        La page d'information.

    Raises:
        werkzeug.exceptions.NotFound: Si la section n'existe pas.
    """
    if section in INFORMATION_TEMPLATES:
        logger.info("Information page displayed: %s", section)
        return render_template(INFORMATION_TEMPLATES[section])
    else:
        logger.warning("Unknown information page: %r", section)
        abort(HTTPStatus.NOT_FOUND)


def show_not_found_page(error: NotFound) -> tuple[str, HTTPStatus]:
    """Affiche la page « introuvable » du site pour une adresse inconnue.

    Remplace la page 404 par défaut de Flask, aussi bien pour une adresse
    qui n'existe pas que pour un `abort(404)` levé par une vue. Comme la
    page 403, son lien de retour mène au tableau de bord de l'utilisateur
    connecté, ou à la connexion sans compte.

    Args:
        error: Erreur 404 transmise par Flask.

    Returns:
        La page 404 et le code HTTP 404.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    logger.warning("Page not found: %r", request.path)
    page = render_template(
        "404.html", dashboard_endpoint=current_dashboard_endpoint()
    )
    return page, HTTPStatus.NOT_FOUND


def show_forbidden_page(error: Forbidden) -> tuple[str, HTTPStatus]:
    """Affiche la page « accès refusé » du site.

    Remplace la page 403 par défaut de Flask pour un utilisateur connecté
    qui demande une page réservée à un autre rôle. Elle propose un lien de
    retour vers son tableau de bord, sans bouton de connexion.

    Args:
        error: Erreur 403 transmise par Flask.

    Returns:
        La page 403 et le code HTTP 403.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    logger.warning("Access forbidden: %r", request.path)
    page = render_template(
        "403.html", dashboard_endpoint=current_dashboard_endpoint()
    )
    return page, HTTPStatus.FORBIDDEN


# Même format que le tableau de `backend/routes/auth.py`.
ROUTES = (
    (
        "/informations/<section>",
        "informations",
        show_information_page,
        ["GET"],
    ),
)
