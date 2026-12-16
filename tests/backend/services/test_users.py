"""Vérifie les accès à la table `users` de `backend.services.users`."""
import logging
import sqlite3
import threading
from contextlib import closing
from pathlib import Path

import pytest
from werkzeug.security import check_password_hash, generate_password_hash

from backend import create_app
from backend.services.users import (
    FirstPasswordOutcome,
    authenticate_user,
    find_session_user,
    find_user_by_id,
    get_dummy_password_hash,
    renewed_session_credential,
    session_credential,
    set_first_password,
)
from common.data_query import load_query
from common.database import get_connection

LOGGER_NAME = "backend.services.users"
USER_EMAIL = "emma.martin@epitech.eu"
UNKNOWN_USER_ID = 999
TEMPORARY_PASSWORD = "Temporaire-2026-xK"
NEW_PASSWORD = "Nouveau-mot-de-passe-42"
# Le hash du mot de passe n'est jamais lu, mais l'identifiant public l'est.
USER_COLUMNS = {
    "id",
    "public_id",
    "email",
    "first_name",
    "last_name",
    "level",
    "group_id",
    "must_change_password",
}


@pytest.fixture
def opened_connections(monkeypatch):
    # chaque connexion ouverte par le service est notée avec le chemin de sa
    # base
    connections: list[tuple[Path, sqlite3.Connection]] = []

    def spying_get_connection(db_file):
        connection = get_connection(db_file)
        connections.append((Path(db_file), connection))
        return connection

    monkeypatch.setattr(
        "backend.services.users.get_connection", spying_get_connection
    )
    return connections


def find_user(app, user_id):
    with app.app_context():
        return find_user_by_id(user_id)


def test_find_user_by_id_returns_the_user_without_its_password_hash(
    app, create_user
):
    user_id = create_user(email=USER_EMAIL, level=1)

    user = find_user(app, user_id)

    assert set(user.keys()) == USER_COLUMNS
    assert user["id"] == user_id
    assert user["email"] == USER_EMAIL
    assert user["level"] == 1


def test_find_user_by_id_returns_the_right_user_among_several(
    app, create_user
):
    create_user(email="autre@epitech.eu", level=2)
    wanted_id = create_user(email=USER_EMAIL, level=0)
    create_user(email="troisieme@epitech.eu", level=1)

    user = find_user(app, wanted_id)

    assert (user["id"], user["level"]) == (wanted_id, 0)


def test_find_user_by_id_returns_none_for_an_unknown_id(app, create_user):
    create_user(email=USER_EMAIL)

    assert find_user(app, UNKNOWN_USER_ID) is None


@pytest.mark.parametrize("user_id", ["1 OR 1=1", "1; DROP TABLE users", None])
def test_find_user_by_id_treats_an_injection_as_plain_text(
    app, create_user, user_id
):
    create_user(email=USER_EMAIL)

    assert find_user(app, user_id) is None


def test_find_user_by_id_reads_the_configured_database(
    app, database_file, create_user, opened_connections
):
    user_id = create_user(email=USER_EMAIL)

    find_user(app, user_id)

    assert [path for path, _ in opened_connections] == [database_file]


def test_find_user_by_id_opens_one_connection_and_closes_it(
    app, create_user, opened_connections
):
    user_id = create_user(email=USER_EMAIL)

    find_user(app, user_id)

    assert len(opened_connections) == 1
    _, connection = opened_connections[0]
    with pytest.raises(sqlite3.ProgrammingError):
        connection.execute("SELECT 1")


def test_find_user_by_id_lets_a_database_error_through(empty_app):
    with pytest.raises(sqlite3.OperationalError):
        find_user(empty_app, 1)


def test_find_user_by_id_logs_a_database_error(empty_app, caplog):
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        with pytest.raises(sqlite3.OperationalError):
            find_user(empty_app, 1)

    errors = [
        record
        for record in caplog.records
        if record.name == LOGGER_NAME and record.levelno == logging.ERROR
    ]
    assert len(errors) == 1
    assert errors[0].getMessage().startswith("Failed to look up a user by id")


def test_find_user_by_id_logs_one_debug_message_without_personal_data(
    app, create_user, caplog
):
    user_id = create_user(email=USER_EMAIL)

    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        find_user(app, user_id)

    messages = [
        record.getMessage()
        for record in caplog.records
        if record.name == LOGGER_NAME
    ]
    assert messages == ["User looked up by id"]


# --- Premier mot de passe ---------------------------------------------------


CURRENT_PASSWORD = object()  # empreinte du mot de passe actuel du compte


def credential_now(app, user_id):
    # empreinte que la session d'une connexion réussie porte maintenant
    with closing(get_connection(app.config["DATABASE"])) as connection:
        row = connection.execute(
            "SELECT password_hash FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    with app.app_context():
        return session_credential(row[0]) if row else None


def save_first_password(
    app, user_id, password=NEW_PASSWORD, credential=CURRENT_PASSWORD
):
    if credential is CURRENT_PASSWORD:
        credential = credential_now(app, user_id)
    with app.app_context():
        return set_first_password(user_id, password, credential)


@pytest.fixture
def pending_user(create_user):
    # compte importé : mot de passe temporaire, à changer
    return create_user(
        email=USER_EMAIL,
        password=TEMPORARY_PASSWORD,
        must_change_password=1,
    )


def test_set_first_password_stores_the_hash_and_clears_the_flag(
    app, pending_user, read_account, fast_first_password_hash
):
    outcome = save_first_password(app, pending_user)

    stored_hash, must_change_password = read_account(pending_user)
    assert outcome is FirstPasswordOutcome.SAVED
    assert must_change_password == 0
    assert NEW_PASSWORD not in stored_hash
    assert check_password_hash(stored_hash, NEW_PASSWORD)
    assert not check_password_hash(stored_hash, TEMPORARY_PASSWORD)


def test_set_first_password_stores_a_salted_werkzeug_hash(
    app, create_user, read_account
):
    # sans hash rapide : c'est le hachage réel de l'application
    first_id = create_user(email="un@epitech.eu", must_change_password=1)
    second_id = create_user(email="deux@epitech.eu", must_change_password=1)

    save_first_password(app, first_id)
    save_first_password(app, second_id)

    first_hash, _ = read_account(first_id)
    second_hash, _ = read_account(second_id)
    assert first_hash.startswith(("scrypt:", "pbkdf2:"))
    assert first_hash != second_hash
    assert check_password_hash(first_hash, NEW_PASSWORD)


def test_set_first_password_refuses_the_temporary_password(
    app, pending_user, read_account, fast_first_password_hash
):
    stored_before = read_account(pending_user)

    outcome = save_first_password(app, pending_user, TEMPORARY_PASSWORD)

    assert outcome is FirstPasswordOutcome.SAME_AS_TEMPORARY
    assert read_account(pending_user) == stored_before


def test_set_first_password_writes_nothing_for_an_initialized_account(
    app, create_user, read_account, fast_first_password_hash
):
    user_id = create_user(email=USER_EMAIL, password=TEMPORARY_PASSWORD)
    stored_before = read_account(user_id)

    outcome = save_first_password(app, user_id)

    assert outcome is FirstPasswordOutcome.NOT_PENDING
    assert read_account(user_id) == stored_before


def test_set_first_password_for_an_unknown_account_writes_nothing(
    app, create_user, read_account, fast_first_password_hash
):
    other_id = create_user(email=USER_EMAIL, must_change_password=1)
    stored_before = read_account(other_id)

    outcome = save_first_password(app, UNKNOWN_USER_ID)

    assert outcome is FirstPasswordOutcome.NOT_PENDING
    assert read_account(other_id) == stored_before


def test_set_first_password_changes_only_the_given_account(
    app, create_user, pending_user, read_account, fast_first_password_hash
):
    neighbour_id = create_user(
        email="voisin@epitech.eu", must_change_password=1
    )
    neighbour_before = read_account(neighbour_id)

    save_first_password(app, pending_user)

    assert read_account(neighbour_id) == neighbour_before
    assert read_account(pending_user)[1] == 0


def test_set_first_password_keeps_a_temporary_password_reset_meanwhile(
    app, database_file, pending_user, read_account, monkeypatch,
    fast_first_password_hash,
):
    # entre la lecture du compte et l'écriture, un administrateur lui attribue
    # un nouveau mot de passe temporaire : l'écriture ne doit pas passer
    real_check_password_hash = check_password_hash

    def check_after_a_reset(password_hash, password):
        with closing(get_connection(database_file)) as connection:
            with connection:
                connection.execute(
                    load_query("users/update_user_temporary_password"),
                    {"id": pending_user, "password_hash": "hash-reinitialise"},
                )
        return real_check_password_hash(password_hash, password)

    monkeypatch.setattr(
        "backend.services.users.check_password_hash", check_after_a_reset
    )

    outcome = save_first_password(app, pending_user)

    assert outcome is FirstPasswordOutcome.NOT_PENDING
    assert read_account(pending_user) == ("hash-reinitialise", 1)


def test_concurrent_first_password_submissions_save_only_one_password(
    app, pending_user, read_account, monkeypatch, fast_first_password_hash
):
    # deux envois simultanés (deux onglets) : le second lit le compte, puis le
    # premier enregistre son mot de passe avant que le second n'écrive
    real_check_password_hash = check_password_hash
    first_outcomes = []
    interleaved = []

    def first_submission_wins_meanwhile(password_hash, password):
        if not interleaved:
            interleaved.append(True)
            first_outcomes.append(
                set_first_password(pending_user, "Premier-envoi-11", credential)
            )
        return real_check_password_hash(password_hash, password)

    credential = credential_now(app, pending_user)
    monkeypatch.setattr(
        "backend.services.users.check_password_hash",
        first_submission_wins_meanwhile,
    )

    with app.app_context():
        second_outcome = set_first_password(
            pending_user, "Second-envoi-22", credential
        )

    stored_hash, must_change_password = read_account(pending_user)
    assert first_outcomes == [FirstPasswordOutcome.SAVED]
    assert second_outcome is FirstPasswordOutcome.NOT_PENDING
    assert must_change_password == 0
    assert real_check_password_hash(stored_hash, "Premier-envoi-11")
    assert not real_check_password_hash(stored_hash, "Second-envoi-22")


def test_parallel_first_password_submissions_keep_a_consistent_account(
    app, pending_user, read_account, fast_first_password_hash
):
    # vrais fils d'exécution, chacun avec sa connexion : quel que soit
    # l'ordre, un seul mot de passe est enregistré, et c'est celui stocké
    passwords = [f"Envoi-parallele-{i:02d}" for i in range(8)]
    start_together = threading.Barrier(len(passwords))
    outcomes = {}
    credential = credential_now(app, pending_user)

    def submit(password):
        with app.app_context():
            start_together.wait()
            outcomes[password] = set_first_password(
                pending_user, password, credential
            )

    threads = [
        threading.Thread(target=submit, args=(password,))
        for password in passwords
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    saved = [
        password
        for password, outcome in outcomes.items()
        if outcome is FirstPasswordOutcome.SAVED
    ]
    stored_hash, must_change_password = read_account(pending_user)
    assert len(outcomes) == len(passwords)
    assert len(saved) == 1
    # les envois qui lisent le compte après l'enregistrement voient un
    # mot de passe qui n'est plus celui de leur session
    assert set(outcomes.values()) <= {
        FirstPasswordOutcome.SAVED,
        FirstPasswordOutcome.NOT_PENDING,
        FirstPasswordOutcome.SESSION_REVOKED,
    }
    assert must_change_password == 0
    assert check_password_hash(stored_hash, saved[0])


def test_set_first_password_is_all_or_nothing_when_the_database_fails(
    app, database_file, pending_user, read_account, caplog,
    fast_first_password_hash,
):
    # la base accepte l'UPDATE puis refuse de le valider : ni le hash ni
    # l'indicateur ne doivent rester modifiés
    stored_before = read_account(pending_user)
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                "CREATE TRIGGER refuse_user_updates AFTER UPDATE ON users"
                " BEGIN SELECT RAISE(ABORT, 'écriture refusée'); END"
            )

    with caplog.at_level(logging.ERROR, logger=LOGGER_NAME):
        with pytest.raises(sqlite3.Error):
            save_first_password(app, pending_user)

    assert read_account(pending_user) == stored_before
    assert caplog.messages == [
        "Failed to set the first password: écriture refusée"
    ]


def test_set_first_password_lets_a_database_error_through(empty_app, caplog):
    with caplog.at_level(logging.ERROR, logger=LOGGER_NAME):
        with pytest.raises(sqlite3.OperationalError):
            save_first_password(empty_app, 1, credential=None)

    assert len(caplog.messages) == 1
    assert caplog.messages[0].startswith("Failed to set the first password")


def test_set_first_password_opens_one_connection_and_closes_it(
    app, pending_user, opened_connections, fast_first_password_hash
):
    save_first_password(app, pending_user)

    assert len(opened_connections) == 1
    _, connection = opened_connections[0]
    with pytest.raises(sqlite3.ProgrammingError):
        connection.execute("SELECT 1")


def test_set_first_password_logs_neither_password_nor_hash(
    app, pending_user, read_account, caplog, fast_first_password_hash
):
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        save_first_password(app, pending_user, TEMPORARY_PASSWORD)
        save_first_password(app, pending_user)
        save_first_password(app, pending_user, "Autre-mot-de-passe-99")

    stored_hash, _ = read_account(pending_user)
    assert caplog.messages
    for secret in (
        NEW_PASSWORD, TEMPORARY_PASSWORD, "Autre-mot-de-passe-99",
        stored_hash, USER_EMAIL,
    ):
        assert secret not in caplog.text


def authenticate(app, email, password):
    with app.app_context():
        return authenticate_user(email, password)


def test_authenticate_user_returns_the_account_for_the_right_password(
    app, create_user
):
    user_id = create_user(email=USER_EMAIL, password=NEW_PASSWORD)
    user = authenticate(app, USER_EMAIL, NEW_PASSWORD)
    assert user["id"] == user_id


@pytest.mark.parametrize(
    ("email", "password"),
    [(USER_EMAIL, "Mauvais-mot-de-passe-1"), ("inconnu@epitech.eu", NEW_PASSWORD)],
)
def test_authenticate_user_returns_none_for_wrong_credentials(
    app, create_user, email, password
):
    create_user(email=USER_EMAIL, password=NEW_PASSWORD)
    assert authenticate(app, email, password) is None


def test_authenticate_user_lets_a_database_error_through(empty_app):
    with pytest.raises(sqlite3.OperationalError):
        authenticate(empty_app, USER_EMAIL, NEW_PASSWORD)


def test_dummy_hash_uses_the_method_and_parameters_of_real_hashes():
    method_of_real_hashes = generate_password_hash("x").split("$")[0]
    assert get_dummy_password_hash().split("$")[0] == method_of_real_hashes


def test_dummy_hash_is_a_valid_hash_that_matches_no_typed_password():
    for typed_password in ("", NEW_PASSWORD, "dummy", get_dummy_password_hash()):
        assert check_password_hash(get_dummy_password_hash(), typed_password) is False


def test_dummy_hash_is_computed_once_per_process(monkeypatch):
    get_dummy_password_hash()
    calls = []
    monkeypatch.setattr(
        "werkzeug.security.generate_password_hash",
        lambda password: calls.append(password) or "jamais-utilise",
    )
    first = get_dummy_password_hash()
    assert get_dummy_password_hash() is first
    assert calls == []


def test_dummy_hash_ignores_the_fast_hash_of_the_tests(fast_first_password_hash):
    # les tests remplacent le hachage du module par un hachage rapide : le
    # hash factice garde celui de Werkzeug
    get_dummy_password_hash.cache_clear()
    assert get_dummy_password_hash().startswith(
        generate_password_hash("x").split("$")[0]
    )


def test_authenticate_user_logs_nothing_personal(app, create_user, caplog):
    create_user(email=USER_EMAIL, password=NEW_PASSWORD)
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        authenticate(app, USER_EMAIL, "Mauvais-mot-de-passe-1")
        authenticate(app, "inconnu@epitech.eu", NEW_PASSWORD)
    for secret in (USER_EMAIL, "inconnu@epitech.eu", NEW_PASSWORD, "Mauvais"):
        assert secret not in caplog.text


# --- Session liée au mot de passe -------------------------------------------


def test_session_credential_depends_on_the_hash_and_on_the_secret_key(app, database_file, upload_folder):
    other_app = create_app({"SECRET_KEY": "autre-cle", "TESTING": True,
                            "DATABASE": str(database_file), "UPLOAD_FOLDER": str(upload_folder)})
    with app.app_context():
        first = session_credential("hash-1")
        again = session_credential("hash-1")
        second = session_credential("hash-2")
    with other_app.app_context():
        other_key = session_credential("hash-1")

    assert first == again
    assert len({first, second, other_key}) == 3
    assert "hash-1" not in first


def test_find_session_user_returns_the_account_without_its_hash(app, create_user):
    user_id = create_user(email=USER_EMAIL, level=1)
    credential = credential_now(app, user_id)

    with app.app_context():
        user = find_session_user(user_id, credential)

    assert set(user) == USER_COLUMNS
    assert (user["id"], user["level"]) == (user_id, 1)


@pytest.mark.parametrize("credential", [None, "", "0" * 64, 42, ["liste"], "é" * 64])
def test_find_session_user_refuses_a_missing_or_wrong_credential(app, create_user, credential):
    user_id = create_user(email=USER_EMAIL)

    with app.app_context():
        assert find_session_user(user_id, credential) is None


def test_find_session_user_refuses_a_session_opened_before_a_reset(
    app, database_file, create_user, caplog
):
    user_id = create_user(email=USER_EMAIL)
    credential = credential_now(app, user_id)
    with closing(get_connection(database_file)) as connection, connection:
        connection.execute(
            load_query("users/update_user_temporary_password"),
            {"id": user_id, "password_hash": "nouveau-hash-temporaire"},
        )

    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME), app.app_context():
        assert find_session_user(user_id, credential) is None

    assert "Session refused: password changed since it was opened" in caplog.messages
    assert credential not in caplog.text


def test_find_session_user_is_none_for_an_unknown_account(app):
    with app.app_context():
        assert find_session_user(UNKNOWN_USER_ID, "0" * 64) is None


def test_find_session_user_lets_a_database_error_through(empty_app):
    with empty_app.app_context(), pytest.raises(sqlite3.OperationalError):
        find_session_user(1, "0" * 64)


def test_renewed_session_credential_follows_the_chosen_password(
    app, pending_user, fast_first_password_hash
):
    save_first_password(app, pending_user)

    with app.app_context():
        renewed = renewed_session_credential(pending_user)

    assert renewed == credential_now(app, pending_user)


def test_renewed_session_credential_is_refused_after_a_new_reset(
    app, database_file, pending_user, fast_first_password_hash
):
    # premier mot de passe enregistré, puis réinitialisé avant que la session
    # ne soit rattachée : elle ne doit pas suivre le nouveau mot de passe
    save_first_password(app, pending_user)
    with closing(get_connection(database_file)) as connection, connection:
        connection.execute(
            load_query("users/update_user_temporary_password"),
            {"id": pending_user, "password_hash": "hash-reinitialise"},
        )

    with app.app_context():
        assert renewed_session_credential(pending_user) is None
        assert renewed_session_credential(UNKNOWN_USER_ID) is None


def test_set_first_password_refuses_a_session_opened_before_a_reset(
    app, database_file, pending_user, read_account, fast_first_password_hash
):
    # la session a été ouverte avec le mot de passe temporaire A, puis
    # l'administrateur en donne un autre : elle ne choisit rien
    old_credential = credential_now(app, pending_user)
    with closing(get_connection(database_file)) as connection, connection:
        connection.execute(
            load_query("users/update_user_temporary_password"),
            {"id": pending_user, "password_hash": "hash-reinitialise"},
        )

    outcome = save_first_password(app, pending_user, credential=old_credential)

    assert outcome is FirstPasswordOutcome.SESSION_REVOKED
    assert read_account(pending_user) == ("hash-reinitialise", 1)


@pytest.mark.parametrize("credential", [None, "faux"])
def test_set_first_password_refuses_a_session_without_valid_credential(
    app, pending_user, read_account, fast_first_password_hash, credential
):
    stored_before = read_account(pending_user)

    outcome = save_first_password(app, pending_user, credential=credential)

    assert outcome is FirstPasswordOutcome.SESSION_REVOKED
    assert read_account(pending_user) == stored_before
