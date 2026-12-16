"""Rule checks CRN001-CRN011 (Z5, Z6).

Pure functions: ``Entry -> Finding | None`` registered in ``RULES``, plus two
context rules (CRN006, CRN009) computed over a list of entries by ``check_all``
and one source-level rule (CRN011) computed over the raw crontab text. No I/O,
no dependencies, no secrets quoted in messages.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from cronopsy.next import NoRunError, next_runs
from cronopsy.sources import Entry

_ANCHOR = datetime(2026, 1, 1, tzinfo=UTC)


@dataclass(frozen=True)
class Finding:
    rule: str  # "CRN001" .. "CRN011"
    severity: str  # "error" | "warn" | "info"
    source: str
    line_no: int
    message: str


SEVERITIES: dict[str, str] = {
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

CHECK_IDS: tuple[str, ...] = (
    "CRN001",
    "CRN002",
    "CRN003",
    "CRN004",
    "CRN005",
    "CRN006",
    "CRN007",
    "CRN008",
    "CRN009",
    "CRN010",
    "CRN011",
)

RULE_TITLES: dict[str, str] = {
    "CRN001": "Invalid or unreachable schedule",
    "CRN002": "Unescaped % splits the command",
    "CRN003": "Unredirected output without MAILTO",
    "CRN004": 'MAILTO="" discards job output',
    "CRN005": "Schedule inside the 02:00 DST window",
    "CRN006": "Thundering herd on one minute",
    "CRN007": "Missing PATH or relative command path",
    "CRN008": "Dense schedule without flock",
    "CRN009": "Duplicate entry",
    "CRN010": "Persistent systemd timer",
    "CRN011": "Missing trailing newline",
}


def _crn001(entry: Entry) -> Finding | None:
    """Invalid expression, or one that never fires inside the search window."""
    if entry.schedule is None:
        return Finding(
            "CRN001",
            "error",
            entry.source,
            entry.line_no,
            f"invalid expression: {entry.error}",
        )
    if entry.schedule.reboot:
        return None  # @reboot has no schedule; next_runs is not called
    try:
        next_runs(entry.schedule, "UTC", _ANCHOR, 1)
    except NoRunError:
        return Finding("CRN001", "error", entry.source, entry.line_no, "expression never fires")
    return None


def _crn002(entry: Entry) -> Finding | None:
    """An unescaped ``%`` split the command; ``\\%`` is a literal percent."""
    if entry.stdin is not None:
        return Finding(
            "CRN002",
            "warn",
            entry.source,
            entry.line_no,
            "unescaped % splits the command; use \\% for a literal percent",
        )
    return None


def _redirected(command: str) -> bool:
    """True when the command contains ``>`` or ``|``."""
    return ">" in command or "|" in command


def _mailto(entry: Entry) -> str | None:
    """Value of ``MAILTO`` in ``entry.env``, or None when the name is absent."""
    for name, value in entry.env:
        if name == "MAILTO":
            return value
    return None


def _crn003(entry: Entry) -> Finding | None:
    """No MAILTO and no redirect: output goes nowhere the operator can see."""
    if _mailto(entry) is None and not _redirected(entry.command):
        return Finding(
            "CRN003",
            "warn",
            entry.source,
            entry.line_no,
            "output is not redirected and no mail recipient is set",
        )
    return None


def _crn004(entry: Entry) -> Finding | None:
    """MAILTO="" with no redirect silently discards job output."""
    if _mailto(entry) == "" and not _redirected(entry.command):
        return Finding(
            "CRN004",
            "warn",
            entry.source,
            entry.line_no,
            'MAILTO="" discards job output; failures stay silent',
        )
    return None


def _crn005(entry: Entry) -> Finding | None:
    """Hour 2 without the full 0..23 set sits in the DST gap/repeat window."""
    schedule = entry.schedule
    if schedule is None or schedule.reboot:
        return None
    if 2 in schedule.hour and schedule.hour != frozenset(range(24)):
        return Finding(
            "CRN005",
            "warn",
            entry.source,
            entry.line_no,
            "runs inside 02:00-03:00; DST changes can skip or repeat it",
        )
    return None


def _crn007_path(entry: Entry) -> Finding | None:
    """No PATH assignment: cron runs the job with a minimal environment."""
    if "PATH" not in dict(entry.env):
        return Finding(
            "CRN007",
            "info",
            entry.source,
            entry.line_no,
            "PATH is not set; cron runs jobs with a minimal environment",
        )
    return None


def _crn007_relative(entry: Entry) -> Finding | None:
    """First command token without ``/``: resolution depends on cron's PATH."""
    tokens = entry.command.split()
    if tokens and "/" not in tokens[0]:
        return Finding(
            "CRN007",
            "info",
            entry.source,
            entry.line_no,
            "command uses a relative path",
        )
    return None


def _crn008(entry: Entry) -> Finding | None:
    """Dense minutes without flock: a slow run can overlap the next one."""
    schedule = entry.schedule
    if schedule is None or not schedule.hour or not schedule.minute:
        return None
    minutes = sorted(schedule.minute)
    gaps = [later - earlier for earlier, later in itertools.pairwise(minutes)]
    gaps.append(60 - minutes[-1] + minutes[0])  # wrap-around gap
    if all(gap <= 5 for gap in gaps) and "flock" not in entry.command:
        return Finding(
            "CRN008",
            "warn",
            entry.source,
            entry.line_no,
            "runs every few minutes without flock; a slow run can overlap the next",
        )
    return None


def _crn010(entry: Entry) -> Finding | None:
    """Persistent=true timers replay missed runs after a reboot."""
    if entry.kind == "timer" and entry.persistent:
        return Finding(
            "CRN010",
            "warn",
            entry.source,
            entry.line_no,
            "Persistent=true replays missed runs after a reboot",
        )
    return None


RULES: tuple[Callable[[Entry], Finding | None], ...] = (
    _crn001,
    _crn002,
    _crn003,
    _crn004,
    _crn005,
    _crn007_path,
    _crn007_relative,
    _crn008,
    _crn010,
)


def check(entry: Entry) -> list[Finding]:
    """All single-entry rules for one entry, sorted by rule id."""
    findings = [finding for finding in (rule(entry) for rule in RULES) if finding is not None]
    findings.sort(key=lambda finding: finding.rule)
    return findings


def _crn006(entries: Sequence[Entry]) -> list[Finding]:
    """3+ entries sharing the exact same single (hour, minute): finding on each."""
    groups: dict[tuple[int, int], list[Entry]] = {}
    for entry in entries:
        schedule = entry.schedule
        if schedule is None or schedule.reboot:
            continue
        if len(schedule.hour) != 1 or len(schedule.minute) != 1:
            continue
        key = (next(iter(schedule.hour)), next(iter(schedule.minute)))
        groups.setdefault(key, []).append(entry)
    findings: list[Finding] = []
    for (hour, minute), group in groups.items():
        if len(group) < 3:
            continue
        message = f"{len(group)} jobs share {hour:02d}:{minute:02d}; thundering herd on one host"
        findings.extend(
            Finding("CRN006", "warn", entry.source, entry.line_no, message) for entry in group
        )
    return findings


def _crn009_key(entry: Entry) -> tuple[object, ...]:
    """Identity key for CRN009: schedule fields plus command, stdin, user and env.

    ``schedule is None`` (invalid expression) contributes ``None`` for the
    schedule part, so two broken entries with the same command are duplicates.
    """
    schedule = entry.schedule
    schedule_part: tuple[object, ...] | None = None
    if schedule is not None:
        schedule_part = (
            tuple(sorted(schedule.minute)),
            tuple(sorted(schedule.hour)),
            tuple(sorted(schedule.dom)),
            tuple(sorted(schedule.month)),
            tuple(sorted(schedule.dow)),
            schedule.dom_star,
            schedule.dow_star,
            schedule.reboot,
        )
    return (schedule_part, entry.command, entry.stdin, entry.user, entry.env)


def _crn009(entries: Sequence[Entry]) -> list[Finding]:
    """A repeat of an earlier entry's key: finding only on the duplicates.

    "First" is the input order; each duplicate points at the first entry with
    the same key, and the same pair is never reported twice.
    """
    first_seen: dict[tuple[object, ...], Entry] = {}
    findings: list[Finding] = []
    for entry in entries:
        key = _crn009_key(entry)
        first = first_seen.get(key)
        if first is not None:
            findings.append(
                Finding(
                    "CRN009",
                    "info",
                    entry.source,
                    entry.line_no,
                    f"duplicate of {first.source}:{first.line_no}",
                )
            )
        else:
            first_seen[key] = entry
    return findings


def check_trailing_newline(text: str, source: str) -> Finding | None:
    """A non-empty crontab without a trailing newline (CRN011)."""
    if not text or text.endswith("\n"):
        return None
    return Finding(
        "CRN011",
        "info",
        source,
        len(text.split("\n")),
        "crontab has no trailing newline; some crons ignore the last line",
    )


def check_all(entries: Sequence[Entry]) -> list[Finding]:
    """Per-entry findings plus context rules CRN006 and CRN009, sorted by
    (source, line_no, rule)."""
    findings: list[Finding] = []
    for entry in entries:
        findings.extend(check(entry))
    findings.extend(_crn006(entries))
    findings.extend(_crn009(entries))
    findings.sort(key=lambda finding: (finding.source, finding.line_no, finding.rule))
    return findings
