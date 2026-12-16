"""Z2 tests: cron expression parser and command splitter (from docs/zadania.md)."""

import ast
import json
from pathlib import Path

import pytest

from cronopsy import parse as parse_module
from cronopsy.parse import CronError, parse_schedule, split_command

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "cases_parse.json"


def _cases() -> list[dict]:
    return json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))


def test_fixture_cases() -> None:
    """Every fixture case: valid -> exact sets/flags; invalid -> CronError field."""
    for case in _cases():
        expr = case["expr"]
        if case["valid"]:
            schedule = parse_schedule(expr)
            assert schedule.minute == frozenset(case["minute"])
            assert schedule.hour == frozenset(case["hour"])
            assert schedule.dom == frozenset(case["dom"])
            assert schedule.month == frozenset(case["month"])
            assert schedule.dow == frozenset(case["dow"])
            assert schedule.dom_star is case["dom_star"]
            assert schedule.dow_star is case["dow_star"]
            assert schedule.reboot is case["reboot"]
        else:
            with pytest.raises(CronError) as exc_info:
                parse_schedule(expr)
            assert exc_info.value.field == case["field"]


def test_fixture_shape() -> None:
    """120 records, required keys per record, sorted/unique value lists."""
    cases = _cases()
    assert len(cases) == 120
    for case in cases:
        if case["valid"]:
            assert set(case) == {
                "expr",
                "valid",
                "minute",
                "hour",
                "dom",
                "month",
                "dow",
                "dom_star",
                "dow_star",
                "reboot",
            }
            for key in ("minute", "hour", "dom", "month", "dow"):
                values = case[key]
                assert values == sorted(values)
                assert len(values) == len(set(values))
        else:
            assert set(case) == {"expr", "valid", "field"}


def test_macro_equivalence() -> None:
    assert parse_schedule("@yearly") == parse_schedule("0 0 1 1 *")
    assert parse_schedule("@annually") == parse_schedule("0 0 1 1 *")
    assert parse_schedule("@monthly") == parse_schedule("0 0 1 * *")
    assert parse_schedule("@weekly") == parse_schedule("0 0 * * 0")
    assert parse_schedule("@daily") == parse_schedule("0 0 * * *")
    assert parse_schedule("@midnight") == parse_schedule("0 0 * * *")
    assert parse_schedule("@hourly") == parse_schedule("0 * * * *")
    assert parse_schedule("@reboot").reboot is True


def test_sunday() -> None:
    assert parse_schedule("0 0 * * 7") == parse_schedule("0 0 * * 0")
    assert parse_schedule("0 0 * * 5-7").dow == frozenset({5, 6, 0})
    assert parse_schedule("0 0 * * 0-7").dow == frozenset(range(7))


def test_star_flags() -> None:
    schedule = parse_schedule("0 0 * * *")
    assert schedule.dom_star is True
    assert schedule.dow_star is True
    assert parse_schedule("0 0 */2 * *").dom_star is False
    assert parse_schedule("0 0 1-31 * *").dom_star is False
    assert parse_schedule("0 0 * * 0").dow_star is False
    with pytest.raises(CronError):
        parse_schedule("0 0 ? * *")


def test_split_command() -> None:
    assert split_command("date +\\%Y") == ("date +%Y", None)
    assert split_command("echo hi%cat") == ("echo hi", "cat")
    assert split_command("echo a\\%b%c\\%d") == ("echo a%b", "c%d")
    assert split_command("echo 100%%") == ("echo 100", "%")
    assert split_command("   spaced   ") == ("spaced", None)


def test_str_and_purity() -> None:
    assert str(CronError("minute", "bad")) == "minute: bad"
    tree = ast.parse(Path(parse_module.__file__).read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    assert not imported & {"socket", "subprocess", "pathlib"}
