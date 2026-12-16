"""Fixtures communes à tous les tests du backend : base et application."""
import itertools
import shutil
import struct
import zlib
from collections.abc import Callable
from contextlib import closing
from http import HTTPStatus
from pathlib import Path

import pytest
from flask import Flask
from flask.testing import FlaskClient
from werkzeug.security import generate_password_hash

from backend import create_app
from common.data_query import load_query
from common.database import create_schema, get_connection

DEFAULT_PASSWORD = "Mot-de-passe-test-1"
# Le hash par défaut de Werkzeug (scrypt) prend environ 0,17 s : trop lent pour
# créer un utilisateur dans chaque test. `check_password_hash` lit la méthode
# dans le hash, donc l'application vérifie celui-ci comme un vrai.
FAST_HASH_METHOD = "pbkdf2:sha256:1000"


@pytest.fixture(scope="session")
def schema_template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    # create_schema prend environ 0,5 s (une synchronisation disque par
    # table) : on le fait une fois, puis chaque test copie ce fichier (0,5 ms)
    template = tmp_path_factory.mktemp("schema") / "template.db"
    create_schema(template)
    return template


@pytest.fixture
def database_file(tmp_path: Path, schema_template: Path) -> Path:
    # sans base de test, une vue qui lit la base ouvrirait le vrai epidev.db
    db_file = tmp_path / "test.db"
    shutil.copyfile(schema_template, db_file)
    return db_file


@pytest.fixture
def fast_import_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    # L'import CSV hache un mot de passe par compte : même remplacement que
    # pour `create_user`, le hash reste vérifiable par `check_password_hash`.
    monkeypatch.setattr(
        "backend.services.user_import.generate_password_hash",
        lambda password: generate_password_hash(
            password, method=FAST_HASH_METHOD
        ),
    )


@pytest.fixture
def fast_reset_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    # La réinitialisation par l'administrateur hache un mot de passe
    # temporaire : même remplacement que pour l'import.
    monkeypatch.setattr(
        "backend.services.password_reset.generate_password_hash",
        lambda password: generate_password_hash(
            password, method=FAST_HASH_METHOD
        ),
    )


@pytest.fixture
def fast_first_password_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    # Même remplacement que pour l'import : le premier mot de passe est
    # haché par le service des utilisateurs, et le hash reste vérifiable par
    # `check_password_hash`.
    monkeypatch.setattr(
        "backend.services.users.generate_password_hash",
        lambda password: generate_password_hash(
            password, method=FAST_HASH_METHOD
        ),
    )


@pytest.fixture
def upload_folder(tmp_path: Path) -> Path:
    # dossier des médias des cours propre au test : un import n'écrit jamais
    # dans le vrai uploads/ du dépôt
    return tmp_path / "uploads"


@pytest.fixture
def app(database_file: Path, upload_folder: Path) -> Flask:
    return create_app(
        {
            "SECRET_KEY": "test-secret",
            "TESTING": True,
            "DATABASE": str(database_file),
            "UPLOAD_FOLDER": str(upload_folder),
        }
    )


@pytest.fixture
def empty_app(tmp_path: Path, upload_folder: Path) -> Flask:
    # une base sans aucune table : toute requête échoue
    return create_app(
        {
            "SECRET_KEY": "test-secret",
            "TESTING": True,
            "DATABASE": str(tmp_path / "empty.db"),
            "UPLOAD_FOLDER": str(upload_folder),
        }
    )


@pytest.fixture
def create_user(database_file: Path) -> Callable[..., int]:
    # Par défaut le compte est déjà initialisé (`must_change_password` à 0),
    # comme un compte en usage : le schéma, lui, met 1 (mot de passe
    # temporaire), valeur demandée par les tests du premier mot de passe.
    def insert_user(
        email: str = "emma.martin@epitech.eu",
        level: int = 0,
        password: str = DEFAULT_PASSWORD,
        must_change_password: int = 0,
    ) -> int:
        parameters = {
            "email": email,
            "first_name": "Emma",
            "last_name": "Martin",
            "password_hash": generate_password_hash(
                password, method=FAST_HASH_METHOD
            ),
            "level": level,
            "group_id": None,
        }
        with closing(get_connection(database_file)) as connection:
            with connection:
                cursor = connection.execute(
                    load_query("users/insert_user"), parameters
                )
                if not must_change_password:
                    connection.execute(
                        load_query("users/update_user_password"),
                        {
                            "id": cursor.lastrowid,
                            "password_hash": parameters["password_hash"],
                        },
                    )
        return cursor.lastrowid

    return insert_user


def login_form(test_client: FlaskClient, email: str, password: str) -> dict:
    # Le formulaire de connexion porte le jeton anti-CSRF de la session, comme
    # la vraie page ; il est posé en session si aucune page ne l'a créé
    # (gabarits remplacés par un espion).
    with test_client.session_transaction() as session:
        token = session.setdefault("csrf_token", "jeton-de-connexion")
    return {"email": email, "password": password, "csrf_token": token}


@pytest.fixture
def log_in(create_user: Callable[..., int]) -> Callable[..., int]:
    # Crée un compte du niveau demandé puis le connecte avec le vrai
    # formulaire : la session est celle que l'application écrit elle-même.
    email_numbers = itertools.count(1)

    def open_session(test_client: FlaskClient, level: int = 0) -> int:
        email = f"compte{next(email_numbers)}@epitech.eu"
        user_id = create_user(email=email, level=level)
        response = test_client.post(
            "/login", data=login_form(test_client, email, DEFAULT_PASSWORD)
        )
        assert response.status_code == HTTPStatus.FOUND
        return user_id

    return open_session


@pytest.fixture
def log_in_as() -> Callable[..., None]:
    # Connecte un compte qui existe déjà, avec le vrai formulaire.
    def open_session(
        test_client: FlaskClient, email: str, password: str = DEFAULT_PASSWORD
    ) -> None:
        response = test_client.post(
            "/login", data=login_form(test_client, email, password)
        )
        assert response.status_code == HTTPStatus.FOUND

    return open_session


@pytest.fixture
def log_out() -> Callable[[FlaskClient], object]:
    # Se déconnecte comme le bouton « Déconnexion » : un POST qui renvoie le
    # jeton anti-CSRF de la session (la déconnexion par GET n'existe plus).
    # Si aucune page n'a encore créé le jeton (gabarits remplacés par un
    # espion), il est posé en session comme le ferait `get_csrf_token`.
    def send_logout(test_client: FlaskClient) -> object:
        with test_client.session_transaction() as session:
            token = session.setdefault("csrf_token", "jeton-de-deconnexion")
        return test_client.post("/logout", data={"csrf_token": token})

    return send_logout


@pytest.fixture
def log_in_with_temporary_password(
    create_user: Callable[..., int],
) -> Callable[..., int]:
    # Comme `log_in`, mais le compte vient d'être importé : son mot de passe
    # est temporaire (`must_change_password` à 1). `password` est ce mot de
    # passe temporaire.
    email_numbers = itertools.count(1)

    def open_session(
        test_client: FlaskClient,
        level: int = 0,
        email: str | None = None,
        password: str = DEFAULT_PASSWORD,
    ) -> int:
        account_email = email or f"import{next(email_numbers)}@epitech.eu"
        user_id = create_user(
            email=account_email,
            level=level,
            password=password,
            must_change_password=1,
        )
        response = test_client.post(
            "/login", data=login_form(test_client, account_email, password)
        )
        assert response.status_code == HTTPStatus.FOUND
        return user_id

    return open_session


@pytest.fixture
def read_account(database_file: Path) -> Callable[[int], tuple[str, int]]:
    # Lit dans la base le hash et `must_change_password` d'un compte : l'état
    # réel, sans passer par l'application.
    def read(user_id: int) -> tuple[str, int]:
        with closing(get_connection(database_file)) as connection:
            row = connection.execute(
                "SELECT password_hash, must_change_password FROM users"
                " WHERE id = ?",
                (user_id,),
            ).fetchone()
        return row["password_hash"], row["must_change_password"]

    return read

class CertificateSchool:
    """Données d'un test de certificat : un groupe, des élèves et deux cours.

    « Python » a trois blocs (leçon, QCM, QCM final) ; « Sans QCM » n'a que
    deux leçons. Les leçons et les QCM se font avec les requêtes du dépôt, dans
    l'ordre du parcours : un bloc fermé n'est jamais validé.
    """

    def __init__(
        self, database_file: Path, create_user: Callable[..., int]
    ) -> None:
        self.database_file = database_file
        self.group_id = self.run("groups/insert_group", {"name": "Web A"})
        self.student_id = self.add_student(create_user, "emma@epitech.eu")
        self.classmate_id = self.add_student(create_user, "lucas@epitech.eu")
        self.course_id, blocks = self.add_course(
            "Python", ("lesson", "Leçon 1"), ("quiz", "QCM 1"),
            ("quiz", "QCM final"),
        )
        self.lesson_id, self.first_quiz_id, self.final_quiz_id = blocks
        self.lessons_only_course_id, lessons = self.add_course(
            "Sans QCM", ("lesson", "Leçon A"), ("lesson", "Leçon B")
        )
        self.lessons_only_ids = lessons

    def run(self, query_name: str, parameters: dict) -> int:
        with closing(get_connection(self.database_file)) as connection:
            with connection:
                cursor = connection.execute(load_query(query_name), parameters)
        return cursor.lastrowid

    def add_student(self, create_user: Callable[..., int], email: str) -> int:
        user_id = create_user(email=email)
        self.run(
            "users/update_user_group",
            {"id": user_id, "group_id": self.group_id},
        )
        return user_id

    def add_course(self, title: str, *steps: tuple[str, str]):
        course_id = self.run(
            "courses/insert_course",
            {"title": title, "description": None, "category": "WEB"},
        )
        self.run(
            "courses/update_course_publication",
            {"id": course_id, "is_published": 1},
        )
        self.run(
            "courses/insert_group_course",
            {
                "group_id": self.group_id,
                "course_id": course_id,
                "available_at": None,
            },
        )
        block_ids = []
        for position, (step_type, step_title) in enumerate(steps, start=1):
            lesson_id = quiz_id = None
            if step_type == "lesson":
                lesson_id = self.run(
                    "lessons/insert_lesson",
                    {
                        "course_id": course_id,
                        "title": step_title,
                        "html_content": "<p>x</p>",
                        "kind": "normal",
                        "unlock_threshold": None,
                    },
                )
            else:
                quiz_id = self.run(
                    "qcm/insert_quiz",
                    {
                        "course_id": course_id,
                        "title": step_title,
                        "pass_threshold": 70,
                        "is_retakable": 1,
                    },
                )
            self.run(
                "steps/insert_course_step",
                {
                    "course_id": course_id,
                    "position": position,
                    "lesson_id": lesson_id,
                    "quiz_id": quiz_id,
                },
            )
            block_ids.append(lesson_id or quiz_id)
        return course_id, block_ids

    def complete_lesson(self, user_id: int, lesson_id: int) -> None:
        self.run(
            "lessons/insert_lesson_completion",
            {"user_id": user_id, "lesson_id": lesson_id},
        )

    def submit_quiz(self, user_id: int, quiz_id: int, score: int) -> None:
        # tentative soumise avec ce score (réussie à partir de 70 %)
        attempt_id = self.run(
            "qcm/insert_attempt", {"user_id": user_id, "quiz_id": quiz_id}
        )
        with closing(get_connection(self.database_file)) as connection:
            with connection:
                connection.execute(
                    "UPDATE attempts SET submitted_at = CURRENT_TIMESTAMP,"
                    " score_percent = ?, passed = ?,"
                    " pass_threshold_at_submission = 70 WHERE id = ?",
                    (score, int(score >= 70), attempt_id),
                )

    def finish_course(self, user_id: int, final_score: int = 85) -> None:
        # « Python » : la leçon, le QCM intermédiaire puis le QCM final
        self.complete_lesson(user_id, self.lesson_id)
        self.submit_quiz(user_id, self.first_quiz_id, 75)
        self.submit_quiz(user_id, self.final_quiz_id, final_score)

    def finish_lessons_only_course(self, user_id: int) -> None:
        for lesson_id in self.lessons_only_ids:
            self.complete_lesson(user_id, lesson_id)

    def read(self, sql: str, parameters: tuple = ()) -> list[tuple]:
        with closing(get_connection(self.database_file)) as connection:
            return [
                tuple(row) for row in connection.execute(sql, parameters)
            ]

    def execute(self, sql: str, parameters: tuple = ()) -> None:
        with closing(get_connection(self.database_file)) as connection:
            with connection:
                connection.execute(sql, parameters)


@pytest.fixture
def certificate_school(
    database_file: Path, create_user: Callable[..., int]
) -> CertificateSchool:
    return CertificateSchool(database_file, create_user)


def build_png(seed: int = 0) -> bytes:
    # vraie image PNG de 1 × 1 pixel ; `seed` change la couleur, donc le
    # contenu (deux médias différents ne sont pas des doublons)
    def chunk(chunk_type: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(chunk_type + data)
        return (
            struct.pack(">I", len(data))
            + chunk_type
            + data
            + struct.pack(">I", crc)
        )

    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    pixel = zlib.compress(bytes([0, seed % 256, 0, 0]))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", pixel)
        + chunk(b"IEND", b"")
    )


def build_mp4(seed: int = 0) -> bytes:
    # en-tête MP4 réel (boîte ftyp, marque isom) suivi d'une boîte mdat
    file_type_box = (
        struct.pack(">I", 24)
        + b"ftypisom"
        + struct.pack(">I", 512)
        + b"isomiso2"
    )
    payload = bytes([seed % 256]) * 32
    return (
        file_type_box + struct.pack(">I", 8 + len(payload)) + b"mdat" + payload
    )


@pytest.fixture
def create_group(database_file: Path) -> Callable[[str], int]:
    def insert_group(name: str = "Web A") -> int:
        with closing(get_connection(database_file)) as connection:
            with connection:
                return connection.execute(
                    load_query("groups/insert_group"), {"name": name}
                ).lastrowid

    return insert_group


@pytest.fixture
def assign_teacher_group(database_file: Path) -> Callable[[int, int], None]:
    def insert_teacher_group(user_id: int, group_id: int) -> None:
        with closing(get_connection(database_file)) as connection:
            with connection:
                connection.execute(
                    load_query("groups/insert_teacher_group"),
                    {"user_id": user_id, "group_id": group_id},
                )

    return insert_teacher_group


@pytest.fixture
def count_rows(database_file: Path) -> Callable[[], dict[str, int]]:
    # nombre de lignes des tables qu'un import de cours remplit
    def read_counts() -> dict[str, int]:
        with closing(get_connection(database_file)) as connection:
            return {
                table: connection.execute(
                    f"SELECT COUNT(*) FROM {table}"
                ).fetchone()[0]
                for table in (
                    "courses",
                    "lessons",
                    "course_steps",
                    "course_assets",
                    "group_courses",
                    "notifications",
                )
            }

    return read_counts


@pytest.fixture
def make_png() -> Callable[..., bytes]:
    return build_png


@pytest.fixture
def make_mp4() -> Callable[..., bytes]:
    return build_mp4


@pytest.fixture
def teaching_data(database_file: Path) -> dict[str, int]:
    # Deux groupes, un élève dans chacun, un cours publié pour les deux (une
    # leçon puis un QCM) et un brouillon pour le premier. Alice (Web A) a
    # terminé la leçon et réussi le QCM ; Bob (Web B) l'a échoué. Aucun
    # professeur : chaque test attribue les groupes qu'il veut.
    with closing(get_connection(database_file)) as connection:
        with connection:

            def run(name: str, values: dict) -> int:
                return connection.execute(load_query(name), values).lastrowid

            def student(email: str, first_name: str, group_id: int) -> int:
                return run(
                    "users/insert_user",
                    {
                        "email": email,
                        "first_name": first_name,
                        "last_name": "Eleve",
                        "password_hash": "hash",
                        "level": 0,
                        "group_id": group_id,
                    },
                )

            def course(title: str, is_published: int, group_ids) -> int:
                course_id = run(
                    "courses/insert_course",
                    {"title": title, "description": None, "category": None},
                )
                connection.execute(
                    load_query("courses/update_course_publication"),
                    {"id": course_id, "is_published": is_published},
                )
                for group_id in group_ids:
                    run(
                        "courses/insert_group_course",
                        {
                            "group_id": group_id,
                            "course_id": course_id,
                            "available_at": None,
                        },
                    )
                return course_id

            group_a = run("groups/insert_group", {"name": "Web A"})
            group_b = run("groups/insert_group", {"name": "Web B"})
            alice = student("alice@epitech.eu", "Alice", group_a)
            bob = student("bob@epitech.eu", "Bob", group_b)
            python = course("Python", 1, [group_a, group_b])
            draft = course("Brouillon", 0, [group_a])
            lesson_id = run(
                "lessons/insert_lesson",
                {
                    "course_id": python,
                    "title": "Variables",
                    "html_content": "<p>x</p>",
                    "kind": "normal",
                    "unlock_threshold": None,
                },
            )
            quiz_id = run(
                "qcm/insert_quiz",
                {
                    "course_id": python,
                    "title": "QCM final",
                    "pass_threshold": 70,
                    "is_retakable": 1,
                },
            )
            for position, step_lesson, step_quiz in (
                (1, lesson_id, None),
                (2, None, quiz_id),
            ):
                run(
                    "steps/insert_course_step",
                    {
                        "course_id": python,
                        "position": position,
                        "lesson_id": step_lesson,
                        "quiz_id": step_quiz,
                    },
                )
            connection.execute(
                "INSERT INTO lesson_completions (user_id, lesson_id)"
                " VALUES (?, ?)",
                (alice, lesson_id),
            )
            for user_id, score, passed in ((alice, 80, 1), (bob, 40, 0)):
                connection.execute(
                    "INSERT INTO attempts (user_id, quiz_id, started_at,"
                    " submitted_at, score_percent, passed,"
                    " pass_threshold_at_submission)"
                    " VALUES (?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP,"
                    " ?, ?, 70)",
                    (user_id, quiz_id, score, passed),
                )
    return {
        "group_a": group_a,
        "group_b": group_b,
        "alice": alice,
        "bob": bob,
        "python": python,
        "draft": draft,
        "quiz": quiz_id,
    }
