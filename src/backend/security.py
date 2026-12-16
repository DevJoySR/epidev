"""Contrôle d'accès : utilisateur relu en base, pages par rôle, jeton CSRF."""

import base64
import functools
import hashlib
import hmac
import logging
import re
import secrets
from collections.abc import Callable
from contextlib import closing
from enum import IntEnum
from http import HTTPStatus
from typing import Any

from flask import (
    Flask,
    abort,
    current_app,
    g,
    redirect,
    request,
    session,
    url_for,
)
from werkzeug.wrappers import Response

from backend.messages import CSRF_FORM_ERROR
from backend.services.users import find_session_user
from common.data_query import load_query
from common.database import get_connection

logger = logging.getLogger(__name__)

# Clés écrites dans la session par la connexion (`routes/auth.py`).
SESSION_USER_ID_KEY = "user_id"
SESSION_USER_LEVEL_KEY = "user_level"
# Empreinte du mot de passe avec lequel la session a été ouverte
# (`services/users.session_credential`) : un changement de mot de passe
# (réinitialisation, premier mot de passe) révoque toutes les autres sessions.
SESSION_CREDENTIAL_KEY = "credential"
# Attribut de `g` qui garde l'utilisateur lu pour la requête en cours : la
# base n'est lue qu'une fois, même si plusieurs contrôles le demandent.
CURRENT_USER_CACHE_KEY = "current_user"
# Attribut posé sur une vue protégée : niveaux autorisés à l'ouvrir.
ALLOWED_LEVELS_ATTRIBUTE = "allowed_levels"
LOGIN_ENDPOINT = "login"
# Un compte dont `must_change_password` vaut 1 n'ouvre que ces pages (le
# formulaire du premier mot de passe et son envoi) ; la déconnexion est une
# page publique, donc toujours ouverte. Toute autre page privée le renvoie
# vers `FIRST_PASSWORD_ENDPOINT`.
FIRST_PASSWORD_ENDPOINT = "first_password"
FIRST_PASSWORD_ENDPOINTS = frozenset(
    {FIRST_PASSWORD_ENDPOINT, "submit_first_password"}
)
# Jeton anti-CSRF : clé de la session et nom du champ caché du formulaire.
SESSION_CSRF_TOKEN_KEY = "csrf_token"
CSRF_FORM_FIELD = "csrf_token"
CSRF_TOKEN_BYTES = 32
# Routes ouvertes à tous, y compris aux visiteurs sans compte. Toute autre
# route doit être protégée par `role_required`, sinon elle est refusée.
PUBLIC_ENDPOINTS = frozenset(
    {
        "static",
        "index",
        "login",
        "submit_login",
        "logout",
        "mot_de_passe_oublie",
        "submit_password_reset",
        "inscription",
        "submit_registration",
        "informations",
    }
)
# Aucune page du site ne s'affiche dans un cadre (<iframe>), même sur le
# site : un autre site ne peut pas la superposer pour faire cliquer
# l'utilisateur à son insu (clickjacking). X-Frame-Options pour les anciens
# navigateurs, la directive CSP pour les autres.
FRAME_OPTIONS_HEADER = "X-Frame-Options"
FRAME_OPTIONS_VALUE = "DENY"
CONTENT_SECURITY_POLICY_HEADER = "Content-Security-Policy"
FRAME_ANCESTORS_DIRECTIVE_NAME = "frame-ancestors"
FRAME_ANCESTORS_DIRECTIVE = f"{FRAME_ANCESTORS_DIRECTIVE_NAME} 'none'"
# En-têtes posés sur toutes les réponses, sauf si la vue en a déjà choisi un :
# le navigateur ne devine pas le type d'un fichier, et ne transmet l'adresse
# d'une page de l'application (identifiants dans l'adresse) qu'à elle-même.
CONTENT_TYPE_OPTIONS_HEADER = "X-Content-Type-Options"
CONTENT_TYPE_OPTIONS_VALUE = "nosniff"
REFERRER_POLICY_HEADER = "Referrer-Policy"
REFERRER_POLICY_VALUE = "same-origin"
# Une page privée (jeton CSRF, e-mails, résultats) n'est ni gardée en cache
# ni resservie par le bouton « Précédent » après la déconnexion.
CACHE_CONTROL_HEADER = "Cache-Control"
NO_STORE_VALUE = "no-store"
# HSTS seulement quand l'application est déclarée servie en HTTPS
# (`SESSION_COOKIE_SECURE`) ; ignoré par le navigateur sur une réponse HTTP.
STRICT_TRANSPORT_SECURITY_HEADER = "Strict-Transport-Security"
STRICT_TRANSPORT_SECURITY_VALUE = "max-age=31536000"
# Gabarit commun des pages et forme de ses scripts inline (mode sombre),
# autorisés par leur empreinte dans une CSP sans 'unsafe-inline'.
BASE_LAYOUT_TEMPLATE = "base.html"
INLINE_SCRIPT_PATTERN = re.compile(r"<script>(.*?)</script>", re.DOTALL)


class UserLevel(IntEnum):
    """Niveaux d'accès stockés dans la colonne `users.level`."""

    STUDENT = 0
    TEACHER = 1
    ADMIN = 2


def get_current_user() -> dict | None:
    """Relit dans la base l'utilisateur connecté.

    L'identifiant vient de la session, mais le niveau est celui de la base :
    un compte rétrogradé ou supprimé perd son accès dès la requête suivante,
    sans attendre sa reconnexion. Le niveau copié dans la session est remis à
    jour, pour que les contrôles propres à chaque page restent cohérents. La
    ligne est gardée dans `g` jusqu'à la fin de la requête.

    Returns:
        Colonnes du compte (sans son mot de passe haché), ou None si
        personne n'est connecté, si le compte n'existe plus, ou si son mot
        de passe a changé depuis l'ouverture de la session (la session est
        alors vidée).

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    if CURRENT_USER_CACHE_KEY in g:
        logger.debug("Current user read from the request cache")
    else:
        setattr(g, CURRENT_USER_CACHE_KEY, _load_session_user())
    return g.get(CURRENT_USER_CACHE_KEY)


def _load_session_user() -> dict | None:
    """Charge dans la base l'utilisateur dont l'identifiant est en session.

    Une session sans identifiant n'est pas une erreur : personne n'est
    connecté. Un identifiant dont le compte n'existe plus, ou une session
    ouverte avec un autre mot de passe que l'actuel (réinitialisation par
    l'administrateur, premier mot de passe choisi ailleurs, session sans
    empreinte), vide la session : le navigateur doit se reconnecter.

    Returns:
        Colonnes du compte, ou None.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    user_id = session.get(SESSION_USER_ID_KEY)
    if user_id is None:
        logger.debug("No user in the session")
        user = None
    else:
        user = find_session_user(user_id, session.get(SESSION_CREDENTIAL_KEY))
        if user is None:
            logger.warning(
                "Session refused: unknown account or password changed"
            )
            session.clear()
        else:
            _refresh_session_level(user)
    return user


def _refresh_session_level(user: dict) -> None:
    """Recopie dans la session le niveau que la base donne à l'utilisateur.

    Args:
        user: Ligne de l'utilisateur, lue dans la base.

    Returns:
        None
    """
    if session.get(SESSION_USER_LEVEL_KEY) == user["level"]:
        logger.debug("Session level already matches the database")
    else:
        logger.warning("Session level differs from the database, refreshed")
        session[SESSION_USER_LEVEL_KEY] = user["level"]


def dashboard_endpoint_for_level(level: int) -> str:
    """Donne la route du tableau de bord associé à un niveau.

    Elle sert au lien de retour de la page 403.

    Args:
        level: Niveau de l'utilisateur, lu dans la table `users`.

    Returns:
        Nom de route utilisable avec `url_for`.

    Raises:
        ValueError: Si le niveau ne correspond à aucun rôle.
    """
    match level:
        case UserLevel.STUDENT:
            endpoint = "tableau_de_bord"
        case UserLevel.TEACHER:
            endpoint = "teacher_dashboard"
        case UserLevel.ADMIN:
            endpoint = "admin_dashboard"
        case _:
            logger.error("Unknown user level: %r", level)
            raise ValueError(f"Niveau d'utilisateur inconnu : {level!r}")
    logger.debug("Dashboard of level %d: %s", level, endpoint)
    return endpoint


def current_dashboard_endpoint() -> str:
    """Donne la route de la page d'accueil de l'utilisateur connecté.

    C'est le tableau de bord de son rôle, ou la page de connexion si
    personne n'est connecté.

    Returns:
        Nom de route utilisable avec `url_for`.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    user = get_current_user()
    if user is None:
        logger.debug("No user connected, home is the login page")
        endpoint = LOGIN_ENDPOINT
    else:
        endpoint = dashboard_endpoint_for_level(user["level"])
    return endpoint


def role_required(
    *allowed_levels: int,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Réserve une page aux utilisateurs de certains niveaux.

    Le décorateur retourné relit l'utilisateur dans la base avant d'appeler
    la vue : un visiteur sans compte est redirigé vers la connexion, un
    utilisateur d'un autre niveau reçoit l'erreur 403, et un compte qui n'a
    pas encore choisi son premier mot de passe est redirigé vers le
    formulaire correspondant (seules les vues de `FIRST_PASSWORD_ENDPOINTS`
    lui restent ouvertes). Comme le contrôle précède la vue, aucune écriture
    n'a lieu quand l'accès est refusé.

    Args:
        *allowed_levels: Niveaux autorisés, au moins un (`UserLevel`).

    Returns:
        Décorateur à placer sur la vue à protéger.

    Raises:
        ValueError: Si aucun niveau n'est donné ou si un niveau est inconnu.
    """
    try:
        authorized_levels = frozenset(map(UserLevel, allowed_levels))
    except ValueError as err:
        logger.error("Unknown access level given to role_required: %s", err)
        raise
    if authorized_levels:
        logger.debug("Role restriction: %s", sorted(authorized_levels))
    else:
        logger.error("No access level given to role_required")
        raise ValueError("Au moins un niveau d'accès est requis.")
    return functools.partial(
        _restrict_to_levels, authorized_levels=authorized_levels
    )


def _restrict_to_levels(
    view: Callable[..., Any], authorized_levels: frozenset[UserLevel]
) -> Callable[..., Any]:
    """Enveloppe une vue pour la réserver à certains niveaux.

    Args:
        view: Vue à protéger.
        authorized_levels: Niveaux autorisés, posés sur la vue retournée.

    Returns:
        Vue qui contrôle l'accès avant d'appeler `view`.
    """
    @functools.wraps(view)
    def check_access(*args: Any, **kwargs: Any) -> Any:
        """Appelle la vue seulement si l'accès est autorisé.

        Args:
            *args: Arguments positionnels transmis à la vue.
            **kwargs: Valeurs de l'adresse transmises à la vue.

        Returns:
            La réponse de la vue, ou une redirection vers la connexion.
        """
        denial = _deny_unless_allowed(authorized_levels)
        if denial is None:
            response = view(*args, **kwargs)
        else:
            response = denial
        return response

    setattr(check_access, ALLOWED_LEVELS_ATTRIBUTE, authorized_levels)
    return check_access


def _deny_unless_allowed(
    authorized_levels: frozenset[UserLevel],
) -> Response | None:
    """Contrôle l'accès de l'utilisateur connecté à la page demandée.

    Args:
        authorized_levels: Niveaux autorisés à ouvrir la page.

    Returns:
        None si l'accès est autorisé, sinon une redirection vers la page de
        connexion (visiteur sans compte) ou vers le formulaire du premier
        mot de passe (compte qui doit encore en choisir un).

    Raises:
        werkzeug.exceptions.Forbidden: Si le niveau n'est pas autorisé.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    user = get_current_user()
    if user is None:
        logger.info("Anonymous access to %s redirected", request.endpoint)
        denial = redirect(url_for(LOGIN_ENDPOINT))
    elif (
        user["must_change_password"]
        and request.endpoint not in FIRST_PASSWORD_ENDPOINTS
    ):
        # l'état vient de la base (relue à chaque requête), pas de la session
        logger.info(
            "Access to %s redirected: first password not set", request.endpoint
        )
        denial = redirect(url_for(FIRST_PASSWORD_ENDPOINT))
    elif user["level"] in authorized_levels:
        logger.debug(
            "Level %d allowed on %s", user["level"], request.endpoint
        )
        denial = None
    else:
        logger.warning(
            "Level %d refused on %s", user["level"], request.endpoint
        )
        abort(HTTPStatus.FORBIDDEN)
    return denial


def get_csrf_token() -> str:
    """Donne le jeton anti-CSRF de la session, créé s'il n'existe pas encore.

    Le jeton est aléatoire et propre à la session. Le formulaire protégé le
    renvoie dans un champ caché ; une page d'un autre site ne peut ni le lire
    ni le deviner, donc ne peut pas envoyer ce formulaire à la place de
    l'utilisateur.

    Returns:
        Le jeton à placer dans le champ caché `CSRF_FORM_FIELD`.
    """
    token = session.get(SESSION_CSRF_TOKEN_KEY)
    if token is None:
        token = secrets.token_urlsafe(CSRF_TOKEN_BYTES)
        session[SESSION_CSRF_TOKEN_KEY] = token
        logger.debug("CSRF token created")
    else:
        logger.debug("CSRF token read from the session")
    return token


def is_csrf_token_valid(submitted_token: str | None) -> bool:
    """Compare le jeton reçu avec celui de la session.

    Args:
        submitted_token: Valeur du champ caché envoyé par le formulaire, ou
            None s'il manque.

    Returns:
        True si la session a un jeton et si le jeton reçu est identique.
    """
    expected_token = session.get(SESSION_CSRF_TOKEN_KEY)
    if not expected_token or not submitted_token:
        logger.warning("CSRF token missing from the session or the form")
        is_valid = False
    else:
        is_valid = hmac.compare_digest(
            expected_token.encode(), submitted_token.encode()
        )
        logger.debug("CSRF token compared, valid: %s", is_valid)
    return is_valid


def csrf_protected(view: Callable[..., Any]) -> Callable[..., Any]:
    """Réserve une vue POST aux formulaires qui renvoient le jeton anti-CSRF.

    Le jeton est lu dans le champ caché `CSRF_FORM_FIELD` avant d'appeler
    la vue : un jeton absent ou faux répond 400, sans rien écrire. À placer
    sous `role_required`, pour que le rôle soit contrôlé en premier.

    Args:
        view: Vue à protéger.

    Returns:
        Vue qui vérifie le jeton avant d'appeler `view`.
    """
    @functools.wraps(view)
    def check_csrf_token(*args: Any, **kwargs: Any) -> Any:
        """Appelle la vue seulement si le jeton du formulaire est valide.

        Le refus est journalisé sans le jeton reçu.

        Args:
            *args: Arguments positionnels transmis à la vue.
            **kwargs: Valeurs de l'adresse transmises à la vue.

        Returns:
            La réponse de la vue.

        Raises:
            werkzeug.exceptions.BadRequest: Si le jeton manque ou est faux.
        """
        if is_csrf_token_valid(request.form.get(CSRF_FORM_FIELD)):
            response = view(*args, **kwargs)
        else:
            logger.warning(
                "Form refused on %s: invalid CSRF token", request.endpoint
            )
            abort(HTTPStatus.BAD_REQUEST, description=CSRF_FORM_ERROR)
        return response

    logger.debug("CSRF protection added to %s", view.__name__)
    return check_csrf_token


def max_request_bytes(
    limit_bytes: int, field_bytes: int | None = None
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Relève la taille maximale du corps d'une requête pour une seule vue.

    Tous les corps sont bornés par `MAX_CONTENT_LENGTH` (`create_app`) :
    une vue qui reçoit un fichier relève sa limite ici. À placer sous
    `role_required` (un visiteur refusé n'a pas son corps lu) et au-dessus
    de `csrf_protected`, qui lit le formulaire avant la vue : la limite est
    alors posée avant la première lecture du corps, et un corps plus gros
    répond 413 sans être lu en entier. Werkzeug borne aussi chaque champ de
    texte (500 000 octets par défaut) : une vue dont un champ de texte est
    plus long, comme le contenu HTML d'une leçon, relève cette limite avec
    `field_bytes`.

    Args:
        limit_bytes: Taille maximale du corps de cette vue, en octets.
        field_bytes: Taille maximale d'un champ de texte de cette vue, en
            octets ; None garde la limite de Werkzeug.

    Returns:
        Décorateur à placer sur la vue.
    """
    def decorate(view: Callable[..., Any]) -> Callable[..., Any]:
        """Enveloppe la vue pour poser la limite avant son exécution.

        Args:
            view: Vue qui reçoit un envoi volumineux.

        Returns:
            Vue qui pose la limite de la requête avant d'être appelée.
        """
        @functools.wraps(view)
        def apply_limit(*args: Any, **kwargs: Any) -> Any:
            """Pose la limite sur la requête puis appelle la vue.

            Args:
                *args: Arguments positionnels transmis à la vue.
                **kwargs: Valeurs de l'adresse transmises à la vue.

            Returns:
                La réponse de la vue.
            """
            request.max_content_length = limit_bytes
            if field_bytes is None:
                logger.debug("Text fields keep the default size limit")
            else:
                request.max_form_memory_size = field_bytes
            logger.debug("Request body limited to %d bytes", limit_bytes)
            return view(*args, **kwargs)

        return apply_limit

    logger.debug("Request size limit of %d bytes declared", limit_bytes)
    return decorate


def discard_csrf_token() -> None:
    """Retire le jeton anti-CSRF de la session une fois le formulaire traité.

    Returns:
        None
    """
    session.pop(SESSION_CSRF_TOKEN_KEY, None)
    logger.debug("CSRF token discarded")


def register_security(app: Flask) -> None:
    """Branche le contrôle d'accès sur l'application.

    Enregistre le refus des routes ni publiques ni protégées : une page
    ajoutée sans `role_required` est bloquée au lieu d'être ouverte à tous.
    Chaque réponse, pages d'erreur comprises, interdit son affichage dans
    un cadre. Elle rend aussi `get_csrf_token` disponible dans les gabarits.

    Args:
        app: Application Flask à protéger.

    Returns:
        None
    """
    app.before_request(_refuse_unclassified_endpoint)
    app.after_request(add_frame_protection)
    app.after_request(add_browser_protections)
    app.context_processor(_student_notification_context)
    # les gabarits placent le jeton dans leurs formulaires :
    # <input type="hidden" name="csrf_token" value="{{ get_csrf_token() }}">
    app.jinja_env.globals["get_csrf_token"] = get_csrf_token
    logger.debug("Access control registered")


def _student_notification_context() -> dict[str, int]:
    """Expose le nombre de notifications non lues dans l'espace étudiant.

    Le rôle vient de l'utilisateur relu en base par le contrôle d'accès ;
    les rôles professeur et administrateur n'obtiennent aucun compteur.

    Returns:
        Dictionnaire de contexte pour les gabarits.

    Raises:
        sqlite3.Error: Si le compteur des notifications ne peut pas être lu.
    """
    user = get_current_user()
    if user is not None and user["level"] == UserLevel.STUDENT:
        with closing(
            get_connection(current_app.config["DATABASE"])
        ) as connection:
            count_row = connection.execute(
                load_query("notifications/get_unread_notification_count_by_user"),
                {"user_id": user["id"]},
            ).fetchone()
        unread_count = count_row["unread_count"]
    else:
        unread_count = 0
    logger.debug("Student notification badge count prepared")
    return {"unread_notification_count": unread_count}


def add_frame_protection(response: Response) -> Response:
    """Interdit l'affichage de la réponse dans un cadre (clickjacking).

    Pose `X-Frame-Options: DENY` et ajoute `frame-ancestors 'none'` à la
    politique CSP de la réponse : une CSP déjà posée par la vue (aperçus,
    médias) garde toutes ses directives, et une directive `frame-ancestors`
    déjà présente n'est pas remplacée.

    Args:
        response: Réponse de la vue, ou d'une page d'erreur.

    Returns:
        La même réponse, avec ses en-têtes de protection.
    """
    response.headers[FRAME_OPTIONS_HEADER] = FRAME_OPTIONS_VALUE
    policy = response.headers.get(CONTENT_SECURITY_POLICY_HEADER)
    if policy is None:
        response.headers[CONTENT_SECURITY_POLICY_HEADER] = (
            FRAME_ANCESTORS_DIRECTIVE
        )
    elif FRAME_ANCESTORS_DIRECTIVE_NAME in policy:
        logger.debug("Content-Security-Policy already sets frame-ancestors")
    else:
        response.headers[CONTENT_SECURITY_POLICY_HEADER] = (
            f"{policy.rstrip('; ')}; {FRAME_ANCESTORS_DIRECTIVE}"
        )
    logger.debug("Frame protection headers added to the response")
    return response


def add_browser_protections(response: Response) -> Response:
    """Ajoute les en-têtes qui limitent ce que le navigateur devine ou garde.

    `X-Content-Type-Options: nosniff` et `Referrer-Policy: same-origin` sont
    posés partout ; `Cache-Control: no-store` seulement sur une page privée
    (protégée par `role_required`) ; `Strict-Transport-Security` seulement si
    `SESSION_COOKIE_SECURE` déclare l'application servie en HTTPS. Un en-tête
    déjà posé par la vue (médias, PDF, aperçus) est conservé.

    Args:
        response: Réponse de la vue, ou d'une page d'erreur.

    Returns:
        La même réponse, avec ses en-têtes.
    """
    response.headers.setdefault(
        CONTENT_TYPE_OPTIONS_HEADER, CONTENT_TYPE_OPTIONS_VALUE
    )
    response.headers.setdefault(REFERRER_POLICY_HEADER, REFERRER_POLICY_VALUE)
    view = current_app.view_functions.get(request.endpoint)
    if hasattr(view, ALLOWED_LEVELS_ATTRIBUTE):
        response.headers.setdefault(CACHE_CONTROL_HEADER, NO_STORE_VALUE)
    else:
        logger.debug("Public page: caching left to the view")
    if current_app.config.get("SESSION_COOKIE_SECURE"):
        response.headers.setdefault(
            STRICT_TRANSPORT_SECURITY_HEADER, STRICT_TRANSPORT_SECURITY_VALUE
        )
    else:
        logger.debug("HTTPS not declared: no Strict-Transport-Security")
    logger.debug("Browser protection headers added to the response")
    return response


def _refuse_unclassified_endpoint() -> None:
    """Refuse une route qui n'est ni publique ni protégée par un rôle.

    Sans cela, un développeur qui ajoute une page et oublie
    `role_required` l'ouvrirait à tous les visiteurs. Une adresse inconnue
    (pas de route) n'est pas concernée : Flask répond 404.

    Returns:
        None

    Raises:
        werkzeug.exceptions.Forbidden: Si la route n'est classée nulle part.
    """
    endpoint = request.endpoint
    view = current_app.view_functions.get(endpoint)
    if (
        endpoint is None
        or endpoint in PUBLIC_ENDPOINTS
        or hasattr(view, ALLOWED_LEVELS_ATTRIBUTE)
    ):
        logger.debug("Endpoint %s is classified", endpoint)
    else:
        logger.error("Endpoint %s is neither public nor protected", endpoint)
        abort(HTTPStatus.FORBIDDEN)


def base_layout_script_hashes() -> list[str]:
    """Calcule l'empreinte CSP de chaque script inline de base.html.

    Les empreintes SHA-256 sont recalculées depuis le gabarit à chaque
    appel : elles suivent ses modifications sans que base.html change.
    Seuls les scripts sans attribut, écrits tels quels, sont retenus.

    Returns:
        Les sources CSP de la forme 'sha256-…', une par script inline.

    Raises:
        jinja2.TemplateNotFound: Si le gabarit base.html est introuvable.
    """
    jinja_environment = current_app.jinja_env
    template_source = jinja_environment.loader.get_source(
        jinja_environment, BASE_LAYOUT_TEMPLATE
    )[0]
    script_hashes = [
        "'sha256-"
        + base64.b64encode(
            hashlib.sha256(script.encode("utf-8")).digest()
        ).decode("ascii")
        + "'"
        for script in INLINE_SCRIPT_PATTERN.findall(template_source)
    ]
    logger.debug("%d base layout inline script(s) hashed", len(script_hashes))
    return script_hashes
