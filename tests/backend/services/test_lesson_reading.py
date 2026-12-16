"""Vérifie la lecture et la validation des leçons (`services/lesson_reading.py`)."""

import sqlite3
import threading
from contextlib import closing

import pytest

from backend.services import lesson_reading
from backend.services.lesson_reading import (
    CURRENT_STATUS,
    DONE_STATUS,
    LOCKED_STATUS,
    LessonReadingError,
    LessonReadingProblem,
    complete_lesson,
    list_next_steps,
    load_course_journey,
    load_lesson_page,
)
from common.data_query import load_query
from common.database import get_connection


def media_url(stored_name):
    return f"/medias/cours/{stored_name}"


@pytest.fixture
def run_query(database_file):
    def run(query_name, parameters):
        with closing(get_connection(database_file)) as connection:
            with connection:
                cursor = connection.execute(load_query(query_name), parameters)
        return cursor.lastrowid

    return run


@pytest.fixture
def completions(database_file):
    def read():
        with closing(get_connection(database_file)) as connection:
            return [
                tuple(row)
                for row in connection.execute(
                    "SELECT user_id, lesson_id FROM lesson_completions "
                    "ORDER BY user_id, lesson_id"
                )
            ]

    return read


def build_course(run_query, group_id, title, steps, published=True):
    # steps : suite de ("lesson", titre, html) ou ("quiz", titre) ; retourne
    # le cours et les identifiants des blocs dans l'ordre
    course_id = run_query(
        "courses/insert_course",
        {"title": title, "description": f"À propos de {title}",
         "category": "WEB"},
    )
    run_query(
        "courses/update_course_publication",
        {"id": course_id, "is_published": int(published)},
    )
    run_query(
        "courses/insert_group_course",
        {"group_id": group_id, "course_id": course_id, "available_at": None},
    )
    block_ids = []
    for position, step in enumerate(steps, start=1):
        lesson_id = quiz_id = None
        if step[0] == "lesson":
            lesson_id = run_query(
                "lessons/insert_lesson",
                {"course_id": course_id, "title": step[1],
                 "html_content": step[2], "kind": "normal",
                 "unlock_threshold": None},
            )
        else:
            quiz_id = run_query(
                "qcm/insert_quiz",
                {"course_id": course_id, "title": step[1],
                 "pass_threshold": 70, "is_retakable": 1},
            )
        run_query(
            "steps/insert_course_step",
            {"course_id": course_id, "position": position,
             "lesson_id": lesson_id, "quiz_id": quiz_id},
        )
        block_ids.append(lesson_id or quiz_id)
    return course_id, block_ids


@pytest.fixture
def school(run_query, create_user):
    # « Web A » : deux élèves ; « Web B » : un élève. Cours A (Web A) : L1,
    # L2, QCM, L3 ; un brouillon et un cours de Web B, chacun d'une leçon ;
    # un cours sans leçon pour Web A.
    group_a = run_query("groups/insert_group", {"name": "Web A"})
    group_b = run_query("groups/insert_group", {"name": "Web B"})
    students = {}
    for name, group_id in (("ana", group_a), ("ben", group_a),
                           ("eve", group_b)):
        students[name] = create_user(email=f"{name}@epitech.eu")
        run_query(
            "users/update_user_group",
            {"id": students[name], "group_id": group_id},
        )
    course_a, blocks = build_course(
        run_query, group_a, "Cours A",
        [("lesson", "L1", "<p>Un</p>"), ("lesson", "L2", "<p>Deux</p>"),
         ("quiz", "QCM A"), ("lesson", "L3", "<p>Trois</p>")],
    )
    draft, draft_blocks = build_course(
        run_query, group_a, "Brouillon", [("lesson", "D1", "<p>D</p>")],
        published=False,
    )
    other, other_blocks = build_course(
        run_query, group_b, "Cours B", [("lesson", "B1", "<p>B</p>")]
    )
    empty, _ = build_course(run_query, group_a, "Cours vide", [])
    return {
        **students,
        "course_a": course_a,
        "l1": blocks[0],
        "l2": blocks[1],
        "quiz": blocks[2],
        "l3": blocks[3],
        "draft": draft,
        "draft_lesson": draft_blocks[0],
        "other": other,
        "other_lesson": other_blocks[0],
        "empty": empty,
    }


def submit_attempt(database_file, run_query, user_id, quiz_id, score):
    # tentative soumise avec ce score (réussie à partir de 70 %)
    attempt_id = run_query(
        "qcm/insert_attempt", {"user_id": user_id, "quiz_id": quiz_id}
    )
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                "UPDATE attempts SET submitted_at = CURRENT_TIMESTAMP, "
                "score_percent = ?, passed = ?, "
                "pass_threshold_at_submission = 70 WHERE id = ?",
                (score, int(score >= 70), attempt_id),
            )


def statuses(journey):
    return [(step.title, step.status) for step in journey.steps]


def test_journey_lists_the_blocks_in_order_with_their_status(app, school):
    with app.app_context():
        journey = load_course_journey(school["ana"], school["course_a"])

    assert journey.course["title"] == "Cours A"
    assert statuses(journey) == [
        ("L1", CURRENT_STATUS),
        ("L2", LOCKED_STATUS),
        ("QCM A", LOCKED_STATUS),
        ("L3", LOCKED_STATUS),
    ]
    assert journey.next_step.lesson_id == school["l1"]
    assert journey.progress["progress_percent"] == 0


@pytest.mark.parametrize("course_key", ["draft", "other"])
def test_journey_of_a_draft_or_another_group_is_not_found(
    app, school, course_key
):
    with app.app_context(), pytest.raises(LessonReadingError) as refusal:
        load_course_journey(school["ana"], school[course_key])
    assert refusal.value.problem is LessonReadingProblem.NOT_FOUND


def test_journey_of_a_course_not_yet_open_is_not_found(
    app, school, database_file
):
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                "UPDATE group_courses SET available_at = '2999-01-01'"
                " WHERE course_id = ?",
                (school["course_a"],),
            )
    with app.app_context(), pytest.raises(LessonReadingError):
        load_course_journey(school["ana"], school["course_a"])


def test_course_without_lesson_has_no_step_and_no_progress(app, school):
    with app.app_context():
        journey = load_course_journey(school["ana"], school["empty"])

    assert journey.steps == ()
    assert journey.next_step is None
    assert (
        journey.progress["progress_percent"],
        journey.progress["is_completed"],
    ) == (0, 0)


def test_completing_a_lesson_opens_the_next_block_only(
    app, school, completions
):
    with app.app_context():
        assert complete_lesson(school["ana"], school["l1"]) is True
        journey = load_course_journey(school["ana"], school["course_a"])

    assert completions() == [(school["ana"], school["l1"])]
    assert statuses(journey)[:3] == [
        ("L1", DONE_STATUS),
        ("L2", CURRENT_STATUS),
        ("QCM A", LOCKED_STATUS),
    ]
    assert journey.progress["progress_percent"] == 25


def test_a_second_validation_creates_no_duplicate(app, school, completions):
    with app.app_context():
        first = complete_lesson(school["ana"], school["l1"])
        second = complete_lesson(school["ana"], school["l1"])

    assert (first, second) == (True, False)
    assert completions() == [(school["ana"], school["l1"])]


def test_simultaneous_validations_create_a_single_row(
    app, school, completions
):
    outcomes, errors = [], []
    barrier = threading.Barrier(8)

    def validate():
        with app.app_context():
            barrier.wait()
            try:
                outcomes.append(complete_lesson(school["ana"], school["l1"]))
            except LessonReadingError as err:
                errors.append(err)

    threads = [threading.Thread(target=validate) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert sorted(outcomes) == [False] * 7 + [True]
    assert completions() == [(school["ana"], school["l1"])]


@pytest.mark.parametrize(
    "lesson_key", ["l2", "l3", "draft_lesson", "other_lesson"]
)
def test_a_closed_lesson_can_be_neither_read_nor_completed(
    app, school, completions, lesson_key
):
    # L2 et L3 verrouillées, leçon d'un brouillon, leçon d'un autre groupe
    with app.app_context():
        with pytest.raises(LessonReadingError) as read_refusal:
            load_lesson_page(school["ana"], school[lesson_key], media_url)
        with pytest.raises(LessonReadingError) as completion_refusal:
            complete_lesson(school["ana"], school[lesson_key])

    assert read_refusal.value.problem is LessonReadingProblem.NOT_FOUND
    assert completion_refusal.value.problem is LessonReadingProblem.NOT_FOUND
    assert completions() == []


def test_unknown_lesson_is_not_found(app, school):
    with app.app_context(), pytest.raises(LessonReadingError) as refusal:
        complete_lesson(school["ana"], 987654)
    assert refusal.value.problem is LessonReadingProblem.NOT_FOUND


def test_progress_of_each_student_is_independent(app, school, completions):
    with app.app_context():
        complete_lesson(school["ana"], school["l1"])
        complete_lesson(school["ana"], school["l2"])
        ana = load_course_journey(school["ana"], school["course_a"])
        ben = load_course_journey(school["ben"], school["course_a"])
        with pytest.raises(LessonReadingError):
            complete_lesson(school["ben"], school["l2"])

    assert ana.progress["completed_lesson_count"] == 2
    assert ben.progress["completed_lesson_count"] == 0
    assert statuses(ben)[1] == ("L2", LOCKED_STATUS)
    assert all(user_id == school["ana"] for user_id, _ in completions())


def test_the_quiz_opens_once_the_previous_lessons_are_completed(
    app, school, run_query
):
    with app.app_context():
        complete_lesson(school["ana"], school["l1"])
        before = load_course_journey(school["ana"], school["course_a"])
        complete_lesson(school["ana"], school["l2"])
        after = load_course_journey(school["ana"], school["course_a"])
        with pytest.raises(LessonReadingError):
            complete_lesson(school["ana"], school["l3"])

    assert before.steps[2].status == LOCKED_STATUS
    assert after.steps[2].status == CURRENT_STATUS
    assert after.next_step.quiz_id == school["quiz"]


def test_lesson_after_a_quiz_opens_only_when_the_quiz_is_passed(
    app, school, run_query, database_file
):
    with app.app_context():
        complete_lesson(school["ana"], school["l1"])
        complete_lesson(school["ana"], school["l2"])
        submit_attempt(
            database_file, run_query, school["ana"], school["quiz"], 40
        )
        with pytest.raises(LessonReadingError):
            complete_lesson(school["ana"], school["l3"])
        submit_attempt(
            database_file, run_query, school["ana"], school["quiz"], 100
        )
        assert complete_lesson(school["ana"], school["l3"]) is True
        journey = load_course_journey(school["ana"], school["course_a"])

    assert [step.status for step in journey.steps] == [DONE_STATUS] * 4
    assert journey.next_step is None
    assert (
        journey.progress["progress_percent"],
        journey.progress["is_completed"],
    ) == (100, 1)


def test_lesson_page_gives_its_neighbours_in_the_journey(app, school):
    with app.app_context():
        complete_lesson(school["ana"], school["l1"])
        page = load_lesson_page(school["ana"], school["l2"], media_url)

    assert page.lesson["title"] == "L2"
    assert page.step.status == CURRENT_STATUS
    assert page.previous_step.lesson_id == school["l1"]
    assert page.following_step.quiz_id == school["quiz"]
    assert page.following_step.status == LOCKED_STATUS


def test_lesson_page_journey_carries_the_next_step_like_the_course_page(
    app, school
):
    # Le sommaire d'une leçon (lecon.html) met en évidence la prochaine étape
    # recommandée, comme le programme du cours (cours.html) : la lecture
    # d'une leçon déjà validée doit quand même pointer vers L2, pas vers
    # elle-même, et correspondre à ce que donne load_course_journey.
    with app.app_context():
        complete_lesson(school["ana"], school["l1"])
        page = load_lesson_page(school["ana"], school["l1"], media_url)
        journey = load_course_journey(school["ana"], school["course_a"])

    assert page.journey.next_step is not None
    assert page.journey.next_step.lesson_id == school["l2"]
    assert (
        page.journey.next_step.lesson_id,
        page.journey.next_step.quiz_id,
    ) == (journey.next_step.lesson_id, journey.next_step.quiz_id)


def test_lesson_html_is_sanitized_and_media_point_to_the_media_route(
    app, run_query, create_user
):
    group_id = run_query("groups/insert_group", {"name": "Web M"})
    student = create_user(email="media@epitech.eu")
    run_query("users/update_user_group", {"id": student, "group_id": group_id})
    course_id, blocks = build_course(
        run_query, group_id, "Médias",
        [("lesson", "Avec médias",
          '<p onclick="x()">Texte</p><script>alert(1)</script>'
          '<img src="schema.png" alt="Schéma"><video src="demo.mp4"></video>'
          '<img src="absent.png">')],
    )
    for kind, file_name, mime in (("image", "schema.png", "image/png"),
                                  ("video", "demo.mp4", "video/mp4")):
        run_query(
            "assets/insert_course_asset",
            {"course_id": course_id, "kind": kind, "file_name": file_name,
             "stored_name": f"stocke-{file_name}", "mime_type": mime,
             "size_bytes": 10},
        )
    with app.app_context():
        page = load_lesson_page(student, blocks[0], media_url)

    assert "script" not in page.html and "onclick" not in page.html
    assert 'src="/medias/cours/stocke-schema.png"' in page.html
    assert 'src="/medias/cours/stocke-demo.mp4"' in page.html
    assert "absent.png" not in page.html


def test_storage_error_is_reported_and_nothing_is_written(
    app, school, completions, monkeypatch
):
    def refuse(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(lesson_reading, "_insert_completion", refuse)
    with app.app_context(), pytest.raises(LessonReadingError) as refusal:
        complete_lesson(school["ana"], school["l1"])

    assert refusal.value.problem is LessonReadingProblem.STORAGE
    assert completions() == []


def test_next_steps_follow_the_journey_of_each_course(app, school):
    with app.app_context():
        before = list_next_steps(school["ana"])
        complete_lesson(school["ana"], school["l1"])
        complete_lesson(school["ana"], school["l2"])
        after = list_next_steps(school["ana"])
        journey = load_course_journey(school["ana"], school["course_a"])
        other_student = list_next_steps(school["ben"])

    # le brouillon, le cours d'un autre groupe et le cours vide n'ont pas
    # d'étape ; la page du cours suit la même règle que le tableau de bord
    assert set(before) == {school["course_a"]}
    assert (before[school["course_a"]].step_type,
            before[school["course_a"]].lesson_id) == ("lesson", school["l1"])
    assert (after[school["course_a"]].step_type,
            after[school["course_a"]].quiz_id) == ("quiz", school["quiz"])
    assert journey.next_step.quiz_id == school["quiz"]
    assert other_student[school["course_a"]].lesson_id == school["l1"]


def test_course_whose_blocks_are_all_done_has_no_next_step(
    app, school, run_query, database_file
):
    with app.app_context():
        for lesson_key in ("l1", "l2"):
            complete_lesson(school["ana"], school[lesson_key])
        submit_attempt(
            database_file, run_query, school["ana"], school["quiz"], 100
        )
        complete_lesson(school["ana"], school["l3"])
        next_steps = list_next_steps(school["ana"])
        journey = load_course_journey(school["ana"], school["course_a"])

    assert school["course_a"] not in next_steps
    assert journey.next_step is None


def test_next_step_names_the_kind_of_a_special_lesson(
    app, run_query, create_user, database_file
):
    # un bloc n'a pas de genre ; une fois le cours fini à 100 %, la prochaine étape est la leçon bonus
    group_id = run_query("groups/insert_group", {"name": "Web B"})
    student = create_user(email="bonus@epitech.eu")
    run_query("users/update_user_group", {"id": student, "group_id": group_id})
    course_id, blocks = build_course(
        run_query, group_id, "Bonus",
        [("lesson", "L1", "<p>Un</p>"), ("quiz", "QCM final")],
    )
    bonus = run_query(
        "lessons/insert_lesson",
        {"course_id": course_id, "title": "Aller plus loin", "html_content": "<p>B</p>",
         "kind": "bonus", "unlock_threshold": 100},
    )
    with app.app_context():
        first = list_next_steps(student)[course_id]
        complete_lesson(student, blocks[0])
        submit_attempt(database_file, run_query, student, blocks[1], 100)
        last = list_next_steps(student)[course_id]

    assert (first.lesson_id, first.lesson_kind) == (blocks[0], None)
    assert (last.lesson_id, last.lesson_kind) == (bonus, "bonus")


def test_special_lesson_is_readable_once_unlocked_and_not_counted(
    app, run_query, create_user, completions, database_file
):
    # cours : L1 puis QCM final ; rattrapage débloqué sous 70 % au QCM final
    group_id = run_query("groups/insert_group", {"name": "Web R"})
    student = create_user(email="rattrapage@epitech.eu")
    run_query("users/update_user_group", {"id": student, "group_id": group_id})
    course_id, blocks = build_course(
        run_query, group_id, "Rattrapage",
        [("lesson", "L1", "<p>Un</p>"), ("quiz", "QCM final")],
    )
    remedial = run_query(
        "lessons/insert_lesson",
        {"course_id": course_id, "title": "Revoir", "html_content": "<p>R</p>",
         "kind": "remedial", "unlock_threshold": 70},
    )
    with app.app_context():
        with pytest.raises(LessonReadingError):
            load_lesson_page(student, remedial, media_url)
        complete_lesson(student, blocks[0])
        submit_attempt(database_file, run_query, student, blocks[1], 40)
        page = load_lesson_page(student, remedial, media_url)
        remedial_next = list_next_steps(student)[course_id]
        assert complete_lesson(student, remedial) is True
        journey = load_course_journey(student, course_id)

    assert page.step.position is None
    assert page.previous_step.quiz_id == blocks[1]
    # QCM final échoué et repassable : il reste la prochaine étape, avant
    # la leçon de rattrapage débloquée
    assert remedial_next.quiz_id == blocks[1]
    assert journey.steps[-1].status == DONE_STATUS
    assert journey.progress["progress_percent"] == 50
    assert (student, remedial) in completions()
