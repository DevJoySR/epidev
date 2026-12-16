"""Vérifie les requêtes SQL du dossier `queries/lessons/` sur une base temporaire."""

import sqlite3

import pytest

from common.data_query import load_query

FUTURE_DATE = "2999-01-01 00:00:00"


def get_lesson(connection, lesson_id):
    return connection.execute(load_query("lessons/get_lesson_by_id"), {"id": lesson_id}).fetchone()


def get_readable_lesson(connection, lesson_id, user_id):
    params = {"id": lesson_id, "user_id": user_id}
    return connection.execute(load_query("lessons/get_lesson_by_id_and_user"), params).fetchone()


def complete_lesson(connection, user_id, lesson_id):
    params = {"user_id": user_id, "lesson_id": lesson_id}
    return connection.execute(load_query("lessons/insert_lesson_completion"), params).rowcount


def count_completions(connection, user_id):
    return connection.execute("SELECT COUNT(*) FROM lesson_completions WHERE user_id = ?", (user_id,)).fetchone()[0]


@pytest.fixture
def classroom(school):
    """Un élève de la Promo A, qui a un cours publié de trois blocs (leçon, QCM, leçon) et ses deux leçons spéciales."""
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


@pytest.fixture
def final_quiz_course(school):
    """Un élève qui a terminé la leçon d'un cours (leçon, QCM final) avec rattrapage à 70 % et bonus à 90 %."""
    group_id = school.group()
    course_id = school.course(group_ids=[group_id])
    lesson_id, final_quiz_id = school.steps(course_id, ("lesson", "Leçon"), ("quiz", "QCM final"))
    student_id = school.student(group_id=group_id)
    school.complete(student_id, lesson_id)
    return {
        "student_id": student_id,
        "final_quiz_id": final_quiz_id,
        "remedial_id": school.lesson(course_id, "Rattrapage", kind="remedial", unlock_threshold=70),
        "bonus_id": school.lesson(course_id, "Bonus", kind="bonus", unlock_threshold=90),
    }


def test_insert_lesson_and_get_lesson_by_id_return_a_normal_lesson(connection, school):
    lesson_id = school.lesson(school.course(), "Variables", html_content="<h1>Hello</h1>")
    lesson = get_lesson(connection, lesson_id)
    assert (lesson["title"], lesson["html_content"], lesson["kind"], lesson["unlock_threshold"]) == (
        "Variables", "<h1>Hello</h1>", "normal", None
    )


def test_get_unknown_lesson_returns_none(connection):
    assert get_lesson(connection, 999) is None


def test_insert_lesson_refuses_unknown_course(school):
    with pytest.raises(sqlite3.IntegrityError):
        school.lesson(999)


def test_insert_lesson_refuses_a_threshold_on_a_normal_lesson(school):
    with pytest.raises(sqlite3.IntegrityError):
        school.lesson(school.course(), unlock_threshold=70)


@pytest.mark.parametrize("kind", ["remedial", "bonus"])
def test_insert_lesson_refuses_a_special_lesson_without_threshold(school, kind):
    with pytest.raises(sqlite3.IntegrityError):
        school.lesson(school.course(), kind=kind)


def test_insert_lesson_refuses_an_unknown_kind(school):
    with pytest.raises(sqlite3.IntegrityError):
        school.lesson(school.course(), kind="extra", unlock_threshold=70)


@pytest.mark.parametrize("kind", ["remedial", "bonus"])
def test_insert_lesson_refuses_a_second_special_lesson_of_the_same_kind_in_a_course(school, kind):
    course_id = school.course()
    school.lesson(course_id, kind=kind, unlock_threshold=70)
    with pytest.raises(sqlite3.IntegrityError):
        school.lesson(course_id, kind=kind, unlock_threshold=80)


def test_insert_lesson_accepts_one_remedial_and_one_bonus_lesson_per_course(school):
    for course_title in ("Python", "Algo"):
        course_id = school.course(course_title)
        school.lesson(course_id, kind="remedial", unlock_threshold=70)
        school.lesson(course_id, kind="bonus", unlock_threshold=90)


def test_update_lesson_changes_title_and_html(connection, school):
    lesson_id = school.lesson(school.course(), "Ancien", html_content="<p>old</p>")
    connection.execute(load_query("lessons/update_lesson"), {"id": lesson_id, "title": "Nouveau", "html_content": "<p>new</p>"})
    lesson = get_lesson(connection, lesson_id)
    assert (lesson["title"], lesson["html_content"]) == ("Nouveau", "<p>new</p>")


def test_list_lesson_summaries_by_course_follows_the_steps_then_the_special_lessons(connection, school):
    course_id = school.course()
    school.lesson(course_id, "Bonus", kind="bonus", unlock_threshold=90)
    school.lesson(course_id, "Rattrapage", kind="remedial", unlock_threshold=70)
    second_lesson_id = school.lesson(course_id, "Deuxième")
    first_lesson_id = school.lesson(course_id, "Première")
    school.step(course_id, 2, lesson_id=second_lesson_id)
    school.step(course_id, 1, lesson_id=first_lesson_id)
    school.lesson(school.course("Algo"), "Autre cours")
    rows = connection.execute(load_query("lessons/list_lesson_summaries_by_course"), {"course_id": course_id}).fetchall()
    assert [(row["position"], row["title"], row["kind"]) for row in rows] == [
        (1, "Première", "normal"), (2, "Deuxième", "normal"), (None, "Rattrapage", "remedial"), (None, "Bonus", "bonus")
    ]
    assert "html_content" not in rows[0].keys()


def test_list_lesson_progress_by_course_and_user_flags_completed_and_open_lessons(connection, school, classroom):
    school.complete(classroom["student_id"], classroom["first_lesson_id"])
    params = {"course_id": classroom["course_id"], "user_id": classroom["student_id"]}
    rows = connection.execute(load_query("lessons/list_lesson_progress_by_course_and_user"), params).fetchall()
    assert [(row["title"], row["position"], row["is_completed"], row["is_open"]) for row in rows] == [
        ("Variables", 1, 1, 1), ("Boucles", 3, 0, 0)
    ]


def test_list_lesson_progress_by_user_includes_locked_lessons_of_accessible_courses(
    connection, school, classroom
):
    rows = connection.execute(
        load_query("lessons/list_lesson_progress_by_user"),
        {"user_id": classroom["student_id"]},
    ).fetchall()

    assert [
        (row["course_id"], row["title"], row["is_completed"], row["is_open"])
        for row in rows
    ] == [
        (classroom["course_id"], "Variables", 0, 1),
        (classroom["course_id"], "Boucles", 0, 0),
    ]


def test_delete_lessons_by_course_after_its_steps_removes_only_that_course_lessons(connection, school):
    course_id = school.course("Python")
    other_course_id = school.course("Algo")
    school.steps(course_id, ("lesson", "Introduction"))
    other_lesson_id = school.lesson(other_course_id)
    connection.execute(load_query("steps/delete_course_steps_by_course"), {"course_id": course_id})
    connection.execute(load_query("lessons/delete_lessons_by_course"), {"course_id": course_id})
    assert connection.execute("SELECT COUNT(*) FROM lessons WHERE course_id = ?", (course_id,)).fetchone()[0] == 0
    assert get_lesson(connection, other_lesson_id) is not None


def test_delete_lessons_by_course_is_refused_while_its_steps_remain(connection, school):
    course_id = school.course()
    school.steps(course_id, ("lesson", "Introduction"))
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(load_query("lessons/delete_lessons_by_course"), {"course_id": course_id})


def test_delete_lessons_by_course_is_refused_once_a_lesson_is_completed(connection, school, classroom):
    school.complete(classroom["student_id"], classroom["first_lesson_id"])
    connection.execute(load_query("steps/delete_course_steps_by_course"), {"course_id": classroom["course_id"]})
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(load_query("lessons/delete_lessons_by_course"), {"course_id": classroom["course_id"]})


def test_insert_lesson_completion_accepts_the_lesson_of_the_first_step(connection, classroom):
    assert complete_lesson(connection, classroom["student_id"], classroom["first_lesson_id"]) == 1


def test_insert_lesson_completion_refuses_a_lesson_after_an_unpassed_quiz(connection, school, classroom):
    school.complete(classroom["student_id"], classroom["first_lesson_id"])
    school.submit(classroom["student_id"], classroom["quiz_id"], 40, 0)
    assert complete_lesson(connection, classroom["student_id"], classroom["second_lesson_id"]) == 0


def test_insert_lesson_completion_accepts_a_lesson_once_the_quiz_before_it_is_passed(connection, school, classroom):
    school.complete(classroom["student_id"], classroom["first_lesson_id"])
    school.submit(classroom["student_id"], classroom["quiz_id"], 80, 1)
    assert complete_lesson(connection, classroom["student_id"], classroom["second_lesson_id"]) == 1


def test_insert_lesson_completion_refuses_a_normal_lesson_outside_the_steps(connection, school, classroom):
    lesson_outside_steps_id = school.lesson(classroom["course_id"], "Hors parcours")
    assert complete_lesson(connection, classroom["student_id"], lesson_outside_steps_id) == 0


@pytest.mark.parametrize("level", [1, 2])
def test_insert_lesson_completion_refuses_a_teacher_or_an_admin(connection, school, classroom, level):
    user_id = school.user("staff@epitech.eu", level=level)
    assert complete_lesson(connection, user_id, classroom["first_lesson_id"]) == 0


def test_insert_lesson_completion_refuses_a_student_without_group(connection, school, classroom):
    assert complete_lesson(connection, school.student("nogroup@epitech.eu"), classroom["first_lesson_id"]) == 0


def test_insert_lesson_completion_refuses_a_course_of_another_group(connection, school, classroom):
    other_student_id = school.student("other@epitech.eu", group_id=school.group("Promo B"))
    assert complete_lesson(connection, other_student_id, classroom["first_lesson_id"]) == 0


def test_insert_lesson_completion_refuses_a_draft_course(connection, school, classroom):
    school.run("courses/update_course_publication", {"id": classroom["course_id"], "is_published": 0})
    assert complete_lesson(connection, classroom["student_id"], classroom["first_lesson_id"]) == 0


def test_insert_lesson_completion_refuses_a_course_before_it_opens(connection, school, classroom):
    params = {"group_id": classroom["group_id"], "course_id": classroom["course_id"], "available_at": FUTURE_DATE}
    school.run("courses/update_group_course_availability", params)
    assert complete_lesson(connection, classroom["student_id"], classroom["first_lesson_id"]) == 0


def test_insert_lesson_completion_refuses_an_unknown_lesson(connection, classroom):
    assert complete_lesson(connection, classroom["student_id"], 999) == 0


def test_insert_lesson_completion_twice_keeps_a_single_row(connection, classroom):
    complete_lesson(connection, classroom["student_id"], classroom["first_lesson_id"])
    assert complete_lesson(connection, classroom["student_id"], classroom["first_lesson_id"]) == 0
    assert count_completions(connection, classroom["student_id"]) == 1


def test_insert_lesson_completion_is_not_unlocked_by_another_student(connection, school, classroom):
    classmate_id = school.student("classmate@epitech.eu", group_id=classroom["group_id"])
    school.complete(classmate_id, classroom["first_lesson_id"])
    school.submit(classmate_id, classroom["quiz_id"], 90, 1)
    assert complete_lesson(connection, classroom["student_id"], classroom["second_lesson_id"]) == 0


def test_insert_lesson_completion_refuses_the_remedial_lesson_without_a_submitted_final_attempt(connection, school, final_quiz_course):
    school.start(final_quiz_course["student_id"], final_quiz_course["final_quiz_id"])
    assert complete_lesson(connection, final_quiz_course["student_id"], final_quiz_course["remedial_id"]) == 0


def test_insert_lesson_completion_accepts_the_remedial_lesson_below_its_threshold(connection, school, final_quiz_course):
    school.submit(final_quiz_course["student_id"], final_quiz_course["final_quiz_id"], 60, 0)
    assert complete_lesson(connection, final_quiz_course["student_id"], final_quiz_course["remedial_id"]) == 1


def test_insert_lesson_completion_refuses_the_remedial_lesson_at_its_threshold(connection, school, final_quiz_course):
    school.submit(final_quiz_course["student_id"], final_quiz_course["final_quiz_id"], 70, 1)
    assert complete_lesson(connection, final_quiz_course["student_id"], final_quiz_course["remedial_id"]) == 0


def test_insert_lesson_completion_refuses_the_bonus_lesson_below_its_threshold(connection, school, final_quiz_course):
    school.submit(final_quiz_course["student_id"], final_quiz_course["final_quiz_id"], 89, 1)
    assert complete_lesson(connection, final_quiz_course["student_id"], final_quiz_course["bonus_id"]) == 0


def test_insert_lesson_completion_accepts_the_bonus_lesson_at_its_threshold(connection, school, final_quiz_course):
    school.submit(final_quiz_course["student_id"], final_quiz_course["final_quiz_id"], 90, 1)
    assert complete_lesson(connection, final_quiz_course["student_id"], final_quiz_course["bonus_id"]) == 1


def test_get_lesson_by_id_and_user_returns_the_lesson_of_an_open_step(connection, classroom):
    lesson = get_readable_lesson(connection, classroom["first_lesson_id"], classroom["student_id"])
    assert (lesson["id"], lesson["title"], lesson["kind"]) == (classroom["first_lesson_id"], "Variables", "normal")


def test_get_lesson_by_id_and_user_keeps_a_completed_lesson_readable(connection, school, classroom):
    school.complete(classroom["student_id"], classroom["first_lesson_id"])
    assert get_readable_lesson(connection, classroom["first_lesson_id"], classroom["student_id"]) is not None


def test_get_lesson_by_id_and_user_hides_a_locked_lesson_until_the_quiz_before_it_is_passed(connection, school, classroom):
    school.complete(classroom["student_id"], classroom["first_lesson_id"])
    school.submit(classroom["student_id"], classroom["quiz_id"], 40, 0)
    assert get_readable_lesson(connection, classroom["second_lesson_id"], classroom["student_id"]) is None
    school.submit(classroom["student_id"], classroom["quiz_id"], 80, 1)
    assert get_readable_lesson(connection, classroom["second_lesson_id"], classroom["student_id"]) is not None


def test_get_lesson_by_id_and_user_hides_a_lesson_of_a_draft_course(connection, school, classroom):
    school.run("courses/update_course_publication", {"id": classroom["course_id"], "is_published": 0})
    assert get_readable_lesson(connection, classroom["first_lesson_id"], classroom["student_id"]) is None


def test_get_lesson_by_id_and_user_hides_a_lesson_of_a_course_not_open_yet(connection, school, classroom):
    params = {"group_id": classroom["group_id"], "course_id": classroom["course_id"], "available_at": FUTURE_DATE}
    school.run("courses/update_group_course_availability", params)
    assert get_readable_lesson(connection, classroom["first_lesson_id"], classroom["student_id"]) is None


def test_get_lesson_by_id_and_user_hides_a_lesson_of_another_group(connection, school, classroom):
    other_student_id = school.student("other@epitech.eu", group_id=school.group("Promo B"))
    assert get_readable_lesson(connection, classroom["first_lesson_id"], other_student_id) is None


def test_get_lesson_by_id_and_user_hides_a_normal_lesson_outside_the_steps(connection, school, classroom):
    lesson_outside_steps_id = school.lesson(classroom["course_id"], "Hors parcours")
    assert get_readable_lesson(connection, lesson_outside_steps_id, classroom["student_id"]) is None


def test_get_lesson_by_id_and_user_shows_a_special_lesson_only_once_unlocked(connection, school, final_quiz_course):
    student_id = final_quiz_course["student_id"]
    assert get_readable_lesson(connection, final_quiz_course["remedial_id"], student_id) is None
    school.submit(student_id, final_quiz_course["final_quiz_id"], 60, 0)
    assert get_readable_lesson(connection, final_quiz_course["remedial_id"], student_id)["kind"] == "remedial"
    assert get_readable_lesson(connection, final_quiz_course["bonus_id"], student_id) is None


def copy_lesson(school, course_id):
    params = {"course_id": course_id, "title": "Copie", "html_content": "<p>c</p>"}
    return school.run("lessons/insert_lesson_copy_unless_course_published_or_started", params).rowcount


def test_insert_lesson_copy_is_written_only_in_a_draft_nobody_started(school):
    draft_id = school.course(is_published=0)
    lesson_id = school.lesson(draft_id)
    published_id = school.course(title="Publié")
    student_id = school.student()

    assert copy_lesson(school, published_id) == 0
    assert copy_lesson(school, draft_id) == 1
    school.complete(student_id, lesson_id)
    assert copy_lesson(school, draft_id) == 0
    copy = school.connection.execute(
        "SELECT kind, unlock_threshold FROM lessons WHERE course_id = ? AND title = 'Copie'", (draft_id,)
    ).fetchall()
    assert [tuple(row) for row in copy] == [("normal", None)]


def test_insert_lesson_copy_is_refused_once_a_quiz_attempt_exists(school):
    draft_id = school.course(is_published=0)
    quiz_id = school.quiz(draft_id)
    school.start(school.student(), quiz_id)

    assert copy_lesson(school, draft_id) == 0
