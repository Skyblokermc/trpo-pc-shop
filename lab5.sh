#!/bin/sh
set -eu
cd "$(dirname "$0")"
export API_PORT=8056
export COMPOSE_PROJECT_NAME=gotham5
export COMPOSE_FILE=compose.yaml:compose.lab5.yaml
if command -v docker-compose >/dev/null 2>&1; then
    exec docker-compose "$@"
fi
exec docker compose "$@"
