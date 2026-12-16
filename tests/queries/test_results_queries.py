"""Vérifie les requêtes SQL du dossier `queries/results/` (statut et meilleur score par élève et par QCM) sur une base temporaire."""

import pytest

from common.data_query import load_query

FUTURE_DATE = "2999-01-01 00:00:00"
RECENT_RESULT_LIMIT = 10


def list_results(connection, status=None, search=None):
    return connection.execute(load_query("results/list_results"), {"status": status, "search": search}).fetchall()


def list_results_by_teacher(connection, teacher_id, status=None, search=None):
    params = {"user_id": teacher_id, "status": status, "search": search}
    return connection.execute(load_query("results/list_results_by_teacher"), params).fetchall()


def list_recent_results(connection, limit=RECENT_RESULT_LIMIT):
    return connection.execute(load_query("results/list_recent_results"), {"limit": limit}).fetchall()


def list_recent_results_by_teacher(connection, teacher_id, limit=RECENT_RESULT_LIMIT):
    params = {"user_id": teacher_id, "limit": limit}
    return connection.execute(load_query("results/list_recent_results_by_teacher"), params).fetchall()


def status_of(connection, student_id, quiz_id):
    [row] = [row for row in list_results(connection) if (row["student_id"], row["quiz_id"]) == (student_id, quiz_id)]
    return row["status"]


@pytest.fixture
def group_id(school):
    return school.group()


@pytest.fixture
def student_id(school, group_id):
    return school.student("lucas.martin@epitech.eu", group_id=group_id)


@pytest.fixture
def course(school, group_id):
    """Un cours publié de la Promo A en trois blocs : QCM intermédiaire, leçon, QCM final."""
    course_id = school.course("Python", group_ids=[group_id])
    first_quiz_id, lesson_id, final_quiz_id = school.steps(
        course_id, ("quiz", "QCM 1"), ("lesson", "Leçon"), ("quiz", "QCM final")
    )
    return {"id": course_id, "first_quiz_id": first_quiz_id, "lesson_id": lesson_id, "final_quiz_id": final_quiz_id}


@pytest.fixture
def teacher_id(school, group_id):
    return school.teacher(group_ids=[group_id])


def test_list_results_returns_one_row_per_student_and_quiz(connection, school, group_id, student_id, course):
    school.student("emma@epitech.eu", group_id=group_id, first_name="Emma", last_name="Bernard")
    rows = list_results(connection)
    assert len(rows) == 4
    assert {(row["quiz_title"], row["is_final_quiz"], row["pass_threshold"]) for row in rows} == {
        ("QCM 1", 0, 70), ("QCM final", 1, 70)
    }


def test_list_results_returns_the_student_public_id(connection, student_id, course):
    public_id = connection.execute("SELECT public_id FROM users WHERE id = ?", (student_id,)).fetchone()[0]
    assert {row["student_public_id"] for row in list_results(connection)} == {public_id}


def test_list_results_marks_a_student_without_attempt_as_not_started(connection, student_id, course):
    row = list_results(connection)[0]
    assert (row["status"], row["best_score_percent"], row["submitted_attempt_count"]) == ("not_started", None, 0)


def test_list_results_marks_an_attempt_in_progress_as_in_progress(connection, school, student_id, course):
    school.start(student_id, course["first_quiz_id"])
    assert status_of(connection, student_id, course["first_quiz_id"]) == "in_progress"


def test_list_results_marks_submitted_attempts_without_success_as_failed(connection, school, student_id, course):
    school.submit(student_id, course["first_quiz_id"], 40, 0)
    school.submit(student_id, course["first_quiz_id"], 50, 0)
    assert status_of(connection, student_id, course["first_quiz_id"]) == "failed"


def test_list_results_keeps_passed_when_a_new_attempt_is_in_progress(connection, school, student_id, course):
    school.submit(student_id, course["first_quiz_id"], 90, 1)
    school.start(student_id, course["first_quiz_id"])
    assert status_of(connection, student_id, course["first_quiz_id"]) == "passed"


def test_list_results_shows_in_progress_when_a_new_attempt_follows_a_failure(connection, school, student_id, course):
    school.submit(student_id, course["first_quiz_id"], 40, 0)
    school.start(student_id, course["first_quiz_id"])
    assert status_of(connection, student_id, course["first_quiz_id"]) == "in_progress"


def test_list_results_gives_each_quiz_its_own_status_and_best_score(connection, school, student_id, course):
    school.submit(student_id, course["first_quiz_id"], 40, 0)
    school.submit(student_id, course["first_quiz_id"], 85, 1)
    rows = list_results(connection)
    assert [(row["quiz_title"], row["status"], row["best_score_percent"], row["submitted_attempt_count"]) for row in rows] == [
        ("QCM 1", "passed", 85, 2), ("QCM final", "not_started", None, 0)
    ]


def test_list_results_excludes_a_draft_course(connection, school, group_id, student_id):
    school.steps(school.course(group_ids=[group_id], is_published=0), ("quiz", "QCM"))
    assert list_results(connection) == []


def test_list_results_excludes_a_course_before_it_opens(connection, school, group_id, student_id):
    school.steps(school.course(group_ids=[group_id], available_at=FUTURE_DATE), ("quiz", "QCM"))
    assert list_results(connection) == []


def test_list_results_has_no_row_for_a_course_without_quiz(connection, school, group_id, student_id):
    school.steps(school.course(group_ids=[group_id]), ("lesson", "Leçon"))
    assert list_results(connection) == []


def test_list_results_excludes_courses_of_another_group(connection, school, student_id):
    school.steps(school.course(group_ids=[school.group("Promo B")]), ("quiz", "QCM"))
    assert list_results(connection) == []


def test_list_results_ignores_attempts_of_another_student(connection, school, group_id, student_id, course):
    school.submit(school.student("emma@epitech.eu", group_id=group_id), course["first_quiz_id"], 100, 1)
    assert status_of(connection, student_id, course["first_quiz_id"]) == "not_started"


def test_list_results_filters_on_status(connection, school, student_id, course):
    school.submit(student_id, course["first_quiz_id"], 90, 1)
    assert [row["quiz_title"] for row in list_results(connection, status="passed")] == ["QCM 1"]


@pytest.mark.parametrize("search", ["MART", "Lucas", "lucas.martin@", "Pyth", "final", "promo a"])
def test_list_results_search_matches_name_email_course_quiz_or_group(connection, school, student_id, course, search):
    other_group_id = school.group("Promo B")
    school.student("emma@epitech.eu", group_id=other_group_id, first_name="Emma", last_name="Bernard")
    school.steps(school.course("Réseau", group_ids=[other_group_id]), ("quiz", "QCM réseau"))
    rows = list_results(connection, search=search)
    assert rows and {row["student_id"] for row in rows} == {student_id}


def test_list_results_search_is_treated_as_text(connection, student_id, course):
    assert list_results(connection, search="' OR '1'='1") == []


def test_list_results_is_sorted_by_name_then_course_then_quiz_order(connection, school, group_id, student_id, course):
    school.student("alice@epitech.eu", group_id=group_id, first_name="Alice", last_name="Bernard")
    rows = list_results(connection)
    assert [(row["first_name"], row["quiz_title"]) for row in rows] == [
        ("Alice", "QCM 1"), ("Alice", "QCM final"), ("Lucas", "QCM 1"), ("Lucas", "QCM final")
    ]


def test_list_results_by_teacher_only_lists_students_of_the_teacher_groups(connection, school, student_id, course, teacher_id):
    other_group_id = school.group("Promo B")
    school.student("emma@epitech.eu", group_id=other_group_id)
    school.steps(school.course("Réseau", group_ids=[other_group_id]), ("quiz", "QCM réseau"))
    assert {row["student_id"] for row in list_results_by_teacher(connection, teacher_id)} == {student_id}


def test_list_results_by_teacher_is_empty_for_a_teacher_without_group(connection, school, student_id, course):
    assert list_results_by_teacher(connection, school.teacher("new.teacher@epitech.eu")) == []


def test_list_results_by_teacher_computes_the_statuses(connection, school, group_id, student_id, course, teacher_id):
    passed_id = school.student("passed@epitech.eu", group_id=group_id)
    failed_id = school.student("failed@epitech.eu", group_id=group_id)
    in_progress_id = school.student("progress@epitech.eu", group_id=group_id)
    school.submit(passed_id, course["first_quiz_id"], 90, 1)
    school.submit(failed_id, course["first_quiz_id"], 30, 0)
    school.start(in_progress_id, course["first_quiz_id"])
    statuses = {row["student_id"]: row["status"] for row in list_results_by_teacher(connection, teacher_id)
                if row["quiz_id"] == course["first_quiz_id"]}
    assert statuses == {student_id: "not_started", passed_id: "passed", failed_id: "failed", in_progress_id: "in_progress"}


def test_list_results_by_teacher_filters_on_status_and_search(connection, school, student_id, course, teacher_id):
    school.submit(student_id, course["first_quiz_id"], 30, 0)
    assert [row["quiz_title"] for row in list_results_by_teacher(connection, teacher_id, status="failed")] == ["QCM 1"]
    assert [row["quiz_title"] for row in list_results_by_teacher(connection, teacher_id, search="final")] == ["QCM final"]


def test_list_recent_results_has_the_same_rows_as_list_results(connection, school, student_id, course):
    school.submit(student_id, course["first_quiz_id"], 90, 1)
    assert {tuple(row) for row in list_recent_results(connection)} == {tuple(row) for row in list_results(connection)}


def test_list_recent_results_puts_the_latest_submission_first_and_rows_without_submission_last(connection, school, group_id, student_id, course):
    emma_id = school.student("emma@epitech.eu", group_id=group_id, first_name="Emma", last_name="Bernard")
    school.submit(emma_id, course["first_quiz_id"], 50, 0, "2026-10-20 10:00:00")
    school.submit(student_id, course["first_quiz_id"], 90, 1, "2026-10-26 10:00:00")
    rows = list_recent_results(connection)
    assert [(row["student_id"], row["quiz_title"]) for row in rows[:2]] == [(student_id, "QCM 1"), (emma_id, "QCM 1")]
    assert {row["status"] for row in rows[2:]} == {"not_started"}


def test_list_recent_results_stops_at_the_limit(connection, student_id, course):
    assert len(list_recent_results(connection, limit=1)) == 1


def test_list_recent_results_by_teacher_only_lists_the_teacher_groups_and_stops_at_the_limit(connection, school, student_id, course, teacher_id):
    other_group_id = school.group("Promo B")
    school.student("emma@epitech.eu", group_id=other_group_id)
    school.steps(school.course("Réseau", group_ids=[other_group_id]), ("quiz", "QCM réseau"))
    assert {row["student_id"] for row in list_recent_results_by_teacher(connection, teacher_id)} == {student_id}
    assert len(list_recent_results_by_teacher(connection, teacher_id, limit=1)) == 1


def test_list_recent_results_by_teacher_gives_the_course_progress_apart_from_the_quiz_score(connection, school, group_id, student_id, course, teacher_id):
    # deux blocs faits sur trois (QCM 1 réussi, leçon terminée) et QCM final échoué à 40 % : la progression du cours
    # (67 %) n'est pas la note du QCM (40 %)
    school.submit(student_id, course["first_quiz_id"], 90, 1)
    school.complete(student_id, course["lesson_id"])
    school.submit(student_id, course["final_quiz_id"], 40, 0)
    school.student("emma@epitech.eu", group_id=group_id, first_name="Emma", last_name="Bernard")
    rows = {(row["first_name"], row["quiz_title"]): row for row in list_recent_results_by_teacher(connection, teacher_id)}
    lucas, emma = rows[("Lucas", "QCM final")], rows[("Emma", "QCM final")]
    assert (lucas["progress_percent"], lucas["done_step_count"], lucas["step_count"], lucas["best_score_percent"]) == (67, 2, 3, 40)
    assert (emma["progress_percent"], emma["done_step_count"], emma["step_count"], emma["best_score_percent"]) == (0, 0, 3, None)


def list_success_rates(connection, quiz_id):
    return connection.execute(load_query("results/list_question_success_rates_by_quiz"), {"quiz_id": quiz_id}).fetchall()


def answer_raw(connection, attempt_id, question, labels):
    for label in labels:
        connection.execute("INSERT INTO attempt_answers (attempt_id, question_id, option_id) VALUES (?, ?, ?)",
                           (attempt_id, question["id"], question["options"][label]))


def test_list_question_success_rates_gives_the_lesson_and_the_share_of_correct_submitted_attempts(connection, school, group_id, student_id, course):
    lesson_question = school.question(course["final_quiz_id"], 1, {"A": 1, "B": 0}, lesson_id=course["lesson_id"])
    multiple_question = school.question(course["final_quiz_id"], 2, {"A": 1, "B": 1, "C": 0}, is_multiple=1)
    classmate_id = school.student("emma@epitech.eu", group_id=group_id)
    for user_id, single_labels, multiple_labels in ((student_id, ["A"], ["A", "B"]), (classmate_id, ["B"], ["A"])):
        attempt_id = school.start(user_id, course["final_quiz_id"])
        answer_raw(connection, attempt_id, lesson_question, single_labels)
        answer_raw(connection, attempt_id, multiple_question, multiple_labels)
        connection.execute("UPDATE attempts SET submitted_at = '2026-10-26 11:00:00', score_percent = 0, passed = 0, pass_threshold_at_submission = 70 WHERE id = ?", (attempt_id,))
    rows = list_success_rates(connection, course["final_quiz_id"])
    assert [(row["position"], row["lesson_title"], row["submitted_attempt_count"], row["success_percent"]) for row in rows] == [
        (1, "Leçon", 2, 50), (2, None, 2, 50)
    ]


def test_list_question_success_rates_ignores_attempts_in_progress(connection, school, student_id, course):
    question = school.question(course["final_quiz_id"], 1, {"A": 1, "B": 0})
    answer_raw(connection, school.start(student_id, course["final_quiz_id"]), question, ["A"])
    [row] = list_success_rates(connection, course["final_quiz_id"])
    assert (row["submitted_attempt_count"], row["success_percent"]) == (0, None)


def list_quiz_stats(connection, course_id):
    return connection.execute(load_query("results/list_quiz_stats_by_course"), {"course_id": course_id}).fetchall()


def list_quiz_stats_by_teacher(connection, course_id, teacher_id):
    params = {"course_id": course_id, "user_id": teacher_id}
    return connection.execute(load_query("results/list_quiz_stats_by_course_and_teacher"), params).fetchall()


def score_distribution(connection, quiz_id):
    rows = connection.execute(load_query("results/list_quiz_score_distribution_by_quiz"), {"quiz_id": quiz_id}).fetchall()
    return [row["student_count"] for row in rows]


def score_distribution_by_teacher(connection, quiz_id, teacher_id):
    params = {"quiz_id": quiz_id, "user_id": teacher_id}
    rows = connection.execute(load_query("results/list_quiz_score_distribution_by_quiz_and_teacher"), params).fetchall()
    return [row["student_count"] for row in rows]


def stats_of(rows, quiz_title):
    [row] = [row for row in rows if row["title"] == quiz_title]
    return row


@pytest.fixture
def three_students(school, group_id, student_id, course):
    """Trois élèves de la Promo A : meilleurs scores 90 (réussi), 60 et 30 au QCM 1 ; le premier a deux tentatives."""
    emma_id = school.student("emma@epitech.eu", group_id=group_id)
    zoe_id = school.student("zoe@epitech.eu", group_id=group_id)
    school.submit(student_id, course["first_quiz_id"], 50, 0)
    school.submit(student_id, course["first_quiz_id"], 90, 1)
    school.submit(emma_id, course["first_quiz_id"], 60, 0)
    school.submit(zoe_id, course["first_quiz_id"], 30, 0)
    return [student_id, emma_id, zoe_id]


def test_list_quiz_stats_by_course_lists_each_quiz_in_the_course_order(connection, course, three_students):
    rows = list_quiz_stats(connection, course["id"])
    assert [(row["position"], row["title"], row["pass_threshold"]) for row in rows] == [(1, "QCM 1", 70), (3, "QCM final", 70)]


def test_list_quiz_stats_by_course_computes_counts_and_best_scores(connection, course, three_students):
    row = stats_of(list_quiz_stats(connection, course["id"]), "QCM 1")
    assert (row["student_count"], row["submitted_student_count"], row["submitted_attempt_count"]) == (3, 3, 4)
    assert (row["average_best_score_percent"], row["min_best_score_percent"], row["max_best_score_percent"]) == (60, 30, 90)
    assert row["success_rate_percent"] == 33


def test_list_quiz_stats_by_course_uses_the_best_score_of_each_student(connection, school, student_id, course):
    school.submit(student_id, course["first_quiz_id"], 20, 0)
    school.submit(student_id, course["first_quiz_id"], 80, 1)
    row = stats_of(list_quiz_stats(connection, course["id"]), "QCM 1")
    assert (row["submitted_student_count"], row["average_best_score_percent"], row["min_best_score_percent"]) == (1, 80, 80)


def test_list_quiz_stats_by_course_ignores_attempts_in_progress(connection, school, student_id, course):
    school.start(student_id, course["first_quiz_id"])
    row = stats_of(list_quiz_stats(connection, course["id"]), "QCM 1")
    assert (row["student_count"], row["submitted_student_count"], row["submitted_attempt_count"]) == (1, 0, 0)


def test_list_quiz_stats_by_course_gives_null_scores_and_rate_without_submission(connection, student_id, course, three_students):
    row = stats_of(list_quiz_stats(connection, course["id"]), "QCM final")
    assert (row["average_best_score_percent"], row["min_best_score_percent"], row["max_best_score_percent"],
            row["success_rate_percent"]) == (None, None, None, None)


def test_list_quiz_stats_by_course_counts_only_students_who_see_the_course(connection, school, student_id, course):
    other_group_id = school.group("Promo B")
    school.student("outsider@epitech.eu", group_id=other_group_id)
    school.give(other_group_id, course["id"], FUTURE_DATE)
    assert stats_of(list_quiz_stats(connection, course["id"]), "QCM 1")["student_count"] == 1


def test_list_quiz_stats_by_course_and_teacher_counts_only_the_teacher_groups(connection, school, course, three_students, teacher_id):
    other_group_id = school.group("Promo B")
    school.give(other_group_id, course["id"])
    school.submit(school.student("outsider@epitech.eu", group_id=other_group_id), course["first_quiz_id"], 100, 1)
    teacher_row = stats_of(list_quiz_stats_by_teacher(connection, course["id"], teacher_id), "QCM 1")
    admin_row = stats_of(list_quiz_stats(connection, course["id"]), "QCM 1")
    assert (teacher_row["student_count"], teacher_row["max_best_score_percent"]) == (3, 90)
    assert (admin_row["student_count"], admin_row["max_best_score_percent"]) == (4, 100)


def test_list_quiz_stats_by_course_and_teacher_is_empty_of_students_for_a_teacher_without_group(connection, school, course, three_students):
    row = stats_of(list_quiz_stats_by_teacher(connection, course["id"], school.teacher("new.teacher@epitech.eu")), "QCM 1")
    assert (row["student_count"], row["success_rate_percent"]) == (0, None)


def test_list_quiz_score_distribution_by_quiz_always_has_ten_ranges(connection, course):
    rows = connection.execute(load_query("results/list_quiz_score_distribution_by_quiz"), {"quiz_id": course["first_quiz_id"]}).fetchall()
    assert [(row["min_percent"], row["max_percent"], row["student_count"]) for row in rows] == [
        (0, 9, 0), (10, 19, 0), (20, 29, 0), (30, 39, 0), (40, 49, 0),
        (50, 59, 0), (60, 69, 0), (70, 79, 0), (80, 89, 0), (90, 100, 0),
    ]


def test_list_quiz_score_distribution_by_quiz_puts_each_best_score_in_its_range(connection, school, group_id, student_id, course):
    scores = {"a@epitech.eu": 0, "b@epitech.eu": 9.5, "c@epitech.eu": 10, "d@epitech.eu": 89, "e@epitech.eu": 90, "f@epitech.eu": 100}
    for email, score in scores.items():
        school.submit(school.student(email, group_id=group_id), course["first_quiz_id"], score, int(score >= 70))
    assert score_distribution(connection, course["first_quiz_id"]) == [2, 1, 0, 0, 0, 0, 0, 0, 1, 2]


def test_list_quiz_score_distribution_by_quiz_counts_each_student_once_with_the_best_score(connection, school, student_id, course):
    school.submit(student_id, course["first_quiz_id"], 15, 0)
    school.submit(student_id, course["first_quiz_id"], 75, 1)
    school.start(student_id, course["first_quiz_id"])
    assert score_distribution(connection, course["first_quiz_id"]) == [0, 0, 0, 0, 0, 0, 0, 1, 0, 0]


def test_list_quiz_score_distribution_by_quiz_and_teacher_counts_only_the_teacher_groups(connection, school, course, three_students, teacher_id):
    other_group_id = school.group("Promo B")
    school.give(other_group_id, course["id"])
    school.submit(school.student("outsider@epitech.eu", group_id=other_group_id), course["first_quiz_id"], 100, 1)
    assert score_distribution_by_teacher(connection, course["first_quiz_id"], teacher_id) == [0, 0, 0, 1, 0, 0, 1, 0, 0, 1]
    assert score_distribution(connection, course["first_quiz_id"]) == [0, 0, 0, 1, 0, 0, 1, 0, 0, 2]
