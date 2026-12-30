#!/usr/bin/env bash
# Puts a copy of the database into a NEW database next to the real one. It never touches the real
# one, so you can always try it.
#
#   infra/restore.sh                         shows the copies
#   infra/restore.sh NAME                    makes the database "restored"
#   infra/restore.sh NAME other_name
#
# To really use it afterwards: stop api, worker, scheduler, monitor and backup, then rename the
# two databases with ALTER DATABASE ... RENAME TO ..., and start everything again.
set -euo pipefail
cd "$(dirname "$0")/.."

compose() {
  if [[ -f infra/.env ]]; then
    docker compose --env-file infra/.env -f infra/docker-compose.prod.yml "$@"
  else
    infra/trial.sh "$@"
  fi
}

if [[ $# == 0 ]]; then
  compose exec -T backup python -m app.backup list
  exit
fi

name=$1
database=${2:-restored}
if [[ ! $database =~ ^[a-z_]+$ || $database == dinevoice ]]; then
  echo "Choose another name for the new database, with only small letters." >&2
  exit 1
fi

in_postgres() { compose exec -T postgres "$@"; }

in_postgres createdb -U dinevoice_owner "$database"
compose exec -T backup sh -c 'python -m app.backup get "$1" /tmp/copy && cat /tmp/copy; rm -f /tmp/copy' _ "$name" |
  in_postgres pg_restore -U dinevoice_owner -d "$database" --exit-on-error --single-transaction
echo "The copy is in the database \"$database\"."
