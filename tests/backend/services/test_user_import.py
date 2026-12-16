"""Vérifie l'import CSV des utilisateurs (`backend.services.user_import`)."""
import logging
import sqlite3
from contextlib import closing

import pytest
from werkzeug.security import check_password_hash

from backend import messages
from backend.services.user_import import (
    MAX_CSV_DATA_ROWS,
    MAX_CSV_FILE_BYTES,
    MAX_NAME_LENGTH,
    ImportFileProblem,
    UserImportFileError,
    import_users_from_csv,
)
from common.data_query import load_query
from common.database import get_connection

LOGGER_NAME = "backend.services.user_import"
HEADER = "email,prenom,nom,groupe,niveau"
GROUP_NAME = "Web A"
LEA = "lea.martin@epitech.eu,Léa,Martin,Web A,0"
PAUL = "paul.durand@epitech.eu,Paul,Durand,,1"


@pytest.fixture(autouse=True)
def fast_hash(fast_import_hash) -> None:
    return None


@pytest.fixture
def group_id(database_file):
    with closing(get_connection(database_file)) as connection:
        with connection:
            return connection.execute(
                load_query("groups/insert_group"), {"name": GROUP_NAME}
            ).lastrowid


def csv_file(*lines: str) -> bytes:
    return ("\n".join(lines) + "\n").encode("utf-8")


def run_import(app, content: bytes, file_name: str = "comptes.csv"):
    with app.app_context():
        return import_users_from_csv(file_name, content)


def refused_problem(app, content: bytes, file_name: str = "comptes.csv"):
    with pytest.raises(UserImportFileError) as raised:
        run_import(app, content, file_name)
    return raised.value


def stored_users(database_file):
    with closing(get_connection(database_file)) as connection:
        return {
            row["email"]: row
            for row in connection.execute(
                "SELECT email, first_name, last_name, password_hash, level,"
                " group_id, must_change_password FROM users"
            )
        }


def rejected_reasons(report):
    return {line.line_number: line.reasons for line in report.rejected_lines}


def test_valid_csv_creates_a_student_and_a_teacher(
    app, database_file, group_id
):
    report = run_import(app, csv_file(HEADER, LEA, PAUL))

    assert [user.email for user in report.created_users] == [
        "lea.martin@epitech.eu",
        "paul.durand@epitech.eu",
    ]
    assert report.rejected_lines == ()
    users = stored_users(database_file)
    lea, paul = users["lea.martin@epitech.eu"], users["paul.durand@epitech.eu"]
    assert (lea["first_name"], lea["last_name"]) == ("Léa", "Martin")
    assert (lea["level"], lea["group_id"]) == (0, group_id)
    assert (paul["level"], paul["group_id"]) == (1, None)


def test_imported_accounts_must_change_their_temporary_password(
    app, database_file, group_id
):
    report = run_import(app, csv_file(HEADER, LEA, PAUL))

    users = stored_users(database_file)
    for created in report.created_users:
        stored = users[created.email]
        assert stored["must_change_password"] == 1
        assert created.temporary_password not in stored["password_hash"]
        assert check_password_hash(
            stored["password_hash"], created.temporary_password
        )
    passwords = [user.temporary_password for user in report.created_users]
    assert len(set(passwords)) == len(passwords)
    assert all(len(password) >= 16 for password in passwords)


def test_several_users_are_imported_from_a_spreadsheet_export(
    app, database_file, group_id
):
    # point-virgule, BOM, colonnes dans un autre ordre et en majuscules,
    # pas de colonne niveau, lignes vides et espaces autour des valeurs
    content = "\ufeff" + "\n".join(
        [
            " NOM ;Prenom;Groupe;EMAIL",
            "Martin; Léa ;Web A; Lea.Martin@Epitech.eu ",
            "",
            "Durand;Paul;Web A;paul.durand@epitech.eu",
            ";;;",
            "Petit;Ana;Web A;ana.petit@epitech.eu",
        ]
    )

    report = run_import(app, content.encode("utf-8"))

    assert len(report.created_users) == 3
    assert report.rejected_lines == ()
    users = stored_users(database_file)
    assert set(users) == {
        "lea.martin@epitech.eu",
        "paul.durand@epitech.eu",
        "ana.petit@epitech.eu",
    }
    assert users["lea.martin@epitech.eu"]["first_name"] == "Léa"
    assert {user["level"] for user in users.values()} == {0}
    assert [user.line_number for user in report.created_users] == [2, 4, 6]


@pytest.mark.parametrize(
    ("file_name", "content", "problem", "message"),
    [
        ("", b"", ImportFileProblem.MISSING_FILE,
         messages.USER_IMPORT_MISSING_FILE_ERROR),
        ("comptes.xlsx", csv_file(HEADER, LEA), ImportFileProblem.NOT_CSV,
         messages.USER_IMPORT_NOT_CSV_ERROR),
        ("comptes.csv", b"", ImportFileProblem.EMPTY,
         messages.USER_IMPORT_EMPTY_FILE_ERROR),
        ("comptes.csv", b" \r\n\n ", ImportFileProblem.EMPTY,
         messages.USER_IMPORT_EMPTY_FILE_ERROR),
        ("comptes.csv", b"\xef\xbb\xbf\n", ImportFileProblem.EMPTY,
         messages.USER_IMPORT_EMPTY_FILE_ERROR),
        ("comptes.csv", b";;;\n ; ;\n", ImportFileProblem.EMPTY,
         messages.USER_IMPORT_EMPTY_FILE_ERROR),
        ("comptes.csv", csv_file(HEADER), ImportFileProblem.NO_ROWS,
         messages.USER_IMPORT_NO_ROWS_ERROR),
        ("comptes.csv", LEA.encode("latin-1") + b"\n",
         ImportFileProblem.NOT_UTF8, messages.USER_IMPORT_NOT_UTF8_ERROR),
    ],
)
def test_unusable_file_is_refused_with_its_message(
    app, database_file, file_name, content, problem, message
):
    error = refused_problem(app, content, file_name)

    assert (error.problem, error.message) == (problem, message)
    assert stored_users(database_file) == {}


def test_malformed_csv_is_refused_with_its_line(app, database_file, group_id):
    content = csv_file(HEADER, LEA, '"paul@epitech.eu,Paul,Durand,,1')

    error = refused_problem(app, content)

    assert error.problem is ImportFileProblem.MALFORMED
    assert "ligne 3" in error.message
    assert stored_users(database_file) == {}


def test_file_too_large_is_refused(app, database_file):
    content = csv_file(HEADER, LEA).ljust(MAX_CSV_FILE_BYTES + 1, b"\n")

    error = refused_problem(app, content)

    assert error.problem is ImportFileProblem.TOO_LARGE
    assert stored_users(database_file) == {}


def test_file_with_too_many_lines_is_refused(app, database_file, group_id):
    lines = [
        f"eleve{i}@epitech.eu,Prénom,Nom,{GROUP_NAME},0"
        for i in range(MAX_CSV_DATA_ROWS + 1)
    ]

    error = refused_problem(app, csv_file(HEADER, *lines))

    assert error.problem is ImportFileProblem.TOO_MANY_ROWS
    assert stored_users(database_file) == {}


@pytest.mark.parametrize(
    ("header", "expected_parts"),
    [
        (
            "email,nom,niveau",
            ["Colonnes obligatoires manquantes : prenom, groupe."],
        ),
        ("email,prenom,nom,groupe,mot_de_passe", ["« mot_de_passe »"]),
        ("email,prenom,nom,groupe,email", ["Colonnes en double : email."]),
        (
            "mail;first_name;nom;groupe",
            ["manquantes : email, prenom", "« mail »"],
        ),
    ],
)
def test_header_with_wrong_columns_refuses_the_whole_file(
    app, database_file, group_id, header, expected_parts
):
    error = refused_problem(app, csv_file(header, LEA))

    assert error.problem is ImportFileProblem.BAD_HEADER
    for expected in expected_parts:
        assert expected in error.message
    assert stored_users(database_file) == {}


@pytest.mark.parametrize(
    ("line", "expected_reasons"),
    [
        ("pas-une-adresse,Léa,Martin,Web A,0",
         (messages.USER_IMPORT_INVALID_EMAIL_REASON,)),
        (",Léa,Martin,Web A,0", (messages.USER_IMPORT_MISSING_EMAIL_REASON,)),
        ("lea@epitech.eu,,,Web A,0", (
            messages.USER_IMPORT_MISSING_FIRST_NAME_REASON,
            messages.USER_IMPORT_MISSING_LAST_NAME_REASON,
        )),
        (f"lea@epitech.eu,{'L' * (MAX_NAME_LENGTH + 1)},Martin,Web A,0", (
            messages.USER_IMPORT_TOO_LONG_REASON.format(
                column="prenom", max_length=MAX_NAME_LENGTH
            ),
        )),
        ("lea@epitech.eu,Léa,Martin,Web A", (
            messages.USER_IMPORT_COLUMN_COUNT_REASON.format(
                found=4, expected=5
            ),
        )),
        ("lea@epitech.eu,Léa,Martin,,0",
         (messages.USER_IMPORT_MISSING_GROUP_REASON,)),
        ("lea@epitech.eu,Léa,Martin,Groupe fantôme,0", (
            messages.USER_IMPORT_UNKNOWN_GROUP_REASON.format(
                group_name="Groupe fantôme"
            ),
        )),
        ("lea@epitech.eu,Léa,Martin,web a,0", (
            messages.USER_IMPORT_UNKNOWN_GROUP_REASON.format(
                group_name="web a"
            ),
        )),
        ("paul@epitech.eu,Paul,Durand,Web A,1",
         (messages.USER_IMPORT_TEACHER_GROUP_REASON,)),
    ],
)
def test_invalid_line_is_rejected_with_explicit_reasons(
    app, database_file, group_id, line, expected_reasons
):
    valid_line = LEA.replace("lea.", "ok.")

    report = run_import(app, csv_file(HEADER, valid_line, line))

    assert [user.line_number for user in report.created_users] == [2]
    assert rejected_reasons(report) == {3: expected_reasons}
    assert len(stored_users(database_file)) == 1


@pytest.mark.parametrize(
    ("level", "expected_reason"),
    [
        ("2", messages.USER_IMPORT_ADMIN_LEVEL_REASON),
        ("3", messages.USER_IMPORT_INVALID_LEVEL_REASON),
        ("-1", messages.USER_IMPORT_INVALID_LEVEL_REASON),
        ("admin", messages.USER_IMPORT_INVALID_LEVEL_REASON),
        ("professeur", messages.USER_IMPORT_INVALID_LEVEL_REASON),
        ("1.0", messages.USER_IMPORT_INVALID_LEVEL_REASON),
    ],
)
def test_role_outside_student_and_teacher_is_rejected(
    app, database_file, level, expected_reason
):
    report = run_import(
        app, csv_file(HEADER, f"pirate@epitech.eu,Pi,Rate,,{level}")
    )

    assert report.created_users == ()
    assert rejected_reasons(report) == {2: (expected_reason,)}
    assert stored_users(database_file) == {}


def test_every_line_of_an_email_repeated_in_the_file_is_rejected(
    app, database_file, group_id
):
    # la casse et les espaces ne distinguent pas deux adresses ; aucune
    # occurrence n'est choisie, même la première
    report = run_import(
        app,
        csv_file(
            HEADER,
            LEA,
            " LEA.MARTIN@epitech.eu ,Léa,Autre,Web A,0",
            PAUL,
            "lea.martin@epitech.eu,Léa,Martin,,1",
        ),
    )

    assert [user.line_number for user in report.created_users] == [4]
    duplicate = (
        messages.USER_IMPORT_DUPLICATE_IN_FILE_REASON.format(
            line_numbers="2, 3, 5"
        ),
    )
    assert rejected_reasons(report) == {
        2: duplicate, 3: duplicate, 5: duplicate
    }
    assert set(stored_users(database_file)) == {"paul.durand@epitech.eu"}


def test_repeated_email_ignores_lines_with_a_wrong_value_count(
    app, database_file, group_id
):
    # une ligne sans le bon nombre de valeurs n'a pas d'adresse fiable : elle
    # est refusée pour ce motif et ne rend pas l'autre ligne doublon
    report = run_import(
        app, csv_file(HEADER, LEA, "lea.martin@epitech.eu,Léa,Martin")
    )

    assert [user.line_number for user in report.created_users] == [2]
    assert rejected_reasons(report) == {
        3: (
            messages.USER_IMPORT_COLUMN_COUNT_REASON.format(
                found=3, expected=5
            ),
        )
    }


def test_email_repeated_in_the_file_and_already_in_the_database(
    app, database_file, group_id, create_user
):
    create_user(email="paul.durand@epitech.eu", level=1)

    report = run_import(app, csv_file(HEADER, PAUL, PAUL))

    assert report.created_users == ()
    expected = (
        messages.USER_IMPORT_DUPLICATE_IN_FILE_REASON.format(
            line_numbers="2, 3"
        ),
        messages.USER_IMPORT_ALREADY_EXISTS_REASON,
    )
    assert rejected_reasons(report) == {2: expected, 3: expected}
    assert len(stored_users(database_file)) == 1


def test_account_already_in_the_database_is_not_created_again(
    app, database_file, group_id, create_user
):
    create_user(email="lea.martin@epitech.eu", level=1)
    before = stored_users(database_file)

    report = run_import(
        app, csv_file(HEADER, LEA.replace("lea.martin", "Lea.Martin"), PAUL)
    )

    assert [user.email for user in report.created_users] == [
        "paul.durand@epitech.eu"
    ]
    assert rejected_reasons(report) == {
        2: (messages.USER_IMPORT_ALREADY_EXISTS_REASON,)
    }
    after = stored_users(database_file)
    assert after["lea.martin@epitech.eu"] == before["lea.martin@epitech.eu"]
    assert len(after) == 2


def test_rejected_lines_create_nothing_when_every_line_is_invalid(
    app, database_file
):
    report = run_import(
        app, csv_file(HEADER, "x,,,,9", "lea@epitech.eu,Léa,Martin,,0")
    )

    assert report.created_users == ()
    assert set(rejected_reasons(report)) == {2, 3}
    assert stored_users(database_file) == {}


def test_values_are_stored_as_text_without_injection(
    app, database_file, group_id
):
    report = run_import(
        app,
        csv_file(
            HEADER,
            "x@epitech.eu,'); DROP TABLE users; --,<b>Nom</b>,Web A,0",
        ),
    )

    assert len(report.created_users) == 1
    stored = stored_users(database_file)["x@epitech.eu"]
    assert stored["first_name"] == "'); DROP TABLE users; --"
    assert stored["last_name"] == "<b>Nom</b>"


def test_database_error_is_raised_and_logged(empty_app, caplog):
    with caplog.at_level(logging.ERROR, logger=LOGGER_NAME):
        with pytest.raises(sqlite3.OperationalError):
            run_import(empty_app, csv_file(HEADER, PAUL))

    assert any(
        record.getMessage().startswith("User import failed")
        for record in caplog.records
        if record.name == LOGGER_NAME
    )


def test_a_failed_insertion_creates_no_account_at_all(
    app, database_file, group_id, monkeypatch
):
    # le deuxième compte viole une contrainte au moment de l'écriture :
    # la transaction est annulée, le premier compte n'existe pas non plus
    original_insert = load_query("users/insert_user")

    def insert_with_failure(query_name):
        if query_name == "users/insert_user":
            return original_insert.replace(
                ":group_id",
                "CASE WHEN :level = 1 THEN 999 ELSE :group_id END",
            )
        return load_query(query_name)

    monkeypatch.setattr(
        "backend.services.user_import.load_query", insert_with_failure
    )

    with pytest.raises(sqlite3.IntegrityError):
        run_import(app, csv_file(HEADER, LEA, PAUL))

    assert stored_users(database_file) == {}


def test_logs_contain_no_personal_data_nor_password(
    app, group_id, caplog
):
    with caplog.at_level(logging.DEBUG, logger=LOGGER_NAME):
        report = run_import(
            app, csv_file(HEADER, LEA, PAUL, "bad,Zoé,Secret,,7")
        )

    logged = " ".join(
        record.getMessage()
        for record in caplog.records
        if record.name == LOGGER_NAME
    )
    assert "User import done: 2 created, 1 rejected" in logged
    private_values = (
        "lea.martin", "paul.durand", "Léa", "Durand", "Zoé", "Secret"
    )
    for private_value in private_values:
        assert private_value not in logged
    for user in report.created_users:
        assert user.temporary_password not in logged
