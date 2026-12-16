FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app/src

# Correctifs de sécurité Debian publiés depuis la construction de l'image de
# base : sans eux, le contrôle de l'image (CI) signale des failles de libc ou
# d'openssl déjà corrigées.
RUN apt-get update \
    && apt-get upgrade --yes --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

# Dépendances d'exécution seulement : les outils de test (requirements-dev.txt)
# ne partent pas dans l'image.
COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

COPY src/ ./src/
COPY queries/ ./queries/

# L'application ne tourne pas en root. L'UID 1000 est celui du premier
# utilisateur d'une machine Linux ou WSL : il peut écrire dans ./data, monté
# par compose.yaml. Si ./data appartient à un autre compte, le lui donner
# (voir le README). logs/ est créé ici pour que ce compte puisse y écrire.
RUN groupadd --gid 1000 epidev \
    && useradd --uid 1000 --gid 1000 --no-create-home --shell /usr/sbin/nologin epidev \
    && mkdir /app/logs \
    && chown epidev:epidev /app/logs

# numérique : un orchestrateur peut ainsi vérifier que l'utilisateur n'est pas root
USER 1000:1000

EXPOSE 5000

# /login est publique et ne lit pas la base : elle répond 200 si le serveur
# fonctionne.
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/login', timeout=3)"]

CMD ["flask", "--app", "src/wsgi", "run", "--host=0.0.0.0", "--port=5000"]
