"""Vérifie la réinitialisation du mot de passe par l'administrateur (`services/password_reset.py`)."""

import logging
from contextlib import closing

import pytest
from werkzeug.security import check_password_hash

from backend.services import login_throttle
from backend.services.password_reset import (
    PasswordReset,
    PasswordResetError,
    PasswordResetProblem,
    reset_user_password,
)
from backend.services.users import find_login_account
from common.database import get_connection

OLD_PASSWORD = "Ancien-mot-de-passe-1"
STUDENT_EMAIL = "emma.martin@epitech.eu"

pytestmark = pytest.mark.usefixtures("fast_reset_hash")

@pytest.fixture
def public_id_of(database_file):
    def read(user_id):
        with closing(get_connection(database_file)) as connection:
            return connection.execute(
                "SELECT public_id FROM users WHERE id = ?", (user_id,)
            ).fetchone()[0]

    return read


def test_reset_gives_a_random_temporary_password_and_forces_its_change(
    app, create_user, public_id_of, read_account
):
    user_id = create_user(email=STUDENT_EMAIL, password=OLD_PASSWORD)
    old_hash, old_flag = read_account(user_id)

    with app.app_context():
        reset = reset_user_password(public_id_of(user_id))

    new_hash, new_flag = read_account(user_id)
    assert (old_flag, new_flag) == (0, 1)
    assert new_hash != old_hash
    assert check_password_hash(new_hash, reset.temporary_password)
    assert not check_password_hash(new_hash, OLD_PASSWORD)
    assert len(reset.temporary_password) >= 16
    assert (reset.first_name, reset.last_name, reset.email, reset.level) == (
        "Emma", "Martin", STUDENT_EMAIL, 0
    )


def test_two_resets_give_two_different_passwords(
    app, create_user, public_id_of
):
    user_id = create_user(email=STUDENT_EMAIL)
    with app.app_context():
        first = reset_user_password(public_id_of(user_id))
        second = reset_user_password(public_id_of(user_id))
    assert first.temporary_password != second.temporary_password


def test_a_teacher_can_be_reset(app, create_user, public_id_of, read_account):
    user_id = create_user(email="prof@epitech.eu", level=1)
    with app.app_context():
        reset = reset_user_password(public_id_of(user_id))
    assert (reset.level, read_account(user_id)[1]) == (1, 1)


def test_only_the_reset_account_is_modified(
    app, create_user, public_id_of, read_account
):
    target_id = create_user(email=STUDENT_EMAIL)
    other_id = create_user(email="lucas@epitech.eu")
    other_before = read_account(other_id)
    with app.app_context():
        reset_user_password(public_id_of(target_id))
    assert read_account(other_id) == other_before


def test_an_administrator_account_cannot_be_reset(
    app, create_user, public_id_of, read_account
):
    admin_id = create_user(email="admin@epitech.eu", level=2)
    before = read_account(admin_id)
    with app.app_context(), pytest.raises(PasswordResetError) as refusal:
        reset_user_password(public_id_of(admin_id))
    assert refusal.value.problem is PasswordResetProblem.NOT_RESETTABLE
    assert read_account(admin_id) == before


def test_an_unknown_account_is_not_found(app):
    with app.app_context(), pytest.raises(PasswordResetError) as refusal:
        reset_user_password("0" * 32)
    assert refusal.value.problem is PasswordResetProblem.NOT_FOUND


@pytest.mark.parametrize(
    "value",
    [None, "", "abc", "A" * 32, "0" * 31, "0" * 33, STUDENT_EMAIL, "1", "0" * 32 + "\n"],
)
def test_a_malformed_identifier_is_refused_before_any_lookup(
    app, create_user, read_account, value
):
    user_id = create_user(email=STUDENT_EMAIL)
    before = read_account(user_id)
    with app.app_context(), pytest.raises(PasswordResetError) as refusal:
        reset_user_password(value)
    assert refusal.value.problem is PasswordResetProblem.INVALID
    assert read_account(user_id) == before


def test_a_database_error_is_reported_and_nothing_is_written(empty_app):
    with empty_app.app_context(), pytest.raises(PasswordResetError) as refusal:
        reset_user_password("0" * 32)
    assert refusal.value.problem is PasswordResetProblem.STORAGE


def test_the_password_and_its_hash_are_never_logged_nor_printed(
    app, create_user, public_id_of, read_account, caplog
):
    user_id = create_user(email=STUDENT_EMAIL)
    with caplog.at_level(logging.DEBUG):
        with app.app_context():
            reset = reset_user_password(public_id_of(user_id))
    password_hash, _ = read_account(user_id)
    assert reset.temporary_password not in caplog.text
    assert password_hash not in caplog.text
    assert reset.temporary_password not in repr(reset)
    assert reset.temporary_password not in str(reset)
    assert STUDENT_EMAIL not in caplog.text


def test_the_result_hides_the_password_in_its_representation():
    reset = PasswordReset("Emma", "Martin", STUDENT_EMAIL, 0, "Secret-Temporaire-1")
    assert "Secret-Temporaire-1" not in repr(reset)


def test_a_reset_revokes_the_known_device_token_of_the_account(
    app, create_user, public_id_of
):
    user_id = create_user(email=STUDENT_EMAIL, password=OLD_PASSWORD)
    with app.app_context():
        old_hash = find_login_account(STUDENT_EMAIL)["password_hash"]
        account_key = login_throttle._throttle_key(
            login_throttle.ACCOUNT_SCOPE, STUDENT_EMAIL
        )
        token = login_throttle.issue_known_device_token(account_key, old_hash)
        settings = login_throttle._settings()
        now = login_throttle.current_time()
        assert login_throttle._known_device_id(
            token, STUDENT_EMAIL, account_key, now, settings
        )

        reset_user_password(public_id_of(user_id))

        assert login_throttle._known_device_id(
            token, STUDENT_EMAIL, account_key, now, settings
        ) is None
