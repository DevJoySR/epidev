"""Vérifie le contrôle d'accès de `backend.security` : rôles et sessions."""
import logging
import sqlite3
import time
from contextlib import closing
from http import HTTPStatus
from types import SimpleNamespace

import pytest
from flask import request, session, url_for

from backend import DEFAULT_MAX_REQUEST_BYTES, SESSION_LIFETIME, create_app
from backend.security import (
    ALLOWED_LEVELS_ATTRIBUTE,
    FIRST_PASSWORD_ENDPOINT,
    FIRST_PASSWORD_ENDPOINTS,
    PUBLIC_ENDPOINTS,
    SESSION_CREDENTIAL_KEY,
    SESSION_CSRF_TOKEN_KEY,
    SESSION_USER_ID_KEY,
    SESSION_USER_LEVEL_KEY,
    UserLevel,
    add_frame_protection,
    current_dashboard_endpoint,
    dashboard_endpoint_for_level,
    discard_csrf_token,
    get_csrf_token,
    get_current_user,
    is_csrf_token_valid,
    max_request_bytes,
    role_required,
)
from backend.services.users import session_credential
from common.database import get_connection


LOGGER_NAME = "backend.security"
STUDENT, TEACHER, ADMIN = UserLevel.STUDENT, UserLevel.TEACHER, UserLevel.ADMIN
UNKNOWN_USER_ID = 999
USER_EMAIL = "emma.martin@epitech.eu"
DASHBOARDS = {
    STUDENT: "tableau_de_bord",
    TEACHER: "teacher_dashboard",
    ADMIN: "admin_dashboard",
}
ADMIN_URL = "/admin/tableau-de-bord"
TEACHER_URL = "/professeur/tableau-de-bord"
STUDENT_URL = "/tableau-de-bord"
LOGIN_URL = "/login"


@pytest.fixture
def called_views():
    # numéros reçus par les vues de test : prouvent qu'une vue refusée n'a
    # pas été exécutée
    return []


@pytest.fixture
def protected_app(app, called_views):
    # trois pages de test, chacune avec une valeur lue dans son adresse
    def teacher_only_page(item_id: int) -> str:
        called_views.append(item_id)
        return f"page {item_id}"

    def student_or_teacher_page(item_id: int) -> str:
        called_views.append(item_id)
        return f"page {item_id}"

    def forgotten_page() -> str:
        called_views.append("forgotten")
        return "page oubliée"

    app.add_url_rule(
        "/test/professeur/<int:item_id>",
        "teacher_only_page",
        role_required(TEACHER)(teacher_only_page),
    )
    app.add_url_rule(
        "/test/eleve-ou-professeur/<int:item_id>",
        "student_or_teacher_page",
        role_required(STUDENT, TEACHER)(student_or_teacher_page),
    )
    # route ajoutée sans `role_required`, comme un oubli d'un développeur
    app.add_url_rule("/test/oubliee", "forgotten_page", forgotten_page)
    return app


def credential_of(app, user_id):
    # empreinte que la connexion aurait mise en session pour ce compte ;
    # None sans compte (ou sans table : la lecture de la vue échouera)
    try:
        with closing(get_connection(app.config["DATABASE"])) as connection:
            row = connection.execute(
                "SELECT password_hash FROM users WHERE id = ?", (user_id,)
            ).fetchone()
    except sqlite3.Error:
        return None
    return session_credential(row[0]) if row else None


def run_in_request(app, user_id, action):
    # exécute `action` dans une requête dont la session est celle d'une
    # connexion réussie de `user_id` (identifiant et empreinte du mot de passe)
    with app.test_request_context():
        session[SESSION_USER_ID_KEY] = user_id
        session[SESSION_CREDENTIAL_KEY] = credential_of(app, user_id)
        return action()


def set_level_in_database(database_file, user_id, level):
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                "UPDATE users SET level = ? WHERE id = ?", (level, user_id)
            )


def test_user_levels_are_the_values_stored_in_the_database():
    assert [int(level) for level in UserLevel] == [0, 1, 2]


def test_get_current_user_is_none_without_session(app):
    with app.test_request_context():
        assert get_current_user() is None


def test_get_current_user_reads_the_user_of_the_session(app, create_user):
    user_id = create_user(email=USER_EMAIL, level=TEACHER)

    user = run_in_request(app, user_id, get_current_user)

    assert (user["id"], user["level"]) == (user_id, TEACHER)
    assert "password_hash" not in user.keys()


def test_get_current_user_takes_the_level_from_the_database(
    app, create_user, caplog
):
    # la session affirme « administrateur », la base dit « élève »
    user_id = create_user(email=USER_EMAIL, level=STUDENT)

    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        with app.test_request_context():
            session[SESSION_USER_ID_KEY] = user_id
            session[SESSION_CREDENTIAL_KEY] = credential_of(app, user_id)
            session[SESSION_USER_LEVEL_KEY] = int(ADMIN)
            user = get_current_user()
            refreshed_level = session[SESSION_USER_LEVEL_KEY]

    assert user["level"] == STUDENT
    assert refreshed_level == STUDENT
    assert "Session level differs from the database, refreshed" in (
        caplog.messages
    )


def test_get_current_user_is_none_for_an_account_that_no_longer_exists(
    app, caplog
):
    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        with app.test_request_context():
            session[SESSION_USER_ID_KEY] = UNKNOWN_USER_ID
            session[SESSION_USER_LEVEL_KEY] = int(ADMIN)
            user = get_current_user()
            remaining_session = dict(session)

    assert user is None
    assert remaining_session == {}
    assert "Session refused: unknown account or password changed" in (
        caplog.messages
    )


def test_get_current_user_reads_the_database_once_per_request(
    app, create_user, monkeypatch
):
    user_id = create_user(email=USER_EMAIL)
    looked_up_ids = []

    def counting_find_session_user(wanted_id, credential):
        looked_up_ids.append(wanted_id)
        return {"id": wanted_id, "level": 0}

    monkeypatch.setattr(
        "backend.security.find_session_user", counting_find_session_user
    )
    with app.test_request_context():
        session[SESSION_USER_ID_KEY] = user_id
        get_current_user()
        get_current_user()
    with app.test_request_context():
        session[SESSION_USER_ID_KEY] = user_id
        get_current_user()

    assert looked_up_ids == [user_id, user_id]


def test_get_current_user_lets_a_database_error_through(empty_app):
    with pytest.raises(sqlite3.OperationalError):
        run_in_request(empty_app, 1, get_current_user)


@pytest.mark.parametrize("level", list(UserLevel))
def test_dashboard_endpoint_for_level_names_an_existing_route(app, level):
    endpoint = dashboard_endpoint_for_level(level)

    assert endpoint == DASHBOARDS[level]
    with app.test_request_context():
        assert url_for(endpoint).startswith("/")


@pytest.mark.parametrize("level", [-1, 3, 99])
def test_dashboard_endpoint_for_level_refuses_an_unknown_level(level, caplog):
    with caplog.at_level(logging.ERROR, logger=LOGGER_NAME):
        with pytest.raises(ValueError):
            dashboard_endpoint_for_level(level)
    assert caplog.messages == [f"Unknown user level: {level!r}"]


def test_current_dashboard_endpoint_is_the_login_without_user(app):
    with app.test_request_context():
        assert current_dashboard_endpoint() == "login"


@pytest.mark.parametrize("level", list(UserLevel))
def test_current_dashboard_endpoint_follows_the_level_of_the_user(
    app, create_user, level
):
    user_id = create_user(email=USER_EMAIL, level=level)

    endpoint = run_in_request(app, user_id, current_dashboard_endpoint)

    assert endpoint == DASHBOARDS[level]


@pytest.mark.parametrize("levels", [(), (3,), (-1,), ("0",), (0, 5)])
def test_role_required_refuses_invalid_levels(levels, caplog):
    with caplog.at_level(logging.ERROR, logger=LOGGER_NAME):
        with pytest.raises(ValueError):
            role_required(*levels)
    assert len(caplog.messages) == 1


def test_protected_view_keeps_its_name_and_declares_its_levels():
    def some_page():
        return "page"

    protected_view = role_required(STUDENT, TEACHER)(some_page)

    assert protected_view.__name__ == "some_page"
    assert getattr(protected_view, ALLOWED_LEVELS_ATTRIBUTE) == {
        STUDENT,
        TEACHER,
    }


@pytest.mark.parametrize(
    "url", ["/test/professeur/4", "/test/eleve-ou-professeur/4"]
)
def test_protected_view_redirects_an_anonymous_visitor(
    protected_app, called_views, url
):
    response = protected_app.test_client().get(url)

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == LOGIN_URL
    assert called_views == []


@pytest.mark.parametrize(
    ("url", "allowed_levels"),
    [
        ("/test/professeur/4", {TEACHER}),
        ("/test/eleve-ou-professeur/4", {STUDENT, TEACHER}),
    ],
)
@pytest.mark.parametrize("level", list(UserLevel))
def test_protected_view_opens_only_to_its_levels(
    protected_app, called_views, log_in, url, allowed_levels, level
):
    test_client = protected_app.test_client()
    log_in(test_client, level=level)

    response = test_client.get(url)

    if level in allowed_levels:
        assert response.status_code == HTTPStatus.OK
        assert response.get_data(as_text=True) == "page 4"
        assert called_views == [4]
    else:
        assert response.status_code == HTTPStatus.FORBIDDEN
        assert called_views == []


def test_refused_level_is_logged_without_personal_data(
    protected_app, log_in, caplog
):
    test_client = protected_app.test_client()
    log_in(test_client, level=STUDENT)

    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        test_client.get("/test/professeur/4")

    assert "Level 0 refused on teacher_only_page" in caplog.messages
    assert "@" not in " ".join(caplog.messages)


def test_a_route_without_access_rule_is_refused_instead_of_open(
    protected_app, called_views, log_in, caplog
):
    # un oubli de `role_required` ne doit jamais ouvrir la page à tous
    anonymous = protected_app.test_client()
    teacher = protected_app.test_client()
    log_in(teacher, level=TEACHER)

    with caplog.at_level(logging.ERROR, logger=LOGGER_NAME):
        responses = [
            anonymous.get("/test/oubliee"),
            teacher.get("/test/oubliee"),
        ]

    assert [r.status_code for r in responses] == [HTTPStatus.FORBIDDEN] * 2
    assert called_views == []
    assert caplog.messages.count(
        "Endpoint forgotten_page is neither public nor protected"
    ) == 2


def test_an_unknown_address_is_still_not_found(protected_app):
    response = protected_app.test_client().get("/cette/page/n-existe-pas")

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_public_pages_stay_open_to_visitors(app):
    test_client = app.test_client()

    statuses = [
        test_client.get(url).status_code
        for url in ("/", LOGIN_URL, "/mot-de-passe-oublie", "/inscription")
    ]

    assert statuses == [HTTPStatus.OK] * 4


def test_public_endpoints_all_exist():
    # une faute de frappe dans PUBLIC_ENDPOINTS laisserait une route privée
    # sans règle (elle serait alors refusée) ou une page publique bloquée
    endpoints = {rule.endpoint for rule in create_app(
        {"SECRET_KEY": "test-secret"}
    ).url_map.iter_rules()}

    assert PUBLIC_ENDPOINTS <= endpoints


def test_registration_of_the_access_control_is_logged(caplog):
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        create_app({"SECRET_KEY": "test-secret"})

    assert "Access control registered" in caplog.messages


def test_forged_session_cookie_is_ignored(app, database_file, create_user):
    # cookie signé avec une autre clé : la session est rejetée, le visiteur
    # reste anonyme
    admin_id = create_user(email=USER_EMAIL, level=ADMIN)
    forger_app = create_app(
        {"SECRET_KEY": "autre-cle", "DATABASE": str(database_file)}
    )
    forger = forger_app.test_client()
    with forger.session_transaction() as forged_session:
        forged_session[SESSION_USER_ID_KEY] = admin_id
        forged_session[SESSION_USER_LEVEL_KEY] = int(ADMIN)
    victim = app.test_client()
    victim.set_cookie("session", forger.get_cookie("session").value)

    response = victim.get(ADMIN_URL)

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == LOGIN_URL


def test_level_written_in_the_session_does_not_open_the_admin_space(
    app, log_in
):
    # le niveau de la session est une copie : seule la base fait foi
    test_client = app.test_client()
    log_in(test_client, level=STUDENT)
    with test_client.session_transaction() as student_session:
        student_session[SESSION_USER_LEVEL_KEY] = int(ADMIN)

    assert test_client.get(ADMIN_URL).status_code == HTTPStatus.FORBIDDEN
    assert test_client.get(STUDENT_URL).status_code == HTTPStatus.OK


def test_demoted_admin_loses_access_without_logging_in_again(
    app, database_file, log_in
):
    test_client = app.test_client()
    user_id = log_in(test_client, level=ADMIN)
    assert test_client.get(ADMIN_URL).status_code == HTTPStatus.OK

    set_level_in_database(database_file, user_id, STUDENT)

    assert test_client.get(ADMIN_URL).status_code == HTTPStatus.FORBIDDEN
    assert test_client.get(STUDENT_URL).status_code == HTTPStatus.OK


def test_promoted_student_gets_the_new_space_without_logging_in_again(
    app, database_file, log_in
):
    test_client = app.test_client()
    user_id = log_in(test_client, level=STUDENT)
    assert test_client.get(TEACHER_URL).status_code == HTTPStatus.FORBIDDEN

    set_level_in_database(database_file, user_id, TEACHER)

    assert test_client.get(TEACHER_URL).status_code == HTTPStatus.OK
    assert test_client.get(STUDENT_URL).status_code == HTTPStatus.FORBIDDEN
    with test_client.session_transaction() as refreshed_session:
        assert refreshed_session[SESSION_USER_LEVEL_KEY] == TEACHER


def test_session_of_a_deleted_account_gives_no_access_and_is_emptied(
    app, database_file, log_in
):
    test_client = app.test_client()
    user_id = log_in(test_client, level=ADMIN)
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute("DELETE FROM users WHERE id = ?", (user_id,))

    response = test_client.get(ADMIN_URL)

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == LOGIN_URL
    with test_client.session_transaction() as emptied_session:
        assert SESSION_USER_ID_KEY not in emptied_session


def test_logged_out_visitor_cannot_reuse_the_pages(app, log_in, log_out):
    test_client = app.test_client()
    log_in(test_client, level=ADMIN)
    test_client.get(ADMIN_URL)
    log_out(test_client)

    response = test_client.get(ADMIN_URL)

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == LOGIN_URL


# --- Compte qui doit encore choisir son premier mot de passe ---------------

FIRST_PASSWORD_URL = "/premier-mot-de-passe"


def set_must_change_password(database_file, user_id, value):
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                "UPDATE users SET must_change_password = ? WHERE id = ?",
                (value, user_id),
            )


def test_first_password_pages_are_the_only_exemption():
    assert FIRST_PASSWORD_ENDPOINTS == {
        "first_password",
        "submit_first_password",
    }
    assert FIRST_PASSWORD_ENDPOINT in FIRST_PASSWORD_ENDPOINTS


@pytest.mark.parametrize(
    "url", ["/test/professeur/4", "/test/eleve-ou-professeur/4"]
)
@pytest.mark.parametrize("level", list(UserLevel))
def test_protected_view_redirects_an_account_with_a_temporary_password(
    protected_app, called_views, log_in_with_temporary_password, url, level
):
    # même pour un niveau que la page refuse : le formulaire passe avant le 403
    test_client = protected_app.test_client()
    log_in_with_temporary_password(test_client, level=level)

    response = test_client.get(url)

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == FIRST_PASSWORD_URL
    assert called_views == []


@pytest.mark.parametrize(
    ("level", "url"),
    [(STUDENT, STUDENT_URL), (TEACHER, TEACHER_URL), (ADMIN, ADMIN_URL)],
)
def test_pages_typed_by_hand_stay_closed_until_the_password_is_set(
    app, log_in_with_temporary_password, level, url
):
    test_client = app.test_client()
    log_in_with_temporary_password(test_client, level=level)

    response = test_client.get(url)

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == FIRST_PASSWORD_URL
    # le formulaire, lui, s'ouvre : pas de boucle de redirection
    assert test_client.get(FIRST_PASSWORD_URL).status_code == HTTPStatus.OK


def test_account_with_a_temporary_password_keeps_public_pages_and_logout(
    app, log_in_with_temporary_password, log_out
):
    test_client = app.test_client()
    log_in_with_temporary_password(test_client)

    statuses = [
        test_client.get(url).status_code
        for url in (
            "/", LOGIN_URL, "/mot-de-passe-oublie", "/inscription",
            "/informations/aide",
        )
    ]
    test_client.get(FIRST_PASSWORD_URL)
    logout = log_out(test_client)

    assert statuses == [HTTPStatus.OK] * 5
    assert logout.status_code == HTTPStatus.FOUND
    assert logout.headers["Location"] == LOGIN_URL


def test_unknown_address_is_still_not_found_for_a_pending_account(
    app, log_in_with_temporary_password
):
    test_client = app.test_client()
    log_in_with_temporary_password(test_client)

    response = test_client.get("/cette/page/n-existe-pas")

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_pending_state_is_read_from_the_database_at_each_request(
    app, database_file, log_in
):
    # compte en usage, connecté ; la base le remet « à initialiser » (mot de
    # passe temporaire réattribué) : il est bloqué sans se reconnecter
    test_client = app.test_client()
    user_id = log_in(test_client, level=STUDENT)
    assert test_client.get(STUDENT_URL).status_code == HTTPStatus.OK

    set_must_change_password(database_file, user_id, 1)

    blocked = test_client.get(STUDENT_URL)
    assert blocked.headers["Location"] == FIRST_PASSWORD_URL
    set_must_change_password(database_file, user_id, 0)
    assert test_client.get(STUDENT_URL).status_code == HTTPStatus.OK


def test_session_values_cannot_claim_that_the_password_is_set(
    app, log_in_with_temporary_password
):
    test_client = app.test_client()
    log_in_with_temporary_password(test_client)
    with test_client.session_transaction() as forged_session:
        forged_session["must_change_password"] = 0
        forged_session["password_set"] = True
        forged_session["user_must_change_password"] = False

    response = test_client.get(STUDENT_URL)

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == FIRST_PASSWORD_URL


def test_redirection_to_the_form_is_logged_without_personal_data(
    app, log_in_with_temporary_password, caplog
):
    test_client = app.test_client()
    log_in_with_temporary_password(test_client)

    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        test_client.get(STUDENT_URL)

    assert (
        "Access to tableau_de_bord redirected: first password not set"
        in caplog.messages
    )
    assert "@" not in " ".join(caplog.messages)


# --- Jeton anti-CSRF --------------------------------------------------------


def test_csrf_token_is_created_once_per_session(app):
    with app.test_request_context():
        first_token = get_csrf_token()
        second_token = get_csrf_token()

        assert first_token == second_token == session[SESSION_CSRF_TOKEN_KEY]
        assert len(first_token) >= 32


def test_csrf_tokens_differ_between_sessions(app):
    tokens = set()
    for _ in range(3):
        with app.test_request_context():
            tokens.add(get_csrf_token())

    assert len(tokens) == 3


def test_csrf_token_is_valid_only_when_it_matches_the_session(app):
    with app.test_request_context():
        token = get_csrf_token()

        assert is_csrf_token_valid(token)
        assert not is_csrf_token_valid(token + "x")
        assert not is_csrf_token_valid(token[:-1])
        assert not is_csrf_token_valid("é")
        assert not is_csrf_token_valid("")
        assert not is_csrf_token_valid(None)


def test_csrf_token_is_invalid_without_a_token_in_the_session(app, caplog):
    with caplog.at_level(logging.WARNING, logger=LOGGER_NAME):
        with app.test_request_context():
            # même une valeur plausible ne valide rien : la session est vide
            assert not is_csrf_token_valid("a" * 43)
            assert not is_csrf_token_valid(None)

    assert caplog.messages.count(
        "CSRF token missing from the session or the form"
    ) == 2


def test_discarded_csrf_token_no_longer_validates(app):
    with app.test_request_context():
        token = get_csrf_token()

        discard_csrf_token()

        assert SESSION_CSRF_TOKEN_KEY not in session
        assert not is_csrf_token_valid(token)
        # retirer un jeton absent n'est pas une erreur
        discard_csrf_token()


def test_csrf_token_is_never_logged(app, caplog):
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        with app.test_request_context():
            token = get_csrf_token()
            is_csrf_token_valid(token)
            is_csrf_token_valid("autre-valeur")
            discard_csrf_token()

    assert token not in caplog.text
    assert "autre-valeur" not in caplog.text


# --- Protection contre l'affichage dans un cadre (clickjacking) -------------

FRAME_ANCESTORS_NONE = "frame-ancestors 'none'"


def assert_frame_protected(response):
    assert response.headers["X-Frame-Options"] == "DENY"
    assert FRAME_ANCESTORS_NONE in response.headers["Content-Security-Policy"]


@pytest.mark.parametrize(
    ("url", "level"),
    [
        ("/login", None),
        ("/informations/aide", None),
        ("/static/css/login.css", None),
        (STUDENT_URL, STUDENT),
        (TEACHER_URL, TEACHER),
        (ADMIN_URL, ADMIN),
    ],
)
def test_every_page_forbids_being_framed(app, log_in, url, level):
    test_client = app.test_client()
    if level is not None:
        log_in(test_client, level=level)

    response = test_client.get(url)

    assert response.status_code == HTTPStatus.OK
    assert_frame_protected(response)


@pytest.mark.parametrize(
    ("url", "level", "status"),
    [
        ("/adresse-inconnue", None, HTTPStatus.NOT_FOUND),
        (ADMIN_URL, STUDENT, HTTPStatus.FORBIDDEN),
        (ADMIN_URL, None, HTTPStatus.FOUND),
        ("/tableau-de-bord", TEACHER, HTTPStatus.FORBIDDEN),
    ],
)
def test_error_pages_and_redirections_forbid_being_framed(
    app, log_in, url, level, status
):
    test_client = app.test_client()
    if level is not None:
        log_in(test_client, level=level)

    response = test_client.get(url)

    assert response.status_code == status
    assert_frame_protected(response)


def test_refused_form_without_csrf_token_forbids_being_framed(app, log_in):
    test_client = app.test_client()
    log_in(test_client, level=ADMIN)

    response = test_client.post("/admin/groupes/creer", data={"name": "X"})

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert_frame_protected(response)


def test_frame_protection_keeps_the_directives_of_an_existing_policy(app):
    with app.test_request_context():
        response = app.make_response(
            ("page", {"Content-Security-Policy": "default-src 'none'; sandbox"})
        )

        add_frame_protection(response)

    assert response.headers["Content-Security-Policy"] == (
        "default-src 'none'; sandbox; frame-ancestors 'none'"
    )
    assert response.headers["X-Frame-Options"] == "DENY"


def test_frame_protection_keeps_a_frame_ancestors_directive_set_by_the_view(
    app,
):
    policy = "default-src 'self'; frame-ancestors 'self'"
    with app.test_request_context():
        response = app.make_response(
            ("page", {"Content-Security-Policy": policy})
        )

        add_frame_protection(response)

    assert response.headers["Content-Security-Policy"] == policy


def test_frame_protection_sets_a_single_policy_header(app):
    with app.test_request_context():
        response = app.make_response("page")

        add_frame_protection(response)
        add_frame_protection(response)

    assert response.headers.getlist("Content-Security-Policy") == [
        FRAME_ANCESTORS_NONE
    ]


@pytest.mark.parametrize(
    "url", ["/login", "/informations/aide", "/static/css/login.css"]
)
def test_public_pages_forbid_content_sniffing_and_limit_the_referrer(app, url):
    response = app.test_client().get(url)

    assert response.status_code == HTTPStatus.OK
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Referrer-Policy"] == "same-origin"
    # une page publique garde le cache que la vue ou Flask lui donne
    assert "no-store" not in response.headers.get("Cache-Control", "")


@pytest.mark.parametrize(
    ("url", "level"),
    [
        (STUDENT_URL, STUDENT),
        (TEACHER_URL, TEACHER),
        (ADMIN_URL, ADMIN),
        ("/admin/utilisateurs", ADMIN),
        ("/professeur/etudiants", TEACHER),
        ("/certificats", STUDENT),
    ],
)
def test_private_pages_are_never_stored(app, log_in, url, level):
    # ni cache ni « Précédent » après la déconnexion : ces pages portent le
    # jeton CSRF, des e-mails ou des résultats
    test_client = app.test_client()
    log_in(test_client, level=level)

    response = test_client.get(url)

    assert response.status_code == HTTPStatus.OK
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_refused_private_page_is_not_stored_either(app, log_in):
    test_client = app.test_client()
    log_in(test_client, level=STUDENT)

    response = test_client.get(ADMIN_URL)

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert response.headers["Cache-Control"] == "no-store"


def test_private_page_keeps_the_cache_control_chosen_by_its_view(app, log_in):
    # les médias de cours se revalident (`private, no-cache`) : le décorateur
    # ne remplace pas un choix explicite de la vue
    def revalidated_page():
        return "page", {"Cache-Control": "private, no-cache"}

    app.add_url_rule(
        "/test/revalidee",
        "revalidated_page",
        role_required(STUDENT)(revalidated_page),
    )
    test_client = app.test_client()
    log_in(test_client, level=STUDENT)

    response = test_client.get("/test/revalidee")

    assert response.headers["Cache-Control"] == "private, no-cache"


def test_strict_transport_security_only_when_https_is_declared(app):
    response = app.test_client().get("/login")
    assert "Strict-Transport-Security" not in response.headers

    app.config["SESSION_COOKIE_SECURE"] = True
    response = app.test_client().get("/login")

    assert response.headers["Strict-Transport-Security"] == "max-age=31536000"


@pytest.fixture
def upload_app(app):
    # deux pages qui lisent le formulaire : l'une avec la limite par défaut,
    # l'autre avec la limite relevée pour un envoi de fichier
    def plain_form() -> str:
        return f"{len(request.form.get('text', ''))} caractères"

    def upload_form() -> str:
        return f"{len(request.form.get('text', ''))} caractères"

    app.add_url_rule(
        "/test/formulaire",
        "plain_form",
        role_required(ADMIN)(plain_form),
        methods=["POST"],
    )
    app.add_url_rule(
        "/test/envoi",
        "upload_form",
        role_required(ADMIN)(
            max_request_bytes(4 * DEFAULT_MAX_REQUEST_BYTES)(upload_form)
        ),
        methods=["POST"],
    )
    return app


def test_form_body_above_the_default_limit_is_refused(upload_app, log_in):
    test_client = upload_app.test_client()
    log_in(test_client, level=ADMIN)

    response = test_client.post(
        "/test/formulaire", data={"text": "x" * (DEFAULT_MAX_REQUEST_BYTES + 1)}
    )

    assert response.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE


def test_raised_limit_applies_to_its_view_only(upload_app, log_in):
    test_client = upload_app.test_client()
    log_in(test_client, level=ADMIN)
    big_text = "x" * (2 * DEFAULT_MAX_REQUEST_BYTES)

    accepted = test_client.post("/test/envoi", data={"text": big_text})
    refused = test_client.post("/test/formulaire", data={"text": big_text})
    still_limited = test_client.post(
        "/test/envoi", data={"text": "x" * (5 * DEFAULT_MAX_REQUEST_BYTES)}
    )

    assert accepted.status_code == HTTPStatus.OK
    assert refused.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE
    assert still_limited.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE


def test_raised_limit_does_not_read_the_body_of_a_refused_account(
    upload_app, log_in
):
    # le décorateur est sous `role_required` : un visiteur ou un autre rôle
    # est refusé avant que le corps ne soit lu
    test_client = upload_app.test_client()
    log_in(test_client, level=STUDENT)

    response = test_client.post(
        "/test/envoi", data={"text": "x" * (2 * DEFAULT_MAX_REQUEST_BYTES)}
    )

    assert response.status_code == HTTPStatus.FORBIDDEN


def clock_ahead_by(monkeypatch, seconds):
    # itsdangerous, qui signe et date le cookie de session, lit l'heure ici
    real_time = time.time
    monkeypatch.setattr(
        "itsdangerous.timed.time",
        SimpleNamespace(time=lambda: real_time() + seconds),
    )


def test_session_cookie_is_refused_after_the_session_lifetime(
    app, log_in, monkeypatch
):
    # un cookie volé ne vaut pas 31 jours (défaut de Flask) : après la durée
    # de vie, le visiteur est renvoyé vers la connexion
    test_client = app.test_client()
    log_in(test_client, level=STUDENT)
    assert test_client.get(STUDENT_URL).status_code == HTTPStatus.OK

    clock_ahead_by(monkeypatch, SESSION_LIFETIME.total_seconds() + 60)
    response = test_client.get(STUDENT_URL)

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == LOGIN_URL


def test_session_cookie_is_still_valid_within_the_session_lifetime(
    app, log_in, monkeypatch
):
    test_client = app.test_client()
    log_in(test_client, level=STUDENT)

    clock_ahead_by(monkeypatch, SESSION_LIFETIME.total_seconds() - 600)

    assert test_client.get(STUDENT_URL).status_code == HTTPStatus.OK


def test_raised_field_limit_applies_to_its_view_only(app, log_in):
    # Werkzeug refuse un champ de texte de plus de 500 000 octets : une vue
    # qui reçoit un long texte (contenu HTML d'une leçon) relève cette limite
    def long_text_form() -> str:
        return f"{len(request.form.get('text', ''))} caractères"

    def short_text_form() -> str:
        return f"{len(request.form.get('text', ''))} caractères"

    one_mebibyte = 1024 * 1024
    app.add_url_rule(
        "/test/texte-long",
        "long_text_form",
        role_required(ADMIN)(
            max_request_bytes(2 * one_mebibyte, field_bytes=one_mebibyte)(
                long_text_form
            )
        ),
        methods=["POST"],
    )
    app.add_url_rule(
        "/test/texte-court",
        "short_text_form",
        role_required(ADMIN)(max_request_bytes(2 * one_mebibyte)(short_text_form)),
        methods=["POST"],
    )
    test_client = app.test_client()
    log_in(test_client, level=ADMIN)
    text = "x" * (800 * 1024)

    accepted = test_client.post(
        "/test/texte-long",
        data={"text": text},
        content_type="multipart/form-data",
    )
    refused = test_client.post(
        "/test/texte-court",
        data={"text": text},
        content_type="multipart/form-data",
    )
    still_limited = test_client.post(
        "/test/texte-long",
        data={"text": "x" * (one_mebibyte + 1)},
        content_type="multipart/form-data",
    )

    assert accepted.status_code == HTTPStatus.OK
    assert refused.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE
    assert still_limited.status_code == HTTPStatus.REQUEST_ENTITY_TOO_LARGE


def test_session_written_before_the_update_is_still_accepted(app, log_in):
    # une installation mise à jour garde ses sessions ouvertes : le cookie
    # d'avant contenait aussi l'e-mail et le nom, que le code ne lit plus
    test_client = app.test_client()
    log_in(test_client, level=STUDENT)
    with test_client.session_transaction() as session:
        session["user_email"] = "ancien@epitech.eu"
        session["user_last_name"] = "Ancien"

    assert test_client.get(STUDENT_URL).status_code == HTTPStatus.OK
