"""Règles de robustesse du mot de passe choisi par un utilisateur."""

import logging

from backend.messages import (
    FIRST_PASSWORD_MISMATCH_ERROR,
    FIRST_PASSWORD_MISSING_FIELDS_ERROR,
    FIRST_PASSWORD_TOO_LONG_ERROR,
    FIRST_PASSWORD_TOO_SHORT_ERROR,
    FIRST_PASSWORD_WEAK_ERROR,
)

logger = logging.getLogger(__name__)

MIN_PASSWORD_LENGTH = 10
# Plafond contre les saisies démesurées : le hachage d'un mot de passe est
# volontairement lent.
MAX_PASSWORD_LENGTH = 128


def check_new_password(password: str, confirmation: str) -> str | None:
    """Vérifie un nouveau mot de passe et sa confirmation.

    Le mot de passe est pris tel quel, espaces compris. Il doit être
    identique à sa confirmation, compter entre `MIN_PASSWORD_LENGTH` et
    `MAX_PASSWORD_LENGTH` caractères et contenir au moins une lettre et un
    chiffre. Sa valeur n'est jamais journalisée.

    Args:
        password: Nouveau mot de passe saisi.
        confirmation: Confirmation saisie dans le second champ.

    Returns:
        Le message d'erreur à afficher, ou None si le mot de passe est
        accepté.
    """
    if not password or not confirmation:
        error = FIRST_PASSWORD_MISSING_FIELDS_ERROR
    elif password != confirmation:
        error = FIRST_PASSWORD_MISMATCH_ERROR
    elif len(password) < MIN_PASSWORD_LENGTH:
        error = FIRST_PASSWORD_TOO_SHORT_ERROR.format(
            min_length=MIN_PASSWORD_LENGTH
        )
    elif len(password) > MAX_PASSWORD_LENGTH:
        error = FIRST_PASSWORD_TOO_LONG_ERROR.format(
            max_length=MAX_PASSWORD_LENGTH
        )
    elif not _has_letter_and_digit(password):
        error = FIRST_PASSWORD_WEAK_ERROR
    else:
        error = None
    logger.debug("New password checked, accepted: %s", error is None)
    return error


def _has_letter_and_digit(password: str) -> bool:
    """Indique si le mot de passe contient une lettre et un chiffre.

    Args:
        password: Mot de passe à examiner.

    Returns:
        True s'il contient au moins une lettre et au moins un chiffre.
    """
    has_letter = any(character.isalpha() for character in password)
    has_digit = any(character.isdecimal() for character in password)
    logger.debug("Password composition checked")
    return has_letter and has_digit
