# Progress log

Task | files | measurement | numbers | commit
---- | ----- | ----------- | ------- | ------
Z1 | pyproject.toml, src/cronopsy/__init__.py, src/cronopsy/cli.py, Makefile, .github/workflows/ci.yml, tests/test_cli.py | make check | 5 tests passed, ruff clean, pyright 0 errors, coverage 100% | 5c279cc7048a3f821527192dd290596885d06d67
Z2 | src/cronopsy/parse.py, tests/fixtures/cases_parse.json, tests/test_parse.py | make check | 12 tests passed (5 old + 7 new), ruff clean, pyright 0 errors, coverage 100% (parse.py 104/104 stmts), 120 fixture cases | 0a902e80aebc36dbf23be7cdbd93846de38a7eee
Z3 | src/cronopsy/next.py, tests/test_next.py | make check | 23 tests passed (12 old + 11 new), ruff clean, pyright 0 errors, coverage 100% (next.py 42/42 stmts), test 6 NoRunError 2.75 s, perf 202,580 calls/s (10 000 calls in 0.049 s) | fb3d41a
|Z4 | src/cronopsy/sources.py, tests/fixtures/cron/user.crontab, tests/fixtures/cron/system.crontab, tests/test_sources.py | make check | 33 tests passed (23 old + 10 new), ruff clean, pyright 0 errors, coverage 100% (sources.py 80/80 stmts), gate 4.33 s (pytest 3.36 s) | 6c9300909233611464952e71315c30516180107c
|Z4B | src/cronopsy/sources.py, tests/fixtures/systemd/list-timers.json, tests/fixtures/systemd/show-anacron.timer.txt, tests/fixtures/systemd/show-backup.timer.txt, tests/fixtures/systemd/show-sysstat-collect.timer.txt, tests/test_timers.py | make check | 41 tests passed (33 old + 8 new), ruff clean, pyright 0 errors, coverage 100% (sources.py 173/173 stmts), gate 4.74 s (pytest 3.33 s) | 1d9caad07f9573dc4ccc2737b61794abcf72f184
