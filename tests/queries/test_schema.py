"""Vérifie que le schéma SQL crée les 19 tables, le trigger et les vues, et fait respecter ses règles."""

import sqlite3
from contextlib import closing

import pytest

from common.data_query import load_query
from common.database import get_connection

EXPECTED_VIEWS = {
    "attempt_question_results", "open_group_courses", "student_courses", "student_course_steps", "student_special_lessons",
    "student_course_progress", "student_quiz_results",
}

EXPECTED_TRIGGERS = {
    "trg_course_steps_refuse_special_lesson", "trg_questions_refuse_lesson_of_another_course",
    "trg_options_refuse_second_correct_answer", "trg_options_refuse_second_correct_answer_on_update",
}

EXPECTED_TABLES = {
    "user_groups", "users", "teacher_groups", "courses", "group_courses",
    "lessons", "quizzes", "course_steps", "course_assets", "questions", "options", "lesson_completions",
    "attempts", "attempt_answers", "certificates", "tickets",
    "ticket_messages", "notifications", "login_failures",
}

INSERT_USER = (
    "INSERT INTO users (email, first_name, last_name, password_hash, level, group_id) "
    "VALUES (:email, 'Prénom', 'Nom', 'hash', :level, :group_id)"
)


@pytest.fixture
def connection(tmp_path):
    with closing(get_connection(tmp_path / "test.db")) as connection:
        connection.executescript(load_query("schema/create_tables"))
        yield connection


def test_schema_creates_all_tables(connection):
    rows = connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    assert {row["name"] for row in rows} == EXPECTED_TABLES


def test_schema_can_run_twice(connection):
    connection.executescript(load_query("schema/create_tables"))


def test_user_defaults(connection):
    connection.execute(INSERT_USER, {"email": "a@epitech.eu", "level": 0, "group_id": None})
    user = connection.execute("SELECT must_change_password FROM users").fetchone()
    assert user["must_change_password"] == 1


def test_email_must_be_unique(connection):
    connection.execute(INSERT_USER, {"email": "a@epitech.eu", "level": 0, "group_id": None})
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(INSERT_USER, {"email": "a@epitech.eu", "level": 0, "group_id": None})


def test_level_must_be_0_1_or_2(connection):
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(INSERT_USER, {"email": "a@epitech.eu", "level": 5, "group_id": None})


def test_unknown_group_is_rejected(connection):
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(INSERT_USER, {"email": "a@epitech.eu", "level": 0, "group_id": 999})


def test_only_students_can_have_a_group(connection):
    connection.execute("INSERT INTO user_groups (name) VALUES ('Promo A')")
    connection.execute(INSERT_USER, {"email": "e@epitech.eu", "level": 0, "group_id": 1})
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(INSERT_USER, {"email": "t@epitech.eu", "level": 1, "group_id": 1})


def test_group_with_students_cannot_be_deleted(connection):
    connection.execute("INSERT INTO user_groups (name) VALUES ('Promo A')")
    connection.execute(INSERT_USER, {"email": "e@epitech.eu", "level": 0, "group_id": 1})
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("DELETE FROM user_groups WHERE id = 1")


def test_a_course_can_have_several_quizzes(connection):
    connection.execute("INSERT INTO courses (title) VALUES ('Python')")
    connection.execute("INSERT INTO quizzes (course_id, title) VALUES (1, 'QCM 1'), (1, 'QCM 2')")
    assert connection.execute("SELECT COUNT(*) FROM quizzes WHERE course_id = 1").fetchone()[0] == 2


def test_quiz_title_is_required(connection):
    connection.execute("INSERT INTO courses (title) VALUES ('Python')")
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("INSERT INTO quizzes (course_id) VALUES (1)")


def test_quiz_threshold_defaults_to_70(connection):
    connection.execute("INSERT INTO courses (title) VALUES ('Python')")
    connection.execute("INSERT INTO quizzes (course_id, title) VALUES (1, 'QCM')")
    quiz = connection.execute("SELECT pass_threshold FROM quizzes").fetchone()
    assert quiz["pass_threshold"] == 70


def test_ticket_status_is_restricted(connection):
    connection.execute(INSERT_USER, {"email": "a@epitech.eu", "level": 0, "group_id": None})
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO tickets (user_id, subject, status) VALUES (1, 'Aide', 'ouvert')"
        )

# Contraintes ajoutées après la revue du schéma.

def insert_quiz_with_two_questions(connection):
    connection.execute("INSERT INTO courses (title) VALUES ('Python')")
    connection.execute("INSERT INTO quizzes (course_id, title) VALUES (1, 'QCM')")
    connection.execute("INSERT INTO questions (quiz_id, position, text) VALUES (1, 1, 'Q1')")
    connection.execute("INSERT INTO questions (quiz_id, position, text) VALUES (1, 2, 'Q2')")
    connection.execute("INSERT INTO options (question_id, position, text, is_correct) VALUES (1, 1, 'A1', 1)")
    connection.execute("INSERT INTO options (question_id, position, text, is_correct) VALUES (2, 1, 'A2', 1)")
    connection.execute(INSERT_USER, {"email": "e@epitech.eu", "level": 0, "group_id": None})
    connection.execute("INSERT INTO attempts (user_id, quiz_id) VALUES (1, 1)")


def test_email_is_case_insensitive(connection):
    connection.execute(INSERT_USER, {"email": "emma@epitech.eu", "level": 0, "group_id": None})
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(INSERT_USER, {"email": "Emma@Epitech.eu", "level": 0, "group_id": None})
    user = connection.execute("SELECT id FROM users WHERE email = ?", ("EMMA@EPITECH.EU",)).fetchone()
    assert user is not None


def test_lesson_is_normal_without_threshold_by_default(connection):
    connection.execute("INSERT INTO courses (title) VALUES ('Python')")
    connection.execute("INSERT INTO lessons (course_id, title, html_content) VALUES (1, 'L', 'x')")
    lesson = connection.execute("SELECT kind, unlock_threshold FROM lessons").fetchone()
    assert (lesson["kind"], lesson["unlock_threshold"]) == ("normal", None)


@pytest.mark.parametrize("unlock_threshold", [-1, 101])
def test_special_lesson_threshold_must_be_between_0_and_100(connection, unlock_threshold):
    connection.execute("INSERT INTO courses (title) VALUES ('Python')")
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO lessons (course_id, title, html_content, kind, unlock_threshold) VALUES (1, 'R', 'x', 'remedial', ?)",
            (unlock_threshold,),
        )


def test_course_step_position_is_unique_per_course(connection):
    connection.execute("INSERT INTO courses (title) VALUES ('Python'), ('Algo')")
    connection.execute("INSERT INTO lessons (course_id, title, html_content) VALUES (1, 'L1', 'x'), (2, 'L2', 'x'), (1, 'L3', 'x')")
    connection.execute("INSERT INTO course_steps (course_id, position, lesson_id) VALUES (1, 1, 1), (2, 1, 2)")
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("INSERT INTO course_steps (course_id, position, lesson_id) VALUES (1, 1, 3)")


def test_question_and_option_positions_are_unique(connection):
    insert_quiz_with_two_questions(connection)
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("INSERT INTO questions (quiz_id, position, text) VALUES (1, 1, 'Q bis')")
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("INSERT INTO options (question_id, position, text) VALUES (1, 1, 'A bis')")


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE users SET must_change_password = 5",
        "UPDATE options SET is_correct = 7",
        "UPDATE quizzes SET pass_threshold = 500",
        "UPDATE attempts SET submitted_at = '2026-10-26 10:00:00', score_percent = 150, passed = 1, pass_threshold_at_submission = 70",
        "UPDATE attempts SET submitted_at = '2026-10-26 10:00:00', score_percent = 50, passed = 2, pass_threshold_at_submission = 70",
        "UPDATE attempts SET submitted_at = '2026-10-26 10:00:00', score_percent = 50, passed = 0, pass_threshold_at_submission = 101",
    ],
)
def test_out_of_range_values_are_rejected(connection, statement):
    insert_quiz_with_two_questions(connection)
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(statement)


def test_notification_is_read_must_be_0_or_1(connection):
    connection.execute(INSERT_USER, {"email": "e@epitech.eu", "level": 0, "group_id": None})
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO notifications (user_id, type, title, is_read) VALUES (1, 'certificate', 'T', 3)"
        )


def test_attempt_result_is_all_empty_or_all_filled(connection):
    insert_quiz_with_two_questions(connection)
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("UPDATE attempts SET score_percent = 50")
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("UPDATE attempts SET submitted_at = '2026-10-26 10:00:00', score_percent = 50, passed = 0")
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("UPDATE attempts SET pass_threshold_at_submission = 70")
    connection.execute(
        "UPDATE attempts SET submitted_at = '2026-10-26 10:00:00', score_percent = 50, passed = 0, pass_threshold_at_submission = 70"
    )


def test_resolved_ticket_needs_a_resolution_date(connection):
    connection.execute(INSERT_USER, {"email": "e@epitech.eu", "level": 0, "group_id": None})
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("INSERT INTO tickets (user_id, subject, status) VALUES (1, 'Aide', 'resolved')")
    connection.execute(
        "INSERT INTO tickets (user_id, subject, status, resolved_at) "
        "VALUES (1, 'Aide', 'resolved', '2026-10-26 10:00:00')"
    )


def test_answer_option_must_belong_to_the_question(connection):
    insert_quiz_with_two_questions(connection)
    connection.execute("INSERT INTO attempt_answers (attempt_id, question_id, option_id) VALUES (1, 1, 1)")
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("INSERT INTO attempt_answers (attempt_id, question_id, option_id) VALUES (1, 2, 1)")


def test_second_correct_option_for_a_question_is_refused(connection):
    insert_quiz_with_two_questions(connection)
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("INSERT INTO options (question_id, position, text, is_correct) VALUES (1, 2, 'A1 bis', 1)")


def test_several_wrong_options_for_a_question_are_accepted(connection):
    insert_quiz_with_two_questions(connection)
    connection.execute("INSERT INTO options (question_id, position, text, is_correct) VALUES (1, 2, 'B1', 0)")
    connection.execute("INSERT INTO options (question_id, position, text, is_correct) VALUES (1, 3, 'C1', 0)")


def test_each_question_can_have_its_own_correct_option(connection):
    insert_quiz_with_two_questions(connection)
    correct_counts = connection.execute(
        "SELECT question_id, COUNT(*) AS correct_count FROM options WHERE is_correct = 1 "
        "GROUP BY question_id ORDER BY question_id"
    ).fetchall()
    assert [(row["question_id"], row["correct_count"]) for row in correct_counts] == [(1, 1), (2, 1)]


def test_turning_a_wrong_option_into_a_second_correct_one_is_refused(connection):
    insert_quiz_with_two_questions(connection)
    connection.execute("INSERT INTO options (question_id, position, text, is_correct) VALUES (1, 2, 'B1', 0)")
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("UPDATE options SET is_correct = 1 WHERE text = 'B1'")


def test_users_and_courses_get_a_creation_date_and_courses_start_as_drafts(connection):
    connection.execute(INSERT_USER, {"email": "a@epitech.eu", "level": 0, "group_id": None})
    connection.execute("INSERT INTO courses (title) VALUES ('Python')")
    assert connection.execute("SELECT created_at FROM users").fetchone()["created_at"] is not None
    course = connection.execute("SELECT created_at, category, is_published FROM courses").fetchone()
    assert course["created_at"] is not None
    assert (course["category"], course["is_published"]) == (None, 0)


def test_course_publication_must_be_0_or_1(connection):
    connection.execute("INSERT INTO courses (title) VALUES ('Python')")
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("UPDATE courses SET is_published = 2")


def test_schema_creates_the_seven_views_and_the_four_integrity_triggers(connection):
    views = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'view'")}
    triggers = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'")}
    assert views == EXPECTED_VIEWS
    assert triggers == EXPECTED_TRIGGERS


def test_schema_run_again_removes_the_old_single_correct_answer_index(connection):
    connection.execute("CREATE UNIQUE INDEX idx_options_one_correct_per_question ON options(question_id) WHERE is_correct = 1")
    connection.executescript(load_query("schema/create_tables"))
    index = connection.execute("SELECT name FROM sqlite_master WHERE name = 'idx_options_one_correct_per_question'").fetchone()
    assert index is None


def test_questions_are_single_choice_and_quizzes_retakable_by_default(connection):
    insert_quiz_with_two_questions(connection)
    assert connection.execute("SELECT is_multiple FROM questions WHERE id = 1").fetchone()["is_multiple"] == 0
    assert connection.execute("SELECT is_retakable FROM quizzes WHERE id = 1").fetchone()["is_retakable"] == 1


def test_a_student_cannot_have_two_attempts_in_progress_on_the_same_quiz(connection):
    insert_quiz_with_two_questions(connection)
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("INSERT INTO attempts (user_id, quiz_id) VALUES (1, 1)")


def test_an_attempt_can_record_several_answers_to_the_same_question(connection):
    insert_quiz_with_two_questions(connection)
    connection.execute("UPDATE questions SET is_multiple = 1 WHERE id = 1")
    connection.execute("INSERT INTO options (question_id, position, text, is_correct) VALUES (1, 2, 'B1', 1)")
    connection.execute("INSERT INTO attempt_answers (attempt_id, question_id, option_id) VALUES (1, 1, 1), (1, 1, 3)")
    assert connection.execute("SELECT COUNT(*) FROM attempt_answers WHERE question_id = 1").fetchone()[0] == 2


def test_schema_run_again_replaces_an_outdated_view(connection):
    connection.execute("DROP VIEW student_course_progress")
    connection.execute("CREATE VIEW student_course_progress AS SELECT 1 AS outdated_column")
    connection.executescript(load_query("schema/create_tables"))
    columns = [row[1] for row in connection.execute("PRAGMA table_info(student_course_progress)")]
    assert "progress_percent" in columns
    assert "outdated_column" not in columns


def test_schema_run_again_removes_the_old_course_results_view(connection):
    connection.execute("CREATE VIEW student_course_results AS SELECT 1 AS old_column")
    connection.executescript(load_query("schema/create_tables"))
    view = connection.execute("SELECT name FROM sqlite_master WHERE name = 'student_course_results'").fetchone()
    assert view is None


def test_student_courses_view_only_keeps_published_and_opened_courses_of_the_student_group(connection):
    connection.execute("INSERT INTO user_groups (name) VALUES ('Promo A'), ('Promo B')")
    connection.execute(INSERT_USER, {"email": "e@epitech.eu", "level": 0, "group_id": 1})
    connection.execute(INSERT_USER, {"email": "t@epitech.eu", "level": 1, "group_id": None})
    connection.execute(
        "INSERT INTO courses (title, is_published) VALUES ('Ouvert', 1), ('Brouillon', 0), ('Futur', 1), ('Autre groupe', 1)"
    )
    connection.execute(
        "INSERT INTO group_courses (group_id, course_id, available_at) "
        "VALUES (1, 1, '2000-01-01 00:00:00'), (1, 2, NULL), (1, 3, '2999-01-01 00:00:00'), (2, 4, NULL)"
    )
    rows = connection.execute("SELECT user_id, course_id FROM student_courses").fetchall()
    assert [tuple(row) for row in rows] == [(1, 1)]


@pytest.mark.parametrize(
    "lookup",
    [
        "SELECT id FROM lessons WHERE course_id = 1",
        "SELECT id FROM questions WHERE quiz_id = 1",
        "SELECT id FROM options WHERE question_id = 1",
    ],
)
def test_lookup_by_parent_uses_the_unique_index_instead_of_a_scan(connection, lookup):
    plan_details = [row["detail"] for row in connection.execute(f"EXPLAIN QUERY PLAN {lookup}")]
    assert any(detail.startswith("SEARCH") and "INDEX" in detail for detail in plan_details), plan_details
    assert not any(detail.startswith("SCAN") for detail in plan_details), plan_details


def test_user_public_id_must_be_unique(connection):
    connection.execute(INSERT_USER, {"email": "a@epitech.eu", "level": 0, "group_id": None})
    connection.execute(INSERT_USER, {"email": "b@epitech.eu", "level": 0, "group_id": None})
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute("UPDATE users SET public_id = (SELECT public_id FROM users WHERE id = 1) WHERE id = 2")
