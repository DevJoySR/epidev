"""Vérifie le passage d'un QCM par un élève (`services/quiz_attempts.py`)."""

import threading
from contextlib import closing

import pytest

from backend.services import quiz_attempts
from backend.services.quiz_attempts import (
    QuizAttemptError,
    QuizAttemptProblem,
    list_course_quiz_steps,
    load_attempt_result,
    load_question_page,
    load_quiz_overview,
    save_answer,
    start_attempt,
    submit_attempt,
)
from common.data_query import load_query
from common.database import get_connection

HUGE_IDENTIFIER = 2**70


@pytest.fixture
def run_query(database_file):
    def run(query_name, parameters):
        with closing(get_connection(database_file)) as connection:
            with connection:
                cursor = connection.execute(load_query(query_name), parameters)
        return cursor

    return run


@pytest.fixture
def read_rows(database_file):
    def read(sql, parameters=()):
        with closing(get_connection(database_file)) as connection:
            return [
                tuple(row)
                for row in connection.execute(sql, parameters).fetchall()
            ]

    return read


def add_question(run_query, quiz_id, position, answers, is_multiple=0):
    # answers : libellé -> 1 (bonne réponse) ou 0 ; retourne les identifiants
    question_id = run_query(
        "qcm/insert_question",
        {
            "quiz_id": quiz_id,
            "position": position,
            "text": f"Question <{position}> ?",
            "code_snippet": "print('<b>')" if position == 3 else None,
            "is_multiple": is_multiple,
            "lesson_id": None,
        },
    ).lastrowid
    option_ids = {}
    for option_position, (label, is_correct) in enumerate(
        answers.items(), start=1
    ):
        option_ids[label] = run_query(
            "qcm/insert_option",
            {
                "question_id": question_id,
                "position": option_position,
                "text": label,
                "is_correct": is_correct,
            },
        ).lastrowid
    return {"id": question_id, "options": option_ids}


@pytest.fixture
def classroom(run_query, create_user):
    # Un élève de « Web A », un cours publié : leçon L1, puis le QCM (3
    # questions : Q1 choix unique, Q2 choix multiples, Q3 choix unique avec
    # du code), puis un QCM final. Un camarade du même groupe.
    group_id = run_query("groups/insert_group", {"name": "Web A"}).lastrowid
    student_id = create_user(email="eleve@epitech.eu")
    classmate_id = create_user(email="camarade@epitech.eu")
    for user_id in (student_id, classmate_id):
        run_query(
            "users/update_user_group", {"id": user_id, "group_id": group_id}
        )
    course_id = run_query(
        "courses/insert_course",
        {"title": "Python", "description": None, "category": None},
    ).lastrowid
    run_query(
        "courses/update_course_publication",
        {"id": course_id, "is_published": 1},
    )
    run_query(
        "courses/insert_group_course",
        {"group_id": group_id, "course_id": course_id, "available_at": None},
    )
    lesson_id = run_query(
        "lessons/insert_lesson",
        {
            "course_id": course_id,
            "title": "L1",
            "html_content": "<p>x</p>",
            "kind": "normal",
            "unlock_threshold": None,
        },
    ).lastrowid
    quiz_ids = []
    for title in ("QCM boucles", "QCM final"):
        quiz_ids.append(
            run_query(
                "qcm/insert_quiz",
                {
                    "course_id": course_id,
                    "title": title,
                    "pass_threshold": 67,
                    "is_retakable": 1,
                },
            ).lastrowid
        )
    for position, (lesson, quiz) in enumerate(
        ((lesson_id, None), (None, quiz_ids[0]), (None, quiz_ids[1])),
        start=1,
    ):
        run_query(
            "steps/insert_course_step",
            {
                "course_id": course_id,
                "position": position,
                "lesson_id": lesson,
                "quiz_id": quiz,
            },
        )
    quiz_id = quiz_ids[0]
    questions = [
        add_question(run_query, quiz_id, 1, {"A": 1, "B": 0}),
        add_question(run_query, quiz_id, 2, {"A": 1, "B": 1, "C": 0}, 1),
        add_question(run_query, quiz_id, 3, {"A": 0, "B": 1}),
    ]
    final_question = add_question(run_query, quiz_ids[1], 1, {"X": 1})
    return {
        "student": student_id,
        "classmate": classmate_id,
        "course": course_id,
        "lesson": lesson_id,
        "quiz": quiz_id,
        "final_quiz": quiz_ids[1],
        "questions": questions,
        "final_question": final_question,
    }


@pytest.fixture
def open_quiz(run_query, classroom):
    # la leçon L1 terminée : le QCM (bloc 2) s'ouvre
    for user_id in (classroom["student"], classroom["classmate"]):
        run_query(
            "lessons/insert_lesson_completion",
            {"user_id": user_id, "lesson_id": classroom["lesson"]},
        )
    return classroom


@pytest.fixture
def student(app, open_quiz):
    # appels du service dans un contexte d'application, pour l'élève
    class StudentActions:
        def __init__(self, user_id):
            self.user_id = user_id
            self.quiz_id = open_quiz["quiz"]

        def call(self, function, *args):
            with app.app_context():
                return function(self.user_id, *args)

        def start(self, quiz_id=open_quiz["quiz"]):
            return self.call(start_attempt, quiz_id)

        def answer(self, attempt_id, position, labels, quiz_id=None):
            question = open_quiz["questions"][position - 1]
            option_ids = [str(question["options"][label]) for label in labels]
            return self.call(
                save_answer,
                quiz_id or open_quiz["quiz"],
                position,
                str(attempt_id),
                option_ids,
            )

        def submit(self, attempt_id, quiz_id=None):
            return self.call(
                submit_attempt, quiz_id or open_quiz["quiz"], str(attempt_id)
            )

    return StudentActions(open_quiz["student"])


@pytest.fixture
def classmate(student, open_quiz):
    return type(student)(open_quiz["classmate"])


def refused(problem, function, *args):
    with pytest.raises(QuizAttemptError) as error:
        function(*args)
    assert error.value.problem is problem


def chosen_labels(read_rows, attempt_id):
    return read_rows(
        "SELECT q.position, o.text FROM attempt_answers aa"
        " JOIN questions q ON q.id = aa.question_id"
        " JOIN options o ON o.id = aa.option_id"
        " WHERE aa.attempt_id = ? ORDER BY q.position, o.position",
        (attempt_id,),
    )


def attempt_state(read_rows, attempt_id):
    return read_rows(
        "SELECT submitted_at IS NOT NULL, score_percent, passed,"
        " pass_threshold_at_submission FROM attempts WHERE id = ?",
        (attempt_id,),
    )[0]


# Accès au QCM


def test_quiz_is_listed_locked_until_the_previous_lesson_is_done(
    app, classroom, run_query
):
    with app.app_context():
        before = list_course_quiz_steps(classroom["student"])
    run_query(
        "lessons/insert_lesson_completion",
        {"user_id": classroom["student"], "lesson_id": classroom["lesson"]},
    )
    with app.app_context():
        after = list_course_quiz_steps(classroom["student"])

    assert [
        (step.title, step.is_open, step.status)
        for step in before[classroom["course"]]
    ] == [
        ("QCM boucles", False, "not_started"),
        ("QCM final", False, "not_started"),
    ]
    assert [step.is_open for step in after[classroom["course"]]] == [
        True,
        False,
    ]


@pytest.mark.parametrize("quiz_key", ["final_quiz", "unknown", "huge"])
def test_overview_of_a_quiz_that_is_not_open_is_not_found(
    app, open_quiz, quiz_key
):
    quiz_id = {
        "final_quiz": open_quiz["final_quiz"],
        "unknown": 999,
        "huge": HUGE_IDENTIFIER,
    }[quiz_key]

    with app.app_context():
        refused(
            QuizAttemptProblem.NOT_FOUND,
            load_quiz_overview,
            open_quiz["student"],
            quiz_id,
        )


def test_quiz_of_an_unpublished_course_or_another_group_is_not_found(
    app, open_quiz, run_query, create_user
):
    outsider = create_user(email="dehors@epitech.eu")
    with app.app_context():
        refused(
            QuizAttemptProblem.NOT_FOUND,
            load_quiz_overview,
            outsider,
            open_quiz["quiz"],
        )
    run_query(
        "courses/update_course_publication",
        {"id": open_quiz["course"], "is_published": 0},
    )
    with app.app_context():
        refused(
            QuizAttemptProblem.NOT_FOUND,
            load_quiz_overview,
            open_quiz["student"],
            open_quiz["quiz"],
        )


def test_overview_shows_the_facts_without_correct_answers(app, open_quiz):
    with app.app_context():
        overview = load_quiz_overview(open_quiz["student"], open_quiz["quiz"])

    assert (
        overview.quiz["title"],
        overview.course_title,
        overview.question_count,
        overview.quiz["pass_threshold"],
        overview.step["position"],
        overview.step["status"],
        overview.step["can_start_attempt"],
        overview.attempt_in_progress,
        overview.submitted_attempts,
    ) == ("QCM boucles", "Python", 3, 67, 2, "not_started", 1, None, ())
    assert "is_correct" not in overview.quiz.keys()


# Tentatives


def test_start_twice_resumes_the_same_attempt(student, read_rows):
    first = student.start()
    second = student.start()

    assert first == second
    assert read_rows("SELECT COUNT(*) FROM attempts") == [(1,)]


def test_concurrent_starts_create_only_one_attempt(student, read_rows):
    attempt_ids = []
    threads = [
        threading.Thread(target=lambda: attempt_ids.append(student.start()))
        for _ in range(6)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(set(attempt_ids)) == 1 and len(attempt_ids) == 6
    assert read_rows("SELECT COUNT(*) FROM attempts") == [(1,)]


def test_start_of_a_locked_quiz_is_not_found(student, open_quiz, read_rows):
    refused(
        QuizAttemptProblem.NOT_FOUND, student.start, open_quiz["final_quiz"]
    )
    assert read_rows("SELECT COUNT(*) FROM attempts") == [(0,)]


def test_retakable_quiz_accepts_a_new_attempt_after_a_submission(student):
    first = student.start()
    student.submit(first)

    assert student.start() != first


def test_not_retakable_quiz_cannot_be_started_again(
    student, open_quiz, run_query
):
    run_query(
        "qcm/update_quiz_retakable",
        {"id": open_quiz["quiz"], "is_retakable": 0},
    )
    student.submit(student.start())

    refused(QuizAttemptProblem.NOT_STARTABLE, student.start)


# Questions et réponses


def test_question_page_needs_an_attempt_in_progress(student):
    refused(
        QuizAttemptProblem.NO_ATTEMPT_IN_PROGRESS,
        student.call,
        load_question_page,
        student.quiz_id,
        1,
    )


@pytest.mark.parametrize("position", [0, 4, HUGE_IDENTIFIER])
def test_unknown_question_number_is_not_found(student, position):
    student.start()

    refused(
        QuizAttemptProblem.NOT_FOUND,
        student.call,
        load_question_page,
        student.quiz_id,
        position,
    )


def test_question_page_keeps_the_chosen_options_without_correct_answers(
    student, open_quiz
):
    attempt_id = student.start()
    student.answer(attempt_id, 2, ["B", "C"])

    page = student.call(load_question_page, open_quiz["quiz"], 2)

    question = open_quiz["questions"][1]
    assert (page.question["position"], page.question["is_multiple"]) == (2, 1)
    assert [option["text"] for option in page.options] == ["A", "B", "C"]
    assert page.chosen_option_ids == {
        question["options"]["B"],
        question["options"]["C"],
    }
    assert (page.question_count, page.answered_count) == (3, 1)
    assert all("is_correct" not in option.keys() for option in page.options)


def test_question_with_code_gives_the_code_as_text(student, open_quiz):
    student.start()

    page = student.call(load_question_page, open_quiz["quiz"], 3)

    assert page.question["code_snippet"] == "print('<b>')"


def test_answer_can_be_changed_and_cleared_before_submission(
    student, read_rows
):
    attempt_id = student.start()
    student.answer(attempt_id, 1, ["B"])
    student.answer(attempt_id, 1, ["A"])
    student.answer(attempt_id, 2, ["A", "B"])
    student.answer(attempt_id, 2, [])

    assert chosen_labels(read_rows, attempt_id) == [(1, "A")]


@pytest.mark.parametrize(
    "option_fields",
    [
        ["abc"],
        ["-1"],
        [" 1"],
        ["١"],
        ["9" * 19],
        [""],
        ["1"] * 11,
    ],
)
def test_malformed_options_are_refused(student, read_rows, option_fields):
    attempt_id = student.start()

    refused(
        QuizAttemptProblem.INVALID_ANSWER,
        student.call,
        save_answer,
        student.quiz_id,
        1,
        str(attempt_id),
        option_fields,
    )
    assert chosen_labels(read_rows, attempt_id) == []


def test_option_sent_twice_is_refused(student, open_quiz):
    attempt_id = student.start()
    option_id = str(open_quiz["questions"][1]["options"]["A"])

    refused(
        QuizAttemptProblem.INVALID_ANSWER,
        student.call,
        save_answer,
        open_quiz["quiz"],
        2,
        str(attempt_id),
        [option_id, option_id],
    )


@pytest.mark.parametrize("source", ["other_question", "other_quiz"])
def test_option_of_another_question_or_quiz_is_refused_and_keeps_the_answer(
    student, open_quiz, read_rows, source
):
    attempt_id = student.start()
    student.answer(attempt_id, 1, ["B"])
    foreign_option = {
        "other_question": open_quiz["questions"][1]["options"]["A"],
        "other_quiz": open_quiz["final_question"]["options"]["X"],
    }[source]

    refused(
        QuizAttemptProblem.INVALID_ANSWER,
        student.call,
        save_answer,
        open_quiz["quiz"],
        1,
        str(attempt_id),
        [str(foreign_option)],
    )
    assert chosen_labels(read_rows, attempt_id) == [(1, "B")]


def test_two_options_for_a_single_choice_question_are_refused(student):
    attempt_id = student.start()

    refused(
        QuizAttemptProblem.INVALID_ANSWER,
        student.answer,
        attempt_id,
        1,
        ["A", "B"],
    )


@pytest.mark.parametrize("attempt_field", [None, "", "x", "9" * 19])
def test_malformed_attempt_identifier_is_refused(student, attempt_field):
    student.start()

    refused(
        QuizAttemptProblem.INVALID_ANSWER,
        student.call,
        save_answer,
        student.quiz_id,
        1,
        attempt_field,
        [],
    )


def test_attempt_of_another_student_cannot_be_answered(
    student, classmate, read_rows
):
    attempt_id = classmate.start()

    refused(QuizAttemptProblem.NOT_FOUND, student.answer, attempt_id, 1, ["A"])
    refused(QuizAttemptProblem.NOT_FOUND, student.submit, attempt_id)
    assert chosen_labels(read_rows, attempt_id) == []
    assert attempt_state(read_rows, attempt_id) == (0, None, None, None)


def test_answer_after_submission_is_refused_as_closed(student, read_rows):
    attempt_id = student.start()
    student.answer(attempt_id, 1, ["A"])
    student.submit(attempt_id)

    refused(QuizAttemptProblem.CLOSED, student.answer, attempt_id, 1, ["B"])
    assert chosen_labels(read_rows, attempt_id) == [(1, "A")]


def test_answer_sent_with_the_url_of_another_quiz_is_refused(
    student, open_quiz, run_query, read_rows
):
    attempt_id = student.start()

    refused(
        QuizAttemptProblem.NOT_FOUND,
        student.answer,
        attempt_id,
        1,
        ["A"],
        open_quiz["final_quiz"],
    )


# Soumission et notation


def test_score_is_all_or_nothing_per_question_and_rounded(student, read_rows):
    attempt_id = student.start()
    student.answer(attempt_id, 1, ["A"])
    student.answer(attempt_id, 2, ["A", "B"])
    student.answer(attempt_id, 3, ["A"])

    assert student.submit(attempt_id) == attempt_id

    # 2 questions réussies sur 3 : 66,67 arrondi à 67, égal au seuil de 67
    assert attempt_state(read_rows, attempt_id) == (1, 67.0, 1, 67)


@pytest.mark.parametrize("multiple_labels", [["A"], ["A", "B", "C"], ["C"]])
def test_partial_or_extra_multiple_choice_answer_fails_the_question(
    student, read_rows, multiple_labels
):
    attempt_id = student.start()
    student.answer(attempt_id, 1, ["A"])
    student.answer(attempt_id, 2, multiple_labels)
    student.answer(attempt_id, 3, ["B"])

    student.submit(attempt_id)

    assert attempt_state(read_rows, attempt_id) == (1, 67.0, 1, 67)


def test_unanswered_questions_count_as_wrong(student, read_rows):
    attempt_id = student.start()
    student.answer(attempt_id, 3, ["B"])

    student.submit(attempt_id)

    assert attempt_state(read_rows, attempt_id) == (1, 33.0, 0, 67)


def test_second_submission_changes_nothing(student, read_rows):
    attempt_id = student.start()
    student.answer(attempt_id, 1, ["A"])
    student.submit(attempt_id)
    first_state = read_rows(
        "SELECT submitted_at, score_percent FROM attempts WHERE id = ?",
        (attempt_id,),
    )

    assert student.submit(attempt_id) == attempt_id
    assert (
        read_rows(
            "SELECT submitted_at, score_percent FROM attempts WHERE id = ?",
            (attempt_id,),
        )
        == first_state
    )


def test_concurrent_submissions_submit_once(student, read_rows):
    attempt_id = student.start()
    student.answer(attempt_id, 1, ["A"])
    outcomes = []
    threads = [
        threading.Thread(
            target=lambda: outcomes.append(student.submit(attempt_id))
        )
        for _ in range(6)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert outcomes == [attempt_id] * 6
    assert attempt_state(read_rows, attempt_id) == (1, 33.0, 0, 67)


def test_submission_with_the_url_of_another_quiz_is_rolled_back(
    student, open_quiz, read_rows
):
    attempt_id = student.start()

    refused(
        QuizAttemptProblem.NOT_FOUND,
        student.submit,
        attempt_id,
        open_quiz["final_quiz"],
    )
    assert attempt_state(read_rows, attempt_id) == (0, None, None, None)


def test_threshold_is_frozen_at_submission(student, open_quiz, run_query):
    attempt_id = student.start()
    student.answer(attempt_id, 1, ["A"])
    student.submit(attempt_id)
    run_query(
        "qcm/update_quiz_pass_threshold",
        {"id": open_quiz["quiz"], "pass_threshold": 10},
    )

    result = student.call(load_attempt_result, attempt_id)

    assert (
        result.attempt["passed"],
        result.attempt["pass_threshold_at_submission"],
    ) == (0, 67)


# Erreurs SQLite : rien n'est modifié


@pytest.fixture
def broken_query(monkeypatch):
    def break_query(query_name):
        def load_with_failure(name):
            if name == query_name:
                return "SELECT * FROM table_that_does_not_exist"
            else:
                return load_query(name)

        monkeypatch.setattr(quiz_attempts, "load_query", load_with_failure)

    return break_query


def test_failure_while_writing_an_answer_restores_the_previous_one(
    student, read_rows, broken_query
):
    attempt_id = student.start()
    student.answer(attempt_id, 2, ["A", "B"])
    broken_query("qcm/insert_attempt_answer")

    refused(QuizAttemptProblem.STORAGE, student.answer, attempt_id, 2, ["C"])

    # l'effacement de l'ancienne réponse a été annulé
    assert chosen_labels(read_rows, attempt_id) == [(2, "A"), (2, "B")]


def test_failure_after_the_submission_update_rolls_it_back(
    student, read_rows, broken_query
):
    attempt_id = student.start()
    student.answer(attempt_id, 1, ["A"])
    broken_query("qcm/get_attempt_by_id_and_user")

    refused(QuizAttemptProblem.STORAGE, student.submit, attempt_id)

    assert attempt_state(read_rows, attempt_id) == (0, None, None, None)
    assert chosen_labels(read_rows, attempt_id) == [(1, "A")]


def test_failure_while_starting_creates_no_attempt(
    student, read_rows, broken_query
):
    broken_query("qcm/insert_attempt")

    refused(QuizAttemptProblem.STORAGE, student.start)
    assert read_rows("SELECT COUNT(*) FROM attempts") == [(0,)]


# Résultat, meilleure note et progression


def test_result_shows_the_detailed_correction_to_its_owner_only(
    student, classmate
):
    attempt_id = student.start()
    student.answer(attempt_id, 1, ["B"])
    student.answer(attempt_id, 2, ["A", "B"])
    student.submit(attempt_id)

    result = student.call(load_attempt_result, attempt_id)

    assert (result.attempt["score_percent"], result.correct_count) == (
        33.0,
        1,
    )
    assert [
        (question.position, question.is_correct)
        for question in result.questions
    ] == [(1, False), (2, True), (3, False)]
    assert [
        (option.text, option.is_correct, option.is_chosen)
        for option in result.questions[0].options
    ] == [("A", True, False), ("B", False, True)]
    refused(
        QuizAttemptProblem.NOT_FOUND,
        classmate.call,
        load_attempt_result,
        attempt_id,
    )


@pytest.mark.parametrize("attempt_key", ["in_progress", "unknown", "huge"])
def test_result_of_an_unsubmitted_or_unknown_attempt_is_not_found(
    student, attempt_key
):
    attempt_id = student.start()
    identifier = {
        "in_progress": attempt_id,
        "unknown": 999,
        "huge": HUGE_IDENTIFIER,
    }[attempt_key]

    refused(
        QuizAttemptProblem.NOT_FOUND,
        student.call,
        load_attempt_result,
        identifier,
    )


def test_passed_quiz_opens_the_next_block_and_stays_passed_after_a_failure(
    student, open_quiz, read_rows
):
    winning = student.start()
    student.answer(winning, 1, ["A"])
    student.answer(winning, 2, ["A", "B"])
    student.submit(winning)
    losing = student.start()
    student.submit(losing)

    overview = student.call(load_quiz_overview, open_quiz["quiz"])
    steps = student.call(list_course_quiz_steps)[open_quiz["course"]]

    assert (
        overview.step["status"],
        overview.step["is_done"],
        overview.step["best_score_percent"],
    ) == ("passed", 1, 67.0)
    assert [attempt["id"] for attempt in overview.submitted_attempts] == [
        losing,
        winning,
    ]
    # le QCM final, bloc suivant, est maintenant ouvert
    assert [(step.title, step.is_open) for step in steps] == [
        ("QCM boucles", True),
        ("QCM final", True),
    ]
    # 2 blocs faits sur 3 (leçon et QCM) : 67 %
    assert read_rows(
        "SELECT done_step_count, progress_percent FROM student_course_progress"
        " WHERE user_id = ?",
        (open_quiz["student"],),
    ) == [(2, 67)]


def test_overview_summarises_the_attempt_in_progress(student, open_quiz):
    attempt_id = student.start()
    student.answer(attempt_id, 2, ["A"])

    overview = student.call(load_quiz_overview, open_quiz["quiz"])

    progress = overview.attempt_in_progress
    assert (
        progress.attempt_id,
        progress.answered_count,
        progress.unanswered_positions,
        overview.step["status"],
    ) == (attempt_id, 1, (1, 3), "in_progress")
