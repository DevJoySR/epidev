"""Réponse HTTP du téléchargement d'un certificat, commune aux espaces élève et administrateur."""

import logging

from flask import Response
from werkzeug.exceptions import HTTPException, InternalServerError, NotFound

from backend.messages import (
    CERTIFICATE_RENDERING_ERROR,
    CERTIFICATE_STORAGE_ERROR,
)
from backend.services.certificates import (
    CertificateDownload,
    CertificateError,
    CertificateProblem,
)

logger = logging.getLogger(__name__)

PDF_MIME_TYPE = "application/pdf"
# le PDF porte le nom et le résultat d'un élève : ni cache partagé, ni
# interprétation du contenu par le navigateur
PDF_HEADERS = {
    "Cache-Control": "private, no-store",
    "Pragma": "no-cache",
    "X-Content-Type-Options": "nosniff",
}


def build_pdf_response(download: CertificateDownload) -> Response:
    """Construit la réponse qui fait télécharger le PDF d'un certificat.

    Args:
        download: PDF généré par `services/certificates.py`, avec son nom.

    Returns:
        La réponse 200, en pièce jointe (`Content-Disposition: attachment`).
    """
    response = Response(
        download.content, mimetype=PDF_MIME_TYPE, headers=PDF_HEADERS
    )
    response.headers.set(
        "Content-Disposition", "attachment", filename=download.file_name
    )
    logger.debug("Certificate PDF response built (%d bytes)", len(download.content))
    return response


def refuse_certificate(err: CertificateError) -> HTTPException:
    """Traduit le refus d'un certificat en réponse HTTP.

    Un certificat inconnu ou d'un autre élève répond 404, sans dire s'il
    existe ; une panne de lecture ou de génération répond 500 avec un
    message, sans détail technique.

    Args:
        err: Refus levé par le service.

    Returns:
        L'exception HTTP à lever.

    Raises:
        ValueError: Si la raison du refus est inconnue.
    """
    match err.problem:
        case CertificateProblem.NOT_FOUND:
            logger.debug("Certificate refusal: not found")
            refusal = NotFound()
        case CertificateProblem.STORAGE:
            logger.debug("Certificate refusal: storage error")
            refusal = InternalServerError(description=CERTIFICATE_STORAGE_ERROR)
        case CertificateProblem.RENDERING:
            logger.debug("Certificate refusal: rendering error")
            refusal = InternalServerError(
                description=CERTIFICATE_RENDERING_ERROR
            )
        case _:
            logger.error("Unknown certificate problem: %r", err.problem)
            raise ValueError(f"Raison de refus inconnue : {err.problem!r}")
    return refusal
