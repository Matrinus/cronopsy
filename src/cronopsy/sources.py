"""Read crontabs and systemd timers into ``Entry`` records (Z4, Z4B).

Sources: plain text, files (user or system format), ``crontab -l`` output and
systemd timers via ``systemctl`` (OnCalendar subset, ``Persistent``). This
module only reads and parses; it decides no rule codes and computes no next
runs.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from cronopsy.parse import CronError, Schedule, parse_schedule, split_command

_ENV_LINE = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)")


class SourceError(Exception):
    """Nie udało się odczytać źródła (np. crontab -l zwróciło błąd)."""


@dataclass(frozen=True)
class Entry:
    source: str  # nazwa do raportu: "crontab:darek", "/etc/crontab", ścieżka z --file
    line_no: int  # 1-based numer linii harmonogramu w źródle
    raw: str  # ta linia jak w pliku, bez \n i bez \r na końcu
    expr: str  # pola harmonogramu jak zapisane (np. "0 3 * * *" albo "@daily")
    schedule: Schedule | None  # None gdy wyrażenie nie dało się sparsować
    command: str
    stdin: str | None = None  # po pierwszym nieescapowanym % (parse.split_command)
    user: str | None = None  # tylko format systemowy
    env: tuple[tuple[str, str], ...] = ()  # przypisania NAME=VALUE w tym miejscu (posortowane)
    error: str | None = None  # "field: reason" gdy parse_schedule rzucił CronError
    kind: str = "cron"  # "cron" | "timer" (Z4B)
    on_calendar: str | None = None  # surowy tekst OnCalendar (timery)
    persistent: bool = False  # Persistent=yes (timery)


def _unquote(value: str) -> str:
    """Strip whitespace; drop one matching pair of surrounding quotes."""
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def _schedule(expr: str) -> tuple[Schedule | None, str | None]:
    """Parse ``expr``; a CronError becomes ``(None, "field: reason")``, never raises."""
    try:
        return parse_schedule(expr), None
    except CronError as exc:
        return None, f"{exc.field}: {exc.reason}"


def _entry(
    source: str,
    line_no: int,
    raw: str,
    expr: str,
    command_text: str,
    user: str | None,
    env: dict[str, str],
) -> Entry:
    command, stdin = split_command(command_text)
    schedule, error = _schedule(expr)
    return Entry(
        source=source,
        line_no=line_no,
        raw=raw,
        expr=expr,
        schedule=schedule,
        command=command,
        stdin=stdin,
        user=user,
        env=tuple(sorted(env.items())),
        error=error,
    )


def _user_entry(
    source: str, line_no: int, raw: str, tokens: list[str], env: dict[str, str]
) -> Entry:
    """User format: expression (or macro) + command; no user field."""
    if len(tokens) >= 2 and tokens[0].startswith("@"):
        expr, command_text = tokens[0], " ".join(tokens[1:])
    elif len(tokens) >= 6:
        expr, command_text = " ".join(tokens[:5]), " ".join(tokens[5:])
    else:
        # Too few tokens for expression + command: empty entry, CRN001 decides later.
        expr, command_text = "", ""
    return _entry(source, line_no, raw, expr, command_text, None, env)


def _system_entry(
    source: str, line_no: int, raw: str, tokens: list[str], env: dict[str, str]
) -> Entry:
    """System format: expression (or macro) + user field + command."""
    if len(tokens) >= 3 and tokens[0].startswith("@"):
        expr, user, command_text = tokens[0], tokens[1], " ".join(tokens[2:])
    elif len(tokens) >= 7:
        expr, user, command_text = " ".join(tokens[:5]), tokens[5], " ".join(tokens[6:])
    else:
        # Too few tokens for expression + user + command: empty entry.
        expr, user, command_text = "", None, ""
    return _entry(source, line_no, raw, expr, command_text, user, env)


def parse_crontab_text(text: str, source: str, *, system: bool = False) -> list[Entry]:
    """Parse crontab ``text``; ``system=True`` expects the extra user field."""
    entries: list[Entry] = []
    env: dict[str, str] = {}
    for line_no, raw_line in enumerate(text.split("\n"), start=1):
        raw = raw_line.rstrip("\r")
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = _ENV_LINE.fullmatch(line)
        if match is not None:
            env[match.group(1)] = _unquote(match.group(2))
            continue
        tokens = line.split()
        if system:
            entries.append(_system_entry(source, line_no, raw, tokens, env))
        else:
            entries.append(_user_entry(source, line_no, raw, tokens, env))
    return entries


def parse_crontab_file(
    path: str | Path, *, system: bool = False, source: str | None = None
) -> list[Entry]:
    """Read a crontab file (UTF-8, errors replaced); I/O errors propagate."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    return parse_crontab_text(text, source if source is not None else str(path), system=system)


def read_user_crontab(
    user: str, run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run
) -> str:
    """``crontab -l`` output for ``user``; non-zero exit raises SourceError."""
    try:
        proc = run(["crontab", "-l"], capture_output=True, text=True, timeout=10)
    except FileNotFoundError as exc:  # no crontab binary (containers, minimal hosts)
        raise SourceError("crontab not found") from exc
    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip()[:200]
        raise SourceError(f"crontab -l failed: {stderr or 'exit ' + str(proc.returncode)}")
    return proc.stdout


def list_cron_d(directory: str | Path = "/etc/cron.d") -> list[Path]:
    """Sorted regular files in ``directory``; missing directory gives an empty list."""
    path = Path(directory)
    if not path.is_dir():
        return []
    return sorted(candidate for candidate in path.iterdir() if candidate.is_file())


# --- Z4B: systemd timers -----------------------------------------------------------

_SHORTCUTS = {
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

_DOW_NAMES = {"SUN": 0, "MON": 1, "TUE": 2, "WED": 3, "THU": 4, "FRI": 5, "SAT": 6}

_DOW_NAME = r"(?:sun|mon|tue|wed|thu|fri|sat)"
_DOW_ELEMENT = rf"{_DOW_NAME}(?:\.\.{_DOW_NAME})?"
_DOW_LIST = rf"{_DOW_ELEMENT}(?:,{_DOW_ELEMENT})*"
_ELEMENT = r"(?:\d+(?:\.\.\d+)?|\*)(?:/\d+)?"
_ELEMENT_LIST = rf"{_ELEMENT}(?:,{_ELEMENT})*"
_DATA = rf"{_ELEMENT_LIST}-{_ELEMENT_LIST}-{_ELEMENT_LIST}"
_TIME = rf"{_ELEMENT_LIST}:{_ELEMENT_LIST}(?::{_ELEMENT_LIST})?"
_CALENDAR_RE = re.compile(
    rf"^(?=(?:{_DOW_LIST}\s+|{_DATA}\s+))"
    rf"(?:(?P<dow>{_DOW_LIST})\s+)?"
    rf"(?:(?P<data>{_DATA})\s+)?"
    rf"(?P<time>{_TIME})$",
    re.IGNORECASE,
)
_ON_CAL_RE = re.compile(r"OnCalendar=([^;\n]+)")


def _expand(element: str, lo: int, hi: int) -> list[int]:
    """Expand one grammar-valid element (``*``, number or range, optional step)."""
    head = element
    step = 1
    if "/" in element:
        head, _, step_text = element.partition("/")
        step = int(step_text)
    if head == "*":
        start, end = lo, hi
    elif ".." in head:
        start_text, _, end_text = head.partition("..")
        start, end = int(start_text), int(end_text)
    else:
        start = int(head)
        end = hi if "/" in element else start
    return list(range(start, end + 1, step))


def _expand_list(text: str, lo: int, hi: int) -> list[int]:
    """Expand a comma-separated element list into one flat list of values."""
    values: list[int] = []
    for element in text.split(","):
        values.extend(_expand(element, lo, hi))
    return values


def parse_on_calendar(text: str) -> tuple[Schedule | None, str | None]:
    """Parse an ``OnCalendar`` value; returns ``(Schedule, None)`` or ``(None, reason)``.

    Never raises. Supported: the systemd shortcuts (case-insensitive) and the
    calendar form ``[DOW ]DATA CZAS`` where DATA is ``YYYY-MM-DD``-style with
    ``*``, numbers, ``A..B`` ranges, steps and comma lists, and CZAS is
    ``HH:MM`` or ``HH:MM:SS``. The DATA part may be omitted when a weekday
    prefix is given (``Mon..Fri 09:00:00``), which leaves the date domain
    full. Seconds must be ``00`` or omitted; a weekday prefix together with a
    restricted day-of-month is rejected (systemd ANDs them, our ``next_runs``
    ORs, so we do not pretend to support it). The year component has no
    ``Schedule`` field and is ignored.
    """
    stripped = text.strip()
    shortcut = _SHORTCUTS.get(stripped.lower())
    if shortcut is not None:
        # The shortcut text is a plain cron expression, so parse_schedule sets
        # dom_star/dow_star the way the rest of the code expects: a monthly
        # timer restricted to day 1 must not look like an unrestricted day.
        return parse_schedule(shortcut), None
    match = _CALENDAR_RE.fullmatch(stripped)
    if match is None:
        return None, f"unsupported OnCalendar: {stripped}"
    dow_text = match.group("dow")
    data_text = match.group("data")
    time_text = match.group("time")
    dow_values: frozenset[int] = frozenset(range(7))
    if dow_text is not None:
        collected: set[int] = set()
        for element in dow_text.split(","):
            if ".." in element:
                left, _, right = element.partition("..")
                collected.update(range(_DOW_NAMES[left.upper()], _DOW_NAMES[right.upper()] + 1))
            else:
                collected.add(_DOW_NAMES[element.upper()])
        dow_values = frozenset(collected)
    if data_text is None:
        dom_star, month_text, dom_text = True, "*", "*"
    else:
        _, month_text, dom_text = data_text.split("-")
        dom_star = data_text == "*-*-*"
    if dow_text is not None and dom_text != "*":
        return None, "weekday with day-of-month is not supported"
    parts = time_text.split(":")
    if len(parts) == 3 and parts[2] != "00":
        return None, "seconds other than 00 are not supported"
    return (
        Schedule(
            minute=frozenset(_expand_list(parts[1], 0, 59)),
            hour=frozenset(_expand_list(parts[0], 0, 23)),
            dom=frozenset(_expand_list(dom_text, 1, 31)),
            month=frozenset(_expand_list(month_text, 1, 12)),
            dow=dow_values,
            dom_star=dom_star,
            dow_star=dow_text is None,
        ),
        None,
    )


def load_timers(
    run: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> list[Entry]:
    """Read systemd timers into Entry records via ``systemctl`` (Z4B).

    ``list-timers --all --output=json`` lists the units; each unit is then shown
    for its ``OnCalendar`` values and ``Persistent``. A failing ``show`` becomes
    an error Entry instead of stopping the listing. Times in the JSON are in
    microseconds and are ignored.
    """
    try:
        proc = run(
            ["systemctl", "list-timers", "--all", "--output=json"],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except FileNotFoundError as exc:  # no systemd in containers or on macOS
        raise SourceError("systemctl not found") from exc
    if proc.returncode != 0:
        stderr = (proc.stderr or "").strip()
        raise SourceError(f"systemctl list-timers failed: {stderr or proc.returncode}")
    stdout = proc.stdout
    if not stdout.strip():
        raise SourceError("systemctl list-timers returned nothing")
    entries: list[Entry] = []
    for timer in sorted(json.loads(stdout), key=lambda item: item["unit"]):
        unit: str = timer["unit"]
        proc = run(
            ["systemctl", "show", unit, "-p", "TimersCalendar", "-p", "Persistent"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        persistent = any(
            line.split("=", 1)[1].strip().lower() == "yes"
            for line in proc.stdout.splitlines()
            if line.startswith("Persistent=")
        )
        error: str | None = None
        if proc.returncode != 0:
            stderr = (proc.stderr or "").strip()
            error = f"systemctl show failed: {stderr or proc.returncode}"
            on_calendars: list[str] = []
        else:
            on_calendars = [value.strip() for value in _ON_CAL_RE.findall(proc.stdout)]
            if not on_calendars:
                error = "no OnCalendar"
        if error is not None:
            entries.append(
                Entry(
                    kind="timer",
                    source=f"timer:{unit}",
                    line_no=0,
                    raw=unit,
                    expr="",
                    schedule=None,
                    command=timer["activates"],
                    persistent=persistent,
                    error=error,
                )
            )
            continue
        for on_calendar in on_calendars:
            schedule, parse_error = parse_on_calendar(on_calendar)
            entries.append(
                Entry(
                    kind="timer",
                    source=f"timer:{unit}",
                    line_no=0,
                    raw=unit,
                    expr=on_calendar,
                    schedule=schedule,
                    command=timer["activates"],
                    on_calendar=on_calendar,
                    persistent=persistent,
                    error=parse_error,
                )
            )
    return entries
