"""Route des médias des cours (PNG, MP4), commune aux trois rôles."""

import logging
from http import HTTPStatus

from flask import abort, send_file
from werkzeug.wrappers import Response

from backend.security import UserLevel, get_current_user, role_required
from backend.services.course_media import find_media_for_user

logger = logging.getLogger(__name__)

# Un média n'est jamais interprété comme une page : type imposé, aucun
# script ni contenu actif, même ouvert directement dans un onglet.
MEDIA_SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; sandbox",
    "Cache-Control": "private, no-cache",
}


@role_required(UserLevel.STUDENT, UserLevel.TEACHER, UserLevel.ADMIN)
def serve_course_media(stored_name: str) -> Response:
    """Envoie un média de cours, si l'utilisateur a le droit de le voir.

    Le droit dépend du niveau relu en base (`find_media_for_user`), et un
    média inaccessible répond 404, comme un média inexistant, pour ne pas
    révéler qu'il existe. La lecture par plages (`Range`) est acceptée,
    pour avancer dans une vidéo.

    Args:
        stored_name: Nom du média sur le disque, venu de l'adresse.

    Returns:
        Le contenu du média, avec son type enregistré.

    Raises:
        werkzeug.exceptions.NotFound: Si le média n'existe pas ou n'est pas
            accessible à l'utilisateur.
        sqlite3.Error: Si la base ne peut pas être lue.
    """
    user = get_current_user()
    media_file = find_media_for_user(stored_name, user["id"], user["level"])
    if media_file is None:
        logger.info("Course media refused with 404")
        abort(HTTPStatus.NOT_FOUND)
    else:
        response = send_file(
            media_file.path, mimetype=media_file.mime_type, conditional=True
        )
        response.headers.update(MEDIA_SECURITY_HEADERS)
        logger.info("Course media sent")
    return response


ROUTES = (
    (
        "/medias/cours/<stored_name>",
        "course_media",
        serve_course_media,
        ["GET"],
    ),
)
