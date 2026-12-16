"""Limitation des tentatives de connexion : échecs récents gardés en base, appareils connus par cookie signé."""

import hashlib
import hmac
import ipaddress
import logging
import math
import secrets
import sqlite3
import time
from contextlib import closing
from dataclasses import dataclass

from flask import current_app

from backend.services.users import find_login_account
from common.data_query import load_query
from common.database import get_connection

logger = logging.getLogger(__name__)

# Clés de configuration (variables d'environnement du même nom, lues par
# `create_app`) et valeurs par défaut de la politique.
WINDOW_SECONDS_SETTING = "LOGIN_THROTTLE_WINDOW_SECONDS"
MAX_FAILURES_PER_ACCOUNT_AND_IP_SETTING = "LOGIN_MAX_FAILURES_PER_ACCOUNT_AND_IP"
MAX_FAILURES_PER_IP_SETTING = "LOGIN_MAX_FAILURES_PER_IP"
MAX_FAILURES_PER_ACCOUNT_SETTING = "LOGIN_MAX_FAILURES_PER_ACCOUNT"
TRUSTED_DEVICE_DAYS_SETTING = "LOGIN_TRUSTED_DEVICE_DAYS"
DEFAULT_SETTINGS = {
    WINDOW_SECONDS_SETTING: 15 * 60,
    MAX_FAILURES_PER_ACCOUNT_AND_IP_SETTING: 5,
    MAX_FAILURES_PER_IP_SETTING: 30,
    MAX_FAILURES_PER_ACCOUNT_SETTING: 10,
    TRUSTED_DEVICE_DAYS_SETTING: 30,
}
# Valeur minimale de chaque réglage : 0 jour désactive les appareils connus,
# tous les autres réglages valent au moins 1.
MINIMUM_SETTINGS = {
    WINDOW_SECONDS_SETTING: 1,
    MAX_FAILURES_PER_ACCOUNT_AND_IP_SETTING: 1,
    MAX_FAILURES_PER_IP_SETTING: 1,
    MAX_FAILURES_PER_ACCOUNT_SETTING: 1,
    TRUSTED_DEVICE_DAYS_SETTING: 0,
}
SECONDS_PER_DAY = 24 * 60 * 60
# Une machine IPv6 reçoit souvent tout un /64 : compter adresse par adresse
# laisserait un attaquant changer d'adresse à chaque essai.
IPV6_NETWORK_PREFIX = 64
UNKNOWN_ADDRESS = "unknown"
IP_SCOPE = "ip"
DEVICE_SCOPE = "device"
ACCOUNT_SCOPE = "account"
# Les clés stockées sont des HMAC : sans la clé secrète, la table ne
# redonne ni les adresses IP ni les adresses e-mail.
KEY_DERIVATION_LABEL = b"epidev-login-throttle"
# Cookie d'appareil connu : `<appareil>.<clé du compte>.<date>.<signature>`,
# posé après une connexion réussie (voir `issue_known_device_token`).
KNOWN_DEVICE_COOKIE = "epidev_known_device"
DEVICE_TOKEN_LABEL = b"epidev-known-device"
# Empreinte du mot de passe courant, mêlée à la signature du cookie (jamais
# écrite dans le cookie) : changer le mot de passe invalide les cookies.
CREDENTIAL_FINGERPRINT_LABEL = b"epidev-credential-fingerprint"
# Date d'émission : entier ASCII de 12 chiffres au plus (secondes Unix).
MAX_ISSUED_AT_DIGITS = 12
DEVICE_TOKEN_SEPARATOR = "."
DEVICE_TOKEN_PARTS = 4
DEVICE_ID_BYTES = 16
IMMEDIATE_TRANSACTION = "IMMEDIATE"


@dataclass(frozen=True)
class LoginAttempt:
    """Tentative de connexion réservée, ou refusée par le limiteur.

    Attributes:
        source_key: Clé HMAC de la source comptée : l'appareil connu si un
            cookie valide pour ce compte est présenté, sinon le réseau.
        account_key: Clé HMAC de l'adresse e-mail saisie.
        failure_id: Ligne de `login_failures` réservée pour cette tentative,
            ou None si elle est refusée.
        retry_after: Secondes à attendre avant un nouvel essai (0 si la
            tentative est acceptée).
    """

    source_key: str
    account_key: str
    failure_id: int | None
    retry_after: int

    @property
    def allowed(self) -> bool:
        """Indique si le mot de passe de cette tentative peut être vérifié.

        Returns:
            True si une ligne a été réservée, False si la tentative est
            refusée.
        """
        logger.debug("Login attempt allowed: %s", self.failure_id is not None)
        return self.failure_id is not None


def current_time() -> float:
    """Donne l'heure courante en secondes Unix.

    Point unique de lecture de l'horloge : les tests le remplacent pour
    avancer le temps sans attendre.

    Returns:
        L'horodatage Unix courant.
    """
    now = time.time()
    logger.debug("Throttle clock read")
    return now


def reserve_login_attempt(
    remote_address: str | None, email: str, device_token: str | None
) -> LoginAttempt:
    """Contrôle les limites puis réserve la tentative comme un échec.

    En une transaction `BEGIN IMMEDIATE` (une écriture à la fois, tous
    processus confondus), refermée avant tout hachage du mot de passe ;
    `record_successful_login` efface la ligne réservée s'il est bon.

    Args:
        remote_address: Adresse IP du client, telle que vue par Flask.
        email: Adresse e-mail saisie, normalisée (compte facultatif).
        device_token: Valeur du cookie d'appareil connu, ou None.

    Returns:
        La tentative, acceptée (ligne réservée) ou refusée (attente).

    Raises:
        ValueError: Si l'adresse du client n'est pas une adresse IP.
        sqlite3.Error: Si la base ne répond pas ; rien n'est réservé.
    """
    settings = _settings()
    now = current_time()
    network = _network_of(remote_address)
    account_key = _throttle_key(ACCOUNT_SCOPE, email)
    device_id = _known_device_id(device_token, email, account_key, now, settings)
    source_key = _source_key(network, device_id)
    limits = _limits_to_check(device_id is not None, settings)
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        # BEGIN IMMEDIATE avant le premier DELETE : verrou avant les lectures
        connection.isolation_level = IMMEDIATE_TRANSACTION
        try:
            with connection:
                attempt = _reserve_in_transaction(
                    connection, source_key, account_key, limits, now, settings
                )
        except sqlite3.Error as err:
            logger.error("Failed to reserve a login attempt: %s", err)
            raise
    return attempt


def _reserve_in_transaction(
    connection: sqlite3.Connection,
    source_key: str,
    account_key: str,
    limits: list[tuple[str, int]],
    now: float,
    settings: dict[str, int],
) -> LoginAttempt:
    """Nettoie, calcule l'attente et réserve, dans la transaction ouverte.

    Args:
        connection: Connexion ouverte, dans la transaction `IMMEDIATE`.
        source_key: Clé de la source (réseau ou appareil connu).
        account_key: Clé de l'adresse e-mail.
        limits: Limites à contrôler (`_limits_to_check`).
        now: Heure de la tentative.
        settings: Politique de limitation.

    Returns:
        La tentative, acceptée ou refusée.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue ou écrite.
    """
    _delete_expired_failures(connection, now, settings)
    retry_after = _refusal_delay(
        connection, source_key, account_key, limits, now, settings
    )
    failure_id = _reserve_failure(
        connection, source_key, account_key, now, retry_after
    )
    logger.debug("Login attempt checked by the throttle")
    return LoginAttempt(source_key, account_key, failure_id, retry_after)


def record_successful_login(attempt: LoginAttempt, password_hash: str) -> str | None:
    """Efface les échecs de la source et délivre un cookie d'appareil connu.

    Les échecs du couple source + compte sont effacés en une transaction.
    Le cookie rendu exempte ce navigateur des limites par IP et par compte,
    pour ce compte, tant que son mot de passe ne change pas.

    Args:
        attempt: Tentative acceptée dont le mot de passe était bon.
        password_hash: Hash actuel du mot de passe (lié à la signature).

    Returns:
        La valeur du cookie d'appareil connu, ou None si les appareils
        connus sont désactivés (0 jour).

    Raises:
        sqlite3.Error: Si la base ne peut pas être écrite ; rien n'est
            alors effacé.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        try:
            with connection:
                connection.execute(
                    load_query("login_throttle/delete_login_failure_by_id"),
                    {"id": attempt.failure_id},
                )
                connection.execute(
                    load_query(
                        "login_throttle/delete_login_failures_by_source_and_account"
                    ),
                    {
                        "source_key": attempt.source_key,
                        "account_key": attempt.account_key,
                    },
                )
        except sqlite3.Error as err:
            logger.error("Failed to record a successful login: %s", err)
            raise
    logger.info("Login failures of the source cleared after a success")
    return issue_known_device_token(attempt.account_key, password_hash)


def issue_known_device_token(account_key: str, password_hash: str) -> str | None:
    """Crée la valeur signée du cookie d'appareil connu pour un compte.

    Le cookie lie un identifiant d'appareil aléatoire à la clé HMAC du
    compte et à sa date d'émission. La signature (HMAC dérivé de
    `SECRET_KEY`) couvre aussi l'empreinte du mot de passe courant, qui
    n'est pas écrite dans le cookie : il ne contient ni e-mail, ni adresse
    IP, ni hash, et un changement de mot de passe le rend invalide.

    Args:
        account_key: Clé HMAC du compte qui vient de se connecter.
        password_hash: Hash actuel du mot de passe du compte.

    Returns:
        La valeur du cookie, ou None si les appareils connus sont
        désactivés (0 jour).
    """
    if _settings()[TRUSTED_DEVICE_DAYS_SETTING] > 0:
        unsigned = DEVICE_TOKEN_SEPARATOR.join(
            (
                secrets.token_urlsafe(DEVICE_ID_BYTES),
                account_key,
                str(int(current_time())),
            )
        )
        signature = _device_signature(unsigned, password_hash)
        token = f"{unsigned}{DEVICE_TOKEN_SEPARATOR}{signature}"
        logger.debug("Known device token issued")
    else:
        logger.debug("Known devices disabled, no token issued")
        token = None
    return token


def _known_device_id(
    device_token: str | None,
    email: str,
    account_key: str,
    now: float,
    settings: dict[str, int],
) -> str | None:
    """Vérifie le cookie d'appareil connu présenté pour ce compte.

    Le compte n'est relu (sans transaction ni hachage) que pour un cookie
    bien formé, émis pour ce compte et non expiré ; la signature doit
    suivre le mot de passe actuel, sinon le cookie est ignoré.

    Args:
        device_token: Valeur du cookie, ou None.
        email: Adresse e-mail saisie, normalisée.
        account_key: Clé HMAC de cette adresse.
        now: Heure de la tentative.
        settings: Politique de limitation.

    Returns:
        L'identifiant de l'appareil, ou None si le cookie n'est pas valable.

    Raises:
        sqlite3.Error: Si le compte ne peut pas être relu.
    """
    parts = _well_formed_device_token(device_token, account_key, now, settings)
    account = find_login_account(email) if parts is not None else None
    if account is not None and hmac.compare_digest(
        parts[3].encode(),
        _device_signature(
            DEVICE_TOKEN_SEPARATOR.join(parts[:3]), account["password_hash"]
        ).encode(),
    ):
        logger.debug("Known device presented for this account")
        device_id = parts[0]
    else:
        logger.debug("No valid known device for this account")
        device_id = None
    return device_id


def _well_formed_device_token(
    device_token: str | None,
    account_key: str,
    now: float,
    settings: dict[str, int],
) -> list[str] | None:
    """Découpe un cookie d'appareil et contrôle tout sauf sa signature.

    Args:
        device_token: Valeur du cookie, ou None.
        account_key: Clé HMAC de l'adresse e-mail saisie.
        now: Heure de la tentative.
        settings: Politique de limitation.

    Returns:
        Les quatre parties si le cookie est émis pour ce compte, avec une
        date valable (ni future, ni plus ancienne que la durée réglée),
        sinon None.
    """
    parts = (device_token or "").split(DEVICE_TOKEN_SEPARATOR)
    max_age = settings[TRUSTED_DEVICE_DAYS_SETTING] * SECONDS_PER_DAY
    issued_at = parts[2] if len(parts) == DEVICE_TOKEN_PARTS else ""
    if (
        parts[1:2] == [account_key]
        and issued_at.isascii()
        and issued_at.isdigit()
        and len(issued_at) <= MAX_ISSUED_AT_DIGITS
        and 0 <= now - int(issued_at) < max_age
    ):
        logger.debug("Known device token well formed for this account")
        well_formed = parts
    else:
        logger.debug("Known device token absent, malformed or expired")
        well_formed = None
    return well_formed


def _device_signature(unsigned_token: str, password_hash: str) -> str:
    """Signe un cookie d'appareil connu, lié au mot de passe courant.

    L'empreinte du hash (HMAC avec sa propre clé dérivée) entre dans la
    signature sans jamais être écrite dans le cookie.

    Args:
        unsigned_token: Identifiant, clé du compte et date, joints par
            `DEVICE_TOKEN_SEPARATOR`.
        password_hash: Hash actuel du mot de passe du compte.

    Returns:
        La signature HMAC-SHA256, en hexadécimal.
    """
    fingerprint = hmac.new(
        _derived_key(CREDENTIAL_FINGERPRINT_LABEL),
        password_hash.encode(),
        hashlib.sha256,
    ).hexdigest()
    signature = hmac.new(
        _derived_key(DEVICE_TOKEN_LABEL),
        f"{unsigned_token}{DEVICE_TOKEN_SEPARATOR}{fingerprint}".encode(),
        hashlib.sha256,
    ).hexdigest()
    logger.debug("Known device token signed")
    return signature


def _source_key(network: str, device_id: str | None) -> str:
    """Choisit la source comptée : l'appareil connu, sinon le réseau.

    Les échecs d'un appareil connu sont comptés à part : un tiers derrière
    la même adresse IP (école, NAT, Docker) ne peut ni les épuiser ni les
    observer.

    Args:
        network: Réseau de la connexion.
        device_id: Identifiant de l'appareil connu, ou None.

    Returns:
        La clé HMAC de la source.
    """
    if device_id is not None:
        source_key = _throttle_key(DEVICE_SCOPE, device_id)
    else:
        source_key = _throttle_key(IP_SCOPE, network)
    logger.debug("Throttle source chosen")
    return source_key


def _settings() -> dict[str, int]:
    """Lit la politique de limitation dans la configuration de l'application.

    Returns:
        Les cinq réglages, chacun à sa valeur par défaut s'il n'est pas
        configuré.
    """
    settings = {
        name: int(current_app.config.get(name, default))
        for name, default in DEFAULT_SETTINGS.items()
    }
    logger.debug("Login throttle settings read")
    return settings


def _network_of(remote_address: str | None) -> str:
    """Donne le réseau compté pour une adresse IP.

    Une adresse IPv4 est comptée seule, une adresse IPv6 par son préfixe
    /64 ; une adresse IPv4 encapsulée en IPv6 est ramenée à l'IPv4.

    Args:
        remote_address: Adresse vue par Flask, ou None (socket Unix).

    Returns:
        Le réseau sous forme de texte, ou `UNKNOWN_ADDRESS` si l'adresse
        manque.

    Raises:
        ValueError: Si l'adresse n'est pas une adresse IP (en-tête d'un
            proxy mal configuré) ; la tentative est alors refusée.
    """
    if not remote_address:
        logger.warning("Login from a connection without client address")
        network = UNKNOWN_ADDRESS
    else:
        try:
            address = ipaddress.ip_address(remote_address)
        except ValueError as err:
            logger.warning("Login refused: client address is not an IP")
            raise ValueError("Adresse du client invalide") from err
        network = _network_of_address(address)
    return network


def _network_of_address(
    address: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> str:
    """Ramène une adresse IP valide au réseau compté par le limiteur.

    Args:
        address: Adresse IPv4 ou IPv6.

    Returns:
        L'IPv4 seule (y compris encapsulée en IPv6), ou le préfixe /64
        d'une IPv6.
    """
    mapped = getattr(address, "ipv4_mapped", None)
    if mapped is not None:
        network = str(mapped)
    elif address.version == 6:
        network = str(
            ipaddress.ip_network(
                f"{address}/{IPV6_NETWORK_PREFIX}", strict=False
            )
        )
    else:
        network = str(address)
    logger.debug("Login network computed")
    return network


def _derived_key(label: bytes) -> bytes:
    """Dérive de `SECRET_KEY` une clé propre à un usage.

    Args:
        label: Usage de la clé (compteurs ou cookie d'appareil).

    Returns:
        La clé dérivée.
    """
    derived = hmac.new(
        current_app.config["SECRET_KEY"].encode(), label, hashlib.sha256
    ).digest()
    logger.debug("Throttle key derived")
    return derived


def _throttle_key(scope: str, value: str) -> str:
    """Calcule la clé HMAC stockée pour une source ou un compte.

    La clé dérive de `SECRET_KEY` : la table du limiteur ne contient ni
    adresse IP ni adresse e-mail en clair. Changer la clé secrète remet
    donc les compteurs à zéro et invalide les cookies d'appareil.

    Args:
        scope: `IP_SCOPE`, `DEVICE_SCOPE` ou `ACCOUNT_SCOPE`, pour que deux
            valeurs égales de portées différentes ne donnent pas la même clé.
        value: Réseau, identifiant d'appareil ou adresse e-mail normalisée.

    Returns:
        La clé, en hexadécimal.
    """
    key = hmac.new(
        _derived_key(KEY_DERIVATION_LABEL),
        f"{scope}:{value}".encode(),
        hashlib.sha256,
    ).hexdigest()
    logger.debug("Throttle key computed for scope %s", scope)
    return key


def _delete_expired_failures(
    connection: sqlite3.Connection, now: float, settings: dict[str, int]
) -> None:
    """Supprime les échecs sortis de la fenêtre, ou datés du futur.

    Le nettoyage a lieu à chaque tentative : la table ne garde que la
    fenêtre en cours. Un échec daté de plus d'une fenêtre dans le futur
    (horloge reculée) est supprimé aussi ; la marge laisse passer le léger
    décalage entre processus, qui lisent l'heure avant le verrou.

    Args:
        connection: Connexion ouverte, dans la transaction en cours.
        now: Heure de la tentative.
        settings: Politique de limitation.

    Returns:
        None

    Raises:
        sqlite3.Error: Si la base ne peut pas être écrite.
    """
    connection.execute(
        load_query("login_throttle/delete_expired_login_failures"),
        {
            "cutoff": now - settings[WINDOW_SECONDS_SETTING],
            "latest": now + settings[WINDOW_SECONDS_SETTING],
        },
    )
    logger.debug("Expired login failures deleted")


def _limits_to_check(
    known_device: bool, settings: dict[str, int]
) -> list[tuple[str, int]]:
    """Choisit les limites qui s'appliquent à la tentative.

    Sans appareil connu, les trois limites s'appliquent, quel que soit le
    compte saisi : la réponse ne dit pas si le compte existe. Un appareil
    connu de ce compte n'a que la limite de son couple appareil + compte :
    un attaquant qui ne connaît que l'adresse e-mail ne le bloque pas.

    Args:
        known_device: True si un cookie d'appareil valide pour ce compte
            est présenté.
        settings: Politique de limitation.

    Returns:
        Les couples (requête qui liste les échecs, seuil) à contrôler.
    """
    limits = [
        (
            "list_login_failure_times_by_source_and_account",
            settings[MAX_FAILURES_PER_ACCOUNT_AND_IP_SETTING],
        )
    ]
    if known_device:
        logger.debug("Known device: only the pair limit applies")
    else:
        limits.append(
            (
                "list_login_failure_times_by_source",
                settings[MAX_FAILURES_PER_IP_SETTING],
            )
        )
        limits.append(
            (
                "list_login_failure_times_by_account",
                settings[MAX_FAILURES_PER_ACCOUNT_SETTING],
            )
        )
    return limits


def _refusal_delay(
    connection: sqlite3.Connection,
    source_key: str,
    account_key: str,
    limits: list[tuple[str, int]],
    now: float,
    settings: dict[str, int],
) -> int:
    """Calcule l'attente imposée par la plus stricte des limites.

    Args:
        connection: Connexion ouverte, dans la transaction en cours.
        source_key: Clé de la source (réseau ou appareil connu).
        account_key: Clé de l'adresse e-mail.
        limits: Limites à contrôler (`_limits_to_check`).
        now: Heure de la tentative.
        settings: Politique de limitation.

    Returns:
        Le nombre de secondes à attendre, 0 si rien ne bloque.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    keys = {"source_key": source_key, "account_key": account_key}
    window = settings[WINDOW_SECONDS_SETTING]
    delay = max(
        _scope_delay(connection, query, keys, limit, now, window)
        for query, limit in limits
    )
    logger.debug("Login refusal delay computed: %d s", delay)
    return delay


def _scope_delay(
    connection: sqlite3.Connection,
    query_name: str,
    keys: dict[str, str],
    limit: int,
    now: float,
    window: int,
) -> int:
    """Calcule l'attente imposée par une limite.

    S'il y a `limit` échecs dans la fenêtre, la limite tient jusqu'à ce que
    le plus ancien des `limit` plus récents sorte de la fenêtre.

    Args:
        connection: Connexion ouverte, dans la transaction en cours.
        query_name: Requête de `queries/login_throttle/` qui liste les
            dates d'échec de cette portée.
        keys: Clés `source_key` et `account_key` (la requête prend celles
            dont elle a besoin).
        limit: Nombre d'échecs qui bloque.
        now: Heure de la tentative.
        window: Durée de la fenêtre glissante, en secondes.

    Returns:
        Le nombre de secondes à attendre (au moins 1), ou 0 si la limite
        n'est pas atteinte.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    rows = connection.execute(
        load_query(f"login_throttle/{query_name}"),
        {**keys, "since": now - window, "limit": limit},
    ).fetchall()
    if len(rows) < limit:
        delay = 0
    else:
        delay = max(1, math.ceil(rows[limit - 1]["failed_at"] + window - now))
        logger.info("Login limit reached (%s)", query_name)
    return delay


def _reserve_failure(
    connection: sqlite3.Connection,
    source_key: str,
    account_key: str,
    now: float,
    retry_after: int,
) -> int | None:
    """Enregistre la tentative comme un échec, si elle n'est pas refusée.

    Une tentative refusée n'est pas enregistrée : un attaquant qui insiste
    ne prolonge pas son blocage, qui reste toujours temporaire.

    Args:
        connection: Connexion ouverte, dans la transaction en cours.
        source_key: Clé de la source (réseau ou appareil connu).
        account_key: Clé de l'adresse e-mail.
        now: Heure de la tentative.
        retry_after: Attente imposée ; une valeur positive refuse.

    Returns:
        L'identifiant de la ligne réservée, ou None si la tentative est
        refusée.

    Raises:
        sqlite3.Error: Si la base ne peut pas être écrite.
    """
    if retry_after > 0:
        logger.warning("Login attempt refused for %d s", retry_after)
        failure_id = None
    else:
        row = {"source_key": source_key, "account_key": account_key}
        cursor = connection.execute(
            load_query("login_throttle/insert_login_failure"),
            {**row, "failed_at": now},
        )
        failure_id = cursor.lastrowid
        logger.debug("Login attempt reserved")
    return failure_id
