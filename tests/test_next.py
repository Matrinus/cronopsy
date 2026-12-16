"""Z3 tests: DST-safe next_runs (from the docs/zadania.md case table)."""

import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from cronopsy.next import NoRunError, next_runs
from cronopsy.parse import parse_schedule

WARSAW = ZoneInfo("Europe/Warsaw")
TOKYO = ZoneInfo("Asia/Tokyo")
UTC = ZoneInfo("UTC")


def test_daily_3am_warsaw() -> None:
    """Case 1: 0 3 * * * -> 17., 18., 19. XII 03:00, all +01:00."""
    now = datetime(2026, 12, 16, 12, 0, tzinfo=WARSAW)
    runs = next_runs(parse_schedule("0 3 * * *"), "Europe/Warsaw", now, 3)
    assert runs == [
        datetime(2026, 12, 17, 3, 0, tzinfo=WARSAW),
        datetime(2026, 12, 18, 3, 0, tzinfo=WARSAW),
        datetime(2026, 12, 19, 3, 0, tzinfo=WARSAW),
    ]
    for run in runs:
        assert run.tzinfo is WARSAW
        assert run.utcoffset() == timedelta(hours=1)
        assert run.second == 0 and run.microsecond == 0


def test_now_on_hit_is_excluded() -> None:
    """Case 2: now exactly on a hit -> first result is the next day."""
    now = datetime(2026, 12, 17, 3, 0, tzinfo=WARSAW)
    runs = next_runs(parse_schedule("0 3 * * *"), "Europe/Warsaw", now, 1)
    assert runs == [datetime(2026, 12, 18, 3, 0, tzinfo=WARSAW)]


def test_dst_gap_is_skipped() -> None:
    """Case 3: 29. III 02:30 does not exist (spring-forward) -> 30. and 31. III."""
    now = datetime(2026, 3, 28, 12, 0, tzinfo=WARSAW)
    runs = next_runs(parse_schedule("30 2 * * *"), "Europe/Warsaw", now, 2)
    assert runs == [
        datetime(2026, 3, 30, 2, 30, tzinfo=WARSAW),
        datetime(2026, 3, 31, 2, 30, tzinfo=WARSAW),
    ]
    for run in runs:
        assert run.utcoffset() == timedelta(hours=2)


def test_dst_repeated_hour_yields_two_runs() -> None:
    """Case 4: fall-back -> 25. X 02:30 appears twice (fold=0 then fold=1)."""
    now = datetime(2026, 10, 25, 1, 0, tzinfo=WARSAW)
    runs = next_runs(parse_schedule("30 2 * * *"), "Europe/Warsaw", now, 2)
    assert len(runs) == 2
    assert runs[0].fold == 0 and runs[0].utcoffset() == timedelta(hours=2)
    assert runs[1].fold == 1 and runs[1].utcoffset() == timedelta(hours=1)
    assert (
        runs[0].replace(tzinfo=None)
        == runs[1].replace(tzinfo=None)
        == datetime(2026, 10, 25, 2, 30)
    )


def test_leap_day_2028() -> None:
    """Case 5: 0 0 29 2 * from 2026-01-01 UTC -> 2028-02-29 00:00."""
    now = datetime(2026, 1, 1, tzinfo=UTC)
    runs = next_runs(parse_schedule("0 0 29 2 *"), "UTC", now, 1)
    assert runs == [datetime(2028, 2, 29, tzinfo=UTC)]
    assert runs[0].tzinfo is UTC


def test_feb_31_never_runs() -> None:
    """Case 6: 0 0 31 2 * never fires -> NoRunError after the 8-year window."""
    now = datetime(2026, 1, 1, tzinfo=UTC)
    with pytest.raises(NoRunError):
        next_runs(parse_schedule("0 0 31 2 *"), "UTC", now, 1)


def test_dom_or_dow_december() -> None:
    """Case 7: 0 0 13 * 5 in December 2026 -> Fridays plus the 13th."""
    now = datetime(2026, 12, 1, tzinfo=UTC)
    runs = next_runs(parse_schedule("0 0 13 * 5"), "UTC", now, 5)
    assert [run.day for run in runs] == [4, 11, 13, 18, 25]
    assert all(run.month == 12 for run in runs)


def test_and_star_and_step_minutes() -> None:
    """Case 8: dow-only -> Fridays; dom-only -> the 13th; */15 from 23:44."""
    dec1 = datetime(2026, 12, 1, tzinfo=UTC)
    fridays = next_runs(parse_schedule("0 0 * * 5"), "UTC", dec1, 3)
    assert [run.weekday() for run in fridays] == [4, 4, 4]
    thirteenths = next_runs(parse_schedule("0 0 13 * *"), "UTC", dec1, 3)
    assert [run.day for run in thirteenths] == [13, 13, 13]
    assert [run.month for run in thirteenths] == [12, 1, 2]
    steps = next_runs(
        parse_schedule("*/15 * * * *"), "UTC", datetime(2026, 12, 16, 23, 44, tzinfo=UTC), 3
    )
    assert [(run.hour, run.minute) for run in steps] == [(23, 45), (0, 0), (0, 15)]


def test_argument_validation() -> None:
    """Case 9: reboot schedule, naive now, and count=0 all raise ValueError."""
    aware = datetime(2026, 1, 1, tzinfo=UTC)
    with pytest.raises(ValueError, match="reboot has no schedule"):
        next_runs(parse_schedule("@reboot"), "UTC", aware)
    with pytest.raises(ValueError, match="timezone-aware"):
        next_runs(parse_schedule("0 0 * * *"), "UTC", datetime(2026, 1, 1))
    with pytest.raises(ValueError, match="count"):
        next_runs(parse_schedule("0 0 * * *"), "UTC", aware, 0)


def test_tokyo_hours_never_shift() -> None:
    """Case 10: Asia/Tokyo has no DST -> consecutive days, all +09:00."""
    now = datetime(2026, 12, 16, 13, 0, tzinfo=TOKYO)
    runs = next_runs(parse_schedule("0 12 * * *"), "Asia/Tokyo", now, 3)
    assert [run.date() for run in runs] == [
        date(2026, 12, 17),
        date(2026, 12, 18),
        date(2026, 12, 19),
    ]
    for run in runs:
        assert run.tzinfo is TOKYO
        assert run.utcoffset() == timedelta(hours=9)


def test_performance_1000_calls_per_second() -> None:
    """Case 11: 10 000 calls of */5 * * * * must run at >= 1000 calls/s."""
    schedule = parse_schedule("*/5 * * * *")
    now = datetime(2026, 12, 16, 12, 0, tzinfo=WARSAW)
    calls = 10_000
    start = time.perf_counter()
    for _ in range(calls):
        next_runs(schedule, "Europe/Warsaw", now, 1)
    elapsed = time.perf_counter() - start
    assert calls / elapsed >= 1000
