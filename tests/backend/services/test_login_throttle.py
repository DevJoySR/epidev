"""Vérifie le limiteur des tentatives de connexion de `backend.services.login_throttle`."""
import logging
import multiprocessing
import sqlite3
import threading
from contextlib import closing
from pathlib import Path

import pytest
from flask import Flask
from werkzeug.security import generate_password_hash

from backend import create_app
from backend.services import login_throttle
from backend.services.login_throttle import (
    MAX_FAILURES_PER_ACCOUNT_AND_IP_SETTING,
    MAX_FAILURES_PER_ACCOUNT_SETTING,
    MAX_FAILURES_PER_IP_SETTING,
    TRUSTED_DEVICE_DAYS_SETTING,
    WINDOW_SECONDS_SETTING,
    LoginAttempt,
    issue_known_device_token,
    record_successful_login,
    reserve_login_attempt,
)
from backend.services.users import (
    FirstPasswordOutcome,
    find_login_account,
    session_credential,
    set_first_password,
)
from common.database import get_connection

LOGGER_NAME = "backend.services.login_throttle"
VICTIM_EMAIL = "emma.martin@epitech.eu"
OTHER_EMAIL = "lucas.bernard@epitech.eu"
SCHOOL_IP = "203.0.113.10"
OTHER_IP = "198.51.100.7"
START_TIME = 1_800_000_000.0
WINDOW = 900
PAIR_LIMIT = 5
IP_LIMIT = 30
ACCOUNT_LIMIT = 10


class ControlledClock:
    """Horloge des tests : avance seulement quand le test le demande."""

    def __init__(self) -> None:
        self.now = START_TIME

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> ControlledClock:
    controlled_clock = ControlledClock()
    monkeypatch.setattr(login_throttle, "current_time", controlled_clock)
    return controlled_clock


@pytest.fixture(autouse=True)
def accounts(create_user) -> None:
    # un cookie d'appareil n'est valable que pour un compte réel : il est
    # lié au hash de son mot de passe
    create_user(email=VICTIM_EMAIL)
    create_user(email=OTHER_EMAIL)


@pytest.fixture
def app_context(app: Flask):
    with app.app_context():
        yield app


def attempt(ip: str = SCHOOL_IP, email: str = VICTIM_EMAIL, device: str | None = None) -> LoginAttempt:
    return reserve_login_attempt(ip, email, device)


def fail(times: int, ip: str = SCHOOL_IP, email: str = VICTIM_EMAIL, device: str | None = None) -> list[LoginAttempt]:
    # chaque tentative réservée et jamais confirmée compte comme un échec
    return [attempt(ip, email, device) for _ in range(times)]


def log_in(ip: str = SCHOOL_IP, email: str = VICTIM_EMAIL, device: str | None = None) -> str:
    # connexion réussie : rend le cookie d'appareil connu, lié au hash actuel
    password_hash = find_login_account(email)["password_hash"]
    return record_successful_login(attempt(ip, email, device), password_hash)


def change_password_hash(database_file: Path, email: str, new_hash: str) -> None:
    with closing(get_connection(database_file)) as connection, connection:
        connection.execute(
            "UPDATE users SET password_hash = :hash WHERE email = :email",
            {"hash": new_hash, "email": email},
        )


def table_rows(database_file: Path) -> list[sqlite3.Row]:
    with closing(get_connection(database_file)) as connection:
        return connection.execute("SELECT * FROM login_failures").fetchall()


def app_with(database_file: Path, upload_folder: Path, **settings) -> Flask:
    return create_app(
        {
            "SECRET_KEY": settings.pop("SECRET_KEY", "test-secret"),
            "TESTING": True,
            "DATABASE": str(database_file),
            "UPLOAD_FOLDER": str(upload_folder),
            **settings,
        }
    )


def test_attempts_under_the_pair_limit_are_all_allowed(app_context, clock):
    attempts = fail(PAIR_LIMIT)
    assert all(item.allowed for item in attempts)
    assert {item.retry_after for item in attempts} == {0}


def test_attempt_over_the_pair_limit_is_refused_until_the_window_ends(app_context, clock):
    fail(PAIR_LIMIT)
    clock.advance(60)
    refused = attempt()
    assert not refused.allowed
    assert refused.failure_id is None
    # le premier des cinq échecs sort de la fenêtre 15 min après lui
    assert refused.retry_after == WINDOW - 60


def test_refused_attempts_do_not_extend_the_block(app_context, clock, database_file):
    fail(PAIR_LIMIT)
    for _ in range(20):
        clock.advance(10)
        assert not attempt().allowed
    assert len(table_rows(database_file)) == PAIR_LIMIT


def test_block_ends_when_the_window_slides(app_context, clock):
    fail(PAIR_LIMIT)
    clock.advance(WINDOW - 1)
    assert not attempt().allowed
    clock.advance(1)
    assert attempt().allowed


def test_window_is_sliding_and_not_fixed(app_context, clock):
    fail(PAIR_LIMIT - 1)
    clock.advance(WINDOW - 10)
    fail(1)
    assert not attempt().allowed
    clock.advance(10)
    # les quatre premiers sont sortis : un seul échec reste dans la fenêtre
    assert attempt().allowed


def test_success_clears_the_failures_of_its_source(app_context, clock, database_file):
    fail(PAIR_LIMIT - 1)
    log_in()
    assert table_rows(database_file) == []
    assert all(item.allowed for item in fail(PAIR_LIMIT))


def test_other_accounts_behind_the_same_ip_are_not_blocked_by_the_pair_limit(app_context, clock):
    fail(PAIR_LIMIT)
    assert not attempt().allowed
    assert attempt(email=OTHER_EMAIL).allowed


def test_spraying_many_accounts_from_one_ip_hits_the_ip_limit(app_context, clock):
    for i in range(IP_LIMIT):
        assert attempt(email=f"compte{i}@epitech.eu").allowed
    assert not attempt(email="nouveau@epitech.eu").allowed
    assert attempt(OTHER_IP, "nouveau@epitech.eu").allowed


def test_distributed_attack_on_one_account_hits_the_account_limit(app_context, clock):
    for i in range(ACCOUNT_LIMIT):
        assert attempt(f"192.0.2.{i}").allowed
    refused = attempt("192.0.2.200")
    assert not refused.allowed
    assert refused.retry_after == WINDOW


def test_known_account_gets_the_same_answer_as_any_other_once_the_ip_is_blocked(
    app_context, clock
):
    # régression de la revue : un compte déjà connecté depuis cette IP ne
    # doit pas répondre autrement qu'une adresse inconnue (oracle)
    log_in()
    clock.advance(60)
    for i in range(IP_LIMIT):
        attempt(email=f"fictif{i}@epitech.eu")
    known = attempt(email=VICTIM_EMAIL)
    unknown = attempt(email="jamais-vu@epitech.eu")
    assert (known.allowed, known.retry_after) == (unknown.allowed, unknown.retry_after)
    assert not known.allowed


def test_known_device_of_the_owner_escapes_the_account_limit(app_context, clock):
    device = log_in()
    clock.advance(60)
    for i in range(ACCOUNT_LIMIT):
        attempt(f"192.0.2.{i}")
    assert not attempt("192.0.2.200").allowed
    # le titulaire passe depuis son navigateur, même d'un autre réseau
    assert attempt(OTHER_IP, device=device).allowed


def test_known_device_escapes_the_ip_limit(app_context, clock):
    device = log_in()
    for i in range(IP_LIMIT):
        attempt(email=f"compte{i}@epitech.eu")
    assert not attempt(email=OTHER_EMAIL).allowed
    assert attempt(device=device).allowed


def test_failures_of_a_third_party_do_not_block_a_known_device(app_context, clock):
    device = log_in()
    # un tiers derrière la même IP épuise le couple IP + compte
    fail(PAIR_LIMIT)
    assert not attempt().allowed
    assert attempt(device=device).allowed


def test_known_device_still_has_its_own_pair_limit(app_context, clock):
    device = log_in()
    fail(PAIR_LIMIT, device=device)
    refused = attempt(device=device)
    assert not refused.allowed
    assert refused.retry_after == WINDOW


def test_device_token_only_works_for_its_own_account(app_context, clock):
    device = log_in(email=OTHER_EMAIL)
    for i in range(ACCOUNT_LIMIT):
        attempt(f"192.0.2.{i}")
    assert not attempt(OTHER_IP, device=device).allowed


@pytest.mark.parametrize(
    "forge",
    [
        lambda token: token[:-1] + ("0" if token[-1] != "0" else "1"),
        lambda token: "autre-appareil" + token[token.index("."):],
        lambda token: token.rsplit(".", 2)[0] + ".9999999999." + token.rsplit(".", 1)[1],
        lambda token: token + ".en-trop",
        lambda token: "é" * 10,
        lambda token: "",
    ],
)
def test_tampered_or_malformed_device_token_is_ignored(app_context, clock, forge):
    device = log_in()
    for i in range(ACCOUNT_LIMIT):
        attempt(f"192.0.2.{i}")
    assert not attempt(OTHER_IP, device=forge(device)).allowed


def test_device_token_expires(app_context, clock):
    device = log_in()
    clock.advance(30 * 24 * 3600)
    for i in range(ACCOUNT_LIMIT):
        attempt(f"192.0.2.{i}")
    assert not attempt(OTHER_IP, device=device).allowed


def test_device_token_contains_no_email_or_address(app_context, clock):
    device = log_in()
    for clear_value in (VICTIM_EMAIL, "emma", SCHOOL_IP):
        assert clear_value not in device


def test_device_token_signed_with_another_secret_is_ignored(
    database_file, upload_folder, clock
):
    with app_with(database_file, upload_folder, SECRET_KEY="ancien-secret").app_context():
        device = log_in()
    with app_with(database_file, upload_folder, SECRET_KEY="nouveau-secret").app_context():
        for i in range(ACCOUNT_LIMIT):
            attempt(f"192.0.2.{i}")
        assert not attempt(OTHER_IP, device=device).allowed


def test_zero_trusted_days_disables_known_devices(database_file, upload_folder, clock):
    app = app_with(database_file, upload_folder, **{TRUSTED_DEVICE_DAYS_SETTING: 0})
    with app.app_context():
        assert log_in() is None
        assert issue_known_device_token("cle", "hash") is None


def test_limits_come_from_the_configuration(database_file, upload_folder, clock):
    app = app_with(
        database_file,
        upload_folder,
        **{
            MAX_FAILURES_PER_ACCOUNT_AND_IP_SETTING: 2,
            MAX_FAILURES_PER_IP_SETTING: 3,
            MAX_FAILURES_PER_ACCOUNT_SETTING: 4,
            WINDOW_SECONDS_SETTING: 60,
        },
    )
    with app.app_context():
        fail(2)
        refused = attempt()
        assert not refused.allowed
        assert refused.retry_after == 60
        clock.advance(60)
        assert attempt().allowed


def test_expired_failures_are_deleted_by_the_next_attempt(app_context, clock, database_file):
    fail(3)
    fail(2, ip=OTHER_IP, email=OTHER_EMAIL)
    clock.advance(WINDOW)
    attempt("192.0.2.1", "tiers@epitech.eu")
    assert len(table_rows(database_file)) == 1


def test_failures_dated_in_the_future_are_purged(app_context, clock, database_file):
    # horloge reculée d'une heure : les échecs « futurs » ne bloquent plus
    fail(PAIR_LIMIT)
    clock.advance(-3600)
    allowed = attempt()
    assert allowed.allowed
    assert len(table_rows(database_file)) == 1


def test_slightly_late_clock_of_another_process_purges_nothing(
    app_context, clock, database_file
):
    # un processus lit l'heure avant le verrou : un léger retard ne doit
    # pas effacer les échecs que les autres viennent d'écrire
    fail(PAIR_LIMIT)
    clock.advance(-0.5)
    assert not attempt().allowed
    assert len(table_rows(database_file)) == PAIR_LIMIT


def test_stored_rows_contain_no_address_email_or_password(app_context, clock, database_file):
    fail(2)
    rows = table_rows(database_file)
    stored = " ".join(str(value) for row in rows for value in tuple(row))
    for clear_value in (SCHOOL_IP, VICTIM_EMAIL, "emma", "203.0.113"):
        assert clear_value not in stored
    assert {len(row["source_key"]) for row in rows} == {64}


def test_keys_depend_on_the_secret_key(database_file, upload_folder, clock):
    def key_with(secret: str) -> str:
        with app_with(database_file, upload_folder, SECRET_KEY=secret).app_context():
            return attempt().account_key

    assert key_with("premier-secret") != key_with("second-secret")


def test_ip_and_account_keys_never_collide(app_context, clock):
    same_value = attempt("10.0.0.1", "10.0.0.1")
    assert same_value.source_key != same_value.account_key


def test_ipv6_addresses_of_the_same_64_network_are_counted_together(app_context, clock):
    for i in range(PAIR_LIMIT):
        attempt(f"2001:db8:1:2::{i + 1:x}")
    assert not attempt("2001:db8:1:2:ffff::9").allowed
    assert attempt("2001:db8:1:3::1").allowed


def test_ipv4_mapped_address_counts_as_the_ipv4_address(app_context, clock):
    fail(PAIR_LIMIT)
    assert not attempt(f"::ffff:{SCHOOL_IP}").allowed


def test_missing_client_address_is_counted_as_unknown(app_context, clock):
    for _ in range(PAIR_LIMIT):
        attempt(None)
    assert not attempt("").allowed


def test_address_that_is_not_an_ip_is_refused(app_context, clock, database_file):
    with pytest.raises(ValueError):
        attempt("forged, 1.2.3.4")
    assert table_rows(database_file) == []


def test_counters_survive_a_restart_of_the_application(database_file, upload_folder, clock):
    with app_with(database_file, upload_folder).app_context():
        fail(PAIR_LIMIT)
    with app_with(database_file, upload_folder).app_context():
        assert not attempt().allowed


def test_concurrent_attempts_never_exceed_the_limit(app, clock, database_file):
    results: list[bool] = []
    lock = threading.Lock()
    barrier = threading.Barrier(20)

    def attempt_once() -> None:
        with app.app_context():
            barrier.wait()
            allowed = attempt().allowed
        with lock:
            results.append(allowed)

    threads = [threading.Thread(target=attempt_once) for _ in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert results.count(True) == PAIR_LIMIT
    assert len(table_rows(database_file)) == PAIR_LIMIT


def _attempt_in_another_process(database_file: str, results, barrier) -> None:
    app = create_app(
        {
            "SECRET_KEY": "test-secret",
            "TESTING": True,
            "DATABASE": database_file,
            "UPLOAD_FOLDER": database_file + "-uploads",
        }
    )
    with app.app_context():
        # tous les processus tentent au même instant
        barrier.wait(timeout=60)
        results.put(reserve_login_attempt(SCHOOL_IP, VICTIM_EMAIL, None).allowed)


def test_attempts_from_several_processes_share_the_same_limit(database_file):
    context = multiprocessing.get_context("spawn")
    results = context.Queue()
    barrier = context.Barrier(8)
    processes = [
        context.Process(
            target=_attempt_in_another_process,
            args=(str(database_file), results, barrier),
        )
        for _ in range(8)
    ]
    for process in processes:
        process.start()
    for process in processes:
        process.join(timeout=60)
    allowed = [results.get(timeout=5) for _ in processes]
    assert allowed.count(True) == PAIR_LIMIT
    assert len(table_rows(database_file)) == PAIR_LIMIT


def test_database_error_while_reserving_is_raised_and_logged(empty_app, clock, caplog):
    with empty_app.app_context(), caplog.at_level(logging.ERROR, logger=LOGGER_NAME):
        with pytest.raises(sqlite3.OperationalError):
            attempt()
    assert "Failed to reserve a login attempt" in caplog.text


def test_database_error_while_recording_a_success_writes_nothing(
    app, clock, database_file, monkeypatch
):
    with app.app_context():
        reserved = attempt()
        original_load_query = login_throttle.load_query

        def broken_pair_delete(name: str) -> str:
            if name == "login_throttle/delete_login_failures_by_source_and_account":
                return "DELETE FROM missing_table"
            return original_load_query(name)

        monkeypatch.setattr(login_throttle, "load_query", broken_pair_delete)
        with pytest.raises(sqlite3.OperationalError):
            record_successful_login(reserved, "hash")
    # la transaction est annulée : la tentative reste comptée comme un échec
    assert len(table_rows(database_file)) == 1


def test_logs_never_contain_the_address_the_email_or_the_token(app_context, clock, caplog):
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        fail(PAIR_LIMIT + 1)
        device = log_in(OTHER_IP, OTHER_EMAIL)
        attempt(OTHER_IP, OTHER_EMAIL, device)
    for clear_value in (SCHOOL_IP, VICTIM_EMAIL, OTHER_IP, OTHER_EMAIL, device):
        assert clear_value not in caplog.text


def block_account_from_elsewhere() -> None:
    # attaque répartie : la limite par compte est atteinte
    for i in range(ACCOUNT_LIMIT):
        attempt(f"192.0.2.{i}")


def test_password_change_revokes_the_device_token(app_context, clock, database_file):
    device = log_in()
    change_password_hash(database_file, VICTIM_EMAIL, generate_password_hash("Nouveau-1", method="pbkdf2:sha256:1000"))
    block_account_from_elsewhere()
    assert not attempt(OTHER_IP, device=device).allowed


def test_first_password_saved_revokes_the_token_of_the_temporary_one(
    app, clock, create_user, database_file, fast_first_password_hash
):
    user_id = create_user(email="nouveau@epitech.eu", password="Temporaire-2026-xK", must_change_password=1)
    with app.app_context():
        device = log_in(email="nouveau@epitech.eu")
        credential = session_credential(find_login_account("nouveau@epitech.eu")["password_hash"])
        assert set_first_password(user_id, "Choisi-par-moi-42", credential) == FirstPasswordOutcome.SAVED
        for i in range(ACCOUNT_LIMIT):
            attempt(f"192.0.2.{i}", "nouveau@epitech.eu")
        assert not attempt(OTHER_IP, "nouveau@epitech.eu", device).allowed


def test_new_token_works_again_after_the_password_change(app_context, clock, database_file):
    log_in()
    change_password_hash(database_file, VICTIM_EMAIL, generate_password_hash("Nouveau-1", method="pbkdf2:sha256:1000"))
    device = log_in()
    block_account_from_elsewhere()
    assert attempt(OTHER_IP, device=device).allowed


def test_deleted_account_invalidates_the_device_token(app_context, clock, database_file):
    device = log_in()
    with closing(get_connection(database_file)) as connection, connection:
        connection.execute("DELETE FROM users WHERE email = :email", {"email": VICTIM_EMAIL})
    block_account_from_elsewhere()
    assert not attempt(OTHER_IP, device=device).allowed


def test_device_token_holds_neither_the_hash_nor_its_fingerprint(app_context, clock):
    device = log_in()
    password_hash = find_login_account(VICTIM_EMAIL)["password_hash"]
    salt, digest = password_hash.split("$")[1:]
    for secret in (password_hash, salt, digest, digest[:16]):
        assert secret not in device
    # identifiant, clé du compte, date, signature : rien d'autre
    assert len(device.split(".")) == 4


def test_signature_of_one_account_does_not_fit_another(app_context, clock):
    # même en recopiant la clé du compte visé, la signature reste celle de
    # l'autre compte (et de son mot de passe)
    other_device = log_in(email=OTHER_EMAIL)
    device_id, _, issued_at, signature = other_device.split(".")
    victim_key = attempt(email=VICTIM_EMAIL).account_key
    grafted = ".".join((device_id, victim_key, issued_at, signature))
    block_account_from_elsewhere()
    assert not attempt(OTHER_IP, device=grafted).allowed


def test_account_is_read_only_for_a_well_formed_token_of_this_account(
    app_context, clock, monkeypatch
):
    device = log_in(email=OTHER_EMAIL)
    reads = []
    monkeypatch.setattr(
        login_throttle, "find_login_account",
        lambda email: reads.append(email) or find_login_account(email),
    )
    attempt()
    attempt(device="n.importe.quoi.ici")
    attempt(device=device)
    # aucun des trois cookies ne vise ce compte : aucune lecture, donc rien
    # ne dépend de l'existence du compte
    assert reads == []
    attempt(email=OTHER_EMAIL, device=device)
    assert reads == [OTHER_EMAIL]


@pytest.mark.parametrize("issued_at", ["١٨٠٠٠٠٠٠٠٠", "9" * 40, "-1", "1e9", " 1800000000"])
def test_issue_date_must_be_a_short_ascii_number(app_context, clock, issued_at):
    device = log_in()
    parts = device.split(".")
    parts[2] = issued_at
    block_account_from_elsewhere()
    assert not attempt(OTHER_IP, device=".".join(parts)).allowed


def test_device_token_issued_in_the_future_is_ignored(app_context, clock):
    clock.advance(3600)
    device = log_in()
    clock.advance(-3600)
    block_account_from_elsewhere()
    assert not attempt(OTHER_IP, device=device).allowed


def test_device_token_expires_exactly_after_the_configured_days(
    database_file, upload_folder, clock
):
    with app_with(database_file, upload_folder, **{TRUSTED_DEVICE_DAYS_SETTING: 2}).app_context():
        device = log_in()
        clock.advance(2 * 24 * 3600 - 1)
        block_account_from_elsewhere()
        assert attempt(OTHER_IP, device=device).allowed
        clock.advance(1)
        assert not attempt("198.51.100.8", device=device).allowed
