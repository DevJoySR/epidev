"""Vérifie les requêtes SQL du dossier `queries/courses/` sur une base temporaire."""

import sqlite3

import pytest

from common.data_query import load_query

PAST_DATE = "2000-01-01 00:00:00"
FUTURE_DATE = "2999-01-01 00:00:00"


def get_course(connection, course_id):
    return connection.execute(load_query("courses/get_course_by_id"), {"id": course_id}).fetchone()


def list_student_courses(connection, student_id):
    return [row["title"] for row in connection.execute(load_query("courses/list_courses_by_student"), {"user_id": student_id})]


def list_group_courses(connection, teacher_id):
    return connection.execute(load_query("courses/list_group_courses_by_teacher"), {"user_id": teacher_id}).fetchall()


def set_availability(school, group_id, course_id, available_at):
    params = {"group_id": group_id, "course_id": course_id, "available_at": available_at}
    return school.run("courses/update_group_course_availability", params).rowcount


def test_insert_course_and_get_course_by_id(connection, school):
    course_id = school.course("Python", description="Les bases", category="PROGRAMMATION")
    course = get_course(connection, course_id)
    assert (course["title"], course["description"], course["category"]) == ("Python", "Les bases", "PROGRAMMATION")
    assert course["created_at"] is not None


def test_get_unknown_course_returns_none(connection):
    assert get_course(connection, 999) is None


def test_insert_course_requires_a_title(school):
    with pytest.raises(sqlite3.IntegrityError):
        school.run("courses/insert_course", {"title": None, "description": None, "category": None})


def test_insert_course_creates_a_draft(connection, school):
    course_id = school.run("courses/insert_course", {"title": "Python", "description": None, "category": None}).lastrowid
    assert get_course(connection, course_id)["is_published"] == 0


def test_update_course_publication_publishes_then_unpublishes_the_course(connection, school):
    course_id = school.course(is_published=0)
    school.run("courses/update_course_publication", {"id": course_id, "is_published": 1})
    assert get_course(connection, course_id)["is_published"] == 1
    school.run("courses/update_course_publication", {"id": course_id, "is_published": 0})
    assert get_course(connection, course_id)["is_published"] == 0


def test_update_course_publication_refuses_a_value_other_than_0_or_1(school):
    with pytest.raises(sqlite3.IntegrityError):
        school.run("courses/update_course_publication", {"id": school.course(), "is_published": 2})


def test_update_course_changes_title_description_and_category(connection, school):
    course_id = school.course("Ancien")
    school.run("courses/update_course", {"id": course_id, "title": "Nouveau", "description": "Desc", "category": "WEB"})
    course = get_course(connection, course_id)
    assert (course["title"], course["description"], course["category"]) == ("Nouveau", "Desc", "WEB")


def test_list_courses_counts_lessons_quizzes_and_groups_and_returns_the_publication(connection, school):
    course_id = school.course("Python", group_ids=[school.group("Promo A"), school.group("Promo B")])
    school.steps(course_id, ("lesson", "L1"), ("quiz", "Q1"), ("lesson", "L2"), ("quiz", "Q2"))
    school.course("Algo", is_published=0)
    rows = connection.execute(load_query("courses/list_courses")).fetchall()
    assert [(row["title"], row["is_published"], row["lesson_count"], row["quiz_count"], row["group_count"]) for row in rows] == [
        ("Algo", 0, 0, 0, 0), ("Python", 1, 2, 2, 2)
    ]


def test_insert_group_course_twice_is_refused(school):
    group_id = school.group()
    course_id = school.course(group_ids=[group_id])
    with pytest.raises(sqlite3.IntegrityError):
        school.give(group_id, course_id)


def test_delete_group_course_removes_access(connection, school):
    group_id = school.group()
    course_id = school.course(group_ids=[group_id])
    student_id = school.student(group_id=group_id)
    school.run("courses/delete_group_course", {"group_id": group_id, "course_id": course_id})
    assert list_student_courses(connection, student_id) == []


def test_list_assigned_courses_by_group_returns_its_courses_with_publication_and_opening(connection, school):
    group_id = school.group()
    school.course("Python", group_ids=[group_id], available_at=FUTURE_DATE)
    school.course("Algo", group_ids=[group_id], is_published=0)
    school.course("Web")
    rows = connection.execute(load_query("courses/list_assigned_courses_by_group"), {"group_id": group_id}).fetchall()
    assert [(row["title"], row["is_published"], row["available_at"]) for row in rows] == [
        ("Algo", 0, None), ("Python", 1, FUTURE_DATE)
    ]


def test_list_courses_by_student_follows_the_student_group(connection, school):
    group_a = school.group("Promo A")
    school.course("Python", group_ids=[group_a])
    school.course("Web", group_ids=[school.group("Promo B")])
    assert list_student_courses(connection, school.student(group_id=group_a)) == ["Python"]


def test_list_courses_by_student_hides_a_draft_course(connection, school):
    group_id = school.group()
    school.course("Python", group_ids=[group_id])
    school.course("Brouillon", group_ids=[group_id], is_published=0)
    assert list_student_courses(connection, school.student(group_id=group_id)) == ["Python"]


def test_list_courses_by_student_hides_a_course_before_its_opening_date(connection, school):
    group_id = school.group()
    school.course("Python", group_ids=[group_id], available_at=FUTURE_DATE)
    assert list_student_courses(connection, school.student(group_id=group_id)) == []


def test_list_courses_by_student_shows_a_course_once_its_opening_date_is_past(connection, school):
    group_id = school.group()
    school.course("Python", group_ids=[group_id], available_at=PAST_DATE)
    assert list_student_courses(connection, school.student(group_id=group_id)) == ["Python"]


def test_list_courses_by_student_follows_the_opening_date_of_each_group(connection, school):
    group_a = school.group("Promo A")
    group_b = school.group("Promo B")
    course_id = school.course("Python")
    school.give(group_a, course_id, PAST_DATE)
    school.give(group_b, course_id, FUTURE_DATE)
    assert list_student_courses(connection, school.student("a@epitech.eu", group_id=group_a)) == ["Python"]
    assert list_student_courses(connection, school.student("b@epitech.eu", group_id=group_b)) == []


def test_update_group_course_availability_changes_the_opening_date(connection, school):
    group_id = school.group()
    course_id = school.course(group_ids=[group_id], available_at=FUTURE_DATE)
    student_id = school.student(group_id=group_id)
    assert set_availability(school, group_id, course_id, None) == 1
    assert list_student_courses(connection, student_id) == ["Python"]


def test_update_group_course_availability_does_nothing_for_a_course_not_given_to_the_group(school):
    assert set_availability(school, school.group(), school.course(), PAST_DATE) == 0


def test_list_group_courses_by_teacher_has_one_row_per_group_and_course(connection, school):
    group_a = school.group("Promo A")
    group_b = school.group("Promo B")
    group_without_course = school.group("Promo C")
    other_teacher_group = school.group("Promo D")
    teacher_id = school.teacher(group_ids=[group_a, group_b, group_without_course])
    school.course("Python", group_ids=[group_a, group_b])
    school.course("Algo", group_ids=[group_a], is_published=0)
    school.course("Réseau", group_ids=[other_teacher_group])
    rows = list_group_courses(connection, teacher_id)
    assert [(row["group_name"], row["course_title"], row["is_published"]) for row in rows] == [
        ("Promo A", "Algo", 0), ("Promo A", "Python", 1), ("Promo B", "Python", 1)
    ]


def test_list_group_courses_by_teacher_returns_the_opening_date_of_each_group(connection, school):
    group_id = school.group()
    teacher_id = school.teacher(group_ids=[group_id])
    school.course(group_ids=[group_id], available_at=FUTURE_DATE)
    assert list_group_courses(connection, teacher_id)[0]["available_at"] == FUTURE_DATE


def test_list_group_courses_by_teacher_counts_the_steps_and_the_group_students(connection, school):
    group_id = school.group()
    teacher_id = school.teacher(group_ids=[group_id])
    school.student("a@epitech.eu", group_id=group_id)
    school.student("b@epitech.eu", group_id=group_id)
    school.student("other@epitech.eu", group_id=school.group("Promo B"))
    course_id = school.course(group_ids=[group_id])
    school.steps(course_id, ("lesson", "L1"), ("lesson", "L2"), ("quiz", "QCM"))
    school.lesson(course_id, "Rattrapage", kind="remedial", unlock_threshold=70)
    [row] = list_group_courses(connection, teacher_id)
    assert (row["lesson_count"], row["quiz_count"], row["student_count"]) == (2, 1, 2)


def test_list_group_courses_by_teacher_is_empty_for_a_teacher_without_group(connection, school):
    school.course(group_ids=[school.group()])
    assert list_group_courses(connection, school.teacher()) == []


def list_to_announce(connection):
    return [(row["group_id"], row["course_id"]) for row in connection.execute(load_query("courses/list_group_courses_to_announce"))]


def mark_announced(school, group_id, course_id):
    params = {"group_id": group_id, "course_id": course_id}
    return school.run("courses/update_group_course_opening_notified", params).rowcount


def test_list_group_courses_to_announce_lists_a_published_and_open_course(connection, school):
    group_id = school.group()
    course_id = school.course(group_ids=[group_id], available_at=PAST_DATE)
    assert list_to_announce(connection) == [(group_id, course_id)]


def test_list_group_courses_to_announce_never_lists_a_draft_or_a_future_course(connection, school):
    group_id = school.group()
    school.course("Brouillon", group_ids=[group_id], is_published=0)
    school.course("Futur", group_ids=[group_id], available_at=FUTURE_DATE)
    assert list_to_announce(connection) == []


def test_list_group_courses_to_announce_never_lists_an_already_announced_course(connection, school):
    group_id = school.group()
    course_id = school.course(group_ids=[group_id])
    assert mark_announced(school, group_id, course_id) == 1
    assert list_to_announce(connection) == []


def test_update_group_course_opening_notified_announces_only_once(school):
    group_id = school.group()
    course_id = school.course(group_ids=[group_id])
    mark_announced(school, group_id, course_id)
    assert mark_announced(school, group_id, course_id) == 0


def test_update_group_course_availability_resets_the_announcement_when_the_date_is_postponed(connection, school):
    group_id = school.group()
    course_id = school.course(group_ids=[group_id])
    mark_announced(school, group_id, course_id)
    set_availability(school, group_id, course_id, FUTURE_DATE)
    assert list_to_announce(connection) == []
    set_availability(school, group_id, course_id, PAST_DATE)
    assert list_to_announce(connection) == [(group_id, course_id)]


def test_update_group_course_availability_keeps_the_announcement_for_a_past_date(connection, school):
    group_id = school.group()
    course_id = school.course(group_ids=[group_id])
    mark_announced(school, group_id, course_id)
    set_availability(school, group_id, course_id, PAST_DATE)
    assert list_to_announce(connection) == []


def test_insert_course_copy_creates_a_draft_with_the_same_details(connection, school):
    course_id = school.course("Python", description="Les bases", category="PROGRAMMATION")
    copy_id = school.run("courses/insert_course_copy", {"id": course_id}).lastrowid
    copy = get_course(connection, copy_id)
    assert (copy["title"], copy["description"], copy["category"], copy["is_published"]) == (
        "Python (copie)", "Les bases", "PROGRAMMATION", 0
    )


def read_course(school, course_id):
    """Lit un cours complet avec les requêtes admin, sans identifiants, pour comparer un cours et sa copie."""
    lessons = school.run("lessons/list_lessons_by_course", {"course_id": course_id}).fetchall()
    quiz_content = []
    for quiz in school.run("qcm/list_quizzes_by_course", {"course_id": course_id}).fetchall():
        questions = school.run("qcm/list_questions_by_quiz", {"quiz_id": quiz["id"]}).fetchall()
        options = school.run("qcm/list_options_with_is_correct_by_quiz", {"quiz_id": quiz["id"]}).fetchall()
        quiz_content.append((
            quiz["position"], quiz["title"], quiz["pass_threshold"], quiz["is_retakable"],
            [(row["position"], row["text"], row["is_multiple"], row["lesson_title"]) for row in questions],
            [(row["position"], row["text"], row["is_correct"]) for row in options],
        ))
    steps = school.run("steps/list_course_steps_by_course", {"course_id": course_id}).fetchall()
    assets = school.run("assets/list_course_assets_by_course", {"course_id": course_id}).fetchall()
    return {
        "lessons": [(row["position"], row["title"], row["html_content"], row["kind"], row["unlock_threshold"]) for row in lessons],
        "quizzes": quiz_content,
        "steps": [(row["position"], row["step_type"], row["title"], row["unlock_threshold"]) for row in steps],
        "assets": [(row["kind"], row["file_name"], row["mime_type"], row["size_bytes"]) for row in assets],
    }


def copy_course_content(school, course_id, copy_id):
    """Copie leçons, QCM, questions, choix, blocs et fichiers d'un cours, comme le fera le Python (fichiers sous un nouveau nom)."""
    lesson_ids = {}
    for lesson in school.run("lessons/list_lessons_by_course", {"course_id": course_id}).fetchall():
        lesson_ids[lesson["id"]] = school.lesson(copy_id, lesson["title"], lesson["kind"], lesson["unlock_threshold"], lesson["html_content"])
    quiz_ids = {}
    for quiz in school.run("qcm/list_quizzes_by_course", {"course_id": course_id}).fetchall():
        quiz_ids[quiz["id"]] = school.quiz(copy_id, quiz["title"], quiz["pass_threshold"], quiz["is_retakable"])
        question_ids = {}
        for question in school.run("qcm/list_questions_by_quiz", {"quiz_id": quiz["id"]}).fetchall():
            params = {"quiz_id": quiz_ids[quiz["id"]], "position": question["position"], "text": question["text"],
                      "code_snippet": question["code_snippet"], "is_multiple": question["is_multiple"],
                      "lesson_id": lesson_ids.get(question["lesson_id"])}
            question_ids[question["id"]] = school.run("qcm/insert_question", params).lastrowid
        for option in school.run("qcm/list_options_with_is_correct_by_quiz", {"quiz_id": quiz["id"]}).fetchall():
            params = {"question_id": question_ids[option["question_id"]], "position": option["position"],
                      "text": option["text"], "is_correct": option["is_correct"]}
            school.run("qcm/insert_option", params)
    steps = school.run("steps/list_course_steps_by_course", {"course_id": course_id}).fetchall()
    for step in [row for row in steps if row["position"] is not None]:
        school.step(copy_id, step["position"], lesson_ids.get(step["lesson_id"]), quiz_ids.get(step["quiz_id"]))
    for asset in school.run("assets/list_course_assets_by_course", {"course_id": course_id}).fetchall():
        params = {"course_id": copy_id, "kind": asset["kind"], "file_name": asset["file_name"],
                  "stored_name": "copy-" + asset["stored_name"], "mime_type": asset["mime_type"], "size_bytes": asset["size_bytes"]}
        school.run("assets/insert_course_asset", params)


def test_a_complete_course_can_be_duplicated_with_the_queries(connection, school):
    course_id = school.course("Python", description="Les bases", category="PROGRAMMATION")
    first_lesson_id, first_quiz_id, _, final_quiz_id = school.steps(
        course_id, ("lesson", "Variables"), ("quiz", "QCM 1"), ("lesson", "Boucles"), ("quiz", "QCM final")
    )
    school.lesson(course_id, "Rattrapage", kind="remedial", unlock_threshold=70)
    school.lesson(course_id, "Bonus", kind="bonus", unlock_threshold=90)
    school.run("qcm/update_quiz_retakable", {"id": final_quiz_id, "is_retakable": 0})
    school.question(first_quiz_id, 1, {"x = 1": 1, "x == 1": 0}, lesson_id=first_lesson_id)
    school.question(final_quiz_id, 1, {"for": 1, "while": 1, "goto": 0}, is_multiple=1)
    school.run("assets/insert_course_asset", {"course_id": course_id, "kind": "image", "file_name": "schema.png",
                                              "stored_name": "a1b2c3", "mime_type": "image/png", "size_bytes": 2048})
    copy_id = school.run("courses/insert_course_copy", {"id": course_id}).lastrowid
    copy_course_content(school, course_id, copy_id)
    assert get_course(connection, copy_id)["is_published"] == 0
    assert read_course(school, copy_id) == read_course(school, course_id)
    copied_question = school.run("qcm/list_questions_by_quiz", {"quiz_id": school.run(
        "qcm/list_quizzes_by_course", {"course_id": copy_id}).fetchone()["id"]}).fetchone()
    assert school.run("lessons/get_lesson_by_id", {"id": copied_question["lesson_id"]}).fetchone()["course_id"] == copy_id


def get_student_course(connection, course_id, student_id):
    return connection.execute(load_query("courses/get_course_by_id_and_user"), {"id": course_id, "user_id": student_id}).fetchone()


def test_get_course_by_id_and_user_returns_an_accessible_course(connection, school):
    group_id = school.group()
    course_id = school.course("Python", group_ids=[group_id], description="Les bases")
    course = get_student_course(connection, course_id, school.student(group_id=group_id))
    assert (course["id"], course["title"], course["description"]) == (course_id, "Python", "Les bases")


def test_get_course_by_id_and_user_hides_a_course_of_another_group(connection, school):
    course_id = school.course(group_ids=[school.group("Promo A")])
    assert get_student_course(connection, course_id, school.student(group_id=school.group("Promo B"))) is None


def test_get_course_by_id_and_user_hides_a_draft_course(connection, school):
    group_id = school.group()
    course_id = school.course(group_ids=[group_id], is_published=0)
    assert get_student_course(connection, course_id, school.student(group_id=group_id)) is None


def test_get_course_by_id_and_user_hides_a_course_not_open_yet(connection, school):
    group_id = school.group()
    course_id = school.course(group_ids=[group_id], available_at=FUTURE_DATE)
    assert get_student_course(connection, course_id, school.student(group_id=group_id)) is None


def test_get_course_by_id_and_user_hides_a_course_from_a_teacher(connection, school):
    group_id = school.group()
    course_id = school.course(group_ids=[group_id])
    assert get_student_course(connection, course_id, school.teacher(group_ids=[group_id])) is None


def test_get_group_course_by_group_and_course_finds_only_that_assignment(connection, school):
    group_a, group_b = school.group("Promo A"), school.group("Promo B")
    course_id = school.course(group_ids=[group_a])
    query = load_query("courses/get_group_course_by_group_and_course")
    row = connection.execute(query, {"group_id": group_a, "course_id": course_id}).fetchone()
    assert (row["group_id"], row["course_id"]) == (group_a, course_id)
    assert connection.execute(query, {"group_id": group_b, "course_id": course_id}).fetchone() is None


@pytest.mark.parametrize(
    ("activity", "expected_started"), [(None, 0), ("lesson", 1), ("attempt", 1)]
)
def test_course_activity_is_defined_the_same_way_by_every_query(connection, school, activity, expected_started):
    # « commencé » = une leçon terminée ou une tentative de QCM : la lecture,
    # la liste et les deux insertions conditionnelles doivent être d'accord
    course_id = school.course(is_published=0)
    lesson_id = school.lesson(course_id)
    student_id = school.student()
    match activity:
        case "lesson":
            school.complete(student_id, lesson_id)
        case "attempt":
            school.start(student_id, school.quiz(course_id, "QCM tenté"))
        case None:
            pass
        case _:
            raise ValueError(activity)
    course = school.run("courses/get_course_with_student_activity_by_id", {"id": course_id}).fetchone()
    listed = {row["id"]: row["is_started"] for row in school.run("courses/list_courses", {})}
    lesson_copied = school.run(
        "lessons/insert_lesson_copy_unless_course_published_or_started",
        {"course_id": course_id, "title": "Copie", "html_content": "<p>c</p>"},
    ).rowcount
    quiz_added = school.run(
        "qcm/insert_quiz_unless_title_used_or_course_started",
        {"course_id": course_id, "title": "Nouveau QCM", "pass_threshold": 70, "is_retakable": 1},
    ).rowcount
    assert (course["is_started"], listed[course_id]) == (expected_started, expected_started)
    assert (lesson_copied, quiz_added) == (1 - expected_started, 1 - expected_started)
