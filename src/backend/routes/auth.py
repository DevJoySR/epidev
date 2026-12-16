"""Pages d'authentification : connexion, premier mot de passe, inscription."""

import logging
import math
import sqlite3
from http import HTTPStatus

from flask import (
    abort,
    current_app,
    make_response,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.exceptions import BadRequest, ServiceUnavailable
from werkzeug.wrappers import Response

from backend.messages import (
    CSRF_FORM_ERROR,
    FIRST_PASSWORD_INVALID_FORM_ERROR,
    FIRST_PASSWORD_SAME_AS_TEMPORARY_ERROR,
    LOGIN_INVALID_CREDENTIALS_ERROR,
    LOGIN_INVALID_FORM_ERROR,
    LOGIN_INVALID_ROLE_ERROR,
    LOGIN_MISSING_FIELDS_ERROR,
    LOGIN_THROTTLED_ERROR,
    LOGIN_UNAVAILABLE_ERROR,
    PASSWORD_RESET_MISSING_EMAIL_ERROR,
    PASSWORD_RESET_NOT_ACTIVE_MESSAGE,
    REGISTRATION_MISSING_FIELDS_ERROR,
    REGISTRATION_NOT_ACTIVE_ERROR,
    REGISTRATION_PASSWORD_MISMATCH_ERROR,
)
from backend.password_policy import (
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    check_new_password,
)
from backend.security import (
    CSRF_FORM_FIELD,
    FIRST_PASSWORD_ENDPOINT,
    SESSION_CREDENTIAL_KEY,
    SESSION_USER_ID_KEY,
    UserLevel,
    dashboard_endpoint_for_level,
    discard_csrf_token,
    get_csrf_token,
    get_current_user,
    is_csrf_token_valid,
    role_required,
)
from backend.services.login_throttle import (
    KNOWN_DEVICE_COOKIE,
    SECONDS_PER_DAY,
    TRUSTED_DEVICE_DAYS_SETTING,
    LoginAttempt,
    record_successful_login,
    reserve_login_attempt,
)
from backend.services.users import (
    FirstPasswordOutcome,
    authenticate_user,
    renewed_session_credential,
    session_credential,
    set_first_password,
)

logger = logging.getLogger(__name__)

STUDENT_LEVEL = 0
TEACHER_LEVEL = 1
ADMIN_LEVEL = 2
SECONDS_PER_MINUTE = 60
RETRY_AFTER_HEADER = "Retry-After"

ROLE_ENDPOINTS = {
    STUDENT_LEVEL: "tableau_de_bord",
    TEACHER_LEVEL: "teacher_dashboard",
    ADMIN_LEVEL: "admin_dashboard",
}


def show_login_form() -> str:
    """Affiche le formulaire de connexion, vide.

    Sert à la fois la page d'accueil (`/`) et la page de connexion
    (`/login`) quand elle est demandée en GET.

    Returns:
        La page de connexion.
    """
    logger.info("Login page displayed")
    return render_template("login.html", error=None, email="")


def submit_login() -> Response:
    """Traite l'envoi du formulaire de connexion.

    Jeton anti-CSRF absent ou faux, ou champ manquant : 400, sans compter
    d'échec (un autre site ne peut pas connecter le navigateur à un compte
    choisi). Puis le limiteur (`services/login_throttle.py`) : 429 avec
    `Retry-After` avant toute vérification du mot de passe. Adresse
    inconnue et mauvais mot de passe : même réponse 401, même coût. Le
    compte reconnu va vers son espace, ou vers son premier mot de passe.

    Returns:
        Une redirection si la connexion réussit, sinon la page
        de connexion avec un message d'erreur et un code HTTP.

    Raises:
        werkzeug.exceptions.BadRequest: Si l'adresse du client n'est pas
            une adresse IP (proxy mal configuré).
        werkzeug.exceptions.ServiceUnavailable: Si le limiteur ne peut pas
            lire ou écrire la base ; aucune session n'est ouverte.
    """
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    if not is_csrf_token_valid(request.form.get(CSRF_FORM_FIELD)):
        logger.warning("Login rejected: invalid form token")
        response = _render_login_error(
            LOGIN_INVALID_FORM_ERROR, email, HTTPStatus.BAD_REQUEST
        )
    elif not email or not password:
        logger.info("Login rejected: missing email or password")
        response = _render_login_error(
            LOGIN_MISSING_FIELDS_ERROR, email, HTTPStatus.BAD_REQUEST
        )
    else:
        response = _check_login(email, password)
    return response


def _check_login(email: str, password: str) -> Response:
    """Applique le limiteur puis vérifie les identifiants saisis.

    Une tentative refusée par le limiteur ne vérifie pas le mot de passe :
    même le bon mot de passe reçoit 429 tant que l'attente n'est pas finie.

    Args:
        email: Adresse e-mail saisie, normalisée.
        password: Mot de passe saisi, en clair.

    Returns:
        La redirection de la connexion réussie, ou la page de connexion
        avec son erreur (429, 401 ou 403).

    Raises:
        werkzeug.exceptions.BadRequest: Voir `submit_login`.
        werkzeug.exceptions.ServiceUnavailable: Voir `submit_login`.
    """
    attempt = _reserve_login_attempt(email)
    if not attempt.allowed:
        minutes = math.ceil(attempt.retry_after / SECONDS_PER_MINUTE)
        logger.warning("Login refused: too many failed attempts")
        response = _render_login_error(
            LOGIN_THROTTLED_ERROR.format(minutes=minutes),
            email,
            HTTPStatus.TOO_MANY_REQUESTS,
        )
        response.headers[RETRY_AFTER_HEADER] = str(attempt.retry_after)
    else:
        user = _authenticate(email, password)
        if user is None:
            logger.warning("Login rejected: invalid credentials")
            response = _render_login_error(
                LOGIN_INVALID_CREDENTIALS_ERROR, email, HTTPStatus.UNAUTHORIZED
            )
        else:
            response = _open_session(user, attempt, email)
    return response


def _authenticate(email: str, password: str) -> sqlite3.Row | None:
    """Vérifie les identifiants, en refusant la connexion si la base tombe.

    Args:
        email: Adresse e-mail saisie, normalisée.
        password: Mot de passe saisi, en clair.

    Returns:
        Le compte si le mot de passe est bon, sinon None.

    Raises:
        werkzeug.exceptions.ServiceUnavailable: Si la base des comptes ne
            répond pas ; la tentative reste comptée comme un échec.
    """
    try:
        user = authenticate_user(email, password)
    except sqlite3.Error as err:
        logger.error("Login refused: account storage unavailable")
        raise ServiceUnavailable(description=LOGIN_UNAVAILABLE_ERROR) from err
    return user


def _reserve_login_attempt(email: str) -> LoginAttempt:
    """Passe la tentative au limiteur, avec l'adresse IP et le cookie d'appareil.

    L'adresse est celle de la connexion, ou celle donnée par un proxy de
    confiance si `TRUSTED_PROXY_COUNT` est configuré (`create_app`) : un
    en-tête `X-Forwarded-For` envoyé par le client n'est jamais lu sinon.

    Args:
        email: Adresse e-mail saisie, normalisée.

    Returns:
        La tentative, acceptée ou refusée.

    Raises:
        werkzeug.exceptions.BadRequest: Si l'adresse du client n'est pas
            une adresse IP.
        werkzeug.exceptions.ServiceUnavailable: Si la base du limiteur ne
            répond pas ; la tentative est refusée sans vérification.
    """
    try:
        attempt = reserve_login_attempt(
            request.remote_addr, email, request.cookies.get(KNOWN_DEVICE_COOKIE)
        )
    except ValueError as err:
        logger.warning("Login refused: invalid client address")
        raise BadRequest() from err
    except sqlite3.Error as err:
        logger.error("Login refused: throttle storage unavailable")
        raise ServiceUnavailable(description=LOGIN_UNAVAILABLE_ERROR) from err
    return attempt


def _open_session(
    user: sqlite3.Row, attempt: LoginAttempt, email: str
) -> Response:
    """Ouvre la session du compte reconnu et le redirige vers son espace.

    Efface les échecs de la source, remplace la session, pose le cookie.

    Args:
        user: Ligne du compte dont le mot de passe est bon.
        attempt: Tentative acceptée par le limiteur.
        email: Adresse e-mail saisie (réaffichée si le rôle est invalide).

    Returns:
        La redirection vers le tableau de bord ou le premier mot de passe,
        ou la page de connexion en 403 si le rôle est inconnu.

    Raises:
        werkzeug.exceptions.ServiceUnavailable: Si la réussite ne peut pas
            être enregistrée (aucune session n'est ouverte).
    """
    level = user["level"]
    endpoint = ROLE_ENDPOINTS.get(level)
    if endpoint is None:
        logger.error("Login rejected: unknown user level")
        response = _render_login_error(
            LOGIN_INVALID_ROLE_ERROR, email, HTTPStatus.FORBIDDEN
        )
    else:
        device_token = _record_successful_login(attempt, user["password_hash"])
        _write_session(user)
        # le compte à initialiser n'ouvre que le premier mot de passe
        if user["must_change_password"]:
            logger.info("User authenticated, first password still to be set")
            target_endpoint = FIRST_PASSWORD_ENDPOINT
        else:
            logger.info("User authenticated successfully")
            target_endpoint = endpoint
        response = redirect(url_for(target_endpoint))
        _set_known_device_cookie(response, device_token)
    return response


def _set_known_device_cookie(response: Response, device_token: str | None) -> None:
    """Pose le cookie d'appareil connu sur la réponse de connexion réussie.

    Le cookie est `HttpOnly` (illisible par un script), `SameSite=Lax`,
    `Secure` si le cookie de session l'est ou si la requête arrive en
    HTTPS, et expire avec l'exemption.

    Args:
        response: Redirection de la connexion réussie.
        device_token: Valeur signée du cookie, ou None si les appareils
            connus sont désactivés.

    Returns:
        None
    """
    if device_token is not None:
        response.set_cookie(
            KNOWN_DEVICE_COOKIE,
            device_token,
            max_age=current_app.config[TRUSTED_DEVICE_DAYS_SETTING]
            * SECONDS_PER_DAY,
            httponly=True,
            secure=current_app.config["SESSION_COOKIE_SECURE"]
            or request.is_secure,
            samesite="Lax",
        )
        logger.debug("Known device cookie set")
    else:
        logger.debug("Known devices disabled, no cookie set")


def _write_session(user: sqlite3.Row) -> None:
    """Remplace la session par celle du compte reconnu.

    La session est d'abord vidée (pas de fixation de session) ; elle ne
    reçoit ni le mot de passe ni son hash, seulement son empreinte HMAC
    (`session_credential`), qui la révoque dès que le mot de passe change.
    Le cookie de session est signé mais lisible par son porteur : il ne
    contient ni l'adresse e-mail ni le nom de famille, seulement le prénom
    affiché dans l'en-tête des pages.

    Args:
        user: Ligne du compte dont le mot de passe est bon (avec son hash).

    Returns:
        None
    """
    session.clear()
    session[SESSION_USER_ID_KEY] = user["id"]
    session["user_level"] = user["level"]
    session["user_first_name"] = user["first_name"]
    session[SESSION_CREDENTIAL_KEY] = session_credential(user["password_hash"])
    logger.debug("Session opened for the authenticated account")


def _record_successful_login(
    attempt: LoginAttempt, password_hash: str
) -> str | None:
    """Signale au limiteur une connexion réussie.

    Args:
        attempt: Tentative acceptée dont le mot de passe était bon.
        password_hash: Hash actuel du mot de passe, qui lie le cookie
            d'appareil connu à ce mot de passe (jamais écrit dans le
            cookie).

    Returns:
        La valeur du cookie d'appareil connu, ou None s'il est désactivé.

    Raises:
        werkzeug.exceptions.ServiceUnavailable: Si la base du limiteur ne
            répond pas.
    """
    try:
        device_token = record_successful_login(attempt, password_hash)
    except sqlite3.Error as err:
        logger.error("Login refused: success could not be recorded")
        raise ServiceUnavailable(description=LOGIN_UNAVAILABLE_ERROR) from err
    return device_token


def _render_login_error(message: str, email: str, status: HTTPStatus) -> Response:
    """Construit la page de connexion avec un message d'erreur.

    Args:
        message: Message affiché au-dessus du formulaire.
        email: Adresse e-mail réaffichée dans le champ.
        status: Code HTTP de la réponse.

    Returns:
        La page de connexion, avec son code HTTP.
    """
    page = render_template("login.html", error=message, email=email)
    logger.debug("Login page built with status %d", status)
    return make_response(page, status)


def logout() -> Response:
    """Déconnecte l'utilisateur qui envoie le formulaire « Déconnexion ».

    La déconnexion est une requête POST qui porte le jeton anti-CSRF de la
    session : un autre site (lien, image, redirection) ne peut plus
    déconnecter l'utilisateur à son insu. Une session sans compte (déjà
    déconnectée, par exemple dans un autre onglet) est vidée sans jeton.

    Returns:
        Une redirection vers la page de connexion.

    Raises:
        werkzeug.exceptions.BadRequest: Si un compte est connecté et que le
            jeton du formulaire manque ou est faux ; la session est gardée.
    """
    if SESSION_USER_ID_KEY not in session:
        logger.info("Logout requested without a connected account")
        session.clear()
    elif is_csrf_token_valid(request.form.get(CSRF_FORM_FIELD)):
        session.clear()
        logger.info("User logged out")
    else:
        logger.warning("Logout refused: invalid CSRF token")
        abort(HTTPStatus.BAD_REQUEST, description=CSRF_FORM_ERROR)

    return redirect(url_for("login"))


def _render_first_password_form(
    error: str | None, status: HTTPStatus
) -> Response:
    """Construit la réponse du formulaire du premier mot de passe.

    Le formulaire ne réaffiche jamais ce qui a été saisi. La réponse n'est
    pas mise en cache : elle contient le jeton anti-CSRF de la session.

    Args:
        error: Message d'erreur à afficher, ou None.
        status: Code HTTP de la réponse.

    Returns:
        La page du formulaire, avec son code HTTP.
    """
    page = render_template(
        "premier_mot_de_passe.html",
        error=error,
        csrf_token=get_csrf_token(),
        min_length=MIN_PASSWORD_LENGTH,
        max_length=MAX_PASSWORD_LENGTH,
    )
    response = make_response(page, status)
    response.headers["Cache-Control"] = "no-store"
    logger.debug("First password form built with status %d", status)
    return response


def _redirect_to_dashboard(user_level: int) -> Response:
    """Redirige vers le tableau de bord du rôle donné.

    Args:
        user_level: Niveau de l'utilisateur, lu dans la base.

    Returns:
        Une redirection vers le tableau de bord de ce niveau.
    """
    logger.debug("Redirecting to the dashboard of level %d", user_level)
    return redirect(url_for(dashboard_endpoint_for_level(user_level)))


@role_required(UserLevel.STUDENT, UserLevel.TEACHER, UserLevel.ADMIN)
def show_first_password_form() -> Response:
    """Affiche le formulaire du premier mot de passe.

    La page est celle du compte connecté : elle ne dépend d'aucune valeur de
    l'adresse ni du formulaire. Un compte qui a déjà choisi son mot de passe
    n'a rien à faire ici et est renvoyé vers son tableau de bord.

    Returns:
        Le formulaire, ou une redirection vers le tableau de bord.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    user = get_current_user()
    if user["must_change_password"]:
        logger.info("First password form displayed")
        response = _render_first_password_form(None, HTTPStatus.OK)
    else:
        logger.info("First password form skipped: nothing to change")
        response = _redirect_to_dashboard(user["level"])
    return response


@role_required(UserLevel.STUDENT, UserLevel.TEACHER, UserLevel.ADMIN)
def submit_first_password() -> Response:
    """Enregistre le premier mot de passe du compte connecté.

    Le compte modifié est toujours celui de la session, relu en base : le
    formulaire ne contient aucun identifiant. Dans l'ordre : un compte qui
    n'a plus rien à changer est renvoyé vers son tableau de bord sans
    écriture, un jeton anti-CSRF absent ou faux est refusé (403), puis le
    mot de passe est vérifié (400 s'il est refusé) et enregistré.

    Returns:
        Une redirection vers le tableau de bord quand le mot de passe est
        enregistré, sinon le formulaire avec son message d'erreur.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue ou écrite.
    """
    user = get_current_user()
    if not user["must_change_password"]:
        logger.info("First password refused: nothing to change")
        response = _redirect_to_dashboard(user["level"])
    elif not is_csrf_token_valid(request.form.get(CSRF_FORM_FIELD)):
        logger.warning("First password refused: invalid form token")
        response = _render_first_password_form(
            FIRST_PASSWORD_INVALID_FORM_ERROR, HTTPStatus.FORBIDDEN
        )
    else:
        response = _save_first_password(user["id"], user["level"])
    return response


def _save_first_password(user_id: int, user_level: int) -> Response:
    """Vérifie le mot de passe saisi puis l'enregistre.

    Args:
        user_id: Identifiant du compte connecté, lu dans la base.
        user_level: Niveau du compte, pour le tableau de bord de retour.

    Returns:
        Une redirection si le mot de passe est enregistré, sinon le
        formulaire avec son message d'erreur.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue ou écrite.
    """
    password = request.form.get("new_password", "")
    confirmation = request.form.get("confirm_password", "")
    error = check_new_password(password, confirmation)
    if error is None:
        outcome = set_first_password(
            user_id, password, session.get(SESSION_CREDENTIAL_KEY)
        )
        response = _answer_first_password_outcome(outcome, user_id, user_level)
    else:
        logger.info("First password refused: password rules not met")
        response = _render_first_password_form(error, HTTPStatus.BAD_REQUEST)
    return response


def _answer_first_password_outcome(
    outcome: FirstPasswordOutcome, user_id: int, user_level: int
) -> Response:
    """Choisit la réponse selon le résultat de l'enregistrement.

    Args:
        outcome: Résultat donné par `set_first_password`.
        user_id: Identifiant du compte de la session.
        user_level: Niveau du compte, pour le tableau de bord de retour.

    Returns:
        Une redirection vers le tableau de bord (ou vers la connexion si la
        session a été révoquée), ou le formulaire avec son message d'erreur
        si le mot de passe est celui du compte temporaire.

    Raises:
        ValueError: Si le résultat n'est pas reconnu.
    """
    match outcome:
        case FirstPasswordOutcome.SAVED:
            discard_csrf_token()
            response = _keep_session_after_first_password(user_id, user_level)
        case FirstPasswordOutcome.SAME_AS_TEMPORARY:
            response = _render_first_password_form(
                FIRST_PASSWORD_SAME_AS_TEMPORARY_ERROR, HTTPStatus.BAD_REQUEST
            )
        case FirstPasswordOutcome.NOT_PENDING:
            logger.info("First password not saved: nothing left to change")
            response = _redirect_to_dashboard(user_level)
        case FirstPasswordOutcome.SESSION_REVOKED:
            # réinitialisation arrivée pendant la requête : la session a été
            # ouverte avec un autre mot de passe, elle est fermée
            session.clear()
            logger.warning("First password refused: revoked session closed")
            response = redirect(url_for("login"))
        case _:
            logger.error("Unknown first password outcome: %r", outcome)
            raise ValueError(f"Résultat inconnu : {outcome!r}")
    return response


def _keep_session_after_first_password(
    user_id: int, user_level: int
) -> Response:
    """Rattache la session au mot de passe qu'elle vient de choisir.

    Le changement de hash révoque toutes les sessions du compte, celle-ci
    comprise : elle reçoit l'empreinte du nouveau mot de passe pour rester
    ouverte. Si le compte a été réinitialisé entre-temps, la session est
    fermée et l'utilisateur doit se reconnecter.

    Args:
        user_id: Identifiant du compte de la session.
        user_level: Niveau du compte, pour le tableau de bord de retour.

    Returns:
        Une redirection vers le tableau de bord, ou vers la connexion.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    credential = renewed_session_credential(user_id)
    if credential is None:
        session.clear()
        logger.warning("First password saved but the account changed since")
        response = redirect(url_for("login"))
    else:
        session[SESSION_CREDENTIAL_KEY] = credential
        logger.info("First password set, leading to the dashboard")
        response = _redirect_to_dashboard(user_level)
    return response


def show_password_reset_form() -> str:
    """Affiche le formulaire « Mot de passe oublié », vide.

    Le formulaire demande seulement l'adresse e-mail du compte.

    Returns:
        La page « Mot de passe oublié ».
    """
    logger.info("Password reset page displayed")
    return render_template(
        "mot_de_passe.html", error=None, message=None, email=""
    )


def submit_password_reset() -> tuple[str, HTTPStatus]:
    """Traite l'envoi du formulaire « Mot de passe oublié ».

    L'adresse e-mail est obligatoire. L'envoi du lien de réinitialisation
    n'est pas encore écrit : un formulaire complet reçoit seulement un
    message qui le dit. L'adresse n'est ni réaffichée ni journalisée.

    Returns:
        La page avec son message, et le code HTTP (400 si l'adresse
        manque, 200 sinon).
    """
    email = request.form.get("email", "").strip()
    if email:
        logger.info("Password reset requested, e-mails not implemented yet")
        page = render_template(
            "mot_de_passe.html",
            error=None,
            message=PASSWORD_RESET_NOT_ACTIVE_MESSAGE,
            email="",
        )
        return page, HTTPStatus.OK
    else:
        logger.info("Password reset rejected: missing email")
        page = render_template(
            "mot_de_passe.html",
            error=PASSWORD_RESET_MISSING_EMAIL_ERROR,
            message=None,
            email="",
        )
        return page, HTTPStatus.BAD_REQUEST


def show_registration_form() -> str:
    """Affiche le formulaire d'inscription.

    Page provisoire : les comptes ne se créent que par import CSV (voir la
    documentation technique, §5.1). Elle sera retirée ou remplacée.

    Returns:
        La page d'inscription.
    """
    logger.info("Registration page displayed")
    return render_template("inscription.html", error=None)


def submit_registration() -> tuple[str, HTTPStatus]:
    """Traite l'envoi du formulaire d'inscription.

    Tous les champs sont obligatoires et les deux mots de passe doivent
    être identiques. La création du compte n'est pas écrite : un
    formulaire valide reçoit le code 501.

    Returns:
        La page d'inscription avec son message d'erreur, et le code HTTP
        (400 si le formulaire est incomplet ou incohérent, 501 sinon).
    """
    username = request.form.get("username", "").strip()
    email = request.form.get("email", "").strip()
    password = request.form.get("password", "")
    confirmation = request.form.get("confirm_password", "")
    if not all([username, email, password, confirmation]):
        error = REGISTRATION_MISSING_FIELDS_ERROR
        status = HTTPStatus.BAD_REQUEST
    elif password != confirmation:
        error = REGISTRATION_PASSWORD_MISMATCH_ERROR
        status = HTTPStatus.BAD_REQUEST
    else:
        error = REGISTRATION_NOT_ACTIVE_ERROR
        status = HTTPStatus.NOT_IMPLEMENTED
    logger.info("Registration form answered with status %d", status)
    return render_template("inscription.html", error=error), status


# Adresse, nom de la route (celui qu'utilisent les gabarits dans url_for),
# vue et méthodes HTTP. Une même adresse a une vue par méthode : GET affiche
# le formulaire, POST le traite.
ROUTES = (
    ("/", "index", show_login_form, ["GET"]),
    ("/login", "login", show_login_form, ["GET"]),
    ("/login", "submit_login", submit_login, ["POST"]),
    (
        "/mot-de-passe-oublie",
        "mot_de_passe_oublie",
        show_password_reset_form,
        ["GET"],
    ),
    (
        "/mot-de-passe-oublie",
        "submit_password_reset",
        submit_password_reset,
        ["POST"],
    ),
    ("/inscription", "inscription", show_registration_form, ["GET"]),
    ("/inscription", "submit_registration", submit_registration, ["POST"]),
    # POST seulement : la déconnexion est un formulaire protégé par le jeton
    ("/logout", "logout", logout, ["POST"]),
    (
        "/premier-mot-de-passe",
        "first_password",
        show_first_password_form,
        ["GET"],
    ),
    (
        "/premier-mot-de-passe",
        "submit_first_password",
        submit_first_password,
        ["POST"],
    ),
)