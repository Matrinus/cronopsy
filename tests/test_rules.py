"""Z5 tests: rules CRN001-CRN006 and the registry (from docs/zadania.md)."""

from __future__ import annotations

from pathlib import Path

from cronopsy.rules import CHECK_IDS, SEVERITIES, Finding, check, check_all
from cronopsy.sources import Entry, parse_crontab_text

SOURCE = "crontab:tester"
DOCS_CHECKS = Path(__file__).resolve().parents[1] / "docs" / "checks"


def _entries(text: str, source: str = SOURCE) -> list[Entry]:
    return parse_crontab_text(text, source)


def _of_rule(entries: list[Entry], index: int, rule_id: str) -> list[Finding]:
    return [finding for finding in check(entries[index]) if finding.rule == rule_id]


def test_crn001_invalid_and_unreachable() -> None:
    """Case 1: invalid -> error; Feb 31 -> "expression never fires"; good and @reboot -> brak."""
    entries = _entries("61 * * * * /x\n0 0 31 2 * /x\n0 3 * * * /x\n@reboot /x")
    invalid = _of_rule(entries, 0, "CRN001")
    assert len(invalid) == 1
    assert invalid[0].severity == "error"
    assert invalid[0].message == f"invalid expression: {entries[0].error}"
    assert [finding.message for finding in _of_rule(entries, 1, "CRN001")] == [
        "expression never fires"
    ]
    assert _of_rule(entries, 2, "CRN001") == []
    assert _of_rule(entries, 3, "CRN001") == []


def test_crn002_unescaped_percent() -> None:
    """Case 2: bare % -> warn; escaped \\% and no % -> brak."""
    entries = _entries("0 1 * * * date % echo\n0 1 * * * date +\\%Y\n0 1 * * * /bin/true")
    assert _of_rule(entries, 0, "CRN002") == [
        Finding(
            "CRN002",
            "warn",
            SOURCE,
            1,
            "unescaped % splits the command; use \\% for a literal percent",
        )
    ]
    assert _of_rule(entries, 1, "CRN002") == []
    assert _of_rule(entries, 2, "CRN002") == []


def test_crn003_no_mail_no_redirect() -> None:
    """Case 3: no MAILTO + bare command -> warn; redirect, pipe or MAILTO -> brak."""
    entries = _entries(
        "0 3 * * * /bin/job\n"
        "0 3 * * * /bin/job > /dev/null\n"
        "0 3 * * * /bin/job | logger\n"
        "MAILTO=root\n0 3 * * * /bin/job\n"
    )
    assert len(_of_rule(entries, 0, "CRN003")) == 1
    assert _of_rule(entries, 1, "CRN003") == []
    assert _of_rule(entries, 2, "CRN003") == []
    assert _of_rule(entries, 3, "CRN003") == []


def test_crn004_empty_mailto() -> None:
    """Case 4: MAILTO="" + bare command -> warn; redirect or MAILTO=root -> brak."""
    entries = _entries(
        'MAILTO=""\n0 3 * * * /bin/job\n'
        'MAILTO=""\n0 3 * * * /bin/job >/dev/null\n'
        "MAILTO=root\n0 3 * * * /bin/job\n"
    )
    assert len(_of_rule(entries, 0, "CRN004")) == 1
    assert _of_rule(entries, 1, "CRN004") == []
    assert _of_rule(entries, 2, "CRN004") == []


def test_crn005_dst_window() -> None:
    """Case 5: hour 2 with a restricted hour set -> warn; every hour or no 2 -> brak."""
    entries = _entries("0 2 * * * /x\n0 2,14 * * * /x\n0 * * * * /x\n0 3 * * * /x")
    assert len(_of_rule(entries, 0, "CRN005")) == 1
    assert len(_of_rule(entries, 1, "CRN005")) == 1
    assert _of_rule(entries, 2, "CRN005") == []
    assert _of_rule(entries, 3, "CRN005") == []


def test_crn006_thundering_herd() -> None:
    """Case 6: 3 entries at the same minute -> one finding each; 2 or different times -> brak."""
    same = _entries("15 3 * * * job-a\n15 3 * * * job-b\n15 3 * * * job-c")
    findings = [finding for finding in check_all(same) if finding.rule == "CRN006"]
    assert len(findings) == 3
    assert {finding.line_no for finding in findings} == {1, 2, 3}
    assert all(
        finding.message == "3 jobs share 03:15; thundering herd on one host" for finding in findings
    )

    two = _entries("15 3 * * * job-a\n15 3 * * * job-b")
    assert [finding for finding in check_all(two) if finding.rule == "CRN006"] == []

    different = _entries("15 3 * * * job-a\n15 4 * * * job-b\n15 5 * * * job-c")
    assert [finding for finding in check_all(different) if finding.rule == "CRN006"] == []


def test_check_all_sorting() -> None:
    """Case 7: two findings per entry across sources/lines, sorted by (source, line_no, rule)."""
    entries = _entries(
        "# comment\n0 3 * * * date % echo\n# more\n15 4 * * * date % echo\n",
        source="a",
    )
    entries += _entries(
        "30 5 * * * date % echo\n"
        "# note\n"
        "61 * * * * /bin/true > /dev/null\n"
        "@reboot /bin/true > /dev/null\n"
        "0 4,14 * * * /bin/true > /dev/null\n",
        source="b",
    )
    findings = check_all(entries)
    assert [(finding.source, finding.line_no, finding.rule) for finding in findings] == [
        ("a", 2, "CRN002"),
        ("a", 2, "CRN003"),
        ("a", 2, "CRN007"),
        ("a", 2, "CRN007"),
        ("a", 4, "CRN002"),
        ("a", 4, "CRN003"),
        ("a", 4, "CRN007"),
        ("a", 4, "CRN007"),
        ("b", 1, "CRN002"),
        ("b", 1, "CRN003"),
        ("b", 1, "CRN007"),
        ("b", 1, "CRN007"),
        ("b", 3, "CRN001"),
        ("b", 3, "CRN007"),
        ("b", 4, "CRN007"),
        ("b", 5, "CRN007"),
    ]


def test_registry_and_docs() -> None:
    """Case 8: registry matches the table; every id has docs/checks/<id>.md with Bad/Good/Why."""
    assert CHECK_IDS == tuple(f"CRN{n:03d}" for n in range(1, 12))
    assert SEVERITIES == {
        "CRN001": "error",
        "CRN002": "warn",
        "CRN003": "warn",
        "CRN004": "warn",
        "CRN005": "warn",
        "CRN006": "warn",
        "CRN007": "info",
        "CRN008": "warn",
        "CRN009": "info",
        "CRN010": "warn",
        "CRN011": "info",
    }
    for rule_id in CHECK_IDS:
        text = (DOCS_CHECKS / f"{rule_id}.md").read_text(encoding="utf-8")
        assert f"Severity: {SEVERITIES[rule_id]}" in text
        assert "## Bad" in text
        assert "## Good" in text
        assert "## Why" in text
