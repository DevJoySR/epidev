"""Vérifie le PDF des certificats : structure du fichier, contenu et mise en page."""

import re

import pytest

from backend.certificate_pdf import (
    BODY_MAX_WIDTH,
    BOLD_FONT,
    COURSE_FONT_SIZES,
    CertificateDocument,
    _fit_text,
    _text_width,
    build_certificate_pdf,
)

DOCUMENT = CertificateDocument(
    certificate_number="CERT-001",
    student_name="Emma Martin",
    course_title="Introduction à Python",
    issued_on="29/11/2026",
    final_score_percent=85,
)


def build(**changes) -> bytes:
    values = {**DOCUMENT.__dict__, **changes}
    return build_certificate_pdf(CertificateDocument(**values))


def text_strings(pdf: bytes) -> list[str]:
    # les chaînes `(…)` des opérateurs Tj, relues en cp1252
    return [
        match.decode("cp1252")
        for match in re.findall(rb"\((.*?)\) Tj", pdf)
    ]


def test_pdf_has_a_valid_header_trailer_and_one_a4_landscape_page():
    pdf = build()
    assert pdf.startswith(b"%PDF-1.4\n")
    assert pdf.endswith(b"%%EOF\n")
    assert pdf.count(b"/Type /Page ") == 1
    assert b"/MediaBox [0 0 842 595]" in pdf


def test_pdf_cross_reference_table_points_to_every_object():
    pdf = build()
    startxref = int(re.search(rb"startxref\n(\d+)\n", pdf).group(1))
    assert pdf[startxref:startxref + 4] == b"xref"
    entries = re.findall(rb"(\d{10}) 00000 n \n", pdf)
    assert len(entries) == pdf.count(b" 0 obj\n")
    for number, offset in enumerate(entries, start=1):
        assert pdf[int(offset):].startswith(f"{number} 0 obj\n".encode())


def test_pdf_stream_length_matches_its_content():
    pdf = build()
    declared = int(re.search(rb"<< /Length (\d+) >>", pdf).group(1))
    stream = re.search(rb"stream\n(.*?)\nendstream", pdf, re.DOTALL).group(1)
    assert declared == len(stream)


def test_pdf_prints_every_piece_of_information():
    strings = text_strings(build())
    for expected in (
        "Emma Martin",
        "Introduction à Python",
        "CERT-001",
        "29/11/2026",
        "Résultat au QCM final : 85 %",
    ):
        assert expected in strings


def test_pdf_omits_the_score_line_without_final_quiz_score():
    strings = text_strings(build(final_score_percent=None))
    assert not any("QCM final :" in string for string in strings)


def test_pdf_does_not_depend_on_the_time_of_the_call():
    assert build() == build()


def test_pdf_protects_parentheses_and_backslashes_in_texts():
    pdf = build(course_title="Cours (partie 1) \\ fin")
    assert rb"(Cours \(partie 1\) \\ fin)" in pdf


def test_pdf_replaces_characters_outside_cp1252_with_the_nearest_letter():
    strings = text_strings(build(student_name="Łukasz Őrdögh 日本"))
    assert "?ukasz Ordögh ??" in strings


def test_pdf_drops_invisible_formatting_characters_and_line_breaks():
    strings = text_strings(
        build(student_name="Emma\u202e  Mar\u200btin\nDupont", course_title="Python\t3")
    )
    assert "Emma Martin Dupont" in strings
    assert "Python 3" in strings


def test_pdf_shrinks_a_long_student_name_instead_of_overflowing():
    name = "Jean-Baptiste Emmanuel de la Tour d'Auvergne Lauragais Montmorency"
    size, lines = _fit_text(name, BOLD_FONT, (40, 36, 32, 28, 24, 20), 1)
    assert size < 40
    assert len(lines) == 1
    assert _text_width(lines[0], BOLD_FONT, size) <= BODY_MAX_WIDTH


def test_pdf_cuts_a_very_long_course_title_with_an_ellipsis():
    title = "Programmation orientée objet avancée " * 12
    size, lines = _fit_text(title, BOLD_FONT, COURSE_FONT_SIZES, 2)
    assert size == COURSE_FONT_SIZES[-1]
    assert len(lines) == 2
    assert lines[-1].endswith("...")
    assert all(_text_width(line, BOLD_FONT, size) <= BODY_MAX_WIDTH for line in lines)


def test_pdf_breaks_a_word_wider_than_the_line():
    _, lines = _fit_text("W" * 80, BOLD_FONT, (18,), 5)
    assert len(lines) > 1
    assert all(_text_width(line, BOLD_FONT, 18) <= BODY_MAX_WIDTH for line in lines)


def test_text_width_uses_the_helvetica_metrics():
    # H 722 + e 556 + l 222 + l 222 + o 556 = 2 278 millièmes d'em
    assert _text_width("Hello", "F1", 10) == pytest.approx(22.78)


def test_text_width_uses_the_bold_metrics():
    # H 722 + e 556 + l 278 + l 278 + o 611 = 2 445 millièmes d'em
    assert _text_width("Hello", "F2", 10) == pytest.approx(24.45)


@pytest.mark.parametrize("name, title", [("", "Python"), ("Emma", " \n "), ("\u200b", "Python")])
def test_pdf_refuses_an_empty_student_name_or_course_title(name, title):
    with pytest.raises(ValueError):
        build(student_name=name, course_title=title)
