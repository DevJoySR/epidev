"""Accès à la table `users` : connexion, session liée au mot de passe, premier mot de passe."""

import functools
import hashlib
import hmac
import logging
import secrets
import sqlite3
from contextlib import closing
from enum import Enum

from flask import current_app
from werkzeug import security as werkzeug_security
from werkzeug.security import check_password_hash, generate_password_hash

from common.data_query import load_query
from common.database import get_connection

logger = logging.getLogger(__name__)

# Longueur du mot de passe aléatoire du hash factice : jamais connu, il ne
# peut correspondre à aucune saisie.
DUMMY_PASSWORD_BYTES = 32
# Usage de la clé dérivée de SECRET_KEY qui lie une session au mot de passe
# avec lequel elle a été ouverte (distincte des clés du limiteur).
SESSION_CREDENTIAL_LABEL = b"epidev-session-credential"
PASSWORD_HASH_COLUMN = "password_hash"


class FirstPasswordOutcome(Enum):
    """Résultat d'une tentative de définition du premier mot de passe."""

    SAVED = "saved"
    SAME_AS_TEMPORARY = "same_as_temporary"
    NOT_PENDING = "not_pending"
    SESSION_REVOKED = "session_revoked"


@functools.cache
def get_dummy_password_hash() -> str:
    """Donne le hash factice vérifié quand l'adresse saisie n'a pas de compte.

    Il est calculé une seule fois par processus, avec la méthode et les
    paramètres par défaut de Werkzeug, ceux de tous les hash enregistrés
    (import CSV, `create-admin`, premier mot de passe) : sa vérification
    coûte autant que celle d'un vrai compte. Le mot de passe haché est
    aléatoire et oublié aussitôt. `create_app` l'appelle au démarrage, pour
    que la première tentative ne paie pas ce calcul.

    Returns:
        Le hash factice, au format de `generate_password_hash`.
    """
    # werkzeug_security et non le nom importé : les tests remplacent
    # `generate_password_hash` de ce module par un hachage rapide
    dummy_hash = werkzeug_security.generate_password_hash(
        secrets.token_urlsafe(DUMMY_PASSWORD_BYTES)
    )
    logger.debug("Dummy password hash prepared")
    return dummy_hash


def find_login_account(email: str) -> sqlite3.Row | None:
    """Lit le compte d'une adresse e-mail, avec son mot de passe haché.

    Lecture seule, sans transaction ni hachage : elle sert à la connexion
    (`authenticate_user`) et au limiteur, qui en tire l'empreinte de
    révocation du cookie d'appareil connu. Le hash ne doit jamais quitter
    le serveur ni être journalisé.

    Args:
        email: Adresse e-mail saisie, déjà normalisée.

    Returns:
        La ligne du compte, ou None si l'adresse n'a pas de compte.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        try:
            account = connection.execute(
                load_query("users/get_user_with_password_hash_by_email"),
                {"email": email},
            ).fetchone()
        except sqlite3.Error as err:
            logger.error("Failed to look up a user for login: %s", err)
            raise
    logger.debug("Login account looked up")
    return account


def authenticate_user(email: str, password: str) -> sqlite3.Row | None:
    """Vérifie une adresse e-mail et un mot de passe saisis à la connexion.

    Un mot de passe est toujours vérifié une fois, avec
    `check_password_hash` : celui du compte, ou le hash factice si
    l'adresse n'a pas de compte. Le temps de réponse ne dit donc pas si
    l'adresse existe. Le mot de passe n'est jamais comparé en clair ni
    journalisé. Aucune transaction n'est ouverte pendant le hachage.

    Args:
        email: Adresse e-mail saisie, déjà normalisée.
        password: Mot de passe saisi, en clair.

    Returns:
        La ligne du compte (avec son hash) si le mot de passe est bon,
        sinon None, que l'adresse existe ou non.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    user = find_login_account(email)
    if user is None:
        check_password_hash(get_dummy_password_hash(), password)
        logger.debug("Login check done against the dummy hash")
        authenticated = None
    elif check_password_hash(user["password_hash"], password):
        authenticated = user
    else:
        logger.debug("Login check failed for an existing account")
        authenticated = None
    return authenticated


def find_user_by_id(user_id: int) -> sqlite3.Row | None:
    """Lit un utilisateur par son identifiant, sans son mot de passe haché.

    La requête `users/get_user_by_id` est exécutée sur la base de
    l'application. Elle sert à relire le niveau d'accès à chaque page : la
    session ne contient que des informations copiées à la connexion, qui
    peuvent ne plus être à jour.

    Args:
        user_id: Identifiant de l'utilisateur dans la table `users`.

    Returns:
        La ligne de l'utilisateur, ou None si ce compte n'existe pas (ou plus).

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        try:
            sql = load_query("users/get_user_by_id")
            user = connection.execute(sql, {"id": user_id}).fetchone()
        except sqlite3.Error as err:
            logger.error("Failed to look up a user by id: %s", err)
            raise
    logger.debug("User looked up by id")
    return user


def session_credential(password_hash: str) -> str:
    """Calcule l'empreinte du mot de passe gardée dans la session.

    HMAC-SHA256 du hash, avec une clé dérivée de `SECRET_KEY` propre à cet
    usage : l'empreinte ne révèle pas le hash, ne peut pas être calculée par
    le client, et change dès que le mot de passe change (premier mot de
    passe, réinitialisation par l'administrateur). Elle n'est jamais
    journalisée.

    Args:
        password_hash: Hash actuel du mot de passe du compte.

    Returns:
        L'empreinte, en hexadécimal.
    """
    key = hmac.new(
        current_app.config["SECRET_KEY"].encode(),
        SESSION_CREDENTIAL_LABEL,
        hashlib.sha256,
    ).digest()
    credential = hmac.new(
        key, password_hash.encode(), hashlib.sha256
    ).hexdigest()
    logger.debug("Session credential computed")
    return credential


def find_session_user(user_id: int, credential: str | None) -> dict | None:
    """Relit le compte de la session, seulement si son mot de passe n'a pas changé.

    L'empreinte gardée dans la session est comparée (temps constant) à celle
    du hash actuel : une session ouverte avant un changement de mot de passe
    (réinitialisation par l'administrateur, premier mot de passe choisi
    ailleurs), ou sans empreinte (session antérieure à ce contrôle), est
    refusée comme celle d'un compte supprimé. Le hash n'est pas rendu.

    Args:
        user_id: Identifiant lu dans la session.
        credential: Empreinte lue dans la session, ou None.

    Returns:
        Les colonnes du compte, sans le hash, ou None si le compte n'existe
        plus ou si la session ne correspond plus à son mot de passe.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    account = _read_account_with_password_hash(user_id)
    if account is None:
        logger.debug("Session account not found")
        user = None
    elif _is_session_credential(credential, account[PASSWORD_HASH_COLUMN]):
        user = {
            column: account[column]
            for column in account.keys()
            if column != PASSWORD_HASH_COLUMN
        }
        logger.debug("Session account matches its password")
    else:
        logger.info("Session refused: password changed since it was opened")
        user = None
    return user


def _is_session_credential(
    credential: object, password_hash: str
) -> bool:
    """Dit si l'empreinte de la session est celle du hash actuel.

    La comparaison est en temps constant ; une valeur absente ou qui n'est
    pas une chaîne (session ancienne ou modifiée) ne correspond jamais.

    Args:
        credential: Empreinte lue dans la session (ou None).
        password_hash: Hash actuel du mot de passe du compte.

    Returns:
        True si la session a été ouverte avec le mot de passe actuel.
    """
    if isinstance(credential, str):
        matches = hmac.compare_digest(
            credential.encode(), session_credential(password_hash).encode()
        )
    else:
        matches = False
    logger.debug("Session credential compared, valid: %s", matches)
    return matches


def renewed_session_credential(user_id: int) -> str | None:
    """Donne l'empreinte du mot de passe que le compte vient de choisir.

    Appelée juste après un premier mot de passe enregistré, pour que la
    session qui l'a choisi reste ouverte. L'empreinte n'est donnée que si le
    compte n'attend plus de mot de passe : si une réinitialisation est passée
    entre-temps, la session n'est pas rattachée au nouveau mot de passe
    temporaire qu'elle ne connaît pas.

    Args:
        user_id: Identifiant du compte de la session.

    Returns:
        L'empreinte du hash actuel, ou None si le compte n'existe plus ou
        doit de nouveau changer son mot de passe.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    account = _read_account_with_password_hash(user_id)
    if account is None or account["must_change_password"]:
        logger.warning("Session not renewed: the account changed meanwhile")
        credential = None
    else:
        credential = session_credential(account[PASSWORD_HASH_COLUMN])
        logger.debug("Session credential renewed")
    return credential


def _read_account_with_password_hash(user_id: int) -> sqlite3.Row | None:
    """Lit un compte et son hash, pour le contrôle de la session.

    Args:
        user_id: Identifiant du compte.

    Returns:
        La ligne du compte avec son hash, ou None s'il n'existe pas.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        try:
            account = connection.execute(
                load_query("users/get_user_and_password_hash_by_id"),
                {"id": user_id},
            ).fetchone()
        except sqlite3.Error as err:
            logger.error("Failed to look up the session account: %s", err)
            raise
    logger.debug("Session account read")
    return account


def set_first_password(
    user_id: int, new_password: str, expected_credential: str | None
) -> FirstPasswordOutcome:
    """Remplace le mot de passe temporaire d'un compte par celui qu'il choisit.

    Seul le hash du nouveau mot de passe est enregistré, en une seule
    instruction qui lève aussi `must_change_password` : les deux changements
    sont faits ensemble ou pas du tout. L'écriture ne touche que ce compte,
    seulement s'il attend encore son premier mot de passe, et seulement si
    le mot de passe remplacé est celui avec lequel la session a été ouverte :
    une session antérieure à une réinitialisation ne peut pas choisir le
    mot de passe, même si la réinitialisation arrive pendant sa requête.

    Args:
        user_id: Identifiant du compte, lu dans la base pour l'utilisateur
            connecté (jamais dans le formulaire).
        new_password: Nouveau mot de passe en clair, déjà vérifié par
            `password_policy.check_new_password`.
        expected_credential: Empreinte du mot de passe gardée dans la
            session (`session_credential`).

    Returns:
        `SAVED` si le mot de passe est enregistré, `SAME_AS_TEMPORARY` s'il
        est identique au mot de passe temporaire, `SESSION_REVOKED` si la
        session ne correspond plus au mot de passe du compte, `NOT_PENDING`
        si le compte n'attend plus de premier mot de passe (déjà défini,
        supprimé ou modifié entre-temps). Sauf pour `SAVED`, rien n'est
        écrit.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue ou écrite ; rien
            n'est alors enregistré.
    """
    new_password_hash = generate_password_hash(new_password)
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        try:
            outcome = _replace_temporary_password(
                connection,
                user_id,
                (new_password, new_password_hash),
                expected_credential,
            )
        except sqlite3.Error as err:
            logger.error("Failed to set the first password: %s", err)
            raise
    logger.info("First password request done: %s", outcome.value)
    return outcome


def _replace_temporary_password(
    connection: sqlite3.Connection,
    user_id: int,
    new_password_and_hash: tuple[str, str],
    expected_credential: str | None,
) -> FirstPasswordOutcome:
    """Contrôle l'état du compte puis remplace son mot de passe temporaire.

    Le hash lu sert trois fois : à vérifier que la session a été ouverte
    avec ce mot de passe, à refuser un nouveau mot de passe identique au
    temporaire, et de condition à l'écriture, qui ne passe plus si le mot
    de passe temporaire a changé depuis la lecture.

    Args:
        connection: Connexion ouverte sur la base de l'application.
        user_id: Identifiant du compte à mettre à jour.
        new_password_and_hash: Nouveau mot de passe en clair (pour la
            comparaison) et son hash (à enregistrer).
        expected_credential: Empreinte du mot de passe gardée dans la
            session.

    Returns:
        Le résultat, voir `set_first_password`.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue ou écrite.
    """
    new_password, new_password_hash = new_password_and_hash
    account = connection.execute(
        load_query("users/get_user_with_password_hash_by_id"),
        {"id": user_id},
    ).fetchone()
    if account is None:
        logger.warning("First password refused: unknown account")
        outcome = FirstPasswordOutcome.NOT_PENDING
    elif not _is_session_credential(
        expected_credential, account["password_hash"]
    ):
        logger.warning("First password refused: session opened before a reset")
        outcome = FirstPasswordOutcome.SESSION_REVOKED
    elif not account["must_change_password"]:
        logger.warning("First password refused: no pending change")
        outcome = FirstPasswordOutcome.NOT_PENDING
    elif check_password_hash(account["password_hash"], new_password):
        logger.info("First password refused: same as the temporary one")
        outcome = FirstPasswordOutcome.SAME_AS_TEMPORARY
    else:
        # `with connection` valide l'écriture, ou l'annule en cas d'erreur
        with connection:
            cursor = connection.execute(
                load_query("users/update_user_first_password"),
                {
                    "id": user_id,
                    "password_hash": new_password_hash,
                    "expected_password_hash": account["password_hash"],
                },
            )
        if cursor.rowcount == 1:
            outcome = FirstPasswordOutcome.SAVED
        else:
            logger.warning("First password not saved: the account changed")
            outcome = FirstPasswordOutcome.NOT_PENDING
    return outcome
