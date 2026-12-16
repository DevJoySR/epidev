"""Ouvre les connexions à la base de données SQLite et crée ses tables."""

import logging
import sqlite3
from contextlib import closing
from pathlib import Path

from common.data_query import load_query

logger = logging.getLogger(__name__)

# parents[0] = common/, parents[1] = src/, parents[2] = racine du dépôt
DEFAULT_DB_FILE = Path(__file__).resolve().parents[2] / "epidev.db"


def create_schema(db_file: Path = DEFAULT_DB_FILE) -> None:
    """Crée les tables de la base à partir du fichier de schéma.

    Lit `queries/schema/create_tables.sql` et l'exécute avec `executescript`
    sur la base `db_file`. Elle ajoute aussi les colonnes manquantes prévues
    par les migrations légères du socle, sans modifier les données existantes.

    Args:
        db_file: Chemin du fichier de la base de données SQLite.
            Par défaut epidev.db à la racine du dépôt.

    Returns:
        None

    Raises:
        sqlite3.Error: Si la base ne peut pas être ouverte ou si le schéma
            ne peut pas être exécuté.
        OSError: Si le fichier de schéma est introuvable ou illisible.
    """
    sql = load_query("schema/create_tables")
    # closing ferme la connexion à la sortie du bloc, même en cas d'erreur
    with closing(get_connection(db_file)) as connection:
        try:
            # executescript accepte plusieurs instructions, pas execute
            connection.executescript(sql)
            _ensure_ticket_archive_column(connection)
            _ensure_course_notification_column(connection)
            _ensure_certificate_score_column(connection)
        except sqlite3.Error as err:
            logger.error("Failed to apply the schema to %s: %s", db_file, err)
            raise
    logger.info("Database schema applied: %s", db_file)


def _ensure_ticket_archive_column(
    connection: sqlite3.Connection,
) -> None:
    """Ajoute la colonne d'archivage aux bases créées avant US27.

    La migration est relançable et conserve les tickets et leurs messages.

    Args:
        connection: Connexion de la base dont le schéma vient d'être créé.

    Returns:
        None

    Raises:
        sqlite3.Error: Si la colonne ne peut pas être ajoutée.
    """
    columns = {
        row["name"] for row in connection.execute("PRAGMA table_info(tickets)")
    }
    if "archived_at" not in columns:
        connection.execute("ALTER TABLE tickets ADD COLUMN archived_at TEXT")
        connection.commit()
        logger.debug("Ticket archive column added")
    else:
        logger.debug("Ticket archive column already exists")


def _ensure_course_notification_column(
    connection: sqlite3.Connection,
) -> None:
    """Ajoute l'identifiant du cours aux notifications de publication.

    La migration conserve les notifications existantes et crée un index
    unique pour empêcher les doublons d'un même cours et destinataire.

    Args:
        connection: Connexion de la base dont le schéma vient d'être créé.

    Returns:
        None

    Raises:
        sqlite3.Error: Si la colonne ou l'index ne peut pas être créé.
    """
    columns = {
        row["name"]
        for row in connection.execute("PRAGMA table_info(notifications)")
    }
    if "related_course_id" not in columns:
        connection.execute(
            "ALTER TABLE notifications ADD COLUMN related_course_id "
            "INTEGER REFERENCES courses(id)"
        )
        logger.debug("Course notification column added")
    else:
        logger.debug("Course notification column already exists")
    connection.execute(
        load_query("schema/create_unique_course_notification_index")
    )
    connection.commit()


def _ensure_certificate_score_column(
    connection: sqlite3.Connection,
) -> None:
    """Ajoute aux certificats le meilleur score au QCM final figé à la délivrance.

    La migration est relançable et conserve les certificats existants (leur
    score reste vide : la lecture du PDF utilise alors le meilleur score
    actuel).

    Args:
        connection: Connexion de la base dont le schéma vient d'être créé.

    Returns:
        None

    Raises:
        sqlite3.Error: Si la colonne ne peut pas être ajoutée.
    """
    columns = {
        row["name"]
        for row in connection.execute("PRAGMA table_info(certificates)")
    }
    if "final_score_percent" not in columns:
        connection.execute(load_query("schema/add_certificate_final_score_column"))
        connection.commit()
        logger.debug("Certificate final score column added")
    else:
        logger.debug("Certificate final score column already exists")


def get_connection(db_file: Path = DEFAULT_DB_FILE) -> sqlite3.Connection:
    """Ouvre une connexion à la base SQLite, prête à être utilisée.

    Le fichier de base est créé s'il n'existe pas, mais pas son dossier,
    qui doit déjà exister (le fichier est alors vide, sans aucune table).
    Les clés étrangères sont activées, car SQLite les désactive
    à chaque nouvelle connexion, et les lignes lues sont accessibles
    par nom de colonne.

    Args:
        db_file: Chemin du fichier de la base de données SQLite.
            Par défaut epidev.db à la racine du dépôt.

    Returns:
        La connexion ouverte. L'appelant doit la fermer (par exemple avec
        `contextlib.closing`).

    Raises:
        sqlite3.Error: Si la base ne peut pas être ouverte ou configurée.
    """
    try:
        connection = sqlite3.connect(db_file)
    except sqlite3.Error as err:
        logger.error("Failed to open database %s: %s", db_file, err)
        raise
    try:
        # permet de lire une colonne par son nom : row["email"]
        connection.row_factory = sqlite3.Row
        # SQLite désactive les clés étrangères à chaque nouvelle connexion
        connection.execute("PRAGMA foreign_keys = ON")
    except sqlite3.Error as err:
        connection.close()
        logger.error("Failed to configure database %s: %s", db_file, err)
        raise
    logger.debug("Database opened: %s", db_file)
    return connection
