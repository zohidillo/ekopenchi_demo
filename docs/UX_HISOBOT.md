# UX qayta dizayn hisoboti (Tailwind + DaisyUI, to'liq oflayn)

Branch: **`feature/ux-redesign`** · Sana: 2026-09-23 · Asos: `main` (965e697)

Maqsad: kassir/operator saytni o'rganmasdan ishlatsin. Sotish, sotib olish, to'lov, qo'lda qarz va omborxona kamroq bosish bilan bajarilsin. Sidebar, tugmalar va statistikalar tushunarli bo'lsin. **Backend'ga tegilmadi** (`src/` da 0 qator o'zgarish, yangi migratsiya yo'q). Hamma narsa **internetsiz ishlaydi**: CDN, Google Fonts yoki tashqi URL yo'q.

---

## 1. Nimalar ishlatildi

| Vosita | Versiya | Qayerda |
|---|---|---|
| Tailwind CSS (standalone CLI, Node kerak emas) | 4.3.3 | `frontend/app.css` → `static/css/app.css` (`scripts/build_css.sh`) |
| DaisyUI (standalone plugin) | 5.7.43 | Faqat ishlatilgan komponentlar yoqilgan. Yangi qo'shilganlari: `kbd`, `loading`, `toast`, `tab`, `skeleton` |
| DaisyUI semantic tokenlar | — | `primary`, `base-100/200/300`, `base-content`, `success/warning/error`. Bitta `ekopen` mavzusi |
| bootstrap-icons (subset) | 1.13.1 | 27 → **66 ta ikonka**, shrift 6 KB (`scripts/build_icons.py` endi `static/js/` ni ham o'qiydi) |
| Chart.js (lokal) | 4.5.1 | Bosh sahifa va hisobot grafiklari |
| jQuery (lokal) | 3.7.1 | Eski sahifa JS'i. Yangi JS jQuery'siz yozildi |
| Yangi umumiy JS | — | `static/js/app.js` (7 KB gzip), `static/js/doc-lines.js` (5 KB gzip) |

**Dizayn qarorlari:** neytral kulrang-ko'k fon va bitta aksent rang (`primary`). Og'ir soyalar o'rniga ingichka chegaralar ishlatildi, burchak radiusi hamma joyda bir xil. 15px shrift, 1366×768 noutbukda 14px. Jadval qatori 32px. Pul summalari o'ngga tekislangan, `tabular-nums` bilan, minglik ajratgich va "so'm" qo'shimchasi bilan. Holatlar rang + ikonka + so'z bilan ko'rsatiladi (faqat rang emas). Badge matni WCAG AA kontrastiga moslab to'qlashtirildi.

---

## 2. Promtdagi kalit so'zlar: nima qo'llandi

| Kalit so'z | Holat | Qayerda |
|---|---|---|
| operator-first, reduce time-to-task, single-screen task completion | ✅ | Sotuv bitta ekranda va bitta bosqichda yakunlanadi (§4.1) |
| keyboard-first workflow, keyboard shortcuts | ✅ | `F2` yangi sotuv, `F4` sotib olish, `F8` to'lov, `Ctrl+K` qidiruv, `/` ro'yxatda qidirish, `Enter` keyingi qator, `Ctrl+Del` qatorni o'chirish |
| command palette (Ctrl+K), recently used | ✅ | Hamma bo'lim va amallar, **haridorlarni ism yoki telefon bo'yicha qidirish** (qarzi bilan), so'nggi ochilgan 4 sahifa |
| grouped sidebar, collapsible sections, icon-only rail, active state | ✅ | Guruhlar: Savdo / Ombor va xarid / Moliya / Hisobotlar / Ma'lumotnoma (yig'iladi). Sidebar ikonkalarga yig'iladi va bu eslab qolinadi. Faol band aksent rangda |
| global primary action button | ✅ | Yuqori panelda doim "Yangi sotuv (F2)", yonida "Sotib olish" va "To'lov" |
| breadcrumb, information hierarchy, progressive disclosure | ✅ | Hujjat sahifalarida breadcrumb. "Qarz muddati" maydoni faqat qarz qolsa chiqadi. Ma'lumotnoma yopiq turadi |
| compact density, 8px scale, 32px rows, max-w-screen-2xl, no unnecessary whitespace | ✅ | `.page`, `.panel`, `.table-data` klasslari |
| sticky table header, sticky action bar, above-the-fold totals | ✅ | Jadval sarlavhasi yopishib turadi. Sotuv/xarid xulosasi va asosiy tugma `sticky` |
| data table, zebra/hover, numbers right-aligned, tabular-nums | ✅ | Barcha ro'yxatlar |
| inline filters, empty state, skeleton loading | ✅ | Tezkor filtr tugmalari (Qoralama / Sotilgan / Qarzga / Muddati o'tgan). Har ro'yxatda "bo'sh" holati. Grafiklarda skeleton va xato holati |
| row actions, truncate with tooltip | ✅ | Qator amallari (PDF, Telegram, Davom ettirish, To'lov, Sotuv). Uzun ismlar qisqartirilib, to'liq ismi `title` da |
| pagination (filtrlar saqlanadi) | ✅ | Oldin sahifalashda filtr yo'qolardi. Endi Django 5.1 `{% querystring %}` bilan saqlanadi, "1–15 / 141 ta" ko'rinadi |
| inline validation, error under field, autofocus first field, tab order | ✅ | Qator xatolari (qoldiqdan ko'p, mahsulot tanlanmagan, miqdor yo'q) maydon ostida chiqadi. Forma xatosi maydon ostida qizil chegara bilan ko'rinadi, birinchi xatoli maydonga fokus beriladi |
| type-ahead search / combobox, searchable select, async loading, debounced search | ✅ | `Ekopen.combo`: mahsulot (barcha kategoriyalar bo'yicha) va haridor (server, 250ms debounce) |
| live computed totals, running total, change/debt calculator | ✅ | Qator summasi, jami, "shu sotuvdan qarz", "haridorning oldingi qarzi", "keyin umumiy qarzi" jonli hisoblanadi |
| primary action always visible, destructive action confirmation | ✅ | Sotuv/xaridni yakunlash, qaytarish, qarzni o'chirish, chiqish — DaisyUI tasdiqlash oynasida (`window.confirm` yo'q) |
| unsaved changes warning | ✅ | `data-dirty-guard`: saqlanmagan formadan chiqilsa ogohlantiradi |
| loading state on the button, double submit block | ✅ | Har POST formada bosilgan tugmada spinner chiqadi, ikki marta yuborib bo'lmaydi |
| toast notification, inline success feedback | ✅ | Django xabarlari va barcha `alert()` lar toast bo'ldi (muvaffaqiyat 5s, xato 12s) |
| disabled state with reason in tooltip, offline-aware UI | ✅ | Telegram tugmasi o'chiq bo'lsa sababi `title` da. Yuqori panelda "Internet yo'q" belgisi chiqadi (CRM ishlayveradi, faqat Telegram ishlamaydi) |
| one-step checkout, quick add line item, product search across categories | ✅ | §4.1 |
| barcode-ready input | ⚠️ qisman | Qidiruv maydoni skaner uchun tayyor (tez yozish + Enter birinchi mosini tanlaydi). Mahsulotda shtrix-kod maydoni yo'q, uni qo'shish backend ishi |
| success screen with next actions, print/share | ✅ qisman | Yakunlangan sotuv sahifasida: Yuk xati (PDF), Telegram, To'lov qabul qilish, Qaytarish (raqami avtomatik to'ldiriladi), Yangi sotuv. Lekin yakunlagandan keyin backend ro'yxatga yo'naltiradi (§6) |
| focus-visible ring, 44px touch target | ✅ | Klaviatura fokusida aniq halqa bor. Bosh sahifadagi tezkor tugmalar 48px |
| responsive down to 1366×768, no layout shift | ✅ | Hamma skrinshot 1366×768 da olindi. Telefon (390px) ham tekshirildi. Sidebar holati CSS'dan oldin o'rnatiladi, shuning uchun sakrash yo'q |
| works without JavaScript for critical reads | ✅ | Ro'yxat, hisobot jadvallari va hujjat ko'rinishi serverda chiziladi. Sotuv/xarid formasini to'ldirish esa JS talab qiladi (oldin ham shunday edi) |
| bulk actions, sortable columns, infinite scroll | ❌ qilinmadi | Server tomonda sahifalash bor. Faqat joriy 15 qatorni saralash foydalanuvchini chalg'itardi, ommaviy amallar uchun esa backend endpoint yo'q |
| optimistic UI | ❌ | Pul hujjatlarida ataylab ishlatilmadi: har amal server javobini kutadi |

---

## 3. Umumiy qobiq (hamma sahifada)

- **`templates/home.html`**: yuqori panel oq rangda. Unda sidebarni yig'ish tugmasi, `Ctrl K` qidiruv maydoni, "Internet yo'q" belgisi va "To'lov F8 / Sotib olish F4 / **Yangi sotuv F2**" tugmalari bor.
- **`templates/widgets/sidebar.html`**: vazifa bo'yicha guruhlangan.
  - **Savdo:** Yangi sotuv, Sotuvlar, Sotuvni qaytarish, Haridorlar.
  - **Ombor va xarid:** Omborxona, Sotib olishlar (+), Xaridni qaytarish.
  - **Moliya:** Haridor to'lovlari (+), Qo'lda qarz, Tashkilot to'lovlari.
  - **Hisobotlar.**
  - **Ma'lumotnoma** (yig'iladi): Mahsulotlar, Kategoriyalar, O'lchov birliklari.
  - Pastda: Sozlamalar va Chiqish (tasdiq bilan, foydalanuvchi nomi ko'rinadi).
  - "+" belgisi yaratish formasini bir bosishda ochadi.
- **`templates/widgets/command_palette.html`**: Ctrl+K oynasi va umumiy tasdiqlash oynasi.
- **`templates/widgets/messages.html`**: Django xabarlari endi toast bo'lib chiqadi va o'zi yo'qoladi.
- **`templates/widgets/pagination.html`**: filtrlar saqlanadi, yozuvlar soni ko'rinadi.
- **`templates/widgets/payment_status_badge.html`, `doc_status_badge.html`**: bir xil holat belgilari (ikonka + so'z).
- **`templates/widgets/order_actions_js.html`**: yuk xati va Telegram JS'i. Oldin ro'yxatda va formada nusxa bo'lib turgan edi, endi bitta joyda. `alert()` o'rniga toast ishlatiladi.

---

## 4. Sahifalar

### 4.1. Sotish (`order/form.html`, `order/list.html`)
- **Bitta ekran, bitta bosqich.** Chapda mahsulotlar jadvali, o'ngda yopishib turadigan xulosa: haridor, to'lov usuli (Naqd / Karta), jami summa, to'lanayotgan summa + "To'liq" tugmasi, qarz hisoblagichi, "**Sotuvni yakunlash**" (tasdiq oynasida summa va qarz ko'rsatiladi) va "Qoralama sifatida saqlash".
  - Oldin: yaratish → "Hisoblash" → yangi sahifa → holatni tanlash → yana saqlash, ya'ni 2 sahifa va 2 marta yuborish.
  - Backend buni allaqachon qo'llab-quvvatlaydi: `create_order` `status=completed` bo'lsa `complete_order` ni chaqiradi.
- **Mahsulot qidiruvi barcha kategoriyalar bo'yicha.** Oldin avval kategoriya, keyin mahsulot tanlanardi. Endi bitta maydonga nomni yozish kifoya. Ro'yxatda qoldiq va narx ko'rinadi. Tugmalar: ↑/↓ + Enter tanlaydi, miqdorda Enter keyingi qatorni qo'shadi.
- **Takroriy mahsulot:** ro'yxatda "2-qatorda bor" deb chiqadi. Tanlansa, o'sha qatorning miqdoriga o'tiladi va ogohlantirish toast'i chiqadi.
- **Qoldiqdan ko'p miqdor** darhol qizil bo'ladi va "Omborda faqat N bor" yozuvi chiqadi. Forma yuborilmaydi.
- **Haridor qidiruvi** ism, familiya yoki telefon bo'yicha, qarzi bilan ko'rsatiladi. API faqat bitta ustunda qidirgani uchun "Ali Vali" kabi to'liq ism oldin topilmas edi. Endi server eng uzun so'z bilan so'raladi, qolgan so'zlar brauzerda filtrlanadi (`Ekopen.searchCustomers`).
- **Yakunlangan sotuv** chek ko'rinishida chiqadi: mahsulotlar, hisob-kitob, haridor va keyingi amallar.
- **Sotuvlar ro'yxati:** yuk xati raqami bo'yicha qidiruv (`/`), tezkor filtrlar, qo'shimcha filtr oynasi va holat belgilari. Qoralamalarda qarz "—" bo'lib turadi va "Davom ettirish" havolasi bor. PDF va Telegram qator amallarida.
- Ishlamaydigan "Export" tugmalari olib tashlandi.
- Tuzatilgan eski xato: jami summa `/ 4` ga bo'linib hisoblanardi (har qatorda 4 ta `[data-index]` elementi bor edi).

### 4.2. Sotib olish, xaridni qaytarish, omborxona (A agent)
- **Sotib olish** ham `doc-lines.js` da: mahsulot qidiruvi, Enter bilan miqdor → narx → keyingi qator, jonli jami summa.
  - Kutilayotgan hujjatda: to'langan summa + "To'liq", ortiqcha to'lovni bloklash, "**Omborga kirim qilish**" (tasdiq bilan) va "Saqlash".
  - Yakunlangan hujjat faqat o'qish uchun ochiladi.
- **Xaridni qaytarish:** partiya tanlanganda mahsulotlari o'zi yuklanadi, partiyadagi miqdordan oshsa xato chiqadi. Yakunlangani uchun yangi `purchase_return/summary.html` qo'shildi.
- **Omborxona:** qidiruv, kategoriya, tezkor filtrlar (Barchasi / Kam qolgan ≤5 / Tugagan). Qoldiq belgilari: "kam", "tugagan".
  - **Sotish narxi jadvalning o'zida o'zgaradi:** bosing, keyin Enter saqlaydi, Esc bekor qiladi. Saqlash paytida spinner, keyin toast chiqadi.

### 4.3. Sotuvni qaytarish va to'lovlar (B agent)
- **Qaytarish:**
  - Yakunlangan sotuvdagi "Qaytarish" tugmasi `?waybill=YX-…` bilan ochiladi, raqam to'ldiriladi va buyurtma mahsulotlari (sotilgan miqdor va narx bilan) o'zi chiqadi. Operator faqat qaytariladigan miqdorni yozadi.
  - Haridorga qaytadigan pul jonli hisoblanadi. Yakunlashda tasdiq so'raladi.
- **To'lov qabul qilish (F8):** 3 qadam — 1) haridor qidiruvi, 2) qaysi qarz uchun (to'lanmagan buyurtmalar kartochka ko'rinishida, yoki "Eski / qo'lda qo'shilgan qarz"), 3) summa + "To'liq". "To'lovdan keyin qoladi" jonli hisoblanadi.
- **Tashkilot to'lovlari:** qarzi bor xaridlar ro'yxati, "To'liq" tugmasi, qolgan qarz jonli ko'rinadi.
- **Qo'lda qarz:** haridor qidiruvi, xatolar maydon ostida. O'chirishda tasdiq oynasi chiqadi va unda haridor va summa ko'rsatiladi. Ro'yxat oxirida filtrlangan jami summa bor.

### 4.4. Haridorlar, mahsulotlar, hisobotlar, sozlamalar, login (C agent)
- **Haridorlar ro'yxati:** qidiruv, "qarzdor" belgisi, har qatorda To'lov / Sotuv / Ko'rish / Tahrirlash. So'rovlar soni avvalgidek 4 ta.
- **Haridor sahifasi:** KPI plitkalari (qarz, buyurtmalar, to'lovlar), tarix jadvallari va tezkor tugmalar.
- **Mahsulot, kategoriya, o'lchov:** ixcham jadvallar. `widgets/form.html` endi umumiy forma: majburiy maydonlar `*` bilan belgilangan, xatolar maydon ostida, "Bekor qilish / Saqlash" tugmalari bor.
- **Savdo hisoboti:**
  - Yil, chorak va oy uchun KPI.
  - Oylik ustunli grafik: "Dataset 1/2" o'rniga "Harajat / Tushum", oy nomlari o'zbekcha.
  - 4 ta pie grafik o'rniga bitta gorizontal grafik, "Summa / Miqdor" tugmasi bilan.
  - Skeleton va xato holati, chop etish tugmasi.
- **Haridor hisoboti:** top-10 grafik. Qarzdorlar jadvali ulush chizig'i va "To'lov" havolasi bilan.
- **Telegram sozlamalari:** ikki panel (token, qabul qiluvchilar). O'chirishda tasdiq oynasi, internet holati belgisi.
- **Login:** neytral karta, o'zbekcha yozuvlar, avtomatik fokus, yuborishda spinner.

### 4.5. Bosh sahifa (`dashboard.html`)
- 4 ta katta tezkor tugma: Yangi sotuv, To'lov qabul qilish, Sotib olish, Yangi haridor.
- 8 ta statistika mazmuni bo'yicha 2 guruhga ajratildi: "**Savdo · 2026**" va "**Qarz va zahira · bugun**". Har biri tegishli ro'yxatga havola va bir qatorli izohga ega. Haridorlar qarzi qizil, to'langan yashil.
- Grafik: "Shu oy / Shu yil" tablari, skeleton, xato holati, "so'm" formatli tooltip.
- Oxirgi buyurtmalar va kam qolgan mahsulotlar yonma-yon. "Tugagan" belgisi va bo'sh holatlar bor.

---

## 5. Qanday tekshirildi

| Tekshiruv | Natija |
|---|---|
| `python manage.py test src` | **171 test OK** (23 skipped) |
| `makemigrations --check --dry-run` | `No changes detected` |
| `git diff -- src/` | bo'sh: backend o'zgarmagan |
| `tools/ui_check.py` (1366×768, `DEBUG=False`, mijoz dump'i nusxasi `ekopen_ui`), onlayn | 43 sahifa, 0 console xato. Yagona "muammo" — PDF test shabloni `/document/sales/test/waybill/<pk>` da brauzer `favicon.ico` so'raydi va 404 oladi (avvaldan bor) |
| xuddi shu, **oflayn** (tashqi so'rovlar bloklangan) | **43 sahifadan 0 muammo**, 0 tashqi so'rov |
| Brauzer oqimlari (`--flows`), onlayn va oflayn | **7/7 ok**: bir bosqichli sotuv (bazada yakunlangan buyurtma +1), takroriy mahsulot bloklanadi, qoldiq chegarasi, Ctrl+K → Enter bilan o'tish, yakunlangan sotuvda Telegram/PDF, `?waybill=` bilan qaytarish, to'lovda haridor → buyurtmalar |
| Agentlarning qo'shimcha Playwright skriptlari | xarid yaratish/yakunlash, xarid qaytarish, ombor narxini o'zgartirish, qaytarishni yakunlash, to'lov/qo'lda qarz — hammasi o'tdi |
| Telefon kengligi (390px), yig'ilgan sidebar, Ctrl+K | skrinshotda ko'rildi |

Skrinshotlar: `/home/server/ekopen_ui_measure/ux_final/`, `ux_final_offline/`, `ux_extra/`.

**Hajm:** `app.css` 99 KB → 136 KB (gzip 15 → 20 KB), yangi JS 12 KB gzip, ikonka shrifti 6 KB. Bosh sahifa 150 KB, sotuv formasi 30 KB. DOMContentLoaded 40–200 ms.

---

## 6. Qilinmagan va backend talab qiladigan ishlar

Topshiriq bo'yicha backend'ga tegilmadi. Quyidagilar kelajak uchun (batafsil, fayl va funksiya bilan: `BACKEND_UX_TAKLIFLAR.md`):

1. ~~**Sotuvdan keyin ro'yxatga yo'naltirish.** `create_order` yakunlangandan keyin `/document/sales/list` ga qaytaradi. `/document/sales/update/<id>` ga qaytarsa, operator darhol chek, PDF va Telegram tugmalarini ko'radi (to'liq "success screen").~~ **Bajarildi (3945cc3).**
2. ~~**Xarid yaratishda jami summa 0.** `create` view `calculate_total()` ni `save()` dan keyin chaqiradi, shuning uchun yangi xarid qayta saqlanmaguncha ro'yxatda 0 ko'rinadi.~~ **Bajarildi (2b94a0d).**
3. **Qaytarishni yaratishda yakunlab bo'lmaydi.** Create view `fix_amounts()` ni chaqirmaydi, shuning uchun forma yaratishda doim `pending` yuboradi. Yakunlash keyingi sahifada qilinadi.
4. **Omborxonada nomdosh mahsulotlar** (masalan, KOSA ikki kategoriyada). Kategoriya ustuni uchun `WarehouseListView` ga `select_related("product__category")` kerak.
5. **Login xatosi inglizcha** (`messages.error('Invalid username or password')`). Sahifada o'zbekcha matn chiqadi, lekin toast inglizcha qoladi.
6. ~~**Haridor API'si** faqat bitta ustunda qidiradi. Frontend buni aylanib o'tdi; server tomonda `first_name + last_name` bo'yicha qidirish yaxshiroq bo'lardi.~~ **Bajarildi (8ffa915)**: to'liq ism (istalgan tartibda) va telefon, limit, qarzdorlar birinchi. Xatoda forma tozalanishi ham tuzatildi (26a55ad). **Qolgani:** top-haridorlar API'si nom bo'yicha tartiblaydi, summa bo'yicha emas.
7. **Shtrix-kod** maydoni yo'q. Saralash va ommaviy amallar qilinmadi (§2).
8. `static/images/bg-login.jpg` endi ishlatilmaydi (o'chirilmadi).

---

## 7. O'zgargan fayllar

- **Yangi:**
  - `static/js/app.js`, `static/js/doc-lines.js`
  - `templates/widgets/command_palette.html`, `order_actions_js.html`, `payment_status_badge.html`, `doc_status_badge.html`
  - `templates/pages/documents/purchase_return/summary.html`
  - `docs/UX_HISOBOT.md`, `docs/BACKEND_UX_TAKLIFLAR.md`
- **Qayta yozilgan:** `templates/` dagi deyarli barcha sahifalar (35 shablon), `frontend/app.css`.
- **Qayta yig'ilgan (commit qilinadi, mijoz CSS yig'maydi):** `static/css/app.css`, `static/css/icons.css`, `static/fonts/bootstrap-icons-subset.woff2`.
- **Asbob:** `scripts/build_icons.py` (endi `static/js` ni ham o'qiydi), `tools/ui_check.py` (brauzer oqimlari yangi UI'ga moslandi).

**Mijozga o'rnatish:** migratsiya yo'q. Kodni yangilab, konteynerni qayta ishga tushirish yetadi (`entrypoint.sh` static o'zgarganini ko'rib `collectstatic` qiladi). Brauzerda bir marta `Ctrl+F5`.

---

## 8. Telefonda ishlatish

Mobil ilova yo'q — telefonda **o'sha sayt** brauzerda ochiladi (tizim VPS'da ishlay boshlagach, manzil developerdan
olinadi). Sahifalar 360 px telefondan 1920 px monitorgacha moslashadi; tugmalar barmoq uchun kamida 44×44 px, kiritish
maydonlari 16 px (iPhone kattalashtirib yubormaydi).

**Bosh ekranga qo'shish (ilova kabi ochish):**

- **Android, Chrome:** saytni oching → yuqori o'ngdagi **⋮** → **"Bosh ekranga qo'shish"** → "Qo'shish". Ekranda
  "Ekopen CRM" belgisi paydo bo'ladi.
- **iPhone, Safari:** saytni oching → pastdagi **"Ulashish"** (kvadrat va strelka) → **"Bosh ekranga"** → "Qo'shish".

Birinchi marta login va parol so'raladi, keyin brauzer eslab qoladi.

**Telefonga moslashtirilgan sahifalar (ustuvorlik bo'yicha):**

1. **Raqamlarni ko'rish:** Bosh sahifa ("Bugun" kartalari 2 ustunda, grafiklar), Sotuvlar ro'yxati (kartalar),
   sotuv cheki (jami / to'langan / qarz tepada, 2×2 katta tugmalar, mahsulotlar kartalarda), haridor sahifasi
   (qarz katta raqam, telefon raqamini bosib qo'ng'iroq qilish, bo'limlar yig'ilgan), hisobotlar (jadval yonga suriladi,
   birinchi ustun joyida turadi).
2. **To'lov qabul qilish** va **qo'lda qarz qo'shish:** bitta ustun, "Saqlash" tugmasi pastda doim ko'rinadi.
3. **Sotuv va qaytarish:** har bir mahsulot qatori karta (− / + tugmalari bilan miqdor), pastda doim "Jami · Qarz" va
   "Sotuvni yakunlash"; jami yozuviga bosilsa haridor, to'lov usuli, to'lanayotgan summa va muddat ochiladi.
   Sotib olish formasi ham shunday.
4. **Qolganlari** (omborxona, sotib olishlar, mahsulotlar, sozlamalar): ro'yxatlar kartalarda, filtr pastdan
   ochiladigan oynada ("Filtr" tugmasi yonidagi raqam — nechta filtr yoqilgan), saralash "Saralash" ro'yxatidan.
   Omborxonada sotish narxi kartadagi ✎ tugmasi orqali o'zgartiriladi.

Menyu chap yuqoridagi **☰** tugmasida; qidiruv (🔍) Ctrl+K oynasining o'zi. Klaviatura tugmalari (F2, F4, F8, Ctrl+K)
telefonda kerak emas, ularning o'rniga tugmalar bor.
