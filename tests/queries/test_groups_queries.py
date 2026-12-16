"""Vérifie les requêtes SQL du domaine groups sur une base temporaire."""

import sqlite3
from contextlib import closing

import pytest

from common.data_query import load_query
from common.database import get_connection


@pytest.fixture
def connection(tmp_path):
    with closing(get_connection(tmp_path / "test.db")) as connection:
        connection.executescript(load_query("schema/create_tables"))
        yield connection


def insert_group(connection, name):
    return connection.execute(load_query("groups/insert_group"), {"name": name}).lastrowid


def insert_user(connection, email, last_name, level=0, group_id=None):
    params = {
        "email": email,
        "first_name": "Test",
        "last_name": last_name,
        "password_hash": "hash",
        "level": level,
        "group_id": group_id,
    }
    return connection.execute(load_query("users/insert_user"), params).lastrowid


def test_insert_group_rejects_duplicate_name(connection):
    insert_group(connection, "Promo A")
    with pytest.raises(sqlite3.IntegrityError):
        insert_group(connection, "Promo A")


def test_get_group_by_id_and_get_group_by_name(connection):
    group_id = insert_group(connection, "Promo A")
    by_id = connection.execute(load_query("groups/get_group_by_id"), {"id": group_id}).fetchone()
    by_name = connection.execute(load_query("groups/get_group_by_name"), {"name": "Promo A"}).fetchone()
    assert by_id["name"] == "Promo A"
    assert by_name["id"] == group_id


def test_get_unknown_group_returns_none(connection):
    assert connection.execute(load_query("groups/get_group_by_id"), {"id": 999}).fetchone() is None
    assert connection.execute(load_query("groups/get_group_by_name"), {"name": "Nope"}).fetchone() is None


def test_list_groups_counts_students_and_keeps_empty_groups(connection):
    group_a = insert_group(connection, "Promo A")
    insert_group(connection, "Promo B")
    insert_user(connection, "a@epitech.eu", "Aubert", group_id=group_a)
    insert_user(connection, "b@epitech.eu", "Bernard", group_id=group_a)
    rows = connection.execute(load_query("groups/list_groups")).fetchall()
    assert [(row["name"], row["student_count"]) for row in rows] == [("Promo A", 2), ("Promo B", 0)]


def test_list_students_by_group_only_returns_the_group_students_sorted(connection):
    group_a = insert_group(connection, "Promo A")
    group_b = insert_group(connection, "Promo B")
    insert_user(connection, "z@epitech.eu", "Zola", group_id=group_a)
    insert_user(connection, "a@epitech.eu", "Aubert", group_id=group_a)
    insert_user(connection, "b@epitech.eu", "Bernard", group_id=group_b)
    rows = connection.execute(load_query("groups/list_students_by_group"), {"group_id": group_a}).fetchall()
    assert [row["last_name"] for row in rows] == ["Aubert", "Zola"]


def test_insert_teacher_group_and_list_groups_by_teacher(connection):
    group_a = insert_group(connection, "Promo A")
    group_b = insert_group(connection, "Promo B")
    insert_group(connection, "Promo C")
    teacher_id = insert_user(connection, "prof@epitech.eu", "Prof", level=1)
    connection.execute(load_query("groups/insert_teacher_group"), {"user_id": teacher_id, "group_id": group_b})
    connection.execute(load_query("groups/insert_teacher_group"), {"user_id": teacher_id, "group_id": group_a})
    rows = connection.execute(load_query("groups/list_groups_by_teacher"), {"user_id": teacher_id}).fetchall()
    assert [row["name"] for row in rows] == ["Promo A", "Promo B"]


def test_list_groups_with_student_count_by_teacher_counts_the_students_even_without_course(connection):
    group_a = insert_group(connection, "Promo A")
    group_b = insert_group(connection, "Promo B")
    group_c = insert_group(connection, "Promo C")
    insert_user(connection, "a1@epitech.eu", "Aubert", group_id=group_a)
    insert_user(connection, "a2@epitech.eu", "Adam", group_id=group_a)
    insert_user(connection, "c1@epitech.eu", "Claire", group_id=group_c)
    teacher_id = insert_user(connection, "prof@epitech.eu", "Prof", level=1)
    for group_id in (group_b, group_a):
        connection.execute(load_query("groups/insert_teacher_group"), {"user_id": teacher_id, "group_id": group_id})
    rows = connection.execute(
        load_query("groups/list_groups_with_student_count_by_teacher"), {"user_id": teacher_id}
    ).fetchall()
    # Promo B n'a aucun élève (ligne conservée) et Promo C, sans lien avec le professeur, n'est pas listée
    assert [(row["name"], row["student_count"]) for row in rows] == [("Promo A", 2), ("Promo B", 0)]


def test_insert_teacher_group_twice_is_refused(connection):
    group_id = insert_group(connection, "Promo A")
    teacher_id = insert_user(connection, "prof@epitech.eu", "Prof", level=1)
    params = {"user_id": teacher_id, "group_id": group_id}
    connection.execute(load_query("groups/insert_teacher_group"), params)
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(load_query("groups/insert_teacher_group"), params)

def test_insert_teacher_group_ignores_non_teachers(connection):
    group_id = insert_group(connection, "Promo A")
    student_id = insert_user(connection, "e@epitech.eu", "Eleve", level=0)
    admin_id = insert_user(connection, "admin@epitech.eu", "Admin", level=2)
    for user_id in (student_id, admin_id):
        cursor = connection.execute(
            load_query("groups/insert_teacher_group"), {"user_id": user_id, "group_id": group_id}
        )
        assert cursor.rowcount == 0
    assert connection.execute("SELECT COUNT(*) FROM teacher_groups").fetchone()[0] == 0


def test_delete_teacher_group_removes_only_that_link(connection):
    group_a = insert_group(connection, "Promo A")
    group_b = insert_group(connection, "Promo B")
    teacher_id = insert_user(connection, "teacher@epitech.eu", "Prof", level=1)
    for group_id in (group_a, group_b):
        connection.execute(load_query("groups/insert_teacher_group"), {"user_id": teacher_id, "group_id": group_id})
    connection.execute(load_query("groups/delete_teacher_group"), {"user_id": teacher_id, "group_id": group_a})
    rows = connection.execute(load_query("groups/list_groups_by_teacher"), {"user_id": teacher_id}).fetchall()
    assert [row["name"] for row in rows] == ["Promo B"]


def test_delete_teacher_group_does_nothing_for_an_unknown_link(connection):
    teacher_id = insert_user(connection, "teacher@epitech.eu", "Prof", level=1)
    params = {"user_id": teacher_id, "group_id": insert_group(connection, "Promo A")}
    assert connection.execute(load_query("groups/delete_teacher_group"), params).rowcount == 0


def test_list_students_by_group_returns_public_id(connection):
    group_id = insert_group(connection, "Promo A")
    student_id = insert_user(connection, "a@epitech.eu", "Aubert", group_id=group_id)
    [row] = connection.execute(load_query("groups/list_students_by_group"), {"group_id": group_id}).fetchall()
    expected_public_id = connection.execute("SELECT public_id FROM users WHERE id = ?", (student_id,)).fetchone()[0]
    assert row["public_id"] == expected_public_id


def run(connection, query_name, params):
    return connection.execute(load_query(query_name), params)


def test_list_teacher_groups_gives_public_ids_and_names_only(connection):
    group_id = insert_group(connection, "Promo A")
    teacher_id = insert_user(connection, "prof@epitech.eu", "Prof", level=1)
    run(connection, "groups/insert_teacher_group", {"user_id": teacher_id, "group_id": group_id})
    [row] = run(connection, "groups/list_teacher_groups", {}).fetchall()
    public_id = run(connection, "users/get_user_by_id", {"id": teacher_id}).fetchone()["public_id"]
    assert (row["teacher_public_id"], row["last_name"], row["group_id"], row["group_name"]) == (public_id, "Prof", group_id, "Promo A")
    assert "user_id" not in row.keys() and "id" not in row.keys()


def test_get_teacher_group_by_teacher_and_group_finds_only_that_pair(connection):
    group_a, group_b = insert_group(connection, "Promo A"), insert_group(connection, "Promo B")
    teacher_id = insert_user(connection, "prof@epitech.eu", "Prof", level=1)
    run(connection, "groups/insert_teacher_group", {"user_id": teacher_id, "group_id": group_a})
    query = "groups/get_teacher_group_by_teacher_and_group"
    assert run(connection, query, {"user_id": teacher_id, "group_id": group_a}).fetchone() is not None
    assert run(connection, query, {"user_id": teacher_id, "group_id": group_b}).fetchone() is None


def test_group_deletion_queries_never_detach_students(connection):
    group_a, group_b = insert_group(connection, "Promo A"), insert_group(connection, "Promo B")
    student_a = insert_user(connection, "a@epitech.eu", "A", group_id=group_a)
    student_b = insert_user(connection, "b@epitech.eu", "B", group_id=group_b)
    teacher_id = insert_user(connection, "prof@epitech.eu", "Prof", level=1)
    course_id = run(connection, "courses/insert_course", {"title": "Python", "description": None, "category": None}).lastrowid
    for group_id in (group_a, group_b):
        run(connection, "groups/insert_teacher_group", {"user_id": teacher_id, "group_id": group_id})
        run(connection, "courses/insert_group_course", {"group_id": group_id, "course_id": course_id, "available_at": None})
    # tant qu'un élève est dans le groupe, ses professeurs restent et la base refuse sa suppression
    assert run(connection, "groups/delete_teacher_groups_by_group_without_students", {"group_id": group_a}).rowcount == 0
    group = run(connection, "groups/get_group_with_student_count_by_id", {"id": group_a}).fetchone()
    assert (group["name"], group["student_count"]) == ("Promo A", 1)
    with pytest.raises(sqlite3.IntegrityError):
        run(connection, "groups/delete_group", {"id": group_a})
    # l'élève changé de groupe, le groupe vide perd ses professeurs et ses cours, puis disparaît
    run(connection, "users/update_user_group", {"id": student_a, "group_id": group_b})
    assert run(connection, "groups/delete_teacher_groups_by_group_without_students", {"group_id": group_a}).rowcount == 1
    run(connection, "courses/delete_group_courses_by_group", {"group_id": group_a})
    assert run(connection, "groups/delete_group", {"id": group_a}).rowcount == 1
    assert run(connection, "groups/get_group_with_student_count_by_id", {"id": group_a}).fetchone() is None
    groups_of = {row[0]: row[1] for row in connection.execute("SELECT id, group_id FROM users")}
    assert (groups_of[student_a], groups_of[student_b]) == (group_b, group_b)
    assert [tuple(row) for row in connection.execute("SELECT group_id FROM teacher_groups")] == [(group_b,)]
    assert [tuple(row) for row in connection.execute("SELECT group_id FROM group_courses")] == [(group_b,)]
