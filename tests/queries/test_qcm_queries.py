"""Vérifie les requêtes SQL du dossier `queries/qcm/` (QCM, questions, tentatives, réponses, score et correction) sur une base temporaire."""

import sqlite3

import pytest

from common.data_query import load_query

FUTURE_DATE = "2999-01-01 00:00:00"
SINGLE_CHOICE = {"A": 1, "B": 0}
MULTIPLE_CHOICE = {"A": 1, "B": 1, "C": 0}


def get_quiz(connection, quiz_id):
    return connection.execute(load_query("qcm/get_quiz_by_id"), {"id": quiz_id}).fetchone()


def list_quizzes(connection, course_id):
    return connection.execute(load_query("qcm/list_quizzes_by_course"), {"course_id": course_id}).fetchall()


def list_questions(connection, quiz_id):
    return connection.execute(load_query("qcm/list_questions_by_quiz"), {"quiz_id": quiz_id}).fetchall()


def list_student_options(connection, quiz_id):
    return connection.execute(load_query("qcm/list_options_without_is_correct_by_quiz"), {"quiz_id": quiz_id}).fetchall()


def list_own_questions(connection, quiz_id, user_id):
    params = {"quiz_id": quiz_id, "user_id": user_id}
    return connection.execute(load_query("qcm/list_questions_by_quiz_and_user"), params).fetchall()


def list_own_options(connection, quiz_id, user_id):
    params = {"quiz_id": quiz_id, "user_id": user_id}
    return connection.execute(load_query("qcm/list_options_by_quiz_and_user"), params).fetchall()


def try_to_start_attempt(connection, user_id, quiz_id):
    return connection.execute(load_query("qcm/insert_attempt"), {"user_id": user_id, "quiz_id": quiz_id}).rowcount


def start_attempt(connection, user_id, quiz_id):
    assert try_to_start_attempt(connection, user_id, quiz_id) == 1
    return connection.execute(load_query("qcm/get_attempt_in_progress_by_quiz_and_user"),
                              {"quiz_id": quiz_id, "user_id": user_id}).fetchone()["id"]


def answer(connection, attempt_id, user_id, question, label):
    params = {"attempt_id": attempt_id, "user_id": user_id, "question_id": question["id"], "option_id": question["options"][label]}
    return connection.execute(load_query("qcm/insert_attempt_answer"), params).rowcount


def clear_answer(connection, attempt_id, user_id, question):
    params = {"attempt_id": attempt_id, "user_id": user_id, "question_id": question["id"]}
    return connection.execute(load_query("qcm/delete_attempt_answers_by_attempt_and_question"), params).rowcount


def submit(connection, attempt_id, user_id):
    params = {"id": attempt_id, "user_id": user_id}
    return connection.execute(load_query("qcm/update_attempt_submission"), params).rowcount


def get_attempt(connection, attempt_id):
    return connection.execute(load_query("qcm/get_attempt_by_id"), {"id": attempt_id}).fetchone()


def get_own_attempt(connection, attempt_id, user_id):
    params = {"id": attempt_id, "user_id": user_id}
    return connection.execute(load_query("qcm/get_attempt_by_id_and_user"), params).fetchone()


def get_open_quiz(connection, quiz_id, user_id):
    return connection.execute(load_query("qcm/get_quiz_by_id_and_user"), {"id": quiz_id, "user_id": user_id}).fetchone()


def chosen_labels(connection, attempt_id, question):
    rows = connection.execute("SELECT o.text FROM attempt_answers aa JOIN options o ON o.id = aa.option_id "
                              "WHERE aa.attempt_id = ? AND aa.question_id = ? ORDER BY o.position",
                              (attempt_id, question["id"])).fetchall()
    return [row[0] for row in rows]


def list_corrections(connection, attempt_id):
    return connection.execute(load_query("qcm/list_corrections_by_attempt"), {"attempt_id": attempt_id}).fetchall()


def list_own_corrections(connection, attempt_id, user_id):
    params = {"attempt_id": attempt_id, "user_id": user_id}
    return connection.execute(load_query("qcm/list_corrections_by_attempt_and_user"), params).fetchall()


@pytest.fixture
def classroom(school):
    """Un élève de la Promo A et un cours publié dont le seul bloc est un QCM : Q1 à choix unique, Q2 à choix multiples."""
    group_id = school.group()
    course_id = school.course(group_ids=[group_id])
    quiz_id = school.quiz(course_id, "QCM final")
    school.step(course_id, 1, quiz_id=quiz_id)
    return {
        "group_id": group_id,
        "course_id": course_id,
        "quiz_id": quiz_id,
        "student_id": school.student(group_id=group_id),
        "single": school.question(quiz_id, 1, SINGLE_CHOICE),
        "multiple": school.question(quiz_id, 2, MULTIPLE_CHOICE, is_multiple=1),
    }


@pytest.fixture
def attempt_id(connection, classroom):
    return start_attempt(connection, classroom["student_id"], classroom["quiz_id"])


def test_insert_quiz_and_get_quiz_by_id(connection, school):
    course_id = school.course()
    quiz_id = school.quiz(course_id, "QCM final", pass_threshold=80, is_retakable=0)
    quiz = get_quiz(connection, quiz_id)
    assert (quiz["course_id"], quiz["title"], quiz["pass_threshold"], quiz["is_retakable"]) == (course_id, "QCM final", 80, 0)


def test_get_unknown_quiz_returns_none(connection):
    assert get_quiz(connection, 999) is None


def test_insert_quiz_accepts_several_quizzes_per_course(connection, school):
    course_id = school.course()
    school.quiz(course_id, "QCM 1")
    school.quiz(course_id, "QCM 2")
    assert len(list_quizzes(connection, course_id)) == 2


def test_insert_quiz_requires_a_title(school):
    with pytest.raises(sqlite3.IntegrityError):
        school.quiz(school.course(), title=None)


def test_insert_quiz_refuses_unknown_course(school):
    with pytest.raises(sqlite3.IntegrityError):
        school.quiz(999)


def test_list_quizzes_by_course_follows_the_steps_and_ignores_other_courses(connection, school):
    course_id = school.course("Python")
    second_quiz_id = school.quiz(course_id, "QCM 2", is_retakable=0)
    first_quiz_id = school.quiz(course_id, "QCM 1")
    school.step(course_id, 1, quiz_id=first_quiz_id)
    school.step(course_id, 2, lesson_id=school.lesson(course_id))
    school.step(course_id, 3, quiz_id=second_quiz_id)
    school.quiz(school.course("Algo"), "Autre cours")
    rows = list_quizzes(connection, course_id)
    assert [(row["position"], row["title"], row["is_retakable"]) for row in rows] == [(1, "QCM 1", 1), (3, "QCM 2", 0)]


def test_update_quiz_retakable_changes_the_retake_setting(connection, school):
    quiz_id = school.quiz(school.course())
    assert school.run("qcm/update_quiz_retakable", {"id": quiz_id, "is_retakable": 0}).rowcount == 1
    assert get_quiz(connection, quiz_id)["is_retakable"] == 0


def test_update_quiz_retakable_refuses_a_value_other_than_0_or_1(school):
    with pytest.raises(sqlite3.IntegrityError):
        school.run("qcm/update_quiz_retakable", {"id": school.quiz(school.course()), "is_retakable": 2})


def test_update_quiz_pass_threshold_changes_the_threshold(connection, school):
    quiz_id = school.quiz(school.course())
    assert school.run("qcm/update_quiz_pass_threshold", {"id": quiz_id, "pass_threshold": 85}).rowcount == 1
    assert get_quiz(connection, quiz_id)["pass_threshold"] == 85


@pytest.mark.parametrize("pass_threshold", [-1, 101])
def test_update_quiz_pass_threshold_refuses_a_value_outside_0_to_100(school, pass_threshold):
    with pytest.raises(sqlite3.IntegrityError):
        school.run("qcm/update_quiz_pass_threshold", {"id": school.quiz(school.course()), "pass_threshold": pass_threshold})


def test_update_quiz_pass_threshold_keeps_the_result_of_submitted_attempts(connection, school):
    quiz_id = school.quiz(school.course())
    attempt_id = school.submit(school.student(), quiz_id, 75, 1)
    school.run("qcm/update_quiz_pass_threshold", {"id": quiz_id, "pass_threshold": 90})
    attempt = connection.execute(load_query("qcm/get_attempt_by_id"), {"id": attempt_id}).fetchone()
    assert (attempt["passed"], attempt["pass_threshold_at_submission"]) == (1, 70)


def test_list_questions_by_quiz_is_ordered_with_type_and_lesson(connection, school):
    course_id = school.course()
    lesson_id = school.lesson(course_id, "Boucles")
    quiz_id = school.quiz(course_id)
    school.question(quiz_id, 2, MULTIPLE_CHOICE, is_multiple=1, lesson_id=lesson_id)
    school.question(quiz_id, 1, SINGLE_CHOICE)
    school.question(school.quiz(school.course("Algo")), 1, SINGLE_CHOICE)
    rows = list_questions(connection, quiz_id)
    assert [(row["position"], row["is_multiple"], row["lesson_id"], row["lesson_title"]) for row in rows] == [
        (1, 0, None, None), (2, 1, lesson_id, "Boucles")
    ]


def test_insert_question_refuses_a_lesson_of_another_course(school):
    quiz_id = school.quiz(school.course("Python"))
    other_course_lesson_id = school.lesson(school.course("Algo"))
    with pytest.raises(sqlite3.IntegrityError, match="lesson of another course"):
        school.question(quiz_id, 1, SINGLE_CHOICE, lesson_id=other_course_lesson_id)


def test_insert_option_refuses_a_second_correct_answer_on_a_single_choice_question(school):
    with pytest.raises(sqlite3.IntegrityError, match="two correct answers"):
        school.question(school.quiz(school.course()), 1, {"A": 1, "B": 1})


def test_insert_option_accepts_several_correct_answers_on_a_multiple_choice_question(connection, school):
    question = school.question(school.quiz(school.course()), 1, MULTIPLE_CHOICE, is_multiple=1)
    correct_count = connection.execute("SELECT COUNT(*) FROM options WHERE question_id = ? AND is_correct = 1",
                                       (question["id"],)).fetchone()[0]
    assert correct_count == 2


def test_list_options_without_is_correct_by_quiz_hides_is_correct_and_follows_the_order(connection, school):
    quiz_id = school.quiz(school.course())
    school.question(quiz_id, 2, {"Q2-A": 1})
    school.question(quiz_id, 1, {"Q1-A": 0, "Q1-B": 1})
    rows = list_student_options(connection, quiz_id)
    assert [row["text"] for row in rows] == ["Q1-A", "Q1-B", "Q2-A"]
    assert "is_correct" not in rows[0].keys()


def test_delete_quiz_content_in_order_allows_a_reimport(connection, school):
    course_id = school.course()
    quiz_id = school.quiz(course_id)
    school.step(course_id, 1, quiz_id=quiz_id)
    school.question(quiz_id, 1, SINGLE_CHOICE)
    for query_name, params in (("steps/delete_course_steps_by_course", {"course_id": course_id}),
                               ("qcm/delete_options_by_quiz", {"quiz_id": quiz_id}),
                               ("qcm/delete_questions_by_quiz", {"quiz_id": quiz_id}),
                               ("qcm/delete_quizzes_by_course", {"course_id": course_id})):
        school.run(query_name, params)
    assert list_quizzes(connection, course_id) == []
    assert connection.execute("SELECT COUNT(*) FROM options").fetchone()[0] == 0


def test_delete_quizzes_by_course_is_refused_once_an_attempt_exists(school):
    course_id = school.course()
    school.start(school.student(), school.quiz(course_id))
    with pytest.raises(sqlite3.IntegrityError):
        school.run("qcm/delete_quizzes_by_course", {"course_id": course_id})


def test_delete_options_by_quiz_is_refused_once_an_answer_exists(connection, school, classroom, attempt_id):
    answer(connection, attempt_id, classroom["student_id"], classroom["single"], "A")
    with pytest.raises(sqlite3.IntegrityError):
        school.run("qcm/delete_options_by_quiz", {"quiz_id": classroom["quiz_id"]})


def test_insert_attempt_accepts_a_quiz_whose_step_is_open(connection, classroom):
    assert try_to_start_attempt(connection, classroom["student_id"], classroom["quiz_id"]) == 1


def test_insert_attempt_starts_an_unsubmitted_attempt(connection, attempt_id):
    attempt = connection.execute(load_query("qcm/get_attempt_by_id"), {"id": attempt_id}).fetchone()
    assert attempt["started_at"] is not None
    assert (attempt["submitted_at"], attempt["score_percent"], attempt["passed"]) == (None, None, None)


def test_insert_attempt_refuses_a_quiz_after_an_uncompleted_lesson(connection, school):
    group_id = school.group()
    lesson_id, quiz_id = school.steps(school.course(group_ids=[group_id]), ("lesson", "Leçon"), ("quiz", "QCM"))
    student_id = school.student(group_id=group_id)
    assert try_to_start_attempt(connection, student_id, quiz_id) == 0
    school.complete(student_id, lesson_id)
    assert try_to_start_attempt(connection, student_id, quiz_id) == 1


def test_insert_attempt_refuses_a_quiz_outside_the_steps(connection, school, classroom):
    quiz_outside_steps_id = school.quiz(classroom["course_id"], "Hors parcours")
    assert try_to_start_attempt(connection, classroom["student_id"], quiz_outside_steps_id) == 0


def test_insert_attempt_refuses_a_draft_course(connection, school, classroom):
    school.run("courses/update_course_publication", {"id": classroom["course_id"], "is_published": 0})
    assert try_to_start_attempt(connection, classroom["student_id"], classroom["quiz_id"]) == 0


def test_insert_attempt_refuses_a_course_before_it_opens(connection, school, classroom):
    school.run("courses/update_group_course_availability",
               {"group_id": classroom["group_id"], "course_id": classroom["course_id"], "available_at": FUTURE_DATE})
    assert try_to_start_attempt(connection, classroom["student_id"], classroom["quiz_id"]) == 0


def test_insert_attempt_refuses_a_student_of_another_group_or_a_teacher(connection, school, classroom):
    other_student_id = school.student("other@epitech.eu", group_id=school.group("Promo B"))
    teacher_id = school.teacher(group_ids=[classroom["group_id"]])
    assert try_to_start_attempt(connection, other_student_id, classroom["quiz_id"]) == 0
    assert try_to_start_attempt(connection, teacher_id, classroom["quiz_id"]) == 0


def test_insert_attempt_refuses_a_second_attempt_while_one_is_in_progress(connection, classroom, attempt_id):
    assert try_to_start_attempt(connection, classroom["student_id"], classroom["quiz_id"]) == 0


def test_insert_attempt_accepts_a_new_attempt_after_a_submission_on_a_retakable_quiz(connection, classroom, attempt_id):
    submit(connection, attempt_id, classroom["student_id"])
    assert try_to_start_attempt(connection, classroom["student_id"], classroom["quiz_id"]) == 1


def test_insert_attempt_refuses_a_new_attempt_after_a_submission_on_a_quiz_that_is_not_retakable(connection, school, classroom, attempt_id):
    school.run("qcm/update_quiz_retakable", {"id": classroom["quiz_id"], "is_retakable": 0})
    submit(connection, attempt_id, classroom["student_id"])
    assert try_to_start_attempt(connection, classroom["student_id"], classroom["quiz_id"]) == 0


def test_insert_attempt_accepts_the_first_attempt_of_a_quiz_that_is_not_retakable(connection, school, classroom):
    school.run("qcm/update_quiz_retakable", {"id": classroom["quiz_id"], "is_retakable": 0})
    assert try_to_start_attempt(connection, classroom["student_id"], classroom["quiz_id"]) == 1


def test_insert_attempt_answer_accepts_one_answer_to_a_single_choice_question(connection, classroom, attempt_id):
    assert answer(connection, attempt_id, classroom["student_id"], classroom["single"], "A") == 1


def test_insert_attempt_answer_refuses_a_second_answer_to_a_single_choice_question(connection, classroom, attempt_id):
    answer(connection, attempt_id, classroom["student_id"], classroom["single"], "A")
    assert answer(connection, attempt_id, classroom["student_id"], classroom["single"], "B") == 0
    assert chosen_labels(connection, attempt_id, classroom["single"]) == ["A"]


def test_insert_attempt_answer_accepts_several_answers_to_a_multiple_choice_question(connection, classroom, attempt_id):
    for label in ("A", "C"):
        assert answer(connection, attempt_id, classroom["student_id"], classroom["multiple"], label) == 1
    assert chosen_labels(connection, attempt_id, classroom["multiple"]) == ["A", "C"]


def test_insert_attempt_answer_ignores_the_same_answer_given_twice(connection, classroom, attempt_id):
    answer(connection, attempt_id, classroom["student_id"], classroom["multiple"], "A")
    assert answer(connection, attempt_id, classroom["student_id"], classroom["multiple"], "A") == 0


def test_insert_attempt_answer_refuses_a_question_of_another_quiz(connection, school, classroom, attempt_id):
    other_question = school.question(school.quiz(classroom["course_id"], "Autre QCM"), 1, SINGLE_CHOICE)
    assert answer(connection, attempt_id, classroom["student_id"], other_question, "A") == 0


def test_insert_attempt_answer_refuses_an_option_of_another_question(connection, classroom, attempt_id):
    mixed_question = {"id": classroom["single"]["id"], "options": classroom["multiple"]["options"]}
    assert answer(connection, attempt_id, classroom["student_id"], mixed_question, "A") == 0


def test_insert_attempt_answer_refuses_an_answer_after_submission(connection, classroom, attempt_id):
    submit(connection, attempt_id, classroom["student_id"])
    assert answer(connection, attempt_id, classroom["student_id"], classroom["single"], "A") == 0


def test_insert_attempt_answer_refuses_the_attempt_of_another_student(connection, school, classroom, attempt_id):
    classmate_id = school.student("classmate@epitech.eu", group_id=classroom["group_id"])
    assert answer(connection, attempt_id, classmate_id, classroom["single"], "A") == 0


def test_answers_can_be_changed_before_submission(connection, classroom, attempt_id):
    student_id = classroom["student_id"]
    answer(connection, attempt_id, student_id, classroom["single"], "A")
    assert clear_answer(connection, attempt_id, student_id, classroom["single"]) == 1
    assert answer(connection, attempt_id, student_id, classroom["single"], "B") == 1
    assert chosen_labels(connection, attempt_id, classroom["single"]) == ["B"]


def test_answers_cannot_be_changed_after_submission(connection, classroom, attempt_id):
    answer(connection, attempt_id, classroom["student_id"], classroom["single"], "A")
    submit(connection, attempt_id, classroom["student_id"])
    assert clear_answer(connection, attempt_id, classroom["student_id"], classroom["single"]) == 0
    assert chosen_labels(connection, attempt_id, classroom["single"]) == ["A"]


def test_answers_cannot_be_cleared_by_another_student(connection, school, classroom, attempt_id):
    answer(connection, attempt_id, classroom["student_id"], classroom["single"], "A")
    classmate_id = school.student("classmate@epitech.eu", group_id=classroom["group_id"])
    assert clear_answer(connection, attempt_id, classmate_id, classroom["single"]) == 0


def answer_all(connection, classroom, attempt_id, single_labels, multiple_labels):
    for label in single_labels:
        answer(connection, attempt_id, classroom["student_id"], classroom["single"], label)
    for label in multiple_labels:
        answer(connection, attempt_id, classroom["student_id"], classroom["multiple"], label)


@pytest.mark.parametrize("single_labels, multiple_labels, expected_score, expected_passed", [
    (["A"], ["A", "B"], 100, 1),
    (["A"], ["A"], 50, 0),
    (["A"], ["A", "C"], 50, 0),
    (["A"], ["A", "B", "C"], 50, 0),
    (["B"], ["A", "B"], 50, 0),
    (["A"], [], 50, 0),
    ([], [], 0, 0),
])
def test_update_attempt_submission_computes_the_score_all_or_nothing(connection, classroom, attempt_id, single_labels,
                                                                     multiple_labels, expected_score, expected_passed):
    answer_all(connection, classroom, attempt_id, single_labels, multiple_labels)
    assert submit(connection, attempt_id, classroom["student_id"]) == 1
    attempt = get_attempt(connection, attempt_id)
    assert (attempt["score_percent"], attempt["passed"], attempt["pass_threshold_at_submission"]) == (
        expected_score, expected_passed, 70
    )


def test_update_attempt_submission_passes_at_the_threshold(connection, school, classroom, attempt_id):
    school.run("qcm/update_quiz_pass_threshold", {"id": classroom["quiz_id"], "pass_threshold": 50})
    answer_all(connection, classroom, attempt_id, ["A"], [])
    submit(connection, attempt_id, classroom["student_id"])
    attempt = get_attempt(connection, attempt_id)
    assert (attempt["score_percent"], attempt["passed"]) == (50, 1)


def test_update_attempt_submission_rounds_the_score(connection, school, classroom, attempt_id):
    school.question(classroom["quiz_id"], 3, SINGLE_CHOICE)
    answer_all(connection, classroom, attempt_id, ["A"], [])
    submit(connection, attempt_id, classroom["student_id"])
    assert get_attempt(connection, attempt_id)["score_percent"] == 33


def test_update_attempt_submission_is_not_mixed_between_attempts(connection, school, classroom, attempt_id):
    answer_all(connection, classroom, attempt_id, ["A"], ["A", "B"])
    classmate_id = school.student("classmate@epitech.eu", group_id=classroom["group_id"])
    classmate_attempt_id = start_attempt(connection, classmate_id, classroom["quiz_id"])
    submit(connection, classmate_attempt_id, classmate_id)
    assert get_attempt(connection, classmate_attempt_id)["score_percent"] == 0


def test_update_attempt_submission_refuses_the_attempt_of_another_student(connection, school, classroom, attempt_id):
    classmate_id = school.student("classmate@epitech.eu", group_id=classroom["group_id"])
    assert submit(connection, attempt_id, classmate_id) == 0
    assert get_attempt(connection, attempt_id)["submitted_at"] is None


def test_update_attempt_submission_refuses_a_quiz_without_question(connection, school, classroom):
    attempt_id = school.start(classroom["student_id"], school.quiz(classroom["course_id"], "QCM vide"))
    assert submit(connection, attempt_id, classroom["student_id"]) == 0


def test_update_attempt_submission_refuses_an_attempt_already_submitted(connection, classroom, attempt_id):
    answer_all(connection, classroom, attempt_id, ["A"], [])
    assert submit(connection, attempt_id, classroom["student_id"]) == 1
    connection.execute("DELETE FROM attempt_answers WHERE attempt_id = ?", (attempt_id,))
    assert submit(connection, attempt_id, classroom["student_id"]) == 0
    attempt = get_attempt(connection, attempt_id)
    assert (attempt["score_percent"], attempt["passed"], attempt["submitted_at"] is not None) == (50, 0, True)


def test_update_attempt_submission_freezes_the_current_threshold_of_the_quiz(connection, school, classroom, attempt_id):
    school.run("qcm/update_quiz_pass_threshold", {"id": classroom["quiz_id"], "pass_threshold": 50})
    answer_all(connection, classroom, attempt_id, ["A"], [])
    submit(connection, attempt_id, classroom["student_id"])
    school.run("qcm/update_quiz_pass_threshold", {"id": classroom["quiz_id"], "pass_threshold": 90})
    attempt = get_attempt(connection, attempt_id)
    assert (attempt["passed"], attempt["pass_threshold_at_submission"]) == (1, 50)


def test_attempt_in_progress_has_no_frozen_threshold(connection, classroom, attempt_id):
    [attempt] = list_attempts(connection, classroom["quiz_id"], classroom["student_id"])
    assert (attempt["id"], attempt["pass_threshold_at_submission"]) == (attempt_id, None)


def test_get_attempt_by_id_and_user_returns_the_attempt_of_its_student(connection, classroom, attempt_id):
    attempt = get_own_attempt(connection, attempt_id, classroom["student_id"])
    assert (attempt["id"], attempt["quiz_id"], attempt["submitted_at"]) == (attempt_id, classroom["quiz_id"], None)


def test_get_attempt_by_id_and_user_hides_the_attempt_of_another_student(connection, school, classroom, attempt_id):
    classmate_id = school.student("classmate@epitech.eu", group_id=classroom["group_id"])
    assert get_own_attempt(connection, attempt_id, classmate_id) is None


def test_list_corrections_shows_every_option_with_correctness_and_choices(connection, classroom, attempt_id):
    student_id = classroom["student_id"]
    answer(connection, attempt_id, student_id, classroom["single"], "A")
    answer(connection, attempt_id, student_id, classroom["multiple"], "A")
    answer(connection, attempt_id, student_id, classroom["multiple"], "C")
    submit(connection, attempt_id, classroom["student_id"])
    expected = [
        (1, "A", 1, 1, 1), (1, "B", 0, 0, 1),
        (2, "A", 1, 1, 0), (2, "B", 1, 0, 0), (2, "C", 0, 1, 0),
    ]
    for rows in (list_corrections(connection, attempt_id), list_own_corrections(connection, attempt_id, student_id)):
        assert [(row["question_position"], row["option_text"], row["is_correct"], row["is_chosen"], row["is_question_correct"])
                for row in rows] == expected


def test_list_corrections_returns_nothing_before_submission(connection, classroom, attempt_id):
    answer(connection, attempt_id, classroom["student_id"], classroom["single"], "A")
    assert list_corrections(connection, attempt_id) == []
    assert list_own_corrections(connection, attempt_id, classroom["student_id"]) == []


def test_list_corrections_by_attempt_and_user_hides_the_correction_of_another_student(connection, school, classroom, attempt_id):
    submit(connection, attempt_id, classroom["student_id"])
    classmate_id = school.student("classmate@epitech.eu", group_id=classroom["group_id"])
    assert list_own_corrections(connection, attempt_id, classmate_id) == []


def test_get_quiz_by_id_and_user_returns_an_open_quiz(connection, classroom):
    quiz = get_open_quiz(connection, classroom["quiz_id"], classroom["student_id"])
    assert (quiz["id"], quiz["title"], quiz["pass_threshold"], quiz["is_retakable"]) == (classroom["quiz_id"], "QCM final", 70, 1)


def test_get_quiz_by_id_and_user_hides_a_locked_quiz(connection, school):
    group_id = school.group()
    course_id = school.course(group_ids=[group_id])
    _, quiz_id = school.steps(course_id, ("lesson", "Leçon"), ("quiz", "QCM final"))
    assert get_open_quiz(connection, quiz_id, school.student(group_id=group_id)) is None


def test_get_quiz_by_id_and_user_hides_a_quiz_outside_the_steps_or_of_another_group(connection, school, classroom):
    loose_quiz_id = school.quiz(classroom["course_id"], "Hors parcours")
    outsider_id = school.student("outsider@epitech.eu", group_id=school.group("Promo B"))
    assert get_open_quiz(connection, loose_quiz_id, classroom["student_id"]) is None
    assert get_open_quiz(connection, classroom["quiz_id"], outsider_id) is None


def test_get_quiz_by_id_and_user_hides_a_quiz_of_a_draft_course(connection, school):
    group_id = school.group()
    quiz_id = school.quiz(school.course(group_ids=[group_id], is_published=0))
    assert get_open_quiz(connection, quiz_id, school.student(group_id=group_id)) is None


def get_best_attempt(connection, quiz_id, user_id):
    return connection.execute(load_query("qcm/get_best_attempt_by_quiz_and_user"), {"quiz_id": quiz_id, "user_id": user_id}).fetchone()


def list_attempts(connection, quiz_id, user_id):
    return connection.execute(load_query("qcm/list_attempts_by_quiz_and_user"), {"quiz_id": quiz_id, "user_id": user_id}).fetchall()


def get_attempt_in_progress(connection, quiz_id, user_id):
    return connection.execute(load_query("qcm/get_attempt_in_progress_by_quiz_and_user"), {"quiz_id": quiz_id, "user_id": user_id}).fetchone()


def test_get_best_attempt_returns_none_without_a_submitted_attempt(connection, school, classroom):
    school.start(classroom["student_id"], classroom["quiz_id"])
    assert get_best_attempt(connection, classroom["quiz_id"], classroom["student_id"]) is None


def test_get_best_attempt_returns_the_highest_score(connection, school, classroom):
    school.submit(classroom["student_id"], classroom["quiz_id"], 40, 0)
    best_attempt_id = school.submit(classroom["student_id"], classroom["quiz_id"], 60, 0)
    assert get_best_attempt(connection, classroom["quiz_id"], classroom["student_id"])["id"] == best_attempt_id


def test_get_best_attempt_returns_the_oldest_of_equal_scores(connection, school, classroom):
    school.submit(classroom["student_id"], classroom["quiz_id"], 80, 1, "2026-10-26 12:00:00")
    oldest_attempt_id = school.submit(classroom["student_id"], classroom["quiz_id"], 80, 1, "2026-10-26 09:00:00")
    assert get_best_attempt(connection, classroom["quiz_id"], classroom["student_id"])["id"] == oldest_attempt_id


def test_get_best_attempt_prefers_a_passed_attempt_to_a_higher_failed_score(connection, school, classroom):
    passed_attempt_id = school.submit(classroom["student_id"], classroom["quiz_id"], 70, 1)
    school.submit(classroom["student_id"], classroom["quiz_id"], 75, 0)
    assert get_best_attempt(connection, classroom["quiz_id"], classroom["student_id"])["id"] == passed_attempt_id


def test_get_best_attempt_ignores_another_student_and_another_quiz(connection, school, classroom):
    school.submit(school.student("emma@epitech.eu", group_id=classroom["group_id"]), classroom["quiz_id"], 100, 1)
    school.submit(classroom["student_id"], school.quiz(classroom["course_id"], "Autre QCM"), 100, 1)
    assert get_best_attempt(connection, classroom["quiz_id"], classroom["student_id"]) is None


def test_list_attempts_returns_the_newest_attempt_first_with_the_one_in_progress(connection, school, classroom):
    submitted_attempt_id = school.submit(classroom["student_id"], classroom["quiz_id"], 40, 0, "2026-10-25 10:00:00")
    in_progress_attempt_id = school.start(classroom["student_id"], classroom["quiz_id"], "2026-10-26 10:00:00")
    rows = list_attempts(connection, classroom["quiz_id"], classroom["student_id"])
    assert [(row["id"], row["submitted_at"] is None) for row in rows] == [(in_progress_attempt_id, True), (submitted_attempt_id, False)]


def test_list_attempts_excludes_another_student_and_another_quiz(connection, school, classroom):
    school.start(school.student("emma@epitech.eu", group_id=classroom["group_id"]), classroom["quiz_id"])
    school.start(classroom["student_id"], school.quiz(classroom["course_id"], "Autre QCM"))
    assert list_attempts(connection, classroom["quiz_id"], classroom["student_id"]) == []


def test_get_attempt_in_progress_returns_the_unsubmitted_attempt_only(connection, school, classroom):
    assert get_attempt_in_progress(connection, classroom["quiz_id"], classroom["student_id"]) is None
    school.submit(classroom["student_id"], classroom["quiz_id"], 40, 0)
    in_progress_attempt_id = school.start(classroom["student_id"], classroom["quiz_id"])
    assert get_attempt_in_progress(connection, classroom["quiz_id"], classroom["student_id"])["id"] == in_progress_attempt_id


def test_get_attempt_in_progress_ignores_another_student_and_another_quiz(connection, school, classroom):
    school.start(school.student("emma@epitech.eu", group_id=classroom["group_id"]), classroom["quiz_id"])
    school.start(classroom["student_id"], school.quiz(classroom["course_id"], "Autre QCM"))
    assert get_attempt_in_progress(connection, classroom["quiz_id"], classroom["student_id"]) is None


def list_history(connection, user_id):
    return connection.execute(load_query("qcm/list_attempts_by_user"), {"user_id": user_id}).fetchall()


def test_list_attempts_by_user_lists_the_submitted_attempts_newest_first_with_course_quiz_and_threshold(connection, school, classroom):
    student_id = classroom["student_id"]
    older_id = school.submit(student_id, classroom["quiz_id"], 40, 0, "2026-10-20 10:00:00")
    newer_id = school.submit(student_id, classroom["quiz_id"], 85, 1, "2026-10-26 10:00:00")
    rows = list_history(connection, student_id)
    assert [(row["id"], row["course_title"], row["quiz_title"], row["score_percent"], row["passed"], row["pass_threshold_at_submission"])
            for row in rows] == [(newer_id, "Python", "QCM final", 85, 1, 70), (older_id, "Python", "QCM final", 40, 0, 70)]
    assert rows[0]["submitted_at"] == "2026-10-26 10:00:00"


def test_list_attempts_by_user_covers_every_quiz_of_the_student(connection, school, classroom):
    other_quiz_id = school.quiz(school.course("Algo"), "QCM Algo")
    school.submit(classroom["student_id"], classroom["quiz_id"], 80, 1, "2026-10-20 10:00:00")
    school.submit(classroom["student_id"], other_quiz_id, 60, 0, "2026-10-26 10:00:00")
    assert [row["quiz_title"] for row in list_history(connection, classroom["student_id"])] == ["QCM Algo", "QCM final"]


def test_list_attempts_by_user_ignores_attempts_in_progress(connection, school, classroom):
    school.start(classroom["student_id"], classroom["quiz_id"])
    assert list_history(connection, classroom["student_id"]) == []


def test_list_attempts_by_user_ignores_the_attempts_of_another_student(connection, school, classroom):
    school.submit(school.student("emma@epitech.eu", group_id=classroom["group_id"]), classroom["quiz_id"], 90, 1)
    assert list_history(connection, classroom["student_id"]) == []


def test_list_attempts_by_user_keeps_the_threshold_frozen_at_submission(connection, school, classroom, attempt_id):
    answer_all(connection, classroom, attempt_id, ["A"], ["A", "B"])
    submit(connection, attempt_id, classroom["student_id"])
    school.run("qcm/update_quiz_pass_threshold", {"id": classroom["quiz_id"], "pass_threshold": 90})
    [row] = list_history(connection, classroom["student_id"])
    assert (row["score_percent"], row["passed"], row["pass_threshold_at_submission"]) == (100, 1, 70)


def test_get_best_attempt_gives_the_threshold_frozen_at_submission(connection, school, classroom):
    school.submit(classroom["student_id"], classroom["quiz_id"], 80, 1)
    school.run("qcm/update_quiz_pass_threshold", {"id": classroom["quiz_id"], "pass_threshold": 95})
    assert get_best_attempt(connection, classroom["quiz_id"], classroom["student_id"])["pass_threshold_at_submission"] == 70


def test_list_questions_and_options_by_quiz_and_user_show_an_open_quiz_without_answers(connection, classroom):
    questions = list_own_questions(connection, classroom["quiz_id"], classroom["student_id"])
    options = list_own_options(connection, classroom["quiz_id"], classroom["student_id"])
    assert [(row["position"], row["is_multiple"]) for row in questions] == [(1, 0), (2, 1)]
    assert "lesson_id" not in questions[0].keys()
    assert [(row["question_id"], row["text"]) for row in options] == [
        (classroom["single"]["id"], "A"), (classroom["single"]["id"], "B"),
        (classroom["multiple"]["id"], "A"), (classroom["multiple"]["id"], "B"), (classroom["multiple"]["id"], "C"),
    ]
    assert "is_correct" not in options[0].keys()


def assert_quiz_hidden(connection, quiz_id, user_id):
    assert list_own_questions(connection, quiz_id, user_id) == []
    assert list_own_options(connection, quiz_id, user_id) == []


def test_list_questions_and_options_by_quiz_and_user_hide_a_locked_quiz(connection, school):
    group_id = school.group()
    course_id = school.course(group_ids=[group_id])
    _, quiz_id = school.steps(course_id, ("lesson", "Leçon"), ("quiz", "QCM final"))
    school.question(quiz_id, 1, SINGLE_CHOICE)
    assert_quiz_hidden(connection, quiz_id, school.student(group_id=group_id))


def test_list_questions_and_options_by_quiz_and_user_hide_a_quiz_of_another_group(connection, school, classroom):
    assert_quiz_hidden(connection, classroom["quiz_id"], school.student("outsider@epitech.eu", group_id=school.group("Promo B")))


def test_list_questions_and_options_by_quiz_and_user_hide_a_quiz_of_a_draft_course(connection, school, classroom):
    school.run("courses/update_course_publication", {"id": classroom["course_id"], "is_published": 0})
    assert_quiz_hidden(connection, classroom["quiz_id"], classroom["student_id"])


def test_list_questions_and_options_by_quiz_and_user_hide_a_quiz_not_open_yet(connection, school, classroom):
    params = {"group_id": classroom["group_id"], "course_id": classroom["course_id"], "available_at": FUTURE_DATE}
    school.run("courses/update_group_course_availability", params)
    assert_quiz_hidden(connection, classroom["quiz_id"], classroom["student_id"])


def list_own_answers(connection, attempt_id, user_id):
    params = {"attempt_id": attempt_id, "user_id": user_id}
    return [tuple(row) for row in connection.execute(load_query("qcm/list_attempt_answers_by_attempt_and_user"), params)]


def test_list_attempt_answers_by_attempt_and_user_lists_the_checked_options_in_order(connection, classroom, attempt_id):
    answer_all(connection, classroom, attempt_id, ["B"], ["C", "A"])
    rows = connection.execute(load_query("qcm/list_attempt_answers_by_attempt_and_user"),
                              {"attempt_id": attempt_id, "user_id": classroom["student_id"]}).fetchall()
    assert [tuple(row) for row in rows] == [
        (classroom["single"]["id"], classroom["single"]["options"]["B"]),
        (classroom["multiple"]["id"], classroom["multiple"]["options"]["A"]),
        (classroom["multiple"]["id"], classroom["multiple"]["options"]["C"]),
    ]
    assert rows[0].keys() == ["question_id", "option_id"]


def test_list_attempt_answers_by_attempt_and_user_hides_the_answers_of_another_student(connection, school, classroom, attempt_id):
    answer_all(connection, classroom, attempt_id, ["A"], ["A"])
    classmate_id = school.student("classmate@epitech.eu", group_id=classroom["group_id"])
    assert list_own_answers(connection, attempt_id, classmate_id) == []


def insert_quiz_if_allowed(school, course_id, title="QCM final"):
    params = {"course_id": course_id, "title": title, "pass_threshold": 70, "is_retakable": 1}
    return school.run("qcm/insert_quiz_unless_title_used_or_course_started", params)


def test_insert_quiz_unless_title_used_or_course_started_creates_a_quiz_in_a_draft(connection, school):
    course_id = school.course(is_published=0)
    cursor = insert_quiz_if_allowed(school, course_id)
    assert cursor.rowcount == 1
    assert get_quiz(connection, cursor.lastrowid)["course_id"] == course_id


def test_insert_quiz_unless_title_used_or_course_started_creates_a_quiz_in_a_published_course(school):
    course_id = school.course(is_published=1)
    assert insert_quiz_if_allowed(school, course_id).rowcount == 1


def test_insert_quiz_unless_title_used_or_course_started_refuses_an_unknown_course(school):
    assert insert_quiz_if_allowed(school, 999).rowcount == 0


def test_insert_quiz_unless_title_used_or_course_started_refuses_a_title_already_in_the_course(connection, school):
    course_id = school.course(is_published=0)
    other_course_id = school.course("Algo", is_published=0)
    insert_quiz_if_allowed(school, course_id)
    assert insert_quiz_if_allowed(school, course_id).rowcount == 0
    assert insert_quiz_if_allowed(school, course_id, "Autre titre").rowcount == 1
    assert insert_quiz_if_allowed(school, other_course_id).rowcount == 1
    assert len(list_quizzes(connection, course_id)) == 2


@pytest.mark.parametrize("is_published", [0, 1])
def test_insert_quiz_unless_title_used_or_course_started_refuses_a_course_with_a_completed_lesson(school, is_published):
    course_id = school.course(is_published=is_published)
    lesson_id = school.lesson(course_id)
    school.complete(school.student(), lesson_id)
    assert insert_quiz_if_allowed(school, course_id).rowcount == 0


@pytest.mark.parametrize("is_published", [0, 1])
def test_insert_quiz_unless_title_used_or_course_started_refuses_a_course_with_a_quiz_attempt(school, is_published):
    course_id = school.course(is_published=is_published)
    school.start(school.student(), school.quiz(course_id, "QCM 1"))
    assert insert_quiz_if_allowed(school, course_id, "QCM 2").rowcount == 0


def list_quiz_steps(connection, user_id):
    return connection.execute(load_query("qcm/list_quiz_steps_by_user"), {"user_id": user_id}).fetchall()


def get_quiz_step(connection, quiz_id, user_id):
    return connection.execute(load_query("qcm/get_quiz_step_by_id_and_user"), {"quiz_id": quiz_id, "user_id": user_id}).fetchone()


def get_submitted_attempt(connection, attempt_id, user_id):
    params = {"id": attempt_id, "user_id": user_id}
    return connection.execute(load_query("qcm/get_submitted_attempt_by_id_and_user"), params).fetchone()


def test_list_quiz_steps_by_user_gives_open_state_status_and_never_is_correct(connection, school, classroom):
    lesson_id = school.lesson(classroom["course_id"], "Intro")
    other_quiz_id = school.quiz(classroom["course_id"], "QCM bloqué")
    school.step(classroom["course_id"], 2, lesson_id=lesson_id)
    school.step(classroom["course_id"], 3, quiz_id=other_quiz_id)
    attempt_id = start_attempt(connection, classroom["student_id"], classroom["quiz_id"])
    answer(connection, attempt_id, classroom["student_id"], classroom["single"], "B")
    submit(connection, attempt_id, classroom["student_id"])
    rows = list_quiz_steps(connection, classroom["student_id"])
    assert [(row["title"], row["is_open"], row["status"], row["best_score_percent"], row["is_final_quiz"]) for row in rows] == [
        ("QCM final", 1, "failed", 0.0, 0),
        ("QCM bloqué", 0, "not_started", None, 1),
    ]
    assert "is_correct" not in rows[0].keys()


def test_list_quiz_steps_by_user_ignores_the_courses_of_another_group_and_drafts(connection, school, classroom):
    other_group = school.group("Promo B")
    other_course = school.course("Java", group_ids=[other_group])
    school.step(other_course, 1, quiz_id=school.quiz(other_course))
    draft = school.course("Brouillon", group_ids=[classroom["group_id"]], is_published=0)
    school.step(draft, 1, quiz_id=school.quiz(draft))
    assert [row["quiz_id"] for row in list_quiz_steps(connection, classroom["student_id"])] == [classroom["quiz_id"]]


def test_get_quiz_step_by_id_and_user_returns_only_an_open_quiz(connection, school, classroom):
    step = get_quiz_step(connection, classroom["quiz_id"], classroom["student_id"])
    assert (step["position"], step["is_done"], step["can_start_attempt"], step["status"], step["submitted_attempt_count"]) == (1, 0, 1, "not_started", 0)
    lesson_id = school.lesson(classroom["course_id"], "Intro")
    locked_quiz = school.quiz(classroom["course_id"], "Après l'intro")
    school.step(classroom["course_id"], 2, lesson_id=lesson_id)
    school.step(classroom["course_id"], 3, quiz_id=locked_quiz)
    assert get_quiz_step(connection, locked_quiz, classroom["student_id"]) is None
    outsider = school.student("outsider@epitech.eu")
    assert get_quiz_step(connection, classroom["quiz_id"], outsider) is None


def test_get_quiz_step_by_id_and_user_follows_the_attempts(connection, classroom):
    student_id = classroom["student_id"]
    attempt_id = start_attempt(connection, student_id, classroom["quiz_id"])
    step = get_quiz_step(connection, classroom["quiz_id"], student_id)
    assert (step["can_start_attempt"], step["status"]) == (0, "in_progress")
    for label, question in (("A", classroom["single"]), ("A", classroom["multiple"]), ("B", classroom["multiple"])):
        answer(connection, attempt_id, student_id, question, label)
    submit(connection, attempt_id, student_id)
    step = get_quiz_step(connection, classroom["quiz_id"], student_id)
    assert (step["is_done"], step["can_start_attempt"], step["status"], step["best_score_percent"], step["submitted_attempt_count"]) == (1, 1, "passed", 100.0, 1)


def test_get_submitted_attempt_by_id_and_user_needs_the_owner_and_a_submission(connection, school, classroom, attempt_id):
    student_id = classroom["student_id"]
    assert get_submitted_attempt(connection, attempt_id, student_id) is None
    answer(connection, attempt_id, student_id, classroom["single"], "A")
    submit(connection, attempt_id, student_id)
    row = get_submitted_attempt(connection, attempt_id, student_id)
    assert (row["quiz_title"], row["course_title"], row["score_percent"], row["passed"], row["pass_threshold_at_submission"]) == ("QCM final", "Python", 50.0, 0, 70)
    classmate_id = school.student("classmate@epitech.eu", group_id=classroom["group_id"])
    assert get_submitted_attempt(connection, attempt_id, classmate_id) is None


def test_get_submitted_attempt_by_id_and_user_tells_if_the_quiz_is_retakable_and_final(connection, school, classroom, attempt_id):
    student_id = classroom["student_id"]
    submit(connection, attempt_id, student_id)
    row = get_submitted_attempt(connection, attempt_id, student_id)
    assert (row["is_retakable"], row["is_final_quiz"]) == (1, 1)
    school.step(classroom["course_id"], 2, lesson_id=school.lesson(classroom["course_id"], "Après le QCM"))
    school.run("qcm/update_quiz_retakable", {"id": classroom["quiz_id"], "is_retakable": 0})
    row = get_submitted_attempt(connection, attempt_id, student_id)
    assert (row["is_retakable"], row["is_final_quiz"]) == (0, 0)
