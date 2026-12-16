"""Z7 README tests: the 9 table cases from docs/zadania.md.

README is checked against the real parser (``main``), the real exit codes,
the real rule registry and two real runs of ``demo.sh`` — nothing invented.
"""

from __future__ import annotations

import re
import shlex
import subprocess
from pathlib import Path

import pytest

from cronopsy import __version__
from cronopsy.cli import main
from cronopsy.rules import CHECK_IDS

ROOT = Path(__file__).resolve().parents[1]
README = ROOT / "README.md"
DEMO = ROOT / "demo.sh"
USER_FIXTURE = ROOT / "tests" / "fixtures" / "cron" / "user.crontab"
SUBCOMMANDS = ("scan", "explain", "diff", "rules")
CLEAN_CRONTAB = (
    "PATH=/usr/local/bin:/usr/bin\n"
    'MAILTO="ops@example.com"\n'
    "0 5 * * 1 /usr/local/bin/backup --quiet > /var/log/backup.log 2>&1\n"
)


def _readme() -> str:
    return README.read_text(encoding="utf-8")


def _command_lines() -> list[list[str]]:
    """Every ``cronopsy <subcommand> ...`` line in the README, tokenised."""
    commands: list[list[str]] = []
    prefixes = tuple(f"cronopsy {sub}" for sub in SUBCOMMANDS)
    for raw in _readme().splitlines():
        line = raw.strip()
        if not line.startswith(prefixes):
            continue
        tokens = shlex.split(line, comments=True)
        if tokens and tokens[0] == "cronopsy" and len(tokens) > 1:
            commands.append(tokens[1:])
    return commands


def test_readme_commands_parse() -> None:
    """Case 1: every command line the README shows is known to the parser."""
    commands = _command_lines()
    assert commands, "README shows no cronopsy command lines"
    for tokens in commands:
        assert tokens[0] in SUBCOMMANDS
        with pytest.raises(SystemExit) as excinfo:
            main([*tokens, "--help"])
        assert excinfo.value.code == 0


def test_status_matches_version() -> None:
    """Case 2: the status line in the README matches ``cronopsy.__version__``."""
    assert f"**Status: v{__version__} (pre-release)**" in _readme()


def test_exit_code_table_matches_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Case 3: the README table holds exactly the codes the CLI returns."""
    section = _readme().split("## Exit codes", 1)[1].split("## ", 1)[0]
    codes = {int(code) for code in re.findall(r"^\|\s*(\d+)\s*\|", section, re.MULTILINE)}
    assert codes == {0, 1, 2}
    clean = tmp_path / "clean.crontab"
    clean.write_text(CLEAN_CRONTAB, encoding="utf-8")
    observed = {
        main(["scan", "--file", str(clean)]),
        main(["scan", "--file", str(USER_FIXTURE)]),
        main(["scan", "--file", str(tmp_path / "missing")]),
    }
    assert observed == codes


def test_readme_examples_run(capsys: pytest.CaptureFixture[str]) -> None:
    """Case 4: the ``--file`` and ``--tz`` examples behave as documented."""
    text = _readme()
    assert "cronopsy scan --file tests/fixtures/cron/user.crontab" in text
    assert 'explain "0 3 * * 1" --tz Europe/Warsaw' in text
    assert main(["scan", "--file", str(USER_FIXTURE)]) == 1
    assert main(["explain", "0 3 * * 1", "--tz", "Europe/Warsaw", "--count", "3"]) == 0


def test_install_is_git_only() -> None:
    """Case 5: git+https install present, pipx install absent."""
    text = _readme()
    assert "git+https://github.com/Matrinus/cronopsy" in text
    assert "pipx install cronopsy" not in text


def test_all_rule_pages_linked() -> None:
    """Case 6: all 11 docs/checks pages are linked and exist."""
    linked = set(re.findall(r"docs/checks/CRN\d{3}\.md", _readme()))
    expected = {f"docs/checks/{rule_id}.md" for rule_id in CHECK_IDS}
    assert linked == expected
    assert len(linked) == 11
    for path in sorted(linked):
        assert (ROOT / path).is_file()


def _run_demo() -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "demo.sh"], check=False, cwd=ROOT, capture_output=True, text=True
    )


def test_demo_runs_twice_identically() -> None:
    """Case 7: demo.sh exits 0 twice with byte-identical output."""
    first, second = _run_demo(), _run_demo()
    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert first.stdout == second.stdout
    assert "no changes" in first.stdout
    assert "all 5 steps behaved as expected" in first.stdout


def test_demo_never_calls_crontab_or_systemctl() -> None:
    """Case 8: no crontab/systemctl invocations (fixture paths excluded)."""
    script = DEMO.read_text(encoding="utf-8")
    pattern = r"(?<![A-Za-z0-9_./-])(crontab|systemctl)(?![A-Za-z0-9_-])"
    assert re.findall(pattern, script) == []


def test_make_demo() -> None:
    """Case 9: ``make demo`` exits 0 and finishes the same way."""
    result = subprocess.run(["make", "demo"], check=False, cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "all 5 steps behaved as expected" in result.stdout
