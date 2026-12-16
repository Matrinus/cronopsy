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

## Z2 — parse.py — parser wyrażeń crona

**Cel:** czysty (bez I/O) parser 5 pól + separator komendy. Zero zależności, zero `croniter`.

### API (`src/cronopsy/parse.py`)

```python
class CronError(ValueError):
    field: str      # "minute"|"hour"|"dom"|"month"|"dow"|"expr"|"command"
    reason: str     # krótki powód po angielsku
    def __init__(self, field: str, reason: str) -> None: ...   # str(exc) == f"{field}: {reason}"

@dataclass(frozen=True)
class Schedule:
    minute: frozenset[int]
    hour: frozenset[int]
    dom: frozenset[int]
    month: frozenset[int]
    dow: frozenset[int]      # 0 = niedziela .. 6 = sobota
    dom_star: bool           # pole dnia miesiąca było dokładnie "*"
    dow_star: bool           # pole dnia tygodnia było dokładnie "*"
    reboot: bool = False     # @reboot: zbiory puste, brak pól czasu

def parse_schedule(expr: str) -> Schedule: ...
def split_command(text: str) -> tuple[str, str | None]: ...
```

### Semantyka pól

| pole | zakres | nazwy |
|---|---|---|
| minute | 0–59 | — |
| hour | 0–23 | — |
| dom | 1–31 | — |
| month | 1–12 | `JAN`..`DEC` |
| dow | 0–7 (`7` → 0, niedziela = 0) | `SUN`..`SAT` |

- Wyrażenie dzielone po białych znakach; musi dać **dokładnie 5** pól, inaczej `CronError("expr", ...)`.
- Element listy (po przecinku): `*` | `N` | `A-B` | `*/step` | `N/step` | `A-B/step`.
- `N/step` = od `N` do maksimum pola co `step` (vixie). Lista może mieszać formy: `1,15-20,*/30`.
- `step` musi być liczbą całkowitą z zakresu `1..max_pola` (minute 59, hour 23, dom 31, month 12, dow 7); `*/0`, `*/60` (minute), `*/-1` → `CronError` z polem.
- `A-B` wymaga `A <= B`; odwrócony (`5-2`) → `CronError`. Nazwy są zamieniane na liczby przed sprawdzeniem, więc `MON-FRI` OK, `FRI-MON` → błąd.
- Nazwy tylko 3-literowe, wielkość liter dowolna, tylko w month/dow. `JANUARY` → `CronError`. Wartości liczbowo-spoza-zakresu (`60`, `24`, `32`, `0` dla dom, `13`, `8` dla dow) → `CronError`.
- `7` w dow → `0`; `5-7` → `{5, 6, 0}`; `0-7` → wszystkie dni.
- `dom_star`/`dow_star` = `True` tylko gdy **całe** pole to `*`. `*/2` i `1-31` → `False` (to pole ogranicza dni).
- Symbole `L`, `W`, `#`, `?` → `CronError` (nieobsługiwane w v0.1, to przyszłe CRN001).
- Wszystko poza tym (pusty element, `1-2-3`, `1,,2`, litery w minute/hour/dom) → `CronError` z właściwym polem.
- Makra (jedno pole zaczynające się od `@`, wielkość liter dowolna) — równoważne wyrażeniom:

| makro | odpowiednik |
|---|---|
| `@yearly`, `@annually` | `0 0 1 1 *` |
| `@monthly` | `0 0 1 * *` |
| `@weekly` | `0 0 * * 0` |
| `@daily`, `@midnight` | `0 0 * * *` |
| `@hourly` | `0 * * * *` |
| `@reboot` | `Schedule(frozenset(), ..., dom_star=False, dow_star=False, reboot=True)` |

  Nieznane `@foo` → `CronError("expr", ...)`. `"@daily * *"` → `CronError("expr", ...)`.

### `split_command(text)`

- Skanowanie od lewej: `\%` → literalny `%`; inne `\` zostają dosłownie (nie ruszamy ich).
- Pierwszy nieescapowany `%` kończy komendę: `command` = lewa część, `stdin` = prawa część (też z `\%` → `%`).
- `command = lewa.strip()`, `stdin = prawa.strip() or None`. Brak `%` → `stdin = None`.
- `%%` nie jest specjalne: pierwszy `%` dzieli, reszta to stdin.

| wejście | command | stdin |
|---|---|---|
| `date +\%Y` | `date +%Y` | `None` |
| `echo hi%cat` | `echo hi` | `cat` |
| `echo a\%b%c\%d` | `echo a%b` | `c%d` |
| `echo 100%%` | `echo 100` | `%` |
| `   spaced   ` | `spaced` | `None` |

### `tests/fixtures/cases_parse.json`

Lista **dokładnie 120** obiektów (JSON, UTF-8, bez komentarzy):

- walidny: `{"expr": "...", "valid": true, "minute": [...], "hour": [...], "dom": [...], "month": [...], "dow": [...], "dom_star": bool, "dow_star": bool, "reboot": bool}` — listy posortowane rosnąco, unikalne;
- niewalidny: `{"expr": "...", "valid": false, "field": "..."}` — `field` = pole, które ma zgłosić `CronError`.

Rozkład: min. 20 przypadków na każde z pól minute/hour/dom/month/dow oraz 10 na `expr`/makra, w każdej grupie ≥ 4 niewalidne; min. 8 z nazwami (`MON`, `jan-mar`, `SUN`, `7` jako niedziela), min. 8 ze stepami (w tym `N/step`, `A-B/step`, `*/step`), min. 12 makr.

### Testy — `tests/test_parse.py`

| # | przypadek | oczekiwanie |
|---|---|---|
| 1 | wszystkie 120 przypadków z JSON | walidne: wszystkie zbiory i flagi równe; niewalidne: `CronError` z `field` zgodnym |
| 2 | JSON: liczba rekordów i klucze | 120; wymagane klucze w każdym; listy posortowane i unikalne |
| 3 | równoważności makr | `parse_schedule("@yearly") == parse_schedule("0 0 1 1 *")` i to samo dla @monthly/@weekly/@daily/@hourly; `@reboot.reboot is True` |
| 4 | niedziela | `... * * 7` == `... * * 0`; `5-7` → `{5,6,0}`; `0-7` → `{0..6}` |
| 5 | flagi gwiazdek | `*` → True; `*/2`, `1-31`, `0` (dow) → False; `?` → CronError |
| 6 | `split_command` | 5 wierszy tabeli wyżej |
| 7 | `str(exc)` i czystość | `str(CronError("minute","bad")) == "minute: bad"`; `cronopsy.parse` nie importuje `socket`, `subprocess`, `pathlib` |

### Czego NIE robić w Z2

Żadnego `next_runs`/stref czasowych (Z3), żadnych reguł `CRNxxx` (Z5), żadnego czytania plików/crontabów (Z4), żadnego `cli.py`, żadnego `croniter`, żadnego `requirements.txt`.

### Akceptacja

`make check` zielone (5 starych testów + nowe, coverage `cronopsy` 100% bez `cli`-owych wyjątków); JSON ma 120 rekordów; commit + push; wpis w `PROGRESS.md`; w raporcie: liczby z bramki i ewentualne niejasności w kontrakcie.

## Z3 — next.py — `next_runs` bez cronitera

**Cel:** wyliczanie kolejnych uruchomień w strefie czasowej, deterministycznie i poprawnie przy zmianie czasu.
Zero zależności, zero `croniter`.

### API (`src/cronopsy/next.py`)

```python
class NoRunError(ValueError):
    """Żadne uruchomienie nie wypada w oknie poszukiwań."""

def next_runs(schedule: Schedule, tz: str, now: datetime, count: int = 10) -> list[datetime]: ...
```

- `tz` — nazwa strefy IANA (`"Europe/Warsaw"`), rozwiązywana przez `zoneinfo.ZoneInfo`; nieznana nazwa →
  `ZoneInfoNotFoundError` niech leci (to nie jest błąd użycia parsera).
- `now` — musi być aware (`now.tzinfo is not None`), inaczej `ValueError("now must be timezone-aware")`.
- `count` — liczba całkowita ≥ 1, inaczej `ValueError`.
- `schedule.reboot is True` → `ValueError("reboot has no schedule")`.
- Zwraca listę aware `datetime` **ściśle po `now`**, wyrównanych do pełnej minuty (`second == 0`, `microsecond == 0`),
  w strefie `tz` (`.tzinfo` to `ZoneInfo(tz)`).
- Szukanie: od minuty `now` (obciętej do minuty) **+ 1 minuta**, minuta po minucie w czasie absolutnym (UTC),
  z konwersją każdej minuty do `tz` i sprawdzaniem pól. Dzięki temu luka DST nie istnieje jako godzina
  (jest pomijana), a powtórzona godzina daje **dwa** trafienia (`fold=0` i `fold=1`).
- Dzień pasuje wg vixie: gdy `dom_star` i `dow_star` → zawsze; gdy tylko jedno jest `False` → wymagaj tego jednego;
  gdy oba są `False` → `dom` **lub** `dow`.
- Limit okna: 8 lat kalendarzowych od `now`. Gdy w oknie nie ma ani jednego trafienia → `NoRunError`.
  Gdy jest mniej niż `count`, zwróć tyle, ile znaleziono (bez błędu).

### Wzorzec implementacji (żeby nie kombinować z arytmetyką kalendarza)

Krok po minucie w UTC: `cur = now_utc.replace(second=0, microsecond=0) + timedelta(minutes=1)`, potem
`local = cur.astimezone(zone)` i testuj `local.minute in s.minute`, `local.hour in s.hour`,
`local.month in s.month`, dzień wg reguły OR/AND. Żadnego `add(hours=1)`, żadnego liczenia „ile minut do
następnej 3:00" — pętla jest wolna, ale trudna do zepsucia, a limit 8 lat zamyka najgorszy przypadek.

### Testy — `tests/test_next.py`

| # | przypadek | oczekiwanie |
|---|---|---|
| 1 | `0 3 * * *`, `Europe/Warsaw`, `now=2026-12-16 12:00+01:00`, count 3 | 17., 18., 19. XII godz. 03:00, wszystkie `+01:00` |
| 2 | `now` równo na trafieniu (`now=2026-12-17 03:00+01:00`, `0 3 * * *`) | pierwszy wynik to 18. XII, nie 17. |
| 3 | luka DST: `30 2 * * *`, `Europe/Warsaw`, `now=2026-03-28 12:00+01:00`, count 2 | 29. III 02:30 **nie istnieje** → 30. III 02:30+02:00 i 31. III 02:30+02:00 |
| 4 | powtórzona godzina: `30 2 * * *`, `Europe/Warsaw`, `now=2026-10-25 01:00+02:00`, count 2 | 25. X 02:30+02:00 (`fold=0`) i 25. X 02:30+01:00 (`fold=1`), oba na liście |
| 5 | `0 0 29 2 *`, `now=2026-01-01 00:00+00:00`, tz UTC, count 1 | 2028-02-29 00:00+00:00 |
| 6 | `0 0 31 2 *` (nigdy nie wypada) | `NoRunError` w rozsądnym czasie (< 30 s na dev machine; na CI może być wolniej, ale musi się zakończyć) |
| 7 | OR dnia: `0 0 13 * 5` w grudniu 2026 (UTC) od 1. XII — 13. jest niedzielą, więc tylko piątki + 13. | zbiór dat: 4., 11., 13., 18., 25. XII |
| 8 | AND/star: `0 0 * * 5` → tylko piątki; `0 0 13 * *` → tylko 13.; `*/15 * * * *` od `now=23:44` (UTC) → 23:45, 00:00, 00:15 |
| 9 | walidacja argumentów | `reboot` → ValueError; `now` naive → ValueError; `count=0` → ValueError |
| 10 | strefa bez DST: `0 12 * * *`, `Asia/Tokyo`, count 3 — godziny się nie przesuwają | wszystkie `+09:00`, kolejne dni |
| 11 | wydajność: 10 000 wywołań `next_runs("*/5 * * * *", "Europe/Warsaw", now, 1)` | ≥ 1 000 wywołań/s w teście (na dev maszynie ma być ≥ 10 000/s — podaj zmierzone) |

**Czego NIE robić w Z3:** żadnego `cli.py`, żadnych reguł `CRNxxx`, żadnego czytania plików, żadnego
`croniter`, żadnego cache'owania wyników między wywołaniami, żadnej zmiany w `parse.py` (jeśli brakuje
pola/flagu, dopisz i powiedz o tym w raporcie).

**Akceptacja:** `make check` zielone (12 starych + 11 nowych), coverage 100% (bez `cli`), commit + push,
wpis w `PROGRESS.md` z liczbą wywołań/s, w raporcie: zmierzone wywołania/s i czas testu 6.

## Z4 — sources.py — crontab tekst → `Entry` (format użytkownika i systemowy)

**Cel:** wczytać crontaby (tekst/plik/wyjście `crontab -l`) do wspólnej listy `Entry`, którą reguły
i renderer będą tylko czytać. Moduł **nie** decyduje o kodach wyjścia i nie liczy reguł.

### API (`src/cronopsy/sources.py`)

```python
class SourceError(Exception):
    """Nie udało się odczytać źródła (np. crontab -l zwróciło błąd)."""

@dataclass(frozen=True)
class Entry:
    source: str                       # nazwa do raportu: "crontab:darek", "/etc/crontab", ścieżka z --file
    line_no: int                      # 1-based numer linii harmonogramu w źródle
    raw: str                          # ta linia jak w pliku, bez \n i bez \r na końcu
    expr: str                         # pola harmonogramu jak zapisane (np. "0 3 * * *" albo "@daily")
    schedule: Schedule | None         # None gdy wyrażenie nie dało się sparsować
    command: str
    stdin: str | None = None          # po pierwszym nieescapowanym % (z parse.split_command)
    user: str | None = None           # tylko format systemowy
    env: tuple[tuple[str, str], ...] = ()   # przypisania NAME=VALUE obowiązujące w tym miejscu (posortowane)
    error: str | None = None          # "field: reason" gdy parse_schedule rzucił CronError

def parse_crontab_text(text: str, source: str, *, system: bool = False) -> list[Entry]: ...
def parse_crontab_file(path: str | Path, *, system: bool = False, source: str | None = None) -> list[Entry]: ...
def read_user_crontab(user: str, run=subprocess.run) -> str: ...
def list_cron_d(directory: str | Path = "/etc/cron.d") -> list[Path]: ...
```

### Reguły parsowania tekstu

- Linie dzielone po `\n`; końcowe `\r` obcinane (pliki CRLF).
- **Pusta linia** i linia zaczynająca się (po białych znakach) od `#` → pomijana.
- **Przypisanie środowiska**: pierwszy token pasuje do `^[A-Za-z_][A-Za-z0-9_]*=` (spacje wokół `=`
  dozwolone) → zapamiętaj `NAME=value` w bieżącym środowisku; value: obcięte z białych znaków, a gdy
  otoczone pasującą parą `"` lub `'` — pozbawione cudzysłowów. Linie env nie tworzą `Entry`.
- **Linia harmonogramu**: tokeny po białych znakach.
  - `system=False`: pierwszy token to wyrażenie (albo makro `@...`), resztę stanowi tekst komendy.
    Jeżeli tokenów jest < 2 → `Entry` z `expr=""`, `schedule=None`, `command=""` i to wszystko (żadnego wyjątku);
    regułę „nie ma komendy" oceni CRN001.
  - `system=True`: wyrażenie (1 albo 5 tokenów — makro to 1 token), potem **pole użytkownika**, potem komenda.
    Przykład `/etc/crontab`: `17 * * * * root cd / && run-parts --report /etc/cron.hourly` → `expr="17 * * * *"`,
    `user="root"`, `command="cd / && run-parts --report /etc/cron.hourly"`. Makro: `@reboot root /bin/true`.
    Za mało tokenów na wyrażenie + użytkownika + komendę → `expr=""`, `schedule=None`, `user=None`, `command=""`.
  - `raw` = cała obcięta linia (bez końcowego `\r`/`\n`), z zachowaniem wewnętrznych spacji.
  - `command` = tekst komendy **przed** `split_command`; `command` i `stdin` wynikają z `parse.split_command(część_komendy)`.
  - `expr` = dokładny tekst pól harmonogramu sklejonych pojedynczą spacją (dla makra: sam token).
  - `schedule = parse_schedule(expr)`; przy `CronError` → `schedule=None` (nie rzucamy!). `Entry` ma pole
    `error: str | None = None` — gdy jest `CronError`, `error = f"{exc.field}: {exc.reason}"`; inaczej `None`.
  - `env` w `Entry` = kopia bieżącego środowiska w tym momencie (posortowane pary `(name, value)`).
- Numer `line_no` liczy wszystkie linie źródła, także komentarze i puste.

### Odczyt

- `parse_crontab_file`: czyta UTF-8 z `errors="replace"`, `source` domyślnie `str(path)`; błędy I/O
  (`FileNotFoundError`, `PermissionError`) przepuszcza (nie łapie — to robi wywołujący w Z5+).
- `read_user_crontab(user, run=subprocess.run)`: `run(["crontab", "-l"], capture_output=True, text=True, timeout=10)`;
  kod wyjścia ≠ 0 → `SourceError` z obciętym stderr (max 200 znaków, `.strip()`); pusty stderr → `SourceError("crontab -l failed: no crontab for {user}")`?
  NIE — nie zgaduj treści: komunikat `SourceError(f"crontab -l failed: {stderr or 'exit ' + str(rc)}")`.
  `run=` jest wstrzykiwane w testach (żadnych prawdziwych `crontab -l` w testach!).
- `list_cron_d(directory)`: posortowane `Path`-y plików regularnych w katalogu; katalog nie istnieje →
  pusta lista (nie wyjątek).

### Fixtures i testy

`tests/fixtures/cron/user.crontab` — komentarz, `PATH=/usr/local/bin:/usr/bin`, `MAILTO=""`,
`# pusta`, trzy zadania: zwykłe `*/5 * * * * /usr/local/bin/backup --quiet`, z `\%` i stdin
(`0 4 * * * /usr/bin/date +\%Y > /tmp/d; cat % echo done`), oraz `@daily /usr/bin/true`; linia
błędna `61 * * * * /bin/echo bad`; ostatnia linia bez komendy `30 * * * *`.

`tests/fixtures/cron/system.crontab` — `SHELL=/bin/sh`, `17 * * * * root cd / && run-parts --report /etc/cron.hourly`,
`@reboot root /usr/sbin/reboot-helper`, `0 3 * * * backup /usr/local/bin/dump`.

`tests/test_sources.py` — tabela:

| # | przypadek | oczekiwanie |
|---|---|---|
| 1 | `parse_crontab_text(user.crontab)` | 6 `Entry` (3 poprawne + 1 błędna + 1 bez komendy + 1 @daily); numeracja linii zgodna z plikiem |
| 2 | wpisy user.crontab | pola `command`/`stdin`/`expr`/`raw` co do znaku, `user is None` |
| 3 | `env` w poszczególnych wpisach | przed `MAILTO=` pusta, po nim `PATH` i `MAILTO: ""`; posortowane |
| 4 | linia błędna | `schedule is None`, `error == "minute: ..."` (zaczyna się od `"minute: "`) |
| 5 | linia bez komendy | `schedule is None`, `command == ""`, `error is not None` |
| 6 | system.crontab | 3 wpisy; `user` == `root`/`root`/`backup`; komenda po userze |
| 7 | `@reboot` w systemowym | `expr == "@reboot"`, `schedule.reboot is True`, `user == "root"` |
| 8 | CRLF | tekst z `\r\n` daje te same wyniki, `raw` bez `\r` |
| 9 | `read_user_crontab` z wstrzykniętym `run` | sukces zwraca tekst; rc=1 → `SourceError` z treścią; brak stderr → `SourceError` z `"exit 1"` |
| 10 | `parse_crontab_file(user.crontab)` i `list_cron_d` na katalogu fixture | równe `parse_crontab_text`; `list_cron_d` sortuje, brak katalogu → `[]` |

`Entry` w `tests/test_sources.py` budowany tylko przez parsery — testy nie zmieniają fixtures, żeby przeszły.

**Czego NIE robić w Z4:** żadnego systemd (`systemctl`, `OnCalendar`) — to Z4B; żadnego `cli.py`; żadnych
reguł `CRNxxx`; żadnych odczytów prawdziwego `/etc/crontab`/`crontab -l` w testach; żadnych zmian w
`parse.py`/`next.py` poza dopisaniem czegoś, czego kontrakt wymaga (i zgłoszeniem tego w raporcie).

**Akceptacja:** `make check` zielone (23 stare + 10 nowych), coverage 100% (bez `cli`), commit + push,
wpis w `PROGRESS.md`, w raporcie zmierzone czasy bramki.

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
