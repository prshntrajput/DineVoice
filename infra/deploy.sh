#!/usr/bin/env bash
# Brings one version to this server, and goes back by itself if it does not start.
#
#   infra/deploy.sh VERSION      the long number of a commit whose checks are green
#
# To go back later, give it the number of the older version. That works because a new version may
# only add to the tables. It must never remove what the version before still needs.
set -euo pipefail
cd "$(dirname "$0")/.."

version=${1:?"Which version? infra/deploy.sh VERSION"}
remember=infra/.running-version
before=$(cat "$remember" 2>/dev/null || true)
images=$(sed -n 's/^IMAGE_PREFIX=//p' infra/.env)

compose() { docker compose --env-file infra/.env -f infra/docker-compose.prod.yml "$@"; }

start() {
  export TAG=$1
  # The tables first, while the version before still runs. If this fails, nobody notices.
  compose pull --quiet api web &&
    compose run --rm --no-deps -T migrate &&
    compose up --detach --no-build --wait --remove-orphans
}

if [[ -z $before ]]; then
  # The very first time there is no database yet.
  TAG=$version compose up --detach --wait postgres
else
  echo "First a copy of the database ..."
  TAG=$before compose exec -T backup python -m app.backup make
fi

echo "Starting $version ..."
if ! start "$version"; then
  TAG=$version compose logs --tail 30 migrate api web || true
  echo "$version does not work." >&2
  if [[ -n $before ]]; then
    echo "Going back to $before ..." >&2
    start "$before"
  fi
  exit 1
fi
echo "$version" > "$remember"

# Only this version and the one before stay on the disk.
docker images --format '{{.Repository}}:{{.Tag}}' "$images-*" |
  grep -v -e ":$version\$" -e ":${before:-$version}\$" | xargs --no-run-if-empty docker rmi > /dev/null || true
echo "It runs: https://$(sed -n 's/^SITE_ADDRESS=//p' infra/.env)"
