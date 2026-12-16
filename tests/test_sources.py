"""Z4 tests: crontab sources -> Entry records (from docs/zadania.md)."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import NoReturn

import pytest

from cronopsy.sources import (
    Entry,
    SourceError,
    list_cron_d,
    parse_crontab_file,
    parse_crontab_text,
    read_user_crontab,
)

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "cron"
USER_CRONTAB = FIXTURE_DIR / "user.crontab"
SYSTEM_CRONTAB = FIXTURE_DIR / "system.crontab"
SOURCE = "crontab:tester"


def _user_text() -> str:
    return USER_CRONTAB.read_text(encoding="utf-8")


def _user_entries() -> list[Entry]:
    return parse_crontab_text(_user_text(), SOURCE)


def test_parse_user_fixture_entries_and_line_numbers() -> None:
    """6 entries; line numbers match the fixture file (comments/env lines counted)."""
    entries = _user_entries()
    assert len(entries) == 6
    assert [entry.line_no for entry in entries] == [5, 6, 7, 8, 9, 10]
    assert all(entry.source == SOURCE for entry in entries)


def test_parse_user_fixture_fields() -> None:
    """command/stdin/expr/raw exact per entry; user is None everywhere."""
    entries = _user_entries()
    expected: list[tuple[str, str, str | None, str]] = [
        (
            "*/5 * * * *",
            "/usr/local/bin/backup --quiet",
            None,
            "*/5 * * * * /usr/local/bin/backup --quiet",
        ),
        (
            "0 2 * * *",
            "/usr/bin/logrotate /etc/logrotate.conf",
            None,
            "0 2 * * * /usr/bin/logrotate /etc/logrotate.conf",
        ),
        (
            "0 4 * * *",
            "/usr/bin/date +%Y > /tmp/d; cat",
            "echo done",
            "0 4 * * * /usr/bin/date +\\%Y > /tmp/d; cat % echo done",
        ),
        ("@daily", "/usr/bin/true", None, "@daily /usr/bin/true"),
        ("61 * * * *", "/bin/echo bad", None, "61 * * * * /bin/echo bad"),
        ("", "", None, "30 * * * *"),
    ]
    for entry, (expr, command, stdin, raw) in zip(entries, expected):
        assert entry.expr == expr
        assert entry.command == command
        assert entry.stdin == stdin
        assert entry.raw == raw
        assert entry.user is None


def test_env_assignments_sorted() -> None:
    """Sorted env copies: empty before assignments, PATH+MAILTO:\"\" after them."""
    for entry in _user_entries():
        assert entry.env == (("MAILTO", ""), ("PATH", "/usr/local/bin:/usr/bin"))
        assert list(entry.env) == sorted(entry.env)
    lines = parse_crontab_text("0 3 * * * a\nPATH=/usr/bin\nMAILTO=''\n0 4 * * * b\n", SOURCE)
    assert lines[0].env == ()
    assert lines[1].env == (("MAILTO", ""), ("PATH", "/usr/bin"))


def test_bad_line_becomes_error_not_exception() -> None:
    """'61 * * * *' -> schedule None, error starts with 'minute: ', command kept."""
    bad = _user_entries()[4]
    assert bad.schedule is None
    assert bad.error is not None and bad.error.startswith("minute: ")
    assert bad.command == "/bin/echo bad"


def test_line_without_command() -> None:
    """'30 * * * *' -> schedule None, command '', error set; lone token too."""
    entry = _user_entries()[5]
    assert entry.schedule is None
    assert entry.command == ""
    assert entry.error is not None
    lone = parse_crontab_text("lonely\n", SOURCE)
    assert len(lone) == 1
    assert lone[0].expr == ""
    assert lone[0].command == ""
    assert lone[0].schedule is None
    assert lone[0].error is not None


def test_system_fixture_entries() -> None:
    """3 entries; user field between expression and command; SHELL env applies."""
    text = SYSTEM_CRONTAB.read_text(encoding="utf-8")
    entries = parse_crontab_text(text, "/etc/crontab", system=True)
    assert len(entries) == 3
    assert [entry.line_no for entry in entries] == [2, 3, 4]
    assert [entry.user for entry in entries] == ["root", "root", "backup"]
    assert [entry.expr for entry in entries] == ["17 * * * *", "@reboot", "0 3 * * *"]
    assert [entry.command for entry in entries] == [
        "cd / && run-parts --report /etc/cron.hourly",
        "/usr/sbin/reboot-helper",
        "/usr/local/bin/dump",
    ]
    assert all(entry.env == (("SHELL", "/bin/sh"),) for entry in entries)
    short = parse_crontab_text("0 3 * * * backup\n", SOURCE, system=True)
    assert len(short) == 1
    assert short[0].expr == ""
    assert short[0].user is None
    assert short[0].command == ""
    assert short[0].schedule is None


def test_system_reboot_macro() -> None:
    """@reboot in system format: expr '@reboot', reboot schedule, user 'root'."""
    text = SYSTEM_CRONTAB.read_text(encoding="utf-8")
    entries = parse_crontab_text(text, "/etc/crontab", system=True)
    reboot = entries[1]
    assert reboot.expr == "@reboot"
    assert reboot.schedule is not None
    assert reboot.schedule.reboot is True
    assert reboot.user == "root"
    assert reboot.command == "/usr/sbin/reboot-helper"


def test_crlf_text_matches_lf() -> None:
    """CRLF text gives identical entries; raw never contains \\r."""
    lf = _user_entries()
    cr = parse_crontab_text(_user_text().replace("\n", "\r\n"), SOURCE)
    assert cr == lf
    assert all("\r" not in entry.raw for entry in cr)


def _fake_run(
    rc: int, stdout: str = "", stderr: str = ""
) -> Callable[..., subprocess.CompletedProcess[str]]:
    def run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        assert cmd == ["crontab", "-l"]
        assert kwargs == {"capture_output": True, "text": True, "timeout": 10}
        return subprocess.CompletedProcess(cmd, rc, stdout, stderr)

    return run


def test_read_user_crontab_with_injected_run() -> None:
    """Success returns text; rc!=0 -> SourceError with stderr, or 'exit <rc>'."""
    assert read_user_crontab("darek", run=_fake_run(0, "hello crontab")) == "hello crontab"
    with pytest.raises(SourceError) as info:
        read_user_crontab("darek", run=_fake_run(1, "", "crontab: can't open user crontab"))
    assert str(info.value) == "crontab -l failed: crontab: can't open user crontab"
    with pytest.raises(SourceError) as info:
        read_user_crontab("darek", run=_fake_run(1, ""))
    assert str(info.value) == "crontab -l failed: exit 1"
    with pytest.raises(SourceError) as info:
        read_user_crontab("darek", run=_fake_run(1, "", "x" * 250))
    assert str(info.value) == "crontab -l failed: " + "x" * 200


def test_parse_crontab_file_and_list_cron_d(tmp_path: Path) -> None:
    """File parse equals text parse (source defaults to str(path)); list_cron_d sorts."""
    entries = parse_crontab_file(USER_CRONTAB)
    assert entries == parse_crontab_text(_user_text(), str(USER_CRONTAB))
    with pytest.raises(FileNotFoundError):
        parse_crontab_file(tmp_path / "missing")
    assert [path.name for path in list_cron_d(FIXTURE_DIR)] == ["system.crontab", "user.crontab"]
    assert list_cron_d(tmp_path / "no-such-dir") == []
    broken = tmp_path / "broken.crontab"
    broken.write_bytes(b"0 3 * * * echo \xff bad\n")
    assert "\ufffd" in parse_crontab_file(broken)[0].raw


def test_missing_crontab_binary_is_a_source_error() -> None:
    """A host without ``crontab`` must read as an unavailable source, not crash."""

    def run(*_args: object, **_kwargs: object) -> NoReturn:
        raise FileNotFoundError("crontab")

    with pytest.raises(SourceError) as info:
        read_user_crontab("darek", run=run)
    assert str(info.value) == "crontab not found"
