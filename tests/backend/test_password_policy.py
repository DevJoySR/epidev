"""Vérifie les règles de robustesse de `backend/password_policy.py`."""
import logging

import pytest

from backend.messages import (
    FIRST_PASSWORD_MISMATCH_ERROR,
    FIRST_PASSWORD_MISSING_FIELDS_ERROR,
    FIRST_PASSWORD_TOO_LONG_ERROR,
    FIRST_PASSWORD_TOO_SHORT_ERROR,
    FIRST_PASSWORD_WEAK_ERROR,
)
from backend.password_policy import (
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    check_new_password,
)

LOGGER_NAME = "backend.password_policy"
VALID_PASSWORD = "Nouveau-mot-de-passe-42"


@pytest.mark.parametrize(
    "password",
    [
        VALID_PASSWORD,
        "a1" * (MIN_PASSWORD_LENGTH // 2),  # longueur minimale exacte
        "a" * (MAX_PASSWORD_LENGTH - 1) + "1",  # longueur maximale exacte
        "phrase de passe avec des espaces 2026",
        "Éléphant-à-l'écoute-7",
        "mdp-sans-majuscule-ni-symbole-3",
    ],
)
def test_a_reasonable_password_is_accepted(password):
    assert check_new_password(password, password) is None


@pytest.mark.parametrize(
    ("password", "confirmation", "error"),
    [
        ("", "", FIRST_PASSWORD_MISSING_FIELDS_ERROR),
        (VALID_PASSWORD, "", FIRST_PASSWORD_MISSING_FIELDS_ERROR),
        ("", VALID_PASSWORD, FIRST_PASSWORD_MISSING_FIELDS_ERROR),
        (VALID_PASSWORD, VALID_PASSWORD + "x", FIRST_PASSWORD_MISMATCH_ERROR),
        # la confirmation est comparée telle quelle, sans retirer d'espace
        (VALID_PASSWORD, VALID_PASSWORD + " ", FIRST_PASSWORD_MISMATCH_ERROR),
        (
            VALID_PASSWORD,
            VALID_PASSWORD.upper(),
            FIRST_PASSWORD_MISMATCH_ERROR,
        ),
    ],
)
def test_missing_or_different_confirmation_is_refused(
    password, confirmation, error
):
    assert check_new_password(password, confirmation) == error


def test_a_password_shorter_than_the_minimum_is_refused():
    password = ("a1" * (MIN_PASSWORD_LENGTH // 2))[:-1]

    assert check_new_password(password, password) == (
        FIRST_PASSWORD_TOO_SHORT_ERROR.format(min_length=MIN_PASSWORD_LENGTH)
    )


def test_a_password_longer_than_the_maximum_is_refused():
    password = "a" * MAX_PASSWORD_LENGTH + "1"

    assert check_new_password(password, password) == (
        FIRST_PASSWORD_TOO_LONG_ERROR.format(max_length=MAX_PASSWORD_LENGTH)
    )


@pytest.mark.parametrize(
    "password",
    [
        "uniquement-des-lettres",
        "1234567890123",
        " " * MIN_PASSWORD_LENGTH,
        "-" * MIN_PASSWORD_LENGTH,
        "!!!!!!????????",
    ],
)
def test_a_password_without_a_letter_and_a_digit_is_refused(password):
    assert check_new_password(password, password) == FIRST_PASSWORD_WEAK_ERROR


def test_the_mismatch_is_reported_before_the_other_rules():
    # deux saisies différentes et trop courtes : l'écart est dit en premier
    assert check_new_password("abc1", "abc2") == FIRST_PASSWORD_MISMATCH_ERROR


def test_the_password_is_never_logged(caplog):
    secret = "Tres-secret-Zq81-xyz"
    short_secret = "Zq9-xy"

    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        check_new_password(secret, secret)
        check_new_password(secret, secret + "1")
        check_new_password(short_secret, short_secret)

    assert caplog.messages
    assert secret not in caplog.text
    assert short_secret not in caplog.text
