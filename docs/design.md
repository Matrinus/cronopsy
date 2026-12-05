# Design notes

## Decisions

**Own cron parser, no croniter.** The parser is the product: it must validate,
explain and compute next runs deterministically across DST. `croniter` hides the
timezone handling we need to test, and pulls a dependency into a tool whose selling
point is "install and run".

**Injected clock.** `next_runs(expr, tz, now)` takes `now` as an argument. Tests pin
the clock and assert exact timestamps, including the two DST transitions per year.

**Iterate by minute, not by field arithmetic.** One loop with bitmasks is slower in
theory and far easier to prove correct: month/day/hour/minute filters are applied to
a real `datetime` in the target zone, so DST gaps and repeats fall out of the model
instead of being special-cased. Measured: >10k evaluations/second, which is plenty.

**Rules are pure functions.** `Entry -> Finding | None`, registered in a list.
Adding a check never touches the parser, the renderer or other checks; a false
positive is fixed with a fixture and a test.

**Conservative severities.** `error` is reserved for expressions that can never fire
(e.g. `0 0 31 2 *`). Everything that depends on the cron implementation (`%`
handling, trailing newline, DST behaviour) is `info`/`warn` and says so in the text.
Trust is lost the first time a linter cries wolf.

**No runtime monitoring.** Reading the journal for real execution times is a v0.2
feature with an explicit `--journal` flag; the default `scan` stays static and
side-effect free.

## Rejected alternatives

- *Shelling out to `crontab.guru`* — network, no context, no machine awareness.
- *Parsing `systemctl` text output* — `--output=json` exists and is stable.
- *Auto-fixing crontabs* — editing a schedule on a production host is not a linter's
  job; `--fix` is limited to generating a suggested diff.
- *Treating DST as an error* — many systems are fine with it; the finding explains
  the risk and the two possible behaviours.

## Known limits

- Cron implementation differences (vixie, cronie, busybox) are documented, not detected.
- `scan --system` needs read access to spool directories; without it the section is
  skipped with a warning.
- Journal-based runtime checks require systemd and read permissions (v0.2).
