"""Vérifie les pages de l'espace professeur (`backend/routes/teacher.py`)."""
import io
import re
from contextlib import closing
from http import HTTPStatus

import pytest
from flask import render_template
from markupsafe import escape

from backend import messages
from backend.routes.course_import_page import (
    IMPORT_TOKEN_FIELD,
    SESSION_IMPORT_TOKENS_KEY,
)
from backend.security import SESSION_CSRF_TOKEN_KEY, UserLevel
from common.data_query import load_query
from common.database import get_connection

STUDENT, TEACHER, ADMIN = UserLevel.STUDENT, UserLevel.TEACHER, UserLevel.ADMIN
LOGIN_URL = "/login"
ANONYMOUS = None
TEACHER_PAGES = [
    "/professeur/tableau-de-bord",
    "/professeur/resultats",
    "/professeur/groupes",
    "/professeur/etudiants",
    "/professeur/cours",
    "/professeur/assistance",
    "/professeur/cours/import",
]
# Les rôles qui n'ont pas accès à l'espace professeur.
OTHER_ROLES = [ANONYMOUS, STUDENT, ADMIN]

# Pages en lecture seule : aucune n'accepte d'autre méthode que GET.
READ_ONLY_PAGES = [
    page
    for page in TEACHER_PAGES
    if not page.endswith(("/assistance", "/import"))
]


def client_as(app, log_in, level):
    test_client = app.test_client()
    if level is not ANONYMOUS:
        log_in(test_client, level=level)
    return test_client


@pytest.mark.parametrize("page", TEACHER_PAGES)
def test_teacher_pages_are_shown_to_a_teacher(app, log_in, page):
    response = client_as(app, log_in, TEACHER).get(page)

    assert response.status_code == HTTPStatus.OK


@pytest.mark.parametrize("level", OTHER_ROLES)
@pytest.mark.parametrize("page", TEACHER_PAGES)
def test_teacher_pages_are_refused_to_the_other_roles(
    app, log_in, page, level
):
    response = client_as(app, log_in, level).get(page)

    if level is ANONYMOUS:
        assert response.status_code == HTTPStatus.FOUND
        assert response.headers["Location"] == LOGIN_URL
    else:
        assert response.status_code == HTTPStatus.FORBIDDEN


@pytest.mark.parametrize(
    "url",
    [
        "/tableau-de-bord",
        "/mes-cours",
        "/assistance",
        "/admin/tableau-de-bord",
        "/admin/utilisateurs",
    ],
)
def test_teacher_cannot_open_the_pages_of_the_other_spaces(
    app, log_in, url
):
    response = client_as(app, log_in, TEACHER).get(url)

    assert response.status_code == HTTPStatus.FORBIDDEN


@pytest.mark.parametrize("page", READ_ONLY_PAGES)
def test_teacher_pages_change_no_data(app, log_in, page):
    # ces pages n'écrivent pas : seul GET est accepté, donc un professeur ne
    # peut pas modifier ses groupes par ces adresses
    test_client = client_as(app, log_in, TEACHER)

    statuses = [
        test_client.open(page, method=method).status_code
        for method in ("POST", "PUT", "PATCH", "DELETE")
    ]

    assert statuses == [HTTPStatus.METHOD_NOT_ALLOWED] * 4


@pytest.mark.parametrize(
    ("url", "form"),
    [
        ("/admin/groupes/creer", {"name": "Groupe du professeur"}),
        ("/admin/groupes/associer-cours", {"group_id": "1", "course_id": "1"}),
        ("/admin/groupes/1/supprimer", {}),
    ],
)
def test_teacher_cannot_manage_groups(
    app, log_in, database_content, url, form
):
    # les groupes sont gérés par l'administrateur seul : un professeur ne peut
    # ni en créer, ni s'en attribuer, ni en supprimer
    test_client = client_as(app, log_in, TEACHER)
    content_before = database_content()

    response = test_client.post(url, data=form)

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert database_content() == content_before


@pytest.mark.parametrize(
    ("action", "form"),
    [
        ("repondre", {"message": "Réponse du professeur"}),
        ("resoudre", {}),
    ],
)
def test_teacher_cannot_reply_to_or_resolve_a_ticket(
    app, log_in, create_user, database_file, database_content, action, form
):
    # seul l'administrateur répond aux tickets et les résout
    student_id = create_user(email="eleve.ticket@epitech.eu", level=STUDENT)
    with closing(get_connection(database_file)) as connection:
        with connection:
            ticket_id = connection.execute(
                load_query("tickets/insert_ticket"),
                {
                    "user_id": student_id,
                    "subject": "Leçon introuvable",
                    "category": "cours",
                },
            ).lastrowid
    test_client = client_as(app, log_in, TEACHER)
    content_before = database_content()

    response = test_client.post(
        f"/admin/tickets/{ticket_id}/{action}", data=form
    )
    detail = test_client.get(f"/admin/tickets/{ticket_id}")

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert detail.status_code == HTTPStatus.FORBIDDEN
    assert database_content() == content_before


# --- SCRUM-37 : données réelles, limitées aux groupes attribués -------------

ASSISTANCE_URL = "/professeur/assistance"
COURSE_IMPORT_URL = "/professeur/cours/import"
STUDENTS_URL = "/professeur/etudiants"
VALID_TICKET = {
    "subject": "Accès au groupe",
    "category": "groupe",
    "description": "Je ne vois pas les élèves de Web A.",
}
VALID_COURSE_HTML = (
    b'<section data-lesson="Les variables"><p>Texte</p>'
    b'<img src="schema.png" alt="S"></section>'
)


def teacher_with_groups(app, log_in, assign_teacher_group, *group_ids):
    test_client = app.test_client()
    teacher_id = log_in(test_client, level=TEACHER)
    for group_id in group_ids:
        assign_teacher_group(teacher_id, group_id)
    return test_client, teacher_id


def csrf_token_of(test_client, url=ASSISTANCE_URL):
    test_client.get(url)
    with test_client.session_transaction() as session:
        return session[SESSION_CSRF_TOKEN_KEY]


def page_text(test_client, url):
    response = test_client.get(url)
    assert response.status_code == HTTPStatus.OK, url
    return response.get_data(as_text=True)


def course_form(token, make_png, group_ids, html=VALID_COURSE_HTML):
    form = {
        "title": "Cours du professeur",
        "category": "",
        "description": "",
        "html_file": (io.BytesIO(html), "cours.html"),
        "media_files": [(io.BytesIO(make_png()), "schema.png")],
        "group_ids": [str(group_id) for group_id in group_ids],
    }
    if token is not None:
        form["csrf_token"] = token
    return form


def post_course(test_client, form):
    # comme le navigateur : le formulaire renvoie le jeton d'envoi affiché
    with test_client.session_transaction() as session:
        pending = session.get(SESSION_IMPORT_TOKENS_KEY) or [""]
    form.setdefault(IMPORT_TOKEN_FIELD, pending[-1])
    return test_client.post(
        COURSE_IMPORT_URL, data=form, content_type="multipart/form-data"
    )


def stored_files(upload_folder):
    return [path for path in upload_folder.rglob("*") if path.is_file()]


def course_groups(database_file, title="Cours du professeur"):
    with closing(get_connection(database_file)) as connection:
        return sorted(
            (row["is_published"], row["group_id"])
            for row in connection.execute(
                "SELECT c.is_published, gc.group_id FROM courses c"
                " LEFT JOIN group_courses gc ON gc.course_id = c.id"
                " WHERE c.title = ?",
                (title,),
            )
        )


def tickets_of(database_file):
    with closing(get_connection(database_file)) as connection:
        return [
            tuple(row)
            for row in connection.execute(
                "SELECT t.user_id, t.subject, m.author_id, m.message"
                " FROM tickets t JOIN ticket_messages m ON m.ticket_id = t.id"
            )
        ]


def open_ticket(database_file, user_id, subject="Ticket existant"):
    with closing(get_connection(database_file)) as connection:
        with connection:
            ticket_id = connection.execute(
                load_query("tickets/insert_ticket"),
                {"user_id": user_id, "subject": subject, "category": "cours"},
            ).lastrowid
            connection.execute(
                load_query("tickets/insert_ticket_message"),
                {
                    "ticket_id": ticket_id,
                    "author_id": user_id,
                    "message": f"Description de {subject}",
                },
            )
    return ticket_id


@pytest.mark.parametrize(
    "page", [page for page in TEACHER_PAGES if page != ASSISTANCE_URL]
)
def test_teacher_pages_show_only_the_students_of_its_group(
    app, log_in, assign_teacher_group, teaching_data, page
):
    test_client, _ = teacher_with_groups(
        app, log_in, assign_teacher_group, teaching_data["group_a"]
    )

    text = page_text(test_client, page)

    assert "Bob" not in text and "Web B" not in text
    assert "bob@epitech.eu" not in text and "alice@epitech.eu" not in text


@pytest.mark.parametrize(
    ("page", "expected"),
    [
        ("/professeur/tableau-de-bord", ["Alice Eleve"]),
        ("/professeur/resultats", ["Alice Eleve", "QCM final"]),
        ("/professeur/groupes", ["Web A", "Python", "Brouillon"]),
        (STUDENTS_URL, ["Alice Eleve", "Web A", "Python"]),
        ("/professeur/cours", ["Python", "Brouillon", "Web A"]),
    ],
)
def test_teacher_pages_show_the_real_data_of_its_group(
    app, log_in, assign_teacher_group, teaching_data, page, expected
):
    test_client, _ = teacher_with_groups(
        app, log_in, assign_teacher_group, teaching_data["group_a"]
    )

    text = page_text(test_client, page)

    assert all(value in text for value in expected), page


def test_average_progress_is_the_same_on_the_dashboard_and_the_courses_page(
    app, log_in, assign_teacher_group, teaching_data
):
    # Alice a fini Python (100 %) ; le brouillon du groupe, invisible des
    # élèves, ne doit pas faire baisser la moyenne de « Cours suivis »
    test_client, _ = teacher_with_groups(
        app, log_in, assign_teacher_group, teaching_data["group_a"]
    )

    averages = [
        re.search(
            r"Progression moyenne\s+(\d+) %",
            re.sub(r"<[^>]+>", " ", page_text(test_client, url)),
        ).group(1)
        for url in ("/professeur/tableau-de-bord", "/professeur/cours")
    ]

    assert averages == ["100", "100"]


@pytest.mark.parametrize(
    "page", [STUDENTS_URL, "/professeur/resultats", "/professeur/groupes"]
)
def test_teacher_with_several_groups_sees_each_of_them(
    app, log_in, assign_teacher_group, teaching_data, page
):
    test_client, _ = teacher_with_groups(
        app,
        log_in,
        assign_teacher_group,
        teaching_data["group_a"],
        teaching_data["group_b"],
    )

    text = page_text(test_client, page)

    expected = (
        ("Web A", "Web B") if page.endswith("groupes") else ("Alice", "Bob")
    )
    assert all(value in text for value in expected)


@pytest.mark.parametrize("page", TEACHER_PAGES)
def test_teacher_without_group_gets_empty_pages(
    app, log_in, teaching_data, page
):
    text = page_text(client_as(app, log_in, TEACHER), page)

    assert "Alice" not in text and "Bob" not in text
    assert "Web A" not in text and "Web B" not in text


def test_students_page_filters_one_of_its_groups(
    app, log_in, assign_teacher_group, teaching_data
):
    test_client, _ = teacher_with_groups(
        app,
        log_in,
        assign_teacher_group,
        teaching_data["group_a"],
        teaching_data["group_b"],
    )

    text = page_text(
        test_client, f"{STUDENTS_URL}?groupe={teaching_data['group_b']}"
    )

    assert "Bob" in text and "Alice" not in text


def followed_student_counter(page):
    # l'indicateur est une carte : son libellé puis sa valeur (motif « metric-card »)
    return re.search(
        r'Élèves suivis\s*</p>\s*<p class="metric-value">\s*(\d+)', page
    ).group(1)


def open_second_course_to(database_file, group_id):
    with closing(get_connection(database_file)) as connection:
        with connection:
            course_id = connection.execute(
                load_query("courses/insert_course"),
                {"title": "Java", "description": None, "category": None},
            ).lastrowid
            connection.execute(
                load_query("courses/update_course_publication"),
                {"id": course_id, "is_published": 1},
            )
            connection.execute(
                load_query("courses/insert_group_course"),
                {
                    "group_id": group_id,
                    "course_id": course_id,
                    "available_at": None,
                },
            )


def test_students_counter_counts_students_not_rows(
    app, log_in, assign_teacher_group, teaching_data, database_file
):
    # audit E2E (B-11) : « Élèves suivis » valait le nombre de lignes élève
    # × cours (15) au lieu du nombre d'élèves (5, comme le tableau de bord)
    open_second_course_to(database_file, teaching_data["group_a"])
    test_client, _ = teacher_with_groups(
        app, log_in, assign_teacher_group, teaching_data["group_a"]
    )

    students_page = page_text(test_client, STUDENTS_URL)
    dashboard_page = page_text(test_client, "/professeur/tableau-de-bord")

    assert students_page.count('class="student-row') == 2
    assert followed_student_counter(students_page) == "1"
    assert followed_student_counter(dashboard_page) == "1"


def test_groups_page_links_each_group_to_its_students(
    app, log_in, assign_teacher_group, teaching_data
):
    test_client, _ = teacher_with_groups(
        app, log_in, assign_teacher_group, teaching_data["group_a"]
    )

    text = page_text(test_client, "/professeur/groupes")

    assert f"{STUDENTS_URL}?groupe={teaching_data['group_a']}" in text


@pytest.mark.parametrize(
    "value",
    ["other", "999", "abc", "-1", "1.0", "٣", "9" * 19, "9" * 5000],
)
def test_students_of_another_or_malformed_group_are_not_found(
    app, log_in, assign_teacher_group, teaching_data, value
):
    test_client, _ = teacher_with_groups(
        app, log_in, assign_teacher_group, teaching_data["group_a"]
    )
    if value == "other":
        value = str(teaching_data["group_b"])

    response = test_client.get(STUDENTS_URL, query_string={"groupe": value})

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert "Bob" not in response.get_data(as_text=True)


# --- Recette UI/UX : progression, « Mes groupes » et filtre de groupe -------

DASHBOARD_URL = "/professeur/tableau-de-bord"
GROUPS_URL = "/professeur/groupes"


def plain_text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()


def row_cells(page, name):
    # texte des cellules de la première ligne de tableau qui parle de `name`
    rows = [row for row in re.findall(r"<tr\b.*?</tr>", page, re.S) if name in row]
    assert rows, name
    return [
        plain_text(cell) for cell in re.findall(r"<td\b.*?</td>", rows[0], re.S)
    ]


def listed_students(page):
    rows = re.findall(r'<tr\s+class="student-row.*?</tr>', page, re.S)
    return sorted(
        {plain_text(re.search(r"<td.*?</td>", row, re.S).group(0)) for row in rows}
    )


def group_options(page):
    # (valeur, libellé, sélectionnée) de chaque option du filtre de groupe
    select = re.search(
        r'<select id="students-group-filter".*?</select>', page, re.S
    ).group(0)
    return [
        (value, plain_text(label), bool(selected))
        for value, selected, label in re.findall(
            r'<option value="([^"]*)"( selected)?>(.*?)</option>', select, re.S
        )
    ]


def selected_group(page):
    return [label for _, label, selected in group_options(page) if selected]


def group_cards(page):
    return re.findall(r"<article\b.*?</article>", page, re.S)


def add_course_with_lessons(database_file, group_id, lesson_count):
    # cours publié du groupe : `lesson_count` leçons puis un QCM final
    with closing(get_connection(database_file)) as connection:
        with connection:

            def run(name, values):
                return connection.execute(load_query(name), values).lastrowid

            course_id = run(
                "courses/insert_course",
                {"title": "Algorithmique", "description": None, "category": None},
            )
            run(
                "courses/insert_group_course",
                {"group_id": group_id, "course_id": course_id, "available_at": None},
            )
            connection.execute(
                load_query("courses/update_course_publication"),
                {"id": course_id, "is_published": 1},
            )
            lesson_ids = []
            for position in range(1, lesson_count + 1):
                lesson_id = run(
                    "lessons/insert_lesson",
                    {
                        "course_id": course_id,
                        "title": f"Leçon {position}",
                        "html_content": "<p>x</p>",
                        "kind": "normal",
                        "unlock_threshold": None,
                    },
                )
                run(
                    "steps/insert_course_step",
                    {
                        "course_id": course_id,
                        "position": position,
                        "lesson_id": lesson_id,
                        "quiz_id": None,
                    },
                )
                lesson_ids.append(lesson_id)
            quiz_id = run(
                "qcm/insert_quiz",
                {
                    "course_id": course_id,
                    "title": "QCM final",
                    "pass_threshold": 70,
                    "is_retakable": 1,
                },
            )
            run(
                "steps/insert_course_step",
                {
                    "course_id": course_id,
                    "position": lesson_count + 1,
                    "lesson_id": None,
                    "quiz_id": quiz_id,
                },
            )
    return lesson_ids, quiz_id


def add_student(
    database_file, group_id, first_name, lesson_ids=(), attempt=None
):
    # élève du groupe ayant terminé `lesson_ids` ; `attempt` = (QCM, note, réussi)
    with closing(get_connection(database_file)) as connection:
        with connection:
            student_id = connection.execute(
                load_query("users/insert_user"),
                {
                    "email": f"{first_name.lower()}@epitech.eu",
                    "first_name": first_name,
                    "last_name": "Eleve",
                    "password_hash": "hash",
                    "level": 0,
                    "group_id": group_id,
                },
            ).lastrowid
            for lesson_id in lesson_ids:
                connection.execute(
                    "INSERT INTO lesson_completions (user_id, lesson_id)"
                    " VALUES (?, ?)",
                    (student_id, lesson_id),
                )
            if attempt is not None:
                quiz_id, score, passed = attempt
                connection.execute(
                    "INSERT INTO attempts (user_id, quiz_id, started_at,"
                    " submitted_at, score_percent, passed,"
                    " pass_threshold_at_submission)"
                    " VALUES (?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP,"
                    " ?, ?, 70)",
                    (student_id, quiz_id, score, passed),
                )
    return student_id


def lesson_ids_of(database_file, course_id):
    with closing(get_connection(database_file)) as connection:
        return [
            row[0]
            for row in connection.execute(
                "SELECT lesson_id FROM course_steps"
                " WHERE course_id = ? AND lesson_id IS NOT NULL",
                (course_id,),
            )
        ]


def test_dashboard_progress_is_the_share_of_course_steps_done_not_the_quiz_score(
    app, log_in, assign_teacher_group, teaching_data, database_file
):
    # cas de la recette : trois leçons terminées, QCM échoué à 0 % => le
    # cours est fait à 75 % (3 étapes sur 4), la note du QCM reste « 0 % »
    lessons, quiz = add_course_with_lessons(
        database_file, teaching_data["group_a"], 3
    )
    add_student(
        database_file,
        teaching_data["group_a"],
        "Lucas",
        lessons,
        (quiz, 0, 0),
    )
    test_client, _ = teacher_with_groups(
        app, log_in, assign_teacher_group, teaching_data["group_a"]
    )

    page = page_text(test_client, DASHBOARD_URL)

    assert row_cells(page, "Lucas Eleve") == [
        "Lucas Eleve",
        "Algorithmique · QCM final",
        "75 % 3 / 4 étapes",
        "0 %",
        "Échoué",
    ]
    assert row_cells(page, "Alice Eleve") == [
        "Alice Eleve",
        "Python · QCM final",
        "100 % 2 / 2 étapes",
        "80 %",
        "Réussi",
    ]
    assert "Note du QCM" in page


def test_dashboard_shows_zero_progress_for_a_student_without_completed_lesson(
    app, log_in, assign_teacher_group, teaching_data
):
    # Bob (Web B) a échoué le QCM à 40 % sans terminer la leçon : 0 % de
    # progression, et sa note de 40 % est annoncée à part
    test_client, _ = teacher_with_groups(
        app, log_in, assign_teacher_group, teaching_data["group_b"]
    )

    page = page_text(test_client, DASHBOARD_URL)

    assert row_cells(page, "Bob Eleve") == [
        "Bob Eleve",
        "Python · QCM final",
        "0 % 0 / 2 étapes",
        "40 %",
        "Échoué",
    ]


def test_student_who_has_not_taken_the_quiz_has_progress_but_no_dashboard_result(
    app, log_in, assign_teacher_group, teaching_data, database_file
):
    # « Suivi de mes élèves » ne liste que les QCM soumis : un élève qui a
    # fini la leçon sans passer le QCM n'y figure pas (jamais en « Échoué »)
    # mais « Mes élèves » donne sa progression
    add_student(
        database_file,
        teaching_data["group_a"],
        "Carl",
        lesson_ids_of(database_file, teaching_data["python"]),
    )
    test_client, _ = teacher_with_groups(
        app, log_in, assign_teacher_group, teaching_data["group_a"]
    )

    dashboard = page_text(test_client, DASHBOARD_URL)
    students = page_text(test_client, STUDENTS_URL)

    assert "Carl" not in dashboard
    cells = row_cells(students, "Carl Eleve")
    assert (cells[0], cells[1], cells[2], cells[4]) == (
        "Carl Eleve",
        "Web A",
        "Python",
        "En cours",
    )
    assert "50 %" in cells[3]


def test_dashboard_row_without_quiz_score_says_the_quiz_was_not_taken(app):
    row = {
        "nom": "Dana Eleve",
        "cours": "Python · QCM final",
        "progression": 50,
        "etapes_faites": 1,
        "etapes": 2,
        "note": None,
        "reussi": False,
    }

    with app.test_request_context(DASHBOARD_URL):
        html = render_template(
            "teacher/dashboard.html", eleves=[row], statistiques={}, groupes=[]
        )

    assert "Non passé" in html and "50 % 1 / 2 étapes" in plain_text(html)


def test_groups_page_has_one_card_per_group_with_its_courses_and_one_link(
    app, log_in, assign_teacher_group, teaching_data
):
    test_client, _ = teacher_with_groups(
        app,
        log_in,
        assign_teacher_group,
        teaching_data["group_a"],
        teaching_data["group_b"],
    )

    cards = group_cards(page_text(test_client, GROUPS_URL))

    assert len(cards) == 2
    web_a, web_b = (plain_text(card) for card in cards)
    assert web_a.startswith("Web A 1 élève · 2 cours")
    assert "Python 1 leçon" in web_a
    assert "Brouillon 0 leçons Brouillon" in web_a  # titre, leçons, pastille
    assert web_b.startswith("Web B 1 élève · 1 cours")
    assert "Brouillon" not in web_b
    assert [card.count('href="') for card in cards] == [1, 1]
    for card, group in zip(cards, ("group_a", "group_b")):
        assert f"{STUDENTS_URL}?groupe={teaching_data[group]}" in card


def test_groups_page_shows_a_group_without_course_and_without_student(
    app, log_in, assign_teacher_group, teaching_data, database_file
):
    with closing(get_connection(database_file)) as connection:
        with connection:
            empty_group = connection.execute(
                load_query("groups/insert_group"), {"name": "Web C"}
            ).lastrowid
    test_client, _ = teacher_with_groups(
        app, log_in, assign_teacher_group, teaching_data["group_a"], empty_group
    )

    cards = {
        plain_text(card)[:5]: card
        for card in group_cards(page_text(test_client, GROUPS_URL))
    }

    assert "0 élèves · 0 cours" in plain_text(cards["Web C"])
    assert "Aucun cours n'est associé à ce groupe." in cards["Web C"]
    assert f"{STUDENTS_URL}?groupe={empty_group}" in cards["Web C"]
    assert "Aucun cours n'est associé" not in cards["Web A"]


def test_students_page_selects_the_filtered_group_and_all_groups_by_default(
    app, log_in, assign_teacher_group, teaching_data
):
    test_client, _ = teacher_with_groups(
        app,
        log_in,
        assign_teacher_group,
        teaching_data["group_a"],
        teaching_data["group_b"],
    )

    default = page_text(test_client, STUDENTS_URL)
    web_b = page_text(
        test_client, f"{STUDENTS_URL}?groupe={teaching_data['group_b']}"
    )

    assert [(value, label) for value, label, _ in group_options(default)] == [
        ("", "Tous les groupes"),
        (str(teaching_data["group_a"]), "Web A"),
        (str(teaching_data["group_b"]), "Web B"),
    ]
    assert selected_group(default) == ["Tous les groupes"]
    assert selected_group(web_b) == ["Web B"]


def test_students_page_goes_from_one_group_to_the_other_and_back_to_all(
    app, log_in, assign_teacher_group, teaching_data, database_file
):
    # un groupe qui n'est pas au professeur n'apparaît jamais, même dans « Tous »
    with closing(get_connection(database_file)) as connection:
        with connection:
            other_group = connection.execute(
                load_query("groups/insert_group"), {"name": "Web C"}
            ).lastrowid
    add_student(database_file, other_group, "Cara")
    test_client, _ = teacher_with_groups(
        app,
        log_in,
        assign_teacher_group,
        teaching_data["group_a"],
        teaching_data["group_b"],
    )
    group_a, group_b = teaching_data["group_a"], teaching_data["group_b"]

    web_a = listed_students(
        page_text(test_client, f"{STUDENTS_URL}?groupe={group_a}")
    )
    web_b = listed_students(
        page_text(test_client, f"{STUDENTS_URL}?groupe={group_b}")
    )
    everything = page_text(test_client, f"{STUDENTS_URL}?groupe=")
    without_filter = listed_students(page_text(test_client, STUDENTS_URL))

    assert web_a == ["Alice Eleve"]
    assert web_b == ["Bob Eleve"]
    assert listed_students(everything) == without_filter
    assert without_filter == ["Alice Eleve", "Bob Eleve"]
    assert "Cara" not in everything


def test_students_search_combines_with_the_group_filter(
    app, log_in, assign_teacher_group, teaching_data, database_file
):
    add_student(database_file, teaching_data["group_b"], "Albert")
    test_client, _ = teacher_with_groups(
        app,
        log_in,
        assign_teacher_group,
        teaching_data["group_a"],
        teaching_data["group_b"],
    )
    group_b = teaching_data["group_b"]

    both_groups = page_text(test_client, f"{STUDENTS_URL}?recherche=AL")
    one_group = page_text(
        test_client, f"{STUDENTS_URL}?groupe={group_b}&recherche=al"
    )
    no_match = page_text(
        test_client, f"{STUDENTS_URL}?groupe={group_b}&recherche=alice"
    )

    assert listed_students(both_groups) == ["Albert Eleve", "Alice Eleve"]
    assert listed_students(one_group) == ["Albert Eleve"]
    assert listed_students(no_match) == []
    assert "Aucun élève ne correspond à votre recherche." in no_match
    # l'indicateur compte les élèves du groupe, pas ceux de la recherche
    assert followed_student_counter(no_match) == "2"


def test_students_page_gives_back_the_group_and_the_search_after_a_reload(
    app, log_in, assign_teacher_group, teaching_data
):
    test_client, _ = teacher_with_groups(
        app,
        log_in,
        assign_teacher_group,
        teaching_data["group_a"],
        teaching_data["group_b"],
    )
    url = (
        f"{STUDENTS_URL}?groupe={teaching_data['group_b']}&recherche=bob"
    )

    first = page_text(test_client, url)
    reloaded = page_text(test_client, url)

    for page in (first, reloaded):
        assert selected_group(page) == ["Web B"]
        assert 'value="bob"' in page
        assert listed_students(page) == ["Bob Eleve"]


def test_students_search_text_is_escaped_in_the_field(
    app, log_in, assign_teacher_group, teaching_data
):
    test_client, _ = teacher_with_groups(
        app, log_in, assign_teacher_group, teaching_data["group_a"]
    )

    page = page_text(test_client, f"{STUDENTS_URL}?recherche=%22%3E%3Cb%3EBob")

    assert 'value="&#34;&gt;&lt;b&gt;Bob"' in page
    assert "<b>Bob" not in page


# --- Import d'un cours (SCRUM-13 réutilisé) ---------------------------------


def test_course_import_form_lists_only_its_groups(
    app, log_in, assign_teacher_group, teaching_data
):
    test_client, _ = teacher_with_groups(
        app, log_in, assign_teacher_group, teaching_data["group_a"]
    )

    text = page_text(test_client, COURSE_IMPORT_URL)

    assert 'name="group_ids"' in text and "Web A" in text
    assert "Web B" not in text
    assert 'action="/professeur/cours/import"' in text
    assert "/admin/" not in text


def test_courses_page_links_to_the_course_import(app, log_in):
    text = page_text(client_as(app, log_in, TEACHER), "/professeur/cours")

    assert COURSE_IMPORT_URL in text


def test_course_import_form_without_group_explains_it_and_has_no_form(
    app, log_in
):
    text = page_text(client_as(app, log_in, TEACHER), COURSE_IMPORT_URL)

    assert "Aucun groupe ne vous est attribué" in text
    assert 'name="group_ids"' not in text
    assert forms_other_than_logout(text) == []


@pytest.mark.parametrize("groups", [["group_a"], ["group_a", "group_b"]])
def test_teacher_imports_a_draft_course_for_its_groups(
    app,
    log_in,
    assign_teacher_group,
    teaching_data,
    make_png,
    database_file,
    upload_folder,
    groups,
):
    group_ids = [teaching_data[name] for name in groups]
    test_client, _ = teacher_with_groups(
        app, log_in, assign_teacher_group, *group_ids
    )
    token = csrf_token_of(test_client, COURSE_IMPORT_URL)

    response = post_course(
        test_client, course_form(token, make_png, group_ids)
    )

    assert response.status_code == HTTPStatus.CREATED
    assert "brouillon" in response.get_data(as_text=True)
    assert course_groups(database_file) == [
        (0, group_id) for group_id in sorted(group_ids)
    ]
    assert len(stored_files(upload_folder)) == 1


@pytest.mark.parametrize(
    "requested",
    [
        ["group_b"],
        ["group_a", "group_b"],
        ["unknown"],
        ["abc"],
        ["9" * 19],
        ["9" * 5000],
    ],
)
def test_teacher_cannot_import_for_a_group_that_is_not_its_own(
    app,
    log_in,
    assign_teacher_group,
    teaching_data,
    make_png,
    count_rows,
    upload_folder,
    requested,
):
    # requête fabriquée : le formulaire ne propose que Web A, mais le
    # service relit les groupes du professeur en base
    test_client, _ = teacher_with_groups(
        app, log_in, assign_teacher_group, teaching_data["group_a"]
    )
    token = csrf_token_of(test_client, COURSE_IMPORT_URL)
    group_ids = [
        teaching_data.get(name, 999 if name == "unknown" else name)
        for name in requested
    ]
    rows_before = count_rows()

    response = post_course(
        test_client, course_form(token, make_png, group_ids)
    )

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert count_rows() == rows_before
    assert stored_files(upload_folder) == []


def test_teacher_must_choose_one_of_its_groups(
    app, log_in, assign_teacher_group, teaching_data, make_png, count_rows
):
    test_client, _ = teacher_with_groups(
        app, log_in, assign_teacher_group, teaching_data["group_a"]
    )
    token = csrf_token_of(test_client, COURSE_IMPORT_URL)
    rows_before = count_rows()

    response = post_course(test_client, course_form(token, make_png, []))

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert count_rows() == rows_before


def test_teacher_reloading_the_import_report_creates_no_second_course(
    app, log_in, assign_teacher_group, teaching_data, make_png, count_rows
):
    test_client, _ = teacher_with_groups(
        app, log_in, assign_teacher_group, teaching_data["group_a"]
    )
    token = csrf_token_of(test_client, COURSE_IMPORT_URL)
    with test_client.session_transaction() as session:
        import_token = session[SESSION_IMPORT_TOKENS_KEY][-1]
    rows_before = count_rows()

    statuses = [
        post_course(
            test_client,
            {
                **course_form(token, make_png, [teaching_data["group_a"]]),
                IMPORT_TOKEN_FIELD: import_token,
            },
        ).status_code
        for _ in range(2)
    ]

    assert statuses == [HTTPStatus.CREATED, HTTPStatus.CONFLICT]
    assert count_rows()["courses"] == rows_before["courses"] + 1


def test_teacher_without_group_cannot_import(
    app, log_in, teaching_data, make_png, count_rows
):
    test_client = client_as(app, log_in, TEACHER)
    token = csrf_token_of(test_client, COURSE_IMPORT_URL)
    rows_before = count_rows()

    response = post_course(
        test_client,
        course_form(token, make_png, [teaching_data["group_a"]]),
    )

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert count_rows() == rows_before


@pytest.mark.parametrize(
    ("html", "media_name"),
    [
        (b"<p>Aucune section</p>", "schema.png"),
        (VALID_COURSE_HTML, "schema.gif"),
        (VALID_COURSE_HTML.replace(b"schema.png", b"autre.png"), "schema.png"),
    ],
)
def test_invalid_course_files_are_refused_like_for_the_admin(
    app,
    log_in,
    assign_teacher_group,
    teaching_data,
    make_png,
    count_rows,
    upload_folder,
    html,
    media_name,
):
    test_client, _ = teacher_with_groups(
        app, log_in, assign_teacher_group, teaching_data["group_a"]
    )
    token = csrf_token_of(test_client, COURSE_IMPORT_URL)
    form = course_form(token, make_png, [teaching_data["group_a"]], html)
    form["media_files"] = [(io.BytesIO(make_png()), media_name)]
    rows_before = count_rows()

    response = post_course(test_client, form)

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert "Refusé" in response.get_data(as_text=True)
    assert count_rows() == rows_before
    assert stored_files(upload_folder) == []


@pytest.mark.parametrize("token", [None, "", "jeton-forge"])
@pytest.mark.parametrize("has_group", [True, False])
def test_course_import_without_a_valid_csrf_token_writes_nothing(
    app,
    log_in,
    assign_teacher_group,
    teaching_data,
    make_png,
    count_rows,
    upload_folder,
    token,
    has_group,
):
    group_ids = [teaching_data["group_a"]] if has_group else []
    test_client, _ = teacher_with_groups(
        app, log_in, assign_teacher_group, *group_ids
    )
    csrf_token_of(test_client, COURSE_IMPORT_URL)
    rows_before = count_rows()

    response = post_course(
        test_client,
        course_form(token, make_png, [teaching_data["group_a"]]),
    )

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert str(escape(messages.COURSE_IMPORT_CSRF_ERROR)) in (
        response.get_data(as_text=True)
    )
    assert count_rows() == rows_before
    assert not upload_folder.exists()


def test_teacher_course_import_storage_failure_writes_nothing(
    app,
    log_in,
    assign_teacher_group,
    teaching_data,
    make_png,
    count_rows,
    upload_folder,
    monkeypatch,
):
    def failing_rename(source, target):
        raise OSError("disque indisponible")

    test_client, _ = teacher_with_groups(
        app, log_in, assign_teacher_group, teaching_data["group_a"]
    )
    token = csrf_token_of(test_client, COURSE_IMPORT_URL)
    monkeypatch.setattr(
        "backend.services.course_import.os.rename", failing_rename
    )
    rows_before = count_rows()

    response = post_course(
        test_client,
        course_form(token, make_png, [teaching_data["group_a"]]),
    )

    assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
    assert count_rows() == rows_before
    assert stored_files(upload_folder) == []


def test_teacher_cannot_use_the_admin_course_import_nor_publish(
    app, log_in, assign_teacher_group, teaching_data, make_png, count_rows
):
    test_client, _ = teacher_with_groups(
        app, log_in, assign_teacher_group, teaching_data["group_a"]
    )
    token = csrf_token_of(test_client, COURSE_IMPORT_URL)
    rows_before = count_rows()

    imported = test_client.post(
        "/admin/cours/import",
        data=course_form(token, make_png, [teaching_data["group_a"]]),
        content_type="multipart/form-data",
    )
    published = test_client.post(
        f"/admin/cours/{teaching_data['draft']}/statut",
        data={"csrf_token": token},
    )

    assert imported.status_code == HTTPStatus.FORBIDDEN
    assert published.status_code == HTTPStatus.FORBIDDEN
    assert count_rows() == rows_before


@pytest.mark.parametrize(
    ("url", "form"),
    [
        (
            "/admin/utilisateurs/import",
            {"csv_file": (io.BytesIO(b"email\n"), "comptes.csv")},
        ),
        ("/admin/groupes/attribuer-professeur", {"group_id": "1"}),
        ("/admin/groupes/retirer-professeur", {"group_id": "1"}),
    ],
)
def test_teacher_cannot_import_accounts_nor_assign_groups(
    app,
    log_in,
    assign_teacher_group,
    teaching_data,
    database_content,
    url,
    form,
):
    test_client, teacher_id = teacher_with_groups(
        app, log_in, assign_teacher_group, teaching_data["group_a"]
    )
    token = csrf_token_of(test_client)
    content_before = database_content()

    response = test_client.post(
        url,
        data={**form, "csrf_token": token, "teacher_id": str(teacher_id)},
        content_type="multipart/form-data",
    )

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert database_content() == content_before


# --- Assistance : ses propres tickets ---------------------------------------


def test_teacher_opens_a_ticket_in_its_own_name(
    app, log_in, create_user, database_file
):
    test_client = app.test_client()
    teacher_id = log_in(test_client, level=TEACHER)
    other_id = create_user(email="autre@epitech.eu", level=STUDENT)
    token = csrf_token_of(test_client)

    response = test_client.post(
        ASSISTANCE_URL,
        data={
            **VALID_TICKET,
            "csrf_token": token,
            "user_id": str(other_id),
            "author_id": str(other_id),
        },
    )

    assert response.status_code == HTTPStatus.SEE_OTHER
    assert response.headers["Location"] == ASSISTANCE_URL
    assert tickets_of(database_file) == [
        (
            teacher_id,
            VALID_TICKET["subject"],
            teacher_id,
            VALID_TICKET["description"],
        )
    ]
    confirmation = page_text(test_client, ASSISTANCE_URL)
    assert "TK-001" in confirmation and "bien été envoyée" in confirmation
    # la confirmation n'est montrée qu'une fois (flash)
    assert "bien été envoyée" not in page_text(test_client, ASSISTANCE_URL)


def test_active_ticket_is_labelled_like_in_the_other_spaces(app, log_in):
    # audit E2E (B-12) : la liste du professeur affichait « En cours » pour
    # un ticket actif, l'élève et le détail affichent le même mot ; depuis le
    # lot « tickets administrateur », ce mot (« Actif ») vient d'un macro
    # unique, partagé par les trois espaces
    test_client = app.test_client()
    log_in(test_client, level=TEACHER)
    test_client.post(
        ASSISTANCE_URL,
        data={**VALID_TICKET, "csrf_token": csrf_token_of(test_client)},
    )

    listing = page_text(test_client, ASSISTANCE_URL)
    detail = page_text(test_client, f"{ASSISTANCE_URL}/1")

    status = re.search(
        r'<span class="badge" data-variant="warning">\s*(\S+)\s*</span>', listing
    )
    assert status.group(1) == "Actif"
    assert "Actif" in detail


def test_reloading_after_a_ticket_never_creates_a_duplicate(
    app, log_in, database_file
):
    # trouvé au test manuel : la page du POST, rechargée, renvoyait le
    # formulaire et créait un second ticket
    test_client = client_as(app, log_in, TEACHER)
    token = csrf_token_of(test_client)

    response = test_client.post(
        ASSISTANCE_URL,
        data={**VALID_TICKET, "csrf_token": token},
        follow_redirects=True,
    )

    assert response.status_code == HTTPStatus.OK
    assert response.request.method == "GET"
    assert len(tickets_of(database_file)) == 1


@pytest.mark.parametrize(
    "field_values",
    [
        {"subject": "Aide"},
        {"category": "pirate"},
        {"description": "Court"},
        {"subject": "S" * 151},
        {"description": "D" * 5001},
    ],
)
def test_invalid_ticket_is_refused_without_writing(
    app, log_in, database_file, field_values
):
    test_client = client_as(app, log_in, TEACHER)
    token = csrf_token_of(test_client)

    response = test_client.post(
        ASSISTANCE_URL,
        data={**VALID_TICKET, **field_values, "csrf_token": token},
    )

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert str(escape(messages.SUPPORT_MISSING_FIELDS_ERROR)) in (
        response.get_data(as_text=True)
    )
    assert tickets_of(database_file) == []


@pytest.mark.parametrize("token", [None, "", "jeton-forge"])
def test_ticket_without_a_valid_csrf_token_writes_nothing(
    app, log_in, database_file, token
):
    test_client = client_as(app, log_in, TEACHER)
    csrf_token_of(test_client)
    form = dict(VALID_TICKET)
    if token is not None:
        form["csrf_token"] = token

    response = test_client.post(ASSISTANCE_URL, data=form)

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert tickets_of(database_file) == []


def test_ticket_storage_failure_writes_nothing(
    app, log_in, database_file, monkeypatch
):
    test_client = client_as(app, log_in, TEACHER)
    token = csrf_token_of(test_client)
    real_load_query = load_query

    def failing_message_query(name):
        if name == "tickets/insert_ticket_message":
            return "INSERT INTO table_inconnue VALUES (:ticket_id)"
        return real_load_query(name)

    monkeypatch.setattr(
        "backend.services.support_tickets.load_query", failing_message_query
    )

    response = test_client.post(
        ASSISTANCE_URL, data={**VALID_TICKET, "csrf_token": token}
    )

    assert response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR
    assert str(escape(messages.SUPPORT_TICKET_STORAGE_ERROR)) in (
        response.get_data(as_text=True)
    )
    assert tickets_of(database_file) == []


def test_teacher_reads_its_ticket_and_the_admin_reply(
    app, log_in, create_user, database_file
):
    test_client = app.test_client()
    teacher_id = log_in(test_client, level=TEACHER)
    admin_id = create_user(email="admin@epitech.eu", level=ADMIN)
    ticket_id = open_ticket(database_file, teacher_id)
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                load_query("tickets/insert_ticket_message"),
                {
                    "ticket_id": ticket_id,
                    "author_id": admin_id,
                    "message": "Votre groupe est attribué.",
                },
            )

    text = page_text(test_client, f"{ASSISTANCE_URL}/{ticket_id}")

    assert "Ticket existant" in text and "Votre groupe est attribué." in text
    assert "(Administrateur)" in text
    assert forms_other_than_logout(text) == []
    assert "/admin/" not in text
    assert f"{ASSISTANCE_URL}/{ticket_id}" in page_text(
        test_client, ASSISTANCE_URL
    )


@pytest.mark.parametrize("owner_level", [STUDENT, TEACHER])
def test_ticket_of_another_user_is_not_found(
    app, log_in, create_user, database_file, owner_level
):
    owner_id = create_user(email="proprietaire@epitech.eu", level=owner_level)
    ticket_id = open_ticket(database_file, owner_id, "Ticket privé")
    test_client = client_as(app, log_in, TEACHER)

    detail = test_client.get(f"{ASSISTANCE_URL}/{ticket_id}")
    listing = page_text(test_client, ASSISTANCE_URL)

    assert detail.status_code == HTTPStatus.NOT_FOUND
    assert "Ticket privé" not in detail.get_data(as_text=True)
    assert "Ticket privé" not in listing


@pytest.mark.parametrize("ticket_id", ["999", "0", "abc", "-1", "9" * 19])
def test_unknown_or_malformed_ticket_is_not_found(app, log_in, ticket_id):
    test_client = client_as(app, log_in, TEACHER)

    response = test_client.get(f"{ASSISTANCE_URL}/{ticket_id}")

    assert response.status_code == HTTPStatus.NOT_FOUND


@pytest.mark.parametrize("action", ["repondre", "resoudre"])
def test_teacher_cannot_reply_to_or_resolve_its_own_ticket_as_admin(
    app, log_in, database_file, database_content, action
):
    test_client = app.test_client()
    teacher_id = log_in(test_client, level=TEACHER)
    ticket_id = open_ticket(database_file, teacher_id)
    token = csrf_token_of(test_client)
    content_before = database_content()

    response = test_client.post(
        f"/admin/tickets/{ticket_id}/{action}",
        data={"message": "Réponse", "csrf_token": token},
    )

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert database_content() == content_before


@pytest.mark.parametrize("level", OTHER_ROLES)
@pytest.mark.parametrize(
    ("url", "form"),
    [
        (ASSISTANCE_URL, VALID_TICKET),
        (COURSE_IMPORT_URL, {"title": "Pirate", "group_ids": "1"}),
    ],
)
def test_other_roles_cannot_post_in_the_teacher_space(
    app, log_in, database_content, teaching_data, level, url, form
):
    test_client = client_as(app, log_in, level)
    with test_client.session_transaction() as session:
        session[SESSION_CSRF_TOKEN_KEY] = "jeton"
    content_before = database_content()

    response = test_client.post(url, data={**form, "csrf_token": "jeton"})

    if level is ANONYMOUS:
        assert response.headers["Location"] == LOGIN_URL
    else:
        assert response.status_code == HTTPStatus.FORBIDDEN
    assert database_content() == content_before


def forms_other_than_logout(page):
    # la barre latérale porte toujours le formulaire POST « Déconnexion »
    return re.findall(r"<form(?![^>]*class=\"logout-form\")", page)
