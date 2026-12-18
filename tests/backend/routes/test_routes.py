"""Vérifie `ROUTES` et `register_routes` (`backend/routes/__init__.py`)."""
import logging
import re
from http import HTTPStatus
from pathlib import Path

import pytest
from flask import Flask, url_for
from markupsafe import escape

from backend import create_app
from backend.messages import (
    LOGIN_MISSING_FIELDS_ERROR,
    PASSWORD_RESET_MISSING_EMAIL_ERROR,
    REGISTRATION_MISSING_FIELDS_ERROR,
    SUPPORT_MISSING_FIELDS_ERROR,
)
from backend.routes import ROUTES
from backend.security import (
    ALLOWED_LEVELS_ATTRIBUTE,
    PUBLIC_ENDPOINTS,
    SESSION_CSRF_TOKEN_KEY,
    SESSION_USER_ID_KEY,
    SESSION_USER_LEVEL_KEY,
    UserLevel,
)

LOGGER_NAME = "backend.routes"
TYPED_EMAIL = "lea.martin@epitech.eu"
TYPED_PASSWORD = "Sup3r-secret-pw"
STUDENT, TEACHER, ADMIN = UserLevel.STUDENT, UserLevel.TEACHER, UserLevel.ADMIN
PUBLIC = None
# Adresse, gabarit, et rôle du compte connecté pour l'ouvrir (PUBLIC : sans
# compte). Les pages de l'espace étudiant exigent une session étudiant.
GET_PAGES = [
    ("/", "login.html", PUBLIC),
    ("/login", "login.html", PUBLIC),
    ("/tableau-de-bord", "tableau_de_bord.html", STUDENT),
    ("/mes-cours", "mes_cours.html", STUDENT),
    ("/progression", "progression.html", STUDENT),
    ("/notifications", "notifications.html", STUDENT),
    ("/certificats", "certificats.html", STUDENT),
    ("/assistance", "assistance.html", STUDENT),
    ("/mot-de-passe-oublie", "mot_de_passe.html", PUBLIC),
    ("/inscription", "inscription.html", PUBLIC),
]
# Noms de routes appelés par url_for dans src/frontend/templates.
TEMPLATE_ENDPOINTS = [
    ("login", {}),
    ("tableau_de_bord", {}),
    ("student_lesson", {"lesson_id": 1}),
    ("complete_student_lesson", {"lesson_id": 1}),
    ("mes_cours", {}),
    ("progression", {}),
    ("notifications", {}),
    ("certificats", {}),
    ("assistance", {}),
    ("inscription", {}),
    ("informations", {"section": "aide"}),
]
# Formulaires des gabarits : adresse, gabarit, code attendu une fois remplis
# et rôle du compte connecté pour l'envoyer. La connexion répond 401 : le
# compte du formulaire n'existe pas, mais ses champs ont bien atteint la vue.
TEMPLATE_FORMS = [
    ("/login", "login.html", HTTPStatus.UNAUTHORIZED, PUBLIC),
    ("/mot-de-passe-oublie", "mot_de_passe.html", HTTPStatus.OK, PUBLIC),
    ("/inscription", "inscription.html", HTTPStatus.NOT_IMPLEMENTED, PUBLIC),
    # ticket créé : redirection 303 (Post/Redirect/Get, SCRUM-38)
    ("/assistance", "assistance.html", HTTPStatus.SEE_OTHER, STUDENT),
]
VALID_FIELD_VALUES = {
    "email": TYPED_EMAIL,
    "password": TYPED_PASSWORD,
    "confirm_password": TYPED_PASSWORD,
    "category": "cours",
}
MISSING_FIELD_ERRORS = [
    ("/login", LOGIN_MISSING_FIELDS_ERROR, PUBLIC),
    ("/mot-de-passe-oublie", PASSWORD_RESET_MISSING_EMAIL_ERROR, PUBLIC),
    ("/inscription", REGISTRATION_MISSING_FIELDS_ERROR, PUBLIC),
    ("/assistance", SUPPORT_MISSING_FIELDS_ERROR, STUDENT),
]


def connect(test_client, log_in, level):
    # une page publique s'ouvre sans compte, une page privée avec un compte
    # du rôle demandé (connecté par le vrai formulaire de connexion)
    if level is not PUBLIC:
        log_in(test_client, level=level)
    return test_client


def with_page_csrf_token(test_client, url, form):
    # le vrai gabarit place le jeton de la session dans son champ caché
    test_client.get(url)
    with test_client.session_transaction() as session:
        token = session.get(SESSION_CSRF_TOKEN_KEY)
    if token is None:
        return form
    return {**form, "csrf_token": token}


@pytest.mark.parametrize(("url", "template_name", "level"), GET_PAGES)
def test_page_is_served_with_its_template(
    client, rendered_pages, log_in, url, template_name, level
):
    response = connect(client, log_in, level).get(url)
    assert response.status_code == HTTPStatus.OK
    assert [name for name, _ in rendered_pages] == [template_name]


@pytest.mark.parametrize(("url", "template_name", "level"), GET_PAGES)
def test_each_page_logs_one_info_message(
    client, caplog, routes_log_messages, log_in, url, template_name, level
):
    connect(client, log_in, level)
    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        caplog.clear()  # la connexion a déjà journalisé : seule la page compte
        client.get(url)
    assert len(routes_log_messages()) == 1


@pytest.mark.parametrize(("endpoint", "values"), TEMPLATE_ENDPOINTS)
def test_route_names_used_by_the_templates_exist(app, endpoint, values):
    with app.test_request_context():
        assert url_for(endpoint, **values).startswith("/")


TEMPLATES_DIR = Path(__file__).resolve().parents[3] / "src/frontend/templates"
STATIC_DIR = TEMPLATES_DIR.parent / "static"
STATIC_FILE_CITATION = re.compile(
    r"url_for\(\s*'static',\s*filename\s*=\s*'([^']+)'\s*\)"
)


def test_static_files_cited_by_the_templates_exist():
    # audit E2E (B-15) : douze gabarits citaient js/theme.js, qui n'existe
    # pas (404 et erreur dans la console à chaque page)
    cited = {
        (template.relative_to(TEMPLATES_DIR).as_posix(), file_name)
        for template in TEMPLATES_DIR.rglob("*.html")
        for file_name in STATIC_FILE_CITATION.findall(template.read_text())
    }

    missing = [
        citation
        for citation in sorted(cited)
        if not (STATIC_DIR / citation[1]).is_file()
    ]

    assert cited and missing == []


def test_hello_world_placeholder_is_gone(client):
    assert b"Hello world" not in client.get("/").data


def test_route_names_are_unique():
    endpoints = [endpoint for _, endpoint, _, _ in ROUTES]
    assert len(endpoints) == len(set(endpoints))


def test_no_address_is_served_twice_for_the_same_method():
    served = [
        (rule, method)
        for rule, _, _, methods in ROUTES
        for method in methods
    ]
    assert len(served) == len(set(served))


@pytest.mark.parametrize(("url", "template_name", "level"), GET_PAGES)
def test_page_renders_with_the_real_template(
    app, log_in, url, template_name, level
):
    # sans espion : un url_for vers une route inconnue répondrait 500
    response = connect(app.test_client(), log_in, level).get(url)
    assert response.status_code == HTTPStatus.OK
    assert b"<html" in response.data


def template_form_fields(app: Flask, template_name: str) -> list[str]:
    template_text = (Path(app.template_folder) / template_name).read_text(encoding="utf-8")
    fields = re.findall(r'name="([a-z_]+)"', template_text)
    # un champ de mot de passe est écrit par la macro password_field(id, nom, …) : son nom est son 2e argument
    fields += re.findall(r'password_field\(\s*"[a-z_]+",\s*"([a-z_]+)"', template_text)
    return fields


@pytest.mark.parametrize(
    ("url", "template_name", "expected_status", "level"), TEMPLATE_FORMS
)
def test_form_sent_with_the_template_fields_reaches_the_view(
    app, log_in, url, template_name, expected_status, level
):
    # un champ renommé dans le gabarit sans la vue (ou l'inverse) donnerait 400
    fields = template_form_fields(app, template_name)
    form = {
        name: VALID_FIELD_VALUES.get(name, "Texte de test valide")
        for name in fields
    }
    test_client = connect(app.test_client(), log_in, level)
    form = with_page_csrf_token(test_client, url, form)
    response = test_client.post(url, data=form)
    assert fields
    assert response.status_code == expected_status


@pytest.mark.parametrize(("url", "error", "level"), MISSING_FIELD_ERRORS)
def test_missing_field_error_is_shown_by_the_real_template(
    app, log_in, url, error, level
):
    test_client = connect(app.test_client(), log_in, level)
    form = with_page_csrf_token(test_client, url, {})
    response = test_client.post(url, data=form)
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert str(escape(error)) in response.get_data(as_text=True)


def test_register_routes_adds_each_route_once(app):
    registered = sorted(
        (rule.rule, rule.endpoint)
        for rule in app.url_map.iter_rules()
        if rule.endpoint != "static"
    )
    expected = sorted((rule, endpoint) for rule, endpoint, _, _ in ROUTES)
    assert registered == expected


def test_register_routes_logs_debug_once(caplog):
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        create_app({"SECRET_KEY": "test-secret"})
    debug = [
        record.getMessage()
        for record in caplog.records
        if record.name == LOGGER_NAME and record.levelno == logging.DEBUG
    ]
    assert debug == [f"Routes registered: {len(ROUTES)}"]


# Règle d'accès de chaque route : PUBLIC, ou les seuls niveaux autorisés.
# Une nouvelle route doit être classée ici
# (voir test_every_route_has_an_access_rule).
ACCESS_RULES = {
    "index": PUBLIC,
    "login": PUBLIC,
    "submit_login": PUBLIC,
    "logout": PUBLIC,
    "mot_de_passe_oublie": PUBLIC,
    "submit_password_reset": PUBLIC,
    "inscription": PUBLIC,
    "submit_registration": PUBLIC,
    "informations": PUBLIC,
    # ouvert aux trois rôles : tout compte à initialiser doit pouvoir le voir
    "first_password": frozenset({STUDENT, TEACHER, ADMIN}),
    "submit_first_password": frozenset({STUDENT, TEACHER, ADMIN}),
    "tableau_de_bord": frozenset({STUDENT}),
    "student_lesson": frozenset({STUDENT}),
    "complete_student_lesson": frozenset({STUDENT}),
    "mes_cours": frozenset({STUDENT}),
    "progression": frozenset({STUDENT}),
    "notifications": frozenset({STUDENT}),
    "mark_notification_read": frozenset({STUDENT}),
    "certificats": frozenset({STUDENT}),
    # A03 : l'élève télécharge ses seuls certificats (propriété vérifiée en
    # SQL) ; l'administrateur lit n'importe lequel, sans lien dans l'interface
    "certificat_pdf": frozenset({STUDENT}),
    # aperçu étudiant : données fictives, lecture seule, administrateur seulement
    "admin_student_preview": frozenset({ADMIN}),
    "admin_student_preview_courses": frozenset({ADMIN}),
    "admin_certificat_pdf": frozenset({ADMIN}),
    "assistance": frozenset({STUDENT}),
    "submit_support_ticket": frozenset({STUDENT}),
    # SCRUM-38 : détail d'un ticket de l'élève, propriété vérifiée en SQL
    "assistance_ticket": frozenset({STUDENT}),
    # passage d'un QCM (SCRUM-16) : élève seulement ; la correction n'est
    # montrée qu'au propriétaire de la tentative
    # lecture et validation d'une leçon (SCRUM-15) : élève seulement ; le
    # cours et la leçon doivent lui être ouverts (contrôle dans le SQL)
    "cours": frozenset({STUDENT}),
    "lecon": frozenset({STUDENT}),
    "submit_lesson_completion": frozenset({STUDENT}),
    "qcm": frozenset({STUDENT}),
    "submit_qcm_start": frozenset({STUDENT}),
    "qcm_question": frozenset({STUDENT}),
    "submit_qcm_answer": frozenset({STUDENT}),
    "qcm_terminer": frozenset({STUDENT}),
    "submit_qcm_attempt": frozenset({STUDENT}),
    "qcm_resultat": frozenset({STUDENT}),
    "teacher_dashboard": frozenset({TEACHER}),
    "teacher_results": frozenset({TEACHER}),
    "teacher_groups": frozenset({TEACHER}),
    "teacher_students": frozenset({TEACHER}),
    "teacher_courses": frozenset({TEACHER}),
    "teacher_assistance": frozenset({TEACHER}),
    # SCRUM-37 : le professeur importe un cours pour ses seuls groupes, ouvre
    # un ticket et ne lit que les siens (réponses de l'administrateur
    # comprises)
    "teacher_import_course": frozenset({TEACHER}),
    "submit_teacher_import_course": frozenset({TEACHER}),
    "submit_teacher_support_ticket": frozenset({TEACHER}),
    "teacher_ticket_detail": frozenset({TEACHER}),
    "admin_dashboard": frozenset({ADMIN}),
    "admin_courses": frozenset({ADMIN}),
    # import d'un cours (SCRUM-13) pour tous les groupes ; le professeur a
    # sa propre route (SCRUM-37), limitée à ses groupes
    "admin_import_course": frozenset({ADMIN}),
    "submit_admin_import_course": frozenset({ADMIN}),
    "admin_course_preview": frozenset({ADMIN}),
    "admin_lesson_preview": frozenset({ADMIN}),
    "admin_duplicate_course": frozenset({ADMIN}),
    "admin_duplicate_lesson": frozenset({ADMIN}),
    "admin_edit_lesson": frozenset({ADMIN}),
    "submit_admin_edit_lesson": frozenset({ADMIN}),
    # import d'un QCM (SCRUM-14) : réservé à l'administrateur ; l'aperçu
    # montre les bonnes réponses, il ne s'ouvre à aucun autre rôle
    "admin_import_quiz": frozenset({ADMIN}),
    "submit_admin_import_quiz": frozenset({ADMIN}),
    "admin_quiz_preview": frozenset({ADMIN}),
    # chaque rôle n'obtient que les médias des cours qui lui sont ouverts
    "course_media": frozenset({STUDENT, TEACHER, ADMIN}),
    "admin_update_course": frozenset({ADMIN}),
    "admin_toggle_course": frozenset({ADMIN}),
    "admin_create_group": frozenset({ADMIN}),
    "admin_delete_group": frozenset({ADMIN}),
    "admin_assign_course": frozenset({ADMIN}),
    "admin_update_course_schedule": frozenset({ADMIN}),
    # attribution d'un groupe à un professeur (SCRUM-36)
    "admin_assign_teacher": frozenset({ADMIN}),
    "admin_remove_teacher": frozenset({ADMIN}),
    "admin_remove_course_from_group": frozenset({ADMIN}),
    "admin_change_student_group": frozenset({ADMIN}),
    # A09 : réinitialisation du mot de passe d'un élève ou d'un professeur
    "admin_reset_user_password": frozenset({ADMIN}),
    "admin_users": frozenset({ADMIN}),
    "admin_import_users": frozenset({ADMIN}),
    "submit_admin_import_users": frozenset({ADMIN}),
    "admin_learning_content": frozenset({ADMIN}),
    "admin_results": frozenset({ADMIN}),
    "admin_tickets": frozenset({ADMIN}),
    "admin_ticket_detail": frozenset({ADMIN}),
    "admin_reply_ticket": frozenset({ADMIN}),
    "admin_resolve_ticket": frozenset({ADMIN}),
    "admin_archive_ticket": frozenset({ADMIN}),
    # US27, option B (provisoire) : restauration d'un ticket archivé
    "admin_restore_ticket": frozenset({ADMIN}),
}
LOGIN_URL = "/login"
DASHBOARDS = {
    STUDENT: "/tableau-de-bord",
    TEACHER: "/professeur/tableau-de-bord",
    ADMIN: "/admin/tableau-de-bord",
}


def concrete_url(rule: str) -> str:
    # une adresse avec paramètre (<int:course_id>) reçoit un identifiant
    return re.sub(r"<(?:int:)?\w+>", "1", rule)


PRIVATE_REQUESTS = [
    (concrete_url(rule), method, endpoint)
    for rule, endpoint, _, methods in ROUTES
    for method in methods
    if ACCESS_RULES.get(endpoint) is not PUBLIC
]
ALLOWED_REQUESTS = [
    (url, method, level)
    for url, method, endpoint in PRIVATE_REQUESTS
    for level in UserLevel
    if level in ACCESS_RULES[endpoint]
]
REFUSED_REQUESTS = [
    (url, method, level)
    for url, method, endpoint in PRIVATE_REQUESTS
    for level in UserLevel
    if level not in ACCESS_RULES[endpoint]
]
# Même chose avec le rôle que la session falsifiée affirme : le plus bas des
# niveaux que la route autorise.
FORGED_SESSION_REQUESTS = [
    (url, method, level, int(min(ACCESS_RULES[endpoint])))
    for url, method, endpoint in PRIVATE_REQUESTS
    for level in UserLevel
    if level not in ACCESS_RULES[endpoint]
]
# Formulaire valide pour toutes les routes POST : si une vue refusée était
# appelée, elle écrirait.
FORGERY_FORM = {
    "name": "Pirate",
    "title": "Pirate",
    "category": "cours",
    "description": "Description assez longue pour être acceptée.",
    "subject": "Sujet valide",
    "message": "Message pirate",
    "group_id": "1",
    "course_id": "1",
}
# Adresses privées qui n'acceptent que POST : une requête GET ne doit jamais
# lancer leur action.
POST_ONLY_URLS = [
    url
    for url, method, _ in PRIVATE_REQUESTS
    if method == "POST"
    and ("GET" not in [m for u, m, _ in PRIVATE_REQUESTS if u == url])
]


def is_access_refused(response) -> bool:
    return response.status_code == HTTPStatus.FORBIDDEN or (
        response.status_code == HTTPStatus.FOUND
        and response.headers["Location"] == LOGIN_URL
    )


@pytest.fixture
def no_database_access_from_views(monkeypatch):
    # une vue refusée ne doit même pas ouvrir la base : le contrôle précède
    # toute lecture et toute écriture
    def refuse_connection(*args, **kwargs):
        raise AssertionError("une vue refusée a ouvert la base")

    for module_name in ("student", "admin"):
        monkeypatch.setattr(
            f"backend.routes.{module_name}.get_connection", refuse_connection
        )
    for service_name in (
        "user_import",
        "course_import",
        "course_media",
        "quiz_import",
        "lesson_edit",
        "quiz_preview",
        "quiz_attempts",
        "administration",
        "teacher_space",
        "support_tickets",
    ):
        monkeypatch.setattr(
            f"backend.services.{service_name}.get_connection",
            refuse_connection,
        )


def test_every_route_has_an_access_rule():
    # une nouvelle page doit être classée dans ACCESS_RULES : publique, ou
    # réservée à des rôles (un lien masqué ne protège pas une adresse)
    assert {endpoint for _, endpoint, _, _ in ROUTES} == set(ACCESS_RULES)


def test_each_view_declares_its_access_rule():
    for _, endpoint, view, _ in ROUTES:
        declared_levels = getattr(view, ALLOWED_LEVELS_ATTRIBUTE, PUBLIC)
        assert declared_levels == ACCESS_RULES[endpoint], endpoint


def test_public_endpoints_are_exactly_the_public_routes():
    public_routes = {
        endpoint
        for endpoint, rule in ACCESS_RULES.items()
        if rule is PUBLIC
    }
    assert public_routes == PUBLIC_ENDPOINTS - {"static"}


@pytest.mark.parametrize(("url", "method", "endpoint"), PRIVATE_REQUESTS)
def test_private_route_redirects_an_anonymous_visitor_to_the_login(
    client,
    rendered_pages,
    no_database_access_from_views,
    url,
    method,
    endpoint,
):
    response = client.open(url, method=method)

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == LOGIN_URL
    assert rendered_pages == []


@pytest.mark.parametrize(("url", "method", "level"), REFUSED_REQUESTS)
def test_private_route_is_forbidden_to_the_other_roles(
    client, rendered_pages, log_in, no_database_access_from_views,
    url, method, level,
):
    # requête fabriquée à la main : l'adresse n'apparaît dans aucun lien de ce
    # rôle, mais le serveur refuse quand même, avant d'ouvrir la base
    log_in(client, level=level)

    response = client.open(url, method=method)

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert [name for name, _ in rendered_pages] == ["403.html"]


@pytest.mark.parametrize(
    ("url", "method", "level", "forged_level"), FORGED_SESSION_REQUESTS
)
def test_forged_session_level_never_opens_a_private_route(
    client,
    rendered_pages,
    log_in,
    no_database_access_from_views,
    url,
    method,
    level,
    forged_level,
):
    # le cookie affirme le rôle requis par la route, la base dit autre chose :
    # la base l'emporte, avant que la vue (et donc la base) soit appelée
    log_in(client, level=level)
    with client.session_transaction() as forged_session:
        forged_session[SESSION_USER_LEVEL_KEY] = forged_level

    response = client.open(
        url, method=method, data=FORGERY_FORM if method == "POST" else None
    )

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert [name for name, _ in rendered_pages] == ["403.html"]
    with client.session_transaction() as checked_session:
        assert checked_session[SESSION_USER_LEVEL_KEY] == level


@pytest.mark.parametrize("forged_user_id", [None, 999])
@pytest.mark.parametrize(("url", "method", "endpoint"), PRIVATE_REQUESTS)
def test_forged_session_without_a_real_account_never_opens_a_private_route(
    client,
    rendered_pages,
    no_database_access_from_views,
    url,
    method,
    endpoint,
    forged_user_id,
):
    # niveau autorisé écrit en session, mais aucun identifiant, ou un
    # identifiant sans compte : le visiteur reste anonyme
    allowed_level = int(max(ACCESS_RULES[endpoint]))
    with client.session_transaction() as forged_session:
        forged_session[SESSION_USER_LEVEL_KEY] = allowed_level
        if forged_user_id is not None:
            forged_session[SESSION_USER_ID_KEY] = forged_user_id

    response = client.open(
        url, method=method, data=FORGERY_FORM if method == "POST" else None
    )

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == LOGIN_URL
    assert rendered_pages == []


@pytest.mark.parametrize(("url", "method", "level"), ALLOWED_REQUESTS)
def test_private_route_stays_open_to_its_role(
    client, log_in, url, method, level
):
    log_in(client, level=level)

    response = client.open(url, method=method)

    assert not is_access_refused(response)
    assert response.status_code < HTTPStatus.INTERNAL_SERVER_ERROR


FIRST_PASSWORD_ENDPOINTS = frozenset(
    {"first_password", "submit_first_password"}
)
FIRST_PASSWORD_URL = "/premier-mot-de-passe"
# Toutes les routes privées sauf le formulaire du premier mot de passe, avec
# chacun des trois rôles : le niveau n'y change rien.
PENDING_ACCOUNT_REQUESTS = [
    (url, method, level)
    for url, method, endpoint in PRIVATE_REQUESTS
    if endpoint not in FIRST_PASSWORD_ENDPOINTS
    for level in UserLevel
]


@pytest.mark.parametrize(("url", "method", "level"), PENDING_ACCOUNT_REQUESTS)
def test_account_with_a_temporary_password_opens_no_private_route(
    client,
    rendered_pages,
    log_in_with_temporary_password,
    no_database_access_from_views,
    url,
    method,
    level,
):
    # compte importé, connecté avec son mot de passe temporaire : toute page
    # tapée à la main renvoie au formulaire, avant que la vue ne s'exécute
    log_in_with_temporary_password(client, level=level)

    response = client.open(
        url, method=method, data=FORGERY_FORM if method == "POST" else None
    )

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == FIRST_PASSWORD_URL
    assert rendered_pages == []


@pytest.mark.parametrize(("level", "dashboard_url"), DASHBOARDS.items())
def test_an_account_of_each_role_follows_the_whole_first_password_journey(
    app, create_user, fast_first_password_hash, level, dashboard_url
):
    # vrai parcours : connexion avec le mot de passe temporaire, pages
    # fermées, formulaire, puis espace du rôle ouvert
    create_user(
        email=TYPED_EMAIL,
        password=TYPED_PASSWORD,
        level=level,
        must_change_password=1,
    )
    test_client = app.test_client()
    login = test_client.post(
        "/login",
        data=with_page_csrf_token(
            test_client, "/login", {"email": TYPED_EMAIL, "password": TYPED_PASSWORD}
        ),
    )
    assert login.headers["Location"] == FIRST_PASSWORD_URL
    for other_url in DASHBOARDS.values():
        closed = test_client.get(other_url)
        assert closed.headers["Location"] == FIRST_PASSWORD_URL, other_url
    test_client.get(FIRST_PASSWORD_URL)
    with test_client.session_transaction() as session:
        token = session[SESSION_CSRF_TOKEN_KEY]

    save = test_client.post(
        FIRST_PASSWORD_URL,
        data={
            "csrf_token": token,
            "new_password": "Mot-de-passe-perso-9",
            "confirm_password": "Mot-de-passe-perso-9",
        },
    )

    assert save.headers["Location"] == dashboard_url
    for other_level, other_url in DASHBOARDS.items():
        expected = (
            HTTPStatus.OK if other_level == level else HTTPStatus.FORBIDDEN
        )
        assert test_client.get(other_url).status_code == expected, other_url


@pytest.mark.parametrize("url", POST_ONLY_URLS)
@pytest.mark.parametrize("level", [ADMIN, STUDENT])
def test_get_cannot_trigger_a_route_that_changes_data(
    client, rendered_pages, log_in, url, level
):
    log_in(client, level=level)

    response = client.get(url)

    assert response.status_code in (
        HTTPStatus.METHOD_NOT_ALLOWED,
        HTTPStatus.NOT_FOUND,
    )


@pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE"])
@pytest.mark.parametrize(
    "url",
    ["/admin/tickets/1/resoudre", "/admin/utilisateurs", "/assistance"],
)
def test_unexpected_http_methods_never_reach_a_private_view(
    client, rendered_pages, log_in, no_database_access_from_views, url, method
):
    log_in(client, level=ADMIN)

    response = client.open(url, method=method)

    assert response.status_code == HTTPStatus.METHOD_NOT_ALLOWED
    assert rendered_pages == []


@pytest.mark.parametrize(
    "url",
    [
        "/admin/tableau-de-bord?level=2",
        "/admin/tableau-de-bord?user_level=2&user_id=1",
        "/admin/utilisateurs?q=%27%20OR%201%3D1%20--",
    ],
)
def test_query_string_cannot_grant_the_admin_space(
    teacher_client, rendered_pages, no_database_access_from_views, url
):
    response = teacher_client.get(url)

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert [name for name, _ in rendered_pages] == ["403.html"]


@pytest.mark.parametrize(
    "url",
    ["/ADMIN/tableau-de-bord", "/admin/tableau-de-bord/", "/Mes-Cours/"],
)
def test_modified_address_never_opens_a_private_page(
    student_client, rendered_pages, url
):
    response = student_client.get(url)

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert [name for name, _ in rendered_pages] == ["404.html"]


@pytest.mark.parametrize(("level", "dashboard_url"), DASHBOARDS.items())
def test_an_account_of_each_role_logs_in_and_opens_only_its_own_space(
    app, create_user, level, dashboard_url
):
    # vrai formulaire de connexion, puis chaque tableau de bord
    create_user(email=TYPED_EMAIL, password=TYPED_PASSWORD, level=level)
    test_client = app.test_client()

    login = test_client.post(
        "/login",
        data=with_page_csrf_token(
            test_client, "/login", {"email": TYPED_EMAIL, "password": TYPED_PASSWORD}
        ),
    )

    assert login.status_code == HTTPStatus.FOUND
    assert login.headers["Location"] == dashboard_url
    for other_level, other_url in DASHBOARDS.items():
        expected = (
            HTTPStatus.OK if other_level == level else HTTPStatus.FORBIDDEN
        )
        assert test_client.get(other_url).status_code == expected, other_url


# Chaque adresse privée avec un identifiant, ouverte avec le rôle autorisé
# et un nombre trop grand pour SQLite (19 chiffres) ou pour Python (5000).
OVERSIZED_IDENTIFIER_REQUESTS = [
    (
        re.sub(r"<int:\w+>", digits, rule),
        method,
        int(min(ACCESS_RULES[endpoint])),
    )
    for rule, endpoint, _, methods in ROUTES
    if "<int:" in rule and ACCESS_RULES.get(endpoint) is not PUBLIC
    for method in methods
    for digits in ("9" * 19, "9" * 5000)
]


@pytest.mark.parametrize(
    ("url", "method", "level"), OVERSIZED_IDENTIFIER_REQUESTS
)
def test_oversized_identifier_never_reaches_a_view(
    client, log_in, no_database_access_from_views, url, method, level
):
    log_in(client, level=level)

    response = client.open(url, method=method)

    assert response.status_code == HTTPStatus.NOT_FOUND
