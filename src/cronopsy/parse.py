"""Pure cron expression parser and command splitter (Z2).

No I/O, no third-party dependencies. Five fields (minute hour dom month dow),
vixie-style element forms, macros, and the ``%`` command/stdin separator.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_NUMBER = re.compile(r"\d+")

_MONTH_NAMES = {
    "JAN": 1,
    "FEB": 2,
    "MAR": 3,
    "APR": 4,
    "MAY": 5,
    "JUN": 6,
    "JUL": 7,
    "AUG": 8,
    "SEP": 9,
    "OCT": 10,
    "NOV": 11,
    "DEC": 12,
}

_DOW_NAMES = {"SUN": 0, "MON": 1, "TUE": 2, "WED": 3, "THU": 4, "FRI": 5, "SAT": 6}

_MACROS = {
    "@yearly": "0 0 1 1 *",
    "@annually": "0 0 1 1 *",
    "@monthly": "0 0 1 * *",
    "@weekly": "0 0 * * 0",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@hourly": "0 * * * *",
}


class CronError(ValueError):
    """Raised for an invalid expression or command separator."""

    def __init__(self, field: str, reason: str) -> None:
        super().__init__(f"{field}: {reason}")
        self.field = field
        self.reason = reason


@dataclass(frozen=True)
class Schedule:
    minute: frozenset[int]
    hour: frozenset[int]
    dom: frozenset[int]
    month: frozenset[int]
    dow: frozenset[int]  # 0 = Sunday .. 6 = Saturday
    dom_star: bool  # dom field was exactly "*"
    dow_star: bool  # dow field was exactly "*"
    reboot: bool = False  # @reboot: empty sets, no time fields


def _resolve(token: str, lo: int, hi: int, names: dict[str, int] | None, field: str) -> int:
    """Resolve a name or plain number to an int within ``lo..hi``."""
    if names is not None and token.upper() in names:
        return names[token.upper()]
    if not _NUMBER.fullmatch(token):
        raise CronError(field, f"bad value '{token}'")
    value = int(token)
    if not lo <= value <= hi:
        raise CronError(field, f"value {value} out of range {lo}..{hi}")
    return value


def _parse_element(
    el: str, lo: int, hi: int, names: dict[str, int] | None, field: str
) -> list[int]:
    """Expand one comma-separated element into a list of field values."""
    if el == "":
        raise CronError(field, "empty list element")
    step = 1
    head = el
    if "/" in el:
        head, _, step_text = el.partition("/")
        if not _NUMBER.fullmatch(step_text):
            raise CronError(field, f"bad step '{step_text}' in '{el}'")
        step = int(step_text)
        if step < 1 or step > hi:
            raise CronError(field, f"step {step} outside 1..{hi}")
    if head == "*":
        start, end = lo, hi
    elif "-" in head:
        left_text, _, right_text = head.partition("-")
        start = _resolve(left_text, lo, hi, names, field)
        end = _resolve(right_text, lo, hi, names, field)
        if start > end:
            raise CronError(field, f"reversed range '{start}-{end}'")
    else:
        start = _resolve(head, lo, hi, names, field)
        end = hi if "/" in el else start
    return list(range(start, end + 1, step))


def _parse_field(
    text: str, lo: int, hi: int, names: dict[str, int] | None, field: str
) -> tuple[frozenset[int], bool]:
    """Parse one field; returns (values, star_flag)."""
    star = text == "*"
    values: set[int] = set(range(lo, hi + 1)) if star else set()
    if not star:
        for el in text.split(","):
            values.update(_parse_element(el, lo, hi, names, field))
    if field == "dow":
        values = {value % 7 for value in values}  # 7 folds onto Sunday (0)
    return frozenset(values), star


def parse_schedule(expr: str) -> Schedule:
    """Parse a five-field cron expression (or macro) into a Schedule."""
    tokens = expr.split()
    if any(token.startswith("@") for token in tokens):
        offender = next(token for token in tokens if token.startswith("@"))
        if len(tokens) != 1:
            raise CronError("expr", f"macro '{offender}' must be the only field")
        name = tokens[0].lower()
        if name == "@reboot":
            return Schedule(
                frozenset(),
                frozenset(),
                frozenset(),
                frozenset(),
                frozenset(),
                dom_star=False,
                dow_star=False,
                reboot=True,
            )
        macro = _MACROS.get(name)
        if macro is None:
            raise CronError("expr", f"unknown macro '{tokens[0]}'")
        return parse_schedule(macro)
    if len(tokens) != 5:
        raise CronError("expr", f"expected 5 fields, got {len(tokens)}")
    minute, _ = _parse_field(tokens[0], 0, 59, None, "minute")
    hour, _ = _parse_field(tokens[1], 0, 23, None, "hour")
    dom, dom_star = _parse_field(tokens[2], 1, 31, None, "dom")
    month, _ = _parse_field(tokens[3], 1, 12, _MONTH_NAMES, "month")
    dow, dow_star = _parse_field(tokens[4], 0, 7, _DOW_NAMES, "dow")
    return Schedule(minute, hour, dom, month, dow, dom_star, dow_star)


def split_command(text: str) -> tuple[str, str | None]:
    """Split ``text`` at the first unescaped ``%`` into (command, stdin).

    ``\\%`` is a literal percent sign; any other backslash is kept verbatim.
    """
    command_chars: list[str] = []
    stdin_chars: list[str] = []
    in_stdin = False
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text) and text[i + 1] == "%":
            (stdin_chars if in_stdin else command_chars).append("%")
            i += 2
            continue
        if ch == "%":
            if in_stdin:
                stdin_chars.append("%")
            else:
                in_stdin = True
            i += 1
            continue
        (stdin_chars if in_stdin else command_chars).append(ch)
        i += 1
    return "".join(command_chars).strip(), "".join(stdin_chars).strip() or None
