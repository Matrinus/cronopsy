# Zadania v0.1

Kolejka dla agenta kodującego. Po **każdym** zadaniu: `git add -A && git commit -m "feat(<obszar>): ..." && git push`
oraz wpis w `PROGRESS.md` (zadanie, pliki, komenda pomiaru, liczby, hash commita).

Bramka po każdym zadaniu: `make check` (ruff + pyright + pytest).

## Z1 — Szkielet projektu

**Cel:** pakiet instalowalny i zielona bramka. Zero logiki domenowej — żadnego `parse.py`, żadnych reguł.

**Pliki:**

- `pyproject.toml` — hatchling, `name = "cronopsy"`, `version = "0.1.0"`, `requires-python = ">=3.11"`,
  `dependencies = []` (runtime zero zależności), `[project.optional-dependencies] dev = ["pytest>=8",
  "pytest-cov>=5", "ruff==0.17.*", "pyright==1.1.414"]`, `[project.scripts] cronopsy = "cronopsy.cli:main"`,
  `[build-system] hatchling`, `[tool.ruff] line-length = 100, target-version = "py311",
  include = ["*.py", "*.pyi"]` (ruff format w tym repo potrafi formatować bloki kodu w `.md` — bramka ma
  dotyczyć tylko kodu Pythona), `[tool.pytest.ini_options] testpaths = ["tests"]`,
  `[tool.pyright] pythonVersion = "3.11"`, `include = ["src", "tests"]`; coverage: `--cov=cronopsy
  --cov-fail-under=100` dla pakietu `cronopsy` (moduł `cli` musi być w 100% pokryty).
- `src/cronopsy/__init__.py` — tylko `__version__ = "0.1.0"`.
- `src/cronopsy/cli.py` — `main(argv: list[str] | None = None) -> int`, argparse z `prog="cronopsy"`;
  jedyna opcja `--version` wypisuje `cronopsy <__version__>` na stdout i zwraca 0; brak argumentów lub
  nieznana opcja → komunikat na stderr i kod 2 (argparse może wyjść sam przez SystemExit(2) — wtedy
  `main` nie może go łapać i zamieniać na 0). Żadnych innych subkomend.
- `Makefile` — `PY ?= python3`, cele `check`, `fmt`, `lint`, `type`, `test`; `check: lint type test`;
  `fmt`: `$(PY) -m ruff format src tests`; `lint`: `$(PY) -m ruff format --check src tests` i
  `$(PY) -m ruff check src tests`; `type`: `$(PY) -m pyright`; `test`: `$(PY) -m pytest -q`.
- `.github/workflows/ci.yml` — matryca `ubuntu-latest`, `macos-latest` × Python `3.11`, `3.13`;
  kroki: checkout, setup-python, `python -m pip install -e ".[dev]"`, `make check PY=python`.

**Testy (5):**

| # | przypadek | oczekiwanie |
|---|---|---|
| 1 | `cronopsy --version` | exit 0, stdout == `cronopsy {cronopsy.__version__}\n` (nie literał) |
| 2 | `cronopsy` bez argumentów | exit 2, stdout puste, stderr niepuste |
| 3 | `cronopsy --nope` | exit 2, stdout puste, stderr niepuste |
| 4 | `import cronopsy` | `sys.modules` nie zawiera `pytest`-owych ani obcych modułów runtime; `cronopsy.__version__` == wersja z `pyproject.toml` |
| 5 | `[project].dependencies` w `pyproject.toml` | pusta lista |

**Czego NIE robić w Z1:** żadnego `parse.py`/`rules.py`, żadnych subkomend `scan`/`rules`, żadnego
`requirements.txt`, żadnych zależności runtime, żadnej próby pisania parsera crona.

**Akceptacja:** `pip install -e ".[dev]"` w świeżym venv → `cronopsy --version` daje `cronopsy 0.1.0`;
`make check` zielone (5 testów, pyright 0, ruff clean); commit + push; wpis w `PROGRESS.md` z hashem.

## Z2 — parse.py

**Zakres:** 5 pól, listy, zakresy, kroki, nazwy miesięcy/dni, makra @*, 7=sunday, walidacja, % jako separator komendy/stdin.

**Akceptacja:** cases_parse.json: 120 przypadków zielonych; `*/0`, minuta 61, dzień 32 → CRN001; @yearly == 0 0 1 1 *.

## Z3 — next.py — next_runs bez cronitera

**Zakres:** Iteracja minutowa z maskami pól, zoneinfo na każdym kroku, limit 4 lata (29.02: 8 lat), wstrzykiwany czas.

**Akceptacja:** cases_next.json: Europe/Warsaw 2026-03-29 i 2026-10-25, America/Santiago, 29.02.2028, 0 i 7 jako niedziela; ≥10k wywołań/s.

## Z4 — sources.py

**Zakres:** crontab -l, --file, /etc/crontab, /etc/cron.d/*, /var/spool/cron/crontabs (jeśli dostęp), systemctl list-timers --json + OnCalendar z unitów. Normalizacja do Entry.

**Akceptacja:** Fixtures dają oczekiwaną liczbę wpisów; brak uprawnień → ostrzeżenie, nie wyjątek; brak systemd → sekcja pominięta.

## Z5 — Reguły CRN001–CRN006

**Zakres:** Każda reguła = czysta funkcja Entry→Finding|None, rejestr, docs/checks/CRNxxx.md z przykładem źle/dobrze.

**Akceptacja:** Po 3 przypadki true/false na regułę; dokumentacja istnieje dla każdej; summary liczy severity poprawnie.

## Z6 — Reguły CRN007–CRN011 + diff

**Zakres:** Ścieżki/PATH, flock, duplikaty, Persistent=true, brak końcowego newline; `--diff A B` (dodane/usuniete/zmienione, bez kosmetyki spacji).

**Akceptacja:** Golden JSON dla fixtures/system/crontab; diff nie raportuje zmian samych spacji; CRN011 tylko jako info.

## Z7 — README + docs + demo

**Zakres:** README: problem w 3 zdaniach, install, scan na przykładzie, tabela reguł z linkami, czego nie wykryje, CI usage; demo.sh.

**Akceptacja:** Każda komenda z README działa; demo.sh kończy się kodem 0; scan zdrowego crona = 0 warn.

## Z8 — Docker + release

**Zakres:** Dockerfile alpine, workflow release, tag v0.1.0, CHANGELOG.

**Akceptacja:** `docker run --rm -v $PWD:/w cronopsy scan --file /w/crontab` działa; wheel+sdist budują się.
