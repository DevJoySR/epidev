#!/usr/bin/env bash
# Contrôles de sécurité d'EpiDev : les mêmes commandes en local et en CI.
#
# Usage : scripts/security-checks.sh <contrôle>
#   tests         suite pytest (avec couverture)
#   dependencies  failles connues des dépendances (pip-audit)
#   secrets       secrets écrits dans les fichiers (trivy)
#   sast          analyse statique du code Python (bandit)
#   docker        Dockerfile, construction de l'image, failles de l'image
#                 (trivy) et démarrage du conteneur
#   all           tous les contrôles, même si l'un échoue ; échoue si l'un a échoué
#
# Chaque contrôle sort avec un code non nul dès qu'il trouve un problème.
# Outils (hors application, jamais dans requirements.txt ni dans l'image) :
# pip-audit et bandit (pip install -r requirements-ci.txt), trivy et docker.
# Variables : PYTHON (python3), TRIVY (trivy), IMAGE_TAG (epidev:ci).

set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

PYTHON="${PYTHON:-python3}"
TRIVY="${TRIVY:-trivy}"
IMAGE_TAG="${IMAGE_TAG:-epidev:ci}"
# Dossiers et fichiers locaux, non versionnés : jamais dans un dépôt cloné.
LOCAL_ONLY_DIRS=(.venv venv node_modules logs data uploads)
LOCAL_ONLY_FILES=(.env)
SMOKE_CONTAINER="epidev-ci-smoke-$$"
SMOKE_TIMEOUT_SECONDS=90

require_tool() {
  local tool="$1" hint="$2"
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "Outil manquant : $tool ($hint)" >&2
    exit 2
  fi
}

require_python_module() {
  local module="$1"
  if ! "$PYTHON" -c "import $module" >/dev/null 2>&1; then
    echo "Module Python manquant : $module (pip install -r requirements-ci.txt)" >&2
    exit 2
  fi
}

skip_arguments() {
  local entry
  for entry in "${LOCAL_ONLY_DIRS[@]}"; do printf '%s\n' "--skip-dirs" "$entry"; done
  for entry in "${LOCAL_ONLY_FILES[@]}"; do printf '%s\n' "--skip-files" "$entry"; done
}

check_tests() {
  "$PYTHON" -m pytest --cov=src --cov-report=term-missing:skip-covered -q
}

check_dependencies() {
  require_python_module pip_audit
  # résout requirements-dev.txt (donc requirements.txt) comme le ferait un
  # `pip install` neuf ; échoue au moindre défaut connu ou si une dépendance
  # ne peut pas être auditée
  "$PYTHON" -m pip_audit --strict -r requirements-dev.txt
}

check_secrets() {
  require_tool "$TRIVY" "https://trivy.dev"
  local skips
  mapfile -t skips < <(skip_arguments)
  "$TRIVY" fs --scanners secret --exit-code 1 --no-progress "${skips[@]}" .
}

check_sast() {
  require_python_module bandit
  # -ll : échoue à partir de la gravité moyenne ; les 20 alertes B105 de
  # gravité faible (noms de constantes et textes contenant « password » ou
  # « token ») sont des faux positifs documentés (docs/documentation-technique.md)
  "$PYTHON" -m bandit -r src -ll -q
}

remove_smoke_container() {
  docker rm --force "$SMOKE_CONTAINER" >/dev/null 2>&1 || true
}

check_docker() {
  require_tool docker "https://docs.docker.com/engine/install/"
  require_tool "$TRIVY" "https://trivy.dev"
  local skips
  mapfile -t skips < <(skip_arguments)
  # Dockerfile : utilisateur non root, HEALTHCHECK…
  "$TRIVY" config --exit-code 1 --severity MEDIUM,HIGH,CRITICAL "${skips[@]}" .
  docker build --pull --tag "$IMAGE_TAG" .
  # failles déjà corrigées par Debian ou PyPI (les autres n'ont pas de correctif)
  "$TRIVY" image --exit-code 1 --severity HIGH,CRITICAL --ignore-unfixed \
    --scanners vuln,secret --no-progress "$IMAGE_TAG"
  smoke_test_image
}

smoke_test_image() {
  local user health waited=0
  user="$(docker image inspect --format '{{.Config.User}}' "$IMAGE_TAG")"
  if [ -z "$user" ] || [ "$user" = "root" ] || [ "$user" = "0" ]; then
    echo "L'image tourne en root." >&2
    return 1
  fi
  trap remove_smoke_container EXIT
  docker run --detach --name "$SMOKE_CONTAINER" --cap-drop ALL \
    --security-opt no-new-privileges:true \
    --env SECRET_KEY="$("$PYTHON" -c 'import secrets; print(secrets.token_hex(32))')" \
    "$IMAGE_TAG" >/dev/null
  while [ "$waited" -lt "$SMOKE_TIMEOUT_SECONDS" ]; do
    health="$(docker inspect --format '{{.State.Health.Status}}' "$SMOKE_CONTAINER")"
    if [ "$health" = "healthy" ]; then
      echo "Conteneur démarré, utilisateur $user, état healthy."
      return 0
    fi
    sleep 3
    waited=$((waited + 3))
  done
  echo "Le conteneur n'est pas healthy après ${SMOKE_TIMEOUT_SECONDS} s (état : $health)." >&2
  docker logs "$SMOKE_CONTAINER" >&2 || true
  return 1
}

run_all() {
  local failed=() check
  for check in tests dependencies secrets sast docker; do
    echo "=== $check ==="
    # un processus par contrôle : dans un « if », bash ignorerait set -e et
    # un échec au milieu d'un contrôle pourrait passer inaperçu
    if ! "${BASH_SOURCE[0]}" "$check"; then
      failed+=("$check")
    fi
  done
  if [ "${#failed[@]}" -gt 0 ]; then
    echo "Contrôles en échec : ${failed[*]}" >&2
    return 1
  fi
  echo "Tous les contrôles ont réussi."
}

case "${1:-}" in
  tests|dependencies|secrets|sast|docker) "check_$1" ;;
  all) run_all ;;
  *)
    echo "Usage : $0 <tests|dependencies|secrets|sast|docker|all>" >&2
    exit 64
    ;;
esac
