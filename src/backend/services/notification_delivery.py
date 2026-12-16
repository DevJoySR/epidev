"""Envoi externe des notifications (Microsoft Teams) : désactivé, pour ne rien divulguer dans un canal partagé."""

import logging

from flask import current_app

logger = logging.getLogger(__name__)

TEAMS_WEBHOOK_CONFIG_KEY = "TEAMS_WEBHOOK_URL"


def deliver_pending_notifications() -> int:
    """Ne transmet aucune notification vers Teams : l'envoi est désactivé.

    Chaque notification d'EpiDev vise un seul destinataire (nouveau cours,
    QCM ajouté, horaire, réponse à un ticket), et un webhook Teams publie
    dans un canal que l'application doit considérer comme partagé : aucune
    catégorie n'est autorisée à y être publiée. La fonction ne lit donc
    aucun contenu et n'ouvre aucune connexion ; les notifications restent
    dans EpiDev et la file (`pushed_at`) est laissée intacte.

    Returns:
        0, le nombre de notifications transmises.
    """
    webhook_url = current_app.config.get(TEAMS_WEBHOOK_CONFIG_KEY, "")
    if webhook_url.strip():
        # l'URL contient le secret du webhook : elle n'est jamais journalisée
        logger.warning(
            "Teams webhook configured but ignored: external delivery of "
            "individual notifications is disabled"
        )
    else:
        logger.info("External delivery of notifications is disabled")
    return 0
