#!/usr/bin/env bash
# if any of the commands in your code fails for any reason, the entire script fails
set -o errexit
# fail exit if one of your pipe command fails
set -o pipefail
# exits if any of your variables is not set
set -o nounset
# the laptop compose does not set it (development); docker-compose.prod.yml sets config.settings.production
export DJANGO_SETTINGS_MODULE="${DJANGO_SETTINGS_MODULE:-config.settings.development}"

# collectstatic only when the static sources changed (WhiteNoise compresses ~400 files each run:
# too slow for the weak laptop to do on every restart). The hash covers static/ (incl. the built
# static/css/app.css and vendor files) and requirements.txt (admin/DRF static comes from packages).
STATIC_HASH_FILE="asserts/.static_hash"
new_hash="$( { find static -type f -print0 | sort -z | xargs -0 sha256sum; sha256sum requirements.txt; } | sha256sum | cut -d' ' -f1)"
old_hash="$(cat "$STATIC_HASH_FILE" 2>/dev/null || true)"
if [ "$new_hash" != "$old_hash" ] || [ ! -d asserts/css ]; then
  echo "Collecting static files (sources changed)..."
  python manage.py collectstatic --noinput
  mkdir -p asserts
  echo "$new_hash" > "$STATIC_HASH_FILE"
else
  echo "Static files unchanged, skipping collectstatic."
fi

echo "Starting Gunicorn..."
# 2 threaded workers: ~2 x 120 MB RSS instead of 3 sync workers; --max-requests recycles workers
# so memory cannot creep up on a laptop that runs for weeks; --timeout 120 for Telegram PDF sending.
# The VPS (docker-compose.prod.yml) sets the GUNICORN_* values for a 1 GB server; the laptop uses these defaults.
extra_args=()
# behind Caddy: trust its X-Forwarded-Proto/For (gunicorn listens only on the internal Docker network)
if [ -n "${GUNICORN_FORWARDED_ALLOW_IPS:-}" ]; then
  extra_args+=(--forwarded-allow-ips "$GUNICORN_FORWARDED_ALLOW_IPS")
fi
if [ -n "${GUNICORN_ACCESS_LOGFILE:-}" ]; then
  extra_args+=(--access-logfile "$GUNICORN_ACCESS_LOGFILE")
fi
exec gunicorn config.wsgi:application \
  --bind 0.0.0.0:8088 \
  --workers "${GUNICORN_WORKERS:-2}" --threads "${GUNICORN_THREADS:-4}" --worker-class gthread \
  --timeout "${GUNICORN_TIMEOUT:-120}" \
  --max-requests "${GUNICORN_MAX_REQUESTS:-1000}" --max-requests-jitter "${GUNICORN_MAX_REQUESTS_JITTER:-100}" \
  ${extra_args[@]+"${extra_args[@]}"}
