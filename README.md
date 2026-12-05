# cronopsy

**Static analysis for crontabs and systemd timers.** Catch the failures that
happen quietly, at 3 a.m., for six months.

> **Status: v0.1 in development.** The rules and CLI below are the specification
> being implemented (see [`docs/zadania.md`](docs/zadania.md)).

## Why

Cron does not validate anything. `crontab.guru` translates an expression but
knows nothing about your machine. So the classic failures stay invisible:

- `MAILTO=""` — the job has been failing nightly for half a year;
- `date +%Y` in a command without `\%` — cron truncates the command in the middle;
- a job at `0 3 * * *` on a UTC box while you think in local time;
- a job scheduled inside the DST window (02:00–03:00) that fires twice or not at all;
- six jobs at the same minute on one VPS — a thundering herd that times everything out;
- a timer with `Persistent=true` replaying fourteen missed runs after a reboot.

`cronopsy` reads the whole schedule of a host and tells you what will break **before**
it breaks.

## What it does

```bash
cronopsy scan                       # current user's crontab
cronopsy scan --system              # /etc/crontab, /etc/cron.d/*, systemd timers
cronopsy scan --file deploy/crontab # any file, e.g. in CI
cronopsy explain "0 3 * * 1"        # next 10 runs in your timezone, DST-safe
cronopsy diff old.crontab new.crontab
cronopsy rules                      # all checks with severity and rationale
```

```
/etc/cron.d/backup:3  CRN002  warn   unescaped % truncates the command
                                  fix: use \% (cron treats % as "end of command")
/etc/cron.d/backup:3  CRN003  warn   output not redirected, MAILTO is empty
```

Exit codes: `0` clean, `1` warnings/errors (`--strict` also fails on info),
`2` usage or read error. `--json` is stable and sorted, for CI and dashboards.

## Rules (v0.1)

| id | severity | detects |
|---|---|---|
| CRN001 | error | invalid or unreachable expression (`*/0`, minute 61, Feb 31) |
| CRN002 | warn | unescaped `%` in the command |
| CRN003 | warn | no output redirection and no mail recipient |
| CRN004 | warn | `MAILTO=""` on a job that can fail |
| CRN005 | warn | job inside the DST window (double fire or skip) |
| CRN006 | warn | 3+ jobs in the same minute (thundering herd) |
| CRN007 | info | relative command path / no `PATH` set |
| CRN008 | warn | overlapping runs without `flock` |
| CRN009 | info | duplicate entry |
| CRN010 | warn | systemd `Persistent=true` replaying missed runs |
| CRN011 | info | crontab without a trailing newline (implementation-dependent) |

Each rule has a page in `docs/checks/` with a bad and a good example.

## Design in one paragraph

The cron parser and the next-run calculator are pure functions with an injected
clock — no `croniter`, no hidden `datetime.now()`. That makes DST behaviour testable
to the minute and lets `scan` run in milliseconds. Every rule is a pure
`Entry -> Finding | None` function, so a false positive is a one-line regression test.
Severities are deliberately conservative: `error` only for expressions that
mathematically never fire.

## What it does not do

- It does not watch executions (that is a monitoring service, not a linter).
- It does not edit your crontabs.
- No Kubernetes CronJob, no Windows Task Scheduler.
- Behaviour of `%`, DST and trailing newlines depends on the cron implementation;
  those findings are marked as such, not as errors.

## Roadmap

- **v0.1** — parser, `explain`, 11 rules, `diff`, JSON, Docker.
- **v0.2** — `scan --ssh HOST`, journal integration (real runtimes instead of heuristics).
- **v0.3** — Ansible/K8s sources, SARIF, `--fix` for safe cases.
- **v0.4** — a one-file HTML "cron map" of the whole week.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Each rule is an isolated, well-tested
module — `good first issue` is a real entry point here.

## License

MIT.
