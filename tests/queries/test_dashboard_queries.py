"""Vérifie les requêtes SQL du dossier `queries/dashboard/` (indicateurs admin et professeur) sur une base temporaire."""

import pytest

from common.data_query import load_query

CURRENT_MONTH = "2026-10"
DATE_IN_CURRENT_MONTH = "2026-10-15 10:00:00"
DATE_IN_PREVIOUS_MONTH = "2026-09-15 10:00:00"
FUTURE_DATE = "2999-01-01 00:00:00"


def get_admin_summary(connection):
    return connection.execute(load_query("dashboard/get_dashboard_summary"), {"month": CURRENT_MONTH}).fetchone()


def get_admin_dashboard_statistics(connection):
    return connection.execute(
        load_query("dashboard/get_admin_dashboard_statistics")
    ).fetchone()


def get_admin_quiz_outcomes(connection):
    return connection.execute(
        load_query("dashboard/get_admin_quiz_outcomes")
    ).fetchone()


def list_admin_quiz_score_bands(connection):
    return connection.execute(
        load_query("dashboard/list_admin_quiz_score_bands")
    ).fetchall()


def get_teacher_summary(connection, teacher_id):
    params = {"user_id": teacher_id, "month": CURRENT_MONTH}
    return connection.execute(load_query("dashboard/get_dashboard_summary_by_teacher"), params).fetchone()


def list_group_progress(connection, teacher_id):
    return connection.execute(load_query("dashboard/list_group_progress_by_teacher"), {"user_id": teacher_id}).fetchall()


def insert_ticket(school, student_id, created_at=DATE_IN_CURRENT_MONTH):
    ticket_id = school.run("tickets/insert_ticket", {"user_id": student_id, "subject": "Aide", "category": None}).lastrowid
    school.connection.execute("UPDATE tickets SET created_at = ? WHERE id = ?", (created_at, ticket_id))
    return ticket_id


def two_step_course(school, group_ids, title="Python"):
    """Crée un cours publié de deux blocs (leçon, QCM final) ; retourne le cours et ses deux blocs."""
    course_id = school.course(title, group_ids=group_ids)
    lesson_id, quiz_id = school.steps(course_id, ("lesson", "Leçon"), ("quiz", "QCM final"))
    return course_id, lesson_id, quiz_id


@pytest.fixture
def group_id(school):
    return school.group()


def test_get_admin_summary_counts_zero_without_data(connection):
    assert tuple(get_admin_summary(connection)) == (0, 0, 0, 0, 0, 0, 0, 0)


def test_get_admin_dashboard_statistics_counts_all_roles_and_course_states(
    connection, school, group_id
):
    school.student(group_id=group_id)
    school.teacher(group_ids=[group_id])
    school.user("admin@epitech.eu", level=2)
    school.course("Publié", group_ids=[group_id])
    school.course("Brouillon", group_ids=[group_id], is_published=0)

    statistics = get_admin_dashboard_statistics(connection)

    assert tuple(statistics) == (3, 1, 1, 1, 2, 1, 1, 1)


def test_admin_quiz_charts_count_only_submitted_attempts(
    connection, school, group_id
):
    student_id = school.student(group_id=group_id)
    _, _, quiz_id = two_step_course(school, [group_id])
    school.submit(student_id, quiz_id, 19, 0)
    school.submit(student_id, quiz_id, 70, 1)
    school.submit(student_id, quiz_id, 100, 1)
    school.start(student_id, quiz_id)

    outcomes = get_admin_quiz_outcomes(connection)
    score_bands = list_admin_quiz_score_bands(connection)

    assert tuple(outcomes) == (3, 2, 1)
    assert [
        (band["label"], band["attempt_count"])
        for band in score_bands
        if band["attempt_count"]
    ] == [("0–19 %", 1), ("70–79 %", 1), ("90–100 %", 1)]


def test_get_admin_summary_counts_only_students_as_learners(connection, school, group_id):
    school.student(group_id=group_id)
    school.teacher()
    school.user("admin@epitech.eu", level=2)
    assert get_admin_summary(connection)["student_count"] == 1


def test_get_admin_summary_counts_new_students_of_the_month_only(connection, school, group_id):
    school.student("new@epitech.eu", group_id=group_id, created_at=DATE_IN_CURRENT_MONTH)
    school.student("old@epitech.eu", group_id=group_id, created_at=DATE_IN_PREVIOUS_MONTH)
    summary = get_admin_summary(connection)
    assert (summary["student_count"], summary["new_student_count"]) == (2, 1)


def test_get_admin_summary_counts_only_published_courses_as_active(connection, school):
    school.course("Python")
    school.course("Brouillon", is_published=0)
    assert get_admin_summary(connection)["active_course_count"] == 1


def test_get_admin_summary_counts_new_published_courses_of_the_month_only(connection, school):
    school.course("Récent", created_at=DATE_IN_CURRENT_MONTH)
    school.course("Ancien", created_at=DATE_IN_PREVIOUS_MONTH)
    school.course("Brouillon", is_published=0, created_at=DATE_IN_CURRENT_MONTH)
    assert get_admin_summary(connection)["new_course_count"] == 1


def test_get_admin_summary_counts_submitted_attempts_and_ignores_attempts_in_progress(connection, school, group_id):
    student_id = school.student(group_id=group_id)
    _, _, quiz_id = two_step_course(school, [group_id])
    school.submit(student_id, quiz_id, 30, 0)
    school.submit(student_id, quiz_id, 90, 1)
    school.start(student_id, quiz_id)
    assert get_admin_summary(connection)["completed_quiz_count"] == 2


def test_get_admin_summary_counts_attempts_submitted_this_month_only(connection, school, group_id):
    student_id = school.student(group_id=group_id)
    _, _, quiz_id = two_step_course(school, [group_id])
    school.submit(student_id, quiz_id, 90, 1, DATE_IN_CURRENT_MONTH)
    school.submit(student_id, quiz_id, 90, 1, DATE_IN_PREVIOUS_MONTH)
    summary = get_admin_summary(connection)
    assert (summary["completed_quiz_count"], summary["completed_quiz_count_this_month"]) == (2, 1)


def test_get_admin_summary_counts_active_tickets_and_new_tickets_of_the_month(connection, school, group_id):
    student_id = school.student(group_id=group_id)
    insert_ticket(school, student_id, DATE_IN_CURRENT_MONTH)
    insert_ticket(school, student_id, DATE_IN_PREVIOUS_MONTH)
    resolved_ticket_id = insert_ticket(school, student_id, DATE_IN_CURRENT_MONTH)
    school.run("tickets/update_ticket_status", {"id": resolved_ticket_id, "status": "resolved"})
    summary = get_admin_summary(connection)
    assert (summary["active_ticket_count"], summary["new_ticket_count"]) == (2, 2)


def test_get_teacher_summary_is_limited_to_the_teacher_groups(connection, school, group_id):
    other_group_id = school.group("Promo B")
    teacher_id = school.teacher(group_ids=[group_id])
    student_id = school.student(group_id=group_id)
    other_student_id = school.student("other@epitech.eu", group_id=other_group_id)
    _, _, quiz_id = two_step_course(school, [group_id, other_group_id])
    school.submit(student_id, quiz_id, 90, 1)
    school.submit(other_student_id, quiz_id, 90, 1)
    summary = get_teacher_summary(connection, teacher_id)
    assert (summary["student_count"], summary["group_count"], summary["submitted_quiz_count"]) == (1, 1, 1)


def test_get_teacher_summary_counts_zero_for_a_teacher_without_group(connection, school):
    assert tuple(get_teacher_summary(connection, school.teacher())) == (0, 0, 0, 0, None)


def test_get_teacher_summary_counts_attempts_submitted_this_month_only(connection, school, group_id):
    teacher_id = school.teacher(group_ids=[group_id])
    student_id = school.student(group_id=group_id)
    _, _, quiz_id = two_step_course(school, [group_id])
    school.submit(student_id, quiz_id, 90, 1, DATE_IN_CURRENT_MONTH)
    school.submit(student_id, quiz_id, 90, 1, DATE_IN_PREVIOUS_MONTH)
    school.start(student_id, quiz_id)
    summary = get_teacher_summary(connection, teacher_id)
    assert (summary["submitted_quiz_count"], summary["submitted_quiz_count_this_month"]) == (2, 1)


def test_get_teacher_summary_average_counts_courses_not_started_as_zero(connection, school, group_id):
    teacher_id = school.teacher(group_ids=[group_id])
    finished_student_id = school.student("finished@epitech.eu", group_id=group_id)
    school.student("idle@epitech.eu", group_id=group_id)
    _, lesson_id, quiz_id = two_step_course(school, [group_id])
    school.complete(finished_student_id, lesson_id)
    school.submit(finished_student_id, quiz_id, 90, 1)
    assert get_teacher_summary(connection, teacher_id)["average_progress_percent"] == 50


def test_list_group_progress_by_teacher_has_one_row_per_group_and_published_course(connection, school, group_id):
    second_group_id = school.group("Promo B")
    teacher_id = school.teacher(group_ids=[group_id, second_group_id])
    school.course("Python", group_ids=[group_id, second_group_id])
    school.course("Algo", group_ids=[group_id])
    school.course("Brouillon", group_ids=[group_id], is_published=0)
    school.course("Réseau", group_ids=[school.group("Promo C")])
    rows = list_group_progress(connection, teacher_id)
    assert [(row["group_name"], row["course_title"]) for row in rows] == [
        ("Promo A", "Algo"), ("Promo A", "Python"), ("Promo B", "Python")
    ]


def test_list_group_progress_by_teacher_averages_the_students_progress(connection, school, group_id):
    teacher_id = school.teacher(group_ids=[group_id])
    finished_student_id = school.student("finished@epitech.eu", group_id=group_id)
    school.student("idle@epitech.eu", group_id=group_id)
    _, lesson_id, quiz_id = two_step_course(school, [group_id])
    school.complete(finished_student_id, lesson_id)
    school.submit(finished_student_id, quiz_id, 90, 1)
    [row] = list_group_progress(connection, teacher_id)
    assert (row["student_count"], row["average_progress_percent"]) == (2, 50)


def test_list_group_progress_by_teacher_shows_no_progress_before_the_course_opens(connection, school, group_id):
    teacher_id = school.teacher(group_ids=[group_id])
    school.student(group_id=group_id)
    school.course(group_ids=[group_id], available_at=FUTURE_DATE)
    [row] = list_group_progress(connection, teacher_id)
    assert (row["student_count"], row["average_progress_percent"]) == (0, None)


def test_list_group_progress_by_teacher_shows_a_course_of_a_group_without_student(connection, school, group_id):
    teacher_id = school.teacher(group_ids=[group_id])
    school.course(group_ids=[group_id])
    [row] = list_group_progress(connection, teacher_id)
    assert (row["student_count"], row["average_progress_percent"]) == (0, None)


def test_list_group_progress_by_teacher_is_empty_for_a_teacher_without_group(connection, school, group_id):
    school.course(group_ids=[group_id])
    assert list_group_progress(connection, school.teacher()) == []


def list_all_group_progress(connection):
    return connection.execute(load_query("dashboard/list_group_progress")).fetchall()


def list_all_group_lesson_progress(connection):
    return connection.execute(
        load_query("dashboard/list_group_lesson_progress")
    ).fetchall()


def test_list_group_progress_lists_every_group_and_published_course(connection, school, group_id):
    second_group_id = school.group("Promo B")
    school.teacher(group_ids=[group_id])
    school.course("Python", group_ids=[group_id, second_group_id])
    school.course("Algo", group_ids=[second_group_id])
    school.course("Brouillon", group_ids=[group_id], is_published=0)
    rows = list_all_group_progress(connection)
    assert [(row["group_name"], row["course_title"]) for row in rows] == [
        ("Promo A", "Python"), ("Promo B", "Algo"), ("Promo B", "Python")
    ]


def test_list_group_progress_averages_the_students_progress(connection, school, group_id):
    finished_student_id = school.student("finished@epitech.eu", group_id=group_id)
    school.student("idle@epitech.eu", group_id=group_id)
    _, lesson_id, quiz_id = two_step_course(school, [group_id])
    school.complete(finished_student_id, lesson_id)
    school.submit(finished_student_id, quiz_id, 90, 1)
    [row] = list_all_group_progress(connection)
    assert (row["student_count"], row["average_progress_percent"]) == (2, 50)


def test_list_group_progress_shows_no_progress_before_the_course_opens(connection, school, group_id):
    school.student(group_id=group_id)
    school.course(group_ids=[group_id], available_at=FUTURE_DATE)
    [row] = list_all_group_progress(connection)
    assert (row["student_count"], row["average_progress_percent"]) == (0, None)


def test_list_group_lesson_progress_counts_only_lessons_and_averages_students(
    connection, school, group_id
):
    completed_student_id = school.student("completed@epitech.eu", group_id=group_id)
    idle_student_id = school.student("idle@epitech.eu", group_id=group_id)
    course_id = school.course("Python", group_ids=[group_id])
    first_lesson_id = school.lesson(course_id, "Variables")
    second_lesson_id = school.lesson(course_id, "Boucles")
    quiz_id = school.quiz(course_id, "QCM final")
    school.step(course_id, 1, lesson_id=first_lesson_id)
    school.step(course_id, 2, quiz_id=quiz_id)
    school.step(course_id, 3, lesson_id=second_lesson_id)
    school.complete(completed_student_id, first_lesson_id)
    school.submit(completed_student_id, quiz_id, 100, 1)
    school.submit(idle_student_id, quiz_id, 100, 1)

    [row] = list_all_group_lesson_progress(connection)

    assert (
        row["student_count"],
        row["lesson_count"],
        row["average_lesson_progress_percent"],
    ) == (2, 2, 25)


def test_list_group_lesson_progress_excludes_drafts_and_courses_without_lessons(
    connection, school, group_id
):
    published_without_lessons = school.course(
        "Sans leçon", group_ids=[group_id]
    )
    school.quiz(published_without_lessons, "QCM uniquement")
    school.course("Brouillon", group_ids=[group_id], is_published=0)

    assert list_all_group_lesson_progress(connection) == []


def test_list_group_lesson_progress_shows_no_students_before_course_opens(
    connection, school, group_id
):
    school.student(group_id=group_id)
    course_id = school.course(
        group_ids=[group_id], available_at=FUTURE_DATE
    )
    lesson_id = school.lesson(course_id)
    school.step(course_id, 1, lesson_id=lesson_id)

    [row] = list_all_group_lesson_progress(connection)

    assert (
        row["student_count"],
        row["average_lesson_progress_percent"],
    ) == (0, None)
