#!/usr/bin/env sh
# JoBestHub with Docker (macOS / Linux). Needs Docker Desktop (or Docker Engine) running.
#   ./start-docker.sh          start (builds the first time)
#   ./start-docker.sh stop     stop
#   ./start-docker.sh logs     follow the logs
cd "$(dirname "$0")" || exit 1
COMPOSE="docker compose -f docker-compose.local.yml"
PORT="${JOBESTHUB_PORT:-8080}"
case "${1:-start}" in
  stop) exec $COMPOSE --profile scheduler down ;;
  logs) exec $COMPOSE logs -f ;;
esac
if ! docker info >/dev/null 2>&1; then
  echo "Docker isn't running. Start Docker Desktop (https://www.docker.com/products/docker-desktop/) and try again."
  exit 1
fi
$COMPOSE up -d --build || exit 1
printf "Starting JoBestHub"
i=0
until curl -fsS "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; do
  i=$((i + 1)); [ $i -gt 90 ] && { echo; echo "Not up yet; check: ./start-docker.sh logs"; exit 1; }
  printf "."; sleep 2
done
echo; echo "JoBestHub is running at http://localhost:$PORT  (create your account with Sign up)"
echo "Stop it with: ./start-docker.sh stop"
(command -v xdg-open >/dev/null && xdg-open "http://localhost:$PORT" >/dev/null 2>&1) || (command -v open >/dev/null && open "http://localhost:$PORT") || true
