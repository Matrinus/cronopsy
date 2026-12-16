"""cronopsy command-line interface (Z6C): scan, explain, diff, rules.

The plain-text renderer and the ``--json`` output live in this module so
``main(argv)`` can be tested in-process. No colors, no ANSI escapes, no
dependencies. Exit codes: 0 = success / no findings, 1 = findings present
(error or warn, or info under ``--strict``), 2 = usage or read error.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import subprocess
import sys
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfoNotFoundError

from cronopsy import __version__
from cronopsy.diff import diff_entries, format_diff
from cronopsy.next import NoRunError, next_runs
from cronopsy.parse import CronError, parse_schedule
from cronopsy.rules import (
    CHECK_IDS,
    RULE_TITLES,
    SEVERITIES,
    Finding,
    check_all,
    check_trailing_newline,
)
from cronopsy.sources import (
    Entry,
    SourceError,
    list_cron_d,
    load_timers,
    parse_crontab_file,
    parse_crontab_text,
    read_user_crontab,
)

Run = Callable[..., subprocess.CompletedProcess[str]]

# Module-level paths so tests can point the system scan at temporary files.
_ETC_CRONTAB = "/etc/crontab"
_ETC_CRON_D = "/etc/cron.d"
_LOCALTIME = "/etc/localtime"


def local_zone_name(env: Mapping[str, str] | None = None) -> str:
    """Time zone name for ``explain`` defaults.

    ``TZ`` from ``env`` (default ``os.environ``) when set and non-empty;
    otherwise the part after ``zoneinfo/`` in the ``/etc/localtime`` symlink
    target when it contains ``zoneinfo/``; otherwise ``"UTC"``.
    """
    source: Mapping[str, str] = os.environ if env is None else env
    tz = source.get("TZ", "")
    if tz:
        return tz
    target = str(Path(_LOCALTIME).resolve())
    _, marker, rest = target.partition("zoneinfo/")
    return rest if marker else "UTC"


def _scan(args: argparse.Namespace, run: Run) -> int:
    """Scan the chosen source and render findings; 2 on usage/read errors."""
    if args.file is not None:
        try:
            text = Path(args.file).read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            print(f"cronopsy: error: {args.file}: {exc}", file=sys.stderr)
            return 2
        findings = check_all(parse_crontab_text(text, str(args.file)))
        trailing = check_trailing_newline(text, str(args.file))
        if trailing is not None:
            findings.append(trailing)
            findings.sort(key=lambda finding: (finding.source, finding.line_no, finding.rule))
    elif args.system:
        findings = check_all(_system_entries(run))
    else:
        user = getpass.getuser()
        try:
            text = read_user_crontab(user, run=run)
        except SourceError as exc:
            print(f"cronopsy: error: {exc}", file=sys.stderr)
            return 2
        findings = check_all(parse_crontab_text(text, f"crontab:{user}"))
    return _render_findings(findings, strict=args.strict, json_output=args.json)


def _system_entries(run: Run) -> list[Entry]:
    """Entries from /etc/crontab, /etc/cron.d files and systemd timers.

    Unreadable files become warnings, not exceptions; a failing timer source
    is a warning and the scan continues without timers.
    """
    entries: list[Entry] = []
    try:
        entries.extend(parse_crontab_file(_ETC_CRONTAB, system=True))
    except OSError as exc:
        print(f"warning: {_ETC_CRONTAB}: {exc}", file=sys.stderr)
    for path in list_cron_d(_ETC_CRON_D):
        try:
            entries.extend(parse_crontab_file(path, system=True))
        except OSError as exc:
            print(f"warning: {path}: {exc}", file=sys.stderr)
    try:
        entries.extend(load_timers(run=run))
    except SourceError as exc:
        print(f"warning: {exc}", file=sys.stderr)
    return entries


def _render_findings(findings: list[Finding], *, strict: bool, json_output: bool) -> int:
    """One line per finding plus a summary, or a single JSON document."""
    counts = {"error": 0, "warn": 0, "info": 0}
    for finding in findings:
        counts[finding.severity] += 1
    if json_output:
        document = {
            "version": 1,
            "findings": [
                {
                    "rule": finding.rule,
                    "severity": finding.severity,
                    "source": finding.source,
                    "line_no": finding.line_no,
                    "message": finding.message,
                }
                for finding in findings
            ],
            "counts": counts,
        }
        print(json.dumps(document, sort_keys=True))
    else:
        for finding in findings:
            print(
                f"{finding.source}:{finding.line_no}  {finding.rule}"
                f"  {finding.severity}  {finding.message}"
            )
        print()
        if findings:
            print(
                f"{len(findings)} findings: {counts['error']} error,"
                f" {counts['warn']} warn, {counts['info']} info"
            )
        else:
            print("no findings")
    if counts["error"] or counts["warn"] or (strict and counts["info"]):
        return 1
    return 0


def _explain(args: argparse.Namespace) -> int:
    """Next runs for one cron expression."""
    try:
        schedule = parse_schedule(args.expr)
    except CronError as exc:
        print(f"cronopsy: error: {exc}", file=sys.stderr)
        return 2
    tz = args.tz or local_zone_name()
    try:
        runs = next_runs(schedule, tz, datetime.now(UTC), args.count)
    except (NoRunError, ZoneInfoNotFoundError, ValueError) as exc:
        print(f"cronopsy: error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        document = {
            "expr": args.expr,
            "tz": tz,
            "runs": [moment.isoformat() for moment in runs],
        }
        print(json.dumps(document, sort_keys=True))
    else:
        for moment in runs:
            print(moment.isoformat())
    return 0


def _diff(args: argparse.Namespace) -> int:
    """Diff two crontab files."""
    try:
        old = parse_crontab_file(args.A)
        new = parse_crontab_file(args.B)
    except OSError as exc:
        print(f"cronopsy: error: {exc}", file=sys.stderr)
        return 2
    result = diff_entries(old, new)
    if args.json:
        document = {
            "added": [{"expr": entry.expr, "command": entry.command} for entry in result.added],
            "removed": [{"expr": entry.expr, "command": entry.command} for entry in result.removed],
            "changed": [
                {"old": previous.expr, "new": current.expr, "command": current.command}
                for previous, current in result.changed
            ],
        }
        print(json.dumps(document, sort_keys=True))
    else:
        print(format_diff(result))
    return 0


def _rules(args: argparse.Namespace) -> int:
    """List the rule registry: id, severity, title."""
    if args.json:
        document = [
            {"id": rule_id, "severity": SEVERITIES[rule_id], "title": RULE_TITLES[rule_id]}
            for rule_id in CHECK_IDS
        ]
        print(json.dumps(document, sort_keys=True))
    else:
        for rule_id in CHECK_IDS:
            print(f"{rule_id}  {SEVERITIES[rule_id]}  {RULE_TITLES[rule_id]}")
    return 0


def main(argv: list[str] | None = None, run: Run = subprocess.run) -> int:
    parser = argparse.ArgumentParser(prog="cronopsy", add_help=False)
    parser.add_argument("--version", action="store_true")
    subparsers = parser.add_subparsers(dest="command")

    scan_parser = subparsers.add_parser("scan")
    scan_parser.add_argument("--file")
    scan_parser.add_argument("--system", action="store_true")
    scan_parser.add_argument("--json", action="store_true")
    scan_parser.add_argument("--strict", action="store_true")

    explain_parser = subparsers.add_parser("explain")
    explain_parser.add_argument("expr", metavar="EXPR")
    explain_parser.add_argument("--tz")
    explain_parser.add_argument("--count", type=int, default=10)
    explain_parser.add_argument("--json", action="store_true")

    diff_parser = subparsers.add_parser("diff")
    diff_parser.add_argument("A", metavar="A")
    diff_parser.add_argument("B", metavar="B")
    diff_parser.add_argument("--json", action="store_true")

    rules_parser = subparsers.add_parser("rules")
    rules_parser.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    if args.version:
        print(f"cronopsy {__version__}")
        return 0
    if args.command == "scan":
        return _scan(args, run)
    if args.command == "explain":
        return _explain(args)
    if args.command == "diff":
        return _diff(args)
    if args.command == "rules":
        return _rules(args)
    print("cronopsy: error: no arguments given", file=sys.stderr)
    return 2
