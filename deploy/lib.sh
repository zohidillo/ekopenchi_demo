# shellcheck shell=bash
# Shared by deploy/deploy.sh and deploy/update.sh (sourced, never run on its own):
# Uzbek status lines [OK]/[FIX]/[WARN]/[FAIL], a log file with every secret from .env.prod masked,
# docker compose with .env.prod, confirmations and the .env.prod checks.

ENV_FILE=".env.prod"
ENV_EXAMPLE=".env.prod.example"
COMPOSE=(docker compose --env-file "$ENV_FILE" -f docker-compose.prod.yml)
LOG_DIR="deploy/logs"
# used by the scripts that source this file
# shellcheck disable=SC2034
BACKUP_DIR="deploy/backups"
# shellcheck disable=SC2034
DEPLOYED_MARKER="$LOG_DIR/.deployed"
LOG_FILE="/dev/null"
SUMMARY=()
SECRETS=()
FAILS=0
WARNS=0
FIXES=0
ASSUME_YES=0
# characters docker compose would interpolate or split in an env file value: $ " ' ` \ and whitespace
UNSAFE_VALUE_CHARS='[$"'"'"'`\\[:space:]]'

if [ -t 1 ]; then
  C_RED=$'\e[31m'; C_GREEN=$'\e[32m'; C_YELLOW=$'\e[33m'; C_BLUE=$'\e[36m'; C_BOLD=$'\e[1m'; C_OFF=$'\e[0m'
else
  C_RED=""; C_GREEN=""; C_YELLOW=""; C_BLUE=""; C_BOLD=""; C_OFF=""
fi

log_init() {
  # $1: script name; the log is written only by root and readable only by root
  mkdir -p "$LOG_DIR"
  chmod 700 "$LOG_DIR" 2>/dev/null || true
  LOG_FILE="$LOG_DIR/${1}_$(date +%Y-%m-%d_%H%M%S).log"
  : > "$LOG_FILE"
  chmod 600 "$LOG_FILE" 2>/dev/null || true
}

strip_quotes() {
  local value="$1"
  value="${value%$'\r'}"
  if [[ "$value" =~ ^\"(.*)\"$ ]] || [[ "$value" =~ ^\'(.*)\'$ ]]; then
    value="${BASH_REMATCH[1]}"
  fi
  printf '%s' "$value"
}

env_get() {
  # value of $1 in .env.prod (the last line wins, like docker compose); the file is never sourced or executed
  local line
  line="$(grep -E "^[[:space:]]*$1=" "$ENV_FILE" 2>/dev/null | tail -n 1 || true)"
  [ -n "$line" ] || return 0
  strip_quotes "${line#*=}"
}

load_secrets() {
  # every value of a key that looks like a password, key, token or passphrase is masked in output and log
  SECRETS=()
  [ -r "$ENV_FILE" ] || return 0
  local key value
  while IFS='=' read -r key value || [ -n "$key" ]; do
    key="${key//[[:space:]]/}"
    case "$key" in '' | \#*) continue ;; esac
    if [[ "$key" =~ (PASSWORD|SECRET|KEY|TOKEN|PASSPHRASE) ]]; then
      value="$(strip_quotes "$value")"
      if [ "${#value}" -ge 4 ]; then SECRETS+=("$value"); fi
    fi
  done < "$ENV_FILE"
}

mask() {
  local text="$1" secret
  for secret in ${SECRETS[@]+"${SECRETS[@]}"}; do
    text="${text//"$secret"/***}"
  done
  printf '%s' "$text"
}

mask_stream() {
  local line
  while IFS= read -r line || [ -n "$line" ]; do
    mask "$line"
    printf '\n'
  done
}

log() {
  printf '%s\n' "$(mask "$*")" >> "$LOG_FILE"
}

say() {
  local text
  text="$(mask "$*")"
  printf '%s\n' "$text"
  printf '%s\n' "$text" >> "$LOG_FILE"
}

section() {
  printf '\n%s== %s ==%s\n' "$C_BOLD" "$1" "$C_OFF"
  log ""
  log "== $1 =="
}

status() {
  # $1: OK|FIX|WARN|FAIL, $2: what, $3 (optional): the exact command that fixes it
  local level="$1" text="$2" remedy="${3:-}" color="" line
  case "$level" in
    OK) color="$C_GREEN" ;;
    FIX) color="$C_BLUE"; FIXES=$((FIXES + 1)) ;;
    WARN) color="$C_YELLOW"; WARNS=$((WARNS + 1)) ;;
    FAIL) color="$C_RED"; FAILS=$((FAILS + 1)) ;;
  esac
  line="[$level] $text"
  if [ -n "$remedy" ]; then line="$line → $remedy"; fi
  line="$(mask "$line")"
  printf '%s%s%s\n' "$color" "$line" "$C_OFF"
  printf '%s\n' "$line" >> "$LOG_FILE"
  SUMMARY+=("$line")
}
ok() { status OK "$@"; }
fixed() { status FIX "$@"; }
warn() { status WARN "$@"; }
fail() { status FAIL "$@"; }

run_logged() {
  # runs a command with no stdin; its output goes (masked) to the log only; returns the command's exit code
  local had_e=0 rc
  case "$-" in *e*) had_e=1 ;; esac
  log "\$ $*"
  set +e
  "$@" < /dev/null 2>&1 | mask_stream >> "$LOG_FILE"
  rc="${PIPESTATUS[0]}"
  if [ "$had_e" = 1 ]; then set -e; fi
  return "$rc"
}

show_log_tail() {
  # the last lines of the (already masked) log, for a failed step
  tail -n "${1:-20}" "$LOG_FILE" | sed 's/^/    /'
}

dc() {
  "${COMPOSE[@]}" "$@"
}

confirm() {
  # $1: question, $2: the word the owner must type; --yes answers it
  local answer=""
  if [ "$ASSUME_YES" = 1 ]; then
    log "(--yes) $1 → $2"
    return 0
  fi
  printf '%s%s%s [davom etish uchun "%s" deb yozing]: ' "$C_BOLD" "$1" "$C_OFF" "$2"
  if ! IFS= read -r answer; then
    printf '\n'
    log "savol: $1 | javob yo'q (stdin yopiq)"
    return 1
  fi
  log "savol: $1 | javob: $answer"
  [ "$answer" = "$2" ]
}

red_box() {
  local line width=0
  for line in "$@"; do
    if [ "${#line}" -gt "$width" ]; then width="${#line}"; fi
  done
  local border
  border="$(printf '%*s' $((width + 4)) '' | tr ' ' '#')"
  printf '%s%s\n' "$C_RED$C_BOLD" "$border"
  for line in "$@"; do
    printf '# %-*s #\n' "$width" "$line"
  done
  printf '%s%s\n' "$border" "$C_OFF"
  for line in "$@"; do log "!! $line"; done
}

container_state() {
  # health (or plain state) of a compose service's container, empty when it has none
  local id
  id="$(dc ps -q "$1" 2>/dev/null | head -n 1 || true)"
  [ -n "$id" ] || return 0
  docker inspect -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "$id" 2>/dev/null || true
}

wait_healthy() {
  # $1: service, $2: seconds
  local waited=0 state
  while [ "$waited" -lt "$2" ]; do
    state="$(container_state "$1")"
    if [ "$state" = "healthy" ]; then return 0; fi
    sleep 5
    waited=$((waited + 5))
  done
  return 1
}

db_psql() {
  # psql inside the db container (credentials from the container's own environment); SQL on stdin
  # shellcheck disable=SC2016  # expanded by the container's shell
  dc exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -X -q -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -F " | "'
}

db_public_tables() {
  echo "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public';" | db_psql 2>/dev/null | tr -d '[:space:]'
}

print_counts() {
  local rows row
  if ! rows="$(db_psql < deploy/counts.sql 2>&1)"; then
    warn "Sonlarni o'qib bo'lmadi: $(mask "$rows" | tail -n 1)"
    return 0
  fi
  say "    ------------------------------------------"
  while IFS= read -r row; do
    say "    $(printf '%-24s %s' "${row%% | *}" "${row#* | }")"
  done <<< "$rows"
  say "    ------------------------------------------"
}

print_summary() {
  local line
  section "Yakuniy jadval"
  for line in ${SUMMARY[@]+"${SUMMARY[@]}"}; do
    case "$line" in
      "[OK]"*) printf '%s%s%s\n' "$C_GREEN" "$line" "$C_OFF" ;;
      "[FIX]"*) printf '%s%s%s\n' "$C_BLUE" "$line" "$C_OFF" ;;
      "[WARN]"*) printf '%s%s%s\n' "$C_YELLOW" "$line" "$C_OFF" ;;
      "[FAIL]"*) printf '%s%s%s\n' "$C_RED" "$line" "$C_OFF" ;;
    esac
  done
  say ""
  say "Natija: $FAILS ta FAIL, $WARNS ta WARN, $FIXES ta FIX. To'liq log: $LOG_FILE"
}

check_env_file() {
  # $1: 1 = may fix the file mode (real run), 0 = report only
  local may_fix="$1" key value problems=0
  if [ ! -f "$ENV_FILE" ]; then
    fail ".env.prod topilmadi" "cp .env.prod.example .env.prod && nano .env.prod"
    return 0
  fi
  local mode
  mode="$(stat -c '%a' "$ENV_FILE")"
  if [ "$mode" = "600" ]; then
    ok ".env.prod huquqlari 600"
  elif [ "$may_fix" = 1 ]; then
    chmod 600 "$ENV_FILE"
    fixed ".env.prod huquqlari $mode → 600"
  else
    warn ".env.prod huquqlari $mode (600 bo'lishi kerak)" "chmod 600 .env.prod"
  fi

  while IFS= read -r key; do
    value="$(env_get "$key")"
    if ! grep -qE "^[[:space:]]*$key=" "$ENV_FILE"; then
      fail ".env.prod: $key yo'q" "nano .env.prod  # $key=... qatorini qo'shing (.env.prod.example'ga qarang)"
      problems=$((problems + 1))
    elif [ -z "$value" ]; then
      fail ".env.prod: $key bo'sh" "nano .env.prod"
      problems=$((problems + 1))
    elif [[ "$value" == *CHANGE_ME* ]] || [[ "$value" =~ \<.*\> ]] || [[ "${value,,}" == *example* ]]; then
      fail ".env.prod: $key hali namuna qiymatda (CHANGE_ME / <...> / example)" "nano .env.prod"
      problems=$((problems + 1))
    elif [[ "$value" =~ $UNSAFE_VALUE_CHARS ]]; then
      fail ".env.prod: $key qiymatida \$, qo'shtirnoq, bo'sh joy yoki \\ bor (docker compose buzadi)" "openssl rand -hex 32  # yangi qiymat yarating"
      problems=$((problems + 1))
    fi
  done < <(grep -E '^[A-Z_][A-Z0-9_]*=' "$ENV_EXAMPLE" | cut -d= -f1)
  if [ "$problems" = 0 ]; then ok ".env.prod: .env.prod.example'dagi barcha o'zgaruvchilar to'ldirilgan"; fi

  local secret_key site acme admin tls
  secret_key="$(env_get SECRET_KEY)"
  if [ "${#secret_key}" -lt 50 ]; then
    fail "SECRET_KEY ${#secret_key} belgi (kamida 50)" "openssl rand -hex 32  # natijani SECRET_KEY= ga yozing"
  else
    ok "SECRET_KEY uzunligi ${#secret_key} belgi"
  fi
  local pair db_value pg_value
  for pair in NAME:DB USER:USER PASSWORD:PASSWORD; do
    db_value="$(env_get "DB_${pair%%:*}")"
    pg_value="$(env_get "POSTGRES_${pair#*:}")"
    if [ "$db_value" != "$pg_value" ]; then
      fail "DB_${pair%%:*} va POSTGRES_${pair#*:} har xil" "nano .env.prod  # ikkalasiga bir xil qiymat yozing"
    fi
  done
  if [ "$(env_get DB_HOST)" != "db" ]; then warn "DB_HOST=db bo'lishi kerak (hozir: $(env_get DB_HOST))" "nano .env.prod"; fi

  site="$(env_get SITE_DOMAIN)"
  tls="$(env_get CADDY_TLS)"
  if [[ "$site" =~ ^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$ ]]; then
    ok "SITE_DOMAIN: $site"
  elif [ "$site" = "localhost" ] && [ "$tls" = "internal" ]; then
    warn "SITE_DOMAIN=localhost va CADDY_TLS=internal: faqat lokal sinov rejimi"
  else
    fail "SITE_DOMAIN domen emas: '$site' (https:// va / siz, kichik harflarda, masalan crm.firma.uz)" "nano .env.prod"
  fi
  if [ -n "$tls" ] && [ "$tls" != "acme" ] && [ "$tls" != "internal" ]; then
    fail "CADDY_TLS faqat acme yoki internal bo'lishi mumkin" "nano .env.prod"
  elif [ "$tls" = "internal" ] && [ "$site" != "localhost" ]; then
    warn "CADDY_TLS=internal: brauzer sertifikatga ishonmaydi (faqat sinov uchun)" "nano .env.prod  # CADDY_TLS qatorini o'chiring"
  fi
  local public public_url public_hosts
  public="$(env_get PUBLIC_DOMAIN)"
  public_url="$(env_get PUBLIC_SITE_URL)"
  public_hosts=",$(env_get PUBLIC_SITE_HOSTS | tr -d '[:space:]'),"
  if [ -n "$public" ] && [ "${public,,}" = "${site,,}" ]; then
    fail "PUBLIC_DOMAIN va SITE_DOMAIN bir xil ($public): CRM ochilmay qoladi" "nano .env.prod  # masalan SITE_DOMAIN=crm.firma.uz, PUBLIC_DOMAIN=firma.uz"
  elif [[ "$public" =~ ^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$ ]]; then
    ok "PUBLIC_DOMAIN (ommaviy sayt): $public"
  elif [[ "$public" == *.localhost ]] && [ "$tls" = "internal" ]; then
    warn "PUBLIC_DOMAIN=$public va CADDY_TLS=internal: faqat lokal sinov rejimi"
  else
    fail "PUBLIC_DOMAIN domen emas: '$public' (https:// va / siz, kichik harflarda, masalan firma.uz)" "nano .env.prod"
  fi
  if [ -n "$public" ] && [[ "$public_hosts" != *",$public,"* ]]; then
    fail "PUBLIC_SITE_HOSTS ichida PUBLIC_DOMAIN ($public) yo'q" "nano .env.prod  # PUBLIC_SITE_HOSTS=$public"
  fi
  if [ -n "$public" ] && [ "$public_url" != "https://$public" ]; then
    warn "PUBLIC_SITE_URL=$public_url (odatda https://$public): sitemap va botdagi havolalar shu manzilga" "nano .env.prod"
  fi
  acme="$(env_get ACME_EMAIL)"
  if [[ "$acme" =~ ^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$ ]]; then
    ok "ACME_EMAIL: $acme"
  else
    fail "ACME_EMAIL pochta manzili emas: '$acme'" "nano .env.prod"
  fi
  admin="$(env_get ADMIN_URL)"
  if [ "$admin" = "admin/" ] || [ "$admin" = "admin" ]; then
    warn "ADMIN_URL=admin/ — hamma biladigan manzil" "nano .env.prod  # masalan ADMIN_URL=boshqaruv-$(od -An -N3 -tx1 /dev/urandom | tr -d ' \n')/"
  elif [[ ! "$admin" =~ ^[A-Za-z0-9_-]+(/[A-Za-z0-9_-]+)*/$ ]]; then
    fail "ADMIN_URL faqat harf, raqam, - va _ dan iborat bo'lib, \"/\" bilan tugashi kerak: '$admin'" "nano .env.prod"
  fi
  if [ -n "$(env_get BACKUP_TELEGRAM_CHAT_ID)" ]; then
    local passphrase
    passphrase="$(env_get BACKUP_PASSPHRASE)"
    if [ "${#passphrase}" -lt 20 ]; then
      fail "BACKUP_TELEGRAM_CHAT_ID bor, lekin BACKUP_PASSPHRASE 20 belgidan qisqa" "openssl rand -hex 24  # natijani BACKUP_PASSPHRASE= ga yozing"
    else
      ok "Zaxira Telegram'ga shifrlangan holda yuboriladi"
    fi
  fi
}
