"""Vérifie la cohérence du workflow de CI, de son script et de leurs outils."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

# parents[0] = tests/, parents[1] = la racine du dépôt
ROOT_DIR = Path(__file__).resolve().parents[1]
WORKFLOW_TEXT = (ROOT_DIR / ".github" / "workflows" / "ci.yml").read_text(
    encoding="utf-8"
)
SCRIPT_PATH = ROOT_DIR / "scripts" / "security-checks.sh"
SCRIPT_TEXT = SCRIPT_PATH.read_text(encoding="utf-8")
CI_REQUIREMENTS_TEXT = (ROOT_DIR / "requirements-ci.txt").read_text(
    encoding="utf-8"
)
CHECKS = ("tests", "dependencies", "secrets", "sast", "docker")
USAGE_ERROR_CODE = 64


def test_every_check_has_a_job_that_runs_the_script():
    for check in CHECKS:
        assert re.search(
            rf"^\s*-\s+run:\s+bash scripts/security-checks\.sh {check}\s*$",
            WORKFLOW_TEXT,
            re.M,
        ), check


def test_every_action_is_pinned_to_a_commit():
    # un tag mobile (v4) peut être déplacé vers un autre code
    actions = re.findall(r"^\s*-\s+uses:\s+(\S+)", WORKFLOW_TEXT, re.M)
    assert actions
    for action in actions:
        assert re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", action), action


def test_workflow_only_reads_the_repository_and_runs_on_pull_requests():
    assert re.search(r"^permissions:\s*\n\s+contents:\s+read\s*$", WORKFLOW_TEXT, re.M)
    assert re.search(r"^on:\s*\n\s+pull_request:", WORKFLOW_TEXT, re.M)
    assert "persist-credentials: false" in WORKFLOW_TEXT


def test_workflow_also_runs_every_week_for_newly_published_flaws():
    assert re.search(r"^\s+- cron:", WORKFLOW_TEXT, re.M)


def test_workflow_tests_the_minimum_python_version_and_the_image_one():
    match = re.search(r"python-version:\s*\[([^\]]+)\]", WORKFLOW_TEXT)
    assert match
    assert '"3.10"' in match.group(1)
    assert '"3.12"' in match.group(1)
    assert "FROM python:3.12" in (ROOT_DIR / "Dockerfile").read_text(
        encoding="utf-8"
    )


def test_ci_tools_are_pinned_and_kept_out_of_the_application_requirements():
    for tool in ("pip-audit", "bandit"):
        assert re.search(rf"^{tool}==\d+\.\d+", CI_REQUIREMENTS_TEXT, re.M), tool
        for name in ("requirements.txt", "requirements-dev.txt"):
            assert tool not in (ROOT_DIR / name).read_text(encoding="utf-8")


def test_script_fails_on_the_first_problem_of_each_check():
    assert "set -euo pipefail" in SCRIPT_TEXT
    # bandit : gravité moyenne et plus ; trivy : sortie non nulle
    assert re.search(r"bandit -r src -ll", SCRIPT_TEXT)
    assert SCRIPT_TEXT.count("--exit-code 1") >= 3
    assert "pip_audit --strict" in SCRIPT_TEXT


def test_script_runs_each_check_of_all_in_its_own_process():
    # dans un « if », bash ignore set -e : un échec au milieu d'un contrôle
    # passerait inaperçu s'il tournait dans la même instance
    assert '"${BASH_SOURCE[0]}" "$check"' in SCRIPT_TEXT


@pytest.mark.skipif(shutil.which("bash") is None, reason="bash absent")
def test_script_is_valid_bash_and_refuses_an_unknown_check():
    syntax = subprocess.run(
        ["bash", "-n", str(SCRIPT_PATH)], capture_output=True, text=True
    )
    unknown = subprocess.run(
        ["bash", str(SCRIPT_PATH), "inconnu"], capture_output=True, text=True
    )

    assert syntax.returncode == 0, syntax.stderr
    assert unknown.returncode == USAGE_ERROR_CODE
    assert "Usage" in unknown.stderr
