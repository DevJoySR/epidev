"""Lecture des cours importés : médias selon le rôle, leçons à afficher."""

import logging
import re
import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from flask import current_app

from backend.course_html import sanitize_lesson_html
from backend.services.course_import import AccountLevel, course_directory
from common.data_query import load_query
from common.database import get_connection

logger = logging.getLogger(__name__)

# Nom choisi par l'import : 32 caractères hexadécimaux et l'extension.
STORED_NAME_PATTERN = re.compile(r"[0-9a-f]{32}\.(?:png|mp4)")
# Requête de lecture d'un média selon le niveau de l'utilisateur : l'élève
# n'obtient que les médias des cours ouverts à son groupe, le professeur
# ceux des cours attribués à ses groupes, l'administrateur tous.
ASSET_QUERY_BY_LEVEL = {
    AccountLevel.STUDENT: "assets/get_course_asset_by_stored_name_and_user",
    AccountLevel.TEACHER: (
        "assets/get_course_asset_by_stored_name_and_teacher"
    ),
    AccountLevel.ADMIN: "assets/get_course_asset_by_stored_name",
}


@dataclass(frozen=True)
class MediaFile:
    """Média à envoyer : chemin sur le disque et type MIME enregistré."""

    path: Path
    mime_type: str


@dataclass(frozen=True)
class LessonPreview:
    """Leçon d'un cours, HTML assaini et médias résolus."""

    lesson_id: int
    title: str
    html_content: str


@dataclass(frozen=True)
class CoursePreview:
    """Cours (brouillon compris) avec ses leçons et ses médias."""

    course: sqlite3.Row
    lessons: tuple[LessonPreview, ...]
    assets: tuple[sqlite3.Row, ...]


def find_media_for_user(
    stored_name: str, user_id: int, level: int
) -> MediaFile | None:
    """Cherche un média que l'utilisateur a le droit de voir.

    Le nom reçu dans l'adresse doit avoir la forme exacte d'un nom choisi
    par l'import ; le chemin est ensuite construit à partir du cours lu en
    base, jamais à partir de l'adresse.

    Args:
        stored_name: Nom du média sur le disque, venu de l'adresse.
        user_id: Identifiant de l'utilisateur connecté (session).
        level: Niveau de l'utilisateur, relu en base.

    Returns:
        Le média, ou None s'il n'existe pas ou n'est pas accessible.

    Raises:
        ValueError: Si le niveau est inconnu.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    if STORED_NAME_PATTERN.fullmatch(stored_name):
        asset = _read_asset(stored_name, user_id, level)
    else:
        logger.info("Media request with an invalid name refused")
        asset = None
    if asset is None:
        logger.info("Media not found or not accessible")
        media_file = None
    else:
        media_file = _media_file(asset)
    return media_file


def _read_asset(
    stored_name: str, user_id: int, level: int
) -> sqlite3.Row | None:
    """Lit un média avec la requête qui contrôle le droit du niveau donné.

    Le droit est vérifié dans le SQL : la requête ne renvoie rien si le
    cours du média n'est pas accessible à l'utilisateur.

    Args:
        stored_name: Nom du média sur le disque.
        user_id: Identifiant de l'utilisateur connecté.
        level: Niveau de l'utilisateur.

    Returns:
        La ligne de `course_assets`, ou None.

    Raises:
        ValueError: Si le niveau est inconnu.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    query_name = ASSET_QUERY_BY_LEVEL.get(level)
    if query_name is None:
        logger.error("Unknown user level for a media request: %r", level)
        raise ValueError(f"Niveau d'utilisateur inconnu : {level!r}")
    else:
        logger.debug("Media read with %s", query_name)
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        return connection.execute(
            load_query(query_name),
            {"stored_name": stored_name, "user_id": user_id},
        ).fetchone()


def _media_file(asset: sqlite3.Row) -> MediaFile | None:
    """Donne le fichier d'un média, s'il est dans le dossier de son cours.

    Le chemin est construit à partir de la ligne lue en base, puis vérifié
    une dernière fois : il doit rester sous le dossier des médias.

    Args:
        asset: Ligne de `course_assets`.

    Returns:
        Le média, ou None si le fichier manque sur le disque.
    """
    upload_folder = Path(current_app.config["UPLOAD_FOLDER"]).resolve()
    path = (
        course_directory(upload_folder, asset["course_id"])
        / asset["stored_name"]
    ).resolve()
    if path.is_relative_to(upload_folder) and path.is_file():
        logger.debug("Media file found on disk")
        media_file = MediaFile(path, asset["mime_type"])
    else:
        logger.error("Media of course %d missing on disk", asset["course_id"])
        media_file = None
    return media_file


def render_lesson_html(
    course_id: int, html_content: str, media_url: Callable[[str], str]
) -> str:
    """Prépare le HTML d'une leçon pour l'afficher dans une page.

    C'est le point d'entrée de la lecture d'une leçon (SCRUM-15) : le HTML
    stocké est assaini une seconde fois et chaque média cité par son nom
    d'origine est remplacé par l'adresse de la route des médias. Un média
    inconnu du cours est retiré.

    Args:
        course_id: Cours de la leçon.
        html_content: HTML de la leçon (`lessons.html_content`).
        media_url: Donne l'adresse d'un média à partir de son nom sur le
            disque (par exemple avec `url_for`).

    Returns:
        Le HTML à insérer tel quel dans la page.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        assets = _list_assets(connection, course_id)
    logger.debug("Lesson HTML rendered for course %d", course_id)
    return sanitize_lesson_html(
        html_content, _media_resolver(assets, media_url)
    )


def load_course_preview(
    course_id: int, media_url: Callable[[str], str]
) -> CoursePreview | None:
    """Charge un cours, brouillon compris, avec ses leçons prêtes à afficher.

    Réservé à l'administrateur : aucune condition de publication ni de
    groupe n'est appliquée. Chaque leçon passe par le même assainissement
    que `render_lesson_html`.

    Args:
        course_id: Identifiant du cours.
        media_url: Donne l'adresse d'un média à partir de son nom sur le
            disque.

    Returns:
        Le cours, ou None s'il n'existe pas.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    course, lessons, assets = _read_preview_rows(course_id)
    if course is None:
        logger.info("Preview of an unknown course")
        preview = None
    else:
        resolver = _media_resolver(assets, media_url)
        preview = CoursePreview(
            course,
            tuple(
                LessonPreview(
                    lesson["id"],
                    lesson["title"],
                    sanitize_lesson_html(lesson["html_content"], resolver),
                )
                for lesson in lessons
            ),
            tuple(assets),
        )
        logger.info("Course %d preview loaded", course_id)
    return preview


def _read_preview_rows(
    course_id: int,
) -> tuple[sqlite3.Row | None, list[sqlite3.Row], list[sqlite3.Row]]:
    """Lit un cours, ses leçons et ses médias, sans contrôle d'accès.

    Les trois lectures se font sur une seule connexion. Les leçons viennent
    dans l'ordre du parcours, puis les leçons spéciales.

    Args:
        course_id: Identifiant du cours.

    Returns:
        La ligne du cours (None s'il n'existe pas), ses leçons et ses
        médias.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        course = connection.execute(
            load_query("courses/get_course_by_id"), {"id": course_id}
        ).fetchone()
        lessons = connection.execute(
            load_query("lessons/list_lessons_by_course"),
            {"course_id": course_id},
        ).fetchall()
        assets = _list_assets(connection, course_id)
    logger.debug("Preview rows read for course %d", course_id)
    return course, lessons, assets


def _list_assets(
    connection: sqlite3.Connection, course_id: int
) -> list[sqlite3.Row]:
    """Lit les médias d'un cours.

    Ce sont les fichiers que le HTML de ses leçons peut citer, par leur nom
    d'origine.

    Args:
        connection: Connexion ouverte sur la base.
        course_id: Identifiant du cours.

    Returns:
        Les lignes de `course_assets` du cours.
    """
    logger.debug("Assets listed for course %d", course_id)
    return connection.execute(
        load_query("assets/list_course_assets_by_course"),
        {"course_id": course_id},
    ).fetchall()


def _media_resolver(
    assets: list[sqlite3.Row], media_url: Callable[[str], str]
) -> Callable[[str, str], str | None]:
    """Construit la fonction qui remplace un nom d'origine par une adresse.

    Seuls les médias du cours sont connus : une leçon ne peut jamais citer
    le média d'un autre cours, même en connaissant son nom.

    Args:
        assets: Médias du cours.
        media_url: Donne l'adresse d'un média à partir de son nom sur le
            disque.

    Returns:
        Fonction (type attendu, nom cité) → adresse, ou None si le cours
        n'a pas de média de ce nom et de ce type.
    """
    assets_by_name = {asset["file_name"]: asset for asset in assets}

    def resolve(kind: str, file_name: str) -> str | None:
        """Donne l'adresse d'un média cité, s'il appartient au cours.

        Le média doit aussi avoir le type attendu par la balise : une vidéo
        citée par une image est retirée.

        Args:
            kind: Type attendu par la balise (`image` ou `video`).
            file_name: Nom d'origine cité par le HTML.

        Returns:
            L'adresse du média, ou None.
        """
        asset = assets_by_name.get(file_name)
        if asset is not None and asset["kind"] == kind:
            url = media_url(asset["stored_name"])
        else:
            logger.warning("Lesson cites a media unknown to its course")
            url = None
        return url

    logger.debug("Media resolver built with %d assets", len(assets_by_name))
    return resolve
