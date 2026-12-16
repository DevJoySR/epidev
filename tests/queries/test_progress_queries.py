"""Vérifie les requêtes SQL du dossier `queries/progress/` (avancement par cours, bloc à reprendre) sur une base temporaire."""

import pytest

from common.data_query import load_query

FUTURE_DATE = "2999-01-01 00:00:00"


def list_course_progress(connection, user_id, search=None):
    params = {"user_id": user_id, "search": search}
    return connection.execute(load_query("progress/list_course_progress_by_user"), params).fetchall()


def get_course_progress(connection, user_id, course_id):
    params = {"user_id": user_id, "course_id": course_id}
    return connection.execute(load_query("progress/get_course_progress_by_course_and_user"), params).fetchone()


def get_step_to_resume(connection, user_id):
    return connection.execute(load_query("progress/get_step_to_resume_by_user"), {"user_id": user_id}).fetchone()


@pytest.fixture
def group_id(school):
    return school.group()


@pytest.fixture
def student_id(school, group_id):
    return school.student(group_id=group_id)


def test_list_course_progress_counts_zero_for_a_course_without_step(connection, school, group_id, student_id):
    school.course(group_ids=[group_id])
    [row] = list_course_progress(connection, student_id)
    assert (row["step_count"], row["done_step_count"], row["progress_percent"], row["is_completed"]) == (0, 0, 0, 0)


def test_list_course_progress_counts_lessons_and_quizzes_as_steps(connection, school, group_id, student_id):
    course_id = school.course(group_ids=[group_id])
    lesson_id, quiz_id, _ = school.steps(course_id, ("lesson", "L1"), ("quiz", "Q1"), ("lesson", "L2"))
    school.complete(student_id, lesson_id)
    school.submit(student_id, quiz_id, 80, 1)
    [row] = list_course_progress(connection, student_id)
    assert (row["step_count"], row["done_step_count"], row["lesson_count"], row["completed_lesson_count"],
            row["quiz_count"], row["passed_quiz_count"]) == (3, 2, 2, 1, 1, 1)


def test_list_course_progress_does_not_count_a_failed_quiz_as_done(connection, school, group_id, student_id):
    course_id = school.course(group_ids=[group_id])
    [quiz_id] = school.steps(course_id, ("quiz", "Q1"))
    school.submit(student_id, quiz_id, 40, 0)
    school.start(student_id, quiz_id)
    assert list_course_progress(connection, student_id)[0]["done_step_count"] == 0


def test_list_course_progress_ignores_the_special_lessons(connection, school, group_id, student_id):
    course_id = school.course(group_ids=[group_id])
    lesson_id, final_quiz_id = school.steps(course_id, ("lesson", "Leçon"), ("quiz", "QCM final"))
    remedial_id = school.lesson(course_id, "Rattrapage", kind="remedial", unlock_threshold=70)
    school.complete(student_id, lesson_id)
    school.submit(student_id, final_quiz_id, 50, 0)
    school.complete(student_id, remedial_id)
    [row] = list_course_progress(connection, student_id)
    assert (row["step_count"], row["done_step_count"], row["lesson_count"], row["progress_percent"]) == (2, 1, 1, 50)


def test_list_course_progress_ignores_steps_done_by_another_student(connection, school, group_id, student_id):
    course_id = school.course(group_ids=[group_id])
    [lesson_id] = school.steps(course_id, ("lesson", "L1"))
    school.complete(school.student("classmate@epitech.eu", group_id=group_id), lesson_id)
    assert list_course_progress(connection, student_id)[0]["done_step_count"] == 0


def test_list_course_progress_percent_is_rounded_to_the_nearest_integer(connection, school, group_id, student_id):
    course_id = school.course(group_ids=[group_id])
    first_lesson_id, second_lesson_id, _ = school.steps(course_id, ("lesson", "L1"), ("lesson", "L2"), ("quiz", "Q1"))
    school.complete(student_id, first_lesson_id)
    school.complete(student_id, second_lesson_id)
    assert list_course_progress(connection, student_id)[0]["progress_percent"] == 67


def test_list_course_progress_reaches_100_and_completes_the_course_with_every_step(connection, school, group_id, student_id):
    course_id = school.course(group_ids=[group_id])
    lesson_id, quiz_id = school.steps(course_id, ("lesson", "L1"), ("quiz", "QCM final"))
    school.complete(student_id, lesson_id)
    school.submit(student_id, quiz_id, 90, 1)
    [row] = list_course_progress(connection, student_id)
    assert (row["progress_percent"], row["is_completed"]) == (100, 1)


def test_list_course_progress_excludes_a_draft_course(connection, school, group_id, student_id):
    school.course(group_ids=[group_id], is_published=0)
    assert list_course_progress(connection, student_id) == []


def test_list_course_progress_excludes_a_course_before_it_opens(connection, school, group_id, student_id):
    school.course(group_ids=[group_id], available_at=FUTURE_DATE)
    assert list_course_progress(connection, student_id) == []


def test_list_course_progress_excludes_courses_of_another_group(connection, school, student_id):
    school.course(group_ids=[school.group("Promo B")])
    assert list_course_progress(connection, student_id) == []


def test_list_course_progress_returns_nothing_for_a_teacher(connection, school, group_id):
    school.course(group_ids=[group_id])
    assert list_course_progress(connection, school.teacher(group_ids=[group_id])) == []


def test_list_course_progress_is_sorted_by_title_and_returns_the_description(connection, school, group_id, student_id):
    school.course("Python", group_ids=[group_id], description="Les bases")
    school.course("Algo", group_ids=[group_id])
    rows = list_course_progress(connection, student_id)
    assert [(row["title"], row["description"]) for row in rows] == [("Algo", None), ("Python", "Les bases")]


@pytest.mark.parametrize("search", ["pyth", "bases du", "programm"])
def test_list_course_progress_search_matches_title_description_or_category(connection, school, group_id, student_id, search):
    school.course("Python", group_ids=[group_id], description="Les bases du langage", category="PROGRAMMATION")
    school.course("Réseau", group_ids=[group_id], description="Protocoles", category="SYSTÈME")
    assert [row["title"] for row in list_course_progress(connection, student_id, search)] == ["Python"]


def test_list_course_progress_search_is_treated_as_text(connection, school, group_id, student_id):
    school.course(group_ids=[group_id])
    assert list_course_progress(connection, student_id, "' OR '1'='1") == []


def test_get_course_progress_returns_the_progress_of_an_accessible_course(connection, school, group_id, student_id):
    course_id = school.course(group_ids=[group_id])
    lesson_id, _ = school.steps(course_id, ("lesson", "L1"), ("quiz", "Q1"))
    school.complete(student_id, lesson_id)
    progress = get_course_progress(connection, student_id, course_id)
    assert (progress["step_count"], progress["done_step_count"], progress["progress_percent"], progress["is_completed"]) == (
        2, 1, 50, 0
    )


@pytest.mark.parametrize("course_settings", [{"is_published": 0}, {"available_at": FUTURE_DATE}])
def test_get_course_progress_returns_none_for_a_draft_or_unopened_course(connection, school, group_id, student_id, course_settings):
    course_id = school.course(group_ids=[group_id], **course_settings)
    assert get_course_progress(connection, student_id, course_id) is None


def test_get_course_progress_returns_none_for_a_course_of_another_group(connection, school, student_id):
    assert get_course_progress(connection, student_id, school.course(group_ids=[school.group("Promo B")])) is None


def test_get_step_to_resume_returns_none_without_activity(connection, school, group_id, student_id):
    school.steps(school.course(group_ids=[group_id]), ("lesson", "L1"))
    assert get_step_to_resume(connection, student_id) is None


def test_get_step_to_resume_returns_the_next_open_step_even_a_quiz(connection, school, group_id, student_id):
    course_id = school.course(group_ids=[group_id])
    lesson_id, quiz_id, _ = school.steps(course_id, ("lesson", "L1"), ("quiz", "Q1"), ("lesson", "L2"))
    school.complete(student_id, lesson_id)
    step = get_step_to_resume(connection, student_id)
    assert (step["course_id"], step["position"], step["step_type"], step["quiz_id"], step["progress_percent"]) == (
        course_id, 2, "quiz", quiz_id, 33
    )


def test_get_step_to_resume_picks_the_most_recently_active_course(connection, school, group_id, student_id):
    older_course_id = school.course("Algo", group_ids=[group_id])
    recent_course_id = school.course("Python", group_ids=[group_id])
    older_lesson_id, _ = school.steps(older_course_id, ("lesson", "A1"), ("lesson", "A2"))
    recent_lesson_id, _ = school.steps(recent_course_id, ("lesson", "P1"), ("lesson", "P2"))
    school.complete(student_id, older_lesson_id, "2026-10-25 10:00:00")
    school.complete(student_id, recent_lesson_id, "2026-10-26 10:00:00")
    assert get_step_to_resume(connection, student_id)["course_id"] == recent_course_id


def test_get_step_to_resume_skips_a_fully_completed_course(connection, school, group_id, student_id):
    unfinished_course_id = school.course("Algo", group_ids=[group_id])
    finished_course_id = school.course("Python", group_ids=[group_id])
    unfinished_lesson_id, _ = school.steps(unfinished_course_id, ("lesson", "A1"), ("lesson", "A2"))
    [finished_lesson_id] = school.steps(finished_course_id, ("lesson", "P1"))
    school.complete(student_id, unfinished_lesson_id, "2026-10-25 10:00:00")
    school.complete(student_id, finished_lesson_id, "2026-10-26 10:00:00")
    assert get_step_to_resume(connection, student_id)["course_id"] == unfinished_course_id


def test_get_step_to_resume_returns_none_when_every_step_is_done(connection, school, group_id, student_id):
    [lesson_id] = school.steps(school.course(group_ids=[group_id]), ("lesson", "L1"))
    school.complete(student_id, lesson_id)
    assert get_step_to_resume(connection, student_id) is None


def test_get_step_to_resume_ignores_the_activity_of_another_student(connection, school, group_id, student_id):
    lesson_id, _ = school.steps(school.course(group_ids=[group_id]), ("lesson", "L1"), ("lesson", "L2"))
    school.complete(school.student("classmate@epitech.eu", group_id=group_id), lesson_id)
    assert get_step_to_resume(connection, student_id) is None


def list_student_progress(connection, teacher_id, group_id=None):
    params = {"user_id": teacher_id, "group_id": group_id}
    return connection.execute(load_query("progress/list_student_progress_by_teacher"), params).fetchall()


def test_list_student_progress_by_teacher_lists_only_the_students_of_its_groups(connection, school, group_id, student_id):
    other_group_id = school.group("Promo B")
    school.student(email="autre@epitech.eu", group_id=other_group_id, first_name="Autre")
    school.course(group_ids=[group_id, other_group_id])
    teacher_id = school.teacher(group_ids=[group_id])
    rows = list_student_progress(connection, teacher_id)
    assert [(row["first_name"], row["group_id"], row["progress_percent"]) for row in rows] == [("Lucas", group_id, 0)]
    assert "email" not in rows[0].keys()


def test_list_student_progress_by_teacher_keeps_a_student_without_open_course(connection, school, group_id, student_id):
    school.course(group_ids=[group_id], is_published=0)
    [row] = list_student_progress(connection, school.teacher(group_ids=[group_id]))
    assert (row["first_name"], row["course_id"], row["progress_percent"]) == ("Lucas", None, None)


def test_list_student_progress_by_teacher_filters_one_of_its_groups(connection, school, group_id, student_id):
    other_group_id = school.group("Promo B")
    school.student(email="autre@epitech.eu", group_id=other_group_id, first_name="Autre")
    teacher_id = school.teacher(group_ids=[group_id, other_group_id])
    assert len(list_student_progress(connection, teacher_id)) == 2
    assert [row["first_name"] for row in list_student_progress(connection, teacher_id, other_group_id)] == ["Autre"]


def test_list_student_progress_by_teacher_ignores_a_group_that_is_not_its_own(connection, school, group_id, student_id):
    teacher_id = school.teacher(group_ids=[])
    assert list_student_progress(connection, teacher_id, group_id) == []
    assert list_student_progress(connection, teacher_id) == []
