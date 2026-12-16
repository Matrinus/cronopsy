"""Z6 tests: rules CRN007-CRN011, the golden scan and the registry
(cases 1-5, 8-10 from docs/zadania.md)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from cronopsy.rules import CHECK_IDS, SEVERITIES, check, check_all, check_trailing_newline
from cronopsy.sources import Entry, load_timers, parse_crontab_text

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
DOCS_CHECKS = ROOT / "docs" / "checks"
GOLDEN = FIXTURES / "golden" / "scan.json"

CRN007_MSG_PATH = "PATH is not set; cron runs jobs with a minimal environment"
CRN007_MSG_REL = "command uses a relative path"
CRN008_MSG = "runs every few minutes without flock; a slow run can overlap the next"
CRN010_MSG = "Persistent=true replays missed runs after a reboot"
CRN011_MSG = "crontab has no trailing newline; some crons ignore the last line"


def _entries(text: str, source: str = "crontab:tester", *, system: bool = False) -> list[Entry]:
    return parse_crontab_text(text, source, system=system)


def _of_rule(entries: list[Entry], index: int, rule_id: str):
    return [finding for finding in check(entries[index]) if finding.rule == rule_id]


def _fake_systemd_run(cmd, **kwargs):
    """Inject ``systemctl`` reads from the systemd fixtures."""
    if cmd[1] == "list-timers":
        stdout = (FIXTURES / "systemd" / "list-timers.json").read_text(encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, stdout, "")
    unit = cmd[2]
    stdout = (FIXTURES / "systemd" / f"show-{unit}.txt").read_text(encoding="utf-8")
    return subprocess.CompletedProcess(cmd, 0, stdout, "")


def build_golden_scan() -> list[dict]:
    """Full scan of the fixtures: both crontabs + systemd timers, composed as
    ``check_all(entries)`` plus ``check_trailing_newline`` per crontab file,
    sorted by (source, line_no, rule)."""
    user_text = (FIXTURES / "cron" / "user.crontab").read_text(encoding="utf-8")
    system_text = (FIXTURES / "cron" / "system.crontab").read_text(encoding="utf-8")
    entries = _entries(user_text, "cron/user.crontab")
    entries += _entries(system_text, "cron/system.crontab", system=True)
    entries += load_timers(run=_fake_systemd_run)
    findings = check_all(entries)
    for text, source in ((user_text, "cron/user.crontab"), (system_text, "cron/system.crontab")):
        finding = check_trailing_newline(text, source)
        if finding is not None:
            findings.append(finding)
    findings.sort(key=lambda finding: (finding.source, finding.line_no, finding.rule))
    return [
        {
            "rule": finding.rule,
            "severity": finding.severity,
            "source": finding.source,
            "line_no": finding.line_no,
            "message": finding.message,
        }
        for finding in findings
    ]


def test_crn007_path_and_relative() -> None:
    """Case 1: missing PATH and/or relative command path -> the right info findings."""
    no_path_abs = _entries("0 3 * * * /bin/job")
    assert [finding.message for finding in _of_rule(no_path_abs, 0, "CRN007")] == [CRN007_MSG_PATH]

    path_abs = _entries("PATH=/bin\n0 3 * * * /bin/job")
    assert _of_rule(path_abs, 0, "CRN007") == []

    no_path_rel = _entries("0 3 * * * run-parts /x")
    assert [finding.message for finding in _of_rule(no_path_rel, 0, "CRN007")] == [
        CRN007_MSG_PATH,
        CRN007_MSG_REL,
    ]

    path_rel = _entries("PATH=/bin\n0 3 * * * job")
    assert [finding.message for finding in _of_rule(path_rel, 0, "CRN007")] == [CRN007_MSG_REL]


def test_crn008_dense_minutes() -> None:
    """Case 2: dense minutes without flock -> warn; flock, sparse or single -> brak."""
    dense = _entries("*/5 * * * * /bin/job")
    assert [finding.severity for finding in _of_rule(dense, 0, "CRN008")] == ["warn"]

    flock = _entries("*/5 * * * * flock -n /l /bin/job")
    assert _of_rule(flock, 0, "CRN008") == []

    sparse = _entries("0 3 * * * /bin/job")
    assert _of_rule(sparse, 0, "CRN008") == []

    every = _entries("* * * * * /bin/job")
    assert [finding.severity for finding in _of_rule(every, 0, "CRN008")] == ["warn"]


def test_crn009_duplicates() -> None:
    """Case 3: identical -> finding on the second; different or different env -> brak."""
    identical = _entries("0 3 * * * /bin/job\n0 3 * * * /bin/job")
    findings = [finding for finding in check_all(identical) if finding.rule == "CRN009"]
    assert len(findings) == 1
    assert findings[0].line_no == 2
    assert findings[0].message == "duplicate of crontab:tester:1"

    different = _entries("0 3 * * * /bin/job\n0 4 * * * /bin/job")
    assert [finding for finding in check_all(different) if finding.rule == "CRN009"] == []

    different_env = _entries("MAILTO=a\n0 3 * * * /bin/job\nMAILTO=b\n0 3 * * * /bin/job")
    assert [finding for finding in check_all(different_env) if finding.rule == "CRN009"] == []


def test_crn010_persistent_timer() -> None:
    """Case 4: timer with Persistent=true -> warn; Persistent=false -> brak."""
    persistent = Entry(
        kind="timer",
        source="timer:backup.timer",
        line_no=0,
        raw="backup.timer",
        expr="Mon..Fri 09:00:00",
        schedule=None,
        command="backup.service",
        persistent=True,
    )
    assert [finding.message for finding in check(persistent) if finding.rule == "CRN010"] == [
        CRN010_MSG
    ]

    not_persistent = Entry(
        kind="timer",
        source="timer:sysstat.timer",
        line_no=0,
        raw="sysstat.timer",
        expr="*-*-* *:00/10:00",
        schedule=None,
        command="sysstat.service",
        persistent=False,
    )
    assert [finding for finding in check(not_persistent) if finding.rule == "CRN010"] == []


def test_crn011_trailing_newline() -> None:
    """Case 5: no trailing newline -> info on the last line; newline or empty -> None."""
    finding = check_trailing_newline("a\nb", "crontab:tester")
    assert finding is not None
    assert finding.severity == "info"
    assert finding.line_no == 2
    assert finding.message == CRN011_MSG

    assert check_trailing_newline("a\nb\n", "crontab:tester") is None
    assert check_trailing_newline("", "crontab:tester") is None


def test_golden_scan() -> None:
    """Case 8: a fresh scan of the fixtures equals the frozen golden JSON exactly."""
    expected = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert build_golden_scan() == expected


def test_registry_and_docs_z6() -> None:
    """Case 9: registry covers CRN001-CRN011 and the new docs pages exist."""
    assert CHECK_IDS == tuple(f"CRN{n:03d}" for n in range(1, 12))
    assert SEVERITIES == {
        "CRN001": "error",
        "CRN002": "warn",
        "CRN003": "warn",
        "CRN004": "warn",
        "CRN005": "warn",
        "CRN006": "warn",
        "CRN007": "info",
        "CRN008": "warn",
        "CRN009": "info",
        "CRN010": "warn",
        "CRN011": "info",
    }
    for rule_id in CHECK_IDS[6:]:
        text = (DOCS_CHECKS / f"{rule_id}.md").read_text(encoding="utf-8")
        assert f"Severity: {SEVERITIES[rule_id]}" in text
        assert "## Bad" in text
        assert "## Good" in text
        assert "## Why" in text


def test_check_all_sorting_with_duplicate() -> None:
    """Case 10: two rules on one entry plus a duplicate, sorted by (source, line_no, rule)."""
    entries = _entries("PATH=/bin\n0 3 * * * /bin/date % echo\n0 3 * * * /bin/date % echo")
    findings = check_all(entries)
    assert [(finding.source, finding.line_no, finding.rule) for finding in findings] == [
        ("crontab:tester", 2, "CRN002"),
        ("crontab:tester", 2, "CRN003"),
        ("crontab:tester", 3, "CRN002"),
        ("crontab:tester", 3, "CRN003"),
        ("crontab:tester", 3, "CRN009"),
    ]
