#!/usr/bin/env bash
# cronopsy demo — five steps without cron, systemd or network.
# Usage: bash demo.sh  (or `make demo`). Exits 0 when every step behaved
# as expected. Output is deterministic: only relative paths are printed.
set -u

repo_root="$(cd "$(dirname "$0")" && pwd)"
cd "$repo_root"

tmpdir="$(mktemp -d)"
trap 'rm -rf "$tmpdir"' EXIT

step() { printf '\n== %s\n' "$1"; }
fail() { printf 'demo: %s\n' "$1" >&2; exit 1; }

step '1. scan tests/fixtures/cron/user.crontab (expect exit 1)'
cronopsy scan --file tests/fixtures/cron/user.crontab
status=$?
[ "$status" -eq 1 ] || fail "step 1: expected exit 1, got $status"

step '2. scan a clean file (expect exit 0)'
cd "$tmpdir"
cat > clean.crontab <<'EOF'
PATH=/usr/local/bin:/usr/bin
MAILTO="ops@example.com"
0 5 * * 1 /usr/local/bin/backup --quiet > /var/log/backup.log 2>&1
EOF
cronopsy scan --file clean.crontab
status=$?
[ "$status" -eq 0 ] || fail "step 2: expected exit 0, got $status"

step '3. explain "0 3 * * 1" in Europe/Warsaw (expect exit 0)'
cronopsy explain "0 3 * * 1" --tz Europe/Warsaw --count 3
status=$?
[ "$status" -eq 0 ] || fail "step 3: expected exit 0, got $status"

step '4. diff two files (expect "no changes")'
cp clean.crontab old.crontab
cp clean.crontab new.crontab
cronopsy diff old.crontab new.crontab
status=$?
[ "$status" -eq 0 ] || fail "step 4: expected exit 0, got $status"

step '5. first three rules (expect exit 0)'
cronopsy rules | head -3
status=${PIPESTATUS[0]}
[ "$status" -eq 0 ] || fail "step 5: expected exit 0, got $status"

printf '\nall 5 steps behaved as expected\n'