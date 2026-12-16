"""Z6 tests: diff_entries and format_diff (cases 6-7 from docs/zadania.md)."""

from __future__ import annotations

from cronopsy.diff import DiffResult, diff_entries, format_diff
from cronopsy.parse import parse_schedule
from cronopsy.sources import Entry, parse_crontab_text


def _entry(
    expr: str,
    command: str,
    *,
    stdin: str | None = None,
    user: str | None = None,
    env: tuple[tuple[str, str], ...] = (),
) -> Entry:
    return Entry(
        source="t",
        line_no=1,
        raw=expr,
        expr=expr,
        schedule=parse_schedule(expr),
        command=command,
        stdin=stdin,
        user=user,
        env=env,
    )


def test_diff_cases() -> None:
    """Case 6: whitespace change -> none; schedule change -> changed; new -> added; gone -> removed."""
    # Whitespace between tokens collapses away -> no entry.
    old = [_entry("0 3 * * *", "/bin/job --quiet")]
    new = [_entry("0 3 * * *", "/bin/job    --quiet")]
    result = diff_entries(old, new)
    assert result == DiffResult(added=(), removed=(), changed=())

    # Same command, different schedule -> a changed pair.
    old = [_entry("0 3 * * *", "/bin/job")]
    new = [_entry("0 4 * * *", "/bin/job")]
    result = diff_entries(old, new)
    assert result.added == ()
    assert result.removed == ()
    assert result.changed == ((old[0], new[0]),)

    # An extra entry in new -> added.
    old = [_entry("0 3 * * *", "/bin/job")]
    new = [_entry("0 3 * * *", "/bin/job"), _entry("0 9 * * *", "/bin/extra")]
    result = diff_entries(old, new)
    assert result.added == (new[1],)
    assert result.removed == ()
    assert result.changed == ()

    # An entry missing from new -> removed.
    old = [_entry("0 3 * * *", "/bin/job"), _entry("0 5 * * *", "/bin/old")]
    new = [_entry("0 3 * * *", "/bin/job")]
    result = diff_entries(old, new)
    assert result.added == ()
    assert result.removed == (old[1],)
    assert result.changed == ()

    # An expression that could not be parsed still diffs by its raw expr text.
    old = parse_crontab_text("61 * * * * /bin/job\n", "t")
    assert diff_entries(old, []).removed == tuple(old)


def test_diff_multiset_and_format() -> None:
    """Case 7: two identical old + one identical new -> one removed; format_diff lines."""
    identical = _entry("0 3 * * *", "/bin/job")
    old = [identical, identical]
    new = [identical]
    result = diff_entries(old, new)
    assert len(result.removed) == 1
    assert result.added == ()
    assert result.changed == ()

    # A diff that produces a removed, an added and a changed line at once.
    old = [
        _entry("0 3 * * *", "/bin/job"),
        _entry("0 3 * * *", "/bin/old"),
        _entry("0 5 * * *", "/bin/job"),
    ]
    new = [
        _entry("0 3 * * *", "/bin/job"),
        _entry("0 4 * * *", "/bin/job"),
        _entry("0 9 * * *", "/bin/new"),
    ]
    result = diff_entries(old, new)
    assert format_diff(result) == (
        "- 0 3 * * * | /bin/old\n+ 0 9 * * * | /bin/new\n~ 0 5 * * * -> 0 4 * * * | /bin/job"
    )

    # No changes at all -> the literal string.
    same = [_entry("0 3 * * *", "/bin/job")]
    assert format_diff(diff_entries(same, same)) == "no changes"
