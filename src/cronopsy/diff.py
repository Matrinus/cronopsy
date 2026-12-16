"""Compare two crontabs entry by entry (Z6).

Whitespace-insensitive, multiset matching: formatting-only changes (extra
spaces, leading zeros, a macro vs its expanded form) produce no diff entry. A
schedule change with the same command/stdin/user/env is a ``changed`` pair;
everything else lands in ``added`` / ``removed``. Pure logic, no I/O.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from cronopsy.sources import Entry


@dataclass(frozen=True)
class DiffResult:
    added: tuple[Entry, ...]
    removed: tuple[Entry, ...]
    changed: tuple[tuple[Entry, Entry], ...]  # (old, new)


def _normalized_command(command: str) -> str:
    """Collapse all whitespace runs in ``command`` to single spaces."""
    return " ".join(command.split())


def _expr_key(entry: Entry) -> object:
    """Schedule identity: sorted field sets, or the stripped raw expr when
    the schedule could not be parsed."""
    schedule = entry.schedule
    if schedule is None:
        return entry.expr.strip()
    return (
        tuple(sorted(schedule.minute)),
        tuple(sorted(schedule.hour)),
        tuple(sorted(schedule.dom)),
        tuple(sorted(schedule.month)),
        tuple(sorted(schedule.dow)),
    )


def _identity(entry: Entry) -> tuple[object, ...]:
    """Full identity used for an exact (no-change) match."""
    return (
        _expr_key(entry),
        _normalized_command(entry.command),
        entry.stdin,
        entry.user,
        entry.env,
    )


def _std_identity(entry: Entry) -> tuple[object, ...]:
    """Identity without the schedule, used to detect a ``changed`` pair."""
    return (
        _normalized_command(entry.command),
        entry.stdin,
        entry.user,
        entry.env,
    )


def _first_unused(indices: list[int] | None, used: list[bool]) -> int | None:
    """First old index in ``indices`` not already consumed, or None."""
    for index in indices or ():
        if not used[index]:
            return index
    return None


def diff_entries(old: Sequence[Entry], new: Sequence[Entry]) -> DiffResult:
    """Multiset diff of ``old`` against ``new``.

    Each old entry is matched at most once: an exact identity match consumes it
    silently, a same-command schedule change consumes it as ``changed``, and
    leftover old entries are ``removed``. Unmatched new entries are ``added``.
    """
    identity_slots: dict[tuple[object, ...], list[int]] = {}
    std_slots: dict[tuple[object, ...], list[int]] = {}
    for index, entry in enumerate(old):
        identity_slots.setdefault(_identity(entry), []).append(index)
        std_slots.setdefault(_std_identity(entry), []).append(index)

    used = [False] * len(old)
    added: list[Entry] = []
    changed: list[tuple[Entry, Entry]] = []
    for entry in new:
        exact = _first_unused(identity_slots.get(_identity(entry)), used)
        if exact is not None:
            used[exact] = True
            continue
        schedule_change = _first_unused(std_slots.get(_std_identity(entry)), used)
        if schedule_change is not None:
            used[schedule_change] = True
            changed.append((old[schedule_change], entry))
            continue
        added.append(entry)

    removed = [entry for index, entry in enumerate(old) if not used[index]]
    return DiffResult(tuple(added), tuple(removed), tuple(changed))


def format_diff(result: DiffResult) -> str:
    """One line per change; ``"no changes"`` when the result is empty."""
    lines: list[str] = []
    for entry in result.removed:
        lines.append(f"- {entry.expr} | {entry.command}")
    for entry in result.added:
        lines.append(f"+ {entry.expr} | {entry.command}")
    for old, new in result.changed:
        lines.append(f"~ {old.expr} -> {new.expr} | {new.command}")
    if not lines:
        return "no changes"
    return "\n".join(lines)
