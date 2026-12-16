"""Construit des diagrammes draw.io (format mxfile) disposés sur une grille de lignes et de colonnes."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from xml.sax.saxutils import escape, quoteattr

logger = logging.getLogger(__name__)

FONT_FAMILY = "Helvetica"
NODE_FONT_SIZE = 14
DETAIL_FONT_SIZE = 12
EDGE_FONT_SIZE = 13
TITLE_FONT_SIZE = 22
SUBTITLE_FONT_SIZE = 14
LINE_HEIGHT_RATIO = 1.2
TEXT_COLOR = "#1A1A1A"
DETAIL_COLOR = "#333333"
# marge de sécurité sur la largeur mesurée (rendu des polices variable)
TEXT_WIDTH_SAFETY = 1.08

PAGE_MARGIN = 40
TITLE_HEIGHT = 92
LANE_HEADER_HEIGHT = 40
LANE_TOP_PADDING = 24
LANE_BOTTOM_PADDING = 28
COLUMN_PADDING = 32
ROW_GAP = 64
LEGEND_GAP = 40
LEGEND_WIDTH = 260
LEGEND_ITEM_HEIGHT = 34
NOTE_FONT_SIZE = 13
COLLISION_MARGIN = 6
GUTTER_STEP = 12

# largeurs Helvetica (unités pour 1000), métriques identiques à Arial et Liberation Sans
_HELVETICA_WIDTHS = {
    " ": 278, "!": 278, '"': 355, "#": 556, "$": 556, "%": 889, "&": 667,
    "'": 191, "(": 333, ")": 333, "*": 389, "+": 584, ",": 278, "-": 333,
    ".": 278, "/": 278, ":": 278, ";": 278, "<": 584, "=": 584, ">": 584,
    "?": 556, "@": 1015, "[": 278, "\\": 278, "]": 278, "^": 469, "_": 556,
    "`": 333, "{": 334, "|": 260, "}": 334, "~": 584, "«": 556, "»": 556,
    "’": 222, "…": 1000, "→": 1000, "·": 278, "≥": 549, "≤": 549, "×": 584,
    "÷": 549, "–": 556, "—": 1000, "✓": 800, "⚠": 1000, "€": 556,
    "a": 556, "b": 556, "c": 500, "d": 556, "e": 556, "f": 278, "g": 556,
    "h": 556, "i": 222, "j": 222, "k": 500, "l": 222, "m": 833, "n": 556,
    "o": 556, "p": 556, "q": 556, "r": 333, "s": 500, "t": 278, "u": 556,
    "v": 500, "w": 722, "x": 500, "y": 500, "z": 500,
    "A": 667, "B": 667, "C": 722, "D": 722, "E": 667, "F": 611, "G": 778,
    "H": 722, "I": 278, "J": 500, "K": 667, "L": 556, "M": 833, "N": 722,
    "O": 778, "P": 667, "Q": 778, "R": 722, "S": 667, "T": 611, "U": 722,
    "V": 667, "W": 944, "X": 667, "Y": 667, "Z": 611,
}
_ACCENT_BASES = {
    "àâä": "a", "éèêë": "e", "îï": "i", "ôö": "o", "ùûü": "u", "ç": "c",
    "ÀÂÄ": "A", "ÉÈÊË": "E", "ÎÏ": "I", "ÔÖ": "O", "ÙÛÜ": "U", "Ç": "C",
    "œ": "m", "Œ": "W", "æ": "m",
}
_DEFAULT_CHAR_WIDTH = 600


@dataclass(frozen=True)
class Kind:
    """Apparence d'une catégorie de forme (couleurs, forme, taille par défaut)."""

    legend: str
    shape: str
    fill: str
    stroke: str
    width: int = 230
    min_height: int = 56
    bold: bool = False
    dashed: bool = False
    font_color: str = TEXT_COLOR


KINDS: dict[str, Kind] = {
    "start": Kind("Début", "ellipse", "#FFFFFF", "#333333", 180, 56, bold=True),
    "end": Kind("Fin (réussite)", "ellipse", "#D5E8D4", "#82B366", 220, 64, bold=True),
    "fail": Kind("Fin sur refus (ce que voit l'utilisateur)", "ellipse", "#F8CECC", "#B85450", 250, 70),
    "user": Kind("Action de l'utilisateur", "rect", "#DAE8FC", "#6C8EBF"),
    "ui": Kind("Interface (page, formulaire)", "rect", "#E1D5E7", "#9673A6"),
    "server": Kind("Traitement serveur (Flask)", "rect", "#A9C8EC", "#2E5C8A"),
    "decision": Kind("Décision / condition", "rhombus", "#FFF2CC", "#D6B656", 250, 100),
    "success": Kind("Résultat réussi", "rect", "#D5E8D4", "#82B366"),
    "error": Kind("Erreur ou refus (le parcours continue)", "rect", "#F8CECC", "#B85450"),
    "db": Kind("Base de données SQLite", "cylinder", "#EEEEEE", "#666666", 210, 70),
    "io": Kind("Entrée / sortie de données", "parallelogram", "#D9F2EF", "#3F8F86", 240, 56),
    "external": Kind("Service externe", "rect", "#FFE6CC", "#D79B00"),
    "disabled": Kind("Fonction désactivée ou absente", "rect", "#FFFFFF", "#999999", dashed=True, font_color="#555555"),
    "note": Kind("Remarque", "note", "#FFFBE6", "#B5A642", 260, 40),
}

LANE_COLORS = {
    "user": ("#DAE8FC", "#6C8EBF"),
    "ui": ("#E1D5E7", "#9673A6"),
    "server": ("#C9DCF2", "#2E5C8A"),
    "db": ("#EEEEEE", "#666666"),
    "external": ("#FFE6CC", "#D79B00"),
    "neutral": ("#F2F2F2", "#8C8C8C"),
}

EDGE_STYLES = {
    "flow": "strokeColor=#333333;strokeWidth=2;endArrow=block;endFill=1;",
    "alt": "strokeColor=#555555;strokeWidth=1.5;endArrow=block;endFill=1;",
    "refuse": "strokeColor=#B85450;strokeWidth=1.5;endArrow=block;endFill=1;",
    "data": "strokeColor=#666666;strokeWidth=1.5;dashed=1;endArrow=open;endFill=0;",
    "off": "strokeColor=#999999;strokeWidth=1.5;dashed=1;dashPattern=2 4;endArrow=open;endFill=0;",
}
EDGE_LEGENDS = {
    "flow": "Enchaînement principal",
    "alt": "Enchaînement secondaire",
    "refuse": "Branche de refus",
    "data": "Lecture / écriture de données",
    "off": "Échange désactivé",
}


class LayoutError(Exception):
    """Signale une disposition impossible (chevauchement ou flèche qui traverse une forme)."""


def char_width(character: str, font_size: float) -> float:
    """Donne la largeur approchée d'un caractère en pixels.

    Les lettres accentuées prennent la largeur de leur lettre de base.

    Args:
        character: Caractère à mesurer.
        font_size: Taille de la police en pixels.

    Returns:
        La largeur en pixels.
    """
    width = _HELVETICA_WIDTHS.get(character)
    if width is None:
        for accented, base in _ACCENT_BASES.items():
            if character in accented:
                width = _HELVETICA_WIDTHS[base]
                break
        else:
            width = 556 if character.isdigit() else _DEFAULT_CHAR_WIDTH
    return width * font_size / 1000


def text_width(text: str, font_size: float, bold: bool = False) -> float:
    """Mesure une ligne de texte, avec la marge de sécurité.

    Args:
        text: Texte sur une seule ligne.
        font_size: Taille de la police en pixels.
        bold: Vrai pour un texte en gras (environ 7 % plus large).

    Returns:
        La largeur estimée en pixels.
    """
    width = sum(char_width(character, font_size) for character in text)
    if bold:
        width *= 1.07
    return width * TEXT_WIDTH_SAFETY


def wrap_lines(text: str, available_width: float, font_size: float, bold: bool = False) -> int:
    """Compte les lignes qu'occupera un texte replié à une largeur donnée.

    Le repli se fait aux espaces, comme le navigateur ; un mot trop long est
    coupé (`word-wrap: break-word` de draw.io).

    Args:
        text: Texte, avec d'éventuels retours à la ligne.
        available_width: Largeur disponible en pixels.
        font_size: Taille de la police en pixels.
        bold: Vrai pour un texte en gras.

    Returns:
        Le nombre de lignes.
    """
    line_count = 0
    for paragraph in text.split("\n"):
        current = 0.0
        lines_in_paragraph = 1
        space = text_width(" ", font_size, bold)
        for word in paragraph.split(" "):
            word_width = text_width(word, font_size, bold)
            if current == 0:
                current = word_width
            elif current + space + word_width <= available_width:
                current += space + word_width
            else:
                lines_in_paragraph += 1
                current = word_width
            while current > available_width:
                lines_in_paragraph += 1
                current -= available_width
        line_count += lines_in_paragraph
    return line_count


def widest_word(text: str, font_size: float, bold: bool = False) -> float:
    """Donne la largeur du mot le plus long d'un texte.

    Args:
        text: Texte à examiner.
        font_size: Taille de la police en pixels.
        bold: Vrai pour un texte en gras.

    Returns:
        La largeur en pixels.
    """
    words = text.replace("\n", " ").split(" ")
    return max((text_width(word, font_size, bold) for word in words), default=0.0)


@dataclass
class Node:
    """Forme placée dans la grille (ligne, colonne) d'une page."""

    node_id: str
    kind: str
    text: str
    row: int
    col: int
    detail: str | None = None
    width: int | None = None
    x: float = 0.0
    y: float = 0.0
    w: float = 0.0
    h: float = 0.0

    @property
    def cx(self) -> float:
        """Abscisse du centre."""
        return self.x + self.w / 2

    @property
    def cy(self) -> float:
        """Ordonnée du centre."""
        return self.y + self.h / 2


@dataclass
class Edge:
    """Flèche entre deux formes, avec son libellé et son tracé calculé."""

    source: str
    target: str
    label: str | None = None
    style: str = "flow"
    points: list[tuple[float, float]] = field(default_factory=list)
    label_position: float = 0.0


@dataclass
class Lane:
    """Couloir vertical (acteur ou couche) qui regroupe une ou plusieurs colonnes."""

    title: str
    color: str
    columns: list[int]


@dataclass
class Page:
    """Page d'un fichier draw.io : titre, couloirs, formes, flèches et notes."""

    name: str
    title: str
    subtitle: str
    lanes: list[Lane] = field(default_factory=list)
    nodes: dict[str, Node] = field(default_factory=dict)
    edges: list[Edge] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    notes_title: str = "À retenir"
    column_widths: dict[int, int] = field(default_factory=dict)

    def lane(self, title: str, color: str, *columns: int) -> "Page":
        """Ajoute un couloir qui couvre les colonnes indiquées.

        Args:
            title: Titre affiché en tête du couloir.
            color: Clé de `LANE_COLORS`.
            *columns: Colonnes de la grille couvertes par le couloir.

        Returns:
            La page, pour enchaîner les appels.
        """
        self.lanes.append(Lane(title, color, list(columns)))
        return self

    def add(
        self,
        node_id: str,
        kind: str,
        text: str,
        row: int,
        col: int,
        detail: str | None = None,
        width: int | None = None,
    ) -> "Page":
        """Ajoute une forme dans la grille.

        Args:
            node_id: Identifiant unique dans la page.
            kind: Clé de `KINDS`.
            text: Texte principal (retours à la ligne permis).
            row: Ligne de la grille (0 en haut).
            col: Colonne de la grille (0 à gauche).
            detail: Texte technique secondaire, en plus petit.
            width: Largeur imposée, sinon celle du type.

        Returns:
            La page, pour enchaîner les appels.

        Raises:
            LayoutError: Si l'identifiant existe déjà ou si la case est prise.
        """
        if node_id in self.nodes:
            raise LayoutError(f"{self.name}: identifiant en double {node_id}")
        for other in self.nodes.values():
            if other.row == row and other.col == col:
                raise LayoutError(
                    f"{self.name}: case ({row}, {col}) déjà prise par {other.node_id}"
                )
        if kind not in KINDS:
            raise LayoutError(f"{self.name}: type inconnu {kind}")
        self.nodes[node_id] = Node(node_id, kind, text, row, col, detail, width)
        return self

    def link(self, source: str, target: str, label: str | None = None, style: str | None = None) -> "Page":
        """Ajoute une flèche ; le style suit la cible si rien n'est précisé.

        Args:
            source: Identifiant de la forme de départ.
            target: Identifiant de la forme d'arrivée.
            label: Libellé (Oui, Non, Valide…).
            style: Clé de `EDGE_STYLES`, sinon « refuse » vers une erreur et
                « flow » ailleurs.

        Returns:
            La page, pour enchaîner les appels.
        """
        if style is None:
            target_kind = self.nodes[target].kind if target in self.nodes else ""
            style = "refuse" if target_kind in ("fail", "error") else "flow"
        self.edges.append(Edge(source, target, label, style))
        return self

    def chain(self, *node_ids: str) -> "Page":
        """Relie une suite de formes par des flèches sans libellé.

        Args:
            *node_ids: Identifiants dans l'ordre du parcours.

        Returns:
            La page, pour enchaîner les appels.
        """
        for source, target in zip(node_ids, node_ids[1:]):
            self.link(source, target)
        return self


@dataclass
class Diagram:
    """Fichier draw.io composé d'une ou plusieurs pages."""

    file_name: str
    pages: list[Page]


def _size_node(node: Node) -> None:
    """Calcule la largeur et la hauteur d'une forme d'après son texte.

    Args:
        node: Forme à dimensionner (modifiée sur place).

    Returns:
        None
    """
    kind = KINDS[node.kind]
    width = float(node.width or kind.width)
    line_height = NODE_FONT_SIZE * LINE_HEIGHT_RATIO
    detail_line_height = DETAIL_FONT_SIZE * LINE_HEIGHT_RATIO
    inner_ratio, fixed_padding = _inner_ratio(kind.shape)
    # élargit la forme si un mot ne tient pas sur une ligne
    needed = max(
        widest_word(node.text, NODE_FONT_SIZE, kind.bold),
        widest_word(node.detail or "", DETAIL_FONT_SIZE),
    )
    while width * inner_ratio - fixed_padding < needed:
        width += 10
    available = width * inner_ratio - fixed_padding
    text_height = wrap_lines(node.text, available, NODE_FONT_SIZE, kind.bold) * line_height
    if node.detail:
        text_height += wrap_lines(node.detail, available, DETAIL_FONT_SIZE) * detail_line_height
    match kind.shape:
        case "rhombus":
            height = 2 * text_height + 28
        case "ellipse":
            height = text_height / 0.68 + 14
        case "cylinder":
            height = text_height + 46
        case "note":
            height = text_height + 24
        case _:
            height = text_height + 24
    node.w = width
    node.h = max(float(kind.min_height), math.ceil(height / 2) * 2)


def _inner_ratio(shape: str) -> tuple[float, float]:
    """Donne la part de la largeur réservée au texte pour une forme.

    Args:
        shape: Nom de la forme (rect, rhombus, ellipse…).

    Returns:
        Un couple (proportion de la largeur, marge fixe en pixels).
    """
    match shape:
        case "rhombus":
            return 0.5, 4.0
        case "ellipse":
            return 0.7, 8.0
        case "parallelogram":
            return 0.8, 12.0
        case "note":
            return 1.0, 30.0
        case _:
            return 1.0, 20.0


def _shape_spacing(node: Node) -> str:
    """Donne les marges internes draw.io qui replient le texte comme prévu.

    Args:
        node: Forme dimensionnée.

    Returns:
        Le fragment de style des marges.
    """
    shape = KINDS[node.kind].shape
    match shape:
        case "rhombus":
            side = node.w * 0.25
            return f"spacing=2;spacingLeft={side:.0f};spacingRight={side:.0f};"
        case "ellipse":
            side = node.w * 0.15
            return f"spacing=4;spacingLeft={side:.0f};spacingRight={side:.0f};"
        case "parallelogram":
            side = node.w * 0.1 + 2
            return f"spacing=4;spacingLeft={side:.0f};spacingRight={side:.0f};"
        case "cylinder":
            return "spacing=4;spacingLeft=6;spacingRight=6;spacingTop=14;"
        case "note":
            return "spacing=4;spacingLeft=11;spacingRight=15;align=left;"
        case _:
            return "spacing=4;spacingLeft=6;spacingRight=6;"


def _node_style(node: Node) -> str:
    """Construit le style draw.io d'une forme.

    Args:
        node: Forme à styler.

    Returns:
        La chaîne de style draw.io.
    """
    kind = KINDS[node.kind]
    shape_style = {
        "rect": "rounded=1;arcSize=12;",
        "rhombus": "rhombus;",
        "ellipse": "ellipse;",
        "cylinder": "shape=cylinder3;boundedLbl=1;backgroundOutline=1;size=12;",
        "parallelogram": "shape=parallelogram;perimeter=parallelogramPerimeter;fixedSize=1;size=18;",
        "note": "shape=note;size=14;",
    }[kind.shape]
    style = (
        f"{shape_style}whiteSpace=wrap;html=1;fillColor={kind.fill};strokeColor={kind.stroke};"
        f"fontColor={kind.font_color};fontFamily={FONT_FAMILY};fontSize={NODE_FONT_SIZE};"
        f"strokeWidth=1.5;{_shape_spacing(node)}"
    )
    if kind.bold:
        style += "fontStyle=1;"
    if kind.dashed:
        style += "dashed=1;"
    return style


def _node_label(node: Node) -> str:
    """Construit le libellé HTML d'une forme (texte puis détail technique).

    Args:
        node: Forme à libeller.

    Returns:
        Le libellé HTML, avant échappement XML.
    """
    label = "<br>".join(escape(line) for line in node.text.split("\n"))
    if node.detail:
        detail = "<br>".join(escape(line) for line in node.detail.split("\n"))
        label += (
            f'<br><span style="font-size:{DETAIL_FONT_SIZE}px;color:{DETAIL_COLOR};">'
            f"{detail}</span>"
        )
    return label


@dataclass
class _Box:
    """Rectangle d'obstacle pour le routage des flèches."""

    node_id: str
    x1: float
    y1: float
    x2: float
    y2: float


class _Layout:
    """Calcule la position des formes et le tracé des flèches d'une page."""

    def __init__(self, page: Page) -> None:
        """Prépare la disposition d'une page.

        Args:
            page: Page à disposer.

        Returns:
            None
        """
        self.page = page
        self.col_x: dict[int, float] = {}
        self.col_w: dict[int, float] = {}
        self.row_y: dict[int, float] = {}
        self.row_h: dict[int, float] = {}
        self.content_top = PAGE_MARGIN + TITLE_HEIGHT
        self.content_height = 0.0
        # segments tracés : (début, fin, flèche, source, cible)
        self.segments: list[tuple[tuple[float, float], tuple[float, float], int, str, str]] = []
        # côté d'une forme -> liste de (sens « in » ou « out », flèche)
        self.port_usage: dict[tuple[str, str], list[tuple[str, int]]] = {}

    def run(self) -> None:
        """Dimensionne, place les formes puis trace les flèches.

        Returns:
            None

        Raises:
            LayoutError: Si une flèche ne trouve aucun tracé libre.
        """
        for node in self.page.nodes.values():
            _size_node(node)
        self._place_columns()
        self._place_rows()
        for node in self.page.nodes.values():
            node.x = self.col_x[node.col] + (self.col_w[node.col] - node.w) / 2
            node.y = self.row_y[node.row] + (self.row_h[node.row] - node.h) / 2
        self._check_overlaps()
        for edge in self.page.edges:
            self._route(edge)
        # second passage : chaque flèche voit alors toutes les autres
        for _ in range(2):
            for edge in self.page.edges:
                self._forget(edge)
                self._route(edge)
        logger.debug("Page %s laid out", self.page.name)

    def _forget(self, edge: Edge) -> None:
        """Retire une flèche des obstacles déjà tracés avant de la retracer.

        Args:
            edge: Flèche à retirer.

        Returns:
            None
        """
        key = id(edge)
        self.segments = [segment for segment in self.segments if segment[2] != key]
        self.port_usage = {
            port: [usage for usage in usages if usage[1] != key]
            for port, usages in self.port_usage.items()
        }

    def _place_columns(self) -> None:
        """Calcule la largeur et l'abscisse de chaque colonne.

        Returns:
            None
        """
        columns = sorted({node.col for node in self.page.nodes.values()})
        for lane in self.page.lanes:
            columns.extend(col for col in lane.columns if col not in columns)
        columns = sorted(set(columns))
        x = PAGE_MARGIN
        for col in range(0, max(columns) + 1):
            widths = [node.w for node in self.page.nodes.values() if node.col == col]
            width = max(widths, default=120.0) + 2 * COLUMN_PADDING
            width = max(width, float(self.page.column_widths.get(col, 0)))
            self.col_x[col] = x
            self.col_w[col] = width
            x += width

    def _place_rows(self) -> None:
        """Calcule la hauteur et l'ordonnée de chaque ligne.

        Returns:
            None
        """
        rows = sorted({node.row for node in self.page.nodes.values()})
        top = self.content_top + (LANE_HEADER_HEIGHT + LANE_TOP_PADDING if self.page.lanes else 0)
        y = top
        for row in range(0, max(rows) + 1):
            heights = [node.h for node in self.page.nodes.values() if node.row == row]
            height = max(heights, default=0.0)
            self.row_y[row] = y
            self.row_h[row] = height
            y += height + (ROW_GAP if heights else 0)
        self.content_height = y - ROW_GAP - self.content_top + (LANE_BOTTOM_PADDING if self.page.lanes else 0)

    def _check_overlaps(self) -> None:
        """Vérifie qu'aucune forme n'en chevauche une autre.

        Returns:
            None

        Raises:
            LayoutError: Si deux formes se chevauchent.
        """
        nodes = list(self.page.nodes.values())
        for i, first in enumerate(nodes):
            for second in nodes[i + 1:]:
                if (
                    first.x < second.x + second.w and second.x < first.x + first.w
                    and first.y < second.y + second.h and second.y < first.y + first.h
                ):
                    raise LayoutError(f"{self.page.name}: {first.node_id} chevauche {second.node_id}")

    def _boxes(self, excluded: set[str]) -> list[_Box]:
        """Donne les obstacles du routage, sauf les formes exclues.

        Args:
            excluded: Identifiants des formes à ignorer (départ, arrivée).

        Returns:
            La liste des rectangles agrandis d'une marge.
        """
        return [
            _Box(node.node_id, node.x - COLLISION_MARGIN, node.y - COLLISION_MARGIN,
                 node.x + node.w + COLLISION_MARGIN, node.y + node.h + COLLISION_MARGIN)
            for node in self.page.nodes.values()
            if node.node_id not in excluded
        ]

    def _route(self, edge: Edge) -> None:
        """Choisit le tracé orthogonal le plus simple qui ne traverse aucune forme.

        Args:
            edge: Flèche à tracer (modifiée sur place).

        Returns:
            None

        Raises:
            LayoutError: Si la source ou la cible est inconnue, ou si aucun
                tracé ne contourne les formes.
        """
        try:
            source = self.page.nodes[edge.source]
            target = self.page.nodes[edge.target]
        except KeyError as err:
            logger.error("Unknown node in edge %s -> %s", edge.source, edge.target)
            raise LayoutError(f"{self.page.name}: forme inconnue {err}") from err
        boxes = self._boxes({source.node_id, target.node_id})
        best: tuple[float, list[tuple[float, float]]] | None = None
        for candidate in self._candidates(source, target):
            score = self._score(candidate, boxes, source, target)
            score += self._port_penalty(candidate, source, target)
            if best is None or score < best[0]:
                best = (score, candidate)
        if best is None or best[0] >= 10_000:
            raise LayoutError(
                f"{self.page.name}: aucun tracé libre pour {edge.source} -> {edge.target}"
            )
        edge.points = best[1]
        key = id(edge)
        for start, end in zip(edge.points, edge.points[1:]):
            self.segments.append((start, end, key, source.node_id, target.node_id))
        self.port_usage.setdefault((source.node_id, self._side(source, edge.points[0])), []).append(("out", key))
        self.port_usage.setdefault((target.node_id, self._side(target, edge.points[-1])), []).append(("in", key))
        edge.label_position = self._label_position(edge, source)

    @staticmethod
    def _side(node: Node, point: tuple[float, float]) -> str:
        """Donne le côté d'une forme où se trouve un point d'attache.

        Args:
            node: Forme placée.
            point: Point d'attache sur son bord.

        Returns:
            top, bottom, left ou right.
        """
        if abs(point[1] - node.y) < 0.5:
            return "top"
        if abs(point[1] - (node.y + node.h)) < 0.5:
            return "bottom"
        return "left" if abs(point[0] - node.x) < 0.5 else "right"

    def _port_penalty(self, points: list[tuple[float, float]], source: Node, target: Node) -> float:
        """Pénalise un côté de forme déjà utilisé dans l'autre sens.

        Une flèche qui sort par le côté où une autre entre se superpose à
        elle : le lecteur ne sait plus dans quel sens lire.

        Args:
            points: Polyligne candidate.
            source: Forme de départ.
            target: Forme d'arrivée.

        Returns:
            La pénalité à ajouter au score.
        """
        penalty = 0.0
        for node, point, direction in ((source, points[0], "out"), (target, points[-1], "in")):
            usages = self.port_usage.get((node.node_id, self._side(node, point)), [])
            if any(usage_direction != direction for usage_direction, _ in usages):
                penalty += 600
            elif usages and direction == "out":
                penalty += 150
        return penalty

    def _label_position(self, edge: Edge, source: Node) -> float:
        """Place le libellé près du départ pour une branche de décision.

        Le libellé glisse le long du tracé tant qu'il recouvre une forme.

        Args:
            edge: Flèche déjà tracée.
            source: Forme de départ.

        Returns:
            La position relative draw.io (-1 au départ, 1 à l'arrivée).
        """
        lengths = [abs(b[0] - a[0]) + abs(b[1] - a[1]) for a, b in zip(edge.points, edge.points[1:])]
        total = sum(lengths) or 1.0
        if source.kind == "decision" and edge.label:
            preferred = min(total / 2, 22 + text_width(edge.label, EDGE_FONT_SIZE) / 2)
        else:
            preferred = total / 2
        if edge.label:
            label_w = text_width(edge.label, EDGE_FONT_SIZE, bold=True) + 6
            label_h = EDGE_FONT_SIZE * LINE_HEIGHT_RATIO + 4
            steps = [preferred] + [total * ratio / 20 for ratio in range(2, 19)]
            for distance in steps:
                x, y = _point_at(edge.points, lengths, distance)
                label_box = _Box("label", x - label_w / 2, y - label_h / 2, x + label_w / 2, y + label_h / 2)
                if not any(
                    label_box.x1 < node.x + node.w and node.x < label_box.x2
                    and label_box.y1 < node.y + node.h and node.y < label_box.y2
                    for node in self.page.nodes.values()
                ):
                    preferred = distance
                    break
        return round(2 * preferred / total - 1, 3)

    def _ports(self, node: Node) -> dict[str, tuple[float, float]]:
        """Donne les quatre points d'attache d'une forme.

        Args:
            node: Forme placée.

        Returns:
            Les points top, bottom, left, right.
        """
        return {
            "top": (node.cx, node.y),
            "bottom": (node.cx, node.y + node.h),
            "left": (node.x, node.cy),
            "right": (node.x + node.w, node.cy),
        }

    def _row_gap_above(self, row: int) -> float:
        """Ordonnée du milieu de l'espace libre au-dessus d'une ligne.

        Args:
            row: Ligne de la grille.

        Returns:
            L'ordonnée en pixels.
        """
        return self.row_y[row] - ROW_GAP / 2

    def _row_gap_below(self, row: int) -> float:
        """Ordonnée du milieu de l'espace libre sous une ligne.

        Args:
            row: Ligne de la grille.

        Returns:
            L'ordonnée en pixels.
        """
        return self.row_y[row] + self.row_h[row] + ROW_GAP / 2

    def _column_gutters(self, col: int) -> list[float]:
        """Abscisses des couloirs de passage à gauche et à droite d'une colonne.

        Args:
            col: Colonne de la grille.

        Returns:
            Les deux abscisses (bord gauche et bord droit de la colonne).
        """
        return [self.col_x[col] + 8, self.col_x[col] + self.col_w[col] - 8]

    def _candidates(self, source: Node, target: Node) -> list[list[tuple[float, float]]]:
        """Propose des tracés orthogonaux entre deux formes.

        Args:
            source: Forme de départ.
            target: Forme d'arrivée.

        Returns:
            Une liste de polylignes (du port de départ au port d'arrivée).
        """
        sp, tp = self._ports(source), self._ports(target)
        candidates: list[list[tuple[float, float]]] = []
        below = target.row > source.row
        above = target.row < source.row
        toward = "right" if target.cx > source.cx else "left"
        back = "left" if toward == "right" else "right"
        if abs(source.cx - target.cx) < 1 and below:
            candidates.append([sp["bottom"], tp["top"]])
        if abs(source.cx - target.cx) < 1 and above:
            candidates.append([sp["top"], tp["bottom"]])
        if abs(source.cy - target.cy) < 1 and source.col != target.col:
            candidates.append([sp[toward], tp[back]])
        if source.col != target.col:
            entry = "top" if below else "bottom"
            if below or above:
                candidates.append([sp[toward], (tp[entry][0], sp[toward][1]), tp[entry]])
                exit_port = "bottom" if below else "top"
                candidates.append([sp[exit_port], (sp[exit_port][0], tp[back][1]), tp[back]])
        offsets = [0, GUTTER_STEP, -GUTTER_STEP, 2 * GUTTER_STEP, -2 * GUTTER_STEP, 3 * GUTTER_STEP]
        if below:
            for gap_y in (self._row_gap_above(target.row), self._row_gap_below(source.row)):
                for offset in offsets:
                    y = gap_y + offset
                    candidates.append([sp["bottom"], (sp["bottom"][0], y), (tp["top"][0], y), tp["top"]])
                    for side in ("left", "right"):
                        gutter = self._column_gutters(source.col)[0 if side == "left" else 1]
                        for x_offset in offsets[:4]:
                            x = gutter - x_offset if side == "right" else gutter + x_offset
                            candidates.append([sp[side], (x, sp[side][1]), (x, y), (tp["top"][0], y), tp["top"]])
        if above:
            for gap_y in (self._row_gap_below(target.row), self._row_gap_above(source.row)):
                for offset in offsets:
                    y = gap_y + offset
                    candidates.append([sp["top"], (sp["top"][0], y), (tp["bottom"][0], y), tp["bottom"]])
        if source.row == target.row and source.col != target.col:
            for offset in offsets:
                y = self._row_gap_above(source.row) + offset
                candidates.append([sp["top"], (sp["top"][0], y), (tp["top"][0], y), tp["top"]])
                y = self._row_gap_below(source.row) + offset
                candidates.append([sp["bottom"], (sp["bottom"][0], y), (tp["bottom"][0], y), tp["bottom"]])
        for col in {source.col, target.col}:
            for side_index, side in enumerate(("left", "right")):
                gutter = self._column_gutters(col)[side_index]
                for x_offset in offsets[:5]:
                    x = gutter + x_offset if side == "left" else gutter - x_offset
                    candidates.append([sp[side], (x, sp[side][1]), (x, tp[side][1]), tp[side]])
                    other = "right" if side == "left" else "left"
                    candidates.append([sp[side], (x, sp[side][1]), (x, tp[other][1]), tp[other]])
        return [_simplify(candidate) for candidate in candidates]

    def _score(
        self,
        points: list[tuple[float, float]],
        boxes: list[_Box],
        source: Node,
        target: Node,
    ) -> float:
        """Évalue un tracé : collisions, coudes, longueur et croisements.

        Args:
            points: Polyligne candidate.
            boxes: Obstacles (formes autres que le départ et l'arrivée).
            source: Forme de départ.
            target: Forme d'arrivée.

        Returns:
            Un score (plus petit = meilleur ; au-delà de 10 000 : interdit).
        """
        score = 0.0
        segments = list(zip(points, points[1:]))
        for start, end in segments:
            if not _is_orthogonal(start, end):
                return 1_000_000.0
            for box in boxes:
                if _segment_hits_box(start, end, box):
                    score += 20_000
        # un tracé ne doit pas revenir dans sa propre forme de départ ou d'arrivée
        for index, (start, end) in enumerate(segments):
            for node, skip in ((source, index == 0), (target, index == len(segments) - 1)):
                if not skip and _segment_hits_box(start, end, _Box(node.node_id, node.x + 1, node.y + 1, node.x + node.w - 1, node.y + node.h - 1)):
                    score += 20_000
        score += 30 * (len(points) - 2)
        score += 0.05 * sum(abs(b[0] - a[0]) + abs(b[1] - a[1]) for a, b in segments)
        for start, end in segments:
            for other_start, other_end, _, other_source, other_target in self.segments:
                overlap = _colinear_overlap(start, end, other_start, other_end)
                shared_end = other_target == target.node_id or other_source == source.node_id
                if overlap > 2 and shared_end:
                    score += 20 + 0.1 * overlap
                elif overlap > 2:
                    score += 400 + overlap
                elif _segments_cross(start, end, other_start, other_end):
                    score += 45
        return score

    def lane_boxes(self) -> list[tuple[Lane, float, float, float, float]]:
        """Donne la position de chaque couloir.

        Returns:
            Des tuples (couloir, x, y, largeur, hauteur).
        """
        result = []
        for lane in self.page.lanes:
            x = self.col_x[min(lane.columns)]
            width = sum(self.col_w[col] for col in lane.columns)
            result.append((lane, x, self.content_top, width, self.content_height))
        return result

    def content_width(self) -> float:
        """Largeur totale de la grille.

        Returns:
            La largeur en pixels, de la marge gauche au bord de la dernière colonne.
        """
        last = max(self.col_x)
        return self.col_x[last] + self.col_w[last] - PAGE_MARGIN


def _point_at(points: list[tuple[float, float]], lengths: list[float], distance: float) -> tuple[float, float]:
    """Donne le point situé à une distance donnée le long d'une polyligne.

    Args:
        points: Polyligne.
        lengths: Longueur de chaque segment.
        distance: Distance depuis le premier point.

    Returns:
        Les coordonnées du point.
    """
    remaining = distance
    for (start, end), length in zip(zip(points, points[1:]), lengths):
        if remaining <= length and length > 0:
            ratio = remaining / length
            return (start[0] + (end[0] - start[0]) * ratio, start[1] + (end[1] - start[1]) * ratio)
        remaining -= length
    return points[-1]


def _simplify(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Retire les points en double et les points alignés d'une polyligne.

    Args:
        points: Polyligne.

    Returns:
        La polyligne simplifiée.
    """
    cleaned: list[tuple[float, float]] = []
    for point in points:
        if cleaned and abs(cleaned[-1][0] - point[0]) < 0.5 and abs(cleaned[-1][1] - point[1]) < 0.5:
            continue
        cleaned.append(point)
    result: list[tuple[float, float]] = []
    for point in cleaned:
        if len(result) >= 2:
            a, b = result[-2], result[-1]
            if (abs(a[0] - b[0]) < 0.5 and abs(b[0] - point[0]) < 0.5) or (
                abs(a[1] - b[1]) < 0.5 and abs(b[1] - point[1]) < 0.5
            ):
                result[-1] = point
                continue
        result.append(point)
    return result


def _is_orthogonal(start: tuple[float, float], end: tuple[float, float]) -> bool:
    """Indique si un segment est horizontal ou vertical.

    Args:
        start: Premier point.
        end: Second point.

    Returns:
        Vrai si le segment est orthogonal.
    """
    return abs(start[0] - end[0]) < 0.5 or abs(start[1] - end[1]) < 0.5


def _segment_hits_box(start: tuple[float, float], end: tuple[float, float], box: _Box) -> bool:
    """Indique si un segment orthogonal traverse un rectangle.

    Args:
        start: Premier point.
        end: Second point.
        box: Rectangle d'obstacle.

    Returns:
        Vrai si le segment entre dans le rectangle.
    """
    x1, x2 = sorted((start[0], end[0]))
    y1, y2 = sorted((start[1], end[1]))
    return x1 < box.x2 and x2 > box.x1 and y1 < box.y2 and y2 > box.y1


def _colinear_overlap(a1, a2, b1, b2) -> float:
    """Longueur commune de deux segments superposés sur la même droite.

    Args:
        a1: Début du premier segment.
        a2: Fin du premier segment.
        b1: Début du second segment.
        b2: Fin du second segment.

    Returns:
        La longueur superposée (0 si les segments ne sont pas colinéaires).
    """
    if abs(a1[0] - a2[0]) < 0.5 and abs(b1[0] - b2[0]) < 0.5 and abs(a1[0] - b1[0]) < 4:
        low = max(min(a1[1], a2[1]), min(b1[1], b2[1]))
        high = min(max(a1[1], a2[1]), max(b1[1], b2[1]))
        return max(0.0, high - low)
    if abs(a1[1] - a2[1]) < 0.5 and abs(b1[1] - b2[1]) < 0.5 and abs(a1[1] - b1[1]) < 4:
        low = max(min(a1[0], a2[0]), min(b1[0], b2[0]))
        high = min(max(a1[0], a2[0]), max(b1[0], b2[0]))
        return max(0.0, high - low)
    return 0.0


def _segments_cross(a1, a2, b1, b2) -> bool:
    """Indique si deux segments orthogonaux perpendiculaires se croisent.

    Args:
        a1: Début du premier segment.
        a2: Fin du premier segment.
        b1: Début du second segment.
        b2: Fin du second segment.

    Returns:
        Vrai si les segments se croisent hors de leurs extrémités.
    """
    a_vertical = abs(a1[0] - a2[0]) < 0.5
    b_vertical = abs(b1[0] - b2[0]) < 0.5
    if a_vertical == b_vertical:
        return False
    vertical, horizontal = ((a1, a2), (b1, b2)) if a_vertical else ((b1, b2), (a1, a2))
    x = vertical[0][0]
    y = horizontal[0][1]
    vy1, vy2 = sorted((vertical[0][1], vertical[1][1]))
    hx1, hx2 = sorted((horizontal[0][0], horizontal[1][0]))
    return hx1 + 1 < x < hx2 - 1 and vy1 + 1 < y < vy2 - 1


def _port_constraint(node: Node, point: tuple[float, float]) -> tuple[float, float]:
    """Convertit un point d'attache en coordonnées relatives draw.io.

    Args:
        node: Forme d'attache.
        point: Point absolu sur le bord de la forme.

    Returns:
        Le couple (x, y) relatif, entre 0 et 1.
    """
    return (round((point[0] - node.x) / node.w, 4), round((point[1] - node.y) / node.h, 4))


def _cell(cell_id: str, value: str, style: str, parent: str, geometry: str, vertex: bool = True, extra: str = "") -> str:
    """Écrit une cellule mxCell.

    Args:
        cell_id: Identifiant unique.
        value: Libellé (HTML non échappé).
        style: Style draw.io.
        parent: Identifiant du parent.
        geometry: Élément mxGeometry déjà écrit.
        vertex: Vrai pour une forme, faux pour une flèche.
        extra: Attributs supplémentaires (source, target).

    Returns:
        Le XML de la cellule.
    """
    kind_attribute = 'vertex="1"' if vertex else 'edge="1"'
    return (
        f"        <mxCell id={quoteattr(cell_id)} value={quoteattr(value)} style={quoteattr(style)} "
        f"{kind_attribute} parent={quoteattr(parent)}{extra}>\n          {geometry}\n        </mxCell>\n"
    )


def _geometry(x: float, y: float, w: float, h: float) -> str:
    """Écrit la géométrie d'une forme.

    Args:
        x: Abscisse (relative au parent).
        y: Ordonnée (relative au parent).
        w: Largeur.
        h: Hauteur.

    Returns:
        L'élément mxGeometry.
    """
    return f'<mxGeometry x="{x:.0f}" y="{y:.0f}" width="{w:.0f}" height="{h:.0f}" as="geometry" />'


def render_page(page: Page, page_index: int) -> str:
    """Dispose une page et l'écrit au format draw.io.

    Args:
        page: Page à écrire.
        page_index: Rang de la page (pour des identifiants uniques).

    Returns:
        L'élément <diagram> de la page.

    Raises:
        LayoutError: Si la disposition échoue.
    """
    layout = _Layout(page)
    layout.run()
    prefix = f"p{page_index}"
    cells: list[str] = []
    grid_width = layout.content_width()
    cells.append(_title_cell(page, prefix, grid_width))
    node_parent: dict[str, tuple[str, float, float]] = {}
    for lane_index, (lane, x, y, w, h) in enumerate(layout.lane_boxes()):
        lane_id = f"{prefix}-lane{lane_index}"
        header_fill, stroke = LANE_COLORS[lane.color]
        style = (
            f"swimlane;horizontal=1;startSize={LANE_HEADER_HEIGHT};html=1;whiteSpace=wrap;"
            f"fillColor={header_fill};strokeColor={stroke};swimlaneFillColor=#FFFFFF;"
            f"fontFamily={FONT_FAMILY};fontSize=16;fontStyle=1;fontColor={TEXT_COLOR};"
            "collapsible=0;container=1;swimlaneLine=1;"
        )
        cells.append(_cell(lane_id, escape(lane.title), style, "1", _geometry(x, y, w, h)))
        for node in page.nodes.values():
            if node.col in lane.columns:
                node_parent[node.node_id] = (lane_id, x, y)
    for node in page.nodes.values():
        parent, offset_x, offset_y = node_parent.get(node.node_id, ("1", 0.0, 0.0))
        cells.append(
            _cell(
                f"{prefix}-n-{node.node_id}",
                _node_label(node),
                _node_style(node),
                parent,
                _geometry(node.x - offset_x, node.y - offset_y, node.w, node.h),
            )
        )
    for edge_index, edge in enumerate(page.edges):
        cells.append(_edge_cell(page, edge, prefix, edge_index))
    legend_cells, legend_bottom = _legend_cells(page, prefix, PAGE_MARGIN + grid_width + LEGEND_GAP, layout.content_top)
    cells.extend(legend_cells)
    notes_bottom = legend_bottom
    if page.notes:
        note_cells, notes_bottom = _notes_cells(page, prefix, PAGE_MARGIN + grid_width + LEGEND_GAP, legend_bottom + 24)
        cells.extend(note_cells)
    page_width = PAGE_MARGIN + grid_width + LEGEND_GAP + LEGEND_WIDTH + PAGE_MARGIN
    page_height = max(layout.content_top + layout.content_height, notes_bottom) + PAGE_MARGIN
    body = "".join(cells)
    return (
        f'  <diagram id="{prefix}-{_slug(page.name)}" name={quoteattr(page.name)}>\n'
        f'    <mxGraphModel dx="0" dy="0" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" '
        f'arrows="1" fold="1" page="1" pageScale="1" pageWidth="{page_width:.0f}" '
        f'pageHeight="{page_height:.0f}" background="#FFFFFF" math="0" shadow="0">\n'
        f'      <root>\n        <mxCell id="0" />\n        <mxCell id="1" parent="0" />\n{body}'
        f"      </root>\n    </mxGraphModel>\n  </diagram>\n"
    )


def _title_cell(page: Page, prefix: str, grid_width: float) -> str:
    """Écrit le bloc de titre de la page.

    Args:
        page: Page concernée.
        prefix: Préfixe des identifiants de la page.
        grid_width: Largeur de la grille.

    Returns:
        Le XML de la cellule de titre.
    """
    value = (
        f'<b style="font-size:{TITLE_FONT_SIZE}px;">{escape(page.title)}</b><br>'
        f'<span style="font-size:{SUBTITLE_FONT_SIZE}px;color:#333333;">'
        + "<br>".join(escape(line) for line in page.subtitle.split("\n"))
        + "</span>"
    )
    style = (
        f"text;html=1;whiteSpace=wrap;align=left;verticalAlign=top;fontFamily={FONT_FAMILY};"
        f"fontColor={TEXT_COLOR};spacing=0;"
    )
    width = grid_width + LEGEND_GAP + LEGEND_WIDTH
    return _cell(f"{prefix}-title", value, style, "1", _geometry(PAGE_MARGIN, PAGE_MARGIN - 16, width, TITLE_HEIGHT - 8))


def _edge_cell(page: Page, edge: Edge, prefix: str, edge_index: int) -> str:
    """Écrit une flèche avec ses points d'attache et ses coudes.

    Args:
        page: Page concernée.
        edge: Flèche tracée.
        prefix: Préfixe des identifiants de la page.
        edge_index: Rang de la flèche.

    Returns:
        Le XML de la flèche.
    """
    source = page.nodes[edge.source]
    target = page.nodes[edge.target]
    exit_x, exit_y = _port_constraint(source, edge.points[0])
    entry_x, entry_y = _port_constraint(target, edge.points[-1])
    style = (
        "edgeStyle=orthogonalEdgeStyle;rounded=1;arcSize=10;orthogonalLoop=1;jettySize=auto;html=1;"
        f"exitX={exit_x};exitY={exit_y};exitDx=0;exitDy=0;entryX={entry_x};entryY={entry_y};entryDx=0;entryDy=0;"
        f"{EDGE_STYLES[edge.style]}fontFamily={FONT_FAMILY};fontSize={EDGE_FONT_SIZE};fontColor={TEXT_COLOR};"
        "labelBackgroundColor=#FFFFFF;fontStyle=1;"
    )
    interior = edge.points[1:-1]
    points_xml = ""
    if interior:
        points_xml = (
            '<Array as="points">'
            + "".join(f'<mxPoint x="{x:.0f}" y="{y:.0f}" />' for x, y in interior)
            + "</Array>"
        )
    geometry = f'<mxGeometry x="{edge.label_position}" relative="1" as="geometry">{points_xml}</mxGeometry>'
    extra = f' source="{prefix}-n-{edge.source}" target="{prefix}-n-{edge.target}"'
    return _cell(f"{prefix}-e{edge_index}", escape(edge.label or ""), style, "1", geometry, vertex=False, extra=extra)


def _legend_cells(page: Page, prefix: str, x: float, y: float) -> tuple[list[str], float]:
    """Écrit la légende des formes et des flèches utilisées dans la page.

    Args:
        page: Page concernée.
        prefix: Préfixe des identifiants de la page.
        x: Abscisse de la légende.
        y: Ordonnée du haut de la légende.

    Returns:
        Les cellules et l'ordonnée du bas de la légende.
    """
    used_kinds = [kind for kind in KINDS if any(node.kind == kind for node in page.nodes.values())]
    used_edges = [style for style in EDGE_STYLES if any(edge.style == style for edge in page.edges)]
    item_count = len(used_kinds) + len(used_edges)
    height = 44 + item_count * LEGEND_ITEM_HEIGHT + 12
    cells = [
        _cell(
            f"{prefix}-legend",
            "Légende",
            f"rounded=1;arcSize=4;whiteSpace=wrap;html=1;fillColor=#FAFAFA;strokeColor=#BBBBBB;verticalAlign=top;"
            f"align=left;spacingLeft=12;spacingTop=8;fontFamily={FONT_FAMILY};fontSize=15;fontStyle=1;fontColor={TEXT_COLOR};",
            "1",
            _geometry(x, y, LEGEND_WIDTH, height),
        )
    ]
    item_y = y + 44
    for kind_name in used_kinds:
        kind = KINDS[kind_name]
        sample = Node("legend", kind_name, "", 0, 0, w=46, h=26)
        style = _node_style(sample).replace(f"fontSize={NODE_FONT_SIZE}", "fontSize=10")
        cells.append(_cell(f"{prefix}-lg-{kind_name}", "", style, "1", _geometry(x + 12, item_y + 2, 46, 26)))
        cells.append(_legend_text(f"{prefix}-lgt-{kind_name}", kind.legend, x + 66, item_y))
        item_y += LEGEND_ITEM_HEIGHT
    for edge_style in used_edges:
        cells.append(
            f'        <mxCell id="{prefix}-lge-{edge_style}" value="" style="endSize=8;html=1;{EDGE_STYLES[edge_style]}" '
            f'edge="1" parent="1">\n          <mxGeometry relative="1" as="geometry">'
            f'<mxPoint x="{x + 12:.0f}" y="{item_y + 15:.0f}" as="sourcePoint" />'
            f'<mxPoint x="{x + 58:.0f}" y="{item_y + 15:.0f}" as="targetPoint" /></mxGeometry>\n        </mxCell>\n'
        )
        cells.append(_legend_text(f"{prefix}-lget-{edge_style}", EDGE_LEGENDS[edge_style], x + 66, item_y))
        item_y += LEGEND_ITEM_HEIGHT
    return cells, y + height


def _legend_text(cell_id: str, text: str, x: float, y: float) -> str:
    """Écrit le texte d'un élément de légende.

    Args:
        cell_id: Identifiant de la cellule.
        text: Texte affiché.
        x: Abscisse.
        y: Ordonnée.

    Returns:
        Le XML de la cellule.
    """
    style = (
        f"text;html=1;whiteSpace=wrap;align=left;verticalAlign=middle;fontFamily={FONT_FAMILY};"
        f"fontSize=12;fontColor={TEXT_COLOR};spacing=0;"
    )
    return _cell(cell_id, escape(text), style, "1", _geometry(x, y, LEGEND_WIDTH - 76, 30))


def _notes_cells(page: Page, prefix: str, x: float, y: float) -> tuple[list[str], float]:
    """Écrit l'encadré « À retenir » sous la légende.

    Args:
        page: Page concernée.
        prefix: Préfixe des identifiants de la page.
        x: Abscisse de l'encadré.
        y: Ordonnée du haut de l'encadré.

    Returns:
        Les cellules et l'ordonnée du bas de l'encadré.
    """
    available = LEGEND_WIDTH - 30
    lines = 0
    for note in page.notes:
        lines += wrap_lines("• " + note, available, NOTE_FONT_SIZE)
    text_height = lines * NOTE_FONT_SIZE * LINE_HEIGHT_RATIO + len(page.notes) * 6
    height = 40 + text_height + 20
    items = "".join(f'<li style="margin-bottom:6px;">{escape(note)}</li>' for note in page.notes)
    value = (
        f'<b style="font-size:15px;">{escape(page.notes_title)}</b>'
        f'<ul style="margin:6px 0 0 0;padding-left:16px;">{items}</ul>'
    )
    style = (
        "rounded=1;arcSize=4;whiteSpace=wrap;html=1;fillColor=#FFFBE6;strokeColor=#B5A642;verticalAlign=top;"
        f"align=left;spacingLeft=10;spacingRight=8;spacingTop=8;fontFamily={FONT_FAMILY};fontSize={NOTE_FONT_SIZE};"
        f"fontColor={TEXT_COLOR};"
    )
    return [_cell(f"{prefix}-notes", value, style, "1", _geometry(x, y, LEGEND_WIDTH, height))], y + height


def _slug(text: str) -> str:
    """Transforme un nom de page en identifiant ASCII.

    Args:
        text: Nom de page.

    Returns:
        L'identifiant (lettres, chiffres et tirets).
    """
    replacements = {"é": "e", "è": "e", "ê": "e", "à": "a", "ç": "c", "ô": "o", "î": "i", "û": "u", "ù": "u"}
    lowered = "".join(replacements.get(character, character) for character in text.lower())
    return "-".join("".join(c if c.isalnum() else " " for c in lowered).split())


def render_diagram(diagram: Diagram) -> str:
    """Écrit un fichier draw.io complet.

    Args:
        diagram: Diagramme à écrire.

    Returns:
        Le contenu XML du fichier.

    Raises:
        LayoutError: Si une page ne peut pas être disposée.
    """
    pages = "".join(render_page(page, index + 1) for index, page in enumerate(diagram.pages))
    logger.info("Diagram %s rendered (%d page(s))", diagram.file_name, len(diagram.pages))
    return (
        '<mxfile host="app.diagrams.net" agent="EpiDev docs/diagrammes/generator" version="24.7.17" '
        f'pages="{len(diagram.pages)}">\n{pages}</mxfile>\n'
    )
