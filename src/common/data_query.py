"""Charge les requêtes SQL du dossier queries/"""

import logging
import re
from pathlib import Path

logger = logging.getLogger(__name__)

# parents[0] = common/, parents[1] = src/, parents[2] = racine du dépôt
QUERIES_DIR = Path(__file__).resolve().parents[2] / "queries"
# minuscules, chiffres et _ ; sous-dossiers séparés par /
QUERY_NAME_PATTERN = r"[a-z0-9_]+(?:/[a-z0-9_]+)*"


def load_query(name: str, queries_dir: Path = QUERIES_DIR) -> str:
    """Lit un fichier `.sql` du dossier des requêtes et retourne son contenu.

    Le nom est validé avant la lecture pour empêcher de sortir du dossier
    des requêtes. Le texte est lu en UTF-8.

    Args:
        name: Nom de la requête sans extension, par exemple
            "users/get_user_with_password_hash_by_email".
        queries_dir: Dossier racine des fichiers `.sql`.

    Returns:
        Le texte SQL de la requête, sans espaces en début ni en fin.

    Raises:
        ValueError: Si le nom de la requête est invalide.
        OSError: Si le fichier est introuvable ou illisible.
    """
    if re.fullmatch(QUERY_NAME_PATTERN, name):
        queries_path = queries_dir / f"{name}.sql"
    else:
        logger.error("Invalid query name: %r", name)
        raise ValueError(f"Invalid query name: {name!r}")
    try:
        query_text = queries_path.read_text(encoding="utf-8")
    except OSError as err:
        logger.error("Failed to read query file: %r %s", queries_path, err)
        raise
    logger.debug("Query loaded: %s", name)
    return query_text.strip()
