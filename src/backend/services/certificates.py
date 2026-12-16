"""Délivrance, liste et téléchargement des certificats de réussite (A03).

Règle appliquée (documentation technique, 6.3) : un certificat est délivré
une seule fois, à un élève, pour un cours terminé à 100 % dont le QCM final
est réussi (décision du 20/10 : un cours se valide par son QCM final). Il est
délivré dès que la dernière étape est faite, sinon au prochain affichage de
ses pages (rattrapage des cours déjà terminés). Une fois délivré, il n'est
jamais retiré : un QCM réussi le reste, et aucune route ne supprime un
certificat, même si le cours est modifié ensuite.
"""

import logging
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum

from flask import current_app

from backend.certificate_pdf import CertificateDocument, build_certificate_pdf
from backend.opening_dates import OPENING_STORAGE_FORMAT, PARIS_TIME_ZONE
from common.data_query import load_query
from common.database import get_connection

logger = logging.getLogger(__name__)

ISSUE_DATE_FORMAT = "%d/%m/%Y"
CERTIFICATE_NOTIFICATION_TYPE = "certificate"
CERTIFICATE_NOTIFICATION_TITLE = "Certificat obtenu : {course_title}"
CERTIFICATE_NOTIFICATION_MESSAGE = (
    "Votre certificat est disponible dans « Mes certificats »."
)
# État d'un cours pour l'élève, partagé par « Ma progression », « Mes
# certificats » et le tableau de bord.
CERTIFIED_STATUS = "certified"
COMPLETED_STATUS = "completed"
IN_PROGRESS_STATUS = "in_progress"


class CertificateProblem(Enum):
    """Raison pour laquelle un certificat n'est pas délivré ou lu."""

    NOT_FOUND = "not_found"
    STORAGE = "storage"
    RENDERING = "rendering"


class CertificateError(Exception):
    """Délivrance, lecture ou génération du PDF refusée ; rien n'est écrit."""

    def __init__(self, problem: CertificateProblem) -> None:
        """Garde la raison du refus, que la route traduit en page.

        Le service ne connaît que la raison : le texte affiché vient de
        `messages.py`, choisi par la route.

        Args:
            problem: Raison du refus.

        Returns:
            None
        """
        super().__init__(problem.name)
        self.problem = problem
        logger.debug("Certificate error created: %s", problem.name)


@dataclass(frozen=True)
class AwardedCertificate:
    """Certificat qui vient d'être délivré."""

    certificate_id: int
    course_id: int
    course_title: str


@dataclass(frozen=True)
class CourseCertificate:
    """Un cours accessible à l'élève, avec son état et son certificat."""

    course_id: int
    title: str
    category: str | None
    step_count: int
    done_step_count: int
    progress_percent: int
    status: str
    certificate_id: int | None
    certificate_number: str | None
    issued_on: str | None


@dataclass(frozen=True)
class EarnedCertificate:
    """Un certificat obtenu par l'élève, tel que « Mes certificats » l'affiche."""

    certificate_id: int
    certificate_number: str
    course_id: int
    course_title: str
    category: str | None
    issued_on: str
    final_score_percent: int | None


@dataclass(frozen=True)
class CertificateDownload:
    """PDF prêt à être envoyé, avec le nom de fichier proposé."""

    file_name: str
    content: bytes


def award_certificates(user_id: int) -> list[AwardedCertificate]:
    """Délivre les certificats des cours que l'élève a terminés.

    Pour chaque cours terminé, la requête `certificates/insert_certificate`
    refait tous les contrôles (100 %, QCM final réussi) et ne fait rien si le
    certificat existe déjà : deux appels simultanés ou répétés ne créent
    jamais de doublon. La notification « Certificat obtenu » n'est créée
    que pour le certificat réellement inséré, dans la même transaction.

    Args:
        user_id: Identifiant de l'élève connecté, jamais venu d'un formulaire.

    Returns:
        Les certificats délivrés par cet appel (liste vide s'il n'y en a pas).

    Raises:
        CertificateError: STORAGE si la base refuse la lecture ou l'écriture ;
            rien n'est alors enregistré.
    """
    try:
        with closing(
            get_connection(current_app.config["DATABASE"])
        ) as connection:
            # `with connection` valide l'écriture, ou l'annule en cas d'erreur
            with connection:
                awarded = _award_completed_courses(connection, user_id)
    except sqlite3.Error as err:
        logger.exception("Certificates could not be awarded")
        raise CertificateError(CertificateProblem.STORAGE) from err
    logger.info("Certificates awarded: %d", len(awarded))
    return awarded


def _award_completed_courses(
    connection: sqlite3.Connection, user_id: int
) -> list[AwardedCertificate]:
    """Tente de délivrer un certificat pour chaque cours qui peut en recevoir un.

    Seuls les cours qui remplissent les conditions (`is_certifiable`) et sans
    certificat sont tentés : une page affichée plusieurs fois n'ouvre donc
    aucune écriture inutile. `certificates/insert_certificate` refait de
    toute façon tous les contrôles.

    Args:
        connection: Connexion ouverte, dans une transaction.
        user_id: Identifiant de l'élève.

    Returns:
        Les certificats effectivement insérés.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue ou écrite.
    """
    course_rows = connection.execute(
        load_query("certificates/list_course_certificate_status_by_user"),
        {"user_id": user_id},
    ).fetchall()
    awarded = []
    for row in course_rows:
        if row["is_certifiable"] and row["certificate_id"] is None:
            certificate = _insert_certificate(connection, user_id, row)
            awarded.extend([certificate] if certificate else [])
        else:
            logger.debug("No certificate to award for this course")
    logger.debug("Courses checked for certificates")
    return awarded


def _insert_certificate(
    connection: sqlite3.Connection, user_id: int, course_row: sqlite3.Row
) -> AwardedCertificate | None:
    """Insère le certificat d'un cours terminé, puis la notification.

    Args:
        connection: Connexion ouverte, dans une transaction.
        user_id: Identifiant de l'élève.
        course_row: Ligne de `certificates/list_course_certificate_status_by_user`
            (`course_id`, `course_title`).

    Returns:
        Le certificat délivré, ou None s'il existait déjà ou si le cours ne
        remplit pas les conditions (pas de QCM final réussi).

    Raises:
        sqlite3.Error: Si la base ne peut pas être écrite.
    """
    cursor = connection.execute(
        load_query("certificates/insert_certificate"),
        {"user_id": user_id, "course_id": course_row["course_id"]},
    )
    if cursor.rowcount == 1:
        connection.execute(
            load_query("notifications/insert_notification"),
            {
                "user_id": user_id,
                "type": CERTIFICATE_NOTIFICATION_TYPE,
                "title": CERTIFICATE_NOTIFICATION_TITLE.format(
                    course_title=course_row["course_title"]
                ),
                "message": CERTIFICATE_NOTIFICATION_MESSAGE,
            },
        )
        certificate = AwardedCertificate(
            cursor.lastrowid, course_row["course_id"], course_row["course_title"]
        )
        logger.info("Certificate %d issued", certificate.certificate_id)
    else:
        certificate = None
        logger.debug("No certificate inserted (already issued or ineligible)")
    return certificate


def list_course_certificates(user_id: int) -> list[CourseCertificate]:
    """Liste les cours accessibles à l'élève, avec leur état et leur certificat.

    Args:
        user_id: Identifiant de l'élève connecté.

    Returns:
        Un élément par cours, dans l'ordre alphabétique des titres.

    Raises:
        CertificateError: STORAGE si la base ne peut pas être lue.
    """
    rows = _fetch_all(
        "certificates/list_course_certificate_status_by_user",
        {"user_id": user_id},
    )
    courses = [
        CourseCertificate(
            course_id=row["course_id"],
            title=row["course_title"],
            category=row["category"],
            step_count=row["step_count"],
            done_step_count=row["done_step_count"],
            progress_percent=row["progress_percent"],
            status=_course_status(row),
            certificate_id=row["certificate_id"],
            certificate_number=row["certificate_number"],
            issued_on=_format_issue_date(row["issued_at"]),
        )
        for row in rows
    ]
    logger.debug("Course certificate states listed: %d", len(courses))
    return courses


def _course_status(row: sqlite3.Row) -> str:
    """Déduit l'état d'un cours : certificat obtenu, terminé ou en cours.

    Args:
        row: Ligne de `certificates/list_course_certificate_status_by_user`.

    Returns:
        `CERTIFIED_STATUS`, `COMPLETED_STATUS` ou `IN_PROGRESS_STATUS`.

    Raises:
        ValueError: Si la ligne n'a pas la forme attendue.
    """
    match (row["certificate_id"] is not None, bool(row["is_completed"])):
        case (True, _):
            status = CERTIFIED_STATUS
        case (False, True):
            status = COMPLETED_STATUS
        case (False, False):
            status = IN_PROGRESS_STATUS
        case _:
            logger.error("Unexpected course certificate row")
            raise ValueError("Ligne de cours inattendue")
    logger.debug("Course status computed: %s", status)
    return status


def list_earned_certificates(user_id: int) -> list[EarnedCertificate]:
    """Liste les certificats obtenus par l'élève, du plus récent au plus ancien.

    Un certificat obtenu reste listé même si le cours n'est plus accessible
    à l'élève (cours dépublié, changement de groupe).

    Args:
        user_id: Identifiant de l'élève connecté.

    Returns:
        Les certificats de l'élève.

    Raises:
        CertificateError: STORAGE si la base ne peut pas être lue.
    """
    rows = _fetch_all(
        "certificates/list_certificates_by_user", {"user_id": user_id}
    )
    certificates = [
        EarnedCertificate(
            certificate_id=row["id"],
            certificate_number=row["certificate_number"],
            course_id=row["course_id"],
            course_title=row["course_title"],
            category=row["category"],
            issued_on=_format_issue_date(row["issued_at"]),
            final_score_percent=row["final_score_percent"],
        )
        for row in rows
    ]
    logger.debug("Earned certificates listed: %d", len(certificates))
    return certificates


def load_student_certificate(
    user_id: int, certificate_id: int
) -> CertificateDownload:
    """Génère le PDF d'un certificat, seulement s'il appartient à l'élève.

    L'appartenance est contrôlée dans la requête : le certificat d'un autre
    élève est introuvable, comme un identifiant inconnu.

    Args:
        user_id: Identifiant de l'élève connecté, jamais venu de l'adresse.
        certificate_id: Identifiant du certificat, venu de l'adresse.

    Returns:
        Le PDF et son nom de fichier.

    Raises:
        CertificateError: NOT_FOUND si le certificat n'est pas à l'élève,
            STORAGE si la base ne peut pas être lue, RENDERING si le PDF ne
            peut pas être généré.
    """
    rows = _fetch_all(
        "certificates/get_certificate_by_id_and_user",
        {"id": certificate_id, "user_id": user_id},
    )
    return _build_download(rows)


def load_certificate(certificate_id: int) -> CertificateDownload:
    """Génère le PDF d'un certificat sans contrôle du propriétaire.

    Réservé à l'administrateur : la route qui l'appelle porte le contrôle de
    rôle.

    Args:
        certificate_id: Identifiant du certificat, venu de l'adresse.

    Returns:
        Le PDF et son nom de fichier.

    Raises:
        CertificateError: NOT_FOUND si le certificat n'existe pas, STORAGE si
            la base ne peut pas être lue, RENDERING si le PDF ne peut pas
            être généré.
    """
    rows = _fetch_all(
        "certificates/get_certificate_by_id", {"id": certificate_id}
    )
    return _build_download(rows)


def _build_download(rows: list[sqlite3.Row]) -> CertificateDownload:
    """Construit le PDF depuis le certificat lu.

    Args:
        rows: Résultat de la requête de lecture du certificat (au plus une
            ligne).

    Returns:
        Le PDF et son nom de fichier.

    Raises:
        CertificateError: NOT_FOUND si aucune ligne n'a été lue, RENDERING si
            le PDF ne peut pas être généré.
    """
    if rows:
        row = rows[0]
        try:
            content = build_certificate_pdf(
                CertificateDocument(
                    certificate_number=row["certificate_number"],
                    student_name=f"{row['first_name']} {row['last_name']}",
                    course_title=row["course_title"],
                    issued_on=_format_issue_date(row["issued_at"]),
                    # le meilleur score actuel (certificat plus ancien) est un
                    # réel : le PDF affiche un pourcentage entier
                    final_score_percent=(
                        None
                        if row["best_score_percent"] is None
                        else round(row["best_score_percent"])
                    ),
                )
            )
        except ValueError as err:
            logger.exception("Certificate %d PDF not generated", row["id"])
            raise CertificateError(CertificateProblem.RENDERING) from err
        download = CertificateDownload(
            f"certificat-{row['certificate_number']}.pdf", content
        )
        logger.info("Certificate %d PDF generated", row["id"])
    else:
        logger.info("Certificate not found for this request")
        raise CertificateError(CertificateProblem.NOT_FOUND)
    return download


def _fetch_all(
    query_name: str, parameters: dict[str, object]
) -> list[sqlite3.Row]:
    """Lit toutes les lignes d'une requête de `queries/`.

    Args:
        query_name: Nom de la requête, par exemple `certificates/list_…`.
        parameters: Paramètres nommés de la requête.

    Returns:
        Les lignes lues.

    Raises:
        CertificateError: STORAGE si la base ne peut pas être lue.
    """
    try:
        with closing(
            get_connection(current_app.config["DATABASE"])
        ) as connection:
            rows = connection.execute(
                load_query(query_name), parameters
            ).fetchall()
    except sqlite3.Error as err:
        logger.exception("Certificate query %s failed", query_name)
        raise CertificateError(CertificateProblem.STORAGE) from err
    logger.debug("Certificate query %s read %d rows", query_name, len(rows))
    return rows


def _format_issue_date(utc_text: str | None) -> str | None:
    """Affiche une date de la base (UTC) en heure de Paris, sans l'heure.

    Args:
        utc_text: Date `AAAA-MM-JJ HH:MM:SS` en UTC, ou None.

    Returns:
        La date (« 29/11/2026 »), ou None sans date.

    Raises:
        CertificateError: RENDERING si la date n'a pas le format attendu.
    """
    if utc_text is None:
        displayed_date = None
    else:
        try:
            issued_at = datetime.strptime(utc_text, OPENING_STORAGE_FORMAT)
        except ValueError as err:
            logger.error("Certificate issue date is malformed")
            raise CertificateError(CertificateProblem.RENDERING) from err
        displayed_date = (
            issued_at.replace(tzinfo=timezone.utc)
            .astimezone(PARIS_TIME_ZONE)
            .strftime(ISSUE_DATE_FORMAT)
        )
    logger.debug("Certificate issue date formatted")
    return displayed_date
