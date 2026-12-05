# Zadania v0.1

Kolejka dla agenta kodującego. Po **każdym** zadaniu: `git add -A && git commit -m "feat(<obszar>): ..." && git push`
oraz wpis w `PROGRESS.md` (zadanie, pliki, komenda pomiaru, liczby, hash commita).

Bramka po każdym zadaniu: `make check` (ruff + pyright + pytest).

## Z1 — Szkielet projektu

**Zakres:** pyproject (zero deps), src/cronopsy/__init__.py, cli.py --version, Makefile, CI Linux/macOS, ruff/pyright. Dev extras: pytest, pytest-cov, ruff, pyright. Console script: cronopsy.

**Akceptacja:** `pip install -e .` + `cronopsy --version`; `make check` zielone.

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
