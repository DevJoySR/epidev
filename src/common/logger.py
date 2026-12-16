"""Configure les logs du LMS avec le module standard logging"""

import logging
import os
import sys
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
from typing import IO

# parents[0] = common/, parents[1] = src/, parents[2] = racine du dépôt
DEFAULT_LOG_FILE = Path(__file__).resolve().parents[2] / "logs" / "epidev.log"
logger = logging.getLogger(__name__)

# Le journal peut citer des adresses IP et des identifiants : seul le
# propriétaire lit le fichier et le dossier qu'on crée pour lui.
LOG_FILE_MODE = 0o600
LOG_FOLDER_MODE = 0o700
# Le journal d'accès du serveur de développement écrit l'adresse IP et la
# query string de chaque requête (recherches d'e-mails ou de noms) : ses lignes
# sont écartées, comme le veut la règle « aucune donnée personnelle dans les
# logs ». Une ligne d'accès suit le format commun « adresse - - [date] ... » ;
# le bandeau de démarrage et les avertissements du serveur restent écrits.
ACCESS_LOGGER_NAME = "werkzeug"
ACCESS_LINE_MARKER = " - - ["


class AccessLineFilter(logging.Filter):
    """Écarte les lignes d'accès (adresse IP et adresse demandée) du serveur."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Dit si l'enregistrement peut être écrit.

        Args:
            record: Enregistrement du logger du serveur.

        Returns:
            False pour une ligne d'accès, True pour tout autre message.
        """
        is_access_line = ACCESS_LINE_MARKER in str(record.msg)
        logger.debug("Server log record kept: %s", not is_access_line)
        return not is_access_line


class PrivateTimedRotatingFileHandler(TimedRotatingFileHandler):
    """Fichier de journal à rotation, lisible par son propriétaire seul."""

    def _open(self) -> IO[str]:
        """Ouvre le fichier de journal et le réserve à son propriétaire.

        Appelée à la création du handler et à chaque rotation : chaque
        nouveau fichier reçoit les droits `LOG_FILE_MODE`, quel que soit
        l'`umask` du processus.

        Returns:
            Le flux ouvert en ajout.

        Raises:
            OSError: Si le fichier ne peut pas être ouvert ou protégé.
        """
        stream = super()._open()
        try:
            os.chmod(self.baseFilename, LOG_FILE_MODE)
        except OSError as err:
            logger.error("Log file permissions not set: %s", err)
            stream.close()
            raise
        logger.debug("Log file opened with owner-only permissions")
        return stream


def setup_logging(
    log_file: Path = DEFAULT_LOG_FILE,
    level: int = logging.INFO,
) -> None:
    """Configure les logs : console et fichier à rotation quotidienne.

    À appeler une seule fois, au démarrage de l'application ; un nouvel appel
    remplace la configuration précédente. Le fichier est créé à l'emplacement
    log_file (dossier parent créé s'il n'existe pas) et change chaque jour à
    minuit.

    Args:
        log_file: Chemin du fichier de log (par défaut logs/epidev.log)
        level: Niveau minimal des messages écrits, par exemple `logging.INFO`.

    Returns:
        None

    Raises:
        OSError: Si le dossier ou le fichier de log ne peut pas être créé.
    """
    try:
        # crée logs/ s'il manque, sans erreur s'il existe déjà
        log_file.parent.mkdir(
            mode=LOG_FOLDER_MODE, parents=True, exist_ok=True
        )
        # nouveau fichier chaque nuit, 30 anciens fichiers conservés
        file_handler = PrivateTimedRotatingFileHandler(
            log_file, when="midnight", backupCount=30, encoding="utf-8"
        )
    except OSError as err:
        logger.error("Invalid log file (%s) : %s", log_file, err)
        raise
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[logging.StreamHandler(sys.stdout), file_handler],
        # remplace la configuration précédente au lieu de l'ignorer
        force=True,
    )
    _drop_access_lines()
    logger.info("Logs configured (level %s)", logging.getLevelName(level))


def _drop_access_lines() -> None:
    """Branche `AccessLineFilter` sur le logger du serveur, une seule fois.

    Returns:
        None
    """
    access_logger = logging.getLogger(ACCESS_LOGGER_NAME)
    already_filtered = any(
        isinstance(log_filter, AccessLineFilter)
        for log_filter in access_logger.filters
    )
    if already_filtered:
        logger.debug("Access lines already dropped")
    else:
        access_logger.addFilter(AccessLineFilter())
        logger.debug("Access lines dropped from the server log")
