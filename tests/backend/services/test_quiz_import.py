"""Vérifie l'import d'un QCM (`services/quiz_import.py`)."""

import json
import sqlite3
import threading
from contextlib import closing

import pytest

from backend import messages
from backend.services import quiz_import
from backend.services.quiz_import import (
    MAX_QUESTIONS,
    MAX_QUIZ_FILE_BYTES,
    QuizImportConflictError,
    QuizImportFileError,
    QuizImportProblem,
    QuizImportStorageError,
    import_quiz,
    list_quiz_courses,
)
from common.data_query import load_query
from common.database import get_connection

LESSONS = ("Les variables", "Les boucles", "Les fonctions")


def question(
    text="Que vaut 1 + 1 ?", answers=("2", "3"), correct=("2",), **extra
):
    # un tuple devient une liste JSON ; toute autre valeur reste telle quelle
    def to_json(value):
        return list(value) if isinstance(value, tuple) else value

    return {
        "question": text,
        "answers": to_json(answers),
        "correct": to_json(correct),
        **extra,
    }


def quiz_document(**fields):
    document = {"title": "QCM — Bases", "questions": [question()]}
    document.update(fields)
    return document


def as_file(document):
    return json.dumps(document, ensure_ascii=False).encode()


@pytest.fixture
def make_course(database_file):
    # cours avec ses leçons normales (dans le parcours) et, en option, une
    # leçon de rattrapage hors du parcours
    def create(
        title="Python", lessons=LESSONS, published=False, remedial=None
    ):
        with closing(get_connection(database_file)) as connection:
            with connection:
                course_id = connection.execute(
                    load_query("courses/insert_course"),
                    {"title": title, "description": None, "category": None},
                ).lastrowid
                for position, lesson_title in enumerate(lessons, start=1):
                    lesson_id = connection.execute(
                        load_query("lessons/insert_lesson"),
                        {
                            "course_id": course_id,
                            "title": lesson_title,
                            "html_content": "<p>x</p>",
                            "kind": "normal",
                            "unlock_threshold": None,
                        },
                    ).lastrowid
                    connection.execute(
                        load_query("steps/insert_course_step"),
                        {
                            "course_id": course_id,
                            "position": position,
                            "lesson_id": lesson_id,
                            "quiz_id": None,
                        },
                    )
                if remedial:
                    connection.execute(
                        load_query("lessons/insert_lesson"),
                        {
                            "course_id": course_id,
                            "title": remedial,
                            "html_content": "<p>r</p>",
                            "kind": "remedial",
                            "unlock_threshold": 50,
                        },
                    )
                connection.execute(
                    load_query("courses/update_course_publication"),
                    {"id": course_id, "is_published": int(published)},
                )
        return course_id

    return create


@pytest.fixture
def run_import(app):
    def run(document=None, course_id=None, raw=None, file_name="qcm.json"):
        content = (
            raw if raw is not None else as_file(document or quiz_document())
        )
        with app.app_context():
            return import_quiz(
                str(course_id) if course_id is not None else "",
                file_name,
                content,
            )

    return run


@pytest.fixture
def read_rows(database_file):
    def read(sql, parameters=()):
        with closing(get_connection(database_file)) as connection:
            return [tuple(row) for row in connection.execute(sql, parameters)]

    return read


@pytest.fixture
def quiz_counts(read_rows):
    def count():
        return {
            table: read_rows(f"SELECT COUNT(*) FROM {table}")[0][0]
            for table in ("quizzes", "questions", "options")
        }

    return count


NOTHING = {"quizzes": 0, "questions": 0, "options": 0}


def steps_of(read_rows, course_id):
    return read_rows(
        "SELECT cs.position, COALESCE(l.title, q.title) FROM course_steps cs "
        "LEFT JOIN lessons l ON l.id = cs.lesson_id "
        "LEFT JOIN quizzes q ON q.id = cs.quiz_id "
        "WHERE cs.course_id = ? ORDER BY cs.position",
        (course_id,),
    )


def refused_file(run_import, **kwargs):
    with pytest.raises(QuizImportFileError) as error:
        run_import(**kwargs)
    return error.value


def issues_of(report):
    return [
        (
            issue.question_number,
            issue.field_name,
            issue.item_number,
            issue.message,
        )
        for issue in report.issues
    ]


# Import fonctionnel


def test_valid_quiz_is_stored_as_the_final_block(
    run_import, make_course, read_rows
):
    course_id = make_course()

    report = run_import(quiz_document(), course_id)

    assert report.quiz_id is not None and report.issues == ()
    assert (
        report.position,
        report.is_final,
        report.question_count,
        report.answer_count,
    ) == (4, True, 1, 2)
    assert read_rows(
        "SELECT course_id, title, pass_threshold, is_retakable FROM quizzes"
    ) == [(course_id, "QCM — Bases", 70, 1)]
    assert steps_of(read_rows, course_id)[-1] == (4, "QCM — Bases")


def test_every_question_answer_and_correct_flag_is_stored_in_order(
    run_import, make_course, read_rows
):
    course_id = make_course()
    document = quiz_document(
        pass_threshold=80,
        retakable=False,
        questions=[
            question("Q1 ?", ("a", "b", "c"), ("b",)),
            question(
                "Q2 ?",
                ("x", "y", "z", "t"),
                ("x", "t"),
                multiple=True,
                code="for i in range(3):\n    print(i)\n",
            ),
            question("Q3 ?", ("oui", "non"), ("non",), lesson="Les boucles"),
        ],
    )

    report = run_import(document, course_id)

    assert (report.question_count, report.answer_count) == (3, 9)
    assert read_rows("SELECT pass_threshold, is_retakable FROM quizzes") == [
        (80, 0)
    ]
    assert read_rows(
        "SELECT position, text, is_multiple, code_snippet FROM questions "
        "ORDER BY position"
    ) == [
        (1, "Q1 ?", 0, None),
        (2, "Q2 ?", 1, "for i in range(3):\n    print(i)"),
        (3, "Q3 ?", 0, None),
    ]
    assert read_rows(
        "SELECT q.position, o.position, o.text, o.is_correct FROM options o "
        "JOIN questions q ON q.id = o.question_id "
        "ORDER BY q.position, o.position"
    ) == [
        (1, 1, "a", 0),
        (1, 2, "b", 1),
        (1, 3, "c", 0),
        (2, 1, "x", 1),
        (2, 2, "y", 0),
        (2, 3, "z", 0),
        (2, 4, "t", 1),
        (3, 1, "oui", 0),
        (3, 2, "non", 1),
    ]
    assert read_rows(
        "SELECT q.position, l.title FROM questions q "
        "LEFT JOIN lessons l ON l.id = q.lesson_id ORDER BY q.position"
    ) == [(1, None), (2, None), (3, "Les boucles")]


def test_quiz_placed_after_a_lesson_shifts_the_following_blocks(
    run_import, make_course, read_rows
):
    course_id = make_course()

    report = run_import(quiz_document(after_lesson="Les boucles"), course_id)

    assert (report.position, report.is_final) == (3, False)
    assert steps_of(read_rows, course_id) == [
        (1, "Les variables"),
        (2, "Les boucles"),
        (3, "QCM — Bases"),
        (4, "Les fonctions"),
    ]


def test_quiz_placed_after_the_last_lesson_is_the_final_quiz(
    run_import, make_course
):
    report = run_import(
        quiz_document(after_lesson="Les fonctions"), make_course()
    )
    assert (report.position, report.is_final) == (4, True)


def test_course_without_lesson_receives_the_quiz_as_its_only_block(
    run_import, make_course, read_rows
):
    course_id = make_course(lessons=())
    report = run_import(quiz_document(), course_id)
    assert (report.position, report.is_final) == (1, True)


def test_several_quizzes_keep_a_consistent_journey(
    run_import, make_course, read_rows
):
    course_id = make_course()
    run_import(quiz_document(title="QCM final"), course_id)
    run_import(
        quiz_document(title="QCM 1", after_lesson="Les variables"), course_id
    )

    assert steps_of(read_rows, course_id) == [
        (1, "Les variables"),
        (2, "QCM 1"),
        (3, "Les boucles"),
        (4, "Les fonctions"),
        (5, "QCM final"),
    ]


def test_unicode_and_markup_are_stored_as_plain_text(
    run_import, make_course, read_rows
):
    document = quiz_document(
        title="QCM — Ünïcödé 🎓",
        questions=[
            question(
                "Quel est le résultat de <script>alert(1)</script> ?",
                ("ça « marche »", "日本語"),
                ("日本語",),
            )
        ],
    )

    run_import(document, make_course())

    assert read_rows("SELECT title FROM quizzes") == [("QCM — Ünïcödé 🎓",)]
    assert read_rows("SELECT text FROM questions") == [
        ("Quel est le résultat de <script>alert(1)</script> ?",)
    ]
    assert read_rows("SELECT text FROM options ORDER BY position") == [
        ("ça « marche »",),
        ("日本語",),
    ]


def test_byte_order_mark_and_surrounding_spaces_are_accepted(
    run_import, make_course, read_rows
):
    raw = "\ufeff".encode() + as_file(
        quiz_document(
            title="  QCM espacé  ",
            questions=[question(" Q ? ", (" a ", "b"), ("a",))],
        )
    )
    report = run_import(raw=raw, course_id=make_course())
    assert report.quiz_id is not None
    assert read_rows("SELECT title FROM quizzes") == [("QCM espacé",)]
    assert read_rows("SELECT text FROM options ORDER BY position") == [
        ("a",),
        ("b",),
    ]


def test_null_optional_fields_take_their_default(
    run_import, make_course, read_rows
):
    document = quiz_document(
        after_lesson=None,
        pass_threshold=None,
        retakable=None,
        questions=[question(multiple=None, code=None, lesson=None)],
    )
    report = run_import(document, make_course())
    assert report.quiz_id is not None and report.is_final
    assert read_rows("SELECT pass_threshold, is_retakable FROM quizzes") == [
        (70, 1)
    ]


def test_the_documented_example_is_accepted(run_import, make_course):
    example = {
        "title": "QCM — Boucles",
        "after_lesson": "Les boucles",
        "pass_threshold": 70,
        "retakable": True,
        "questions": [
            {
                "question": "Que vaut range(3) ?",
                "multiple": False,
                "code": None,
                "lesson": "Les boucles",
                "answers": ["0, 1, 2", "1, 2, 3"],
                "correct": ["0, 1, 2"],
            }
        ],
    }
    assert run_import(example, make_course()).quiz_id is not None


# Fichier refusé en entier


@pytest.mark.parametrize(
    ("raw", "file_name", "problem"),
    [
        (b"", "", QuizImportProblem.MISSING_FILE),
        (b"{}", "qcm.txt", QuizImportProblem.NOT_JSON),
        (b"", "qcm.json", QuizImportProblem.EMPTY),
        (b"   \n ", "qcm.json", QuizImportProblem.EMPTY),
        (
            '{"title": "caf\xe9"}'.encode("latin-1"),
            "qcm.json",
            QuizImportProblem.NOT_UTF8,
        ),
        (b'{"title": "QCM",', "qcm.json", QuizImportProblem.INVALID_JSON),
        (b"{'title': 'QCM'}", "qcm.json", QuizImportProblem.INVALID_JSON),
        (
            b'{"title": "a", "title": "b", "questions": []}',
            "qcm.json",
            QuizImportProblem.DUPLICATE_KEY,
        ),
        (
            b'{"title": "a", "pass_threshold": NaN}',
            "qcm.json",
            QuizImportProblem.NOT_A_NUMBER,
        ),
        (
            b'{"pass_threshold": -Infinity}',
            "qcm.json",
            QuizImportProblem.NOT_A_NUMBER,
        ),
        (
            b'{"pass_threshold": ' + b"9" * 5000 + b"}",
            "qcm.json",
            QuizImportProblem.NUMBER_TOO_LONG,
        ),
        (
            b"[" * 100000 + b"]" * 100000,
            "qcm.json",
            QuizImportProblem.TOO_DEEP,
        ),
        (b'[{"title": "QCM"}]', "qcm.json", QuizImportProblem.NOT_OBJECT),
        (b'"QCM"', "qcm.json", QuizImportProblem.NOT_OBJECT),
    ],
)
def test_unreadable_files_are_refused_with_an_explicit_message(
    run_import, make_course, quiz_counts, raw, file_name, problem
):
    error = refused_file(
        run_import, raw=raw, file_name=file_name, course_id=make_course()
    )
    assert error.problem == problem
    assert error.message.endswith(".")
    assert quiz_counts() == NOTHING


def test_syntax_error_gives_its_line_and_column(run_import, make_course):
    error = refused_file(
        run_import,
        raw=b'{\n  "title": "QCM"\n  "questions": []\n}',
        course_id=make_course(),
    )
    assert error.message == messages.QUIZ_IMPORT_INVALID_JSON_ERROR.format(
        line=3, column=3
    )


def test_duplicate_key_names_the_field(run_import, make_course):
    error = refused_file(
        run_import,
        raw=b'{"questions": [{"answers": [], "answers": []}]}',
        course_id=make_course(),
    )
    assert error.message == messages.QUIZ_IMPORT_DUPLICATE_KEY_ERROR.format(
        field="answers"
    )


def test_too_large_file_is_refused_before_decoding(
    run_import, make_course, quiz_counts
):
    raw = b'{"title": "' + b"a" * MAX_QUIZ_FILE_BYTES + b'"}'
    assert (
        refused_file(run_import, raw=raw, course_id=make_course()).problem
        == QuizImportProblem.TOO_LARGE
    )
    assert quiz_counts() == NOTHING


# Validation du contenu


@pytest.mark.parametrize(
    ("document", "expected_issue"),
    [
        (
            {"questions": [question()]},
            (
                None,
                "title",
                None,
                messages.QUIZ_IMPORT_MISSING_FIELD_ISSUE.format(field="title"),
            ),
        ),
        (
            {"title": "QCM"},
            (
                None,
                "questions",
                None,
                messages.QUIZ_IMPORT_MISSING_FIELD_ISSUE.format(
                    field="questions"
                ),
            ),
        ),
        (
            quiz_document(titel="x"),
            (
                None,
                "titel",
                None,
                messages.QUIZ_IMPORT_UNKNOWN_FIELD_ISSUE.format(field="titel"),
            ),
        ),
        (
            quiz_document(title=42),
            (
                None,
                "title",
                None,
                messages.QUIZ_IMPORT_TEXT_EXPECTED_ISSUE.format(field="title"),
            ),
        ),
        (
            quiz_document(title="   "),
            (
                None,
                "title",
                None,
                messages.QUIZ_IMPORT_EMPTY_TEXT_ISSUE.format(field="title"),
            ),
        ),
        (
            quiz_document(title="t" * 201),
            (
                None,
                "title",
                None,
                messages.QUIZ_IMPORT_TEXT_TOO_LONG_ISSUE.format(
                    field="title", max_length=200
                ),
            ),
        ),
        (
            quiz_document(pass_threshold="70"),
            (
                None,
                "pass_threshold",
                None,
                messages.QUIZ_IMPORT_INTEGER_EXPECTED_ISSUE.format(
                    field="pass_threshold"
                ),
            ),
        ),
        (
            quiz_document(pass_threshold=70.5),
            (
                None,
                "pass_threshold",
                None,
                messages.QUIZ_IMPORT_INTEGER_EXPECTED_ISSUE.format(
                    field="pass_threshold"
                ),
            ),
        ),
        (
            quiz_document(pass_threshold=True),
            (
                None,
                "pass_threshold",
                None,
                messages.QUIZ_IMPORT_INTEGER_EXPECTED_ISSUE.format(
                    field="pass_threshold"
                ),
            ),
        ),
        (
            quiz_document(pass_threshold=101),
            (
                None,
                "pass_threshold",
                None,
                messages.QUIZ_IMPORT_THRESHOLD_RANGE_ISSUE,
            ),
        ),
        (
            quiz_document(pass_threshold=-1),
            (
                None,
                "pass_threshold",
                None,
                messages.QUIZ_IMPORT_THRESHOLD_RANGE_ISSUE,
            ),
        ),
        (
            quiz_document(retakable=1),
            (
                None,
                "retakable",
                None,
                messages.QUIZ_IMPORT_BOOLEAN_EXPECTED_ISSUE.format(
                    field="retakable"
                ),
            ),
        ),
        (
            quiz_document(retakable="true"),
            (
                None,
                "retakable",
                None,
                messages.QUIZ_IMPORT_BOOLEAN_EXPECTED_ISSUE.format(
                    field="retakable"
                ),
            ),
        ),
        (
            quiz_document(questions={"q": 1}),
            (
                None,
                "questions",
                None,
                messages.QUIZ_IMPORT_LIST_EXPECTED_ISSUE.format(
                    field="questions"
                ),
            ),
        ),
        (
            quiz_document(questions=[]),
            (None, "questions", None, messages.QUIZ_IMPORT_NO_QUESTIONS_ISSUE),
        ),
        (
            quiz_document(questions=["Q ?"]),
            (1, None, None, messages.QUIZ_IMPORT_OBJECT_EXPECTED_ISSUE),
        ),
        (
            quiz_document(
                questions=[{"answers": ["a", "b"], "correct": ["a"]}]
            ),
            (
                1,
                "question",
                None,
                messages.QUIZ_IMPORT_MISSING_FIELD_ISSUE.format(
                    field="question"
                ),
            ),
        ),
        (
            quiz_document(questions=[question(answers=None)]),
            (
                1,
                "answers",
                None,
                messages.QUIZ_IMPORT_MISSING_FIELD_ISSUE.format(
                    field="answers"
                ),
            ),
        ),
        (
            quiz_document(questions=[question(correct=None)]),
            (
                1,
                "correct",
                None,
                messages.QUIZ_IMPORT_MISSING_FIELD_ISSUE.format(
                    field="correct"
                ),
            ),
        ),
        (
            quiz_document(questions=[question(answers=("2",))]),
            (
                1,
                "answers",
                None,
                messages.QUIZ_IMPORT_ANSWER_COUNT_ISSUE.format(
                    min_answers=2, max_answers=10, count=1
                ),
            ),
        ),
        (
            quiz_document(
                questions=[
                    question(
                        answers=[str(i) for i in range(11)], correct=("2",)
                    )
                ]
            ),
            (
                1,
                "answers",
                None,
                messages.QUIZ_IMPORT_ANSWER_COUNT_ISSUE.format(
                    min_answers=2, max_answers=10, count=11
                ),
            ),
        ),
        (
            quiz_document(questions=[question(answers=("2", " "))]),
            (
                1,
                "answers",
                2,
                messages.QUIZ_IMPORT_EMPTY_TEXT_ISSUE.format(field="answers"),
            ),
        ),
        (
            quiz_document(questions=[question(answers=("2", 3))]),
            (
                1,
                "answers",
                2,
                messages.QUIZ_IMPORT_TEXT_EXPECTED_ISSUE.format(
                    field="answers"
                ),
            ),
        ),
        (
            quiz_document(questions=[question(answers=("2", None))]),
            (
                1,
                "answers",
                2,
                messages.QUIZ_IMPORT_TEXT_EXPECTED_ISSUE.format(
                    field="answers"
                ),
            ),
        ),
        (
            quiz_document(questions=[question(answers=("2", "2", "3"))]),
            (
                1,
                "answers",
                2,
                messages.QUIZ_IMPORT_DUPLICATE_ANSWER_ISSUE.format(answer="2"),
            ),
        ),
        (
            quiz_document(questions=[question(correct=())]),
            (1, "correct", None, messages.QUIZ_IMPORT_NO_CORRECT_ISSUE),
        ),
        (
            quiz_document(questions=[question(correct=("4",))]),
            (
                1,
                "correct",
                1,
                messages.QUIZ_IMPORT_UNKNOWN_CORRECT_ISSUE.format(answer="4"),
            ),
        ),
        (
            quiz_document(questions=[question(correct=("2", "3"))]),
            (
                1,
                "correct",
                None,
                messages.QUIZ_IMPORT_SINGLE_CHOICE_ISSUE.format(count=2),
            ),
        ),
        (
            quiz_document(
                questions=[question(correct=("2", "2"), multiple=True)]
            ),
            (
                1,
                "correct",
                2,
                messages.QUIZ_IMPORT_DUPLICATE_CORRECT_ISSUE.format(
                    answer="2"
                ),
            ),
        ),
        (
            quiz_document(questions=[question(correct="2")]),
            (
                1,
                "correct",
                None,
                messages.QUIZ_IMPORT_LIST_EXPECTED_ISSUE.format(
                    field="correct"
                ),
            ),
        ),
        (
            quiz_document(questions=[question(multiple="yes")]),
            (
                1,
                "multiple",
                None,
                messages.QUIZ_IMPORT_BOOLEAN_EXPECTED_ISSUE.format(
                    field="multiple"
                ),
            ),
        ),
        (
            quiz_document(questions=[question(code="   ")]),
            (
                1,
                "code",
                None,
                messages.QUIZ_IMPORT_EMPTY_TEXT_ISSUE.format(field="code"),
            ),
        ),
        (
            quiz_document(questions=[question(explication="x")]),
            (
                1,
                "explication",
                None,
                messages.QUIZ_IMPORT_UNKNOWN_FIELD_ISSUE.format(
                    field="explication"
                ),
            ),
        ),
        (
            quiz_document(questions=[question("Q ?"), question("Q ?")]),
            (
                2,
                "question",
                None,
                messages.QUIZ_IMPORT_DUPLICATE_QUESTION_ISSUE.format(
                    other_number=1
                ),
            ),
        ),
    ],
)
def test_invalid_content_is_refused_with_its_location(
    run_import, make_course, quiz_counts, document, expected_issue
):
    report = run_import(document, make_course())

    assert report.quiz_id is None
    assert expected_issue in issues_of(report)
    assert quiz_counts() == NOTHING


def test_case_differences_are_not_taken_for_a_correct_answer(
    run_import, make_course
):
    report = run_import(
        quiz_document(
            questions=[question(answers=("Oui", "Non"), correct=("oui",))]
        ),
        make_course(),
    )
    assert issues_of(report) == [
        (
            1,
            "correct",
            1,
            messages.QUIZ_IMPORT_UNKNOWN_CORRECT_ISSUE.format(answer="oui"),
        )
    ]


def test_every_issue_of_the_file_is_reported_at_once(run_import, make_course):
    document = quiz_document(
        title="",
        pass_threshold=200,
        questions=[
            question(correct=("4",)),
            question("Q2 ?", answers=("a",), correct=("a",)),
        ],
    )
    report = run_import(document, make_course())
    assert [
        (issue.question_number, issue.field_name) for issue in report.issues
    ] == [
        (None, "title"),
        (None, "pass_threshold"),
        (1, "correct"),
        (2, "answers"),
    ]


def test_too_many_questions_are_refused(run_import, make_course):
    questions = [question(f"Q{i} ?") for i in range(MAX_QUESTIONS + 1)]
    report = run_import(quiz_document(questions=questions), make_course())
    assert issues_of(report) == [
        (
            None,
            "questions",
            None,
            messages.QUIZ_IMPORT_TOO_MANY_QUESTIONS_ISSUE.format(
                count=101, max_questions=100
            ),
        )
    ]


def test_exactly_the_maximum_number_of_questions_is_accepted(
    run_import, make_course
):
    questions = [question(f"Q{i} ?") for i in range(MAX_QUESTIONS)]
    assert (
        run_import(
            quiz_document(questions=questions), make_course()
        ).question_count
        == MAX_QUESTIONS
    )


# Cours et leçons


@pytest.mark.parametrize(
    ("course_value", "expected_message"),
    [
        (None, messages.QUIZ_IMPORT_MISSING_COURSE_ISSUE),
        (999, messages.QUIZ_IMPORT_UNKNOWN_COURSE_ISSUE),
        ("abc", messages.QUIZ_IMPORT_UNKNOWN_COURSE_ISSUE),
        ("1 OR 1=1", messages.QUIZ_IMPORT_UNKNOWN_COURSE_ISSUE),
        ("\u0661", messages.QUIZ_IMPORT_UNKNOWN_COURSE_ISSUE),
        ("9" * 30, messages.QUIZ_IMPORT_UNKNOWN_COURSE_ISSUE),
    ],
)
def test_missing_or_unknown_course_is_refused(
    run_import, make_course, quiz_counts, course_value, expected_message
):
    make_course()
    report = run_import(quiz_document(), course_value)
    assert issues_of(report) == [(None, None, None, expected_message)]
    assert quiz_counts() == NOTHING


def test_published_course_nobody_started_gets_the_quiz_and_notifies_its_students(
    run_import, make_course, database_file, create_user, read_rows
):
    course_id = make_course(published=True)
    student_ids = [create_user(email=f"eleve{n}@epitech.eu") for n in (1, 2)]
    with closing(get_connection(database_file)) as connection:
        with connection:
            group_id = connection.execute(
                load_query("groups/insert_group"), {"name": "Web A"}
            ).lastrowid
            connection.execute(
                load_query("courses/insert_group_course"),
                {"group_id": group_id, "course_id": course_id, "available_at": None},
            )
            for student_id in student_ids:
                connection.execute(
                    load_query("users/update_user_group"),
                    {"id": student_id, "group_id": group_id},
                )

    report = run_import(quiz_document(), course_id)

    assert report.quiz_id is not None
    assert read_rows(
        "SELECT user_id, type, title, message FROM notifications "
        "ORDER BY user_id"
    ) == [
        (
            student_id,
            "quiz_added",
            "Nouveau QCM : QCM — Bases.",
            "Un nouveau QCM est disponible dans votre cours.",
        )
        for student_id in student_ids
    ]


def test_repeated_import_of_the_same_quiz_is_refused(
    run_import, make_course, quiz_counts
):
    course_id = make_course()
    first = run_import(quiz_document(), course_id)

    second = run_import(quiz_document(), course_id)

    assert first.quiz_id is not None and second.quiz_id is None
    assert issues_of(second) == [
        (
            None,
            "title",
            None,
            messages.QUIZ_IMPORT_DUPLICATE_TITLE_ISSUE.format(
                title="QCM — Bases"
            ),
        )
    ]
    assert quiz_counts() == {"quizzes": 1, "questions": 1, "options": 2}


def test_same_title_in_another_course_is_accepted(run_import, make_course):
    run_import(quiz_document(), make_course("Python"))
    assert run_import(quiz_document(), make_course("Algo")).quiz_id is not None


@pytest.mark.parametrize(
    ("document", "expected_issue"),
    [
        (
            quiz_document(after_lesson="Inconnue"),
            (
                None,
                "after_lesson",
                None,
                messages.QUIZ_IMPORT_UNKNOWN_LESSON_ISSUE.format(
                    title="Inconnue"
                ),
            ),
        ),
        (
            quiz_document(after_lesson="les boucles"),
            (
                None,
                "after_lesson",
                None,
                messages.QUIZ_IMPORT_UNKNOWN_LESSON_ISSUE.format(
                    title="les boucles"
                ),
            ),
        ),
        (
            quiz_document(after_lesson="Rattrapage"),
            (
                None,
                "after_lesson",
                None,
                messages.QUIZ_IMPORT_SPECIAL_LESSON_ISSUE.format(
                    title="Rattrapage"
                ),
            ),
        ),
        (
            quiz_document(questions=[question(lesson="Inconnue")]),
            (
                1,
                "lesson",
                None,
                messages.QUIZ_IMPORT_UNKNOWN_LESSON_ISSUE.format(
                    title="Inconnue"
                ),
            ),
        ),
    ],
)
def test_unknown_or_unusable_lessons_are_refused(
    run_import, make_course, quiz_counts, document, expected_issue
):
    report = run_import(document, make_course(remedial="Rattrapage"))
    assert issues_of(report) == [expected_issue]
    assert quiz_counts() == NOTHING


def test_ambiguous_lesson_title_is_refused(run_import, make_course):
    course_id = make_course(lessons=("Rappels", "Les boucles", "Rappels"))
    report = run_import(quiz_document(after_lesson="Rappels"), course_id)
    assert issues_of(report) == [
        (
            None,
            "after_lesson",
            None,
            messages.QUIZ_IMPORT_AMBIGUOUS_LESSON_ISSUE.format(
                title="Rappels"
            ),
        )
    ]


def test_lesson_of_another_course_is_never_linked(run_import, make_course):
    make_course("Algo", lessons=("Les tris",))
    report = run_import(
        quiz_document(questions=[question(lesson="Les tris")]),
        make_course("Python"),
    )
    assert issues_of(report) == [
        (
            1,
            "lesson",
            None,
            messages.QUIZ_IMPORT_UNKNOWN_LESSON_ISSUE.format(title="Les tris"),
        )
    ]


def test_question_may_be_linked_to_a_special_lesson_of_the_course(
    run_import, make_course, read_rows
):
    report = run_import(
        quiz_document(questions=[question(lesson="Rattrapage")]),
        make_course(remedial="Rattrapage"),
    )
    assert report.quiz_id is not None
    assert read_rows(
        "SELECT l.kind FROM questions q JOIN lessons l ON l.id = q.lesson_id"
    ) == [("remedial",)]


# Intégrité


def test_sql_error_after_a_question_rolls_back_everything(
    run_import, make_course, monkeypatch, quiz_counts, read_rows
):
    course_id = make_course()
    steps_before = steps_of(read_rows, course_id)
    real_load_query = quiz_import.load_query
    inserted = []

    def failing_option_query(name):
        if name == "qcm/insert_option" and inserted:
            return "INSERT INTO missing_table VALUES (1)"
        if name == "qcm/insert_option":
            inserted.append(name)
        return real_load_query(name)

    monkeypatch.setattr(quiz_import, "load_query", failing_option_query)
    document = quiz_document(
        after_lesson="Les variables",
        questions=[question("Q1 ?"), question("Q2 ?")],
    )

    with pytest.raises(QuizImportStorageError) as error:
        run_import(document, course_id)

    assert inserted  # la première question et ses choix étaient écrits
    assert error.value.message == messages.QUIZ_IMPORT_STORAGE_ERROR
    assert quiz_counts() == NOTHING
    assert steps_of(read_rows, course_id) == steps_before


def test_database_trigger_failure_rolls_back_everything(
    run_import, make_course, monkeypatch, quiz_counts
):
    # si la validation laissait passer deux bonnes réponses à une question à
    # choix unique, le trigger de la base refuserait et tout serait annulé
    real_check = quiz_import._check_correct_answers
    monkeypatch.setattr(
        quiz_import,
        "_check_correct_answers",
        lambda answers, correct, is_multiple, number, issues: real_check(
            answers, correct, True, number, issues
        ),
    )
    with pytest.raises(QuizImportStorageError):
        run_import(
            quiz_document(questions=[question(correct=("2", "3"))]),
            make_course(),
        )
    assert quiz_counts() == NOTHING


def test_course_published_during_import_still_accepts_the_qcm(
    run_import, make_course, monkeypatch, quiz_counts, database_file
):
    course_id = make_course()
    real_store = quiz_import._store_quiz

    def publish_then_store(connection, course, quiz):
        with closing(get_connection(database_file)) as other:
            with other:
                other.execute(
                    load_query("courses/update_course_publication"),
                    {"id": course, "is_published": 1},
                )
        return real_store(connection, course, quiz)

    monkeypatch.setattr(quiz_import, "_store_quiz", publish_then_store)

    report = run_import(quiz_document(), course_id)

    assert report.quiz_id is not None
    assert quiz_counts() == {"quizzes": 1, "questions": 1, "options": 2}


def test_lesson_renamed_during_the_import_is_detected_in_the_transaction(
    run_import, make_course, monkeypatch, quiz_counts, database_file, read_rows
):
    course_id = make_course()
    real_store = quiz_import._store_quiz

    def rename_then_store(connection, course, quiz):
        with closing(get_connection(database_file)) as other:
            with other:
                other.execute(
                    "UPDATE lessons SET title = 'Renommée' "
                    "WHERE title = 'Les boucles'"
                )
        return real_store(connection, course, quiz)

    monkeypatch.setattr(quiz_import, "_store_quiz", rename_then_store)

    with pytest.raises(QuizImportStorageError) as error:
        run_import(quiz_document(after_lesson="Les boucles"), course_id)

    assert error.value.message == messages.QUIZ_IMPORT_COURSE_CHANGED_ERROR
    assert quiz_counts() == NOTHING
    assert [title for _, title in steps_of(read_rows, course_id)] == [
        "Les variables",
        "Renommée",
        "Les fonctions",
    ]


def test_unreadable_database_gives_a_storage_error(app, tmp_path):
    app.config["DATABASE"] = str(tmp_path / "vide.db")
    with app.app_context(), pytest.raises(QuizImportStorageError) as error:
        import_quiz("1", "qcm.json", as_file(quiz_document()))
    assert error.value.message == messages.QUIZ_IMPORT_STORAGE_ERROR
    assert isinstance(error.value.__cause__, sqlite3.Error)


def test_concurrent_imports_into_one_course_keep_a_valid_journey(
    app, make_course, read_rows
):
    course_id = make_course()
    errors = []

    def import_one(index):
        after = LESSONS[index % len(LESSONS)] if index % 2 else None
        document = quiz_document(title=f"QCM {index}", after_lesson=after)
        try:
            with app.app_context():
                import_quiz(str(course_id), "qcm.json", as_file(document))
        except (QuizImportStorageError, sqlite3.Error) as err:
            errors.append(err)

    threads = [
        threading.Thread(target=import_one, args=(index,))
        for index in range(6)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    steps = steps_of(read_rows, course_id)
    assert [position for position, _ in steps] == list(range(1, 10))
    assert sorted(title for _, title in steps if title.startswith("QCM")) == [
        f"QCM {i}" for i in range(6)
    ]
    assert read_rows("SELECT COUNT(*) FROM questions")[0][0] == 6


def test_concurrent_imports_of_the_same_title_create_only_one_quiz(
    app, make_course, quiz_counts
):
    course_id = make_course()
    outcomes = []

    def import_one():
        try:
            with app.app_context():
                outcomes.append(
                    import_quiz(
                        str(course_id), "qcm.json", as_file(quiz_document())
                    ).quiz_id
                )
        except QuizImportStorageError:
            outcomes.append("conflit")

    threads = [threading.Thread(target=import_one) for _ in range(5)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert (
        len([outcome for outcome in outcomes if isinstance(outcome, int)]) == 1
    )
    assert quiz_counts() == {"quizzes": 1, "questions": 1, "options": 2}


# Compatibilité avec le parcours élève (SCRUM-16 s'appuie sur ces requêtes)


@pytest.fixture
def published_quiz(run_import, make_course, database_file, create_user):
    course_id = make_course(lessons=("Unique",))
    document = quiz_document(
        pass_threshold=50,
        questions=[
            question("Q1 ?", ("a", "b"), ("b",)),
            question("Q2 ?", ("x", "y", "z"), ("x", "z"), multiple=True),
        ],
    )
    quiz_id = run_import(document, course_id).quiz_id
    student_id = create_user(email="eleve@epitech.eu")
    with closing(get_connection(database_file)) as connection:
        with connection:
            group_id = connection.execute(
                load_query("groups/insert_group"), {"name": "Web A"}
            ).lastrowid
            connection.execute(
                load_query("users/update_user_group"),
                {"id": student_id, "group_id": group_id},
            )
            connection.execute(
                load_query("courses/insert_group_course"),
                {
                    "group_id": group_id,
                    "course_id": course_id,
                    "available_at": None,
                },
            )
            connection.execute(
                load_query("courses/update_course_publication"),
                {"id": course_id, "is_published": 1},
            )
            lesson_id = connection.execute(
                "SELECT id FROM lessons WHERE course_id = ?", (course_id,)
            ).fetchone()[0]
            connection.execute(
                load_query("lessons/insert_lesson_completion"),
                {"user_id": student_id, "lesson_id": lesson_id},
            )
    return {"quiz_id": quiz_id, "student_id": student_id}


def run_queries(database_file, *steps):
    with closing(get_connection(database_file)) as connection:
        with connection:
            return [
                connection.execute(load_query(name), params).fetchall()
                for name, params in steps
            ]


def test_student_reads_questions_and_choices_in_order_without_correct_answers(
    published_quiz, database_file
):
    ids = {
        "quiz_id": published_quiz["quiz_id"],
        "user_id": published_quiz["student_id"],
    }
    questions, options = run_queries(
        database_file,
        ("qcm/list_questions_by_quiz_and_user", ids),
        ("qcm/list_options_by_quiz_and_user", ids),
    )
    assert [
        (q["position"], q["text"], q["is_multiple"]) for q in questions
    ] == [(1, "Q1 ?", 0), (2, "Q2 ?", 1)]
    assert [o["text"] for o in options] == ["a", "b", "x", "y", "z"]
    assert all("is_correct" not in option.keys() for option in options)


def test_imported_quiz_is_scored_by_the_existing_rules(
    published_quiz, database_file
):
    quiz_id, user_id = published_quiz["quiz_id"], published_quiz["student_id"]
    with closing(get_connection(database_file)) as connection:
        with connection:
            attempt_id = connection.execute(
                load_query("qcm/insert_attempt"),
                {"quiz_id": quiz_id, "user_id": user_id},
            ).lastrowid
            options = {
                row["text"]: (row["question_id"], row["id"])
                for row in connection.execute(
                    load_query("qcm/list_options_by_quiz_and_user"),
                    {"quiz_id": quiz_id, "user_id": user_id},
                )
            }
            for text in (
                "b",
                "x",
            ):  # Q1 juste, Q2 incomplète (il manque « z »)
                question_id, option_id = options[text]
                connection.execute(
                    load_query("qcm/insert_attempt_answer"),
                    {
                        "attempt_id": attempt_id,
                        "question_id": question_id,
                        "option_id": option_id,
                        "user_id": user_id,
                    },
                )
            connection.execute(
                load_query("qcm/update_attempt_submission"),
                {"id": attempt_id, "user_id": user_id},
            )
        attempt = connection.execute(
            "SELECT score_percent, passed FROM attempts WHERE id = ?",
            (attempt_id,),
        ).fetchone()
    assert (attempt["score_percent"], attempt["passed"]) == (50, 1)


@pytest.mark.parametrize(
    "raw",
    [
        b'{"title": "T\\ud800", "questions": []}',
        b'{"title": "T", "questions": [{"question": "q", '
        b'"answers": ["a\\udc00", "b"], "correct": ["a\\udc00"]}]}',
        b'{"\\ud800": 1, "title": "T", "questions": []}',
        b'{"\\ud800": 1, "\\ud800": 2}',
        b'{"title": "T", "questions": [[[["\\udfff"]]]]}',
    ],
)
def test_lone_surrogate_escape_is_refused_instead_of_crashing(
    run_import, make_course, quiz_counts, raw
):
    # fichier UTF-8 valide, mais « \ud800 » donne un texte impossible à
    # enregistrer ou à afficher : il répondait 500
    error = refused_file(run_import, raw=raw, course_id=make_course())
    assert error.problem == QuizImportProblem.LONE_SURROGATE
    assert quiz_counts() == NOTHING


def test_escaped_surrogate_pair_is_a_valid_character(
    run_import, make_course, read_rows
):
    raw = (
        b'{"title": "QCM \\ud83c\\udf93", "questions": [{"question": "q", '
        b'"answers": ["a", "b"], "correct": ["a"]}]}'
    )
    assert run_import(raw=raw, course_id=make_course()).quiz_id is not None
    assert read_rows("SELECT title FROM quizzes") == [("QCM 🎓",)]


def first_lesson_of(read_rows, course_id):
    return read_rows(
        "SELECT MIN(lesson_id) FROM course_steps WHERE course_id = ?",
        (course_id,),
    )[0][0]


def start_course(database_file, course_id, student_id, how):
    # activité d'un élève : leçon terminée ou tentative de QCM enregistrée
    with closing(get_connection(database_file)) as connection:
        with connection:
            if how == "lesson":
                connection.execute(
                    "INSERT INTO lesson_completions (user_id, lesson_id) "
                    "SELECT ?, MIN(lesson_id) FROM course_steps "
                    "WHERE course_id = ?",
                    (student_id, course_id),
                )
            else:
                quiz_id = connection.execute(
                    load_query("qcm/insert_quiz"),
                    {
                        "course_id": course_id,
                        "title": "QCM déjà tenté",
                        "pass_threshold": 70,
                        "is_retakable": 1,
                    },
                ).lastrowid
                connection.execute(
                    "INSERT INTO attempts (user_id, quiz_id) VALUES (?, ?)",
                    (student_id, quiz_id),
                )


@pytest.mark.parametrize("published", [False, True])
@pytest.mark.parametrize("how", ["lesson", "attempt"])
def test_course_started_by_a_student_refuses_any_new_quiz(
    run_import, make_course, database_file, create_user, read_rows,
    published, how,
):
    course_id = make_course(published=published)
    start_course(database_file, course_id, create_user(), how)
    steps_before = steps_of(read_rows, course_id)
    quizzes_before = read_rows("SELECT COUNT(*) FROM quizzes")

    report = run_import(quiz_document(), course_id)

    assert report.quiz_id is None
    assert issues_of(report) == [
        (None, None, None, messages.QUIZ_IMPORT_STARTED_COURSE_ISSUE)
    ]
    assert steps_of(read_rows, course_id) == steps_before
    assert read_rows("SELECT COUNT(*) FROM quizzes") == quizzes_before
    assert read_rows("SELECT COUNT(*) FROM notifications") == [(0,)]


def test_unpublishing_a_started_course_does_not_reopen_the_import(
    run_import, make_course, database_file, create_user, quiz_counts
):
    course_id = make_course(published=True)
    start_course(database_file, course_id, create_user(), "lesson")
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                load_query("courses/update_course_publication"),
                {"id": course_id, "is_published": 0},
            )

    report = run_import(quiz_document(), course_id)

    assert report.quiz_id is None
    assert quiz_counts() == NOTHING


def test_first_lesson_completed_during_the_import_makes_it_a_conflict(
    run_import, make_course, database_file, create_user, quiz_counts, read_rows
):
    # La première leçon terminée tient le verrou d'écriture quand l'import
    # écrit : le contrôle du bilan a vu un cours libre, l'insertion attend
    # puis refuse, et rien n'est créé.
    course_id = make_course(published=True)
    student_id = create_user()
    steps_before = steps_of(read_rows, course_id)
    errors = []
    blocker = get_connection(database_file)
    try:
        blocker.execute("BEGIN IMMEDIATE")
        blocker.execute(
            "INSERT INTO lesson_completions (user_id, lesson_id) VALUES (?, ?)",
            (student_id, first_lesson_of(read_rows, course_id)),
        )

        def import_now():
            try:
                run_import(quiz_document(), course_id)
            except QuizImportStorageError as err:
                errors.append(err)

        worker = threading.Thread(target=import_now)
        worker.start()
        worker.join(timeout=0.5)
        assert worker.is_alive()
        blocker.commit()
        worker.join(timeout=10)
    finally:
        blocker.close()

    assert [type(error) for error in errors] == [QuizImportConflictError]
    assert errors[0].message == (
        messages.QUIZ_IMPORT_COURSE_STARTED_MEANWHILE_ERROR
    )
    assert quiz_counts() == NOTHING
    assert steps_of(read_rows, course_id) == steps_before


def test_quiz_course_list_flags_started_courses(
    app, make_course, database_file, create_user
):
    free_id = make_course("Libre", published=True)
    started_id = make_course("Commencé")
    start_course(database_file, started_id, create_user(), "lesson")

    with app.app_context():
        courses = {course["id"]: course for course in list_quiz_courses()}

    assert (courses[free_id]["is_started"], courses[started_id]["is_started"]) == (0, 1)
