"""Z4B tests: systemd timers -> Entry records (from docs/zadania.md)."""

from __future__ import annotations

import json
import subprocess
from datetime import UTC
from pathlib import Path
from typing import NoReturn

import pytest

from cronopsy.parse import parse_schedule
from cronopsy.sources import Entry, SourceError, load_timers, parse_on_calendar

SYSTEMD_DIR = Path(__file__).parent / "fixtures" / "systemd"

_SHORTCUT_EQUIVALENTS = {
    "minutely": "* * * * *",
    "hourly": "0 * * * *",
    "daily": "0 0 * * *",
    "weekly": "0 0 * * 1",
    "monthly": "0 0 1 * *",
    "quarterly": "0 0 1 1,4,7,10 *",
    "semiannually": "0 0 1 1,7 *",
    "yearly": "0 0 1 1 *",
    "annually": "0 0 1 1 *",
}


def test_parse_on_calendar_shortcuts() -> None:
    """Case 1: every shortcut equals its cron equivalent; error is None."""
    for name, equivalent in _SHORTCUT_EQUIVALENTS.items():
        schedule, error = parse_on_calendar(name)
        assert error is None
        assert schedule is not None
        expected = parse_schedule(equivalent)
        assert schedule.minute == expected.minute
        assert schedule.hour == expected.hour
        assert schedule.dom == expected.dom
        assert schedule.month == expected.month
        assert schedule.dow == expected.dow
    schedule, error = parse_on_calendar("Daily")
    assert error is None
    assert schedule is not None
    assert schedule == parse_schedule("0 0 * * *")


def test_parse_on_calendar_full_date_with_time() -> None:
    """Case 2: '*-*-* 03:00:00' / '*-*-* 03:00' -> minute {0}, hour {3}, stars True."""
    for text in ("*-*-* 03:00:00", "*-*-* 03:00"):
        schedule, error = parse_on_calendar(text)
        assert error is None
        assert schedule is not None
        assert schedule.minute == frozenset({0})
        assert schedule.hour == frozenset({3})
        assert schedule.dom == frozenset(range(1, 32))
        assert schedule.month == frozenset(range(1, 13))
        assert schedule.dow == frozenset(range(7))
        assert schedule.dom_star is True
        assert schedule.dow_star is True


def test_parse_on_calendar_hour_range() -> None:
    """Case 3: '*-*-* 07..23:30:00' -> hour 7..23, minute {30}."""
    schedule, error = parse_on_calendar("*-*-* 07..23:30:00")
    assert error is None
    assert schedule is not None
    assert schedule.hour == frozenset(range(7, 24))
    assert schedule.minute == frozenset({30})


def test_parse_on_calendar_minute_step() -> None:
    """Case 4: '*-*-* *:00/10:00' -> minute {0,10,...,50}, hour full."""
    schedule, error = parse_on_calendar("*-*-* *:00/10:00")
    assert error is None
    assert schedule is not None
    assert schedule.minute == frozenset({0, 10, 20, 30, 40, 50})
    assert schedule.hour == frozenset(range(24))


def test_parse_on_calendar_weekday() -> None:
    """Case 5: 'Mon..Fri 09:00:00' -> dow {1..5}, dow_star False, dom_star True."""
    schedule, error = parse_on_calendar("Mon..Fri 09:00:00")
    assert error is None
    assert schedule is not None
    assert schedule.dow == frozenset({1, 2, 3, 4, 5})
    assert schedule.dow_star is False
    assert schedule.dom_star is True


def test_parse_on_calendar_rejections() -> None:
    """Case 6: weekday+dom, non-zero seconds and garbage -> (None, reason)."""
    schedule, error = parse_on_calendar("Mon *-*-01 03:00:00")
    assert schedule is None
    assert error == "weekday with day-of-month is not supported"
    schedule, error = parse_on_calendar("*-*-* 03:00:30")
    assert schedule is None
    assert error == "seconds other than 00 are not supported"
    schedule, error = parse_on_calendar("garbage")
    assert schedule is None
    assert error == "unsupported OnCalendar: garbage"


def _fixture_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
    """Injected run reading the systemd fixtures; asserts the exact commands."""
    assert kwargs == {"capture_output": True, "text": True, "timeout": 10}
    if cmd[:2] == ["systemctl", "list-timers"]:
        assert cmd == ["systemctl", "list-timers", "--all", "--output=json"]
        text = (SYSTEMD_DIR / "list-timers.json").read_text(encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, text, "")
    assert cmd[:2] == ["systemctl", "show"]
    assert cmd[3:] == ["-p", "TimersCalendar", "-p", "Persistent"]
    text = (SYSTEMD_DIR / f"show-{cmd[2]}.txt").read_text(encoding="utf-8")
    return subprocess.CompletedProcess(cmd, 0, text, "")


def test_load_timers_from_fixtures() -> None:
    """Case 7: 4 Entries from fixtures; backup contributes two OnCalendar values."""
    timers = json.loads((SYSTEMD_DIR / "list-timers.json").read_text(encoding="utf-8"))
    activates = {timer["unit"]: timer["activates"] for timer in timers}
    entries = load_timers(run=_fixture_run)
    assert len(entries) == 4
    assert [entry.raw for entry in entries] == [
        "anacron.timer",
        "backup.timer",
        "backup.timer",
        "sysstat-collect.timer",
    ]
    assert [entry.source for entry in entries] == [
        "timer:anacron.timer",
        "timer:backup.timer",
        "timer:backup.timer",
        "timer:sysstat-collect.timer",
    ]
    assert all(entry.kind == "timer" for entry in entries)
    assert all(entry.line_no == 0 for entry in entries)
    assert all(entry.user is None for entry in entries)
    assert all(entry.stdin is None for entry in entries)
    assert [entry.command for entry in entries] == [
        activates["anacron.timer"],
        activates["backup.timer"],
        activates["backup.timer"],
        activates["sysstat-collect.timer"],
    ]
    assert [entry.persistent for entry in entries] == [True, True, True, False]
    assert [entry.expr for entry in entries] == [
        "*-*-* 07..23:30:00",
        "Mon..Fri 09:00:00",
        "*-*-01 03:00:00",
        "*-*-* *:00/10:00",
    ]
    assert [entry.on_calendar for entry in entries] == [entry.expr for entry in entries]
    assert all(entry.error is None for entry in entries)
    schedules = [entry.schedule for entry in entries]
    anacron = schedules[0]
    assert anacron is not None
    assert anacron.hour == frozenset(range(7, 24))
    assert anacron.minute == frozenset({30})
    weekday = schedules[1]
    assert weekday is not None
    assert weekday.dow == frozenset({1, 2, 3, 4, 5})
    assert weekday.dom_star is True
    monthly = schedules[2]
    assert monthly is not None
    assert monthly.dom == frozenset({1})
    assert monthly.hour == frozenset({3})
    assert monthly.minute == frozenset({0})
    every10 = schedules[3]
    assert every10 is not None
    assert every10.minute == frozenset({0, 10, 20, 30, 40, 50})
    assert every10.hour == frozenset(range(24))


def test_load_timers_error_paths() -> None:
    """Case 8: rc!=0 / empty stdout raise; show failures become error Entries."""

    def run_failed(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        assert kwargs == {"capture_output": True, "text": True, "timeout": 10}
        return subprocess.CompletedProcess(cmd, 1, "", "Failed to list timers")

    with pytest.raises(SourceError) as info:
        load_timers(run=run_failed)
    assert str(info.value) == "systemctl list-timers failed: Failed to list timers"

    def run_empty(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        assert kwargs == {"capture_output": True, "text": True, "timeout": 10}
        return subprocess.CompletedProcess(cmd, 0, "  \n", "")

    with pytest.raises(SourceError) as info:
        load_timers(run=run_empty)
    assert str(info.value) == "systemctl list-timers returned nothing"

    list_json = json.dumps(
        [
            {"activates": "alpha.service", "unit": "alpha.timer"},
            {"activates": "beta.service", "unit": "beta.timer"},
        ]
    )

    def run_mixed(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        assert kwargs == {"capture_output": True, "text": True, "timeout": 10}
        if cmd[:2] == ["systemctl", "list-timers"]:
            return subprocess.CompletedProcess(cmd, 0, list_json, "")
        if cmd[2] == "alpha.timer":
            return subprocess.CompletedProcess(cmd, 1, "", "No such file or directory")
        return subprocess.CompletedProcess(cmd, 0, "Persistent=no\n", "")

    entries = load_timers(run=run_mixed)
    assert len(entries) == 2
    assert entries[0].raw == "alpha.timer"
    assert entries[0].error == "systemctl show failed: No such file or directory"
    assert entries[0].schedule is None
    assert entries[0].expr == ""
    assert entries[0].command == "alpha.service"
    assert entries[1].raw == "beta.timer"
    assert entries[1].error == "no OnCalendar"
    assert entries[1].schedule is None
    assert entries[1].command == "beta.service"
    assert all(isinstance(entry, Entry) for entry in entries)


def test_9_shortcuts_keep_restricted_days_restricted() -> None:
    """A monthly timer runs on day 1, not every day: star flags must match the
    cron equivalent exactly."""
    from datetime import datetime

    from cronopsy.next import next_runs

    now = datetime(2026, 12, 16, 12, tzinfo=UTC)
    monthly, error = parse_on_calendar("monthly")
    assert error is None and monthly is not None
    assert monthly.dom_star is False and monthly.dow_star is True
    assert [d.isoformat()[:10] for d in next_runs(monthly, "UTC", now, 2)] == [
        "2027-01-01",
        "2027-02-01",
    ]

    weekly, error = parse_on_calendar("weekly")
    assert error is None and weekly is not None
    assert weekly.dom_star is True and weekly.dow_star is False
    assert [d.isoformat()[:10] for d in next_runs(weekly, "UTC", now, 2)] == [
        "2026-12-21",
        "2026-12-28",
    ]

    yearly, _ = parse_on_calendar("yearly")
    assert yearly is not None and yearly.dom_star is False and yearly.month == frozenset({1})
    assert [d.isoformat()[:10] for d in next_runs(yearly, "UTC", now, 1)] == ["2027-01-01"]


def test_missing_systemctl_binary_is_a_source_error() -> None:
    """Containers have no systemctl: load_timers says so via SourceError."""

    def run(*_args: object, **_kwargs: object) -> NoReturn:
        raise FileNotFoundError("systemctl")

    with pytest.raises(SourceError) as info:
        load_timers(run=run)
    assert str(info.value) == "systemctl not found"
