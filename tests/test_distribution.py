"""Z10 distribution tests: the 6 table cases from docs/zadania.md.

YAML files are read as plain text (no PyYAML); the fixtures are scanned with
the real ``cronopsy.cli.main``. Nothing is invented, no build is executed and
no network is used.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cronopsy.cli import main

ROOT = Path(__file__).resolve().parents[1]
ACTION = ROOT / "action.yml"
WORKFLOW = ROOT / ".github" / "workflows" / "action-test.yml"
CLEAN = ROOT / "tests" / "fixtures" / "action" / "clean.crontab"
FINDINGS = ROOT / "tests" / "fixtures" / "action" / "findings.crontab"
README = ROOT / "README.md"
INPUT_NAMES = ("file", "system", "strict")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _input_defaults(text: str) -> dict[str, str]:
    """Map each top-level input name to its ``default:`` value, as text."""
    defaults: dict[str, str] = {}
    current: str | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped in {f"{name}:" for name in INPUT_NAMES}:
            current = stripped[:-1]
        elif current is not None and stripped.startswith("default:"):
            defaults[current] = stripped[len("default:") :].strip()
            current = None
    return defaults


def test_action_contract() -> None:
    """Case 1: composite action with name/author, three inputs with defaults,
    a pip install from the action path and a ``cronopsy scan`` call."""
    text = _read(ACTION)
    assert "using: composite" in text
    assert "name: cronopsy" in text
    assert "author: Matrinus" in text
    assert _input_defaults(text) == {"file": '""', "system": '"false"', "strict": '"true"'}
    assert text.count("required: false") == 3
    assert 'pip install "${{ github.action_path }}"' in text
    assert "cronopsy scan" in text


def test_inputs_pass_through_env() -> None:
    """Case 2: inputs reach the run script via ``env:``, never inline."""
    text = _read(ACTION)
    assert "INPUT_FILE: ${{ inputs.file }}" in text
    assert "INPUT_SYSTEM: ${{ inputs.system }}" in text
    assert "INPUT_STRICT: ${{ inputs.strict }}" in text
    for line in text.splitlines():
        if "${{ inputs." in line:
            assert "INPUT_" in line, f"inputs expression outside env mapping: {line!r}"
    assert '"$INPUT_FILE"' in text
    assert '"$INPUT_SYSTEM"' in text
    assert '"$INPUT_STRICT"' in text


def test_action_workflow_and_fixtures() -> None:
    """Case 3: the workflow exists, uses ``uses: ./`` and its fixtures are on disk."""
    text = _read(WORKFLOW)
    assert "uses: ./" in text
    assert "ubuntu-latest" in text
    assert CLEAN.is_file()
    assert FINDINGS.is_file()


def test_clean_fixture_has_no_findings(capsys: pytest.CaptureFixture[str]) -> None:
    """Case 4: scanning the clean fixture exits 0 with no findings."""
    assert main(["scan", "--file", str(CLEAN)]) == 0
    assert "no findings" in capsys.readouterr().out


def test_findings_fixture_fails(capsys: pytest.CaptureFixture[str]) -> None:
    """Case 5: scanning the findings fixture exits 1 with an error finding."""
    assert main(["scan", "--file", str(FINDINGS)]) == 1
    out = capsys.readouterr().out
    assert "CRN001" in out
    assert "error" in out


def test_readme_github_action_section() -> None:
    """Case 6: the README has the GitHub Action subsection with the pinned
    ``uses:`` line and the inputs table."""
    text = _read(README)
    assert "### GitHub Action" in text
    section = text.split("### GitHub Action", 1)[1].split("## Status", 1)[0]
    assert "uses: Matrinus/cronopsy@v0.1.0" in section
    for name in INPUT_NAMES:
        assert f"| `{name}` |" in section
