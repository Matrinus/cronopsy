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

## Z4B — sources.py — systemd timery (`OnCalendar`, `Persistent`)

**Cel:** dograć do `sources.py` odczyt timerów systemd → te same `Entry`, żeby reguły (CRN005, CRN006,
CRN010) działały na timerach tak samo jak na cronie. Tylko odczyt i parsowanie — żadnych reguł, żadnego CLI.

### Zmiany w `Entry` (wszystkie nowe pola z wartościami domyślnymi, Z4 się nie psuje)

```python
kind: str = "cron"                # "cron" | "timer"
on_calendar: str | None = None    # surowy tekst OnCalendar (timery)
persistent: bool = False          # Persistent=yes
```

Dla timera: `kind="timer"`, `source="timer:<unit>"` (np. `"timer:anacron.timer"`), `line_no=0`, `raw=<nazwa unitu>`,
`expr=<OnCalendar>`, `on_calendar=<OnCalendar>`, `command=<pole activates z list-timers>`, `user=None`,
`persistent=<bool>`, `schedule` = wynik `parse_on_calendar`.

### API

```python
def parse_on_calendar(text: str) -> tuple[Schedule | None, str | None]: ...
def load_timers(run=subprocess.run) -> list[Entry]: ...
```

**`parse_on_calendar`** zwraca `(Schedule, None)` albo `(None, "reason")` — nigdy nie rzuca. Obsługiwane:

- skróty (bez względu na wielkość liter): `minutely` (`* * * * *`), `hourly` (`0 * * * *`),
  `daily` (`0 0 * * *`), `weekly` (`0 0 * * 1`), `monthly` (`0 0 1 * *`), `quarterly` (`0 0 1 1,4,7,10 *`),
  `semiannually` (`0 0 1 1,7 *`), `yearly`/`annually` (`0 0 1 1 *`);
- forma kalendarzowa: `[DOW… ]DATA CZAS` (rozdzielone spacją; DOW opcjonalny):
  - DOW: nazwy `Mon`..`Sun` (wielkość liter dowolna), listy po `,`, zakres `Mon..Fri`; `Sun` → 0, `Mon` → 1 … `Sat` → 6;
  - DATA: `YYYY-MM-DD` albo `*-MM-DD`, `*-*-DD`, `*-*-*` (składniki `*`, liczba, `A..B`, `A..B/n`, `*/n`, listy po `,`);
  - CZAS: `HH:MM` lub `HH:MM:SS`; każdy składnik jak w dacie; **sekundy muszą być `00` lub pominięte**
    (inne → `(None, "seconds other than 00 are not supported")`);
  - niedziela: w `OnCalendar` `Sun`=0 = nasze 0, `Mon`=1 — **bez** przesunięć.
- `dom_star` = domena daty była `*-*-*` (albo skrót); `dow_star` = brak prefiksu DOW.
- **Wyrażenie z jednoczesnym DOW i ograniczonym dniem miesiąca** (np. `Mon *-*-01 03:00`) →
  `(None, "weekday with day-of-month is not supported")` (nasz `next_runs` ma regułę OR z crona, w systemd jest AND — nie udajemy, że to umiemy).
- Cokolwiek niepasującego do gramatyki → `(None, "unsupported OnCalendar: <tekst>")`.

**`load_timers(run=subprocess.run)`**:

1. `run(["systemctl", "list-timers", "--all", "--output=json"], capture_output=True, text=True, timeout=10)`;
   rc ≠ 0 → `SourceError(f"systemctl list-timers failed: {stderr or rc}")`; pusty stdout → `SourceError("systemctl list-timers returned nothing")`.
   Wejście to lista obiektów `{next, left, last, passed, unit, activates}` (czasy w mikrosekundach — ignorujemy je).
2. Dla każdego unitu posortowanego po `unit`: `run(["systemctl", "show", unit, "-p", "TimersCalendar", "-p", "Persistent"], ...)`;
   z linii `TimersCalendar={ OnCalendar=<X> ; next_elapse=… }` wyciągnij **wszystkie** `OnCalendar=` (może być kilka, oddzielone `; ` w klamrach).
   `Persistent=yes` → `persistent=True`, `no` → `False`.
3. Dla każdego `OnCalendar=`: `Entry(kind="timer", source=f"timer:{unit}", line_no=0, raw=unit, expr=on_cal, on_calendar=on_cal, schedule=sched, error=err, command=activates, persistent=pers)`. Gdy `show` zwróciło rc ≠ 0 → `Entry` z `expr=""`, `schedule=None`, `error="systemctl show failed: <stderr lub rc>"` (nie przerywa całego listowania). Gdy brak `TimersCalendar` w wyjściu → `Entry` z `error="no OnCalendar"`.

### Fixtures (`tests/fixtures/systemd/`)

- `list-timers.json` — kształt z prawdziwego `systemctl list-timers --all --output=json` (lista obiektów z `unit`, `activates`, `next/left/last/passed` w µs), 3 timery: `sysstat-collect.timer`, `anacron.timer`, `backup.timer`.
- `show-sysstat-collect.timer.txt`, `show-anacron.timer.txt`, `show-backup.timer.txt` — wyjście `systemctl show … -p TimersCalendar -p Persistent`:
  - sysstat: `TimersCalendar={ OnCalendar=*-*-* *:00/10:00 ; next_elapse=… }`, `Persistent=no`;
  - anacron: `TimersCalendar={ OnCalendar=*-*-* 07..23:30:00 ; next_elapse=… }`, `Persistent=yes`;
  - backup: **dwa** `TimersCalendar` w jednej wartości: `TimersCalendar={ OnCalendar=Mon..Fri 09:00:00 ; next_elapse=… ; OnCalendar=*-*-01 03:00:00 ; next_elapse=… }`, `Persistent=yes`.
    (Jeśli taki kształt okaże się nierealny, bo systemd wypisuje wtedy dwie linie `TimersCalendar=`, obsłuż oba warianty i odnotuj to w raporcie.)

### Testy (`tests/test_timers.py`, 8 wierszy)

| # | przypadek | oczekiwanie |
|---|---|---|
| 1 | `parse_on_calendar`: wszystkie 8 skrótów | zbiory równe równoważnikom crona z tabeli, `error is None` |
| 2 | `*-*-* 03:00:00`, `*-*-* 03:00` | minute {0}, hour {3}, dom/month/dow pełne, `dom_star`/`dow_star` True |
| 3 | `*-*-* 07..23:30:00` | hour 7..23, minute {30} |
| 4 | `*-*-* *:00/10:00` | minute {0,10,20,30,40,50}, hour pełne |
| 5 | `Mon..Fri 09:00:00` | dow {1,2,3,4,5}, `dow_star is False`, `dom_star is True` |
| 6 | `Mon *-*-01 03:00:00`, `*-*-* 03:00:30`, `garbage` | trzy razy `(None, error)` z komunikatami z kontraktu |
| 7 | `load_timers` z wstrzykniętym `run` czytającym fixtures | 4 `Entry` (2 z backup: `Mon..Fri 09:00` i `*-*-01 03:00`), `kind=="timer"`, `source`, `command==activates`, `persistent` ok, `line_no==0` |
| 8 | `load_timers`: rc≠0, pusty stdout, oraz `show` z rc≠0 | `SourceError` dla pierwszych dwóch; trzeci daje `Entry` z `error` i nie przerywa listy |

**Czego NIE robić w Z4B:** żadnych reguł, żadnego `cli.py`, żadnych zmian w `parse.py`, `next.py`, `admission`-owych rzeczach
(tu ich nie ma), żadnych prawdziwych wywołań `systemctl` w testach (tylko `run=`), żadnych nowych zależności.

**Akceptacja:** `make check` zielone (33+8), coverage 100% (bez `cli`), commit + push, wpis w `PROGRESS.md`.

## Z5 — rules.py — reguły CRN001–CRN006 + rejestr

**Cel:** czyste funkcje `Entry -> Finding | None` (plus jedna reguła kontekstowa na listę wpisów),
rejestr, dokumentacja `docs/checks/CRNxxx.md` z przykładem źle/dobrze. Zero I/O, zero nowych zależności.

### API (`src/cronopsy/rules.py`)

```python
@dataclass(frozen=True)
class Finding:
    rule: str        # "CRN001" .. "CRN006"
    severity: str    # "error" | "warn" | "info"
    source: str
    line_no: int
    message: str

SEVERITIES: dict[str, str]            # {"CRN001": "error", "CRN002": "warn", ...}
RULES: tuple[Callable[[Entry], Finding | None], ...]     # reguły pojedynczego wpisu, w kolejności id
CHECK_IDS: tuple[str, ...]            # ("CRN001", ..., "CRN006")

def check(entry: Entry) -> list[Finding]: ...            # wszystkie RULES dla jednego wpisu, posortowane po rule
def check_all(entries: Sequence[Entry]) -> list[Finding]: ...
```

`check_all` = `check(entry)` dla każdego wpisu + reguła kontekstowa CRN006, wynik posortowany po
`(source, line_no, rule)`.

### Reguły (v0.1)

| id | severity | kiedy fire'uje | message (zaczyna się od reguły, bez cytowania danych sekretnych) |
|---|---|---|---|
| CRN001 | error | `entry.schedule is None` → invalid; albo `schedule` poprawny gramatycznie, ale `next_runs(schedule, "UTC", datetime(2026,1,1, tzinfo=UTC), 1)` rzuca `NoRunError` → unreachable | invalid: `"invalid expression: {entry.error}"`; unreachable: `"expression never fires"` |
| CRN002 | warn | `entry.stdin is not None` (nieescapowany `%` rozciął komendę) | `"unescaped % splits the command; use \\% for a literal percent"` |
| CRN003 | warn | brak `MAILTO` w `entry.env` **i** komenda bez przekierowania (brak któregokolwiek z `>`, `|` w `entry.command`) | `"output is not redirected and no mail recipient is set"` |
| CRN004 | warn | `MAILTO` w `entry.env` == `""` **i** komenda bez przekierowania (jak w CRN003) | `'MAILTO="" discards job output; failures stay silent'` |
| CRN005 | warn | `2 in entry.schedule.hour` i zbiór godzin ≠ wszystkie 0..23 | `"runs inside 02:00-03:00; DST changes can skip or repeat it"` |
| CRN006 | warn | 3+ wpisy kontekstowe z tym samym **dokładnym** `(jedna godzina, jedna minuta)` w `schedule` (pomijaj wpisy z `schedule is None` i `reboot`) | `"N jobs share {HH:02d}:{MM:02d}; thundering herd on one host"` — finding na **każdym** wpisie z grupy |

- CRN001 dla `reboot` nie woła `next_runs` (nie ma harmonogramu) — `@reboot` jest poprawny, brak findingu.
- CRN005 nie dotyczy `@reboot` ani wpisów bez harmonogramu (CRN001 już je zgłosił).
- CRN002 nie zgłasza `\%` (bo `stdin is None`).
- CRN006: grupa liczona po wszystkich wpisach przekazanych do `check_all` (bez podziału na źródła).

### `docs/checks/CRNxxx.md` (6 plików: CRN001.md … CRN006.md)

Każdy plik: nagłówek `# CRNxxx — <krótki tytuł>`, sekcja `Severity: <sev>`, `Bad` (blok crontab, który
fire'uje), `Good` (blok, który nie fire'uje), jedno zdanie `Why`. Krótko.

### Testy (`tests/test_rules.py`)

| # | przypadek | oczekiwanie |
|---|---|---|
| 1 | CRN001: `61 * * * * /x`; `0 0 31 2 * /x`; `0 3 * * * /x`; `@reboot /x` | error, error ("never fires"), brak, brak |
| 2 | CRN002: `0 1 * * * date % echo` → warn; `0 1 * * * date +\%Y` → brak; `0 1 * * * /bin/true` → brak |
| 3 | CRN003: brak MAILTO + `/bin/job` → warn; `/bin/job > /dev/null` → brak; `/bin/job \| logger` → brak; MAILTO=root + `/bin/job` → brak |
| 4 | CRN004: `MAILTO=""` + `/bin/job` → warn; `MAILTO=""` + `/bin/job >/dev/null` → brak; `MAILTO=root` + `/bin/job` → brak |
| 5 | CRN005: `0 2 * * * /x` → warn; `0 2,14 * * * /x` → warn; `0 * * * * /x` → brak; `0 3 * * * /x` → brak |
| 6 | CRN006: 3 wpisy `15 3 * * *` → 3 findings (po jednym na wpis, message z `03:15`); 2 wpisy → brak; 3 wpisy o różnych godzinach → brak |
| 7 | `check_all` sortowanie: wpisy z dwóch źródeł, różne linie, po dwa findingu na wpis | wynik po `(source, line_no, rule)` |
| 8 | rejestr: `CHECK_IDS == ("CRN001",...,"CRN006")`, `SEVERITIES` zgodne z tabelą, każdy id ma plik `docs/checks/<id>.md` z sekcjami Bad/Good/Why |

**Czego NIE robić w Z5:** żadnych reguł CRN007–CRN011 (to Z6), żadnego `cli.py`, żadnego renderera,
żadnego czytania plików w regułach (jedyny odczyt to `docs/checks/*.md` w teście 8), żadnych zmian w
`parse.py`/`next.py`/`sources.py` (poza dopisaniem czegoś, czego kontrakt wymaga — zgłoś).

**Akceptacja:** `make check` zielone, coverage 100% (bez `cli`), commit + push, wpis w `PROGRESS.md`.

## Z6 — reguły CRN007–CRN011, `diff.py`, golden scan

**Cel:** dokończyć zestaw reguł v0.1, dodać porównanie dwóch crontabów i zamrozić wynik skanu na fixtures.

### Nowe reguły (dopisz do `rules.py`; `CHECK_IDS` = CRN001..CRN011)

| id | severity | kiedy fire'uje | message |
|---|---|---|---|
| CRN007 | info | `"PATH" not in dict(entry.env)` | `"PATH is not set; cron runs jobs with a minimal environment"` |
| CRN007 | info | pierwszy token `entry.command` (po `split()`) nie zawiera `/` | `"command uses a relative path"` |
| CRN008 | warn | godziny nie są puste, a minuty są „gęste": po posortowaniu `m` wszystkie przerwy (w tym `60 - m[-1] + m[0]`) są `<= 5`, **i** `"flock"` nie występuje w `entry.command` | `"runs every few minutes without flock; a slow run can overlap the next"` |
| CRN009 | info | (kontekstowa, w `check_all`) wpis ma taki sam klucz jak wcześniejszy wpis: `(sorted minute, hour, dom, month, dow, dom_star, dow_star, reboot, command, stdin, user)` | `"duplicate of {first.source}:{first.line_no}"` — finding tylko na duplikatach |
| CRN010 | warn | `entry.kind == "timer"` i `entry.persistent` | `"Persistent=true replays missed runs after a reboot"` |
| CRN011 | info | funkcja `check_trailing_newline(text: str, source: str) -> Finding | None`: `text` niepusty i nie kończy się `\n` | `"crontab has no trailing newline; some crons ignore the last line"`, `line_no` = liczba linii |

- CRN009: porządek „pierwszy" = kolejność wejściowa; nie zgłaszaj tej samej pary dwa razy.
- CRN011 to jedyna rzecz w `rules.py`, która nie brała `Entry` — dodaj jako osobną funkcję (nie do `RULES`) i użyj w golden scan (dla plików: `user.crontab`, `system.crontab`, `system.crontab`).
- `check_all` po staremu: `check(entry)` dla wszystkich + CRN006 + CRN009, sortowane po `(source, line_no, rule)`.

### `src/cronopsy/diff.py`

```python
@dataclass(frozen=True)
class DiffResult:
    added: tuple[Entry, ...]
    removed: tuple[Entry, ...]
    changed: tuple[tuple[Entry, Entry], ...]   # (old, new)

def diff_entries(old: Sequence[Entry], new: Sequence[Entry]) -> DiffResult: ...
def format_diff(result: DiffResult) -> str: ...
```

- Normalizacja: `command` = `" ".join(cmd.split())`; `expr` zastąp przez posortowane zbiory pól
  (z `schedule`; przy `schedule is None` zostaje `expr.strip()`); porównuj `(expr, command, stdin, user, env)`.
- Zmiany samych spacji/luk albo zapisu `0 3 * * *` vs `03 3 * * *` → **brak** wpisu.
- Zmiana harmonogramu przy tej samej komendzie/standardzie/użytkowniku/env → `changed` (para). Reszta: `added`/`removed`.
- Duplikaty: dopasowuj po kolei (multizbiór) — dwa identyczne stare i jeden nowy → jeden `removed`.
- `format_diff`: linie `f"- {old.expr} | {old.command}"`, `f"+ {expr} | {command}"`, `f"~ {old.expr} -> {new.expr} | {command}"`; pusta lista zmian → `"no changes"`.

### Golden scan — `tests/fixtures/golden/scan.json`

Wynik pełnego skanu fixtures: `user.crontab`, `system.crontab` (przez `parse_crontab_text`, `system=False/True`)
oraz `systemd` (przez `load_timers(run=fake)` z fixtures), złożony: `check_all(entries)` +
`check_trailing_newline` dla każdego pliku crontab. JSON: lista obiektów
`{"rule", "severity", "source", "line_no", "message"}` posortowana po `(source, line_no, rule)`.
Wygeneruj plik z kodu (nie pisz ręcznie), a test 8 porównuje świeży wynik z plikiem co do znaku.

### Testy (`tests/test_rules2.py` + `tests/test_diff.py`, razem 10 wierszy)

| # | przypadek | oczekiwanie |
|---|---|---|
| 1 | CRN007: brak PATH + `/bin/job`; PATH=/bin + `/bin/job`; brak PATH + `run-parts /x`; PATH=/bin + `job` | info, brak, dwa info (PATH i relative), info (relative) |
| 2 | CRN008: `*/5 * * * * /bin/job`; `*/5 * * * * flock -n /l /bin/job`; `0 3 * * * /bin/job`; `* * * * * /bin/job` | warn, brak, brak, warn |
| 3 | CRN009: dwa identyczne wpisy; dwa różne; dwa identyczne z różnym env | finding na drugim z `duplicate of`, brak, brak |
| 4 | CRN010: timer `persistent=True`; `persistent=False` | warn, brak |
| 5 | CRN011: `"a\nb"`, `"a\nb\n"`, `""` | info (line_no 2), None, None |
| 6 | diff: zmiana spacji w komendzie; zmiana harmonogramu; nowy wpis; usunięty wpis | none; changed; added; removed |
| 7 | diff: multizbiór (2 stare identyczne, 1 nowy identyczny) i `format_diff` | 1 removed; format `- `, `+ `, `~ old -> new | cmd`, `no changes` |
| 8 | golden scan z fixtures == `tests/fixtures/golden/scan.json` | równość list |
| 9 | rejestr i dokumentacja | `CHECK_IDS == CRN001..CRN011`, `SEVERITIES` zgadza się z tabelami Z5+Z6, pliki `docs/checks/CRN007.md`..`CRN011.md` istnieją z `Bad`/`Good`/`Why` |
| 10 | `check_all` sortowanie przy dwóch regułach na wpisie i duplikacie | po `(source, line_no, rule)` |

**Czego NIE robić w Z6:** żadnego `cli.py`, żadnego renderera HTML, żadnych zmian w `parse.py`/`next.py`,
żadnych nowych zależności. Golden generuj skryptem w tymczasowym miejscu i wklej wynik; nie ruszaj fixtures.

**Akceptacja:** `make check` zielone (50+10), coverage 100% (bez `cli`), commit + push, wpis w `PROGRESS.md`.

## Z6C — `cli.py` — `scan`, `explain`, `diff`, `rules` + renderer tekstowy

**Cel:** prawdziwe CLI zamiast `--version`. Bez kolorów, bez ANSI, bez zależności. Renderer tekstowy
i `--json` w jednym module (`cli.py`), żeby dało się przetestować `main(argv)` bez podprocesu.

### Komendy

| komenda | co robi |
|---|---|
| `cronopsy scan [--file PATH \| --system] [--json] [--strict]` | skanuje źródła, wypisuje findings i summary |
| `cronopsy explain EXPR [--tz TZ] [--count N] [--json]` | kolejne uruchomienia (default `tz` = strefa lokalna, `count=10`) |
| `cronopsy diff A B [--json]` | co się zmieni między dwoma crontabami (`parse_crontab_file` → `diff_entries`) |
| `cronopsy rules [--json]` | lista reguł `id  severity  title` |
| `cronopsy --version` | jak dotychczas |

- `main(argv: list[str] | None = None) -> int` — **żadnego `sys.exit` wewnątrz** (zwraca kod); `--version` i błędy
  użycia argparse mogą podnosić `SystemExit` jak dotychczas (testy Z1 to sprawdzają).
- `scan` domyślnie: crontab bieżącego użytkownika przez `read_user_crontab(user, run=run)` (`run` wstrzykiwany
  do `main(argv, run=subprocess.run)`); `SourceError` → komunikat na stderr i **exit 2**.
- `scan --file PATH`: `parse_crontab_file(PATH)` + `check_trailing_newline(tekst, str(PATH))`; brak pliku /
  `PermissionError` → stderr i exit 2.
- `scan --system`: `/etc/crontab` (jeśli czyta się), `list_cron_d("/etc/cron.d")` (każdy plik jako systemowy),
  `load_timers()` — `SourceError` z timerów **nie jest** błędem śmiertelnym: ostrzeżenie `warning: <treść>` na
  stderr i skan bez timerów. Katalogi/pliki nieczytelne → ostrzeżenie, nie wyjątek.
- `scan` renderer tekstowy, jedna linia na finding: `f"{source}:{line_no}  {rule}  {severity}  {message}"`
  (dwie spacje między kolumnami), po nich pusta linia i summary: `f"{n} findings: {e} error, {w} warn, {i} info"`
  albo `"no findings"`.
- `scan --json` na stdout: jeden dokument `json.dumps(obj, sort_keys=True)`, gdzie
  `obj = {"version": 1, "findings": [{"rule","severity","source","line_no","message"}...], "counts": {"error","warn","info"}}`
  (findings posortowane jak `check_all`).
- **Kody wyjścia `scan`:** 0 — brak findings; 1 — jest `error` albo `warn`, albo (`--strict`) jest `info`;
  2 — błąd użycia/odczytu. `scan` z `--json` przy błędzie: stdout puste, komunikat na stderr.
- `explain EXPR`: `parse_schedule(EXPR)` (CronError → stderr i exit 2), `next_runs(..., count, ...)`
  (`NoRunError`/`ZoneInfoNotFoundError`/`ValueError` → stderr, exit 2). Tekst: jedna linia `isoformat()` na przebieg.
  `--json`: `{"expr": ..., "tz": ..., "runs": ["...", ...]}` sort_keys.
  `local_zone_name(env=None) -> str`: `TZ` z env jeśli ustawione i niepuste, inaczej cel symlinku `/etc/localtime`
  jeśli zawiera `zoneinfo/` (część po `zoneinfo/`), inaczej `"UTC"`. `--tz` nadpisuje.
- `diff A B`: `--json` → `{"added": [{"expr","command"}...], "removed": [...], "changed": [{"old","new","command"}...]}`;
  tekst = `format_diff`. Identyczne → `no changes`. Zawsze exit 0, chyba że plik nieczytelny (exit 2).
- `rules`: **dodaj `RULE_TITLES: dict[str, str]` w `rules.py`** (krótkie angielskie tytuły, 11 pozycji) i test, że
  każdy `CHECK_IDS` ma tytuł i plik `docs/checks/<id>.md` ma w nagłówku ten sam tytuł po myślniku.
  Tekst: jedna linia `f"{id}  {severity}  {title}"`. `--json`: `[{"id","severity","title"}...]` w kolejności `CHECK_IDS`.
- `--json` nigdy nie miesza się z komunikatem błędu: błąd → tylko stderr, stdout puste.

### Testy (`tests/test_cli_scan.py` — 12 wierszy; `main([...])` w procesie, `capsys`, tmp_path)

| # | przypadek | oczekiwanie |
|---|---|---|
| 1 | `scan --file tests/fixtures/cron/user.crontab` | exit 1; stdout ma linie `user.crontab:<n>  CRN001  error  ...`, summary `N findings: ...`; liczby zgadzają się z `check_all` |
| 2 | `scan --file` zdrowego crontabu w tmp (`MAILTO=root`, `0 3 * * * /bin/job > /dev/null`) | exit 0, `no findings` |
| 3 | `scan --file` z samymi info: czysty plik **bez** `PATH` w env i z `0 3 * * * /bin/job > /dev/null` (daje tylko CRN007 info), bez `--strict` i z `--strict` | 0; `--strict` → 1 |
| 4 | `scan --file ... --json` | poprawny JSON: klucze `version/findings/counts`, findings posortowane, stdout to tylko JSON |
| 5 | `scan --file nie-ma.crontab` | exit 2, stdout puste, stderr niepuste |
| 6 | `scan` bez `--file` z wstrzykniętym `run` (sukces i błąd `crontab -l`) | sukces: skanuje tekst, exit wg findings; błąd: exit 2, stderr `crontab -l failed: ...` |
| 7 | `explain "0 3 * * *" --tz Europe/Warsaw --count 2` | exit 0, dwie linie ISO z `+01:00`/`+02:00` sensowne (dokładne daty wg `now` — użyj `--tz UTC` też) |
| 8 | `explain "61 * * * *"` i `explain "@reboot"` | exit 2, stderr niepuste, stdout puste |
| 9 | `explain "*/15 * * * *" --tz UTC --count 3 --json` | JSON z `expr/tz/runs`, `len(runs)==3` |
| 10 | `diff` dwóch plików z tmp (dodany, usunięty, zmieniony harmonogram) i identycznych | tekst `- `/`+ `/`~ ` i `no changes`; `--json` ze schematem; exit 0 |
| 11 | `rules` i `rules --json` | 11 linii `CRNxxx  severity  title`, kolejność `CHECK_IDS`; JSON ze schematem |
| 12 | `local_zone_name`: TZ z env, symlink `/etc/localtime` (tmp symlink → `.../zoneinfo/Europe/Warsaw`), brak | `Europe/Warsaw`, `Europe/Warsaw`, `UTC` |

**Czego NIE robić w Z6C:** żadnych zmian w `parse.py`/`next.py`/`sources.py`/`diff.py` poza `RULE_TITLES` w `rules.py`;
żadnego koloru; żadnego `README`/`demo.sh` (to Z7); żadnych prawdziwych `crontab -l`/`systemctl` w testach.

**Akceptacja:** `make check` zielone, coverage 100% **całego pakietu** (cli.py też), commit + push, wpis w `PROGRESS.md`.

## Z7 — README i `demo.sh`

Cel: dokument prawdziwy dla tego commita i demo działające bez crona, bez systemd, bez sieci.

**README — sekcje w tej kolejności:**

1. *Why* — zostaje obecne (3–6 zdań).
2. *What it does* — komendy z **prawdziwymi flagami** z Z6C (`scan`, `scan --file`, `scan --system`, `explain`, `diff`, `rules`), bez obietnic których nie ma.
3. *Install* — **prawda**: nie ma jeszcze wydania na PyPI, więc
   `python -m pip install "cronopsy @ git+https://github.com/Matrinus/cronopsy"`; zdanie „PyPI release tracked in Z8".
   `pipx install cronopsy` ZAKAZANE, dopóki pakietu nie ma w indeksie.
4. *Sample output* — **wklejone z prawdziwego uruchomienia** `cronopsy scan --file tests/fixtures/cron/user.crontab`
   (i `--json` poskracany) — bez wymyślania liczb.
5. *Rules (v0.1)* — tabela 11 reguł z linkami `docs/checks/CRNxxx.md`.
6. *Exit codes* — tabela 0/1/2, zgodna z `cli.py`.
7. *What it does not detect* — brak `L`/`W`/`#` w wyrażeniach, różnice implementacji cronów (vixie/cronie/busybox)
   wykrywane tylko tam gdzie reguła mówi, brak K8s/Windows, brak analizy logów/journala (v0.2), heurystyki CRN005/CRN006/CRN008.
8. *CI usage* — przykład kroku z `--json` i `--strict`.
9. *Status* — `**Status: v0.1.0 (pre-release)**` + jedno zdanie co jest zrobione.

**`demo.sh`** (root repo, `bash demo.sh`) — bez zmiennych env, używa plików z `tests/fixtures/` i `mktemp -d`;
kroki: (1) `scan --file user.crontab` → exit 1 i podsumowanie, (2) `scan --file` czystego pliku z tmp → exit 0,
(3) `explain "0 3 * * 1" --tz Europe/Warsaw --count 3`, (4) `diff` dwóch plików z tmp, (5) `rules | head -3`;
kończy `all 5 steps behaved as expected`, exit 0. `make demo`.

**Testy (`tests/test_readme.py`, 9 wierszy):**

| # | przypadek | oczekiwanie |
|---|---|---|
| 1 | każda komenda `cronopsy ...` z README | `--help`/parser zna subkomendę i flagi (parsowanie README) |
| 2 | `**Status: v0.1.0**` vs `cronopsy.__version__` | zgodne (pre-release dopuszczalne) |
| 3 | tabela exit codes w README | zbiór kodów == faktyczne kody z testów CLI |
| 4 | przykłady `--tz`, `--file` z README | `scan --file tests/fixtures/cron/user.crontab` daje exit 1, a `explain` exit 0 |
| 5 | README zawiera `git+https://github.com/Matrinus/cronopsy` i NIE zawiera `pipx install cronopsy` | prawda |
| 6 | README linkuje wszystkie 11 `docs/checks/CRNxxx.md` i pliki istnieją | 11/11 |
| 7 | `demo.sh` dwa razy | exit 0, identyczny output, `no changes` w kroku diff |
| 8 | `demo.sh` nie dotyka prawdziwego `crontab -l` ani `$HOME` | brak wywołania `crontab`/`systemctl` w skrypcie (grep) |
| 9 | `make demo` | exit 0 |

**Czego NIE robić w Z7:** żadnego `Dockerfile`, żadnego taga, żadnych zmian w `src/` (jeśli README czegoś nie może
opisać prawdziwie — popraw README, nie kod; wyjątkiem jest ewidentny błąd, który zgłosisz).

**Akceptacja:** `make check` zielone, `bash demo.sh` exit 0 dwa razy identycznie, commit + push, wpis w `PROGRESS.md`.

## Z8 — Docker, workflow release, CHANGELOG (tag i PyPI robi Hermes)

**Cel:** obraz, który skanuje crontab z wolumenu, i wydanie gotowe do wypchnięcia. **Nie twórz taga, nie publikuj.**

**Pliki:**

- `Dockerfile` (w katalogu głównym): `FROM python:3.12-alpine`, `WORKDIR /w`, `COPY src /w/src`, `COPY pyproject.toml README.md /w/`,
  `RUN pip install --no-cache-dir .` (bez extra dev), `ENTRYPOINT ["cronopsy"]`. Bez `crontab`/`systemctl` w obrazie (jak w alpine bywa).
- `CHANGELOG.md`: Keep a Changelog, `## [0.1.0] - 2026-12-16`, sekcje Added (parser, next_runs z DST, sources crontab/systemd,
  11 reguł CRN001–CRN011, `diff`, CLI `scan/explain/diff/rules`, `--json`, `--strict`, `--dry-run`-owych rzeczy nie ma).
- `.github/workflows/release.yml`: wyzwalane `push` na tag `v*`.
  - job `build`: sprawdzenie wersji `pyproject.toml` == `src/cronopsy/__init__.py` == tag (bez `v`), `python -m build`,
    `twine check dist/*`, `upload-artifact`, notatki z `CHANGELOG.md` dla wersji + dopisane na końcu `sha256sum dist/*`
    w bloku kodu, `softprops/action-gh-release@v2` z `dist/*` i `body_path`.
  - job `publish`: `needs: build`, `environment: pypi`, `permissions: id-token: write`, `download-artifact`, `pypa/gh-action-pypi-publish@release/v1`;
    **żadnego hasła/tokenu**. (Pending publisher dla `cronopsy` na PyPI dodaje Darek przed wypchnięciem taga — nie twoja sprawa, ale workflow ma być gotowy.)
- `README.md`: sekcja *Docker* (dodaj po *Install*):
  ```
  docker build -t cronopsy .
  docker run --rm -v "$PWD":/w cronopsy scan --file /w/crontab
  docker run --rm -v /etc/cron.d:/etc/cron.d:ro cronopsy scan --system
  ```
  z JAWNYM zdaniem, że `--system` w obrazie widzi tylko to, co zamontowano (nie ma `systemctl` ani `crontab -l`), więc domyślnie w kontenerze działa `--file`/zamontowane `cron.d`.
  W *Install*: nadal git (PyPI dopiero po tagu), **nie** `pipx install cronopsy`.
- `tests/test_release.py` (6 wierszy): Dockerfile (FROM alpine, ENTRYPOINT, COPY src, pip install bez `[dev]`),
  CHANGELOG ma `[0.1.0] - 2026-12-16`, workflow ma build/twine/upload/release/OIDC publish i żadnego `password`,
  wersje `pyproject == __init__ == "0.1.0"`, README ma sekcję Docker z tymi trzema komendami, README nie ma `pipx install cronopsy`.

**Czego NIE robić w Z8:** żadnego taga, żadnej publikacji, żadnych zmian w `src/`, żadnego `packaging/homebrew` (nie było w kontrakcie),
żadnej zmiany README poza wskazanymi miejscami.

**Akceptacja:** `make check` zielone, commit + push, wpis w `PROGRESS.md`. (Docker build sprawdzi Hermes, jeśli maszyna go ma; na Macu Dockera brak — na fbr5 jest.)


## Z10 — GitHub Action: `uses: Matrinus/cronopsy@v0.1.0` (dystrybucja, bez zmian w src/)

Cel: cronopsy da się użyć w cudzym CI jednym krokiem `uses:`. Bez nowych zależności, bez zmian w `src/`,
bez taga i bez publikacji (repo ma już tag `v0.1.0`; Action z gałęzi `main` też musi działać).

### `action.yml` (composite, w katalogu głównym)

```yaml
name: cronopsy
description: Lint crontabs and systemd timers; fail the job on findings
author: Matrinus
branding:
  icon: clock
  color: orange
inputs:
  file:        # ścieżka do pliku crontab; pusta = nie skanuj pliku
    required: false
    default: ""
  system:      # "true" = skanuj crontab/systemd timery runnera (--system)
    required: false
    default: "false"
  strict:      # "true" = także findings info failują job (--strict)
    required: false
    default: "true"
runs:
  using: composite
  steps:
    - actions/setup-python@v5 z python-version "3.12"
    - pip install "${{ github.action_path }}"   (shell: bash)
    - krok bash budujący argumenty: [--file "$INPUT_FILE"] gdy file niepuste; [--system] gdy system == true;
      [--strict] gdy strict == true; potem `cronopsy scan <args>` — użyj env: dla inputs, nie wstawiaj ${{ }} do run
      bez cudzysłowów (inputy przez `env:` i "$VAR")
```
Co najmniej jeden z `file`/`system` musi być ustawiony — jeśli `file` puste i `system` != true, krok kończy się
czytelnym błędem (`::error::` lub echo na stderr) i exit 2, zamiast `cronopsy scan` bez argumentów.

### `.github/workflows/action-test.yml`

`on: [push, pull_request]`, same joby na `ubuntu-latest` (żadnych macos):
- `passes`: checkout@v4, `uses: ./` z `file: tests/fixtures/action/clean.crontab` → `steps.<id>.outcome == 'success'`;
- `fails-on-findings`: checkout@v4, `uses: ./` (`continue-on-error: true`) z `file: tests/fixtures/action/findings.crontab` →
  outcome `failure`; opcjonalnie job `fails-without-target` z pustym `file` i `system: "false"` → outcome `failure`.

Fixtures nowe (`tests/fixtures/action/`):
- `clean.crontab` — 2–3 wpisy bez żadnego findingu (żadnych `MAILTO=""`, duplikatów pory, `%`, itd.);
- `findings.crontab` — co najmniej jeden finding `error` (np. `61 * * * * /bin/x` lub `0 0 31 2 * /bin/x`).

### README

W `## CI usage` dodaj na początku podsekcję `### GitHub Action` z przykładem:
```yaml
- uses: actions/checkout@v4
- uses: Matrinus/cronopsy@v0.1.0
  with:
    file: deploy.crontab
    strict: "true"
```
oraz tabelę wejść (`file`, `system`, `strict` z domyślnymi) i zdanie, że krok failuje, gdy `cronopsy scan` zwróci 1,
oraz że `system: "true"` skanuje crontab/systemd timery runnera. Dotychczasowy przykład `run: cronopsy scan …` zostaje.
Nie pisz, że Action jest w Marketplace. Nie ruszaj reszty README (Status/Install bez zmian — PyPI czeka na Darka).

### Testy (`tests/test_distribution.py`, ok. 6 przypadków; bez PyYAML — czytaj pliki jako tekst)

1. `action.yml` istnieje, ma `using: composite`, `name: cronopsy`, `author: Matrinus`, wszystkie trzy inputy z defaultami, krok `pip install` ze ścieżką akcji i wywołanie `cronopsy scan`.
2. `action.yml` przekazuje inputy przez `env:` (żadnego `${{ inputs.* }}` wprost w `run:`).
3. Workflow `action-test.yml` istnieje, używa `uses: ./`, fixture'y z niego istnieją na dysku.
4. `clean.crontab` nie ma żadnego findingu: uruchom w teście `cronopsy.cli.main(["scan","--file", <clean>])` → exit 0.
5. `findings.crontab` ma finding `error`: `main(["scan","--file", <findings>])` → exit 1.
6. README zawiera `### GitHub Action`, `uses: Matrinus/cronopsy@v0.1.0`, tabelę z `strict` i `system`.

**Czego NIE robić:** nie ruszaj `src/`, `pyproject.toml`, wersji, CHANGELOG (poza jednym wpisem w `PROGRESS.md`), `demo.sh`,
`Dockerfile`, `docs/demo.txt`. Nie dodawaj `.pre-commit-hooks.yaml` (hook nie pasuje: `cronopsy scan` wymaga `--file`/`--system`,
a pre-commit podaje listę plików). Bez taga, bez publish.

**Akceptacja:** `make check` zielone (89 + nowe), `bash demo.sh` exit 0, commit + push, wpis w `PROGRESS.md` z hashem.
