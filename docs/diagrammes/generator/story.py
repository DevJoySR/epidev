"""Décrit une User Story (identifiants, rôle, état réel) et fabrique ses pages de diagramme."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from drawio_builder import Diagram, Page

logger = logging.getLogger(__name__)


@dataclass
class Story:
    """Métadonnées d'une User Story et pages de son diagramme."""

    jira: str
    story_id: str
    slug: str
    title: str
    roles: str
    status: str
    status_detail: str
    routes: str
    identification: str
    sources: str
    pages: list[Page] = field(default_factory=list)

    @property
    def file_name(self) -> str:
        """Nom du fichier draw.io, selon la convention SCRUM-XX_USYY_nom.

        Returns:
            Le nom du fichier.
        """
        return f"{self.jira}_{self.story_id}_{self.slug}.drawio"

    def page(self, view: str, details: str) -> Page:
        """Crée une page numérotée avec le titre commun de la story.

        Le numéro total de pages est complété par `diagram()`.

        Args:
            view: Nom de la vue (« Vue fonctionnelle », « Flux technique »…).
            details: Seconde ligne du sous-titre (routes, sources…).

        Returns:
            La page créée, déjà rattachée à la story.
        """
        number = len(self.pages) + 1
        page = Page(
            name=f"{number} — {view}",
            title=f"{self.jira} · {self.story_id} — {self.title}",
            subtitle=f"Page {number}/{{total}} — {view} · Rôle : {self.roles} · État : {self.status}\n{details}",
        )
        self.pages.append(page)
        logger.debug("Page %s added to %s", page.name, self.file_name)
        return page

    def diagram(self) -> Diagram:
        """Assemble le diagramme et complète la numérotation des pages.

        Returns:
            Le diagramme prêt à être écrit.
        """
        total = len(self.pages)
        for page in self.pages:
            page.subtitle = page.subtitle.replace("{total}", str(total))
        logger.debug("Diagram %s assembled", self.file_name)
        return Diagram(self.file_name, self.pages)


def functional_lanes(page: Page, actor: str, data: str = "Données (SQLite)") -> Page:
    """Pose les couloirs d'une vue fonctionnelle : acteur, EpiDev (2 colonnes), données.

    Args:
        page: Page à équiper.
        actor: Titre du couloir de l'utilisateur.
        data: Titre du couloir des données.

    Returns:
        La page.
    """
    return page.lane(actor, "user", 0).lane("EpiDev (serveur)", "server", 1, 2).lane(data, "db", 3)


def technical_lanes(page: Page, data: str = "SQLite") -> Page:
    """Pose les couloirs d'un flux technique : navigateur, Flask (2 colonnes), stockage.

    Args:
        page: Page à équiper.
        data: Titre du couloir du stockage.

    Returns:
        La page.
    """
    return page.lane("Navigateur", "ui", 0).lane("Flask : route, sécurité, service", "server", 1, 2).lane(data, "db", 3)
