"""Vérifie les actions de l'administrateur (`services/administration.py`)."""

import threading
import time
from contextlib import closing

import pytest

from backend.security import UserLevel
from backend.services import administration
from backend.services.administration import (
    AdminActionError,
    AdminOutcome,
    TicketListState,
    archive_ticket,
    restore_ticket,
    assign_course_to_group,
    assign_teacher_to_group,
    count_admin_tickets,
    create_group,
    delete_group,
    list_admin_tickets,
    list_teacher_assignments,
    parse_identifier,
    parse_ticket_list_state,
    remove_teacher_from_group,
    reply_to_ticket,
    resolve_ticket,
    set_course_publication,
    update_course_details,
    update_group_course_schedule,
)
from common.data_query import load_query
from common.database import get_connection

# le temps laissé à la suppression pour démarrer et buter sur le verrou
LOCK_HOLD_SECONDS = 0.5


@pytest.fixture
def school(database_file, create_user):
    # un groupe, un cours en brouillon, un professeur, un élève et son ticket
    student_id = create_user(email="eleve@epitech.eu")
    teacher_id = create_user(email="prof@epitech.eu", level=UserLevel.TEACHER)
    admin_id = create_user(email="admin@epitech.eu", level=UserLevel.ADMIN)
    with closing(get_connection(database_file)) as connection:
        with connection:

            def run(name, values):
                return connection.execute(load_query(name), values)

            group_id = run("groups/insert_group", {"name": "Web A"}).lastrowid
            course_id = run(
                "courses/insert_course",
                {"title": "Python", "description": None, "category": None},
            ).lastrowid
            ticket_id = run(
                "tickets/insert_ticket",
                {"user_id": student_id, "subject": "Aide", "category": None},
            ).lastrowid
            public_ids = {
                row["id"]: row["public_id"]
                for row in connection.execute(
                    "SELECT id, public_id FROM users"
                )
            }
    return {
        "group": group_id,
        "course": course_id,
        "ticket": ticket_id,
        "student": student_id,
        "admin": admin_id,
        "teacher": teacher_id,
        "teacher_public_id": public_ids[teacher_id],
        "student_public_id": public_ids[student_id],
    }


@pytest.fixture
def act(app):
    def call(function, *args):
        with app.app_context():
            return function(*args)

    return call


def rows(database_file, sql):
    with closing(get_connection(database_file)) as connection:
        return [tuple(row) for row in connection.execute(sql)]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("12", 12),
        ("0", 0),
        ("9" * 18, int("9" * 18)),
        ("9" * 19, None),
        ("-1", None),
        ("+1", None),
        (" 1", None),
        ("1.5", None),
        ("١٢", None),
        ("²", None),
        ("", None),
        (None, None),
    ],
)
def test_parse_identifier_accepts_only_short_ascii_digits(value, expected):
    assert parse_identifier(value) == expected


def test_schedule_update_converts_paris_time_and_notifies_published_course(
    app, school, act, database_file
):
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                load_query("courses/insert_group_course"),
                {
                    "group_id": school["group"],
                    "course_id": school["course"],
                    "available_at": None,
                },
            )
            connection.execute(
                "UPDATE users SET group_id = ? WHERE id = ?",
                (school["group"], school["student"]),
            )
    assert act(set_course_publication, school["course"], True) is (
        AdminOutcome.PUBLISHED
    )

    outcome = act(
        update_group_course_schedule,
        str(school["group"]),
        str(school["course"]),
        "2030-01-02T03:04",
    )

    assert outcome is AdminOutcome.DONE
    # 03:04 à Paris en hiver (UTC+1) = 02:04 UTC
    assert rows(
        database_file,
        "SELECT available_at FROM group_courses",
    ) == [("2030-01-02 02:04:00",)]
    notifications = rows(
        database_file,
        "SELECT user_id, type FROM notifications WHERE type = 'schedule_change'",
    )
    assert notifications == [(school["student"], "schedule_change")]

    assert act(
        update_group_course_schedule,
        str(school["group"]),
        str(school["course"]),
        "2030-01-02T03:04",
    ) is AdminOutcome.DONE
    assert rows(
        database_file,
        "SELECT COUNT(*) FROM notifications WHERE type = 'schedule_change'",
    ) == [(1,)]


@pytest.mark.parametrize(
    "available_at",
    ["2030-13-02T03:04", "2030-01-02 03:04", "demain"],
)
def test_invalid_schedule_is_rejected_without_writing(
    app, school, act, database_file, available_at
):
    with closing(get_connection(database_file)) as connection:
        with connection:
            connection.execute(
                load_query("courses/insert_group_course"),
                {
                    "group_id": school["group"],
                    "course_id": school["course"],
                    "available_at": None,
                },
            )

    assert act(
        update_group_course_schedule,
        str(school["group"]),
        str(school["course"]),
        available_at,
    ) is AdminOutcome.INVALID
    assert rows(
        database_file,
        "SELECT available_at FROM group_courses",
    ) == [(None,)]


def test_schedule_update_rejects_an_unassigned_course(app, school, act):
    assert act(
        update_group_course_schedule,
        str(school["group"]),
        str(school["course"]),
        "",
    ) is AdminOutcome.NOT_FOUND


def test_course_details_are_trimmed_and_empty_fields_become_null(
    act, school, database_file
):
    outcome = act(
        update_course_details, school["course"], "  Python 2 ", "", "  "
    )

    assert outcome is AdminOutcome.DONE
    assert rows(
        database_file, "SELECT title, category, description FROM courses"
    ) == [("Python 2", None, None)]


def test_update_of_an_unknown_course_is_not_found(act, school):
    assert act(update_course_details, 999, "T", "", "") is (
        AdminOutcome.NOT_FOUND
    )


def test_publication_and_unpublication_are_applied_explicitly(
    act, school, database_file
):
    assert act(set_course_publication, school["course"], True) is (
        AdminOutcome.PUBLISHED
    )
    assert act(set_course_publication, school["course"], False) is (
        AdminOutcome.UNPUBLISHED
    )
    assert act(set_course_publication, 999, True) is AdminOutcome.NOT_FOUND
    assert rows(database_file, "SELECT is_published FROM courses") == [(0,)]


def test_course_publication_notifies_only_students_of_its_groups(
    act, school, database_file
):
    with closing(get_connection(database_file)) as connection, connection:
        connection.execute(
            "UPDATE users SET group_id = ? WHERE id = ?",
            (school["group"], school["student"]),
        )
        connection.execute(
            load_query("courses/insert_group_course"),
            {
                "group_id": school["group"],
                "course_id": school["course"],
                "available_at": None,
            },
        )
        outsider_id = connection.execute(
            load_query("users/insert_user"),
            {
                "email": "outside@epitech.eu",
                "first_name": "Outside",
                "last_name": "Student",
                "password_hash": "hash",
                "level": UserLevel.STUDENT,
                "group_id": None,
            },
        ).lastrowid

    assert act(set_course_publication, school["course"], True) is (
        AdminOutcome.PUBLISHED
    )
    assert rows(
        database_file,
        "SELECT user_id, type, related_course_id FROM notifications",
    ) == [(school["student"], "new_course", school["course"])]
    assert rows(
        database_file,
        "SELECT is_published FROM courses",
    ) == [(1,)]
    assert outsider_id != school["student"]


def test_repeated_publication_does_not_duplicate_notifications(
    act, school, database_file
):
    with closing(get_connection(database_file)) as connection, connection:
        connection.execute(
            "UPDATE users SET group_id = ? WHERE id = ?",
            (school["group"], school["student"]),
        )
        connection.execute(
            load_query("courses/insert_group_course"),
            {
                "group_id": school["group"],
                "course_id": school["course"],
                "available_at": None,
            },
        )

    assert act(set_course_publication, school["course"], True) is (
        AdminOutcome.PUBLISHED
    )
    assert act(set_course_publication, school["course"], True) is (
        AdminOutcome.PUBLISHED
    )
    assert rows(
        database_file,
        "SELECT user_id, related_course_id FROM notifications",
    ) == [(school["student"], school["course"])]


def test_publication_notification_failure_rolls_back_course_state(
    act, school, database_file, monkeypatch
):
    original_load_query = administration.load_query

    def failing_notification_query(name):
        if name == "courses/list_group_courses_to_announce":
            return "INSERT INTO missing_table (id) VALUES (1)"
        return original_load_query(name)

    monkeypatch.setattr(administration, "load_query", failing_notification_query)

    with pytest.raises(AdminActionError):
        act(set_course_publication, school["course"], True)

    assert rows(database_file, "SELECT is_published FROM courses") == [(0,)]


def test_group_names_are_unique(act, school):
    assert act(create_group, " Web B ") is AdminOutcome.DONE
    assert act(create_group, "Web B") is AdminOutcome.DUPLICATE


def test_course_is_assigned_to_a_group_only_once(act, school, database_file):
    group, course = str(school["group"]), str(school["course"])

    assert act(assign_course_to_group, group, course) is AdminOutcome.DONE
    assert act(assign_course_to_group, group, course) is (
        AdminOutcome.DUPLICATE
    )
    assert act(assign_course_to_group, group, "999") is (
        AdminOutcome.NOT_FOUND
    )
    assert rows(
        database_file,
        "SELECT group_id, course_id, available_at FROM group_courses",
    ) == [(school["group"], school["course"], None)]


def test_teacher_group_assignment_and_removal(act, school, database_file):
    teacher, group = school["teacher_public_id"], str(school["group"])

    assert act(assign_teacher_to_group, teacher, group) is AdminOutcome.DONE
    assert act(assign_teacher_to_group, teacher, group) is (
        AdminOutcome.DUPLICATE
    )
    teachers, assignments = act(list_teacher_assignments)
    assert [row["public_id"] for row in teachers] == [teacher]
    assert [
        (row["teacher_public_id"], row["group_name"]) for row in assignments
    ] == [(teacher, "Web A")]
    assert "user_id" not in assignments[0].keys()

    assert act(remove_teacher_from_group, teacher, group) is AdminOutcome.DONE
    assert act(remove_teacher_from_group, teacher, group) is (
        AdminOutcome.NOT_ASSIGNED
    )
    assert rows(database_file, "SELECT * FROM teacher_groups") == []


@pytest.mark.parametrize(
    ("teacher_key", "group", "expected"),
    [
        ("student_public_id", "group", AdminOutcome.NOT_FOUND),
        ("teacher_public_id", "999", AdminOutcome.NOT_FOUND),
        ("teacher_public_id", "x", AdminOutcome.INVALID),
        ("upper_case", "group", AdminOutcome.INVALID),
        ("none", "group", AdminOutcome.INVALID),
    ],
)
def test_teacher_assignment_refuses_other_accounts_and_bad_fields(
    act, school, database_file, teacher_key, group, expected
):
    teacher = {
        "student_public_id": school["student_public_id"],
        "teacher_public_id": school["teacher_public_id"],
        "upper_case": school["teacher_public_id"].upper(),
        "none": None,
    }[teacher_key]
    group_field = str(school["group"]) if group == "group" else group

    assert act(assign_teacher_to_group, teacher, group_field) is expected
    assert rows(database_file, "SELECT * FROM teacher_groups") == []


def test_ticket_reply_is_written_by_the_admin_and_notifies_the_owner(
    act, school, database_file
):
    outcome = act(reply_to_ticket, school["ticket"], school["admin"], " Ok ")

    assert outcome is AdminOutcome.DONE
    assert rows(
        database_file, "SELECT author_id, message FROM ticket_messages"
    ) == [(school["admin"], "Ok")]
    assert rows(database_file, "SELECT user_id, type FROM notifications") == [
        (school["student"], "ticket_reply")
    ]


def test_ticket_reply_and_resolution_follow_the_ticket_status(act, school):
    assert act(reply_to_ticket, 999, school["admin"], "Ok") is (
        AdminOutcome.NOT_FOUND
    )
    assert act(resolve_ticket, 999) is AdminOutcome.NOT_FOUND
    assert act(resolve_ticket, school["ticket"]) is AdminOutcome.DONE
    assert act(resolve_ticket, school["ticket"]) is AdminOutcome.CLOSED
    assert act(reply_to_ticket, school["ticket"], school["admin"], "Ok") is (
        AdminOutcome.CLOSED
    )


def test_archiving_requires_a_resolved_ticket_and_preserves_messages(
    act, school, database_file
):
    assert act(archive_ticket, 999) is AdminOutcome.NOT_FOUND
    assert act(archive_ticket, school["ticket"]) is AdminOutcome.NOT_RESOLVED
    assert act(resolve_ticket, school["ticket"]) is AdminOutcome.DONE
    assert act(archive_ticket, school["ticket"]) is AdminOutcome.DONE
    assert act(archive_ticket, school["ticket"]) is AdminOutcome.ALREADY_ARCHIVED
    assert rows(
        database_file, "SELECT status, archived_at IS NOT NULL FROM tickets"
    ) == [("resolved", 1)]


def test_restoring_requires_an_archived_ticket_and_keeps_it_resolved(
    act, school, database_file
):
    assert act(restore_ticket, 999) is AdminOutcome.NOT_FOUND
    assert act(restore_ticket, school["ticket"]) is AdminOutcome.NOT_ARCHIVED
    act(resolve_ticket, school["ticket"])
    assert act(restore_ticket, school["ticket"]) is AdminOutcome.NOT_ARCHIVED
    act(archive_ticket, school["ticket"])
    resolved_at = rows(database_file, "SELECT resolved_at FROM tickets")

    assert act(restore_ticket, school["ticket"]) is AdminOutcome.DONE
    assert act(restore_ticket, school["ticket"]) is AdminOutcome.NOT_ARCHIVED
    assert rows(
        database_file, "SELECT status, archived_at FROM tickets"
    ) == [("resolved", None)]
    assert rows(database_file, "SELECT resolved_at FROM tickets") == resolved_at
    # archivage et restauration peuvent alterner, sans rien perdre
    assert act(archive_ticket, school["ticket"]) is AdminOutcome.DONE
    assert act(restore_ticket, school["ticket"]) is AdminOutcome.DONE


def test_ticket_reply_cannot_be_written_by_a_non_admin_author(
    act, school, database_file
):
    # la requête n'accepte que l'auteur du ticket ou un administrateur
    outcome = act(reply_to_ticket, school["ticket"], school["teacher"], "Ok")

    assert outcome is AdminOutcome.CLOSED
    assert rows(database_file, "SELECT * FROM ticket_messages") == []


@pytest.mark.parametrize(
    ("status", "search", "expected"),
    [
        ("archived", "  Lucas  ", ("archived", "Lucas")),
        ("all", None, ("all", "")),
        ("resolved", "x" * 300, ("resolved", "x" * 100)),
        ("tout", "Lucas", ("active", "Lucas")),
        (None, "", ("active", "")),
        ("ACTIVE", "   ", ("active", "")),
    ],
)
def test_ticket_list_state_keeps_a_known_filter_and_a_bounded_search(
    status, search, expected
):
    state = parse_ticket_list_state(status, search)

    assert (state.status, state.search) == expected


def test_ticket_list_state_leaves_the_defaults_out_of_the_address():
    assert TicketListState().as_arguments() == {}
    assert TicketListState("resolved", "Lucas").as_arguments() == {
        "status": "resolved",
        "q": "Lucas",
    }
    # un lien vers un autre filtre garde la recherche, et inversement
    state = TicketListState("archived", "Lucas")
    assert state.as_arguments(status="active") == {"q": "Lucas"}
    assert state.as_arguments(search="") == {"status": "archived"}
    assert state.as_arguments(status="all", search="") == {"status": "all"}


@pytest.fixture
def ticket_search(act, school, database_file):
    # le ticket « Aide » d'Emma Martin (élève), un ticket résolu de Zoé
    # Durand (élève) et un ticket archivé de Zoé : une recherche, trois statuts
    zoe_id = None
    with closing(get_connection(database_file)) as connection:
        with connection:
            zoe_id = connection.execute(
                load_query("users/insert_user"),
                {
                    "email": "zoe@epitech.eu",
                    "first_name": "Zoé",
                    "last_name": "Durand",
                    "password_hash": "hash",
                    "level": UserLevel.STUDENT,
                    "group_id": None,
                },
            ).lastrowid
            for subject, archived in (("Facture 50%", False), ("Accès au QCM", True)):
                ticket_id = connection.execute(
                    load_query("tickets/insert_ticket"),
                    {"user_id": zoe_id, "subject": subject, "category": "compte"},
                ).lastrowid
                connection.execute(
                    load_query("tickets/update_ticket_status"),
                    {"id": ticket_id, "status": "resolved"},
                )
                if archived:
                    connection.execute(
                        load_query("tickets/archive_ticket"), {"id": ticket_id}
                    )
    return act


def subjects(rows_read):
    return [row["subject"] for row in rows_read]


@pytest.mark.parametrize(
    ("status", "search", "expected"),
    [
        ("active", None, ["Aide"]),
        ("resolved", None, ["Facture 50%"]),
        ("archived", None, ["Accès au QCM"]),
        ("all", None, ["Aide", "Facture 50%", "Accès au QCM"]),
        ("all", "durand", ["Facture 50%", "Accès au QCM"]),
        ("all", "Durand Zoé", ["Facture 50%", "Accès au QCM"]),
        ("all", "Zoé Durand", ["Facture 50%", "Accès au QCM"]),
        ("archived", "qcm", ["Accès au QCM"]),
        ("resolved", "qcm", []),
        ("all", "#TK-003", ["Accès au QCM"]),
        ("all", "tk-002", ["Facture 50%"]),
        ("all", "50%", ["Facture 50%"]),
        ("all", "%", ["Facture 50%"]),
        ("all", "_", []),
        ("all", "A_de", []),
        ("all", "#", ["Aide", "Facture 50%", "Accès au QCM"]),
    ],
)
def test_admin_ticket_search_matches_reference_subject_and_requester(
    ticket_search, status, search, expected
):
    found = ticket_search(
        list_admin_tickets, parse_ticket_list_state(status, search)
    )

    assert sorted(subjects(found)) == sorted(expected)


def test_admin_ticket_counters_follow_the_search_and_add_up(ticket_search):
    everything = ticket_search(count_admin_tickets, TicketListState())
    durand = ticket_search(
        count_admin_tickets, TicketListState("active", "Durand")
    )
    nobody = ticket_search(count_admin_tickets, TicketListState("all", "zzz"))

    assert tuple(everything) == (3, 1, 1, 1)
    assert everything["total"] == (
        everything["active"] + everything["resolved"] + everything["archived"]
    )
    # le filtre de statut ne change pas les compteurs, la recherche oui
    assert tuple(durand) == (2, 0, 1, 1)
    # sans résultat, les compteurs valent 0 et non NULL
    assert tuple(nobody) == (0, 0, 0, 0)


def test_failed_group_deletion_is_rolled_back(
    act, school, database_file, monkeypatch
):
    act(
        assign_teacher_to_group,
        school["teacher_public_id"],
        str(school["group"]),
    )
    act(assign_course_to_group, str(school["group"]), str(school["course"]))
    before = rows(
        database_file,
        "SELECT (SELECT COUNT(*) FROM teacher_groups),"
        " (SELECT COUNT(*) FROM group_courses),"
        " (SELECT COUNT(*) FROM user_groups)",
    )

    def failing_load_query(name):
        if name == "groups/delete_group":
            return "DELETE FROM missing_table"
        else:
            return load_query(name)

    monkeypatch.setattr(administration, "load_query", failing_load_query)

    with pytest.raises(AdminActionError):
        act(delete_group, school["group"])

    assert (
        rows(
            database_file,
            "SELECT (SELECT COUNT(*) FROM teacher_groups),"
            " (SELECT COUNT(*) FROM group_courses),"
            " (SELECT COUNT(*) FROM user_groups)",
        )
        == before
        == [(1, 1, 1)]
    )


def put_students_in_group(database_file, create_user, group_id, count):
    student_ids = [
        create_user(email=f"eleve{number}.groupe@epitech.eu")
        for number in range(count)
    ]
    with closing(get_connection(database_file)) as connection:
        with connection:
            for student_id in student_ids:
                connection.execute(
                    load_query("users/update_user_group"),
                    {"id": student_id, "group_id": group_id},
                )
    return student_ids


def group_links(database_file):
    return rows(
        database_file,
        "SELECT (SELECT COUNT(*) FROM user_groups),"
        " (SELECT COUNT(*) FROM teacher_groups),"
        " (SELECT COUNT(*) FROM group_courses),"
        " (SELECT COUNT(*) FROM users WHERE group_id IS NOT NULL)",
    )


@pytest.mark.parametrize("student_count", [1, 3])
def test_group_with_students_is_not_deleted_and_nothing_is_detached(
    act, school, database_file, create_user, student_count
):
    act(assign_teacher_to_group, school["teacher_public_id"], str(school["group"]))
    act(assign_course_to_group, str(school["group"]), str(school["course"]))
    put_students_in_group(database_file, create_user, school["group"], student_count)
    before = group_links(database_file)

    deletion = act(delete_group, school["group"])

    assert deletion.outcome is AdminOutcome.NOT_EMPTY
    assert deletion.student_count == student_count
    assert group_links(database_file) == before == [(1, 1, 1, student_count)]


def test_empty_group_is_deleted_with_its_teachers_and_courses_detached(
    act, school, database_file
):
    act(assign_teacher_to_group, school["teacher_public_id"], str(school["group"]))
    act(assign_course_to_group, str(school["group"]), str(school["course"]))

    deletion = act(delete_group, school["group"])

    assert deletion.outcome is AdminOutcome.DONE
    assert group_links(database_file) == [(0, 0, 0, 0)]
    assert rows(database_file, "SELECT COUNT(*) FROM users") == [(3,)]


def test_unknown_group_deletion_is_not_found(act):
    assert act(delete_group, 999999).outcome is AdminOutcome.NOT_FOUND


def test_student_moved_into_the_group_during_its_deletion_blocks_it(
    app, school, database_file, act
):
    # Le changement de groupe d'un élève tient le verrou d'écriture quand la
    # suppression démarre : elle attend sa validation, puis relit le groupe
    # et refuse. Un contrôle lu avant le verrou aurait vu un groupe vide.
    act(assign_teacher_to_group, school["teacher_public_id"], str(school["group"]))
    results = []
    blocker = get_connection(database_file)
    try:
        blocker.execute("BEGIN IMMEDIATE")
        blocker.execute(
            load_query("users/update_user_group"),
            {"id": school["student"], "group_id": school["group"]},
        )

        def delete():
            results.append(act(delete_group, school["group"]))

        worker = threading.Thread(target=delete)
        worker.start()
        time.sleep(LOCK_HOLD_SECONDS)
        assert results == []
        blocker.commit()
        worker.join(timeout=10)
    finally:
        blocker.close()

    assert results[0].outcome is AdminOutcome.NOT_EMPTY
    assert group_links(database_file) == [(1, 1, 0, 1)]
