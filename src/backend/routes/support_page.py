"""Pages d'assistance communes à l'élève et au professeur : ses tickets."""

import logging
from dataclasses import dataclass
from enum import Enum
from http import HTTPStatus

from flask import (
    abort,
    flash,
    get_flashed_messages,
    make_response,
    redirect,
    render_template,
    request,
    url_for,
)
from werkzeug.exceptions import HTTPException
from werkzeug.wrappers import Response

from backend.messages import (
    SUPPORT_MISSING_FIELDS_ERROR,
    SUPPORT_TICKET_CREATED_MESSAGE,
    SUPPORT_TICKET_STORAGE_ERROR,
)
from backend.security import get_current_user
from backend.services.support_tickets import (
    STUDENT_TICKET_CATEGORIES,
    TEACHER_TICKET_CATEGORIES,
    SupportTicketError,
    create_ticket,
    is_valid_ticket,
    list_own_tickets,
    load_own_ticket,
)

logger = logging.getLogger(__name__)

TICKET_DETAIL_TEMPLATE = "ticket_detail.html"
# Catégorie flash du ticket créé : la page est rechargée par une redirection,
# pour qu'actualiser la page ne renvoie pas le formulaire (doublon).
TICKET_CREATED_CATEGORY = "success"


@dataclass(frozen=True)
class SupportPage:
    """Gabarit, route de la liste et catégories d'un espace d'assistance."""

    name: str
    list_template: str
    list_endpoint: str
    detail_endpoint: str
    categories: frozenset[str]


class SupportSpace(Enum):
    """Espace qui affiche l'assistance : élève ou professeur."""

    STUDENT = SupportPage(
        name="student",
        list_template="assistance.html",
        list_endpoint="assistance",
        detail_endpoint="assistance_ticket",
        categories=STUDENT_TICKET_CATEGORIES,
    )
    TEACHER = SupportPage(
        name="teacher",
        list_template="teacher/assistance.html",
        list_endpoint="teacher_assistance",
        detail_endpoint="teacher_ticket_detail",
        categories=TEACHER_TICKET_CATEGORIES,
    )


def show_support_page(space: SupportSpace) -> str:
    """Affiche les tickets de l'utilisateur et le formulaire d'un ticket.

    Seuls ses propres tickets sont lus ; la confirmation d'un ticket créé
    arrive par flash, après la redirection de l'envoi.

    Args:
        space: Espace de la page (élève ou professeur).

    Returns:
        La page d'assistance.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    is_created = any(
        category == TICKET_CREATED_CATEGORY
        for category, _ in get_flashed_messages(with_categories=True)
    )
    logger.info("Support page displayed in the %s space", space.value.name)
    return _support_page(space, success=is_created, error=None)


def submit_support_ticket(space: SupportSpace) -> Response:
    """Ouvre un ticket au nom de l'utilisateur connecté.

    L'auteur est le compte relu en base, jamais un champ du formulaire ; le
    jeton anti-CSRF est vérifié avant, par `csrf_protected`. Après la
    création, une redirection 303 évite qu'actualiser crée un doublon.

    Args:
        space: Espace de la page (élève ou professeur).

    Returns:
        Une redirection 303 vers la page d'assistance si le ticket est
        créé, ou la page d'assistance (400) si un champ est invalide.

    Raises:
        werkzeug.exceptions.HTTPException: Page 500 si la base refuse
            l'écriture (rien n'est enregistré).
    """
    subject = request.form.get("subject", "")
    category = request.form.get("category", "")
    description = request.form.get("description", "")
    if is_valid_ticket(subject, category, description, space.value.categories):
        _store_ticket(space, subject, category, description)
        flash(SUPPORT_TICKET_CREATED_MESSAGE, TICKET_CREATED_CATEGORY)
        response = redirect(
            url_for(space.value.list_endpoint), HTTPStatus.SEE_OTHER
        )
    else:
        logger.info("Support ticket refused: invalid fields")
        response = make_response(
            _support_page(
                space, success=False, error=SUPPORT_MISSING_FIELDS_ERROR
            ),
            HTTPStatus.BAD_REQUEST,
        )
    return response


def show_ticket_detail(space: SupportSpace, ticket_id: int) -> str:
    """Affiche l'un de ses tickets, ses messages et les réponses reçues.

    La propriété est vérifiée dans le SQL : le ticket d'un autre
    utilisateur répond 404, comme un ticket inexistant. La page est en
    lecture seule : ni réponse, ni résolution.

    Args:
        space: Espace de la page (élève ou professeur).
        ticket_id: Identifiant du ticket, venu de l'adresse.

    Returns:
        La page du ticket.

    Raises:
        werkzeug.exceptions.NotFound: Si le ticket n'est pas le sien.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    own_ticket = load_own_ticket(_current_user_id(), ticket_id)
    if own_ticket is None:
        logger.info("Ticket %d not found for its author", ticket_id)
        abort(HTTPStatus.NOT_FOUND)
    else:
        logger.info("Ticket %d displayed to its author", ticket_id)
    return render_template(
        TICKET_DETAIL_TEMPLATE,
        ticket=own_ticket.ticket,
        messages=own_ticket.messages,
        space=space.value.name,
        back_endpoint=space.value.list_endpoint,
    )


def _store_ticket(
    space: SupportSpace, subject: str, category: str, description: str
) -> None:
    """Enregistre le ticket au nom de l'utilisateur connecté.

    Si la base refuse l'écriture, rien n'est enregistré et la page
    d'assistance s'affiche avec un message d'erreur (500).

    Args:
        space: Espace de la page (élève ou professeur).
        subject: Sujet validé.
        category: Catégorie validée.
        description: Description validée, premier message du ticket.

    Returns:
        None

    Raises:
        werkzeug.exceptions.HTTPException: Page 500 si l'écriture échoue.
    """
    try:
        ticket_id = create_ticket(
            _current_user_id(), subject, category, description
        )
    except SupportTicketError as err:
        logger.error("Support ticket could not be stored")
        raise HTTPException(
            response=make_response(
                _support_page(
                    space, success=False, error=SUPPORT_TICKET_STORAGE_ERROR
                ),
                HTTPStatus.INTERNAL_SERVER_ERROR,
            )
        ) from err
    logger.info("Support ticket %d stored", ticket_id)


def _current_user_id() -> int:
    """Donne l'identifiant de l'utilisateur connecté, relu en base.

    `role_required` a déjà relu le compte : l'identifiant ne vient jamais
    d'un paramètre de la requête.

    Returns:
        L'identifiant de l'utilisateur connecté.
    """
    user_id = get_current_user()["id"]
    logger.debug("Current support user read")
    return user_id


def _support_page(
    space: SupportSpace, success: bool, error: str | None
) -> str:
    """Rend la page d'assistance avec ses tickets et un éventuel message.

    Chaque ticket porte les clés des deux gabarits de Louann (élève :
    `sujet`, `statut`… ; professeur : `subject`, `status`…).

    Args:
        space: Espace de la page (élève ou professeur).
        success: True juste après la création d'un ticket.
        error: Message d'erreur du formulaire, ou None.

    Returns:
        Le HTML de la page.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    tickets = [
        {
            "id": row["id"],
            "reference": row["ticket_number"],
            "subject": row["subject"],
            "sujet": row["subject"],
            "status": row["status"],
            "statut": row["status"],
            "categorie": row["category"] or "",
            "date": row["created_at"],
        }
        for row in list_own_tickets(_current_user_id())
    ]
    logger.debug("Support page rendered with %d ticket(s)", len(tickets))
    return render_template(
        space.value.list_template,
        tickets=tickets,
        success=success,
        error=error,
    )
