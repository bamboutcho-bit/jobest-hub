#!/bin/sh
# Entrypoint for docker-compose.local.yml: generates secrets on first start and keeps them in the
# /data volume, so `docker compose up` works with no .env file at all.
set -eu
SECRETS=/data/secrets.env
mkdir -p /data /app/uploads /app/outreach_drafts /app/candidate_data

rand() { python -c "import secrets; print(secrets.token_urlsafe($1))"; }

if [ ! -s "$SECRETS" ]; then
    umask 077
    admin_pw="$(rand 12)"
    {
        echo "AUTH_SECRET_KEY=$(rand 48)"
        echo "N8N_WEBHOOK_SECRET=$(rand 32)"
        echo "ADMIN_PASSWORD=$admin_pw"
        echo "DASHBOARD_PASSWORD=$admin_pw"
    } > "$SECRETS.tmp"
    mv "$SECRETS.tmp" "$SECRETS"
    echo "[JoBestHub] First start: generated secrets in the jobesthub-data volume."
fi

# Values from .env / compose win; generated ones only fill the gaps.
while IFS='=' read -r key value; do
    eval "current=\${$key:-}"
    [ -n "$current" ] || export "$key=$value"
done < "$SECRETS"

if [ "${1:-}" = "python" ] && [ "${2:-}" = "scripts/dashboard.py" ]; then
    echo "[JoBestHub] Open http://localhost:${HOST_PORT:-8080} and create your account (Sign up)."
    echo "[JoBestHub] Admin login: ${ADMIN_EMAIL:-admin}  (password: docker compose -f docker-compose.local.yml exec jobesthub cat /data/secrets.env)"
fi
exec "$@"
