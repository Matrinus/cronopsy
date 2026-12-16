"""Z6C CLI tests: scan, explain, diff, rules — the 12 table cases from zadania.md.

``main([...])`` runs in-process with capsys; ``crontab -l`` and ``systemctl``
are replaced by injected ``run`` callables (no real subprocess calls); crontab
files are built in ``tmp_path``.
"""

from __future__ import annotations

import json
import subprocess
from datetime import datetime
from pathlib import Path

import pytest

from cronopsy.cli import local_zone_name, main
from cronopsy.rules import CHECK_IDS, RULE_TITLES, SEVERITIES, check_all, check_trailing_newline
from cronopsy.sources import load_timers, parse_crontab_text

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
USER_FIXTURE = FIXTURES / "cron" / "user.crontab"
SYSTEMD = FIXTURES / "systemd"
DOCS_CHECKS = ROOT / "docs" / "checks"


def _completed(
    cmd: list[str], returncode: int = 0, stdout: str = "", stderr: str = ""
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(cmd, returncode, stdout, stderr)


def _crontab_run(text: str, returncode: int = 0, stderr: str = ""):
    """Fake ``run`` for ``crontab -l``."""

    def run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
        return _completed(cmd, returncode, text, stderr)

    return run


def _systemd_run(fail_list: bool = False):
    """Fake ``run`` for ``systemctl`` reading the systemd fixtures."""
    listing = (SYSTEMD / "list-timers.json").read_text(encoding="utf-8")

    def run(cmd: list[str], **kwargs) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "systemctl" and cmd[1] == "list-timers":
            if fail_list:
                return _completed(cmd, 1, "", "systemctl: no timers")
            return _completed(cmd, 0, listing, "")
        show = (SYSTEMD / f"show-{cmd[2]}.txt").read_text(encoding="utf-8")
        return _completed(cmd, 0, show, "")

    return run


def _finding_dicts(findings) -> list[dict]:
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


def _counts(findings) -> dict[str, int]:
    counts = {"error": 0, "warn": 0, "info": 0}
    for finding in findings:
        counts[finding.severity] += 1
    return counts


# 1 ---------------------------------------------------------------------------
def test_scan_file_fixture(capsys: pytest.CaptureFixture[str]) -> None:
    text = USER_FIXTURE.read_text(encoding="utf-8")
    expected = check_all(parse_crontab_text(text, str(USER_FIXTURE)))
    trailing = check_trailing_newline(text, str(USER_FIXTURE))
    if trailing is not None:
        expected.append(trailing)
    assert main(["scan", "--file", str(USER_FIXTURE)]) == 1
    out = capsys.readouterr().out
    assert "user.crontab:9  CRN001  error" in out
    for finding in expected:
        line = (
            f"{finding.source}:{finding.line_no}  {finding.rule}"
            f"  {finding.severity}  {finding.message}"
        )
        assert line in out
    counts = _counts(expected)
    summary = (
        f"{len(expected)} findings: {counts['error']} error,"
        f" {counts['warn']} warn, {counts['info']} info"
    )
    assert summary in out


# 2 ---------------------------------------------------------------------------
def test_scan_file_clean(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "clean.crontab"
    path.write_text("PATH=/bin\nMAILTO=root\n0 3 * * * /bin/job > /dev/null\n", encoding="utf-8")
    assert main(["scan", "--file", str(path)]) == 0
    assert capsys.readouterr().out.strip() == "no findings"


# 3 ---------------------------------------------------------------------------
def test_scan_file_info_only_and_strict(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "info.crontab"
    path.write_text("0 3 * * * /bin/job > /dev/null\n", encoding="utf-8")
    assert main(["scan", "--file", str(path)]) == 0
    capsys.readouterr()
    assert main(["scan", "--file", str(path), "--strict"]) == 1
    assert "CRN007" in capsys.readouterr().out


# 4 ---------------------------------------------------------------------------
def test_scan_file_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "broken.crontab"
    path.write_text("61 * * * * /bin/echo bad\n", encoding="utf-8")
    assert main(["scan", "--file", str(path), "--json"]) == 1
    captured = capsys.readouterr()
    assert captured.err == ""
    document = json.loads(captured.out)
    assert set(document) == {"version", "findings", "counts"}
    assert document["version"] == 1
    expected = check_all(parse_crontab_text(path.read_text(encoding="utf-8"), str(path)))
    assert document["findings"] == _finding_dicts(expected)
    assert document["counts"] == _counts(expected)
    keys = [(item["source"], item["line_no"], item["rule"]) for item in document["findings"]]
    assert keys == sorted(keys)


# 5 ---------------------------------------------------------------------------
def test_scan_file_missing(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["scan", "--file", "nie-ma.crontab"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err != ""


# 6 ---------------------------------------------------------------------------
def test_scan_default_and_system(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    # User crontab through the injected run: success and failure.
    clean = "PATH=/bin\nMAILTO=root\n0 3 * * * /bin/job > /dev/null\n"
    assert main(["scan"], run=_crontab_run(clean)) == 0
    assert "no findings" in capsys.readouterr().out
    assert main(["scan"], run=_crontab_run("", 1, "no crontab for user")) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "crontab -l failed: no crontab for user" in captured.err

    # System scan: /etc/crontab, one readable and one unreadable cron.d file,
    # timers from the fixtures.
    etc = tmp_path / "crontab"
    etc.write_text(
        "SHELL=/bin/sh\n17 * * * * root cd / && run-parts --report /etc/cron.hourly\n",
        encoding="utf-8",
    )
    cron_d = tmp_path / "cron.d"
    cron_d.mkdir()
    job = cron_d / "job"
    job.write_text("0 5 * * * backup /usr/local/bin/dump\n", encoding="utf-8")
    unreadable = cron_d / "unreadable"
    unreadable.write_text("0 6 * * * someone /bin/true\n", encoding="utf-8")
    unreadable.chmod(0o000)
    monkeypatch.setattr("cronopsy.cli._ETC_CRONTAB", str(etc))
    monkeypatch.setattr("cronopsy.cli._ETC_CRON_D", str(cron_d))
    expected = check_all(
        parse_crontab_text(etc.read_text(encoding="utf-8"), str(etc), system=True)
        + parse_crontab_text(job.read_text(encoding="utf-8"), str(job), system=True)
        + load_timers(run=_systemd_run())
    )
    assert main(["scan", "--system", "--json"], run=_systemd_run()) == 1
    captured = capsys.readouterr()
    assert "unreadable" in captured.err  # permission warning, scan continues
    document = json.loads(captured.out)
    assert document["findings"] == _finding_dicts(expected)

    # Missing /etc/crontab and failing timers are warnings, not fatal errors.
    monkeypatch.setattr("cronopsy.cli._ETC_CRONTAB", str(tmp_path / "absent-crontab"))
    expected_no_timers = check_all(
        parse_crontab_text(job.read_text(encoding="utf-8"), str(job), system=True)
    )
    assert main(["scan", "--system"], run=_systemd_run(fail_list=True)) == 1
    captured = capsys.readouterr()
    assert "absent-crontab" in captured.err
    assert "systemctl list-timers failed" in captured.err
    out = captured.out
    for finding in expected_no_timers:
        line = (
            f"{finding.source}:{finding.line_no}  {finding.rule}"
            f"  {finding.severity}  {finding.message}"
        )
        assert line in out


# 7 ---------------------------------------------------------------------------
def test_explain_runs(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["explain", "0 3 * * *", "--tz", "Europe/Warsaw", "--count", "2"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 2
    assert lines[0].endswith(("+01:00", "+02:00"))
    assert datetime.fromisoformat(lines[1]) > datetime.fromisoformat(lines[0])
    assert main(["explain", "0 3 * * *", "--tz", "UTC", "--count", "2"]) == 0
    utc_lines = capsys.readouterr().out.splitlines()
    assert len(utc_lines) == 2
    assert all(line.endswith("+00:00") for line in utc_lines)


# 8 ---------------------------------------------------------------------------
def test_explain_errors(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["explain", "61 * * * *"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err != ""
    assert main(["explain", "@reboot"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err != ""


# 9 ---------------------------------------------------------------------------
def test_explain_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["explain", "*/15 * * * *", "--tz", "UTC", "--count", "3", "--json"]) == 0
    document = json.loads(capsys.readouterr().out)
    assert document["expr"] == "*/15 * * * *"
    assert document["tz"] == "UTC"
    assert len(document["runs"]) == 3


# 10 --------------------------------------------------------------------------
def test_diff(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    a = tmp_path / "a.crontab"
    a.write_text("0 3 * * * /bin/job\n0 4 * * * /bin/work\n0 9 * * * /bin/gone\n", encoding="utf-8")
    b = tmp_path / "b.crontab"
    b.write_text("0 3 * * * /bin/job\n0 5 * * * /bin/work\n0 7 * * * /bin/new\n", encoding="utf-8")
    assert main(["diff", str(a), str(b)]) == 0
    out = capsys.readouterr().out
    assert "- 0 9 * * * | /bin/gone" in out
    assert "+ 0 7 * * * | /bin/new" in out
    assert "~ 0 4 * * * -> 0 5 * * * | /bin/work" in out
    assert main(["diff", str(a), str(a)]) == 0
    assert capsys.readouterr().out.strip() == "no changes"
    assert main(["diff", str(a), str(b), "--json"]) == 0
    document = json.loads(capsys.readouterr().out)
    assert document == {
        "added": [{"expr": "0 7 * * *", "command": "/bin/new"}],
        "removed": [{"expr": "0 9 * * *", "command": "/bin/gone"}],
        "changed": [{"old": "0 4 * * *", "new": "0 5 * * *", "command": "/bin/work"}],
    }
    assert main(["diff", str(a), str(tmp_path / "missing")]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err != ""


# 11 --------------------------------------------------------------------------
def test_rules(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["rules"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines == [
        f"{rule_id}  {SEVERITIES[rule_id]}  {RULE_TITLES[rule_id]}" for rule_id in CHECK_IDS
    ]
    assert len(lines) == 11
    assert main(["rules", "--json"]) == 0
    document = json.loads(capsys.readouterr().out)
    assert document == [
        {"id": rule_id, "severity": SEVERITIES[rule_id], "title": RULE_TITLES[rule_id]}
        for rule_id in CHECK_IDS
    ]
    # Every CHECK_IDS has a title and the docs/checks header matches it.
    for rule_id in CHECK_IDS:
        header = (DOCS_CHECKS / f"{rule_id}.md").read_text(encoding="utf-8").splitlines()[0]
        assert header == f"# {rule_id} — {RULE_TITLES[rule_id]}"


# 12 --------------------------------------------------------------------------
def test_local_zone_name(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    assert local_zone_name({"TZ": "Europe/Warsaw"}) == "Europe/Warsaw"
    link = tmp_path / "localtime"
    link.symlink_to(tmp_path / "zoneinfo" / "Europe" / "Warsaw")
    monkeypatch.setattr("cronopsy.cli._LOCALTIME", str(link))
    assert local_zone_name({}) == "Europe/Warsaw"
    monkeypatch.setattr("cronopsy.cli._LOCALTIME", str(tmp_path / "absent"))
    assert local_zone_name({}) == "UTC"
