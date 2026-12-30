#!/usr/bin/env bash
# The production setup on your own computer.
#
#   infra/trial.sh up          builds and starts it, then open https://localhost:8443
#   infra/trial.sh logs api    any other command of "docker compose" works too
#   infra/trial.sh down        stops it and deletes its data
set -euo pipefail
cd "$(dirname "$0")/.."

# The two API keys come from your normal settings. What trial.env says about the rest wins.
keys=()
if [[ -f backend/.env ]]; then keys=(--env-file backend/.env); fi

compose() {
  docker compose "${keys[@]}" --env-file infra/trial.env \
    -f infra/docker-compose.prod.yml -f infra/docker-compose.trial.yml -p dinevoice-trial "$@"
}

case "${1:-}" in
  up) compose up --build --detach --wait ;;
  down) compose down --volumes ;;
  *) compose "$@" ;;
esac
