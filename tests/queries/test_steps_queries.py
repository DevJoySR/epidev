"""Vérifie les requêtes SQL du dossier `queries/steps/` (blocs d'un cours et parcours de l'élève) sur une base temporaire."""

import sqlite3

import pytest

from common.data_query import load_query

PAST_DATE = "2000-01-01 00:00:00"
FUTURE_DATE = "2999-01-01 00:00:00"


def list_steps(connection, course_id):
    return connection.execute(load_query("steps/list_course_steps_by_course"), {"course_id": course_id}).fetchall()


def list_journey(connection, course_id, user_id):
    params = {"course_id": course_id, "user_id": user_id}
    return connection.execute(load_query("steps/list_course_journey_by_course_and_user"), params).fetchall()


def journey_states(connection, course_id, user_id):
    return [(row["title"], row["is_done"], row["is_open"]) for row in list_journey(connection, course_id, user_id)]


@pytest.fixture
def classroom(school):
    """Un élève de la Promo A, qui a un cours publié et ouvert de trois blocs : leçon, QCM, leçon."""
    group_id = school.group()
    course_id = school.course(group_ids=[group_id])
    first_lesson_id, quiz_id, second_lesson_id = school.steps(
        course_id, ("lesson", "Variables"), ("quiz", "QCM 1"), ("lesson", "Boucles")
    )
    return {
        "group_id": group_id,
        "course_id": course_id,
        "student_id": school.student(group_id=group_id),
        "first_lesson_id": first_lesson_id,
        "quiz_id": quiz_id,
        "second_lesson_id": second_lesson_id,
    }


def test_list_course_steps_by_course_returns_the_steps_in_order_with_their_titles(connection, school):
    course_id = school.course()
    quiz_id = school.quiz(course_id, "QCM final")
    lesson_id = school.lesson(course_id, "Introduction")
    school.step(course_id, 2, quiz_id=quiz_id)
    school.step(course_id, 1, lesson_id=lesson_id)
    rows = list_steps(connection, course_id)
    assert [(row["position"], row["step_type"], row["title"]) for row in rows] == [
        (1, "lesson", "Introduction"), (2, "quiz", "QCM final")
    ]


def test_list_course_steps_by_course_lists_special_lessons_after_the_steps_with_their_threshold(connection, school):
    course_id = school.course()
    school.lesson(course_id, "Bonus", kind="bonus", unlock_threshold=90)
    school.lesson(course_id, "Rattrapage", kind="remedial", unlock_threshold=70)
    school.steps(course_id, ("lesson", "Introduction"), ("quiz", "QCM final"))
    rows = list_steps(connection, course_id)
    assert [(row["position"], row["step_type"], row["title"], row["unlock_threshold"]) for row in rows] == [
        (1, "lesson", "Introduction", None),
        (2, "quiz", "QCM final", None),
        (None, "remedial", "Rattrapage", 70),
        (None, "bonus", "Bonus", 90),
    ]


def test_insert_course_step_refuses_a_step_with_both_a_lesson_and_a_quiz(school):
    course_id = school.course()
    with pytest.raises(sqlite3.IntegrityError):
        school.step(course_id, 1, lesson_id=school.lesson(course_id), quiz_id=school.quiz(course_id))


def test_insert_course_step_refuses_a_step_with_neither_a_lesson_nor_a_quiz(school):
    with pytest.raises(sqlite3.IntegrityError):
        school.step(school.course(), 1)


def test_insert_course_step_refuses_a_lesson_of_another_course(school):
    course_id = school.course("Python")
    other_course_lesson_id = school.lesson(school.course("Algo"))
    with pytest.raises(sqlite3.IntegrityError):
        school.step(course_id, 1, lesson_id=other_course_lesson_id)


def test_insert_course_step_refuses_a_quiz_of_another_course(school):
    course_id = school.course("Python")
    other_course_quiz_id = school.quiz(school.course("Algo"))
    with pytest.raises(sqlite3.IntegrityError):
        school.step(course_id, 1, quiz_id=other_course_quiz_id)


@pytest.mark.parametrize("kind", ["remedial", "bonus"])
def test_insert_course_step_refuses_a_special_lesson(school, kind):
    course_id = school.course()
    special_lesson_id = school.lesson(course_id, kind=kind, unlock_threshold=70)
    with pytest.raises(sqlite3.IntegrityError, match="special lesson"):
        school.step(course_id, 1, lesson_id=special_lesson_id)


def test_insert_course_step_refuses_the_same_lesson_twice(school):
    course_id = school.course()
    lesson_id = school.lesson(course_id)
    school.step(course_id, 1, lesson_id=lesson_id)
    with pytest.raises(sqlite3.IntegrityError):
        school.step(course_id, 2, lesson_id=lesson_id)


def test_insert_course_step_refuses_two_steps_at_the_same_position(school):
    course_id = school.course()
    school.step(course_id, 1, lesson_id=school.lesson(course_id))
    with pytest.raises(sqlite3.IntegrityError):
        school.step(course_id, 1, quiz_id=school.quiz(course_id))


def test_insert_course_step_refuses_a_position_below_1(school):
    course_id = school.course()
    with pytest.raises(sqlite3.IntegrityError):
        school.step(course_id, 0, lesson_id=school.lesson(course_id))


def test_steps_are_reordered_by_deleting_and_reinserting_them(connection, school):
    course_id = school.course()
    lesson_id, quiz_id = school.steps(course_id, ("lesson", "Introduction"), ("quiz", "QCM"))
    with connection:
        connection.execute(load_query("steps/delete_course_steps_by_course"), {"course_id": course_id})
        school.step(course_id, 1, quiz_id=quiz_id)
        school.step(course_id, 2, lesson_id=lesson_id)
    assert [row["title"] for row in list_steps(connection, course_id)] == ["QCM", "Introduction"]


def test_delete_course_steps_by_course_keeps_the_other_courses(connection, school):
    course_id = school.course("Python")
    other_course_id = school.course("Algo")
    school.steps(course_id, ("lesson", "Introduction"))
    school.steps(other_course_id, ("lesson", "Tri"))
    connection.execute(load_query("steps/delete_course_steps_by_course"), {"course_id": course_id})
    assert list_steps(connection, course_id) == []
    assert [row["title"] for row in list_steps(connection, other_course_id)] == ["Tri"]


def test_list_course_journey_opens_only_the_first_step_at_the_start(connection, classroom):
    assert journey_states(connection, classroom["course_id"], classroom["student_id"]) == [
        ("Variables", 0, 1), ("QCM 1", 0, 0), ("Boucles", 0, 0)
    ]


def test_list_course_journey_keeps_the_lesson_after_a_failed_quiz_locked(connection, school, classroom):
    school.complete(classroom["student_id"], classroom["first_lesson_id"])
    school.submit(classroom["student_id"], classroom["quiz_id"], 40, 0)
    assert journey_states(connection, classroom["course_id"], classroom["student_id"]) == [
        ("Variables", 1, 1), ("QCM 1", 0, 1), ("Boucles", 0, 0)
    ]


def test_list_course_journey_opens_the_lesson_after_the_quiz_is_passed(connection, school, classroom):
    school.complete(classroom["student_id"], classroom["first_lesson_id"])
    school.submit(classroom["student_id"], classroom["quiz_id"], 40, 0)
    school.submit(classroom["student_id"], classroom["quiz_id"], 80, 1)
    assert journey_states(connection, classroom["course_id"], classroom["student_id"])[2] == ("Boucles", 0, 1)


def test_list_course_journey_flags_only_the_quiz_of_the_last_step_as_final(connection, school):
    group_id = school.group()
    course_id = school.course(group_ids=[group_id])
    school.steps(course_id, ("quiz", "QCM 1"), ("lesson", "Leçon"), ("quiz", "QCM final"))
    rows = list_journey(connection, course_id, school.student(group_id=group_id))
    assert [(row["title"], row["is_final_quiz"]) for row in rows] == [("QCM 1", 0), ("Leçon", 0), ("QCM final", 1)]


def test_list_course_journey_shows_the_unlocked_special_lesson_after_the_steps(connection, school):
    group_id = school.group()
    course_id = school.course(group_ids=[group_id])
    lesson_id, final_quiz_id = school.steps(course_id, ("lesson", "Leçon"), ("quiz", "QCM final"))
    school.lesson(course_id, "Rattrapage", kind="remedial", unlock_threshold=70)
    school.lesson(course_id, "Bonus", kind="bonus", unlock_threshold=90)
    student_id = school.student(group_id=group_id)
    school.complete(student_id, lesson_id)
    school.submit(student_id, final_quiz_id, 50, 0)
    rows = list_journey(connection, course_id, student_id)
    assert [(row["position"], row["step_type"], row["title"]) for row in rows] == [
        (1, "lesson", "Leçon"), (2, "quiz", "QCM final"), (None, "remedial", "Rattrapage")
    ]


def test_list_course_journey_is_empty_for_a_draft_course(connection, school):
    group_id = school.group()
    course_id = school.course(group_ids=[group_id], is_published=0)
    school.steps(course_id, ("lesson", "Leçon"))
    assert list_journey(connection, course_id, school.student(group_id=group_id)) == []


def test_list_course_journey_is_empty_before_the_course_opens(connection, school):
    group_id = school.group()
    course_id = school.course(group_ids=[group_id], available_at=FUTURE_DATE)
    school.steps(course_id, ("lesson", "Leçon"))
    assert list_journey(connection, course_id, school.student(group_id=group_id)) == []


def test_list_course_journey_is_shown_once_the_opening_date_is_past(connection, school):
    group_id = school.group()
    course_id = school.course(group_ids=[group_id], available_at=PAST_DATE)
    school.steps(course_id, ("lesson", "Leçon"))
    assert [row["title"] for row in list_journey(connection, course_id, school.student(group_id=group_id))] == ["Leçon"]


def test_list_course_journey_keeps_a_completed_remedial_lesson_after_a_better_score(connection, school):
    group_id = school.group()
    course_id = school.course(group_ids=[group_id])
    lesson_id, final_quiz_id = school.steps(course_id, ("lesson", "Leçon"), ("quiz", "QCM final"))
    remedial_id = school.lesson(course_id, "Rattrapage", kind="remedial", unlock_threshold=70)
    school.lesson(course_id, "Bonus", kind="bonus", unlock_threshold=90)
    student_id = school.student(group_id=group_id)
    school.complete(student_id, lesson_id)
    school.submit(student_id, final_quiz_id, 50, 0, "2026-10-26 11:00:00")
    school.complete(student_id, remedial_id, "2026-10-26 12:00:00")
    school.submit(student_id, final_quiz_id, 95, 1, "2026-10-26 13:00:00")
    special_rows = [row for row in list_journey(connection, course_id, student_id) if row["position"] is None]
    assert [(row["title"], row["is_done"]) for row in special_rows] == [("Rattrapage", 1), ("Bonus", 0)]


def test_list_course_journey_hides_special_lessons_without_a_final_quiz_attempt(connection, school, classroom):
    school.lesson(classroom["course_id"], "Rattrapage", kind="remedial", unlock_threshold=70)
    rows = list_journey(connection, classroom["course_id"], classroom["student_id"])
    assert [row["title"] for row in rows] == ["Variables", "QCM 1", "Boucles"]


def quiz_row(connection, course_id, user_id):
    [row] = [row for row in list_journey(connection, course_id, user_id) if row["step_type"] == "quiz"]
    return row


@pytest.fixture
def quiz_course(school):
    """Un élève et un cours publié dont le seul bloc est un QCM à 70 %, repassable."""
    group_id = school.group()
    course_id = school.course(group_ids=[group_id])
    [quiz_id] = school.steps(course_id, ("quiz", "QCM final"))
    return {"course_id": course_id, "quiz_id": quiz_id, "student_id": school.student(group_id=group_id)}


def test_list_course_journey_gives_the_threshold_of_a_quiz_without_attempt(connection, quiz_course):
    row = quiz_row(connection, quiz_course["course_id"], quiz_course["student_id"])
    assert (row["pass_threshold"], row["is_retakable"], row["best_score_percent"], row["is_above_threshold"],
            row["can_start_attempt"]) == (70, 1, None, None, 1)


def test_list_course_journey_says_when_the_best_score_is_below_the_threshold(connection, school, quiz_course):
    school.submit(quiz_course["student_id"], quiz_course["quiz_id"], 50, 0)
    row = quiz_row(connection, quiz_course["course_id"], quiz_course["student_id"])
    assert (row["best_score_percent"], row["is_above_threshold"]) == (50, 0)


def test_list_course_journey_says_when_the_best_score_reaches_the_threshold(connection, school, quiz_course):
    school.submit(quiz_course["student_id"], quiz_course["quiz_id"], 50, 0)
    school.submit(quiz_course["student_id"], quiz_course["quiz_id"], 70, 1)
    row = quiz_row(connection, quiz_course["course_id"], quiz_course["student_id"])
    assert (row["best_score_percent"], row["is_above_threshold"]) == (70, 1)


def test_list_course_journey_forbids_a_new_attempt_while_one_is_in_progress(connection, school, quiz_course):
    school.start(quiz_course["student_id"], quiz_course["quiz_id"])
    assert quiz_row(connection, quiz_course["course_id"], quiz_course["student_id"])["can_start_attempt"] == 0


def test_list_course_journey_forbids_a_new_attempt_on_a_submitted_quiz_that_is_not_retakable(connection, school, quiz_course):
    school.run("qcm/update_quiz_retakable", {"id": quiz_course["quiz_id"], "is_retakable": 0})
    school.submit(quiz_course["student_id"], quiz_course["quiz_id"], 50, 0)
    row = quiz_row(connection, quiz_course["course_id"], quiz_course["student_id"])
    assert (row["is_retakable"], row["can_start_attempt"]) == (0, 0)


def test_list_course_journey_forbids_starting_a_locked_quiz_and_leaves_lessons_without_quiz_information(connection, classroom):
    rows = list_journey(connection, classroom["course_id"], classroom["student_id"])
    assert [(row["title"], row["pass_threshold"], row["can_start_attempt"]) for row in rows] == [
        ("Variables", None, None), ("QCM 1", 70, 0), ("Boucles", None, None)
    ]
