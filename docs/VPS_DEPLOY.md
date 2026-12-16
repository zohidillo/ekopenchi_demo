# Ekopen CRM — VPS'ga ko'chirish va HTTPS (Caddy) qo'llanmasi

Bu qo'llanma laptopda (internetsiz, Docker'da) ishlayotgan Ekopen CRM'ni internetdagi **bitta VPS** ga ko'chirish
uchun yozilgan. Serverda faqat **Caddy** internetga ochiq (80/443, HTTPS sertifikatini o'zi oladi va yangilaydi);
`web` (gunicorn), `db` (PostgreSQL 17) va `bot` (Telegram) faqat ichki Docker tarmog'ida ishlaydi.

Asosiy vosita — **`deploy/deploy.sh`**: u serverni tekshiradi, kerakli narsalarni o'zi tuzatadi va o'rnatadi.
Quyidagi qo'lda bajariladigan bo'limlar skript nima qilayotganini tushuntiradi, skript ishlatib bo'lmaydigan joylar
(SSH xavfsizligi, qo'lda tiklash, orqaga qaytish) uchun esa yagona yo'l.

Almashtiriladigan joylar (placeholder):

| Placeholder | Ma'nosi | Qayerdan olinadi |
|---|---|---|
| `<VPS_IP>` | serverning tashqi IP manzili, masalan `203.0.113.10` | VPS provayderi paneli |
| `<DOMAIN>` | CRM manzili, `https://` siz, masalan `crm.ekopenchi.uz` | domen sotib olingan joy |
| `<PUBLIC_DOMAIN>` | ommaviy sayt (tashrif buyuruvchilar uchun), masalan `ekopenchi.uz` | o'sha joy |
| `<SSH_USER>` | serverdagi foydalanuvchi (root emas), masalan `ekopen` | 3-bo'limda yaratiladi |
| `<LOYIHA_PAPKASI>` | laptopdagi loyiha papkasi (`manage.py` turgan joy) | `docs/CLIENT_SETUP.md` |
| `<DB_USER>`, `<DB_NAME>` | laptopdagi baza foydalanuvchisi va nomi (odatda `server`, `ekopen_db`) | laptopdagi `.env.dev` |

> ✋ **TO'XTA** belgisi — shu joyda natijani tekshiring. Kutilgan natija chiqmasa, keyingi qadamga o'tmang.

---

## Tez yo'l (skript bilan, ~1 soat)

Hammasi tayyor bo'lsa (VPS sotib olingan, DNS yozuvlari qo'shilgan — 1–2-bo'limlar), ko'chish 7 qadam:

1. Serverga kiring:
   ```bash
   ssh <SSH_USER>@<VPS_IP>
   ```
2. Kodni oling (repo yopiq bo'lsa — 5-bo'limdagi "deploy key"):
   ```bash
   git clone <REPO_URL> ~/ekopenchi && cd ~/ekopenchi
   ```
3. Sozlamalar faylini yarating va to'ldiring (har bir `CHANGE_ME` o'rniga qiymat; 5-bo'lim):
   ```bash
   cp .env.prod.example .env.prod && chmod 600 .env.prod && nano .env.prod
   ```
4. Laptopda botni to'xtatib, baza dump'ini oling (7.1–7.2) va serverdagi `restore/` papkasiga yuboring
   (buyruq **laptopda**):
   ```bash
   ssh <SSH_USER>@<VPS_IP> "mkdir -p ~/ekopenchi/restore"
   scp ~/ekopen_<SANA>.dump <SSH_USER>@<VPS_IP>:~/ekopenchi/restore/
   ```
5. Tekshiruv (hech narsani o'zgartirmaydi):
   ```bash
   sudo ./deploy/deploy.sh --check
   ```
6. Har bir `[FAIL]` qatorini tuzating — qatorning oxirida `→` dan keyin aynan qaysi buyruq kerakligi yozilgan.
   5-qadamni `[FAIL]` qolmaguncha takrorlang.
7. O'rnatish (savollarga javob bering: `ha`, kerak bo'lsa `yangi`):
   ```bash
   sudo ./deploy/deploy.sh
   ```

Oxirida skript sayt manzilini, admin panel manzilini va keyingi qo'lda qadamlarni chiqaradi (8, 3, 10-bo'limlar).

**Skript nimani o'zi tekshiradi va tuzatadi:** Ubuntu 22.04/24.04 va root huquqi; RAM, disk (kamida 4 GB, tavsiya
6 GB), CPU; swap (1.5 GB dan kam bo'lsa 2 GB `/swapfile`, `vm.swappiness=10`); 80/443 portlar (apache/nginx bo'lsa —
`[FAIL]` va uni o'chirish buyrug'i); Docker (yo'q bo'lsa rasmiy ombordan o'rnatadi, log hajmini cheklaydi);
`.env.prod` (huquqi 600, bo'sh/namuna qiymat yo'q, `SECRET_KEY` ≥ 50 belgi, `POSTGRES_*` = `DB_*`); DNS (domen shu
serverga qaraydimi); dump fayli (vaqtinchalik konteynerda `pg_restore --list`); laptopdagi botni to'xtatish eslatmasi;
ufw (avval OpenSSH, keyin 80/443, so'ng yoqadi); journald hajmi 100 MB; vaqt mintaqasi Asia/Tashkent.
Keyin: build → db → restore (**faqat bo'sh bazaga**) → migratsiyadan oldingi zaxira → migrate (tasdiq bilan) →
sonlar jadvali → barcha servislar → `https://<DOMAIN>/healthz` → har kuni 02:30 zaxira (cron) va bitta zaxira hozir →
tozalash.

**Skript hech qachon o'zi qilmaydi:** SSH sozlamalarini o'zgartirish (xato bo'lsa serverga kira olmay qolasiz —
3-bo'lim, qo'lda); bo'sh bo'lmagan bazaning ustidan restore qilish (`[WARN] baza bo'sh emas — restore o'tkazib
yuborildi`, qo'lda tiklash — 13-bo'lim); snapd'ni o'chirish (faqat `[WARN]` va buyruq).

Skriptni qayta ishga tushirish xavfsiz: ikkinchi marta `[FIX]` qatorlari chiqmaydi, restore o'tkazib yuboriladi.
Qayta ishga tushirishda savollarsiz: `sudo ./deploy/deploy.sh --yes` (birinchi o'rnatishda `--yes` ishlamaydi).
DNS hali tarqalmagan bo'lsa: `sudo ./deploy/deploy.sh --skip-dns` (Caddy sertifikatni DNS tayyor bo'lganda o'zi oladi).
Har bir ishga tushirishning to'liq logi: `deploy/logs/deploy_<sana>.log` (parol va kalitlar `***` bilan yashirilgan).

---

## 1. Kerakli narsalar

- **VPS:** Ubuntu **24.04 LTS** (yoki 22.04), kamida **1 GB RAM, 1 vCPU, 20 GB SSD**. Hamma sozlamalar shu o'lchamga
  moslangan (`.env.prod.example`: gunicorn 1 worker × 4 thread, PostgreSQL `shared_buffers=64MB`, konteyner xotira
  chegaralari web 320 MB, bot 160 MB, db 300 MB, caddy 64 MB). 2 GB RAM bo'lsa, xotira bemalol yetadi.
- **Domen** va uning DNS panelига kirish (A yozuv qo'shish uchun).
- **Pochta manzili** — Let's Encrypt sertifikat xabarlari uchun (`ACME_EMAIL`).
- Laptopga kirish (dump olish uchun) va laptopdan serverga SSH (`ssh`, `scp`).
- **Telegram bot tokeni ko'chirilmaydi** — u bazada (`telegram_settings`) saqlanadi va dump bilan birga ko'chadi.
- Taxminan **1 soat** vaqt, shu vaqt ichida laptopda yangi sotuv kiritilmaydi (7.1).

> ✋ **TO'XTA:** VPS panelida (provayder firewall'i bo'lsa) **22, 80, 443** portlar ochiq ekanini tekshiring.
> Ba'zi provayderlar (Hetzner Cloud Firewall, AWS Security Group va h.k.) bularni alohida yopadi — keyin Caddy
> sertifikat ololmaydi.

## 2. DNS

DNS panelida to'rtta **A** yozuv qo'shing (TTL 300) — CRM va ommaviy sayt bitta serverda:

| Nomi | Turi | Qiymati |
|---|---|---|
| `<DOMAIN>` (masalan `crm`) | A | `<VPS_IP>` |
| `www.<DOMAIN>` (masalan `www.crm`) | A | `<VPS_IP>` |
| `<PUBLIC_DOMAIN>` (`@`, ya'ni `ekopenchi.uz`) | A | `<VPS_IP>` |
| `www.<PUBLIC_DOMAIN>` (`www`) | A | `<VPS_IP>` |

Subdomen ishlatsangiz (`crm.firma.uz`), `www.crm.firma.uz` yozuvini ham qo'shing: Caddy `www.` manzilni asosiy
manzilga yo'naltiradi va unga ham sertifikat oladi.

**AAAA (IPv6) yozuv qo'shmang.** Docker'da IPv6 yoqilmagan: IPv6 orqali kelgan foydalanuvchilarning IP manzili
saytga Docker shlyuzi manzili bo'lib ko'rinadi va login himoyasi (5 ta xato → 15 daqiqa blok) ularni bitta IP deb
hisoblaydi.

Tekshirish (istalgan kompyuterda, 5–30 daqiqadan keyin):

```bash
getent hosts <DOMAIN>
getent hosts www.<DOMAIN>
getent hosts <PUBLIC_DOMAIN>
getent hosts www.<PUBLIC_DOMAIN>
```

> ✋ **TO'XTA:** to'rttala buyruq ham `<VPS_IP>` ni ko'rsatishi kerak. Boshqa IP yoki hech narsa chiqmasa — kuting yoki
> yozuvni tekshiring. (`deploy.sh` ham shuni 7-tekshiruvda qiladi.)

## 3. Server xavfsizligi (qo'lda, bir marta)

Bu bo'limni skript **qilmaydi** — xato bo'lsa serverga kira olmay qolasiz. Har bir qadamni ehtiyot bilan bajaring.

3.1. Provayder bergan root bilan kiring va o'z foydalanuvchingizni yarating:

```bash
ssh root@<VPS_IP>
adduser <SSH_USER>
usermod -aG sudo <SSH_USER>
```

3.2. **Laptopda** SSH kalitini serverga qo'ying (kalit bo'lmasa avval `ssh-keygen -t ed25519`):

```bash
ssh-copy-id <SSH_USER>@<VPS_IP>
ssh <SSH_USER>@<VPS_IP>
sudo -v
```

> ✋ **TO'XTA:** yangi foydalanuvchi bilan **parolsiz** (kalit bilan) kirildi va `sudo -v` parolingizni qabul qildi.
> Shunday bo'lmasa, 3.3 ga o'tmang.

3.3. Parol bilan va root bilan kirishni o'chiring. **Eski SSH oynasini yopmang** — xato bo'lsa, u orqali tuzatasiz:

```bash
sudo tee /etc/ssh/sshd_config.d/10-ekopen.conf > /dev/null <<'EOF'
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
EOF
sudo sshd -t && sudo systemctl reload ssh
```

`sshd -t` hech narsa chiqarmasligi kerak (xato bo'lsa reload qilinmaydi).

> ✋ **TO'XTA:** **yangi** terminal oynasida `ssh <SSH_USER>@<VPS_IP>` bilan kiring. Kirildi — eski oynani yopsangiz
> bo'ladi. Kirilmadi — eski oynada `sudo rm /etc/ssh/sshd_config.d/10-ekopen.conf && sudo systemctl reload ssh`.

3.4. Xavfsizlik yangilanishlari avtomatik o'rnatilsin:

```bash
sudo apt-get update && sudo apt-get install -y unattended-upgrades
sudo dpkg-reconfigure -plow unattended-upgrades
```

Firewall (ufw), swap, journald va vaqt mintaqasini `deploy.sh` o'zi sozlaydi (10–11-tekshiruvlar). Qo'lda kerak
bo'lsa: `sudo ufw allow OpenSSH && sudo ufw allow 80/tcp && sudo ufw allow 443/tcp && sudo ufw allow 443/udp &&
sudo ufw --force enable` — **OpenSSH qoidasidan keyingina** yoqing.

## 4. Docker

`deploy.sh` Docker'ni o'zi o'rnatadi (Docker'ning rasmiy apt omboridan, Ubuntu versiyangiz uchun) va
`/etc/docker/daemon.json` ga log cheklovini qo'shadi (boshqa sozlamalarga tegmaydi). Qo'lda o'rnatish kerak bo'lsa:

```bash
sudo apt-get update && sudo apt-get install -y ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | sudo tee /etc/apt/sources.list.d/docker.list
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker <SSH_USER>
```

Tekshirish (qayta SSH bilan kirgandan keyin):

```bash
docker --version
docker compose version
```

> ✋ **TO'XTA:** `docker compose version` → `Docker Compose version v2...` (yoki undan yuqori).

## 5. Kod va `.env.prod`

Kodni oling. Repo yopiq (private) bo'lsa, GitHub'da faqat o'qish huquqli **deploy key** qo'shing:
serverda `ssh-keygen -t ed25519 -f ~/.ssh/ekopen_deploy -N ""`, `cat ~/.ssh/ekopen_deploy.pub` ni GitHub → repo →
Settings → Deploy keys ga qo'ying, keyin `GIT_SSH_COMMAND="ssh -i ~/.ssh/ekopen_deploy" git clone git@github.com:<OWNER>/<REPO>.git ~/ekopenchi`.

```bash
git clone <REPO_URL> ~/ekopenchi
cd ~/ekopenchi
cp .env.prod.example .env.prod
chmod 600 .env.prod
nano .env.prod
```

Har bir parol va kalitni yangidan yarating (laptopdagi `.env.dev` qiymatlarini **ko'chirmang**):

```bash
openssl rand -hex 32     # SECRET_KEY, DB_PASSWORD (=POSTGRES_PASSWORD) uchun — har biriga alohida
openssl rand -hex 24     # BACKUP_PASSPHRASE uchun (zaxira Telegram'ga yuborilsa)
```

| O'zgaruvchi | Nima yoziladi |
|---|---|
| `SITE_DOMAIN` | `<DOMAIN>` (`https://` va `/` siz), masalan `crm.ekopenchi.uz` |
| `PUBLIC_DOMAIN` | `<PUBLIC_DOMAIN>`, masalan `ekopenchi.uz` (CRM domenidan boshqa bo'lishi shart) |
| `PUBLIC_SITE_HOSTS` | odatda `<PUBLIC_DOMAIN>` (`www.` o'zi qo'shiladi; bir nechta bo'lsa vergul bilan) |
| `PUBLIC_SITE_URL` | `https://<PUBLIC_DOMAIN>` — sitemap, canonical va botdagi "Saytga joylandi" havolasi |
| `ACME_EMAIL` | sizning pochtangiz |
| `SECRET_KEY` | `openssl rand -hex 32` natijasi (kamida 50 belgi) |
| `ADMIN_URL` | taxmin qilib bo'lmaydigan yo'l, oxirida `/`, masalan `boshqaruv-7k2m9/` |
| `DB_PASSWORD` va `POSTGRES_PASSWORD` | **bir xil** yangi parol (faqat harf va raqam) |
| `DB_NAME`/`POSTGRES_DB`, `DB_USER`/`POSTGRES_USER` | namunadagicha qoldiring (har jufti bir xil bo'lsin) |
| `ENABLE_API_DOCS`, `SECURE_HSTS_SECONDS`, `AXES_ENABLED` | namunadagicha (`False`, `0`, `True`) |
| `GUNICORN_*`, `*_MEM_LIMIT`, `PG_*` | 1 GB server uchun namunadagicha; 2 GB bo'lsa `GUNICORN_WORKERS=2`, `WEB_MEM_LIMIT=512m` |
| `BACKUP_KEEP_DAYS` | serverda necha kunlik zaxira turadi (14) |
| `BACKUP_TELEGRAM_CHAT_ID`, `BACKUP_PASSPHRASE` | ixtiyoriy: zaxirani shifrlangan holda Telegram'ga yuborish (11-bo'lim) |

> ✋ **TO'XTA:** `grep -c CHANGE_ME .env.prod` → `1` (faqat fayl boshidagi izoh qatori). Qiymatlarda `$`, qo'shtirnoq,
> bo'sh joy bo'lmasin. `ls -l .env.prod` → `-rw-------`.

## 6. Build va bazani ishga tushirish

Avval tekshiruv:

```bash
cd ~/ekopenchi
sudo ./deploy/deploy.sh --check
```

Kutilgan natija oxiri: `Natija: 0 ta FAIL, ...` va `Tekshiruvlar o'tdi. O'rnatish: sudo ./deploy/deploy.sh`.
Birinchi marta swap, Docker, ufw uchun `[WARN] ... o'rnatishda ...` qatorlari chiqishi normal — ularni o'rnatish
o'zi bajaradi.

`deploy.sh` (12–13-qadamlar) quyidagilarni bajaradi; qo'lda bajarish kerak bo'lsa:

```bash
docker compose --env-file .env.prod -f docker-compose.prod.yml build
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d db
docker compose --env-file .env.prod -f docker-compose.prod.yml ps
```

Har bir buyruqda `--env-file .env.prod` **majburiy** (busiz `SITE_DOMAIN is missing` xatosi chiqadi). Qisqartirish
uchun 14-bo'limdagi `dc` funksiyasidan foydalaning.

> ✋ **TO'XTA:** `ps` da `db` — `Up ... (healthy)`. Birinchi build 5–15 daqiqa davom etadi.

## 7. Ko'chish kuni

Tartib muhim: **avval laptopdagi bot to'xtatiladi**, keyin server boti ishga tushadi — bitta Telegram token bir vaqtda
faqat bitta joyda ishlaydi (ikkalasi ishlasa, ular bir-birining xabarlarini "o'g'irlaydi" va 409 xatolari chiqadi).

### 7.1. Laptopda botni va saytni to'xtatish (laptopda)

```bash
cd <LOYIHA_PAPKASI>
docker compose stop bot web
docker compose ps
```

> ✋ **TO'XTA:** `bot` va `web` — `Exited`, `db` — `Up`. Shu daqiqadan laptopda sotuv kiritilmaydi.

### 7.2. Dump va uning tekshiruvi (laptopda)

```bash
docker compose exec -T db pg_dump -Fc -U <DB_USER> <DB_NAME> > ~/ekopen_$(date +%F_%H%M).dump
ls -lh ~/ekopen_*.dump
docker compose exec -T db pg_restore --list < ~/ekopen_<SANA>.dump > /dev/null && echo "DUMP OK"
```

Laptopdagi asosiy sonlarni yozib oling (serverdagi bilan solishtirasiz, 7.8):

```bash
docker compose exec -T db psql -U <DB_USER> -d <DB_NAME> -At -F ' | ' -c "
SELECT 'haridorlar', count(*)::text FROM customers
UNION ALL SELECT 'sotuvlar', count(*)::text FROM doc_orders
UNION ALL SELECT 'yakunlangan sotuvlar', count(*)::text FROM doc_orders WHERE status = 'completed'
UNION ALL SELECT 'qarzlar jami', coalesce(sum(total_debt), 0)::text FROM customer_debts
UNION ALL SELECT 'ombor qoldig''i', coalesce(sum(quantity), 0)::text FROM warehouse
UNION ALL SELECT 'to''lovlar', count(*)::text FROM payment_history;"
```

(Xuddi shu so'rov serverda `deploy/counts.sql` faylida.)

> ✋ **TO'XTA:** `DUMP OK` chiqdi, fayl hajmi 0 emas, 6 ta son yozib olindi.

### 7.3. Media (ixtiyoriy, tavsiya etiladi) (laptopda)

`media/` da faqat yuk xati PDF'lari turadi — ular **kesh**: kerak bo'lganda server ularni o'zi qayta yaratadi
(ko'chishdan keyin har bir PDF birinchi ochilganda bir marta qayta quriladi). Ko'chirish shart emas, lekin
tavsiya etiladi — eski fayllar ham saqlanib qoladi. Laptopda PDF'lar loyiha papkasida turadi:

```bash
ls <LOYIHA_PAPKASI>/media/docs | head
tar czf ~/ekopen_media_$(date +%F).tar.gz -C <LOYIHA_PAPKASI> media
```

### 7.4. Fayllarni serverga yuborish (laptopda)

```bash
ssh <SSH_USER>@<VPS_IP> "mkdir -p ~/ekopenchi/restore"
scp ~/ekopen_<SANA>.dump <SSH_USER>@<VPS_IP>:~/ekopenchi/restore/
scp ~/ekopen_media_<SANA>.tar.gz <SSH_USER>@<VPS_IP>:~/
```

`restore/` papkasida **bitta** dump turishi kerak (git'ga tushmaydi).

### 7.5–7.8. Skript bilan (serverda)

```bash
cd ~/ekopenchi
sudo ./deploy/deploy.sh
```

Skript 7.5 (restore), 7.7 (migratsiya) va 7.8 (sonlar, ishga tushirish, HTTPS) ni bajaradi. 7.6 (media) — skriptdan
**keyin** qo'lda. Qo'lda bajarish yoki tushunish uchun har bir qadam quyida.

### 7.5. Restore (serverda, faqat bo'sh bazaga)

```bash
docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atc "SELECT count(*) FROM information_schema.tables WHERE table_schema = '"'"'public'"'"'"'
docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T db sh -c 'pg_restore --no-owner --no-privileges -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < restore/ekopen_<SANA>.dump
```

Birinchi buyruq `0` ko'rsatishi kerak (baza bo'sh). `0` bo'lmasa — **restore qilmang** (13.3).
`transaction_timeout` yoki `role "server" does not exist` haqidagi xabarlar zararsiz.

### 7.6. Media'ni volume'ga ochish (serverda, 7.3 qilingan bo'lsa)

```bash
docker run --rm -v ekopen_media_data:/media -v ~/:/in:ro alpine:3.20 \
  sh -c 'tar xzf /in/ekopen_media_<SANA>.tar.gz -C /tmp && cp -a /tmp/media/. /media/ && ls /media/docs | head'
```

> ✋ **TO'XTA:** oxirida PDF nomlari ko'rinadi (`waybill_...pdf`).

### 7.7. Migratsiyalar (serverda)

```bash
docker compose --env-file .env.prod -f docker-compose.prod.yml run --rm -T web python manage.py repair_migration_history --dry-run --no-color
docker compose --env-file .env.prod -f docker-compose.prod.yml run --rm -T web python manage.py migrate --plan --no-color
docker compose --env-file .env.prod -f docker-compose.prod.yml run --rm -T web python manage.py migrate --no-color
docker compose --env-file .env.prod -f docker-compose.prod.yml run --rm -T web python manage.py showmigrations --no-color | grep "\[ \]"
```

Laptop oxirgi versiyada bo'lsa, rejada faqat `axes.0001_initial` ... `axes.0009_add_session_hash` (9 ta, login
himoyasi jadvallari — `django-axes` kutubxonasining o'zi) bo'ladi. Oxirgi buyruq **hech narsa chiqarmasligi** kerak.

### 7.8. Sonlar, ishga tushirish, HTTPS (serverda)

```bash
docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -F " | "' < deploy/counts.sql
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d
docker compose --env-file .env.prod -f docker-compose.prod.yml ps
docker compose --env-file .env.prod -f docker-compose.prod.yml logs caddy | grep -i "certificate obtained"
curl -I https://<DOMAIN>/healthz
curl -I https://<PUBLIC_DOMAIN>/healthz
curl -sI https://<PUBLIC_DOMAIN>/ | head -n 1
curl -sI https://www.<PUBLIC_DOMAIN>/ | grep -i '^location'
```

> ✋ **TO'XTA:** 6 ta son laptopdagi (7.2) bilan **aynan bir xil**; `ps` da `web` — `healthy`, `caddy`, `bot`, `db` —
> `Up`; Caddy logida `certificate obtained successfully` (`<DOMAIN>`, `www.<DOMAIN>`, `<PUBLIC_DOMAIN>`,
> `www.<PUBLIC_DOMAIN>` uchun); ikkala `/healthz` → `HTTP/2 200`; ommaviy sayt `/` → `HTTP/2 200` (sozlamalarda
> "Sayt ochiq" o'chirilgan bo'lsa 503), `www.` → `location: https://<PUBLIC_DOMAIN>/`. Brauzerda
> `https://<PUBLIC_DOMAIN>/` — sayt (CRM menyusi va login **yo'q**), `https://<DOMAIN>/` — CRM login sahifasi.
> Sonlar farq qilsa — saytni ishlatmang, laptopni qaytaring (13.1) va developerga yozing.

## 8. Birinchi kirish va parollar

1. Brauzerda `https://<DOMAIN>/` — qulf belgisi, login sahifasi ochiladi; `http://<DOMAIN>` o'zi `https` ga o'tadi.
2. Laptopdagi login/parol bilan kiring (foydalanuvchilar dump bilan ko'chdi).
3. **Har bir foydalanuvchining parolini o'zgartiring** — laptopda sodda parollar bo'lgan bo'lishi mumkin, endi sayt
   internetda. Admin panel: `https://<DOMAIN>/<ADMIN_URL>` → Users → foydalanuvchi → "Change password"
   (yoki serverda `docker compose --env-file .env.prod -f docker-compose.prod.yml run --rm web python manage.py changepassword <login>`).
4. Sozlamalar → Telegram → **"Tekshirish"**: bot holati "Ishlayapti". Telegram'da botga `/start` yozing — javob beradi.
5. Bitta sotuvning yuk xatini (PDF) oching — ochiladi.

Login himoyasi: bir login bilan bir IP'dan **5 marta** noto'g'ri parol → **15 daqiqa** blok ("Ko'p marta noto'g'ri
urinish. 15 daqiqadan keyin qayta urinib ko'ring."). Kimnidir darhol blokdan chiqarish:
`docker compose --env-file .env.prod -f docker-compose.prod.yml run --rm -T web python manage.py axes_reset_username <login>`.

## 9. Laptop ko'chishdan keyin

Server ishlayotganiga ishonch hosil qilgach (7.8 va 8), **laptopda**:

```bash
cd <LOYIHA_PAPKASI>
docker compose down
sudo systemctl disable --now docker
```

Endi laptop qayta yoqilganda bot o'z-o'zidan ishga tushmaydi (aks holda server boti bilan to'qnashadi).
`~/ekopen_<SANA>.dump` faylini laptopda **30 kun** saqlang, keyin o'chiring.

## 10. Ertasi kuni: HSTS

HTTPS bir kun muammosiz ishlagach, brauzerlarga "bu saytga faqat HTTPS orqali kir" deb aytamiz (HSTS). Bu qaytarib
bo'lmaydigan sozlama (brauzerlar bir yil eslab qoladi), shuning uchun birinchi kuni `0`.

```bash
cd ~/ekopenchi
sed -i 's/^SECURE_HSTS_SECONDS=.*/SECURE_HSTS_SECONDS=31536000/' .env.prod
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d web
curl -sI https://<DOMAIN>/ | grep -i strict-transport-security
```

> ✋ **TO'XTA:** `strict-transport-security: max-age=31536000` chiqadi. Subdomenlarga (`includeSubDomains`) va
> `preload` ro'yxatiga ataylab qo'shilmagan — domenning boshqa subdomenlari HTTPS'siz bo'lishi mumkin.

## 11. Zaxira

- Har kuni **02:30** (Asia/Tashkent) cron `backup_database` ni ishga tushiradi (`deploy.sh` o'rnatadi, `sudo crontab -l`
  da `# ekopen-backup` qatori). Natija logi: `deploy/logs/backup.log`.
- Fayllar: `~/ekopenchi/deploy/backups/ekopen_<YYYY-MM-DD_HHMM>.dump` (`pg_dump -Fc`, `pg_restore --list` bilan
  tekshirilgan) va, saytda rasm bo'lsa, yonida `ekopen_<YYYY-MM-DD_HHMM>_public_media.tar.gz` (saytdagi ish rasmlari —
  `public_media_data` volume'i; Telegram'ga **yuborilmaydi**, uni ham laptopga olib keting). `BACKUP_KEEP_DAYS` (14) kundan eskilari o'chiriladi. `pre_migrate_*.dump` (deploy/yangilashdan oldingi)
  avtomatik o'chirilmaydi — vaqti-vaqti bilan o'zingiz o'chiring.
- Hozir qo'lda zaxira:
  ```bash
  docker compose --env-file .env.prod -f docker-compose.prod.yml run --rm -T web python manage.py backup_database
  ```
  Kutilgan natija: `Zaxira: /backups/ekopen_... · 1.2 MB · tekshirildi · sayt rasmlari: 3.4 MB · eski: 0 o'chirildi ·
  Telegram: ...`.
- **Sayt rasmlarini tiklash** (bazani tiklagandan keyin, o'sha sanadagi arxiv):
  ```bash
  docker compose --env-file .env.prod -f docker-compose.prod.yml run --rm -T web tar xzf /backups/ekopen_<SANA>_public_media.tar.gz -C /var/www/ekopen-erp
  ```
- **Telegram'ga** (ixtiyoriy): `.env.prod` da `BACKUP_TELEGRAM_CHAT_ID` (zaxira boradigan chat yoki kanal ID'si; bot
  shu chatga yoza olishi kerak) va `BACKUP_PASSPHRASE` (kamida 20 belgi). Fayl doim **shifrlanib** yuboriladi
  (`openssl aes-256-cbc -pbkdf2`); passphrase bo'lmasa yuborilmaydi. 45 MB dan katta zaxira Telegram'ga yuborilmaydi
  (faqat serverda qoladi). Telegram ishlamasa, lokal zaxira baribir saqlanadi.
- **Shifrni ochish** (`.dump.enc` fayl, passphrase so'raladi):
  ```bash
  openssl enc -d -aes-256-cbc -pbkdf2 -in ekopen_<SANA>.dump.enc -out ekopen_<SANA>.dump
  ```
  Passphrase'ni serverdan tashqarida, xavfsiz joyda saqlang — usiz zaxirani ochib bo'lmaydi.
- **Zaxirani serverdan olib ketish** (laptopga, oyiga kamida bir marta):
  ```bash
  ssh -t <SSH_USER>@<VPS_IP> "sudo cp ~/ekopenchi/deploy/backups/ekopen_<SANA>.dump /tmp/ && sudo chown <SSH_USER> /tmp/ekopen_<SANA>.dump"
  scp <SSH_USER>@<VPS_IP>:/tmp/ekopen_<SANA>.dump ~/
  ```
- **Zaxira haqiqatan tiklanishini tekshirish** (oyiga bir marta): eng yangi zaxira vaqtinchalik
  `ekopen_restore_check` bazasiga tiklanadi, sonlar ko'rsatiladi va baza o'chiriladi (ishlayotgan bazaga tegmaydi):
  ```bash
  sudo ./deploy/restore_check.sh
  ```

## 12. Yangilash

```bash
cd ~/ekopenchi
sudo ./deploy/update.sh
```

Tartib: zaxira (olinmasa to'xtaydi) → `git pull --ff-only` → build → `migrate --plan` (yangi migratsiya bo'lsa
ro'yxat va `ha` tasdig'i) → `migrate` → `up -d` → `https://<DOMAIN>/healthz` → tozalash. Biror qadam xato bersa,
keyingisiga o'tilmaydi. Kod boshqa yo'l bilan yangilangan bo'lsa: `sudo ./deploy/update.sh --no-pull`.

**"Haridor sahifasi va telefonda sotuv tuzatishlari" yangilanishi:** migratsiya **yo'q** (`migrate --plan` bo'sh,
`ha` so'ralmaydi) — oddiy `sudo ./deploy/update.sh`, so'ng kompyuter va telefon brauzerida bir marta `Ctrl+F5` /
sahifani yangilash. Keyin `docs/CLIENT_SETUP.md` 11-qadamdagi 45–48-tekshiruvlar (telefonda sotuv va sotib olish,
haridor sahifasidagi qarz kartasi, "Ko'proq ko'rish" ro'yxatlari, haridor sahifasidan qo'lda qarz).

**"Ommaviy sayt (1-bosqich)" yangilanishi** (bitta yangi migratsiya `core.0020_public_site`, yangi volume
`public_media_data`):
1. Avval DNS'ga `<PUBLIC_DOMAIN>` va `www.<PUBLIC_DOMAIN>` A yozuvlarini qo'shing (2-bo'lim) va tarqalishini kuting.
2. `.env.prod` ga uchta qator qo'shing (`nano .env.prod`): `PUBLIC_DOMAIN=ekopenchi.uz`,
   `PUBLIC_SITE_HOSTS=ekopenchi.uz`, `PUBLIC_SITE_URL=https://ekopenchi.uz`. Busiz `update.sh` 1-qadamda
   `[FAIL] .env.prod: PUBLIC_DOMAIN yo'q` deb to'xtaydi (hech narsa o'zgarmaydi).
3. `sudo ./deploy/update.sh` → `migrate --plan` da **faqat** `core.0020_public_site` → `ha`. Oxirida ikkala
   `https://.../healthz → ok`. Caddy yangi domen uchun sertifikatni o'zi oladi.
4. Brauzerda `Ctrl+F5`, so'ng `docs/CLIENT_SETUP.md` 11-qadamdagi 49–54-tekshiruvlar (manzil — `https://<PUBLIC_DOMAIN>/`).

**"Kalkulyator (2-bosqich)" yangilanishi** (ikkita yangi migratsiya, `.env.prod` va DNS o'zgarmaydi):
1. `sudo ./deploy/update.sh` → `migrate --plan` da **faqat** `core.0021_calculator` va
   `core.0022_calculator_defaults` → `ha`. Kalkulyator **o'chiq** holda keladi, sayt avvalgidek ishlaydi.
2. Brauzerda `Ctrl+F5`. CRM → "Sayt" → **"Kalkulyator"**: materiallar narxini to'ldiring (profillar — CRM mahsuloti
   orqali ombordagi sotish narxi, qolganlari — qo'lda narx) → "Tayyorlik" hammasi ✓ → "Sinab ko'rish" da narxni
   tekshiring → "Kalkulyator yoqilgan" → saytda `https://<PUBLIC_DOMAIN>/kalkulyator/` ni oching.
   Batafsil — `docs/CLIENT_SETUP.md` 11-qadamdagi 55–60-tekshiruvlar.
3. Narx so'rovi bitta IP dan daqiqada 60 ta bilan cheklangan (Django cache, har `web` jarayonida alohida).

**"Saytdan arizalar (3-bosqich)" yangilanishi** (ikkita yangi migratsiya, DNS o'zgarmaydi):
1. `.env.prod` ga ixtiyoriy qator (`nano .env.prod`): `CRM_SITE_URL=https://crm.ekopenchi.uz` — botdagi arizaning
   "CRM:" havolasi. Yozilmasa `https://<SITE_DOMAIN>` olinadi (odatda shu kerak).
2. `sudo ./deploy/update.sh` → `migrate --plan` da **faqat** `core.0023_site_leads` va
   `core.0024_site_leads_recipients` → `ha`. Formalar darhol saytda chiqadi ("Sayt sozlamalari" → "Saytda ariza
   formasi" — sukut bo'yicha yoqilgan).
3. Brauzerda `Ctrl+F5`. Tekshiruv: "Sozlamalar → Telegram" da usta va o'zingizni **"Arizalar yuborilsin"** bilan
   belgilang → o'z telefoningizdan `https://<PUBLIC_DOMAIN>/kalkulyator/` da **"Menga qo'ng'iroq qiling"** bilan sinov
   ariza → botga **chizma rasmi** keladi → **"Bog'landim"** ni bosing → CRM "Sayt → Arizalar" da holat
   "Bog'lanildi". Batafsil — `docs/CLIENT_SETUP.md` 11-qadamdagi 61–66-tekshiruvlar.
4. Arizalarni `bot` konteyneri yuboradi: u to'xtab tursa arizalar CRM'da turadi va bot qaytganda yuboriladi
   (`docker compose ps` da `bot` — `Up`).

**"Sayt dizayni (yangilangan)" yangilanishi** (bitta yangi migratsiya, `.env.prod`, DNS va Caddy o'zgarmaydi):
1. `sudo ./deploy/update.sh` → `migrate --plan` da **faqat** `core.0025_site_home_content` → `ha`. Yangi maydonlar
   bo'sh / sukut bilan keladi; sayt darhol yangi ko'rinishda ochiladi (raqamlar va savol-javob bloki to'ldirilguncha
   ko'rinmaydi). CRM ko'rinishi o'zgarmaydi.
2. Shrift (Onest, 3 ta `woff2`, jami 46 KB) va belgilar `static/` ichida — `collectstatic` ularni o'zi yig'adi, CDN
   yo'q. Caddy `/static/` ni avvalgidek uzoq keshlaydi: yangi fayllar nomida xesh bor, eski kesh xalaqit bermaydi.
3. Brauzerda `Ctrl+F5`. Tekshiruv: CRM "Sayt → Sayt sozlamalari" → **"Bosh sahifa"** kartasini to'ldiring (tajriba,
   ob'ektlar, kafolat, savol-javoblar `Savol? | Javob.` ko'rinishida) → `https://<PUBLIC_DOMAIN>/` da raqamlar, "Deraza
   qanday yasaladi", savollar; sahifa pastidagi tugmalar bilan qorong'i rejim; telefonda pastki "Qo'ng'iroq / Narx /
   Telegram" tugmalari. Batafsil — `docs/CLIENT_SETUP.md` 11-qadamdagi 67–71-tekshiruvlar.
4. Orqaga qaytish kerak bo'lsa (13.2): migratsiya faqat `site_settings` ga ustun qo'shadi, eski kod ularni
   bilmaydi va ularga tegmaydi (sozlamalar qatori allaqachon bor) — bu yangilash uchun bazani zaxiradan tiklash shart
   emas. Ustunlarni ham olib tashlash kerak bo'lsa, **eski commit'ga o'tishdan oldin** (yangi kod turganida):
   `docker compose --env-file .env.prod -f docker-compose.prod.yml run --rm -T web python manage.py migrate core 0024`
   ("Bosh sahifa" kartasida yozilganlar o'chadi).

## 13. Orqaga qaytish

### 13.1. Ko'chish kuni server ishlamasa — laptopga qaytish

```bash
# serverda: bot to'xtasin (bitta token — bitta joy)
docker compose --env-file .env.prod -f docker-compose.prod.yml stop bot
# laptopda:
cd <LOYIHA_PAPKASI>
docker compose up -d
docker compose ps
```

Laptop bazasi 7.1 dan beri o'zgarmagan — hech narsa yo'qolmaydi. Muammoni hal qilib, 7-bo'limni qaytadan bajaring
(serverda bazani tozalash — 13.3).

### 13.2. Yangilashdan keyin xato — oldingi versiyaga qaytish

```bash
cd ~/ekopenchi
git log --oneline -5                      # oldingi commit'ni toping
git checkout <OLDINGI_COMMIT>
docker compose --env-file .env.prod -f docker-compose.prod.yml build
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d
```

Yangilashda migratsiya bajarilgan bo'lsa, bazani ham yangilashdan oldingi zaxiradan qaytaring (13.3,
`deploy/backups/` dagi yangilash vaqtidan oldingi eng so'nggi `ekopen_*.dump`). Keyin `git checkout main`
(keyingi yangilash uchun).

### 13.3. Bazani zaxiradan qo'lda tiklash (ustidan yozish)

**Bu ishlayotgan bazani o'chiradi.** Avval hozirgi holatning zaxirasini oling:

```bash
cd ~/ekopenchi
docker compose --env-file .env.prod -f docker-compose.prod.yml run --rm -T web python manage.py backup_database
docker compose --env-file .env.prod -f docker-compose.prod.yml stop web bot
docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T db sh -c 'dropdb -U "$POSTGRES_USER" "$POSTGRES_DB" && createdb -U "$POSTGRES_USER" "$POSTGRES_DB"'
docker compose --env-file .env.prod -f docker-compose.prod.yml exec -T db sh -c 'pg_restore --no-owner --no-privileges -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < deploy/backups/ekopen_<SANA>.dump
docker compose --env-file .env.prod -f docker-compose.prod.yml run --rm -T web python manage.py migrate --no-color
docker compose --env-file .env.prod -f docker-compose.prod.yml up -d
```

> ✋ **TO'XTA:** 7.8 dagi sonlarni tekshiring (`deploy/counts.sql`).

## 14. Foydali buyruqlar

Qisqartma (`~/.bashrc` ga qo'shsangiz har safar ishlaydi):

```bash
dc() { docker compose --env-file ~/ekopenchi/.env.prod -f ~/ekopenchi/docker-compose.prod.yml --project-directory ~/ekopenchi "$@"; }
```

| Nima uchun | Buyruq |
|---|---|
| Servislar holati | `dc ps` |
| Loglar (oxirgi 100 qator, kuzatish) | `dc logs --tail 100 -f web` (`bot`, `caddy`, `db`) |
| Xotira va CPU | `docker stats --no-stream` |
| Qayta ishga tushirish | `dc restart web` / `dc restart bot` |
| `.env.prod` o'zgargandan keyin | `dc up -d` |
| Caddyfile o'zgargandan keyin | `dc restart caddy` |
| Django buyrug'i | `dc run --rm -T web python manage.py <buyruq> --no-color` |
| Baza konsoli | `dc exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'` |
| Zaxira hozir | `dc run --rm -T web python manage.py backup_database` |
| Zaxirani tekshirish | `sudo ./deploy/restore_check.sh` |
| Sertifikat holati | `dc logs caddy \| grep -i certificate` |
| Disk / xotira | `df -h /` / `free -m` |
| Eski image'larni tozalash | `docker image prune -f && docker builder prune -f --filter until=24h` |
| Faqat tekshiruv | `sudo ./deploy/deploy.sh --check` |
