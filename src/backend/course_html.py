"""Assainissement du HTML des cours importés et découpage en leçons."""

import html
import logging
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from html.parser import HTMLParser

logger = logging.getLogger(__name__)

IMAGE_KIND = "image"
VIDEO_KIND = "video"
# Balise qui délimite une leçon dans le fichier importé.
LESSON_TAG = "section"
LESSON_TITLE_ATTRIBUTE = "data-lesson"
# Leçon spéciale (rattrapage ou bonus) : type et seuil du QCM final, hors du
# parcours ; une section sans `data-kind` est une leçon normale.
LESSON_KIND_ATTRIBUTE = "data-kind"
UNLOCK_THRESHOLD_ATTRIBUTE = "data-unlock-threshold"
NORMAL_LESSON_KIND = "normal"
SPECIAL_LESSON_KINDS = ("remedial", "bonus")
MAX_UNLOCK_THRESHOLD = 100
# Seuil entier de 0 à 100 en chiffres ASCII : 1 à 3 chiffres, borné ensuite.
UNLOCK_THRESHOLD_PATTERN = re.compile(r"[0-9]{1,3}")
MAX_LESSONS = 50
MAX_LESSON_TITLE_LENGTH = 200
# Début d'un titre trop long, cité dans le motif de refus.
LESSON_TITLE_EXCERPT_LENGTH = 40
# Nom de fichier d'un média cité par le HTML : un nom simple, sans dossier.
MEDIA_FILE_NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")
PARENT_DIRECTORY_MARKER = ".."

# Liste blanche : toute autre balise est retirée (son texte est conservé).
ALLOWED_TAGS = frozenset(
    {
        "a",
        "abbr",
        "article",
        "b",
        "blockquote",
        "br",
        "caption",
        "cite",
        "code",
        "dd",
        "del",
        "div",
        "dl",
        "dt",
        "em",
        "figcaption",
        "figure",
        "footer",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hr",
        "i",
        "img",
        "ins",
        "kbd",
        "li",
        "mark",
        "ol",
        "p",
        "pre",
        "q",
        "s",
        "samp",
        "section",
        "small",
        "source",
        "span",
        "strong",
        "sub",
        "sup",
        "table",
        "tbody",
        "td",
        "tfoot",
        "th",
        "thead",
        "tr",
        "u",
        "ul",
        "video",
    }
)
VOID_TAGS = frozenset({"br", "hr", "img", "source"})
# Balises qui comptent comme du contenu, même sans texte.
MEDIA_TAGS = frozenset({"img", "video", "source"})
# Balises retirées si leur média est refusé : sans `src`, elles sont vides.
SOURCE_REQUIRED_TAGS = frozenset({"img", "source"})
# Balises retirées avec tout leur contenu (code, objets, formulaires…).
DROPPED_CONTENT_TAGS = frozenset(
    {
        "applet",
        "audio",
        "button",
        "embed",
        "form",
        "frame",
        "frameset",
        "iframe",
        "math",
        "noembed",
        "noframes",
        "noscript",
        "object",
        "option",
        "script",
        "select",
        "style",
        "svg",
        "template",
        "textarea",
        "title",
    }
)
# Balises retirées sans fermeture (vides par nature) : jamais empilées, sinon
# tout ce qui les suit serait retiré avec elles.
DROPPED_VOID_TAGS = frozenset({"embed", "frame"})
# Balises de structure du document : retirées sans être signalées.
DOCUMENT_TAGS = frozenset({"html", "head", "body", "meta", "link", "base"})
GLOBAL_ATTRIBUTES = frozenset({"title"})
TAG_ATTRIBUTES = {
    "a": frozenset({"href"}),
    "img": frozenset({"src", "alt", "width", "height"}),
    "video": frozenset({"src", "poster", "width", "height", "loop", "muted"}),
    "source": frozenset({"src", "type"}),
    "td": frozenset({"colspan", "rowspan"}),
    "th": frozenset({"colspan", "rowspan"}),
    "ol": frozenset({"start"}),
}
NUMERIC_ATTRIBUTES = frozenset(
    {"width", "height", "colspan", "rowspan", "start"}
)
NUMERIC_VALUE_PATTERN = re.compile(r"[0-9]{1,4}")
BOOLEAN_ATTRIBUTES = frozenset({"loop", "muted"})
# Attributs qui citent un média, et type de média attendu.
MEDIA_ATTRIBUTES = {
    ("img", "src"): IMAGE_KIND,
    ("video", "src"): VIDEO_KIND,
    ("video", "poster"): IMAGE_KIND,
    ("source", "src"): VIDEO_KIND,
}
WEB_SCHEMES = frozenset({"http", "https"})
MAIL_SCHEME = "mailto"
FRAGMENT_PREFIX = "#"
# Une adresse web complète commence par « // » et un nom d'hôte.
AUTHORITY_PREFIX = "//"
# Schéma d'une URL, comme le lit un navigateur : une lettre, puis lettres,
# chiffres, « + », « - » ou « . », jusqu'au premier « : ».
URL_SCHEME_PATTERN = re.compile(r"([A-Za-z][A-Za-z0-9+.\-]*):")
# Caractères de contrôle et espaces que les navigateurs ignorent autour d'une
# URL, et ceux qu'ils retirent partout (« java\tscript: » = « javascript: »).
URL_EDGE_CHARACTERS = "".join(chr(code) for code in range(0x21))
URL_REMOVED_CHARACTERS = str.maketrans("", "", "\t\n\r")
SAFE_LINK_REL = "noopener noreferrer nofollow"
VIDEO_MIME_TYPE = "video/mp4"


class HtmlProblem(Enum):
    """Raisons du refus du fichier HTML d'un cours."""

    EMPTY = "empty"
    CONTENT_OUTSIDE_LESSON = "content_outside_lesson"
    NESTED_LESSON = "nested_lesson"
    MISSING_LESSON_TITLE = "missing_lesson_title"
    LESSON_TITLE_TOO_LONG = "lesson_title_too_long"
    EMPTY_LESSON = "empty_lesson"
    TOO_MANY_LESSONS = "too_many_lessons"
    UNCLOSED_REMOVED_ELEMENT = "unclosed_removed_element"
    INVALID_LESSON_KIND = "invalid_lesson_kind"
    MISSING_UNLOCK_THRESHOLD = "missing_unlock_threshold"
    INVALID_UNLOCK_THRESHOLD = "invalid_unlock_threshold"
    UNEXPECTED_UNLOCK_THRESHOLD = "unexpected_unlock_threshold"
    DUPLICATE_SPECIAL_LESSON = "duplicate_special_lesson"
    NO_NORMAL_LESSON = "no_normal_lesson"


@dataclass(frozen=True)
class HtmlStructureProblem:
    """Défaut de structure qui empêche de créer le cours à partir du HTML."""

    problem: HtmlProblem
    # Titre de leçon, nombre de leçons ou balise en cause ; vide sinon.
    detail: str = ""


@dataclass(frozen=True)
class MediaReference:
    """Média cité par le HTML : type attendu et valeur de l'attribut."""

    kind: str
    value: str


@dataclass(frozen=True)
class ParsedLesson:
    """Leçon extraite du fichier, avec son HTML déjà assaini."""

    title: str
    html_content: str
    kind: str = NORMAL_LESSON_KIND
    # Seuil du QCM final d'une leçon spéciale ; None pour une leçon normale.
    unlock_threshold: int | None = None


@dataclass(frozen=True)
class ParsedCourseHtml:
    """Résultat de la lecture du fichier HTML d'un cours."""

    lessons: tuple[ParsedLesson, ...]
    references: tuple[MediaReference, ...]
    removed_items: tuple[tuple[str, int], ...]
    # Premier défaut de structure trouvé ; None si le fichier est accepté.
    structure_problem: HtmlStructureProblem | None


# Reçoit le type de média et le nom cité, retourne l'URL à écrire ou None.
MediaResolver = Callable[[str, str], str | None]


def is_media_file_name(value: str) -> bool:
    """Vérifie qu'une valeur est un nom de fichier simple, sans dossier.

    Un nom accepté commence par une lettre ou un chiffre, ne contient que
    des lettres, des chiffres, « . », « _ » et « - », et jamais « .. ».
    Il ne peut donc être ni un chemin absolu, ni une remontée de dossier,
    ni une URL.

    Args:
        value: Nom à contrôler.

    Returns:
        True si le nom est accepté, False sinon.
    """
    is_valid = bool(MEDIA_FILE_NAME_PATTERN.fullmatch(value)) and (
        PARENT_DIRECTORY_MARKER not in value
    )
    logger.debug("Media file name checked, valid: %s", is_valid)
    return is_valid


def url_scheme(value: str) -> str:
    """Donne le schéma d'une URL (`https`, `javascript`…), en minuscules.

    Le schéma est lu comme le fait un navigateur, après avoir retiré les
    caractères qu'il ignore : `java\\tscript:` donne `javascript`. Aucune
    exception n'est levée, quelle que soit la valeur, contrairement à
    `urllib.parse.urlsplit`.

    Args:
        value: Valeur brute d'un attribut `href` ou `src`.

    Returns:
        Le schéma en minuscules, ou une chaîne vide si l'URL n'en a pas.
    """
    match = URL_SCHEME_PATTERN.match(_clean_url(value))
    scheme = match.group(1).lower() if match else ""
    logger.debug("URL scheme read: %r", scheme)
    return scheme


def parse_course_html(text: str, default_title: str) -> ParsedCourseHtml:
    """Assainit le HTML d'un cours et le découpe en leçons.

    Chaque `<section data-lesson="Titre">` devient une leçon ; sans aucune
    section de ce type, tout le document forme une seule leçon, au titre du
    cours. Un défaut de structure n'est pas une exception : il est retourné
    avec le résultat, que le service transforme en motif de refus.

    Args:
        text: Contenu du fichier HTML, déjà décodé.
        default_title: Titre de la leçon unique (titre du cours).

    Returns:
        Les leçons assainies, les médias cités tels quels, les éléments
        retirés et le premier défaut de structure (None s'il n'y en a pas).
    """
    parser = _SanitizingParser(
        resolve_media=_keep_media_file_name, split_lessons=True
    )
    parser.feed(text)
    parser.close()
    lessons = parser.finish_lessons(default_title)
    logger.info(
        "Course HTML parsed: %d lessons, %d media references, accepted: %s",
        len(lessons),
        len(parser.references),
        parser.structure_problem is None,
    )
    return ParsedCourseHtml(
        lessons=tuple(lessons),
        references=tuple(parser.references),
        removed_items=tuple(sorted(parser.removed_items.items())),
        structure_problem=parser.structure_problem,
    )


def sanitize_lesson_html(
    html_content: str, resolve_media: MediaResolver
) -> str:
    """Assainit le HTML d'une leçon pour l'afficher, médias résolus.

    Le HTML stocké a déjà été assaini à l'import : ce second passage, à
    l'affichage, neutralise un contenu modifié en base. Chaque média cité
    est remplacé par l'URL que donne `resolve_media`, et un média inconnu
    est retiré.

    Args:
        html_content: HTML d'une leçon (`lessons.html_content`).
        resolve_media: Fonction qui donne l'URL d'un média, ou None.

    Returns:
        Le HTML assaini, prêt à être inséré dans une page.
    """
    parser = _SanitizingParser(
        resolve_media=resolve_media, split_lessons=False
    )
    parser.feed(html_content)
    parser.close()
    logger.debug("Lesson HTML sanitized for display")
    return parser.whole_document()


def safe_link(value: str) -> str | None:
    """Contrôle la cible d'un lien `<a href>`.

    Seules une ancre de la page (`#partie`), une adresse web complète
    (`http://hôte…`, `https://hôte…`) et une adresse e-mail (`mailto:`)
    sont acceptées. `javascript:`, `data:`, `vbscript:`, les adresses
    relatives et toute autre forme sont refusés.

    Args:
        value: Valeur brute de l'attribut `href`, entités décodées.

    Returns:
        La cible nettoyée, telle que le navigateur la lirait, ou None si
        elle est refusée.
    """
    cleaned = _clean_url(value)
    scheme = url_scheme(cleaned)
    rest = cleaned[len(scheme) + 1 :] if scheme else cleaned
    if not scheme and cleaned.startswith(FRAGMENT_PREFIX) and len(cleaned) > 1:
        accepted = cleaned
    elif (
        scheme in WEB_SCHEMES
        and rest.startswith(AUTHORITY_PREFIX)
        and len(rest) > len(AUTHORITY_PREFIX)
    ):
        accepted = cleaned
    elif scheme == MAIL_SCHEME and rest:
        accepted = cleaned
    else:
        logger.info("Link target refused")
        accepted = None
    return accepted


def _keep_media_file_name(kind: str, value: str) -> str | None:
    """Garde le nom d'un média s'il est simple, pour le stocker tel quel.

    À l'import, le HTML garde le nom d'origine du média : l'adresse n'est
    calculée qu'à l'affichage. Une valeur qui n'est pas un simple nom de
    fichier (URL, chemin) est retirée ; le service la signale à part.

    Args:
        kind: Type de média attendu par la balise, journalisé seulement.
        value: Valeur de l'attribut, nettoyée par `_clean_url`.

    Returns:
        Le nom, ou None s'il n'est pas un nom de fichier simple.
    """
    if is_media_file_name(value):
        kept_value = value
    else:
        logger.debug("Media reference of kind %s is not a plain name", kind)
        kept_value = None
    return kept_value


def _clean_url(value: str) -> str:
    """Retire d'une URL les caractères que les navigateurs ignorent.

    Les espaces et caractères de contrôle autour de l'URL sont ignorés, et
    les tabulations et retours à la ligne sont retirés partout. Sans ce
    nettoyage, `java\\tscript:` échapperait au contrôle du schéma.

    Args:
        value: Valeur brute de l'attribut (entités déjà décodées).

    Returns:
        L'URL telle que le navigateur la lirait.
    """
    logger.debug("URL cleaned")
    return value.translate(URL_REMOVED_CHARACTERS).strip(URL_EDGE_CHARACTERS)


def _add_forced_attributes(tag: str, kept_attributes: dict[str, str]) -> None:
    """Ajoute les attributs imposés à une balise, quoi qu'en dise le fichier.

    Un lien reçoit `rel="noopener noreferrer nofollow"`, une vidéo
    `controls` (lecture à la demande, jamais automatique) et une source
    vidéo `type="video/mp4"`.

    Args:
        tag: Nom de la balise autorisée.
        kept_attributes: Attributs déjà filtrés, complétés ici.

    Returns:
        None
    """
    if tag == "a" and "href" in kept_attributes:
        kept_attributes["rel"] = SAFE_LINK_REL
    elif tag == "video":
        kept_attributes["controls"] = ""
    elif tag == "source":
        kept_attributes["type"] = VIDEO_MIME_TYPE
    else:
        logger.debug("No forced attribute for %s", tag)


def _first_attribute(
    attrs: list[tuple[str, str | None]], attribute: str
) -> str | None:
    """Lit la valeur du premier attribut de ce nom, comme un navigateur.

    Args:
        attrs: Attributs de la balise, tels que les donne `HTMLParser`.
        attribute: Nom de l'attribut cherché.

    Returns:
        Sa valeur (chaîne vide si l'attribut n'a pas de valeur), ou None
        s'il est absent.
    """
    values = [value or "" for name, value in attrs if name == attribute]
    logger.debug("Section attribute %s present: %s", attribute, bool(values))
    return values[0] if values else None


def _lesson_title(attrs: list[tuple[str, str | None]]) -> str | None:
    """Lit le titre de leçon d'une balise `<section>`.

    Seul le premier attribut `data-lesson` compte, comme pour un
    navigateur. Un attribut sans valeur donne un titre vide, refusé plus
    loin.

    Args:
        attrs: Attributs de la balise, tels que les donne `HTMLParser`.

    Returns:
        La valeur de `data-lesson` (chaîne vide si l'attribut n'a pas de
        valeur), ou None si l'attribut est absent.
    """
    titles = [
        value or "" for name, value in attrs if name == LESSON_TITLE_ATTRIBUTE
    ]
    logger.debug("Section has a lesson title: %s", bool(titles))
    return titles[0] if titles else None


class _TagStack:
    """Pile de balises ouvertes, avec le nombre d'occurrences de chacune.

    Le compteur dit en temps constant si une fermeture correspond à une
    balise ouverte, et chaque balise n'est dépilée qu'une fois : l'analyse
    reste linéaire, même pour un document très imbriqué ou plein de
    fermetures orphelines.
    """

    def __init__(self) -> None:
        """Crée une pile vide.

        La liste garde l'ordre d'ouverture, le compteur le nombre de
        balises ouvertes de chaque nom.

        Returns:
            None
        """
        self.items: list[str] = []
        self.counts: Counter[str] = Counter()
        logger.debug("Tag stack created")

    def is_empty(self) -> bool:
        """Indique si aucune balise n'est ouverte.

        La pile est vide au début et à la fin d'un document bien fermé.

        Returns:
            True si la pile est vide.
        """
        logger.debug("Tag stack size: %d", len(self.items))
        return not self.items

    def depth(self) -> int:
        """Donne le nombre de balises ouvertes.

        Cette profondeur repère le début d'une leçon dans la pile des
        balises ouvertes.

        Returns:
            Le nombre de balises de la pile.
        """
        logger.debug("Tag stack depth read")
        return len(self.items)

    def count(self, tag: str) -> int:
        """Donne le nombre de balises ouvertes d'un nom donné.

        La réponse est immédiate, sans parcourir la pile.

        Args:
            tag: Nom de la balise.

        Returns:
            Le nombre de balises `tag` ouvertes.
        """
        logger.debug("Open %s tags counted", tag)
        return self.counts[tag]

    def push(self, tag: str) -> None:
        """Ajoute une balise ouverte en haut de la pile.

        Son compteur est augmenté d'une unité.

        Args:
            tag: Nom de la balise ouverte.

        Returns:
            None
        """
        self.items.append(tag)
        self.counts[tag] += 1
        logger.debug("Tag %s pushed", tag)

    def pop(self) -> str:
        """Retire la balise la plus récemment ouverte.

        Son compteur est diminué d'une unité. L'appelant vérifie d'abord que
        la pile n'est pas vide.

        Returns:
            Le nom de la balise retirée.
        """
        tag = self.items.pop()
        self.counts[tag] -= 1
        logger.debug("Tag %s popped", tag)
        return tag

    def pop_through(self, tag: str) -> None:
        """Retire les balises jusqu'à la plus récente balise `tag` comprise.

        Les balises ouvertes après elle, laissées sans fermeture, sont
        retirées avec elle. L'appelant vérifie d'abord avec `count` qu'une
        balise `tag` est ouverte.

        Args:
            tag: Nom de la balise à fermer.

        Returns:
            None
        """
        while self.pop() != tag:
            logger.debug("Unclosed tag removed while closing %s", tag)
        logger.debug("Tags removed through %s", tag)

    def clear(self) -> None:
        """Vide la pile.

        Le compteur est remis à zéro avec la liste.

        Returns:
            None
        """
        self.items.clear()
        self.counts.clear()
        logger.debug("Tag stack cleared")


class _SanitizingParser(HTMLParser):
    """Relit un HTML et n'en réécrit que les éléments autorisés.

    La sortie est entièrement produite ici, à partir des seules balises et
    attributs de la liste blanche, avec un échappement systématique du texte
    et des valeurs : un HTML mal formé ne peut pas « s'échapper » de la
    sortie, contrairement à un filtrage par expression régulière.
    """

    def __init__(
        self, resolve_media: MediaResolver, split_lessons: bool
    ) -> None:
        """Prépare l'analyse d'un document.

        À l'import, le document est découpé en leçons et les médias gardent
        leur nom ; à l'affichage, il n'est pas découpé et les médias
        reçoivent leur adresse.

        Args:
            resolve_media: Fonction qui donne la valeur à écrire pour un
                média cité, ou None pour retirer l'attribut.
            split_lessons: True pour découper le document en leçons.

        Returns:
            None
        """
        super().__init__(convert_charrefs=True)
        self.resolve_media = resolve_media
        self.split_lessons = split_lessons
        self.references: list[MediaReference] = []
        self.removed_items: Counter[str] = Counter()
        self.structure_problem: HtmlStructureProblem | None = None
        self.lessons: list[tuple[str, list[str]]] = []
        # Type et seuil de chaque leçon de `lessons`, dans le même ordre.
        self.lesson_settings: list[tuple[str, int | None]] = []
        self.outside_chunks: list[str] = []
        self.has_outside_content = False
        self.has_content_in_lesson = False
        # Balises autorisées ouvertes, et section de la leçon en cours.
        self.open_tags = _TagStack()
        # Profondeur de la pile à l'ouverture de la leçon en cours, et nombre
        # de balises de chaque nom ouvertes avant elle (une fermeture ne
        # remonte jamais au-delà du début de la leçon).
        self.lesson_depth: int | None = None
        self.counts_before_lesson: Counter[str] = Counter()
        # Éléments retirés avec leur contenu, encore ouverts.
        self.dropped_tags = _TagStack()
        logger.debug("Sanitizing parser created, split: %s", split_lessons)

    def _write(self, chunk: str, is_content: bool) -> None:
        """Ajoute un morceau de HTML à la leçon en cours ou au reste.

        Hors d'une leçon, le morceau va dans le document entier, qui sert à
        l'affichage et à un fichier sans section `data-lesson`. Le contenu
        visible est noté, pour refuser une leçon vide ou du contenu hors
        des leçons.

        Args:
            chunk: HTML déjà assaini.
            is_content: True pour du texte visible ou un média (une balise
                d'enveloppe vide ne compte pas comme du contenu).

        Returns:
            None
        """
        logger.debug("HTML chunk written, content: %s", is_content)
        if self.lesson_depth is None:
            self.outside_chunks.append(chunk)
            self.has_outside_content = self.has_outside_content or is_content
        else:
            self.lessons[-1][1].append(chunk)
            self.has_content_in_lesson = (
                self.has_content_in_lesson or is_content
            )

    def _record_problem(self, problem: HtmlProblem, detail: str = "") -> None:
        """Retient le premier défaut de structure rencontré.

        Les défauts suivants sont ignorés : le bilan n'en affiche qu'un, le
        premier dans l'ordre du document. L'analyse continue, pour relever
        quand même les médias cités.

        Args:
            problem: Raison du refus.
            detail: Précision sur l'élément en cause, ou chaîne vide.

        Returns:
            None
        """
        if self.structure_problem is None:
            logger.info("Course HTML structure refused: %s", problem.name)
            self.structure_problem = HtmlStructureProblem(problem, detail)
        else:
            logger.debug("Further course HTML problem ignored")

    def handle_starttag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        """Traite une balise ouvrante : réécrite, retirée ou début de leçon.

        Dans un élément retiré, tout est ignoré, mais un élément retiré
        imbriqué est suivi pour trouver la bonne fermeture. Sinon, la
        balise est retirée seule, retirée avec son contenu, réécrite ou
        transformée en début de leçon.

        Args:
            tag: Nom de la balise, en minuscules.
            attrs: Attributs, valeurs déjà décodées (None sans valeur).

        Returns:
            None
        """
        if not self.dropped_tags.is_empty():
            logger.debug("Tag %s ignored inside a removed element", tag)
            if tag in DROPPED_CONTENT_TAGS - DROPPED_VOID_TAGS:
                self.dropped_tags.push(tag)
            else:
                logger.debug("Nested tag skipped")
        elif tag in DROPPED_VOID_TAGS:
            self.removed_items[f"<{tag}>"] += 1
        elif tag in DROPPED_CONTENT_TAGS:
            self.removed_items[f"<{tag}>"] += 1
            self.dropped_tags.push(tag)
        elif (
            self.split_lessons
            and tag == LESSON_TAG
            and (_lesson_title(attrs) is not None)
        ):
            self._open_lesson(_lesson_title(attrs) or "", attrs)
        elif tag in ALLOWED_TAGS:
            self._write_start_tag(tag, attrs)
        elif tag in DOCUMENT_TAGS:
            logger.debug("Document tag %s removed", tag)
        else:
            self.removed_items[f"<{tag}>"] += 1

    def handle_startendtag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        """Traite une balise auto-fermante (`<br/>`, `<img … />`).

        Elle est traitée comme une ouverture suivie, sauf pour une balise
        vide, d'une fermeture. La sortie reste ainsi bien formée.

        Args:
            tag: Nom de la balise, en minuscules.
            attrs: Attributs de la balise.

        Returns:
            None
        """
        logger.debug("Self-closing tag %s", tag)
        self.handle_starttag(tag, attrs)
        if tag in VOID_TAGS:
            logger.debug("Void tag needs no end tag")
        else:
            self.handle_endtag(tag)

    def _open_lesson(
        self, raw_title: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        """Commence une nouvelle leçon (`<section data-lesson>`).

        Le titre est normalisé (espaces réduits) et contrôlé, ainsi que le
        type et le seuil d'une leçon spéciale. Une leçon placée dans une
        autre est refusée et devient une simple section de la leçon en cours.

        Args:
            raw_title: Valeur de l'attribut `data-lesson`.
            attrs: Attributs de la section (`data-kind`,
                `data-unlock-threshold`).

        Returns:
            None
        """
        title = " ".join(raw_title.split())
        if self.lesson_depth is not None:
            self._record_problem(HtmlProblem.NESTED_LESSON, title)
            self._write_start_tag(LESSON_TAG, [])
        else:
            if not title:
                self._record_problem(HtmlProblem.MISSING_LESSON_TITLE)
            elif len(title) > MAX_LESSON_TITLE_LENGTH:
                self._record_problem(
                    HtmlProblem.LESSON_TITLE_TOO_LONG,
                    title[:LESSON_TITLE_EXCERPT_LENGTH],
                )
            else:
                logger.debug("Lesson %d opened", len(self.lessons) + 1)
            self.lessons.append((title, []))
            self.lesson_settings.append(self._lesson_settings(title, attrs))
            self.has_content_in_lesson = False
            self.lesson_depth = self.open_tags.depth()
            self.counts_before_lesson = Counter(self.open_tags.counts)
            self.open_tags.push(LESSON_TAG)

    def _lesson_settings(
        self, title: str, attrs: list[tuple[str, str | None]]
    ) -> tuple[str, int | None]:
        """Lit le type et le seuil d'une leçon, et refuse une valeur fausse.

        Sans `data-kind`, la leçon est normale et ne peut pas avoir de seuil.
        Avec `data-kind="remedial"` ou `"bonus"`, le seuil
        `data-unlock-threshold` est obligatoire : un entier de 0 à 100.

        Args:
            title: Titre de la leçon, cité dans le motif de refus.
            attrs: Attributs de la section.

        Returns:
            Le type et le seuil ; une leçon refusée est gardée normale.
        """
        kind = _first_attribute(attrs, LESSON_KIND_ATTRIBUTE)
        threshold = _first_attribute(attrs, UNLOCK_THRESHOLD_ATTRIBUTE)
        settings: tuple[str, int | None] = (NORMAL_LESSON_KIND, None)
        if kind is None and threshold is not None:
            self._record_problem(HtmlProblem.UNEXPECTED_UNLOCK_THRESHOLD, title)
        elif kind is None:
            logger.debug("Normal lesson")
        elif kind not in SPECIAL_LESSON_KINDS:
            self._record_problem(HtmlProblem.INVALID_LESSON_KIND, title)
        elif threshold is None:
            self._record_problem(HtmlProblem.MISSING_UNLOCK_THRESHOLD, title)
        elif (
            not UNLOCK_THRESHOLD_PATTERN.fullmatch(threshold)
            or int(threshold) > MAX_UNLOCK_THRESHOLD
        ):
            self._record_problem(HtmlProblem.INVALID_UNLOCK_THRESHOLD, title)
        else:
            settings = (kind, int(threshold))
            logger.debug("Special lesson of kind %s", kind)
        return settings

    def _close_lesson(self) -> None:
        """Termine la leçon en cours et vérifie qu'elle n'est pas vide.

        Une leçon sans texte ni média est refusée. Les balises suivantes
        reviennent hors des leçons.

        Returns:
            None
        """
        if self.has_content_in_lesson:
            logger.debug("Lesson %d closed", len(self.lessons))
        else:
            self._record_problem(HtmlProblem.EMPTY_LESSON, self.lessons[-1][0])
        self.lesson_depth = None
        self.counts_before_lesson = Counter()

    def _write_start_tag(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> None:
        """Écrit une balise autorisée avec ses seuls attributs autorisés.

        Les attributs imposés par `_add_forced_attributes` s'y ajoutent, et
        chaque valeur est échappée. Une image ou une source sans média
        valide est retirée.

        Args:
            tag: Nom de la balise autorisée.
            attrs: Attributs reçus.

        Returns:
            None
        """
        kept_attributes = self._filter_attributes(tag, attrs)
        _add_forced_attributes(tag, kept_attributes)
        if tag in SOURCE_REQUIRED_TAGS and "src" not in kept_attributes:
            logger.debug("Media tag %s without source removed", tag)
            self.removed_items[f"<{tag}>"] += 1
        else:
            serialized = "".join(
                (
                    f' {name}="{html.escape(value, quote=True)}"'
                    if value
                    else f" {name}"
                )
                for name, value in kept_attributes.items()
            )
            self._write(f"<{tag}{serialized}>", is_content=tag in MEDIA_TAGS)
            if tag in VOID_TAGS:
                logger.debug("Void tag %s written", tag)
            else:
                self.open_tags.push(tag)

    def _filter_attributes(
        self, tag: str, attrs: list[tuple[str, str | None]]
    ) -> dict[str, str]:
        """Garde les attributs autorisés pour une balise, valeurs contrôlées.

        Un attribut répété ne compte qu'une fois, la première, comme pour
        un navigateur. Chaque attribut retiré est compté pour le bilan.

        Args:
            tag: Nom de la balise.
            attrs: Attributs reçus.

        Returns:
            Les attributs conservés, par nom (une valeur vide pour un
            attribut booléen).
        """
        allowed_names = GLOBAL_ATTRIBUTES | TAG_ATTRIBUTES.get(
            tag, frozenset()
        )
        kept_attributes: dict[str, str] = {}
        for name, raw_value in attrs:
            if name in allowed_names and name not in kept_attributes:
                kept_value = self._checked_value(tag, name, raw_value or "")
            else:
                kept_value = None
            if kept_value is None:
                self.removed_items[f"@{name}"] += 1
            else:
                kept_attributes[name] = kept_value
        logger.debug("Attributes filtered for %s", tag)
        return kept_attributes

    def _checked_value(self, tag: str, name: str, value: str) -> str | None:
        """Contrôle la valeur d'un attribut autorisé.

        Un média cité est relevé puis confié à `resolve_media`, un lien à
        `safe_link`. Une taille doit être un entier, un attribut booléen
        perd sa valeur ; les autres valeurs seront échappées à l'écriture.

        Args:
            tag: Nom de la balise.
            name: Nom de l'attribut, autorisé pour cette balise.
            value: Valeur décodée.

        Returns:
            La valeur à écrire, ou None pour retirer l'attribut.
        """
        media_kind = MEDIA_ATTRIBUTES.get((tag, name))
        if media_kind is not None:
            reference = _clean_url(value)
            self.references.append(MediaReference(media_kind, reference))
            checked = self.resolve_media(media_kind, reference)
        elif name == "href":
            checked = safe_link(value)
        elif name in NUMERIC_ATTRIBUTES:
            checked = (
                value.strip()
                if NUMERIC_VALUE_PATTERN.fullmatch(value.strip())
                else None
            )
        elif name in BOOLEAN_ATTRIBUTES:
            checked = ""
        else:
            checked = value
        logger.debug(
            "Attribute %s checked, kept: %s", name, checked is not None
        )
        return checked

    def handle_endtag(self, tag: str) -> None:
        """Ferme une balise ouverte, ou ignore une fermeture sans ouverture.

        Les balises restées ouvertes à l'intérieur sont fermées d'abord ;
        une fermeture ne remonte jamais au-delà du début de la leçon en
        cours. Dans un élément retiré, seule sa propre fermeture compte.

        Args:
            tag: Nom de la balise, en minuscules.

        Returns:
            None
        """
        if not self.dropped_tags.is_empty():
            if self.dropped_tags.count(tag):
                # une fermeture omise à l'intérieur (`<option>`) ne bloque pas
                # la fermeture de l'élément retiré qui la contient
                self.dropped_tags.pop_through(tag)
            else:
                logger.debug(
                    "End tag %s ignored inside a removed element", tag
                )
        elif tag not in VOID_TAGS and (
            self.open_tags.count(tag) > self.counts_before_lesson[tag]
        ):
            self._close_through(tag)
        else:
            logger.debug("Unmatched end tag %s ignored", tag)

    def _close_through(self, tag: str) -> None:
        """Ferme les balises ouvertes jusqu'à la plus récente balise `tag`.

        Les balises ouvertes après elle sont fermées d'abord, pour garder
        une sortie bien formée. L'appelant vérifie qu'une balise `tag` est
        ouverte dans la leçon en cours.

        Args:
            tag: Nom de la balise à fermer.

        Returns:
            None
        """
        while self._close_innermost() != tag:
            logger.debug("Unclosed tag closed before %s", tag)
        logger.debug("Tags closed through %s", tag)

    def _close_innermost(self) -> str:
        """Ferme la balise ouverte la plus récente.

        Si c'est la section de la leçon en cours, la leçon se termine ;
        sinon, la balise fermante est écrite.

        Returns:
            Le nom de la balise fermée.
        """
        tag = self.open_tags.pop()
        if self.open_tags.depth() == self.lesson_depth:
            self._close_lesson()
        else:
            self._write(f"</{tag}>", is_content=False)
        logger.debug("Innermost tag %s closed", tag)
        return tag

    def handle_data(self, data: str) -> None:
        """Écrit un texte, échappé, sauf à l'intérieur d'un élément retiré.

        Les entités sont déjà décodées par `HTMLParser` : le texte est
        ré-échappé avant d'être écrit, il ne peut donc jamais former une
        balise.

        Args:
            data: Texte, entités déjà décodées.

        Returns:
            None
        """
        if self.dropped_tags.is_empty():
            self._write(
                html.escape(data, quote=False), is_content=bool(data.strip())
            )
        else:
            logger.debug("Text inside a removed element dropped")

    def handle_comment(self, data: str) -> None:
        """Retire un commentaire HTML.

        Un commentaire n'est jamais recopié : il pourrait cacher du balisage
        interprété autrement par un navigateur.

        Args:
            data: Texte du commentaire.

        Returns:
            None
        """
        logger.debug("HTML comment removed")

    def handle_decl(self, decl: str) -> None:
        """Retire une déclaration (`<!DOCTYPE html>`).

        La page qui affiche la leçon a déjà sa propre déclaration.

        Args:
            decl: Texte de la déclaration.

        Returns:
            None
        """
        logger.debug("HTML declaration removed")

    def handle_pi(self, data: str) -> None:
        """Retire une instruction de traitement (`<?xml … ?>`).

        Ces instructions n'ont pas de sens dans une page HTML.

        Args:
            data: Texte de l'instruction.

        Returns:
            None
        """
        logger.debug("Processing instruction removed")

    def unknown_decl(self, data: str) -> None:
        """Retire une section inconnue (`<![CDATA[ … ]]>`).

        Son contenu n'est jamais recopié, ni comme texte ni comme balisage.

        Args:
            data: Texte de la section.

        Returns:
            None
        """
        logger.debug("Unknown declaration removed")

    def close(self) -> None:
        """Termine l'analyse et ferme toutes les balises restées ouvertes.

        Un élément retiré jamais fermé est un défaut de structure : tout ce
        qui le suit a été retiré avec lui, et l'import le refuse plutôt que
        de tronquer le cours en silence.

        Returns:
            None
        """
        super().close()
        if self.dropped_tags.is_empty():
            logger.debug("No removed element left open")
        else:
            self._record_problem(
                HtmlProblem.UNCLOSED_REMOVED_ELEMENT,
                f"<{self.dropped_tags.items[0]}>",
            )
            self.dropped_tags.clear()
        while not self.open_tags.is_empty():
            self._close_innermost()
        logger.debug("Sanitizing parser closed")

    def whole_document(self) -> str:
        """Donne tout le HTML assaini, sans découpage en leçons.

        C'est la sortie de l'affichage, et celle d'un fichier importé sans
        section `data-lesson`.

        Returns:
            Le HTML assaini, sans espaces autour.
        """
        logger.debug("Whole sanitized document returned")
        return "".join(self.outside_chunks).strip()

    def finish_lessons(self, default_title: str) -> list[ParsedLesson]:
        """Donne les leçons du document et contrôle leur ensemble.

        Les contrôles qui portent sur tout le document s'ajoutent à ceux de
        chaque leçon : document vide, contenu hors des leçons, nombre de
        leçons. Un défaut est retenu dans `structure_problem`.

        Args:
            default_title: Titre de la leçon unique d'un document sans
                section `data-lesson`.

        Returns:
            Les leçons, dans l'ordre du document.
        """
        lessons = self._collected_lessons(default_title)
        if len(lessons) > MAX_LESSONS:
            self._record_problem(
                HtmlProblem.TOO_MANY_LESSONS, str(len(lessons))
            )
        else:
            logger.debug("Lesson count within the limit")
        self._check_special_lessons(lessons)
        return lessons

    def _check_special_lessons(self, lessons: list[ParsedLesson]) -> None:
        """Contrôle l'ensemble des leçons spéciales du document.

        Un cours garde au moins une leçon normale (son parcours), et au plus
        une leçon de rattrapage et une leçon bonus, comme le veut la base.

        Args:
            lessons: Leçons du document, dans l'ordre.

        Returns:
            None
        """
        special_kinds = [
            lesson.kind
            for lesson in lessons
            if lesson.kind != NORMAL_LESSON_KIND
        ]
        repeated_kinds = [
            kind
            for kind in SPECIAL_LESSON_KINDS
            if special_kinds.count(kind) > 1
        ]
        if lessons and len(special_kinds) == len(lessons):
            self._record_problem(HtmlProblem.NO_NORMAL_LESSON)
        elif repeated_kinds:
            self._record_problem(
                HtmlProblem.DUPLICATE_SPECIAL_LESSON, repeated_kinds[0]
            )
        else:
            logger.debug("%d special lesson(s) accepted", len(special_kinds))

    def _collected_lessons(self, default_title: str) -> list[ParsedLesson]:
        """Rassemble les leçons, ou le document entier sans découpage.

        Avec des sections `data-lesson`, rien de visible ne doit se trouver
        hors d'elles. Sans section, tout le document forme une leçon, s'il
        n'est pas vide.

        Args:
            default_title: Titre de la leçon unique.

        Returns:
            Les leçons, dans l'ordre du document (liste vide si le document
            n'a aucun contenu).
        """
        if self.lessons:
            lessons = [
                ParsedLesson(
                    title, "".join(chunks).strip(), kind, unlock_threshold
                )
                for (title, chunks), (kind, unlock_threshold) in zip(
                    self.lessons, self.lesson_settings
                )
            ]
            if self.has_outside_content:
                self._record_problem(HtmlProblem.CONTENT_OUTSIDE_LESSON)
            else:
                logger.debug("No content outside the lessons")
        elif self.has_outside_content:
            lessons = [ParsedLesson(default_title, self.whole_document())]
        else:
            lessons = []
            self._record_problem(HtmlProblem.EMPTY)
        return lessons
