"""Passage d'un QCM par un élève : tentatives, réponses, score, correction."""

import logging
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from dataclasses import dataclass
from enum import Enum

from flask import current_app

from backend.services.quiz_import import MAX_ANSWERS
from common.data_query import load_query
from common.database import get_connection

logger = logging.getLogger(__name__)

# Plus grand entier que SQLite sait lier : au-delà, sqlite3 lève
# OverflowError (erreur 500) au lieu de ne rien trouver.
MAX_SQLITE_INTEGER = 2**63 - 1
# Un identifiant envoyé par un formulaire : chiffres ASCII, 18 au plus, donc
# toujours inférieur à MAX_SQLITE_INTEGER.
MAX_IDENTIFIER_DIGITS = 18


class QuizAttemptProblem(Enum):
    """Raison pour laquelle une action sur un QCM est refusée."""

    NOT_FOUND = "not_found"
    NO_ATTEMPT_IN_PROGRESS = "no_attempt_in_progress"
    NOT_STARTABLE = "not_startable"
    CLOSED = "closed"
    INVALID_ANSWER = "invalid_answer"
    STORAGE = "storage"


class QuizAttemptError(Exception):
    """Action refusée sur un QCM ; rien n'a été écrit."""

    def __init__(self, problem: QuizAttemptProblem) -> None:
        """Garde la raison du refus, que la route traduit en page.

        Le message affiché vient de la route : le service ne connaît que la
        raison, sans texte d'interface.

        Args:
            problem: Raison du refus.

        Returns:
            None
        """
        super().__init__(problem.name)
        self.problem = problem
        logger.debug("Quiz attempt error created: %s", problem.name)


@dataclass(frozen=True)
class CourseQuizStep:
    """QCM d'un cours dans la liste « Mes cours », sans les bonnes réponses."""

    quiz_id: int
    title: str
    position: int
    is_final: bool
    is_open: bool
    # statut de note de la vue student_quiz_results : passed, in_progress,
    # failed ou not_started
    status: str
    best_score_percent: float | None
    pass_threshold: int


@dataclass(frozen=True)
class AttemptProgress:
    """Tentative en cours : les questions déjà répondues et les autres."""

    attempt_id: int
    answered_count: int
    unanswered_positions: tuple[int, ...]


@dataclass(frozen=True)
class QuizOverview:
    """Présentation d'un QCM ouvert à l'élève, avant ou pendant un essai."""

    quiz: sqlite3.Row
    course_title: str
    question_count: int
    step: sqlite3.Row
    attempt_in_progress: AttemptProgress | None
    submitted_attempts: tuple[sqlite3.Row, ...]


@dataclass(frozen=True)
class QuestionPage:
    """Une question de la tentative en cours, avec les choix déjà cochés."""

    quiz: sqlite3.Row
    course_title: str
    attempt_id: int
    question: sqlite3.Row
    options: tuple[sqlite3.Row, ...]
    chosen_option_ids: frozenset[int]
    question_count: int
    answered_count: int


@dataclass(frozen=True)
class CorrectedOption:
    """Choix d'une question corrigée : bonne réponse ou non, coché ou non."""

    text: str
    is_correct: bool
    is_chosen: bool


@dataclass(frozen=True)
class CorrectedQuestion:
    """Question d'une tentative soumise, réussie ou non, avec ses choix."""

    position: int
    text: str
    code_snippet: str | None
    is_multiple: bool
    is_correct: bool
    options: tuple[CorrectedOption, ...]


@dataclass(frozen=True)
class AttemptResult:
    """Tentative soumise : score et réussite figés, correction détaillée."""

    attempt: sqlite3.Row
    questions: tuple[CorrectedQuestion, ...]
    correct_count: int


def list_course_quiz_steps(user_id: int) -> dict[int, list[CourseQuizStep]]:
    """Liste les QCM de chaque cours accessible à l'élève, dans l'ordre.

    Chaque QCM indique s'il est ouvert, son statut de note et son meilleur
    score soumis, lus dans les vues de l'espace élève. Les bonnes réponses
    ne sont jamais lues.

    Args:
        user_id: Identifiant de l'élève connecté.

    Returns:
        Les QCM rangés par identifiant de cours ; un cours sans QCM est
        absent.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    steps_by_course: dict[int, list[CourseQuizStep]] = {}
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        rows = connection.execute(
            load_query("qcm/list_quiz_steps_by_user"), {"user_id": user_id}
        ).fetchall()
    for row in rows:
        steps_by_course.setdefault(row["course_id"], []).append(
            CourseQuizStep(
                quiz_id=row["quiz_id"],
                title=row["title"],
                position=row["position"],
                is_final=bool(row["is_final_quiz"]),
                is_open=bool(row["is_open"]),
                status=row["status"],
                best_score_percent=row["best_score_percent"],
                pass_threshold=row["pass_threshold"],
            )
        )
    logger.debug("%d quiz step(s) listed for the student", len(rows))
    return steps_by_course


def load_quiz_overview(user_id: int, quiz_id: int) -> QuizOverview:
    """Charge la présentation d'un QCM ouvert à l'élève.

    Le QCM doit être un bloc ouvert d'un cours accessible : verrouillé,
    d'un autre groupe, d'un cours non publié ou inconnu, il est introuvable.
    La présentation ne contient jamais les bonnes réponses.

    Args:
        user_id: Identifiant de l'élève connecté.
        quiz_id: Identifiant du QCM, venu de l'adresse.

    Returns:
        Le QCM, son cours, sa place dans le parcours, la tentative en cours
        et l'historique des tentatives soumises.

    Raises:
        QuizAttemptError: NOT_FOUND si le QCM n'est pas ouvert à l'élève.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        quiz = _read_open_quiz(connection, user_id, quiz_id)
        step = connection.execute(
            load_query("qcm/get_quiz_step_by_id_and_user"),
            {"user_id": user_id, "quiz_id": quiz_id},
        ).fetchone()
        questions = _read_questions(connection, user_id, quiz_id)
        attempt = connection.execute(
            load_query("qcm/get_attempt_in_progress_by_quiz_and_user"),
            {"user_id": user_id, "quiz_id": quiz_id},
        ).fetchone()
        progress = _attempt_progress(connection, user_id, attempt, questions)
        attempts = connection.execute(
            load_query("qcm/list_attempts_by_quiz_and_user"),
            {"user_id": user_id, "quiz_id": quiz_id},
        ).fetchall()
        course_title = _read_course_title(connection, user_id, quiz)
    logger.info("Quiz %d overview loaded", quiz_id)
    return QuizOverview(
        quiz=quiz,
        course_title=course_title,
        question_count=len(questions),
        step=step,
        attempt_in_progress=progress,
        submitted_attempts=tuple(
            row for row in attempts if row["submitted_at"] is not None
        ),
    )


def start_attempt(user_id: int, quiz_id: int) -> int:
    """Démarre une tentative, ou reprend celle qui est déjà en cours.

    La requête n'insère la tentative que si l'élève peut commencer le QCM
    (bloc ouvert, aucune tentative en cours, repassable ou jamais soumis) :
    deux clics ou deux onglets ne créent jamais deux tentatives.

    Args:
        user_id: Identifiant de l'élève connecté.
        quiz_id: Identifiant du QCM, venu de l'adresse.

    Returns:
        L'identifiant de la tentative en cours.

    Raises:
        QuizAttemptError: NOT_FOUND si le QCM n'est pas ouvert à l'élève,
            NOT_STARTABLE s'il n'est pas repassable et déjà soumis, STORAGE
            si la base refuse l'écriture.
    """
    _check_storable_identifier(quiz_id)
    try:
        with closing(
            get_connection(current_app.config["DATABASE"])
        ) as connection:
            with connection:
                attempt_id = _insert_or_resume_attempt(
                    connection, user_id, quiz_id
                )
    except sqlite3.Error as err:
        logger.exception("Quiz attempt could not be started")
        raise QuizAttemptError(QuizAttemptProblem.STORAGE) from err
    logger.info("Attempt %d in progress for quiz %d", attempt_id, quiz_id)
    return attempt_id


def load_question_page(
    user_id: int, quiz_id: int, position: int
) -> QuestionPage:
    """Charge une question de la tentative en cours, avec ses choix cochés.

    Les choix sont lus sans `is_correct` : la page d'une question ne peut
    pas révéler les bonnes réponses. Les choix déjà cochés viennent de la
    base, donc survivent à un rechargement ou à un autre onglet.

    Args:
        user_id: Identifiant de l'élève connecté.
        quiz_id: Identifiant du QCM, venu de l'adresse.
        position: Numéro de la question, à partir de 1.

    Returns:
        La question, ses choix, les choix cochés et l'avancement.

    Raises:
        QuizAttemptError: NOT_FOUND si le QCM n'est pas ouvert à l'élève ou
            si la question n'existe pas, NO_ATTEMPT_IN_PROGRESS si aucune
            tentative n'est en cours.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        quiz = _read_open_quiz(connection, user_id, quiz_id)
        questions = _read_questions(connection, user_id, quiz_id)
        question = _question_at(questions, position)
        attempt = _read_attempt_in_progress(connection, user_id, quiz_id)
        options = _read_question_options(
            connection, user_id, quiz_id, question["id"]
        )
        answers = _read_answers(connection, user_id, attempt["id"])
        course_title = _read_course_title(connection, user_id, quiz)
    logger.info("Question %d of quiz %d displayed", position, quiz_id)
    return QuestionPage(
        quiz=quiz,
        course_title=course_title,
        attempt_id=attempt["id"],
        question=question,
        options=tuple(options),
        chosen_option_ids=frozenset(
            answer["option_id"]
            for answer in answers
            if answer["question_id"] == question["id"]
        ),
        question_count=len(questions),
        answered_count=len({answer["question_id"] for answer in answers}),
    )


def save_answer(
    user_id: int,
    quiz_id: int,
    position: int,
    attempt_field: str | None,
    option_fields: list[str],
) -> None:
    """Remplace la réponse d'une question de la tentative en cours.

    Les choix envoyés doivent être des choix distincts de cette question,
    un seul pour une question à choix unique ; aucun choix efface la
    réponse. L'effacement et les choix cochés sont écrits en une seule
    transaction : une réponse refusée laisse l'ancienne en place.

    Args:
        user_id: Identifiant de l'élève connecté.
        quiz_id: Identifiant du QCM, venu de l'adresse.
        position: Numéro de la question, venu de l'adresse.
        attempt_field: Identifiant de la tentative, champ caché du
            formulaire.
        option_fields: Identifiants des choix cochés, champs du formulaire.

    Returns:
        None

    Raises:
        QuizAttemptError: NOT_FOUND (QCM, question ou tentative introuvable),
            CLOSED (tentative déjà soumise), INVALID_ANSWER (choix
            malformé, en double, d'une autre question, ou plusieurs pour un
            choix unique) ou STORAGE (écriture refusée par la base).
    """
    attempt_id = _parse_form_identifier(attempt_field)
    option_ids = _parse_option_ids(option_fields)
    _check_storable_identifier(quiz_id)
    try:
        with closing(
            get_connection(current_app.config["DATABASE"])
        ) as connection:
            with connection:
                _replace_answer(
                    connection,
                    (user_id, quiz_id, attempt_id),
                    position,
                    option_ids,
                )
    except sqlite3.Error as err:
        logger.exception("Quiz answer could not be stored")
        raise QuizAttemptError(QuizAttemptProblem.STORAGE) from err
    logger.info("Answer saved for question %d of quiz %d", position, quiz_id)


def submit_attempt(
    user_id: int, quiz_id: int, attempt_field: str | None
) -> int:
    """Soumet la tentative : score et réussite calculés et figés par le SQL.

    Le navigateur n'envoie que l'identifiant de la tentative ; le score
    vient des réponses enregistrées. Une tentative déjà soumise (double
    clic, autre onglet) n'est pas modifiée : son identifiant est renvoyé.

    Args:
        user_id: Identifiant de l'élève connecté.
        quiz_id: Identifiant du QCM, venu de l'adresse.
        attempt_field: Identifiant de la tentative, champ caché du
            formulaire.

    Returns:
        L'identifiant de la tentative soumise.

    Raises:
        QuizAttemptError: NOT_FOUND (QCM fermé à l'élève, tentative
            inconnue, d'un autre élève ou d'un autre QCM), INVALID_ANSWER
            (identifiant malformé) ou STORAGE (écriture refusée par la base).
    """
    attempt_id = _parse_form_identifier(attempt_field)
    _check_storable_identifier(quiz_id)
    try:
        with closing(
            get_connection(current_app.config["DATABASE"])
        ) as connection:
            with connection:
                _submit_and_check(connection, user_id, quiz_id, attempt_id)
    except sqlite3.Error as err:
        logger.exception("Quiz attempt could not be submitted")
        raise QuizAttemptError(QuizAttemptProblem.STORAGE) from err
    logger.info("Attempt %d of quiz %d submitted", attempt_id, quiz_id)
    return attempt_id


def load_attempt_result(user_id: int, attempt_id: int) -> AttemptResult:
    """Charge le résultat et la correction d'une tentative soumise.

    Seul l'élève qui a passé la tentative la voit, et seulement après la
    soumission : c'est là que les bonnes réponses apparaissent. Le score,
    la réussite et le seuil sont ceux figés à la soumission.

    Args:
        user_id: Identifiant de l'élève connecté.
        attempt_id: Identifiant de la tentative, venu de l'adresse.

    Returns:
        La tentative et la correction de chaque question, dans l'ordre.

    Raises:
        QuizAttemptError: NOT_FOUND si la tentative n'existe pas, n'est pas
            à l'élève ou n'est pas soumise.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    _check_storable_identifier(attempt_id)
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        attempt = connection.execute(
            load_query("qcm/get_submitted_attempt_by_id_and_user"),
            {"id": attempt_id, "user_id": user_id},
        ).fetchone()
        if attempt is None:
            logger.info("Result of an unknown or unsubmitted attempt")
            raise QuizAttemptError(QuizAttemptProblem.NOT_FOUND)
        else:
            corrections = connection.execute(
                load_query("qcm/list_corrections_by_attempt_and_user"),
                {"attempt_id": attempt_id, "user_id": user_id},
            ).fetchall()
    questions = _corrected_questions(corrections)
    logger.info("Result of attempt %d displayed", attempt_id)
    return AttemptResult(
        attempt=attempt,
        questions=questions,
        correct_count=sum(question.is_correct for question in questions),
    )


def _check_storable_identifier(identifier: int) -> None:
    """Refuse un identifiant d'adresse trop grand pour être lié par SQLite.

    Le convertisseur `int` de Flask accepte un nombre de n'importe quelle
    taille ; sans ce contrôle, sqlite3 lèverait OverflowError (500).

    Args:
        identifier: Identifiant venu de l'adresse.

    Returns:
        None

    Raises:
        QuizAttemptError: NOT_FOUND si l'identifiant dépasse la limite.
    """
    if identifier <= MAX_SQLITE_INTEGER:
        logger.debug("Identifier within the SQLite range")
    else:
        logger.info("Identifier beyond the SQLite range refused")
        raise QuizAttemptError(QuizAttemptProblem.NOT_FOUND)


def _parse_form_identifier(value: str | None) -> int:
    """Convertit un identifiant envoyé par formulaire, sans conversion souple.

    Seuls des chiffres ASCII sont acceptés, 18 au plus : pas de signe,
    d'espace, de chiffre non latin ni de nombre trop grand pour SQLite.

    Args:
        value: Valeur du champ, ou None s'il manque.

    Returns:
        L'identifiant.

    Raises:
        QuizAttemptError: INVALID_ANSWER si la valeur n'est pas un
            identifiant.
    """
    if (
        value is not None
        and value.isascii()
        and value.isdigit()
        and len(value) <= MAX_IDENTIFIER_DIGITS
    ):
        identifier = int(value)
        logger.debug("Form identifier accepted")
    else:
        logger.warning("Malformed identifier in a quiz form")
        raise QuizAttemptError(QuizAttemptProblem.INVALID_ANSWER)
    return identifier


def _parse_option_ids(option_fields: list[str]) -> list[int]:
    """Convertit les choix cochés, en refusant les doublons et les excès.

    Une question a au plus MAX_ANSWERS choix : un envoi plus long est
    forcément fabriqué. L'appartenance à la question est vérifiée ensuite,
    dans la transaction.

    Args:
        option_fields: Identifiants des choix cochés, tels qu'envoyés.

    Returns:
        Les identifiants des choix, dans l'ordre d'envoi.

    Raises:
        QuizAttemptError: INVALID_ANSWER si un choix est malformé, en
            double, ou s'ils sont trop nombreux.
    """
    if len(option_fields) <= MAX_ANSWERS:
        option_ids = [_parse_form_identifier(field) for field in option_fields]
    else:
        logger.warning("Too many options sent for one question")
        raise QuizAttemptError(QuizAttemptProblem.INVALID_ANSWER)
    if len(set(option_ids)) == len(option_ids):
        logger.debug("%d option(s) sent", len(option_ids))
    else:
        logger.warning("Same option sent twice for one question")
        raise QuizAttemptError(QuizAttemptProblem.INVALID_ANSWER)
    return option_ids


def _read_open_quiz(
    connection: sqlite3.Connection, user_id: int, quiz_id: int
) -> sqlite3.Row:
    """Lit un QCM seulement s'il est un bloc ouvert pour l'élève.

    Le contrôle d'accès est dans le SQL : cours publié, ouvert au groupe de
    l'élève, et tous les blocs précédents faits.

    Args:
        connection: Connexion ouverte sur la base.
        user_id: Identifiant de l'élève connecté.
        quiz_id: Identifiant du QCM.

    Returns:
        Le QCM : titre, cours, seuil et s'il est repassable.

    Raises:
        QuizAttemptError: NOT_FOUND si le QCM n'est pas ouvert à l'élève.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    _check_storable_identifier(quiz_id)
    quiz = connection.execute(
        load_query("qcm/get_quiz_by_id_and_user"),
        {"id": quiz_id, "user_id": user_id},
    ).fetchone()
    if quiz is None:
        logger.info("Quiz %d is not open to the student", quiz_id)
        raise QuizAttemptError(QuizAttemptProblem.NOT_FOUND)
    else:
        logger.debug("Quiz %d is open to the student", quiz_id)
    return quiz


def _read_questions(
    connection: sqlite3.Connection, user_id: int, quiz_id: int
) -> list[sqlite3.Row]:
    """Lit les questions d'un QCM ouvert, dans l'ordre, sans leur leçon.

    La requête ne renvoie rien si le QCM n'est pas un bloc ouvert pour
    l'élève : le contrôle d'accès est dans le SQL.

    Args:
        connection: Connexion ouverte sur la base.
        user_id: Identifiant de l'élève connecté.
        quiz_id: Identifiant du QCM.

    Returns:
        Les questions : identifiant, numéro, texte, code et choix multiple.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    questions = connection.execute(
        load_query("qcm/list_questions_by_quiz_and_user"),
        {"quiz_id": quiz_id, "user_id": user_id},
    ).fetchall()
    logger.debug("%d question(s) read for quiz %d", len(questions), quiz_id)
    return questions


def _question_at(questions: list[sqlite3.Row], position: int) -> sqlite3.Row:
    """Trouve la question d'un numéro donné, sans le lier dans le SQL.

    Le numéro vient de l'adresse : il est comparé en Python, donc un
    nombre démesuré ne peut pas faire échouer la requête.

    Args:
        questions: Questions du QCM.
        position: Numéro cherché, à partir de 1.

    Returns:
        La question.

    Raises:
        QuizAttemptError: NOT_FOUND si aucune question n'a ce numéro.
    """
    matching = [row for row in questions if row["position"] == position]
    if matching:
        logger.debug("Question %d found", position)
    else:
        logger.info("Unknown question number %d", position)
        raise QuizAttemptError(QuizAttemptProblem.NOT_FOUND)
    return matching[0]


def _read_attempt_in_progress(
    connection: sqlite3.Connection, user_id: int, quiz_id: int
) -> sqlite3.Row:
    """Lit la tentative en cours de l'élève pour ce QCM.

    La base garantit qu'il en existe au plus une par élève et par QCM
    (index unique partiel).

    Args:
        connection: Connexion ouverte sur la base.
        user_id: Identifiant de l'élève connecté.
        quiz_id: Identifiant du QCM.

    Returns:
        La tentative en cours.

    Raises:
        QuizAttemptError: NO_ATTEMPT_IN_PROGRESS s'il n'y en a pas.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    attempt = connection.execute(
        load_query("qcm/get_attempt_in_progress_by_quiz_and_user"),
        {"quiz_id": quiz_id, "user_id": user_id},
    ).fetchone()
    if attempt is None:
        logger.info("No attempt in progress for quiz %d", quiz_id)
        raise QuizAttemptError(QuizAttemptProblem.NO_ATTEMPT_IN_PROGRESS)
    else:
        logger.debug("Attempt %d in progress", attempt["id"])
    return attempt


def _read_question_options(
    connection: sqlite3.Connection,
    user_id: int,
    quiz_id: int,
    question_id: int,
) -> list[sqlite3.Row]:
    """Lit les choix d'une question, dans l'ordre, jamais `is_correct`.

    Les choix de tout le QCM sont lus avec le contrôle d'accès élève, puis
    filtrés en Python sur la question.

    Args:
        connection: Connexion ouverte sur la base.
        user_id: Identifiant de l'élève connecté.
        quiz_id: Identifiant du QCM.
        question_id: Identifiant de la question.

    Returns:
        Les choix de la question : identifiant, numéro et texte.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    options = [
        row
        for row in connection.execute(
            load_query("qcm/list_options_by_quiz_and_user"),
            {"quiz_id": quiz_id, "user_id": user_id},
        ).fetchall()
        if row["question_id"] == question_id
    ]
    logger.debug("%d option(s) read for the question", len(options))
    return options


def _read_answers(
    connection: sqlite3.Connection, user_id: int, attempt_id: int
) -> list[sqlite3.Row]:
    """Lit les choix cochés d'une tentative de l'élève, sans `is_correct`.

    La requête ne renvoie rien pour la tentative d'un autre élève.

    Args:
        connection: Connexion ouverte sur la base.
        user_id: Identifiant de l'élève connecté.
        attempt_id: Identifiant de la tentative.

    Returns:
        Les paires question et choix cochés.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    answers = connection.execute(
        load_query("qcm/list_attempt_answers_by_attempt_and_user"),
        {"attempt_id": attempt_id, "user_id": user_id},
    ).fetchall()
    logger.debug("%d chosen option(s) read", len(answers))
    return answers


def _read_course_title(
    connection: sqlite3.Connection, user_id: int, quiz: sqlite3.Row
) -> str:
    """Lit le titre du cours d'un QCM ouvert, avec le contrôle d'accès élève.

    Le cours doit être publié et ouvert au groupe de l'élève, comme le QCM
    lui-même.

    Args:
        connection: Connexion ouverte sur la base.
        user_id: Identifiant de l'élève connecté.
        quiz: QCM ouvert à l'élève.

    Returns:
        Le titre du cours.

    Raises:
        QuizAttemptError: NOT_FOUND si le cours n'est plus accessible.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    course = connection.execute(
        load_query("courses/get_course_by_id_and_user"),
        {"id": quiz["course_id"], "user_id": user_id},
    ).fetchone()
    if course is None:
        logger.info("Course of quiz %d is not accessible", quiz["id"])
        raise QuizAttemptError(QuizAttemptProblem.NOT_FOUND)
    else:
        logger.debug("Course of quiz %d read", quiz["id"])
    return course["title"]


def _attempt_progress(
    connection: sqlite3.Connection,
    user_id: int,
    attempt: sqlite3.Row | None,
    questions: list[sqlite3.Row],
) -> AttemptProgress | None:
    """Résume la tentative en cours : questions répondues et oubliées.

    Une question est répondue dès qu'un choix est coché ; les autres
    compteront comme fausses à la soumission.

    Args:
        connection: Connexion ouverte sur la base.
        user_id: Identifiant de l'élève connecté.
        attempt: Tentative en cours, ou None.
        questions: Questions du QCM, dans l'ordre.

    Returns:
        L'avancement de la tentative, ou None s'il n'y en a pas.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    if attempt is None:
        logger.debug("No attempt in progress to summarise")
        progress = None
    else:
        answered_ids = {
            row["question_id"]
            for row in _read_answers(connection, user_id, attempt["id"])
        }
        progress = AttemptProgress(
            attempt_id=attempt["id"],
            answered_count=len(answered_ids),
            unanswered_positions=tuple(
                row["position"]
                for row in questions
                if row["id"] not in answered_ids
            ),
        )
        logger.debug("Attempt %d summarised", attempt["id"])
    return progress


def _insert_or_resume_attempt(
    connection: sqlite3.Connection, user_id: int, quiz_id: int
) -> int:
    """Insère une tentative si l'élève le peut, sinon reprend l'existante.

    L'insertion conditionnelle prend le verrou d'écriture de SQLite : les
    lectures qui suivent voient l'état final, même avec deux onglets.

    Args:
        connection: Connexion dans une transaction ouverte.
        user_id: Identifiant de l'élève connecté.
        quiz_id: Identifiant du QCM.

    Returns:
        L'identifiant de la tentative en cours.

    Raises:
        QuizAttemptError: NOT_FOUND si le QCM n'est pas ouvert à l'élève,
            NOT_STARTABLE s'il ne peut plus être commencé.
        sqlite3.Error: Si la base refuse l'écriture.
    """
    cursor = connection.execute(
        load_query("qcm/insert_attempt"),
        {"user_id": user_id, "quiz_id": quiz_id},
    )
    if cursor.rowcount == 1:
        logger.debug("New attempt inserted")
        attempt_id = cursor.lastrowid
    else:
        _read_open_quiz(connection, user_id, quiz_id)
        try:
            attempt_id = _read_attempt_in_progress(
                connection, user_id, quiz_id
            )["id"]
        except QuizAttemptError as err:
            logger.info("Quiz %d cannot be started again", quiz_id)
            raise QuizAttemptError(QuizAttemptProblem.NOT_STARTABLE) from err
        logger.debug("Attempt in progress resumed")
    return attempt_id


def _replace_answer(
    connection: sqlite3.Connection,
    keys: tuple[int, int, int],
    position: int,
    option_ids: list[int],
) -> None:
    """Efface puis réécrit la réponse d'une question, sous le verrou.

    L'effacement prend le verrou d'écriture ; la tentative et les choix
    sont ensuite relus et contrôlés, si bien qu'une soumission faite dans
    un autre onglet ne peut pas se glisser entre les deux.

    Args:
        connection: Connexion dans une transaction ouverte.
        keys: Identifiants de l'élève, du QCM et de la tentative.
        position: Numéro de la question.
        option_ids: Choix à cocher, déjà distincts.

    Returns:
        None

    Raises:
        QuizAttemptError: NOT_FOUND, CLOSED, INVALID_ANSWER ou STORAGE ;
            la transaction est alors annulée.
        sqlite3.Error: Si la base refuse l'écriture.
    """
    user_id, quiz_id, attempt_id = keys
    _read_open_quiz(connection, user_id, quiz_id)
    question = _question_at(
        _read_questions(connection, user_id, quiz_id), position
    )
    connection.execute(
        load_query("qcm/delete_attempt_answers_by_attempt_and_question"),
        {
            "attempt_id": attempt_id,
            "question_id": question["id"],
            "user_id": user_id,
        },
    )
    _check_attempt_open_for_answers(connection, keys)
    _check_options_of_question(connection, keys, question, option_ids)
    for option_id in option_ids:
        _insert_answer(connection, keys, question["id"], option_id)
    logger.debug("%d option(s) written", len(option_ids))


def _check_attempt_open_for_answers(
    connection: sqlite3.Connection, keys: tuple[int, int, int]
) -> None:
    """Vérifie que la tentative est à l'élève, à ce QCM, et encore en cours.

    Appelée sous le verrou d'écriture : une soumission faite dans un autre
    onglet est vue ici.

    Args:
        connection: Connexion dans une transaction ouverte.
        keys: Identifiants de l'élève, du QCM et de la tentative.

    Returns:
        None

    Raises:
        QuizAttemptError: NOT_FOUND (tentative inconnue, d'un autre élève
            ou d'un autre QCM) ou CLOSED (déjà soumise).
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    user_id, quiz_id, attempt_id = keys
    attempt = connection.execute(
        load_query("qcm/get_attempt_by_id_and_user"),
        {"id": attempt_id, "user_id": user_id},
    ).fetchone()
    if attempt is None or attempt["quiz_id"] != quiz_id:
        logger.warning("Answer sent for an attempt that is not the student's")
        raise QuizAttemptError(QuizAttemptProblem.NOT_FOUND)
    elif attempt["submitted_at"] is not None:
        logger.info("Answer sent for the submitted attempt %d", attempt_id)
        raise QuizAttemptError(QuizAttemptProblem.CLOSED)
    else:
        logger.debug("Attempt %d accepts answers", attempt_id)


def _check_options_of_question(
    connection: sqlite3.Connection,
    keys: tuple[int, int, int],
    question: sqlite3.Row,
    option_ids: list[int],
) -> None:
    """Vérifie que les choix sont ceux de la question, un seul si unique.

    Un choix d'une autre question ou d'un autre QCM est refusé, même s'il
    existe : la réponse ne peut pas changer de question.

    Args:
        connection: Connexion dans une transaction ouverte.
        keys: Identifiants de l'élève, du QCM et de la tentative.
        question: Question répondue.
        option_ids: Choix à cocher, déjà distincts.

    Returns:
        None

    Raises:
        QuizAttemptError: INVALID_ANSWER si un choix n'est pas de cette
            question, ou si plusieurs sont cochés pour un choix unique.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    user_id, quiz_id, _attempt_id = keys
    question_option_ids = {
        row["id"]
        for row in _read_question_options(
            connection, user_id, quiz_id, question["id"]
        )
    }
    if not set(option_ids) <= question_option_ids:
        logger.warning("Option of another question sent")
        raise QuizAttemptError(QuizAttemptProblem.INVALID_ANSWER)
    elif not question["is_multiple"] and len(option_ids) > 1:
        logger.warning("Several options sent for a single-choice question")
        raise QuizAttemptError(QuizAttemptProblem.INVALID_ANSWER)
    else:
        logger.debug("Options belong to the question")


def _insert_answer(
    connection: sqlite3.Connection,
    keys: tuple[int, int, int],
    question_id: int,
    option_id: int,
) -> None:
    """Coche un choix ; la requête contrôle encore la tentative et le choix.

    C'est une seconde barrière, dans le SQL : la tentative doit être en
    cours et à l'élève, et le choix de cette question.

    Args:
        connection: Connexion dans une transaction ouverte.
        keys: Identifiants de l'élève, du QCM et de la tentative.
        question_id: Identifiant de la question.
        option_id: Identifiant du choix.

    Returns:
        None

    Raises:
        QuizAttemptError: STORAGE si la requête n'écrit rien, ce que les
            contrôles précédents rendent impossible ; tout est annulé.
        sqlite3.Error: Si la base refuse l'écriture.
    """
    user_id, _quiz_id, attempt_id = keys
    cursor = connection.execute(
        load_query("qcm/insert_attempt_answer"),
        {
            "attempt_id": attempt_id,
            "user_id": user_id,
            "question_id": question_id,
            "option_id": option_id,
        },
    )
    if cursor.rowcount == 1:
        logger.debug("Option written")
    else:
        logger.error("Checked option was not written")
        raise QuizAttemptError(QuizAttemptProblem.STORAGE)


def _submit_and_check(
    connection: sqlite3.Connection,
    user_id: int,
    quiz_id: int,
    attempt_id: int,
) -> None:
    """Soumet la tentative puis vérifie, sous le verrou, qu'elle est valide.

    La soumission prend le verrou d'écriture ; la tentative et l'accès au
    QCM sont ensuite relus. Si l'un des contrôles échoue, l'exception
    annule la soumission.

    Args:
        connection: Connexion dans une transaction ouverte.
        user_id: Identifiant de l'élève connecté.
        quiz_id: Identifiant du QCM, venu de l'adresse.
        attempt_id: Identifiant de la tentative.

    Returns:
        None

    Raises:
        QuizAttemptError: NOT_FOUND si la tentative n'est pas une tentative
            de l'élève à ce QCM ouvert, ou si elle n'a pas pu être soumise.
        sqlite3.Error: Si la base refuse l'écriture.
    """
    cursor = connection.execute(
        load_query("qcm/update_attempt_submission"),
        {"id": attempt_id, "user_id": user_id},
    )
    attempt = connection.execute(
        load_query("qcm/get_attempt_by_id_and_user"),
        {"id": attempt_id, "user_id": user_id},
    ).fetchone()
    if attempt is None or attempt["quiz_id"] != quiz_id:
        logger.warning("Submission of an attempt that is not the student's")
        raise QuizAttemptError(QuizAttemptProblem.NOT_FOUND)
    elif attempt["submitted_at"] is None:
        logger.warning("Attempt %d could not be submitted", attempt_id)
        raise QuizAttemptError(QuizAttemptProblem.NOT_FOUND)
    else:
        _read_open_quiz(connection, user_id, quiz_id)
        logger.debug("Attempt submitted now: %s", cursor.rowcount == 1)


def _corrected_questions(
    corrections: Iterable[sqlite3.Row],
) -> tuple[CorrectedQuestion, ...]:
    """Regroupe les lignes de correction par question, dans l'ordre.

    La réussite de chaque question vient de la vue
    `attempt_question_results` (tout ou rien), jamais d'un calcul Python.

    Args:
        corrections: Une ligne par choix de chaque question, triées par
            question puis par choix.

    Returns:
        Les questions corrigées avec leurs choix.
    """
    questions: dict[int, CorrectedQuestion] = {}
    for row in corrections:
        option = CorrectedOption(
            text=row["option_text"],
            is_correct=bool(row["is_correct"]),
            is_chosen=bool(row["is_chosen"]),
        )
        previous = questions.get(row["question_id"])
        questions[row["question_id"]] = CorrectedQuestion(
            position=row["question_position"],
            text=row["question_text"],
            code_snippet=row["question_code"],
            is_multiple=bool(row["is_multiple"]),
            is_correct=bool(row["is_question_correct"]),
            options=(previous.options if previous else ()) + (option,),
        )
    logger.debug("%d question(s) corrected", len(questions))
    return tuple(questions.values())
