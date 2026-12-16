"""Vérifie les requêtes SQL du domaine notifications sur une base temporaire."""

import sqlite3
from contextlib import closing

import pytest

from common.data_query import load_query
from common.database import get_connection

NOTIFICATION_LIMIT = 50


@pytest.fixture
def connection(tmp_path):
    with closing(get_connection(tmp_path / "test.db")) as connection:
        connection.executescript(load_query("schema/create_tables"))
        yield connection


def insert_group(connection, name="Promo A"):
    return connection.execute(load_query("groups/insert_group"), {"name": name}).lastrowid


def insert_user(connection, email, group_id=None, level=0):
    params = {
        "email": email,
        "first_name": "Test",
        "last_name": "User",
        "password_hash": "hash",
        "level": level,
        "group_id": group_id,
    }
    return connection.execute(load_query("users/insert_user"), params).lastrowid


def insert_course(connection, group_ids, is_published=1):
    params = {"title": "Python", "description": None, "category": None}
    course_id = connection.execute(load_query("courses/insert_course"), params).lastrowid
    connection.execute(load_query("courses/update_course_publication"), {"id": course_id, "is_published": is_published})
    for group_id in group_ids:
        params = {"group_id": group_id, "course_id": course_id, "available_at": None}
        connection.execute(load_query("courses/insert_group_course"), params)
    return course_id


def insert_notification(connection, user_id, notification_type="certificate", title="Titre"):
    params = {"user_id": user_id, "type": notification_type, "title": title, "message": None}
    return connection.execute(load_query("notifications/insert_notification"), params).lastrowid


def notify_group_of_new_course(connection, group_id, course_id):
    params = {"group_id": group_id, "course_id": course_id, "title": "Nouveau cours", "message": None}
    query = load_query("notifications/insert_new_course_notifications_by_group_and_course")
    return connection.execute(query, params).rowcount


def list_notifications(connection, user_id, limit=NOTIFICATION_LIMIT):
    params = {"user_id": user_id, "limit": limit}
    return connection.execute(load_query("notifications/list_notifications_by_user"), params).fetchall()


def count_unread(connection, user_id):
    return connection.execute(
        load_query("notifications/get_unread_notification_count_by_user"), {"user_id": user_id}
    ).fetchone()["unread_count"]


def mark_read(connection, notification_id, user_id):
    params = {"id": notification_id, "user_id": user_id}
    return connection.execute(load_query("notifications/update_notification_read"), params).rowcount


def set_created_at(connection, notification_id, created_at):
    connection.execute("UPDATE notifications SET created_at = ? WHERE id = ?", (created_at, notification_id))


@pytest.fixture
def user_id(connection):
    return insert_user(connection, "lucas@epitech.eu")


@pytest.fixture
def other_user_id(connection):
    return insert_user(connection, "emma@epitech.eu")


def test_insert_notification_creates_an_unread_dated_notification(connection, user_id):
    insert_notification(connection, user_id, "ticket_reply", "Réponse")
    [notification] = list_notifications(connection, user_id)
    assert (notification["type"], notification["title"], notification["is_read"]) == ("ticket_reply", "Réponse", 0)
    assert notification["created_at"] is not None


@pytest.mark.parametrize("notification_type", ["new_course", "schedule_change", "quiz_added", "quiz_passed", "ticket_reply", "certificate"])
def test_insert_notification_accepts_each_notification_type(connection, user_id, notification_type):
    insert_notification(connection, user_id, notification_type)
    assert list_notifications(connection, user_id)[0]["type"] == notification_type


@pytest.mark.parametrize("notification_type", ["unknown_type", "new_lesson"])
def test_insert_notification_refuses_an_unknown_type(connection, user_id, notification_type):
    with pytest.raises(sqlite3.IntegrityError):
        insert_notification(connection, user_id, notification_type)


def test_insert_new_course_notifications_by_group_and_course_notifies_every_student_of_the_group(connection):
    group_id = insert_group(connection, "Promo A")
    student_ids = [insert_user(connection, "a@epitech.eu", group_id), insert_user(connection, "b@epitech.eu", group_id)]
    notify_group_of_new_course(connection, group_id, insert_course(connection, [group_id]))
    for student_id in student_ids:
        [notification] = list_notifications(connection, student_id)
        assert (notification["type"], notification["title"]) == ("new_course", "Nouveau cours")


def test_insert_new_course_notifications_by_group_and_course_skips_another_group_that_already_has_the_course(connection):
    old_group_id = insert_group(connection, "Promo A")
    new_group_id = insert_group(connection, "Promo B")
    old_group_student_id = insert_user(connection, "a@epitech.eu", old_group_id)
    insert_user(connection, "b@epitech.eu", new_group_id)
    course_id = insert_course(connection, [old_group_id, new_group_id])
    notify_group_of_new_course(connection, new_group_id, course_id)
    assert list_notifications(connection, old_group_student_id) == []


def test_insert_new_course_notifications_by_group_and_course_does_nothing_for_a_group_without_the_course(connection):
    group_without_course_id = insert_group(connection, "Promo A")
    student_id = insert_user(connection, "a@epitech.eu", group_without_course_id)
    course_id = insert_course(connection, [insert_group(connection, "Promo B")])
    assert notify_group_of_new_course(connection, group_without_course_id, course_id) == 0
    assert list_notifications(connection, student_id) == []


def test_insert_new_course_notifications_by_group_and_course_skips_teachers_and_admins(connection):
    group_id = insert_group(connection, "Promo A")
    teacher_id = insert_user(connection, "teacher@epitech.eu", level=1)
    connection.execute(load_query("groups/insert_teacher_group"), {"user_id": teacher_id, "group_id": group_id})
    admin_id = insert_user(connection, "admin@epitech.eu", level=2)
    notify_group_of_new_course(connection, group_id, insert_course(connection, [group_id]))
    for staff_id in (teacher_id, admin_id):
        assert list_notifications(connection, staff_id) == []


def test_insert_new_course_notifications_by_group_and_course_does_nothing_for_a_draft_course(connection):
    group_id = insert_group(connection, "Promo A")
    student_id = insert_user(connection, "a@epitech.eu", group_id)
    draft_course_id = insert_course(connection, [group_id], is_published=0)
    assert notify_group_of_new_course(connection, group_id, draft_course_id) == 0
    assert list_notifications(connection, student_id) == []


def test_insert_new_course_notifications_by_group_and_course_returns_the_number_of_notifications(connection):
    group_id = insert_group(connection, "Promo A")
    for email in ("a@epitech.eu", "b@epitech.eu", "c@epitech.eu"):
        insert_user(connection, email, group_id)
    insert_user(connection, "other@epitech.eu", insert_group(connection, "Promo B"))
    assert notify_group_of_new_course(connection, group_id, insert_course(connection, [group_id])) == 3


def test_list_notifications_only_returns_the_user_notifications(connection, user_id, other_user_id):
    insert_notification(connection, other_user_id)
    assert list_notifications(connection, user_id) == []


def test_list_notifications_returns_the_newest_first(connection, user_id):
    older_id = insert_notification(connection, user_id, title="Ancienne")
    newer_id = insert_notification(connection, user_id, title="Récente")
    set_created_at(connection, older_id, "2026-10-20 10:00:00")
    set_created_at(connection, newer_id, "2026-10-26 10:00:00")
    assert [row["title"] for row in list_notifications(connection, user_id)] == ["Récente", "Ancienne"]


def test_list_notifications_stops_at_the_limit(connection, user_id):
    for i in range(5):
        insert_notification(connection, user_id, title=f"Notification {i}")
    assert len(list_notifications(connection, user_id, limit=3)) == 3


def test_unread_count_only_counts_unread_notifications_of_the_user(connection, user_id, other_user_id):
    read_id = insert_notification(connection, user_id)
    insert_notification(connection, user_id)
    insert_notification(connection, other_user_id)
    mark_read(connection, read_id, user_id)
    assert count_unread(connection, user_id) == 1


def test_update_notification_read_marks_the_user_notification(connection, user_id):
    notification_id = insert_notification(connection, user_id)
    assert mark_read(connection, notification_id, user_id) == 1
    assert list_notifications(connection, user_id)[0]["is_read"] == 1


def test_update_notification_read_leaves_another_user_notification_unread(connection, user_id, other_user_id):
    notification_id = insert_notification(connection, other_user_id)
    assert mark_read(connection, notification_id, user_id) == 0
    assert list_notifications(connection, other_user_id)[0]["is_read"] == 0


def test_update_notifications_read_by_user_marks_all_of_them(connection, user_id):
    insert_notification(connection, user_id)
    insert_notification(connection, user_id)
    connection.execute(load_query("notifications/update_notifications_read_by_user"), {"user_id": user_id})
    assert count_unread(connection, user_id) == 0


def test_update_notifications_read_by_user_leaves_other_users_unread(connection, user_id, other_user_id):
    insert_notification(connection, other_user_id)
    connection.execute(load_query("notifications/update_notifications_read_by_user"), {"user_id": user_id})
    assert count_unread(connection, other_user_id) == 1


FUTURE_DATE = "2999-01-01 00:00:00"
QUEUE_LIMIT = 10


def notify_schedule_change(school, group_id, course_id):
    params = {"group_id": group_id, "course_id": course_id, "title": "Nouvel horaire", "message": None}
    return school.run("notifications/insert_schedule_change_notifications_by_group_and_course", params).rowcount


def notify_quiz_added(school, course_id):
    params = {"course_id": course_id, "title": "Nouveau QCM", "message": None}
    return school.run("notifications/insert_quiz_added_notifications_by_course", params).rowcount


def list_unpushed(school, limit=QUEUE_LIMIT):
    return school.run("notifications/list_unpushed_notifications", {"limit": limit}).fetchall()


def mark_pushed(school, notification_id):
    return school.run("notifications/update_notification_pushed", {"id": notification_id}).rowcount


def notification_types(connection, user_id):
    return [row["type"] for row in list_notifications(connection, user_id)]


def test_insert_notification_refuses_the_old_new_lesson_type_among_others(connection, user_id):
    for refused_type in ("new_lesson", "lesson_added"):
        with pytest.raises(sqlite3.IntegrityError):
            insert_notification(connection, user_id, refused_type)


def test_insert_schedule_change_notifications_notifies_only_the_students_of_the_group(connection, school):
    group_id = school.group("Promo A")
    other_group_id = school.group("Promo B")
    student_id = school.student("a@epitech.eu", group_id=group_id)
    other_student_id = school.student("b@epitech.eu", group_id=other_group_id)
    teacher_id = school.teacher(group_ids=[group_id])
    course_id = school.course(group_ids=[group_id, other_group_id])
    assert notify_schedule_change(school, group_id, course_id) == 1
    assert notification_types(connection, student_id) == ["schedule_change"]
    assert notification_types(connection, other_student_id) == notification_types(connection, teacher_id) == []


def test_insert_schedule_change_notifications_does_nothing_for_a_draft_or_unassigned_course(connection, school):
    group_id = school.group()
    student_id = school.student(group_id=group_id)
    draft_course_id = school.course("Brouillon", group_ids=[group_id], is_published=0)
    unassigned_course_id = school.course("Autre")
    assert notify_schedule_change(school, group_id, draft_course_id) == 0
    assert notify_schedule_change(school, group_id, unassigned_course_id) == 0
    assert notification_types(connection, student_id) == []


def test_insert_quiz_added_notifications_reaches_only_the_students_who_see_the_course(connection, school):
    group_id = school.group("Promo A")
    later_group_id = school.group("Promo B")
    student_id = school.student("a@epitech.eu", group_id=group_id)
    later_student_id = school.student("b@epitech.eu", group_id=later_group_id)
    outsider_id = school.student("c@epitech.eu", group_id=school.group("Promo C"))
    course_id = school.course(group_ids=[group_id])
    school.give(later_group_id, course_id, FUTURE_DATE)
    assert notify_quiz_added(school, course_id) == 1
    assert notification_types(connection, student_id) == ["quiz_added"]
    assert notification_types(connection, later_student_id) == notification_types(connection, outsider_id) == []


def test_insert_quiz_added_notifications_does_nothing_for_a_draft_course(school):
    group_id = school.group()
    school.student(group_id=group_id)
    assert notify_quiz_added(school, school.course(group_ids=[group_id], is_published=0)) == 0


def test_list_unpushed_notifications_lists_the_oldest_first_with_the_recipient(connection, school):
    student_id = school.student("lucas@epitech.eu", first_name="Lucas")
    newer_id = insert_notification(connection, student_id, title="Récente")
    older_id = insert_notification(connection, student_id, title="Ancienne")
    set_created_at(connection, newer_id, "2026-10-26 10:00:00")
    set_created_at(connection, older_id, "2026-10-20 10:00:00")
    rows = list_unpushed(school)
    assert [(row["title"], row["email"], row["first_name"]) for row in rows] == [
        ("Ancienne", "lucas@epitech.eu", "Lucas"), ("Récente", "lucas@epitech.eu", "Lucas")
    ]


def test_list_unpushed_notifications_skips_pushed_notifications_and_stops_at_the_limit(connection, school, user_id):
    notification_ids = [insert_notification(connection, user_id, title=f"N{i}") for i in range(4)]
    mark_pushed(school, notification_ids[0])
    assert [row["title"] for row in list_unpushed(school, limit=2)] == ["N1", "N2"]


def test_update_notification_pushed_marks_once_and_refuses_a_second_push(connection, school, user_id):
    notification_id = insert_notification(connection, user_id)
    assert mark_pushed(school, notification_id) == 1
    assert mark_pushed(school, notification_id) == 0
    assert connection.execute("SELECT pushed_at FROM notifications WHERE id = ?", (notification_id,)).fetchone()[0] is not None
