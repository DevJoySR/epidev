"""Actions de l'administrateur : cours, groupes, professeurs et tickets."""

import logging
import re
import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from enum import Enum
from typing import TypeVar

from flask import current_app

from backend.opening_dates import (
    INVALID_OPENING_DATE,
    format_opening_date,
    is_in_future,
    parse_opening_date,
    to_datetime_local,
)
from backend.services.course_import import (
    MAX_CATEGORY_LENGTH,
    MAX_DESCRIPTION_LENGTH,
    MAX_TITLE_LENGTH,
)
from common.data_query import load_query
from common.database import get_connection

logger = logging.getLogger(__name__)

# Écriture faite dans une transaction : connexion et paramètres nommés.
AdminAction = Callable[[sqlite3.Connection, dict], "AdminOutcome"]
ActionResult = TypeVar("ActionResult")

# Un identifiant envoyé par formulaire : chiffres ASCII, 18 au plus, donc
# toujours liable par SQLite (2⁶³ − 1 a 19 chiffres).
MAX_IDENTIFIER_DIGITS = 18
# Identifiant public d'un utilisateur : 16 octets aléatoires en hexadécimal.
PUBLIC_ID_PATTERN = re.compile(r"[0-9a-f]{32}")
MAX_GROUP_NAME_LENGTH = 100
MAX_TICKET_REPLY_LENGTH = 5000
NOTIFICATION_EXCERPT_LENGTH = 200
# Avis enregistrés quand un cours s'ouvre à un groupe, ou quand son
# ouverture est repoussée ; affichés tels quels par la page « Notifications ».
NEW_COURSE_NOTIFICATION_TITLE = "Nouveau cours : {course_title}"
NEW_COURSE_NOTIFICATION_MESSAGE = (
    "Un nouveau cours est disponible dans votre groupe."
)
SCHEDULE_CHANGE_NOTIFICATION_TITLE = "Horaire modifié : {course_title}"
SCHEDULE_CHANGE_NOTIFICATION_MESSAGE = (
    "Le cours « {course_title} » ouvrira le {opening_date}."
)
# État d'une association groupe × cours, traduit en texte par le gabarit.
OPENING_STATE_DRAFT = "draft"
OPENING_STATE_OPEN = "open"
OPENING_STATE_SCHEDULED = "scheduled"
STUDENT_LEVEL = 0
TEACHER_LEVEL = 1
TICKET_REPLY_NOTIFICATION_TYPE = "ticket_reply"
# Notification enregistrée pour l'auteur du ticket (texte repris de la
# version de Louann) ; affichée telle quelle par sa page « Notifications ».
TICKET_REPLY_NOTIFICATION_TITLE = "Nouvelle réponse à votre ticket"
TICKET_REPLY_NOTIFICATION_MESSAGE = (
    "Un administrateur a répondu à votre demande : {excerpt}"
)
RESOLVED_TICKET_STATUS = "resolved"
# Filtres de la liste des tickets : actifs, résolus non archivés, archivés ou
# tous ; le filtre par défaut est celui des tickets à traiter.
TICKET_FILTERS = ("active", "resolved", "archived", "all")
DEFAULT_TICKET_FILTER = "active"
MAX_TICKET_SEARCH_LENGTH = 100
# Caractère qui protège %, _ et lui-même dans un motif LIKE (ESCAPE '\').
LIKE_ESCAPE_CHARACTER = "\\"
LIKE_SPECIAL_CHARACTERS = (LIKE_ESCAPE_CHARACTER, "%", "_")
# La référence s'affiche « #TK-007 » : le dièse tapé est ignoré.
TICKET_REFERENCE_PREFIX = "#"


class AdminOutcome(Enum):
    """Issue d'une action de l'administrateur, traduite en message."""

    DONE = "done"
    INVALID = "invalid"
    NOT_FOUND = "not_found"
    DUPLICATE = "duplicate"
    NOT_ASSIGNED = "not_assigned"
    CLOSED = "closed"
    NOT_RESOLVED = "not_resolved"
    ALREADY_ARCHIVED = "already_archived"
    NOT_ARCHIVED = "not_archived"
    PUBLISHED = "published"
    UNPUBLISHED = "unpublished"
    UNCHANGED = "unchanged"
    NOT_EMPTY = "not_empty"


@dataclass(frozen=True)
class GroupDeletion:
    """Issue d'une suppression de groupe et élèves qui l'ont empêchée."""

    outcome: AdminOutcome
    student_count: int = 0


class AdminActionError(Exception):
    """Écriture refusée par la base ; la transaction a été annulée."""


@dataclass(frozen=True)
class TicketListState:
    """État de la liste des tickets : filtre de statut et recherche.

    L'état porte la liste d'un écran à l'autre : le détail d'un ticket et
    ses actions le gardent dans l'adresse pour revenir à la même liste.
    """

    status: str = DEFAULT_TICKET_FILTER
    search: str = ""

    def as_arguments(self, **overrides: str) -> dict[str, str]:
        """Donne les arguments d'adresse (`status`, `q`) de cet état.

        L'état par défaut (tickets actifs, sans recherche) n'en donne
        aucun : les adresses restent celles d'avant la recherche.

        Args:
            **overrides: Valeurs qui remplacent celles de l'état
                (`status`, `search`), pour un lien vers un autre filtre.

        Returns:
            Les arguments à passer à `url_for`.
        """
        status = overrides.get("status", self.status)
        search = overrides.get("search", self.search)
        arguments = {}
        if status != DEFAULT_TICKET_FILTER:
            arguments["status"] = status
        else:
            logger.debug("Default ticket filter left out of the address")
        if search:
            arguments["q"] = search
        else:
            logger.debug("Empty ticket search left out of the address")
        return arguments


def parse_ticket_list_state(
    status: str | None, search: str | None
) -> TicketListState:
    """Lit le filtre et la recherche envoyés dans l'adresse d'une page.

    Un filtre inconnu devient le filtre par défaut ; la recherche est
    débarrassée de ses espaces et bornée à `MAX_TICKET_SEARCH_LENGTH`.

    Args:
        status: Valeur de l'argument `status`, ou None.
        search: Valeur de l'argument `q`, ou None.

    Returns:
        L'état de la liste.
    """
    known_status = status if status in TICKET_FILTERS else DEFAULT_TICKET_FILTER
    state = TicketListState(
        status=known_status,
        search=(search or "").strip()[:MAX_TICKET_SEARCH_LENGTH].strip(),
    )
    logger.debug("Ticket list state read: filter %s", state.status)
    return state


def parse_identifier(value: str | None) -> int | None:
    """Convertit un identifiant envoyé par formulaire, sans conversion souple.

    Seuls des chiffres ASCII sont acceptés, 18 au plus : pas de signe,
    d'espace, de chiffre non latin ni de nombre trop grand pour SQLite.

    Args:
        value: Valeur du champ, ou None s'il manque.

    Returns:
        L'identifiant, ou None si la valeur n'en est pas un.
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
        identifier = None
        logger.info("Malformed identifier in an admin form")
    return identifier


def update_course_details(
    course_id: int, title: str, category: str, description: str
) -> AdminOutcome:
    """Modifie le titre, la catégorie et la description d'un cours.

    Le titre est obligatoire ; les trois textes, espaces retirés, ne
    dépassent pas les longueurs de l'import d'un cours. Catégorie et
    description vides sont enregistrées comme absentes.

    Args:
        course_id: Identifiant du cours, venu de l'adresse.
        title: Titre envoyé.
        category: Catégorie envoyée, éventuellement vide.
        description: Description envoyée, éventuellement vide.

    Returns:
        DONE, INVALID (texte vide ou trop long) ou NOT_FOUND.

    Raises:
        AdminActionError: Si la base refuse l'écriture.
    """
    title, category, description = (
        title.strip(),
        category.strip(),
        description.strip(),
    )
    if (
        not title
        or len(title) > MAX_TITLE_LENGTH
        or len(category) > MAX_CATEGORY_LENGTH
        or len(description) > MAX_DESCRIPTION_LENGTH
    ):
        logger.info("Course update refused: invalid text")
        outcome = AdminOutcome.INVALID
    else:
        parameters = {
            "id": course_id,
            "title": title,
            "category": category or None,
            "description": description or None,
        }
        outcome = _write(_update_course, parameters)
    logger.info("Course %d update: %s", course_id, outcome.name)
    return outcome


def set_course_publication(
    course_id: int, is_published: bool
) -> AdminOutcome:
    """Applique l'état de publication demandé à un cours.

    La publication et ses notifications sont écrites dans la même
    transaction ; répéter une publication ne change pas l'état ni les avis.

    Args:
        course_id: Identifiant du cours, venu de l'adresse.
        is_published: État demandé par le formulaire de l'administrateur.

    Returns:
        PUBLISHED, UNPUBLISHED ou NOT_FOUND.

    Raises:
        AdminActionError: Si la base refuse l'écriture.
    """
    outcome = _write(
        _set_publication,
        {"id": course_id, "is_published": int(is_published)},
    )
    logger.info("Course %d publication: %s", course_id, outcome.name)
    return outcome


def create_group(name: str) -> AdminOutcome:
    """Crée un groupe, dont le nom est unique.

    Le nom, espaces retirés, est obligatoire et limité à
    MAX_GROUP_NAME_LENGTH caractères.

    Args:
        name: Nom envoyé.

    Returns:
        DONE, INVALID ou DUPLICATE (nom déjà pris).

    Raises:
        AdminActionError: Si la base refuse l'écriture.
    """
    name = name.strip()
    if name and len(name) <= MAX_GROUP_NAME_LENGTH:
        outcome = _write(_insert_group, {"name": name})
    else:
        logger.info("Group creation refused: invalid name")
        outcome = AdminOutcome.INVALID
    logger.info("Group creation: %s", outcome.name)
    return outcome


def delete_group(group_id: int) -> GroupDeletion:
    """Supprime un groupe vide ; refuse tant qu'un élève lui est affecté.

    Un élève n'est jamais détaché par cette action : l'administrateur doit
    d'abord le changer de groupe, sinon il perdrait l'accès à ses cours.
    Pour un groupe vide, ses professeurs et ses cours sont détachés puis le
    groupe est supprimé, dans une seule transaction.

    Args:
        group_id: Identifiant du groupe, venu de l'adresse.

    Returns:
        DONE, NOT_FOUND, ou NOT_EMPTY avec le nombre d'élèves du groupe.

    Raises:
        AdminActionError: Si la base refuse l'écriture.
    """
    deletion = _write(_delete_group, {"group_id": group_id})
    logger.info("Group %d deletion: %s", group_id, deletion.outcome.name)
    return deletion


def assign_course_to_group(
    group_field: str | None,
    course_field: str | None,
    opening_field: str | None = None,
) -> AdminOutcome:
    """Attribue un cours à un groupe, avec une date d'ouverture facultative.

    Les deux identifiants viennent du formulaire et sont contrôlés : un
    cours déjà attribué au groupe n'est pas attribué une seconde fois. La
    date est saisie en heure de Paris ; vide, le cours s'ouvre tout de suite
    s'il est publié, et l'annonce part dans la même transaction.

    Args:
        group_field: Identifiant du groupe, tel qu'envoyé.
        course_field: Identifiant du cours, tel qu'envoyé.
        opening_field: Valeur `datetime-local` envoyée, ou None ou vide.

    Returns:
        DONE, INVALID, NOT_FOUND ou DUPLICATE.

    Raises:
        AdminActionError: Si la base refuse l'écriture.
    """
    group_id = parse_identifier(group_field)
    course_id = parse_identifier(course_field)
    available_at = parse_opening_date(opening_field)
    if (
        group_id is None
        or course_id is None
        or available_at is INVALID_OPENING_DATE
    ):
        outcome = AdminOutcome.INVALID
    else:
        outcome = _write(
            _insert_group_course,
            {
                "group_id": group_id,
                "course_id": course_id,
                "available_at": available_at,
            },
        )
    logger.info("Course assignment: %s", outcome.name)
    return outcome


def update_group_course_schedule(
    group_field: str | None,
    course_field: str | None,
    available_at_field: str | None,
) -> AdminOutcome:
    """Change la date d'ouverture d'un cours pour un groupe.

    La date est saisie en heure de Paris et enregistrée en UTC ; vide, le
    cours s'ouvre immédiatement. Pour un cours publié, une date future
    prévient les élèves du groupe (`schedule_change`), sinon l'ouverture
    leur est annoncée, dans la même transaction.

    Args:
        group_field: Identifiant du groupe envoyé par le formulaire.
        course_field: Identifiant du cours envoyé par le formulaire.
        available_at_field: Valeur `datetime-local` envoyée, ou chaîne vide.

    Returns:
        DONE, INVALID ou NOT_FOUND.

    Raises:
        AdminActionError: Si SQLite refuse une lecture ou une écriture.
    """
    group_id = parse_identifier(group_field)
    course_id = parse_identifier(course_field)
    available_at = parse_opening_date(available_at_field)
    if (
        group_id is None
        or course_id is None
        or available_at is INVALID_OPENING_DATE
    ):
        outcome = AdminOutcome.INVALID
    else:
        outcome = _write(
            _update_group_course_schedule,
            {
                "group_id": group_id,
                "course_id": course_id,
                "available_at": available_at,
            },
        )
    logger.info("Group course schedule update: %s", outcome.name)
    return outcome


def list_quiz_results(search: str | None) -> list[sqlite3.Row]:
    """Lit le statut et le meilleur score de chaque élève à chaque QCM.

    Une ligne par élève et par QCM de ses cours accessibles (vue
    `student_quiz_results`) : « Réussi » dès qu'une tentative soumise est
    réussie, score = meilleur score soumis. Le filtre de statut est appliqué
    par la page, qui compte aussi chaque statut.

    Args:
        search: Texte cherché dans le nom, l'e-mail, le groupe, le cours ou
            le QCM, ou None pour tout lire.

    Returns:
        Les résultats, triés par élève, cours puis ordre des QCM.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        results = connection.execute(
            load_query("results/list_results"),
            {"status": None, "search": search},
        ).fetchall()
    logger.debug("%d quiz result(s) read", len(results))
    return results


def list_course_openings() -> list[dict]:
    """Lit l'ouverture de chaque cours attribué à un groupe, pour l'écran admin.

    Chaque ligne donne le groupe, le cours, la date en heure de Paris, la
    valeur qui préremplit le champ `datetime-local` et un état : brouillon,
    ouvert, ou ouverture programmée.

    Returns:
        Les associations groupe × cours, triées par groupe puis par cours.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        rows = connection.execute(
            load_query("courses/list_group_course_schedules")
        ).fetchall()
    openings = []
    for row in rows:
        if not row["is_published"]:
            state = OPENING_STATE_DRAFT
        elif is_in_future(row["available_at"]):
            state = OPENING_STATE_SCHEDULED
        else:
            state = OPENING_STATE_OPEN
        openings.append({
            "group_id": row["group_id"],
            "group_name": row["group_name"],
            "course_id": row["course_id"],
            "course_title": row["course_title"],
            "is_published": bool(row["is_published"]),
            "opening_date": format_opening_date(row["available_at"]),
            "opening_input": to_datetime_local(row["available_at"]),
            "state": state,
        })
    logger.debug("%d course opening(s) read", len(openings))
    return openings


def announce_due_openings() -> int:
    """Annonce aux groupes concernés les cours qui viennent de s'ouvrir.

    Ouvre sa propre transaction : appelée par la commande
    `flask announce-openings` et au chargement des pages de l'élève.
    Rappelée plusieurs fois, elle ne crée jamais de doublon.

    Returns:
        Le nombre d'ouvertures annoncées (couples groupe × cours).

    Raises:
        AdminActionError: Si la base refuse une lecture ou une écriture ;
            rien n'est enregistré.
    """
    try:
        with closing(
            get_connection(current_app.config["DATABASE"])
        ) as connection:
            with connection:
                announced_count = announce_open_courses(connection)
    except sqlite3.Error as err:
        logger.exception("Course opening announcement failed")
        raise AdminActionError("announce_due_openings") from err
    logger.info("%d course opening(s) announced", announced_count)
    return announced_count


def announce_open_courses(connection: sqlite3.Connection) -> int:
    """Crée l'avis « nouveau cours » de chaque ouverture pas encore annoncée.

    Un couple groupe × cours est annoncé quand le cours est publié et que
    sa date est vide ou passée (vue `open_group_courses`), puis marqué : la
    requête d'insertion et l'index unique empêchent tout doublon par élève.

    Args:
        connection: Connexion dans une transaction ouverte.

    Returns:
        Le nombre d'ouvertures annoncées.

    Raises:
        sqlite3.Error: Si la base refuse une lecture ou une écriture.
    """
    due_openings = connection.execute(
        load_query("courses/list_group_courses_to_announce")
    ).fetchall()
    for opening in due_openings:
        parameters = {
            "group_id": opening["group_id"],
            "course_id": opening["course_id"],
        }
        connection.execute(
            load_query(
                "notifications/"
                "insert_new_course_notifications_by_group_and_course"
            ),
            {
                **parameters,
                "title": NEW_COURSE_NOTIFICATION_TITLE.format(
                    course_title=opening["course_title"]
                ),
                "message": NEW_COURSE_NOTIFICATION_MESSAGE,
            },
        )
        connection.execute(
            load_query("courses/update_group_course_opening_notified"),
            parameters,
        )
    logger.debug("%d course opening(s) to announce", len(due_openings))
    return len(due_openings)


def change_student_group(
    student_field: str | None, group_field: str | None
) -> AdminOutcome:
    """Place un élève dans un autre groupe, sans rien effacer.

    L'élève est désigné par son identifiant public ; un compte qui n'est
    pas élève est introuvable. Ses tentatives, sa progression et ses notes
    restent en base ; il voit désormais les cours de son nouveau groupe.

    Args:
        student_field: Identifiant public de l'élève, tel qu'envoyé.
        group_field: Identifiant du groupe, tel qu'envoyé.

    Returns:
        DONE, INVALID, NOT_FOUND ou UNCHANGED (déjà dans ce groupe).

    Raises:
        AdminActionError: Si la base refuse l'écriture.
    """
    group_id = parse_identifier(group_field)
    if (
        student_field is None
        or not PUBLIC_ID_PATTERN.fullmatch(student_field)
        or group_id is None
    ):
        outcome = AdminOutcome.INVALID
    else:
        outcome = _write(
            _update_student_group,
            {"public_id": student_field, "group_id": group_id},
        )
    logger.info("Student group change: %s", outcome.name)
    return outcome


def remove_course_from_group(
    group_field: str | None, course_field: str | None
) -> AdminOutcome:
    """Retire un cours d'un groupe : ses élèves n'y ont plus accès.

    Seule l'association est supprimée ; les tentatives, la progression et
    les notes des élèves restent en base.

    Args:
        group_field: Identifiant du groupe, tel qu'envoyé.
        course_field: Identifiant du cours, tel qu'envoyé.

    Returns:
        DONE, INVALID ou NOT_FOUND (cours non associé au groupe).

    Raises:
        AdminActionError: Si la base refuse l'écriture.
    """
    group_id = parse_identifier(group_field)
    course_id = parse_identifier(course_field)
    if group_id is None or course_id is None:
        outcome = AdminOutcome.INVALID
    else:
        outcome = _write(
            _delete_group_course,
            {"group_id": group_id, "course_id": course_id},
        )
    logger.info("Course removal from group: %s", outcome.name)
    return outcome


def assign_teacher_to_group(
    teacher_field: str | None, group_field: str | None
) -> AdminOutcome:
    """Attribue un groupe à un professeur, qui pourra alors le suivre.

    Le professeur est désigné par son identifiant public, jamais par son
    id ; un compte qui n'est pas professeur est introuvable.

    Args:
        teacher_field: Identifiant public du professeur, tel qu'envoyé.
        group_field: Identifiant du groupe, tel qu'envoyé.

    Returns:
        DONE, INVALID, NOT_FOUND ou DUPLICATE (groupe déjà suivi).

    Raises:
        AdminActionError: Si la base refuse l'écriture.
    """
    outcome = _teacher_group_action(
        _insert_teacher_group, teacher_field, group_field
    )
    logger.info("Teacher assignment: %s", outcome.name)
    return outcome


def remove_teacher_from_group(
    teacher_field: str | None, group_field: str | None
) -> AdminOutcome:
    """Retire un groupe à un professeur, qui ne le voit plus.

    Les données du groupe et de ses élèves ne changent pas.

    Args:
        teacher_field: Identifiant public du professeur, tel qu'envoyé.
        group_field: Identifiant du groupe, tel qu'envoyé.

    Returns:
        DONE, INVALID, NOT_FOUND ou NOT_ASSIGNED.

    Raises:
        AdminActionError: Si la base refuse l'écriture.
    """
    outcome = _teacher_group_action(
        _delete_teacher_group, teacher_field, group_field
    )
    logger.info("Teacher removal: %s", outcome.name)
    return outcome


def reply_to_ticket(
    ticket_id: int, admin_id: int, message: str
) -> AdminOutcome:
    """Ajoute la réponse de l'administrateur à un ticket et prévient l'auteur.

    Le message et la notification sont écrits dans une même transaction.
    L'auteur du message est l'administrateur connecté, jamais un
    identifiant envoyé par le formulaire.

    Args:
        ticket_id: Identifiant du ticket, venu de l'adresse.
        admin_id: Identifiant de l'administrateur connecté, relu en base.
        message: Réponse envoyée.

    Returns:
        DONE, INVALID (vide ou trop long), NOT_FOUND ou CLOSED (résolu).

    Raises:
        AdminActionError: Si la base refuse l'écriture.
    """
    message = message.strip()
    if message and len(message) <= MAX_TICKET_REPLY_LENGTH:
        outcome = _write(
            _insert_ticket_reply,
            {
                "ticket_id": ticket_id,
                "author_id": admin_id,
                "message": message,
            },
        )
    else:
        logger.info("Ticket reply refused: invalid message")
        outcome = AdminOutcome.INVALID
    logger.info("Ticket %d reply: %s", ticket_id, outcome.name)
    return outcome


def resolve_ticket(ticket_id: int) -> AdminOutcome:
    """Passe un ticket actif au statut résolu, avec la date de résolution.

    Un ticket déjà résolu n'est pas modifié : sa date reste la première.

    Args:
        ticket_id: Identifiant du ticket, venu de l'adresse.

    Returns:
        DONE, NOT_FOUND ou CLOSED (déjà résolu).

    Raises:
        AdminActionError: Si la base refuse l'écriture.
    """
    outcome = _write(_resolve_ticket, {"id": ticket_id})
    logger.info("Ticket %d resolution: %s", ticket_id, outcome.name)
    return outcome


def archive_ticket(ticket_id: int) -> AdminOutcome:
    """Archive un ticket résolu sans supprimer son historique.

    L'archivage est distinct de la résolution ; `restore_ticket` le défait.
    Aucun message ni ticket n'est supprimé.

    Args:
        ticket_id: Identifiant du ticket, venu de l'adresse.

    Returns:
        DONE, NOT_FOUND, NOT_RESOLVED ou ALREADY_ARCHIVED.

    Raises:
        AdminActionError: Si la base refuse l'écriture.
    """
    outcome = _write(_archive_ticket, {"id": ticket_id})
    logger.info("Ticket %d archive: %s", ticket_id, outcome.name)
    return outcome


def restore_ticket(ticket_id: int) -> AdminOutcome:
    """Restaure un ticket archivé : il redevient un ticket résolu.

    Décision provisoire US27 (option B) : seul l'archivage est défait. Le
    statut reste « Résolu », la date de résolution, les messages et l'auteur
    sont conservés ; rien n'est supprimé et aucune notification n'est créée.
    Pour le rouvrir, il faudrait une autre action (non prévue).

    Args:
        ticket_id: Identifiant du ticket, venu de l'adresse.

    Returns:
        DONE, NOT_FOUND ou NOT_ARCHIVED.

    Raises:
        AdminActionError: Si la base refuse l'écriture.
    """
    outcome = _write(_restore_ticket, {"id": ticket_id})
    logger.info("Ticket %d restore: %s", ticket_id, outcome.name)
    return outcome


def list_admin_tickets(state: TicketListState) -> list[sqlite3.Row]:
    """Lit les tickets de l'état de liste donné, les actifs d'abord.

    Les tickets sont filtrés par statut, puis par la recherche : référence
    (`TK-007`, avec ou sans dièse), sujet ou nom du demandeur, sans tenir
    compte de la casse (pour les lettres non accentuées).

    Args:
        state: Filtre de statut et recherche de la page.

    Returns:
        Les tickets, avec leur demandeur.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        tickets = connection.execute(
            load_query("tickets/list_admin_tickets"),
            {
                "status": state.status,
                "search": _like_pattern(state.search),
            },
        ).fetchall()
    logger.debug("%d admin ticket(s) read", len(tickets))
    return tickets


def count_admin_tickets(state: TicketListState) -> sqlite3.Row:
    """Compte les tickets de chaque statut parmi ceux que la recherche trouve.

    Sans recherche, ce sont les totaux de tous les tickets : chaque compteur
    correspond au filtre de même nom.

    Args:
        state: Recherche de la page (le filtre de statut n'est pas utilisé).

    Returns:
        Une ligne `total`, `active`, `resolved` et `archived`.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        counts = connection.execute(
            load_query("tickets/get_admin_ticket_status_counts"),
            {"search": _like_pattern(state.search)},
        ).fetchone()
    logger.debug("Admin ticket counters read")
    return counts


def _like_pattern(search: str) -> str | None:
    """Prépare un motif LIKE « contient » depuis le texte tapé.

    Le dièse initial d'une référence est ignoré, et %, _ et \\ sont protégés :
    ils se cherchent comme des caractères ordinaires.

    Args:
        search: Texte de la recherche, déjà débarrassé de ses espaces.

    Returns:
        Le motif (`%texte%`), ou None si rien n'est à chercher.
    """
    text = search.removeprefix(TICKET_REFERENCE_PREFIX).strip()
    if text:
        for special in LIKE_SPECIAL_CHARACTERS:
            text = text.replace(special, LIKE_ESCAPE_CHARACTER + special)
        pattern = f"%{text}%"
    else:
        pattern = None
    logger.debug("Ticket search pattern prepared: %s", bool(pattern))
    return pattern


def list_teacher_assignments() -> tuple[list[sqlite3.Row], list[sqlite3.Row]]:
    """Lit les professeurs et les groupes que chacun suit.

    Les professeurs sont désignés par leur identifiant public dans les
    formulaires de l'écran « Cours & groupes ».

    Returns:
        Les professeurs, puis les attributions professeur et groupe.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        teachers = connection.execute(
            load_query("users/list_teachers")
        ).fetchall()
        assignments = connection.execute(
            load_query("groups/list_teacher_groups")
        ).fetchall()
    logger.debug(
        "%d teacher(s), %d assignment(s) read", len(teachers), len(assignments)
    )
    return teachers, assignments


def _write(
    action: Callable[[sqlite3.Connection, dict], ActionResult],
    parameters: dict,
) -> ActionResult:
    """Exécute une action dans une transaction, annulée en cas d'erreur.

    Toute erreur SQLite est journalisée puis convertie en
    AdminActionError, que la route traduit en message.

    Args:
        action: Fonction qui reçoit la connexion et les paramètres et
            retourne l'issue de l'action.
        parameters: Valeurs nommées des requêtes.

    Returns:
        L'issue de l'action.

    Raises:
        AdminActionError: Si la base refuse une lecture ou une écriture ;
            rien n'est enregistré.
    """
    try:
        with closing(
            get_connection(current_app.config["DATABASE"])
        ) as connection:
            with connection:
                outcome = action(connection, parameters)
    except sqlite3.Error as err:
        logger.exception("Admin action %s failed", action.__name__)
        raise AdminActionError(action.__name__) from err
    logger.debug("Admin action %s done", action.__name__)
    return outcome


def _update_course(
    connection: sqlite3.Connection, parameters: dict
) -> AdminOutcome:
    """Modifie un cours existant.

    La modification n'est écrite que si le cours existe : une ligne
    modifiée signifie que le cours a été trouvé.

    Args:
        connection: Connexion dans une transaction ouverte.
        parameters: Identifiant, titre, catégorie et description.

    Returns:
        DONE ou NOT_FOUND.

    Raises:
        sqlite3.Error: Si la base refuse l'écriture.
    """
    cursor = connection.execute(
        load_query("courses/update_course"), parameters
    )
    outcome = AdminOutcome.DONE if cursor.rowcount else AdminOutcome.NOT_FOUND
    logger.debug("Course update written: %s", outcome.name)
    return outcome


def _set_publication(
    connection: sqlite3.Connection, parameters: dict
) -> AdminOutcome:
    """Applique un état de publication dans la transaction courante.

    Un cours publié est annoncé seulement aux groupes pour lesquels il est
    déjà ouvert (date vide ou passée), sans doublon ; les autres le seront
    à leur date d'ouverture.

    Args:
        connection: Connexion dans une transaction ouverte.
        parameters: Identifiant du cours et état de publication demandé.

    Returns:
        PUBLISHED, UNPUBLISHED ou NOT_FOUND.

    Raises:
        sqlite3.Error: Si la base refuse la lecture ou l'écriture.
    """
    course = connection.execute(
        load_query("courses/get_course_by_id"), parameters
    ).fetchone()
    if course is None:
        outcome = AdminOutcome.NOT_FOUND
    else:
        is_published = parameters["is_published"]
        if course["is_published"] != is_published:
            connection.execute(
                load_query("courses/update_course_publication"),
                {"id": parameters["id"], "is_published": is_published},
            )
        else:
            logger.debug("Course publication already has the requested state")
        if is_published:
            announce_open_courses(connection)
        else:
            logger.debug("Course publication notifications skipped")
        outcome = (
            AdminOutcome.PUBLISHED
            if is_published
            else AdminOutcome.UNPUBLISHED
        )
    logger.debug("Course publication set: %s", outcome.name)
    return outcome


def _insert_group(
    connection: sqlite3.Connection, parameters: dict
) -> AdminOutcome:
    """Crée un groupe si son nom est libre.

    Le nom est comparé exactement, comme la contrainte UNIQUE.

    Args:
        connection: Connexion dans une transaction ouverte.
        parameters: Nom du groupe.

    Returns:
        DONE ou DUPLICATE.

    Raises:
        sqlite3.Error: Si la base refuse l'écriture.
    """
    existing = connection.execute(
        load_query("groups/get_group_by_name"), parameters
    ).fetchone()
    if existing is None:
        connection.execute(load_query("groups/insert_group"), parameters)
        outcome = AdminOutcome.DONE
    else:
        outcome = AdminOutcome.DUPLICATE
    logger.debug("Group insertion: %s", outcome.name)
    return outcome


def _delete_group(
    connection: sqlite3.Connection, parameters: dict
) -> GroupDeletion:
    """Supprime un groupe sans élève, après avoir détaché profs et cours.

    La première écriture ne retire les professeurs que si aucun élève n'est
    affecté au groupe ; elle prend le verrou d'écriture de SQLite. Le groupe
    est ensuite relu sous ce verrou : un changement de groupe concurrent
    attend la fin de la transaction et ne peut pas contourner le contrôle.

    Args:
        connection: Connexion dans une transaction ouverte.
        parameters: Identifiant du groupe.

    Returns:
        DONE, NOT_FOUND, ou NOT_EMPTY avec le nombre d'élèves (rien n'est
        alors modifié).

    Raises:
        sqlite3.Error: Si la base refuse une écriture.
    """
    connection.execute(
        load_query("groups/delete_teacher_groups_by_group_without_students"),
        parameters,
    )
    group = connection.execute(
        load_query("groups/get_group_with_student_count_by_id"),
        {"id": parameters["group_id"]},
    ).fetchone()
    if group is None:
        deletion = GroupDeletion(AdminOutcome.NOT_FOUND)
    elif group["student_count"] > 0:
        deletion = GroupDeletion(
            AdminOutcome.NOT_EMPTY, group["student_count"]
        )
    else:
        _delete_empty_group(connection, parameters["group_id"])
        deletion = GroupDeletion(AdminOutcome.DONE)
    logger.debug("Group deletion: %s", deletion.outcome.name)
    return deletion


def _delete_empty_group(connection: sqlite3.Connection, group_id: int) -> None:
    """Retire ses cours à un groupe sans élève ni professeur, puis le supprime.

    Args:
        connection: Connexion dont la transaction détient le verrou.
        group_id: Identifiant du groupe, déjà vérifié vide.

    Returns:
        None

    Raises:
        sqlite3.Error: Si la base refuse une écriture.
    """
    connection.execute(
        load_query("courses/delete_group_courses_by_group"),
        {"group_id": group_id},
    )
    connection.execute(load_query("groups/delete_group"), {"id": group_id})
    logger.debug("Empty group %d deleted", group_id)


def _insert_group_course(
    connection: sqlite3.Connection, parameters: dict
) -> AdminOutcome:
    """Attribue un cours existant à un groupe existant, une seule fois.

    La date d'ouverture est déjà convertie en UTC (None : tout de suite) ;
    un cours publié et déjà ouvert est annoncé au groupe aussitôt.

    Args:
        connection: Connexion dans une transaction ouverte.
        parameters: Identifiants du groupe et du cours, date d'ouverture.

    Returns:
        DONE, NOT_FOUND ou DUPLICATE.

    Raises:
        sqlite3.Error: Si la base refuse l'écriture.
    """
    group = connection.execute(
        load_query("groups/get_group_by_id"), {"id": parameters["group_id"]}
    ).fetchone()
    course = connection.execute(
        load_query("courses/get_course_by_id"), {"id": parameters["course_id"]}
    ).fetchone()
    if group is None or course is None:
        outcome = AdminOutcome.NOT_FOUND
    elif connection.execute(
        load_query("courses/get_group_course_by_group_and_course"), parameters
    ).fetchone():
        outcome = AdminOutcome.DUPLICATE
    else:
        connection.execute(
            load_query("courses/insert_group_course"), parameters
        )
        announce_open_courses(connection)
        outcome = AdminOutcome.DONE
    logger.debug("Group course insertion: %s", outcome.name)
    return outcome


def _update_student_group(
    connection: sqlite3.Connection, parameters: dict
) -> AdminOutcome:
    """Change le groupe d'un élève existant vers un groupe existant.

    Args:
        connection: Connexion dans une transaction ouverte.
        parameters: Identifiant public de l'élève et id du groupe.

    Returns:
        DONE, NOT_FOUND ou UNCHANGED.

    Raises:
        sqlite3.Error: Si la base refuse l'écriture.
    """
    student = connection.execute(
        load_query("users/get_user_by_public_id"),
        {"public_id": parameters["public_id"]},
    ).fetchone()
    group = connection.execute(
        load_query("groups/get_group_by_id"), {"id": parameters["group_id"]}
    ).fetchone()
    if student is None or student["level"] != STUDENT_LEVEL or group is None:
        outcome = AdminOutcome.NOT_FOUND
    elif student["group_id"] == group["id"]:
        outcome = AdminOutcome.UNCHANGED
    else:
        connection.execute(
            load_query("users/update_user_group"),
            {"id": student["id"], "group_id": group["id"]},
        )
        outcome = AdminOutcome.DONE
    logger.debug("Student group update: %s", outcome.name)
    return outcome


def _delete_group_course(
    connection: sqlite3.Connection, parameters: dict
) -> AdminOutcome:
    """Supprime l'association d'un cours et d'un groupe, si elle existe.

    Aucune table ne référence `group_courses` : rien d'autre n'est effacé.

    Args:
        connection: Connexion dans une transaction ouverte.
        parameters: Identifiants du groupe et du cours.

    Returns:
        DONE ou NOT_FOUND.

    Raises:
        sqlite3.Error: Si la base refuse l'écriture.
    """
    cursor = connection.execute(
        load_query("courses/delete_group_course"), parameters
    )
    outcome = AdminOutcome.DONE if cursor.rowcount else AdminOutcome.NOT_FOUND
    logger.debug("Group course deletion: %s", outcome.name)
    return outcome


def _update_group_course_schedule(
    connection: sqlite3.Connection, parameters: dict
) -> AdminOutcome:
    """Enregistre le nouvel horaire et notifie les élèves concernés.

    Rien n'est notifié pour un brouillon ni si la date n'a pas changé.
    Pour un cours publié, une date future crée un avis `schedule_change` ;
    une date vide ou passée fait annoncer l'ouverture, sans doublon.

    Args:
        connection: Connexion dans une transaction ouverte.
        parameters: Groupe, cours et date d'ouverture normalisée.

    Returns:
        DONE ou NOT_FOUND.

    Raises:
        sqlite3.Error: Si SQLite refuse la lecture ou l'écriture.
    """
    group = connection.execute(
        load_query("groups/get_group_by_id"),
        {"id": parameters["group_id"]},
    ).fetchone()
    course = connection.execute(
        load_query("courses/get_course_by_id"),
        {"id": parameters["course_id"]},
    ).fetchone()
    assignment = connection.execute(
        load_query("courses/get_group_course_by_group_and_course"),
        parameters,
    ).fetchone()
    if group is None or course is None or assignment is None:
        outcome = AdminOutcome.NOT_FOUND
    elif assignment["available_at"] == parameters["available_at"]:
        outcome = AdminOutcome.DONE
        logger.debug("Course schedule already has the requested value")
    else:
        connection.execute(
            load_query("courses/update_group_course_availability"),
            parameters,
        )
        if not course["is_published"]:
            logger.debug("Schedule notification skipped for a draft course")
        elif is_in_future(parameters["available_at"]):
            _insert_schedule_change_notification(
                connection, course, parameters
            )
        else:
            announce_open_courses(connection)
        outcome = AdminOutcome.DONE
    logger.debug("Group course schedule stored: %s", outcome.name)
    return outcome


def _insert_schedule_change_notification(
    connection: sqlite3.Connection,
    course: sqlite3.Row,
    parameters: dict,
) -> None:
    """Prévient chaque élève du groupe de la nouvelle date d'ouverture.

    La date est affichée en heure de Paris, comme elle a été saisie.

    Args:
        connection: Connexion dans une transaction ouverte.
        course: Cours publié dont l'ouverture est repoussée.
        parameters: Groupe, cours et date d'ouverture future, en UTC.

    Returns:
        None
    """
    connection.execute(
        load_query(
            "notifications/insert_schedule_change_notifications_by_group_and_course"
        ),
        {
            "group_id": parameters["group_id"],
            "course_id": parameters["course_id"],
            "title": SCHEDULE_CHANGE_NOTIFICATION_TITLE.format(
                course_title=course["title"]
            ),
            "message": SCHEDULE_CHANGE_NOTIFICATION_MESSAGE.format(
                course_title=course["title"],
                opening_date=format_opening_date(parameters["available_at"]),
            ),
        },
    )
    logger.info("Course schedule notification queued for a group")


def _teacher_group_action(
    action: AdminAction, teacher_field: str | None, group_field: str | None
) -> AdminOutcome:
    """Contrôle le formulaire d'une attribution de groupe, puis l'écrit.

    Le professeur doit être désigné par un identifiant public bien formé.

    Args:
        action: Écriture à faire (attribution ou retrait).
        teacher_field: Identifiant public du professeur, tel qu'envoyé.
        group_field: Identifiant du groupe, tel qu'envoyé.

    Returns:
        INVALID si un champ est malformé, sinon l'issue de l'écriture.

    Raises:
        AdminActionError: Si la base refuse l'écriture.
    """
    group_id = parse_identifier(group_field)
    if (
        teacher_field is None
        or not PUBLIC_ID_PATTERN.fullmatch(teacher_field)
        or group_id is None
    ):
        logger.info("Teacher group form refused: malformed field")
        outcome = AdminOutcome.INVALID
    else:
        outcome = _write(
            action, {"public_id": teacher_field, "group_id": group_id}
        )
        logger.debug("Teacher group form accepted")
    return outcome


def _find_teacher_and_group(
    connection: sqlite3.Connection, parameters: dict
) -> int | None:
    """Trouve le professeur et vérifie que le groupe existe.

    Un compte qui n'est pas professeur est traité comme introuvable.

    Args:
        connection: Connexion dans une transaction ouverte.
        parameters: Identifiant public du professeur et id du groupe.

    Returns:
        L'id du professeur, ou None si lui ou le groupe est introuvable.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    teacher = connection.execute(
        load_query("users/get_user_by_public_id"),
        {"public_id": parameters["public_id"]},
    ).fetchone()
    group = connection.execute(
        load_query("groups/get_group_by_id"), {"id": parameters["group_id"]}
    ).fetchone()
    if teacher is None or teacher["level"] != TEACHER_LEVEL or group is None:
        logger.debug("Teacher or group not found")
        teacher_id = None
    else:
        teacher_id = teacher["id"]
        logger.debug("Teacher and group found")
    return teacher_id


def _insert_teacher_group(
    connection: sqlite3.Connection, parameters: dict
) -> AdminOutcome:
    """Attribue un groupe à un professeur, une seule fois.

    Une attribution déjà présente n'est pas écrite une seconde fois.

    Args:
        connection: Connexion dans une transaction ouverte.
        parameters: Identifiant public du professeur et id du groupe.

    Returns:
        DONE, NOT_FOUND ou DUPLICATE.

    Raises:
        sqlite3.Error: Si la base refuse l'écriture.
    """
    teacher_id = _find_teacher_and_group(connection, parameters)
    keys = {"user_id": teacher_id, "group_id": parameters["group_id"]}
    if teacher_id is None:
        outcome = AdminOutcome.NOT_FOUND
    elif connection.execute(
        load_query("groups/get_teacher_group_by_teacher_and_group"), keys
    ).fetchone():
        outcome = AdminOutcome.DUPLICATE
    else:
        connection.execute(load_query("groups/insert_teacher_group"), keys)
        outcome = AdminOutcome.DONE
    logger.debug("Teacher group insertion: %s", outcome.name)
    return outcome


def _delete_teacher_group(
    connection: sqlite3.Connection, parameters: dict
) -> AdminOutcome:
    """Retire un groupe à un professeur qui le suit.

    Rien n'est supprimé si le professeur ne suit pas ce groupe.

    Args:
        connection: Connexion dans une transaction ouverte.
        parameters: Identifiant public du professeur et id du groupe.

    Returns:
        DONE, NOT_FOUND ou NOT_ASSIGNED.

    Raises:
        sqlite3.Error: Si la base refuse l'écriture.
    """
    teacher_id = _find_teacher_and_group(connection, parameters)
    if teacher_id is None:
        outcome = AdminOutcome.NOT_FOUND
    else:
        cursor = connection.execute(
            load_query("groups/delete_teacher_group"),
            {"user_id": teacher_id, "group_id": parameters["group_id"]},
        )
        outcome = (
            AdminOutcome.DONE if cursor.rowcount else AdminOutcome.NOT_ASSIGNED
        )
    logger.debug("Teacher group deletion: %s", outcome.name)
    return outcome


def _insert_ticket_reply(
    connection: sqlite3.Connection, parameters: dict
) -> AdminOutcome:
    """Écrit la réponse d'un ticket actif et la notification de son auteur.

    La requête du message refuse un ticket résolu (0 ligne).

    Args:
        connection: Connexion dans une transaction ouverte.
        parameters: Identifiants du ticket et de l'administrateur, message.

    Returns:
        DONE, NOT_FOUND ou CLOSED.

    Raises:
        sqlite3.Error: Si la base refuse l'écriture.
    """
    ticket = connection.execute(
        load_query("tickets/get_ticket_by_id"), {"id": parameters["ticket_id"]}
    ).fetchone()
    if ticket is None:
        outcome = AdminOutcome.NOT_FOUND
    elif not connection.execute(
        load_query("tickets/insert_ticket_message"), parameters
    ).rowcount:
        outcome = AdminOutcome.CLOSED
    else:
        excerpt = parameters["message"][:NOTIFICATION_EXCERPT_LENGTH]
        connection.execute(
            load_query("notifications/insert_notification"),
            {
                "user_id": ticket["user_id"],
                "type": TICKET_REPLY_NOTIFICATION_TYPE,
                "title": TICKET_REPLY_NOTIFICATION_TITLE,
                "message": TICKET_REPLY_NOTIFICATION_MESSAGE.format(
                    excerpt=excerpt
                ),
            },
        )
        outcome = AdminOutcome.DONE
    logger.debug("Ticket reply written: %s", outcome.name)
    return outcome


def _resolve_ticket(
    connection: sqlite3.Connection, parameters: dict
) -> AdminOutcome:
    """Passe un ticket actif au statut résolu.

    Un ticket déjà résolu n'est pas modifié.

    Args:
        connection: Connexion dans une transaction ouverte.
        parameters: Identifiant du ticket.

    Returns:
        DONE, NOT_FOUND ou CLOSED.

    Raises:
        sqlite3.Error: Si la base refuse l'écriture.
    """
    ticket = connection.execute(
        load_query("tickets/get_ticket_by_id"), parameters
    ).fetchone()
    if ticket is None:
        outcome = AdminOutcome.NOT_FOUND
    elif connection.execute(
        load_query("tickets/update_ticket_status"),
        {**parameters, "status": RESOLVED_TICKET_STATUS},
    ).rowcount:
        outcome = AdminOutcome.DONE
    else:
        outcome = AdminOutcome.CLOSED
    logger.debug("Ticket resolution written: %s", outcome.name)
    return outcome


def _archive_ticket(
    connection: sqlite3.Connection, parameters: dict
) -> AdminOutcome:
    """Archive uniquement un ticket résolu, en conservant ses données.

    Args:
        connection: Connexion dans une transaction ouverte.
        parameters: Identifiant du ticket.

    Returns:
        DONE, NOT_FOUND, NOT_RESOLVED ou ALREADY_ARCHIVED.

    Raises:
        sqlite3.Error: Si la base refuse l'écriture.
    """
    ticket = connection.execute(
        load_query("tickets/get_ticket_by_id"), parameters
    ).fetchone()
    if ticket is None:
        outcome = AdminOutcome.NOT_FOUND
    elif ticket["status"] != RESOLVED_TICKET_STATUS:
        outcome = AdminOutcome.NOT_RESOLVED
    elif ticket["archived_at"] is not None:
        outcome = AdminOutcome.ALREADY_ARCHIVED
    else:
        connection.execute(load_query("tickets/archive_ticket"), parameters)
        outcome = AdminOutcome.DONE
    logger.debug("Ticket archive written: %s", outcome.name)
    return outcome


def _restore_ticket(
    connection: sqlite3.Connection, parameters: dict
) -> AdminOutcome:
    """Restaure uniquement un ticket archivé, en conservant ses données.

    L'écriture est conditionnelle (ticket encore archivé) : deux
    restaurations simultanées ne font qu'une seule écriture.

    Args:
        connection: Connexion dans une transaction ouverte.
        parameters: Identifiant du ticket.

    Returns:
        DONE, NOT_FOUND ou NOT_ARCHIVED.

    Raises:
        sqlite3.Error: Si la base refuse l'écriture.
    """
    ticket = connection.execute(
        load_query("tickets/get_ticket_by_id"), parameters
    ).fetchone()
    if ticket is None:
        outcome = AdminOutcome.NOT_FOUND
    elif connection.execute(
        load_query("tickets/update_ticket_restored_from_archive"), parameters
    ).rowcount == 1:
        outcome = AdminOutcome.DONE
    else:
        outcome = AdminOutcome.NOT_ARCHIVED
    logger.debug("Ticket restore written: %s", outcome.name)
    return outcome
