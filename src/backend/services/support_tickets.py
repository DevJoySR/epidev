"""Tickets d'assistance de leur auteur : création, liste et détail."""

import logging
import sqlite3
from contextlib import closing
from dataclasses import dataclass

from flask import current_app

from common.data_query import load_query
from common.database import get_connection

logger = logging.getLogger(__name__)

MIN_SUBJECT_LENGTH = 5
MAX_SUBJECT_LENGTH = 150
MIN_DESCRIPTION_LENGTH = 10
MAX_DESCRIPTION_LENGTH = 5000
# Catégories proposées par le formulaire d'assistance de chaque espace
# (valeurs envoyées par les gabarits de Louann).
STUDENT_TICKET_CATEGORIES = frozenset(
    {"cours", "qcm", "certificat", "compte", "technique", "autre"}
)
TEACHER_TICKET_CATEGORIES = frozenset(
    {"cours", "qcm", "groupe", "compte", "technique", "autre"}
)


class SupportTicketError(Exception):
    """Écriture d'un ticket refusée par la base ; rien n'a été enregistré."""


@dataclass(frozen=True)
class OwnTicket:
    """Ticket de l'utilisateur connecté, avec ses messages dans l'ordre."""

    ticket: sqlite3.Row
    messages: tuple[sqlite3.Row, ...]


def is_valid_ticket(
    subject: str,
    category: str,
    description: str,
    categories: frozenset[str],
) -> bool:
    """Indique si les champs d'un nouveau ticket sont acceptables.

    Les longueurs sont celles du formulaire (sujet de 5 à 150 caractères,
    description de 10 à 5 000), espaces retirés ; la catégorie est l'une
    de celles que propose le formulaire de l'espace.

    Args:
        subject: Sujet envoyé.
        category: Catégorie envoyée.
        description: Description envoyée.
        categories: Catégories proposées par le formulaire de l'espace.

    Returns:
        True si le ticket peut être créé.
    """
    is_valid = (
        MIN_SUBJECT_LENGTH <= len(subject.strip()) <= MAX_SUBJECT_LENGTH
        and category.strip() in categories
        and MIN_DESCRIPTION_LENGTH
        <= len(description.strip())
        <= MAX_DESCRIPTION_LENGTH
    )
    logger.debug("Ticket fields valid: %s", is_valid)
    return is_valid


def create_ticket(
    author_id: int, subject: str, category: str, description: str
) -> int:
    """Ouvre un ticket et y écrit la description comme premier message.

    Le ticket et son message sont écrits dans une même transaction. La
    requête n'ouvre un ticket que pour un élève ou un professeur : un
    administrateur y répond, il n'en ouvre pas.

    Args:
        author_id: Identifiant de l'utilisateur connecté, relu en base.
        subject: Sujet, déjà validé.
        category: Catégorie, déjà validée.
        description: Description, déjà validée.

    Returns:
        L'identifiant du ticket créé.

    Raises:
        SupportTicketError: Si la base refuse l'écriture ou si le compte ne
            peut pas ouvrir de ticket (rien n'est enregistré).
    """
    try:
        with closing(
            get_connection(current_app.config["DATABASE"])
        ) as connection:
            with connection:
                ticket_id = _insert_ticket(
                    connection,
                    author_id,
                    subject.strip(),
                    category.strip(),
                    description.strip(),
                )
    except sqlite3.Error as err:
        logger.exception("Support ticket could not be stored")
        raise SupportTicketError("storage") from err
    logger.info("Support ticket %d created", ticket_id)
    return ticket_id


def list_own_tickets(author_id: int) -> list[sqlite3.Row]:
    """Liste les tickets de l'utilisateur connecté, les plus récents d'abord.

    La requête filtre sur l'auteur : les tickets des autres ne sont jamais
    lus.

    Args:
        author_id: Identifiant de l'utilisateur connecté.

    Returns:
        Ses tickets, avec leur numéro `TK-001` et leur statut.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        tickets = connection.execute(
            load_query("tickets/list_tickets_by_user"), {"user_id": author_id}
        ).fetchall()
    logger.debug("%d own ticket(s) read", len(tickets))
    return tickets


def load_own_ticket(author_id: int, ticket_id: int) -> OwnTicket | None:
    """Lit un ticket et ses messages, seulement s'il est à l'utilisateur.

    La propriété est vérifiée dans le SQL : le ticket d'un autre
    utilisateur est introuvable, comme un ticket inexistant.

    Args:
        author_id: Identifiant de l'utilisateur connecté.
        ticket_id: Identifiant du ticket, venu de l'adresse.

    Returns:
        Le ticket et ses messages (réponses de l'administrateur comprises),
        ou None.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        ticket = connection.execute(
            load_query("tickets/get_ticket_by_id_and_user"),
            {"id": ticket_id, "user_id": author_id},
        ).fetchone()
        messages = connection.execute(
            load_query("tickets/list_ticket_messages_by_ticket_and_user"),
            {"ticket_id": ticket_id, "user_id": author_id},
        ).fetchall()
    if ticket is None:
        logger.info("Ticket not found for its author")
        own_ticket = None
    else:
        own_ticket = OwnTicket(ticket, tuple(messages))
        logger.debug("Own ticket read with %d message(s)", len(messages))
    return own_ticket


def _insert_ticket(
    connection: sqlite3.Connection,
    author_id: int,
    subject: str,
    category: str,
    description: str,
) -> int:
    """Insère le ticket puis son premier message, dans la transaction.

    Si l'une des deux écritures n'a lieu, une erreur annule l'autre.

    Args:
        connection: Connexion dans une transaction ouverte.
        author_id: Identifiant de l'auteur.
        subject: Sujet.
        category: Catégorie.
        description: Premier message du ticket.

    Returns:
        L'identifiant du ticket.

    Raises:
        sqlite3.IntegrityError: Si le compte ne peut pas ouvrir de ticket ou
            si le premier message n'est pas écrit (transaction annulée).
    """
    cursor = connection.execute(
        load_query("tickets/insert_ticket"),
        {"user_id": author_id, "subject": subject, "category": category},
    )
    if cursor.rowcount != 1:
        logger.warning("Ticket refused for this account level")
        raise sqlite3.IntegrityError("account cannot open a ticket")
    else:
        ticket_id = cursor.lastrowid
    _insert_first_message(connection, ticket_id, author_id, description)
    return ticket_id


def _insert_first_message(
    connection: sqlite3.Connection,
    ticket_id: int,
    author_id: int,
    description: str,
) -> None:
    """Écrit la description comme premier message du ticket.

    La requête n'accepte que le propriétaire du ticket : un refus annule
    toute la transaction, ticket compris.

    Args:
        connection: Connexion dans une transaction ouverte.
        ticket_id: Identifiant du ticket qui vient d'être créé.
        author_id: Identifiant de l'auteur.
        description: Premier message du ticket.

    Returns:
        None

    Raises:
        sqlite3.IntegrityError: Si le message n'a pas été écrit.
    """
    written = connection.execute(
        load_query("tickets/insert_ticket_message"),
        {
            "ticket_id": ticket_id,
            "author_id": author_id,
            "message": description,
        },
    ).rowcount
    if written != 1:
        logger.error("First message of ticket %d not written", ticket_id)
        raise sqlite3.IntegrityError("first ticket message not written")
    else:
        logger.debug("Ticket %d and its first message written", ticket_id)
