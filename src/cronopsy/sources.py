"""Read crontabs into ``Entry`` records (Z4).

Sources: plain text, files (user or system format) and ``crontab -l`` output.
This module only reads and parses; it decides no rule codes and computes no
next runs.
"""

from __future__ import annotations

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
    proc = run(["crontab", "-l"], capture_output=True, text=True, timeout=10)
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
