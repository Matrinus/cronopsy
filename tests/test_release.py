"""Z8 release tests: the 6 table cases from docs/zadania.md.

Every case is checked against the real files in the repository root —
Dockerfile, CHANGELOG.md, the release workflow, the declared versions and
the README. Nothing is invented and no build is executed.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from cronopsy import __version__

ROOT = Path(__file__).resolve().parents[1]
DOCKERFILE = ROOT / "Dockerfile"
CHANGELOG = ROOT / "CHANGELOG.md"
WORKFLOW = ROOT / ".github" / "workflows" / "release.yml"
README = ROOT / "README.md"
EXPECTED_VERSION = "0.1.0"
DOCKER_COMMANDS = (
    "docker build -t cronopsy .",
    'docker run --rm -v "$PWD":/w cronopsy scan --file /w/crontab',
    "docker run --rm -v /etc/cron.d:/etc/cron.d:ro cronopsy scan --system",
)


def test_dockerfile_contract() -> None:
    """Case 1: alpine base, entrypoint, copied src, install without dev extras."""
    text = DOCKERFILE.read_text(encoding="utf-8")
    assert "FROM python:3.12-alpine" in text
    assert 'ENTRYPOINT ["cronopsy"]' in text
    assert "COPY src /w/src" in text
    assert "pip install --no-cache-dir ." in text
    assert "[dev]" not in text


def test_changelog_has_release_entry() -> None:
    """Case 2: the ``[0.1.0] - 2026-12-16`` entry exists."""
    text = CHANGELOG.read_text(encoding="utf-8")
    assert "## [0.1.0] - 2026-12-16" in text


def test_release_workflow_contract() -> None:
    """Case 3: build/twine/upload/release, OIDC publish, write token for the release."""
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "python -m build" in text
    assert "twine check dist/*" in text
    assert "actions/upload-artifact@v4" in text
    assert "softprops/action-gh-release@v2" in text
    assert "body_path" in text
    assert "needs: build" in text
    assert "environment: pypi" in text
    assert "id-token: write" in text
    assert "actions/download-artifact@v4" in text
    assert "pypa/gh-action-pypi-publish@release/v1" in text
    assert text.count("contents: write") == 1
    assert "password" not in text.lower()


def test_versions_are_consistent() -> None:
    """Case 4: pyproject.toml version == cronopsy.__version__ == 0.1.0."""
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["version"] == EXPECTED_VERSION
    assert __version__ == EXPECTED_VERSION


def test_readme_docker_section() -> None:
    """Case 5: the README has a Docker section with the three commands."""
    text = README.read_text(encoding="utf-8")
    assert "## Docker" in text
    for command in DOCKER_COMMANDS:
        assert command in text


def test_readme_install_is_not_pipx() -> None:
    """Case 6: no ``pipx install cronopsy`` anywhere in the README."""
    assert "pipx install cronopsy" not in README.read_text(encoding="utf-8")
