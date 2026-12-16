"""Dates d'ouverture d'un cours : saisie en heure de Paris, stockage en UTC."""

import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from flask import Flask

logger = logging.getLogger(__name__)

PARIS_TIME_ZONE = ZoneInfo("Europe/Paris")
# Valeur d'un champ HTML `datetime-local`, sans secondes.
OPENING_INPUT_FORMAT = "%Y-%m-%dT%H:%M"
# Même format que CURRENT_TIMESTAMP en SQLite : les dates restent comparables.
OPENING_STORAGE_FORMAT = "%Y-%m-%d %H:%M:%S"
OPENING_DISPLAY_FORMAT = "%d/%m/%Y à %H:%M"
# Jour seul, comme la date de délivrance d'un certificat.
DAY_DISPLAY_FORMAT = "%d/%m/%Y"
MIN_OPENING_YEAR = 2000
MAX_OPENING_YEAR = 2100


class InvalidOpeningDate:
    """Marque une date d'ouverture refusée (format faux ou année hors bornes)."""

    def __repr__(self) -> str:
        """Nomme la sentinelle dans les messages de test et de débogage.

        Returns:
            Le nom de la sentinelle.
        """
        logger.debug("Invalid opening date sentinel displayed")
        return "INVALID_OPENING_DATE"


INVALID_OPENING_DATE = InvalidOpeningDate()


def parse_opening_date(
    value: str | None,
) -> str | None | InvalidOpeningDate:
    """Convertit la date saisie en heure de Paris en date UTC de la base.

    Une valeur vide signifie « ouvert tout de suite ». Sinon, seule la valeur
    d'un champ `datetime-local` (`AAAA-MM-JJTHH:MM`) est acceptée, avec une
    année entre MIN_OPENING_YEAR et MAX_OPENING_YEAR.

    Args:
        value: Valeur du champ envoyée par le formulaire, ou None.

    Returns:
        None pour une ouverture immédiate, la date UTC au format
        `AAAA-MM-JJ HH:MM:SS`, ou INVALID_OPENING_DATE.
    """
    if value is None or not value.strip():
        logger.debug("Opening date left empty: immediate opening")
        parsed_date = None
    else:
        try:
            local_date = datetime.strptime(value, OPENING_INPUT_FORMAT)
        except ValueError:
            logger.info("Malformed opening date refused")
            parsed_date = INVALID_OPENING_DATE
        else:
            if MIN_OPENING_YEAR <= local_date.year <= MAX_OPENING_YEAR:
                utc_date = local_date.replace(
                    tzinfo=PARIS_TIME_ZONE
                ).astimezone(timezone.utc)
                parsed_date = utc_date.strftime(OPENING_STORAGE_FORMAT)
                logger.debug("Opening date converted from Paris time to UTC")
            else:
                logger.info("Opening date refused: year out of range")
                parsed_date = INVALID_OPENING_DATE
    return parsed_date


def format_opening_date(utc_text: str | None) -> str | None:
    """Affiche une date UTC de la base en heure de Paris.

    Args:
        utc_text: Date `AAAA-MM-JJ HH:MM:SS` en UTC, ou None.

    Returns:
        La date lisible (« 30/11/2026 à 10:00 »), ou None sans date.
    """
    if utc_text is None:
        logger.debug("No opening date to display")
        displayed_date = None
    else:
        displayed_date = _to_paris(utc_text).strftime(OPENING_DISPLAY_FORMAT)
        logger.debug("Opening date formatted in Paris time")
    return displayed_date


def format_paris_date(utc_text: str | None) -> str | None:
    """Affiche le jour d'une date UTC de la base, en heure de Paris.

    Args:
        utc_text: Date `AAAA-MM-JJ HH:MM:SS` en UTC, ou None.

    Returns:
        Le jour (« 30/11/2026 »), ou None sans date.
    """
    if utc_text is None:
        logger.debug("No date to display")
        displayed_day = None
    else:
        displayed_day = _to_paris(utc_text).strftime(DAY_DISPLAY_FORMAT)
        logger.debug("Day formatted in Paris time")
    return displayed_day


def register_date_filters(app: Flask) -> None:
    """Rend l'affichage des dates de la base disponible dans les gabarits.

    `paris_date` donne le jour (« 30/11/2026 ») et `paris_datetime` le jour
    et l'heure (« 30/11/2026 à 10:00 »), en heure de Paris, comme les dates
    des certificats et des ouvertures de cours.

    Args:
        app: Application Flask dont les gabarits utilisent les filtres.

    Returns:
        None
    """
    app.add_template_filter(format_paris_date, "paris_date")
    app.add_template_filter(format_opening_date, "paris_datetime")
    logger.debug("Date filters registered")


def to_datetime_local(utc_text: str | None) -> str:
    """Prépare la valeur d'un champ `datetime-local` en heure de Paris.

    Args:
        utc_text: Date `AAAA-MM-JJ HH:MM:SS` en UTC, ou None.

    Returns:
        La valeur `AAAA-MM-JJTHH:MM`, ou une chaîne vide sans date.
    """
    if utc_text is None:
        logger.debug("No opening date to prefill")
        input_value = ""
    else:
        input_value = _to_paris(utc_text).strftime(OPENING_INPUT_FORMAT)
        logger.debug("Opening date prepared for a datetime-local field")
    return input_value


def is_in_future(utc_text: str | None) -> bool:
    """Indique si une date d'ouverture UTC n'est pas encore atteinte.

    Args:
        utc_text: Date `AAAA-MM-JJ HH:MM:SS` en UTC, ou None (tout de suite).

    Returns:
        True si la date est postérieure à maintenant, False sinon.
    """
    if utc_text is None:
        logger.debug("Immediate opening is not in the future")
        future = False
    else:
        now_text = datetime.now(timezone.utc).strftime(OPENING_STORAGE_FORMAT)
        future = utc_text > now_text
        logger.debug("Opening date in the future: %s", future)
    return future


def _to_paris(utc_text: str) -> datetime:
    """Lit une date UTC de la base et la convertit en heure de Paris.

    Args:
        utc_text: Date `AAAA-MM-JJ HH:MM:SS` en UTC.

    Returns:
        La même date, en heure de Paris.
    """
    utc_date = datetime.strptime(utc_text, OPENING_STORAGE_FORMAT).replace(
        tzinfo=timezone.utc
    )
    logger.debug("Opening date read from the database")
    return utc_date.astimezone(PARIS_TIME_ZONE)
