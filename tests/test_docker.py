"""Vérifie la cohérence de `Dockerfile`, `compose.yaml` et `.dockerignore`."""
import posixpath
import re
import shutil
import subprocess
from pathlib import Path, PurePosixPath

import pytest

from backend import (
    DATABASE_PATH_VARIABLE,
    SESSION_COOKIE_SECURE_SETTING,
    TRUSTED_PROXY_COUNT_SETTING,
    UPLOADS_PATH_VARIABLE,
)
from backend.services.login_throttle import DEFAULT_SETTINGS

# parents[0] = tests/, parents[1] = la racine du dépôt
ROOT_DIR = Path(__file__).resolve().parents[1]
COMPOSE_TEXT = (ROOT_DIR / "compose.yaml").read_text(encoding="utf-8")
DOCKERFILE_TEXT = (ROOT_DIR / "Dockerfile").read_text(encoding="utf-8")
GITIGNORE_TEXT = (ROOT_DIR / ".gitignore").read_text(encoding="utf-8")
GITIGNORE_LINES = [
    line.strip()
    for line in GITIGNORE_TEXT.splitlines()
    if line.strip() and not line.startswith("#")
]
DOCKERIGNORE_TEXT = (ROOT_DIR / ".dockerignore").read_text(encoding="utf-8")
DOCKERIGNORE_LINES = [
    line.strip()
    for line in DOCKERIGNORE_TEXT.splitlines()
    if line.strip() and not line.startswith("#")
]
VOLUME_PATTERN = re.compile(r"^\s*-\s+(\./[^:\s]+):(/[^:\s]+)\s*$", re.M)
COPY_PATTERN = re.compile(r"^COPY\s+(\S+)\s+\S+\s*$", re.M)
# Ce que l'image ne doit jamais recevoir, ou ce qui ralentit le build.
EXCLUDED_PATHS = [
    ".env",
    ".env.local",
    ".git/config",
    ".venv/bin/python",
    "data/epidev.db",
    "epidev.db",
    "logs/epidev.log",
    "uploads/cours/video.mp4",
    "src/backend/__pycache__/cli.cpython-312.pyc",
    "tests/backend/test_cli.py",
    "docs/documentation-technique.md",
    "README.md",
    "epidev-flow.drawio",
    # contrôles de CI et dépendances de test : jamais dans l'image
    ".github/workflows/ci.yml",
    "scripts/security-checks.sh",
    "requirements-dev.txt",
    "requirements-ci.txt",
]
# Ce que le Dockerfile copie et dont l'application a besoin pour démarrer.
INCLUDED_PATHS = [
    "requirements.txt",
    "src/wsgi.py",
    "src/backend/__init__.py",
    "src/backend/routes/auth.py",
    "src/common/database.py",
    "src/frontend/templates/base.html",
    "src/frontend/static/css/login.css",
    # Basecoat copié tel quel : le .dockerignore exclut **/*.md, d'où la licence en .txt
    "src/frontend/static/vendor/basecoat/1.4.6/basecoat.cdn.min.css",
    "src/frontend/static/vendor/basecoat/1.4.6/LICENSE.txt",
    "queries/schema/create_tables.sql",
    "queries/users/get_user_by_id.sql",
]


def dockerignore_regex(pattern: str) -> re.Pattern:
    # même traduction que Docker : * ne franchit pas un dossier, ** le franchit
    regex = ""
    position = 0
    while position < len(pattern):
        if pattern.startswith("**/", position):
            regex += "(?:.*/)?"
            position += 3
        elif pattern.startswith("**", position):
            regex += ".*"
            position += 2
        elif pattern[position] == "*":
            regex += "[^/]*"
            position += 1
        elif pattern[position] == "?":
            regex += "[^/]"
            position += 1
        else:
            regex += re.escape(pattern[position])
            position += 1
    return re.compile(f"^{regex}$")


def is_excluded(path: str) -> bool:
    # Un motif qui vise un dossier exclut aussi tout son contenu ; la
    # dernière règle qui correspond l'emporte (« ! » la réintègre).
    excluded = False
    for line in DOCKERIGNORE_LINES:
        negated = line.startswith("!")
        pattern = posixpath.normpath(line.lstrip("!")).lstrip("/")
        regex = dockerignore_regex(pattern)
        parents = [
            str(parent)
            for parent in [PurePosixPath(path), *PurePosixPath(path).parents]
            if str(parent) != "."
        ]
        if any(regex.match(candidate) for candidate in parents):
            excluded = not negated
    return excluded


def compose_database_path() -> PurePosixPath:
    match = re.search(
        rf"^\s*{DATABASE_PATH_VARIABLE}:\s*(/\S+)\s*$", COMPOSE_TEXT, re.M
    )
    assert match, f"{DATABASE_PATH_VARIABLE} est absente de compose.yaml"
    return PurePosixPath(match.group(1))


def compose_volumes() -> list[tuple[str, PurePosixPath]]:
    return [
        (host, PurePosixPath(container))
        for host, container in VOLUME_PATTERN.findall(COMPOSE_TEXT)
    ]


def test_compose_sets_the_variable_that_the_application_reads():
    # une variable que le code ne lit pas serait sans effet
    assert compose_database_path().name == "epidev.db"


def test_compose_database_is_inside_a_mounted_volume():
    # hors d'un volume, la base est perdue à chaque recréation du conteneur
    database_path = compose_database_path()
    mounted_folders = [container for _, container in compose_volumes()]
    assert mounted_folders
    assert any(folder in database_path.parents for folder in mounted_folders)


def test_compose_keeps_the_course_media_inside_a_mounted_volume():
    # hors d'un volume, les médias importés seraient perdus à chaque
    # recréation du conteneur, alors que la base les cite encore
    match = re.search(
        rf"^\s*{UPLOADS_PATH_VARIABLE}:\s*(/\S+)\s*$", COMPOSE_TEXT, re.M
    )
    assert match, f"{UPLOADS_PATH_VARIABLE} est absente de compose.yaml"
    uploads_path = PurePosixPath(match.group(1))
    mounted_folders = [container for _, container in compose_volumes()]
    assert any(
        uploads_path.is_relative_to(folder) for folder in mounted_folders
    )


def test_compose_mounts_a_folder_and_not_a_file():
    # un fichier absent de la machine serait créé comme un dossier par Docker
    volumes = compose_volumes()
    assert volumes
    for host, container in volumes:
        assert PurePosixPath(host).suffix == "", host
        assert container.suffix == "", container


def test_mounted_host_folders_only_keep_their_gitkeep_in_git():
    # le dossier doit exister dès le clone : sinon, sous Linux, Docker le crée
    # avec root comme propriétaire et la base devient impossible à supprimer
    for host, _ in compose_volumes():
        folder = PurePosixPath(host).name
        assert f"{folder}/*" in GITIGNORE_LINES, folder
        assert f"!{folder}/.gitkeep" in GITIGNORE_LINES, folder
        assert (ROOT_DIR / folder / ".gitkeep").is_file(), folder


def git_ignores(path: str) -> bool:
    result = subprocess.run(
        ["git", "-C", str(ROOT_DIR), "check-ignore", "-q", path],
        capture_output=True,
    )
    # 0 : ignoré, 1 : non ignoré, autre : git n'a pas pu répondre
    assert result.returncode in (0, 1), result.stderr
    return result.returncode == 0


@pytest.mark.skipif(shutil.which("git") is None, reason="git absent")
@pytest.mark.skipif(
    not (ROOT_DIR / ".git").exists(), reason="pas un dépôt git"
)
def test_git_ignores_the_databases_but_not_the_gitkeep():
    for host, _ in compose_volumes():
        folder = PurePosixPath(host).name
        assert not git_ignores(f"{folder}/.gitkeep")
        for database_file in (
            "epidev.db",
            "epidev.db-wal",
            "epidev.db-shm",
            "epidev.db-journal",
            "sauvegarde.sqlite3",
        ):
            assert git_ignores(f"{folder}/{database_file}"), database_file
    assert git_ignores("epidev.db")


def test_compose_reads_the_secret_key_from_the_environment():
    assert re.search(
        r"^\s*SECRET_KEY:\s*\"?\$\{SECRET_KEY[:}]", COMPOSE_TEXT, re.M
    )
    # une clé écrite en clair dans le fichier serait versionnée
    assert not re.search(
        r"^\s*SECRET_KEY:\s*\"?[^$\"\s]", COMPOSE_TEXT, re.M
    )


def test_compose_refuses_to_start_without_a_secret_key():
    # sans « :? », Compose lance un conteneur qui s'arrête aussitôt sur une
    # trace Python, après avoir seulement affiché un avertissement
    match = re.search(r"^\s*SECRET_KEY:\s*(.+)$", COMPOSE_TEXT, re.M)
    assert match
    value = match.group(1).strip()
    assert re.search(r"\$\{SECRET_KEY:\?[^}]+\}", value), value
    # un « : » dans un texte YAML non quoté ne se lit pas (erreur de syntaxe)
    assert value.startswith('"') and value.endswith('"'), value


def test_compose_publishes_the_port_on_localhost_only():
    match = re.search(r'^\s*-\s+"([^"]+):5000"', COMPOSE_TEXT, re.M)
    assert match, "le port 5000 du conteneur n'est pas publié"
    assert match.group(1).startswith("127.0.0.1:")


def test_compose_host_port_can_be_changed_from_the_env_file():
    # port 5000 déjà pris (AirPlay sous macOS, autre projet) : réglable
    assert re.search(r"\$\{EPIDEV_PORT:-5000\}:5000", COMPOSE_TEXT)


def test_compose_does_not_fix_the_container_name():
    # un nom fixe fait échouer le lancement dès qu'un autre dossier ou un
    # ancien conteneur porte déjà ce nom (« container name already in use »)
    assert "container_name" not in COMPOSE_TEXT


def test_variables_read_by_compose_are_described_in_the_env_example():
    env_example = (ROOT_DIR / ".env.example").read_text(encoding="utf-8")
    variables = set(re.findall(r"\$\{(\w+)", COMPOSE_TEXT))
    assert variables
    for variable in variables:
        assert re.search(rf"^{variable}=", env_example, re.M), variable


@pytest.mark.parametrize("folder", ["src/", "queries/"])
def test_dockerfile_copies_what_the_application_reads(folder):
    assert re.search(rf"^COPY\s+{folder}\s", DOCKERFILE_TEXT, re.M)


def test_dockerfile_does_not_copy_local_secrets_or_data():
    for forbidden in (".env", "epidev.db", "logs"):
        assert not re.search(
            rf"^(COPY|ADD)\s+.*{re.escape(forbidden)}", DOCKERFILE_TEXT, re.M
        )


@pytest.mark.parametrize("path", EXCLUDED_PATHS)
def test_dockerignore_keeps_secrets_data_and_caches_out_of_the_context(path):
    assert is_excluded(path), path


@pytest.mark.parametrize("path", INCLUDED_PATHS)
def test_dockerignore_keeps_what_the_dockerfile_copies(path):
    assert not is_excluded(path), path


def test_dockerignore_does_not_exclude_any_copied_source():
    # une source de COPY exclue ferait échouer le build : « not found »
    sources = COPY_PATTERN.findall(DOCKERFILE_TEXT)
    assert sources
    for source in sources:
        assert not is_excluded(source.rstrip("/")), source


def test_dockerignore_matcher_follows_the_docker_rules():
    # garde-fou du moteur ci-dessus : « * » reste dans le dossier, « ** » non
    assert dockerignore_regex("*.md").match("README.md")
    assert not dockerignore_regex("*.md").match("docs/guide.md")
    assert dockerignore_regex("**/*.pyc").match("src/backend/a.pyc")
    assert dockerignore_regex("**/*.pyc").match("a.pyc")
    assert not dockerignore_regex("__pycache__").match("src/__pycache__")


def test_compose_passes_every_login_throttle_and_cookie_setting_to_the_application():
    # Compose ne transmet au conteneur que les variables listées : sans ces
    # lignes, les réglages du .env seraient sans effet en Docker
    for variable in [
        *DEFAULT_SETTINGS, TRUSTED_PROXY_COUNT_SETTING, SESSION_COOKIE_SECURE_SETTING
    ]:
        assert re.search(
            rf'^\s*{variable}:\s*"\$\{{{variable}:-\}}"\s*$', COMPOSE_TEXT, re.M
        ), variable


def test_dockerfile_installs_only_the_runtime_requirements():
    # pytest ne doit pas partir dans l'image (outil de test, et ses propres
    # alertes de sécurité) : il vit dans requirements-dev.txt
    runtime_requirements = (ROOT_DIR / "requirements.txt").read_text(
        encoding="utf-8"
    )
    development_requirements = (ROOT_DIR / "requirements-dev.txt").read_text(
        encoding="utf-8"
    )
    assert re.search(r"^COPY\s+requirements\.txt\s", DOCKERFILE_TEXT, re.M)
    assert not re.search(
        r"^(COPY|ADD|RUN)\b.*requirements-(dev|ci)", DOCKERFILE_TEXT, re.M
    )
    assert not re.search(r"^\s*pytest", runtime_requirements, re.M)
    assert re.search(r"^-r requirements\.txt\s*$", development_requirements, re.M)
    assert re.search(r"^pytest[>=<~]", development_requirements, re.M)


def test_dockerfile_does_not_run_the_application_as_root():
    users = re.findall(r"^USER\s+(\S+)", DOCKERFILE_TEXT, re.M)
    assert users, "aucun USER : le processus tournerait en root"
    assert users[-1] not in ("root", "0")


def test_dockerfile_gives_the_application_user_a_writable_log_folder():
    # le dossier du journal est créé à l'exécution dans /app, qui appartient
    # à root : sans ce chown, le démarrage échouerait pour un autre compte
    assert re.search(r"mkdir\s+/app/logs", DOCKERFILE_TEXT)
    assert re.search(r"chown\s+\S+\s+/app/logs", DOCKERFILE_TEXT)


def test_dockerfile_declares_a_healthcheck_on_a_public_page():
    healthcheck = re.search(r"^HEALTHCHECK\b.*\n.*$", DOCKERFILE_TEXT, re.M)
    assert healthcheck
    assert "/login" in healthcheck.group(0)


def test_compose_drops_the_privileges_of_the_container():
    assert re.search(r"^\s*cap_drop:\s*\n\s*-\s+ALL\s*$", COMPOSE_TEXT, re.M)
    assert re.search(r"^\s*-\s+no-new-privileges:true\s*$", COMPOSE_TEXT, re.M)


def test_dockerfile_applies_the_debian_security_updates():
    # l'image de base peut avoir quelques jours de retard sur les correctifs
    # de libc ou d'openssl : le build les applique et vide le cache d'apt
    assert re.search(r"apt-get\s+upgrade", DOCKERFILE_TEXT)
    assert "rm -rf /var/lib/apt/lists/*" in DOCKERFILE_TEXT
