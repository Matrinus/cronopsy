"""DST-safe next-run computation for cron schedules (Z3).

Walks minute by minute in absolute (UTC) time and converts every instant to
the target zone, so a DST gap simply does not exist as a local time (it is
skipped) and a repeated hour yields two matches (fold=0 and fold=1).
No croniter, no dependencies, no I/O.
"""

from __future__ import annotations

import calendar
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from cronopsy.parse import Schedule

_WINDOW_YEARS = 8


class NoRunError(ValueError):
    """No run falls within the search window."""


def _day_matches(schedule: Schedule, local: datetime) -> bool:
    """Vixie day rule.

    Both star fields -> every day. Exactly one restricted -> require that
    one. Both restricted -> dom OR dow.
    """
    dow = local.isoweekday() % 7  # 0 = Sunday .. 6 = Saturday
    if schedule.dom_star and schedule.dow_star:
        return True
    if not schedule.dom_star and not schedule.dow_star:
        return local.day in schedule.dom or dow in schedule.dow
    if schedule.dom_star:
        return dow in schedule.dow
    return local.day in schedule.dom


def _window_end(now: datetime) -> datetime:
    """Eight calendar years after ``now``; a Feb 29 clamps to Feb 28."""
    year = now.year + _WINDOW_YEARS
    cap = 28 if now.month == 2 and not calendar.isleap(year) else 31
    return now.replace(year=year, day=min(now.day, cap))


def next_runs(schedule: Schedule, tz: str, now: datetime, count: int = 10) -> list[datetime]:
    """Next ``count`` runs of ``schedule`` in zone ``tz``, strictly after ``now``.

    Results are timezone-aware datetimes aligned to whole minutes in ``tz``
    (``second == 0``, ``microsecond == 0``). Fewer matches than ``count``
    inside the 8-year window are returned without error; zero matches raise
    :class:`NoRunError`.
    """
    if schedule.reboot:
        raise ValueError("reboot has no schedule")
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    if count < 1:
        raise ValueError("count must be >= 1")
    zone = ZoneInfo(tz)
    end = _window_end(now)
    minute = schedule.minute
    hour = schedule.hour
    month = schedule.month
    results: list[datetime] = []
    cur = now.astimezone(UTC).replace(second=0, microsecond=0) + timedelta(minutes=1)
    while cur <= end and len(results) < count:
        local = cur.astimezone(zone)
        if (
            local.minute in minute
            and local.hour in hour
            and local.month in month
            and _day_matches(schedule, local)
        ):
            results.append(local)
        cur += timedelta(minutes=1)
    if not results:
        raise NoRunError(f"no run within {_WINDOW_YEARS} years after {now.isoformat()}")
    return results
