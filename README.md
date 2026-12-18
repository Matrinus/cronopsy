# cronopsy

**Static analysis for crontabs and systemd timers.** Catch the failures that
happen quietly, at 3 a.m., for six months.

## Why

Cron does not validate anything: `crontab.guru` translates an expression but
knows nothing about your machine, so the classic failures stay invisible —
`MAILTO=""` swallowing half a year of silent errors, an unescaped `%`
truncating a command, a job scheduled inside the DST window, six jobs sharing
one minute on a single VPS, a timer with `Persistent=true` replaying fourteen
missed runs after a reboot. `cronopsy` reads the whole schedule — a file, the
user's crontab, or a whole system — and tells you what will break **before**
it breaks. It is a linter, not a watcher: pure rules, no daemon, no network.

## What it does

```bash
cronopsy scan                        # current user's crontab
cronopsy scan --system               # /etc/crontab, /etc/cron.d/* and systemd timers
cronopsy scan --file deploy.crontab  # any file, e.g. in CI
cronopsy scan --file deploy.crontab --json --strict
cronopsy explain "0 3 * * 1"         # next runs in your timezone, DST-safe
cronopsy explain "0 3 * * 1" --tz Europe/Warsaw --count 3
cronopsy diff old.crontab new.crontab
cronopsy rules                       # all checks with severity and rationale
```

`--json` output is stable and sorted for CI and dashboards; `--strict` also
fails on `info` findings.

## Install

There is no PyPI release yet — install from the repository:

```bash
python -m pip install "cronopsy @ git+https://github.com/Matrinus/cronopsy"
```

PyPI release tracked in Z8. Until the package is in the index, pipx cannot
install it either — use the git URL above.

## Docker

```bash
docker build -t cronopsy .
docker run --rm -v "$PWD":/w cronopsy scan --file /w/crontab
docker run --rm -v /etc/cron.d:/etc/cron.d:ro cronopsy scan --system
```

Inside the container `--system` sees only what is mounted into it: the alpine
image ships no `systemctl` and no `crontab -l`, so the default container use
is `--file` or a mounted `/etc/cron.d` (read-only, as above).

## Sample output

Real run of `cronopsy scan --file tests/fixtures/cron/user.crontab` (exit 1):

```
tests/fixtures/cron/user.crontab:5  CRN004  warn  MAILTO="" discards job output; failures stay silent
tests/fixtures/cron/user.crontab:5  CRN008  warn  runs every few minutes without flock; a slow run can overlap the next
tests/fixtures/cron/user.crontab:6  CRN004  warn  MAILTO="" discards job output; failures stay silent
tests/fixtures/cron/user.crontab:6  CRN005  warn  runs inside 02:00-03:00; DST changes can skip or repeat it
tests/fixtures/cron/user.crontab:7  CRN002  warn  unescaped % splits the command; use \% for a literal percent
tests/fixtures/cron/user.crontab:8  CRN004  warn  MAILTO="" discards job output; failures stay silent
tests/fixtures/cron/user.crontab:9  CRN001  error  invalid expression: minute: value 61 out of range 0..59
tests/fixtures/cron/user.crontab:9  CRN004  warn  MAILTO="" discards job output; failures stay silent
tests/fixtures/cron/user.crontab:10  CRN001  error  invalid expression: expr: expected 5 fields, got 0
tests/fixtures/cron/user.crontab:10  CRN004  warn  MAILTO="" discards job output; failures stay silent
tests/fixtures/cron/user.crontab:10  CRN011  info  crontab has no trailing newline; some crons ignore the last line

11 findings: 2 error, 8 warn, 1 info
```

The same scan with `--json` (shortened — two of the eleven findings shown,
counts unchanged):

```json
{"counts": {"error": 2, "info": 1, "warn": 8}, "findings": [
  {"line_no": 5, "message": "MAILTO=\"\" discards job output; failures stay silent", "rule": "CRN004", "severity": "warn", "source": "tests/fixtures/cron/user.crontab"},
  {"line_no": 5, "message": "runs every few minutes without flock; a slow run can overlap the next", "rule": "CRN008", "severity": "warn", "source": "tests/fixtures/cron/user.crontab"}
], "version": 1}
```

## Rules (v0.1)

| id | severity | title | docs |
|----|----------|-------|------|
| CRN001 | error | Invalid or unreachable schedule | [CRN001.md](docs/checks/CRN001.md) |
| CRN002 | warn | Unescaped % splits the command | [CRN002.md](docs/checks/CRN002.md) |
| CRN003 | warn | Unredirected output without MAILTO | [CRN003.md](docs/checks/CRN003.md) |
| CRN004 | warn | MAILTO="" discards job output | [CRN004.md](docs/checks/CRN004.md) |
| CRN005 | warn | Schedule inside the 02:00 DST window | [CRN005.md](docs/checks/CRN005.md) |
| CRN006 | warn | Thundering herd on one minute | [CRN006.md](docs/checks/CRN006.md) |
| CRN007 | info | Missing PATH or relative command path | [CRN007.md](docs/checks/CRN007.md) |
| CRN008 | warn | Dense schedule without flock | [CRN008.md](docs/checks/CRN008.md) |
| CRN009 | info | Duplicate entry | [CRN009.md](docs/checks/CRN009.md) |
| CRN010 | warn | Persistent systemd timer | [CRN010.md](docs/checks/CRN010.md) |
| CRN011 | info | Missing trailing newline | [CRN011.md](docs/checks/CRN011.md) |

Each rule page has a bad and a good example.

## Exit codes

| code | meaning |
|------|---------|
| 0 | clean: no findings (or `explain` / `diff` / `rules` completed) |
| 1 | findings present: error or warn; `--strict` also fails on info |
| 2 | usage or read error |

## What it does not detect

- Expressions using `L`, `W` or `#` — the parser rejects them (exit 2) instead
  of guessing an interpretation.
- Differences between cron implementations (vixie/cronie/busybox): only where
  a rule says so, e.g. CRN011 marks the trailing-newline behaviour as
  implementation-dependent rather than an error.
- Kubernetes CronJob and Windows Task Scheduler — only crontabs and systemd
  timers.
- Analysis of logs or journal for real runs (that is v0.2 territory).
- CRN005, CRN006 and CRN008 are heuristics (DST window, thundering herd,
  missing flock), not certainties.

## CI usage

### GitHub Action

```yaml
steps:
  - uses: actions/checkout@v4
  - uses: Matrinus/cronopsy@v0.1.0
    with:
      file: deploy.crontab
      strict: "true"
```

| input | default | meaning |
|-------|---------|---------|
| `file` | `""` | path to a crontab file to scan; empty means no file scan |
| `system` | `"false"` | `"true"` scans the runner's crontab and systemd timers |
| `strict` | `"true"` | `"true"` also fails the job on `info` findings |

The step fails when `cronopsy scan` exits 1 (findings present). With
`system: "true"` the action scans the runner's own crontab and systemd
timers. At least one of `file`/`system` must be set; otherwise the step
exits 2 with an error.

Or run the CLI directly:

```yaml
steps:
  - name: lint deploy crontab
    run: cronopsy scan --file deploy.crontab --json --strict
```

`--json` gives machines a stable, sorted document; `--strict` makes even
`info` findings fail the job; exit code 1 fails the step.

## Status

**Status: v0.1.0 (pre-release)** — the parser, the 11 rules CRN001–CRN011,
the `scan`/`explain`/`diff`/`rules` CLI with `--json`, and the crontab diff
are implemented and covered by tests; there is no PyPI release yet.