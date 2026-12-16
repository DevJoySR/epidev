"""Vérifie les requêtes SQL du dossier `queries/certificates/` sur une base temporaire."""

import sqlite3

import pytest

from common.data_query import load_query


def insert_certificate(connection, user_id, course_id):
    params = {"user_id": user_id, "course_id": course_id}
    return connection.execute(load_query("certificates/insert_certificate"), params).rowcount


def get_certificate(connection, certificate_id):
    return connection.execute(load_query("certificates/get_certificate_by_id"), {"id": certificate_id}).fetchone()


def list_certificates(connection, user_id):
    return connection.execute(load_query("certificates/list_certificates_by_user"), {"user_id": user_id}).fetchall()


def finish_course(school, student_id, course):
    """Fait tous les blocs du cours : la leçon, puis le QCM intermédiaire et le QCM final réussis."""
    school.complete(student_id, course["lesson_id"])
    school.submit(student_id, course["first_quiz_id"], 75, 1)
    school.submit(student_id, course["final_quiz_id"], 85, 1)


def published_course(school, group_id, title="Python"):
    """Un cours publié de trois blocs : leçon, QCM intermédiaire, QCM final."""
    course_id = school.course(title, group_ids=[group_id])
    lesson_id, first_quiz_id, final_quiz_id = school.steps(
        course_id, ("lesson", "Leçon"), ("quiz", "QCM 1"), ("quiz", "QCM final")
    )
    return {"id": course_id, "lesson_id": lesson_id, "first_quiz_id": first_quiz_id, "final_quiz_id": final_quiz_id}


@pytest.fixture
def group_id(school):
    return school.group()


@pytest.fixture
def student_id(school, group_id):
    return school.student(group_id=group_id)


@pytest.fixture
def course(school, group_id):
    return published_course(school, group_id)


def test_insert_certificate_accepts_a_student_who_completed_every_step(connection, school, student_id, course):
    finish_course(school, student_id, course)
    assert insert_certificate(connection, student_id, course["id"]) == 1


def test_insert_certificate_refuses_a_student_without_any_step_done(connection, student_id, course):
    assert insert_certificate(connection, student_id, course["id"]) == 0


def test_insert_certificate_refuses_a_student_who_passed_only_the_final_quiz(connection, school, student_id, course):
    school.submit(student_id, course["final_quiz_id"], 90, 1)
    assert insert_certificate(connection, student_id, course["id"]) == 0


def test_insert_certificate_refuses_a_student_who_failed_the_final_quiz(connection, school, student_id, course):
    school.complete(student_id, course["lesson_id"])
    school.submit(student_id, course["first_quiz_id"], 75, 1)
    school.submit(student_id, course["final_quiz_id"], 40, 0)
    assert insert_certificate(connection, student_id, course["id"]) == 0


def test_insert_certificate_refuses_a_course_without_step(connection, school, group_id, student_id):
    assert insert_certificate(connection, student_id, school.course("Vide", group_ids=[group_id])) == 0


def test_insert_certificate_refuses_a_course_that_is_no_longer_published(connection, school, student_id, course):
    finish_course(school, student_id, course)
    school.run("courses/update_course_publication", {"id": course["id"], "is_published": 0})
    assert insert_certificate(connection, student_id, course["id"]) == 0


def test_insert_certificate_ignores_the_progress_of_another_student(connection, school, group_id, student_id, course):
    finish_course(school, school.student("emma@epitech.eu", group_id=group_id), course)
    assert insert_certificate(connection, student_id, course["id"]) == 0


def test_insert_certificate_twice_keeps_a_single_certificate(connection, school, student_id, course):
    finish_course(school, student_id, course)
    insert_certificate(connection, student_id, course["id"])
    assert insert_certificate(connection, student_id, course["id"]) == 0
    assert connection.execute("SELECT COUNT(*) FROM certificates").fetchone()[0] == 1


def test_get_certificate_returns_its_number_student_public_id_course_and_date(connection, school, student_id, course):
    finish_course(school, student_id, course)
    insert_certificate(connection, student_id, course["id"])
    [certificate_row] = list_certificates(connection, student_id)
    certificate = get_certificate(connection, certificate_row["id"])
    public_id = connection.execute("SELECT public_id FROM users WHERE id = ?", (student_id,)).fetchone()[0]
    assert certificate["certificate_number"] == f"CERT-{certificate_row['id']:03d}"
    assert (certificate["first_name"], certificate["last_name"], certificate["course_title"]) == ("Lucas", "Martin", "Python")
    assert (certificate["user_public_id"], certificate["issued_at"] is not None) == (public_id, True)


def test_get_certificate_returns_the_best_submitted_score_of_the_final_quiz(connection, school, student_id, course):
    finish_course(school, student_id, course)
    school.submit(student_id, course["final_quiz_id"], 95, 1)
    school.submit(student_id, course["first_quiz_id"], 100, 1)
    insert_certificate(connection, student_id, course["id"])
    [certificate_row] = list_certificates(connection, student_id)
    assert get_certificate(connection, certificate_row["id"])["best_score_percent"] == 95


def test_get_unknown_certificate_returns_none(connection):
    assert get_certificate(connection, 999) is None


def test_list_certificates_is_empty_without_certificate(connection, student_id):
    assert list_certificates(connection, student_id) == []


def test_list_certificates_only_returns_the_student_certificates(connection, school, group_id, student_id, course):
    classmate_id = school.student("emma@epitech.eu", group_id=group_id)
    finish_course(school, classmate_id, course)
    insert_certificate(connection, classmate_id, course["id"])
    assert list_certificates(connection, student_id) == []


def test_list_certificates_returns_the_newest_first(connection, school, group_id, student_id, course):
    algo_course = published_course(school, group_id, "Algo")
    for finished_course in (course, algo_course):
        finish_course(school, student_id, finished_course)
        insert_certificate(connection, student_id, finished_course["id"])
    connection.execute("UPDATE certificates SET issued_at = '2026-10-20 10:00:00' WHERE course_id = ?", (course["id"],))
    connection.execute("UPDATE certificates SET issued_at = '2026-10-26 10:00:00' WHERE course_id = ?", (algo_course["id"],))
    assert [row["course_title"] for row in list_certificates(connection, student_id)] == ["Algo", "Python"]


def get_own_certificate(connection, certificate_id, user_id):
    params = {"id": certificate_id, "user_id": user_id}
    return connection.execute(load_query("certificates/get_certificate_by_id_and_user"), params).fetchone()


def test_get_certificate_by_id_and_user_returns_the_certificate_of_its_student(connection, school, student_id, course):
    finish_course(school, student_id, course)
    insert_certificate(connection, student_id, course["id"])
    [row] = list_certificates(connection, student_id)
    certificate = get_own_certificate(connection, row["id"], student_id)
    assert (certificate["certificate_number"], certificate["course_title"], certificate["best_score_percent"]) == (
        "CERT-001", "Python", 85
    )


def test_get_certificate_by_id_and_user_hides_the_certificate_of_another_student(connection, school, group_id, student_id, course):
    finish_course(school, student_id, course)
    insert_certificate(connection, student_id, course["id"])
    [row] = list_certificates(connection, student_id)
    classmate_id = school.student("classmate@epitech.eu", group_id=group_id)
    assert get_own_certificate(connection, row["id"], classmate_id) is None


def test_insert_certificate_refuses_a_course_without_final_quiz_even_at_100_percent(connection, school, group_id, student_id):
    # décision du 20/10 : un cours se valide par son QCM final ; sans lui, rien n'est délivré
    course_id = school.course("Sans QCM", group_ids=[group_id])
    lesson_id, = school.steps(course_id, ("lesson", "Leçon"))
    school.complete(student_id, lesson_id)
    assert insert_certificate(connection, student_id, course_id) == 0


def test_insert_certificate_refuses_a_course_whose_last_block_is_a_lesson(connection, school, group_id, student_id):
    course_id = school.course("QCM puis leçon", group_ids=[group_id])
    quiz_id, lesson_id = school.steps(course_id, ("quiz", "QCM"), ("lesson", "Leçon"))
    school.submit(student_id, quiz_id, 90, 1)
    school.complete(student_id, lesson_id)
    assert insert_certificate(connection, student_id, course_id) == 0


def test_insert_certificate_freezes_the_best_final_score_at_issue_time(connection, school, student_id, course):
    finish_course(school, student_id, course)
    school.submit(student_id, course["final_quiz_id"], 92, 1)
    insert_certificate(connection, student_id, course["id"])
    school.submit(student_id, course["final_quiz_id"], 100, 1)
    school.submit(student_id, course["final_quiz_id"], 10, 0)
    [row] = list_certificates(connection, student_id)
    assert row["final_score_percent"] == 92
    assert get_certificate(connection, row["id"])["best_score_percent"] == 92


def test_certificate_keeps_its_score_when_the_course_changes_afterwards(connection, school, student_id, course):
    finish_course(school, student_id, course)
    insert_certificate(connection, student_id, course["id"])
    [row] = list_certificates(connection, student_id)
    # un nouveau QCM devient le QCM final : le meilleur score « du QCM final » vide, celui du certificat reste
    school.step(course["id"], 4, quiz_id=school.quiz(course["id"], "Nouveau QCM final"))
    school.run("courses/update_course_publication", {"id": course["id"], "is_published": 0})
    assert get_certificate(connection, row["id"])["best_score_percent"] == 85
    assert [r["course_title"] for r in list_certificates(connection, student_id)] == ["Python"]


def test_certificate_without_frozen_score_falls_back_to_the_current_best_score(connection, school, student_id, course):
    finish_course(school, student_id, course)
    insert_certificate(connection, student_id, course["id"])
    connection.execute("UPDATE certificates SET final_score_percent = NULL")
    [row] = list_certificates(connection, student_id)
    assert row["final_score_percent"] is None
    assert get_certificate(connection, row["id"])["best_score_percent"] == 85
    assert get_own_certificate(connection, row["id"], student_id)["best_score_percent"] == 85


def test_certificate_score_is_stored_between_0_and_100(connection, school, student_id, course):
    finish_course(school, student_id, course)
    insert_certificate(connection, student_id, course["id"])
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("UPDATE certificates SET final_score_percent = 150")


def status_of_courses(connection, user_id):
    rows = connection.execute(
        load_query("certificates/list_course_certificate_status_by_user"), {"user_id": user_id}
    ).fetchall()
    return {row["course_title"]: row for row in rows}


def test_course_certificate_status_lists_each_accessible_course_with_its_certificate(connection, school, group_id, student_id, course):
    finish_course(school, student_id, course)
    insert_certificate(connection, student_id, course["id"])
    school.course("Algo", group_ids=[group_id])
    school.course("Brouillon", group_ids=[group_id], is_published=0)
    courses = status_of_courses(connection, student_id)
    assert sorted(courses) == ["Algo", "Python"]
    assert (courses["Python"]["certificate_number"], courses["Python"]["is_completed"], courses["Python"]["progress_percent"]) == ("CERT-001", 1, 100)
    assert (courses["Algo"]["certificate_id"], courses["Algo"]["certificate_number"], courses["Algo"]["issued_at"]) == (None, None, None)


def test_course_certificate_status_ignores_the_certificate_of_another_student(connection, school, group_id, student_id, course):
    classmate_id = school.student("emma@epitech.eu", group_id=group_id)
    finish_course(school, classmate_id, course)
    insert_certificate(connection, classmate_id, course["id"])
    assert status_of_courses(connection, student_id)["Python"]["certificate_id"] is None


def test_course_certificate_status_marks_a_finished_course_without_certificate(connection, school, group_id, student_id):
    course_id = school.course("Sans QCM", group_ids=[group_id])
    lesson_id, = school.steps(course_id, ("lesson", "Leçon"))
    school.complete(student_id, lesson_id)
    row = status_of_courses(connection, student_id)["Sans QCM"]
    assert (row["is_completed"], row["certificate_id"]) == (1, None)


def test_is_certifiable_follows_the_conditions_of_insert_certificate(connection, school, group_id, student_id, course):
    # cours sans QCM final, à 100 %
    lessons_only_id = school.course("Sans QCM", group_ids=[group_id])
    lesson_id, = school.steps(lessons_only_id, ("lesson", "Leçon"))
    school.complete(student_id, lesson_id)
    # cours avec QCM final raté
    failed_course = published_course(school, group_id, "Raté")
    school.complete(student_id, failed_course["lesson_id"])
    school.submit(student_id, failed_course["first_quiz_id"], 75, 1)
    school.submit(student_id, failed_course["final_quiz_id"], 20, 0)
    # cours terminé avec QCM final réussi
    finish_course(school, student_id, course)

    courses = status_of_courses(connection, student_id)

    assert {title: row["is_certifiable"] for title, row in courses.items()} == {
        "Python": 1, "Sans QCM": 0, "Raté": 0
    }
    for title, row in courses.items():
        assert insert_certificate(connection, student_id, row["course_id"]) == row["is_certifiable"], title
    assert status_of_courses(connection, student_id)["Python"]["certificate_id"] is not None
