#!/usr/bin/env bash
# Checks the production setup that "infra/trial.sh up" started. It needs no AI keys.
set -euo pipefail
cd "$(dirname "$0")/.."

SITE=https://localhost:8443
answer=$(mktemp)
trap 'rm -f "$answer"' EXIT

# Our own certificate is unknown to curl, so it may skip this check. Only here.
visit() { curl --silent --insecure --max-time 20 "$@"; }
status() { visit --output /dev/null --write-out '%{http_code}' "$@"; }
sql() { infra/trial.sh exec -T postgres psql -U dinevoice_owner -d "$1" -tAc "$2"; }

expect() { # what, wanted, got
  if [[ "$2" == "$3" ]]; then echo "ok    $1"; else echo "WRONG $1: wanted '$2', got '$3'"; exit 1; fi
}

echo "--- the door"
expect "API is ready" '{"database":true,"redis":true}' "$(visit $SITE/api/v1/health/ready)"
expect "login page" 200 "$(status $SITE/login)"
expect "nobody sees the list of our API" 404 "$(status $SITE/docs)"
expect "without a login" 401 "$(status $SITE/api/v1/feedback)"
expect "from another website" 403 "$(status -X POST -H 'Origin: https://evil.example' $SITE/api/v1/auth/login)"
visit --head $SITE/login > "$answer"
for header in strict-transport-security content-security-policy x-content-type-options permissions-policy; do
  expect "header $header" 1 "$(grep -ci "^$header:" "$answer")"
done

echo "--- the visitor's address"
# Ten wrong logins with ten made-up addresses. If we believed them, no limit would ever be reached.
for number in {1..10}; do
  last=$(status -H "Origin: $SITE" -H "X-Forwarded-For: 10.0.0.$number" \
    --json '{"email": "nobody@example.com", "password": "wrong-password"}' $SITE/api/v1/auth/login)
done
expect "too many wrong logins" 429 "$last"

echo "--- the programs"
for service in api worker scheduler monitor backup web; do
  expect "$service is not root" no \
    "$(infra/trial.sh exec -T $service sh -c '[ "$(id -u)" = 0 ] && echo yes || echo no')"
  expect "$service can't change its files" no \
    "$(infra/trial.sh exec -T $service sh -c 'touch /code/x 2>/dev/null && echo yes || echo no')"
done
expect "the API does not know the owner of the tables" 0 \
  "$(infra/trial.sh exec -T api env | grep -c 'MIGRATION_DATABASE_URL\|SWEEPER_DATABASE_URL' || true)"
expect "Postgres can't reach the internet" no "$(infra/trial.sh exec -T postgres \
  bash -c 'timeout 3 bash -c "</dev/tcp/1.1.1.1/443" 2>/dev/null && echo yes || echo no')"

echo "--- a copy of the database, and back again"
cafe="Copy me $(date +%s)"
sql dinevoice "INSERT INTO restaurants (name) VALUES ('$cafe')" > /dev/null
name=$(infra/trial.sh exec -T backup python -m app.backup make 2> /dev/null | tail -1)
sql dinevoice "DROP DATABASE IF EXISTS smoke_test" > /dev/null 2>&1
infra/restore.sh "$name" smoke_test
expect "the restaurant is back" 1 "$(sql smoke_test "SELECT count(*) FROM restaurants WHERE name = '$cafe'")"
rules="SELECT count(*) FROM pg_policies"
expect "the walls between restaurants are back" "$(sql dinevoice "$rules")" "$(sql smoke_test "$rules")"
rights="SELECT count(*) FROM information_schema.role_table_grants WHERE grantee IN ('app_user', 'app_sweeper')"
expect "the rights are back" "$(sql dinevoice "$rights")" "$(sql smoke_test "$rights")"
sql dinevoice "DROP DATABASE smoke_test" > /dev/null
sql dinevoice "DELETE FROM restaurants WHERE name = '$cafe'" > /dev/null

echo "Everything works."
