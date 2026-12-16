"""Écrit l'index des diagrammes de User Stories (user-stories/README.md) : correspondances Jira, état réel et écarts."""

from __future__ import annotations

import logging
from pathlib import Path

from story import Story

logger = logging.getLogger(__name__)

# Une story dont l'état contient l'une de ces marques n'est pas entièrement conforme à Jira.
GAP_MARKERS = ("Partielle", "écart", "Écart", "Non réalisée", "défaut")
OUTSIDE_JIRA = "HORS-JIRA"
JIRA_SOURCE = "synthèse des tickets Jira du 29/11/2026 (projet EPIDEV, clé SCRUM)"
# Tickets Jira sans fichier dédié : où ils sont représentés.
TECHNICAL_TICKETS = [
    ("SCRUM-40, SCRUM-48", "Interfaces de connexion et de réinitialisation", "SCRUM-19 (US23), SCRUM-18 (US18) ; audit UI/UX"),
    ("SCRUM-41", "Journalisation", "page Architecture du diagramme global"),
    ("SCRUM-42, SCRUM-54", "Schéma de la base de données", "page Architecture ; cylindres « Données » de chaque diagramme"),
    ("SCRUM-43, SCRUM-46", "Chargement des requêtes SQL, requêtes métier", "page Architecture (queries/*.sql, load_query)"),
    ("SCRUM-44", "Connexion SQLite", "page Architecture (get_connection)"),
    ("SCRUM-45", "Mentions légales, aide et contact", "audit UI/UX (textes « à compléter » toujours visibles)"),
    ("SCRUM-47", "Configuration Flask", "page Architecture (create_app)"),
    ("SCRUM-49", "Interface du tableau de bord étudiant", "SCRUM-25 (US17)"),
    ("SCRUM-50, SCRUM-51, SCRUM-53", "Commandes init-db, create-admin, intégration CLI", "page Architecture ; parcours global (mise en service)"),
    ("SCRUM-52, SCRUM-55, SCRUM-56, SCRUM-57", "Typographie, footer, pourcentages, couleurs", "audit UI/UX"),
    ("SCRUM-58, SCRUM-59", "Données dynamiques, interface d'administration", "SCRUM-24 (US16) ; audit UI/UX"),
    ("SCRUM-61, SCRUM-62, SCRUM-63", "Arborescence pédagogique, ordre des blocs, QCM intermédiaires", "SCRUM-15 (US11, page 3), SCRUM-14 (US06, page 3), SCRUM-22 (US09)"),
    ("SCRUM-64, SCRUM-65, SCRUM-66, SCRUM-67", "Graphiques de résultats et de notes, statistiques utilisateurs et cours", "SCRUM-24 (US16) : données lues en base"),
]


def _conformity(story: Story) -> str:
    """Résume la conformité d'une story à Jira.

    Args:
        story: Story décrite.

    Returns:
        « Conforme », « Écart » ou « Hors Jira ».
    """
    if story.jira == OUTSIDE_JIRA:
        logger.debug("Story %s is outside Jira", story.slug)
        conformity = "Hors Jira"
    elif any(marker in story.status or marker in story.status_detail for marker in GAP_MARKERS):
        logger.debug("Story %s has a gap", story.jira)
        conformity = "Écart (voir détail)"
    else:
        logger.debug("Story %s conforms to the Jira summary", story.jira)
        conformity = "Conforme à la synthèse"
    return conformity


def _sort_key(story: Story) -> tuple[int, int, str]:
    """Range les stories par numéro SCRUM, puis celles hors Jira.

    Args:
        story: Story à ranger.

    Returns:
        La clé de tri.
    """
    number = story.jira.removeprefix("SCRUM-")
    logger.debug("Sort key computed for %s", story.file_name)
    return (0, int(number), story.story_id) if number.isdigit() else (1, 0, story.story_id)


def write_readme(stories: list[Story], path: Path) -> None:
    """Écrit l'index Markdown des diagrammes de User Stories.

    Une ligne par story (identifiants Jira, titre, rôles, fichier, pages, état
    réel, conformité), puis les écarts, les tickets sans fichier dédié et le
    détail de chaque story.

    Args:
        stories: Stories générées.
        path: Fichier README.md à écrire.

    Returns:
        None
    """
    ordered = sorted(stories, key=_sort_key)
    gaps = [story for story in ordered if _conformity(story).startswith("Écart")]
    lines = [
        "# Diagrammes des User Stories d'EpiDev",
        "",
        "Fichiers draw.io générés par `../generator/generate.py` (ne pas les modifier à la main : modifier le générateur "
        "puis relancer `python generate.py` depuis `docs/diagrammes/generator/`). Ils s'ouvrent et se modifient dans "
        "[diagrams.net](https://app.diagrams.net) (Fichier → Ouvrir depuis → Appareil). Vue d'ensemble : "
        "[`../parcours-global-epidev.drawio`](../parcours-global-epidev.drawio).",
        "",
        f"Les correspondances viennent de la {JIRA_SOURCE}. Chaque diagramme représente le **fonctionnement réel du code** "
        "(branche `develop`, 29/11) ; « État réel » le compare à l'exigence Jira. La synthèse ne reprend pas tous les "
        "critères d'acceptation : une story « conforme à la synthèse » peut encore avoir un critère non vérifié.",
        "",
        f"{len(ordered)} fichiers : {sum(1 for s in ordered if s.jira != OUTSIDE_JIRA)} User Stories et stories de "
        f"permissions Jira (SCRUM-9 à SCRUM-39), {sum(1 for s in ordered if s.jira == OUTSIDE_JIRA)} fonctionnalité hors Jira ; "
        f"{sum(len(s.pages) for s in ordered)} pages.",
        "",
        "| Jira | US | Titre | Rôles | Fichier | Pages | État réel | Conformité |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for story in ordered:
        lines.append(
            f"| {story.jira} | {story.story_id} | {story.title} | {story.roles} | "
            f"[{story.file_name}]({story.file_name}) | {len(story.pages)} | {story.status} | {_conformity(story)} |"
        )
    lines += ["", "## Écarts entre Jira et le code", ""]
    lines += [f"- **{story.jira} · {story.story_id} — {story.title}** : {story.status_detail}" for story in gaps]
    lines += [
        "",
        "## Tickets Jira sans fichier dédié",
        "",
        "Tâches techniques ou d'interface, représentées ailleurs :",
        "",
        "| Tickets | Objet | Où |",
        "|---|---|---|",
    ]
    lines += [f"| {tickets} | {subject} | {where} |" for tickets, subject, where in TECHNICAL_TICKETS]
    lines += ["", "## Détail : état et source des identifiants", ""]
    for story in ordered:
        lines += [
            f"### {story.jira} · {story.story_id} — {story.title}",
            "",
            f"- **État** : {story.status_detail}",
            f"- **Routes** : {story.routes}",
            f"- **Identifiants** : {story.identification}",
            f"- **Sources** : {story.sources}",
            "",
        ]
    path.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")
    logger.info("Index written: %s", path.name)
