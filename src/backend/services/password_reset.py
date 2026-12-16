"""Réinitialisation du mot de passe d'un compte par l'administrateur (A09).

L'administrateur donne à un élève ou à un professeur un nouveau mot de passe
temporaire, affiché une seule fois. Le compte retombe dans l'état d'un compte
importé (`must_change_password = 1`, SCRUM-12) : il n'ouvre plus que le
formulaire du premier mot de passe. Le changement de hash révoque aussi les
cookies d'appareil connu déjà émis (voir `login_throttle`).
"""

import logging
import re
import secrets
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from enum import Enum

from flask import current_app
from werkzeug.security import generate_password_hash

from backend.services.user_import import TEMPORARY_PASSWORD_BYTES
from common.data_query import load_query
from common.database import get_connection

logger = logging.getLogger(__name__)

PUBLIC_ID_PATTERN = re.compile(r"[0-9a-f]{32}")
# Seuls les comptes que la page « Utilisateurs » liste peuvent être
# réinitialisés : un administrateur ne réinitialise ni les administrateurs ni
# lui-même (un administrateur oublié se recrée avec `flask create-admin`).
RESETTABLE_LEVELS = (0, 1)


class PasswordResetProblem(Enum):
    """Raison pour laquelle un mot de passe n'est pas réinitialisé."""

    INVALID = "invalid"
    NOT_FOUND = "not_found"
    NOT_RESETTABLE = "not_resettable"
    STORAGE = "storage"


class PasswordResetError(Exception):
    """Réinitialisation refusée ; le mot de passe du compte est inchangé."""

    def __init__(self, problem: PasswordResetProblem) -> None:
        """Garde la raison du refus, que la route traduit en message.

        Args:
            problem: Raison du refus.

        Returns:
            None
        """
        super().__init__(problem.name)
        self.problem = problem
        logger.debug("Password reset error created: %s", problem.name)


@dataclass(frozen=True)
class PasswordReset:
    """Résultat d'une réinitialisation, à montrer une seule fois."""

    first_name: str
    last_name: str
    email: str
    level: int
    # exclu de `repr` : le mot de passe ne doit jamais atteindre un journal
    temporary_password: str = field(repr=False)


def reset_user_password(public_id: str | None) -> PasswordReset:
    """Remplace le mot de passe d'un élève ou d'un professeur par un temporaire.

    Le mot de passe est aléatoire (`secrets`) et seul son hash est écrit,
    avec `must_change_password = 1`, en une seule instruction. Le hash est
    calculé avant d'ouvrir la transaction : l'écriture reste brève. Le
    compte est désigné par son identifiant public, jamais par son e-mail.

    Args:
        public_id: Identifiant public du compte, tel que le formulaire
            l'envoie.

    Returns:
        Le compte et son mot de passe temporaire en clair, à afficher une
        seule fois et à ne jamais journaliser.

    Raises:
        PasswordResetError: INVALID si l'identifiant est mal formé,
            NOT_FOUND si le compte n'existe pas, NOT_RESETTABLE si c'est un
            administrateur, STORAGE si la base refuse l'écriture.
    """
    if public_id is not None and PUBLIC_ID_PATTERN.fullmatch(public_id):
        temporary_password = secrets.token_urlsafe(TEMPORARY_PASSWORD_BYTES)
        password_hash = generate_password_hash(temporary_password)
        account = _store_temporary_password(public_id, password_hash)
    else:
        logger.warning("Password reset refused: malformed account identifier")
        raise PasswordResetError(PasswordResetProblem.INVALID)
    logger.info("Password reset for user %d", account["id"])
    return PasswordReset(
        first_name=account["first_name"],
        last_name=account["last_name"],
        email=account["email"],
        level=account["level"],
        temporary_password=temporary_password,
    )


def _store_temporary_password(
    public_id: str, password_hash: str
) -> sqlite3.Row:
    """Écrit le hash temporaire du compte, après avoir contrôlé son niveau.

    Args:
        public_id: Identifiant public du compte, déjà vérifié.
        password_hash: Hash du mot de passe temporaire.

    Returns:
        La ligne du compte lue avant l'écriture (sans mot de passe).

    Raises:
        PasswordResetError: NOT_FOUND, NOT_RESETTABLE ou STORAGE ; rien
            n'est alors écrit.
    """
    try:
        with closing(
            get_connection(current_app.config["DATABASE"])
        ) as connection:
            # `with connection` valide l'écriture, ou l'annule en cas d'erreur
            with connection:
                account = connection.execute(
                    load_query("users/get_user_by_public_id"),
                    {"public_id": public_id},
                ).fetchone()
                _check_resettable(account)
                updated = connection.execute(
                    load_query("users/update_user_temporary_password"),
                    {"id": account["id"], "password_hash": password_hash},
                ).rowcount
    except sqlite3.Error as err:
        logger.exception("Password reset could not be stored")
        raise PasswordResetError(PasswordResetProblem.STORAGE) from err
    if updated == 1:
        logger.debug("Temporary password stored")
    else:
        logger.warning("Password reset lost: the account disappeared")
        raise PasswordResetError(PasswordResetProblem.NOT_FOUND)
    return account


def _check_resettable(account: sqlite3.Row | None) -> None:
    """Refuse un compte inconnu ou dont le niveau ne se réinitialise pas.

    Args:
        account: Ligne du compte, ou None s'il n'existe pas.

    Returns:
        None

    Raises:
        PasswordResetError: NOT_FOUND si le compte n'existe pas,
            NOT_RESETTABLE si c'est un administrateur.
    """
    if account is None:
        logger.info("Password reset refused: unknown account")
        raise PasswordResetError(PasswordResetProblem.NOT_FOUND)
    elif account["level"] in RESETTABLE_LEVELS:
        logger.debug("Account can be reset")
    else:
        logger.warning("Password reset refused: administrator account")
        raise PasswordResetError(PasswordResetProblem.NOT_RESETTABLE)
