"""Import CSV des utilisateurs : lecture, validation, création des comptes."""

import csv
import io
import logging
import re
import secrets
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from enum import Enum

from flask import current_app
from werkzeug.security import generate_password_hash

from backend import messages
from common.data_query import load_query
from common.database import get_connection

logger = logging.getLogger(__name__)

EMAIL_COLUMN = "email"
FIRST_NAME_COLUMN = "prenom"
LAST_NAME_COLUMN = "nom"
GROUP_COLUMN = "groupe"
LEVEL_COLUMN = "niveau"
REQUIRED_COLUMNS = (
    EMAIL_COLUMN, FIRST_NAME_COLUMN, LAST_NAME_COLUMN, GROUP_COLUMN
)
OPTIONAL_COLUMNS = (LEVEL_COLUMN,)
ACCEPTED_FILE_EXTENSION = ".csv"
MAX_CSV_FILE_BYTES = 256 * 1024
MAX_CSV_DATA_ROWS = 200
MAX_EMAIL_LENGTH = 254
MAX_NAME_LENGTH = 100
# secrets.token_urlsafe(12) donne 16 caractères (96 bits d'aléa).
TEMPORARY_PASSWORD_BYTES = 12
COMMA = ","
SEMICOLON = ";"
# Volontairement simple : une partie locale, un @, un domaine avec un point.
EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")

STUDENT_LEVEL = 0
TEACHER_LEVEL = 1
ADMIN_LEVEL_VALUE = "2"
# Valeurs acceptées dans la colonne `niveau` : vide = étudiant.
IMPORTABLE_LEVELS = {"": STUDENT_LEVEL, "0": STUDENT_LEVEL, "1": TEACHER_LEVEL}


class ImportFileProblem(Enum):
    """Raisons du refus d'un fichier entier, avant toute ligne."""

    MISSING_FILE = "missing_file"
    NOT_CSV = "not_csv"
    TOO_LARGE = "too_large"
    EMPTY = "empty"
    NOT_UTF8 = "not_utf8"
    MALFORMED = "malformed"
    BAD_HEADER = "bad_header"
    NO_ROWS = "no_rows"
    TOO_MANY_ROWS = "too_many_rows"


class UserImportFileError(ValueError):
    """Fichier d'import refusé en entier : aucun compte n'est créé."""

    def __init__(self, problem: ImportFileProblem, message: str) -> None:
        """Garde la raison technique du refus et le message affiché.

        La raison sert à choisir le code HTTP et à journaliser sans donnée
        personnelle ; le message, en français, est affiché à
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
        logger.debug("User import file error built: %s", problem.name)


@dataclass(frozen=True)
class CsvLine:
    """Ligne de données du fichier, avant validation."""

    line_number: int
    fields: tuple[str, ...]


@dataclass(frozen=True)
class ValidUser:
    """Ligne valide, prête à être enregistrée."""

    line_number: int
    email: str
    first_name: str
    last_name: str
    level: int
    group_id: int | None
    group_name: str | None


@dataclass(frozen=True)
class ImportedUser:
    """Compte créé, avec le mot de passe temporaire à transmettre."""

    line_number: int
    email: str
    first_name: str
    last_name: str
    level: int
    group_name: str | None
    temporary_password: str


@dataclass(frozen=True)
class RejectedLine:
    """Ligne refusée et ses motifs, affichés à l'administrateur."""

    line_number: int
    email: str
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class UserImportReport:
    """Bilan d'un import : comptes créés et lignes refusées."""

    created_users: tuple[ImportedUser, ...]
    rejected_lines: tuple[RejectedLine, ...]


def import_users_from_csv(
    file_name: str, file_content: bytes
) -> UserImportReport:
    """Crée les comptes décrits par un fichier CSV et retourne le bilan.

    Le fichier est d'abord contrôlé en entier (taille, encodage, en-tête) :
    s'il est refusé, aucun compte n'est créé. Chaque ligne est ensuite
    validée ; les lignes valides sont enregistrées dans une seule
    transaction, avec un mot de passe temporaire et `must_change_password`
    à 1 (valeur par défaut du schéma), et les autres sont refusées avec
    leurs motifs.

    Args:
        file_name: Nom du fichier envoyé (son extension est vérifiée).
        file_content: Contenu brut du fichier.

    Returns:
        Le bilan de l'import.

    Raises:
        UserImportFileError: Si le fichier est refusé en entier.
        sqlite3.Error: Si la base ne peut pas être lue ou écrite ; aucun
            compte n'est alors créé.
    """
    header, csv_lines = read_csv_lines(file_name, file_content)
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        try:
            valid_users, rejected_lines = _validate_lines(
                connection, header, csv_lines
            )
            created_users = _create_accounts(connection, valid_users)
        except sqlite3.Error as err:
            logger.error("User import failed, no account created: %s", err)
            raise
    logger.info(
        "User import done: %d created, %d rejected",
        len(created_users),
        len(rejected_lines),
    )
    return UserImportReport(tuple(created_users), tuple(rejected_lines))


def read_csv_lines(
    file_name: str, file_content: bytes
) -> tuple[tuple[str, ...], list[CsvLine]]:
    """Lit le fichier CSV et contrôle ce qui le refuse en entier.

    Le séparateur est la virgule ou le point-virgule (export d'un tableur
    français), déduit de l'en-tête. Les lignes vides sont ignorées. Les
    noms de colonnes sont comparés sans casse ni espaces autour.

    Args:
        file_name: Nom du fichier envoyé.
        file_content: Contenu brut du fichier.

    Returns:
        Les noms de colonnes de l'en-tête et les lignes de données.

    Raises:
        UserImportFileError: Si le fichier est absent, trop gros, vide, mal
            encodé, mal formé, sans ligne, trop long ou si son en-tête est
            incorrect.
    """
    _check_file(file_name, file_content)
    text = _decode_text(file_content)
    table = _parse_table(text, _detect_delimiter(text))
    _check_not_empty(table)
    header = tuple(name.strip().lower() for name in table[0].fields)
    _check_header(header)
    data_lines = table[1:]
    _check_line_count(data_lines)
    logger.debug("CSV read: %d data lines", len(data_lines))
    return header, data_lines


def _check_file(file_name: str, file_content: bytes) -> None:
    """Refuse un fichier absent, d'une autre extension, trop gros ou vide.

    Args:
        file_name: Nom du fichier envoyé, vide si aucun fichier n'a été
            choisi.
        file_content: Contenu brut du fichier.

    Returns:
        None

    Raises:
        UserImportFileError: Si l'un de ces contrôles échoue.
    """
    if not file_name:
        problem = ImportFileProblem.MISSING_FILE
        message = messages.USER_IMPORT_MISSING_FILE_ERROR
    elif not file_name.lower().endswith(ACCEPTED_FILE_EXTENSION):
        problem = ImportFileProblem.NOT_CSV
        message = messages.USER_IMPORT_NOT_CSV_ERROR
    elif len(file_content) > MAX_CSV_FILE_BYTES:
        problem = ImportFileProblem.TOO_LARGE
        message = messages.USER_IMPORT_TOO_LARGE_ERROR.format(
            max_kilobytes=MAX_CSV_FILE_BYTES // 1024
        )
    elif not file_content.strip():
        problem = ImportFileProblem.EMPTY
        message = messages.USER_IMPORT_EMPTY_FILE_ERROR
    else:
        problem = None
        message = None
    if problem is None:
        logger.debug("CSV file accepted for reading")
    else:
        logger.warning("CSV file refused: %s", problem.name)
        raise UserImportFileError(problem, message)


def _decode_text(file_content: bytes) -> str:
    """Décode le fichier en UTF-8, avec ou sans BOM (export Excel).

    Args:
        file_content: Contenu brut du fichier.

    Returns:
        Le texte du fichier, sans BOM.

    Raises:
        UserImportFileError: Si le fichier n'est pas en UTF-8.
    """
    try:
        text = file_content.decode("utf-8-sig")
    except UnicodeDecodeError as err:
        logger.warning("CSV file refused: not UTF-8 (byte %d)", err.start)
        raise UserImportFileError(
            ImportFileProblem.NOT_UTF8, messages.USER_IMPORT_NOT_UTF8_ERROR
        ) from err
    logger.debug("CSV file decoded")
    return text


def _detect_delimiter(text: str) -> str:
    """Choisit le séparateur d'après la première ligne du fichier.

    Un tableur réglé en français enregistre souvent ses CSV avec des
    points-virgules : le plus fréquent des deux séparateurs l'emporte.

    Args:
        text: Texte du fichier.

    Returns:
        La virgule ou le point-virgule.
    """
    non_blank_lines = text.strip().splitlines()
    first_line = non_blank_lines[0] if non_blank_lines else ""
    if first_line.count(SEMICOLON) > first_line.count(COMMA):
        delimiter = SEMICOLON
    else:
        delimiter = COMMA
    logger.debug("CSV delimiter detected: %r", delimiter)
    return delimiter


def _parse_table(text: str, delimiter: str) -> list[CsvLine]:
    """Découpe le texte en lignes CSV, en ignorant les lignes vides.

    Le numéro gardé est celui de la ligne du fichier (en-tête = 1), pour
    que l'administrateur retrouve la ligne dans son tableur.

    Args:
        text: Texte du fichier, non vide.
        delimiter: Séparateur des colonnes.

    Returns:
        Les lignes non vides, en-tête compris.

    Raises:
        UserImportFileError: Si le CSV est mal formé (guillemet non fermé…).
    """
    reader = csv.reader(
        io.StringIO(text, newline=""), delimiter=delimiter, strict=True
    )
    table: list[CsvLine] = []
    try:
        for fields in reader:
            if any(field.strip() for field in fields):
                table.append(CsvLine(reader.line_num, tuple(fields)))
            else:
                logger.debug("Blank CSV line %d skipped", reader.line_num)
    except csv.Error as err:
        logger.warning(
            "CSV file refused: malformed at line %d", reader.line_num
        )
        raise UserImportFileError(
            ImportFileProblem.MALFORMED,
            messages.USER_IMPORT_MALFORMED_ERROR.format(
                line_number=reader.line_num
            ),
        ) from err
    logger.debug("CSV parsed: %d non-blank lines", len(table))
    return table


def _check_not_empty(table: list[CsvLine]) -> None:
    """Refuse un fichier sans aucune valeur, même s'il a des octets.

    Un fichier fait seulement d'un BOM, d'espaces ou de séparateurs
    (`;;;`) n'a ni en-tête ni ligne : il est traité comme vide.

    Args:
        table: Lignes non vides du fichier.

    Returns:
        None

    Raises:
        UserImportFileError: Si le fichier n'a aucune ligne non vide.
    """
    if table:
        logger.debug("CSV file has %d non-blank lines", len(table))
    else:
        logger.warning("CSV file refused: %s", ImportFileProblem.EMPTY.name)
        raise UserImportFileError(
            ImportFileProblem.EMPTY, messages.USER_IMPORT_EMPTY_FILE_ERROR
        )


def _check_header(header: tuple[str, ...]) -> None:
    """Vérifie que l'en-tête a les colonnes attendues, et seulement elles.

    Une colonne inconnue est refusée plutôt qu'ignorée : une faute de frappe
    (`niveaux`, `mot_de_passe`…) serait sinon passée sous silence.

    Args:
        header: Noms de colonnes, en minuscules et sans espaces autour.

    Returns:
        None

    Raises:
        UserImportFileError: Si une colonne manque, est inconnue ou en double.
    """
    problems = _header_problems(header)
    if problems:
        logger.warning("CSV file refused: bad header")
        raise UserImportFileError(
            ImportFileProblem.BAD_HEADER, " ".join(problems)
        )
    else:
        logger.debug("CSV header accepted")


def _header_problems(header: tuple[str, ...]) -> list[str]:
    """Liste les colonnes manquantes, inconnues et en double de l'en-tête.

    Args:
        header: Noms de colonnes, en minuscules et sans espaces autour.

    Returns:
        Un message par sorte de problème, ou une liste vide.
    """
    known_columns = REQUIRED_COLUMNS + OPTIONAL_COLUMNS
    missing = [name for name in REQUIRED_COLUMNS if name not in header]
    unknown = [name for name in header if name not in known_columns]
    duplicated = sorted({name for name in header if header.count(name) > 1})
    checks = (
        (missing, messages.USER_IMPORT_MISSING_COLUMNS_ERROR, ", ".join),
        (
            unknown,
            messages.USER_IMPORT_UNKNOWN_COLUMNS_ERROR,
            lambda names: ", ".join(f"« {name} »" for name in names),
        ),
        (duplicated, messages.USER_IMPORT_DUPLICATE_COLUMNS_ERROR, ", ".join),
    )
    problems = [
        message.format(columns=format_names(names))
        for names, message, format_names in checks
        if names
    ]
    logger.debug("Header checked: %d problem(s)", len(problems))
    return problems


def _check_line_count(data_lines: list[CsvLine]) -> None:
    """Refuse un fichier sans ligne de données, ou qui en a trop.

    La limite borne la durée de l'import : chaque compte demande le calcul
    d'un hash de mot de passe, volontairement lent.

    Args:
        data_lines: Lignes sous l'en-tête.

    Returns:
        None

    Raises:
        UserImportFileError: Si le nombre de lignes est 0 ou dépasse la limite.
    """
    if not data_lines:
        logger.warning("CSV file refused: no data line")
        raise UserImportFileError(
            ImportFileProblem.NO_ROWS, messages.USER_IMPORT_NO_ROWS_ERROR
        )
    elif len(data_lines) > MAX_CSV_DATA_ROWS:
        logger.warning("CSV file refused: %d data lines", len(data_lines))
        raise UserImportFileError(
            ImportFileProblem.TOO_MANY_ROWS,
            messages.USER_IMPORT_TOO_MANY_ROWS_ERROR.format(
                max_rows=MAX_CSV_DATA_ROWS
            ),
        )
    else:
        logger.debug("CSV line count accepted: %d", len(data_lines))


def _validate_lines(
    connection: sqlite3.Connection,
    header: tuple[str, ...],
    csv_lines: list[CsvLine],
) -> tuple[list[ValidUser], list[RejectedLine]]:
    """Valide chaque ligne : valeurs, doublons du fichier et de la base.

    Une adresse e-mail présente sur plusieurs lignes fait refuser toutes
    ces lignes : aucune n'est choisie arbitrairement.

    Args:
        connection: Connexion ouverte sur la base de l'application.
        header: Noms de colonnes de l'en-tête.
        csv_lines: Lignes de données.

    Returns:
        Les lignes valides et les lignes refusées, dans l'ordre du fichier.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    validator = _LineValidator(
        connection, header, _repeated_emails(header, csv_lines)
    )
    valid_users: list[ValidUser] = []
    rejected_lines: list[RejectedLine] = []
    for csv_line in csv_lines:
        result = validator.validate(csv_line)
        if isinstance(result, ValidUser):
            valid_users.append(result)
        else:
            rejected_lines.append(result)
    logger.debug(
        "Lines validated: %d valid, %d rejected",
        len(valid_users),
        len(rejected_lines),
    )
    return valid_users, rejected_lines


def _repeated_emails(
    header: tuple[str, ...], csv_lines: list[CsvLine]
) -> dict[str, list[int]]:
    """Repère les adresses e-mail écrites sur plusieurs lignes du fichier.

    La comparaison ignore la casse et les espaces autour. Seules les lignes
    qui ont le bon nombre de valeurs et une adresse valide sont comparées.

    Args:
        header: Noms de colonnes de l'en-tête.
        csv_lines: Lignes de données.

    Returns:
        Pour chaque adresse répétée, les numéros de ses lignes.
    """
    email_index = header.index(EMAIL_COLUMN)
    lines_by_email: dict[str, list[int]] = {}
    for csv_line in csv_lines:
        if len(csv_line.fields) == len(header):
            email = csv_line.fields[email_index].strip().lower()
            if _is_valid_email(email):
                lines_by_email.setdefault(email, []).append(
                    csv_line.line_number
                )
            else:
                logger.debug(
                    "Line %d skipped: no valid e-mail", csv_line.line_number
                )
        else:
            logger.debug(
                "Line %d skipped: wrong value count", csv_line.line_number
            )
    repeated = {
        email: line_numbers
        for email, line_numbers in lines_by_email.items()
        if len(line_numbers) > 1
    }
    logger.debug("Repeated e-mails in the file: %d", len(repeated))
    return repeated


class _LineValidator:
    """Valide les lignes d'un import et garde les groupes déjà lus."""

    def __init__(
        self,
        connection: sqlite3.Connection,
        header: tuple[str, ...],
        repeated_emails: dict[str, list[int]],
    ) -> None:
        """Prépare la validation des lignes d'un fichier.

        Les groupes lus dans la base sont gardés, pour ne lire chacun
        qu'une fois.

        Args:
            connection: Connexion ouverte sur la base de l'application.
            header: Noms de colonnes de l'en-tête.
            repeated_emails: Adresses répétées dans le fichier, avec les
                numéros de leurs lignes.

        Returns:
            None
        """
        self.connection = connection
        self.header = header
        self.repeated_emails = repeated_emails
        self.group_ids: dict[str, int | None] = {}
        logger.debug("Line validator ready")

    def validate(self, csv_line: CsvLine) -> ValidUser | RejectedLine:
        """Valide une ligne et la transforme en compte à créer ou en refus.

        Tous les motifs de refus d'une ligne sont réunis, pour que
        l'administrateur corrige tout en une fois.

        Args:
            csv_line: Ligne de données du fichier.

        Returns:
            Le compte à créer, ou la ligne refusée avec ses motifs.

        Raises:
            sqlite3.Error: Si la base ne peut pas être lue.
        """
        if len(csv_line.fields) == len(self.header):
            values = {
                name: field.strip()
                for name, field in zip(self.header, csv_line.fields)
            }
            result = self._validate_values(csv_line.line_number, values)
        else:
            logger.info(
                "Line %d rejected: wrong value count", csv_line.line_number
            )
            result = RejectedLine(
                csv_line.line_number,
                "",
                (messages.USER_IMPORT_COLUMN_COUNT_REASON.format(
                    found=len(csv_line.fields), expected=len(self.header)
                ),),
            )
        return result

    def _validate_values(
        self, line_number: int, values: dict[str, str]
    ) -> ValidUser | RejectedLine:
        """Contrôle les valeurs d'une ligne qui a le bon nombre de colonnes.

        Args:
            line_number: Numéro de la ligne dans le fichier.
            values: Valeur de chaque colonne, sans espaces autour.

        Returns:
            Le compte à créer, ou la ligne refusée avec ses motifs.

        Raises:
            sqlite3.Error: Si la base ne peut pas être lue.
        """
        email = values[EMAIL_COLUMN].lower()
        reasons = _identity_reasons(values)
        level, level_reasons = _parse_level(values.get(LEVEL_COLUMN, ""))
        reasons += level_reasons
        group_name = values[GROUP_COLUMN] or None
        group_id, group_reasons = self._resolve_group(level, group_name)
        reasons += group_reasons
        reasons += self._duplicate_reasons(email, line_number)
        if reasons:
            logger.info(
                "Line %d rejected: %d reason(s)", line_number, len(reasons)
            )
            result = RejectedLine(line_number, email, tuple(reasons))
        else:
            logger.debug("Line %d is valid", line_number)
            result = ValidUser(
                line_number,
                email,
                values[FIRST_NAME_COLUMN],
                values[LAST_NAME_COLUMN],
                level,
                group_id,
                group_name,
            )
        return result

    def _resolve_group(
        self, level: int | None, group_name: str | None
    ) -> tuple[int | None, list[str]]:
        """Trouve le groupe d'un étudiant ; un professeur n'en a pas.

        Le groupe doit déjà exister : l'import n'en crée pas, pour qu'une
        faute de frappe ne crée pas un groupe fantôme.

        Args:
            level: Niveau validé de la ligne, ou None s'il est invalide.
            group_name: Nom du groupe écrit dans le fichier, ou None.

        Returns:
            L'identifiant du groupe (ou None) et les motifs de refus.

        Raises:
            sqlite3.Error: Si la base ne peut pas être lue.
        """
        group_id = None
        reasons: list[str] = []
        if level == TEACHER_LEVEL and group_name is not None:
            reasons.append(messages.USER_IMPORT_TEACHER_GROUP_REASON)
        elif level == STUDENT_LEVEL and group_name is None:
            reasons.append(messages.USER_IMPORT_MISSING_GROUP_REASON)
        elif level == STUDENT_LEVEL:
            group_id = self._find_group_id(group_name)
            if group_id is None:
                reasons.append(
                    messages.USER_IMPORT_UNKNOWN_GROUP_REASON.format(
                        group_name=group_name
                    )
                )
            else:
                logger.debug("Group found for a student line")
        else:
            logger.debug("No group to resolve for level %r", level)
        return group_id, reasons

    def _find_group_id(self, group_name: str) -> int | None:
        """Lit l'identifiant d'un groupe par son nom exact, une fois par nom.

        Args:
            group_name: Nom du groupe écrit dans le fichier.

        Returns:
            L'identifiant du groupe, ou None s'il n'existe pas.

        Raises:
            sqlite3.Error: Si la base ne peut pas être lue.
        """
        if group_name in self.group_ids:
            logger.debug("Group read from the import cache")
        else:
            group = self.connection.execute(
                load_query("groups/get_group_by_name"), {"name": group_name}
            ).fetchone()
            self.group_ids[group_name] = None if group is None else group["id"]
            logger.debug("Group looked up by name")
        return self.group_ids[group_name]

    def _duplicate_reasons(self, email: str, line_number: int) -> list[str]:
        """Signale une adresse répétée dans le fichier ou déjà en base.

        Seule une adresse valide est comparée. Une adresse répétée dans le
        fichier fait refuser toutes ses lignes ; si elle a aussi déjà un
        compte, les deux motifs sont donnés.

        Args:
            email: Adresse e-mail de la ligne, en minuscules.
            line_number: Numéro de la ligne dans le fichier.

        Returns:
            Le motif de doublon, ou une liste vide.

        Raises:
            sqlite3.Error: Si la base ne peut pas être lue.
        """
        reasons: list[str] = []
        if _is_valid_email(email):
            if email in self.repeated_emails:
                reasons.append(
                    messages.USER_IMPORT_DUPLICATE_IN_FILE_REASON.format(
                        line_numbers=", ".join(
                            map(str, self.repeated_emails[email])
                        )
                    )
                )
            else:
                logger.debug("E-mail of line %d is unique", line_number)
            if self._email_exists(email):
                reasons.append(messages.USER_IMPORT_ALREADY_EXISTS_REASON)
            else:
                logger.debug("E-mail of line %d has no account", line_number)
        else:
            logger.debug("Duplicate check skipped: invalid e-mail")
        return reasons

    def _email_exists(self, email: str) -> bool:
        """Dit si un compte utilise déjà cette adresse (casse ignorée).

        Args:
            email: Adresse e-mail, en minuscules.

        Returns:
            True si un compte existe déjà avec cette adresse.

        Raises:
            sqlite3.Error: Si la base ne peut pas être lue.
        """
        existing_user = self.connection.execute(
            load_query("users/get_user_by_email"), {"email": email}
        ).fetchone()
        logger.debug("Existing account lookup done")
        return existing_user is not None


def _identity_reasons(values: dict[str, str]) -> list[str]:
    """Contrôle l'adresse e-mail, le prénom et le nom d'une ligne.

    Args:
        values: Valeur de chaque colonne, sans espaces autour.

    Returns:
        Les motifs de refus, ou une liste vide.
    """
    reasons: list[str] = []
    email = values[EMAIL_COLUMN]
    if not email:
        reasons.append(messages.USER_IMPORT_MISSING_EMAIL_REASON)
    elif len(email) > MAX_EMAIL_LENGTH:
        reasons.append(messages.USER_IMPORT_TOO_LONG_REASON.format(
            column=EMAIL_COLUMN, max_length=MAX_EMAIL_LENGTH
        ))
    elif not _is_valid_email(email):
        reasons.append(messages.USER_IMPORT_INVALID_EMAIL_REASON)
    else:
        logger.debug("E-mail format accepted")
    for column, missing_reason in (
        (FIRST_NAME_COLUMN, messages.USER_IMPORT_MISSING_FIRST_NAME_REASON),
        (LAST_NAME_COLUMN, messages.USER_IMPORT_MISSING_LAST_NAME_REASON),
    ):
        if not values[column]:
            reasons.append(missing_reason)
        elif len(values[column]) > MAX_NAME_LENGTH:
            reasons.append(messages.USER_IMPORT_TOO_LONG_REASON.format(
                column=column, max_length=MAX_NAME_LENGTH
            ))
        else:
            logger.debug("Column %s accepted", column)
    return reasons


def _is_valid_email(email: str) -> bool:
    """Dit si une adresse e-mail a une forme acceptable.

    Args:
        email: Adresse e-mail, sans espaces autour.

    Returns:
        True si l'adresse a une forme et une longueur acceptables.
    """
    is_valid = (
        0 < len(email) <= MAX_EMAIL_LENGTH
        and EMAIL_PATTERN.fullmatch(email) is not None
    )
    logger.debug("E-mail format checked")
    return is_valid


def _parse_level(raw_level: str) -> tuple[int | None, list[str]]:
    """Convertit la colonne `niveau` : 0 (ou vide) étudiant, 1 professeur.

    Le niveau 2 (administrateur) est refusé explicitement : un
    administrateur ne se crée que par la commande `create-admin`.

    Args:
        raw_level: Valeur de la colonne, vide si elle est absente.

    Returns:
        Le niveau (ou None s'il est refusé) et les motifs de refus.
    """
    if raw_level in IMPORTABLE_LEVELS:
        level, reasons = IMPORTABLE_LEVELS[raw_level], []
    elif raw_level == ADMIN_LEVEL_VALUE:
        level, reasons = None, [messages.USER_IMPORT_ADMIN_LEVEL_REASON]
    else:
        level, reasons = None, [messages.USER_IMPORT_INVALID_LEVEL_REASON]
    logger.debug("Level parsed, accepted: %s", level is not None)
    return level, reasons


def _create_accounts(
    connection: sqlite3.Connection, valid_users: list[ValidUser]
) -> list[ImportedUser]:
    """Enregistre les comptes valides, tous ou aucun.

    Les mots de passe sont hachés avant d'ouvrir la transaction : le
    hachage est lent et ne doit pas bloquer la base. Seul le hash est
    enregistré ; le mot de passe n'est retourné que pour être affiché une
    fois à l'administrateur.

    Args:
        connection: Connexion ouverte sur la base de l'application.
        valid_users: Lignes valides.

    Returns:
        Les comptes créés, avec leur mot de passe temporaire.

    Raises:
        sqlite3.Error: Si un compte ne peut pas être enregistré (la
            transaction est alors annulée).
    """
    temporary_passwords = [
        secrets.token_urlsafe(TEMPORARY_PASSWORD_BYTES) for _ in valid_users
    ]
    parameters = [
        _insert_parameters(user, password)
        for user, password in zip(valid_users, temporary_passwords)
    ]
    sql = load_query("users/insert_user")
    with connection:
        connection.executemany(sql, parameters)
    logger.debug("Accounts inserted: %d", len(parameters))
    return [
        ImportedUser(
            user.line_number,
            user.email,
            user.first_name,
            user.last_name,
            user.level,
            user.group_name,
            password,
        )
        for user, password in zip(valid_users, temporary_passwords)
    ]


def _insert_parameters(
    user: ValidUser, temporary_password: str
) -> dict[str, str | int | None]:
    """Prépare les paramètres de `users/insert_user` pour un compte.

    `must_change_password` n'est pas fourni : le schéma le met à 1, ce qui
    impose le changement du mot de passe temporaire.

    Args:
        user: Ligne valide.
        temporary_password: Mot de passe temporaire, haché ici.

    Returns:
        Les paramètres nommés de la requête.
    """
    logger.debug("Insert parameters prepared for line %d", user.line_number)
    return {
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "password_hash": generate_password_hash(temporary_password),
        "level": user.level,
        "group_id": user.group_id,
    }
