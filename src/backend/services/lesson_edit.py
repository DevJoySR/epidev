"""Validation et enregistrement des modifications de leçons."""

import logging
import os
import secrets
import shutil
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from flask import current_app

from backend import messages
from backend.course_html import (
    MAX_LESSON_TITLE_LENGTH,
    is_media_file_name,
    sanitize_lesson_html,
)
from backend.services.course_import import (
    MAX_HTML_BYTES,
    MAX_IMPORT_REQUEST_BYTES,
    MAX_MEDIA_FILES,
    MEDIA_FORMATS,
    MAX_MEDIA_FILE_BYTES,
    STORED_NAME_BYTES,
    STAGING_DIRECTORY,
    MediaFormat,
    course_directory,
)
from common.data_query import load_query
from common.database import get_connection

logger = logging.getLogger(__name__)


class LessonEditValidationError(ValueError):
    """Les champs ou médias proposés pour une leçon sont invalides."""

    def __init__(self, message: str) -> None:
        """Mémorise le motif affichable du refus.

        Args:
            message: Message français destiné au formulaire.
        """
        super().__init__(message)
        logger.info("Lesson edit validation failed")


class LessonEditStorageError(RuntimeError):
    """La base ou le disque n'a pas pu enregistrer la modification."""


@dataclass(frozen=True)
class LessonMediaUpload:
    """Fichier média envoyé depuis le formulaire d'édition."""

    name: str
    content: bytes


@dataclass
class _ValidatedMedia:
    """Média validé avec son format et son nom interne."""

    upload: LessonMediaUpload
    media_format: MediaFormat
    stored_name: str


@dataclass(frozen=True)
class LessonEditPage:
    """Leçon et médias existants chargés pour le formulaire admin."""

    lesson: sqlite3.Row
    assets: tuple[sqlite3.Row, ...]


def load_lesson_edit_page(lesson_id: int) -> LessonEditPage | None:
    """Charge une leçon et les médias de son cours pour l'administrateur.

    Le formulaire reçoit les lignes nécessaires depuis la base configurée,
    sans exposer de contenu à un rôle qui n'est pas autorisé par la route.

    Args:
        lesson_id: Identifiant de la leçon demandé.

    Returns:
        La leçon avec les fichiers de son cours, ou None si elle n'existe pas.

    Raises:
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        lesson = connection.execute(
            load_query("lessons/get_lesson_for_edit"), {"id": lesson_id}
        ).fetchone()
        if lesson is None:
            page = None
        else:
            assets = connection.execute(
                load_query("assets/list_course_assets_by_course"),
                {"course_id": lesson["course_id"]},
            ).fetchall()
            page = LessonEditPage(lesson, tuple(assets))
    logger.debug("Lesson edit form data loaded: %s", lesson is not None)
    return page


def update_lesson(
    lesson_id: int,
    title: str,
    html_content: str,
    media_uploads: list[LessonMediaUpload],
) -> int | None:
    """Valide puis enregistre le titre, le HTML et les nouveaux médias.

    Les HTML non autorisés sont assainis avant écriture. Les médias doivent
    être des PNG/MP4 réels, leurs noms doivent être nouveaux dans le cours,
    et les références du contenu doivent correspondre à un fichier associé.

    Args:
        lesson_id: Identifiant de la leçon à modifier.
        title: Nouveau titre.
        html_content: Nouveau fragment HTML.
        media_uploads: Médias facultatifs ajoutés au cours.

    Returns:
        L'identifiant du cours si la leçon a été modifiée, ou None si elle
        n'existe pas.

    Raises:
        LessonEditValidationError: Si un champ, un média ou une référence
            est invalide.
        LessonEditStorageError: Si une écriture en base ou sur disque échoue.
        sqlite3.Error: Si la leçon et ses médias ne peuvent pas être lus.
    """
    clean_title = title.strip()
    _validate_fields(clean_title, html_content, media_uploads)
    with closing(get_connection(current_app.config["DATABASE"])) as connection:
        lesson = connection.execute(
            load_query("lessons/get_lesson_for_edit"), {"id": lesson_id}
        ).fetchone()
        if lesson is None:
            course_id = None
        else:
            assets = connection.execute(
                load_query("assets/list_course_assets_by_course"),
                {"course_id": lesson["course_id"]},
            ).fetchall()
            validated_media = _validate_media_names(media_uploads, assets)
            safe_html = _sanitize_and_validate_references(
                html_content, assets, validated_media
            )
            course_id = _store_lesson_update(
                connection,
                lesson_id,
                lesson["course_id"],
                clean_title,
                safe_html,
                validated_media,
            )
    logger.info("Lesson update completed: %s", course_id is not None)
    return course_id


def _validate_fields(
    title: str,
    html_content: str,
    media_uploads: list[LessonMediaUpload],
) -> None:
    """Contrôle les longueurs et le nombre de fichiers avant traitement.

    Args:
        title: Titre déjà dépouillé.
        html_content: HTML proposé.
        media_uploads: Fichiers joints au formulaire.

    Raises:
        LessonEditValidationError: Si les valeurs dépassent les limites.
    """
    if not title or len(title) > MAX_LESSON_TITLE_LENGTH:
        raise LessonEditValidationError(messages.LESSON_EDIT_INVALID_FORM_ERROR)
    if (
        not html_content.strip()
        or len(html_content.encode("utf-8")) > MAX_HTML_BYTES
    ):
        raise LessonEditValidationError(messages.LESSON_EDIT_INVALID_FORM_ERROR)
    if len(media_uploads) > MAX_MEDIA_FILES:
        raise LessonEditValidationError(messages.LESSON_EDIT_TOO_MANY_MEDIA_ERROR)
    logger.debug("Lesson edit fields accepted")


def _validate_media_names(
    uploads: list[LessonMediaUpload],
    assets: tuple[sqlite3.Row, ...] | list[sqlite3.Row],
) -> tuple[_ValidatedMedia, ...]:
    """Vérifie les fichiers reçus et leur nom face aux médias du cours.

    Args:
        uploads: Fichiers envoyés par le navigateur.
        assets: Médias déjà associés au cours.

    Returns:
        Médias validés, avec un nom de stockage aléatoire.

    Raises:
        LessonEditValidationError: Si un média est vide, invalide ou dupliqué.
    """
    existing_names = {asset["file_name"].casefold() for asset in assets}
    uploads_by_name = Counter(upload.name.casefold() for upload in uploads)
    candidates: list[_ValidatedMedia] = []
    for upload in uploads:
        extension = os.path.splitext(upload.name)[1].lower()
        media_format = MEDIA_FORMATS.get(extension)
        valid = (
            is_media_file_name(upload.name)
            and uploads_by_name[upload.name.casefold()] == 1
            and upload.name.casefold() not in existing_names
            and media_format is not None
            and 0 < len(upload.content) <= MAX_MEDIA_FILE_BYTES
        )
        if valid and media_format is not None:
            if (
                len(upload.content) <= media_format.max_bytes
                and media_format.matches_content(upload.content)
            ):
                candidates.append(
                    _ValidatedMedia(
                        upload,
                        media_format,
                        secrets.token_hex(STORED_NAME_BYTES) + extension,
                    )
                )
            else:
                raise LessonEditValidationError(
                    messages.LESSON_EDIT_INVALID_MEDIA_ERROR
                )
        else:
            raise LessonEditValidationError(
                messages.LESSON_EDIT_INVALID_MEDIA_ERROR
            )
    logger.debug("Lesson edit media validated: %d", len(candidates))
    return tuple(candidates)


def _sanitize_and_validate_references(
    html_content: str,
    assets: tuple[sqlite3.Row, ...] | list[sqlite3.Row],
    uploads: tuple[_ValidatedMedia, ...],
) -> str:
    """Assainit le fragment et refuse les médias absents ou de mauvais type.

    Args:
        html_content: Fragment HTML proposé.
        assets: Médias existants du cours.
        uploads: Nouveaux médias validés.

    Returns:
        HTML assaini qui conserve les noms d'origine des médias connus.

    Raises:
        LessonEditValidationError: Si une référence ne correspond pas à un
            média du bon type.
    """
    assets_by_name = {
        asset["file_name"]: asset["kind"] for asset in assets
    }
    assets_by_name.update(
        {
            upload.upload.name: upload.media_format.kind
            for upload in uploads
        }
    )
    invalid_references: list[str] = []

    def preserve_course_media(kind: str, file_name: str) -> str | None:
        """Conserve le nom d'un média existant et correctement typé."""
        if assets_by_name.get(file_name) == kind:
            media_name = file_name
        else:
            invalid_references.append(file_name)
            media_name = None
        logger.debug("Lesson media reference checked")
        return media_name

    safe_html = sanitize_lesson_html(html_content, preserve_course_media)
    if invalid_references:
        logger.warning("Lesson edit contains an unknown media reference")
        raise LessonEditValidationError(
            messages.LESSON_EDIT_UNKNOWN_MEDIA_ERROR
        )
    logger.debug("Lesson HTML sanitized for storage")
    return safe_html


def _store_lesson_update(
    connection: sqlite3.Connection,
    lesson_id: int,
    course_id: int,
    title: str,
    html_content: str,
    media: tuple[_ValidatedMedia, ...],
) -> int:
    """Écrit la leçon et déplace les nouveaux médias de façon cohérente.

    Les médias nouvellement déplacés sont supprimés si la transaction SQL
    échoue ; les noms existants ne sont jamais écrasés.

    Args:
        connection: Connexion SQLite ouverte.
        lesson_id: Leçon à modifier.
        course_id: Cours propriétaire de la leçon.
        title: Titre validé.
        html_content: HTML assaini.
        media: Médias validés à ajouter au cours.

    Returns:
        L'identifiant du cours modifié.

    Raises:
        LessonEditStorageError: Si la base ou le disque refuse l'écriture.
    """
    upload_folder = Path(current_app.config["UPLOAD_FOLDER"])
    staging_dir = (
        upload_folder / STAGING_DIRECTORY / secrets.token_hex(16)
    )
    moved_files: list[Path] = []
    try:
        _stage_media(staging_dir, media)
        with connection:
            connection.execute(
                load_query("lessons/update_lesson"),
                {
                    "id": lesson_id,
                    "title": title,
                    "html_content": html_content,
                },
            )
            _move_media(
                connection, staging_dir, course_id, media, moved_files
            )
    except (OSError, sqlite3.Error) as err:
        logger.error("Lesson update failed and was rolled back: %s", err)
        _remove_moved_files(moved_files)
        _remove_staging_directory(staging_dir)
        raise LessonEditStorageError from err
    _remove_staging_directory(staging_dir)
    logger.info("Lesson %d updated", lesson_id)
    return course_id


def _stage_media(
    staging_dir: Path, media: tuple[_ValidatedMedia, ...]
) -> None:
    """Écrit les médias validés dans un répertoire temporaire privé.

    Args:
        staging_dir: Répertoire temporaire inédit.
        media: Médias dont le nom de stockage a été généré.

    Raises:
        OSError: Si la préparation des fichiers échoue.
    """
    if media:
        staging_dir.mkdir(parents=True)
        for item in media:
            with (staging_dir / item.stored_name).open("xb") as file_handler:
                file_handler.write(item.upload.content)
    logger.debug("Lesson media staged: %d", len(media))


def _move_media(
    connection: sqlite3.Connection,
    staging_dir: Path,
    course_id: int,
    media: tuple[_ValidatedMedia, ...],
    moved_files: list[Path],
) -> None:
    """Ajoute les lignes de média puis déplace les fichiers au cours.

    Args:
        staging_dir: Répertoire temporaire.
        course_id: Cours auquel rattacher les nouveaux fichiers.
        media: Médias validés.
        moved_files: Liste des fichiers déplacés pour annulation éventuelle.

    Raises:
        OSError: Si un fichier ne peut pas être déplacé.
        sqlite3.Error: Si le média ne peut pas être enregistré.
    """
    course_folder = course_directory(
        current_app.config["UPLOAD_FOLDER"], course_id
    )
    for item in media:
        target = course_folder / item.stored_name
        if target.exists():
            logger.error("Generated lesson media name already exists")
            raise FileExistsError(target)
        else:
            connection.execute(
                load_query("assets/insert_course_asset"),
                {
                    "course_id": course_id,
                    "kind": item.media_format.kind,
                    "file_name": item.upload.name,
                    "stored_name": item.stored_name,
                    "mime_type": item.media_format.mime_type,
                    "size_bytes": len(item.upload.content),
                },
            )
            target.parent.mkdir(parents=True, exist_ok=True)
            os.rename(staging_dir / item.stored_name, target)
            moved_files.append(target)
    logger.debug("Lesson media moved: %d", len(moved_files))


def _remove_moved_files(files: list[Path]) -> None:
    """Supprime les fichiers déplacés lors d'une opération annulée."""
    for file_path in files:
        file_path.unlink(missing_ok=True)
    logger.debug("Rolled-back lesson media removed: %d", len(files))


def _remove_staging_directory(directory: Path) -> None:
    """Supprime le dossier temporaire de l'édition."""
    if directory.exists():
        shutil.rmtree(directory)
    logger.debug("Lesson edit staging directory cleaned")
