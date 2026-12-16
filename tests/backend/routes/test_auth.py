"""Vérifie les pages d'authentification (`backend/routes/auth.py`)."""
import logging
import re
import sqlite3
import statistics
import threading
import time
from contextlib import closing
from http import HTTPStatus

import pytest
from flask import url_for
from markupsafe import escape
from werkzeug.security import check_password_hash, generate_password_hash

from backend import DEFAULT_MAX_REQUEST_BYTES, create_app

from backend.messages import (
    FIRST_PASSWORD_INVALID_FORM_ERROR,
    FIRST_PASSWORD_MISMATCH_ERROR,
    FIRST_PASSWORD_MISSING_FIELDS_ERROR,
    FIRST_PASSWORD_SAME_AS_TEMPORARY_ERROR,
    FIRST_PASSWORD_TOO_LONG_ERROR,
    FIRST_PASSWORD_TOO_SHORT_ERROR,
    FIRST_PASSWORD_WEAK_ERROR,
    LOGIN_INVALID_FORM_ERROR,
    LOGIN_MISSING_FIELDS_ERROR,
    LOGIN_THROTTLED_ERROR,
    LOGIN_UNAVAILABLE_ERROR,
    PASSWORD_RESET_MISSING_EMAIL_ERROR,
    PASSWORD_RESET_NOT_ACTIVE_MESSAGE,
    REGISTRATION_MISSING_FIELDS_ERROR,
    REGISTRATION_NOT_ACTIVE_ERROR,
    REGISTRATION_PASSWORD_MISMATCH_ERROR,
)
from backend.password_policy import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH
from backend.routes import auth as auth_routes
from backend.security import (
    SESSION_CREDENTIAL_KEY,
    SESSION_CSRF_TOKEN_KEY,
    SESSION_USER_ID_KEY,
    UserLevel,
)
from backend.services import login_throttle
from backend.services.login_throttle import KNOWN_DEVICE_COOKIE
from backend.services.users import get_dummy_password_hash
from common.database import get_connection

# Le premier mot de passe est haché par `services/users.py` : un hash rapide
# évite 0,2 s de calcul par test.
pytestmark = pytest.mark.usefixtures("fast_first_password_hash")

LOGGER_NAME = "backend.routes.auth"
TYPED_EMAIL = "lea.martin@epitech.eu"
TYPED_PASSWORD = "Sup3r-secret-pw"
TYPED_USERNAME = "lea.martin"
WRONG_PASSWORD = "Mauvais-mot-de-passe-9"
# Mot de passe temporaire donné à l'import, et mot de passe choisi ensuite.
TEMPORARY_PASSWORD = "Temporaire-2026-xK"
NEW_PASSWORD = "Nouveau-mot-de-passe-42"
FIRST_PASSWORD_URL = "/premier-mot-de-passe"
LOGIN_URL = "/login"
# Message de `messages.py`, écrit ici en clair : le même pour une adresse
# inconnue et pour un mauvais mot de passe.
LOGIN_INVALID_CREDENTIALS_ERROR = "Adresse e-mail ou mot de passe incorrect."
DASHBOARD_URLS = [
    (UserLevel.STUDENT, "/tableau-de-bord"),
    (UserLevel.TEACHER, "/professeur/tableau-de-bord"),
    (UserLevel.ADMIN, "/admin/tableau-de-bord"),
]
REGISTRATION_FORM = {
    "username": TYPED_USERNAME,
    "email": TYPED_EMAIL,
    "password": TYPED_PASSWORD,
    "confirm_password": TYPED_PASSWORD,
}


def send_login(test_client, form):
    # le formulaire porte le jeton anti-CSRF de la session, comme la vraie page
    with test_client.session_transaction() as session:
        token = session.setdefault(SESSION_CSRF_TOKEN_KEY, "jeton-de-connexion")
    return test_client.post(LOGIN_URL, data={**form, "csrf_token": token})


def test_login_form_starts_empty(client, rendered_pages):
    client.get("/login")
    assert rendered_pages[-1][1] == {"error": None, "email": ""}


def test_home_page_is_the_login_form(client, rendered_pages):
    client.get("/")
    assert rendered_pages == [("login.html", {"error": None, "email": ""})]


def test_login_form_posts_to_the_login_address(app):
    with app.test_request_context():
        assert url_for("login") == url_for("submit_login") == "/login"


@pytest.mark.parametrize(
    "form",
    [
        {},
        {"email": TYPED_EMAIL},
        {"password": TYPED_PASSWORD},
        {"email": "   ", "password": TYPED_PASSWORD},
    ],
)
def test_login_with_a_missing_field_is_refused(client, rendered_pages, form):
    response = send_login(client, form)
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert rendered_pages[-1][1]["error"] == LOGIN_MISSING_FIELDS_ERROR


def test_login_with_an_unknown_account_is_refused(client, rendered_pages):
    form = {"email": f"  {TYPED_EMAIL} ", "password": TYPED_PASSWORD}
    response = send_login(client, form)
    assert response.status_code == HTTPStatus.UNAUTHORIZED
    # seuls le message et l'adresse nettoyée reviennent, jamais le mot de passe
    assert rendered_pages[-1] == (
        "login.html",
        {"error": LOGIN_INVALID_CREDENTIALS_ERROR, "email": TYPED_EMAIL},
    )


def test_login_with_a_wrong_password_is_refused(
    client, rendered_pages, create_user
):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)

    response = send_login(client, {"email": TYPED_EMAIL, "password": WRONG_PASSWORD})

    # même code et même message qu'une adresse inconnue : rien ne révèle
    # quelles adresses ont un compte
    assert response.status_code == HTTPStatus.UNAUTHORIZED
    assert rendered_pages[-1] == (
        "login.html",
        {"error": LOGIN_INVALID_CREDENTIALS_ERROR, "email": TYPED_EMAIL},
    )


@pytest.mark.parametrize("password", [WRONG_PASSWORD, ""])
def test_refused_login_opens_no_session(client, create_user, password):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)

    send_login(client, {"email": TYPED_EMAIL, "password": password})

    with client.session_transaction() as session:
        assert SESSION_USER_ID_KEY not in session


@pytest.mark.parametrize(("level", "dashboard_url"), DASHBOARD_URLS)
def test_login_with_valid_credentials_leads_to_the_dashboard_of_the_role(
    client, rendered_pages, create_user, level, dashboard_url
):
    user_id = create_user(
        email=TYPED_EMAIL, password=TYPED_PASSWORD, level=level
    )
    # adresse en majuscules et entourée d'espaces : elle est nettoyée
    form = {"email": f"  {TYPED_EMAIL.upper()} ", "password": TYPED_PASSWORD}

    response = send_login(client, form)

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == dashboard_url
    assert rendered_pages == []
    with client.session_transaction() as session:
        assert session[SESSION_USER_ID_KEY] == user_id


def test_login_never_stores_the_password_in_the_session(client, create_user):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)

    send_login(client, {"email": TYPED_EMAIL, "password": TYPED_PASSWORD})

    with client.session_transaction() as session:
        stored_values = " ".join(str(value) for value in session.values())
    assert TYPED_PASSWORD not in stored_values
    assert "pbkdf2" not in stored_values


def test_login_keeps_the_email_and_the_last_name_out_of_the_cookie(
    client, create_user
):
    # le cookie de session est signé mais lisible par son porteur
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)

    send_login(client, {"email": TYPED_EMAIL, "password": TYPED_PASSWORD})

    with client.session_transaction() as session:
        stored_values = " ".join(str(value) for value in session.values())
    assert TYPED_EMAIL not in stored_values
    assert "Martin" not in stored_values
    assert session["user_first_name"] == "Emma"


def test_logout_empties_the_session_and_leads_to_the_login(
    client, log_in, log_out
):
    log_in(client, level=UserLevel.STUDENT)

    response = log_out(client)

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == "/login"
    with client.session_transaction() as session:
        assert dict(session) == {}


def test_logout_by_get_is_refused_and_keeps_the_session(client, log_in):
    # un lien, une image ou une redirection d'un autre site faisait un GET
    # /logout et déconnectait l'utilisateur à son insu
    log_in(client, level=UserLevel.STUDENT)

    response = client.get("/logout")

    assert response.status_code == HTTPStatus.METHOD_NOT_ALLOWED
    assert client.get("/tableau-de-bord").status_code == HTTPStatus.OK


@pytest.mark.parametrize("sent_token", [None, "", "jeton-forge"])
def test_logout_without_the_session_token_is_refused(
    client, log_in, sent_token
):
    log_in(client, level=UserLevel.STUDENT)
    with client.session_transaction() as session:
        session["csrf_token"] = "jeton-de-la-session"
    form = {} if sent_token is None else {"csrf_token": sent_token}

    response = client.post("/logout", data=form)

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert client.get("/tableau-de-bord").status_code == HTTPStatus.OK


def test_logout_with_the_token_of_another_session_is_refused(
    app, log_in
):
    attacker = app.test_client()
    log_in(attacker, level=UserLevel.STUDENT)
    attacker.get("/tableau-de-bord")
    with attacker.session_transaction() as session:
        attacker_token = session["csrf_token"]
    victim = app.test_client()
    log_in(victim, level=UserLevel.ADMIN)
    victim.get("/admin/tableau-de-bord")

    response = victim.post("/logout", data={"csrf_token": attacker_token})

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert victim.get("/admin/tableau-de-bord").status_code == HTTPStatus.OK


def test_logout_without_any_account_just_leads_to_the_login(client):
    # déjà déconnecté (autre onglet) : rien à protéger, pas d'erreur
    response = client.post("/logout")

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == "/login"


def test_login_refuses_other_methods(client):
    assert client.put("/login").status_code == HTTPStatus.METHOD_NOT_ALLOWED


@pytest.mark.parametrize(
    ("url", "field"),
    [
        ("/login", "password"),
        ("/mot-de-passe-oublie", "email"),
        ("/inscription", "username"),
    ],
)
def test_public_forms_refuse_a_body_above_the_global_limit(client, url, field):
    # un visiteur sans compte ne peut pas faire lire en mémoire un corps
    # énorme : la limite s'applique avant toute lecture du formulaire
    oversized_value = "x" * (DEFAULT_MAX_REQUEST_BYTES + 1)

    response = client.post(url, data={field: oversized_value})

    assert response.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE


def test_oversized_login_body_counts_no_failure_and_opens_no_session(
    client, create_user, database_file
):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    form = {
        "email": TYPED_EMAIL,
        "password": TYPED_PASSWORD,
        "padding": "x" * (DEFAULT_MAX_REQUEST_BYTES + 1),
    }

    response = send_login(client, form)

    assert response.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE
    with client.session_transaction() as session:
        assert SESSION_USER_ID_KEY not in session
    with closing(get_connection(database_file)) as connection:
        failures = connection.execute(
            "SELECT COUNT(*) FROM login_failures"
        ).fetchone()[0]
    assert failures == 0


def test_login_still_accepts_a_normal_sized_form(client, create_user):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)

    response = send_login(
        client, {"email": TYPED_EMAIL, "password": TYPED_PASSWORD}
    )

    assert response.status_code == HTTPStatus.FOUND


def test_password_reset_form_starts_empty(client, rendered_pages):
    client.get("/mot-de-passe-oublie")
    assert rendered_pages[-1][1] == {
        "error": None,
        "message": None,
        "email": "",
    }


def test_password_reset_without_email_is_refused(client, rendered_pages):
    response = client.post("/mot-de-passe-oublie", data={"email": "  "})
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert rendered_pages[-1][1] == {
        "error": PASSWORD_RESET_MISSING_EMAIL_ERROR,
        "message": None,
        "email": "",
    }


def test_password_reset_request_says_it_is_not_active_yet(
    client, rendered_pages
):
    response = client.post(
        "/mot-de-passe-oublie", data={"email": TYPED_EMAIL}
    )
    assert response.status_code == HTTPStatus.OK
    assert rendered_pages[-1][1] == {
        "error": None,
        "message": PASSWORD_RESET_NOT_ACTIVE_MESSAGE,
        "email": "",
    }


def test_registration_form_starts_without_error(client, rendered_pages):
    client.get("/inscription")
    assert rendered_pages[-1][1] == {"error": None}


@pytest.mark.parametrize(
    ("missing_field", "blank_value"),
    [
        ("username", "   "),
        ("email", "   "),
        ("password", ""),
        ("confirm_password", ""),
    ],
)
def test_registration_with_a_missing_field_is_refused(
    client, rendered_pages, missing_field, blank_value
):
    form = {**REGISTRATION_FORM, missing_field: blank_value}
    response = client.post("/inscription", data=form)
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert rendered_pages[-1][1] == {
        "error": REGISTRATION_MISSING_FIELDS_ERROR
    }


def test_registration_with_different_passwords_is_refused(
    client, rendered_pages
):
    form = {**REGISTRATION_FORM, "confirm_password": "Other-pw-123"}
    response = client.post("/inscription", data=form)
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert rendered_pages[-1][1] == {
        "error": REGISTRATION_PASSWORD_MISMATCH_ERROR
    }


def test_complete_registration_is_not_implemented_yet(
    client, rendered_pages
):
    response = client.post("/inscription", data=REGISTRATION_FORM)
    assert response.status_code == HTTPStatus.NOT_IMPLEMENTED
    assert rendered_pages[-1][1] == {"error": REGISTRATION_NOT_ACTIVE_ERROR}


def test_form_logs_contain_no_personal_data(
    client, caplog, routes_log_messages
):
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        send_login(client, {"email": TYPED_EMAIL, "password": TYPED_PASSWORD})
        send_login(client, {"email": TYPED_EMAIL})
        client.post("/mot-de-passe-oublie", data={"email": TYPED_EMAIL})
        client.post("/inscription", data=REGISTRATION_FORM)
    messages = " ".join(routes_log_messages())
    # une ligne par formulaire, plus le statut des deux pages de connexion
    assert len(routes_log_messages()) == 6
    for personal_value in (TYPED_EMAIL, TYPED_PASSWORD, TYPED_USERNAME):
        assert personal_value not in messages


def test_session_cookie_is_sent_with_samesite_lax(client, create_user):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)

    response = send_login(client, {"email": TYPED_EMAIL, "password": TYPED_PASSWORD})

    assert any(
        "SameSite=Lax" in cookie
        for cookie in response.headers.getlist("Set-Cookie")
    )


# --- Premier mot de passe : compte importé avec un mot de passe temporaire --

SHORT_PASSWORD = "Abc-12"
INVALID_NEW_PASSWORDS = [
    pytest.param("", "", FIRST_PASSWORD_MISSING_FIELDS_ERROR, id="both-empty"),
    pytest.param(
        NEW_PASSWORD, "", FIRST_PASSWORD_MISSING_FIELDS_ERROR,
        id="confirmation-empty",
    ),
    pytest.param(
        "", NEW_PASSWORD, FIRST_PASSWORD_MISSING_FIELDS_ERROR,
        id="password-empty",
    ),
    pytest.param(
        NEW_PASSWORD, NEW_PASSWORD + "x", FIRST_PASSWORD_MISMATCH_ERROR,
        id="confirmation-differs",
    ),
    pytest.param(
        SHORT_PASSWORD, SHORT_PASSWORD,
        FIRST_PASSWORD_TOO_SHORT_ERROR.format(min_length=MIN_PASSWORD_LENGTH),
        id="too-short",
    ),
    pytest.param(
        "a1" * MAX_PASSWORD_LENGTH, "a1" * MAX_PASSWORD_LENGTH,
        FIRST_PASSWORD_TOO_LONG_ERROR.format(max_length=MAX_PASSWORD_LENGTH),
        id="too-long",
    ),
    pytest.param(
        "uniquement-des-lettres", "uniquement-des-lettres",
        FIRST_PASSWORD_WEAK_ERROR, id="no-digit",
    ),
    pytest.param(
        "1234567890123", "1234567890123",
        FIRST_PASSWORD_WEAK_ERROR, id="no-letter",
    ),
    pytest.param(
        " " * MIN_PASSWORD_LENGTH, " " * MIN_PASSWORD_LENGTH,
        FIRST_PASSWORD_WEAK_ERROR, id="only-spaces",
    ),
]


def first_password_form(
    token, password=NEW_PASSWORD, confirmation=None, **forged_fields
):
    # champs du formulaire, plus d'éventuels champs ajoutés à la main
    return {
        "csrf_token": token,
        "new_password": password,
        "confirm_password": password if confirmation is None else confirmation,
        **forged_fields,
    }


def open_first_password_form(test_client):
    # ouvre le formulaire comme le navigateur et retourne le jeton que la
    # session vient de recevoir
    assert test_client.get(FIRST_PASSWORD_URL).status_code == HTTPStatus.OK
    with test_client.session_transaction() as session:
        return session[SESSION_CSRF_TOKEN_KEY]


def break_user_updates(database_file):
    # La base accepte l'UPDATE puis refuse de le valider : la ligne a bien été
    # modifiée par l'instruction, puis tout doit être annulé.
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                "CREATE TRIGGER refuse_user_updates AFTER UPDATE ON users"
                " BEGIN SELECT RAISE(ABORT, 'écriture refusée'); END"
            )


def repair_user_updates(database_file):
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute("DROP TRIGGER refuse_user_updates")


@pytest.mark.parametrize(("level", "dashboard_url"), DASHBOARD_URLS)
def test_login_with_a_temporary_password_leads_to_the_first_password_form(
    client, create_user, level, dashboard_url
):
    user_id = create_user(
        email=TYPED_EMAIL,
        password=TEMPORARY_PASSWORD,
        level=level,
        must_change_password=1,
    )

    response = send_login(client, {"email": TYPED_EMAIL, "password": TEMPORARY_PASSWORD})

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == FIRST_PASSWORD_URL
    with client.session_transaction() as session:
        assert session[SESSION_USER_ID_KEY] == user_id


@pytest.mark.parametrize(("level", "dashboard_url"), DASHBOARD_URLS)
def test_first_password_form_is_open_to_every_role(
    client,
    rendered_pages,
    log_in_with_temporary_password,
    level,
    dashboard_url,
):
    log_in_with_temporary_password(client, level=level)

    response = client.get(FIRST_PASSWORD_URL)

    assert response.status_code == HTTPStatus.OK
    assert [name for name, _ in rendered_pages] == [
        "premier_mot_de_passe.html"
    ]


def test_first_password_form_comes_without_error_and_with_the_token(
    client, rendered_pages, log_in_with_temporary_password
):
    log_in_with_temporary_password(client)

    response = client.get(FIRST_PASSWORD_URL)

    with client.session_transaction() as session:
        token = session[SESSION_CSRF_TOKEN_KEY]
    assert rendered_pages[-1] == (
        "premier_mot_de_passe.html",
        {
            "error": None,
            "csrf_token": token,
            "min_length": MIN_PASSWORD_LENGTH,
            "max_length": MAX_PASSWORD_LENGTH,
        },
    )
    assert response.headers["Cache-Control"] == "no-store"


def test_first_password_page_renders_with_the_real_template(
    app, log_in_with_temporary_password
):
    test_client = app.test_client()
    log_in_with_temporary_password(test_client, level=UserLevel.TEACHER)

    response = test_client.get(FIRST_PASSWORD_URL)

    page = response.get_data(as_text=True)
    with test_client.session_transaction() as session:
        token = session[SESSION_CSRF_TOKEN_KEY]
    assert response.status_code == HTTPStatus.OK
    assert f'action="{FIRST_PASSWORD_URL}"' in page
    assert f'value="{token}"' in page
    assert str(MIN_PASSWORD_LENGTH) in page
    # de quoi se déconnecter sans finir le parcours
    assert 'action="/logout"' in page
    # un <form> dans un <p> est sorti du paragraphe par le navigateur
    assert not re.search(r"<p(?:\s[^>]*)?>(?:(?!</p>).)*<form", page, re.DOTALL)


def test_form_sent_with_the_template_fields_is_accepted(
    app, log_in_with_temporary_password
):
    # un champ renommé dans le gabarit sans la vue (ou l'inverse) donnerait 400
    test_client = app.test_client()
    log_in_with_temporary_password(test_client)
    page = test_client.get(FIRST_PASSWORD_URL).get_data(as_text=True)
    with test_client.session_transaction() as session:
        token = session[SESSION_CSRF_TOKEN_KEY]
    values = first_password_form(token)
    form_html = re.search(r"<form.*?</form>", page, re.DOTALL).group(0)
    fields = re.findall(r'name="([a-z_]+)"', form_html)

    response = test_client.post(
        FIRST_PASSWORD_URL, data={name: values[name] for name in fields}
    )

    assert sorted(fields) == sorted(values)
    assert response.status_code == HTTPStatus.FOUND


@pytest.mark.parametrize(
    ("password", "confirmation", "error"), INVALID_NEW_PASSWORDS
)
def test_invalid_new_password_is_refused_and_changes_nothing(
    client,
    rendered_pages,
    log_in_with_temporary_password,
    read_account,
    password,
    confirmation,
    error,
):
    user_id = log_in_with_temporary_password(client)
    stored_before = read_account(user_id)
    token = open_first_password_form(client)

    response = client.post(
        FIRST_PASSWORD_URL,
        data=first_password_form(token, password, confirmation),
    )

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert rendered_pages[-1][1]["error"] == error
    assert read_account(user_id) == stored_before
    assert stored_before[1] == 1
    # le compte reste bloqué : aucune page privée ne s'ouvre
    blocked = client.get("/tableau-de-bord")
    assert blocked.headers["Location"] == FIRST_PASSWORD_URL


def test_temporary_password_cannot_be_chosen_again(
    client, rendered_pages, log_in_with_temporary_password, read_account
):
    user_id = log_in_with_temporary_password(
        client, password=TEMPORARY_PASSWORD
    )
    stored_before = read_account(user_id)
    token = open_first_password_form(client)

    response = client.post(
        FIRST_PASSWORD_URL, data=first_password_form(token, TEMPORARY_PASSWORD)
    )

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert rendered_pages[-1][1]["error"] == (
        FIRST_PASSWORD_SAME_AS_TEMPORARY_ERROR
    )
    assert read_account(user_id) == stored_before


@pytest.mark.parametrize(("level", "dashboard_url"), DASHBOARD_URLS)
def test_first_password_is_saved_hashed_and_leads_to_the_dashboard(
    client,
    log_in_with_temporary_password,
    read_account,
    level,
    dashboard_url,
):
    user_id = log_in_with_temporary_password(
        client, level=level, password=TEMPORARY_PASSWORD
    )
    temporary_hash, must_change_before = read_account(user_id)
    token = open_first_password_form(client)

    response = client.post(FIRST_PASSWORD_URL, data=first_password_form(token))

    new_hash, must_change_after = read_account(user_id)
    assert (must_change_before, must_change_after) == (1, 0)
    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == dashboard_url
    # seul le hash du nouveau mot de passe est stocké
    assert new_hash != temporary_hash
    assert NEW_PASSWORD not in new_hash
    assert check_password_hash(new_hash, NEW_PASSWORD)
    assert not check_password_hash(new_hash, TEMPORARY_PASSWORD)
    # le jeton est retiré de la session et l'espace du rôle s'ouvre
    with client.session_transaction() as session:
        assert SESSION_CSRF_TOKEN_KEY not in session
    assert client.get(dashboard_url).status_code == HTTPStatus.OK


def test_account_logs_in_with_the_new_password_and_no_longer_the_old_one(
    app, log_in_with_temporary_password, log_out
):
    first_session = app.test_client()
    log_in_with_temporary_password(
        first_session, email=TYPED_EMAIL, password=TEMPORARY_PASSWORD
    )
    token = open_first_password_form(first_session)
    first_session.post(FIRST_PASSWORD_URL, data=first_password_form(token))
    log_out(first_session)

    with_new_password = send_login(app.test_client(), {"email": TYPED_EMAIL, "password": NEW_PASSWORD})
    with_old_password = send_login(app.test_client(), {"email": TYPED_EMAIL, "password": TEMPORARY_PASSWORD})

    # plus de formulaire : le compte est initialisé
    assert with_new_password.status_code == HTTPStatus.FOUND
    assert with_new_password.headers["Location"] == "/tableau-de-bord"
    assert with_old_password.status_code == HTTPStatus.UNAUTHORIZED


def test_logout_stays_possible_before_the_password_is_set(
    client, log_in_with_temporary_password, read_account, log_out
):
    # le formulaire du premier mot de passe porte le bouton de déconnexion
    user_id = log_in_with_temporary_password(
        client, email=TYPED_EMAIL, password=TEMPORARY_PASSWORD
    )
    stored_before = read_account(user_id)

    response = log_out(client)

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == LOGIN_URL
    with client.session_transaction() as session:
        assert dict(session) == {}
    for url in ("/tableau-de-bord", FIRST_PASSWORD_URL):
        assert client.get(url).headers["Location"] == LOGIN_URL
    # rien n'a changé : à la reconnexion le formulaire est toujours demandé
    assert read_account(user_id) == stored_before
    login_again = send_login(client, {"email": TYPED_EMAIL, "password": TEMPORARY_PASSWORD})
    assert login_again.headers["Location"] == FIRST_PASSWORD_URL


def test_only_the_account_of_the_session_is_changed(
    client,
    create_user,
    log_in_with_temporary_password,
    read_account,
    database_file,
):
    victim_id = create_user(
        email="victime@epitech.eu", password=TYPED_PASSWORD,
        must_change_password=1,
    )
    initialized_id = create_user(
        email="initialise@epitech.eu", password=TYPED_PASSWORD
    )
    user_id = log_in_with_temporary_password(client)
    victim_before = read_account(victim_id)
    initialized_before = read_account(initialized_id)
    token = open_first_password_form(client)
    # champs ajoutés à la main pour viser un autre compte ou un autre rôle
    forged_fields = {
        "user_id": victim_id,
        "id": victim_id,
        "email": "victime@epitech.eu",
        "public_id": "0" * 32,
        "level": UserLevel.ADMIN,
    }

    response = client.post(
        FIRST_PASSWORD_URL, data=first_password_form(token, **forged_fields)
    )

    assert response.status_code == HTTPStatus.FOUND
    assert read_account(user_id)[1] == 0
    assert read_account(victim_id) == victim_before
    assert read_account(initialized_id) == initialized_before
    with closing(get_connection(database_file)) as connection:
        own_account = connection.execute(
            "SELECT level, email FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    assert own_account["level"] == UserLevel.STUDENT
    assert own_account["email"] != "victime@epitech.eu"


@pytest.mark.parametrize("forged_token", [None, "", "jeton-forge", "é"])
def test_form_without_the_token_of_the_session_is_refused(
    client,
    rendered_pages,
    log_in_with_temporary_password,
    read_account,
    forged_token,
):
    user_id = log_in_with_temporary_password(client)
    open_first_password_form(client)
    stored_before = read_account(user_id)
    form = first_password_form(forged_token)
    if forged_token is None:
        del form["csrf_token"]

    response = client.post(FIRST_PASSWORD_URL, data=form)

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert rendered_pages[-1][1]["error"] == FIRST_PASSWORD_INVALID_FORM_ERROR
    assert read_account(user_id) == stored_before


def test_post_without_having_opened_the_form_is_refused(
    client, log_in_with_temporary_password, read_account
):
    # la session n'a encore aucun jeton : rien ne peut le valider
    user_id = log_in_with_temporary_password(client)
    stored_before = read_account(user_id)

    response = client.post(
        FIRST_PASSWORD_URL, data=first_password_form("jeton-devine")
    )

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert read_account(user_id) == stored_before


def test_token_does_not_survive_a_logout_and_a_new_login(
    client, log_in_with_temporary_password, read_account, log_out
):
    # la connexion vide la session : un jeton connu d'avant (fixé ou volé)
    # ne vaut plus rien dans la nouvelle session
    user_id = log_in_with_temporary_password(
        client, email=TYPED_EMAIL, password=TEMPORARY_PASSWORD
    )
    old_token = open_first_password_form(client)
    log_out(client)
    send_login(client, {"email": TYPED_EMAIL, "password": TEMPORARY_PASSWORD})
    new_token = open_first_password_form(client)
    stored_before = read_account(user_id)

    response = client.post(
        FIRST_PASSWORD_URL, data=first_password_form(old_token)
    )

    assert new_token != old_token
    assert response.status_code == HTTPStatus.FORBIDDEN
    assert read_account(user_id) == stored_before


def test_token_of_another_session_is_refused(
    app, log_in_with_temporary_password, read_account
):
    victim_client = app.test_client()
    attacker_client = app.test_client()
    victim_id = log_in_with_temporary_password(victim_client)
    log_in_with_temporary_password(attacker_client)
    open_first_password_form(victim_client)
    attacker_token = open_first_password_form(attacker_client)
    stored_before = read_account(victim_id)

    response = victim_client.post(
        FIRST_PASSWORD_URL, data=first_password_form(attacker_token)
    )

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert read_account(victim_id) == stored_before


def test_get_with_the_new_password_in_the_address_changes_nothing(
    client, log_in_with_temporary_password, read_account
):
    user_id = log_in_with_temporary_password(client)
    token = open_first_password_form(client)
    stored_before = read_account(user_id)
    query = (
        f"?new_password={NEW_PASSWORD}&confirm_password={NEW_PASSWORD}"
        f"&csrf_token={token}"
    )

    response = client.get(FIRST_PASSWORD_URL + query)

    assert response.status_code == HTTPStatus.OK
    assert read_account(user_id) == stored_before


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_anonymous_visitor_cannot_reach_the_first_password_form(
    client, rendered_pages, database_content, method
):
    content_before = database_content()

    response = client.open(
        FIRST_PASSWORD_URL,
        method=method,
        data=first_password_form("jeton") if method == "POST" else None,
    )

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == LOGIN_URL
    assert rendered_pages == []
    assert database_content() == content_before


@pytest.mark.parametrize(("level", "dashboard_url"), DASHBOARD_URLS)
@pytest.mark.parametrize("method", ["GET", "POST"])
def test_initialized_account_is_sent_back_to_its_dashboard(
    client, rendered_pages, log_in, database_content, level, dashboard_url,
    method,
):
    # le formulaire ne sert pas à changer un mot de passe déjà choisi : il ne
    # demande pas l'ancien et n'écrit rien
    log_in(client, level=level)
    content_before = database_content()

    response = client.open(
        FIRST_PASSWORD_URL,
        method=method,
        data=first_password_form("jeton") if method == "POST" else None,
    )

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == dashboard_url
    assert rendered_pages == []
    assert database_content() == content_before


def test_replayed_form_does_not_change_the_password_a_second_time(
    client, log_in_with_temporary_password, read_account
):
    user_id = log_in_with_temporary_password(client)
    token = open_first_password_form(client)
    client.post(FIRST_PASSWORD_URL, data=first_password_form(token))
    stored_after_first_post = read_account(user_id)

    replay = client.post(
        FIRST_PASSWORD_URL,
        data=first_password_form(token, "Autre-mot-de-passe-77"),
    )

    assert replay.status_code == HTTPStatus.FOUND
    assert replay.headers["Location"] == "/tableau-de-bord"
    assert read_account(user_id) == stored_after_first_post


def test_database_failure_while_saving_leaves_the_account_untouched(
    app, database_file, log_in_with_temporary_password, read_account
):
    test_client = app.test_client()
    user_id = log_in_with_temporary_password(
        test_client, email=TYPED_EMAIL, password=TEMPORARY_PASSWORD
    )
    stored_before = read_account(user_id)
    token = open_first_password_form(test_client)
    break_user_updates(database_file)

    with pytest.raises(sqlite3.Error):
        test_client.post(FIRST_PASSWORD_URL, data=first_password_form(token))

    # ni le hash ni l'indicateur n'ont bougé, le mot de passe temporaire
    # fonctionne toujours et le compte est toujours bloqué
    assert read_account(user_id) == stored_before
    relogin = send_login(app.test_client(), {"email": TYPED_EMAIL, "password": TEMPORARY_PASSWORD})
    assert relogin.headers["Location"] == FIRST_PASSWORD_URL
    assert test_client.get("/tableau-de-bord").headers["Location"] == (
        FIRST_PASSWORD_URL
    )
    # une fois la base réparée, le même formulaire aboutit
    repair_user_updates(database_file)
    retry = test_client.post(
        FIRST_PASSWORD_URL, data=first_password_form(token)
    )
    assert retry.status_code == HTTPStatus.FOUND
    assert read_account(user_id)[1] == 0


def test_unreachable_database_while_saving_writes_nothing(
    app, monkeypatch, log_in_with_temporary_password, read_account
):
    test_client = app.test_client()
    user_id = log_in_with_temporary_password(test_client)
    token = open_first_password_form(test_client)
    stored_before = read_account(user_id)

    def unreachable_database(*args, **kwargs):
        raise sqlite3.OperationalError("unable to open database file")

    with monkeypatch.context() as broken_database:
        broken_database.setattr(
            "backend.services.users.get_connection", unreachable_database
        )
        with pytest.raises(sqlite3.OperationalError):
            test_client.post(
                FIRST_PASSWORD_URL, data=first_password_form(token)
            )

    assert read_account(user_id) == stored_before


def test_refused_form_never_shows_what_was_typed(
    app, log_in_with_temporary_password
):
    test_client = app.test_client()
    log_in_with_temporary_password(test_client)
    token = open_first_password_form(test_client)

    response = test_client.post(
        FIRST_PASSWORD_URL,
        data=first_password_form(token, NEW_PASSWORD, NEW_PASSWORD + "x"),
    )

    page = response.get_data(as_text=True)
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert escape(FIRST_PASSWORD_MISMATCH_ERROR) in page
    assert NEW_PASSWORD not in page
    assert response.headers["Cache-Control"] == "no-store"


def test_first_password_flow_never_logs_passwords_hashes_or_tokens(
    app, caplog, log_in_with_temporary_password, read_account
):
    test_client = app.test_client()
    user_id = log_in_with_temporary_password(
        test_client, email=TYPED_EMAIL, password=TEMPORARY_PASSWORD
    )

    with caplog.at_level(logging.DEBUG):
        token = open_first_password_form(test_client)
        for form in (
            first_password_form(token, SHORT_PASSWORD),
            first_password_form(token, NEW_PASSWORD, NEW_PASSWORD + "x"),
            first_password_form(token, TEMPORARY_PASSWORD),
            first_password_form("jeton-forge"),
            first_password_form(token),
        ):
            test_client.post(FIRST_PASSWORD_URL, data=form)

    new_hash, _ = read_account(user_id)
    logs = caplog.text
    assert "First password set" in logs
    for secret in (
        NEW_PASSWORD, TEMPORARY_PASSWORD, SHORT_PASSWORD, token, new_hash,
        TYPED_EMAIL,
    ):
        assert secret not in logs


# --- Connexion : énumération des comptes et limitation des tentatives -------

SCHOOL_IP = "203.0.113.10"
OTHER_IP = "198.51.100.7"
UNKNOWN_EMAIL = "personne@epitech.eu"
PAIR_LIMIT = 5
ACCOUNT_LIMIT = 10
WINDOW_SECONDS = 15 * 60


class ControlledClock:
    """Horloge du limiteur : avance seulement quand le test le demande."""

    def __init__(self) -> None:
        self.now = 1_800_000_000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def clock(monkeypatch):
    controlled_clock = ControlledClock()
    monkeypatch.setattr(login_throttle, "current_time", controlled_clock)
    return controlled_clock


def post_login(test_client, email, password, ip=SCHOOL_IP, headers=None):
    with test_client.session_transaction() as session:
        token = session.setdefault(SESSION_CSRF_TOKEN_KEY, "jeton-de-connexion")
    return test_client.post(
        LOGIN_URL,
        data={"email": email, "password": password, "csrf_token": token},
        environ_base={"REMOTE_ADDR": ip},
        headers=headers or {},
    )


def comparable(response, typed_email):
    # la page réaffiche l'adresse saisie : on la retire pour comparer deux
    # réponses données à deux adresses différentes
    body = response.get_data(as_text=True).replace(typed_email, "ADRESSE")
    headers = {
        name: value
        for name, value in response.headers.items()
        if name not in {"Content-Length", "Set-Cookie"}
    }
    return response.status_code, body, headers


def test_unknown_address_and_wrong_password_get_the_same_answer(
    app, create_user
):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    test_client = app.test_client()
    existing = post_login(test_client, TYPED_EMAIL, WRONG_PASSWORD)
    unknown = post_login(test_client, UNKNOWN_EMAIL, WRONG_PASSWORD)
    assert existing.status_code == HTTPStatus.UNAUTHORIZED
    assert comparable(existing, TYPED_EMAIL) == comparable(unknown, UNKNOWN_EMAIL)
    assert escape(LOGIN_INVALID_CREDENTIALS_ERROR) in existing.get_data(
        as_text=True
    )
    assert "Set-Cookie" not in existing.headers
    assert "Set-Cookie" not in unknown.headers


@pytest.fixture
def password_checks(monkeypatch):
    # espion de `check_password_hash` du service : la vérification est faite
    # par Werkzeug, une fois, et l'espion note le hash vérifié
    checked_hashes = []

    def spy(password_hash, password):
        checked_hashes.append(password_hash)
        return check_password_hash(password_hash, password)

    monkeypatch.setattr("backend.services.users.check_password_hash", spy)
    return checked_hashes


def test_unknown_address_is_checked_against_the_dummy_hash(
    client, password_checks
):
    post_login(client, UNKNOWN_EMAIL, TYPED_PASSWORD)
    assert password_checks == [get_dummy_password_hash()]


def test_wrong_password_is_checked_once_against_the_account_hash(
    client, create_user, password_checks
):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    post_login(client, TYPED_EMAIL, WRONG_PASSWORD)
    assert len(password_checks) == 1
    assert password_checks[0] != get_dummy_password_hash()


def test_dummy_hash_never_opens_a_session(client, monkeypatch):
    # même si le mot de passe « correspondait » au hash factice, une adresse
    # sans compte n'ouvre jamais de session
    monkeypatch.setattr(
        "backend.services.users.check_password_hash", lambda *_: True
    )
    response = post_login(client, UNKNOWN_EMAIL, TYPED_PASSWORD)
    assert response.status_code == HTTPStatus.UNAUTHORIZED
    with client.session_transaction() as session:
        assert SESSION_USER_ID_KEY not in session


def test_check_cost_does_not_reveal_whether_the_address_exists(app, create_user):
    # mesure indicative avec le vrai hachage (scrypt) : avant le correctif,
    # une adresse inconnue répondait environ 50 fois plus vite
    user_id = create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    with closing(get_connection(app.config["DATABASE"])) as connection, connection:
        connection.execute(
            "UPDATE users SET password_hash = :hash WHERE id = :id",
            {"hash": generate_password_hash(TYPED_PASSWORD), "id": user_id},
        )
    test_client = app.test_client()

    def median_duration(email):
        durations = []
        for i in range(5):
            start = time.perf_counter()
            post_login(test_client, email, WRONG_PASSWORD, ip=f"192.0.2.{i}")
            durations.append(time.perf_counter() - start)
        return statistics.median(durations)

    ratio = median_duration(UNKNOWN_EMAIL) / median_duration(TYPED_EMAIL)
    assert 0.5 < ratio < 2


def test_too_many_failures_answer_429_with_retry_after(app, create_user, clock):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    test_client = app.test_client()
    statuses = [
        post_login(test_client, TYPED_EMAIL, WRONG_PASSWORD).status_code
        for _ in range(PAIR_LIMIT)
    ]
    assert statuses == [HTTPStatus.UNAUTHORIZED] * PAIR_LIMIT
    clock.advance(120)
    refused = post_login(test_client, TYPED_EMAIL, WRONG_PASSWORD)
    assert refused.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert refused.headers["Retry-After"] == str(WINDOW_SECONDS - 120)
    page = refused.get_data(as_text=True)
    assert escape(LOGIN_THROTTLED_ERROR.format(minutes=13)) in page
    assert 'role="alert"' in page
    assert "Set-Cookie" not in refused.headers


def test_correct_password_is_refused_while_the_pair_is_blocked(
    client, create_user, clock, password_checks
):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    for _ in range(PAIR_LIMIT):
        post_login(client, TYPED_EMAIL, WRONG_PASSWORD)
    password_checks.clear()
    response = post_login(client, TYPED_EMAIL, TYPED_PASSWORD)
    assert response.status_code == HTTPStatus.TOO_MANY_REQUESTS
    # refusé avant toute vérification du mot de passe
    assert password_checks == []
    with client.session_transaction() as session:
        assert SESSION_USER_ID_KEY not in session


def test_login_works_again_once_the_window_has_passed(client, create_user, clock):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    for _ in range(PAIR_LIMIT):
        post_login(client, TYPED_EMAIL, WRONG_PASSWORD)
    clock.advance(WINDOW_SECONDS - 1)
    assert post_login(client, TYPED_EMAIL, TYPED_PASSWORD).status_code == (
        HTTPStatus.TOO_MANY_REQUESTS
    )
    clock.advance(1)
    assert post_login(client, TYPED_EMAIL, TYPED_PASSWORD).status_code == (
        HTTPStatus.FOUND
    )


def test_unknown_address_is_throttled_exactly_like_an_existing_one(
    app, create_user, clock
):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    test_client = app.test_client()

    def statuses(email):
        return [
            post_login(test_client, email, WRONG_PASSWORD).status_code
            for _ in range(PAIR_LIMIT + 2)
        ]

    assert statuses(TYPED_EMAIL) == statuses(UNKNOWN_EMAIL)
    existing = post_login(test_client, TYPED_EMAIL, WRONG_PASSWORD)
    unknown = post_login(test_client, UNKNOWN_EMAIL, WRONG_PASSWORD)
    assert comparable(existing, TYPED_EMAIL) == comparable(unknown, UNKNOWN_EMAIL)


@pytest.mark.parametrize(
    "variant", [TYPED_EMAIL.upper(), f"  {TYPED_EMAIL}  ", "Lea.Martin@Epitech.EU"]
)
def test_case_and_spaces_do_not_reset_the_counter(client, clock, variant):
    for _ in range(PAIR_LIMIT):
        post_login(client, TYPED_EMAIL, WRONG_PASSWORD)
    assert post_login(client, variant, WRONG_PASSWORD).status_code == (
        HTTPStatus.TOO_MANY_REQUESTS
    )


def test_missing_fields_are_not_counted_as_failures(client, create_user, clock):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    for _ in range(PAIR_LIMIT * 3):
        post_login(client, TYPED_EMAIL, "")
    assert post_login(client, TYPED_EMAIL, TYPED_PASSWORD).status_code == (
        HTTPStatus.FOUND
    )


def test_forged_x_forwarded_for_does_not_bypass_the_limit(client, clock):
    for i in range(PAIR_LIMIT):
        post_login(
            client, TYPED_EMAIL, WRONG_PASSWORD,
            headers={"X-Forwarded-For": f"10.0.0.{i}"},
        )
    response = post_login(
        client, TYPED_EMAIL, WRONG_PASSWORD,
        headers={"X-Forwarded-For": "10.0.0.99", "X-Real-IP": "10.0.0.98"},
    )
    assert response.status_code == HTTPStatus.TOO_MANY_REQUESTS


def test_trusted_proxy_address_is_used_and_client_values_are_ignored(
    database_file, upload_folder, clock
):
    proxied_app = create_app(
        {
            "SECRET_KEY": "test-secret",
            "TESTING": True,
            "DATABASE": str(database_file),
            "UPLOAD_FOLDER": str(upload_folder),
            "TRUSTED_PROXY_COUNT": 1,
        }
    )
    test_client = proxied_app.test_client()
    # le proxy ajoute l'adresse réelle (10.9.9.9) à la fin ; ce que le client
    # a écrit avant change à chaque essai, sans effet
    for i in range(PAIR_LIMIT):
        post_login(
            test_client, TYPED_EMAIL, WRONG_PASSWORD, ip="172.18.0.1",
            headers={"X-Forwarded-For": f"1.1.1.{i}, 10.9.9.9"},
        )
    blocked = post_login(
        test_client, TYPED_EMAIL, WRONG_PASSWORD, ip="172.18.0.1",
        headers={"X-Forwarded-For": "1.1.1.200, 10.9.9.9"},
    )
    other_client = post_login(
        test_client, TYPED_EMAIL, WRONG_PASSWORD, ip="172.18.0.1",
        headers={"X-Forwarded-For": "10.8.8.8"},
    )
    assert blocked.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert other_client.status_code == HTTPStatus.UNAUTHORIZED


def test_other_students_behind_the_same_ip_still_log_in(client, create_user, clock):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    create_user(email="voisin@epitech.eu", password=TYPED_PASSWORD)
    for _ in range(PAIR_LIMIT):
        post_login(client, TYPED_EMAIL, WRONG_PASSWORD)
    response = post_login(client, "voisin@epitech.eu", TYPED_PASSWORD)
    assert response.status_code == HTTPStatus.FOUND


def test_owner_still_logs_in_from_its_browser_during_a_distributed_attack(
    app, create_user, clock
):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    owner = app.test_client()
    attacker = app.test_client()
    assert post_login(owner, TYPED_EMAIL, TYPED_PASSWORD).status_code == (
        HTTPStatus.FOUND
    )
    for i in range(ACCOUNT_LIMIT):
        post_login(attacker, TYPED_EMAIL, WRONG_PASSWORD, ip=f"192.0.2.{i}")
    assert post_login(
        attacker, TYPED_EMAIL, TYPED_PASSWORD, ip="192.0.2.250"
    ).status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert post_login(owner, TYPED_EMAIL, TYPED_PASSWORD).status_code == (
        HTTPStatus.FOUND
    )


def test_successful_login_clears_the_failures_of_its_network(
    client, create_user, clock
):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    for _ in range(PAIR_LIMIT - 1):
        post_login(client, TYPED_EMAIL, WRONG_PASSWORD)
    assert post_login(client, TYPED_EMAIL, TYPED_PASSWORD).status_code == (
        HTTPStatus.FOUND
    )
    statuses = [
        post_login(client, TYPED_EMAIL, WRONG_PASSWORD).status_code
        for _ in range(PAIR_LIMIT)
    ]
    assert statuses == [HTTPStatus.UNAUTHORIZED] * PAIR_LIMIT


def test_throttle_storage_failure_answers_503_without_session(empty_app):
    test_client = empty_app.test_client()
    response = post_login(test_client, TYPED_EMAIL, TYPED_PASSWORD)
    assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    assert escape(LOGIN_UNAVAILABLE_ERROR) in response.get_data(as_text=True)
    assert "Set-Cookie" not in response.headers


def test_failure_to_record_a_success_opens_no_session(
    client, create_user, monkeypatch
):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)

    def broken_record(attempt, password_hash):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(
        "backend.routes.auth.record_successful_login", broken_record
    )
    response = post_login(client, TYPED_EMAIL, TYPED_PASSWORD)
    assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    with client.session_transaction() as session:
        assert SESSION_USER_ID_KEY not in session


def test_client_address_that_is_not_an_ip_is_refused(client):
    response = post_login(client, TYPED_EMAIL, WRONG_PASSWORD, ip="not-an-ip")
    assert response.status_code == HTTPStatus.BAD_REQUEST


def test_throttled_login_logs_no_personal_data(client, caplog, clock):
    with caplog.at_level(logging.DEBUG):
        for _ in range(PAIR_LIMIT + 1):
            post_login(client, TYPED_EMAIL, WRONG_PASSWORD)
    assert "Login refused: too many failed attempts" in caplog.text
    for secret in (TYPED_EMAIL, WRONG_PASSWORD, SCHOOL_IP):
        assert secret not in caplog.text


def test_first_password_flow_starts_after_a_throttle_free_login(
    client, create_user, clock
):
    create_user(
        email=TYPED_EMAIL, password=TEMPORARY_PASSWORD, must_change_password=1
    )
    for _ in range(PAIR_LIMIT - 1):
        post_login(client, TYPED_EMAIL, WRONG_PASSWORD)
    response = post_login(client, TYPED_EMAIL, TEMPORARY_PASSWORD)
    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"].endswith(FIRST_PASSWORD_URL)


def test_successful_login_sets_a_signed_known_device_cookie(app, create_user):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    response = post_login(app.test_client(), TYPED_EMAIL, TYPED_PASSWORD)
    cookies = response.headers.getlist("Set-Cookie")
    device_cookie = next(c for c in cookies if c.startswith(f"{KNOWN_DEVICE_COOKIE}="))
    assert "HttpOnly" in device_cookie
    assert "SameSite=Lax" in device_cookie
    assert f"Max-Age={30 * 24 * 3600}" in device_cookie
    for clear_value in (TYPED_EMAIL, "lea", SCHOOL_IP, TYPED_PASSWORD):
        assert clear_value not in device_cookie


def test_refused_login_sets_no_known_device_cookie(app, create_user):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    response = post_login(app.test_client(), TYPED_EMAIL, WRONG_PASSWORD)
    assert KNOWN_DEVICE_COOKIE not in response.headers.get("Set-Cookie", "")


def test_known_account_is_not_revealed_once_the_shared_ip_is_blocked(
    app, create_user, clock
):
    # régression de la revue de sécurité : derrière une IP partagée (école,
    # Docker), un compte déjà connecté d'ici répondait 401 et les autres 429
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    assert post_login(app.test_client(), TYPED_EMAIL, TYPED_PASSWORD).status_code == (
        HTTPStatus.FOUND
    )
    attacker = app.test_client()
    for i in range(30):
        post_login(attacker, f"fictif{i}@epitech.eu", WRONG_PASSWORD)
    known = post_login(attacker, TYPED_EMAIL, WRONG_PASSWORD)
    unknown = post_login(attacker, UNKNOWN_EMAIL, WRONG_PASSWORD)
    assert known.status_code == HTTPStatus.TOO_MANY_REQUESTS
    assert comparable(known, TYPED_EMAIL) == comparable(unknown, UNKNOWN_EMAIL)


def test_neighbour_behind_the_same_ip_cannot_lock_the_owner_out(
    app, create_user, clock
):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    owner = app.test_client()
    post_login(owner, TYPED_EMAIL, TYPED_PASSWORD)
    neighbour = app.test_client()
    for _ in range(PAIR_LIMIT):
        post_login(neighbour, TYPED_EMAIL, WRONG_PASSWORD)
    assert post_login(neighbour, TYPED_EMAIL, TYPED_PASSWORD).status_code == (
        HTTPStatus.TOO_MANY_REQUESTS
    )
    assert post_login(owner, TYPED_EMAIL, TYPED_PASSWORD).status_code == (
        HTTPStatus.FOUND
    )


def test_account_storage_failure_answers_503_without_session(
    client, monkeypatch
):
    def broken_lookup(email, password):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr("backend.routes.auth.authenticate_user", broken_lookup)
    response = post_login(client, TYPED_EMAIL, TYPED_PASSWORD)
    assert response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    with client.session_transaction() as session:
        assert SESSION_USER_ID_KEY not in session


def test_disabled_known_devices_set_no_cookie(
    database_file, upload_folder, create_user
):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    disabled_app = create_app(
        {
            "SECRET_KEY": "test-secret",
            "TESTING": True,
            "DATABASE": str(database_file),
            "UPLOAD_FOLDER": str(upload_folder),
            "LOGIN_TRUSTED_DEVICE_DAYS": 0,
        }
    )
    response = post_login(disabled_app.test_client(), TYPED_EMAIL, TYPED_PASSWORD)
    assert response.status_code == HTTPStatus.FOUND
    assert KNOWN_DEVICE_COOKIE not in response.headers.get("Set-Cookie", "")


# --- Connexion : jeton anti-CSRF (revue de sécurité) ------------------------


def test_login_page_carries_the_token_of_the_session(app):
    test_client = app.test_client()
    page = test_client.get(LOGIN_URL).get_data(as_text=True)
    with test_client.session_transaction() as session:
        token = session[SESSION_CSRF_TOKEN_KEY]
    assert f'name="csrf_token" value="{token}"' in page


@pytest.mark.parametrize("token", [None, "", "jeton-invente"])
def test_login_without_the_session_token_is_refused_and_not_counted(
    app, create_user, clock, token
):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    test_client = app.test_client()
    test_client.get(LOGIN_URL)
    form = {"email": TYPED_EMAIL, "password": TYPED_PASSWORD}
    if token is not None:
        form["csrf_token"] = token
    for _ in range(PAIR_LIMIT + 2):
        refused = test_client.post(LOGIN_URL, data=form)
        assert refused.status_code == HTTPStatus.BAD_REQUEST
        assert escape(LOGIN_INVALID_FORM_ERROR) in refused.get_data(as_text=True)
    with test_client.session_transaction() as session:
        assert SESSION_USER_ID_KEY not in session
    # aucun de ces refus n'a été compté comme un échec
    assert post_login(test_client, TYPED_EMAIL, TYPED_PASSWORD).status_code == (
        HTTPStatus.FOUND
    )


def test_login_with_the_token_of_another_session_is_refused(app, create_user):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    attacker = app.test_client()
    attacker.get(LOGIN_URL)
    with attacker.session_transaction() as session:
        attacker_token = session[SESSION_CSRF_TOKEN_KEY]
    victim = app.test_client()
    victim.get(LOGIN_URL)
    response = victim.post(
        LOGIN_URL,
        data={"email": TYPED_EMAIL, "password": TYPED_PASSWORD, "csrf_token": attacker_token},
    )
    assert response.status_code == HTTPStatus.BAD_REQUEST


def test_cross_site_login_cannot_replace_the_known_device_cookie(
    app, create_user
):
    # un autre site soumet le formulaire avec les identifiants de
    # l'attaquant : sans le jeton de la session de la victime, rien ne change
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    create_user(email="attaquant@epitech.eu", password=TYPED_PASSWORD)
    victim = app.test_client()
    post_login(victim, TYPED_EMAIL, TYPED_PASSWORD)
    device_cookie = victim.get_cookie(KNOWN_DEVICE_COOKIE).value
    forged = victim.post(
        LOGIN_URL,
        data={"email": "attaquant@epitech.eu", "password": TYPED_PASSWORD},
        headers={"Origin": "https://site-piege.example"},
    )
    assert forged.status_code == HTTPStatus.BAD_REQUEST
    assert KNOWN_DEVICE_COOKIE not in forged.headers.get("Set-Cookie", "")
    assert victim.get_cookie(KNOWN_DEVICE_COOKIE).value == device_cookie


def test_login_replaces_the_token_of_the_anonymous_session(app, create_user):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    test_client = app.test_client()
    test_client.get(LOGIN_URL)
    with test_client.session_transaction() as session:
        anonymous_token = session[SESSION_CSRF_TOKEN_KEY]
    post_login(test_client, TYPED_EMAIL, TYPED_PASSWORD)
    with test_client.session_transaction() as session:
        assert session.get(SESSION_CSRF_TOKEN_KEY) != anonymous_token


# --- Cookie d'appareil connu et transactions (dernière revue) ---------------


def device_cookie_of(test_client):
    cookie = test_client.get_cookie(KNOWN_DEVICE_COOKIE)
    return cookie.value if cookie else None


def test_device_cookie_never_replaces_the_password(app, create_user, clock):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    owner = app.test_client()
    post_login(owner, TYPED_EMAIL, TYPED_PASSWORD)
    log_out = owner.post("/logout", data={"csrf_token": owner_csrf(owner)})
    assert log_out.status_code == HTTPStatus.FOUND
    assert device_cookie_of(owner)
    assert post_login(owner, TYPED_EMAIL, WRONG_PASSWORD).status_code == (
        HTTPStatus.UNAUTHORIZED
    )
    assert post_login(owner, TYPED_EMAIL, "").status_code == HTTPStatus.BAD_REQUEST
    assert owner.get("/tableau-de-bord").status_code == HTTPStatus.FOUND
    with owner.session_transaction() as session:
        assert SESSION_USER_ID_KEY not in session


def owner_csrf(test_client):
    with test_client.session_transaction() as session:
        return session.setdefault(SESSION_CSRF_TOKEN_KEY, "jeton-de-deconnexion")


def test_shared_computer_cookie_helps_only_its_own_account(app, create_user, clock):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    create_user(email="suivant@epitech.eu", password=TYPED_PASSWORD)
    shared = app.test_client()
    post_login(shared, TYPED_EMAIL, TYPED_PASSWORD)
    shared.post("/logout", data={"csrf_token": owner_csrf(shared)})
    # le suivant, sur le même navigateur, n'a aucune exemption pour son compte
    for i in range(ACCOUNT_LIMIT):
        post_login(app.test_client(), "suivant@epitech.eu", WRONG_PASSWORD, ip=f"192.0.2.{i}")
    assert post_login(shared, "suivant@epitech.eu", TYPED_PASSWORD).status_code == (
        HTTPStatus.TOO_MANY_REQUESTS
    )
    # et sur le compte du titulaire, il ne dispose que de 5 essais par fenêtre
    statuses = [post_login(shared, TYPED_EMAIL, WRONG_PASSWORD).status_code for _ in range(PAIR_LIMIT + 1)]
    assert statuses == [HTTPStatus.UNAUTHORIZED] * PAIR_LIMIT + [HTTPStatus.TOO_MANY_REQUESTS]


def test_password_change_by_the_first_password_form_revokes_the_cookie(
    app, create_user, clock
):
    create_user(email=TYPED_EMAIL, password=TEMPORARY_PASSWORD, must_change_password=1)
    owner = app.test_client()
    post_login(owner, TYPED_EMAIL, TEMPORARY_PASSWORD)
    old_cookie = device_cookie_of(owner)
    saved = owner.post(
        FIRST_PASSWORD_URL,
        data={"new_password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD, "csrf_token": owner_csrf(owner)},
    )
    assert saved.status_code == HTTPStatus.FOUND
    for i in range(ACCOUNT_LIMIT):
        post_login(app.test_client(), TYPED_EMAIL, WRONG_PASSWORD, ip=f"192.0.2.{i}")
    # le cookie émis avec le mot de passe temporaire ne protège plus
    assert device_cookie_of(owner) == old_cookie
    assert post_login(owner, TYPED_EMAIL, NEW_PASSWORD).status_code == (
        HTTPStatus.TOO_MANY_REQUESTS
    )
    clock.advance(WINDOW_SECONDS)
    assert post_login(owner, TYPED_EMAIL, NEW_PASSWORD).status_code == HTTPStatus.FOUND
    assert device_cookie_of(owner) != old_cookie


def test_password_reset_by_the_administrator_revokes_the_cookie(
    app, create_user, log_in, clock, fast_reset_hash
):
    # A09 : le mot de passe réinitialisé change le hash, donc le cookie
    # d'appareil connu émis avant ne protège plus le compte
    user_id = create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    owner = app.test_client()
    post_login(owner, TYPED_EMAIL, TYPED_PASSWORD)
    old_cookie = device_cookie_of(owner)
    assert old_cookie
    admin = app.test_client()
    log_in(admin, level=UserLevel.ADMIN)
    admin.get("/admin/utilisateurs")
    with admin.session_transaction() as admin_session:
        token = admin_session[SESSION_CSRF_TOKEN_KEY]
    with closing(get_connection(app.config["DATABASE"])) as connection:
        [(public_id,)] = connection.execute(
            "SELECT public_id FROM users WHERE id = ?", (user_id,)
        ).fetchall()

    reset = admin.post(
        "/admin/utilisateurs/reinitialiser-mot-de-passe",
        data={"csrf_token": token, "user_public_id": public_id},
    )

    assert reset.status_code == HTTPStatus.OK
    for i in range(ACCOUNT_LIMIT):
        post_login(app.test_client(), TYPED_EMAIL, WRONG_PASSWORD, ip=f"192.0.2.{i}")
    # le cookie de l'ancien mot de passe ne donne plus d'exemption : même
    # le bon mot de passe est bloqué par la limite du compte
    assert device_cookie_of(owner) == old_cookie
    assert post_login(owner, TYPED_EMAIL, TYPED_PASSWORD).status_code == (
        HTTPStatus.TOO_MANY_REQUESTS
    )


def test_password_reset_page_tells_to_ask_the_administrator(client, rendered_pages):
    client.post("/mot-de-passe-oublie", data={"email": TYPED_EMAIL})

    message = rendered_pages[-1][1]["message"]
    assert "administrateur" in message
    assert "mot de passe temporaire" in message


@pytest.mark.parametrize(
    ("secure_session", "base_url", "expected"),
    [(False, "http://localhost", False), (True, "http://localhost", True), (False, "https://localhost", True)],
)
def test_device_cookie_is_secure_with_https_or_secure_sessions(
    database_file, upload_folder, create_user, secure_session, base_url, expected
):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    secure_app = create_app(
        {
            "SECRET_KEY": "test-secret",
            "TESTING": True,
            "DATABASE": str(database_file),
            "UPLOAD_FOLDER": str(upload_folder),
            "SESSION_COOKIE_SECURE": secure_session,
        }
    )
    test_client = secure_app.test_client()
    with test_client.session_transaction(base_url=base_url) as session:
        session[SESSION_CSRF_TOKEN_KEY] = "jeton"
    response = test_client.post(
        LOGIN_URL,
        base_url=base_url,
        data={"email": TYPED_EMAIL, "password": TYPED_PASSWORD, "csrf_token": "jeton"},
    )
    device_cookie = next(
        c for c in response.headers.getlist("Set-Cookie") if c.startswith(KNOWN_DEVICE_COOKIE)
    )
    assert ("Secure" in device_cookie) is expected
    assert "HttpOnly" in device_cookie and "SameSite=Lax" in device_cookie


def test_no_database_lock_is_held_while_the_password_is_hashed(
    app, create_user, monkeypatch
):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    lock_free_during_hashing = []

    def checking_spy(password_hash, password):
        # une autre connexion doit pouvoir prendre le verrou d'écriture
        # immédiatement, sans attendre : aucune transaction n'est ouverte
        with closing(sqlite3.connect(app.config["DATABASE"], timeout=0)) as other:
            other.execute("BEGIN IMMEDIATE")
            other.rollback()
        lock_free_during_hashing.append(True)
        return check_password_hash(password_hash, password)

    monkeypatch.setattr("backend.services.users.check_password_hash", checking_spy)
    test_client = app.test_client()
    post_login(test_client, TYPED_EMAIL, WRONG_PASSWORD)
    post_login(test_client, "inconnu@epitech.eu", WRONG_PASSWORD)
    assert post_login(test_client, TYPED_EMAIL, TYPED_PASSWORD).status_code == HTTPStatus.FOUND
    assert lock_free_during_hashing == [True, True, True]


def test_simultaneous_logins_and_a_burst_of_failures_with_real_hashing(
    app, create_user, caplog
):
    # vrai hachage scrypt : 8 élèves se connectent pendant qu'une rafale de
    # 30 mauvais mots de passe vise un compte, depuis la même adresse
    students = [f"eleve{i}@epitech.eu" for i in range(8)]
    user_ids = [create_user(email=email, password=TYPED_PASSWORD) for email in [*students, TYPED_EMAIL]]
    real_hash = generate_password_hash(TYPED_PASSWORD)
    with closing(get_connection(app.config["DATABASE"])) as connection, connection:
        for user_id in user_ids:
            connection.execute(
                "UPDATE users SET password_hash = :hash WHERE id = :id",
                {"hash": real_hash, "id": user_id},
            )
    results, durations, lock = [], [], threading.Lock()
    barrier = threading.Barrier(len(students) + 30)

    def send(email, password, ip):
        test_client = app.test_client()
        with test_client.session_transaction() as session:
            session[SESSION_CSRF_TOKEN_KEY] = "jeton"
        barrier.wait()
        start = time.perf_counter()
        status = test_client.post(
            LOGIN_URL,
            data={"email": email, "password": password, "csrf_token": "jeton"},
            environ_base={"REMOTE_ADDR": ip},
        ).status_code
        with lock:
            results.append((email, status))
            durations.append(time.perf_counter() - start)

    threads = [threading.Thread(target=send, args=(email, TYPED_PASSWORD, f"192.0.2.{i}")) for i, email in enumerate(students)]
    threads += [threading.Thread(target=send, args=(TYPED_EMAIL, f"Faux-{i}", SCHOOL_IP)) for i in range(30)]
    with caplog.at_level(logging.WARNING):
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    statuses = {email: [s for e, s in results if e == email] for email in [*students, TYPED_EMAIL]}
    assert all(statuses[email] == [HTTPStatus.FOUND] for email in students)
    burst = sorted(statuses[TYPED_EMAIL])
    assert burst.count(HTTPStatus.UNAUTHORIZED) == PAIR_LIMIT
    assert burst.count(HTTPStatus.TOO_MANY_REQUESTS) == 30 - PAIR_LIMIT
    assert "database is locked" not in caplog.text
    assert "unavailable" not in caplog.text
    # borne large : sans contention, chaque requête attend au plus le
    # hachage des autres (scrypt, sous le verrou global de Python)
    assert max(durations) < 30


@pytest.mark.parametrize(("secure_value", "expected"), [("false", False), ("true", True)])
def test_both_cookies_follow_session_cookie_secure_from_the_environment(
    database_file, upload_folder, create_user, monkeypatch, secure_value, expected
):
    # HTTP local (false) et HTTPS de production simulé (true) : la session et
    # le cookie d'appareil suivent le même réglage, HttpOnly et SameSite restent
    monkeypatch.setenv("SESSION_COOKIE_SECURE", secure_value)
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    configured_app = create_app(
        {"SECRET_KEY": "test-secret", "TESTING": True, "DATABASE": str(database_file), "UPLOAD_FOLDER": str(upload_folder)}
    )
    base_url = "https://localhost" if expected else "http://localhost"
    test_client = configured_app.test_client()
    with test_client.session_transaction(base_url=base_url) as session:
        session[SESSION_CSRF_TOKEN_KEY] = "jeton"
    response = test_client.post(
        LOGIN_URL, base_url=base_url,
        data={"email": TYPED_EMAIL, "password": TYPED_PASSWORD, "csrf_token": "jeton"},
    )
    assert response.status_code == HTTPStatus.FOUND
    cookies = {c.split("=", 1)[0]: c for c in response.headers.getlist("Set-Cookie")}
    for name in ("session", KNOWN_DEVICE_COOKIE):
        assert ("Secure" in cookies[name]) is expected, name
        assert "HttpOnly" in cookies[name] and "SameSite=Lax" in cookies[name]


# --- Révocation des sessions par un changement de mot de passe --------------
# Chaque session porte l'empreinte du mot de passe avec lequel elle a été
# ouverte : une réinitialisation par l'administrateur (ou un premier mot de
# passe choisi ailleurs) ferme toutes les sessions déjà ouvertes du compte.

RESET_URL = "/admin/utilisateurs/reinitialiser-mot-de-passe"
SECOND_STUDENT_EMAIL = "tiers.eleve@epitech.eu"
TEMPORARY_PASSWORD_PATTERN = re.compile(
    r'data-testid="temporary-password">([^<]+)</code>'
)


def browser_csrf_token(test_client, page):
    # jeton du champ caché, lu sur la vraie page comme le ferait le navigateur
    test_client.get(page)
    with test_client.session_transaction() as session:
        return session.get(SESSION_CSRF_TOKEN_KEY)


def public_id_of(app, user_id):
    with closing(get_connection(app.config["DATABASE"])) as connection:
        return connection.execute(
            "SELECT public_id FROM users WHERE id = ?", (user_id,)
        ).fetchone()[0]


def account_state(app, user_id):
    with closing(get_connection(app.config["DATABASE"])) as connection:
        return tuple(
            connection.execute(
                "SELECT password_hash, must_change_password FROM users"
                " WHERE id = ?",
                (user_id,),
            ).fetchone()
        )


def reset_by_admin(app, admin, user_id):
    # clic sur « Réinitialiser le mot de passe » : rend le mot de passe
    # temporaire affiché une seule fois
    response = admin.post(
        RESET_URL,
        data={
            "csrf_token": browser_csrf_token(admin, "/admin/utilisateurs"),
            "user_public_id": public_id_of(app, user_id),
        },
    )
    assert response.status_code == HTTPStatus.OK
    return TEMPORARY_PASSWORD_PATTERN.search(
        response.get_data(as_text=True)
    ).group(1)


def is_logged_out(response):
    return (
        response.status_code == HTTPStatus.FOUND
        and response.headers["Location"] == LOGIN_URL
    )


@pytest.fixture
def reset_scene(app, create_user, log_in, fast_reset_hash):
    # l'élève est connecté sur deux navigateurs, un autre élève et
    # l'administrateur sont connectés aussi
    student_id = create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    create_user(email=SECOND_STUDENT_EMAIL, password=TYPED_PASSWORD)
    browsers = {name: app.test_client() for name in ("A", "B", "tiers")}
    for name, email in (("A", TYPED_EMAIL), ("B", TYPED_EMAIL),
                        ("tiers", SECOND_STUDENT_EMAIL)):
        assert post_login(browsers[name], email, TYPED_PASSWORD).status_code == (
            HTTPStatus.FOUND
        )
        assert browsers[name].get("/tableau-de-bord").status_code == HTTPStatus.OK
    admin = app.test_client()
    log_in(admin, level=UserLevel.ADMIN)
    return {"student_id": student_id, "admin": admin, **browsers}


def test_reset_closes_every_open_session_of_the_account_only(app, reset_scene):
    student_id = reset_scene["student_id"]
    support_token = browser_csrf_token(reset_scene["A"], "/assistance")

    reset_by_admin(app, reset_scene["admin"], student_id)

    for name in ("A", "B"):
        assert is_logged_out(reset_scene[name].get("/tableau-de-bord")), name
        # la session est vidée : plus aucun identifiant ni jeton
        with reset_scene[name].session_transaction() as session:
            assert SESSION_USER_ID_KEY not in session
    # une action authentifiée avec le jeton d'avant n'écrit rien
    before = account_state(app, student_id)
    ticket = reset_scene["A"].post(
        "/assistance",
        data={"csrf_token": support_token, "subject": "Sujet valide",
              "category": "cours", "description": "Description assez longue."},
    )
    assert is_logged_out(ticket)
    assert account_state(app, student_id) == before
    with closing(get_connection(app.config["DATABASE"])) as connection:
        assert connection.execute("SELECT COUNT(*) FROM tickets").fetchone()[0] == 0
    # les autres utilisateurs restent connectés
    assert reset_scene["tiers"].get("/tableau-de-bord").status_code == HTTPStatus.OK
    assert reset_scene["admin"].get("/admin/utilisateurs").status_code == HTTPStatus.OK


def test_after_a_reset_the_student_signs_in_again_and_chooses_a_password(
    app, reset_scene
):
    student_id = reset_scene["student_id"]
    temporary = reset_by_admin(app, reset_scene["admin"], student_id)
    browser = reset_scene["A"]

    assert post_login(browser, TYPED_EMAIL, TYPED_PASSWORD).status_code == (
        HTTPStatus.UNAUTHORIZED
    )
    login = post_login(browser, TYPED_EMAIL, temporary)
    assert login.headers["Location"] == FIRST_PASSWORD_URL
    # SCRUM-12 : toute autre page renvoie vers le formulaire
    assert browser.get("/tableau-de-bord").headers["Location"] == FIRST_PASSWORD_URL
    saved = browser.post(
        FIRST_PASSWORD_URL,
        data={"csrf_token": browser_csrf_token(browser, FIRST_PASSWORD_URL),
              "new_password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD},
    )

    # la session qui a choisi le mot de passe reste ouverte
    assert saved.headers["Location"] == "/tableau-de-bord"
    assert browser.get("/tableau-de-bord").status_code == HTTPStatus.OK
    assert account_state(app, student_id)[1] == 0
    # le mot de passe temporaire et l'ancien ne fonctionnent plus
    other = app.test_client()
    assert post_login(other, TYPED_EMAIL, temporary).status_code == (
        HTTPStatus.UNAUTHORIZED
    )
    assert post_login(other, TYPED_EMAIL, TYPED_PASSWORD).status_code == (
        HTTPStatus.UNAUTHORIZED
    )
    assert post_login(other, TYPED_EMAIL, NEW_PASSWORD).status_code == HTTPStatus.FOUND
    # l'autre navigateur, ouvert avant la réinitialisation, reste fermé
    assert is_logged_out(reset_scene["B"].get("/tableau-de-bord"))
    assert reset_scene["tiers"].get("/tableau-de-bord").status_code == HTTPStatus.OK


def test_a_stolen_session_cannot_choose_the_password_after_a_reset(
    app, reset_scene
):
    student_id = reset_scene["student_id"]
    # cookie copié avant la réinitialisation, avec son jeton CSRF
    attacker = app.test_client()
    attacker.set_cookie("session", reset_scene["B"].get_cookie("session").value)
    stolen_token = browser_csrf_token(attacker, "/tableau-de-bord")
    reset_by_admin(app, reset_scene["admin"], student_id)
    after_reset = account_state(app, student_id)

    form_page = attacker.get(FIRST_PASSWORD_URL)
    attempt = attacker.post(
        FIRST_PASSWORD_URL,
        data={"csrf_token": stolen_token, "new_password": "Pirate-mot-de-passe-1",
              "confirm_password": "Pirate-mot-de-passe-1"},
    )

    assert is_logged_out(form_page)
    assert is_logged_out(attempt)
    assert account_state(app, student_id) == after_reset
    assert post_login(app.test_client(), TYPED_EMAIL, "Pirate-mot-de-passe-1").status_code == (
        HTTPStatus.UNAUTHORIZED
    )


def test_a_replayed_stale_cookie_stays_refused(app, reset_scene):
    # le cookie de B, rejoué tel quel après la réinitialisation (copie
    # conservée par un attaquant), est refusé à chaque requête
    stale_cookie = reset_scene["B"].get_cookie("session").value
    reset_by_admin(app, reset_scene["admin"], reset_scene["student_id"])
    for page in ("/tableau-de-bord", "/certificats", "/progression"):
        replay = app.test_client()
        replay.set_cookie("session", stale_cookie)
        assert is_logged_out(replay.get(page)), page


def test_choosing_the_first_password_closes_the_other_temporary_sessions(
    app, create_user
):
    # deux navigateurs ouverts avec le mot de passe temporaire : celui qui
    # choisit le mot de passe reste connecté, l'autre doit se reconnecter
    create_user(email=TYPED_EMAIL, password=TEMPORARY_PASSWORD, must_change_password=1)
    first, second = app.test_client(), app.test_client()
    for browser in (first, second):
        post_login(browser, TYPED_EMAIL, TEMPORARY_PASSWORD)
    second_token = browser_csrf_token(second, FIRST_PASSWORD_URL)

    saved = first.post(
        FIRST_PASSWORD_URL,
        data={"csrf_token": browser_csrf_token(first, FIRST_PASSWORD_URL),
              "new_password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD},
    )
    late = second.post(
        FIRST_PASSWORD_URL,
        data={"csrf_token": second_token, "new_password": "Autre-mot-de-passe-77",
              "confirm_password": "Autre-mot-de-passe-77"},
    )

    assert saved.headers["Location"] == "/tableau-de-bord"
    assert first.get("/tableau-de-bord").status_code == HTTPStatus.OK
    assert is_logged_out(late)
    assert post_login(app.test_client(), TYPED_EMAIL, NEW_PASSWORD).status_code == (
        HTTPStatus.FOUND
    )


def test_a_double_submission_writes_nothing_more_and_the_new_password_works(
    app, create_user
):
    # double clic : le second envoi part avec le cookie d'avant
    # l'enregistrement ; il est refusé comme une session périmée, n'écrit
    # rien, et le pire pour l'utilisateur est de se reconnecter avec le
    # mot de passe qu'il vient de choisir
    user_id = create_user(
        email=TYPED_EMAIL, password=TEMPORARY_PASSWORD, must_change_password=1
    )
    browser = app.test_client()
    post_login(browser, TYPED_EMAIL, TEMPORARY_PASSWORD)
    form = {"csrf_token": browser_csrf_token(browser, FIRST_PASSWORD_URL),
            "new_password": NEW_PASSWORD, "confirm_password": NEW_PASSWORD}
    duplicate = app.test_client()
    duplicate.set_cookie("session", browser.get_cookie("session").value)

    browser.post(FIRST_PASSWORD_URL, data=form)
    saved_state = account_state(app, user_id)
    second_click = duplicate.post(
        FIRST_PASSWORD_URL,
        data={**form, "new_password": "Autre-mot-de-passe-77",
              "confirm_password": "Autre-mot-de-passe-77"},
    )

    assert is_logged_out(second_click)
    assert account_state(app, user_id) == saved_state
    assert browser.get("/tableau-de-bord").status_code == HTTPStatus.OK
    assert post_login(duplicate, TYPED_EMAIL, NEW_PASSWORD).status_code == (
        HTTPStatus.FOUND
    )


def test_a_session_without_credential_is_refused(app, create_user):
    # session ouverte avant ce contrôle (sans empreinte) : reconnexion
    user_id = create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    browser = app.test_client()
    with browser.session_transaction() as session:
        session[SESSION_USER_ID_KEY] = user_id
        session["user_level"] = int(UserLevel.STUDENT)

    assert is_logged_out(browser.get("/tableau-de-bord"))
    assert post_login(browser, TYPED_EMAIL, TYPED_PASSWORD).status_code == HTTPStatus.FOUND
    assert browser.get("/tableau-de-bord").status_code == HTTPStatus.OK


def test_the_session_never_holds_the_hash_and_logs_never_hold_the_credential(
    app, create_user, caplog
):
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD)
    browser = app.test_client()
    with caplog.at_level(logging.DEBUG):
        post_login(browser, TYPED_EMAIL, TYPED_PASSWORD)
        browser.get("/tableau-de-bord")
    with browser.session_transaction() as session:
        stored = dict(session)
    with closing(get_connection(app.config["DATABASE"])) as connection:
        [password_hash] = connection.execute("SELECT password_hash FROM users").fetchone()
    assert len(stored[SESSION_CREDENTIAL_KEY]) == 64
    assert password_hash not in str(stored)
    assert stored[SESSION_CREDENTIAL_KEY] not in caplog.text
    assert password_hash not in caplog.text


def test_logout_of_a_revoked_session_still_works(app, reset_scene):
    token = browser_csrf_token(reset_scene["A"], "/tableau-de-bord")
    reset_by_admin(app, reset_scene["admin"], reset_scene["student_id"])

    response = reset_scene["A"].post("/logout", data={"csrf_token": token})

    assert response.headers["Location"] == LOGIN_URL
    with reset_scene["A"].session_transaction() as session:
        assert dict(session) == {}


def test_a_reset_during_the_first_password_request_wins(app, create_user, monkeypatch):
    # le contrôle d'accès est passé avec le mot de passe temporaire A ;
    # l'administrateur en donne un autre B pendant que la requête vérifie le
    # formulaire : le mot de passe choisi n'est pas enregistré et la session
    # est fermée
    user_id = create_user(email=TYPED_EMAIL, password=TEMPORARY_PASSWORD, must_change_password=1)
    browser = app.test_client()
    post_login(browser, TYPED_EMAIL, TEMPORARY_PASSWORD)
    token = browser_csrf_token(browser, FIRST_PASSWORD_URL)
    real_check = auth_routes.check_new_password

    def reset_meanwhile(password, confirmation):
        with closing(get_connection(app.config["DATABASE"])) as connection, connection:
            connection.execute(
                "UPDATE users SET password_hash = 'hash-reinitialise',"
                " must_change_password = 1 WHERE id = ?",
                (user_id,),
            )
        return real_check(password, confirmation)

    monkeypatch.setattr("backend.routes.auth.check_new_password", reset_meanwhile)
    response = browser.post(
        FIRST_PASSWORD_URL,
        data={"csrf_token": token, "new_password": NEW_PASSWORD,
              "confirm_password": NEW_PASSWORD},
    )

    assert is_logged_out(response)
    assert account_state(app, user_id) == ("hash-reinitialise", 1)
    with browser.session_transaction() as session:
        assert dict(session) == {}


def test_login_page_offers_no_self_registration(app):
    # les comptes viennent de l'import CSV (SCRUM-9) : aucun lien d'inscription
    page = app.test_client().get("/login").get_data(as_text=True)
    assert "/inscription" not in page
    assert "Créer un compte" not in page
