"""Génère le PDF d'un certificat de réussite, sans aucune dépendance.

Le document est un PDF 1.4 d'une page A4 paysage, écrit à la main avec les
polices standard Helvetica (jamais intégrées : tout lecteur les connaît). Le
texte est encodé en WinAnsi (cp1252), donc lisible et copiable ; un
caractère hors de cet encodage est remplacé par sa lettre de base, ou par
« ? ». La sortie ne dépend que des données : deux appels identiques donnent
les mêmes octets.
"""

import logging
import re
import unicodedata
from dataclasses import dataclass

logger = logging.getLogger(__name__)

PAGE_WIDTH = 842
PAGE_HEIGHT = 595
CENTER_X = PAGE_WIDTH / 2
# Largeur utile du nom de l'élève et de l'intitulé du cours
BODY_MAX_WIDTH = 680
NAME_FONT_SIZES = (40, 36, 32, 28, 24, 20)
COURSE_FONT_SIZES = (30, 26, 22, 18)
COURSE_MAX_LINES = 2
ELLIPSIS = "..."
FIRST_ENCODED_CODE = 32
TEXT_ENCODING = "cp1252"
# catégorie Unicode des marques invisibles (sens d'écriture, largeur nulle)
FORMAT_CHARACTER_CATEGORY = "Cf"
WHITESPACE_PATTERN = re.compile(r"[\s\x00-\x1f\x7f]+")
# Courbe de Bézier d'un quart de cercle : 4 x 0,5523 donne un cercle
CIRCLE_CONTROL_RATIO = 0.5523

NAVY = (0.10, 0.18, 0.40)
GOLD = (0.82, 0.62, 0.16)
GRAY = (0.35, 0.35, 0.35)
LIGHT_GRAY = (0.80, 0.80, 0.80)
INK = (0.10, 0.10, 0.10)
WHITE = (1.0, 1.0, 1.0)

REGULAR_FONT = "F1"
BOLD_FONT = "F2"
ITALIC_FONT = "F3"
FONT_NAMES = {
    REGULAR_FONT: "Helvetica",
    BOLD_FONT: "Helvetica-Bold",
    ITALIC_FONT: "Helvetica-Oblique",
}

# Largeurs AFM d'Helvetica et d'Helvetica-Bold (millièmes d'em) des octets 32
# à 255 de cp1252 ; Helvetica-Oblique a celles d'Helvetica.
REGULAR_WIDTHS = (
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333,
    278, 278, 556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278,
    584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278,
    500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944,
    667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556,
    278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500,
    278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584, 0, 556, 0,
    222, 556, 333, 1000, 556, 556, 333, 1000, 667, 333, 1000, 0, 611, 0,
    0, 222, 222, 333, 333, 350, 556, 1000, 333, 1000, 500, 333, 944, 0,
    500, 667, 278, 333, 556, 556, 556, 556, 260, 556, 333, 737, 370, 556,
    584, 333, 737, 333, 400, 584, 333, 333, 333, 556, 537, 278, 333, 333,
    365, 556, 834, 834, 834, 611, 667, 667, 667, 667, 667, 667, 1000, 722,
    667, 667, 667, 667, 278, 278, 278, 278, 722, 722, 778, 778, 778, 778,
    778, 584, 778, 722, 722, 722, 722, 667, 667, 611, 556, 556, 556, 556,
    556, 556, 889, 500, 556, 556, 556, 556, 278, 278, 278, 278, 556, 556,
    556, 556, 556, 556, 556, 584, 611, 556, 556, 556, 556, 500, 556, 500,
)
BOLD_WIDTHS = (
    278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333,
    278, 278, 556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 333, 333,
    584, 584, 584, 611, 975, 722, 722, 722, 722, 667, 611, 778, 722, 278,
    556, 722, 611, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944,
    667, 667, 611, 333, 278, 333, 584, 556, 333, 556, 611, 556, 611, 556,
    333, 611, 611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389, 556,
    333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584, 0, 556, 0,
    278, 556, 500, 1000, 556, 556, 333, 1000, 667, 333, 1000, 0, 611, 0,
    0, 278, 278, 500, 500, 350, 556, 1000, 333, 1000, 556, 333, 944, 0,
    500, 667, 278, 333, 556, 556, 556, 556, 280, 556, 333, 737, 370, 556,
    584, 333, 737, 333, 400, 584, 333, 333, 333, 611, 556, 278, 333, 333,
    365, 556, 834, 834, 834, 611, 722, 722, 722, 722, 722, 722, 1000, 722,
    667, 667, 667, 667, 278, 278, 278, 278, 722, 722, 778, 778, 778, 778,
    778, 584, 778, 722, 722, 722, 722, 667, 667, 611, 556, 556, 556, 556,
    556, 556, 889, 556, 556, 556, 556, 556, 278, 278, 278, 278, 611, 611,
    611, 611, 611, 611, 611, 584, 611, 611, 611, 611, 611, 556, 611, 556,
)

TITLE_TEXT = "CERTIFICAT DE RÉUSSITE"
BRAND_TEXT = "EPIDEV"
AWARDED_TO_TEXT = "Ce certificat est décerné à"
COURSE_INTRO_TEXT = "pour avoir terminé avec succès le cours"
SCORE_TEXT = "Résultat au QCM final : {score} %"
ISSUED_LABEL = "Délivré le"
NUMBER_LABEL = "Certificat n°"
FOOTER_TEXT = (
    "Ce certificat atteste la réussite du cours sur la plateforme EpiDev."
)


@dataclass(frozen=True)
class CertificateDocument:
    """Informations imprimées sur un certificat."""

    certificate_number: str
    student_name: str
    course_title: str
    issued_on: str
    final_score_percent: int | None


def build_certificate_pdf(document: CertificateDocument) -> bytes:
    """Construit le PDF d'un certificat.

    Le certificat est une page A4 paysage : en-tête, nom de l'élève,
    intitulé du cours, meilleur score au QCM final (s'il existe), date de
    délivrance et numéro. Un nom ou un titre trop long est réduit puis
    coupé : la mise en page ne déborde jamais.

    Args:
        document: Informations à imprimer, déjà lues en base.

    Returns:
        Le contenu du fichier PDF.

    Raises:
        ValueError: Si le nom de l'élève ou le titre du cours est vide.
    """
    student_name = _clean_text(document.student_name)
    course_title = _clean_text(document.course_title)
    if student_name and course_title:
        content = _draw_certificate(
            document, student_name, course_title
        )
        pdf = _assemble_pdf(
            content,
            f"Certificat {document.certificate_number} - {course_title}",
        )
        logger.info("Certificate PDF built (%d bytes)", len(pdf))
    else:
        logger.error("Certificate PDF refused: empty student or course name")
        raise ValueError("Le nom de l'élève et le titre du cours sont requis.")
    return pdf


def _clean_text(text: str) -> str:
    """Normalise un texte : Unicode composé, espaces et contrôles réduits.

    Les caractères de mise en forme invisibles (marque de sens d'écriture,
    espace de largeur nulle) sont retirés : ils s'imprimeraient en « ? ».

    Args:
        text: Texte lu en base.

    Returns:
        Le texte sur une seule ligne, sans espace en tête ni en queue.
    """
    normalized = unicodedata.normalize("NFC", text)
    visible = "".join(
        character
        for character in normalized
        if unicodedata.category(character) != FORMAT_CHARACTER_CATEGORY
    )
    cleaned = WHITESPACE_PATTERN.sub(" ", visible).strip()
    logger.debug("Certificate text cleaned")
    return cleaned


def _encode_text(text: str) -> bytes:
    """Encode un texte en cp1252, caractère par caractère.

    Un caractère absent de cp1252 est remplacé par sa lettre de base (« ő »
    devient « o »), sinon par « ? ».

    Args:
        text: Texte déjà nettoyé.

    Returns:
        Les octets WinAnsi du texte.
    """
    encoded = bytearray()
    for character in text:
        encoded += _encode_character(character)
    logger.debug("Certificate text encoded")
    return bytes(encoded)


def _encode_character(character: str) -> bytes:
    """Encode un caractère en cp1252, ou en sa meilleure approximation.

    Args:
        character: Un seul caractère.

    Returns:
        Un octet de cp1252.
    """
    try:
        encoded = character.encode(TEXT_ENCODING)
    except UnicodeEncodeError:
        base_letters = unicodedata.normalize("NFKD", character)
        encoded = base_letters[:1].encode(TEXT_ENCODING, errors="replace")
        logger.debug("Character outside cp1252 approximated")
    return encoded


def _widths_of(font: str) -> tuple[int, ...]:
    """Donne le tableau des largeurs de la police.

    Args:
        font: Nom de ressource de la police (`F1`, `F2` ou `F3`).

    Returns:
        Les largeurs des octets 32 à 255, en millièmes d'em.

    Raises:
        ValueError: Si la police n'est pas connue.
    """
    match font:
        case "F1" | "F3":
            widths = REGULAR_WIDTHS
        case "F2":
            widths = BOLD_WIDTHS
        case _:
            logger.error("Unknown certificate font: %r", font)
            raise ValueError(f"Police inconnue : {font!r}")
    logger.debug("Font widths selected")
    return widths


def _text_width(text: str, font: str, size: float, spacing: float = 0) -> float:
    """Mesure la largeur d'un texte, en points PDF.

    Args:
        text: Texte déjà nettoyé.
        font: Nom de ressource de la police.
        size: Corps de la police, en points.
        spacing: Espace ajouté après chaque caractère, en points.

    Returns:
        La largeur du texte.
    """
    widths = _widths_of(font)
    units = sum(
        widths[code - FIRST_ENCODED_CODE]
        for code in _encode_text(text)
        if code >= FIRST_ENCODED_CODE
    )
    width = units * size / 1000 + spacing * len(text)
    logger.debug("Certificate text measured")
    return width


def _wrap_text(
    text: str, font: str, size: float, max_width: float
) -> list[str]:
    """Coupe un texte en lignes qui tiennent dans la largeur donnée.

    La coupure se fait aux espaces ; un mot plus large que la ligne est
    coupé entre deux caractères.

    Args:
        text: Texte déjà nettoyé.
        font: Nom de ressource de la police.
        size: Corps de la police, en points.
        max_width: Largeur maximale d'une ligne, en points.

    Returns:
        Les lignes, de la première à la dernière.
    """
    lines = [""]
    for word in text.split(" "):
        candidate = f"{lines[-1]} {word}".strip()
        if _text_width(candidate, font, size) <= max_width:
            lines[-1] = candidate
        else:
            lines.append(word)
            while _text_width(lines[-1], font, size) > max_width:
                cut = _longest_prefix(lines[-1], font, size, max_width)
                lines[-1:] = [lines[-1][:cut], lines[-1][cut:]]
    wrapped = [line for line in lines if line]
    logger.debug("Certificate text wrapped in %d lines", len(wrapped))
    return wrapped


def _longest_prefix(
    text: str, font: str, size: float, max_width: float
) -> int:
    """Cherche combien de caractères de tête tiennent dans la largeur.

    Args:
        text: Texte trop large.
        font: Nom de ressource de la police.
        size: Corps de la police, en points.
        max_width: Largeur maximale, en points.

    Returns:
        Le nombre de caractères (au moins un, pour toujours avancer).
    """
    length = 1
    while (
        length < len(text)
        and _text_width(text[: length + 1], font, size) <= max_width
    ):
        length += 1
    logger.debug("Longest fitting prefix found")
    return length


def _fit_text(
    text: str,
    font: str,
    sizes: tuple[int, ...],
    max_lines: int,
) -> tuple[int, list[str]]:
    """Choisit le plus grand corps dont le texte tient en `max_lines` lignes.

    Si aucun corps ne convient, le plus petit est gardé et le texte est
    coupé avec des points de suspension.

    Args:
        text: Texte déjà nettoyé.
        font: Nom de ressource de la police.
        sizes: Corps possibles, du plus grand au plus petit.
        max_lines: Nombre maximal de lignes.

    Returns:
        Le corps choisi et les lignes à écrire.
    """
    chosen_size = sizes[-1]
    lines: list[str] = []
    for size in sizes:
        lines = _wrap_text(text, font, size, BODY_MAX_WIDTH)
        chosen_size = size
        if len(lines) <= max_lines:
            break
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = _shorten(lines[-1], font, chosen_size)
        logger.warning("Certificate text shortened to fit the page")
    else:
        logger.debug("Certificate text fits at size %d", chosen_size)
    return chosen_size, lines


def _shorten(line: str, font: str, size: float) -> str:
    """Raccourcit une ligne et lui ajoute des points de suspension.

    Args:
        line: Dernière ligne autorisée, déjà coupée.
        font: Nom de ressource de la police.
        size: Corps de la police, en points.

    Returns:
        La ligne qui tient, points de suspension compris.
    """
    shortened = line
    while shortened and (
        _text_width(shortened + ELLIPSIS, font, size) > BODY_MAX_WIDTH
    ):
        shortened = shortened[:-1]
    logger.debug("Certificate line shortened")
    return shortened.rstrip() + ELLIPSIS


def _number(value: float) -> str:
    """Écrit un nombre PDF, sans zéro inutile.

    Args:
        value: Nombre à écrire.

    Returns:
        Le nombre, avec deux décimales au plus.
    """
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    logger.debug("PDF number written")
    return text or "0"


def _pdf_string(text: str) -> bytes:
    """Écrit un texte comme chaîne littérale PDF, encodée en WinAnsi.

    Args:
        text: Texte déjà nettoyé.

    Returns:
        La chaîne entre parenthèses, avec `\\`, `(` et `)` protégés.
    """
    encoded = _encode_text(text)
    for special in (b"\\", b"(", b")"):
        encoded = encoded.replace(special, b"\\" + special)
    logger.debug("PDF string written")
    return b"(" + encoded + b")"


class _Page:
    """Opérations de dessin d'une page, accumulées dans un flux de contenu."""

    def __init__(self) -> None:
        """Crée une page vide.

        Returns:
            None
        """
        self._operations: list[bytes] = []
        logger.debug("Certificate page started")

    def add(self, operation: str) -> None:
        """Ajoute une opération de dessin.

        Args:
            operation: Opérateur PDF et ses opérandes.

        Returns:
            None
        """
        self._operations.append(operation.encode("ascii"))
        logger.debug("Drawing operation added")

    def fill_color(self, color: tuple[float, float, float]) -> None:
        """Choisit la couleur de remplissage et du texte.

        Args:
            color: Rouge, vert et bleu, de 0 à 1.

        Returns:
            None
        """
        self.add("{} {} {} rg".format(*map(_number, color)))
        logger.debug("Fill color set")

    def stroke_color(self, color: tuple[float, float, float]) -> None:
        """Choisit la couleur des traits.

        Args:
            color: Rouge, vert et bleu, de 0 à 1.

        Returns:
            None
        """
        self.add("{} {} {} RG".format(*map(_number, color)))
        logger.debug("Stroke color set")

    def rectangle(
        self, x: float, y: float, width: float, height: float, paint: str
    ) -> None:
        """Dessine un rectangle.

        Args:
            x: Abscisse du coin inférieur gauche.
            y: Ordonnée du coin inférieur gauche.
            width: Largeur.
            height: Hauteur.
            paint: Opérateur de peinture : `f` (remplir) ou `S` (tracer).

        Returns:
            None
        """
        values = map(_number, (x, y, width, height))
        self.add("{} {} {} {} re {}".format(*values, paint))
        logger.debug("Rectangle drawn")

    def line(
        self,
        start: tuple[float, float],
        end: tuple[float, float],
        thickness: float,
    ) -> None:
        """Trace un segment.

        Args:
            start: Point de départ.
            end: Point d'arrivée.
            thickness: Épaisseur du trait.

        Returns:
            None
        """
        self.add(f"{_number(thickness)} w")
        self.add("{} {} m {} {} l S".format(*map(_number, (*start, *end))))
        logger.debug("Line drawn")

    def circle(self, x: float, y: float, radius: float) -> None:
        """Trace un cercle, en quatre courbes de Bézier.

        Args:
            x: Abscisse du centre.
            y: Ordonnée du centre.
            radius: Rayon.

        Returns:
            None
        """
        k = radius * CIRCLE_CONTROL_RATIO
        points = (
            (x + radius, y, x + radius, y + k, x + k, y + radius, x, y + radius),
            (x - k, y + radius, x - radius, y + k, x - radius, y),
            (x - radius, y - k, x - k, y - radius, x, y - radius),
            (x + k, y - radius, x + radius, y - k, x + radius, y),
        )
        self.add("{} {} m".format(*map(_number, points[0][:2])))
        self.add("{} {} {} {} {} {} c".format(*map(_number, points[0][2:])))
        for curve in points[1:]:
            self.add("{} {} {} {} {} {} c".format(*map(_number, curve)))
        self.add("S")
        logger.debug("Circle drawn")

    def text(
        self,
        text: str,
        x: float,
        y: float,
        font: str,
        size: float,
        spacing: float = 0,
    ) -> None:
        """Écrit un texte dont `x` est le bord gauche.

        Args:
            text: Texte déjà nettoyé.
            x: Abscisse du début du texte.
            y: Ordonnée de la ligne de base.
            font: Nom de ressource de la police.
            size: Corps de la police, en points.
            spacing: Espace ajouté après chaque caractère.

        Returns:
            None
        """
        self._operations.append(
            f"BT /{font} {_number(size)} Tf {_number(spacing)} Tc "
            f"1 0 0 1 {_number(x)} {_number(y)} Tm ".encode("ascii")
            + _pdf_string(text)
            + b" Tj ET"
        )
        logger.debug("Text drawn")

    def centered_text(
        self, text: str, y: float, font: str, size: float, spacing: float = 0
    ) -> None:
        """Écrit un texte centré sur la page.

        Args:
            text: Texte déjà nettoyé.
            y: Ordonnée de la ligne de base.
            font: Nom de ressource de la police.
            size: Corps de la police, en points.
            spacing: Espace ajouté après chaque caractère.

        Returns:
            None
        """
        # l'espacement suit aussi le dernier caractère : on l'ôte du calcul
        width = _text_width(text, font, size, spacing) - spacing
        self.text(text, CENTER_X - width / 2, y, font, size, spacing)
        logger.debug("Centered text drawn")

    def right_text(
        self, text: str, right_x: float, y: float, font: str, size: float
    ) -> None:
        """Écrit un texte dont `right_x` est le bord droit.

        Args:
            text: Texte déjà nettoyé.
            right_x: Abscisse du bord droit du texte.
            y: Ordonnée de la ligne de base.
            font: Nom de ressource de la police.
            size: Corps de la police, en points.

        Returns:
            None
        """
        width = _text_width(text, font, size)
        self.text(text, right_x - width, y, font, size)
        logger.debug("Right-aligned text drawn")

    def content(self) -> bytes:
        """Donne le flux de contenu de la page.

        Returns:
            Les opérations, une par ligne.
        """
        logger.debug("Certificate page content read")
        return b"\n".join(self._operations)


def _draw_certificate(
    document: CertificateDocument, student_name: str, course_title: str
) -> bytes:
    """Dessine toute la page du certificat.

    Args:
        document: Informations à imprimer.
        student_name: Nom de l'élève, déjà nettoyé.
        course_title: Intitulé du cours, déjà nettoyé.

    Returns:
        Le flux de contenu de la page.
    """
    page = _Page()
    _draw_frame_and_header(page)
    _draw_body(page, document, student_name, course_title)
    _draw_footer(page, document)
    logger.debug("Certificate page drawn")
    return page.content()


def _draw_frame_and_header(page: _Page) -> None:
    """Dessine le double cadre et le bandeau d'en-tête.

    Args:
        page: Page à dessiner.

    Returns:
        None
    """
    page.stroke_color(NAVY)
    page.add("3 w")
    page.rectangle(24, 24, PAGE_WIDTH - 48, PAGE_HEIGHT - 48, "S")
    page.stroke_color(GOLD)
    page.add("0.75 w")
    page.rectangle(32, 32, PAGE_WIDTH - 64, PAGE_HEIGHT - 64, "S")
    page.fill_color(NAVY)
    page.rectangle(32, 468, PAGE_WIDTH - 64, 95, "f")
    page.fill_color(WHITE)
    page.centered_text(BRAND_TEXT, 538, BOLD_FONT, 13, spacing=6)
    page.centered_text(TITLE_TEXT, 492, BOLD_FONT, 32, spacing=1)
    logger.debug("Certificate frame and header drawn")


def _draw_body(
    page: _Page,
    document: CertificateDocument,
    student_name: str,
    course_title: str,
) -> None:
    """Écrit le nom de l'élève, l'intitulé du cours et le score.

    Args:
        page: Page à dessiner.
        document: Informations à imprimer.
        student_name: Nom de l'élève, déjà nettoyé.
        course_title: Intitulé du cours, déjà nettoyé.

    Returns:
        None
    """
    page.fill_color(GRAY)
    page.centered_text(AWARDED_TO_TEXT, 425, ITALIC_FONT, 16)
    name_size, name_lines = _fit_text(student_name, BOLD_FONT, NAME_FONT_SIZES, 1)
    page.fill_color(INK)
    page.centered_text(name_lines[0], 372, BOLD_FONT, name_size)
    page.stroke_color(GOLD)
    page.line((CENTER_X - 210, 352), (CENTER_X + 210, 352), 1.2)
    page.fill_color(GRAY)
    page.centered_text(COURSE_INTRO_TEXT, 318, ITALIC_FONT, 16)
    course_size, course_lines = _fit_text(
        course_title, BOLD_FONT, COURSE_FONT_SIZES, COURSE_MAX_LINES
    )
    page.fill_color(NAVY)
    for index, course_line in enumerate(course_lines):
        baseline = 276 - index * course_size * 1.25
        page.centered_text(course_line, baseline, BOLD_FONT, course_size)
    if document.final_score_percent is not None:
        page.fill_color(INK)
        score_text = SCORE_TEXT.format(score=document.final_score_percent)
        page.centered_text(score_text, 196, REGULAR_FONT, 15)
    else:
        logger.debug("No final quiz score to print")
    logger.debug("Certificate body drawn")


def _draw_footer(page: _Page, document: CertificateDocument) -> None:
    """Écrit la date, le numéro, le sceau et la mention du pied de page.

    Args:
        page: Page à dessiner.
        document: Informations à imprimer.

    Returns:
        None
    """
    page.stroke_color(LIGHT_GRAY)
    page.line((70, 140), (PAGE_WIDTH - 70, 140), 0.8)
    page.fill_color(GRAY)
    page.text(ISSUED_LABEL, 70, 118, REGULAR_FONT, 10)
    page.right_text(NUMBER_LABEL, PAGE_WIDTH - 70, 118, REGULAR_FONT, 10)
    page.fill_color(INK)
    page.text(_clean_text(document.issued_on), 70, 98, BOLD_FONT, 15)
    page.right_text(
        _clean_text(document.certificate_number),
        PAGE_WIDTH - 70,
        98,
        BOLD_FONT,
        15,
    )
    _draw_seal(page, CENTER_X, 100)
    page.fill_color(GRAY)
    page.centered_text(FOOTER_TEXT, 52, REGULAR_FONT, 9)
    logger.debug("Certificate footer drawn")


def _draw_seal(page: _Page, x: float, y: float) -> None:
    """Dessine un sceau : deux cercles et une coche.

    Args:
        page: Page à dessiner.
        x: Abscisse du centre.
        y: Ordonnée du centre.

    Returns:
        None
    """
    page.stroke_color(GOLD)
    page.add("2 w")
    page.circle(x, y, 30)
    page.stroke_color(NAVY)
    page.add("0.75 w")
    page.circle(x, y, 25)
    page.add("3 w 1 J 1 j")
    page.add(
        "{} {} m {} {} l {} {} l S".format(
            *map(_number, (x - 12, y, x - 4, y - 9, x + 13, y + 11))
        )
    )
    logger.debug("Certificate seal drawn")


def _utf16_hex(text: str) -> str:
    """Écrit un texte comme chaîne hexadécimale UTF-16 des métadonnées PDF.

    Args:
        text: Texte à écrire.

    Returns:
        La chaîne entre chevrons, avec sa marque d'ordre des octets.
    """
    encoded = "\ufeff" + text
    logger.debug("PDF metadata text written")
    return "<" + encoded.encode("utf-16-be").hex().upper() + ">"


def _assemble_pdf(content: bytes, title: str) -> bytes:
    """Assemble les objets PDF, la table des références et la fin du fichier.

    Args:
        content: Flux de contenu de la page.
        title: Titre du document, affiché par les lecteurs.

    Returns:
        Le fichier PDF complet.
    """
    fonts = " ".join(
        f"/{resource} {number} 0 R"
        for resource, number in zip(FONT_NAMES, range(4, 7))
    )
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R /Lang (fr-FR) "
        b"/ViewerPreferences << /DisplayDocTitle true >> >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_WIDTH} "
            f"{PAGE_HEIGHT}] /Resources << /Font << {fonts} >> >> "
            f"/Contents 7 0 R >>"
        ).encode("ascii"),
        *(
            (
                f"<< /Type /Font /Subtype /Type1 /BaseFont /{name} "
                f"/Encoding /WinAnsiEncoding >>"
            ).encode("ascii")
            for name in FONT_NAMES.values()
        ),
        f"<< /Length {len(content)} >>\nstream\n".encode("ascii")
        + content
        + b"\nendstream",
        (
            f"<< /Title {_utf16_hex(title)} /Author {_utf16_hex('EpiDev')} "
            f"/Creator {_utf16_hex('EpiDev')} "
            f"/Producer {_utf16_hex('EpiDev')} >>"
        ).encode("ascii"),
    ]
    pdf = _write_objects(objects)
    logger.debug("PDF assembled from %d objects", len(objects))
    return pdf


def _write_objects(objects: list[bytes]) -> bytes:
    """Écrit les objets numérotés, puis la table des références croisées.

    Args:
        objects: Corps des objets, le premier étant l'objet 1 (le
            catalogue) et le dernier le dictionnaire d'informations.

    Returns:
        Le fichier PDF complet.
    """
    pdf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf += f"{number} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
    xref_offset = len(pdf)
    pdf += f"xref\n0 {len(objects) + 1}\n".encode("ascii")
    pdf += b"0000000000 65535 f \n"
    for offset in offsets:
        pdf += f"{offset:010d} 00000 n \n".encode("ascii")
    pdf += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R "
        f"/Info {len(objects)} 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n"
    ).encode("ascii")
    logger.debug("PDF objects written")
    return bytes(pdf)
