"""Vérifie le changement de groupe d'un élève et le retrait d'un cours d'un groupe (SCRUM-10)."""

from contextlib import closing
from http import HTTPStatus

import pytest
from markupsafe import escape

from backend import messages
from backend.security import SESSION_CSRF_TOKEN_KEY, UserLevel
from common.data_query import load_query
from common.database import get_connection

CHANGE_GROUP_URL = "/admin/utilisateurs/changer-groupe"
REMOVE_COURSE_URL = "/admin/groupes/retirer-cours"
UNKNOWN_PUBLIC_ID = "0" * 32


@pytest.fixture
def school(database_file, create_user):
    # Web A et Web B ; un cours publié de Web A (une leçon, un QCM) ; un élève
    # de Web A qui a terminé la leçon et soumis le QCM ; un professeur
    student_id = create_user(email="eleve@epitech.eu")
    teacher_id = create_user(email="prof@epitech.eu", level=UserLevel.TEACHER)
    with closing(get_connection(database_file)) as connection, connection:

        def run(name, values):
            return connection.execute(load_query(name), values)

        group_a = run("groups/insert_group", {"name": "Web A"}).lastrowid
        group_b = run("groups/insert_group", {"name": "Web B"}).lastrowid
        run("users/update_user_group", {"id": student_id, "group_id": group_a})
        course_id = run(
            "courses/insert_course",
            {"title": "Python", "description": None, "category": None},
        ).lastrowid
        run("courses/update_course_publication",
            {"id": course_id, "is_published": 1})
        run("courses/insert_group_course",
            {"group_id": group_a, "course_id": course_id,
             "available_at": None})
        lesson_id = run(
            "lessons/insert_lesson",
            {"course_id": course_id, "title": "Variables",
             "html_content": "<p>Bases</p>", "kind": "normal",
             "unlock_threshold": None},
        ).lastrowid
        quiz_id = run(
            "qcm/insert_quiz",
            {"course_id": course_id, "title": "QCM final",
             "pass_threshold": 70, "is_retakable": 1},
        ).lastrowid
        run("steps/insert_course_step",
            {"course_id": course_id, "position": 1, "lesson_id": lesson_id,
             "quiz_id": None})
        run("steps/insert_course_step",
            {"course_id": course_id, "position": 2, "lesson_id": None,
             "quiz_id": quiz_id})
        connection.execute(
            "INSERT INTO lesson_completions (user_id, lesson_id) VALUES (?, ?)",
            (student_id, lesson_id),
        )
        connection.execute(
            "INSERT INTO attempts (user_id, quiz_id, submitted_at, "
            "score_percent, passed, pass_threshold_at_submission) "
            "VALUES (?, ?, CURRENT_TIMESTAMP, 80, 1, 70)",
            (student_id, quiz_id),
        )
        public_ids = dict(
            connection.execute("SELECT id, public_id FROM users").fetchall()
        )
    return {
        "group_a": group_a,
        "group_b": group_b,
        "course": course_id,
        "student": student_id,
        "student_public_id": public_ids[student_id],
        "teacher_public_id": public_ids[teacher_id],
    }


def client_as(app, log_in, level):
    test_client = app.test_client()
    if level is not None:
        log_in(test_client, level=level)
    return test_client


def with_csrf(test_client, form):
    with test_client.session_transaction() as session:
        token = session.setdefault(SESSION_CSRF_TOKEN_KEY, "jeton-valide")
    return {**form, "csrf_token": token}


@pytest.fixture
def admin(app, log_in):
    return client_as(app, log_in, UserLevel.ADMIN)


def shown(response, message):
    return str(escape(message)) in response.get_data(as_text=True)


def post(test_client, url, form):
    return test_client.post(
        url, data=with_csrf(test_client, form), follow_redirects=True
    )


def read(database_file, sql, values=()):
    with closing(get_connection(database_file)) as connection:
        return [tuple(row) for row in connection.execute(sql, values)]


def student_group(database_file, school):
    return read(
        database_file, "SELECT group_id FROM users WHERE id = ?",
        (school["student"],),
    )[0][0]


def student_history(database_file, school):
    return (
        read(database_file,
             "SELECT quiz_id, score_percent, passed FROM attempts "
             "WHERE user_id = ?", (school["student"],)),
        read(database_file,
             "SELECT lesson_id FROM lesson_completions WHERE user_id = ?",
             (school["student"],)),
    )


def group_form(school, student_public_id=None, group_key="group_b"):
    return {
        "student_public_id": student_public_id or school["student_public_id"],
        "group_id": school[group_key],
    }


def test_admin_changes_the_group_of_a_student_and_keeps_its_history(
    admin, school, database_file
):
    history_before = student_history(database_file, school)

    response = post(admin, CHANGE_GROUP_URL, group_form(school))

    assert response.status_code == HTTPStatus.OK
    assert shown(response, messages.ADMIN_STUDENT_GROUP_CHANGED_MESSAGE)
    assert student_group(database_file, school) == school["group_b"]
    assert student_history(database_file, school) == history_before
    assert history_before[0] and history_before[1]


@pytest.mark.parametrize("who", ["unknown_student", "teacher"])
def test_change_is_refused_for_a_non_student(
    admin, school, database_file, who
):
    public_id = (
        UNKNOWN_PUBLIC_ID if who == "unknown_student"
        else school["teacher_public_id"]
    )

    response = post(admin, CHANGE_GROUP_URL, group_form(school, public_id))

    assert shown(response, messages.ADMIN_STUDENT_GROUP_NOT_FOUND_ERROR)
    assert student_group(database_file, school) == school["group_a"]
    assert read(
        database_file, "SELECT COUNT(*) FROM users WHERE group_id IS NOT NULL"
    ) == [(1,)]


def test_change_to_an_unknown_group_is_refused(admin, school, database_file):
    form = {"student_public_id": school["student_public_id"],
            "group_id": "999"}

    response = post(admin, CHANGE_GROUP_URL, form)

    assert shown(response, messages.ADMIN_STUDENT_GROUP_NOT_FOUND_ERROR)
    assert student_group(database_file, school) == school["group_a"]


def test_change_to_the_same_group_is_reported_unchanged(
    admin, school, database_file
):
    response = post(
        admin, CHANGE_GROUP_URL, group_form(school, group_key="group_a")
    )

    assert shown(response, messages.ADMIN_STUDENT_GROUP_UNCHANGED_MESSAGE)
    assert student_group(database_file, school) == school["group_a"]


@pytest.mark.parametrize(
    "form",
    [
        {"student_public_id": "pas-un-identifiant", "group_id": "1"},
        {"student_public_id": UNKNOWN_PUBLIC_ID, "group_id": "-1"},
        {},
    ],
)
def test_malformed_change_form_is_refused(admin, school, database_file, form):
    response = post(admin, CHANGE_GROUP_URL, form)

    assert shown(response, messages.ADMIN_INVALID_FORM_ERROR)
    assert student_group(database_file, school) == school["group_a"]


def test_users_page_shows_the_group_form_for_students_only(admin, school):
    page = admin.get("/admin/utilisateurs").get_data(as_text=True)

    assert page.count('name="student_public_id"') == 1
    assert f'value="{school["student_public_id"]}"' in page
    # l'identifiant du professeur n'apparaît que dans son formulaire de
    # réinitialisation du mot de passe, pas dans un formulaire de groupe
    assert page.count(f'value="{school["teacher_public_id"]}"') == 1
    assert f'name="user_public_id" value="{school["teacher_public_id"]}"' in page


def test_admin_removes_a_course_from_a_group_and_keeps_the_history(
    admin, school, database_file
):
    history_before = student_history(database_file, school)

    response = post(
        admin, REMOVE_COURSE_URL,
        {"group_id": school["group_a"], "course_id": school["course"]},
    )

    assert shown(response, messages.ADMIN_COURSE_REMOVED_MESSAGE)
    assert read(database_file, "SELECT COUNT(*) FROM group_courses") == [(0,)]
    assert student_history(database_file, school) == history_before
    assert read(database_file, "SELECT COUNT(*) FROM courses") == [(1,)]


def test_removal_of_an_unknown_association_is_refused(
    admin, school, database_file
):
    response = post(
        admin, REMOVE_COURSE_URL,
        {"group_id": school["group_b"], "course_id": school["course"]},
    )

    assert shown(response, messages.ADMIN_SCHEDULE_NOT_FOUND_ERROR)
    assert read(database_file, "SELECT COUNT(*) FROM group_courses") == [(1,)]


def test_courses_page_shows_a_remove_button(admin, school):
    page = admin.get("/admin/cours-groupes").get_data(as_text=True)

    assert REMOVE_COURSE_URL in page
    assert "Retirer" in page


@pytest.mark.parametrize("level", [UserLevel.STUDENT, UserLevel.TEACHER])
@pytest.mark.parametrize("url", [CHANGE_GROUP_URL, REMOVE_COURSE_URL])
def test_other_roles_are_refused(
    app, log_in, school, database_file, level, url
):
    test_client = client_as(app, log_in, level)
    form = {**group_form(school), "course_id": school["course"],
            "group_id": school["group_a"]}

    response = test_client.post(url, data=with_csrf(test_client, form))

    assert response.status_code == HTTPStatus.FORBIDDEN
    assert student_group(database_file, school) == school["group_a"]
    assert read(database_file, "SELECT COUNT(*) FROM group_courses") == [(1,)]


@pytest.mark.parametrize(
    ("url", "form_key"),
    [(CHANGE_GROUP_URL, "change"), (REMOVE_COURSE_URL, "remove")],
)
def test_post_without_csrf_token_is_refused(
    admin, school, database_file, url, form_key
):
    form = (
        group_form(school) if form_key == "change"
        else {"group_id": school["group_a"], "course_id": school["course"]}
    )

    response = admin.post(url, data=form)

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert student_group(database_file, school) == school["group_a"]
    assert read(database_file, "SELECT COUNT(*) FROM group_courses") == [(1,)]


def test_courses_page_has_a_navigation_to_each_section(admin, school):
    page = admin.get("/admin/cours-groupes").get_data(as_text=True)

    for anchor in ("section-cours", "section-creer-groupe", "section-groupes",
                   "section-associer", "section-ouvertures", "section-professeurs"):
        assert f'href="#{anchor}"' in page
        assert f'id="{anchor}"' in page
