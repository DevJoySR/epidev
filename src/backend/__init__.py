"""Création de l'application Flask (fabrique d'application)."""

import logging
import os
from datetime import timedelta
from pathlib import Path

from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix

from backend.cli import register_commands
from backend.opening_dates import register_date_filters
from backend.routes import register_routes
from backend.security import register_security
from backend.services.login_throttle import DEFAULT_SETTINGS, MINIMUM_SETTINGS
from backend.services.users import get_dummy_password_hash
from common.database import DEFAULT_DB_FILE

logger = logging.getLogger(__name__)

DATABASE_PATH_VARIABLE = "DATABASE_PATH"
UPLOADS_PATH_VARIABLE = "UPLOADS_PATH"
SECRET_KEY_VARIABLE = "SECRET_KEY"
# Une clé plus courte se devine ou se retrouve par force brute : refusée au
# démarrage (`python -c "import secrets; print(secrets.token_hex(32))"` en
# donne 64).
MIN_SECRET_KEY_LENGTH = 32
# Plafond du corps de toute requête, y compris celle d'un visiteur sans
# compte (formulaire de connexion) : Flask lit sinon le corps en entier.
# Le plus gros formulaire sans fichier (un message de ticket, 5 000
# caractères) tient largement dedans ; une vue qui reçoit un fichier relève
# sa propre limite avec `security.max_request_bytes`.
DEFAULT_MAX_REQUEST_BYTES = 128 * 1024
# Un cookie de session plus ancien que cette durée (depuis sa dernière
# écriture) est refusé : sans réglage, Flask accepte un cookie volé 31 jours.
SESSION_LIFETIME = timedelta(hours=12)
SESSION_COOKIE_SAMESITE = "Lax"
# Cookies envoyés seulement en HTTPS : faux par défaut (développement en HTTP
# local), à mettre à vrai en production HTTPS. Valeurs acceptées, sans
# distinction de casse : true / false, 1 / 0.
SESSION_COOKIE_SECURE_SETTING = "SESSION_COOKIE_SECURE"
DEFAULT_SESSION_COOKIE_SECURE = False
BOOLEAN_VALUES = {"true": True, "1": True, "false": False, "0": False}
TEAMS_WEBHOOK_URL_SETTING = "TEAMS_WEBHOOK_URL"
# Nombre de proxys de confiance devant l'application : 0 (par défaut),
# l'en-tête X-Forwarded-For n'est jamais lu et l'adresse du client est celle
# de la connexion ; n > 0, ProxyFix prend la n-ième adresse en partant de la
# fin de X-Forwarded-For, celle qu'a ajoutée le proxy le plus proche.
TRUSTED_PROXY_COUNT_SETTING = "TRUSTED_PROXY_COUNT"
DEFAULT_TRUSTED_PROXY_COUNT = 0

# .parent = backend/, .parent.parent = src/
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
# Médias des cours importés : hors de static/, jamais servis directement.
# parents[2] = racine du dépôt
DEFAULT_UPLOAD_FOLDER = Path(__file__).resolve().parents[2] / "uploads"


def create_app(test_config: dict | None = None) -> Flask:
    """Crée et configure l'application Flask.

    La clé secrète est lue dans la variable d'environnement `SECRET_KEY`.
    `test_config` permet aux tests de remplacer la configuration.

    Args:
        test_config: Configuration de remplacement (tests), ou None.

    Returns:
        L'application Flask configurée.

    Raises:
        RuntimeError: Si aucune clé secrète n'est définie, ou si un réglage
            du limiteur ou des proxys n'est pas un entier valide.
    """
    # Flask les cherche par défaut dans src/backend/, pas dans src/frontend/
    app = Flask(
        __name__,
        template_folder=str(FRONTEND_DIR / "templates"),
        static_folder=str(FRONTEND_DIR / "static"),
    )

    _load_config(app, test_config)
    _check_secret_key(app)
    _trust_configured_proxies(app)
    register_routes(app)
    register_security(app)
    register_date_filters(app)
    register_commands(app)
    # calculé une fois par processus : la première connexion à une adresse
    # inconnue ne paie pas ce hachage en plus (écart de temps sinon)
    get_dummy_password_hash()
    logger.info("Flask application created")
    return app


def _load_config(app: Flask, test_config: dict | None) -> None:
    """Charge la configuration par défaut, puis celle des tests.

    La clé secrète vient de l'environnement (espaces autour retirés), le
    chemin de la base de `_database_path` et le dossier des médias des cours
    de `_uploads_path` ; `test_config`, s'il est fourni, remplace ensuite
    ces valeurs. Le cookie de session est envoyé en `SameSite=Lax` : un
    autre site ne peut pas le faire joindre à un formulaire envoyé depuis
    ses pages (défense en plus du jeton CSRF) ; il est `HttpOnly` (défaut
    de Flask) et `Secure` si `SESSION_COOKIE_SECURE` est vrai ; il cesse
    d'être accepté après `SESSION_LIFETIME`. Le corps de toute requête est
    plafonné à `DEFAULT_MAX_REQUEST_BYTES`.

    Args:
        app: Application Flask à configurer.
        test_config: Configuration de remplacement (tests), ou None.

    Returns:
        None

    Raises:
        RuntimeError: Si un réglage entier ou booléen de l'environnement est
            invalide, ou si la clé secrète de l'environnement est trop
            courte.
    """
    app.config.from_mapping(
        SECRET_KEY=_secret_key_from_environment(),
        DATABASE=_database_path(),
        UPLOAD_FOLDER=_uploads_path(),
        TEAMS_WEBHOOK_URL=os.environ.get(TEAMS_WEBHOOK_URL_SETTING, "").strip(),
        SESSION_COOKIE_SAMESITE=SESSION_COOKIE_SAMESITE,
        PERMANENT_SESSION_LIFETIME=SESSION_LIFETIME,
        MAX_CONTENT_LENGTH=DEFAULT_MAX_REQUEST_BYTES,
    )
    for name, default in DEFAULT_SETTINGS.items():
        app.config[name] = _integer_setting(
            name, default, MINIMUM_SETTINGS[name]
        )
    app.config[TRUSTED_PROXY_COUNT_SETTING] = _integer_setting(
        TRUSTED_PROXY_COUNT_SETTING, DEFAULT_TRUSTED_PROXY_COUNT, 0
    )
    app.config[SESSION_COOKIE_SECURE_SETTING] = _boolean_setting(
        SESSION_COOKIE_SECURE_SETTING, DEFAULT_SESSION_COOKIE_SECURE
    )
    if test_config is not None:
        # les valeurs de test_config écrasent celles définies ci-dessus
        app.config.from_mapping(test_config)
    else:
        logger.debug("No test configuration, using environment settings")


def _secret_key_from_environment() -> str:
    """Lit la clé secrète dans l'environnement et refuse une clé trop courte.

    Une variable absente ou vide donne une chaîne vide : `_check_secret_key`
    arrête alors le démarrage. Une clé non vide de moins de
    `MIN_SECRET_KEY_LENGTH` caractères (espaces autour retirés) l'arrête
    ici, sans que la clé soit journalisée.

    Returns:
        La clé secrète, ou une chaîne vide si elle n'est pas définie.

    Raises:
        RuntimeError: Si la clé est définie mais trop courte.
    """
    secret_key = os.environ.get(SECRET_KEY_VARIABLE, "").strip()
    if secret_key and len(secret_key) < MIN_SECRET_KEY_LENGTH:
        logger.critical(
            "%s is shorter than %d characters",
            SECRET_KEY_VARIABLE,
            MIN_SECRET_KEY_LENGTH,
        )
        raise RuntimeError(
            f"{SECRET_KEY_VARIABLE} must be at least "
            f"{MIN_SECRET_KEY_LENGTH} characters long"
        )
    else:
        logger.debug("%s read from the environment", SECRET_KEY_VARIABLE)
    return secret_key


def _integer_setting(name: str, default: int, minimum: int) -> int:
    """Lit un réglage entier dans l'environnement.

    Une variable absente ou vide (espaces retirés) donne la valeur par
    défaut. Une valeur qui n'est pas un entier, ou qui est sous le minimum,
    arrête le démarrage : une limite mal écrite ne doit pas désactiver la
    protection en silence.

    Args:
        name: Nom de la variable d'environnement (et de la clé de config).
        default: Valeur si la variable est absente ou vide.
        minimum: Plus petite valeur acceptée.

    Returns:
        La valeur du réglage.

    Raises:
        RuntimeError: Si la valeur n'est pas un entier ou est trop petite.
    """
    raw_value = os.environ.get(name, "").strip()
    if not raw_value:
        logger.debug("%s not set, using the default", name)
        value = default
    elif raw_value.isdecimal() and int(raw_value) >= minimum:
        logger.debug("%s read from the environment", name)
        value = int(raw_value)
    else:
        logger.critical("%s must be an integer of at least %d", name, minimum)
        raise RuntimeError(
            f"{name} must be an integer of at least {minimum}"
        )
    return value


def _boolean_setting(name: str, default: bool) -> bool:
    """Lit un réglage booléen dans l'environnement, strictement.

    Une variable absente ou vide (espaces retirés) donne la valeur par
    défaut. Seuls `true`, `false`, `1` et `0` sont acceptés (casse
    ignorée) : une faute de frappe comme `ture` arrête le démarrage au lieu
    de laisser les cookies partir en clair sans le dire.

    Args:
        name: Nom de la variable d'environnement (et de la clé de config).
        default: Valeur si la variable est absente ou vide.

    Returns:
        La valeur du réglage.

    Raises:
        RuntimeError: Si la valeur n'est pas un booléen reconnu.
    """
    raw_value = os.environ.get(name, "").strip().lower()
    if not raw_value:
        logger.debug("%s not set, using the default", name)
        value = default
    elif raw_value in BOOLEAN_VALUES:
        logger.debug("%s read from the environment", name)
        value = BOOLEAN_VALUES[raw_value]
    else:
        logger.critical("%s must be true, false, 1 or 0", name)
        raise RuntimeError(f"{name} must be true, false, 1 or 0")
    return value


def _trust_configured_proxies(app: Flask) -> None:
    """Lit l'adresse du client derrière les proxys déclarés, et eux seuls.

    Sans proxy déclaré, l'adresse est celle de la connexion : un
    `X-Forwarded-For` forgé par le client ne change rien. Avec n proxys,
    `ProxyFix` (fourni par Werkzeug) retient l'adresse ajoutée par le
    n-ième proxy en partant de la fin ; les adresses écrites avant par le
    client sont ignorées.

    Args:
        app: Application Flask déjà configurée.

    Returns:
        None
    """
    proxy_count = app.config[TRUSTED_PROXY_COUNT_SETTING]
    if proxy_count > 0:
        # seule l'adresse du client vient du proxy : ProxyFix croirait
        # aussi X-Forwarded-Proto par défaut
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=proxy_count, x_proto=0)
        logger.info("Client address read behind %d trusted proxies", proxy_count)
    else:
        logger.debug("No trusted proxy: X-Forwarded-For is ignored")


def _database_path() -> str:
    """Donne le chemin du fichier de la base de données.

    La variable d'environnement `DATABASE_PATH` (espaces autour retirés)
    permet de placer la base ailleurs, par exemple dans un volume Docker.
    Absente ou vide, la base par défaut est `epidev.db` à la racine du dépôt.

    Returns:
        Le chemin du fichier de la base de données.
    """
    configured_path = os.environ.get(DATABASE_PATH_VARIABLE, "").strip()
    if configured_path:
        logger.debug("Database path read from %s", DATABASE_PATH_VARIABLE)
        return configured_path
    else:
        logger.debug("%s not set, using the default", DATABASE_PATH_VARIABLE)
        return str(DEFAULT_DB_FILE)


def _uploads_path() -> str:
    """Donne le dossier où sont enregistrés les médias des cours importés.

    La variable d'environnement `UPLOADS_PATH` (espaces autour retirés)
    permet de le placer ailleurs, par exemple dans le volume Docker. Absente
    ou vide, c'est `uploads/` à la racine du dépôt, ignoré par git.

    Returns:
        Le chemin du dossier des médias (créé au premier import).
    """
    configured_path = os.environ.get(UPLOADS_PATH_VARIABLE, "").strip()
    if configured_path:
        logger.debug("Uploads folder read from %s", UPLOADS_PATH_VARIABLE)
        uploads_path = configured_path
    else:
        logger.debug("%s not set, using the default", UPLOADS_PATH_VARIABLE)
        uploads_path = str(DEFAULT_UPLOAD_FOLDER)
    return uploads_path


def _check_secret_key(app: Flask) -> None:
    """Vérifie qu'une clé secrète est définie, sinon arrête le démarrage.

    Sans clé, Flask ne peut pas signer le cookie de session : mieux vaut
    échouer au démarrage qu'à la première connexion d'un utilisateur.

    Args:
        app: Application Flask déjà configurée.

    Returns:
        None

    Raises:
        RuntimeError: Si la clé secrète est absente ou vide.
    """
    if app.config["SECRET_KEY"]:
        logger.debug("SECRET_KEY is set")
    else:
        logger.critical("SECRET_KEY is not set")
        raise RuntimeError("SECRET_KEY environment variable is not set")
