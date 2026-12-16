# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-16

### Added

- Cron expression parser for the five-field format, with explicit rejection of
  unsupported tokens (`L`, `W`, `#`) instead of guessing an interpretation.
- `next_runs` schedule evaluation that is DST-safe across timezone changes.
- Sources: crontab files (`--file`), the current user's crontab
  (`crontab -l`) and systemd timers (`systemctl list-timers` / `show`).
- The 11 rules CRN001-CRN011: invalid schedules, unescaped `%`, unredirected
  output without MAILTO, `MAILTO=""` discarding output, the 02:00 DST window,
  thundering herd on one minute, missing PATH or relative command path, dense
  schedules without flock, duplicate entries, persistent systemd timers and
  missing trailing newlines.
- `diff` for comparing two crontabs line by line.
- CLI commands `scan`, `explain`, `diff` and `rules`.
- `--json` output: a stable, sorted machine-readable document for CI and
  dashboards.
- `--strict` mode: fails on `info` findings as well, not just `error`/`warn`.