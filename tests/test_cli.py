"""Z1 skeleton tests: CLI behaviour and zero runtime dependencies."""

import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

import cronopsy
from cronopsy.cli import main

ROOT = Path(__file__).resolve().parents[1]


def _pyproject() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--version"]) == 0
    captured = capsys.readouterr()
    assert captured.out == f"cronopsy {cronopsy.__version__}\n"
    assert captured.err == ""


def test_no_args(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err != ""


def test_unknown_option(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--nope"])
    assert exc.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err != ""


def test_import_pulls_no_foreign_runtime_modules() -> None:
    code = (
        "import sys;"
        "before = set(sys.modules);"
        "import cronopsy;"
        "foreign = [m.split('.')[0] for m in set(sys.modules) - before"
        " if m.split('.')[0] not in sys.stdlib_module_names"
        " and m.split('.')[0] != 'cronopsy'];"
        "print(','.join(sorted(set(foreign))))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == ""
    assert cronopsy.__version__ == _pyproject()["project"]["version"]


def test_runtime_dependencies_empty() -> None:
    assert _pyproject()["project"]["dependencies"] == []
