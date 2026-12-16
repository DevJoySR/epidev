"""Import d'un QCM (fichier JSON) : lecture, contrôle, enregistrement."""

import json
import logging
import re
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from flask import current_app

from backend import messages
from common.data_query import load_query
from common.database import get_connection

logger = logging.getLogger(__name__)

ACCEPTED_FILE_EXTENSION = ".json"
MAX_QUIZ_FILE_BYTES = 256 * 1024
UTF8_WITH_OPTIONAL_BOM = "utf-8-sig"
MAX_QUESTIONS = 100
MIN_ANSWERS = 2
MAX_ANSWERS = 10
MAX_TITLE_LENGTH = 200
MAX_LESSON_TITLE_LENGTH = 200
MAX_QUESTION_LENGTH = 2000
MAX_CODE_LENGTH = 5000
MAX_ANSWER_LENGTH = 500
DEFAULT_PASS_THRESHOLD = 70
MIN_PASS_THRESHOLD = 0
MAX_PASS_THRESHOLD = 100
DEFAULT_RETAKABLE = True
# Un entier plus long ne peut être ni un seuil ni une donnée d'un QCM (et
# Python refuse de convertir plus de 4 300 chiffres).
MAX_INTEGER_DIGITS = 15
# Moitié de paire UTF-16 restée seule : `json` accepte l'échappement
# `"\ud800"`, mais le texte obtenu ne peut être ni enregistré ni affiché.
LONE_SURROGATE_PATTERN = re.compile("[\ud800-\udfff]")
NORMAL_LESSON_KIND = "normal"
# Champs du fichier (format en doc technique §6.6).
TITLE_FIELD = "title"
AFTER_LESSON_FIELD = "after_lesson"
PASS_THRESHOLD_FIELD = "pass_threshold"
RETAKABLE_FIELD = "retakable"
QUESTIONS_FIELD = "questions"
QUESTION_TEXT_FIELD = "question"
MULTIPLE_FIELD = "multiple"
CODE_FIELD = "code"
LESSON_FIELD = "lesson"
ANSWERS_FIELD = "answers"
CORRECT_FIELD = "correct"
QUIZ_REQUIRED_FIELDS = (TITLE_FIELD, QUESTIONS_FIELD)
QUIZ_OPTIONAL_FIELDS = (
    AFTER_LESSON_FIELD,
    PASS_THRESHOLD_FIELD,
    RETAKABLE_FIELD,
)
QUESTION_REQUIRED_FIELDS = (QUESTION_TEXT_FIELD, ANSWERS_FIELD, CORRECT_FIELD)
QUESTION_OPTIONAL_FIELDS = (MULTIPLE_FIELD, CODE_FIELD, LESSON_FIELD)


class QuizImportProblem(Enum):
    """Raisons du refus d'un fichier entier, avant toute validation du QCM."""

    MISSING_FILE = "missing_file"
    NOT_JSON = "not_json"
    TOO_LARGE = "too_large"
    EMPTY = "empty"
    NOT_UTF8 = "not_utf8"
    INVALID_JSON = "invalid_json"
    TOO_DEEP = "too_deep"
    DUPLICATE_KEY = "duplicate_key"
    NOT_A_NUMBER = "not_a_number"
    NUMBER_TOO_LONG = "number_too_long"
    LONE_SURROGATE = "lone_surrogate"
    NOT_OBJECT = "not_object"


# Message de chaque refus détecté avant la lecture du JSON.
FILE_PROBLEM_MESSAGES = {
    QuizImportProblem.MISSING_FILE: messages.QUIZ_IMPORT_MISSING_FILE_ERROR,
    QuizImportProblem.NOT_JSON: messages.QUIZ_IMPORT_NOT_JSON_ERROR,
    QuizImportProblem.TOO_LARGE: messages.QUIZ_IMPORT_TOO_LARGE_ERROR.format(
        max_kilobytes=MAX_QUIZ_FILE_BYTES // 1024
    ),
    QuizImportProblem.EMPTY: messages.QUIZ_IMPORT_EMPTY_FILE_ERROR,
}


class QuizImportFileError(ValueError):
    """Fichier refusé en entier : aucun QCM n'est créé."""

    def __init__(self, problem: QuizImportProblem, message: str) -> None:
        """Garde la raison technique du refus et le message affiché.

        La raison sert à choisir le code HTTP et à journaliser sans le
        contenu du fichier ; le message, en français, est affiché à
        l'administrateur.

        Args:
            problem: Raison du refus.
            message: Message affiché à l'administrateur.

        Returns:
            None
        """
        super().__init__(message)
        self.problem = problem
        self.message = message
        logger.debug("Quiz import file error built: %s", problem.name)


class QuizImportStorageError(RuntimeError):
    """Enregistrement impossible : la transaction est annulée."""

    def __init__(self, message: str) -> None:
        """Garde le message affiché à l'administrateur.

        Le détail technique de l'erreur est journalisé par l'appelant, jamais
        affiché.

        Args:
            message: Message affiché à l'administrateur.

        Returns:
            None
        """
        super().__init__(message)
        self.message = message
        logger.debug("Quiz import storage error built")


class QuizImportConflictError(QuizImportStorageError):
    """Import refusé sous le verrou : un élève a commencé le cours."""


class _JsonContentError(Exception):
    """Contenu JSON refusé pendant la lecture (clé en double, NaN, entier)."""

    def __init__(self, problem: QuizImportProblem, field_name: str) -> None:
        """Garde la raison du refus et le champ en cause.

        Ces cas sont détectés par les fonctions passées à `json.loads`, qui
        n'ont pas d'autre moyen d'arrêter la lecture.

        Args:
            problem: Raison du refus.
            field_name: Champ en cause, ou chaîne vide.

        Returns:
            None
        """
        super().__init__(problem.value)
        self.problem = problem
        self.field_name = field_name
        logger.debug("JSON content refused: %s", problem.name)


@dataclass(frozen=True)
class QuizIssue:
    """Erreur du formulaire ou du fichier, avec son emplacement."""

    message: str
    # Numéro de la question (1 pour la première), None hors des questions.
    question_number: int | None = None
    # Champ du fichier en cause, None pour une erreur du formulaire.
    field_name: str | None = None
    # Rang de l'élément dans une liste (1 pour le premier), None sinon.
    item_number: int | None = None


@dataclass(frozen=True)
class ValidQuestion:
    """Question contrôlée, prête à être enregistrée."""

    text: str
    is_multiple: bool
    code_snippet: str | None
    lesson_title: str | None
    answers: tuple[str, ...]
    # Un booléen par réponse, dans le même ordre que `answers`.
    correct_flags: tuple[bool, ...]


@dataclass(frozen=True)
class ValidQuiz:
    """QCM contrôlé, prêt à être enregistré."""

    title: str
    after_lesson: str | None
    pass_threshold: int
    is_retakable: bool
    questions: tuple[ValidQuestion, ...]


@dataclass(frozen=True)
class QuizImportReport:
    """Bilan d'un import ; `quiz_id` vaut None si rien n'a été créé."""

    quiz_id: int | None
    quiz_title: str
    course_title: str
    question_count: int
    answer_count: int
    # Position du bloc du QCM dans le parcours, et s'il est le QCM final.
    position: int | None
    is_final: bool
    issues: tuple[QuizIssue, ...]


@dataclass(frozen=True)
class _Placement:
    """Leçons résolues : bloc précédant le QCM, leçon de chaque question."""

    after_lesson_id: int | None
    question_lesson_ids: tuple[int | None, ...]


@dataclass
class _IssueList:
    """Erreurs collectées pendant la validation, dans l'ordre du fichier."""

    items: list[QuizIssue] = field(default_factory=list)

    def add(
        self,
        message: str,
        question_number: int | None = None,
        field_name: str | None = None,
        item_number: int | None = None,
    ) -> None:
        """Ajoute une erreur et son emplacement.

        Toutes les erreurs sont gardées : l'administrateur corrige le
        fichier en une fois. Le contenu du fichier n'est jamais journalisé.

        Args:
            message: Message affiché, déjà formaté.
            question_number: Numéro de la question, ou None.
            field_name: Champ en cause, ou None.
            item_number: Rang dans une liste, ou None.

        Returns:
            None
        """
        self.items.append(
            QuizIssue(message, question_number, field_name, item_number)
        )
        # jamais le nom du champ : il peut venir du fichier (clé inconnue)
        logger.debug("Quiz issue recorded for question %s", question_number)


def import_quiz(
    course_value: str, file_name: str, file_content: bytes
) -> QuizImportReport:
    """Contrôle un fichier de QCM puis l'enregistre dans un cours.

    Le fichier entier est d'abord lu ; s'il est illisible, il est refusé.
    Le QCM, le cours choisi et les leçons citées sont ensuite contrôlés :
    au moindre problème, rien n'est créé et toutes les erreurs sont
    rendues avec leur emplacement.

    Args:
        course_value: Identifiant du cours, tel qu'envoyé par le formulaire.
        file_name: Nom du fichier envoyé (son extension est vérifiée).
        file_content: Contenu brut du fichier.

    Returns:
        Le bilan de l'import, avec l'identifiant du QCM s'il a été créé.

    Raises:
        QuizImportFileError: Si le fichier est refusé en entier.
        QuizImportStorageError: Si la base refuse la lecture ou l'écriture,
            ou si le cours change pendant l'import (rien n'est créé).
    """
    document = read_quiz_document(file_name, file_content)
    issues = _IssueList()
    quiz = validate_quiz_document(document, issues)
    try:
        with closing(
            get_connection(current_app.config["DATABASE"])
        ) as connection:
            course = _check_destination(connection, course_value, quiz, issues)
            if issues.items or course is None or quiz is None:
                stored = None
                logger.info(
                    "Quiz import refused: %d issues", len(issues.items)
                )
            else:
                stored = _store_quiz(connection, course["id"], quiz)
    except (sqlite3.Error, UnicodeEncodeError) as err:
        # UnicodeEncodeError : filet de sécurité, le texte est déjà contrôlé
        logger.error("Quiz import failed, nothing created: %s", err)
        raise QuizImportStorageError(
            messages.QUIZ_IMPORT_STORAGE_ERROR
        ) from err
    return _build_report(course, quiz, stored, issues)


def _check_destination(
    connection: sqlite3.Connection,
    course_value: str,
    quiz: ValidQuiz | None,
    issues: _IssueList,
) -> sqlite3.Row | None:
    """Contrôle le cours choisi puis les leçons citées par le QCM.

    Les leçons ne sont cherchées que si le cours existe et si le QCM est
    lisible : sinon, leurs erreurs n'auraient pas de sens.

    Args:
        connection: Connexion ouverte sur la base.
        course_value: Identifiant du cours, tel qu'envoyé.
        quiz: QCM contrôlé, ou None s'il est refusé.
        issues: Erreurs, complétées ici.

    Returns:
        La ligne du cours s'il existe, sinon None.
    """
    course = _check_course(connection, course_value, quiz, issues)
    if course is not None and quiz is not None:
        _resolve_lessons(
            _course_lessons(connection, course["id"]), quiz, issues
        )
    else:
        logger.debug("Lessons not resolved: course or quiz refused")
    return course


def read_quiz_document(file_name: str, file_content: bytes) -> Any:
    """Lit le fichier JSON d'un QCM, sans encore contrôler son contenu.

    Le fichier doit être un `.json` non vide, en UTF-8 (avec ou sans BOM),
    d'au plus `MAX_QUIZ_FILE_BYTES` octets, et former un seul objet JSON.
    Une clé en double, `NaN`, `Infinity` ou un entier démesuré sont refusés
    au lieu d'être acceptés en silence.

    Args:
        file_name: Nom du fichier envoyé.
        file_content: Contenu brut du fichier.

    Returns:
        L'objet JSON lu (un dictionnaire).

    Raises:
        QuizImportFileError: Si le fichier est refusé en entier.
    """
    _check_file(file_name, file_content)
    text = _decode_text(file_content)
    document = _parse_json(text)
    if _contains_lone_surrogate(document):
        logger.info("Quiz file refused: lone surrogate in a text")
        raise QuizImportFileError(
            QuizImportProblem.LONE_SURROGATE,
            messages.QUIZ_IMPORT_LONE_SURROGATE_ERROR,
        )
    elif isinstance(document, dict):
        logger.debug("Quiz document read: %d fields", len(document))
    else:
        logger.info("Quiz file refused: not a JSON object")
        raise QuizImportFileError(
            QuizImportProblem.NOT_OBJECT, messages.QUIZ_IMPORT_NOT_OBJECT_ERROR
        )
    return document


def _check_file(file_name: str, file_content: bytes) -> None:
    """Contrôle la présence, l'extension, la taille et le contenu du fichier.

    Un fichier sans nom est considéré comme absent. La taille est contrôlée
    avant tout décodage.

    Args:
        file_name: Nom du fichier envoyé (vide si aucun fichier).
        file_content: Contenu brut du fichier.

    Returns:
        None

    Raises:
        QuizImportFileError: Si le fichier manque, n'est pas un `.json`, est
            trop gros ou vide.
    """
    problem = _file_problem(file_name, file_content)
    if problem is None:
        logger.debug("Quiz file accepted for reading")
    else:
        logger.info("Quiz file refused: %s", problem.name)
        raise QuizImportFileError(problem, FILE_PROBLEM_MESSAGES[problem])


def _file_problem(
    file_name: str, file_content: bytes
) -> QuizImportProblem | None:
    """Donne la première raison de refuser le fichier, ou None.

    Les contrôles suivent l'ordre où l'administrateur les corrige : choisir
    un fichier, puis le bon format, puis un fichier ni trop gros ni vide.

    Args:
        file_name: Nom du fichier envoyé.
        file_content: Contenu brut du fichier.

    Returns:
        La raison du refus, ou None si le fichier peut être décodé.
    """
    if not file_name:
        problem = QuizImportProblem.MISSING_FILE
    elif not file_name.lower().endswith(ACCEPTED_FILE_EXTENSION):
        problem = QuizImportProblem.NOT_JSON
    elif len(file_content) > MAX_QUIZ_FILE_BYTES:
        problem = QuizImportProblem.TOO_LARGE
    elif not file_content.strip():
        problem = QuizImportProblem.EMPTY
    else:
        problem = None
    logger.debug("Quiz file problem: %s", problem)
    return problem


def _decode_text(file_content: bytes) -> str:
    """Décode le fichier en UTF-8, avec ou sans BOM.

    Un autre encodage est refusé plutôt que deviné : un texte mal décodé
    deviendrait des questions et des réponses fausses.

    Args:
        file_content: Contenu brut du fichier.

    Returns:
        Le texte du fichier.

    Raises:
        QuizImportFileError: Si le fichier n'est pas en UTF-8.
    """
    try:
        text = file_content.decode(UTF8_WITH_OPTIONAL_BOM)
    except UnicodeDecodeError as err:
        logger.info("Quiz file refused: not UTF-8 (%s)", err.reason)
        raise QuizImportFileError(
            QuizImportProblem.NOT_UTF8, messages.QUIZ_IMPORT_NOT_UTF8_ERROR
        ) from err
    logger.debug("Quiz file decoded: %d characters", len(text))
    return text


def _parse_json(text: str) -> Any:
    """Analyse le texte JSON, en refusant ce que `json` accepterait en silence.

    Une clé répétée écraserait la première, et `NaN` ou `Infinity` ne sont
    pas du JSON standard : les deux sont refusés. Une erreur de syntaxe
    donne sa ligne et sa colonne.

    Args:
        text: Texte du fichier.

    Returns:
        La valeur JSON lue.

    Raises:
        QuizImportFileError: Si le texte n'est pas un JSON acceptable.
    """
    try:
        document = json.loads(
            text,
            object_pairs_hook=_object_without_duplicate_keys,
            parse_constant=_refuse_constant,
            parse_int=_bounded_integer,
        )
    except _JsonContentError as err:
        logger.info("Quiz file refused: %s", err.problem.name)
        raise QuizImportFileError(
            err.problem, _content_error_message(err)
        ) from err
    except json.JSONDecodeError as err:
        logger.info("Quiz file refused: invalid JSON at line %d", err.lineno)
        raise QuizImportFileError(
            QuizImportProblem.INVALID_JSON,
            messages.QUIZ_IMPORT_INVALID_JSON_ERROR.format(
                line=err.lineno, column=err.colno
            ),
        ) from err
    except RecursionError as err:
        logger.info("Quiz file refused: JSON nested too deeply")
        raise QuizImportFileError(
            QuizImportProblem.TOO_DEEP, messages.QUIZ_IMPORT_TOO_DEEP_ERROR
        ) from err
    logger.debug("Quiz JSON parsed")
    return document


def _contains_lone_surrogate(document: Any) -> bool:
    """Cherche un texte qui contient une moitié de paire UTF-16 isolée.

    Le fichier est bien en UTF-8, mais `json` accepte l'échappement
    `"\ud800"`, qui donne un texte impossible à enregistrer ou à afficher.
    Le parcours est itératif : aucune récursion, quelle que soit la
    profondeur du document.

    Args:
        document: Valeur JSON lue.

    Returns:
        True si un texte ou une clé contient un tel caractère.
    """
    pending = [document]
    found = False
    while pending and not found:
        value = pending.pop()
        if isinstance(value, str):
            found = bool(LONE_SURROGATE_PATTERN.search(value))
        elif isinstance(value, dict):
            pending.extend(value.keys())
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(value)
        else:
            logger.debug("Non-text JSON value skipped")
    logger.debug("Lone surrogate found: %s", found)
    return found


def _object_without_duplicate_keys(
    pairs: list[tuple[str, Any]],
) -> dict[str, Any]:
    """Construit un objet JSON en refusant une clé écrite deux fois.

    `json.loads` garderait sinon la dernière valeur sans rien dire. Une
    clé qui contient un caractère Unicode invalide est refusée avant, pour
    ne jamais la citer dans un message.

    Args:
        pairs: Couples clé, valeur de l'objet, dans l'ordre du fichier.

    Returns:
        L'objet, sous forme de dictionnaire.

    Raises:
        _JsonContentError: Si une clé apparaît deux fois ou contient un
            caractère Unicode invalide.
    """
    document: dict[str, Any] = {}
    for key, value in pairs:
        if LONE_SURROGATE_PATTERN.search(key):
            logger.debug("JSON key with a lone surrogate found")
            raise _JsonContentError(QuizImportProblem.LONE_SURROGATE, "")
        elif key in document:
            logger.debug("Duplicate JSON key found")
            raise _JsonContentError(QuizImportProblem.DUPLICATE_KEY, key)
        else:
            document[key] = value
    return document


def _refuse_constant(constant: str) -> float:
    """Refuse `NaN`, `Infinity` et `-Infinity`, que `json` accepte par défaut.

    Ces valeurs ne sont pas du JSON standard et n'ont de sens dans aucun
    champ d'un QCM.

    Args:
        constant: Constante lue (`NaN`, `Infinity` ou `-Infinity`).

    Returns:
        Jamais : la lecture s'arrête.

    Raises:
        _JsonContentError: Toujours.
    """
    logger.debug("JSON constant %s refused", constant)
    raise _JsonContentError(QuizImportProblem.NOT_A_NUMBER, "")


def _bounded_integer(digits: str) -> int:
    """Convertit un entier JSON, en refusant un nombre démesuré.

    Sans cette borne, Python refuserait de convertir plus de 4 300 chiffres
    avec une `ValueError` imprévue. Aucun champ d'un QCM n'a besoin d'un
    tel nombre.

    Args:
        digits: Texte de l'entier, signe compris.

    Returns:
        L'entier.

    Raises:
        _JsonContentError: Si l'entier a plus de `MAX_INTEGER_DIGITS`
            chiffres.
    """
    if len(digits.lstrip("-")) > MAX_INTEGER_DIGITS:
        logger.debug("JSON integer too long refused")
        raise _JsonContentError(QuizImportProblem.NUMBER_TOO_LONG, "")
    else:
        number = int(digits)
    return number


def _content_error_message(error: _JsonContentError) -> str:
    """Donne le message d'un contenu JSON refusé pendant la lecture.

    Le champ en cause est cité pour une clé en double ; les autres cas ont
    un message fixe.

    Args:
        error: Erreur levée par une fonction passée à `json.loads`.

    Returns:
        Le message en français.

    Raises:
        ValueError: Si la raison est inconnue.
    """
    match error.problem:
        case QuizImportProblem.DUPLICATE_KEY:
            message = messages.QUIZ_IMPORT_DUPLICATE_KEY_ERROR.format(
                field=error.field_name
            )
        case QuizImportProblem.NOT_A_NUMBER:
            message = messages.QUIZ_IMPORT_NOT_A_NUMBER_ERROR
        case QuizImportProblem.NUMBER_TOO_LONG:
            message = messages.QUIZ_IMPORT_NUMBER_TOO_LONG_ERROR
        case QuizImportProblem.LONE_SURROGATE:
            message = messages.QUIZ_IMPORT_LONE_SURROGATE_ERROR
        case _:
            logger.error("Unknown JSON content problem: %r", error.problem)
            raise ValueError(f"Raison de refus inconnue : {error.problem!r}")
    logger.debug("JSON content message built: %s", error.problem.name)
    return message


def validate_quiz_document(
    document: dict[str, Any], issues: _IssueList
) -> ValidQuiz | None:
    """Contrôle les champs du QCM et chacune de ses questions.

    Aucune valeur n'est convertie : un type inattendu est une erreur, pas
    une valeur à deviner. Les espaces autour des textes sont retirés, et
    les champs facultatifs absents ou `null` prennent leur valeur par
    défaut.

    Args:
        document: Objet JSON lu dans le fichier.
        issues: Erreurs, complétées ici avec leur emplacement.

    Returns:
        Le QCM contrôlé, ou None s'il a au moins une erreur.
    """
    errors_before = len(issues.items)
    _check_fields(
        document, QUIZ_REQUIRED_FIELDS, QUIZ_OPTIONAL_FIELDS, None, issues
    )
    title = _text(document, TITLE_FIELD, MAX_TITLE_LENGTH, None, issues)
    after_lesson = _text(
        document, AFTER_LESSON_FIELD, MAX_LESSON_TITLE_LENGTH, None, issues
    )
    pass_threshold = _pass_threshold(document, issues)
    is_retakable = _boolean(
        document, RETAKABLE_FIELD, DEFAULT_RETAKABLE, None, issues
    )
    questions = _questions(document, issues)
    if len(issues.items) == errors_before:
        quiz = ValidQuiz(
            title, after_lesson, pass_threshold, is_retakable, questions
        )
        logger.debug("Quiz document valid: %d questions", len(questions))
    else:
        quiz = None
        logger.info("Quiz document refused")
    return quiz


def _check_fields(
    document: dict[str, Any],
    required_fields: tuple[str, ...],
    optional_fields: tuple[str, ...],
    question_number: int | None,
    issues: _IssueList,
) -> None:
    """Signale les champs inconnus et les champs obligatoires absents.

    Un champ inconnu est presque toujours une faute de frappe (`anwsers`) :
    il est refusé plutôt qu'ignoré. Un champ obligatoire à `null` compte
    comme absent.

    Args:
        document: Objet JSON contrôlé (le QCM ou une question).
        required_fields: Champs obligatoires.
        optional_fields: Champs facultatifs.
        question_number: Numéro de la question, ou None pour le QCM.
        issues: Erreurs, complétées ici.

    Returns:
        None
    """
    for field_name in document:
        if field_name in required_fields or field_name in optional_fields:
            logger.debug("Known field %s", field_name)
        else:
            issues.add(
                messages.QUIZ_IMPORT_UNKNOWN_FIELD_ISSUE.format(
                    field=field_name
                ),
                question_number,
                field_name,
            )
    for field_name in required_fields:
        if document.get(field_name) is None:
            issues.add(
                messages.QUIZ_IMPORT_MISSING_FIELD_ISSUE.format(
                    field=field_name
                ),
                question_number,
                field_name,
            )
        else:
            logger.debug("Required field %s present", field_name)


def _text(
    document: dict[str, Any],
    field_name: str,
    max_length: int,
    question_number: int | None,
    issues: _IssueList,
) -> str | None:
    """Lit un champ texte, sans espaces autour, non vide et pas trop long.

    Un champ absent ou `null` donne None (son absence éventuelle est
    signalée par `_check_fields`). Un nombre ou une liste n'est jamais
    converti en texte.

    Args:
        document: Objet JSON contrôlé.
        field_name: Champ à lire.
        max_length: Longueur maximale, après retrait des espaces.
        question_number: Numéro de la question, ou None pour le QCM.
        issues: Erreurs, complétées ici.

    Returns:
        Le texte, ou None s'il est absent ou refusé.
    """
    value = document.get(field_name)
    text = _checked_text(
        value, field_name, max_length, question_number, None, issues
    )
    logger.debug("Text field %s read", field_name)
    return text


def _checked_text(
    value: Any,
    field_name: str,
    max_length: int,
    question_number: int | None,
    item_number: int | None,
    issues: _IssueList,
) -> str | None:
    """Contrôle une valeur texte : type, contenu et longueur.

    La même règle sert aux champs et aux éléments des listes `answers` et
    `correct`. Une valeur absente (None) n'est pas une erreur ici.

    Args:
        value: Valeur lue dans le JSON (None si absente).
        field_name: Champ d'où vient la valeur.
        max_length: Longueur maximale, après retrait des espaces.
        question_number: Numéro de la question, ou None.
        item_number: Rang dans la liste, ou None pour un champ simple.
        issues: Erreurs, complétées ici.

    Returns:
        Le texte sans espaces autour, ou None s'il est absent ou refusé.
    """
    problem = None if value is None else _text_problem(value, max_length)
    if problem is None:
        text = value.strip() if value is not None else None
    else:
        issues.add(
            problem.format(field=field_name, max_length=max_length),
            question_number,
            field_name,
            item_number,
        )
        text = None
    logger.debug("Text value of %s checked", field_name)
    return text


def _text_problem(value: Any, max_length: int) -> str | None:
    """Donne le message d'une valeur qui n'est pas un texte acceptable.

    Un nombre, une liste ou un booléen n'est jamais converti en texte ; un
    texte fait seulement d'espaces est vide.

    Args:
        value: Valeur lue dans le JSON, non None.
        max_length: Longueur maximale, après retrait des espaces.

    Returns:
        Le message à formater (`field`, `max_length`), ou None si la
        valeur est acceptée.
    """
    if not isinstance(value, str):
        problem = messages.QUIZ_IMPORT_TEXT_EXPECTED_ISSUE
    elif not value.strip():
        problem = messages.QUIZ_IMPORT_EMPTY_TEXT_ISSUE
    elif len(value.strip()) > max_length:
        problem = messages.QUIZ_IMPORT_TEXT_TOO_LONG_ISSUE
    else:
        problem = None
    logger.debug("Text problem found: %s", problem is not None)
    return problem


def _pass_threshold(document: dict[str, Any], issues: _IssueList) -> int:
    """Lit le seuil de réussite : un entier de 0 à 100, 70 par défaut.

    `true`, `70.5` ou `"70"` sont refusés : un seuil n'est jamais deviné.
    Le seuil est copié dans `quizzes.pass_threshold`, que lit la notation.

    Args:
        document: Objet JSON du QCM.
        issues: Erreurs, complétées ici.

    Returns:
        Le seuil, ou la valeur par défaut s'il est absent ou refusé.
    """
    value = document.get(PASS_THRESHOLD_FIELD)
    if value is None:
        threshold = DEFAULT_PASS_THRESHOLD
    elif isinstance(value, bool) or not isinstance(value, int):
        issues.add(
            messages.QUIZ_IMPORT_INTEGER_EXPECTED_ISSUE.format(
                field=PASS_THRESHOLD_FIELD
            ),
            field_name=PASS_THRESHOLD_FIELD,
        )
        threshold = DEFAULT_PASS_THRESHOLD
    elif not MIN_PASS_THRESHOLD <= value <= MAX_PASS_THRESHOLD:
        issues.add(
            messages.QUIZ_IMPORT_THRESHOLD_RANGE_ISSUE,
            field_name=PASS_THRESHOLD_FIELD,
        )
        threshold = DEFAULT_PASS_THRESHOLD
    else:
        threshold = value
    logger.debug("Pass threshold read")
    return threshold


def _boolean(
    document: dict[str, Any],
    field_name: str,
    default: bool,
    question_number: int | None,
    issues: _IssueList,
) -> bool:
    """Lit un champ `true` ou `false`, avec sa valeur par défaut.

    `0`, `1` ou `"true"` sont refusés : seul un vrai booléen JSON est
    accepté.

    Args:
        document: Objet JSON contrôlé.
        field_name: Champ à lire.
        default: Valeur si le champ est absent, `null` ou refusé.
        question_number: Numéro de la question, ou None pour le QCM.
        issues: Erreurs, complétées ici.

    Returns:
        La valeur du champ, ou la valeur par défaut.
    """
    value = document.get(field_name)
    if value is None:
        flag = default
    elif isinstance(value, bool):
        flag = value
    else:
        issues.add(
            messages.QUIZ_IMPORT_BOOLEAN_EXPECTED_ISSUE.format(
                field=field_name
            ),
            question_number,
            field_name,
        )
        flag = default
    logger.debug("Boolean field %s read", field_name)
    return flag


def _questions(
    document: dict[str, Any], issues: _IssueList
) -> tuple[ValidQuestion, ...]:
    """Contrôle chaque question, puis l'unicité de leurs énoncés.

    Les questions gardent l'ordre du fichier, qui sera leur position.
    Deux questions au même énoncé sont refusées.

    Args:
        document: Objet JSON du QCM.
        issues: Erreurs, complétées ici.

    Returns:
        Les questions valides, dans l'ordre (les questions refusées sont
        omises : le QCM entier est alors refusé).
    """
    questions = [
        _question(raw_question, number, issues)
        for number, raw_question in enumerate(
            _question_list(document, issues), start=1
        )
    ]
    _check_duplicate_questions(questions, issues)
    logger.debug("Questions checked: %d", len(questions))
    return tuple(question for question in questions if question is not None)


def _question_list(document: dict[str, Any], issues: _IssueList) -> list[Any]:
    """Lit la liste `questions` : une liste de 1 à `MAX_QUESTIONS` éléments.

    Une liste trop longue n'est pas analysée plus loin, pour borner le
    travail fait sur un fichier refusé.

    Args:
        document: Objet JSON du QCM.
        issues: Erreurs, complétées ici.

    Returns:
        Les éléments à contrôler un par un (liste vide si la liste est
        absente ou refusée).
    """
    raw_questions = document.get(QUESTIONS_FIELD)
    if raw_questions is None:
        raw_questions = []
    elif not isinstance(raw_questions, list):
        issues.add(
            messages.QUIZ_IMPORT_LIST_EXPECTED_ISSUE.format(
                field=QUESTIONS_FIELD
            ),
            field_name=QUESTIONS_FIELD,
        )
        raw_questions = []
    elif not raw_questions:
        issues.add(
            messages.QUIZ_IMPORT_NO_QUESTIONS_ISSUE, field_name=QUESTIONS_FIELD
        )
    elif len(raw_questions) > MAX_QUESTIONS:
        issues.add(
            messages.QUIZ_IMPORT_TOO_MANY_QUESTIONS_ISSUE.format(
                count=len(raw_questions), max_questions=MAX_QUESTIONS
            ),
            field_name=QUESTIONS_FIELD,
        )
        raw_questions = []
    else:
        logger.debug("Question count accepted: %d", len(raw_questions))
    return raw_questions


def _question(
    raw_question: Any, question_number: int, issues: _IssueList
) -> ValidQuestion | None:
    """Contrôle une question : énoncé, type, code, leçon et réponses.

    Les erreurs de la question portent son numéro (1 pour la première), pour
    que l'administrateur la retrouve dans le fichier.

    Args:
        raw_question: Élément de la liste `questions`.
        question_number: Numéro de la question.
        issues: Erreurs, complétées ici.

    Returns:
        La question contrôlée, ou None si elle est refusée.
    """
    errors_before = len(issues.items)
    if isinstance(raw_question, dict):
        question = _question_from_object(raw_question, question_number, issues)
    else:
        issues.add(messages.QUIZ_IMPORT_OBJECT_EXPECTED_ISSUE, question_number)
        question = None
    logger.debug("Question %d checked", question_number)
    return question if len(issues.items) == errors_before else None


def _question_from_object(
    raw_question: dict[str, Any], question_number: int, issues: _IssueList
) -> ValidQuestion:
    """Lit chaque champ d'une question, en relevant toutes ses erreurs.

    Les champs sont lus même quand l'un d'eux est refusé, pour signaler
    toutes les erreurs de la question en une fois.

    Args:
        raw_question: Objet JSON de la question.
        question_number: Numéro de la question.
        issues: Erreurs, complétées ici.

    Returns:
        La question lue ; elle n'est valide que si aucune erreur n'a été
        ajoutée (l'appelant le vérifie).
    """
    _check_fields(
        raw_question,
        QUESTION_REQUIRED_FIELDS,
        QUESTION_OPTIONAL_FIELDS,
        question_number,
        issues,
    )
    text, lesson_title = (
        _text(raw_question, field_name, max_length, question_number, issues)
        for field_name, max_length in (
            (QUESTION_TEXT_FIELD, MAX_QUESTION_LENGTH),
            (LESSON_FIELD, MAX_LESSON_TITLE_LENGTH),
        )
    )
    is_multiple = _boolean(
        raw_question, MULTIPLE_FIELD, False, question_number, issues
    )
    answers, correct_flags = _answers_and_correct(
        raw_question, is_multiple, question_number, issues
    )
    code_snippet = _code_snippet(raw_question, question_number, issues)
    logger.debug("Fields of question %d read", question_number)
    return ValidQuestion(
        text, is_multiple, code_snippet, lesson_title, answers, correct_flags
    )


def _code_snippet(
    raw_question: dict[str, Any], question_number: int, issues: _IssueList
) -> str | None:
    """Lit le code facultatif d'une question, gardé tel quel.

    Contrairement aux autres textes, son indentation est conservée : seuls
    les retours à la ligne de fin sont retirés. Il est affiché comme du
    texte, jamais exécuté ni interprété comme du HTML.

    Args:
        raw_question: Objet JSON de la question.
        question_number: Numéro de la question.
        issues: Erreurs, complétées ici.

    Returns:
        Le code, ou None s'il est absent ou refusé.
    """
    value = raw_question.get(CODE_FIELD)
    checked = _checked_text(
        value, CODE_FIELD, MAX_CODE_LENGTH, question_number, None, issues
    )
    code_snippet = value.rstrip() if checked is not None else None
    logger.debug("Code snippet of question %d read", question_number)
    return code_snippet


def _answers_and_correct(
    raw_question: dict[str, Any],
    is_multiple: bool,
    question_number: int,
    issues: _IssueList,
) -> tuple[tuple[str, ...], tuple[bool, ...]]:
    """Contrôle les réponses proposées et les bonnes réponses d'une question.

    Les bonnes réponses sont des libellés repris à l'identique de
    `answers`. Une question à choix unique en a exactement une, une question
    à choix multiples au moins une.

    Args:
        raw_question: Objet JSON de la question.
        is_multiple: True pour une question à choix multiples.
        question_number: Numéro de la question.
        issues: Erreurs, complétées ici.

    Returns:
        Les réponses, et pour chacune si elle est bonne (deux tuples vides
        si les réponses sont refusées).
    """
    answers = _text_list(raw_question, ANSWERS_FIELD, question_number, issues)
    correct = _text_list(raw_question, CORRECT_FIELD, question_number, issues)
    if answers is None or correct is None:
        logger.debug("Answers of question %d not compared", question_number)
        return (), ()
    else:
        _check_answer_count(answers, question_number, issues)
    _check_correct_answers(
        answers, correct, is_multiple, question_number, issues
    )
    correct_flags = tuple(answer in correct for answer in answers)
    logger.debug("Answers of question %d checked", question_number)
    return tuple(answers), correct_flags


def _text_list(
    raw_question: dict[str, Any],
    field_name: str,
    question_number: int,
    issues: _IssueList,
) -> list[str] | None:
    """Lit une liste de textes (`answers` ou `correct`), sans doublon.

    Chaque élément est contrôlé comme un texte, avec son rang ; un même
    texte écrit deux fois est refusé.

    Args:
        raw_question: Objet JSON de la question.
        field_name: `answers` ou `correct`.
        question_number: Numéro de la question.
        issues: Erreurs, complétées ici.

    Returns:
        Les textes, dans l'ordre, ou None si la liste est absente ou si un
        élément est refusé.
    """
    raw_items = raw_question.get(field_name)
    errors_before = len(issues.items)
    if raw_items is None:
        texts = None
    elif isinstance(raw_items, list):
        texts = [
            _list_item(item, field_name, question_number, rank, issues)
            for rank, item in enumerate(raw_items, start=1)
        ]
        _check_duplicate_items(texts, field_name, question_number, issues)
    else:
        issues.add(
            messages.QUIZ_IMPORT_LIST_EXPECTED_ISSUE.format(field=field_name),
            question_number,
            field_name,
        )
        texts = None
    logger.debug("List %s of question %d read", field_name, question_number)
    return texts if len(issues.items) == errors_before else None


def _list_item(
    item: Any,
    field_name: str,
    question_number: int,
    rank: int,
    issues: _IssueList,
) -> str | None:
    """Contrôle un élément de `answers` ou de `correct`.

    Un `null` dans la liste n'est pas une réponse : il est refusé, jamais
    ignoré. Les autres valeurs suivent la règle des textes.

    Args:
        item: Élément de la liste.
        field_name: `answers` ou `correct`.
        question_number: Numéro de la question.
        rank: Rang de l'élément dans la liste, à partir de 1.
        issues: Erreurs, complétées ici.

    Returns:
        Le texte, ou None s'il est refusé.
    """
    if item is None:
        issues.add(
            messages.QUIZ_IMPORT_TEXT_EXPECTED_ISSUE.format(field=field_name),
            question_number,
            field_name,
            rank,
        )
        text = None
    else:
        text = _checked_text(
            item, field_name, MAX_ANSWER_LENGTH, question_number, rank, issues
        )
    logger.debug("Item %d of %s checked", rank, field_name)
    return text


def _check_duplicate_items(
    texts: list[str | None],
    field_name: str,
    question_number: int,
    issues: _IssueList,
) -> None:
    """Refuse un même texte écrit deux fois dans `answers` ou `correct`.

    Deux réponses identiques rendraient la bonne réponse ambiguë ; chaque
    répétition est signalée à son rang.

    Args:
        texts: Textes de la liste (None pour un élément refusé).
        field_name: `answers` ou `correct`.
        question_number: Numéro de la question.
        issues: Erreurs, complétées ici.

    Returns:
        None
    """
    seen: set[str] = set()
    message = (
        messages.QUIZ_IMPORT_DUPLICATE_ANSWER_ISSUE
        if field_name == ANSWERS_FIELD
        else messages.QUIZ_IMPORT_DUPLICATE_CORRECT_ISSUE
    )
    for rank, text in enumerate(texts, start=1):
        if text is not None and text in seen:
            issues.add(
                message.format(answer=text), question_number, field_name, rank
            )
        else:
            seen.add(text)
    logger.debug("Duplicates checked in %s", field_name)


def _check_answer_count(
    answers: list[str], question_number: int, issues: _IssueList
) -> None:
    """Vérifie qu'une question propose entre 2 et 10 réponses.

    Une seule réponse ne laisse aucun choix ; au-delà de dix, la question
    devient illisible à l'écran.

    Args:
        answers: Réponses proposées.
        question_number: Numéro de la question.
        issues: Erreurs, complétées ici.

    Returns:
        None
    """
    if MIN_ANSWERS <= len(answers) <= MAX_ANSWERS:
        logger.debug("Answer count accepted")
    else:
        issues.add(
            messages.QUIZ_IMPORT_ANSWER_COUNT_ISSUE.format(
                min_answers=MIN_ANSWERS,
                max_answers=MAX_ANSWERS,
                count=len(answers),
            ),
            question_number,
            ANSWERS_FIELD,
        )


def _check_correct_answers(
    answers: list[str],
    correct: list[str],
    is_multiple: bool,
    question_number: int,
    issues: _IssueList,
) -> None:
    """Vérifie que chaque bonne réponse est proposée, et leur nombre.

    Le nombre respecte la règle de notation existante : exactement une
    bonne réponse pour un choix unique (un trigger de la base l'impose
    aussi), au moins une pour un choix multiple.

    Args:
        answers: Réponses proposées.
        correct: Bonnes réponses indiquées.
        is_multiple: True pour une question à choix multiples.
        question_number: Numéro de la question.
        issues: Erreurs, complétées ici.

    Returns:
        None
    """
    _check_correct_are_proposed(answers, correct, question_number, issues)
    if not correct:
        issues.add(
            messages.QUIZ_IMPORT_NO_CORRECT_ISSUE,
            question_number,
            CORRECT_FIELD,
        )
    elif not is_multiple and len(correct) != 1:
        issues.add(
            messages.QUIZ_IMPORT_SINGLE_CHOICE_ISSUE.format(
                count=len(correct)
            ),
            question_number,
            CORRECT_FIELD,
        )
    else:
        logger.debug("Correct answer count accepted")


def _check_correct_are_proposed(
    answers: list[str],
    correct: list[str],
    question_number: int,
    issues: _IssueList,
) -> None:
    """Refuse une bonne réponse qui ne figure pas dans `answers`.

    La comparaison est exacte (après retrait des espaces autour) : une
    bonne réponse n'est jamais rapprochée d'une réponse voisine.

    Args:
        answers: Réponses proposées.
        correct: Bonnes réponses indiquées.
        question_number: Numéro de la question.
        issues: Erreurs, complétées ici.

    Returns:
        None
    """
    for rank, answer in enumerate(correct, start=1):
        if answer in answers:
            logger.debug("Correct answer %d found in answers", rank)
        else:
            issues.add(
                messages.QUIZ_IMPORT_UNKNOWN_CORRECT_ISSUE.format(
                    answer=answer
                ),
                question_number,
                CORRECT_FIELD,
                rank,
            )


def _check_duplicate_questions(
    questions: list[ValidQuestion | None], issues: _IssueList
) -> None:
    """Refuse deux questions au même énoncé dans un QCM.

    Un énoncé répété est presque toujours un copier-coller oublié ; la
    répétition est signalée avec le numéro de la première question.

    Args:
        questions: Questions contrôlées (None pour une question refusée).
        issues: Erreurs, complétées ici.

    Returns:
        None
    """
    first_number_by_text: dict[str, int] = {}
    for number, question in enumerate(questions, start=1):
        if question is None:
            logger.debug("Refused question %d not compared", number)
        elif question.text in first_number_by_text:
            issues.add(
                messages.QUIZ_IMPORT_DUPLICATE_QUESTION_ISSUE.format(
                    other_number=first_number_by_text[question.text]
                ),
                number,
                QUESTION_TEXT_FIELD,
            )
        else:
            first_number_by_text[question.text] = number


def _check_course(
    connection: sqlite3.Connection,
    course_value: str,
    quiz: ValidQuiz | None,
    issues: _IssueList,
) -> sqlite3.Row | None:
    """Contrôle le cours : il existe, nul ne l'a commencé, titre libre.

    Le cours est relu en base. Un QCM s'ajoute à un brouillon ou à un cours
    publié qu'aucun élève n'a commencé, jamais deux fois sous un titre.

    Args:
        connection: Connexion ouverte sur la base.
        course_value: Identifiant du cours, tel qu'envoyé.
        quiz: QCM contrôlé, ou None s'il est refusé (titre non comparé).
        issues: Erreurs, complétées ici.

    Returns:
        La ligne du cours s'il existe, sinon None.
    """
    course = _read_course(connection, course_value, issues)
    if course is not None and course["is_started"]:
        issues.add(messages.QUIZ_IMPORT_STARTED_COURSE_ISSUE)
    else:
        logger.debug("Quiz import course missing or not started")
    if (
        course is not None
        and quiz is not None
        and _title_used(connection, course["id"], quiz.title)
    ):
        issues.add(
            messages.QUIZ_IMPORT_DUPLICATE_TITLE_ISSUE.format(
                title=quiz.title
            ),
            field_name=TITLE_FIELD,
        )
    else:
        logger.debug("Quiz title free or not compared")
    return course


def _read_course(
    connection: sqlite3.Connection, course_value: str, issues: _IssueList
) -> sqlite3.Row | None:
    """Relit en base le cours dont l'identifiant vient du formulaire.

    Seul un identifiant en chiffres ASCII, de longueur raisonnable, est lu ;
    une autre valeur (requête fabriquée) donne un cours inconnu.

    Args:
        connection: Connexion ouverte sur la base.
        course_value: Identifiant du cours, tel qu'envoyé.
        issues: Erreurs, complétées ici si le cours manque ou est inconnu.

    Returns:
        La ligne du cours, ou None.
    """
    digits = course_value.strip()
    is_identifier = (
        digits.isascii()
        and digits.isdecimal()
        and len(digits) <= MAX_INTEGER_DIGITS
    )
    if not digits:
        issues.add(messages.QUIZ_IMPORT_MISSING_COURSE_ISSUE)
        course = None
    elif is_identifier:
        course = connection.execute(
            load_query("courses/get_course_with_student_activity_by_id"),
            {"id": int(digits)},
        ).fetchone()
    else:
        course = None
    if digits and course is None:
        issues.add(messages.QUIZ_IMPORT_UNKNOWN_COURSE_ISSUE)
    else:
        logger.debug("Course read from the form value")
    return course


def _title_used(
    connection: sqlite3.Connection, course_id: int, title: str
) -> bool:
    """Indique si le cours a déjà un QCM de ce titre exact.

    Ce contrôle sert au bilan ; la requête d'insertion le refait au moment
    de l'écriture, pour qu'un import simultané ne passe pas entre les deux.

    Args:
        connection: Connexion ouverte sur la base.
        course_id: Identifiant du cours.
        title: Titre du QCM, sans espaces autour.

    Returns:
        True si le titre est déjà pris dans ce cours.
    """
    quizzes = connection.execute(
        load_query("qcm/list_quizzes_by_course"), {"course_id": course_id}
    ).fetchall()
    is_used = any(quiz["title"] == title for quiz in quizzes)
    logger.debug("Quiz title already used in the course: %s", is_used)
    return is_used


def _course_lessons(
    connection: sqlite3.Connection, course_id: int
) -> list[sqlite3.Row]:
    """Lit les leçons d'un cours, avec leur type et leur bloc.

    Les leçons normales ont une position dans le parcours ; les leçons
    spéciales (rattrapage, bonus) n'en ont pas.

    Args:
        connection: Connexion ouverte sur la base.
        course_id: Identifiant du cours.

    Returns:
        Les leçons du cours (`id`, `position`, `title`, `kind`…).
    """
    logger.debug("Lessons of course %d read", course_id)
    return connection.execute(
        load_query("lessons/list_lessons_by_course"), {"course_id": course_id}
    ).fetchall()


def _resolve_lessons(
    lessons: list[sqlite3.Row], quiz: ValidQuiz, issues: _IssueList
) -> _Placement:
    """Trouve la leçon de `after_lesson` et celle de chaque question.

    Une leçon est désignée par son titre exact, qui doit être unique dans
    le cours. Le QCM ne peut suivre qu'une leçon du parcours.

    Args:
        lessons: Leçons du cours.
        quiz: QCM contrôlé.
        issues: Erreurs, complétées ici.

    Returns:
        Les identifiants de leçon trouvés (None si absent ou refusé).
    """
    after_lesson = _placement_lesson(lessons, quiz.after_lesson, issues)
    question_lessons = tuple(
        _find_lesson(
            lessons, question.lesson_title, number, LESSON_FIELD, issues
        )
        for number, question in enumerate(quiz.questions, start=1)
    )
    logger.debug("Lessons resolved for %d questions", len(question_lessons))
    return _Placement(
        after_lesson["id"] if after_lesson is not None else None,
        tuple(lesson["id"] if lesson else None for lesson in question_lessons),
    )


def _placement_lesson(
    lessons: list[sqlite3.Row], title: str | None, issues: _IssueList
) -> sqlite3.Row | None:
    """Trouve la leçon après laquelle placer le QCM.

    Ce doit être une leçon normale, qui a un bloc dans le parcours : une
    leçon de rattrapage ou bonus est hors du parcours.

    Args:
        lessons: Leçons du cours.
        title: Valeur de `after_lesson`, ou None.
        issues: Erreurs, complétées ici.

    Returns:
        La leçon, ou None si `after_lesson` est absent ou refusé.
    """
    lesson = _find_lesson(lessons, title, None, AFTER_LESSON_FIELD, issues)
    if lesson is None or (
        lesson["kind"] == NORMAL_LESSON_KIND and lesson["position"] is not None
    ):
        logger.debug("Quiz placement lesson accepted")
    else:
        issues.add(
            messages.QUIZ_IMPORT_SPECIAL_LESSON_ISSUE.format(title=title),
            field_name=AFTER_LESSON_FIELD,
        )
        lesson = None
    return lesson


def _find_lesson(
    lessons: list[sqlite3.Row],
    title: str | None,
    question_number: int | None,
    field_name: str,
    issues: _IssueList,
) -> sqlite3.Row | None:
    """Cherche la leçon du cours qui porte exactement ce titre.

    Un titre absent ne désigne aucune leçon. Un titre inconnu ou porté par
    plusieurs leçons est une erreur : le QCM ne choisit jamais au hasard.

    Args:
        lessons: Leçons du cours.
        title: Titre cité par le fichier, ou None.
        question_number: Numéro de la question, ou None pour le QCM.
        field_name: `after_lesson` ou `lesson`.
        issues: Erreurs, complétées ici.

    Returns:
        La leçon trouvée, ou None.
    """
    matches = [lesson for lesson in lessons if lesson["title"] == title]
    if title is None:
        lesson = None
    elif len(matches) == 1:
        lesson = matches[0]
    else:
        message = (
            messages.QUIZ_IMPORT_AMBIGUOUS_LESSON_ISSUE
            if matches
            else messages.QUIZ_IMPORT_UNKNOWN_LESSON_ISSUE
        )
        issues.add(message.format(title=title), question_number, field_name)
        lesson = None
    logger.debug("Lesson lookup for %s done", field_name)
    return lesson


def _store_quiz(
    connection: sqlite3.Connection, course_id: int, quiz: ValidQuiz
) -> tuple[int, int, bool]:
    """Enregistre le QCM, son bloc, ses questions et ses choix, tout ou rien.

    Le QCM est inséré en premier, ce qui prend le verrou d'écriture et
    revérifie que personne n'a commencé le cours : les leçons sont ensuite
    relues, le bloc placé, puis les élèves du cours publié sont notifiés.
    Toute erreur annule la transaction entière.

    Args:
        connection: Connexion ouverte sur la base.
        course_id: Cours de destination, déjà contrôlé.
        quiz: QCM contrôlé.

    Returns:
        L'identifiant du QCM, la position de son bloc et s'il est le QCM
        final.

    Raises:
        QuizImportConflictError: Si un élève a commencé le cours depuis.
        QuizImportStorageError: Si le cours a changé depuis les contrôles.
        sqlite3.Error: Si une insertion échoue (rien n'est enregistré).
    """
    with connection:
        quiz_id = _insert_quiz(connection, course_id, quiz)
        placement = _current_placement(connection, course_id, quiz)
        position, is_final = _place_quiz_step(
            connection, course_id, quiz_id, placement.after_lesson_id
        )
        _insert_questions(connection, quiz_id, quiz, placement)
        _notify_course_students(connection, course_id, quiz.title)
    logger.info(
        "Quiz %d imported in course %d: %d questions",
        quiz_id,
        course_id,
        len(quiz.questions),
    )
    return quiz_id, position, is_final


def _notify_course_students(
    connection: sqlite3.Connection, course_id: int, quiz_title: str
) -> None:
    """Notifie les élèves qui ont déjà accès au cours publié.

    La requête ne sélectionne que les élèves de `student_courses`. Pour un
    brouillon, aucun destinataire n'est trouvé ; pour un cours publié, les
    notifications sont enregistrées avec l'import dans la même transaction.

    Args:
        connection: Connexion, dans la transaction de l'import.
        course_id: Identifiant du cours contenant le nouveau QCM.
        quiz_title: Titre du QCM importé.

    Returns:
        None

    Raises:
        sqlite3.Error: Si les notifications ne peuvent pas être enregistrées.
    """
    cursor = connection.execute(
        load_query("notifications/insert_quiz_added_notifications_by_course"),
        {
            "course_id": course_id,
            "title": messages.QUIZ_ADDED_NOTIFICATION_TITLE.format(
                title=quiz_title
            ),
            "message": messages.QUIZ_ADDED_NOTIFICATION_MESSAGE,
        },
    )
    logger.info(
        "Quiz import notifications created for %d student(s)",
        cursor.rowcount,
    )


def _current_placement(
    connection: sqlite3.Connection, course_id: int, quiz: ValidQuiz
) -> _Placement:
    """Résout de nouveau les leçons, dans la transaction de l'écriture.

    Les leçons ont pu changer depuis les contrôles du bilan : seule cette
    lecture, faite sous le verrou d'écriture, sert à enregistrer le QCM.

    Args:
        connection: Connexion, dans la transaction de l'import.
        course_id: Cours du QCM.
        quiz: QCM contrôlé.

    Returns:
        Les leçons du QCM et de ses questions.

    Raises:
        QuizImportStorageError: Si une leçon citée n'est plus résolue.
    """
    issues = _IssueList()
    placement = _resolve_lessons(
        _course_lessons(connection, course_id), quiz, issues
    )
    if issues.items:
        logger.warning("Quiz import: course lessons changed meanwhile")
        raise QuizImportStorageError(messages.QUIZ_IMPORT_COURSE_CHANGED_ERROR)
    else:
        logger.debug("Placement confirmed in the transaction")
    return placement


def _insert_quiz(
    connection: sqlite3.Connection, course_id: int, quiz: ValidQuiz
) -> int:
    """Insère le QCM si le cours, son titre et ses élèves le permettent.

    Première écriture de la transaction, la requête prend le verrou
    d'écriture puis vérifie le cours, l'unicité du titre et l'absence
    d'activité d'élève : une première leçon terminée ou une tentative
    concurrente ne peut pas passer entre le bilan et l'écriture.

    Args:
        connection: Connexion, dans la transaction de l'import.
        course_id: Cours de destination.
        quiz: QCM contrôlé.

    Returns:
        L'identifiant du QCM créé.

    Raises:
        QuizImportConflictError: Si un élève a commencé le cours depuis.
        QuizImportStorageError: Si le titre a été pris ou le cours supprimé.
    """
    cursor = connection.execute(
        load_query("qcm/insert_quiz_unless_title_used_or_course_started"),
        {
            "course_id": course_id,
            "title": quiz.title,
            "pass_threshold": quiz.pass_threshold,
            "is_retakable": int(quiz.is_retakable),
        },
    )
    if cursor.rowcount == 1:
        logger.debug("Quiz row inserted")
    else:
        _raise_quiz_refusal(connection, course_id)
    return cursor.lastrowid


def _raise_quiz_refusal(
    connection: sqlite3.Connection, course_id: int
) -> None:
    """Lève l'erreur d'un QCM refusé à l'écriture (motif relu sous verrou).

    Args:
        connection: Connexion dont la transaction détient le verrou.
        course_id: Cours de destination.

    Returns:
        None

    Raises:
        QuizImportConflictError: Si un élève a commencé le cours depuis.
        QuizImportStorageError: Si le titre a été pris ou le cours supprimé.
    """
    course = connection.execute(
        load_query("courses/get_course_with_student_activity_by_id"),
        {"id": course_id},
    ).fetchone()
    if course is not None and course["is_started"]:
        logger.warning("Quiz import: course started by a student meanwhile")
        raise QuizImportConflictError(
            messages.QUIZ_IMPORT_COURSE_STARTED_MEANWHILE_ERROR
        )
    else:
        logger.warning("Quiz import: title taken or course missing meanwhile")
        raise QuizImportStorageError(messages.QUIZ_IMPORT_COURSE_CHANGED_ERROR)


def _place_quiz_step(
    connection: sqlite3.Connection,
    course_id: int,
    quiz_id: int,
    after_lesson_id: int | None,
) -> tuple[int, bool]:
    """Place le bloc du QCM dans le parcours du cours.

    Sans `after_lesson`, le QCM devient le dernier bloc, donc le QCM final.
    Sinon il se place juste après le bloc de la leçon, et les blocs suivants
    sont renumérotés : `course_steps` est réécrit dans la transaction.

    Args:
        connection: Connexion, dans la transaction de l'import.
        course_id: Cours du QCM.
        quiz_id: QCM à placer.
        after_lesson_id: Leçon après laquelle placer le QCM, ou None.

    Returns:
        La position du bloc du QCM, et True s'il est le dernier bloc.
    """
    steps = [
        (step["lesson_id"], step["quiz_id"])
        for step in connection.execute(
            load_query("steps/list_course_steps_by_course"),
            {"course_id": course_id},
        ).fetchall()
        if step["position"] is not None
    ]
    if after_lesson_id is None:
        steps.append((None, quiz_id))
        position = len(steps)
        _insert_step(connection, course_id, position, (None, quiz_id))
    else:
        position = steps.index((after_lesson_id, None)) + 2
        steps.insert(position - 1, (None, quiz_id))
        _rewrite_steps(connection, course_id, steps)
    logger.debug("Quiz step placed at position %d", position)
    return position, position == len(steps)


def _rewrite_steps(
    connection: sqlite3.Connection,
    course_id: int,
    steps: list[tuple[int | None, int | None]],
) -> None:
    """Réécrit tous les blocs d'un cours dans le nouvel ordre.

    C'est la façon documentée de réordonner un cours : supprimer ses blocs
    puis les réinsérer, dans la même transaction (aucune table ne
    référence `course_steps`).

    Args:
        connection: Connexion, dans la transaction de l'import.
        course_id: Cours à réordonner.
        steps: Blocs dans le nouvel ordre : (leçon, QCM), l'un des deux.

    Returns:
        None
    """
    connection.execute(
        load_query("steps/delete_course_steps_by_course"),
        {"course_id": course_id},
    )
    for position, step in enumerate(steps, start=1):
        _insert_step(connection, course_id, position, step)
    logger.debug("Course steps rewritten: %d", len(steps))


def _insert_step(
    connection: sqlite3.Connection,
    course_id: int,
    position: int,
    step: tuple[int | None, int | None],
) -> None:
    """Insère un bloc du parcours : une leçon ou un QCM.

    La base vérifie que le bloc désigne une leçon normale ou un QCM du même
    cours, et qu'aucun autre bloc n'occupe la position.

    Args:
        connection: Connexion, dans la transaction de l'import.
        course_id: Cours du bloc.
        position: Position du bloc, à partir de 1.
        step: (identifiant de leçon, identifiant de QCM), l'un des deux.

    Returns:
        None
    """
    lesson_id, quiz_id = step
    connection.execute(
        load_query("steps/insert_course_step"),
        {
            "course_id": course_id,
            "position": position,
            "lesson_id": lesson_id,
            "quiz_id": quiz_id,
        },
    )
    logger.debug("Course step %d inserted", position)


def _insert_questions(
    connection: sqlite3.Connection,
    quiz_id: int,
    quiz: ValidQuiz,
    placement: _Placement,
) -> None:
    """Insère les questions et leurs choix, dans l'ordre du fichier.

    La position de chaque question et de chaque choix est son rang dans le
    fichier, à partir de 1. La leçon reliée vient de `placement`.

    Args:
        connection: Connexion, dans la transaction de l'import.
        quiz_id: QCM des questions.
        quiz: QCM contrôlé.
        placement: Leçon reliée à chaque question.

    Returns:
        None
    """
    for position, (question, lesson_id) in enumerate(
        zip(quiz.questions, placement.question_lesson_ids), start=1
    ):
        question_id = connection.execute(
            load_query("qcm/insert_question"),
            {
                "quiz_id": quiz_id,
                "position": position,
                "text": question.text,
                "code_snippet": question.code_snippet,
                "is_multiple": int(question.is_multiple),
                "lesson_id": lesson_id,
            },
        ).lastrowid
        connection.executemany(
            load_query("qcm/insert_option"),
            _option_parameters(question_id, question),
        )
    logger.debug("Questions inserted: %d", len(quiz.questions))


def _option_parameters(
    question_id: int, question: ValidQuestion
) -> list[dict[str, int | str]]:
    """Prépare les paramètres de `qcm/insert_option` pour chaque choix.

    `is_correct` vaut 1 pour une bonne réponse, 0 sinon ; la position est
    le rang du choix dans le fichier.

    Args:
        question_id: Question des choix.
        question: Question contrôlée.

    Returns:
        Les paramètres nommés, un dictionnaire par choix.
    """
    logger.debug("Option parameters prepared: %d", len(question.answers))
    return [
        {
            "question_id": question_id,
            "position": position,
            "text": answer,
            "is_correct": int(is_correct),
        }
        for position, (answer, is_correct) in enumerate(
            zip(question.answers, question.correct_flags), start=1
        )
    ]


def _build_report(
    course: sqlite3.Row | None,
    quiz: ValidQuiz | None,
    stored: tuple[int, int, bool] | None,
    issues: _IssueList,
) -> QuizImportReport:
    """Rassemble le bilan affiché après l'import.

    Le bilan est le même que le QCM soit créé ou refusé ; seul `quiz_id`
    les distingue. Il ne contient jamais les bonnes réponses.

    Args:
        course: Cours choisi, ou None.
        quiz: QCM contrôlé, ou None s'il est refusé.
        stored: (QCM, position, final) s'il a été enregistré, sinon None.
        issues: Erreurs collectées.

    Returns:
        Le bilan de l'import.
    """
    questions = quiz.questions if quiz else ()
    quiz_id, position, is_final = stored if stored else (None, None, False)
    logger.debug("Quiz import report built")
    return QuizImportReport(
        quiz_id=quiz_id,
        quiz_title=quiz.title if quiz else "",
        course_title=course["title"] if course else "",
        question_count=len(questions),
        answer_count=sum(len(question.answers) for question in questions),
        position=position,
        is_final=is_final,
        issues=tuple(issues.items),
    )


def list_quiz_courses() -> list[sqlite3.Row]:
    """Liste les cours, publiés ou en brouillon, et leur état pour l'import.

    Ce sont les choix du formulaire ; un cours déjà commencé (`is_started`)
    y est signalé et désactivé, mais le cours envoyé est de toute façon
    relu et contrôlé à l'import.

    Returns:
        Les cours (`id`, `title`, `is_published`, `is_started`…), par titre.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        courses = connection.execute(
            load_query("courses/list_courses")
        ).fetchall()
    logger.debug("Quiz import courses listed: %d", len(courses))
    return courses
