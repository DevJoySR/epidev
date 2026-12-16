"""Point d'entrée WSGI : expose l'objet `app`."""

from backend import create_app
from common.logger import setup_logging

# avant create_app, pour que ses messages soient bien journalisés
setup_logging()
app = create_app()
