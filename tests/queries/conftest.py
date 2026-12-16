"""Fixtures communes des tests de requêtes : base temporaire et constructeur de données d'école."""

from contextlib import closing

import pytest

from common.data_query import load_query
from common.database import get_connection


class School:
    """Crée les données d'un test avec les requêtes du dépôt ; leçons terminées et tentatives en SQL direct, datées."""

    def __init__(self, connection):
        self.connection = connection

    def run(self, query_name, params):
        return self.connection.execute(load_query(query_name), params)

    def group(self, name="Promo A"):
        return self.run("groups/insert_group", {"name": name}).lastrowid

    def user(self, email, level=0, group_id=None, first_name="Test", last_name="User", created_at=None):
        params = {
            "email": email,
            "first_name": first_name,
            "last_name": last_name,
            "password_hash": "hash",
            "level": level,
            "group_id": group_id,
        }
        user_id = self.run("users/insert_user", params).lastrowid
        self.connection.execute(
            "UPDATE users SET created_at = COALESCE(?, created_at) WHERE id = ?", (created_at, user_id)
        )
        return user_id

    def student(self, email="lucas@epitech.eu", group_id=None, first_name="Lucas", last_name="Martin", created_at=None):
        return self.user(email, 0, group_id, first_name, last_name, created_at)

    def teacher(self, email="teacher@epitech.eu", group_ids=()):
        teacher_id = self.user(email, level=1, first_name="Paul", last_name="Prof")
        for group_id in group_ids:
            self.run("groups/insert_teacher_group", {"user_id": teacher_id, "group_id": group_id})
        return teacher_id

    def course(self, title="Python", group_ids=(), is_published=1, available_at=None,
               description=None, category=None, created_at=None):
        params = {"title": title, "description": description, "category": category}
        course_id = self.run("courses/insert_course", params).lastrowid
        self.run("courses/update_course_publication", {"id": course_id, "is_published": is_published})
        self.connection.execute(
            "UPDATE courses SET created_at = COALESCE(?, created_at) WHERE id = ?", (created_at, course_id)
        )
        for group_id in group_ids:
            self.give(group_id, course_id, available_at)
        return course_id

    def give(self, group_id, course_id, available_at=None):
        params = {"group_id": group_id, "course_id": course_id, "available_at": available_at}
        self.run("courses/insert_group_course", params)

    def lesson(self, course_id, title="Leçon", kind="normal", unlock_threshold=None, html_content="<p>x</p>"):
        params = {"course_id": course_id, "title": title, "html_content": html_content,
                  "kind": kind, "unlock_threshold": unlock_threshold}
        return self.run("lessons/insert_lesson", params).lastrowid

    def quiz(self, course_id, title="QCM", pass_threshold=70, is_retakable=1):
        params = {"course_id": course_id, "title": title, "pass_threshold": pass_threshold, "is_retakable": is_retakable}
        return self.run("qcm/insert_quiz", params).lastrowid

    def question(self, quiz_id, position, answers, is_multiple=0, lesson_id=None):
        """Crée une question et ses choix ; answers associe chaque libellé à 1 (bonne réponse) ou 0. Retourne les identifiants."""
        params = {"quiz_id": quiz_id, "position": position, "text": f"Question {position} ?",
                  "code_snippet": None, "is_multiple": is_multiple, "lesson_id": lesson_id}
        question_id = self.run("qcm/insert_question", params).lastrowid
        option_ids = {}
        for option_position, (label, is_correct) in enumerate(answers.items(), start=1):
            params = {"question_id": question_id, "position": option_position, "text": label, "is_correct": is_correct}
            option_ids[label] = self.run("qcm/insert_option", params).lastrowid
        return {"id": question_id, "options": option_ids}

    def step(self, course_id, position, lesson_id=None, quiz_id=None):
        params = {"course_id": course_id, "position": position, "lesson_id": lesson_id, "quiz_id": quiz_id}
        self.run("steps/insert_course_step", params)

    def steps(self, course_id, *blocks):
        """Crée et place dans l'ordre des blocs ("lesson", titre) ou ("quiz", titre) ; retourne leurs identifiants."""
        block_ids = []
        for position, (block_type, title) in enumerate(blocks, start=1):
            if block_type == "lesson":
                block_id = self.lesson(course_id, title)
                self.step(course_id, position, lesson_id=block_id)
            else:
                block_id = self.quiz(course_id, title)
                self.step(course_id, position, quiz_id=block_id)
            block_ids.append(block_id)
        return block_ids

    def complete(self, user_id, lesson_id, completed_at="2026-10-26 10:00:00"):
        self.connection.execute(
            "INSERT INTO lesson_completions (user_id, lesson_id, completed_at) VALUES (?, ?, ?)",
            (user_id, lesson_id, completed_at),
        )

    def start(self, user_id, quiz_id, started_at="2026-10-26 10:00:00"):
        return self.connection.execute(
            "INSERT INTO attempts (user_id, quiz_id, started_at) VALUES (?, ?, ?)", (user_id, quiz_id, started_at)
        ).lastrowid

    def submit(self, user_id, quiz_id, score_percent, passed, submitted_at="2026-10-26 11:00:00"):
        return self.connection.execute(
            "INSERT INTO attempts (user_id, quiz_id, started_at, submitted_at, score_percent, passed, pass_threshold_at_submission) "
            "SELECT ?, id, ?, ?, ?, ?, pass_threshold FROM quizzes WHERE id = ?",
            (user_id, submitted_at, submitted_at, score_percent, passed, quiz_id),
        ).lastrowid


@pytest.fixture
def connection(tmp_path):
    with closing(get_connection(tmp_path / "test.db")) as connection:
        connection.executescript(load_query("schema/create_tables"))
        yield connection


@pytest.fixture
def school(connection):
    return School(connection)
