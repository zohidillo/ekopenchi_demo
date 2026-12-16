# Ekopen CRM — client kompyuterida yangilash qo'llanmasi

## 0. Avval tekshiring

Har qanday yangilashdan oldin quyidagi 4 ta buyruqni loyiha papkasida bajaring va natijasini solishtiring:

```bash
cd <LOYIHA_PAPKASI>                # loyiha papkasi (manage.py turgan joy), masalan /home/user/ekopen_crm
docker compose version             # "Docker Compose version v2..." bo'lishi kerak (v1 "docker-compose" emas)
docker exec db psql -V             # "psql (PostgreSQL) 17.x" bo'lishi kerak
grep DB_ .env.dev                  # DB_NAME, DB_USER, DB_PASSWORD, DB_HOST qatorlari bor
```

- `docker compose version` xato bersa yoki `v1` chiqsa — to'xtang, developerga yozing (buyruqlar v2 uchun yozilgan).
- `psql -V` 17 dan boshqa versiyani ko'rsatsa — to'xtang, developerga yozing (`docker-compose.yml` da
  `postgres:17-bookworm`; versiyani o'zingiz almashtirmang).
- `grep` hech narsa chiqarmasa — noto'g'ri papkadasiz yoki `.env.dev` yo'q.

Bu qo'llanma client'ning Linux kompyuterida buyruqlarni **birma-bir** terib bajarish uchun yozilgan.
Har bir qadamda: nima qilinishi (bir gap) va aniq buyruq bor. Qadamlarni tashlab ketmang, tartibini o'zgartirmang.

Almashtiriladigan joylar (placeholder):

| Placeholder | Ma'nosi | Qayerdan olinadi |
|---|---|---|
| `<LOYIHA_PAPKASI>` | loyiha turgan papka, masalan `/home/user/ekopen_crm` | `manage.py` fayli turgan papka |
| `<DB_NAME>` | baza nomi | `<LOYIHA_PAPKASI>/.env.dev` ichidagi `DB_NAME` |
| `<DB_USER>` | baza foydalanuvchisi | `.env.dev` ichidagi `DB_USER` |
| `<service>` | systemd xizmat nomi | 2-qadamda topiladi |
| `<db_container>` | PostgreSQL Docker konteyneri nomi | `docker ps` |

> **Muhim:** loyiha sozlamalarni `.env` dan emas, **`.env.dev`** faylidan o'qiydi (`config/settings/base.py`).
> Bu fayl git'da yo'q, client kompyuterida qoladi — uni o'chirmang va ustidan yozmang.

> **Loyiha Docker'da ishlaydi** (`docker ps` da `web` va `db` konteynerlari): quyidagi har bir
> `python manage.py ...` buyrug'ini **`docker compose run --rm -T web python manage.py ... --no-color`** ko'rinishida
> yozing (masalan `docker compose run --rm -T web python manage.py migrate --plan --no-color`). `exec` **ishlatmang**:
> 2-qadamdan keyin `web` to'xtatilgan, `exec` esa faqat ishlab turgan konteynerda ishlaydi ("service web is not
> running" xatosi). `run --rm` shu image'dan bir martalik konteyner ochadi, buyruq tugagach uni o'chiradi; `-T` va
> `--no-color` natijani toza matn qilib beradi (developerga nusxalab yuborish oson).
> `source venv/bin/activate` va `pip install` qadamlari Docker'da kerak emas — ularning o'rniga
> `docker compose up -d --build web` ishlatiladi (faqat `requirements.txt` o'zgarganda; bu yangilanishda o'zgargan —
> `gunicorn==23.0.0` qo'shildi, shuning uchun **`--build` majburiy**).
>
> Qoidalar: faqat kod/shablon o'zgarganda `docker compose restart web` yetarli; `requirements.txt` yoki `Dockerfile`
> o'zgarganda `docker compose up -d --build web`. Bu yangilanishdan keyingi **birinchi** ishga tushirishda
> `web` konteyneri `collectstatic` ni **bir marta** bajaradi (1–2 daqiqa), keyingi restartlarda static fayllar
> o'zgarmagan bo'lsa o'tkazib yuboradi (`asserts/.static_hash`).
>
> **Faqat UX + BUG-A…D yangilanishi uchun (oldingi 19 migratsiyali yangilanish allaqachon qilingan bo'lsa):** yangi
> migratsiya **yo'q** — kodni yangilash (`git pull`), `docker compose restart web` va brauzerda bir marta `Ctrl+F5`
> yetarli; so'ng 11-qadamdagi 22–24-tekshiruvlar.
>
> **Operator UX 2-to'plami uchun (19 migratsiyali yangilanish va UX + BUG-A…D allaqachon qilingan bo'lsa):**
> **bitta** yangi migratsiya bor — `documents.0011_fix_choice_labels` (faqat ro'yxatdagi yozuvlar: "Sotilgan",
> "Naqd pul", "Muddati o'tgan"; bazadagi qiymatlar o'zgarmaydi, SQL bo'sh). Tartib: 1-qadam (zaxira) →
> `git pull` → `docker compose run --rm -T web python manage.py migrate --plan --no-color` (rejada **faqat**
> `documents.0011_fix_choice_labels` bo'lishi kerak, boshqa narsa bo'lsa to'xtang) →
> `docker compose run --rm -T web python manage.py migrate --no-color` → `docker compose restart web` → brauzerda `Ctrl+F5` →
> 11-qadamdagi 25–29-tekshiruvlar.
>
> **Qorong'i tema yangilanishi uchun:** migratsiya **yo'q** — `git pull`, `docker compose restart web`, brauzerda
> bir marta `Ctrl+F5`, so'ng 11-qadamdagi 30-tekshiruv.
>
> **Telegram bot yangilanishi uchun (qorong'i tema yangilanishi allaqachon qilingan bo'lsa):** **uchta** yangi
> migratsiya — `core.0018_telegram_bot_state_and_reports` (2 ta yangi jadval: bot holati va kunlik hisobot
> yuborilishlari; `telegram_recipients` ga 3 ta bo'sh ustun; mavjud ma'lumotga tegmaydi) va
> `documents.0012_completed_at` (sotuv va xaridga "yakunlangan vaqt" ustuni; yakunlangan hujjatlar uchun to'lov
> yozuvidan, u bo'lmasa yaratilgan vaqtdan to'ldiriladi), `documents.0013_returns_completed_at_and_debt` (qaytarishga
> "yakunlangan vaqt" ustuni; qaytarish bo'lgan buyurtmalarning "qarzga" summasi qayta hisoblanadi) — hamda **yangi
> `bot` konteyneri**.
> Tartib: 1-qadam (zaxira) → `git pull` → `docker compose run --rm -T web python manage.py migrate --plan --no-color` (rejada **faqat**
> `core.0018_telegram_bot_state_and_reports`, `documents.0012_completed_at`, `documents.0013_returns_completed_at_and_debt`) → `docker compose run --rm -T web python manage.py migrate --no-color` →
> `docker compose up -d --build` (yangi `bot` konteyneri yaratiladi, `web` qayta ishga tushadi) →
> `docker compose ps` (`web`, `bot`, `db` — hammasi `Up`) → `docker compose logs -f bot` (`Telegram bot started`
> chiqadi, `Ctrl+C` bilan chiqasiz — bot to'xtamaydi) → brauzerda `Ctrl+F5` → 11-qadamdagi 31–35-tekshiruvlar.
>
> **Haridorlar uchun Telegram bot yangilanishi uchun (Telegram bot yangilanishi allaqachon qilingan bo'lsa):** **bitta**
> yangi migratsiya — `core.0019_customer_telegram` (3 ta yangi jadval: `customer_telegram` — haridor ↔ Telegram hisob,
> `telegram_link_requests` — botga /start bosgan, hali ulanmagan hisoblar, `customer_notifications` — haridorga
> yuboriladigan yuk xati va qarz xabarlari navbati; `telegram_settings` ga 4 ta yoqiq (`true`) belgi; mavjud
> ma'lumotga tegmaydi). Yangi kutubxona va yangi konteyner **yo'q**.
> Tartib: 0-qadam (tekshiruv) → 1-qadam (zaxira) → `git pull` → `docker compose stop web bot` →
> `docker compose run --rm -T web python manage.py migrate --plan --no-color` (rejada **faqat**
> `core.0019_customer_telegram`; boshqa narsa bo'lsa to'xtang) →
> `docker compose run --rm -T web python manage.py migrate --no-color` →
> `docker compose run --rm -T web python manage.py customer_debt_check --no-color` (faqat o'qiydi: haridorlar soni,
> "avvalgi qarz"i bor haridorlar soni va yig'indisi — natijani developerga yuboring) → `docker compose up -d` →
> `docker compose ps` (`web`, `bot`, `db` — `Up`) → brauzerda `Ctrl+F5` → quyidagi "Haridorni botga ulash" →
> 11-qadamdagi 37–44-tekshiruvlar.
>
> **Telefon va kichik ekranlarga moslash yangilanishi uchun:** migratsiya **yo'q** — `git pull`, `docker compose restart web`, brauzerda bir marta `Ctrl+F5`.
>
> **"Haridor sahifasi va telefonda sotuv tuzatishlari" yangilanishi uchun:** migratsiya **yo'q**, `requirements.txt`
> o'zgarmagan — `git pull`, `docker compose restart web` (static fayllar o'zgargani uchun `web` ishga tushganda
> `collectstatic` o'zi bajariladi), brauzerda (kompyuterda ham, telefonda ham) bir marta `Ctrl+F5` / sahifani
> yangilash → 11-qadamdagi 45–48-tekshiruvlar.
>
> **Ommaviy sayt (1-bosqich) yangilanishi uchun (oldingi yangilanishlar qilingan bo'lsa):** **bitta** yangi migratsiya —
> `core.0020_public_site` (3 ta yangi jadval: `site_settings` — sayt sozlamalari, `site_works` — saytdagi ishlar,
> `site_work_photos` — ish rasmlari; `telegram_recipients` ga `can_post_to_site` ustuni, hammasida `false`; mavjud
> ma'lumotga tegmaydi). Yangi kutubxona va yangi konteyner **yo'q**; rasmlar loyiha papkasidagi yangi `public_media/`
> papkasiga yoziladi (`web` va `bot` ikkalasi ham ko'radi, git'ga kirmaydi).
> Tartib: 0-qadam (tekshiruv) → 1-qadam (zaxira, **`public_media/` ham** — pastda) → `git pull` →
> `docker compose stop web bot` →
> `docker compose run --rm -T web python manage.py migrate --plan --no-color` (rejada **faqat**
> `core.0020_public_site`; boshqa narsa bo'lsa to'xtang) →
> `docker compose run --rm -T web python manage.py migrate --no-color` → `docker compose up -d` →
> `docker compose ps` (`web`, `bot`, `db` — `Up`) → brauzerda `Ctrl+F5` → 11-qadamdagi 49–54-tekshiruvlar.
> Domen (`ekopenchi.uz`) VPS'ga ulanmaguncha sayt shu kompyuterning o'zida **http://sayt.localhost:8088** manzilida
> ochiladi (boshqa kompyuterdan emas). Domen ulanganda `.env.dev` ga `PUBLIC_SITE_HOSTS=ekopenchi.uz` va
> `PUBLIC_SITE_URL=https://ekopenchi.uz` qo'shiladi (VPS'da esa `.env.prod` ga — `docs/VPS_DEPLOY.md`, 12-bo'lim).
>
> **Kalkulyator (2-bosqich) yangilanishi uchun (ommaviy sayt yangilanishi qilingan bo'lsa):** **ikkita** yangi
> migratsiya — `core.0021_calculator` (`site_settings` ga kalkulyator sozlamalari, 2 ta yangi jadval:
> `calc_components` — materiallar, `calc_templates` — tayyor modellar) va `core.0022_calculator_defaults` (8 ta
> model va 13 ta **o'chiq, narxsiz** material; jadval bo'sh bo'lsagina). Mavjud ma'lumotga tegmaydi; kalkulyator
> **o'chiq** holda keladi. Yangi kutubxona, papka va konteyner **yo'q**.
> Tartib: 0-qadam → 1-qadam (zaxira) → `git pull` → `docker compose stop web bot` →
> `docker compose run --rm -T web python manage.py migrate --plan --no-color` (rejada **faqat** `core.0021_calculator`
> va `core.0022_calculator_defaults`; boshqa narsa bo'lsa to'xtang) →
> `docker compose run --rm -T web python manage.py migrate --no-color` → `docker compose up -d` → brauzerda
> `Ctrl+F5` → 11-qadamdagi 55–60-tekshiruvlar (narxlarni to'ldirish → "Tayyorlik" hammasi ✓ → yoqish → saytda ochish).
>
> **Saytdan arizalar (3-bosqich) yangilanishi uchun (kalkulyator yangilanishi qilingan bo'lsa):** **ikkita** yangi
> migratsiya — `core.0023_site_leads` (2 ta yangi jadval: `site_leads` — arizalar, `site_lead_deliveries` — botga
> yuborish navbati; `telegram_recipients` ga "Saytdan arizalar keladi", `site_settings` ga "Saytda ariza formasi" va
> "Ariza qabul qilinganda matn") va `core.0024_site_leads_recipients` (saytga rasm joylay oladigan faol qabul
> qiluvchilarga "Saytdan arizalar keladi" ni yoqadi). Mavjud ma'lumotga boshqa tegmaydi. Yangi kutubxona, papka va
> konteyner **yo'q**. `.env.dev` ga ixtiyoriy yangi qator: `CRM_SITE_URL=http://localhost:8088` (botdagi "CRM:"
> havolasi; yozilmasa shu qiymat olinadi).
> Tartib: 0-qadam → 1-qadam (zaxira) → `git pull` → `docker compose stop web bot` →
> `docker compose run --rm -T web python manage.py migrate --plan --no-color` (rejada **faqat** `core.0023_site_leads`
> va `core.0024_site_leads_recipients`; boshqa narsa bo'lsa to'xtang) →
> `docker compose run --rm -T web python manage.py migrate --no-color` → `docker compose up -d` → brauzerda
> `Ctrl+F5` → 11-qadamdagi 61–66-tekshiruvlar (kimga borishini belgilash → o'z telefoningizdan sinov ariza → botda
> rasm → "Bog'landim" → CRM'da holat).
>
> **Sayt dizayni (yangilangan) uchun (arizalar yangilanishi qilingan bo'lsa):** **bitta** yangi migratsiya —
> `core.0025_site_home_content` (`site_settings` ga bosh sahifa maydonlari: "Bosh sarlavha", "Bosh rasm", "Tajriba,
> yil", "Bajarilgan ob'ektlar", "Kafolat, yil", "Bepul o'lchov", "Savol-javoblar"). Hammasi bo'sh yoki sukut bilan
> keladi, mavjud ma'lumotga tegmaydi. Yangi kutubxona, papka, konteyner va `.env` qatori **yo'q**. CRM ko'rinishi
> o'zgarmaydi (faqat "Sayt sozlamalari" da yangi **"Bosh sahifa"** kartasi).
> Tartib: 0-qadam → 1-qadam (zaxira) → `git pull` → `docker compose stop web bot` →
> `docker compose run --rm -T web python manage.py migrate --plan --no-color` (rejada **faqat**
> `core.0025_site_home_content`; boshqa narsa bo'lsa to'xtang) →
> `docker compose run --rm -T web python manage.py migrate --no-color` → `docker compose up -d` → brauzerda
> `Ctrl+F5` → 11-qadamdagi 67–71-tekshiruvlar ("Bosh sahifa" kartasini to'ldirish → saytda bosh sahifa, qorong'i rejim,
> telefonda pastki tugmalar).
>
> **Saytdagi rasmlar zaxirasi.** Baza zaxirasi (1-qadam) rasmlarni o'z ichiga olmaydi. Har zaxirada qo'shimcha:
> ```bash
> tar czf ~/ekopen_public_media_$(date +%F_%H%M).tar.gz -C <LOYIHA_PAPKASI> public_media
> ```
> Qaytarish: `tar xzf ~/ekopen_public_media_<SANA>.tar.gz -C <LOYIHA_PAPKASI>`.
>
> **Haridorni botga ulash (bir marta, har bir haridor uchun):**
> 1. Haridor o'z telefonida Telegram'da do'kon botini ochadi (bot nomi: "Telegram so'rovlar" sahifasi bo'sh bo'lsa
>    o'sha yerda yozilgan; yoki Sozlamalar → Telegram → "Tekshirish") va **/start** bosadi.
> 2. Bot "Siz hali do'konimiz tizimiga ulanmagansiz…" deb yozadi va pastda **"📱 Telefon raqamni yuborish"** tugmasini
>    chiqaradi — haridor uni bosadi (Telegram tasdiq so'raydi). Bot "Rahmat! So'rovingiz qabul qilindi…" deydi.
>    Ulanmaguncha bot haridorga **hech qanday** ma'lumot ko'rsatmaydi.
> 3. Xodim (administrator) chap menyuda **"Haridorlar → Telegram so'rovlar"** ni ochadi (yonidagi raqam — yangi
>    so'rovlar soni). Kartada Telegram ismi, @username, telefon (✓ — raqam shu hisobning o'ziniki) va telefon mos
>    kelsa **"Mos keldi: <haridor> · qarz …"** — haridor maydonida allaqachon tanlangan. Tekshiradi va **"Ulash"** ni
>    bosadi (boshqa haridor bo'lsa, maydonga ism yoki telefon yozib tanlaydi).
> 4. Haridorga bir necha soniyada **"Siz <Ism Familiya> sifatida ulandingiz. Umumiy qarzingiz: …"** xabari va pastda
>    "💰 Qarzim", "🧾 Xaridlarim", "💵 To'lovlarim" tugmalari keladi.
> Haridor sahifasidagi "Telegram" blokidan ham ulash, "Sinov xabari" yuborish va "Uzish" mumkin. Ulash va uzish hozircha
> **faqat administrator** (superuser) uchun.
>
> **Bitta token = bitta ishlayotgan bot.** Client'ning bot tokeni bilan botni **boshqa kompyuterda** (masalan
> developer kompyuterida) ishga tushirmang: Telegram ikkinchisiga "409 Conflict" beradi va client'dagi bot tugmalarga
> javob bermay qoladi (sozlamalar sahifasida "Bot boshqa joyda ham ishlayapti" yoziladi). Sinov uchun alohida bot
> (@BotFather → /newbot) va alohida token ishlating.
>
> **Postgres versiyasi tekshiruvi (majburiy):** `docker-compose.yml` da endi `postgres:17-bookworm` yozilgan —
> client bazasi aynan shu image'da (PostgreSQL 17, Debian 12) yaratilgan; ilgari qo'lda qilingan o'zgarish endi git'da
> ham bor, `git pull` to'qnashmaydi. Ishlayotgan versiyani tekshiring (17.x bo'lishi kerak; farq bo'lsa developerga yozing):
> ```bash
> docker exec db psql -V
> ```

---

## 1. Oldindan zaxira (majburiy)

Bazaning to'liq nusxasini olamiz — biror narsa xato ketsa, shu fayldan qaytamiz.

```bash
pg_dump -Fc -h localhost -U <DB_USER> <DB_NAME> > ~/ekopen_backup_$(date +%F_%H%M).dump
```

Agar `pg_dump: error: aborting because of server version mismatch` chiqsa — baza Docker ichida (PostgreSQL 17) ishlayapti,
kompyuterdagi `pg_dump` esa eskiroq. Bu holda nusxani konteyner ichidan oling:

```bash
docker ps
docker exec <db_container> pg_dump -Fc -U <DB_USER> <DB_NAME> > ~/ekopen_backup_$(date +%F_%H%M).dump
```

Zaxira fayli bo'sh emasligini tekshiramiz (hajmi 0 bo'lmasligi kerak):

```bash
ls -lh ~/ekopen_backup_*.dump
```

Kod va yuklangan fayllar (`media/`) nusxasini olamiz:

```bash
tar czf ~/ekopen_code_backup_$(date +%F).tar.gz <LOYIHA_PAPKASI>
```

## 2. Serverni to'xtatish

Avval server qaysi usulda ishlayotganini aniqlaymiz:

```bash
systemctl list-units | grep -i gunicorn
ps aux | grep manage.py
docker ps
```

Topilgan usulga qarab **bittasini** bajaramiz:

- **systemd xizmati** (birinchi buyruq natija bergan bo'lsa):
  ```bash
  sudo systemctl stop <service>
  ```
- **terminalda ochiq turgan `runserver` yoki `gunicorn`**: o'sha terminal oynasida `Ctrl+C` bosing.
- **Docker** (`docker ps` da `web` konteyneri bo'lsa):
  ```bash
  cd <LOYIHA_PAPKASI>
  docker compose stop web
  ```
  (`db` konteynerini to'xtatmang — migratsiya uchun baza ishlab turishi kerak.)

## 3. Client'ning eski lokal migratsiyalarini chetga olish

**Nega kerak:** ilgari migratsiya fayllari git'ga kiritilmagan (`.gitignore` da turgan). Shu sabab client kompyuteri
`makemigrations` ni o'zi ishlatib, **o'zining** `0005`/`0006` fayllarini yaratgan. Endi migratsiyalar git'da keladi.
Eski lokal fayllar joyida qolsa `git pull` ularning ustiga yoza olmay to'xtaydi yoki ikkita "oxirgi" migratsiya
(two leaf nodes) paydo bo'lib `migrate` ishlamaydi. Shuning uchun eski fayllarni nusxalab olib, keyin o'chiramiz.

Nusxa olamiz:

```bash
mkdir -p ~/ekopen_old_migrations
cp -r <LOYIHA_PAPKASI>/src/core/migrations ~/ekopen_old_migrations/core
cp -r <LOYIHA_PAPKASI>/src/documents/migrations ~/ekopen_old_migrations/documents
cp -r <LOYIHA_PAPKASI>/src/mobile_api/migrations ~/ekopen_old_migrations/mobile_api 2>/dev/null || true
```

Faqat `core` va `documents` ning eski migratsiya fayllarini o'chiramiz (`__init__.py` qoladi):

```bash
find <LOYIHA_PAPKASI>/src/core/migrations <LOYIHA_PAPKASI>/src/documents/migrations -maxdepth 1 -name "0*.py" -delete
find <LOYIHA_PAPKASI>/src/core/migrations <LOYIHA_PAPKASI>/src/documents/migrations -name "__pycache__" -type d -exec rm -rf {} +
```

## 4. Yangi kodni olish

**A variant — git bilan:**

```bash
cd <LOYIHA_PAPKASI>
git status
git fetch
git switch main
git pull
```

Agar `git status` o'zgartirilgan fayllarni ko'rsatsa — hech narsani o'chirmang, developerga yozing.

**B variant — git'siz (papkani ko'chirish):** yangi loyiha papkasini flesh/arxivdan ko'chiring, so'ng eski papkadan
**faqat** `.env.dev` fayli va `media/` papkasini yangisiga ko'chiring:

```bash
cp <ESKI_PAPKA>/.env.dev <LOYIHA_PAPKASI>/.env.dev
cp -r <ESKI_PAPKA>/media <LOYIHA_PAPKASI>/
```

Ikkala variantdan keyin migratsiya fayllari to'liq kelganini tekshiramiz:

```bash
ls <LOYIHA_PAPKASI>/src/core/migrations <LOYIHA_PAPKASI>/src/documents/migrations <LOYIHA_PAPKASI>/src/mobile_api/migrations
```

Kutilgan fayllar (har birida `__init__.py` ham bo'ladi):

```
src/core/migrations:       0001_initial.py  0002_initial.py  0003_paymenthistory_old_debt_and_more.py
                           0004_alter_product_category.py
                           0005_alter_customer_options_alter_product_options_and_more.py
                           0006_customuser_theme_and_password2_hash.py
                           0007_widen_money_fields.py
                           0008_paymenthistory_source.py  0009_paymenthistory_source_backfill.py
                           0010_organizationpaymenthistory_source.py
                           0011_organizationpaymenthistory_source_backfill.py
                           0012_organizationdebt_doc_purchase.py
                           0013_organizationdebt_split_per_purchase.py
                           0014_customermanualdebt.py  0015_telegramsettings.py
                           0016_telegramsettings_seed.py  0017_telegramrecipient.py
                           0018_telegram_bot_state_and_reports.py  0019_customer_telegram.py
                           0020_public_site.py  0021_calculator.py  0022_calculator_defaults.py
                           0023_site_leads.py  0024_site_leads_recipients.py
                           0025_site_home_content.py
src/documents/migrations:  0001 ... 0005_alter_warehouse_options.py  0006_docorder_debt_amount.py
                           0007_warehouse_quantity_decimal.py  0008_warehouse_quantity_fill_nulls.py
                           0009_warehouse_quantity_not_null.py  0010_unique_product_per_order.py
                           0011_fix_choice_labels.py  0012_completed_at.py
                           0013_returns_completed_at_and_debt.py
src/mobile_api/migrations: 0001_initial.py  0002_customerdebtpayment_created_by_and_more.py
```

Agar `mobile_api` fayllari yo'q bo'lsa (git ularni "deleted" deb ko'rsatsa): `git restore src/mobile_api/migrations`.

## 5. Kutubxonalar

Virtual muhitni yoqib, kerakli kutubxonalarni o'rnatamiz:

```bash
cd <LOYIHA_PAPKASI>
source venv/bin/activate
pip install -r requirements.txt
```

Bu buyruq endi `whitenoise` kutubxonasini ham o'rnatadi — u `DEBUG=False` bo'lganda dizayn (CSS/JS) fayllarini
nginx'siz uzatib beradi. Tekshirish: `pip show whitenoise` → `Version: 6.12.0`.

**Docker'da** shu qadam o'rniga (image qayta quriladi, `gunicorn` endi `requirements.txt` ichida):

```bash
cd <LOYIHA_PAPKASI>
docker compose up -d --build web
docker compose stop web
```

(`db` ishlayveradi; `web` ni migratsiyalardan keyin 10-qadamda yoqamiz.)

## 6. `.env.dev` tekshiruvi

Faylni ochamiz:

```bash
nano <LOYIHA_PAPKASI>/.env.dev
```

Tekshiriladigan qatorlar:

- `SECRET_KEY` — uzun va tasodifiy bo'lishi kerak. Yangisini shu buyruq bilan yarating va faylga qo'ying
  (bu hujjatga yoki chatga **hech qachon** haqiqiy kalitni yozmang):
  ```bash
  python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"
  ```
  Eslatma: `SECRET_KEY` almashsa, hamma foydalanuvchi qayta login qiladi — bu normal holat.
- `ALLOWED_HOSTS` — vergul bilan, bo'sh joysiz. Masalan: `ALLOWED_HOSTS=127.0.0.1,localhost`
  (tarmoqdagi boshqa kompyuterdan kirilsa, server IP manzilini ham qo'shing).
- `DEBUG` — **`DEBUG=False` qo'ying** (tavsiya etilgan qiymat). Endi nginx shart emas: dizayn fayllarini `whitenoise`,
  yuk xati PDF'larini (`/media/`) esa Django'ning o'zi uzatadi. `DEBUG=1` faqat developer kompyuterida kerak —
  client kompyuterida u xatolarni ochiq ko'rsatadi va sekinroq ishlaydi.
  - `False`, `0`, `no` → o'chiq; `True`, `1`, `yes` → yoqiq (avval `False` yozilsa ham yoqiq qolar edi — tuzatilgan).
  - `DEBUG=False` bo'lganda `ALLOWED_HOSTS` da brauzerda yoziladigan manzil bo'lishi shart (masalan `127.0.0.1,localhost`
    yoki server IP) — aks holda sahifa `Bad Request (400)` beradi.
- `API_TOKEN` — **endi kerak emas** va dastur uni o'qimaydi. Telegram bot tokeni bazada saqlanadi.
  Qatorni faylda qoldirsangiz ham, o'chirsangiz ham bo'ladi (9-qadamdagi `migrate` eski tokenni bazaga bir marta
  ko'chirib oladi, shundan keyin faylga umuman qaralmaydi). Yangilashdan keyin **Sozlamalar → Telegram** sahifasini
  administrator sifatida oching, BotFather'dan olingan **yangi** tokenni qo'ying, "Saqlash", so'ng "Tekshirish" ni bosing
  (eski token git tarixida qolgan, shuning uchun uni almashtirish kerak).
  - **Qabul qiluvchilar (Sozlamalar → Telegram → "Qabul qiluvchilar").** Yuk xati kimga yuborilishini shu jadval
    belgilaydi (`.env.dev` da emas). Har bir odam uchun: 1) u o'z telefonida botga `/start` yozadi; 2) o'z Telegram
    ID raqamini `@userinfobot` ga yozib bilib oladi (masalan `123456789`); 3) administrator sahifada "Ism" va
    "Telegram ID" ni kiritib "Qo'shish" ni bosadi; 4) qatordagi "Sinov" tugmasini bosadi — odamga "Ekopen CRM: sinov
    xabari" kelishi kerak. Kelmasa: qizil xabar sababini aytadi (`/start` yozilmagan, ID noto'g'ri, internet yo'q).
    "O'chirib qo'yish" — vaqtincha to'xtatish (qator qoladi), savatcha — butunlay o'chirish.
- `MOBILE_API_ENABLED` — bu qator faylda **bo'lmasligi** kerak (mobil ilova API'si o'chirilgan; `/api/mobile/...` 404 beradi).
  Mobil ilova qayta kerak bo'lsa, faqat developer bilan kelishib `MOBILE_API_ENABLED=True` qo'shiladi.

## 7. Migratsiya tarixini tuzatish

Avval "quruq" rejimda — nima o'zgarishini ko'ramiz, baza o'zgarmaydi:

```bash
python manage.py repair_migration_history --dry-run
```

Kutilgan natija:

```
DRY RUN: nothing will be changed.
[dry-run] UPDATE django_migrations SET name = %s WHERE app = %s AND name = %s  params=['0005_alter_customer_options_alter_product_options_and_more', 'core', '0005_alter_customer_options_alter_product_options']
[dry-run] DELETE FROM django_migrations WHERE app = %s AND name = %s  params=['core', '0006_alter_product_options_alter_productcategory_options_and_more']
WARNING orphan row (no file on disk): core.0005_alter_customer_options_alter_product_options
WARNING orphan row (no file on disk): core.0006_alter_product_options_alter_productcategory_options_and_more
Rows of 'core' in django_migrations:
  core | 0001_initial
  ...
  core | 0005_alter_customer_options_alter_product_options
  core | 0006_alter_product_options_alter_productcategory_options_and_more
```

Natija shunday bo'lsa, haqiqiy rejimda ishga tushiramiz:

```bash
python manage.py repair_migration_history
```

Kutilgan natija:

```
[done] UPDATE django_migrations SET name = %s ...  rows=1
[done] DELETE FROM django_migrations WHERE ...  rows=1
History repaired.
Rows of 'core' in django_migrations:
  core | 0001_initial
  core | 0002_initial
  core | 0003_paymenthistory_old_debt_and_more
  core | 0004_alter_product_category
  core | 0005_alter_customer_options_alter_product_options_and_more
```

Agar `CommandError` yoki `Unknown state, nothing changed.` chiqsa — **to'xtang**, natijani developerga yuboring
(buyruq bunday holda bazaga tegmaydi). Buyruq faqat `django_migrations` jadvalidagi 2 ta qatorga tegadi,
mijoz/ombor/buyurtma ma'lumotlariga tegmaydi.

## 8. Migratsiya rejasini tekshirish

Django nimalarni bajarmoqchi ekanini ko'ramiz (bu buyruq hech narsani o'zgartirmaydi):

```bash
python manage.py migrate --plan
```

Rejada **faqat shu 27 ta** migratsiya, aynan shu tartibda bo'lishi kerak (`core.0019_customer_telegram` qo'shilgani
uchun Django tartibni o'zi biroz o'zgartirdi: `documents.0010`/`0011` endi `core.0014` dan oldin — bu normal):

```
documents.0006_docorder_debt_amount
documents.0007_warehouse_quantity_decimal
documents.0008_warehouse_quantity_fill_nulls
core.0006_customuser_theme_and_password2_hash
documents.0009_warehouse_quantity_not_null
core.0007_widen_money_fields
core.0008_paymenthistory_source
core.0009_paymenthistory_source_backfill
core.0010_organizationpaymenthistory_source
core.0011_organizationpaymenthistory_source_backfill
core.0012_organizationdebt_doc_purchase
core.0013_organizationdebt_split_per_purchase
documents.0010_unique_product_per_order
documents.0011_fix_choice_labels
core.0014_customermanualdebt
core.0015_telegramsettings
core.0016_telegramsettings_seed
core.0017_telegramrecipient
core.0018_telegram_bot_state_and_reports
documents.0012_completed_at
documents.0013_returns_completed_at_and_debt
core.0019_customer_telegram
core.0020_public_site
core.0021_calculator
core.0022_calculator_defaults
core.0023_site_leads
core.0024_site_leads_recipients
core.0025_site_home_content
mobile_api.0001_initial
mobile_api.0002_customerdebtpayment_created_by_and_more
```

(Har bir qator ostida Django bajariladigan amallarni ham ko'rsatadi — muhimi migratsiya nomlari ro'yxati.)

**Agar reja boshqacha bo'lsa** (masalan `core.0005_..._and_more` ko'rinsa yoki boshqa qator qo'shilsa) —
`migrate` ni **ishlatmang**, hech narsani tiklamang (baza hali o'zgarmagan), developer bilan bog'laning.

## 9. Migrate

Migratsiyalarni bajaramiz:

```bash
python manage.py migrate
```

Kutilgan natija:

```
Running migrations:
  Applying documents.0006_docorder_debt_amount... OK
  Applying documents.0007_warehouse_quantity_decimal... OK
  Applying documents.0008_warehouse_quantity_fill_nulls... OK
  Applying core.0006_customuser_theme_and_password2_hash... OK
  Applying documents.0009_warehouse_quantity_not_null... OK
  Applying core.0007_widen_money_fields... OK
  Applying core.0008_paymenthistory_source... OK
  Applying core.0009_paymenthistory_source_backfill... OK
  Applying core.0010_organizationpaymenthistory_source... OK
  Applying core.0011_organizationpaymenthistory_source_backfill... OK
  Applying core.0012_organizationdebt_doc_purchase... OK
  Applying core.0013_organizationdebt_split_per_purchase... OK
  Applying documents.0010_unique_product_per_order... OK
  Applying documents.0011_fix_choice_labels... OK
  Applying core.0014_customermanualdebt... OK
  Applying core.0015_telegramsettings... OK
  Applying core.0016_telegramsettings_seed... OK
  Applying core.0017_telegramrecipient... OK
  Applying core.0018_telegram_bot_state_and_reports... OK
  Applying documents.0012_completed_at... OK
  Applying documents.0013_returns_completed_at_and_debt... OK
  Applying core.0019_customer_telegram... OK
  Applying mobile_api.0001_initial... OK
  Applying mobile_api.0002_customerdebtpayment_created_by_and_more... OK
```

Agar birorta qatorda `OK` o'rniga xato chiqsa — **to'xtang**, xatoni developerga yuboring va 12-qadam bo'yicha
bazani zaxiradan tiklang. Eng ehtimolli sabab: `documents.0010_unique_product_per_order` — bazada bitta buyurtmada
bir xil mahsulot ikki qatorda turgan bo'lsa (hozirgi client bazasida bunday qator yo'q, buyurtmalar 0 ta).

Holatni tekshiramiz — `core`, `documents`, `mobile_api` dagi hamma qator `[X]` bo'lishi kerak:

```bash
python manage.py showmigrations core documents mobile_api
```

Model va migratsiyalar mosligini tekshiramiz — javob aynan `No changes detected` bo'lishi kerak:

```bash
python manage.py makemigrations --check --dry-run
```

> Client kompyuterida `makemigrations` ni **boshqa hech qachon** ishlatmang. Migratsiyalar endi faqat git orqali keladi.

## 10. Static va ishga tushirish

Static fayllarni yig'amiz (Docker'da bu shart emas — `web` konteyneri ishga tushganda o'zi bir marta bajaradi;
`asserts/` papkasi endi git'da yo'q, u `collectstatic` natijasi):

```bash
python manage.py collectstatic --noinput
```

Dizayn endi Bootstrap emas, **Tailwind CSS + DaisyUI** (`static/css/app.css`, tayyor fayl git'da keladi, hech narsa
qurish shart emas). jQuery, Chart.js va ikonkalar ham `static/vendor/` ichida — sayt internetga umuman murojaat qilmaydi.

Serverni **avval qanday ishlagan bo'lsa, xuddi shunday** ishga tushiramiz:

- systemd: `sudo systemctl start <service>` va `sudo systemctl status <service>`
- terminal: avvalgi buyruqning o'zi, masalan `python manage.py runserver 0.0.0.0:8088`
  yoki `gunicorn config.wsgi:application --bind 0.0.0.0:8088 --workers 2 --threads 4 --worker-class gthread --timeout 120`
  (gunicorn uchun `export DJANGO_SETTINGS_MODULE=config.settings.development` kerak).
  **`--timeout 120` majburiy** (systemd xizmatida ham `ExecStart` qatoriga qo'shing): "Telegramga yuborish"
  bir necha qabul qiluvchiga PDF'ni ketma-ket yuboradi, gunicorn'ning standart 30 soniyasi yetmasligi mumkin.
- Docker: `docker compose up -d` (`web` va Telegram `bot` konteynerlari), so'ng `docker compose logs -f web` — birinchi safar
  `Collecting static files (sources changed)...` va `Starting Gunicorn...` chiqishi kerak (keyingi safar
  `Static files unchanged, skipping collectstatic.`). Gunicorn endi `--workers 2 --threads 4` (8 GB RAM uchun);
  `docker stats` da `web` odatda 250–350 MB, `db` 100–300 MB bo'lishi kerak. `bot` konteyneri (`python manage.py
  run_telegram_bot`) odatda 110–130 MB (chegara 256 MB); uning jurnali: `docker compose logs -f bot`.

> Ilgari sahifalar `http://127.0.0.1:8088` manziliga bog'langan edi. Endi bunday cheklov **yo'q**: server istalgan
> port va manzilda ishlashi mumkin (`localhost`, server IP, boshqa port) — formalardagi ro'yxatlar va yuk xati
> brauzer ochgan manzildan yuklanadi. Faqat `ALLOWED_HOSTS` (6-qadam) shu manzilni o'z ichiga olsin.

## 11. Tekshiruv (5 daqiqa)

1. `http://127.0.0.1:8088` — login sahifasi dizayni bilan ochiladi; login qilinadi.
2. Brauzerning **maxfiy (incognito) oynasida** `http://127.0.0.1:8088/document/sales/list` ochiladi →
   login sahifasiga qaytarishi kerak.
3. Yangi buyurtma yaratiladi (holati "Kutilmoqda"), 1 ta mahsulot, miqdor 1.
   Ombor ro'yxatida shu mahsulot miqdorini yozib oling.
4. Buyurtma holati "Sotilgan" qilinib saqlanadi → omborda miqdor **1 taga kamaygan** bo'lishi kerak.
5. Shu yakunlangan buyurtma qayta ochiladi → "Hisoblash" va "+" tugmalari yo'q, faqat "Yuk xatini olish" bor.
   Yuk xati PDF ochilishini tekshiring.
6. Qaytarish hujjati yaratiladi (shu buyurtma raqami, shu mahsulot, miqdor 1), holati "Qaytarildi" qilib saqlanadi →
   ombordagi miqdor **avvalgi holiga qaytadi**.
7. "Hisobotlar → Haridorlar" sahifasi ochiladi (ilgari qarzlar 0 bo'lganda xato berar edi).
8. **Kasr miqdor:** yangi buyurtmada miqdorga `2.5` yozing va "Sotilgan" qilib saqlang → omborda shu mahsulot
   **aynan 2.5 ga** kamaygan bo'lishi kerak (masalan 45 → 42.5).
9. **Bir mahsulot bir marta:** yangi buyurtmada "+" ni ikki marta bosing, ikkala qatorda bir xil kategoriyani tanlang.
   Birinchi qatorda tanlangan mahsulot ikkinchi qator ro'yxatida **kulrang (tanlab bo'lmaydigan)** bo'lib turishi kerak.
   "Hisoblash" tugmasi bosilishidan oldin takroriy mahsulot tanlab bo'lmasligi kerak.
10. **Avtomatik to'lov yozuvi:** "To'lovlar → Haridorlar" ro'yxatida buyurtma yakunlanganda paydo bo'lgan qatorlarda
    qalamcha (tahrirlash) belgisi **yo'q**; qo'lda kiritilgan to'lovda bor. Brauzer manziliga
    `/payments/customer/update/<avtomatik qator id>` yozib kirilsa ham qizil xabar chiqib, ro'yxatga qaytaradi.
11. **Kutilayotgan buyurtmaga to'lov qabul qilinmaydi:** yangi buyurtma "Kutilmoqda" holatida saqlanadi, so'ng
    "To'lovlar → Haridorlar → Yangi qo'shish" da shu haridor tanlanadi → buyurtmalar ro'yxatida bu buyurtma
    **chiqmaydi**. Buyurtma "Sotilgan" qilingandan keyin ro'yxatda paydo bo'ladi va to'lov qabul qilinadi.
    To'lov summasi qoldiq qarzdan oshsa qizil xabar chiqadi va to'lov saqlanmaydi.
12. **Sotib bo'lingan mahsulotni qaytarish:** omborda 1 dona qolgan mahsulot buyurtmada sotiladi (qoldiq 0 bo'ladi).
    Qaytarish hujjatida shu buyurtma raqami yozilib, "+" bosilib kategoriya tanlanganda mahsulot ro'yxatda **bor**
    bo'lishi kerak (ilgari ro'yxat bo'sh chiqar edi).
13. **Yuk xati faqat login bilan:** brauzerning maxfiy (incognito) oynasida yuk xati manzili ochiladi, masalan
    `http://<manzil>/media/docs/waybill_YX-0001.pdf` → login sahifasiga qaytarishi kerak. Login qilingan oynada PDF ochiladi.
14. **Qo'lda qarz:** "To'lovlar → Qo'lda qarz → + Qo'shish". Sanani bo'sh qoldirib saqlang → qizil xabar
    ("Sana majburiy"); izohni bo'sh qoldirib saqlang → qizil xabar ("Izoh majburiy"). So'ng to'liq to'ldirib
    (haridor, summa masalan 150 000, bugungi sana, izoh) saqlang → ro'yxatda paydo bo'ladi, "Haridorlar → shu haridor"
    sahifasida "Jami qarzi" **150 000 ga oshgan** va "Qo'lda qo'shilgan qarzlar" jadvalida qator bor.
15. **Qo'lda qarzni to'lash:** "To'lovlar → Haridorlar → Yangi qo'shish", shu haridor, "Eski / qo'lda qo'shilgan qarz"
    belgilanadi, summa 50 000 → saqlanadi, haridor qarzi **100 000** qoladi. "Qo'lda qarz" ro'yxatida shu qatorda
    qalamcha (tahrirlash) belgisi **yo'q**, faqat o'chirish bor. Qator o'chirilsa jami qarzdan 150 000 ayiriladi:
    haridor balansi **−50 000** bo'ladi va sariq ogohlantirish chiqadi ("...50000.00 so'm ortiqcha to'lov qoldi").
    Xato yozilgan qarz shunday tuzatiladi: qator o'chiriladi va to'g'risi qaytadan qo'shiladi.
16. **Telegram sahifasi:** administrator (superuser) bilan chap menyuda "Sozlamalar" bor, `/settings/telegram` ochiladi,
    token faqat oxirgi 4 belgisi bilan (`••••••••abcd`) ko'rinadi — **to'liq token hech qayerda chiqmaydi**.
    Oddiy foydalanuvchi (sotuvchi) bilan kirilsa "Sozlamalar" menyuda yo'q, `/settings/telegram` yozilsa bosh sahifaga
    qaytaradi va qizil xabar chiqadi. "Tekshirish" tugmasi: token to'g'ri va internet bor bo'lsa "Bot ishlayapti: @bot_nomi",
    aks holda qizil xabar. Sahifa pastida "Qabul qiluvchilar" jadvali va qo'shish formasi bor.
17. **Telegramga yuborish (internet bor, token kiritilgan, sotuv haridori botga ulangan):** yakunlangan
    buyurtma ochiladi → "Yuk xatini olish" yonida **"Telegramga yuborish"** tugmasi va "Telegram: ulangan" belgisi.
    Bosilganda "Yuborilmoqda..." → yashil "Yuk xati haridorga yuborildi." xabari, **sotuv haridorining** Telegram'iga
    PDF keladi (xodimlarga emas). Haridor ulanmagan bo'lsa tugma kulrang, ustiga borilganda "Haridor hali botga
    ulanmagan" yoziladi. "Sotuvlar ro'yxati"da ham har bir yakunlangan buyurtma qatorida shu tugma bor.
18. **Internet uzilganda:** internet kabelini uzing (yoki Wi-Fi'ni o'chiring) → botga ulangan haridorning
    "Telegramga yuborish" tugmasi **bosiladigan bo'lib qoladi**, 1 daqiqa ichida ustiga borilsa "Internet yo'q —
    bosilsa yuk xati navbatga qo'yiladi, internet kelganda yuboriladi" yoziladi. Bosilganda sariq "Internet yo'q — yuk
    xati navbatga qo'yildi, internet kelganda yuboriladi." xabari chiqadi; internet qaytgach 2 daqiqa ichida PDF
    haridorga boradi. Internet yo'qligida yuk xatini olish, sotish, to'lov — hammasi avvalgidek ishlaydi.
19. **Oylik grafik:** "Hisobotlar → Sotuvlar" sahifasida oylik sotuvlar grafigi va kategoriya bo'yicha grafiklar
    **ko'rinadi** (ilgari bo'sh edi).
20. **Mobil API yopiq:** brauzerda `http://<manzil>/api/mobile/auth/login/` ochilsa "Not Found (404)" chiqadi.
21. **Internet o'chiq holda dizayn:** internet kabelini uzing (yoki Wi-Fi'ni o'chiring), brauzerda `Ctrl+F5` bilan
    sahifani qayta yuklang → sayt **xuddi internet borday** ko'rinishi va ishlashi kerak: menyu, tugmalar, ikonkalar,
    grafiklar ("Hisobotlar → Sotuvlar"), sotuv formasidagi "+" va kategoriya → mahsulot ro'yxati, to'lov formasida
    haridor → buyurtmalar. Ilgari bularning hammasi internetdan (CDN) yuklanar edi va oflaynda buzilardi.
22. **Sotuvdan keyin chek sahifasi:** yangi sotuvda "Sotuvni yakunlash" bosiladi → ro'yxatga emas, **shu sotuvning
    sahifasiga** o'tadi: tepada "Sotuv yakunlandi" xabari, "Yuk xatini olish" va "Telegramga yuborish" tugmalari.
23. **Yangi xarid summasi:** "Sotib olish → Yangi", 2 ta mahsulot (miqdor va narx bilan) → "Saqlash va davom etish" →
    "Sotib olishlar" ro'yxatida shu xaridning summasi **0 emas, qatorlar yig'indisi** bo'lishi kerak.
24. **Haridor qidiruvi:** sotuv formasida haridor maydoniga **familiya va ism** (masalan "Valiyev Ali") yozing →
    haridor topiladi; telefonni bo'sh joylar bilan yozing (masalan "90 123 45 67") → shu haridor topiladi.
25. **Bugungi ko'rsatkichlar:** bosh sahifada birinchi qator "Bugun · <sana>": bugungi savdo (va soni), bugun kelgan
    pul, muddati o'tgan qarzlar, kam qolgan mahsulot. Bitta sinov sotuvi yakunlangach "Bugungi savdo" shu summaga
    oshadi; kartani bossangiz faqat bugun **yakunlangan** sotuvlar ro'yxati ochiladi (kecha qoralama qilinib bugun
    yakunlangan sotuv ham shu yerda — hisob yaratilgan emas, yakunlangan kunga qarab).
26. **Qaytarish bir bosqichda:** "Sotuvni qaytarish → yangi", yuk xati raqami → Enter, bitta mahsulotga miqdor 1,
    o'ng tomonda "Haridorga pul qaytariladi" summasi chiqadi → **"Qaytarishni yakunlash"** → tasdiqlash oynasi →
    "Qaytarish yakunlandi" xabari. Ombor ro'yxatida shu mahsulot **1 taga ko'paygan**, haridor qarzi kamaygan
    bo'lishi kerak (ikkinchi sahifaga o'tish shart emas). "Qoralama sifatida saqlash" esa omborga tegmaydi.
27. **Sotuv formasidan yangi haridor:** yangi sotuvda haridor maydoniga bazada yo'q ism yozing → ro'yxat ostida
    "Yangi haridor qo'shish" → oynada ism (majburiy), familiya, telefon → "Saqlash va tanlash". Oyna yopiladi,
    haridor **darhol tanlangan**, sahifa o'zgarmagan. Bor haridorning telefonini yozsangiz yangisi yaratilmaydi —
    o'sha haridor tanlanadi va sariq xabar chiqadi.
28. **Ustun bo'yicha saralash:** "Sotuvlar" ro'yxatida "Sotilgan" filtrini bosing, so'ng "Summa" sarlavhasini bosing →
    eng katta summa tepada, sarlavhada ↓ belgisi; yana bossangiz ↑ (eng kichigi tepada). Filtr va sahifa raqami
    saqlanadi. Omborxonada "Qoldiq" va "Kategoriya", haridorlarda "Qarzi" ham shunday saralanadi.
29. **Omborxona va xato matnlari:** omborxonada "Kategoriya" va "O'lchov" ustunlari bor (bir xil nomli mahsulotlar
    kategoriyasi bilan ajraladi). Narxga `1.234` yozib Enter bosing → xato **narx maydonining ostida** o'zbekcha
    chiqadi, narx saqlanmaydi. Chek sahifasidagi "To'lov qabul qilish" bosilsa to'lov formasi shu haridor va shu
    buyurtma **tanlangan holda** ochiladi.
30. **Qorong'i tema:** header'dagi oy belgisini bosing → sahifa qayta yuklanmasdan qorong'i bo'ladi (grafiklar ham);
    boshqa sahifaga o'tsangiz yoki brauzerni yopib ochsangiz ham qorong'i qoladi (sozlama foydalanuvchida saqlanadi),
    sahifa ochilayotganda oq chaqnash bo'lmaydi. Yuk xati PDF'i qorong'i temada ham **oq**. Quyosh belgisi — yorug'ga qaytish.
31. **Bot ishlayapti:** `docker compose ps` da `bot` konteyneri `Up`; `/settings/telegram` → "3. Bot holati" bloki
    **"Ishlayapti"** (yashil), "Oxirgi faollik" 1 daqiqadan eski emas. "To'xtagan" bo'lsa: `docker compose logs --tail 50 bot`.
    Token kiritilmagan yoki noto'g'ri bo'lsa shu blokda sababi yoziladi ("Bot tokeni kiritilmagan" / "noto'g'ri").
32. **Haridorlar menyusi:** faol qabul qiluvchi (2-blokdagi ro'yxat) Telegram'da botga `/start` yozadi → pastda
    "👥 Haridorlar" va "📊 Bugungi hisobot" tugmalari chiqadi. "👥 Haridorlar" → 10 ta haridor (ism va qarzi), ostida
    1…10 raqamli tugmalar va ◀️ 1/9 ▶️. ▶️ bosilsa **shu xabarning o'zi** keyingi sahifaga almashadi.
    Ism yoki telefon yozilsa (masalan "Valiyev" yoki "91 168") — qidiruv natijasi chiqadi.
33. **Haridor kartasi va yuk xati:** raqam tugmasi bosilsa haridorning ismi, telefoni, manzili, qarzi va oxirgi 2 ta
    yakunlangan buyurtmasi chiqadi; "📄 YX-…" tugmasi bosilsa **o'sha chatga** yuk xati PDF'i keladi; "◀️ Ro'yxatga" —
    o'sha sahifaga qaytadi. Ro'yxatda **yo'q** odam (boshqa Telegram hisobi) botga yozsa faqat
    "Kechirasiz, bu bot faqat do'kon xodimlari uchun." javobini oladi.
34. **Kunlik hisobot:** soat **23:00** da har bir faol qabul qiluvchiga "📊 Kunlik hisobot" keladi (sotib olindi,
    sotildi, naqd/karta/qarzga, qarz undirildi, qaytarildi — pul qaytarilgan va qarzdan ayirilgan qismi, sana).
    Bosh sahifadagi "Bugun" qatorida ham "Bugun qaytarildi" kartasi bor. Kutmasdan tekshirish: sozlamalardagi "4. Kunlik hisobot" →
    **"Hozir yuborish"** → 1 daqiqa ichida bugungi hisobot "(hozirgacha)" belgisi bilan keladi, jadvalda "✓ <vaqt>".
    23:00 da to'liq kunlik hisobot baribir yana keladi. Kompyuter kechasi o'chiq bo'lsa, ertasiga yoqilgach o'tkazib
    yuborilgan kunlar "⏰ Kechikib yuborildi" belgisi bilan keladi (oxirgi 7 kun).
35. **Internet uzilganda bot:** internetni 2–3 daqiqaga uzing → sozlamalarda "Oxirgi muammo: Internet yo'q yoki
    Telegram javob bermayapti" chiqadi, sayt ishlashda davom etadi. Internet qaytgach 2 daqiqa ichida bot yana
    tugmalarga javob beradi (xato yozuvi yo'qoladi). Qabul qiluvchi botni bloklagan bo'lsa, 2-blokdagi "Yuborish holati"
    ustunida qizil matn chiqadi — boshqalarga hisobot baribir boradi.
37. **Haridorni ulash:** o'z telefoningizdan (xodim **emas**, qabul qiluvchilar ro'yxatida yo'q Telegram hisob) botga
    `/start` → "📱 Telefon raqamni yuborish" → "Rahmat! So'rovingiz qabul qilindi…". Ulanmasdan "💰 Qarzim" yoki
    istalgan matn yozilsa — hech qanday raqam yoki ism chiqmaydi. 1 daqiqa ichida chap menyudagi "Telegram so'rovlar"
    yonida raqam paydo bo'ladi; sahifada karta, telefoningiz bazadagi haridorniki bilan mos bo'lsa "Mos keldi: …".
    "Ulash" → telefonga "Siz … sifatida ulandingiz" va 3 ta tugma keladi.
38. **💰 Qarzim:** botda "💰 Qarzim" → "Umumiy qarzingiz" saytdagi haridor sahifasidagi "Umumiy qarzi" ga **teng**;
    "Xaridlardan" + "Qo'shimcha qarz" yig'indisi umumiy qarzga teng; "qo'shilgan" − "to'langan" (+ "avvalgi qarz",
    bo'lsa) = "Qo'shimcha qarz". Qarzi 0 bo'lsa "✅ Qarzingiz yo'q. Rahmat!".
39. **🧾 Xaridlarim:** 5 tadan, eng yangisi tepada; raqam tugmasi bosilsa **o'sha** yuk xati PDF'i keladi; ▶️ — keyingi
    sahifa (xabarning o'zi almashadi).
40. **💵 To'lovlarim:** saytda shu haridorga to'lov qabul qiling (masalan 10 000) → botda "To'lov qabul qilindi:
    10 000 so'm (YX-… uchun). Qolgan qarzingiz: …" xabari keladi; "💵 To'lovlarim" ro'yxatida u tepada,
    pastda "Jami to'langan".
41. **Avtomatik yuk xati:** shu haridorga yangi sotuv yakunlang → 30 soniya ichida uning Telegram'iga yuk xati PDF'i
    keladi; chek sahifasidagi "Haridor" blokida "Yuk xati haridorning Telegramiga yuborildi · vaqt".
42. **Internet yo'q paytida sotuv:** internetni uzing, sotuv yakunlang → chekda "Yuk xati navbatda: internet kelganda
    yuboriladi"; internetni ulang → 2 daqiqa ichida PDF haridorga boradi va yozuv "yuborildi" ga o'zgaradi.
43. **Bloklash:** haridor botni bloklasin (Telegram'da "Stop and block"), so'ng unga sotuv qiling → haridor sahifasida
    sariq "Botni bloklagan" belgisi, chekdagi tugma kulrang ("Haridor botni bloklagan"); xodimlarga hech qanday xato
    chiqmaydi. Haridor botga qayta `/start` yozsa belgi o'zi yo'qoladi.
44. **Kunlik hisobot faqat xodimlarga:** 23:00 dagi (yoki "Hozir yuborish") hisobot ulangan haridorga **kelmaydi**.
    Xodim sifatida qo'shishga haridorning Telegram ID si kiritilsa "Bu Telegram hisob haridorga ulangan" xatosi chiqadi.
45. **Telefonda sotuv:** telefonda "Yangi sotuv" → 2 ta mahsulot qo'shing. Pastki panelda sariq **"Haridor
    tanlanmagan"** va **"Haridor va to'lov"** tugmasi ko'rinadi. Haridorni tanlamay **"Yakunlash"** bosing → panel
    pastdan ochiladi, haridor maydoni qizil, ostida "Sotuvni yakunlash uchun haridorni tanlang", tepada qizil xabar.
    Shu panelda haridorni tanlang, "To'lanayotgan summa" ga jamidan kam summa yozing → "Yakunlash" → tasdiqlash →
    chek sahifasi ochiladi; sotuvlar ro'yxatida haridor va to'langan summa to'g'ri. Xuddi shunday **sotib olish**:
    narxni bo'sh qoldirib "Saqlash" → qator ostida "Narxni kiriting" (sahifa yangilanmaydi); narx yozib saqlang →
    "Yetkazib beruvchi, to'lov" panelida summa → "Kirim qilish" → ombor qoldig'i oshadi.
46. **Haridor sahifasi — qarz kartasi:** xaridi, qo'lda qarzi va "Eski qarz" to'lovi bo'lgan haridorni oching.
    "Umumiy qarzi" kartasida katta raqam ostida "Xariddan …" va "Qo'shimcha qarzdan …" (bo'lsa "Avvalgi qarz …")
    qatorlari bor; ularning yig'indisi katta raqamga **teng** va botdagi "💰 Qarzim" bilan bir xil.
47. **Haridor sahifasi — ro'yxatlar:** 10 tadan ko'p to'lovi bo'lgan haridorda "To'lov va qarz tarixi" da faqat
    oxirgi 10 ta qator va ostida **"Ko'proq ko'rish (N)"**. Bosilsa "Haridor to'lovlari" ochiladi, filtrda shu haridor
    tanlangan, sahifada 20 tadan. "Qo'lda qo'shilgan qarzlar" va Telegram xabarlari ham shunday (Telegram uchun
    alohida sahifa "Telegram xabarlar — <ism>").
48. **Haridor sahifasidan qo'lda qarz:** "Qo'lda qarz" tugmasi → formada haridor ismi va hozirgi qarzi allaqachon
    turibdi → summa va izoh yozib saqlang → yana **shu haridor sahifasi** ochiladi, yangi qarz ro'yxat tepasida.
49. **Saytni ochish:** chap menyuda (administrator) **"Sayt"** → **"Saytni ochish"** (laptopda: http://sayt.localhost:8088,
    VPS'da: https://ekopenchi.uz) → sayt ochiladi: nomi, "Qo'ng'iroq qilish" tugmasi, "Bajarilgan ishlar", "Aloqa".
    Avval **"Sayt" → "Sayt sozlamalari"** da asosiy telefonni kiriting va "Saqlash" — sayt tugmalari shu raqamga.
    Sotuvchi bilan kirilganda menyuda "Sayt" **yo'q**, `/site/works/` ochilsa **403**.
50. **Ustaga ruxsat:** "Sozlamalar → Telegram" → ustaning Telegram ID si bilan qabul qiluvchi qo'shing va
    **"Saytga rasm joylay oladi"** ni belgilang (mavjud qabul qiluvchida jadvaldagi **"Saytga ruxsat"** tugmasi) →
    jadvalda **"Sayt"** belgisi chiqadi.
51. **Botdan bitta rasm:** usta botga bitta rasm yuboradi, izohi: `Oq deraza` (1-qator) va `Profil 70 mm` (2-qator) →
    bir necha soniyada bot javobi: "Saytga joylandi: Oq deraza / Rasmlar: 1 / Turi: Boshqa / <havola>" va tugmalar.
    "Deraza" bosilsa — "Turi: Deraza"; havola ochilsa — ish sahifasi, rasm va "Profil 70 mm" tavsifi.
    Ruxsati yo'q xodim rasm yuborsa: "Saytga rasm joylash uchun ruxsat yo'q…".
52. **Albom:** usta 3 ta rasmni bitta xabarda (albom) yuboradi → saytda **bitta** ish, 3 ta rasm; botdagi **bitta**
    javob "Rasmlar: 3" gacha o'zgaradi (har rasmga alohida javob kelmaydi). CRM'da "Sayt → Ishlar" da shu ish,
    "Rasmlar" ustunida 3.
53. **Yashirish:** bot javobidagi **"Yashirish"** → "Holati: yashirin"; saytdagi havola endi "Sahifa topilmadi" (404),
    ro'yxatda yo'q. **"Ko'rsatish"** → yana ko'rinadi. CRM'dagi "Yashirish / Ko'rsatish" ham xuddi shunday.
54. **O'chirish:** botda **"O'chirish"** → "…saytdan o'chirilsinmi?" → **"Ha, o'chirish"** → "Saytdan o'chirildi: …";
    CRM'da ish yo'q, `public_media/works/...` dagi 3 ta fayl ham o'chgan. Narx: CRM'da ishga narx yozing → saytda
    **ko'rinmaydi**; "Sayt sozlamalari" → "Ishlar narxini saytda ko'rsatish" yoqilsa → ko'rinadi.
55. **Kalkulyator materiallari:** "Sayt" → **"Kalkulyator"** → "Tayyorlik" da ✗ lar bor (yangi o'rnatishda hamma
    material o'chiq). "Materiallar" → **Rom profili** → "Narx manbai: CRM mahsuloti", qidiruvga profil nomini yozib
    tanlang, "Dona uzunligi" 6, **"Faol"** → "Saqlash"; ro'yxatda "Hozirgi narx" ustunida ombordagi sotish narxi
    (yo'q bo'lsa sariq "narx yo'q" — "Ombor" da shu mahsulotga sotish narxini qo'ying). Impost, Deraza tabaqasi
    profili, Eshik profili — xuddi shunday. Qolganlariga **"Qo'lda narx"** (Oyna — 1 m², furnitura — 1 dona narxi) va
    "Faol".
56. **Tayyorlik:** "Kalkulyator" sahifasida to'rttala qator ✓ va "Hammasi tayyor". ✗ bo'lsa, ostidagi havola —
    tuzatiladigan material. "Kalkulyator yoqilgan" ni ✗ bor paytda belgilab "Saqlash" bossangiz, qizil xatoda nima
    yetishmasligi ro'yxat bo'lib chiqadi va kalkulyator yoqilmaydi.
57. **Sinab ko'rish:** "Sinab ko'rish" → "Eshik" → "Eshik 1 tabaqali" → jadvalda har material: miqdor, barlar, birlik
    narxi, summa; pastda tannarx, ustama (30 %), jami va yaxlitlangan narx. O'z hisobingiz bilan solishtiring
    (masalan 90 × 200 eshikda rom 5.8 m → 1 bar).
58. **Yoqish:** "Kalkulyator yoqilgan" → "Saqlash" → yuqorida "Saytda yoqilgan"; saytning menyusida **"Narx
    hisoblash"**, bosh sahifada **"Narxini hisoblang"** tugmasi chiqdi.
59. **Saytda:** `/kalkulyator/` (laptopda http://sayt.localhost:8088/kalkulyator/) → "Eshik 1 tabaqali" → eni 90,
    bo'yi 190 → narx chiqadi. Chizmadagi eshikni bosing → "Tik bo'lish" → chap qismga "Eshik (chap oshiq)", o'ng
    qismga "Eshik (o'ng oshiq)" → chizmada 2 ta tutqich, narx o'zgardi va "Sinab ko'rish" dagi narx bilan bir xil.
    Eni 20 yozilsa — qizil xato, narx so'ralmaydi.
60. **Havola va telefon:** "Havolani nusxalash" → havolani telefonda oching → o'sha chizma. Telefonda pastdagi narx
    qatori, "Qo'ng'iroq qilish" tugmasi ishlaydi. Kalkulyatorni o'chirsangiz, `/kalkulyator/` — "Sahifa topilmadi".
61. **Arizalar kimga boradi:** "Sozlamalar" → "Telegram" → qabul qiluvchilar ro'yxatida usta yonida **"Arizalar"**
    belgisi bor (migratsiya o'zi yoqqan). O'zingizni ham belgilang: o'z qatoringizda **"Arizalar yuborilsin"**
    (yangi qo'shishda — "Saytdan arizalar keladi" belgisi). Ikkalangiz ham botga avval /start yozgan bo'lishi kerak.
62. **Sinov ariza (kalkulyatordan):** o'z telefoningizda saytda `/kalkulyator/` → "Eshik 2 tabaqali", 140 × 200,
    soni 2 → **"Menga qo'ng'iroq qiling"** → oynada model, "140 × 200 sm · 2 dona", narx va kichik chizma → ism va
    **o'z raqamingiz** → "Yuborish" → "Rahmat! Arizangiz qabul qilindi…". (Juda tez yuborsangiz — "Iltimos, formani
    to'ldirib, qaytadan yuboring." — bir necha soniyadan keyin qayta bosing.)
63. **Botda rasm:** bir daqiqa ichida usta va sizga **chizma rasmi** keladi, izohida ism, telefon, model, o'lcham,
    taxminiy narx (saytdagi bilan bir xil), "Manba: Kalkulyator", "Holati: Yangi" va CRM havolasi; ostida
    **[Bog'landim] [Bekor]**. Telefonni bossangiz qo'ng'iroq qiladi.
64. **"Bog'landim":** botda bosing → "Belgilandi: Bog'lanildi", xabar "Holati: Bog'lanildi — <ismingiz>, <vaqt>" ga
    o'zgaradi, tugmalar **[Kelishildi] [Bekor]**; boshqa qabul qiluvchining xabari ham bir daqiqa ichida o'zgaradi.
    "Bekor" — avval "bekor qilinsinmi?" deb so'raydi.
65. **CRM'da:** "Sayt" → **"Arizalar"** (yonida yangi arizalar soni) → ariza "Bog'lanildi"; ochsangiz — chizma, narx,
    "Sinab ko'rish'da ochish" (o'sha chizma), "Botga yuborilishi" jadvalida ikkala qator "Yuborildi". **"Haridor
    qilish"** → forma ism va telefon bilan to'lgan → "Saqlash" → ariza sahifasida haridor nomi.
66. **Bosh sahifa va ish sahifasi:** saytdagi "Aloqa" bo'limidagi forma va biror ish sahifasidagi "Shunga o'xshash ish
    kerak" formasidan ham bittadan sinov ariza → botda **rasmsiz** xabar ("Manba: Aloqa" / "Manba: Ish: …").
    Sinovdan keyin sinov arizalarni CRM'da **"O'chirish"** bilan o'chiring. Formani yashirish kerak bo'lsa —
    "Sayt sozlamalari" → "Saytda ariza formasi" ni o'chiring.
67. **Bosh sahifa matni:** "Sayt" → "Sayt sozlamalari" → **"Bosh sahifa"** kartasi: "Tajriba, yil" (masalan 12),
    "Bajarilgan ob'ektlar" (masalan 800), "Kafolat, yil" (masalan 5), "Bepul o'lchov" belgilangan, "Savol-javoblar" ga
    har qatorga bitta: `O'lchov pullikmi? | Yo'q, Andijon shahri bo'ylab bepul.` → "Saqlash". Qatorda "|" yoki savol /
    javob bo'lmasa — "2-qatorda savol yoki javob bo'sh…" xatosi chiqadi va hech narsa saqlanmaydi. "Bosh rasm" bo'sh
    qolsa — eng so'nggi ish rasmi olinadi; ro'yxatdan boshqa ishni tanlash mumkin (faqat saytda ko'rinadigan ishlar).
68. **Saytda bosh sahifa:** `https://ekopenchi.uz/` (laptopda http://sayt.localhost:8088/) → tepada sarlavha (oxirgi
    so'zi to'q sariq), "Narxini hisoblang" / "Qo'ng'iroq qilish", "Bepul o'lchov · Kafolat 5 yil · 12 yillik tajriba",
    o'ngda ish rasmi; ostida raqamlar ("800+", "12 yil", "5 yil", "Bepul") — sahifa pastga tushganda sanab chiqadi.
    Keyin "Bajarilgan ishlar", **"Deraza qanday yasaladi"** (pastga aylantirganda deraza bosqichma-bosqich yig'iladi:
    profil → armatura → impost → oyna → furnitura), "Qanday ishlaymiz", kalkulyator, "Xizmatlar", **"Ko'p beriladigan
    savollar"** (67-qadamdagi savollar; bosilsa javob ochiladi), "Biz haqimizda" va to'q rangli "Aloqa" bloki forma bilan.
    "Tajriba" va boshqa raqamlar bo'sh bo'lsa, raqamlar bloki umuman chiqmaydi; savol-javob bo'sh bo'lsa — savollar bloki.
69. **Qorong'i rejim:** sahifa pastidagi uchta tugma (doira / quyosh / oy) — "Avtomatik" (telefon sozlamasiga qarab),
    "Yorug'", "Qorong'i". Tanlov shu brauzerda eslab qolinadi; sahifalar orasida o'tganda saqlanadi. Qorong'ida ham
    matnlar o'qiladi, kalkulyatorda narx chiqadi.
70. **Telefonda:** pastda **"Qo'ng'iroq" / "Narx" / "Telegram"** tugmalari; pastga aylantirsangiz yashirinadi, tepaga
    aylantirsangiz qaytadi, formaga yozayotganda klaviaturani to'smaydi. Yuqoridagi ☰ menyu butun ekranni ochadi.
    Planshet va kompyuterda pastki panel yo'q — qo'ng'iroq tugmasi (telefon raqami bilan) tepadagi panelda.
71. **Logo va belgi:** brauzer yorlig'ida va telefonning "Bosh ekranga qo'shish" ida — yangi "Ekopenchi" belgisi
    (to'q ko'k ramka, to'q sariq burchak); CRM ning belgisi va ko'rinishi o'zgarmagan.
72. Sinov buyurtmasi va qaytarish hujjati kerak bo'lmasa, admin paneldan (`/admin/`) o'chiriladi.
    **Diqqat:** "Sotilgan" / "Qaytarildi" / "Sotib olindi" bo'lgan hujjatlar admin panelda **o'chirilmaydi** (o'chirish
    tugmasi ishlamaydi) — ular ombor va qarzni allaqachon o'zgartirgan. Sinov uchun hujjatni yakunlashdan oldin
    o'chiring yoki qaytarish hujjati bilan bekor qiling.

## 12. Muammo bo'lsa — orqaga qaytish

Serverni to'xtatamiz (2-qadamdagi usul bilan), so'ng bazani zaxiradan tiklaymiz:

```bash
dropdb -h localhost -U <DB_USER> <DB_NAME>
createdb -h localhost -U <DB_USER> <DB_NAME>
pg_restore -h localhost -U <DB_USER> -d <DB_NAME> ~/ekopen_backup_<SANA>.dump
```

Baza Docker'da bo'lsa:

```bash
docker exec <db_container> dropdb -U <DB_USER> <DB_NAME>
docker exec <db_container> createdb -U <DB_USER> <DB_NAME>
docker exec -i <db_container> pg_restore -U <DB_USER> -d <DB_NAME> < ~/ekopen_backup_<SANA>.dump
```

Eski kodni arxivdan qaytaramiz (arxiv to'liq yo'l bilan olingan, shuning uchun `/` ga ochiladi):

```bash
mv <LOYIHA_PAPKASI> <LOYIHA_PAPKASI>_yangi_xato
tar xzf ~/ekopen_code_backup_<SANA>.tar.gz -C /
```

Serverni avvalgi usulda ishga tushiramiz va developerga xabar beramiz.

## 13. Eslatma — foydalanuvchi uchun nima o'zgardi

- **Login endi hamma sahifada majburiy.** Login qilmagan odam hech bir sahifani (ro'yxatlar, hisobotlar, swagger) ocha olmaydi.
- **Yakunlangan buyurtma faqat o'qish uchun.** "Sotilgan" bo'lgan buyurtmani tahrirlab bo'lmaydi — ombor va qarz buzilmasligi uchun.
  Xatoni tuzatish uchun **qaytarish hujjati** ishlatiladi. Xuddi shu qoida yakunlangan xarid va yakunlangan qaytarish hujjatlariga ham tegishli.
- **Omborda yetarli mahsulot bo'lmasa** buyurtma yakunlanmaydi — xato sahifasi o'rniga qizil ogohlantirish chiqadi, buyurtma "Kutilmoqda" holatida qoladi.
- **Qaytarishda tekshiruv bor:** sotilganidan ko'p miqdorni yoki buyurtmada bo'lmagan mahsulotni qaytarib bo'lmaydi.
- **`password_2` qiymatlari** `core.0006` migratsiyasi tomonidan hash'landi (ochiq matn bazada qolmaydi). Bu faqat mobil ilovadagi qulf paroliga tegishli, web login paroli o'zgarmadi.
- **Hisobotlar** endi har ochilganda yangi ma'lumotni ko'rsatadi (ilgari server qayta yoqilmaguncha eski oy/yil ma'lumoti qolib ketardi).
- **Qo'lda qarz (yangi).** "To'lovlar → Qo'lda qarz" bo'limida haridorga buyurtmasiz qarz yoziladi: haridor, summa,
  **sana (majburiy)** va **izoh (majburiy)** — masalan boshqa do'kondan nasiyaga olingan zaryadlovchi. Saqlangan zahoti
  haridorning jami qarzi shu summaga oshadi. Bunday qarz oddiy to'lov formasida **"Eski / qo'lda qo'shilgan qarz"**
  belgisi bilan to'lanadi (alohida to'lov turi yo'q). Qatorni **tahrirlab bo'lmaydi** — faqat o'chirish mumkin.
  O'chirilganda uning summasi haridorning jami qarzidan **har doim** ayiriladi (rad etilmaydi); haridor bu qarzning bir
  qismini allaqachon to'lagan bo'lsa, balans manfiy (ortiqcha to'lov) bo'lib qoladi va sariq ogohlantirish chiqadi.
  Xato yozilgan qarz shunday tuzatiladi: qator o'chiriladi va to'g'risi qaytadan qo'shiladi. Admin panelda bu jadval
  faqat o'qish uchun. Haridor sahifasida oxirgi 10 ta qo'lda qarz ko'rinadi; ko'p bo'lsa "Ko'proq ko'rish" shu
  haridor bo'yicha filtrlangan to'liq ro'yxatni ochadi.
- **Telegram bot tokeni (yangi).** Token endi `.env.dev` da emas, bazada saqlanadi va faqat administrator (superuser)
  uchun ochiq bo'lgan **Sozlamalar → Telegram** sahifasidan almashtiriladi. Sahifa tokenni hech qachon to'liq
  ko'rsatmaydi (faqat oxirgi 4 belgisi). "Tekshirish" tugmasi Telegram'ga so'rov yuborib bot nomini ko'rsatadi.
  Maydonni bo'sh qoldirib "Saqlash" bosilsa token o'zgarmaydi.
- **Yuk xatini Telegramga yuborish.** Sotuv yakunlangach buyurtma sahifasida (va sotuvlar ro'yxatida)
  "Yuk xatini olish" yonida **"Telegramga yuborish"** tugmasi bor. **Haridorlar uchun bot yangilanishidan beri** u yuk
  xati PDF'ini **sotuv haridorining o'ziga** yuboradi (xodimlarga emas; xodim istalgan yuk xatini botdagi
  "👥 Haridorlar → haridor → 📄" orqali o'zi oladi). Haridor botga ulangan bo'lsa yuk xati sotuv yakunlanganda
  **o'zi ham** boradi; internet bo'lmasa navbatda turadi va keyin yuboriladi. Tugma token kiritilgan va haridor botga
  ulangan (bloklamagan) bo'lganda ishlaydi; aks holda kulrang turadi va sababi ustiga borilganda ko'rinadi. Internet
  yo'q paytda bosilsa yuk xati navbatga qo'yiladi va internet kelganda yuboriladi.
- **Haridorlar uchun Telegram bot (yangi).** Botga ulangan haridor faqat **o'z** ma'lumotini ko'radi: "💰 Qarzim"
  (umumiy qarz nimadan iboratligi: xaridlardan va qo'shimcha qarzdan, qo'shilgan va to'langan), "🧾 Xaridlarim"
  (yuk xati PDF'lari bilan), "💵 To'lovlarim". To'lov, qaytarish va qo'shimcha qarz yozilganda unga qisqa xabar boradi
  (har birini **Sozlamalar → Telegram → "5. Haridorlarga xabarlar"** da o'chirish mumkin). Ulanmagan
  odam botda hech narsa ko'rmaydi. 23:00 hisobot faqat xodimlarga.
- **Oylik sotuvlar grafigi tuzatildi.** "Hisobotlar → Sotuvlar" sahifasida oylik grafik va kategoriya grafiklari
  endi ko'rinadi (sahifa noto'g'ri manzilga murojaat qilar edi).
- **Mobil ilova API'si yopildi.** Mobil ilova ishlatilmagani va uning qarz hisobi web'dagi "Eski qarz" to'lovlarini
  buzishi mumkinligi sababli `/api/mobile/...` manzillari o'chirilgan (404). Jadvallar va kod joyida; kerak bo'lsa
  developer `.env.dev` ga `MOBILE_API_ENABLED=True` qo'shib qayta yoqadi.
- **Qo'lda qarz endi tahrirlanmaydi.** Faqat o'chirish mumkin; o'chirilganda summasi jami qarzdan har doim ayiriladi.
  Xato yozilgan bo'lsa — o'chirib, to'g'risini qaytadan qo'shing (yuqoridagi "Qo'lda qarz" bandiga qarang).

**Mantiq qoidalari (R1–R6) — oddiy so'z bilan:**

- **Narx hujjatda qotib qoladi (R1).** Buyurtma qatori qaysi narxda sotilgan bo'lsa, o'sha narx hujjatda saqlanadi.
  Keyin ombordagi narx o'zgarsa, eski buyurtmalar, yuk xatlari va hisobotlar **o'zgarmaydi**. Qaytarishda pul
  hozirgi narx bo'yicha emas, **sotilgan narx** bo'yicha qaytariladi. Yangi qo'shilgan qator esa hozirgi narxni oladi.
- **Kasr miqdor (R2).** 2.5 metr / 0.75 dona sotish, sotib olish va qaytarish mumkin — ombor aynan shu miqdorga
  o'zgaradi, hech narsa yaxlitlanmaydi. Ombor qoldig'i manfiy bo'la olmaydi (baza o'zi ham bunga yo'l qo'ymaydi).
- **Qarz chegarasi kattalashdi (R3).** Bitta mijoz qarzi 100 million so'mdan oshsa ham saqlanadi
  (chegara — 9 999 999 999 999.99 so'm).
- **Avtomatik to'lov yozuvlari faqat o'qish uchun (R4).** Buyurtma yakunlanganda, qaytarishda, xarid yakunlanganda
  dastur o'zi yozgan qatorlarni tahrirlab bo'lmaydi. Qo'lda kiritilgan to'lovni tahrirlash mumkin, lekin **faqat summasini** —
  mijoz, buyurtma/xarid va "Eski qarz" belgisini o'zgartirib bo'lmaydi. Xato bo'lsa: qaytarish hujjati yoki yangi to'lov.
- **Tashkilot qarzi har bir xarid bo'yicha alohida (R5).** Har bir xaridning o'z qarz qatori bor. Tashkilotga to'lov
  qilishda xaridni tanlash **majburiy**; to'lov va xarid qaytarish faqat **o'sha xaridning** qarzini kamaytiradi.
  Bosh sahifadagi "tashkilot qarzi" — hamma xaridlar qarzining yig'indisi.
- **Bitta hujjatda bir mahsulot bir marta (R6).** Bitta buyurtmada (va bitta qaytarishda) bir xil mahsulotni ikki
  qatorga yozib bo'lmaydi: ro'yxatda u kulrang bo'lib turadi, baribir tanlansa qator ostida qizil
  "Bu mahsulot allaqachon tanlangan" yozuvi chiqadi va saqlash tugmasi ishlamaydi. Miqdorni ko'paytirish kerak bo'lsa —
  mavjud qatordagi miqdorni o'zgartiring.

**Qolgan xatolar tuzatilgandan keyingi qoidalar (BUG-1 … BUG-10) — oddiy so'z bilan:**

- **Haridor to'lovi qoidalari.** To'lov formasida: summa 0 dan katta bo'lishi kerak; yoki buyurtma tanlanadi, yoki
  "Eski qarz" belgilanadi (ikkalasi birga emas, ikkalasisiz ham emas); buyurtma tanlangan haridorniki bo'lishi va
  **"Sotilgan"** holatida bo'lishi kerak (kutilayotgan buyurtma ro'yxatda chiqmaydi); summa buyurtmaning qoldiq
  qarzidan ("Eski qarz" da — haridorning jami qarzidan) oshmasligi kerak. Har bir holatda qizil xabar chiqadi va
  to'lov saqlanmaydi. To'lovni tahrirlashda ham shu chegara amal qiladi (eski summa hisobga olinadi).
- **Ortiqcha to'lov qabul qilinmaydi.** Buyurtmada "To'langan summa" buyurtma summasidan, xaridda esa xarid
  summasidan oshsa hujjat saqlanmaydi va "To'langan summa … oshmasligi kerak" xabari chiqadi.
- **Sotib bo'lingan mahsulot qaytariladi.** Qaytarish formasida buyurtma raqami bo'yicha ro'yxat ombordagi qoldiqqa
  qaramaydi — omborda 0 qolgan mahsulot ham ro'yxatda bo'ladi; mavjud bo'lmagan buyurtma raqamida ro'yxat bo'sh.
- **Xarid qaytarishda qaytariladigan pul yig'iladi.** To'liq to'langan xariddan ikki marta qaytarilsa "tashkilotdan
  olinadigan" summa ikkalasining yig'indisi bo'ladi (ilgari ikkinchisi birinchisini o'chirib yuborardi).
- **Yakunlangan hujjatlar admin panelda o'chirilmaydi.** "Sotilgan" buyurtma, "Qaytarildi" qaytarish, "Sotib olindi"
  xarid va yakunlangan xarid qaytarish `/admin/` da o'chirilmaydi (bittalab ham, belgilab ham). Ombor qoldig'i
  tarixi (`Product residuals`) admin panelda faqat o'qish uchun.
- **Yuk xati PDF faqat login bilan ochiladi.** `/media/...` manzillari endi login talab qiladi.
- **Manzil va port erkin.** Sayt istalgan manzil/portda to'liq ishlaydi; `DEBUG=False` da dizayn va PDF'lar ishlaydi.

## 14. VPS'ga ko'chish (internet orqali ishlash)

> **Laptopdan VPS'ga ko'chmoqchi bo'lsangiz** — bu qo'llanma emas, **`docs/VPS_DEPLOY.md`** ga qarang. Qisqasi:
> serverda `sudo ./deploy/deploy.sh --check`, keyin `sudo ./deploy/deploy.sh`. Ko'chishdan oldin laptopda
> **albatta** botni to'xtating (`docker compose stop bot`) — bitta Telegram token faqat bitta joyda ishlaydi.
> Ko'chgandan keyin laptopda `docker compose down` va `sudo systemctl disable --now docker` (VPS_DEPLOY.md, 9-bo'lim).
> Laptopdagi ish tartibi (bu qo'llanma, `docker-compose.yml`, `.env.dev`) o'zgarmadi.
