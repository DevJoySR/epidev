"""Vérifie la réponse HTTP du téléchargement d'un certificat (`routes/certificate_download.py`)."""

from types import SimpleNamespace

import pytest
from werkzeug.exceptions import InternalServerError, NotFound

from backend import messages
from backend.routes.certificate_download import (
    build_pdf_response,
    refuse_certificate,
)
from backend.services.certificates import (
    CertificateDownload,
    CertificateError,
    CertificateProblem,
)


def test_pdf_response_is_an_attachment_that_cannot_be_cached_nor_sniffed():
    content = b"%PDF-1.4 contenu"

    response = build_pdf_response(CertificateDownload("certificat-CERT-007.pdf", content))

    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    assert response.data == content
    assert response.headers["Content-Disposition"] == (
        "attachment; filename=certificat-CERT-007.pdf"
    )
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.headers["Pragma"] == "no-cache"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Content-Length"] == str(len(content))


def test_unknown_certificate_is_a_404():
    refusal = refuse_certificate(CertificateError(CertificateProblem.NOT_FOUND))

    assert isinstance(refusal, NotFound)


@pytest.mark.parametrize(
    ("problem", "message"),
    [
        (CertificateProblem.STORAGE, messages.CERTIFICATE_STORAGE_ERROR),
        (CertificateProblem.RENDERING, messages.CERTIFICATE_RENDERING_ERROR),
    ],
)
def test_a_failure_is_a_500_with_a_message_and_no_technical_detail(problem, message):
    refusal = refuse_certificate(CertificateError(problem))

    assert isinstance(refusal, InternalServerError)
    assert refusal.description == message


def test_an_unknown_problem_is_refused_loudly():
    with pytest.raises(ValueError):
        refuse_certificate(CertificateError(SimpleNamespace(name="INCONNU")))
