"""Pages de l'application, rangées par espace, et leurs adresses."""

import logging
from http import HTTPStatus

from flask import Flask
from werkzeug.routing import IntegerConverter

from backend.routes import admin, auth, media, public, student, teacher

logger = logging.getLogger(__name__)

# Un module par espace (`auth`, `student`, `public`, `teacher`, `admin`),
# plus `media` : les médias des cours, communs aux trois rôles.
ROUTES = (
    auth.ROUTES
    + student.ROUTES
    + teacher.ROUTES
    + admin.ROUTES
    + media.ROUTES
    + public.ROUTES
)

# Un identifiant d'adresse a au plus 18 chiffres : toujours liable par
# SQLite (2⁶³ − 1 en a 19). Plus long, l'adresse ne correspond à aucune
# route et répond 404, au lieu de faire lever OverflowError (500).
MAX_URL_INTEGER_DIGITS = 18


class BoundedIntegerConverter(IntegerConverter):
    """Convertisseur `int` des adresses, limité à 18 chiffres."""

    regex = rf"\d{{1,{MAX_URL_INTEGER_DIGITS}}}"


def register_routes(app: Flask) -> None:
    """Associe chaque page de l'application à son adresse.

    Les vues sont définies au niveau de chaque module d'espace ; cette
    fonction les ajoute à l'application avec les noms de routes de `ROUTES`,
    ceux qu'utilisent les gabarits dans `url_for`, puis branche les pages
    403 et 404 du site. Le convertisseur `int` est d'abord remplacé par
    `BoundedIntegerConverter` : un identifiant démesuré répond 404.

    Args:
        app: Application Flask à compléter.

    Returns:
        None
    """
    app.url_map.converters["int"] = BoundedIntegerConverter
    for rule, endpoint, view, methods in ROUTES:
        app.add_url_rule(rule, endpoint, view, methods=methods)
    app.register_error_handler(
        HTTPStatus.FORBIDDEN, public.show_forbidden_page
    )
    app.register_error_handler(
        HTTPStatus.NOT_FOUND, public.show_not_found_page
    )
    logger.debug("Routes registered: %d", len(ROUTES))