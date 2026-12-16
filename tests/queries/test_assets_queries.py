"""Vérifie les requêtes SQL du dossier `queries/assets/` (fichiers des cours) sur une base temporaire."""

import sqlite3

import pytest

from common.data_query import load_query

FUTURE_DATE = "2999-01-01 00:00:00"


def insert_asset(school, course_id, file_name="schema.png", stored_name="a1b2c3", kind="image", size_bytes=2048):
    params = {"course_id": course_id, "kind": kind, "file_name": file_name, "stored_name": stored_name,
              "mime_type": "image/png", "size_bytes": size_bytes}
    return school.run("assets/insert_course_asset", params).lastrowid


def list_assets(connection, course_id):
    return connection.execute(load_query("assets/list_course_assets_by_course"), {"course_id": course_id}).fetchall()


def get_asset_for_student(connection, stored_name, user_id):
    params = {"stored_name": stored_name, "user_id": user_id}
    return connection.execute(load_query("assets/get_course_asset_by_stored_name_and_user"), params).fetchone()


@pytest.fixture
def group_id(school):
    return school.group()


@pytest.fixture
def student_id(school, group_id):
    return school.student(group_id=group_id)


def test_insert_course_asset_and_list_them_by_kind_then_name(connection, school):
    course_id = school.course()
    insert_asset(school, course_id, "b.png", "stored-1")
    insert_asset(school, course_id, "a.png", "stored-2")
    insert_asset(school, course_id, "cours.css", "stored-3", kind="stylesheet")
    rows = list_assets(connection, course_id)
    assert [(row["kind"], row["file_name"], row["stored_name"]) for row in rows] == [
        ("image", "a.png", "stored-2"), ("image", "b.png", "stored-1"), ("stylesheet", "cours.css", "stored-3")
    ]
    assert rows[0]["created_at"] is not None


def test_insert_course_asset_refuses_a_stored_name_already_used_even_in_another_course(school):
    insert_asset(school, school.course("Python"), stored_name="same")
    with pytest.raises(sqlite3.IntegrityError):
        insert_asset(school, school.course("Algo"), stored_name="same")


def test_insert_course_asset_refuses_the_same_file_name_twice_in_a_course(school):
    course_id = school.course()
    insert_asset(school, course_id, "schema.png", "stored-1")
    with pytest.raises(sqlite3.IntegrityError):
        insert_asset(school, course_id, "schema.png", "stored-2")


def test_insert_course_asset_accepts_the_same_file_name_in_two_courses(connection, school):
    insert_asset(school, school.course("Python"), "schema.png", "stored-1")
    other_course_id = school.course("Algo")
    insert_asset(school, other_course_id, "schema.png", "stored-2")
    assert len(list_assets(connection, other_course_id)) == 1


@pytest.mark.parametrize("kind, size_bytes", [("document", 10), ("image", -1)])
def test_insert_course_asset_refuses_an_unknown_kind_or_a_negative_size(school, kind, size_bytes):
    with pytest.raises(sqlite3.IntegrityError):
        insert_asset(school, school.course(), kind=kind, size_bytes=size_bytes)


def test_get_course_asset_by_stored_name_returns_the_asset_for_the_admin(connection, school):
    course_id = school.course(is_published=0)
    insert_asset(school, course_id, "schema.png", "a1b2c3")
    asset = connection.execute(load_query("assets/get_course_asset_by_stored_name"), {"stored_name": "a1b2c3"}).fetchone()
    assert (asset["course_id"], asset["file_name"], asset["mime_type"]) == (course_id, "schema.png", "image/png")


def test_get_course_asset_by_stored_name_and_user_returns_the_asset_of_an_accessible_course(connection, school, group_id, student_id):
    course_id = school.course(group_ids=[group_id])
    insert_asset(school, course_id, "schema.png", "a1b2c3")
    assert get_asset_for_student(connection, "a1b2c3", student_id)["course_id"] == course_id


@pytest.mark.parametrize("course_settings", [{"is_published": 0}, {"available_at": FUTURE_DATE}])
def test_get_course_asset_by_stored_name_and_user_refuses_a_draft_or_unopened_course(connection, school, group_id, student_id, course_settings):
    insert_asset(school, school.course(group_ids=[group_id], **course_settings), stored_name="a1b2c3")
    assert get_asset_for_student(connection, "a1b2c3", student_id) is None


def test_get_course_asset_by_stored_name_and_user_refuses_a_student_without_access(connection, school, group_id):
    insert_asset(school, school.course(group_ids=[group_id]), stored_name="a1b2c3")
    outsider_id = school.student("other@epitech.eu", group_id=school.group("Promo B"))
    teacher_id = school.teacher(group_ids=[group_id])
    assert get_asset_for_student(connection, "a1b2c3", outsider_id) is None
    assert get_asset_for_student(connection, "a1b2c3", teacher_id) is None


def test_get_course_asset_by_stored_name_and_user_returns_none_for_an_unknown_name(connection, school, group_id, student_id):
    school.course(group_ids=[group_id])
    assert get_asset_for_student(connection, "unknown", student_id) is None


def test_delete_course_asset_removes_only_that_asset(connection, school):
    course_id = school.course()
    removed_id = insert_asset(school, course_id, "a.png", "stored-1")
    insert_asset(school, course_id, "b.png", "stored-2")
    assert school.run("assets/delete_course_asset", {"id": removed_id}).rowcount == 1
    assert [row["file_name"] for row in list_assets(connection, course_id)] == ["b.png"]


def test_delete_course_assets_by_course_keeps_the_other_courses(connection, school):
    course_id = school.course("Python")
    other_course_id = school.course("Algo")
    insert_asset(school, course_id, "a.png", "stored-1")
    insert_asset(school, course_id, "b.png", "stored-2")
    insert_asset(school, other_course_id, "a.png", "stored-3")
    assert school.run("assets/delete_course_assets_by_course", {"course_id": course_id}).rowcount == 2
    assert list_assets(connection, course_id) == []
    assert len(list_assets(connection, other_course_id)) == 1


def get_asset_for_teacher(connection, stored_name, user_id):
    params = {"stored_name": stored_name, "user_id": user_id}
    return connection.execute(load_query("assets/get_course_asset_by_stored_name_and_teacher"), params).fetchone()


def test_get_course_asset_by_stored_name_and_teacher_returns_the_asset_of_a_course_of_his_groups(connection, school, group_id):
    # brouillon compris : le professeur prépare les cours de ses groupes
    course_id = school.course(group_ids=[group_id], is_published=0)
    insert_asset(school, course_id, stored_name="a1b2c3")
    teacher_id = school.teacher(group_ids=[school.group("Promo B"), group_id])
    assert get_asset_for_teacher(connection, "a1b2c3", teacher_id)["course_id"] == course_id


def test_get_course_asset_by_stored_name_and_teacher_refuses_a_course_of_other_groups(connection, school, group_id, student_id):
    insert_asset(school, school.course(group_ids=[group_id]), stored_name="a1b2c3")
    insert_asset(school, school.course("Sans groupe"), stored_name="d4e5f6")
    teacher_id = school.teacher(group_ids=[school.group("Promo B")])
    assert get_asset_for_teacher(connection, "a1b2c3", teacher_id) is None
    assert get_asset_for_teacher(connection, "d4e5f6", teacher_id) is None
    # un élève du groupe n'est pas un professeur du groupe
    assert get_asset_for_teacher(connection, "a1b2c3", student_id) is None
