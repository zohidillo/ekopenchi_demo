#!/usr/bin/env bash
# shellcheck disable=SC2016  # 'sh -c' strings run in the db container use ITS $POSTGRES_USER / $POSTGRES_DB
# Ekopen CRM — serverga bir buyruq bilan o'rnatish (docs/VPS_DEPLOY.md, "Tez yo'l").
#
#   sudo ./deploy/deploy.sh --check     # faqat tekshiradi, hech narsani o'zgartirmaydi
#   sudo ./deploy/deploy.sh             # tekshiradi, tuzatadi va o'rnatadi (birinchi marta — interaktiv)
#
# 1-qism (tekshiruvlar): OS, xotira/disk, swap, 80/443 portlar, Docker, .env.prod, DNS, dump fayli, laptopdagi bot,
# firewall, journald/vaqt mintaqasi. Bitta [FAIL] bo'lsa ham 2-qismga o'tilmaydi.
# 2-qism (o'rnatish): build, db, restore (faqat bo'sh bazaga), migratsiyadan oldingi zaxira, migrate, sonlar,
# barcha servislar, HTTPS tekshiruvi, kunlik zaxira (cron), tozalash.
# Hech qachon avtomatik qilinmaydi: SSH sozlamalari, bo'sh bo'lmagan bazani ustidan yozish, snapd'ni o'chirish.
# Qayta ishga tushirish xavfsiz: ikkinchi marta hech narsa o'zgarmaydi.
set -Eeuo pipefail
IFS=$'\n\t'

ORIGINAL_PWD="$PWD"
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$PROJECT_DIR"
# shellcheck source=deploy/lib.sh
. deploy/lib.sh

usage() {
  cat <<'EOF'
Foydalanish: sudo ./deploy/deploy.sh [opsiyalar]

  --check          faqat tekshiruvlar va hisobot; hech narsa o'zgarmaydi
  --restore FAYL   tiklanadigan baza dump'i (*.dump — pg_dump -Fc, *.sql — oddiy SQL);
                   standart: restore/ papkasidagi yagona fayl
  --yes            savollarsiz (faqat qayta ishga tushirish uchun; birinchi marta ishlamaydi)
  --skip-dns       DNS hali bu serverga qaramasa ham davom etish (Caddy sertifikatni keyin oladi)
  --help           shu yordam
EOF
}

CHECK_ONLY=0
SKIP_DNS=0
RESTORE_FILE=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --check) CHECK_ONLY=1 ;;
    --yes) ASSUME_YES=1 ;;
    --skip-dns) SKIP_DNS=1 ;;
    --restore)
      if [ "$#" -lt 2 ]; then usage; exit 2; fi
      RESTORE_FILE="$2"
      shift
      ;;
    --restore=*) RESTORE_FILE="${1#--restore=}" ;;
    -h | --help) usage; exit 0 ;;
    *) printf 'Noma'"'"'lum opsiya: %s\n\n' "$1"; usage; exit 2 ;;
  esac
  shift
done

# --restore FILE is relative to where the command was typed
if [ -n "$RESTORE_FILE" ] && [[ "$RESTORE_FILE" != /* ]]; then RESTORE_FILE="$ORIGINAL_PWD/$RESTORE_FILE"; fi

load_secrets
log_init deploy
exec 9> "$LOG_DIR/.deploy.lock"
if ! flock -n 9; then
  echo "[FAIL] deploy.sh allaqachon ishlayapti (boshqa terminalda)."
  exit 1
fi
trap 'rc=$?; if [ "$rc" -ne 0 ]; then printf "\n%s[FAIL] Kutilmagan xato (%s-qator, kod %s). Log: %s%s\n" "$C_RED" "$LINENO" "$rc" "$LOG_FILE" "$C_OFF"; fi' ERR

MODE_TEXT="o'rnatish"
if [ "$CHECK_ONLY" = 1 ]; then MODE_TEXT="faqat tekshiruv (--check)"; fi
say "Ekopen CRM deploy — $(date '+%Y-%m-%d %H:%M:%S') — rejim: $MODE_TEXT — papka: $PROJECT_DIR"

UNKNOWN="noma'lum"
NONE="yo'q"
HAVE_DOCKER=0
DNS_OK=0
DUMP_PATH=""
DUMP_FORMAT=""
SITE_DOMAIN_VALUE=""
PUBLIC_DOMAIN_VALUE=""

# ---------------------------------------------------------------- 1-qism: tekshiruvlar

check_os() {
  section "1. Operatsion tizim"
  local id="" version="" pretty=""
  if [ -r /etc/os-release ]; then
    id="$(. /etc/os-release && printf '%s' "${ID:-}")"
    version="$(. /etc/os-release && printf '%s' "${VERSION_ID:-}")"
    pretty="$(. /etc/os-release && printf '%s' "${PRETTY_NAME:-}")"
  fi
  if [ "$id" = "ubuntu" ] && { [ "$version" = "22.04" ] || [ "$version" = "24.04" ]; }; then
    ok "OS: $pretty"
  else
    fail "OS: '${pretty:-$UNKNOWN}' — faqat Ubuntu 22.04 yoki 24.04 qo'llab-quvvatlanadi" "VPS'ni Ubuntu 24.04 LTS bilan qayta o'rnating"
  fi
  if [ "$(id -u)" = 0 ]; then
    ok "root huquqi bor${SUDO_USER:+ (sudo: $SUDO_USER)}"
  else
    fail "skript root huquqisiz ishga tushirildi" "sudo ./deploy/deploy.sh"
  fi
}

check_resources() {
  section "2. Resurslar"
  local mem_kb disk_kb disk_gb
  mem_kb="$(awk '/^MemTotal:/ {print $2}' /proc/meminfo)"
  if [ "$mem_kb" -lt 900000 ]; then
    warn "RAM: $((mem_kb / 1024)) MB (1 GB dan kam — swap majburiy)"
  else
    ok "RAM: $((mem_kb / 1024)) MB"
  fi
  disk_kb="$(df -Pk / | awk 'NR == 2 {print $4}')"
  disk_gb="$(awk -v kb="$disk_kb" 'BEGIN {printf "%.1f", kb / 1048576}')"
  if [ "$disk_kb" -lt $((4 * 1048576)) ]; then
    fail "Diskda bo'sh joy: $disk_gb GB (kamida 4 GB, tavsiya 6 GB)" "docker system prune -af  # yoki kattaroq disk"
  elif [ "$disk_kb" -lt $((6 * 1048576)) ]; then
    warn "Diskda bo'sh joy: $disk_gb GB (6 GB dan kam — image va zaxiralarga tor)"
  else
    ok "Diskda bo'sh joy: $disk_gb GB"
  fi
  ok "CPU: $(nproc) ta"
}

check_swap() {
  section "3. Swap"
  local swap_kb
  swap_kb="$(awk '/^SwapTotal:/ {print $2}' /proc/meminfo)"
  if [ "$swap_kb" -ge 1572864 ]; then
    ok "Swap: $((swap_kb / 1024)) MB"
  elif [ "$CHECK_ONLY" = 1 ]; then
    warn "Swap: $((swap_kb / 1024)) MB (1.5 GB dan kam) — o'rnatishda 2 GB /swapfile yaratiladi"
  else
    create_swap
  fi
  local sysctl_file="/etc/sysctl.d/99-ekopen.conf" wanted
  wanted=$'# Ekopen CRM (deploy/deploy.sh): swap only under real memory pressure\nvm.swappiness=10\nvm.vfs_cache_pressure=50'
  if [ -f "$sysctl_file" ] && [ "$(cat "$sysctl_file")" = "$wanted" ]; then
    ok "sysctl: vm.swappiness=10, vm.vfs_cache_pressure=50"
  elif [ "$CHECK_ONLY" = 1 ]; then
    warn "sysctl: $sysctl_file yo'q (swappiness=$(cat /proc/sys/vm/swappiness 2>/dev/null || echo '?')) — o'rnatishda yoziladi"
  else
    printf '%s\n' "$wanted" > "$sysctl_file"
    if run_logged sysctl --system; then
      fixed "sysctl: $sysctl_file yozildi (swappiness=10, vfs_cache_pressure=50)"
    else
      warn "sysctl --system xato berdi (fayl yozildi, qayta yuklanganda qo'llanadi)"
    fi
  fi
}

create_swap() {
  local file="/swapfile"
  if swapon --show=NAME --noheadings 2>/dev/null | grep -qx "$file"; then
    warn "Mavjud $file juda kichik (jami swap 1.5 GB dan kam) — o'zingiz kattalashtiring" \
      "sudo swapoff $file && sudo fallocate -l 2G $file && sudo mkswap $file && sudo swapon $file"
    return 0
  fi
  if [ -f "$file" ] && [ "$(stat -c '%s' "$file")" -lt 2147483648 ]; then
    rm -f "$file"
  fi
  if [ ! -f "$file" ]; then
    if ! run_logged fallocate -l 2G "$file"; then
      rm -f "$file"
      run_logged dd if=/dev/zero of="$file" bs=1M count=2048 || true
    fi
  fi
  chmod 600 "$file"
  if ! run_logged mkswap "$file" || ! run_logged swapon "$file"; then
    warn "2 GB swap yaratib bo'lmadi (VPS turi ruxsat bermasligi mumkin) — konteynerlar swap'siz ishlaydi" "sudo swapon --show; sudo dmesg | tail"
    return 0
  fi
  if grep -qE '^[[:space:]]*/swapfile[[:space:]]' /etc/fstab; then
    :
  else
    printf '/swapfile none swap sw 0 0\n' >> /etc/fstab
  fi
  fixed "Swap: 2 GB /swapfile yaratildi va /etc/fstab'ga qo'shildi"
}

port_listeners() {
  # $1: tcp|udp, $2: port → "process" names listening there (one per line)
  local flag="-ltnpH"
  if [ "$1" = "udp" ]; then flag="-lunpH"; fi
  ss "$flag" "sport = :$2" 2>/dev/null | grep -oE 'users:\(\("[^"]+"' | sed -e 's/users:(("//' -e 's/"$//' | sort -u || true
}

check_ports() {
  section "4. 80 va 443 portlar"
  if ! command -v ss > /dev/null; then
    warn "ss buyrug'i yo'q — portlar tekshirilmadi" "sudo apt-get install -y iproute2"
    return 0
  fi
  local spec proto port procs proc ours
  for spec in tcp:80 tcp:443 udp:443; do
    proto="${spec%%:*}"
    port="${spec#*:}"
    procs="$(port_listeners "$proto" "$port")"
    if [ -z "$procs" ]; then
      ok "$port/$proto bo'sh"
      continue
    fi
    ours=0
    if [ "$HAVE_DOCKER" = 1 ] && docker ps --format '{{.Names}} {{.Ports}}' 2>/dev/null | grep -E '^ekopen-caddy' | grep -q ":$port->"; then
      ours=1
    fi
    for proc in $procs; do
      if [ "$proc" = "docker-proxy" ] && [ "$ours" = 1 ]; then
        ok "$port/$proto: bizning Caddy konteyneri"
      elif [ "$proc" = "docker-proxy" ]; then
        fail "$port/$proto: boshqa Docker konteyneri band qilgan" "docker ps --format '{{.Names}} {{.Ports}}' | grep ':$port->'  # uni to'xtating"
      else
        fail "$port/$proto: '$proc' band qilgan" "sudo systemctl disable --now $proc"
      fi
    done
  done
}

install_docker() {
  local codename
  codename="$(. /etc/os-release && printf '%s' "${VERSION_CODENAME:-}")"
  say "    Docker rasmiy apt omboridan o'rnatilmoqda ($codename)..."
  run_logged apt-get update &&
    run_logged apt-get install -y ca-certificates curl &&
    install -m 0755 -d /etc/apt/keyrings &&
    run_logged curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc &&
    chmod a+r /etc/apt/keyrings/docker.asc &&
    printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu %s stable\n' \
      "$(dpkg --print-architecture)" "$codename" > /etc/apt/sources.list.d/docker.list &&
    run_logged apt-get update &&
    run_logged apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin &&
    run_logged systemctl enable --now docker
}

restart_docker() {
  run_logged systemctl restart docker || run_logged service docker restart
}

check_docker() {
  section "5. Docker"
  if command -v docker > /dev/null && docker compose version > /dev/null 2>&1; then
    :
  elif [ "$CHECK_ONLY" = 1 ]; then
    if command -v docker > /dev/null; then
      fail "docker bor, lekin 'docker compose' (v2) yo'q" "sudo apt-get install -y docker-compose-plugin  # yoki: sudo ./deploy/deploy.sh (o'zi o'rnatadi)"
    else
      warn "Docker o'rnatilmagan — o'rnatishda rasmiy ombordan o'rnatiladi"
    fi
    return 0
  elif install_docker; then
    fixed "Docker o'rnatildi: $(docker --version)"
  else
    fail "Docker o'rnatib bo'lmadi" "tail -n 40 $LOG_FILE"
    show_log_tail 15
    return 0
  fi

  local compose_version major
  compose_version="$(docker compose version --short 2>/dev/null || true)"
  major="${compose_version%%.*}"
  major="${major#v}"
  if [[ "$major" =~ ^[0-9]+$ ]] && [ "$major" -ge 2 ]; then
    ok "$(docker --version | head -n 1); docker compose $compose_version"
  else
    fail "docker compose v2 kerak (hozir: '${compose_version:-$NONE}')" "sudo apt-get install -y docker-compose-plugin"
    return 0
  fi
  if ! docker info > /dev/null 2>&1; then
    if [ "$CHECK_ONLY" = 1 ]; then
      fail "Docker xizmati ishlamayapti" "sudo systemctl enable --now docker"
      return 0
    elif run_logged systemctl enable --now docker || run_logged service docker start; then
      fixed "Docker xizmati ishga tushirildi"
    else
      fail "Docker xizmati ishga tushmadi" "sudo systemctl status docker"
      return 0
    fi
  fi
  HAVE_DOCKER=1

  if [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != "root" ]; then
    if id -nG "$SUDO_USER" | tr ' ' '\n' | grep -qx docker; then
      ok "$SUDO_USER docker guruhida"
    elif [ "$CHECK_ONLY" = 1 ]; then
      warn "$SUDO_USER docker guruhida emas — o'rnatishda qo'shiladi"
    else
      usermod -aG docker "$SUDO_USER"
      fixed "$SUDO_USER docker guruhiga qo'shildi (sudo'siz docker uchun qayta SSH bilan kiring)"
    fi
  fi

  check_daemon_json
}

check_daemon_json() {
  local file="/etc/docker/daemon.json" merged current=""
  if ! command -v python3 > /dev/null; then
    warn "python3 yo'q — /etc/docker/daemon.json tekshirilmadi (compose fayli loglarni baribir cheklaydi)"
    return 0
  fi
  if [ -f "$file" ]; then current="$(cat "$file")"; fi
  if ! merged="$(DAEMON_JSON="$current" python3 - <<'PY'
import json, os, sys
raw = os.environ.get("DAEMON_JSON", "").strip()
try:
    data = json.loads(raw) if raw else {}
except ValueError:
    sys.exit(3)
data["log-driver"] = "json-file"
opts = data.get("log-opts") if isinstance(data.get("log-opts"), dict) else {}
opts.update({"max-size": "10m", "max-file": "3"})
data["log-opts"] = opts
print(json.dumps(data, indent=2, sort_keys=True))
PY
)"; then
    fail "/etc/docker/daemon.json JSON emas — qo'lda tuzating" "sudo nano /etc/docker/daemon.json"
    return 0
  fi
  if [ -n "$current" ] && [ "$(printf '%s' "$current" | python3 -c 'import json,sys; print(json.dumps(json.load(sys.stdin), indent=2, sort_keys=True))')" = "$merged" ]; then
    ok "Docker loglari cheklangan (json-file, 10m x 3)"
  elif [ "$CHECK_ONLY" = 1 ]; then
    warn "/etc/docker/daemon.json'da log cheklovi yo'q — o'rnatishda qo'shiladi (boshqa sozlamalar saqlanadi)"
  else
    mkdir -p /etc/docker
    printf '%s\n' "$merged" > "$file"
    if restart_docker; then
      fixed "/etc/docker/daemon.json: log cheklovi qo'shildi (json-file, 10m x 3), Docker qayta ishga tushirildi"
    else
      fail "Docker qayta ishga tushmadi" "sudo systemctl status docker"
    fi
  fi
}

check_env() {
  section "6. .env.prod"
  local may_fix=1
  if [ "$CHECK_ONLY" = 1 ]; then may_fix=0; fi
  check_env_file "$may_fix"
  load_secrets
  SITE_DOMAIN_VALUE="$(env_get SITE_DOMAIN)"
  PUBLIC_DOMAIN_VALUE="$(env_get PUBLIC_DOMAIN)"
}

public_ip() {
  local ip=""
  if command -v curl > /dev/null; then
    ip="$(curl -fsS --max-time 5 https://api.ipify.org 2>/dev/null || true)"
  fi
  if ! [[ "$ip" =~ ^[0-9]+(\.[0-9]+){3}$ ]] && command -v ip > /dev/null; then
    ip="$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "src") print $(i + 1)}' | head -n 1)"
  fi
  if [[ "$ip" =~ ^[0-9]+(\.[0-9]+){3}$ ]]; then printf '%s' "$ip"; fi
}

check_dns() {
  section "7. DNS"
  local domain="$SITE_DOMAIN_VALUE" ip host resolved missing=0
  if [ -z "$domain" ] || [[ "$domain" == *CHANGE_ME* ]]; then
    warn "SITE_DOMAIN yo'q — DNS tekshirilmadi"
    return 0
  fi
  ip="$(public_ip)"
  if [ -n "$ip" ]; then
    ok "Serverning tashqi IP manzili: $ip"
  else
    warn "Serverning tashqi IP manzilini aniqlab bo'lmadi" "curl -4 https://api.ipify.org"
  fi
  # the CRM and the public site: both domains and their www. must point at this server
  local hosts=("$domain" "www.$domain")
  if [ -n "$PUBLIC_DOMAIN_VALUE" ] && [[ "$PUBLIC_DOMAIN_VALUE" != *CHANGE_ME* ]]; then
    hosts+=("$PUBLIC_DOMAIN_VALUE" "www.$PUBLIC_DOMAIN_VALUE")
  else
    warn "PUBLIC_DOMAIN yo'q — ommaviy sayt DNS'i tekshirilmadi"
  fi
  for host in "${hosts[@]}"; do
    resolved="$(getent ahostsv4 "$host" 2>/dev/null | awk '{print $1}' | sort -u | tr '\n' ' ' || true)"
    resolved="${resolved% }"
    if [ -n "$ip" ] && [[ " $resolved " == *" $ip "* ]]; then
      ok "$host → $ip"
    elif [ -z "$ip" ] && [ -n "$resolved" ]; then
      missing=1
      warn "$host → $resolved (server IP'si noma'lum, solishtirib bo'lmadi)"
    else
      missing=1
      local remedy="DNS panelida A yozuv: $host → ${ip:-<VPS_IP>} (TTL 300), keyin 5-30 daqiqa kuting"
      if [ "$SKIP_DNS" = 1 ]; then
        warn "$host → ${resolved:-topilmadi} (bu server emas; --skip-dns)" "$remedy"
      else
        fail "$host → ${resolved:-topilmadi} (bu server emas)" "$remedy"
      fi
    fi
  done
  if [ "$missing" = 0 ]; then DNS_OK=1; fi
}

find_dump() {
  if [ -n "$RESTORE_FILE" ]; then
    printf '%s' "$RESTORE_FILE"
    return 0
  fi
  [ -d restore ] || return 0
  find restore -maxdepth 1 -type f \( -name '*.dump' -o -name '*.sql' \) | sort
}

check_dump() {
  section "8. Baza dump fayli"
  local candidates count
  candidates="$(find_dump)"
  count="$(printf '%s' "$candidates" | grep -c . || true)"
  if [ "$count" = 0 ]; then
    if [ "$HAVE_DOCKER" = 1 ] && docker volume inspect ekopen_pg_data > /dev/null 2>&1; then
      ok "restore/ bo'sh — serverda baza allaqachon bor (restore kerak emas)"
      return 0
    fi
    warn "restore/ papkasida dump yo'q — baza bo'sh holda ishga tushadi" "laptopdan: scp ~/ekopen_<sana>.dump <SSH_USER>@<VPS_IP>:~/ekopenchi/restore/"
    if [ "$CHECK_ONLY" = 0 ]; then
      if confirm "Dump'siz, BO'SH baza bilan davom etilsinmi?" "yangi"; then
        ok "Bo'sh baza bilan davom etiladi (egasi tasdiqladi)"
      else
        fail "Dump'siz davom etish tasdiqlanmadi" "cp <dump> restore/ && sudo ./deploy/deploy.sh"
      fi
    fi
    return 0
  fi
  if [ "$count" -gt 1 ]; then
    fail "restore/ papkasida $count ta fayl bor — bittasi bo'lishi kerak" "sudo ./deploy/deploy.sh --restore restore/<kerakli_fayl>"
    return 0
  fi
  local file="$candidates" size date magic
  if [ ! -f "$file" ] || [ ! -s "$file" ]; then
    fail "Dump fayli topilmadi yoki bo'sh: $file" "ls -l restore/"
    return 0
  fi
  size="$(du -h "$file" | cut -f1)"
  date="$(date -r "$file" '+%Y-%m-%d %H:%M')"
  magic="$(head -c 5 "$file" | tr -d '\0')"
  if [ "$magic" = "PGDMP" ]; then
    DUMP_FORMAT="custom"
  elif head -c 65536 "$file" | grep -q -- '-- PostgreSQL database dump'; then
    DUMP_FORMAT="sql"
  else
    fail "$file pg_dump fayliga o'xshamaydi (na custom format, na oddiy SQL dump)" "laptopda: docker compose exec -T db pg_dump -Fc -U server ekopen_db > ekopen.dump"
    return 0
  fi
  if [ "$HAVE_DOCKER" = 0 ]; then
    warn "Dump: $file ($DUMP_FORMAT, $size, $date) — Docker yo'q, ichi tekshirilmadi"
    DUMP_PATH="$file"
    return 0
  fi
  local abs listing
  abs="$(cd "$(dirname "$file")" && pwd)/$(basename "$file")"
  if [ "$DUMP_FORMAT" = "custom" ]; then
    if ! listing="$(docker run --rm --network none -v "$abs:/tmp/check.dump:ro" postgres:17-bookworm pg_restore --list /tmp/check.dump 2>&1)"; then
      fail "pg_restore --list dump'ni o'qiy olmadi: $(printf '%s' "$listing" | tail -n 1)" "laptopda dump'ni qayta oling (7.2-qadam)"
      return 0
    fi
    local from tables
    from="$(printf '%s\n' "$listing" | sed -n 's/^;[[:space:]]*Dumped from database version: //p' | head -n 1)"
    tables="$(printf '%s\n' "$listing" | grep -c ' TABLE DATA ' || true)"
    ok "Dump: $file (pg_dump custom, $size, $date; PostgreSQL ${from:-?}, $tables ta jadval ma'lumoti)"
  else
    if ! grep -q 'CREATE TABLE' "$file"; then
      fail "$file ichida CREATE TABLE yo'q — to'liq dump emas" "laptopda dump'ni qayta oling"
      return 0
    fi
    ok "Dump: $file (oddiy SQL, $size, $date)"
  fi
  DUMP_PATH="$file"
}

check_laptop_bot() {
  section "9. Laptopdagi Telegram bot"
  red_box "Laptopdagi bot to'xtatilganmi? (docker compose stop bot)" \
    "Bitta token faqat bitta joyda ishlaydi."
  if [ "$CHECK_ONLY" = 1 ]; then
    ok "Eslatma ko'rsatildi (o'rnatishda tasdiq so'raladi)"
  elif confirm "Laptopdagi bot to'xtatildimi?" "ha"; then
    ok "Laptopdagi bot to'xtatilgan (egasi tasdiqladi)"
  else
    fail "Laptopdagi bot to'xtatilgani tasdiqlanmadi" "laptopda: cd <LOYIHA_PAPKASI> && docker compose stop bot"
  fi
}

ssh_ports() {
  ss -ltnpH 2>/dev/null | grep '"sshd"' | awk '{print $4}' | sed 's/.*://' | sort -u || true
}

check_firewall() {
  section "10. Firewall (ufw)"
  if ! command -v ufw > /dev/null; then
    if [ "$CHECK_ONLY" = 1 ]; then
      warn "ufw o'rnatilmagan — o'rnatishda o'rnatiladi"
      return 0
    fi
    if ! run_logged apt-get install -y ufw; then
      fail "ufw o'rnatib bo'lmadi" "sudo apt-get install -y ufw"
      return 0
    fi
  fi
  local state added
  state="$(ufw status 2>/dev/null | head -n 1 || true)"
  added="$(ufw show added 2>/dev/null || true)"
  log "ufw: $state"
  local rules=("allow OpenSSH" "allow 80/tcp" "allow 443/tcp" "allow 443/udp") port
  for port in $(ssh_ports); do
    if [ "$port" != "22" ]; then rules+=("allow $port/tcp"); fi
  done
  local missing=() rule
  for rule in "${rules[@]}"; do
    if ! printf '%s\n' "$added" | grep -qx "ufw $rule"; then missing+=("$rule"); fi
  done
  local joined=""
  for rule in ${missing[@]+"${missing[@]}"}; do joined="${joined:+$joined, }${rule#allow }"; done
  if [ "$state" = "Status: active" ] && [ "${#missing[@]}" = 0 ]; then
    ok "ufw yoqilgan: SSH, 80/tcp, 443/tcp, 443/udp ochiq"
    return 0
  fi
  if [ "$CHECK_ONLY" = 1 ]; then
    warn "ufw: '${state:-$UNKNOWN}'; ochiladigan: ${joined:-$NONE}"
    return 0
  fi
  for rule in ${missing[@]+"${missing[@]}"}; do
    IFS=' ' read -r -a words <<< "$rule"
    run_logged ufw "${words[@]}" || true
  done
  if ! ufw show added 2>/dev/null | grep -qx "ufw allow OpenSSH"; then
    fail "ufw: OpenSSH qoidasi qo'shilmadi — SSH yopilib qolmasligi uchun ufw yoqilmadi" "sudo ufw allow OpenSSH && sudo ufw --force enable"
    return 0
  fi
  if [ "$state" != "Status: active" ]; then
    run_logged ufw --force enable || true
  fi
  if ufw status 2>/dev/null | head -n 1 | grep -q 'Status: active'; then
    fixed "ufw: ${joined:-qoidalar bor} ochildi, ufw yoqilgan"
  else
    fail "ufw yoqilmadi" "sudo ufw status verbose"
  fi
}

check_housekeeping() {
  section "11. Tizim sozlamalari"
  local dropin="/etc/systemd/journald.conf.d/ekopen.conf" wanted tz
  wanted=$'[Journal]\nSystemMaxUse=100M'
  if [ -f "$dropin" ] && [ "$(cat "$dropin")" = "$wanted" ]; then
    ok "journald: SystemMaxUse=100M"
  elif [ "$CHECK_ONLY" = 1 ]; then
    warn "journald hajmi cheklanmagan — o'rnatishda SystemMaxUse=100M yoziladi"
  else
    mkdir -p "$(dirname "$dropin")"
    printf '%s\n' "$wanted" > "$dropin"
    run_logged systemctl restart systemd-journald || true
    fixed "journald: SystemMaxUse=100M ($dropin)"
  fi
  tz="$(timedatectl show -p Timezone --value 2>/dev/null || cat /etc/timezone 2>/dev/null || echo '?')"
  if [ "$tz" = "Asia/Tashkent" ]; then
    ok "Vaqt mintaqasi: Asia/Tashkent"
  elif [ "$CHECK_ONLY" = 1 ]; then
    warn "Vaqt mintaqasi: $tz — o'rnatishda Asia/Tashkent qilinadi (zaxira 02:30 da)"
  elif run_logged timedatectl set-timezone Asia/Tashkent; then
    run_logged systemctl restart cron || true
    fixed "Vaqt mintaqasi: $tz → Asia/Tashkent"
  else
    warn "Vaqt mintaqasini o'zgartirib bo'lmadi (hozir: $tz)" "sudo timedatectl set-timezone Asia/Tashkent"
  fi
  if command -v snap > /dev/null 2>&1; then
    warn "snapd o'rnatilgan (~100 MB RAM). Kerak bo'lmasa o'zingiz o'chiring" "sudo apt purge -y snapd"
  fi
  warn "SSH sozlamalari avtomatik o'zgartirilmaydi (parol bilan kirish, root) — qo'lda qiling" "docs/VPS_DEPLOY.md, 3-bo'lim"
}

# ---------------------------------------------------------------- 2-qism: o'rnatish

step_build() {
  section "12. Docker image (build)"
  say "    yig'ilmoqda — birinchi marta 5-15 daqiqa..."
  if run_logged dc build; then
    ok "Image yig'ildi: $(docker image inspect -f '{{.Size}}' ekopen-web:prod 2>/dev/null | awk '{printf "%.0f MB", $1 / 1048576}')"
  else
    fail "docker compose build xato berdi" "tail -n 60 $LOG_FILE"
    show_log_tail 20
    return 1
  fi
}

step_db() {
  section "13. Baza konteyneri"
  mkdir -p "$BACKUP_DIR"
  chmod 700 "$BACKUP_DIR"
  if ! run_logged dc up -d db; then
    fail "db konteyneri ishga tushmadi" "docker compose --env-file .env.prod -f docker-compose.prod.yml logs --tail 40 db"
    return 1
  fi
  if wait_healthy db 120; then
    ok "db: healthy"
  else
    fail "db 120 soniyada healthy bo'lmadi" "docker compose --env-file .env.prod -f docker-compose.prod.yml logs --tail 40 db"
    dc logs --tail 40 db 2>&1 | mask_stream | sed 's/^/    /'
    return 1
  fi
}

classify_restore_messages() {
  # $1: file with the restore's stderr
  local harmless=0 other=0 line
  while IFS= read -r line; do
    case "$line" in
      *transaction_timeout* | *'role "server" does not exist'*) harmless=$((harmless + 1)) ;;
      *'errors ignored on restore'*) log "restore: $line" ;;
      *ERROR* | *error* | *FATAL*) other=$((other + 1)); log "restore: $line" ;;
    esac
  done < "$1"
  if [ "$harmless" -gt 0 ]; then
    ok "Restore: $harmless ta zararsiz xabar (transaction_timeout / role \"server\")"
  fi
  if [ "$other" -gt 0 ]; then
    warn "Restore: $other ta boshqa xabar — logda 'restore:' qatorlarini ko'ring" "grep 'restore:' $LOG_FILE"
    grep -E 'ERROR|error|FATAL' "$1" | grep -v -e transaction_timeout -e 'role "server" does not exist' | head -n 5 | mask_stream | sed 's/^/    /'
  fi
}

step_restore() {
  section "14. Restore"
  local tables
  tables="$(db_public_tables)"
  if ! [[ "$tables" =~ ^[0-9]+$ ]]; then
    fail "Bazadagi jadvallarni sanab bo'lmadi" "docker compose --env-file .env.prod -f docker-compose.prod.yml logs --tail 40 db"
    return 1
  fi
  if [ "$tables" -gt 0 ]; then
    warn "baza bo'sh emas — restore o'tkazib yuborildi ($tables ta jadval bor; ustidan hech qachon yozilmaydi)" "qo'lda tiklash: docs/VPS_DEPLOY.md, 13-bo'lim"
    return 0
  fi
  if [ -z "$DUMP_PATH" ]; then
    ok "Dump yo'q — bo'sh baza, jadvallarni migrate yaratadi"
    return 0
  fi
  local errors
  errors="$(mktemp)"
  say "    $DUMP_PATH tiklanmoqda ($DUMP_FORMAT)..."
  if [ "$DUMP_FORMAT" = "custom" ]; then
    dc exec -T db sh -c 'pg_restore --no-owner --no-privileges -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
      < "$DUMP_PATH" > /dev/null 2> "$errors" || true
  else
    dc exec -T db sh -c 'psql -X -q -v ON_ERROR_STOP=0 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
      < "$DUMP_PATH" > /dev/null 2> "$errors" || true
  fi
  mask_stream < "$errors" >> "$LOG_FILE"
  classify_restore_messages "$errors"
  rm -f "$errors"
  tables="$(db_public_tables)"
  if [[ "$tables" =~ ^[0-9]+$ ]] && [ "$tables" -gt 0 ]; then
    ok "Restore tugadi: $tables ta jadval"
  else
    fail "Restore'dan keyin baza bo'sh" "grep 'restore:' $LOG_FILE"
    return 1
  fi
}

step_pre_migrate_backup() {
  section "15. Migratsiyadan oldingi zaxira"
  local tables file
  tables="$(db_public_tables)"
  if [ "${tables:-0}" = 0 ]; then
    ok "Baza bo'sh — zaxira kerak emas"
    return 0
  fi
  file="$BACKUP_DIR/pre_migrate_$(date +%Y-%m-%d_%H%M%S).dump"
  if dc exec -T db sh -c 'pg_dump -Fc -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < /dev/null > "$file" 2>> "$LOG_FILE" &&
    [ -s "$file" ] &&
    dc exec -T db pg_restore --list < "$file" > /dev/null 2>> "$LOG_FILE"; then
    chmod 600 "$file"
    ok "Zaxira: $file ($(du -h "$file" | cut -f1), pg_restore --list bilan tekshirildi)"
  else
    rm -f "$file"
    fail "Migratsiyadan oldingi zaxira olinmadi" "tail -n 20 $LOG_FILE"
    return 1
  fi
}

manage() {
  # manage.py in a one-off web container (no gunicorn, no collectstatic)
  dc run --rm -T --no-deps web python manage.py "$@"
}

step_migrate() {
  section "16. Migratsiyalar"
  if ! run_logged manage repair_migration_history --dry-run; then
    fail "repair_migration_history --dry-run xato berdi" "tail -n 40 $LOG_FILE"
    show_log_tail 15
    return 1
  fi
  if run_logged manage repair_migration_history; then
    ok "repair_migration_history: bajarildi (yangilangan bazada hech narsa o'zgarmaydi)"
  else
    fail "repair_migration_history xato berdi" "tail -n 40 $LOG_FILE"
    return 1
  fi
  local plan
  if ! plan="$(manage migrate --plan --no-color < /dev/null 2>&1)"; then
    fail "migrate --plan xato berdi" "tail -n 40 $LOG_FILE"
    printf '%s\n' "$plan" | mask_stream | tail -n 15 | sed 's/^/    /'
    return 1
  fi
  log "$plan"
  if printf '%s\n' "$plan" | grep -q 'No planned migration operations'; then
    ok "Yangi migratsiya yo'q"
  else
    say "    Bajariladigan migratsiyalar:"
    printf '%s\n' "$plan" | grep -E '^[a-z_]+\.[0-9]{4}' | sed 's/^/      /'
    say "    jami: $(printf '%s\n' "$plan" | grep -cE '^[a-z_]+\.[0-9]{4}' || true) ta"
    if ! confirm "Shu migratsiyalar bajarilsinmi?" "ha"; then
      fail "Migratsiya tasdiqlanmadi" "sudo ./deploy/deploy.sh"
      return 1
    fi
    if run_logged manage migrate --no-color; then
      ok "migrate bajarildi"
    else
      fail "migrate xato berdi (zaxira: $BACKUP_DIR/pre_migrate_*.dump)" "tail -n 60 $LOG_FILE"
      show_log_tail 20
      return 1
    fi
  fi
  local pending
  pending="$(manage showmigrations --no-color < /dev/null 2>&1 | grep -F '[ ]' || true)"
  if [ -n "$pending" ]; then
    fail "Bajarilmagan migratsiyalar qoldi: $(printf '%s' "$pending" | tr -s ' \n' ' ')" "docker compose --env-file .env.prod -f docker-compose.prod.yml run --rm -T web python manage.py showmigrations"
    return 1
  fi
  ok "showmigrations: hammasi [X]"
}

step_counts() {
  section "17. Asosiy sonlar (laptopdagi bilan solishtiring)"
  print_counts
  ok "Sonlar chiqarildi — laptopda ham shu so'rovni ishlating: docs/VPS_DEPLOY.md, 7.8"
}

step_up() {
  section "18. Barcha servislar"
  if ! run_logged dc up -d --remove-orphans; then
    fail "docker compose up xato berdi" "tail -n 40 $LOG_FILE"
    show_log_tail 15
    return 1
  fi
  if wait_healthy web 300; then
    ok "web: healthy"
  else
    fail "web 300 soniyada healthy bo'lmadi" "docker compose --env-file .env.prod -f docker-compose.prod.yml logs --tail 60 web"
    dc logs --tail 30 web 2>&1 | mask_stream | sed 's/^/    /'
    return 1
  fi
  dc ps --format 'table {{.Service}}\t{{.State}}\t{{.Status}}' 2>/dev/null | mask_stream | sed 's/^/    /'
  local service state
  for service in caddy bot db; do
    state="$(container_state "$service")"
    if [ "$state" = "running" ] || [ "$state" = "healthy" ]; then
      ok "$service: $state"
    else
      fail "$service: ${state:-$NONE}" "docker compose --env-file .env.prod -f docker-compose.prod.yml logs --tail 40 $service"
    fi
  done
}

step_https() {
  section "19. HTTPS"
  local domain="$SITE_DOMAIN_VALUE" args=(-fsS --max-time 10) waited=0 body="" ca=""
  if [ "$(env_get CADDY_TLS)" = "internal" ]; then
    ca="$(mktemp)"
    dc exec -T caddy cat /data/caddy/pki/authorities/local/root.crt < /dev/null > "$ca" 2> /dev/null || true
    args+=(--cacert "$ca")
  fi
  local public="$PUBLIC_DOMAIN_VALUE"
  if [ "$DNS_OK" = 0 ]; then
    args+=(--resolve "$domain:443:127.0.0.1")
    if [ -n "$public" ]; then args+=(--resolve "$public:443:127.0.0.1"); fi
  fi
  while [ "$waited" -le 120 ]; do
    body="$(curl "${args[@]}" "https://$domain/healthz" 2> /dev/null || true)"
    if [ "$body" = "ok" ]; then break; fi
    sleep 5
    waited=$((waited + 5))
  done
  if [ "$body" = "ok" ] && [ -n "$public" ]; then
    # the public site has its own certificate: Caddy may need a few more seconds for it
    local public_body="" public_waited=0
    while [ "$public_waited" -le 60 ]; do
      public_body="$(curl "${args[@]}" "https://$public/healthz" 2> /dev/null || true)"
      if [ "$public_body" = "ok" ]; then break; fi
      sleep 5
      public_waited=$((public_waited + 5))
    done
    if [ "$public_body" = "ok" ]; then
      ok "https://$public/healthz → ok (ommaviy sayt)"
    else
      local public_level=fail
      if [ "$DNS_OK" = 0 ]; then public_level=warn; fi
      "$public_level" "https://$public/healthz javob bermadi (ommaviy sayt)" "docker compose --env-file .env.prod -f docker-compose.prod.yml logs --tail 60 caddy"
    fi
  fi
  if [ -n "$ca" ]; then rm -f "$ca"; fi
  if [ "$body" = "ok" ]; then
    ok "https://$domain/healthz → ok (${waited} s)"
    return 0
  fi
  local level=fail
  if [ "$DNS_OK" = 0 ]; then level=warn; fi
  "$level" "https://$domain/healthz javob bermadi (120 s)" "docker compose --env-file .env.prod -f docker-compose.prod.yml logs --tail 60 caddy"
  say "    Caddy logining oxiri:"
  dc logs --tail 30 caddy 2>&1 | mask_stream | sed 's/^/      /'
  say "    Ehtimoliy sabablar: 1) DNS hali bu serverga qaramaydi (7-bo'lim); 2) provayder firewall'i 80/443 ni yopgan"
  say "    (VPS panelida 80 va 443 ni oching); 3) Let's Encrypt cheklovi (rate limit) — 1 soatdan keyin qayta urinib ko'ring."
}

step_cron_and_backup() {
  section "20. Kunlik zaxira (02:30)"
  if ! command -v crontab > /dev/null; then
    if run_logged apt-get install -y cron; then
      run_logged systemctl enable --now cron || true
      fixed "cron o'rnatildi"
    else
      fail "cron o'rnatib bo'lmadi" "sudo apt-get install -y cron"
      return 0
    fi
  fi
  local marker="# ekopen-backup" line current
  line="30 2 * * * cd $PROJECT_DIR && docker compose --env-file .env.prod -f docker-compose.prod.yml run --rm -T web python manage.py backup_database >> $LOG_DIR/backup.log 2>&1 $marker"
  current="$(crontab -l 2>/dev/null || true)"
  if printf '%s\n' "$current" | grep -qxF "$line"; then
    ok "crontab: 02:30 zaxira qatori bor"
  else
    { printf '%s\n' "$current" | grep -vF "$marker" | sed '/^$/d' || true; printf '%s\n' "$line"; } | crontab -
    fixed "crontab: har kuni 02:30 da backup_database (log: $LOG_DIR/backup.log)"
  fi
  local output
  if output="$(manage backup_database < /dev/null 2>&1)"; then
    log "$output"
    ok "$(printf '%s\n' "$output" | grep '^Zaxira:' | tail -n 1)"
  else
    log "$output"
    fail "backup_database xato berdi: $(printf '%s\n' "$output" | tail -n 1)" "docker compose --env-file .env.prod -f docker-compose.prod.yml run --rm -T web python manage.py backup_database"
  fi
}

step_prune() {
  section "21. Tozalash"
  run_logged docker image prune -f || true
  run_logged docker builder prune -f --filter until=24h || true
  ok "Eski image va build keshi tozalandi"
  df -h / | mask_stream | sed 's/^/    /'
  free -m | mask_stream | sed 's/^/    /'
}

final_message() {
  local domain="$SITE_DOMAIN_VALUE" admin
  admin="$(env_get ADMIN_URL)"
  section "Tayyor"
  say "    CRM:         https://$domain/"
  if [ -n "$PUBLIC_DOMAIN_VALUE" ]; then say "    Ommaviy sayt: https://$PUBLIC_DOMAIN_VALUE/"; fi
  say "    Admin panel: https://$domain/${admin:-admin/}   (sir emas, lekin begonalarga aytmang)"
  say ""
  say "    Keyingi qo'lda qadamlar (docs/VPS_DEPLOY.md):"
  say "      1) Har bir foydalanuvchining parolini o'zgartiring (8-bo'lim)."
  say "      2) Sozlamalar → Telegram → \"Tekshirish\": bot serverda ishlayotganini tasdiqlang."
  say "      3) SSH'ni mustahkamlang: kalit bilan kirish, parol va root'ni o'chirish (3-bo'lim)."
  say "      4) Ertasi kuni HTTPS ishlashiga ishonch hosil qilib, SECURE_HSTS_SECONDS=31536000 qiling (10-bo'lim)."
}

# ---------------------------------------------------------------- main

if [ "$ASSUME_YES" = 1 ] && [ "$CHECK_ONLY" = 0 ] && [ ! -f "$DEPLOYED_MARKER" ]; then
  fail "--yes faqat qayta ishga tushirish uchun: birinchi o'rnatish savollarga javob berib bajariladi" "sudo ./deploy/deploy.sh"
  print_summary
  exit 1
fi

if command -v docker > /dev/null && docker info > /dev/null 2>&1; then HAVE_DOCKER=1; fi
check_os
check_resources
check_swap
check_ports
check_docker
check_env
check_dns
check_dump
check_laptop_bot
check_firewall
if [ "$CHECK_ONLY" = 0 ]; then check_housekeeping; fi

if [ "$CHECK_ONLY" = 1 ]; then
  print_summary
  if [ "$FAILS" -gt 0 ]; then
    say "Har bir [FAIL] ni tuzating va qayta ishga tushiring: sudo ./deploy/deploy.sh --check"
    exit 1
  fi
  say "Tekshiruvlar o'tdi. O'rnatish: sudo ./deploy/deploy.sh"
  exit 0
fi

if [ "$FAILS" -gt 0 ]; then
  print_summary
  say "1-qismda [FAIL] bor — o'rnatish boshlanmadi. Tuzating va qayta ishga tushiring."
  exit 1
fi

step_build || { print_summary; exit 1; }
step_db || { print_summary; exit 1; }
step_restore || { print_summary; exit 1; }
step_pre_migrate_backup || { print_summary; exit 1; }
step_migrate || { print_summary; exit 1; }
step_counts
step_up || { print_summary; exit 1; }
step_https
step_cron_and_backup
step_prune
if [ "$FAILS" = 0 ]; then
  date '+%Y-%m-%d %H:%M:%S' > "$DEPLOYED_MARKER"
  final_message
fi
print_summary
if [ "$FAILS" -gt 0 ]; then exit 1; fi
