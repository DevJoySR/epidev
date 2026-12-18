"""Vérifie les pages de l'espace étudiant (`backend/routes/student.py`)."""
import io
import logging
import re
from contextlib import closing
from html import unescape
from http import HTTPStatus

import pytest
from markupsafe import escape

from backend import messages
from backend.messages import SUPPORT_MISSING_FIELDS_ERROR
from backend.routes import student as student_routes
from backend.routes.course_import_page import (
    IMPORT_TOKEN_FIELD,
    SESSION_IMPORT_TOKENS_KEY,
)
from backend.security import SESSION_CSRF_TOKEN_KEY, UserLevel
from backend.services import quiz_attempts
from backend.services.lesson_reading import (
    LessonReadingError,
    LessonReadingProblem,
)
from common.data_query import load_query
from common.database import get_connection

LOGGER_NAME = "backend.routes.student"
STUDENT_FIRST_NAME = "Emma"  # prénom des comptes créés par `create_user`
SUPPORT_FORM = {
    "subject": "Leçon introuvable",
    "category": "cours",
    "description": "La leçon 3 ne s'ouvre pas depuis hier soir.",
}
# Adresse, gabarit et variables envoyées au gabarit pour un élève sans groupe,
# sans cours, sans notification : les pages affichent alors des listes vides.
EMPTY_DASHBOARD = {
    "prenom": STUDENT_FIRST_NAME,
    "dernier_cours": None,
    "derniere_lecon": None,
    "lecons_terminees": 0,
    "total_lecons": 0,
    "prochaine_etape": None,
    "cours": [],
    "activites": [],
}
STUDENT_PAGES = [
    ("/mes-cours", "mes_cours.html", {"cours": []}),
    (
        "/progression",
        "progression.html",
        {"cours": [], "progression_globale": 0},
    ),
    ("/notifications", "notifications.html", {"notifications": []}),
    (
        "/certificats",
        "certificats.html",
        {
            "prenom": STUDENT_FIRST_NAME,
            "certificats": [],
            "cours_a_debloquer": [],
            "nombre_certificats": 0,
            "nombre_a_debloquer": 0,
            "nombre_parcours": 0,
        },
    ),
]
# Champs de l'assistance hors limites : (champ, valeur), avec les limites de
# la vue (sujet de 5 à 150 caractères, description de 10 à 5000).
OUT_OF_BOUNDS_FIELDS = [
    ("subject", "x" * 4),
    ("subject", "x" * 151),
    ("description", "x" * 9),
    ("description", "x" * 5001),
]


def with_csrf(test_client, form):
    # jeton de la session, tel que le place le champ caché du formulaire
    # (l'espion de render_template ne rend pas le vrai gabarit)
    with test_client.session_transaction() as session:
        token = session.setdefault(SESSION_CSRF_TOKEN_KEY, "jeton-de-test")
    return {**form, "csrf_token": token}


def test_dashboard_without_course_shows_an_empty_state(
    student_client, rendered_pages
):
    student_client.get("/tableau-de-bord")
    assert rendered_pages == [("tableau_de_bord.html", EMPTY_DASHBOARD)]


@pytest.mark.parametrize(
    ("url", "template_name", "empty_context"), STUDENT_PAGES
)
def test_pages_without_data_get_empty_lists(
    student_client, rendered_pages, url, template_name, empty_context
):
    student_client.get(url)
    assert rendered_pages == [(template_name, empty_context)]


def test_support_page_starts_without_message(student_client, rendered_pages):
    student_client.get("/assistance")
    assert rendered_pages[-1][1] == {
        "tickets": [],
        "success": False,
        "error": None,
    }


@pytest.mark.parametrize("missing_field", list(SUPPORT_FORM))
def test_support_ticket_with_a_missing_field_is_refused(
    student_client, rendered_pages, database_file, missing_field
):
    form = {**SUPPORT_FORM, missing_field: "   "}
    response = student_client.post(
        "/assistance", data=with_csrf(student_client, form)
    )
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert rendered_pages[-1] == (
        "assistance.html",
        {
            "tickets": [],
            "success": False,
            "error": SUPPORT_MISSING_FIELDS_ERROR,
        },
    )
    assert read_rows(database_file, TICKET_ROWS) == []


@pytest.mark.parametrize(("field", "value"), OUT_OF_BOUNDS_FIELDS)
def test_support_ticket_with_a_field_out_of_bounds_is_refused(
    student_client, rendered_pages, database_file, field, value
):
    form = {**SUPPORT_FORM, field: value}
    response = student_client.post(
        "/assistance", data=with_csrf(student_client, form)
    )
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert rendered_pages[-1][1]["error"] == SUPPORT_MISSING_FIELDS_ERROR
    assert read_rows(database_file, TICKET_ROWS) == []


def test_complete_support_ticket_is_created_and_listed(
    client, rendered_pages, log_in, database_file
):
    user_id = log_in(client, level=UserLevel.STUDENT)

    response = client.post("/assistance", data=with_csrf(client, SUPPORT_FORM))

    # Post/Redirect/Get : la page est relue en GET, la confirmation par flash
    assert response.status_code == HTTPStatus.SEE_OTHER
    assert response.headers["Location"] == "/assistance"
    client.get("/assistance")
    template_name, context = rendered_pages[-1]
    assert template_name == "assistance.html"
    assert (context["success"], context["error"]) == (True, None)
    [ticket] = context["tickets"]
    assert (ticket["sujet"], ticket["categorie"], ticket["statut"]) == (
        SUPPORT_FORM["subject"],
        SUPPORT_FORM["category"],
        "active",
    )
    # la description devient le premier message du ticket, écrit par l'élève
    assert read_rows(
        database_file, "SELECT author_id, message FROM ticket_messages"
    ) == [(user_id, SUPPORT_FORM["description"])]


def test_support_logs_contain_no_personal_data(
    student_client, caplog, routes_log_messages
):
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        student_client.post(
            "/assistance", data=with_csrf(student_client, SUPPORT_FORM)
        )
        student_client.post(
            "/assistance",
            data=with_csrf(
                student_client, {"subject": SUPPORT_FORM["subject"]}
            ),
        )
    messages = " ".join(routes_log_messages())
    assert len(routes_log_messages()) == 2
    for personal_value in SUPPORT_FORM.values():
        assert personal_value not in messages


OTHER_SUBJECT = "Certificat manquant"
OTHER_FORM = {
    "subject": OTHER_SUBJECT,
    "category": "certificat",
    "description": "Mon certificat n'apparaît pas dans la liste.",
}
TICKET_ROWS = "SELECT user_id, subject FROM tickets ORDER BY id"
MESSAGE_ROWS = "SELECT author_id FROM ticket_messages ORDER BY id"


def read_rows(database_file, sql):
    with closing(get_connection(database_file)) as connection:
        return [tuple(row) for row in connection.execute(sql)]


def listed_subjects(test_client, rendered_pages):
    # sujets des tickets que la page « Assistance » montre à ce client
    test_client.get("/assistance")
    return [ticket["sujet"] for ticket in rendered_pages[-1][1]["tickets"]]


@pytest.mark.parametrize(
    "url", ["/tableau-de-bord", *[url for url, _, _ in STUDENT_PAGES]]
)
def test_sidebar_logout_link_really_ends_the_session(app, log_in, url):
    # le lien « Déconnexion » visait /login : la page de connexion s'ouvrait,
    # mais la session restait active et l'espace étudiant restait ouvert
    test_client = app.test_client()
    log_in(test_client, level=UserLevel.STUDENT)
    page = test_client.get(url).get_data(as_text=True)
    logout_form = re.search(
        r'<form method="post" action="([^"]+)" class="logout-form">\s*'
        r'<input type="hidden" name="csrf_token" value="([^"]+)">\s*'
        r'<button type="submit" class="sidebar-link sidebar-button">\s*'
        r'<span class="nav-icon">.*?</span>\s*<span>Déconnexion</span>',
        page,
        re.DOTALL,
    )

    response = test_client.post(
        logout_form.group(1), data={"csrf_token": logout_form.group(2)}
    )

    assert logout_form.group(1) == "/logout"
    assert response.headers["Location"] == "/login"
    with test_client.session_transaction() as session:
        assert dict(session) == {}
    assert test_client.get(url).headers["Location"] == "/login"


@pytest.mark.parametrize("level", [UserLevel.TEACHER, UserLevel.ADMIN])
@pytest.mark.parametrize(
    "url", ["/tableau-de-bord", *[url for url, _, _ in STUDENT_PAGES]]
)
def test_student_pages_are_forbidden_to_the_other_roles(
    client, rendered_pages, log_in, level, url
):
    log_in(client, level=level)

    response = client.get(url)

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert [name for name, _ in rendered_pages] == ["403.html"]


@pytest.mark.parametrize("level", [UserLevel.TEACHER, UserLevel.ADMIN])
def test_support_ticket_cannot_be_created_by_the_other_roles(
    client, log_in, database_file, level
):
    # le formulaire de l'espace étudiant est refusé avant toute écriture
    log_in(client, level=level)

    response = client.post("/assistance", data=with_csrf(client, SUPPORT_FORM))

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert read_rows(database_file, TICKET_ROWS) == []
    assert read_rows(database_file, MESSAGE_ROWS) == []


def test_anonymous_visitor_cannot_create_a_support_ticket(
    client, database_file
):
    response = client.post("/assistance", data=with_csrf(client, SUPPORT_FORM))

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == "/login"
    assert read_rows(database_file, TICKET_ROWS) == []


def test_student_creates_a_ticket_for_himself(
    client, log_in, database_file
):
    user_id = log_in(client, level=UserLevel.STUDENT)

    response = client.post("/assistance", data=with_csrf(client, SUPPORT_FORM))

    assert response.status_code == HTTPStatus.SEE_OTHER
    assert read_rows(database_file, TICKET_ROWS) == [
        (user_id, SUPPORT_FORM["subject"])
    ]
    assert read_rows(database_file, MESSAGE_ROWS) == [(user_id,)]


def test_student_cannot_create_a_ticket_in_the_name_of_someone_else(
    client, log_in, create_user, database_file
):
    victim_id = create_user(email="victime@epitech.eu")
    own_id = log_in(client, level=UserLevel.STUDENT)
    forged_form = {
        **SUPPORT_FORM,
        "user_id": victim_id,
        "author_id": victim_id,
    }

    client.post("/assistance", data=with_csrf(client, forged_form))

    assert read_rows(database_file, TICKET_ROWS) == [
        (own_id, SUPPORT_FORM["subject"])
    ]
    assert read_rows(database_file, MESSAGE_ROWS) == [(own_id,)]


def test_student_only_sees_his_own_tickets(
    app, client, rendered_pages, log_in
):
    log_in(client, level=UserLevel.STUDENT)
    other_student = app.test_client()
    log_in(other_student, level=UserLevel.STUDENT)
    client.post("/assistance", data=with_csrf(client, SUPPORT_FORM))
    other_student.post(
        "/assistance", data=with_csrf(other_student, OTHER_FORM)
    )

    assert listed_subjects(client, rendered_pages) == [SUPPORT_FORM["subject"]]
    assert listed_subjects(other_student, rendered_pages) == [OTHER_SUBJECT]


def test_student_whose_account_became_a_teacher_cannot_post_a_ticket(
    client, log_in, database_file
):
    # la session dit toujours « étudiant » : seule la base fait foi
    user_id = log_in(client, level=UserLevel.STUDENT)
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                "UPDATE users SET level = ? WHERE id = ?",
                (int(UserLevel.TEACHER), user_id),
            )

    response = client.post("/assistance", data=with_csrf(client, SUPPORT_FORM))

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert read_rows(database_file, TICKET_ROWS) == []


def test_student_whose_account_was_deleted_cannot_post_a_ticket(
    client, log_in, database_file
):
    user_id = log_in(client, level=UserLevel.STUDENT)
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute("DELETE FROM users WHERE id = ?", (user_id,))

    response = client.post("/assistance", data=with_csrf(client, SUPPORT_FORM))

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == "/login"
    assert read_rows(database_file, TICKET_ROWS) == []


def write_returning_id(database_file, query_name, parameters):
    with closing(get_connection(database_file)) as connection:
        with connection:
            cursor = connection.execute(load_query(query_name), parameters)
    return cursor.lastrowid


def create_course(database_file, title, group_id, published=True):
    # un cours à deux leçons, attribué à un groupe, publié ou en brouillon
    course_id = write_returning_id(
        database_file,
        "courses/insert_course",
        {"title": title, "description": f"Cours {title}", "category": "WEB"},
    )
    write_returning_id(
        database_file,
        "courses/update_course_publication",
        {"id": course_id, "is_published": int(published)},
    )
    write_returning_id(
        database_file,
        "courses/insert_group_course",
        {"group_id": group_id, "course_id": course_id, "available_at": None},
    )
    lesson_ids = []
    for position in (1, 2):
        lesson_id = write_returning_id(
            database_file,
            "lessons/insert_lesson",
            {
                "course_id": course_id,
                "title": f"Leçon {position}",
                "html_content": "<p>Contenu</p>",
                "kind": "normal",
                "unlock_threshold": None,
            },
        )
        write_returning_id(
            database_file,
            "steps/insert_course_step",
            {
                "course_id": course_id,
                "position": position,
                "lesson_id": lesson_id,
                "quiz_id": None,
            },
        )
        lesson_ids.append(lesson_id)
    return course_id, lesson_ids


def complete_lessons(database_file, user_id, lesson_ids):
    for lesson_id in lesson_ids:
        write_returning_id(
            database_file,
            "lessons/insert_lesson_completion",
            {"user_id": user_id, "lesson_id": lesson_id},
        )


@pytest.fixture
def scenario(client, log_in, database_file):
    # Un élève du groupe « Web A », avec deux cours publiés (A et C). Il ne
    # doit voir ni le brouillon de son groupe, ni le cours d'un autre groupe.
    student_id = log_in(client, level=UserLevel.STUDENT)
    group_a = write_returning_id(
        database_file, "groups/insert_group", {"name": "Web A"}
    )
    group_b = write_returning_id(
        database_file, "groups/insert_group", {"name": "Web B"}
    )
    write_returning_id(
        database_file,
        "users/update_user_group",
        {"id": student_id, "group_id": group_a},
    )
    course_a, lessons_a = create_course(database_file, "Cours A", group_a)
    course_c, _ = create_course(database_file, "Cours C", group_a)
    create_course(database_file, "Cours brouillon", group_a, published=False)
    create_course(database_file, "Cours B", group_b)
    return {
        "student": student_id,
        "course_a": course_a,
        "lessons_a": lessons_a,
        "course_c": course_c,
    }


def test_my_courses_list_only_the_published_courses_of_the_group(
    client, rendered_pages, scenario
):
    client.get("/mes-cours")

    courses = rendered_pages[-1][1]["cours"]
    assert [course["titre"] for course in courses] == ["Cours A", "Cours C"]
    first_course = courses[0]
    assert (
        first_course["total_lecons"],
        first_course["lecons_terminees"],
        first_course["progression"],
        first_course["etat"],
    ) == (2, 0, 0, "not_started")


def test_my_courses_state_label_distinguishes_not_started_from_in_progress(
    client, rendered_pages, scenario, database_file
):
    # Les cartes de deux cours à 0 % affichaient « En cours » comme un cours entamé : « etat » distingue un cours
    # jamais commencé, entamé et terminé, sans changer le calcul de la progression.
    client.get("/mes-cours")
    courses_by_title = {
        course["titre"]: course for course in rendered_pages[-1][1]["cours"]
    }
    assert courses_by_title["Cours A"]["etat"] == "not_started"
    assert courses_by_title["Cours C"]["etat"] == "not_started"

    complete_lessons(
        database_file, scenario["student"], scenario["lessons_a"][:1]
    )
    client.get("/mes-cours")
    courses_by_title = {
        course["titre"]: course for course in rendered_pages[-1][1]["cours"]
    }
    assert courses_by_title["Cours A"]["etat"] == "in_progress"
    assert courses_by_title["Cours C"]["etat"] == "not_started"


def test_my_courses_filter_and_badges_come_from_the_same_state_field(
    app, log_in, database_file
):
    # Un cours dans chacun des trois états, rendu réel : les quatre filtres existent et chaque carte porte,
    # dans data-status, l'état même que son badge affiche (le filtre et le badge ne peuvent plus se contredire).
    test_client = app.test_client()
    student_id = log_in(test_client, level=UserLevel.STUDENT)
    group_id = write_returning_id(
        database_file, "groups/insert_group", {"name": "Groupe"}
    )
    write_returning_id(
        database_file,
        "users/update_user_group",
        {"id": student_id, "group_id": group_id},
    )
    create_course(database_file, "Cours neuf", group_id)
    _, started_lessons = create_course(database_file, "Cours entamé", group_id)
    _, finished_lessons = create_course(database_file, "Cours fini", group_id)
    complete_lessons(database_file, student_id, started_lessons[:1])
    complete_lessons(database_file, student_id, finished_lessons)

    page = text_of(test_client.get("/mes-cours"))

    assert re.findall(
        r'<input type="radio" name="course-filter" value="([^"]+)"', page
    ) == ["all", "not_started", "in_progress", "completed"]
    cards = re.findall(
        r'data-status="([^"]+)".*?<h3 class="course-title">\s*<a[^>]*>([^<]+)</a>'
        r'.*?<span\s+class="badge"\s+data-variant="[a-z]+"\s*>\s*'
        r"(Non commencé|En cours|Terminé)\s*</span>",
        page,
        re.DOTALL,
    )
    assert {title: (status, badge) for status, title, badge in cards} == {
        "Cours neuf": ("not_started", "Non commencé"),
        "Cours entamé": ("in_progress", "En cours"),
        "Cours fini": ("completed", "Terminé"),
    }


def test_my_courses_tiles_get_a_distinct_stable_color_like_the_dashboard(
    client, rendered_pages, scenario
):
    client.get("/mes-cours")
    first_colors = {
        course["titre"]: course["couleur"]
        for course in rendered_pages[-1][1]["cours"]
    }

    client.get("/mes-cours")
    second_colors = {
        course["titre"]: course["couleur"]
        for course in rendered_pages[-1][1]["cours"]
    }

    assert first_colors["Cours A"] != first_colors["Cours C"]
    assert all(
        color in ("blue", "green", "orange", "purple", "gold")
        for color in first_colors.values()
    )
    assert second_colors == first_colors


def test_my_courses_label_and_action_button_match_the_real_course_state(
    app, log_in, database_file
):
    # Rendu réel (pas le gabarit espion de « rendered_pages ») : le libellé et le bouton changent ensemble à
    # chaque étape, sans jamais dire « En cours » pour un cours pas commencé ni « Reprendre » pour le terminer.
    test_client = app.test_client()
    student_id = log_in(test_client, level=UserLevel.STUDENT)
    group_id = write_returning_id(
        database_file, "groups/insert_group", {"name": "Groupe"}
    )
    write_returning_id(
        database_file,
        "users/update_user_group",
        {"id": student_id, "group_id": group_id},
    )
    course_id, lesson_ids = create_course(database_file, "Cours", group_id)

    page = text_of(test_client.get("/mes-cours"))
    assert re.search(r'data-variant="muted"\s*>\s*Non commencé', page)
    assert re.search(
        rf'<a\s+href="/lecons/{lesson_ids[0]}"\s+class="btn"\s*>\s*Commencer le cours',
        page,
    )

    complete_lessons(database_file, student_id, lesson_ids[:1])
    page = text_of(test_client.get("/mes-cours"))
    assert re.search(r'data-variant="warning"\s*>\s*En cours', page)
    assert re.search(
        rf'<a\s+href="/lecons/{lesson_ids[1]}"\s+class="btn"\s*>\s*Reprendre la leçon',
        page,
    )

    complete_lessons(database_file, student_id, lesson_ids[1:])
    page = text_of(test_client.get("/mes-cours"))
    assert re.search(r'data-variant="success"\s*>\s*Terminé', page)
    assert re.search(
        rf'<a\s+href="/cours/{course_id}"\s+class="btn"\s+data-variant="outline"\s*>\s*Revoir le cours',
        page,
    )


def finish_course_with_a_bonus_lesson(database_file, student_id, group_id, title):
    # Cours terminé à 100 % au QCM final : sa leçon bonus (seuil de 100 %) est débloquée ; une leçon spéciale n'a
    # pas de bloc dans le parcours, c'est donc la seule prochaine étape qui reste.
    course_id, lesson_ids = create_course(database_file, title, group_id)
    quiz_id = write_returning_id(
        database_file,
        "qcm/insert_quiz",
        {"course_id": course_id, "title": f"QCM final {title}", "pass_threshold": 50, "is_retakable": 1},
    )
    write_returning_id(
        database_file,
        "steps/insert_course_step",
        {"course_id": course_id, "position": 3, "lesson_id": None, "quiz_id": quiz_id},
    )
    bonus_id = write_returning_id(
        database_file,
        "lessons/insert_lesson",
        {"course_id": course_id, "title": f"Bonus {title}", "html_content": "<p>Bonus</p>",
         "kind": "bonus", "unlock_threshold": 100},
    )
    complete_lessons(database_file, student_id, lesson_ids)
    attempt_id = write_returning_id(
        database_file, "qcm/insert_attempt", {"user_id": student_id, "quiz_id": quiz_id}
    )
    with closing(get_connection(database_file)) as connection, connection:
        connection.execute(
            "UPDATE attempts SET submitted_at = CURRENT_TIMESTAMP, score_percent = 100, passed = 1,"
            " pass_threshold_at_submission = 50 WHERE id = ?",
            (attempt_id,),
        )
    return course_id, bonus_id


@pytest.fixture
def bonus_scenario(app, log_in, database_file):
    # Un élève dont le cours « Fini » est terminé (leçon bonus à lire), et un cours « Neuf » jamais commencé
    test_client = app.test_client()
    student_id = log_in(test_client, level=UserLevel.STUDENT)
    group_id = write_returning_id(database_file, "groups/insert_group", {"name": "Groupe"})
    write_returning_id(
        database_file, "users/update_user_group", {"id": student_id, "group_id": group_id}
    )
    finished_id, bonus_id = finish_course_with_a_bonus_lesson(database_file, student_id, group_id, "Fini")
    return {
        "client": test_client, "student_id": student_id, "group_id": group_id,
        "finished_id": finished_id, "bonus_id": bonus_id, "database": database_file,
    }


def resume_card_of(page):
    # la carte « Continue sur ta lancée » du tableau de bord, sans le reste de la page
    return re.search(r'<section class="card card-primary continue-card".*?</section>', page, re.DOTALL).group(0)


def test_my_courses_names_the_bonus_lesson_of_a_finished_course(bonus_scenario):
    client, database_file = bonus_scenario["client"], bonus_scenario["database"]
    finished_id, bonus_id = bonus_scenario["finished_id"], bonus_scenario["bonus_id"]

    page = text_of(client.get("/mes-cours"))

    assert re.search(r'data-variant="success"\s*>\s*Terminé', page)
    # facultative, donc en bouton discret ; jamais « Reprendre la leçon » pour un cours terminé
    assert re.search(
        rf'<a\s+href="/lecons/{bonus_id}"\s+class="btn"\s+data-variant="outline"\s*>\s*Voir la leçon bonus', page
    )
    assert "Reprendre la leçon" not in page

    complete_lessons(database_file, bonus_scenario["student_id"], [bonus_id])
    page = text_of(client.get("/mes-cours"))
    assert re.search(
        rf'<a\s+href="/cours/{finished_id}"\s+class="btn"\s+data-variant="outline"\s*>\s*Revoir le cours', page
    )
    assert "Voir la leçon bonus" not in page


def test_course_page_names_the_bonus_lesson_instead_of_resuming(bonus_scenario):
    client = bonus_scenario["client"]

    page = text_of(client.get(f"/cours/{bonus_scenario['finished_id']}"))

    assert re.search(
        rf'<a\s+class="btn"\s+data-variant="outline"\s+href="/lecons/{bonus_scenario["bonus_id"]}"\s*>\s*Voir la leçon bonus',
        page,
    )
    assert "Reprendre la leçon" not in page and "Commencer le cours" not in page


def test_dashboard_resumes_a_course_to_start_before_a_bonus_lesson(bonus_scenario):
    client, database_file = bonus_scenario["client"], bonus_scenario["database"]
    _, new_lessons = create_course(database_file, "Neuf", bonus_scenario["group_id"])

    page = text_of(client.get("/tableau-de-bord"))

    # la dernière leçon terminée est dans « Fini » : sa leçon bonus attend, le cours à commencer passe avant
    hero = resume_card_of(page)
    assert re.search(rf'href="/lecons/{new_lessons[0]}"[^>]*>\s*Commencer le cours', hero)
    assert "Voir la leçon bonus" not in hero
    # le bonus reste proposé sur la carte de son cours
    assert re.search(
        rf'<a\s+class="btn"\s+data-variant="outline"\s+href="/lecons/{bonus_scenario["bonus_id"]}"\s*>\s*Voir la leçon bonus', page
    )


def test_dashboard_resumes_another_started_course_before_a_bonus_lesson(bonus_scenario):
    client, database_file = bonus_scenario["client"], bonus_scenario["database"]
    _, started_lessons = create_course(database_file, "Entamé", bonus_scenario["group_id"])
    complete_lessons(database_file, bonus_scenario["student_id"], started_lessons[:1])
    # « Entamé » a été touché avant « Fini » : la dernière leçon terminée est dans le cours à bonus
    with closing(get_connection(database_file)) as connection, connection:
        connection.execute(
            "UPDATE lesson_completions SET completed_at = '2026-01-01 08:00:00' WHERE lesson_id = ?",
            (started_lessons[0],),
        )
        connection.execute(
            "UPDATE lesson_completions SET completed_at = '2026-02-01 08:00:00' WHERE lesson_id <> ?",
            (started_lessons[0],),
        )

    hero = resume_card_of(text_of(client.get("/tableau-de-bord")))

    assert re.search(rf'href="/lecons/{started_lessons[1]}"[^>]*>\s*Reprendre la leçon', hero)
    assert "Voir la leçon bonus" not in hero and "Commencer le cours" not in hero


def test_dashboard_offers_the_bonus_lesson_when_nothing_else_is_left_then_a_review(bonus_scenario):
    client, database_file = bonus_scenario["client"], bonus_scenario["database"]
    finished_id, bonus_id = bonus_scenario["finished_id"], bonus_scenario["bonus_id"]

    page = text_of(client.get("/tableau-de-bord"))
    assert re.search(rf'href="/lecons/{bonus_id}"[^>]*>\s*Voir la leçon bonus', resume_card_of(page))

    complete_lessons(database_file, bonus_scenario["student_id"], [bonus_id])
    page = text_of(client.get("/tableau-de-bord"))
    assert "Découvrir mes cours" in resume_card_of(page)
    # un cours terminé sans étape restante se revoit sur sa page, pas sur la liste de tous les cours
    assert re.search(
        rf'<a\s+class="btn"\s+data-variant="outline"\s+href="/cours/{finished_id}"\s*>\s*Revoir le cours', page
    )
    assert "Voir le parcours" not in page


def test_my_courses_links_only_to_open_lessons_and_resumes_the_next_one(
    client, rendered_pages, scenario, database_file
):
    client.get("/mes-cours")
    [course] = [
        course
        for course in rendered_pages[-1][1]["cours"]
        if course["id"] == scenario["course_a"]
    ]
    assert [
        (lesson["titre"], lesson["is_open"], lesson["url"])
        for lesson in course["lecons"]
    ] == [
        (
            "Leçon 1",
            True,
            f"/lecons/{scenario['lessons_a'][0]}",
        ),
        ("Leçon 2", False, None),
    ]
    assert course["url_reprise"] == course["lecons"][0]["url"]

    complete_lessons(
        database_file, scenario["student"], scenario["lessons_a"][:1]
    )
    client.get("/mes-cours")
    [course] = [
        course
        for course in rendered_pages[-1][1]["cours"]
        if course["id"] == scenario["course_a"]
    ]
    assert [
        (lesson["titre"], lesson["is_completed"], lesson["is_open"])
        for lesson in course["lecons"]
    ] == [("Leçon 1", True, True), ("Leçon 2", False, True)]
    assert course["url_reprise"] == f"/lecons/{scenario['lessons_a'][1]}"


def test_my_courses_renders_lessons_and_intermediate_quizzes_in_block_order(
    app, quiz_class, rendered_pages, database_file
):
    with closing(get_connection(database_file)) as connection, connection:
        connection.execute(
            "UPDATE course_steps SET position = position + 10 "
            "WHERE course_id = (SELECT course_id FROM lessons WHERE id = ?)",
            (quiz_class["lessons"][0],),
        )
        for position, block_id, block_type in (
            (1, quiz_class["lessons"][0], "lesson"),
            (2, quiz_class["quiz"], "quiz"),
            (3, quiz_class["lessons"][1], "lesson"),
            (4, quiz_class["final_quiz"], "quiz"),
        ):
            if block_type == "lesson":
                query = (
                    "UPDATE course_steps SET position = ? WHERE lesson_id = ?"
                )
            else:
                query = "UPDATE course_steps SET position = ? WHERE quiz_id = ?"
            connection.execute(query, (position, block_id))

    quiz_class["student"].get("/mes-cours")
    [course] = [
        course
        for course in rendered_pages[-1][1]["cours"]
        if course["titre"] == "Cours A"
    ]

    assert [
        (step["type"], step["position"], step["title"])
        for step in course["parcours"]
    ] == [
        ("lesson", 1, "Leçon 1"),
        ("quiz", 2, "QCM <i>boucles</i>"),
        ("lesson", 3, "Leçon 2"),
        ("quiz", 4, "QCM final"),
    ]
    with app.test_request_context("/mes-cours"):
        page = app.jinja_env.get_template("mes_cours.html").render(
            **rendered_pages[-1][1]
        )
    assert page.index("Leçon 1") < page.index("QCM &lt;i&gt;boucles&lt;/i&gt;")
    assert page.index("QCM &lt;i&gt;boucles&lt;/i&gt;") < page.index("Leçon 2")
    assert page.count('class="course-path-step') == 4


def test_dashboard_shows_the_progress_and_the_last_lesson(
    client, rendered_pages, scenario, database_file
):
    complete_lessons(
        database_file, scenario["student"], scenario["lessons_a"][:1]
    )

    client.get("/tableau-de-bord")

    context = rendered_pages[-1][1]
    assert [
        (course["titre"], course["progression"])
        for course in context["cours"]
    ] == [("Cours A", 50), ("Cours C", 0)]
    assert (
        context["dernier_cours"],
        context["derniere_lecon"],
        context["lecons_terminees"],
        context["total_lecons"],
    ) == ("Cours A", "Leçon 1", 1, 2)
    assert context["prochaine_etape"] == {
        "titre": "Leçon 2",
        "cours": "Cours A",
        "type": "lesson",
        "genre": "bloc",
        "url": f"/lecons/{scenario['lessons_a'][1]}",
    }
    assert context["activites"] == [
        {"icone": "circle-check", "texte": "Leçon terminée : Leçon 1 — Cours A"}
    ]


def test_dashboard_course_tiles_get_a_distinct_stable_color(
    client, rendered_pages, scenario
):
    # Chaque cours garde toujours la même couleur de pastille (workspace.css, --tile-*) : elle aide à le
    # reconnaître d'un coup d'œil d'une page à l'autre ; deux cours ne doivent donc pas se confondre.
    client.get("/tableau-de-bord")
    first_colors = {
        course["titre"]: course["couleur"]
        for course in rendered_pages[-1][1]["cours"]
    }

    client.get("/tableau-de-bord")
    second_colors = {
        course["titre"]: course["couleur"]
        for course in rendered_pages[-1][1]["cours"]
    }

    assert first_colors["Cours A"] != first_colors["Cours C"]
    assert all(
        color in ("blue", "green", "orange", "purple", "gold")
        for color in first_colors.values()
    )
    assert second_colors == first_colors


def test_dashboard_resume_card_never_mixes_two_courses(
    client, rendered_pages, scenario, database_file
):
    # Cours A terminé : la carte passe au cours C, avec son propre avancement,
    # sans garder la dernière leçon ni le pourcentage du cours A
    complete_lessons(database_file, scenario["student"], scenario["lessons_a"])

    client.get("/tableau-de-bord")

    context = rendered_pages[-1][1]
    assert context["prochaine_etape"]["cours"] == "Cours C"
    assert (
        context["dernier_cours"],
        context["derniere_lecon"],
        context["lecons_terminees"],
    ) == ("Cours C", None, 0)


def test_locked_lesson_is_not_displayed(student_client, scenario):
    response = student_client.get(f"/lecons/{scenario['lessons_a'][1]}")

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_open_lesson_displays_its_sanitized_content(
    student_client, rendered_pages, scenario, database_file
):
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                load_query("lessons/update_lesson"),
                {
                    "id": scenario["lessons_a"][0],
                    "title": "Leçon 1",
                    "html_content": "<h1>Contenu sûr</h1><script>alert(1)</script>",
                },
            )

    response = student_client.get(f"/lecons/{scenario['lessons_a'][0]}")

    assert response.status_code == HTTPStatus.OK
    assert rendered_pages[-1][0] == "lecon.html"
    assert rendered_pages[-1][1]["page"].html == "<h1>Contenu sûr</h1>"


def test_lesson_summary_flags_the_next_step_even_when_reading_another_one(
    reading_class, database_file
):
    # En relisant une leçon déjà validée (le sommaire le permet), la prochaine étape recommandée doit quand
    # même ressortir dans le sommaire, sur la bonne leçon : sinon l'élève ne sait plus laquelle faire ensuite.
    student = reading_class["student"]
    first, second = reading_class["lessons"]
    complete_from_page(student, first)

    page = text_of(student.get(f"/lecons/{first}"))

    first_item = re.search(
        r'<li class="[^"]*">\s*<span class="course-step-number"[^>]*>1</span>.*?</li>',
        page,
        re.DOTALL,
    )
    second_item = re.search(
        r'<li class="[^"]*">\s*<span class="course-step-number"[^>]*>2</span>.*?</li>',
        page,
        re.DOTALL,
    )
    assert first_item is not None and second_item is not None
    assert "Prochaine étape" not in first_item.group(0)
    assert "Prochaine étape" in second_item.group(0)
    assert f'href="/lecons/{second}"' in second_item.group(0)


def test_student_can_complete_an_open_lesson_and_see_the_next_one(
    student_client, rendered_pages, scenario
):
    lesson_id = scenario["lessons_a"][0]
    student_client.get(f"/lecons/{lesson_id}")
    with student_client.session_transaction() as student_session:
        csrf_token = student_session[SESSION_CSRF_TOKEN_KEY]

    response = student_client.post(
        f"/lecons/{lesson_id}/terminer",
        data={"csrf_token": csrf_token},
    )

    assert response.status_code == HTTPStatus.SEE_OTHER
    student_client.get("/tableau-de-bord")
    assert rendered_pages[-1][1]["prochaine_etape"]["titre"] == "Leçon 2"


def test_progress_page_shows_the_global_progress_of_the_student(
    client, rendered_pages, scenario, database_file
):
    complete_lessons(
        database_file, scenario["student"], scenario["lessons_a"][:1]
    )

    client.get("/progression")

    context = rendered_pages[-1][1]
    # 1 bloc fait sur les 4 blocs des deux cours accessibles
    assert context["progression_globale"] == 25
    assert [
        (course["titre"], course["progression"], course["certificat_obtenu"])
        for course in context["cours"]
    ] == [("Cours A", 50, False), ("Cours C", 0, False)]


def test_certificates_page_separates_earned_and_locked_courses(
    client, rendered_pages, scenario, database_file
):
    complete_lessons(
        database_file, scenario["student"], scenario["lessons_a"]
    )
    # un cours sans QCM final ne délivre pas de certificat (voir
    # `services/certificates.py`) : celui-ci est inséré directement, le test
    # ne porte que sur le classement des pages
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                "INSERT INTO certificates (user_id, course_id) VALUES (?, ?)",
                (scenario["student"], scenario["course_a"]),
            )

    client.get("/certificats")

    context = rendered_pages[-1][1]
    assert [course["titre"] for course in context["certificats"]] == [
        "Cours A"
    ]
    assert [course["titre"] for course in context["cours_a_debloquer"]] == [
        "Cours C"
    ]
    assert (
        context["nombre_certificats"],
        context["nombre_a_debloquer"],
        context["nombre_parcours"],
    ) == (1, 1, 2)


def test_notifications_page_lists_only_the_notifications_of_the_student(
    client, rendered_pages, log_in, create_user, database_file
):
    student_id = log_in(client, level=UserLevel.STUDENT)
    other_id = create_user(email="autre.eleve@epitech.eu")
    for user_id, title in (
        (student_id, "Réponse à votre ticket"),
        (other_id, "Notification d'un autre élève"),
    ):
        write_returning_id(
            database_file,
            "notifications/insert_notification",
            {
                "user_id": user_id,
                "type": "ticket_reply",
                "title": title,
                "message": "Message",
            },
        )

    client.get("/notifications")

    notifications = rendered_pages[-1][1]["notifications"]
    assert [item["titre"] for item in notifications] == [
        "Réponse à votre ticket"
    ]
    assert notifications[0]["lue"] is False


def test_notification_date_is_shown_in_paris_time_like_the_admin_pages(
    app, log_in, database_file
):
    client = app.test_client()
    student_id = log_in(client, level=UserLevel.STUDENT)
    notification_id = write_returning_id(
        database_file,
        "notifications/insert_notification",
        {
            "user_id": student_id,
            "type": "ticket_reply",
            "title": "Nouvelle réponse",
            "message": "Votre ticket a reçu une réponse.",
        },
    )
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                "UPDATE notifications SET created_at = ? WHERE id = ?",
                ("2026-12-10 09:05:00", notification_id),
            )

    page = client.get("/notifications").get_data(as_text=True)

    assert '<span class="notification-date">10/12/2026 à 10:05</span>' in page
    assert "2026-12-10" not in page


def test_notification_badge_and_mark_as_read_follow_database_state(
    app, log_in, database_file
):
    client = app.test_client()
    student_id = log_in(client, level=UserLevel.STUDENT)
    notification_id = write_returning_id(
        database_file,
        "notifications/insert_notification",
        {
            "user_id": student_id,
            "type": "ticket_reply",
            "title": "Nouvelle réponse",
            "message": "Votre ticket a reçu une réponse.",
        },
    )

    page = client.get("/notifications").get_data(as_text=True)
    assert "icon-bell" in page
    assert 'aria-label="1 notification(s) non lue(s)"' in page
    assert "Marquer comme lue" in page

    response = client.post(
        f"/notifications/{notification_id}/lue",
        data=with_csrf(client, {}),
    )

    assert response.status_code == HTTPStatus.SEE_OTHER
    page = client.get("/notifications").get_data(as_text=True)
    assert "Marquer comme lue" not in page
    assert 'class="notification-badge"' not in page


# Passage d'un QCM (SCRUM-16)
@pytest.fixture
def quiz_class(app, log_in, database_file):
    # « Cours A » : leçons 1 et 2, puis un QCM (Q1 choix unique, Q2 choix
    # multiples), puis un QCM final verrouillé. Deux élèves du groupe, dont
    # les clients rendent les vrais gabarits.
    student = app.test_client()
    classmate = app.test_client()
    student_id = log_in(student, level=UserLevel.STUDENT)
    classmate_id = log_in(classmate, level=UserLevel.STUDENT)
    group_id = write_returning_id(
        database_file, "groups/insert_group", {"name": "Web A"}
    )
    for user_id in (student_id, classmate_id):
        write_returning_id(
            database_file,
            "users/update_user_group",
            {"id": user_id, "group_id": group_id},
        )
    course_id, lesson_ids = create_course(database_file, "Cours A", group_id)
    quiz_ids = [
        write_returning_id(
            database_file,
            "qcm/insert_quiz",
            {
                "course_id": course_id,
                "title": title,
                "pass_threshold": 50,
                "is_retakable": 1,
            },
        )
        for title in ("QCM <i>boucles</i>", "QCM final")
    ]
    for position, quiz_id in enumerate(quiz_ids, start=3):
        write_returning_id(
            database_file,
            "steps/insert_course_step",
            {
                "course_id": course_id,
                "position": position,
                "lesson_id": None,
                "quiz_id": quiz_id,
            },
        )
    questions = [
        add_quiz_question(
            database_file,
            quiz_ids[0],
            1,
            {"Juste <b>A</b>": 1, "Faux B": 0},
        ),
        add_quiz_question(
            database_file,
            quiz_ids[0],
            2,
            {"M1": 1, "M2": 1, "M3": 0},
            is_multiple=1,
        ),
    ]
    add_quiz_question(database_file, quiz_ids[1], 1, {"F": 1})
    return {
        "student": student,
        "classmate": classmate,
        "student_id": student_id,
        "classmate_id": classmate_id,
        "lessons": lesson_ids,
        "quiz": quiz_ids[0],
        "final_quiz": quiz_ids[1],
        "questions": questions,
        "database": database_file,
    }


@pytest.fixture
def open_quiz_class(quiz_class, database_file):
    for user_key in ("student_id", "classmate_id"):
        complete_lessons(
            database_file, quiz_class[user_key], quiz_class["lessons"]
        )
    return quiz_class


def add_quiz_question(
    database_file, quiz_id, position, answers, is_multiple=0
):
    question_id = write_returning_id(
        database_file,
        "qcm/insert_question",
        {
            "quiz_id": quiz_id,
            "position": position,
            "text": f"Que vaut <script>q{position}</script> ?",
            "code_snippet": (
                "for i in range(2):\n    print('<i>')"
                if position == 1
                else None
            ),
            "is_multiple": is_multiple,
            "lesson_id": None,
        },
    )
    option_ids = {
        label: write_returning_id(
            database_file,
            "qcm/insert_option",
            {
                "question_id": question_id,
                "position": option_position,
                "text": label,
                "is_correct": is_correct,
            },
        )
        for option_position, (label, is_correct) in enumerate(
            answers.items(), start=1
        )
    }
    return {"id": question_id, "options": option_ids}


def quiz_csrf_token(test_client, quiz_id):
    test_client.get(f"/qcm/{quiz_id}")
    with test_client.session_transaction() as session:
        return session[SESSION_CSRF_TOKEN_KEY]


def start_quiz(test_client, quiz_id):
    response = test_client.post(
        f"/qcm/{quiz_id}",
        data={"csrf_token": quiz_csrf_token(test_client, quiz_id)},
    )
    assert response.status_code == HTTPStatus.SEE_OTHER
    return response


def attempt_in_progress(database_file, user_id, quiz_id):
    with closing(get_connection(database_file)) as connection:
        row = connection.execute(
            load_query("qcm/get_attempt_in_progress_by_quiz_and_user"),
            {"quiz_id": quiz_id, "user_id": user_id},
        ).fetchone()
    return row["id"] if row else None


def answer_question(
    test_client, quiz_class, position, labels, action, **extra
):
    question = quiz_class["questions"][position - 1]
    form = {
        "csrf_token": quiz_csrf_token(test_client, quiz_class["quiz"]),
        "attempt_id": str(
            extra.pop("attempt_id", None)
            or attempt_of(test_client, quiz_class)
        ),
        "option_id": [str(question["options"][label]) for label in labels],
        "action": action,
        **extra,
    }
    return test_client.post(
        f"/qcm/{quiz_class['quiz']}/questions/{position}", data=form
    )


def attempt_of(test_client, quiz_class):
    user_key = (
        "student_id"
        if test_client is quiz_class["student"]
        else "classmate_id"
    )
    return attempt_in_progress(
        quiz_class["database"], quiz_class[user_key], quiz_class["quiz"]
    )


def submit_quiz(test_client, quiz_class, **extra):
    form = {
        "csrf_token": quiz_csrf_token(test_client, quiz_class["quiz"]),
        "attempt_id": str(attempt_of(test_client, quiz_class)),
        **extra,
    }
    return test_client.post(f"/qcm/{quiz_class['quiz']}/terminer", data=form)


def text_of(response):
    return response.get_data(as_text=True)


def test_my_courses_lists_each_quiz_locked_until_its_block_opens(
    quiz_class, database_file
):
    page = text_of(quiz_class["student"].get("/mes-cours"))

    # aucun lien vers un QCM verrouillé
    assert 'href="/qcm/' not in page
    assert page.count('quiz-status-locked"') == 2
    assert "QCM &lt;i&gt;boucles&lt;/i&gt;" in page

    complete_lessons(
        database_file, quiz_class["student_id"], quiz_class["lessons"]
    )
    page = text_of(quiz_class["student"].get("/mes-cours"))

    assert f'href="/qcm/{quiz_class["quiz"]}"' in page
    assert f'href="/qcm/{quiz_class["final_quiz"]}"' not in page
    assert "Non commencé" in page


def test_my_courses_context_gives_the_quizzes_of_each_course(
    client, rendered_pages, scenario
):
    client.get("/mes-cours")

    assert [course["qcm"] for course in rendered_pages[-1][1]["cours"]] == [
        [],
        [],
    ]


@pytest.mark.parametrize(
    "url",
    ["/qcm/{final}", "/qcm/{final}/questions/1", "/qcm/{final}/terminer"],
)
def test_direct_url_of_a_locked_quiz_is_not_found(open_quiz_class, url):
    response = open_quiz_class["student"].get(
        url.format(final=open_quiz_class["final_quiz"])
    )

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_start_of_a_locked_quiz_is_not_found_and_creates_nothing(
    quiz_class, database_file
):
    student = quiz_class["student"]
    student.get("/mes-cours")
    with student.session_transaction() as session:
        session[SESSION_CSRF_TOKEN_KEY] = "jeton"

    response = student.post(
        f"/qcm/{quiz_class['quiz']}", data={"csrf_token": "jeton"}
    )

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert read_rows(database_file, "SELECT COUNT(*) FROM attempts") == [(0,)]


def test_whole_quiz_journey_with_navigation_and_result(
    open_quiz_class, database_file
):
    student = open_quiz_class["student"]
    quiz_id = open_quiz_class["quiz"]

    overview = text_of(student.get(f"/qcm/{quiz_id}"))
    assert "Commencer le QCM" in overview
    assert "Seuil de réussite" in overview and "50 %" in overview
    assert "Sans limite de temps" in overview

    response = start_quiz(student, quiz_id)
    assert response.headers["Location"] == f"/qcm/{quiz_id}/questions/1"
    first = student.get(f"/qcm/{quiz_id}/questions/1")
    assert first.headers["Cache-Control"] == "no-store"
    first_page = text_of(first)
    assert "Question 1 / 2" in first_page
    assert 'type="radio"' in first_page
    assert '<pre class="quiz-code"><code>for i in range(2):' in first_page
    assert "print(&#39;&lt;i&gt;&#39;)" in first_page
    assert "Que vaut &lt;script&gt;q1&lt;/script&gt; ?" in first_page

    response = answer_question(
        student, open_quiz_class, 1, ["Juste <b>A</b>"], "next"
    )
    assert response.status_code == HTTPStatus.SEE_OTHER
    assert response.headers["Location"] == f"/qcm/{quiz_id}/questions/2"
    second_page = text_of(student.get(response.headers["Location"]))
    assert 'type="checkbox"' in second_page

    response = answer_question(student, open_quiz_class, 2, ["M1"], "previous")
    assert response.headers["Location"] == f"/qcm/{quiz_id}/questions/1"
    # le choix fait avant d'avancer est toujours coché au retour
    first_page = text_of(student.get(response.headers["Location"]))
    checked = re.findall(r'value="(\d+)"\s+checked', first_page)
    assert checked == [
        str(open_quiz_class["questions"][0]["options"]["Juste <b>A</b>"])
    ]

    response = answer_question(
        student, open_quiz_class, 2, ["M1", "M2"], "finish"
    )
    assert response.headers["Location"] == f"/qcm/{quiz_id}/terminer"
    recap = text_of(student.get(response.headers["Location"]))
    assert "Vous avez répondu à toutes les questions." in recap

    response = submit_quiz(student, open_quiz_class)
    assert response.status_code == HTTPStatus.SEE_OTHER
    result = student.get(response.headers["Location"])
    assert result.headers["Cache-Control"] == "no-store"
    result_page = text_of(result)
    assert "Votre score : 100 %" in result_page
    assert "Réussi" in result_page
    assert "Bravo, vous avez réussi ce test !" in result_page
    assert "Seuil de réussite" in result_page
    assert "2 / 2" in result_page
    assert result_page.count("Bonne réponse") == 3
    assert result_page.count("Votre réponse") == 3
    assert "Juste &lt;b&gt;A&lt;/b&gt;" in result_page
    # le code de la question reste lisible dans la correction
    assert "print(&#39;&lt;i&gt;&#39;)" in result_page


def test_failed_quiz_result_has_no_success_message_and_keeps_objective_result(
    open_quiz_class,
):
    student = open_quiz_class["student"]
    quiz_id = open_quiz_class["quiz"]
    start_quiz(student, quiz_id)
    answer_question(student, open_quiz_class, 1, ["Faux B"], "next")
    answer_question(student, open_quiz_class, 2, ["M3"], "finish")
    response = submit_quiz(student, open_quiz_class)

    result_page = text_of(student.get(response.headers["Location"]))

    assert "Votre score : 0 %" in result_page
    assert "Échoué" in result_page
    assert "Seuil de réussite" in result_page
    assert "Questions réussies" in result_page
    assert "Bravo, vous avez réussi ce test !" not in result_page


def test_recap_lists_the_unanswered_questions(open_quiz_class):
    student = open_quiz_class["student"]
    start_quiz(student, open_quiz_class["quiz"])
    answer_question(student, open_quiz_class, 2, ["M3"], "finish")

    recap = text_of(student.get(f"/qcm/{open_quiz_class['quiz']}/terminer"))

    assert "Questions sans réponse" in recap
    assert f'href="/qcm/{open_quiz_class["quiz"]}/questions/1"' in recap


def first_submit_button(page):
    # le premier bouton d'envoi du formulaire de la question est celui
    # qu'active la touche Entrée dans un choix
    form = page.split("quiz-card", 1)[1]
    return re.search(r'<button type="submit"[^>]*>', form).group(0)


def test_enter_in_a_choice_goes_forward_and_the_last_question_finishes(
    open_quiz_class,
):
    student = open_quiz_class["student"]
    quiz_id = open_quiz_class["quiz"]
    start_quiz(student, quiz_id)

    first_page = text_of(student.get(f"/qcm/{quiz_id}/questions/1"))
    last_page = text_of(student.get(f"/qcm/{quiz_id}/questions/2"))

    # sur la première question, le bouton par défaut avance ; sur la dernière,
    # il ouvre le récapitulatif ; jamais « Précédent »
    assert 'value="next"' in first_submit_button(first_page)
    assert 'value="finish"' in first_submit_button(last_page)
    assert "Question suivante" in first_page
    assert "Précédent" not in first_page
    assert "Question suivante" not in last_page
    assert "Précédent" in last_page


def test_quiz_pages_explain_that_finishing_opens_a_recap_first(
    open_quiz_class,
):
    student = open_quiz_class["student"]
    quiz_id = open_quiz_class["quiz"]
    start_quiz(student, quiz_id)

    first_page = text_of(student.get(f"/qcm/{quiz_id}/questions/1"))
    last_page = text_of(student.get(f"/qcm/{quiz_id}/questions/2"))

    # « Terminer le QCM » est proposé dès la première question, avec sa conséquence
    assert first_page.count('value="finish"') == 1
    assert last_page.count('value="finish"') == 2
    for page in (first_page, last_page):
        assert "rien n'est soumis sans votre confirmation" in page
    assert "Dernière question." in last_page
    assert "Dernière question." not in first_page


def test_recap_counts_answers_and_states_what_submitting_does(
    open_quiz_class,
):
    student = open_quiz_class["student"]
    quiz_id = open_quiz_class["quiz"]
    start_quiz(student, quiz_id)
    answer_question(student, open_quiz_class, 2, ["M3"], "finish")

    recap = text_of(student.get(f"/qcm/{quiz_id}/terminer"))
    flat = " ".join(unescape(recap).split())

    assert "1 question(s) répondue(s) sur 2" in flat
    assert re.search(r"Répondues</dt>\s*<dd>1</dd>", recap)
    assert re.search(r"Sans réponse</dt>\s*<dd>1</dd>", recap)
    assert "1 question sans réponse compte comme fausse." in flat
    assert "Le seuil de réussite est de 50 %." in flat
    assert "Vous pourrez repasser ce QCM" in flat
    assert "Répondre aux questions manquantes" in flat
    assert 'aria-describedby="quiz-consequences"' in recap
    assert "Soumettre le QCM" in recap


def test_recap_of_a_fully_answered_not_retakable_quiz_warns_it_is_final(
    open_quiz_class, database_file
):
    write_returning_id(
        database_file,
        "qcm/update_quiz_retakable",
        {"id": open_quiz_class["quiz"], "is_retakable": 0},
    )
    student = open_quiz_class["student"]
    start_quiz(student, open_quiz_class["quiz"])
    answer_question(student, open_quiz_class, 1, ["Faux B"], "next")
    answer_question(student, open_quiz_class, 2, ["M3"], "finish")

    recap = " ".join(
        unescape(
            text_of(student.get(f"/qcm/{open_quiz_class['quiz']}/terminer"))
        ).split()
    )

    assert "Vous avez répondu à toutes les questions." in recap
    assert "sans réponse compte" not in recap
    assert "Ce QCM n'est pas repassable : cette note sera définitive." in recap
    assert "Revoir mes réponses" in recap


def test_pages_before_submission_never_contain_the_correct_answers(
    open_quiz_class,
):
    student = open_quiz_class["student"]
    quiz_id = open_quiz_class["quiz"]
    start_quiz(student, quiz_id)
    pages = [
        text_of(student.get(url))
        for url in (
            f"/qcm/{quiz_id}",
            f"/qcm/{quiz_id}/questions/1",
            f"/qcm/{quiz_id}/questions/2",
            f"/qcm/{quiz_id}/terminer",
            "/mes-cours",
        )
    ]

    for page in pages:
        assert "is_correct" not in page
        assert "Bonne réponse" not in page
        assert "is-correct" not in page
    # chaque choix est écrit de la même façon, bon ou mauvais
    option_inputs = re.findall(
        r"<input[^>]*name=\"option_id\"[^>]*>", pages[1]
    )
    assert len(option_inputs) == 2
    assert len({re.sub(r'value="\d+"', "", tag) for tag in option_inputs}) == 1


@pytest.mark.parametrize(
    "url_template",
    ["/qcm/{quiz}", "/qcm/{quiz}/questions/1", "/qcm/{quiz}/terminer"],
)
@pytest.mark.parametrize("csrf_token", [None, "faux"])
def test_quiz_forms_without_a_valid_csrf_token_are_refused(
    open_quiz_class, database_file, url_template, csrf_token
):
    student = open_quiz_class["student"]
    quiz_csrf_token(student, open_quiz_class["quiz"])
    form = {
        "attempt_id": "1",
        "action": "next",
        **({} if csrf_token is None else {"csrf_token": csrf_token}),
    }

    response = student.post(
        url_template.format(quiz=open_quiz_class["quiz"]), data=form
    )

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert messages.QUIZ_ATTEMPT_CSRF_ERROR.split(":")[0] in text_of(response)
    assert read_rows(database_file, "SELECT COUNT(*) FROM attempts") == [(0,)]


def test_score_sent_by_the_browser_is_ignored(open_quiz_class, database_file):
    student = open_quiz_class["student"]
    start_quiz(student, open_quiz_class["quiz"])
    answer_question(student, open_quiz_class, 1, ["Faux B"], "finish")

    submit_quiz(
        student,
        open_quiz_class,
        score_percent="100",
        passed="1",
        pass_threshold_at_submission="0",
    )

    assert read_rows(
        database_file, "SELECT score_percent, passed FROM attempts"
    ) == [(0.0, 0)]


def test_double_submission_leads_to_the_same_result(
    open_quiz_class, database_file
):
    student = open_quiz_class["student"]
    start_quiz(student, open_quiz_class["quiz"])
    attempt_id = attempt_of(student, open_quiz_class)
    form = {
        "csrf_token": quiz_csrf_token(student, open_quiz_class["quiz"]),
        "attempt_id": str(attempt_id),
    }
    url = f"/qcm/{open_quiz_class['quiz']}/terminer"

    first = student.post(url, data=form)
    second = student.post(url, data=form)

    assert first.headers["Location"] == second.headers["Location"]
    assert first.headers["Location"] == f"/qcm/tentatives/{attempt_id}"
    assert read_rows(
        database_file,
        "SELECT COUNT(*) FROM attempts WHERE submitted_at IS NOT NULL",
    ) == [(1,)]


def test_answer_from_an_old_tab_after_submission_is_refused(
    open_quiz_class, database_file
):
    student = open_quiz_class["student"]
    start_quiz(student, open_quiz_class["quiz"])
    attempt_id = attempt_of(student, open_quiz_class)
    submit_quiz(student, open_quiz_class)

    response = answer_question(
        student,
        open_quiz_class,
        1,
        ["Juste <b>A</b>"],
        "next",
        attempt_id=attempt_id,
    )

    assert response.status_code == HTTPStatus.CONFLICT
    assert "déjà été soumise" in text_of(response)
    assert read_rows(
        database_file, "SELECT COUNT(*) FROM attempt_answers"
    ) == [(0,)]


def test_question_page_after_submission_goes_back_to_the_quiz(open_quiz_class):
    student = open_quiz_class["student"]
    start_quiz(student, open_quiz_class["quiz"])
    submit_quiz(student, open_quiz_class)

    response = student.get(f"/qcm/{open_quiz_class['quiz']}/questions/1")

    assert response.status_code == HTTPStatus.SEE_OTHER
    assert response.headers["Location"] == f"/qcm/{open_quiz_class['quiz']}"


@pytest.mark.parametrize(
    ("labels", "action"),
    [
        (["Juste <b>A</b>", "Faux B"], "next"),
        (["Juste <b>A</b>"], "fly"),
        ([], "previous"),
    ],
)
def test_invalid_answer_or_navigation_is_refused_without_writing(
    open_quiz_class, database_file, labels, action
):
    student = open_quiz_class["student"]
    start_quiz(student, open_quiz_class["quiz"])

    response = answer_question(student, open_quiz_class, 1, labels, action)

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert "Réponse refusée" in text_of(response)
    assert read_rows(
        database_file, "SELECT COUNT(*) FROM attempt_answers"
    ) == [(0,)]


def test_option_of_another_question_is_refused(open_quiz_class, database_file):
    student = open_quiz_class["student"]
    start_quiz(student, open_quiz_class["quiz"])
    foreign_option = open_quiz_class["questions"][1]["options"]["M1"]

    response = student.post(
        f"/qcm/{open_quiz_class['quiz']}/questions/1",
        data={
            "csrf_token": quiz_csrf_token(student, open_quiz_class["quiz"]),
            "attempt_id": str(attempt_of(student, open_quiz_class)),
            "option_id": str(foreign_option),
            "action": "next",
        },
    )

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert read_rows(
        database_file, "SELECT COUNT(*) FROM attempt_answers"
    ) == [(0,)]


def test_result_of_another_student_is_not_found(open_quiz_class):
    student = open_quiz_class["student"]
    start_quiz(student, open_quiz_class["quiz"])
    attempt_id = attempt_of(student, open_quiz_class)
    submit_quiz(student, open_quiz_class)

    response = open_quiz_class["classmate"].get(
        f"/qcm/tentatives/{attempt_id}"
    )

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert "Bonne réponse" not in text_of(response)


def test_attempt_of_another_student_cannot_be_submitted(
    open_quiz_class, database_file
):
    classmate = open_quiz_class["classmate"]
    start_quiz(classmate, open_quiz_class["quiz"])
    attempt_id = attempt_of(classmate, open_quiz_class)
    student = open_quiz_class["student"]

    response = student.post(
        f"/qcm/{open_quiz_class['quiz']}/terminer",
        data={
            "csrf_token": quiz_csrf_token(student, open_quiz_class["quiz"]),
            "attempt_id": str(attempt_id),
        },
    )

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert read_rows(
        database_file,
        "SELECT COUNT(*) FROM attempts WHERE submitted_at IS NOT NULL",
    ) == [(0,)]


@pytest.mark.parametrize("level", [UserLevel.TEACHER, UserLevel.ADMIN])
def test_other_roles_cannot_open_a_quiz_or_a_result(
    app, log_in, open_quiz_class, level
):
    student = open_quiz_class["student"]
    start_quiz(student, open_quiz_class["quiz"])
    attempt_id = attempt_of(student, open_quiz_class)
    submit_quiz(student, open_quiz_class)
    other = app.test_client()
    log_in(other, level=level)

    for url in (
        f"/qcm/{open_quiz_class['quiz']}",
        f"/qcm/tentatives/{attempt_id}",
    ):
        assert other.get(url).status_code == HTTPStatus.FORBIDDEN


def test_anonymous_visitor_is_sent_to_the_login(app, open_quiz_class):
    response = app.test_client().get(f"/qcm/{open_quiz_class['quiz']}")

    assert response.status_code == HTTPStatus.FOUND
    assert response.headers["Location"] == "/login"


@pytest.mark.parametrize(
    "url",
    [
        "/qcm/99999999999999999999999",
        "/qcm/1/questions/99999999999999999999999",
        "/qcm/99999999999999999999999/terminer",
        "/qcm/tentatives/99999999999999999999999",
        "/qcm/tentatives/999",
    ],
)
def test_huge_or_unknown_identifiers_are_not_found(open_quiz_class, url):
    response = open_quiz_class["student"].get(url)

    assert response.status_code == HTTPStatus.NOT_FOUND


@pytest.mark.parametrize(
    "attempt_id", ["", "abc", "-1", "99999999999999999999999"]
)
def test_malformed_attempt_identifier_on_submission_is_refused(
    open_quiz_class, attempt_id
):
    student = open_quiz_class["student"]
    start_quiz(student, open_quiz_class["quiz"])

    response = student.post(
        f"/qcm/{open_quiz_class['quiz']}/terminer",
        data={
            "csrf_token": quiz_csrf_token(student, open_quiz_class["quiz"]),
            "attempt_id": attempt_id,
        },
    )

    assert response.status_code == HTTPStatus.BAD_REQUEST


def test_storage_failure_on_submission_answers_500_and_keeps_the_attempt(
    open_quiz_class, database_file, monkeypatch
):
    student = open_quiz_class["student"]
    start_quiz(student, open_quiz_class["quiz"])
    answer_question(student, open_quiz_class, 1, ["Juste <b>A</b>"], "finish")

    def failing_load_query(name):
        if name == "qcm/update_attempt_submission":
            return "UPDATE missing_table SET x = 1"
        else:
            return load_query(name)

    monkeypatch.setattr(quiz_attempts, "load_query", failing_load_query)

    response = submit_quiz(student, open_quiz_class)

    assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
    assert "L&#39;enregistrement a échoué" in text_of(response)
    assert read_rows(database_file, "SELECT submitted_at FROM attempts") == [
        (None,)
    ]
    assert read_rows(
        database_file, "SELECT COUNT(*) FROM attempt_answers"
    ) == [(1,)]


def test_not_retakable_quiz_cannot_be_started_twice(
    open_quiz_class, database_file
):
    write_returning_id(
        database_file,
        "qcm/update_quiz_retakable",
        {"id": open_quiz_class["quiz"], "is_retakable": 0},
    )
    student = open_quiz_class["student"]
    start_quiz(student, open_quiz_class["quiz"])
    submit_quiz(student, open_quiz_class)

    overview = text_of(student.get(f"/qcm/{open_quiz_class['quiz']}"))
    response = student.post(
        f"/qcm/{open_quiz_class['quiz']}",
        data={"csrf_token": quiz_csrf_token(student, open_quiz_class["quiz"])},
    )

    assert "Commencer le QCM" not in overview
    assert "pas repassable" in overview
    assert response.status_code == HTTPStatus.CONFLICT
    assert read_rows(database_file, "SELECT COUNT(*) FROM attempts") == [(1,)]


def test_passed_quiz_updates_my_courses_and_the_progress_page(open_quiz_class):
    student = open_quiz_class["student"]
    start_quiz(student, open_quiz_class["quiz"])
    answer_question(student, open_quiz_class, 1, ["Juste <b>A</b>"], "finish")
    submit_quiz(student, open_quiz_class)
    # une seconde tentative ratée ne retire pas la réussite
    start_quiz(student, open_quiz_class["quiz"])
    submit_quiz(student, open_quiz_class)

    my_courses = text_of(student.get("/mes-cours"))
    overview = text_of(student.get(f"/qcm/{open_quiz_class['quiz']}"))

    assert "Réussi" in my_courses
    assert f'href="/qcm/{open_quiz_class["final_quiz"]}"' in my_courses
    # 3 blocs faits sur 4 : 75 %
    assert "75 %" in my_courses
    assert "Repasser le QCM" in overview
    assert "Meilleur score" in overview and "50 %" in overview
    assert overview.count("Voir la correction") == 2


def test_quiz_pages_use_the_shared_layout_and_dark_mode(open_quiz_class):
    student = open_quiz_class["student"]
    quiz_id = open_quiz_class["quiz"]
    start_quiz(student, quiz_id)

    for url in (
        f"/qcm/{quiz_id}",
        f"/qcm/{quiz_id}/questions/1",
        f"/qcm/{quiz_id}/terminer",
    ):
        page = text_of(student.get(url))
        assert 'id="theme-toggle"' in page
        assert 'getElementById("theme-toggle")' in page
        assert "css/student.css" in page


@pytest.mark.parametrize("action", ["next", "previous", "finish"])
def test_answer_to_a_question_number_too_long_for_a_url_is_not_found(
    open_quiz_class, database_file, action
):
    # 4300 chiffres : `position + 1` ne pourrait plus être converti en
    # texte pour construire l'adresse de la question suivante
    student = open_quiz_class["student"]
    start_quiz(student, open_quiz_class["quiz"])

    response = student.post(
        f"/qcm/{open_quiz_class['quiz']}/questions/{'9' * 4300}",
        data={
            "csrf_token": quiz_csrf_token(student, open_quiz_class["quiz"]),
            "attempt_id": str(attempt_of(student, open_quiz_class)),
            "action": action,
        },
    )

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert read_rows(
        database_file, "SELECT COUNT(*) FROM attempt_answers"
    ) == [(0,)]


# --- SCRUM-38 : permissions de l'étudiant -----------------------------------

SUPPORT_URL = "/assistance"
ADMIN_REPLY = "Le cours est maintenant accessible."


def logged_student(app, log_in):
    # vrai client sans espion : les gabarits sont rendus pour de bon
    test_client = app.test_client()
    user_id = log_in(test_client, level=UserLevel.STUDENT)
    return test_client, user_id


def page_csrf_token(test_client):
    test_client.get(SUPPORT_URL)
    with test_client.session_transaction() as session:
        return session[SESSION_CSRF_TOKEN_KEY]


def open_ticket_as(database_file, user_id, subject="Ticket existant"):
    ticket_id = write_returning_id(
        database_file,
        "tickets/insert_ticket",
        {"user_id": user_id, "subject": subject, "category": "cours"},
    )
    write_returning_id(
        database_file,
        "tickets/insert_ticket_message",
        {
            "ticket_id": ticket_id,
            "author_id": user_id,
            "message": f"Description de {subject} <script>x</script>",
        },
    )
    return ticket_id


def reply_as_admin(app, log_in, ticket_id):
    admin = app.test_client()
    log_in(admin, level=UserLevel.ADMIN)
    admin.get("/admin/cours-groupes")
    with admin.session_transaction() as session:
        token = session[SESSION_CSRF_TOKEN_KEY]
    response = admin.post(
        f"/admin/tickets/{ticket_id}/repondre",
        data={"message": ADMIN_REPLY, "csrf_token": token},
    )
    assert response.status_code == HTTPStatus.FOUND


@pytest.mark.parametrize("token", [None, "", "jeton-forge"])
def test_support_ticket_without_a_valid_csrf_token_writes_nothing(
    app, log_in, database_file, token
):
    test_client, _ = logged_student(app, log_in)
    page_csrf_token(test_client)
    form = dict(SUPPORT_FORM)
    if token is not None:
        form["csrf_token"] = token

    response = test_client.post(SUPPORT_URL, data=form)

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert read_rows(database_file, TICKET_ROWS) == []
    assert read_rows(database_file, MESSAGE_ROWS) == []


def test_support_form_carries_the_csrf_token_of_the_session(app, log_in):
    test_client, _ = logged_student(app, log_in)

    page = test_client.get(SUPPORT_URL).get_data(as_text=True)

    with test_client.session_transaction() as session:
        token = session[SESSION_CSRF_TOKEN_KEY]
    assert f'name="csrf_token" value="{token}"' in page


@pytest.mark.parametrize("category", ["groupe", "pirate", "c" * 5000])
def test_support_ticket_with_a_category_outside_the_form_is_refused(
    student_client, database_file, category
):
    # avant SCRUM-38, toute catégorie, même démesurée, était enregistrée
    form = {**SUPPORT_FORM, "category": category}

    response = student_client.post(
        SUPPORT_URL, data=with_csrf(student_client, form)
    )

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert read_rows(database_file, TICKET_ROWS) == []


def test_reloading_after_a_ticket_never_creates_a_duplicate(
    app, log_in, database_file
):
    test_client, _ = logged_student(app, log_in)
    form = {**SUPPORT_FORM, "csrf_token": page_csrf_token(test_client)}

    response = test_client.post(SUPPORT_URL, data=form, follow_redirects=True)
    reloaded = test_client.get(SUPPORT_URL)

    assert response.request.method == "GET"
    assert "bien été envoyée" in response.get_data(as_text=True)
    # la confirmation n'est montrée qu'une fois, et recharger relit en GET
    assert "bien été envoyée" not in reloaded.get_data(as_text=True)
    assert len(read_rows(database_file, TICKET_ROWS)) == 1


def test_ticket_storage_failure_writes_nothing(
    app, log_in, database_file, monkeypatch
):
    test_client, _ = logged_student(app, log_in)
    form = {**SUPPORT_FORM, "csrf_token": page_csrf_token(test_client)}
    real_load_query = load_query

    def failing_message_query(name):
        if name == "tickets/insert_ticket_message":
            return "INSERT INTO table_inconnue VALUES (:ticket_id)"
        return real_load_query(name)

    monkeypatch.setattr(
        "backend.services.support_tickets.load_query", failing_message_query
    )

    response = test_client.post(SUPPORT_URL, data=form)

    assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
    assert str(escape(messages.SUPPORT_TICKET_STORAGE_ERROR)) in (
        response.get_data(as_text=True)
    )
    assert read_rows(database_file, TICKET_ROWS) == []
    assert read_rows(database_file, MESSAGE_ROWS) == []


def test_student_reads_the_admin_reply_to_his_ticket(
    app, log_in, database_file
):
    test_client, student_id = logged_student(app, log_in)
    ticket_id = open_ticket_as(database_file, student_id, "Leçon bloquée")
    reply_as_admin(app, log_in, ticket_id)

    listing = test_client.get(SUPPORT_URL).get_data(as_text=True)
    detail = test_client.get(f"{SUPPORT_URL}/{ticket_id}")

    text = detail.get_data(as_text=True)
    assert f'href="{SUPPORT_URL}/{ticket_id}"' in listing
    assert detail.status_code == HTTPStatus.OK
    assert "Leçon bloquée" in text and ADMIN_REPLY in text
    assert "(Administrateur)" in text and "ÉTUDIANT" in text
    # lecture seule, sans lien vers l'espace administrateur, HTML échappé
    assert forms_other_than_logout(text) == []
    assert "/admin/" not in text
    assert "<script>x</script>" not in text
    assert "&lt;script&gt;x&lt;/script&gt;" in text


@pytest.mark.parametrize("owner_level", [UserLevel.STUDENT, UserLevel.TEACHER])
def test_ticket_of_another_user_is_not_found(
    app, log_in, create_user, database_file, owner_level
):
    owner_id = create_user(email="proprietaire@epitech.eu", level=owner_level)
    ticket_id = open_ticket_as(database_file, owner_id, "Ticket privé")
    test_client, _ = logged_student(app, log_in)

    detail = test_client.get(f"{SUPPORT_URL}/{ticket_id}")
    listing = test_client.get(SUPPORT_URL)

    assert detail.status_code == HTTPStatus.NOT_FOUND
    assert "Ticket privé" not in detail.get_data(as_text=True)
    assert "Ticket privé" not in listing.get_data(as_text=True)


@pytest.mark.parametrize(
    "ticket_id", ["999", "0", "abc", "-1", "1.5", "9" * 19, "9" * 5000]
)
def test_unknown_or_malformed_ticket_is_not_found(app, log_in, ticket_id):
    test_client, _ = logged_student(app, log_in)

    response = test_client.get(f"{SUPPORT_URL}/{ticket_id}")

    assert response.status_code == HTTPStatus.NOT_FOUND


@pytest.mark.parametrize("action", ["repondre", "resoudre"])
def test_student_cannot_reply_to_or_resolve_his_ticket_as_admin(
    app, log_in, database_file, database_content, action
):
    test_client, student_id = logged_student(app, log_in)
    ticket_id = open_ticket_as(database_file, student_id)
    token = page_csrf_token(test_client)
    content_before = database_content()

    response = test_client.post(
        f"/admin/tickets/{ticket_id}/{action}",
        data={"message": "Réponse", "csrf_token": token},
    )

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert database_content() == content_before


@pytest.mark.parametrize("level", [UserLevel.TEACHER, UserLevel.ADMIN, None])
def test_other_roles_cannot_open_the_ticket_of_a_student(
    app, log_in, database_file, create_user, level
):
    student_id = create_user(email="eleve.ticket@epitech.eu")
    ticket_id = open_ticket_as(database_file, student_id, "Ticket élève")
    test_client = app.test_client()
    if level is not None:
        log_in(test_client, level=level)

    response = test_client.get(f"{SUPPORT_URL}/{ticket_id}")

    if level is None:
        assert response.headers["Location"] == "/login"
    else:
        assert response.status_code == HTTPStatus.FORBIDDEN
    assert "Ticket élève" not in response.get_data(as_text=True)


def test_admin_reply_notifies_only_the_owner_of_the_ticket(
    app, log_in, database_file
):
    owner, owner_id = logged_student(app, log_in)
    other, _ = logged_student(app, log_in)
    ticket_id = open_ticket_as(database_file, owner_id)
    reply_as_admin(app, log_in, ticket_id)

    owner_page = owner.get("/notifications").get_data(as_text=True)
    other_page = other.get("/notifications").get_data(as_text=True)

    assert "Nouvelle réponse à votre ticket" in owner_page
    assert "Nouvelle réponse à votre ticket" not in other_page


@pytest.mark.parametrize(
    "url",
    [
        "/tableau-de-bord",
        "/mes-cours",
        "/progression",
        "/notifications",
        "/certificats",
        SUPPORT_URL,
    ],
)
@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_student_pages_offer_no_mutation(
    app, log_in, database_content, url, method
):
    # la progression, les notifications et les certificats ne s'écrivent
    # pas depuis ces pages (seul POST /assistance écrit, avec son jeton)
    test_client, _ = logged_student(app, log_in)
    content_before = database_content()

    response = test_client.open(url, method=method)

    if url == SUPPORT_URL and method == "POST":
        assert response.status_code == HTTPStatus.BAD_REQUEST
    else:
        assert response.status_code == HTTPStatus.METHOD_NOT_ALLOWED
    assert database_content() == content_before


@pytest.mark.parametrize(
    "url",
    ["/notifications/1", "/progression/1", "/certificats/1", "/cours/1"],
)
def test_no_direct_url_exposes_a_resource_of_another_student(app, log_in, url):
    test_client, _ = logged_student(app, log_in)

    assert test_client.get(url).status_code == HTTPStatus.NOT_FOUND


def test_query_string_never_shows_the_data_of_another_student(
    app, log_in, create_user, database_file
):
    test_client, _ = logged_student(app, log_in)
    other_id = create_user(email="autre@epitech.eu")
    write_returning_id(
        database_file,
        "notifications/insert_notification",
        {
            "user_id": other_id,
            "type": "ticket_reply",
            "title": "Notification privée",
            "message": "Message",
        },
    )
    open_ticket_as(database_file, other_id, "Ticket privé")

    pages = [
        test_client.get(url, query_string={"user_id": other_id}).get_data(
            as_text=True
        )
        for url in ("/notifications", SUPPORT_URL, "/progression")
    ]

    assert all("Notification privée" not in page for page in pages)
    assert all("Ticket privé" not in page for page in pages)


def test_student_of_another_group_cannot_open_a_quiz_nor_its_result(
    open_quiz_class, app, log_in, database_file
):
    # même déverrouillé pour sa classe, le QCM reste fermé à un élève d'un
    # autre groupe ; la tentative d'un élève n'est lue que par lui
    student = open_quiz_class["student"]
    start_quiz(student, open_quiz_class["quiz"])
    attempt_id = attempt_of(student, open_quiz_class)
    submit_quiz(student, open_quiz_class)
    outsider, outsider_id = logged_student(app, log_in)
    other_group = write_returning_id(
        database_file, "groups/insert_group", {"name": "Web B"}
    )
    write_returning_id(
        database_file,
        "users/update_user_group",
        {"id": outsider_id, "group_id": other_group},
    )
    complete_lessons(database_file, outsider_id, open_quiz_class["lessons"])
    quiz_id = open_quiz_class["quiz"]

    responses = [
        outsider.get(f"/qcm/{quiz_id}"),
        outsider.get(f"/qcm/{quiz_id}/questions/1"),
        outsider.get(f"/qcm/tentatives/{attempt_id}"),
    ]

    assert [r.status_code for r in responses] == [HTTPStatus.NOT_FOUND] * 3
    assert "Cours A" not in outsider.get("/mes-cours").get_data(as_text=True)


def test_quiz_of_an_unpublished_course_is_not_found(
    open_quiz_class, database_file
):
    with closing(get_connection(database_file)) as connection:
        with connection:
            course_id = connection.execute(
                "SELECT course_id FROM quizzes WHERE id = ?",
                (open_quiz_class["quiz"],),
            ).fetchone()[0]
            connection.execute(
                load_query("courses/update_course_publication"),
                {"id": course_id, "is_published": 0},
            )

    response = open_quiz_class["student"].get(
        f"/qcm/{open_quiz_class['quiz']}"
    )

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_student_pages_trust_the_database_not_the_session_level(
    app, log_in, database_file
):
    # les vues relisent le compte en base (role_required) : un compte devenu
    # professeur garde une session « étudiant » mais n'ouvre plus rien
    test_client, student_id = logged_student(app, log_in)
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                "UPDATE users SET level = ? WHERE id = ?",
                (int(UserLevel.TEACHER), student_id),
            )

    statuses = {
        test_client.get(url).status_code
        for url in ("/tableau-de-bord", "/notifications", SUPPORT_URL)
    }

    assert statuses == {HTTPStatus.FORBIDDEN}


def forms_other_than_logout(page):
    # la barre latérale porte toujours le formulaire POST « Déconnexion »
    return re.findall(r"<form(?![^>]*class=\"logout-form\")", page)


# Lecture et validation des leçons (SCRUM-15)
# mot de passe des comptes de create_user
TEST_PASSWORD = "Mot-de-passe-test-1"
COMPLETION_ROWS = (
    "SELECT user_id, lesson_id FROM lesson_completions"
    " ORDER BY user_id, lesson_id"
)
UNSAFE_LESSON_HTML = (
    '<p onclick="alert(1)">Texte <b>gras</b></p><script>alert(2)</script>'
)


@pytest.fixture
def reading_class(app, log_in, database_file):
    # « Cours A » de « Web A » : leçons 1 et 2, puis un QCM d'une question.
    # Un cours de « Web B » et un brouillon de « Web A ». L'élève et son
    # camarade (« Web A ») ont des clients qui rendent les vrais gabarits.
    student, classmate = app.test_client(), app.test_client()
    student_id = log_in(student, level=UserLevel.STUDENT)
    classmate_id = log_in(classmate, level=UserLevel.STUDENT)
    group_a = write_returning_id(
        database_file, "groups/insert_group", {"name": "Web A"}
    )
    group_b = write_returning_id(
        database_file, "groups/insert_group", {"name": "Web B"}
    )
    for user_id in (student_id, classmate_id):
        write_returning_id(
            database_file,
            "users/update_user_group",
            {"id": user_id, "group_id": group_a},
        )
    course_id, lesson_ids = create_course(database_file, "Cours A", group_a)
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                "UPDATE lessons SET html_content = ? WHERE id = ?",
                (UNSAFE_LESSON_HTML, lesson_ids[0]),
            )
    quiz_id = write_returning_id(
        database_file,
        "qcm/insert_quiz",
        {"course_id": course_id, "title": "QCM A", "pass_threshold": 70,
         "is_retakable": 1},
    )
    write_returning_id(
        database_file,
        "steps/insert_course_step",
        {"course_id": course_id, "position": 3, "lesson_id": None,
         "quiz_id": quiz_id},
    )
    add_quiz_question(database_file, quiz_id, 1, {"Oui": 1, "Non": 0})
    other_id, other_lessons = create_course(database_file, "Cours B", group_b)
    draft_id, draft_lessons = create_course(
        database_file, "Brouillon", group_a, published=False
    )
    return {
        "student": student,
        "classmate": classmate,
        "student_id": student_id,
        "classmate_id": classmate_id,
        "group_a": group_a,
        "course": course_id,
        "lessons": lesson_ids,
        "quiz": quiz_id,
        "other_course": other_id,
        "other_lesson": other_lessons[0],
        "draft_course": draft_id,
        "draft_lesson": draft_lessons[0],
        "database": database_file,
    }


def lesson_csrf_token(test_client, lesson_id):
    # jeton du champ caché, posé en session par la page de la leçon
    test_client.get(f"/lecons/{lesson_id}")
    with test_client.session_transaction() as session:
        return session.setdefault(SESSION_CSRF_TOKEN_KEY, "jeton-de-test")


def complete_from_page(test_client, lesson_id, **extra):
    return test_client.post(
        f"/lecons/{lesson_id}/terminer",
        data={
            "csrf_token": lesson_csrf_token(test_client, lesson_id),
            **extra,
        },
    )


def test_my_courses_button_opens_the_course_page(reading_class):
    page = text_of(reading_class["student"].get("/mes-cours"))

    assert f'href="/cours/{reading_class["course"]}"' in page
    assert 'href="#"' not in page


def test_course_page_lists_the_lessons_in_order_with_their_status(
    reading_class,
):
    lessons = reading_class["lessons"]

    response = reading_class["student"].get(
        f"/cours/{reading_class['course']}"
    )

    page = text_of(response)
    assert response.status_code == HTTPStatus.OK
    assert page.index("Leçon 1") < page.index("Leçon 2") < page.index("QCM A")
    assert (page.count("En cours"), page.count("Verrouillée")) == (1, 2)
    assert f'href="/lecons/{lessons[0]}"' in page
    assert f'href="/lecons/{lessons[1]}"' not in page
    assert f'href="/qcm/{reading_class["quiz"]}"' not in page
    assert "Commencer le cours" in page and "0 %" in page


@pytest.mark.parametrize(
    "course_key", ["other_course", "draft_course", None]
)
def test_course_of_another_group_a_draft_or_unknown_is_not_found(
    reading_class, course_key
):
    course_id = reading_class[course_key] if course_key else 987654

    response = reading_class["student"].get(f"/cours/{course_id}")

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_course_without_lesson_shows_an_empty_programme(reading_class):
    course_id = write_returning_id(
        reading_class["database"],
        "courses/insert_course",
        {"title": "Vide", "description": None, "category": None},
    )
    for query_name, parameters in (
        ("courses/update_course_publication",
         {"id": course_id, "is_published": 1}),
        ("courses/insert_group_course",
         {"group_id": reading_class["group_a"], "course_id": course_id,
          "available_at": None}),
    ):
        write_returning_id(reading_class["database"], query_name, parameters)

    response = reading_class["student"].get(f"/cours/{course_id}")

    assert response.status_code == HTTPStatus.OK
    assert "aucune leçon" in text_of(response)


def test_lesson_page_shows_the_sanitized_content_with_its_headers(
    reading_class,
):
    response = reading_class["student"].get(
        f"/lecons/{reading_class['lessons'][0]}"
    )

    page = text_of(response)
    policy = response.headers["Content-Security-Policy"]
    assert response.status_code == HTTPStatus.OK
    assert "Texte <b>gras</b>" in page
    assert "alert(" not in page and "onclick" not in page
    assert "script-src 'self' 'sha256-" in policy
    assert "frame-ancestors 'none'" in policy
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert 'name="csrf_token"' in page and "Terminer la leçon" in page
    assert f'href="/cours/{reading_class["course"]}"' in page


@pytest.mark.parametrize(
    "lesson_key", ["locked", "other_lesson", "draft_lesson", None]
)
def test_locked_foreign_draft_or_unknown_lesson_is_not_found(
    reading_class, lesson_key
):
    lesson_id = {
        "locked": reading_class["lessons"][1],
        None: 987654,
    }.get(lesson_key) or reading_class[lesson_key]

    response = reading_class["student"].get(f"/lecons/{lesson_id}")

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_completing_a_lesson_redirects_and_confirms_once(reading_class):
    student, lesson_id = reading_class["student"], reading_class["lessons"][0]

    response = complete_from_page(student, lesson_id)
    first_view = text_of(student.get(f"/lecons/{lesson_id}"))
    refreshed_view = text_of(student.get(f"/lecons/{lesson_id}"))

    assert response.status_code == HTTPStatus.SEE_OTHER
    # l'ancre amène l'élève à la carte « Suite du parcours », sous la leçon
    assert response.headers["Location"] == (
        f"/lecons/{lesson_id}#suite-du-parcours"
    )
    assert messages.LESSON_COMPLETED_MESSAGE in first_view
    assert messages.LESSON_COMPLETED_MESSAGE not in refreshed_view
    assert "Leçon terminée" in refreshed_view
    assert "Terminer la leçon" not in refreshed_view
    assert read_rows(reading_class["database"], COMPLETION_ROWS) == [
        (reading_class["student_id"], lesson_id)
    ]


def test_completing_a_lesson_confirms_it_and_targets_the_next_step(
    reading_class,
):
    student = reading_class["student"]
    first, second = reading_class["lessons"]

    complete_from_page(student, first)
    confirmed = text_of(student.get(f"/lecons/{first}"))
    revisited = text_of(student.get(f"/lecons/{first}"))

    assert 'id="suite-du-parcours"' in confirmed
    assert 'id="lesson-completed-message"' in confirmed
    assert "étape suivante est ouverte" in confirmed
    # le script donne le focus au lien de l'étape suivante, décrit par le message
    next_link = re.search(
        r'<a[^>]*data-focus-after-completion[^>]*>', confirmed
    ).group(0)
    assert f'href="/lecons/{second}"' in next_link
    assert 'aria-describedby="lesson-completed-message"' in next_link
    # une simple relecture n'annonce plus rien et ne déplace pas le focus
    assert "lesson-completed-message" not in revisited
    assert "data-focus-after-completion" not in revisited


def test_completing_the_last_lesson_of_a_course_returns_to_its_program(
    reading_class,
):
    student = reading_class["student"]
    course_id, lessons = create_course(
        reading_class["database"], "Cours sans QCM", reading_class["group_a"]
    )

    for lesson_id in lessons:
        complete_from_page(student, lesson_id)
    confirmed = text_of(student.get(f"/lecons/{lessons[-1]}"))

    assert "Vous avez terminé toutes les étapes de ce cours." in confirmed
    assert "étape suivante est ouverte" not in confirmed
    back_link = re.search(
        r'<a[^>]*data-focus-after-completion[^>]*>', confirmed
    ).group(0)
    assert f'href="/cours/{course_id}"' in back_link
    assert 'aria-describedby="lesson-completed-message"' in back_link


def test_double_validation_and_refresh_create_no_duplicate(reading_class):
    student, lesson_id = reading_class["student"], reading_class["lessons"][0]

    first = complete_from_page(student, lesson_id)
    second = complete_from_page(student, lesson_id)
    student.get(f"/lecons/{lesson_id}")

    assert (first.status_code, second.status_code) == (
        HTTPStatus.SEE_OTHER,
        HTTPStatus.SEE_OTHER,
    )
    assert read_rows(reading_class["database"], COMPLETION_ROWS) == [
        (reading_class["student_id"], lesson_id)
    ]


@pytest.mark.parametrize("form", [{}, {"csrf_token": "jeton-invente"}])
def test_validation_without_a_valid_csrf_token_is_refused(
    reading_class, form
):
    student, lesson_id = reading_class["student"], reading_class["lessons"][0]
    student.get(f"/lecons/{lesson_id}")

    response = student.post(f"/lecons/{lesson_id}/terminer", data=form)

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert str(escape(messages.LESSON_COMPLETION_CSRF_ERROR)) in text_of(
        response
    )
    assert read_rows(reading_class["database"], COMPLETION_ROWS) == []


@pytest.mark.parametrize(
    "lesson_key", ["locked", "other_lesson", "draft_lesson"]
)
def test_validation_of_a_closed_lesson_is_not_found_and_writes_nothing(
    reading_class, lesson_key
):
    student = reading_class["student"]
    lesson_id = (
        reading_class["lessons"][1]
        if lesson_key == "locked"
        else reading_class[lesson_key]
    )
    token = lesson_csrf_token(student, reading_class["lessons"][0])

    response = student.post(
        f"/lecons/{lesson_id}/terminer", data={"csrf_token": token}
    )

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert read_rows(reading_class["database"], COMPLETION_ROWS) == []


def test_validation_is_always_for_the_logged_in_student(reading_class):
    lesson_id = reading_class["lessons"][0]

    complete_from_page(
        reading_class["student"],
        lesson_id,
        user_id=str(reading_class["classmate_id"]),
        student_id=str(reading_class["classmate_id"]),
    )
    classmate_page = text_of(
        reading_class["classmate"].get(f"/cours/{reading_class['course']}")
    )

    assert read_rows(reading_class["database"], COMPLETION_ROWS) == [
        (reading_class["student_id"], lesson_id)
    ]
    assert "Validée" not in classmate_page


def test_completed_lessons_open_the_quiz(reading_class):
    student, quiz_id = reading_class["student"], reading_class["quiz"]
    first, second = reading_class["lessons"]
    assert student.get(f"/qcm/{quiz_id}").status_code == HTTPStatus.NOT_FOUND

    complete_from_page(student, first)
    second_page = text_of(student.get(f"/lecons/{second}"))
    complete_from_page(student, second)
    course_page = text_of(student.get(f"/cours/{reading_class['course']}"))

    assert "Étape suivante verrouillée" in second_page
    assert student.get(f"/qcm/{quiz_id}").status_code == HTTPStatus.OK
    assert f'href="/qcm/{quiz_id}"' in course_page
    assert "Passer le QCM" in text_of(student.get(f"/lecons/{second}"))
    assert "67 %" in course_page


def test_each_student_keeps_his_own_progress(reading_class):
    complete_from_page(reading_class["student"], reading_class["lessons"][0])
    classmate = reading_class["classmate"]

    page = text_of(classmate.get(f"/cours/{reading_class['course']}"))
    refused = classmate.post(
        f"/lecons/{reading_class['lessons'][1]}/terminer",
        data={
            "csrf_token": lesson_csrf_token(
                classmate, reading_class["lessons"][0]
            )
        },
    )

    assert "Validée" not in page and "0 %" in page
    assert refused.status_code == HTTPStatus.NOT_FOUND
    assert read_rows(reading_class["database"], COMPLETION_ROWS) == [
        (reading_class["student_id"], reading_class["lessons"][0])
    ]


def test_validation_survives_logout_and_login(
    app, reading_class, create_user, log_out
):
    test_client = app.test_client()
    user_id = create_user(email="fidele@epitech.eu")
    write_returning_id(
        reading_class["database"],
        "users/update_user_group",
        {"id": user_id, "group_id": reading_class["group_a"]},
    )
    log_in_as(test_client, "fidele@epitech.eu")
    complete_from_page(test_client, reading_class["lessons"][0])

    log_out(test_client)
    logged_out = test_client.get(f"/cours/{reading_class['course']}")
    log_in_as(test_client, "fidele@epitech.eu")
    page = text_of(test_client.get(f"/cours/{reading_class['course']}"))

    assert logged_out.status_code == HTTPStatus.FOUND
    assert "Validée" in page and "50 %" not in page and "33 %" in page


def log_in_as(test_client, email):
    with test_client.session_transaction() as session:
        token = session.setdefault(SESSION_CSRF_TOKEN_KEY, "jeton-connexion")
    response = test_client.post(
        "/login",
        data={"email": email, "password": TEST_PASSWORD, "csrf_token": token},
    )
    assert response.status_code == HTTPStatus.FOUND


def test_dashboard_resume_button_leads_to_the_next_step(reading_class):
    # rendu réel du gabarit : la fusion des deux versions de SCRUM-15
    # passait deux fois prochaine_etape à render_template (erreur 500)
    student = reading_class["student"]
    first, second = reading_class["lessons"]
    before = student.get("/tableau-de-bord")

    complete_from_page(student, first)
    lesson_to_resume = student.get("/tableau-de-bord")
    complete_from_page(student, second)
    quiz_to_resume = student.get("/tableau-de-bord")

    assert {
        response.status_code
        for response in (before, lesson_to_resume, quiz_to_resume)
    } == {HTTPStatus.OK}
    assert f'href="/lecons/{first}"' in text_of(before)
    assert "Commencer le cours" in text_of(before)
    assert f'href="/lecons/{second}"' in text_of(lesson_to_resume)
    assert "Reprendre la leçon" in text_of(lesson_to_resume)
    assert f'href="/qcm/{reading_class["quiz"]}"' in text_of(quiz_to_resume)
    assert "Passer le QCM" in text_of(quiz_to_resume)
    assert f'href="/cours/{reading_class["course"]}"' in text_of(
        quiz_to_resume
    )


def test_resume_targets_the_course_of_the_last_completed_lesson(
    client, rendered_pages, scenario, database_file
):
    # « Cours A » vient avant « Cours C » dans l'ordre alphabétique, mais
    # l'élève a terminé sa dernière leçon dans « Cours C »
    course_c_lessons = [
        row[0]
        for row in read_rows(
            database_file,
            "SELECT lesson_id FROM course_steps cs JOIN courses c"
            " ON c.id = cs.course_id WHERE c.title = 'Cours C'"
            " ORDER BY position",
        )
    ]
    complete_lessons(database_file, scenario["student"], course_c_lessons[:1])

    client.get("/tableau-de-bord")

    assert rendered_pages[-1][1]["prochaine_etape"] == {
        "titre": "Leçon 2",
        "cours": "Cours C",
        "type": "lesson",
        "genre": "bloc",
        "url": f"/lecons/{course_c_lessons[1]}",
    }


def test_my_courses_offers_to_review_a_completed_course(
    client, rendered_pages, scenario, database_file
):
    complete_lessons(database_file, scenario["student"], scenario["lessons_a"])

    client.get("/mes-cours")

    [course] = [
        course
        for course in rendered_pages[-1][1]["cours"]
        if course["id"] == scenario["course_a"]
    ]
    assert (course["url_reprise"], course["type_reprise"]) == (
        f"/cours/{scenario['course_a']}",
        "course",
    )


def test_legacy_lesson_url_redirects_to_the_canonical_page(reading_class):
    lesson_id = reading_class["lessons"][0]

    response = reading_class["student"].get(f"/etudiante/lecons/{lesson_id}")
    followed = reading_class["student"].get(
        f"/etudiante/lecons/{lesson_id}", follow_redirects=True
    )

    assert response.status_code == HTTPStatus.PERMANENT_REDIRECT
    assert response.headers["Location"] == f"/lecons/{lesson_id}"
    assert followed.status_code == HTTPStatus.OK
    assert "Terminer la leçon" in text_of(followed)


def test_legacy_completion_keeps_post_csrf_and_writes_once(reading_class):
    student, lesson_id = reading_class["student"], reading_class["lessons"][0]
    token = lesson_csrf_token(student, lesson_id)
    url = f"/etudiante/lecons/{lesson_id}/terminer"

    redirected = student.post(url, data={"csrf_token": token})
    refused = student.post(url, data={}, follow_redirects=True)
    rows_after_refusal = read_rows(reading_class["database"], COMPLETION_ROWS)
    first = student.post(url, data={"csrf_token": token}, follow_redirects=True)
    second = student.post(
        url, data={"csrf_token": token}, follow_redirects=True
    )

    assert redirected.status_code == HTTPStatus.PERMANENT_REDIRECT
    assert redirected.headers["Location"] == f"/lecons/{lesson_id}/terminer"
    assert rows_after_refusal == []
    assert refused.status_code == HTTPStatus.BAD_REQUEST
    assert (first.status_code, second.status_code) == (
        HTTPStatus.OK,
        HTTPStatus.OK,
    )
    assert read_rows(reading_class["database"], COMPLETION_ROWS) == [
        (reading_class["student_id"], lesson_id)
    ]


def test_legacy_completion_of_a_locked_lesson_writes_nothing(reading_class):
    student = reading_class["student"]
    token = lesson_csrf_token(student, reading_class["lessons"][0])

    response = student.post(
        f"/etudiante/lecons/{reading_class['lessons'][1]}/terminer",
        data={"csrf_token": token},
        follow_redirects=True,
    )

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert read_rows(reading_class["database"], COMPLETION_ROWS) == []


def test_legacy_lesson_urls_are_refused_to_the_other_roles(
    app, reading_class, log_in
):
    lesson_id = reading_class["lessons"][0]
    anonymous = app.test_client()
    for level in (UserLevel.TEACHER, UserLevel.ADMIN):
        test_client = app.test_client()
        log_in(test_client, level=level)
        assert test_client.get(
            f"/etudiante/lecons/{lesson_id}"
        ).status_code == HTTPStatus.FORBIDDEN
        assert test_client.post(
            f"/etudiante/lecons/{lesson_id}/terminer"
        ).status_code == HTTPStatus.FORBIDDEN

    assert anonymous.get(f"/etudiante/lecons/{lesson_id}").headers[
        "Location"
    ] == "/login"
    assert read_rows(reading_class["database"], COMPLETION_ROWS) == []


def test_storage_error_shows_the_lesson_with_an_error(
    reading_class, monkeypatch
):
    def refuse(user_id, lesson_id):
        raise LessonReadingError(LessonReadingProblem.STORAGE)

    monkeypatch.setattr(student_routes, "complete_lesson", refuse)

    response = complete_from_page(
        reading_class["student"], reading_class["lessons"][0]
    )

    assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
    assert str(escape(messages.LESSON_COMPLETION_STORAGE_ERROR)) in text_of(
        response
    )


def test_teacher_and_admin_cannot_read_or_complete_a_lesson(
    app, reading_class, log_in, assign_teacher_group
):
    lesson_id = reading_class["lessons"][0]
    for level in (UserLevel.TEACHER, UserLevel.ADMIN):
        test_client = app.test_client()
        user_id = log_in(test_client, level=level)
        if level == UserLevel.TEACHER:
            assign_teacher_group(user_id, reading_class["group_a"])
        with test_client.session_transaction() as session:
            token = session.setdefault(SESSION_CSRF_TOKEN_KEY, "jeton")

        statuses = {
            test_client.get(f"/cours/{reading_class['course']}").status_code,
            test_client.get(f"/lecons/{lesson_id}").status_code,
            test_client.post(
                f"/lecons/{lesson_id}/terminer", data={"csrf_token": token}
            ).status_code,
        }

        assert statuses == {HTTPStatus.FORBIDDEN}
    assert read_rows(reading_class["database"], COMPLETION_ROWS) == []


def test_quiz_breadcrumb_leads_back_to_the_course(reading_class):
    student = reading_class["student"]
    for lesson_id in reading_class["lessons"]:
        complete_from_page(student, lesson_id)

    page = text_of(student.get(f"/qcm/{reading_class['quiz']}"))

    assert f'href="/cours/{reading_class["course"]}"' in page


def test_imported_course_is_read_with_its_media_until_completed(
    app, log_in, create_group, make_png, make_mp4, database_file
):
    # SCRUM-13 : l'administrateur importe le cours par le vrai formulaire,
    # puis l'élève le lit, voit ses médias et termine ses deux leçons
    group_id = create_group("Web M")
    admin = app.test_client()
    log_in(admin, level=UserLevel.ADMIN)
    admin.get("/admin/cours/import")
    with admin.session_transaction() as session:
        token = session[SESSION_CSRF_TOKEN_KEY]
        import_token = session[SESSION_IMPORT_TOKENS_KEY][-1]
    png = make_png()
    response = admin.post(
        "/admin/cours/import",
        data={
            "csrf_token": token,
            IMPORT_TOKEN_FIELD: import_token,
            "title": "Médias",
            "group_ids": str(group_id),
            "html_file": (
                io.BytesIO(
                    '<section data-lesson="Schéma"><p>Voir :</p>'
                    '<img src="schema.png" alt="Schéma"></section>'
                    '<section data-lesson="Démo">'
                    '<video src="demo.mp4"></video></section>'.encode()
                ),
                "cours.html",
            ),
            "media_files": [
                (io.BytesIO(png), "schema.png"),
                (io.BytesIO(make_mp4()), "demo.mp4"),
            ],
        },
        content_type="multipart/form-data",
    )
    assert response.status_code == HTTPStatus.CREATED
    rows = read_rows(
        database_file,
        "SELECT c.id, cs.lesson_id FROM courses c JOIN course_steps cs"
        " ON cs.course_id = c.id ORDER BY cs.position",
    )
    course_id, lesson_ids = rows[0][0], [row[1] for row in rows]
    stored = dict(
        read_rows(
            database_file, "SELECT file_name, stored_name FROM course_assets"
        )
    )
    student = app.test_client()
    student_id = log_in(student, level=UserLevel.STUDENT)
    write_returning_id(
        database_file,
        "users/update_user_group",
        {"id": student_id, "group_id": group_id},
    )
    assert student.get(f"/lecons/{lesson_ids[0]}").status_code == (
        HTTPStatus.NOT_FOUND
    )
    write_returning_id(
        database_file,
        "courses/update_course_publication",
        {"id": course_id, "is_published": 1},
    )

    first_page = text_of(student.get(f"/lecons/{lesson_ids[0]}"))
    image = student.get(f"/medias/cours/{stored['schema.png']}")
    complete_from_page(student, lesson_ids[0])
    second_page = text_of(student.get(f"/lecons/{lesson_ids[1]}"))
    complete_from_page(student, lesson_ids[1])
    course_page = text_of(student.get(f"/cours/{course_id}"))

    assert f'src="/medias/cours/{stored["schema.png"]}"' in first_page
    assert (image.status_code, image.data) == (HTTPStatus.OK, png)
    assert f'src="/medias/cours/{stored["demo.mp4"]}"' in second_page
    assert "controls" in second_page
    assert "100 %" in course_page and "Cours terminé" in course_page


# Certificats (A03) : délivrance, pages de l'élève et téléchargement du PDF.
CERTIFICATE_STUDENT_EMAIL = "emma@epitech.eu"
CERTIFICATE_CLASSMATE_EMAIL = "lucas@epitech.eu"
CERTIFICATE_URL = "/certificats/{certificate_id}/telecharger"


def certificate_rows(database_file):
    return read_rows(
        database_file,
        "SELECT user_id, course_id, final_score_percent FROM certificates"
        " ORDER BY id",
    )


def certificate_notifications(database_file):
    return read_rows(
        database_file,
        "SELECT user_id, title FROM notifications"
        " WHERE type = 'certificate' ORDER BY id",
    )


@pytest.fixture
def certified_student(app, certificate_school, log_in_as):
    # Emma a terminé « Python » (leçon, QCM, QCM final à 85 %) sans
    # certificat encore délivré ; Lucas, son camarade, n'a rien fait.
    certificate_school.finish_course(certificate_school.student_id)
    student = app.test_client()
    log_in_as(student, CERTIFICATE_STUDENT_EMAIL)
    classmate = app.test_client()
    log_in_as(classmate, CERTIFICATE_CLASSMATE_EMAIL)
    return {"school": certificate_school, "student": student,
            "classmate": classmate}


def test_visiting_the_progress_page_catches_up_the_certificate_once(
    certified_student, database_file
):
    school = certified_student["school"]
    student = certified_student["student"]
    assert certificate_rows(database_file) == []

    first = text_of(student.get("/progression"))
    second = text_of(student.get("/progression"))

    assert certificate_rows(database_file) == [
        (school.student_id, school.course_id, 85)
    ]
    assert certificate_notifications(database_file) == [
        (school.student_id, "Certificat obtenu : Python")
    ]
    assert first.count("Certificat obtenu") == second.count("Certificat obtenu")


def test_progress_page_shows_the_certificate_and_a_working_download(
    certified_student, database_file
):
    student = certified_student["student"]

    page = text_of(student.get("/progression"))

    assert "Certificat obtenu" in page
    assert f'action="{CERTIFICATE_URL.format(certificate_id=1)}"' in page
    assert "Télécharger PDF" in page
    download = student.get(CERTIFICATE_URL.format(certificate_id=1))
    assert download.status_code == HTTPStatus.OK
    assert download.data.startswith(b"%PDF-1.4")


def test_certificates_page_lists_the_certificate_with_a_download_form(
    certified_student, database_file
):
    student = certified_student["student"]

    page = text_of(student.get("/certificats"))

    assert "Certificat : Python" in page
    assert f'action="{CERTIFICATE_URL.format(certificate_id=1)}"' in page
    assert 'data-number="CERT-001"' in page
    assert 'data-score="85"' in page
    # « Sans QCM » reste à débloquer : jamais de lien pour un autre cours
    assert page.count("telecharger") == 1


def test_dashboard_links_the_certificate_of_a_finished_course(
    certified_student,
):
    page = text_of(certified_student["student"].get("/tableau-de-bord"))

    assert CERTIFICATE_URL.format(certificate_id=1) in page


def test_finishing_the_final_quiz_by_the_pages_issues_the_certificate(
    open_quiz_class, database_file
):
    # parcours réel : leçons (base), QCM 1 par les pages, QCM final par les
    # pages ; le certificat arrive dès la soumission du QCM final
    student = open_quiz_class["student"]
    student_id = open_quiz_class["student_id"]
    for questions in (1, 2):
        answers = (["Juste <b>A</b>"], ["M1", "M2"])[questions - 1]
        if questions == 1:
            start_quiz(student, open_quiz_class["quiz"])
        answer_question(
            student, open_quiz_class, questions, answers,
            "finish" if questions == 2 else "next",
        )
    submit_quiz(student, open_quiz_class)
    assert certificate_rows(database_file) == []

    final_quiz_id = open_quiz_class["final_quiz"]
    start_quiz(student, final_quiz_id)
    [(option_id,)] = read_rows(
        database_file, "SELECT id FROM options WHERE text = 'F'"
    )
    attempt_id = attempt_in_progress(database_file, student_id, final_quiz_id)
    token = quiz_csrf_token(student, final_quiz_id)
    student.post(
        f"/qcm/{final_quiz_id}/questions/1",
        data={"csrf_token": token, "attempt_id": str(attempt_id),
              "option_id": [str(option_id)], "action": "finish"},
    )
    submitted = student.post(
        f"/qcm/{final_quiz_id}/terminer",
        data={"csrf_token": token, "attempt_id": str(attempt_id)},
    )

    assert submitted.status_code == HTTPStatus.SEE_OTHER
    assert certificate_rows(database_file) == [
        (student_id, read_rows(database_file, "SELECT id FROM courses")[0][0], 100)
    ]
    assert certificate_notifications(database_file) == [
        (student_id, "Certificat obtenu : Cours A")
    ]
    notifications = text_of(student.get("/notifications"))
    assert "Certificat obtenu : Cours A" in notifications


def test_a_failed_final_quiz_by_the_pages_issues_nothing(
    open_quiz_class, database_file
):
    student = open_quiz_class["student"]
    student_id = open_quiz_class["student_id"]
    final_quiz_id = open_quiz_class["final_quiz"]
    # le QCM 1 est réussi directement en base : la ligne est déjà « faite »
    first_attempt = write_returning_id(
        database_file,
        "qcm/insert_attempt",
        {"user_id": student_id, "quiz_id": open_quiz_class["quiz"]},
    )
    with closing(get_connection(database_file)) as connection, connection:
        connection.execute(
            "UPDATE attempts SET submitted_at = CURRENT_TIMESTAMP,"
            " score_percent = 100, passed = 1,"
            " pass_threshold_at_submission = 50 WHERE id = ?",
            (first_attempt,),
        )
    start_quiz(student, final_quiz_id)
    attempt_id = attempt_in_progress(database_file, student_id, final_quiz_id)
    token = quiz_csrf_token(student, final_quiz_id)

    # aucune réponse cochée : le score est de 0 %, sous le seuil
    student.post(
        f"/qcm/{final_quiz_id}/terminer",
        data={"csrf_token": token, "attempt_id": str(attempt_id)},
    )

    assert certificate_rows(database_file) == []
    assert certificate_notifications(database_file) == []
    assert "Aucun certificat" not in text_of(student.get("/progression"))


def submit_final_quiz(quiz_class, database_file, answer_correctly):
    # passe le QCM final (une question) par les pages, après avoir réussi le
    # QCM 1 en base, puis rend la page de résultat de la tentative
    student, student_id = quiz_class["student"], quiz_class["student_id"]
    final_quiz_id = quiz_class["final_quiz"]
    first_attempt = write_returning_id(
        database_file,
        "qcm/insert_attempt",
        {"user_id": student_id, "quiz_id": quiz_class["quiz"]},
    )
    with closing(get_connection(database_file)) as connection, connection:
        connection.execute(
            "UPDATE attempts SET submitted_at = CURRENT_TIMESTAMP,"
            " score_percent = 100, passed = 1,"
            " pass_threshold_at_submission = 50 WHERE id = ?",
            (first_attempt,),
        )
    start_quiz(student, final_quiz_id)
    attempt_id = attempt_in_progress(database_file, student_id, final_quiz_id)
    token = quiz_csrf_token(student, final_quiz_id)
    chosen_ids = (
        [
            str(option_id)
            for (option_id,) in read_rows(
                database_file, "SELECT id FROM options WHERE text = 'F'"
            )
        ]
        if answer_correctly
        else []
    )
    student.post(
        f"/qcm/{final_quiz_id}/questions/1",
        data={"csrf_token": token, "attempt_id": str(attempt_id),
              "option_id": chosen_ids, "action": "finish"},
    )
    submitted = student.post(
        f"/qcm/{final_quiz_id}/terminer",
        data={"csrf_token": token, "attempt_id": str(attempt_id)},
    )
    return text_of(student.get(submitted.headers["Location"]))


def test_result_of_a_passed_final_quiz_links_the_delivered_certificate(
    open_quiz_class, database_file
):
    result = submit_final_quiz(open_quiz_class, database_file, True)
    [(certificate_id, *_)] = read_rows(
        database_file, "SELECT id FROM certificates"
    )

    assert "Votre score : 100 %" in result
    assert "quiz-score-passed" in result
    assert "Votre certificat du cours « Cours A » est disponible." in result
    assert f'href="/certificats#certificat-{certificate_id}"' in result
    assert "Voir mon certificat" in result
    # le lien mène à une carte qui porte l'ancre
    page = text_of(open_quiz_class["student"].get("/certificats"))
    assert f'id="certificat-{certificate_id}"' in page


def test_result_of_a_passed_intermediate_quiz_has_no_certificate_link(
    open_quiz_class,
):
    student = open_quiz_class["student"]
    start_quiz(student, open_quiz_class["quiz"])
    answer_question(student, open_quiz_class, 1, ["Juste <b>A</b>"], "next")
    answer_question(student, open_quiz_class, 2, ["M1", "M2"], "finish")
    submitted = submit_quiz(student, open_quiz_class)

    result = text_of(student.get(submitted.headers["Location"]))

    assert "Votre score : 100 %" in result
    assert "Voir mon certificat" not in result
    assert "Votre certificat du cours" not in result
    assert "/certificats#" not in result
    assert "délivré lorsque toutes ses étapes" not in result


def test_result_of_a_passed_final_quiz_without_certificate_explains_why(
    open_quiz_class, database_file
):
    submit_final_quiz(open_quiz_class, database_file, True)
    with closing(get_connection(database_file)) as connection, connection:
        connection.execute("DELETE FROM certificates")
    [(attempt_id,)] = read_rows(
        database_file,
        "SELECT id FROM attempts ORDER BY id DESC LIMIT 1",
    )

    result = text_of(
        open_quiz_class["student"].get(f"/qcm/tentatives/{attempt_id}")
    )

    assert "Votre score : 100 %" in result
    assert "Voir mon certificat" not in result
    assert "Le certificat de ce cours est délivré lorsque" in result


def test_result_of_a_failed_final_quiz_shows_the_threshold_and_no_certificate(
    open_quiz_class, database_file
):
    result = submit_final_quiz(open_quiz_class, database_file, False)

    assert "Votre score : 0 %" in result
    assert "quiz-score-failed" in result
    assert "Échoué" in result
    assert "Vous n'avez pas atteint le seuil de réussite (50 %)." in result
    assert "vous pouvez repasser ce QCM" in result
    assert "Voir mon certificat" not in result
    assert "Bravo, vous avez réussi ce test !" not in result


def test_result_of_a_failed_not_retakable_quiz_says_the_score_is_final(
    open_quiz_class, database_file
):
    write_returning_id(
        database_file,
        "qcm/update_quiz_retakable",
        {"id": open_quiz_class["quiz"], "is_retakable": 0},
    )
    student = open_quiz_class["student"]
    start_quiz(student, open_quiz_class["quiz"])
    answer_question(student, open_quiz_class, 1, ["Faux B"], "next")
    answer_question(student, open_quiz_class, 2, ["M3"], "finish")
    submitted = submit_quiz(student, open_quiz_class)

    result = text_of(student.get(submitted.headers["Location"]))

    assert "Ce QCM n'est pas repassable : cette note est définitive." in result
    assert "vous pouvez repasser ce QCM" not in result


def test_a_certificate_is_never_delivered_to_the_classmate(
    certified_student, database_file
):
    certified_student["student"].get("/progression")
    classmate = certified_student["classmate"]

    page = text_of(classmate.get("/certificats"))

    # Jinja échappe l'apostrophe (&#39;) : on compare le texte affiché
    assert "Tu n'as pas encore obtenu de certificat" in unescape(page)
    assert "telecharger" not in page
    assert classmate.get(CERTIFICATE_URL.format(certificate_id=1)).status_code == (
        HTTPStatus.NOT_FOUND
    )


def test_certificate_pdf_is_an_attachment_that_is_never_cached(
    certified_student,
):
    student = certified_student["student"]
    student.get("/certificats")

    response = student.get(CERTIFICATE_URL.format(certificate_id=1))

    assert response.status_code == HTTPStatus.OK
    assert response.mimetype == "application/pdf"
    assert response.headers["Content-Disposition"] == (
        "attachment; filename=certificat-CERT-001.pdf"
    )
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.data.startswith(b"%PDF-1.4")
    assert len(response.data) == int(response.headers["Content-Length"])
    for expected in (b"(Emma Martin)", b"(Python)", b"(CERT-001)",
                     b"R\xe9sultat au QCM final : 85 %"):
        assert expected in response.data


@pytest.mark.parametrize("certificate_id", [999, 10**17, 0])
def test_unknown_certificate_download_is_not_found(
    certified_student, certificate_id
):
    student = certified_student["student"]
    student.get("/certificats")

    response = student.get(CERTIFICATE_URL.format(certificate_id=certificate_id))

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_certificate_with_a_huge_identifier_is_not_found_not_a_server_error(
    certified_student,
):
    response = certified_student["student"].get(
        CERTIFICATE_URL.format(certificate_id=10**30)
    )

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_certificate_download_never_writes_and_refuses_other_methods(
    certified_student, database_file
):
    student = certified_student["student"]
    student.get("/certificats")
    before = certificate_rows(database_file)

    posted = student.post(CERTIFICATE_URL.format(certificate_id=1))

    assert posted.status_code == HTTPStatus.METHOD_NOT_ALLOWED
    assert certificate_rows(database_file) == before


def test_certificate_download_is_refused_to_the_other_roles(
    app, certified_student, log_in
):
    student = certified_student["student"]
    student.get("/certificats")
    teacher, admin, visitor = (app.test_client() for _ in range(3))
    log_in(teacher, level=UserLevel.TEACHER)
    log_in(admin, level=UserLevel.ADMIN)

    url = CERTIFICATE_URL.format(certificate_id=1)

    assert teacher.get(url).status_code == HTTPStatus.FORBIDDEN
    assert admin.get(url).status_code == HTTPStatus.FORBIDDEN
    assert visitor.get(url).status_code == HTTPStatus.FOUND
    assert visitor.get(url).headers["Location"] == "/login"


def test_a_course_without_final_quiz_is_finished_but_has_no_certificate(
    app, certificate_school, log_in_as, database_file
):
    school = certificate_school
    school.finish_lessons_only_course(school.student_id)
    student = app.test_client()
    log_in_as(student, CERTIFICATE_STUDENT_EMAIL)

    progression = text_of(student.get("/progression"))
    certificates = text_of(student.get("/certificats"))

    assert certificate_rows(database_file) == []
    # un seul état « Terminé » : plus de « En cours » pour un cours à 100 %
    assert "Terminé" in progression
    assert "Terminé, sans certificat" in certificates
    assert "il n'a pas de QCM final" in certificates


def test_lesson_and_quiz_pages_ask_for_the_awarding_of_certificates(
    student_client, scenario, monkeypatch
):
    calls = []
    monkeypatch.setattr(
        student_routes, "award_certificates",
        lambda user_id: calls.append(user_id) or [],
    )
    lesson_id = scenario["lessons_a"][0]
    student_client.get(f"/lecons/{lesson_id}")
    with student_client.session_transaction() as student_session:
        token = student_session[SESSION_CSRF_TOKEN_KEY]

    response = student_client.post(
        f"/lecons/{lesson_id}/terminer", data={"csrf_token": token}
    )

    assert response.status_code == HTTPStatus.SEE_OTHER
    assert calls == [scenario["student"]]


def test_a_failure_of_the_awarding_never_blocks_the_lesson_or_the_pages(
    student_client, scenario, database_file, monkeypatch, caplog
):
    from backend.services.certificates import (
        CertificateError,
        CertificateProblem,
    )

    def failing_award(user_id):
        raise CertificateError(CertificateProblem.STORAGE)

    monkeypatch.setattr(student_routes, "award_certificates", failing_award)
    lesson_id = scenario["lessons_a"][0]
    student_client.get(f"/lecons/{lesson_id}")
    with student_client.session_transaction() as student_session:
        token = student_session[SESSION_CSRF_TOKEN_KEY]

    with caplog.at_level(logging.ERROR, logger=LOGGER_NAME):
        completed = student_client.post(
            f"/lecons/{lesson_id}/terminer", data={"csrf_token": token}
        )
        dashboard = student_client.get("/tableau-de-bord")
        progress = student_client.get("/progression")
        certificates = student_client.get("/certificats")

    assert completed.status_code == HTTPStatus.SEE_OTHER
    assert read_rows(
        database_file, "SELECT lesson_id FROM lesson_completions"
    ) == [(lesson_id,)]
    for page in (dashboard, progress, certificates):
        assert page.status_code == HTTPStatus.OK
    assert "Certificates not awarded, page kept" in caplog.text


def test_a_database_failure_of_the_pdf_download_answers_a_500_with_a_message(
    certified_student, monkeypatch
):
    from backend.services import certificates as certificate_service

    student = certified_student["student"]
    student.get("/certificats")

    def broken_load_query(name):
        return "SELECT * FROM missing_table"

    monkeypatch.setattr(certificate_service, "load_query", broken_load_query)
    response = student.get(CERTIFICATE_URL.format(certificate_id=1))

    assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
    assert str(escape(messages.CERTIFICATE_STORAGE_ERROR)) in response.get_data(
        as_text=True
    )
