#!/usr/bin/env bash
# Zaxirani tekshirish (docs/VPS_DEPLOY.md, 11-bo'lim): eng yangi deploy/backups/ekopen_*.dump (yoki berilgan fayl)
# vaqtinchalik "ekopen_restore_check" bazasiga tiklanadi, asosiy sonlar ko'rsatiladi, keyin baza o'chiriladi.
# Ishlayotgan bazaga tegmaydi. Ishga tushirish (loyiha papkasida):  ./deploy/restore_check.sh [fayl.dump]
set -Eeuo pipefail
IFS=$'\n\t'

cd "$(dirname "$0")/.."
DC=(docker compose --env-file .env.prod -f docker-compose.prod.yml)
CHECK_DB="ekopen_restore_check"

dump="${1:-}"
if [ -z "$dump" ]; then
  dump="$(find deploy/backups -maxdepth 1 -name 'ekopen_*.dump' -type f -printf '%T@ %p\n' 2>/dev/null \
    | sort -rn | head -n 1 | cut -d' ' -f2-)"
fi
if [ -z "$dump" ] || [ ! -s "$dump" ]; then
  echo "[FAIL] Zaxira fayli topilmadi → docker compose --env-file .env.prod -f docker-compose.prod.yml run --rm -T web python manage.py backup_database"
  exit 1
fi
echo "Tekshirilayotgan zaxira: $dump ($(du -h "$dump" | cut -f1))"

db_sh() {
  # $1: shell code run inside the db container (POSTGRES_USER comes from the container's environment)
  "${DC[@]}" exec -T db sh -c "$1"
}

cleanup() {
  db_sh "dropdb --if-exists -U \"\$POSTGRES_USER\" $CHECK_DB" >/dev/null 2>&1 || true
}
trap cleanup EXIT

db_sh "dropdb --if-exists -U \"\$POSTGRES_USER\" $CHECK_DB 2>/dev/null; createdb -U \"\$POSTGRES_USER\" $CHECK_DB"
if ! db_sh "pg_restore --no-owner --no-privileges --exit-on-error -U \"\$POSTGRES_USER\" -d $CHECK_DB" < "$dump"; then
  echo "[FAIL] Zaxirani tiklab bo'lmadi: $dump"
  exit 1
fi
echo "[OK] Zaxira vaqtinchalik bazaga tiklandi. Sonlar:"
db_sh "psql -v ON_ERROR_STOP=1 -U \"\$POSTGRES_USER\" -d $CHECK_DB -At -F ' | '" < deploy/counts.sql
echo "[OK] Vaqtinchalik baza o'chiriladi ($CHECK_DB)."
