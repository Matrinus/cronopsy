"""Rule checks CRN001-CRN006 (Z5).

Pure functions: ``Entry -> Finding | None`` registered in ``RULES``, plus one
context rule (CRN006) computed over a list of entries by ``check_all``. No
I/O, no dependencies, no secrets quoted in messages.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from cronopsy.next import NoRunError, next_runs
from cronopsy.sources import Entry

_ANCHOR = datetime(2026, 1, 1, tzinfo=UTC)


@dataclass(frozen=True)
class Finding:
    rule: str  # "CRN001" .. "CRN006"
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
}

CHECK_IDS: tuple[str, ...] = ("CRN001", "CRN002", "CRN003", "CRN004", "CRN005", "CRN006")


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


RULES: tuple[Callable[[Entry], Finding | None], ...] = (
    _crn001,
    _crn002,
    _crn003,
    _crn004,
    _crn005,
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


def check_all(entries: Sequence[Entry]) -> list[Finding]:
    """Per-entry findings plus context rule CRN006, sorted by (source, line_no, rule)."""
    findings: list[Finding] = []
    for entry in entries:
        findings.extend(check(entry))
    findings.extend(_crn006(entries))
    findings.sort(key=lambda finding: (finding.source, finding.line_no, finding.rule))
    return findings
