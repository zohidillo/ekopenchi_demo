#!/usr/bin/env bash
# shellcheck disable=SC2016  # 'sh -c' strings run in the db container use ITS $POSTGRES_USER / $POSTGRES_DB
# Ekopen CRM — serverdagi dasturni yangilash (docs/VPS_DEPLOY.md, 12-bo'lim):
#   zaxira → git pull → build → migrate --plan (tasdiq) → migrate → up -d → /healthz → tozalash.
# Zaxira olinmasa yoki biror qadam xato bersa, keyingisiga o'tilmaydi; ishlab turgan servislar to'xtatilmaydi.
#   sudo ./deploy/update.sh [--yes] [--no-pull]
set -Eeuo pipefail
IFS=$'\n\t'

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"
# shellcheck source=deploy/lib.sh
. deploy/lib.sh

usage() {
  cat <<'EOF'
Foydalanish: sudo ./deploy/update.sh [opsiyalar]

  --yes       migratsiya uchun tasdiq so'ralmaydi
  --no-pull   git pull qilinmaydi (kod boshqa yo'l bilan yangilangan bo'lsa)
  --help      shu yordam
EOF
}

PULL=1
while [ "$#" -gt 0 ]; do
  case "$1" in
    --yes) ASSUME_YES=1 ;;
    --no-pull) PULL=0 ;;
    -h | --help) usage; exit 0 ;;
    *) printf 'Noma'"'"'lum opsiya: %s\n\n' "$1"; usage; exit 2 ;;
  esac
  shift
done

load_secrets
log_init update
exec 9> "$LOG_DIR/.deploy.lock"
if ! flock -n 9; then
  echo "[FAIL] deploy.sh yoki update.sh allaqachon ishlayapti (boshqa terminalda)."
  exit 1
fi
trap 'rc=$?; if [ "$rc" -ne 0 ]; then printf "\n%s[FAIL] Kutilmagan xato (%s-qator, kod %s). Log: %s%s\n" "$C_RED" "$LINENO" "$rc" "$LOG_FILE" "$C_OFF"; fi' ERR

stop() {
  print_summary
  say "Yangilash to'xtatildi; ishlab turgan servislar o'zgarmadi (agar 5-qadamdan oldin to'xtagan bo'lsa)."
  exit 1
}

manage() {
  dc run --rm -T --no-deps web python manage.py "$@"
}

say "Ekopen CRM yangilash — $(date '+%Y-%m-%d %H:%M:%S') — papka: $PROJECT_DIR"

section "1. Tekshiruvlar"
if [ "$(id -u)" = 0 ]; then ok "root huquqi bor"; else fail "root huquqisiz" "sudo ./deploy/update.sh"; fi
if [ ! -f "$DEPLOYED_MARKER" ]; then
  fail "Server hali o'rnatilmagan" "sudo ./deploy/deploy.sh"
fi
if command -v docker > /dev/null && docker info > /dev/null 2>&1; then
  ok "Docker ishlayapti"
else
  fail "Docker ishlamayapti" "sudo systemctl enable --now docker"
fi
check_env_file 0
load_secrets
if [ "$FAILS" -gt 0 ]; then stop; fi
if [ "$(container_state db)" != "healthy" ]; then
  fail "db konteyneri healthy emas" "docker compose --env-file .env.prod -f docker-compose.prod.yml ps"
  stop
fi
ok "db: healthy"

section "2. Zaxira (yangilashdan oldin)"
if output="$(manage backup_database < /dev/null 2>&1)"; then
  log "$output"
  ok "$(printf '%s\n' "$output" | grep '^Zaxira:' | tail -n 1)"
else
  log "$output"
  fail "Zaxira olinmadi — yangilash boshlanmadi: $(printf '%s\n' "$output" | tail -n 1)" "tail -n 30 $LOG_FILE"
  stop
fi

section "3. Kod (git pull)"
if [ "$PULL" = 1 ]; then
  owner="$(stat -c '%U' .)"
  before="$(git rev-parse --short HEAD)"
  if run_logged sudo -u "$owner" git pull --ff-only; then
    after="$(git rev-parse --short HEAD)"
    if [ "$before" = "$after" ]; then
      ok "Kod o'zgarmagan ($after)"
    else
      ok "Kod yangilandi: $before → $after"
      git log --oneline "$before..$after" | head -n 20 | sed 's/^/    /'
    fi
  else
    fail "git pull --ff-only bo'lmadi (serverda qo'lda o'zgartirilgan fayl bormi?)" "git status"
    show_log_tail 10
    stop
  fi
else
  ok "git pull o'tkazib yuborildi (--no-pull)"
fi

section "4. Build"
say "    yig'ilmoqda..."
if run_logged dc build; then
  ok "Image yig'ildi"
else
  fail "docker compose build xato berdi" "tail -n 60 $LOG_FILE"
  show_log_tail 20
  stop
fi

section "5. Migratsiyalar"
if ! plan="$(manage migrate --plan --no-color < /dev/null 2>&1)"; then
  fail "migrate --plan xato berdi" "tail -n 40 $LOG_FILE"
  printf '%s\n' "$plan" | mask_stream | tail -n 15 | sed 's/^/    /'
  stop
fi
log "$plan"
if printf '%s\n' "$plan" | grep -q 'No planned migration operations'; then
  ok "Yangi migratsiya yo'q"
else
  say "    Bajariladigan migratsiyalar:"
  printf '%s\n' "$plan" | grep -E '^[a-z_]+\.[0-9]{4}' | sed 's/^/      /'
  if ! confirm "Shu migratsiyalar bajarilsinmi? (zaxira 2-qadamda olindi)" "ha"; then
    fail "Migratsiya tasdiqlanmadi — yangi kod ishga tushirilmadi" "sudo ./deploy/update.sh"
    stop
  fi
  if run_logged manage migrate --no-color; then
    ok "migrate bajarildi"
  else
    fail "migrate xato berdi — eski konteynerlar ishlab turibdi; orqaga qaytish: docs/VPS_DEPLOY.md, 13-bo'lim" "tail -n 60 $LOG_FILE"
    show_log_tail 20
    stop
  fi
fi

section "6. Ishga tushirish"
if ! run_logged dc up -d --remove-orphans; then
  fail "docker compose up xato berdi" "tail -n 40 $LOG_FILE"
  stop
fi
if wait_healthy web 300; then
  ok "web: healthy"
else
  fail "web healthy bo'lmadi" "docker compose --env-file .env.prod -f docker-compose.prod.yml logs --tail 60 web"
  stop
fi
domain="$(env_get SITE_DOMAIN)"
public="$(env_get PUBLIC_DOMAIN)"
curl_args=(-fsS --max-time 10)
if [ "$(env_get CADDY_TLS)" = "internal" ]; then
  ca="$(mktemp)"
  dc exec -T caddy cat /data/caddy/pki/authorities/local/root.crt < /dev/null > "$ca" 2> /dev/null || true
  curl_args+=(--cacert "$ca" --resolve "$domain:443:127.0.0.1")
  if [ -n "$public" ]; then curl_args+=(--resolve "$public:443:127.0.0.1"); fi
fi
# the CRM, then the public site (same gunicorn, picked by host)
for host in "$domain" ${public:+"$public"}; do
  body=""
  for _ in 1 2 3 4 5 6; do
    body="$(curl "${curl_args[@]}" "https://$host/healthz" 2> /dev/null || true)"
    if [ "$body" = "ok" ]; then break; fi
    sleep 5
  done
  if [ "$body" = "ok" ]; then
    ok "https://$host/healthz → ok"
  else
    fail "https://$host/healthz javob bermadi" "docker compose --env-file .env.prod -f docker-compose.prod.yml logs --tail 60 caddy web"
  fi
done
rm -f "${ca:-}"

section "7. Tozalash"
run_logged docker image prune -f || true
run_logged docker builder prune -f --filter until=24h || true
ok "Eski image va build keshi tozalandi"
df -h / | sed 's/^/    /'

print_summary
if [ "$FAILS" -gt 0 ]; then exit 1; fi
