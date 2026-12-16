# O'zgarishlar ro'yxati — nima qilindi, qayerga nima qo'shildi

Branch: **`fix/migrations-web-audit`** (push qilinmagan, merge qilinmagan) · Sana: 2026-09-21

Boshqa hujjatlar: client kompyuteridagi qadamlar — `CLIENT_SETUP.md`; har bir view bo'yicha hisobot — `VIEW_AUDIT.md`.

---

## 1. Commitlar

| Commit | Faza | Nima |
|---|---|---|
| `d4aaef6` | 1 | `chore: track migrations in git, ignore sql dumps` |
| `561d5a3` | 2 | `feat(core): add repair_migration_history command` |
| — | 3 | Commit yo'q: client dump nusxasida (`ekopen_verify`) tekshiruv |
| `24b2f52` | 4 | `fix(security): require login for web, IsAuthenticated for API` |
| `88af1c3` | 5 | `fix(orders): lock completed orders, real row delete, safe returns, safe waybill` |
| `b765dbb` | 6 | `test: web smoke tests and order flow regressions` (+ audit topgan xatolar tuzatishi) |
| `0d8315e` | 7 | `fix(mobile): complete orders through DocOrderService` |
| `722194b` | 6 (qo'shimcha) | `fix(dashboard): show customer and product names on the home page` |
| oxirgi | 8 | `docs: client setup steps and view audit report` (shu fayl ham shu commitda) |

Statistika: 57+ fayl, ~2 200 qator qo'shildi. `makemigrations` **ishlatilmadi**, mavjud migratsiya fayllariga **tegilmadi**,
model maydonlari o'zgarmadi (`makemigrations --check` → `No changes detected`).

---

## 2. Yangi fayllar

| Fayl | Vazifasi |
|---|---|
| `src/core/management/__init__.py`, `src/core/management/commands/__init__.py` | Bo'sh — `core` ilovasi uchun management command paketi |
| `src/core/management/commands/repair_migration_history.py` | `python manage.py repair_migration_history [--dry-run]`. `django_migrations` dagi eski `core.0005_…options` qatorini yangi `…options_and_more` nomiga o'zgartiradi, eski `core.0006_alter_product_options…` qatorini o'chiradi. Avval `products.order_num` va `product_category.order_num` ustunlari borligini tekshiradi; holat kutilmagan bo'lsa hech narsaga tegmaydi. Hamma SQL parametrli, `transaction.atomic` ichida. Oxirida diskda fayli yo'q qatorlarni `WARNING orphan row` deb ko'rsatadi va `core` qatorlarini chiqaradi |
| `src/core/middleware/__init__.py` | Bo'sh |
| `src/core/middleware/login_required.py` | `ProjectLoginRequiredMiddleware` — Django 5.1 `LoginRequiredMiddleware` vorisi. `/api/`, `/admin/`, static, media, `/__debug__/` dan tashqari hamma sahifa login talab qiladi |
| `src/apps/tests/__init__.py` | Bo'sh |
| `src/apps/tests/base.py` | `WebFixtureTestCase` — umumiy test ma'lumotlari (superuser, mijoz, 2 mahsulot, 2 ombor qatori, kutilayotgan va yakunlangan buyurtma, xarid, xarid qaytarish, sotuv qaytarish) va `formset_data()` yordamchisi |
| `src/apps/tests/test_web_views.py` | 11 test: hamma web route uchun smoke (mehmon → login, login bilan → 200), 404, swagger, API ruxsatlari, dashboard |
| `src/apps/tests/test_order_flows.py` | 35 test: `complete_order`, buyurtma formasi, qaytarish, waybill, xarid, to'lovlar, hisobotlar |
| `src/core/migrations/*.py` (7 ta), `src/documents/migrations/*.py` (7 ta) | **Yangi yozilmagan** — diskda bor edi, faqat git'ga birinchi marta qo'shildi |
| `CLIENT_SETUP.md`, `VIEW_AUDIT.md`, `OZGARISHLAR.md` | Hujjatlar |

---

## 3. O'zgartirilgan fayllar

### Sozlama va git

**`.gitignore`**
- Olib tashlandi: `migrations/*`, `*/migrations/*`, `src/documents/migrations/*`, `src/documents/migrations`, `src/core/migrations/*`, `src/core/migrations`.
- Oxiriga qo'shildi: `*.sql`, `*.dump`.

**`25_04_2026.sql`** — `git rm --cached` (git kuzatuvidan chiqarildi, **diskda turibdi**). Fayl git tarixida (`78bc632 add stall owner`) qolgan.

**`config/settings/base.py`** — `MIDDLEWARE` ga `AuthenticationMiddleware` dan keyin `'src.core.middleware.login_required.ProjectLoginRequiredMiddleware'` qo'shildi.

**`config/settings/development.py`**
- `LOGIN_URL = "login"` qo'shildi.
- `DEFAULT_PERMISSION_CLASSES`: `AllowAny` → `IsAuthenticated`.
- `DEBUG = env("DEBUG")` → `DEBUG = env.bool("DEBUG")`. **Sabab:** `.env.dev` da `DEBUG=False` yozilsa qiymat `'False'` satri bo'lib, Python'da `True` deb hisoblanardi — debug rejimini o'chirib bo'lmas edi.

**`config/urls.py`** — `debug_toolbar_urls()` endi `if settings.DEBUG:` ichida (ro'yxat chekinishi ham tekislandi).

### Xavfsizlik

**`src/apps/core/views/auth/login.py`**
- `custom_login_view` ga `@login_not_required` qo'yildi.
- `home`: `last_orders` va `little_of_products` `.values()` o'rniga model obyektlari (`select_related`) — dashboard'da ism/nomlar bo'sh chiqardi. Keraksiz bo'lib qolgan `from datetime import date` olib tashlandi.

**`src/mobile_api/views/auth.py`** — `MobileTokenObtainPairView` va `MobileTokenRefreshView` ga `permission_classes = [permissions.AllowAny]` aniq yozildi.

### Sotuv

**`src/services/doc_order_service.py`**
- **Kritik:** `select_for_update()` → `select_for_update(of=("self",))`. `customer` — nullable FK, `select_related` LEFT JOIN qiladi va PostgreSQL `FOR UPDATE cannot be applied to the nullable side of an outer join` bilan rad etardi → **yangi kodda birorta buyurtmani yakunlab bo'lmas edi** (testlar birinchi ishga tushirishda ushladi).
- B10: `order.debt_amount = debt if debt > 0 else Decimal("0")` (`order.save()` dan oldin).

**`src/documents/models/doc_order.py`**
- B6: waybill raqami — oxirgi `YX-` bilan boshlanuvchi raqamdan olinadi, `NULL`/buzuq qiymat bo'lsa 0 dan boshlaydi.
- B7: `check_payment_status` — `if self.due_date and …`.
- `save()`: `paid_amount is None` → `0` (formada maydon bo'sh qoldirilsa `TypeError` → 500 edi).

**`src/documents/models/doc_order_return.py`** — `fix_amounts()` (B5), formulalar o'zgarmagan:
- buyurtma qatori `select_for_update` bilan qayta o'qiladi; buyurtma yakunlanmagan bo'lsa `ValidationError`;
- sotilgan qator `None` bo'lsa / miqdor ko'p bo'lsa `ValidationError`;
- `Warehouse` lock bilan olinadi, `quantity` `None` bo'lsa 0 deb olinadi;
- qarz qismi: `amount > 0` va qarz qatori bor bo'lsagina ayiriladi va `PaymentHistory` yoziladi (0 summali yozuv yo'q, `None` xatosi yo'q).

**`src/apps/documents/views/sale/order.py`**
- `SaleOrderListView`: `select_related("customer", "created_by").prefetch_related("items")`.
- `create_order`: formset `can_delete=True` (ilgari "Delete" belgisi e'tiborsiz qolardi), POST'da `queryset=none()`; `complete_order` xatosi → qizil xabar + `transaction.set_rollback(True)`.
- `update_order`: `get_object_or_404`; POST'da qator lock; **B3** `is_completed` bo'lsa POST bloklanadi (xabar + redirect); **B4** `formset.deleted_forms` o'chiriladi; **B8** `print` olib tashlandi; `ValidationError` ushlanadi; kontekstga `is_locked`.
- `waybill`: `get_object_or_404`, qarz qatori bo'lmasa ham ishlaydi.

**`src/apps/documents/views/sale/order_return.py`**
- Ro'yxat: `select_related("created_by", "doc_order__customer")`.
- `update_order_return`: `get_object_or_404`, POST'da lock, `returned` bo'lsa POST bloklanadi, DELETE qatorlari o'chiriladi, `fix_amounts()` xatosi → `messages.error` + rollback + shu formaga qaytish.

**`src/apps/documents/forms/sale/order_return.py`** — `doc_order` va `product` select'lari uchun `select_related` (har variant uchun alohida so'rov ketardi).

**`templates/pages/documents/order/form.html`** — "+" (`#add-more`) va "Hisoblash" tugmalari `{% if not is_locked %}` ichiga olindi. Markup va klasslar o'zgarmadi, izoh qo'shilmadi. (O'chirish belgisi faqat "+" bosilganda JS yaratadigan qatorda bor, shuning uchun alohida o'rash kerak bo'lmadi.)

### Xarid

**`src/apps/documents/views/purchase/doc_purchase.py`**
- Ro'yxat: `select_related("created_by")`. `create`: POST'da `queryset=none()`.
- `update_doc_purchase`: POST'da lock; `writen_to_warehouse` bo'lsa POST bloklanadi; `can_delete=True` + DELETE qatorlari o'chiriladi; sarlavhaning **birinchi `save()` chaqiruvi olib tashlandi** — u qatorlar saqlanishidan oldin `calculation()` ni ishga tushirib, omborga eski qatorlarni yozardi (bitta POST'da qo'shilgan yangi qator omborga tushmasdi).

**`src/apps/documents/views/purchase/doc_purchase_return.py`** — ro'yxat `select_related`; `update`: lock, `returned` bo'lsa blok, DELETE qatorlari saqlanmaydi/o'chiriladi, `calculation()` xatosi → xabar + rollback.

**`src/documents/models/doc_purchase_return.py`** — `calculation()`: xarid lock bilan o'qiladi va `writen_to_warehouse` shart; xarid qatori/ombor qatori `None` → `ValidationError`; sotib olinganidan ko'p yoki ombordan ko'p → `ValidationError` (ilgari `IntegrityError` 500); `OrganizationDebt` `None` bo'lsa o'tkazib yuboriladi. Formulalar o'zgarmagan.

**`src/documents/models/doc_purchase.py`** — `save()`: `paid_amount is None` → `0`.

**`src/apps/documents/forms/purchase/doc_purchase.py`, `doc_purchase_return.py`** — `product` select'i uchun `select_related("category", "measurement")` (209 mahsulot × 2 so'rov × har qator edi).

### To'lovlar, ombor, hisobotlar

**`src/apps/core/views/payments/customer.py`** — ro'yxat `select_related`; `get_locked_customer_debt()` yordamchisi; `create`/`update`: lock, qarz qatori yo'q bo'lsa yiqilmaydi; `update`: `get_object_or_404` + `@transaction.atomic`.

**`src/apps/core/views/payments/organization.py`** — ro'yxat `select_related`; `get_object_or_404`; xarid tanlanmagan / `OrganizationDebt` yo'q holatlari; lock.

**`src/apps/core/views/products/product.py`** — ro'yxat `select_related("category")`.

**`src/apps/documents/views/warehouse.py`** — ro'yxat `select_related("product", "modified_by")`; `update_quantity` POST bo'lmasa 405 JSON qaytaradi (GET → 500 edi).

**`src/apps/documents/views/reports/sale.py`** — modul darajasidagi `date` va oylik hisobot so'rovlari funksiya ichiga ko'chirildi (`get_month_report(date)`, `get_quarter_data(..., date)`); `total_debt_percent` da `NullIf` (nolga bo'lish).

**`src/apps/documents/views/reports/customer.py`** — yil har so'rovda olinadi; jami qarz 0/`None` bo'lsa foiz 0 (**client bazasida sahifa 500 berardi**).

**`src/apps/documents/api/views/report/customer.py`** — xuddi shu: yil har so'rovda, nolga bo'lishdan himoya.

### Mobil

**`src/mobile_api/orders/views.py`** — M1: change-status endi `complete_order` orqali; qo'lda yozilgan qarz kodi olib tashlandi; `ValidationError` → 400. Keraksiz `core_models` importi olib tashlandi.

**`src/mobile_api/orders/services.py`** — M2: `create_order` dan qarz qo'shish olib tashlandi; `delete_order` qarzni qaytarmaydi, yakunlangan buyurtmani o'chirishni rad etadi; o'lik `_apply_debt_delta`, `_lock_customer_debt` olib tashlandi.

**`src/mobile_api/debts/services.py`, `src/mobile_api/debts/views.py`** — qarz yig'indisi va ro'yxatlariga `is_completed=True` filtri.

### Testlar (mavjud)

**`src/apps/documents/tests/test_warehouse_api.py`** — javob paginatsiyali (`results`) ekaniga moslandi.
**`src/mobile_api/orders/tests.py`** — yangi qoidaga qayta yozildi (10 test). **`src/mobile_api/debts/tests.py`** — buyurtmalar yakunlanadi, narx ombordan, `adjust` "yangi jami qarz" qabul qiladi (+1 test).

---

## 4. Promptdagi faktlardan farq qilgan joylar

1. `complete_order()` "yagona to'g'ri joy" deyilgan, lekin u PostgreSQL'da **umuman ishlamas edi** (yuqoriga qarang).
2. `config/settings/__init__.py` fayli **yo'q**.
3. `src/mobile_api/migrations/` git'da **allaqachon bor edi** (`*/migrations/*` qoidasi ikki daraja chuqurlikka ta'sir qilmagan). Faqat `core` va `documents` yo'q edi.
4. Developer'ning lokal bazasi (`ekopen_db_2026`) "hamma migratsiya `[X]`" emas — u client dump'idan tiklangan va **xuddi shu buzilgan tarixga ega**. Unga tegilmadi (pastga qarang).
5. `10_09_2026_ekopen.sql` loyiha ildizida emas, `~/Documents/` da edi — o'sha yerdan o'qildi, loyihaga ko'chirilmadi.
6. Client dump'ida `doc_orders` **0 ta** (baza tozalangan): backfill tekshiruvi (3.9) va dublikat waybill so'rovi arzimas natija beradi (0 va bo'sh).
7. B4: buyurtma tahrir formasida saqlangan qatorlar uchun "o'chirish" belgisi shablonda umuman yo'q; `create_order` da esa `can_delete` yo'qligi haqiqiy xato edi (5.1.6).
8. M2: `update_order` qarzga tegmas ekan; `delete_order` esa qaytarar edi.
9. `DEBUG=False` ishlamas edi (satr sifatida o'qilardi).
10. Mavjud 20 testdan 9 tasi `main` da ham yiqilardi — ruxsatlar sababli emas, testlar eskirgan.

---

## 5. Tegilmagan narsalar

- Migratsiya fayllari, model maydonlari, maydon/model nomlari (`DocOrderItem.product` → `Warehouse` ham).
- Hisob-kitob formulalari (faqat himoya va lock qo'shildi).
- Dizayn: shablonlarda faqat ikkita `{% if not is_locked %}` o'rami.
- Developer'ning lokal bazasi `ekopen_db_2026` va `.env.dev`.
- `VIEW_AUDIT.md` 5-bo'limidagi texnik qarzlar.

---

## 6. Qayta tekshirish buyruqlari

```bash
source venv/bin/activate
python manage.py check
python manage.py makemigrations --check --dry-run      # No changes detected
python manage.py test src                              # 72 test, OK
python manage.py repair_migration_history --dry-run    # lokal bazada nima qilishini ko'rsatadi
git log --oneline main..fix/migrations-web-audit
```

---

## 7. Mantiq tuzatishlari (R1–R6)

Branch: **`fix/logic-rules`** → `main` ga `--no-ff` bilan merge qilindi (push qilinmagan) · Sana: 2026-09-21

Bundan oldin `fix/migrations-web-audit` ham `main` ga merge qilingan (`11b9d5e`), lokal baza `ekopen_db_2026`
tarixi tuzatilgan va to'liq migratsiya qilingan (zaxira: `~/ekopen_local_before_logic_2026-09-21_1748.dump`).

### 7.1. Commitlar

| Commit | Qoida | Nima |
|---|---|---|
| `515353e` | R1 | `feat(orders): price snapshot` |
| `02d3636` | R2 | `feat(warehouse): fractional quantity` |
| `3091ac5` | R3 | `fix(core): widen money fields` |
| `805b57a` | R4 | `feat(payments): read-only auto rows` |
| `376ebf8` | R5 | `feat(purchases): organization debt per purchase` |
| `781ab75` | R6 | `feat(orders): one product per document` |
| `b392306` | — | `test: logic rules` (+ tashkilot to'lovi formasi xatosi o'qiladigan matnda) |
| oxirgi | — | `docs: update client setup and reports` (shu bo'lim ham shu commitda) |

### 7.2. Yangi fayllar

| Fayl | Vazifasi |
|---|---|
| `src/apps/tests/test_logic_rules.py` | 24 test: R1–R6 (talab qilingan 19 ta nom + 5 ta qo'shimcha) |
| `src/documents/migrations/0007…0010`, `src/core/migrations/0007…0013` | Pastdagi jadvalga qarang |

### 7.3. Migratsiyalar (har biri bir qator)

| Migratsiya | Nima qiladi |
|---|---|
| `documents.0007_warehouse_quantity_decimal` | `Warehouse.quantity` va `ProductResidual.quantity`: `PositiveIntegerField` → `Decimal(15,2)`, hozircha `NULL` ruxsat (oddiy `AlterField`, ma'lumot yo'qolmaydi) |
| `documents.0008_warehouse_quantity_fill_nulls` | Data: `quantity IS NULL` → `0` (ikkala jadval). Reverse — `noop` |
| `documents.0009_warehouse_quantity_not_null` | `NOT NULL`, `default 0`, `CHECK quantity >= 0` (`warehouse_quantity_gte_0`, `product_residual_quantity_gte_0`) |
| `core.0007_widen_money_fields` | `CustomerDebt.total_debt`: `max_digits` 10 → 15 |
| `core.0008_paymenthistory_source` | `PaymentHistory.source` (`manual`/`sale`/`return`), indeks bilan |
| `core.0009_paymenthistory_source_backfill` | Data: `created_by IS NULL` → `sale`, aks holda `manual`. Reverse — `noop` |
| `core.0010_organizationpaymenthistory_source` | `OrganizationPaymentHistory.source` (`manual`/`purchase`/`return`), indeks bilan |
| `core.0011_organizationpaymenthistory_source_backfill` | Data: `created_by IS NULL` → `purchase`, aks holda `manual`. Reverse — `noop` |
| `core.0012_organizationdebt_doc_purchase` | `OrganizationDebt.doc_purchase` — `OneToOne`, `PROTECT`, `NULL` = eski bog'lanmagan qoldiq |
| `core.0013_organizationdebt_split_per_purchase` | Data: bitta umumiy qatorni xaridlar bo'yicha bo'ladi; yig'indi mos kelmasa farq eski qatorda qoladi. Reverse — hammasini bitta qatorga qaytaradi |
| `documents.0010_unique_product_per_order` | `UNIQUE(doc_order, product)` va `UNIQUE(return_order, product)` |

Mavjud migratsiya fayllariga **tegilmadi**. Har bir `makemigrations` avval `--dry-run -v 3` bilan tekshirildi.

### 7.4. O'zgartirilgan fayllar

**R1 — narx hujjatda saqlanadi**
- `src/documents/models/doc_order.py` — `DocOrderItem.save()`: narx ombordan faqat qator **yangi** bo'lsa yoki **mahsuloti o'zgarsa** olinadi; `sale_sum` har saqlashda qayta hisoblanadi; mahsulot `None` → `ValidationError("Mahsulot tanlanmagan.")`. (`sale_price` formada yo'q — foydalanuvchi uni yoza olmaydi.)
- `src/documents/models/doc_order_return.py` — `DocOrderReturnItem.save()`: `sold_price` qaytarilayotgan buyurtmaning sotilgan qatoridan (`DocOrderItem.sale_price`) olinadi; buyurtmada yo'q mahsulot → `ValidationError("Bu mahsulot qaytarilayotgan buyurtmada yo'q.")`. `Warehouse.sell_price` bu modelda endi o'qilmaydi.
- `src/apps/documents/views/sale/order_return.py` — qator saqlashdagi `ValidationError` qizil xabarga aylanadi (500 emas).
- Tekshirildi, o'zgartirish kerak bo'lmadi: `complete_order()` narxni qayta o'qimaydi; yuk xati va hisobotlar `sale_price`/`sale_sum` dan foydalanadi; forma JS'i saqlangan qatorlar narxini qayta yozmaydi (`sell_price` faqat yangi qatorning "Jami" ko'rsatkichi uchun).

**R2 — kasr miqdor**
- `src/documents/models/warehouse.py` — ikkala `quantity` `Decimal(15,2)`, `help_text`, `CheckConstraint`.
- `src/services/doc_order_service.py` — "miqdor butun son bo'lishi kerak" qoidasi va `int(...)` olib tashlandi; "omborda yetarli emas" qoidasi qoldi (Decimal solishtirish).
- `src/documents/signals/product_residual.py` — Decimal qo'shish, ombor qatori `select_for_update` bilan, `transaction.atomic` ichida.
- `src/documents/models/doc_order_return.py`, `doc_purchase_return.py` — ombor o'zgarishi aniq `Decimal` bilan.
- Shablonlar: JS yaratadigan miqdor maydoni `min="1"` → `min="0"` (`step="0.01"` bor edi); miqdor ko'rsatiladigan joylarda `|floatformat:"-2"` (`3.00` → `3`, `2.50` → `2.5`): ombor ro'yxati, dashboard, buyurtmalar ro'yxati, 4 ta hujjat formasi, **yuk xati** (`docs/waybill.html` da `floatformat:0` edi — 2.5 ni "3" deb chiqarardi).

**R3** — `src/core/models/debt.py`: `CustomerDebt.total_debt` `max_digits=15`. Boshqa pul maydonlari allaqachon 15 edi (`max_digits=5` lar — hisobotdagi foiz ustunlari).

**R4 — avtomatik to'lov yozuvlari**
- `src/core/models/contants.py` — `PAYMENT_SOURCE` (`manual`, `sale`, `return_`) va `ORGANIZATION_PAYMENT_SOURCE` (`manual`, `purchase`, `return_`).
- `src/core/models/debt.py` — ikkala tarix modeliga `source`.
- Yozuvchilar (hammasi `source` ni aniq beradi): `doc_order_service.py` (2 ta, `sale`), `doc_order_return.py` (`return`), `doc_purchase.py` (2 ta, `purchase`), `doc_purchase_return.py` (`return`). Qo'lda kiritish view'lari standart `manual` da qoladi. Boshqa yozuvchi yo'q.
- `src/apps/core/views/payments/customer.py` — avtomatik qator GET/POST da bloklanadi; farq formulasi `payment_type` ga qaraydi (`debt` turi uchun teskari ishora); qator lock bilan o'qiladi.
- `src/apps/core/forms/payments/customer.py` — tahrirda `customer`, `doc_order`, `old_debt` `disabled`.
- `src/apps/core/views/payments/organization.py`, `forms/payments/organization.py` — xuddi shu qoida, tahrirda `doc_purchase` `disabled`.
- `templates/pages/payments/customer/list.html`, `organization/list.html` — qalamcha faqat `source == "manual"` bo'lsa (mijoz ro'yxatida u eski `{# #}` izoh ichida edi — izoh olib tashlandi).
- To'lovlarni o'chirish endpoint'i **yo'q** (4C.5 qo'llanilmadi).

**R5 — tashkilot qarzi xarid bo'yicha**
- `src/documents/models/doc_purchase.py` — yakunlashda `get_or_create(doc_purchase=self)` (to'liq to'langan xarid uchun ham 0 qarzli qator ochiladi); formula o'zgarmagan; blok `transaction.atomic` ichida.
- `src/documents/models/doc_purchase_return.py` — qarz va `receivable_amount` faqat shu xaridning qatorida.
- `src/apps/core/views/payments/organization.py` — xarid majburiy, faqat o'sha xarid qatori o'zgaradi, qator yo'q → "Bu xarid bo'yicha qarz topilmadi."
- `src/apps/core/views/auth/login.py` — dashboard: `Sum` + `Coalesce`.

**R6 — bir mahsulot bir marta**
- `src/apps/documents/forms/sale/order.py` — `UniqueProductFormSet` (POST qilinmagan saqlangan qatorlarni ham hisobga oladi) va `formset_errors_text()` (xabar endi `2-qator, Mahsulot: …`, xom `[{'product': …}]` emas).
- `src/apps/documents/views/sale/order.py`, `order_return.py` — 4 ta `modelformset_factory` ga `formset=UniqueProductFormSet`; o'chirilgan qatorlar **avval** o'chiriladi (o'chirilgan qator mahsulotini shu POST'ning o'zida qayta qo'shish mumkin); `IntegrityError` savepoint bilan ushlanadi.
- `templates/pages/documents/order/form.html`, `order-return/form.html` — JS: band mahsulotlar boshqa qatorlarda `disabled`, takror tanlansa tanlov tozalanadi va `<small class="text-danger">` xabari chiqadi, submit bloklanadi. Dizayn/klasslar o'zgarmadi.
- `src/mobile_api/orders/serializers.py`, `src/apps/documents/api/serializers/sale.py` — API orqali takroriy mahsulot 400 qaytaradi (yangi cheklov 500 bermasligi uchun).

### 7.5. Client dump nusxasidagi natija (`ekopen_verify2`, ish oxirida o'chirildi)

| Ko'rsatkich | Oldin | Keyin |
|---|---|---|
| `warehouse` qatorlari / `sum(quantity)` | 139 / 27580 | 139 / 27580.00 |
| `warehouse.quantity IS NULL` | 0 | 0 |
| `product_residuals` qatorlari / yig'indi | 172 / 13364 | 172 / 13364.00 |
| `organization_debts` | 1 qator: `0.00 / 0.00` | 3 qator (xarid 27, 28, 29): har biri `0.00 / 0.00` |
| `payment_history`, `organization_payment_history` | 0 / 0 | 0 / 0 (backfill uchun qator yo'q) |
| `warehouse.quantity` turi | `integer` | `numeric(15,2) NOT NULL` + `CHECK (quantity >= 0)` |
| `customer_debts.total_debt` turi | `numeric(10,2)` | `numeric(15,2)` |

Yig'indilar teng (0 = 0) bo'lgani uchun eski bog'lanmagan qator **o'chirildi**, qoldiq qator saqlanmadi.
Qo'shimcha sinov: nusxada qarzli 2 ta xarid + qo'lda to'lov + xarid qaytarish yaratilib, `core.0013` orqaga (bitta qator: 7500)
va yana oldinga o'tkazildi — qatorlar aynan tiklandi (5000 va 2500), xarid paytidagi to'lov qatori to'g'ri e'tiborga olinmadi.

### 7.6. Testlar

`python manage.py test src` → **96 test, OK** (72 eski + 24 yangi). Yangi 24 testdan **21 tasi eski kodda yiqiladi**
(12 FAIL + 9 ERROR); qolgan 3 tasi avvaldan to'g'ri ishlagan xatti-harakatni mustahkamlaydi.

O'zgartirilgan eski testlar:
- `test_return_of_product_that_was_not_sold_is_rejected` — ilgari xato qaytarishni **yakunlashda** chiqardi ("buyurtmada topilmadi"); R1 tufayli narx sotilgan qatordan olinadi, shuning uchun sotilmagan mahsulot endi qaytarish **yaratilayotganda** rad etiladi ("buyurtmada yo'q") va hujjat umuman yaratilmaydi.
- `test_organization_payment_reduces_debt` — `OrganizationDebt.objects.last()` o'rniga shu xaridning qatori.
- `base.py` fixture — `customer_payment` / `organization_payment` endi **qo'lda** kiritilgan qatorlar (avtomatik qatorlarning tahrirlash sahifasi endi 302 qaytaradi); avtomatiklari `auto_customer_payment` / `auto_organization_payment`.

Narx qayta saqlashda ombordan olinishini tasdiqlaydigan eski assertion topilmadi (mavjud testlar faqat **yangi** qator narxini tekshiradi — bu R1 da ham to'g'ri).

---

## 8. Qolgan xatolar tuzatildi (BUG-1 … BUG-10)

Branch: **`fix/remaining-bugs`** → `main` ga `--no-ff` bilan merge qilindi · Sana: 2026-09-22

Migratsiya **yaratilmadi**, model maydonlari o'zgarmadi (`makemigrations --check` har commitda `No changes detected`).
Dizayn o'zgarmadi: shablonlarda faqat JS va URL'lar, bitta `id="submit-button"` (tugma avvaldan bor edi, JS uni shu id bilan qidirardi).

### 8.1. Commitlar

| Commit | BUG | Nima |
|---|---|---|
| `630c8f8` | BUG-1, BUG-3 | `fix(payments): validate customer payments` |
| `fb8cf0e` | BUG-2, BUG-8 | `fix(returns): list sold-out products for a waybill and expose the sold price` |
| `1e48fad` | BUG-4 | `fix(warehouse): add stock only when a ProductResidual is created` |
| `4edb47d` | BUG-5, BUG-6 | `fix(documents): accumulate purchase-return receivable, refuse overpayment` |
| `5cde9d5` | BUG-7 | `fix(admin): completed documents cannot be deleted` |
| `2450982` | BUG-9 | `fix(templates): relative API and media URLs instead of http://127.0.0.1:8088` |
| `9d22ecc` | BUG-10 | `fix(static): WhiteNoise for DEBUG=False, media behind login` |
| `8500416` | — | `test: remaining bugs BUG-1..BUG-10` (22 test) |
| oxirgi | — | `docs: remaining bugs` (shu bo'lim, `CLIENT_SETUP.md`, `VIEW_AUDIT.md`) |

### 8.2. O'zgartirilgan fayllar (har biri bir qator)

**BUG-1, BUG-3 — haridor to'lovi**
- `src/apps/documents/api/views/sales/sale.py` — `?customer=` bilan faqat `is_completed=True` buyurtmalar (javob shakli o'zgarmagan, paginatsiya yo'q). Bu endpoint'ni `?customer=` bilan faqat to'lov formasi ishlatadi.
- `src/apps/core/forms/payments/customer.py` — `doc_order` queryset faqat yakunlangan buyurtmalar; `payment_limit(customer, doc_order, old_debt, old_amount, lock)` yordamchisi (`lock=True` da `select_for_update`); `clean()` qoidalari tartib bilan: summa > 0 → buyurtma yoki eski qarz (ikkalasi emas, hech biri emas) → buyurtma shu haridorniki → buyurtma yakunlangan → summa ≤ qoldiq qarz (tahrirda eski summa qo'shiladi). Hammasi o'zbekcha xabar bilan.
- `src/apps/core/views/payments/customer.py` — `create`/`update`: lock ostida limit **qayta** tekshiriladi (`transaction.set_rollback(True)` + xabar + forma); "na buyurtma, na eski qarz" yo'li `ValidationError` bilan yopildi; forma xatolari o'qiladigan matnda (`form_errors_text`).
- `templates/pages/payments/customer/form.html` — URL nisbiy; tugmaga `id="submit-button"`; JS'da avval chaqirilib, lekin **mavjud bo'lmagan** `validateAmount`/`validatePositiveAmount` yozildi; buyurtma ham, eski qarz ham tanlanmagan bo'lsa saqlash bloklanadi (mavjud `showWarning` naqshi).
- `src/apps/tests/test_order_flows.py` — `test_customer_payment_without_debt_row_does_not_crash`: qarz qatori yo'q → limit 0 → to'lov rad etiladi (200 + xabar), 500 emas.

**BUG-2, BUG-8 — qaytarish**
- `src/apps/core/api/view/product.py` — `WarehouseProductListAPIView`: `quantity__gt=0` faqat `waybill` **bo'lmaganda**; `waybill` bilan sotilgan qatorlar qoldiqqa qaramay chiqadi, `order_item_quantity` + yangi `order_item_price` (`DocOrderItem.sale_price`) Subquery bilan; mahsulot id'lari `values_list` bilan; noma'lum waybill → `[]`; `select_related("product__category", "product__measurement")` (serializer `name` uchun N+1 edi).
- `src/apps/core/api/serializers/products.py` — `order_item_price` javobga qo'shiladi.
- `templates/pages/documents/order-return/form.html` — `<option>` ga `data-order_item_price`. **Farq:** qaytarish formasida yangi qator uchun narx maydoni **umuman yo'q** (faqat kategoriya, mahsulot, miqdor, o'chirish) — shuning uchun "narxni to'ldirish" (2C.2) qiladigan joy yo'q; saqlangan qatorlar avvaldan `sold_price` ni ko'rsatadi. Ma'lumot API'da va `data-*` da tayyor.

**BUG-4 — ombor signali**
- `src/documents/signals/product_residual.py` — `created` bo'lmasa chiqadi; `instance.quantity` qo'shiladi (oxirgi residual emas); lock va `Warehouse` yaratish o'zgarmagan.
- `src/documents/admin.py` — `ProductResidualAdmin.has_change_permission` → `False` (ko'rish/qo'shish avvalgidek).

**BUG-5, BUG-6 — qaytariladigan pul va ortiqcha to'lov**
- `src/documents/models/doc_purchase_return.py` — `receivable_amount = eski + return_amount`.
- `src/apps/documents/views/sale/order.py` — `create`/`update`: jami hisoblangandan keyin, `complete_order()` dan oldin `paid_amount > total_sum` → rollback + "To'langan summa buyurtma summasidan oshmasligi kerak." + redirect (mavjud `ValidationError` naqshi).
- `src/apps/documents/views/purchase/doc_purchase.py` — `create`/`update`: qatorlar saqlangandan keyin `calculate_total()` va `paid_amount > total_purchase_sum` → rollback + "To'langan summa xarid summasidan oshmasligi kerak.".
- `src/services/doc_order_service.py` — `complete_order()` ichida ham `ValidationError` (mobil API uchun himoya).

**BUG-7 — admin**
- `src/documents/admin.py` — `CompletedDocumentAdmin`: `has_delete_permission(obj)` yakunlangan hujjat uchun `False`; `delete_queryset` tanlovda yakunlangan hujjat bo'lsa `PermissionDenied`. Bayroqlar: `DocOrder.is_completed`, `DocOrderReturn.returned`, `DocPurchase.writen_to_warehouse`, `DocPurchaseReturn.returned` (hammasi tekshirildi). To'rttala model admin'da ro'yxatdan o'tgan. `delete_queryset` tanlandi, chunki Django'ning o'zi tanlangan qatorlar orasida ruxsati yo'q obyekt bo'lsa "ruxsat yo'q" sahifasini ko'rsatadi — bu bilan birga bulk o'chirish ikki qavat yopiladi; `get_actions` dan `delete_selected` ni olib tashlash kutilayotgan hujjatlarni ham o'chirishdan mahrum qilardi.

**BUG-9 — manzil**
- 9 ta shablon, 19 joy: `http://127.0.0.1:8088/api/...` → `/api/...`; `` `http://127.0.0.1:8088${response.waybill_path}` `` → `` `${response.waybill_path}` ``. Boshqa hech narsa o'zgarmadi. `grep` → 0.

**BUG-10 — static/media, DEBUG=False**
- `requirements.txt` — `whitenoise==6.12.0` (PyPI'dagi oxirgi 6.x).
- `config/settings/base.py` — `WhiteNoiseMiddleware` `SecurityMiddleware` dan keyin; `STORAGES.staticfiles = CompressedStaticFilesStorage` (Manifest emas). `STATIC_ROOT` avvaldan bor (`development.py`: `asserts/`).
- `config/urls.py` — `/media/` har rejimda `django.views.static.serve` bilan (`re_path`, `MEDIA_URL` dan quriladi); eski `static(MEDIA_URL, ...)` olib tashlandi.
- `src/core/middleware/login_required.py` — `MEDIA_URL` istisnolardan chiqarildi (yuk xati PDF login talab qiladi).
- `.gitignore` — `asserts/**/*.gz`, `asserts/**/*.br` (WhiteNoise siqilgan nusxalari), `asserts/drf-yasg/` (collectstatic yig'adigan, avvaldan git'da bo'lmagan swagger fayllari). `asserts/` ning o'zi git'da qoldi (avvaldan shunday edi).

### 8.3. Testlar

`python manage.py test src` → **118 test, OK** (96 eski + 22 yangi, `src/apps/tests/test_remaining_bugs.py`).
Yangi 22 testning **hammasi eski kodda (`main`, `33d781a`) yiqiladi**: 21 FAIL + 1 ERROR (`git worktree` nusxasida tekshirildi).

### 8.4. Client dump nusxasidagi natija (`ekopen_verify3`, ish oxirida o'chirildi)

- `repair_migration_history` → `History repaired.`; `migrate --plan` → aynan `CLIENT_SETUP.md` 8-qadamdagi 15 migratsiya, shu tartibda; `migrate` → 15 ta `OK`; `makemigrations --check` → `No changes detected`.
- Baza: 85 haridor, 139 ombor qatori, 0 buyurtma, 0 to'lov.
- **1-stsenariy.** Haridor #1, "MASKIDNIY.oq" 5 dona × 70 000 = **350 000** (YX-0001, kutilmoqda). 300 to'lov → **rad etildi** ("Yakunlanmagan buyurtmaga to'lov qabul qilinmaydi"), `paid_amount` 0, qarz 0. Yakunlandi → qarz 350 000. 300 to'lov → qabul; `paid_amount` 300, `CustomerDebt` **349 700** (kutilgan 350 000 − 300); `PaymentHistory`: `manual/payment 300` — **1 ta**, `sale/debt 350 000`, `sale/payment 0`.
- **2-stsenariy.** "FREUD.ARRA" (qoldiq 1, 830 000) — 1 dona sotildi → qoldiq **0**. `/api/products/warehouse/list/?waybill=YX-0002&category=9` → `[(104, 'Mantaj | FREUD.ARRA | dona', quantity 0.0, order_item_quantity 1.0, order_item_price 830000.0)]`. Buyurtma formasi ro'yxati (`?category=9`) bu mahsulotni **ko'rsatmaydi**.
- **3-stsenariy.** Xarid #30: 10 × 7 000 = 70 000, to'liq to'langan. 1-qaytarish → `return_amount` 7 000, `receivable_amount` **7 000**; 2-qaytarish → `return_amount` 7 000, `receivable_amount` **14 000** (yig'indi).

### 8.5. `DEBUG=False` tekshiruvi (`127.0.0.1:8099`, `collectstatic` dan keyin)

| So'rov | Natija |
|---|---|
| `GET /static/css/bootstrap.min.css` | **200** `text/css` |
| `GET /static/js/dashboard.js` | **200** |
| `GET /media/docs/waybill_YX-0036.pdf` (login'siz) | **302** → `/?next=/media/docs/waybill_YX-0036.pdf` |
| `GET /media/docs/nothing.pdf` (login'siz) | **302** → login |
| `GET /` (login sahifasi) | **200** |

Login bilan `/media/...` → 200 (`test_media_requires_login`).

---

## 9. Qo'lda qarz va Telegram sozlamalari

Branch: **`feature/manual-debt-telegram-settings`** → `main` ga `--no-ff` bilan merge qilindi · Sana: 2026-09-22

Dizayn o'zgarmadi: yangi sahifalar `payments/customer/list.html` va `form.html` nusxasi, sidebar'da mavjud `<li>`/`<a class="nav-link">` markup.
Mavjud migratsiya fayllariga tegilmadi; 3 ta yangi `core` migratsiyasi (`makemigrations --check` → `No changes detected`).

### 9.1. Commitlar

| Commit | Faza | Nima |
|---|---|---|
| `4cc5f34` | 1 | `feat(core): CustomerManualDebt model, service, read-only admin, mobile sync keeps manual debts` |
| `d25bbb9` | 2 | `feat(payments): manual customer debt pages (list, create, update, delete), customer page block` |
| `86a4ffe` | 3 | `feat(settings): TelegramSettings singleton, token page for superusers, API_TOKEN removed from env` |
| `ea78de2` | 5 | `test: manual customer debt and telegram settings (26 tests)` |
| — | 6 | Commit yo'q: client dump nusxasida (`ekopen_verify4`) tekshiruv (9.5) |
| oxirgi | 4 | `docs: manual debt and telegram settings` (shu bo'lim, `CLIENT_SETUP.md`, `VIEW_AUDIT.md`) |

### 9.2. Yangi fayllar (har biri bir qator)

| Fayl | Vazifasi |
|---|---|
| `src/core/models/settings.py` | `TelegramSettings` — singleton (`singleton_key=1`, `UniqueConstraint` + `CheckConstraint`), `bot_token`, `load()`, `masked_token` (faqat oxirgi 4 belgi). Admin'da **ro'yxatdan o'tkazilmagan** |
| `src/services/manual_debt.py` | `create_manual_debt` / `update_manual_debt` / `delete_manual_debt` — har biri `transaction.atomic`, `CustomerDebt` qatori `select_for_update()` bilan (yo'q bo'lsa 0 bilan yaratiladi); kamaytirish/o'chirish balansni 0 dan pastga tushirsa `ValidationError` (o'zbekcha) |
| `src/services/telegram.py` | `get_telegram_bot_token()` (bazadan, kesh yo'q — gunicorn worker'lari eski tokenni ushlab qolmasin), `check_telegram_token()` (`getMe`, `timeout=5`; token javob matnida yo'q), `TOKEN_RE` |
| `src/apps/core/forms/payments/manual_debt.py` | `CustomerManualDebtForm` — `customer` (tahrirda `disabled`), `amount` (> 0), `debt_date` (majburiy, kelajak emas, yangi qatorda bugun), `note` (strip, bo'sh emas); tahrirda balans tekshiruvi (lock'siz, servis lock ostida qaytadan tekshiradi) |
| `src/apps/core/forms/settings.py` | `TelegramSettingsForm` — `PasswordInput(render_value=False)`; bo'sh → `None` (token o'zgarmaydi), aks holda regex `^\d{6,12}:[A-Za-z0-9_-]{30,}$` |
| `src/apps/core/views/payments/manual_debt.py` | `ManualDebtListView` (`select_related("customer", "created_by")`, `paginate_by = 15`, filtr, `aggregate(Sum)` jami), `create_/update_/delete_manual_debt_view` (delete — `@require_POST`), `messages` o'zbekcha, PRG |
| `src/apps/core/views/settings.py` | `telegram_settings_view` — faqat `is_superuser` (aks holda xabar + `home`); `action=save` (lock ostida saqlash, `modified_by`) / `action=check` (`getMe`); har POST'dan keyin redirect |
| `src/apps/core/urls/settings.py` | `settings/telegram` → `telegram-settings`; `src/api/include_routers.py` ga `path("settings/", ...)` |
| `templates/pages/payments/manual_debt/list.html`, `form.html` | `payments/customer/list.html` / `form.html` nusxasi (JS'siz); o'chirish — `<form method="post">` + `csrf_token` + `confirm()`; jami — `text-end text-primary fw-bold` (buyurtma formasidagi "Jami" uslubi) |
| `templates/pages/settings/telegram.html` | Maskalangan token yoki "Kiritilmagan", oxirgi o'zgarish sanasi/foydalanuvchisi, parol maydoni, "Saqlash" va "Tekshirish" tugmalari |
| `src/core/migrations/0014_customermanualdebt.py` | `CreateModel` + 2 indeks (`manual_debt_customer_date_idx`, `manual_debt_date_idx`) + `CHECK amount > 0` (`manual_debt_amount_gt_0`) |
| `src/core/migrations/0015_telegramsettings.py` | `CreateModel` + `UNIQUE(singleton_key)` (`telegram_settings_singleton`) + `CHECK singleton_key = 1` (`telegram_settings_key_is_1`) |
| `src/core/migrations/0016_telegramsettings_seed.py` | Data: bitta qator yaratadi; `os.environ["API_TOKEN"]` bo'lsa **va** bot token formatiga mos kelsa `bot_token` ga ko'chiradi (`.env.dev` `read_env` orqali `os.environ` ga tushadi). Reverse — qatorni o'chiradi |
| `src/apps/tests/test_manual_debt.py` (17), `src/apps/tests/test_telegram_settings.py` (9) | 9.4 ga qarang |

### 9.3. O'zgartirilgan fayllar (har biri bir qator)

- `src/core/models/debt.py` — `CustomerManualDebt` (`customer` PROTECT `related_name="manual_debts"`, `amount` 15,2 `MinValueValidator(0.01)`, `debt_date`, `note` 500; hamma maydonda `verbose_name` + o'zbekcha `help_text`; `ordering = ["-debt_date", "-id"]`).
- `src/core/models/__init__.py` — `settings` moduli eksporti.
- `src/core/admin/debts.py` — `CustomerManualDebtAdmin`: faqat o'qish (`has_add/change/delete_permission` → `False`), `list_select_related`.
- `src/mobile_api/debts/services.py` — `sum_manual_debts()` (bitta `aggregate` + `Coalesce`); `sync_customer_debt` endi `buyurtmalar qarzi + mobil tuzatishlar + qo'lda qarzlar`. Aks holda mobil ilovadagi har bir to'lov/tuzatish qo'lda qarzlarni 0 ga tushirardi.
- `src/apps/core/filters/payment.py` — `ManualDebtFilter` (`customer`, `debt_date_after`, `debt_date_before`), `PaymentFilter` widget uslubi.
- `src/apps/core/urls/payments.py` — 4 ta `manual-debt/...` route.
- `src/apps/core/views/customers/customer.py` — `CustomerDetailView.get_context_data`: `manual_debts` (bitta so'rov, `select_related("created_by")`, oxirgi 20).
- `templates/pages/customers/customer/detail.html` — "Qo'lda qo'shilgan qarzlar" kartasi (mavjud jadval markup nusxasi).
- `templates/pages/payments/customer/form.html` — faqat label matni: "Eski qarz" → "Eski / qo'lda qo'shilgan qarz".
- `templates/widgets/sidebar.html` — "To'lovlar" ichida "Qo'lda qarz" (haridor to'lovlaridan keyin); pastda `{% if request.user.is_superuser %}` bilan "Sozlamalar" (`/settings/telegram`). Eski `{# #}` izohlariga tegilmadi, yangisi qo'shilmadi.
- `config/settings/development.py` — `API_TOKEN = env("API_TOKEN")` **olib tashlandi** (`grep -rn API_TOKEN src config` → faqat seed migratsiya).
- `src/apps/core/forms/payments/__init__.py`, `views/payments/__init__.py`, `forms/__init__.py`, `views/__init__.py` — yangi modullar eksporti.
- `src/apps/tests/base.py` — fixture'ga ikkinchi haridor (`customer2`) va uning qo'lda qarzi (`manual_debt`, 15 000) — asosiy haridor balansi eski testlar uchun o'zgarmadi.
- `src/apps/tests/test_web_views.py` — smoke ro'yxatiga `manual-debt-update`/`manual-debt-delete` pk'lari, `manual-debt-delete` → 405 (faqat POST), 404 ro'yxatiga `/payments/manual-debt/update/999999`.

### 9.4. Testlar

`python manage.py test src` → **144 test, OK** (118 eski + 26 yangi). Telegram testlari `requests.get` ni `mock` qiladi — haqiqiy Telegram API chaqirilmaydi; tokenlar soxta (`123456789:AAAA…`).

`test_manual_debt.py` (17): `increases_customer_debt`, `creates_customer_debt_row_if_missing`, `requires_date`, `date_cannot_be_in_future`, `requires_note`, `amount_must_be_positive` (forma + DB `CHECK`), `edit_changes_balance_by_difference`, `edit_cannot_change_customer`, `decrease_below_zero_is_rejected` (forma + servis), `delete_reverses_balance`, `delete_after_payment_is_rejected` (view + servis), `delete_requires_post`, `can_be_paid_with_old_debt_payment` (limit ham), `list_filter_by_customer_and_date` (jami bilan), `pages_require_login`, `customer_detail_shows_manual_debts_without_n_plus_1` (1 qator → **8** so'rov, 5 qator → 8), `mobile_sync_keeps_manual_debts`.

`test_telegram_settings.py` (9): `page_superuser_only`, `page_never_shows_full_token`, `token_save_valid`, `token_invalid_format_rejected`, `empty_input_keeps_old_token`, `check_success`, `check_network_error_message` (+ `ok:false` + token yo'q), `settings_is_singleton`, `get_telegram_bot_token_returns_empty_when_not_set`.

### 9.5. Client dump nusxasidagi natija (`ekopen_verify4`, ish oxirida o'chirildi)

- `repair_migration_history` → `History repaired.`; `migrate --plan` → `CLIENT_SETUP.md` 8-qadamdagi **18** migratsiya, shu tartibda (15 eski + `core.0014`, `core.0015`, `core.0016`); `migrate` → 18 ta `OK`; `showmigrations` da `[ ]` yo'q; `makemigrations --check` → `No changes detected`.
- Baza: 85 haridor, 85 qarz qatori, 139 ombor qatori, 0 buyurtma, 0 to'lov.
- Haridor #1 (qarz **0**) → qo'lda qarz 150 000 (bugungi sana, izoh) → `CustomerDebt` **150 000**; "Eski qarz" bilan 50 000 to'lov → **100 000**, `PaymentHistory`: `manual`, `old_debt=True`, 50 000 — 1 ta; qo'lda qarzni o'chirish → **rad etildi** ("Bu qarzni o'chirib bo'lmaydi: haridor uni qisman yoki to'liq to'lagan."), qator joyida, qarz 100 000.
- Haridor sahifasi (`/customers/1`) → 200, "Qo'lda qo'shilgan qarzlar" bloki va izoh ko'rinadi; ro'yxat sahifasi → 200, "Jami: 150,000.00 so'm".
- Telegram sahifasi: soxta (formati to'g'ri) token saqlandi → "Token saqlandi"; bazada aynan shu token; sahifada to'liq token **yo'q**, faqat `••••••••` + oxirgi 4 belgi. Seed migratsiyasi developer `.env.dev` dagi eski tokenni qatorga ko'chirgan edi (client kompyuterida ham shunday bo'ladi — shuning uchun 6-qadamda yangi token qo'yish aytilgan).
- Dump'da superuser bo'lmagan foydalanuvchi yo'q — "faqat administrator" qoidasi testda (`test_telegram_page_superuser_only`) tekshirilgan.

### 9.6. Promptdagi faktlardan farq qilgan joylar

- Servislar `src/core/services/` da emas, **`src/services/`** da (`doc_order_service.py` bilan yonma-yon) — yangi ikkita servis ham shu yerga qo'yildi.
- `API_TOKEN` haqiqatan ham faqat `config/settings/development.py` da o'qilardi, boshqa hech qayerda ishlatilmagan (Telegram'ga xabar yuboradigan kod loyihada yo'q).
- `sync_customer_debt` jami qarzni `sum(DocOrder.debt_amount, is_completed=True) + sum(DebtAdjustment.amount)` dan hisoblaydi va **web'dagi "Eski qarz" to'lovlarini hisobga olmaydi** (ular faqat `CustomerDebt.total_debt` ni kamaytiradi, buyurtma `debt_amount` iga tegmaydi). Shu sababli mobil ilovadan to'lov/tuzatish qilinganda web'dagi "eski qarz" to'lovlari (endi — qo'lda qarzga qilingan to'lovlar ham) qayta "tiklanadi". Bu **avvaldan bor** muammo, bu vazifada o'zgartirilmadi — egasi qaror qilishi kerak.
- Mobil modulda o'xshash `DebtAdjustment` (summa + izoh, sana yo'q) bor — u faqat mobil API orqali ishlaydi, web'da ko'rinmaydi; qo'lda qarz undan alohida saqlanadi.
- `Customer` yaratilganda signal (`src/core/signals/customer.py`) darhol `CustomerDebt` qatorini (0) yaratadi — shuning uchun "qator yo'q bo'lsa yaratish" yo'li faqat qator qo'lda o'chirilgan eski ma'lumot uchun ishlaydi (testda shu holat sun'iy yaratilgan).
- Haridor sahifasida mavjud N+1 (`order.doc_order` to'lovlar tarixida, VIEW_AUDIT #21) o'zgartirilmadi; yangi blok so'rov sonini oshirmaydi.

---

## 10. Telegram orqali yuk xati, oylik grafik, mobil API yopildi, qo'lda qarz faqat o'chiriladi

Branch: **`feature/telegram-waybill`** → `main` ga `--no-ff` bilan merge qilindi · Sana: 2026-09-22

Dizayn o'zgarmadi: yangi tugma "Yuk xatini olish" tugmasining markup/klasslari nusxasi, qabul qiluvchilar jadvali
`payments/manual_debt/list.html` jadvalining nusxasi. Mavjud migratsiya fayllariga tegilmadi; 1 ta yangi `core`
migratsiyasi (`makemigrations --check` → `No changes detected`). Shablonlarda `{# #}` / `{% comment %}` yo'q.

### 10.1. Commitlar

| Commit | Faza | Nima |
|---|---|---|
| `d24a934` | 1 (F2) | `fix(reports): monthly and category sales charts call existing /api/report/sales/ routes` |
| `0a92d48` | 2 (F4) | `feat(payments): manual debt is delete-only, delete always subtracts the amount` |
| `b7d8909` | 3 (F3) | `feat(api): mobile routes off by default behind MOBILE_API_ENABLED` |
| `6551205` | 4–6 (F1) | `feat(settings): TelegramRecipient model and recipients panel, telegram send/status services` |
| `a6e8c80` | 7 (F1) | `feat(api): telegram status endpoint and send-waybill-telegram endpoint, waybill pdf helper` |
| `19a6925` | 8 (F1) | `feat(orders): Telegramga yuborish button on order form and list, enabled only when online` |
| `a1d00d6` | 9 | `test: telegram waybill sending, recipients panel, status and safety (18 tests)` |
| — | 10 | Commit yo'q: client dump nusxasida (`ekopen_verify5`) tekshiruv (10.5) |
| oxirgi | 11 | `docs: telegram waybill, monthly chart, mobile api off, manual debt delete-only` (shu bo'lim, `CLIENT_SETUP.md`, `VIEW_AUDIT.md`) |

### 10.2. Yangi fayllar (har biri bir qator)

| Fayl | Vazifasi |
|---|---|
| `src/core/models/settings.py` → `TelegramRecipient` | `name`, `chat_id` (`BigIntegerField`, `unique`), `is_active`; `db_table="telegram_recipients"`, `ordering=["name","id"]`, indeks `tg_recipient_active_idx`; hamma maydonda `verbose_name` + o'zbekcha `help_text`; admin'da ro'yxatdan o'tkazilmagan |
| `src/core/migrations/0017_telegramrecipient.py` | `CreateModel` + indeks (faqat `makemigrations core --name telegramrecipient` bilan) |
| `src/services/telegram.py` (kengaytirildi) | `is_telegram_reachable()` (`GET https://api.telegram.org`, `timeout=3`, har qanday HTTP javob → `True`, `RequestException` → `False`; kesh kaliti `telegram_reachable`, 30 s), `telegram_status()` (`online/configured/recipients/reason`), `send_text()`, `send_document()` (`sendDocument`, fayl `with open(...,"rb")`, `timeout=(5, 20)`), xato → **faqat** qat'iy o'zbekcha matnlar (401/403/400 "chat not found"/413/boshqa HTTP/tarmoq); tarmoq xatosida kesh kaliti o'chiriladi; `build_waybill_caption()` (oddiy matn, ≤1024, raqamlar bo'sh joy bilan: `70 000.00`), `format_money()` |
| `src/services/waybill.py` | `ensure_waybill_pdf(order, request)` — `generate_pdf` + `order.save()` (avvalgi view bilan bir xil chaqiruv), `waybill_file_path()` — `/media/docs/x.pdf` / `docs/x.pdf` / MEDIA_ROOT ichidagi absolyut yo'lni `MEDIA_ROOT` ostidagi faylga aylantiradi, `normpath` + `commonpath` tekshiruvi, tashqariga chiqsa yoki fayl bo'lmasa `FileNotFoundError("Yuk xati fayli topilmadi.")` |
| `src/apps/core/api/view/telegram.py`, `src/apps/core/api/urls/telegram.py` | `GET /api/telegram/status/` (`IsAuthenticated`) → `telegram_status()` |
| `src/apps/tests/test_telegram_waybill.py` (18), `src/apps/tests/test_reports_template.py` (1) | 10.4 ga qarang |

### 10.3. O'zgartirilgan fayllar (har biri bir qator)

- `templates/pages/reports/sales.html` — `/api/report/sale/month/` → `/api/report/sales/month/` **va** `/api/report/sale/category/` → `/api/report/sales/category/` (ikkalasi ham 404 berar edi; testda shablondagi har bir `/api/...` manzil `resolve()` bilan tekshiriladi).
- `src/services/manual_debt.py` — `update_manual_debt` **o'chirildi**; `delete_manual_debt` qatorni `select_for_update().select_related("customer")` bilan yuklaydi, `get_locked_customer_debt(manual_debt.customer)` ga **obyekt** beradi (ilgari `customer_id` — qator yo'q bo'lsa `create(customer=<int>)` yiqilardi), summani **har doim** ayiradi, yangi jami qarzni qaytaradi.
- `src/apps/core/views/payments/manual_debt.py` — `update_manual_debt_view` o'chirildi; delete: "Qarz o'chirildi" + jami 0 dan past bo'lsa `messages.warning` ("Diqqat: haridor balansida … so'm ortiqcha to'lov qoldi.", `alert-warning` bilan chiqadi).
- `src/apps/core/urls/payments.py` — `manual-debt/update/<pk>` route olib tashlandi. `templates/pages/payments/manual_debt/list.html` — qalamcha havolasi olib tashlandi; `form.html` — faqat "Yangi qarz"; `forms/payments/manual_debt.py` — `instance.pk` tarmog'i olib tashlandi.
- `config/settings/development.py` — `MOBILE_API_ENABLED = env.bool("MOBILE_API_ENABLED", default=False)`; `src/api/include_routers.py` — `api/mobile/` faqat `settings.MOBILE_API_ENABLED` bo'lsa ulanadi (`src.mobile_api` `INSTALLED_APPS` da qoladi, jadval va migratsiyalar joyida).
- `src/mobile_api/auth/tests.py`, `debts/tests.py`, `orders/tests.py`, `pagination_tests.py` — har bir test klassi `@unittest.skipUnless(settings.MOBILE_API_ENABLED, ...)`.
- `src/apps/tests/test_web_views.py` — `/api/mobile/...` 401 ro'yxatidan olib tashlandi; `test_mobile_login_and_refresh_are_public` `skipUnless`; yangi `test_mobile_api_is_closed_by_default` (login POST va 3 ta GET → 404, login bilan ham 404; `skipIf` yoqilgan bo'lsa); `manual-debt-update` pk va 404 ro'yxatidan olib tashlandi.
- `src/apps/tests/test_manual_debt.py` — tahrirlash va "to'langan qarzni o'chirish rad etiladi" testlari o'chirildi; yangi: `test_manual_debt_has_no_edit_route`, `test_manual_debt_delete_after_partial_payment_subtracts_amount` (150 000 → 50 000 to'lov → o'chirish → **−50 000**, sariq ogohlantirish), `test_manual_debt_delete_works_when_debt_row_missing`.
- `src/apps/core/forms/settings.py` — `TelegramRecipientForm` (`name` strip/majburiy → "Ism majburiy.", `chat_id` `abs ≥ 1` → "Telegram ID noto'g'ri.", takror → "Bu ID allaqachon qo'shilgan.").
- `src/apps/core/views/settings.py` — `add_recipient` / `toggle_recipient` / `delete_recipient` / `test_recipient` POST amallari (`recipient_id` → `get_object_or_404`), har doim redirect; `test_recipient` oflaynda "Kompyuterda internet yo'q.", aks holda `send_text` "Ekopen CRM: sinov xabari"; GET kontekstda `recipients`, `recipient_form`, `is_online`.
- `templates/pages/settings/telegram.html` — "Qabul qiluvchilar" bloki: jadval (Ism, Telegram ID, Holati, Sinov / Yoqish–O'chirib qo'yish / savatcha `confirm()`), har amal alohida POST forma + `csrf_token` + yashirin `recipient_id`; pastda qo'shish formasi; yordam qatori (`/start`, `@userinfobot`).
- `src/apps/documents/api/views/sales/sale.py` — `GetWaybillDocument` endi `ensure_waybill_pdf` ni chaqiradi (javob o'zgarmadi: `{"waybill_path": "/media/docs/waybill_YX-0001.pdf"}`); yangi `SendWaybillTelegramAPIView` (`POST /api/sales/send-waybill-telegram/<id>`, `IsAuthenticated`, session+CSRF): yakunlanmagan → 400; `reason` bo'lsa → 400 (oflayn → **503**); PDF yaratiladi, fayl `MEDIA_ROOT` ichida tekshiriladi; har faol qabul qiluvchiga `send_document`; `{"sent": [...], "failed": [{"name","error"}]}` → 200, hech kimga → **502** + `"detail": "Hech kimga yuborilmadi."`. Yuborish sinxron — gunicorn `--timeout 120`.
- `src/apps/documents/api/urls/sale.py` — `send-waybill-telegram/<int:id>`; `src/apps/core/api/urls/base.py` — `telegram/`.
- `templates/pages/documents/order/form.html`, `list.html` — "Telegramga yuborish" tugmasi (faqat `status == "completed"`, "Yuk xatini olish" yonida, `js-send-telegram`, `data-order-id`, boshida `disabled`); jQuery: `refreshTelegramButtons()` (`/api/telegram/status/`; `online && configured && recipients > 0` → yoqadi, aks holda `title` = sabab; server javob bermasa "Server bilan aloqa yo'q"), sahifa ochilganda + `window` `online`/`offline` (oflaynda darhol "Kompyuterda internet yo'q") + har 60 s; bosilganda "Yuborilmoqda...", `X-CSRFToken` (`getCookie('csrftoken')`, `list.html` da zaxira sifatida yashirin `#telegram-csrf`), natija `alert()` ("Yuborildi: …" / `detail`). Ikkala sahifa JS'i `node --check` dan o'tdi.
- `CLIENT_SETUP.md` — 4, 6, 8, 9, 10, 11, 13-qadamlar; `VIEW_AUDIT.md` — yangi route'lar, o'chirilgan route, mobil belgisi.

### 10.4. Testlar

`python manage.py test src` → **163 test, OK (skipped=23)**: 144 eski − 4 o'chirilgan (tahrirlash/rad etish) + 3 qo'lda qarz + 1 hisobot shabloni + 1 mobil yopiq + 18 Telegram. 23 ta skip — mobil API testlari (`MOBILE_API_ENABLED=False`).
`MOBILE_API_ENABLED=True python manage.py test src.mobile_api src.apps.tests.test_web_views.ApiPermissionTests` → **26 test, OK (skipped=1)** — mobil testlar yoqilganda hammasi o'tadi (skip — `test_mobile_api_is_closed_by_default`).
Telegram testlari `requests.get` / `requests.post` ni mock qiladi; tokenlar soxta; `test_send_waybill_error_text_never_contains_token` — tarmoq xatosi matnida token bo'lsa ham javobga tushmaydi.

`test_telegram_waybill.py` (18): `recipient_add_toggle_delete_superuser_only`, `recipient_duplicate_chat_id_rejected`, `recipient_invalid_chat_id_rejected`, `status_offline_when_telegram_unreachable`, `status_reasons_token_and_recipients`, `status_is_cached_30_seconds`, `send_waybill_requires_completed_order`, `send_waybill_offline_returns_503`, `send_waybill_sends_pdf_to_all_active_recipients`, `send_waybill_partial_failure_reports_names`, `send_waybill_all_failed_returns_502`, `send_waybill_error_text_never_contains_token`, `send_waybill_requires_login_and_csrf`, `get_waybill_endpoint_unchanged`, `waybill_path_cannot_escape_media_root`, `caption_contains_order_data`, `order_pages_contain_telegram_button_only_for_completed_orders`, `test_message_to_recipient`.

### 10.5. Client dump nusxasidagi natija (`ekopen_verify5`, ish oxirida o'chirildi)

- `psql -f 10_09_2026_ekopen.sql` → tiklandi (`transaction_timeout` xatosi kutilganidek); `repair_migration_history` → `History repaired.`; `migrate --plan` → 18 ta ma'lum migratsiya **+ `core.0017_telegramrecipient`** (`core.0016` dan keyin, `documents.0010` dan oldin), boshqa hech narsa; `migrate` → 19 ta `OK`; `showmigrations` da `[ ]` yo'q; `makemigrations --check` → `No changes detected`.
- Baza: 85 haridor, 85 qarz qatori, 0 buyurtma, 2 foydalanuvchi (superuser `admin`). Seed migratsiya `.env.dev` dagi eski tokenni ko'chirgan edi — nusxada soxta tokenga almashtirildi (hech qayerda chiqarilmadi).
- Panel: "Ega" (111) va "Sherik" (222) qo'shildi, Sherik o'chirib qo'yildi → `[('Ega',111,True),('Sherik',222,False)]`; sahifa 200, to'liq token sahifada **yo'q**.
- Buyurtma `YX-0001` yakunlandi (jami 70 000, to'langan 10 000, ombor 45 → 44). `requests` mock bilan: status `{"online": true, "configured": true, "recipients": 1, "reason": ""}`; `POST send-waybill-telegram` → **200** `{"sent": ["Ega"], "failed": []}`; `sendDocument` **1 marta** (chat_id 111, fayl `waybill_YX-0001.pdf`); PDF diskda (35 701 bayt), `waybill_path = /media/docs/waybill_YX-0001.pdf`; caption: `Yuk xati YX-0001 / Haridor: … / Sana: 22.09.2026 / Jami: 70 000.00 so'm / To'landi: 10 000.00 so'm / Qarz: 60 000.00 so'm`.
- `requests.get` yiqilganda: status `online: false`, `reason: "Kompyuterda internet yo'q"`; send → **503**, `sendDocument` chaqirilmadi.
- `/api/report/sales/month/` → 200 (1 oy); eski `/api/report/sale/month/` → 404; `/reports/sales/` sahifasi to'g'ri manzilni ishlatadi.
- `/api/mobile/auth/login/` → **404**, `/api/mobile/dashboard/` → 404.
- Sotuvlar ro'yxati va buyurtma formasi → 200, har birida 1 ta "Telegramga yuborish" tugmasi (yakunlangan buyurtma uchun).
- Haridor #2: qo'lda qarz 150 000 → "Eski qarz" bilan 50 000 to'lov → 100 000 → qatorni o'chirish → **−50 000**; xabarlar: "Qarz o'chirildi | Diqqat: haridor balansida 50000.00 so'm ortiqcha to'lov qoldi."; `/payments/manual-debt/update/<pk>` → 404.

### 10.6. Promptdagi faktlardan farq qilgan joylar

- `sales.html` da **ikkita** noto'g'ri manzil bor edi: `sale/month/` **va** `sale/category/` (ikkalasi 404). Faqat birini tuzatish 1.3-testni yiqitardi — ikkalasi tuzatildi.
- `generate_pdf` **URL** qaytaradi (`os.path.join(MEDIA_URL, "docs/waybill_YX-0001.pdf")` → `/media/docs/waybill_YX-0001.pdf`), fayl `MEDIA_ROOT/docs/` da. `DocOrder.save()` `payment_status` ni qayta hisoblaydi va `waybill_number` bo'sh bo'lsa beradi — shuning uchun `ensure_waybill_pdf` avvalgi view kabi to'liq `order.save()` ni ishlatadi (`update_fields` emas).
- CSRF: shablonlarda faqat `warehouse/list.html` AJAX POST qiladi — `getCookie('csrftoken')` + `X-CSRFToken` sarlavhasi; xuddi shu usul nusxalandi. AJAX natijalari saytda `alert()` bilan ko'rsatiladi (toast yo'q).
- Web kod mobil servislarni **ishlatmaydi**: `grep -rn mobile_api src/apps src/services config` → faqat `config/settings/development.py` (`INSTALLED_APPS`) va `src/apps/tests/test_manual_debt.py` (`sync_customer_debt` ni to'g'ridan-to'g'ri chaqiradigan test, route emas). Web yo'llarida `sync_customer_debt` chaqirilmaydi.
- `Customer.get_full_name` — **property** (metod emas); caption'da shunga mos ishlatildi.
- Sahifalar jQuery'ni **`ajax.googleapis.com` CDN'dan** yuklaydi (`home.html` da lokal jQuery yo'q). Internet yo'q bo'lganda jQuery umuman yuklanmaydi → "Telegramga yuborish" tugmasi boshlang'ich `disabled` holatida qoladi (kutilgan natija), lekin "Yuk xatini olish" ham ishlamaydi — bu **avvaldan bor** holat, o'zgartirilmadi (egasi qaror qiladi: jQuery'ni `static/` ga ko'chirish).
- `test_web_views` da `/api/mobile/...` 401 kutilmalari bor edi — mobil yopilgani uchun 404 ro'yxatiga ko'chirildi; `pagination_tests.py` (nomi `test*.py` emas, `manage.py test` ishga tushirmaydi) ham `skipUnless` oldi.

---

## 11. Tailwind + DaisyUI, lokal fayllar, yengillashtirish

Branch: **`feature/tailwind-daisyui-perf`** · Sana: 2026-09-23 · Maqsad: 8 GB RAM'li zaif noutbukda sayt yengil va **internetsiz** to'liq ishlashi.

### 11.1. Nima qilindi (fazalar bo'yicha)

| Faza | Nima | Commit |
|---|---|---|
| 0–1 | Inventar; `tools/ui_check.py` (Playwright, tizim Chrome'ida ham ishlaydi), `tools/perf_pages.py`, `tools/seed_ui_data.py`, `requirements-dev.txt` | `1f8b846` |
| 2 | jQuery 3.7.1, Chart.js 4.5.1, bootstrap-icons 1.13.1 — `static/vendor/<lib>/<ver>/` + LICENSE; CDN havolalari o'chirildi; jQuery bir marta `base.html` da; `test_no_external_urls_in_ui` | `f59a706` |
| 3 | Tailwind CSS 4.3.3 standalone CLI + DaisyUI 5.7.43 standalone plugin; `frontend/app.css` (`ekopen` mavzusi), `scripts/build_css.sh`, `static/css/app.css` **git'da**; README "CSS build" | `0e8d767` |
| 4 | `base.html`, `home.html` (DaisyUI `drawer lg:drawer-open`), sidebar (o'sha bandlar, o'sha tartib, faol band belgilanadi), navbar, `messages`/`pagination`/`form` widgetlari, login; Django forma va filter widget klasslari `form-control` → `input input-bordered w-full` / `select select-bordered w-full` / `checkbox` (faqat ko'rinish) | `5e2925c` |
| 5 | Sahifalar 1:1 DaisyUI'ga: dashboard `af35cb8`, haridorlar `f5ec48c`, mahsulot/kategoriya/o'lchov `ae69068`, ombor `06bb0d7`, sotuv `9e76dae`, sotuv qaytarish `2ba2fa4`, xarid + xarid qaytarish `32dd608`, to'lovlar `1ccb578`, hisobotlar `d726f85`, sozlamalar `2a3cd46` | (10 commit) |
| 6 | Bootstrap CSS/JS va `dashboard.css` o'chirildi; DaisyUI faqat ishlatiladigan komponentlar bilan (`include:`) | `7869b37`, `6f589a9` |
| 6+ | bootstrap-icons **subset**: 27 ta ikonka, shrift 134 KB → 3 KB (`scripts/build_icons.py`, `static/css/icons.css`, `static/fonts/bootstrap-icons-subset.woff2`) | `a28aa66` |
| 7 | `CompressedManifestStaticFilesStorage` (hash'langan fayl nomlari, 1 yil kesh); testlarda oddiy storage; Chart.js'dan `sourceMappingURL` izohi olib tashlandi | `51792ec` |
| 8 | N+1 tuzatildi: haridorlar ro'yxati 34 → 4, haridor hisoboti 178 → 6, savdo hisoboti 69 → 15 so'rov (`assertNumQueries` testlari); `CONN_MAX_AGE=60`, `CONN_HEALTH_CHECKS`; `debug_toolbar` faqat `DEBUG=True`; ishlab chiqarishda `WARNING` log | `19b08c9` |
| 9 | `entrypoint.sh`: `collectstatic` faqat static o'zgarganda (hash), gunicorn `--workers 2 --threads 4 --worker-class gthread --timeout 120 --max-requests 1000`; `Dockerfile`: `PYTHONDONTWRITEBYTECODE` typo, `gunicorn==23.0.0` `requirements.txt` da; `docker-compose.yml`: `mem_limit`, log rotatsiya, `db` healthcheck + sozlamalar, `depends_on: service_healthy` | `88e37c9` |
| git | `asserts/` (collectstatic natijasi) endi git'da emas | keyingi commit |

Shablon o'zgarishlarida barcha `id`, `name`, `for`, `data-*`, `js-*` hook'lar, formset prefikslari va URL'lar saqlandi. Sotuv/qaytarish formalaridagi JS `closest('.col-md-4')` o'rniga `closest('.js-cell')` ishlatadi (yangi hook). Bootstrap modal → `<dialog class="modal">`, offcanvas → `<dialog class="modal modal-end">`, accordion → `<details class="collapse">`, collapse (sidebar) → `<details>`. Tashqi manzil, Google Fonts, CDN — **yo'q** (`test_no_external_urls_in_ui`).

### 11.2. Oldin / keyin (sovuq yuklash, Chrome headless, `DEBUG=False`, client dump nusxasi `ekopen_ui`)

| Sahifa | So'rovlar | Jami KB | CSS+JS+font KB | DOMContentLoaded ms | SQL so'rovlar | Server ms |
|---|---|---|---|---|---|---|
| Login | 5 → 5 | 126 → 75 | 91 → 40 | 520 → 132 | 2 → 2 | 2.5 → 2.2 |
| Bosh sahifa | 12 → 7 | 406 → 128 | 366 → 103 | 1312 → 142 | 12 → 12 | 14.9 → 8.8 |
| Sotuvlar ro'yxati | 11 → 6 | 338 → 70 | 295 → 43 | 545 → 144 | 6 → 6 | 20.9 → 9.7 |
| Sotuv formasi | 10 → 5 | 341 → 73 | 296 → 43 | 521 → 121 | 4 → 4 | 4.7 → 3.0 |
| To'lov formasi | 11 → 6 | 340 → 73 | 295 → 43 | 513 → 121 | 2 → 2 | 1.8 → 1.5 |
| Ombor ro'yxati | 10 → 5 | 347 → 79 | 295 → 43 | 547 → 131 | 5 → 5 | 14.3 → 10.9 |
| Savdo hisoboti | 13 → 8 | 451 → 176 | 366 → 103 | 627 → 166 | 69 → 15 | 80.7 → 28.5 |

- Oflayn (internetsiz) tekshiruv: **oldin 43 sahifadan 40 tasi buzilgan** (har birida 4–6 yuklanmagan fayl, 5–8 console xato: jQuery, Chart.js, ikonkalar CDN'dan), **keyin 0 ta**. Onlayn tashqi so'rovlar: 199 → 0.
- Har bir sahifa: 0 console xato, 0 muvaffaqiyatsiz so'rov, 0 tashqi so'rov (istisno: `/document/sales/test/waybill/<pk>` — PDF shabloni, brauzerning o'zi `favicon.ico` so'raydi va 404 oladi; shablon o'zgartirilmadi).
- `static/css/app.css` — 99 KB (gzip ~13 KB); ilgari `bootstrap.min.css` 232 KB + `bootstrap.bundle.min.js` 80 KB + CDN'lar.
- Kalit JS oqimlari brauzerda avtomatik tekshirildi (onlayn va oflayn): kategoriya → mahsulot ro'yxati, "+" bilan qator qo'shish, takroriy mahsulot bloklanadi, yakunlangan buyurtmada "Telegramga yuborish" bor, qaytarishda buyurtma raqami → mahsulotlar, to'lov formasida haridor → buyurtmalar.
- `/docs/` va `/swagger/` (DRF API hujjatlari, UI emas) o'lchandi lekin qabul mezoniga kirmaydi: redoc o'z logotipini `cdn.redoc.ly` dan so'raydi.

### 11.3. Promptdagi faktlardan farq qilgan joylar

- `user.theme` web shablonlarda ishlatilmaydi (faqat mobil API serializer) — bitta DaisyUI mavzusi.
- `static/js/dashboard.js` har sahifada mavjud bo'lmagan `#myChart` ni chizmoqchi bo'lib console xato berardi — o'chirildi.
- Sotuv formasida `fill_full_amount` tugmasi bo'lmagan sahifalarda `null.addEventListener` JS xatosi bor edi — tuzatildi.
- `debug_toolbar` hech qachon yoqilmagan edi (app ro'yxatida yo'q), lekin `urls.py` uni shartsiz import qilardi — endi faqat `DEBUG=True` da.
- DaisyUI standalone plugin `include:` ro'yxati komponent nomlarini ishlatadi (`button`, `btn` emas) va `base` elementlarni (`properties`, `rootcolor`, `svg`...) ham filtrlaydi — ular ro'yxatga qo'shildi.
- Chart.js minified faylida `//# sourceMappingURL` bor — Manifest storage `.map` faylni topolmay yiqilardi; izoh qatori olib tashlandi.
- Dev mashinada Docker yo'q: Docker o'zgarishlari YAML tekshiruvi bilan chegaralandi (**Docker bilan tekshirilmagan**).

### 11.4. Testlar

`python manage.py test src` → **170 test, OK (skipped=23)**: 163 eski + `test_static_assets.py` (4: tashqi URL yo'q, vendor fayllar, ikonka CSS, `app.css` ≤ 150 KB, ikonka subset) + `test_page_queries.py` (3). `makemigrations --check --dry-run` → `No changes detected`.

---

## 12. UX'dan keyingi backend tuzatishlari (BUG-A … BUG-D)

Sana: 2026-09-23. `feature/ux-redesign` `main` ga qo'shildi (merge), keyin `fix/post-ux-backend` branchida UX ishi topgan 4 ta backend xatosi tuzatildi. **Yangi migratsiya yo'q**, model maydonlari o'zgarmadi, pul formulalari, ombor mantiqi va ruxsatlar o'zgarmadi.

### 12.1. Commitlar

- `3945cc3` **BUG-A** — sotuv yakunlangach ro'yxatga emas, shu sotuvning chek sahifasiga o'tadi (PDF va Telegram tugmalari darhol ko'rinadi), toast "Sotuv yakunlandi". Qoralama avvalgidek.
- `2b94a0d` **BUG-B** — yangi xaridning jami summasi yaratilganda darhol saqlanadi (`QuerySet.update`, chunki `DocPurchase.save()` `update_fields` bilan ham omborga yozish mantiqini ishga tushiradi); ro'yxatda endi 0 emas, haqiqiy summa.
- `26a55ad` **BUG-C** — server xatosida (boshqa kassir shu mahsulotni sotib qo'ygan, ortiqcha to'lov, noto'g'ri yuk xati) sotuv, xarid va sotuv qaytarish formasi tozalanmaydi: haridor, qatorlar, miqdorlar joyida, xato tegishli maydon ostida; bazaga hech narsa yozilmaydi. `DocOrderService` xato matnlari o'zbekcha.
- `8ffa915` **BUG-D** — haridor qidiruvi to'liq ism bo'yicha istalgan tartibda ("Valiyev Ali") va telefon bo'yicha ("90 123 45 67", "+998 90 123-45-67"); ko'pi bilan 30 ta (`?limit=`, ≤100), qarzdorlar birinchi, qarz bitta so'rovda (N+1 yo'q).
- `0f63429` — brauzerning o'z oynalari qolmadi: tasdiqlash oynasi (`widgets/confirm_dialog.html`) `base.html` da, login sahifasida ham; `window.confirm` zaxirasi o'rniga o'sha DaisyUI oyna JS'da yaratiladi; hamma `<form>` da `novalidate`.
- `2f75990` — `tools/ui_check.py`: sotuv oqimi chek sahifasini tekshiradi, yangi oqimlar (server xatosida qatorlar saqlanadi; haridorni "familiya ism" va telefon bilan topish); xatodan keyin kursor birinchi xato maydonida.

### 12.2. O'zgargan fayllar (har biri bir qator)

- `src/apps/documents/views/sale/order.py` — chek sahifasiga yo'naltirish; savepoint + bog'langan formani qayta ko'rsatish; `attach_order_error()`.
- `src/apps/documents/views/sale/order_return.py` — create/update xatoda formani qayta ko'rsatadi; xato qator yoki yuk xati maydoni ostida.
- `src/apps/documents/views/purchase/doc_purchase.py` — jami summa saqlanadi; xatoda forma qayta ko'rsatiladi.
- `src/apps/documents/forms/purchase/doc_purchase.py` — qator maydonlariga o'zbekcha nomlar (xato matni uchun).
- `src/services/doc_order_service.py` — o'zbekcha xato matnlari, xato qaysi qatorga tegishli ekanini bildiradi (`warehouse_id`).
- `src/documents/models/doc_order_return.py` — `fix_amounts()` xatolari qatorini bildiradi (faqat xato obyektiga atribut; maydon yo'q).
- `src/apps/core/api/view/customer.py`, `src/apps/core/api/serializers/customer.py` — yangi qidiruv, limit, tartib, qarz annotatsiyasi.
- `static/js/app.js` — `searchCustomers` soddalashdi; tasdiqlash oynasi zaxirasi DaisyUI.
- `static/js/doc-lines.js` — serverdan kelgan qator xatosi qator tahrirlanmaguncha ko'rinib turadi.
- `templates/pages/documents/{order,purchase,order-return}/form.html` — maydon xatolari, o'chirilgan qatorlar yashirin qoladi, yangi qaytarishda qatorlar saqlanadi.
- `templates/widgets/form_errors.html`, `templates/widgets/confirm_dialog.html` (yangi), `templates/base.html`, `templates/widgets/command_palette.html`, ro'yxat shablonlari (`novalidate`).
- `src/apps/tests/test_post_ux_backend.py` (yangi), `test_order_flows.py`, `test_remaining_bugs.py`.

### 12.3. Testlar va tekshiruv

- `python manage.py test src` → **188 test, OK (skipped=23)** (171 + 17 yangi). Eski redirect'ni tekshirgan 4 ta test yangi xatti-harakatga moslandi (302 → 200 va xato maydon ostida; ro'yxat → chek sahifasi).
- `makemigrations --check --dry-run` → `No changes detected`.
- `tools/ui_check.py` (`ekopen_ui`): 43 sahifa; online 1 ta ma'lum muammo (PDF test shablonidagi `favicon.ico` 404), oflayn 0; 9 ta oqim online va oflayn — hammasi OK.
- Client dump nusxasi `ekopen_check`: migratsiya rejasi `CLIENT_SETUP.md` dagi 19 ta bilan bir xil; sotuv → chek sahifasi; xarid → ro'yxatda 137,002.00; ombordan ko'p miqdor → forma qatorlari bilan qaytdi, xato miqdor ostida; "VALIYEV ERKIN" va "91 168 11 00" bilan haridor topildi. Baza o'chirildi.

---

## 13. Operator UX, 2-to'plam (`feature/backend-ux-batch2`, 2026-09-23)

Manba: `BACKEND_UX_TAKLIFLAR.md` bandlari 4, 6–11, 13, 15–18, 20. 12 (shtrix-kod), 14 (Excel), 19 (chegirma) — egasining
qarori bilan qilinmadi. "Haridor" → "Xaridor" nomi o'zgartirilmadi (egasi qaror qiladi).

### 13.1. Commitlar

| Commit | Band | Nima |
|---|---|---|
| `320f1b6` | 15 | Bosh sahifada "Bugun" qatori: bugungi savdo, bugun kelgan pul, muddati o'tgan qarzlar, kam qolgan mahsulot (har model uchun bitta `aggregate`); "Muddati o'tgan" filtri `due_date` bo'yicha; sana filtrlari oxirgi kunni ham oladi |
| `ae36c1b` | 9 | To'lov formasi `?customer=` / `?order=` bilan to'ldirilgan holda ochiladi; hamma "To'lov" tugmalari parametr bilan |
| `981a9c3` | 8 | `POST /api/customer/create/` + sotuv formasida "Yangi haridor" oynasi; telefon aniq mos kelsa bor haridor qaytadi; ism majburiy; `get_full_name` "None" yozmaydi |
| `86e79f9` | 6 | Omborxonada "Kategoriya" va "O'lchov" ustunlari, kategoriya filtri `product__category`, N+1 yo'q |
| `1f728c6` | 13 | `SortableListMixin` (`?o=`, har view'da ruxsat ro'yxati) — 6 ta ro'yxat, sarlavhalar filtr va sahifani saqlaydi |
| `6ca7dcd` | 7 | O'zbekcha standart xato xabarlari (`UzbekErrorsMixin`), toast'da xom lug'at yo'q, yagona JSON xato formati `{"detail", "fields"}`, `Ekopen.showErrors`; xarid qaytarishda xarid tanlanmasa 500 o'rniga maydon xatosi |
| `ee9d20e` | 4 | `complete_order_return()` servisi; qaytarish yaratish sahifasining o'zida yakunlanadi |
| `88227c3` | 10, 11, 16, 17, 18 | Top-haridorlar summa bo'yicha; login xatosi o'zbekcha; `CustomUser.__str__`; matn xatolari; `mb-3`; migratsiya `documents.0011_fix_choice_labels` |
| `f96cccc` | 20 | Yuk xati PDF'i sotuvdan keyin fonda tayyorlanadi, ma'lumot o'zgarmaguncha qayta ishlatiladi |
| `dd5558f`, `eafddf3` | — | Shablonlarda Django izohlari yo'q (test bilan); `app.css` va ikonkalar qayta yig'ildi |

### 13.2. Migratsiya

Bitta: `src/documents/migrations/0011_fix_choice_labels.py` — faqat 3 ta `AlterField` (`DocOrder.status`,
`payment_method`, `payment_status` choices yorliqlari: "Sotilgan", "Naqd pul", "Muddati o'tgan").
`sqlmigrate documents 0011` → uchalasi `(no-op)`, bazadagi qiymatlar (`completed`, `cash`, `overdue`) o'zgarmaydi.

### 13.3. Yangi fayllar

- `src/services/order_return.py` — `recalculate_order_return()`, `complete_order_return()`.
- `src/apps/core/views/mixins.py` — `SortableListMixin`, `money_difference()`.
- `src/apps/core/forms/base.py` — `UzbekErrorsMixin`, `FORM_ERROR_SUMMARY`.
- `src/apps/core/api/errors.py` — `error_response`, `form_error_response`, `json_error`, `uniform_exception_handler`, `UniformErrorsMixin`.
- `templates/widgets/customer_quick_create.html`, `templates/widgets/sort_th.html`.
- `src/apps/tests/test_backend_ux_batch2.py` — 32 test.

### 13.4. Testlar va tekshiruv

- `python manage.py test src` → **220 test, OK (skipped=23)** (188 + 32). Mavjud testlardan maydon xabarini toast'dan
  o'qiganlari (17 ta tekshiruv, 5 fayl) endi sahifadan o'qiydi (`shown_text()`); Telegram 502 javobi testiga `"fields": {}` qo'shildi.
- `makemigrations --check --dry-run` → `No changes detected` (0011 yaratilgandan keyin).
- `tools/ui_check.py` (`ekopen_ui`): 43 sahifa — online faqat ma'lum `favicon.ico` 404 (PDF test shabloni), oflayn 0;
  15 ta oqim (9 eski + 6 yangi: yangi haridor oynasi, ustun bo'yicha saralash, ombor narxi xatosi maydon ostida,
  qaytarishni yaratish sahifasida yakunlash, chek sahifasidan to'lov, fonda tayyorlangan yuk xati) online va oflayn OK.
- Client dump nusxasi `ekopen_check`: reja = `CLIENT_SETUP.md` dagi 19 ta + `documents.0011_fix_choice_labels`;
  bosh sahifa "Bugun" qatori; nomdosh KOSA / ORTA / QANOT kategoriya bo'yicha ajraladi; bir bosqichli qaytarish
  (bekor qilinadigan tranzaksiyada): ombor 62 → 63, qarz 500 000 → 250 000; saralash filtr va sahifa bilan. Baza o'chirildi.

### 13.5. Egasining so'rovi bo'yicha qo'shimcha tuzatishlar (`fix/batch2-followups`)

- **"Bugun kelgan pul"** — ikki marta sanalmaydi: yagona manba `PaymentHistory` (`payment`, manba `sale` + `manual`);
  `DocOrder.paid_amount` qo'shilmaydi, `return` qatorlari kirim emas. Kod o'zgarmadi, izoh aniqlashtirildi.
  Test: `test_today_paid_counts_a_sale_payment_once` (500 000 to'langan sotuv → aynan 500 000).
- **`/document/warehouse/update/<pk>`** dan `@csrf_exempt` olib tashlandi. Omborxona sahifasi `{% csrf_token %}`
  chiqaradi — busiz yangi sessiyada `csrftoken` cookie bo'lmay, narx saqlash 403 bo'lardi.
  Test: `test_warehouse_price_update_requires_csrf_token` (tokensiz 403, token bilan 200).
- **Top-haridorlar** `customer_id` bo'yicha guruhlanadi — `TopCustomerReportView` va hisobot sahifasidagi jadval
  (`report_customer`) ham. Test: `test_top_customers_grouped_by_customer_not_name`.
- Testlar: 223, OK (skipped=23). `ui_check`: 15 oqim online va oflayn OK; online faqat ma'lum `favicon.ico` 404.

---

## 14. Qorong'i tema (dark mode), login sahifasi, klaviatura belgilari (`feature/dark-mode`, 2026-09-23)

Yangi komponent qo'shilmadi; mavjud UI qorong'i temaga o'tkazildi.

- **Tema:** `frontend/app.css` — ikkinchi DaisyUI temasi `ekopen-dark` (`color-scheme: dark`). Sahifa foni `base-200`,
  panellar `base-100` (bir pog'ona ochroq), chegaralar `base-300` (fondan ochroq), matn ~92% yorug'lik. Asosiy rang
  (primary) ikkala temada bir xil tusda, qorong'ida ochroq va ustidagi matn to'q. Holat ranglari (success, warning,
  error, info) qorong'i fon uchun sozlandi. Ochiladigan ro'yxat va oynalar soya emas, ochroq yuza bilan ajraladi.
- **Tanlov qayerda saqlanadi:** `CustomUser.theme` (maydon bor edi, migratsiya yo'q). `POST /api/settings/theme/`
  (`src/apps/core/api/view/settings.py`) — `light` / `dark` / `system`. Sahifa qayta yuklanmaydi.
  `system` — kompyuter sozlamasi (`prefers-color-scheme`), qo'lda tanlov undan ustun.
- **Miltillash yo'q:** `templates/base.html` `<head>` ida, CSS'dan oldin kichik skript `data-theme` ni qo'yadi (server
  qiymati, `localStorage` dagi nusxa, yoki tizim sozlamasi). Server HTML'ida ham `data-theme` to'g'ri keladi.
- **Tugma:** header'da va login sahifasida quyosh/oy tugmasi (`bi-sun`, `bi-moon-stars` ikonkalar to'plamiga qo'shildi).
- **Grafiklar:** ranglar, to'r chiziqlari va yozuvlar CSS o'zgaruvchilaridan (`--chart-*`) `Ekopen.chartTheme()` orqali
  olinadi; tema almashganda (`ekopen:theme` hodisasi) bosh sahifa, savdo va haridor hisobotlari grafiklari qayta chiziladi.
- **Qattiq rang taqiqlangan:** `src/apps/tests/test_dark_mode.py` shablonlar va `static/js` ni skanerlaydi
  (`bg-white`, `text-gray-*`, `#fff`, `rgb(...)` kabi) — topilsa test yiqiladi. Uchta grafikdagi hex ranglar olib tashlandi.
- **Yuk xati PDF'i tema tizimidan tashqarida:** `templates/docs/*` `base.html` ni kengaytirmaydi, `app.css` va
  `data-theme` yo'q — har doim oq qog'oz (test bilan). Chop etishda (`@media print`) sahifalar ham yorug' bo'ladi.
- **WCAG AA ikkala temada:** `tools/ui_check.py --contrast` har sahifadagi har bir ko'rinadigan matnni uning haqiqiy
  foni bilan solishtiradi. Birinchi o'lchovda yorug' temada 1180, qorong'ida 259 ta matn AA'dan past edi (xira
  `text-base-content/45…/65`, DaisyUI `menu-title`, `label`, `tfoot`, nofaol tab). Xira darajalar bitta 72% darajaga
  keltirildi. Natija: ~4000 matn, 41 sahifa, **0** ta AA'dan past — yorug', qorong'i va oflayn qorong'i.
- **Login sahifasi:** ikki qismli karta (chapda logotip va 3 ta afzallik, o'ngda forma), fon — olti burchakli rasm
  (qorong'ida teskari va xira), parolni ko'rsatish tugmasi, Caps Lock ogohlantirishi, tema tugmasi.
- **Klaviatura belgilari (F2, F4, F8, Ctrl K):** harflar tepaga yopishib turardi — DaisyUI `kbd` ning pastki chegarasi
  2px va qator balandligi belgi balandligidan katta edi. Chegaralar tenglashtirildi, bosh harflar markazga olindi
  (3x skrinshotda o'lchangan farq 2px → 0.17px).
- `tools/ui_check.py`: `--theme light|dark` (ui_check foydalanuvchisining `theme` qiymati, keyin qaytariladi),
  `--contrast`, yangi oqim `theme_toggle_saved_without_reload`.
- Testlar: 228, OK (skipped=23). `makemigrations --check` → `No changes detected`. `ui_check`: 43 sahifa ikkala temada
  skrinshot; 16 oqim yorug', qorong'i va oflayn qorong'ida OK; online faqat ma'lum `favicon.ico` 404.


## 15. Telegram bot: haridorlar va kunlik hisobot (`feature/telegram-bot`, 2026-09-23)

Yangi kutubxona **yo'q** (faqat o'rnatilgan `requests`, long polling — `getUpdates`; webhook yo'q, chunki tashqi IP yo'q).

- **Alohida jarayon:** `python manage.py run_telegram_bot` (`src/core/management/commands/run_telegram_bot.py`),
  Docker'da yangi `bot` servisi. Gunicorn botni **hech qachon** ishga tushirmaydi (test: web kodi `runner` ni import
  qilmaydi). `--once` — bitta aylanish (tekshirish uchun). Bir bazada ikkita bot jarayoni ishlamaydi: PostgreSQL
  advisory lock (`SingleInstanceLock`, o'z ulanishida); ikkinchisi 60 s kutib chiqadi, Docker keyin qayta urinadi.
- **Menyu (faqat faol qabul qiluvchilarga):** `/start` → pastda "👥 Haridorlar" va "📊 Bugungi hisobot".
  Ro'yxat 10 tadan (qarzdorlar birinchi — qarz kamayishi bo'yicha, so'ng ism, id), 1…10 raqamli tugmalar (5 tadan
  qator), ◀️ x/y ▶️; sahifalash **o'sha xabarni tahrirlaydi**. Yozilgan matn — qidiruv (ism istalgan tartibda yoki
  telefon raqamlari; sayt qidiruvining o'zi, `customers_with_debt()`). Karta: ism, telefon, manzil, qarz, oxirgi 2 ta
  yakunlangan buyurtma; har buyurtmaga "📄 YX-…" (PDF faqat shu chatga, `ensure_waybill_pdf` keshi bilan), "◀️ Ro'yxatga".
  Ro'yxatda yo'q chat bitta rad javobini oladi, boshqa hech narsa. Matnlar parse mode'siz (ismdagi `*_<>` buzmaydi).
  Tugma ma'lumoti versiyali: `v1:cl:<sahifa>`, `v1:cs:<id>:<sahifa>`, `v1:wb:<id>`, `v1:noop`; id'lar har safar bazadan
  qayta tekshiriladi.
- **Kunlik raqamlar — bitta manba:** `src/services/daily_summary.py` (`daily_summary(day)`, `format_daily_report`).
  Bosh sahifaning "Bugun" qatori ham shuni ishlatadi; eski va yangi qiymatlar bir xilligi test bilan isbotlangan
  (`test_daily_summary_matches_dashboard`, eski so'rovlar testda namuna sifatida saqlangan). Ta'riflar:
  - *Sotib olindi* — shu kuni yaratilgan, holati "Sotib olindi" (`completed`) bo'lgan xaridlar `total_purchase_sum`;
  - *Sotildi* — shu kuni yaratilgan, "Sotilgan" (`completed`) buyurtmalar `total_sum` (va soni);
  - *Qarzga* — o'sha buyurtmalarning `debt_amount` (sotuv paytidagi to'lanmagan qism; keyingi to'lovlar o'zgartirmaydi);
  - *Naqd / Karta* — shu kuni sotuvda to'langan pul: `PaymentHistory` (`payment`, `source="sale"`), buyurtmaning
    `payment_method` bo'yicha (`card` → karta, qolgani naqd);
  - *Qarz undirildi* — shu kuni keyin to'langan qarz: `PaymentHistory` (`payment`, `source="manual"`; buyurtmaga ham,
    "Eski qarz"ga ham). `DocOrder.paid_amount` qo'shilmaydi — hech narsa ikki marta sanalmaydi; `source="return"` kirim emas.
  - Kun — `Asia/Tashkent` bo'yicha `[00:00, ertasi 00:00)`.
- **23:00 hisobot va catch-up:** `src/services/telegram_bot/daily_report.py`. Har 60 s: `ensure_deliveries()` oxirgi
  7 kun (+ bugun, soat 23:00 dan keyin) uchun har faol qabul qiluvchiga `DailyReportDelivery(pending)` yaratadi;
  `send_pending()` eng eski kundan boshlab 20 tagacha yuboradi (`select_for_update(skip_locked=True)`).
  Bloklagan / topilmagan chat → shu qator `failed` (boshqalarga davom etadi); internet yo'q, Telegram xatosi, 429,
  noto'g'ri token → `pending` qoladi, keyinroq. Kechikkan kun "⏰ Kechikib yuborildi" bilan. Sozlamalar:
  `DAILY_REPORT_TIME` (standart `23:00`), `DAILY_REPORT_CATCHUP_DAYS` (standart 7) — `.env.dev` dan.
  Bot birinchi marta ishga tushgan kundan va qabul qiluvchi qo'shilgan kundan oldingi kunlar yuborilmaydi (birinchi
  ishga tushishda bir haftalik eski hisobot yog'ilmasin). "Hozir yuborish" bilan 23:00 dan oldin yuborilgan hisobot
  23:00 da to'liq kunniki sifatida yana yuboriladi.
  **Cheklovlar:** hisobot yuborilgan paytdagi bazadan hisoblanadi — kechikkan hisobotdan oldin o'sha kunning hujjatlari
  o'zgartirilsa, raqamlar ham o'zgaradi. Telegram "ok" degan bilan bazaga "sent" yozilishi orasida jarayon o'lsa,
  o'sha bitta hisobot yana bir marta ketadi (boshqa takror bo'lmaydi: unique `(sana, qabul qiluvchi)` + holat).
- **Mustahkamlik (`runner.py`):** har aylanishda `close_old_connections()`; internet yo'q → 5, 10, 20 … 120 s;
  401 → "Bot tokeni noto'g'ri", 5 daqiqa; 409 → "Bot boshqa joyda ham ishlayapti (bitta token ikki joyda)", 60 s;
  429 → `retry_after`; Postgres qayta ishga tushsa → 10 s va qayta ulanish; token saytda o'zgarsa qayta ishga
  tushirmasdan olinadi (`deleteWebhook` + `setMyCommands` yangi token uchun); har update alohida `try` ichida,
  keyin `last_update_id` saqlanadi (buzuq update qayta-qayta ishlanmaydi, restartda eski tugmalar qayta bajarilmaydi);
  bir xil yuk xati tugmasi 10 s ichida qayta bosilsa e'tiborsiz; PDF xatosi → do'stona xabar. Token, URL va
  haridor ma'lumotlari logga yozilmaydi (faqat update raqami va xato turi).
- **API mijoz:** `src/services/telegram_bot/api.py` — hech qachon exception tashlamaydi, `Result(ok, kind,
  message_uz, retry_after, data)`; javob turlari va o'zbekcha matnlar bitta jadvalda (`src/services/telegram.py:
  KIND_MESSAGES`, `classify_response`), web'dagi "Telegramga yuborish"/"Sinov" matnlari o'zgarmadi.
- **Model/migratsiya:** `core.0018_telegram_bot_state_and_reports` — `TelegramBotState` (singleton: offset, heartbeat,
  oxirgi xato), `DailyReportDelivery`, `TelegramRecipient.last_error / last_error_at / last_ok_at`.
- **Sozlamalar sahifasi** (`/settings/telegram`): "3. Bot holati" (ishlayapti = oxirgi faollik 2 daqiqa ichida,
  oxirgi muammo), qabul qiluvchilarda "Yuborish holati" ustuni (✓ vaqt yoki qizil xato — bloklagan qabul qiluvchi
  faqat shu yerda ko'rinadi), "4. Kunlik hisobot" (oxirgi 7 kun × qabul qiluvchi) va "Hozir yuborish" (faqat
  navbatga qo'yadi, web so'rovi Telegramga murojaat qilmaydi).
- **Docker:** `docker-compose.yml` ga `bot` servisi (`web` bilan bir xil image, `.env.dev`, kod va media volume'lari,
  `restart: unless-stopped`, `mem_limit: 256m`, `stop_grace_period: 40s`). `web`, `db` o'zgarmadi. Docker'da
  tekshirilmagan (developer kompyuterida Docker yo'q); lokal o'lchov: bot jarayoni ~115 MB, PDF yasalganda ~127 MB.
- **Testlar:** `test_telegram_bot_api.py` (8), `test_telegram_bot.py` (42), `test_daily_report.py` (25);
  jami 303, OK (skipped=23). Client bazasi nusxasida (`ekopen_check`) reja 21 migratsiya, `--once` bilan ro'yxat,
  karta va 10.09.2026 hisoboti tekshirildi (baza keyin o'chirildi).

### 15.1. Kunlik raqamlar yakunlangan sana bo'yicha (`fix/report-completed-date`)

Muammo: "Sotildi", "Qarzga" va "Sotib olindi" hujjat **yaratilgan** sanaga, "Naqd/Karta" esa **yakunlangan** paytga
(`PaymentHistory source="sale"`) qarardi. Kecha yaratilib bugun yakunlangan qoralama hech bir kunning savdosiga
kirmas, puli esa bugunga kirardi.

- **To'lov yozuvlari ishonchli emasligi tekshirildi:** client bazasidagi 3 ta yakunlangan xaridning (10.09.2026)
  birortasida `OrganizationPaymentHistory` qatori **yo'q** (eski kod yozmagan); xarid to'liq 0 bo'lsa qator yozilmaydi;
  `PaymentHistory` qatorlarini admin panelda o'chirish mumkin. Shuning uchun alohida maydon qo'shildi.
- **Migratsiya `documents.0012_completed_at`:** `DocOrder.completed_at`, `DocPurchase.completed_at` (indeksli).
  Mavjud yakunlangan hujjatlar to'ldiriladi: sotuv — shu buyurtmaning eng erta `source="sale"` to'lov qatori vaqti,
  xarid — eng erta `source="purchase"` qatori vaqti; qator bo'lmasa — `added_at` (ya'ni hisobotlar shu paytgacha
  ishlatgan sana). Client bazasida 3 ta xarid `added_at` dan to'ldirildi, 10.09.2026 hisoboti o'zgarmadi.
- **O'rnatiladigan joylar:** `DocOrderService.complete_order()` (web sotuv, API, mobil — hammasi shu orqali) va
  `DocPurchase.calculation()` (omborga birinchi kirim paytida; qayta saqlash vaqtni o'zgartirmaydi).
- **Hisob:** `daily_summary()` — sotuvlar va xaridlar `completed_at` bo'yicha; to'lovlar avvalgidek to'lov qatori
  vaqti bo'yicha (sotuvdagi to'lov qatori yakunlash paytida yoziladi — endi hammasi bir kunga tushadi).
  Bosh sahifaning "Bugun" qatori ham shu servisdan; "Bugungi savdo" kartasi havolasi
  `/document/sales/list?status=completed&completed_on=<sana>` (yangi `completed_on` filtri, ekranda maydon qo'shilmadi).
- **O'zgarmagan joylar:** ro'yxatlardagi "Sana" ustuni, sotuvlar hisoboti sahifasi, yil bo'yicha jami summalar,
  yuk xati va bot kartasidagi buyurtma sanasi — avvalgidek yaratilgan sana.
- **Testlar:** `CompletedDateRuleTests` — 22.09 22:00 da yaratilgan, 23.09 10:00 da yakunlangan, 500 000 naqd sotuv:
  22-sentabr hisobotida 0, 23-sentabrda "Sotildi 500 000 (1 ta)", "Naqd 500 000"; bosh sahifa ikkala paytda;
  havola filtri; xarid `completed_at`; migratsiya to'ldirishi. Testlar eski (yaratilgan sana) kodda yiqilishi
  tekshirildi. Dashboard testlari `completed_at` ni ham ko'chiradi, kecha yaratilib bugun yakunlangan sotuv qo'shildi.
  Jami 308 test, OK (skipped=23).

### 15.2. Qaytarishlar: "Qarzga" to'g'rilandi, "Qaytarildi" qatori, bot qulfi (`fix/returns-report-lock`)

- **"Qarzga" qaytarishdan keyin:** `complete_order_return()` buyurtmaning `total_sum` ini kamaytirar, `debt_amount`
  esa sotuv paytidagicha qolardi (1 000 000 qarzga sotuv, 1 dona qaytarish → "Sotildi 750 000, Qarzga 1 000 000").
  Endi yakunlashdan keyin `debt_amount = min(total_sum, max(0, total_sum − sotuvda to'langan))`, "sotuvda to'langan" —
  buyurtmaning `PaymentHistory` (`payment`, `source="sale"`) qatorlari yig'indisi; bunday qator bo'lmasa (eski kod)
  — `eski total_sum − eski debt_amount`. Misollar (dona 250 000): qarzga 1 000 000, 1 dona qaytdi → 750 000;
  400 000 to'langan, 1 dona → 350 000; 400 000 to'langan, 3 dona → 0 (150 000 haridorga qaytariladi);
  to'liq to'langan → 0. Mijozning umumiy qarzi (`CustomerDebt`) va `fix_amounts()` o'zgarmadi.
- **Data migratsiya kerakmi — tekshirildi:** client bazasida (10.09 nusxa) buyurtma va qaytarish 0 ta, u yerda hali eski
  kod ishlaydi va uning birinchi `migrate` idagi `documents.0006` `debt_amount` ni hozirgi `total_sum` dan
  hisoblaydi — ya'ni client uchun eskirgan qiymat yo'q. Lekin yangi kod bilan qaytarish yakunlangan har bazada
  eskirgan qiymat bor: `ekopen_ui` da qaytarishli 13 buyurtmadan 1 tasida `debt_amount > total_sum` edi. Shuning
  uchun `documents.0013` ichida to'g'rilash bor (faqat yakunlangan qaytarishi bor buyurtmalar; sotuv qatori
  bo'lmasa qiymat faqat `total_sum` bilan cheklanadi). `ekopen_ui` da migratsiyadan keyin eskirgan qator 0.
- **Qaytarishning yakunlangan vaqti:** `DocOrderReturn.completed_at` (`complete_order_return()` o'rnatadi; mavjud
  yakunlanganlar `updated_at` dan — yakunlangan qaytarishni tahrirlab bo'lmaydi, oxirgi saqlash — yakunlash).
- **"↩️ Qaytarildi" qatori** (`daily_summary`, bitta so'rov `DocOrderReturn` bo'yicha): shu kuni yakunlangan
  qaytarishlar summasi va soni; shundan **pul qaytarildi** — `return_amount` (haridor to'lagan, qarzidan ortiq qism) va
  **qarzdan ayirildi** — `total_sum − return_amount`. Eslatma: `PaymentHistory source="return"` — bu haridorga
  berilgan pul **emas**, qarzdan ayirilgan qism (`fix_amounts()` shunday yozadi); uning yig'indisi "qarzdan ayirildi"
  ga teng (test bilan). Bosh sahifada "Bugun qaytarildi" kartasi (5-karta, `/document/sales-return/list` ga olib
  boradi). `daily_summary` endi 4 ta so'rov.
- **Bot qulfi:** `SingleInstanceLock.close()` ulanishni yopishdan oldin `pg_advisory_unlock` ni chaqiradi — qulf
  server sessiyani tugatishini kutmasdan darhol bo'shaydi. Test har process uchun alohida kalit ishlatadi va
  `close()` dan keyin `pg_locks` da qulf qolmaganini tekshiradi. 10 marta ketma-ket: 10/10 OK. (Eski kodda ham bu
  kompyuterda yiqilish takrorlanmadi — 10/10 test va 500 marta stress-skript; tuzatish sabab bo'lishi mumkin bo'lgan
  oynani yopadi.)
- Testlar: 319, OK (skipped=23). Client rejasi 23 migratsiya.

## 16. Haridorlar uchun Telegram bot (`feature/customer-bot`, 2026-10-19)

Maqsad — **qarz shaffofligi**: haridor botda qarzi nima uchun shuncha ekanini ko'radi, yuk xati o'ziga boradi.
Yangi kutubxona **yo'q**, yangi konteyner **yo'q**; bitta migratsiya `core.0019_customer_telegram`.

- **Rollar (har update uchun bir marta, chat ID dan):** faol `TelegramRecipient` → **xodim** (menyu avvalgidek);
  `CustomerTelegram` → **ulangan haridor** (faqat o'z ma'lumoti); boshqasi → **mehmon** (hech qanday ma'lumot yo'q).
  Bitta chat ham xodim, ham haridor bo'la olmaydi (ulashda va xodim qo'shishda tekshiriladi). Ilgari begona chat
  "Kechirasiz, bu bot faqat do'kon xodimlari uchun." olardi — endi u ulanish taklifini oladi (2 ta eski test shunga
  moslandi). Bot buyruqlari ro'yxatida endi faqat `/start` (haridor `/haridorlar` ni ko'rmasin; xodim uni yozsa ishlaydi).
- **Mehmon (ulanish):** `/start` → `TelegramLinkRequest` (pending; rad etilgan — faqat yangi `/start` da qayta pending) va
  bitta "📱 Telefon raqamni yuborish" (`request_contact`) tugmasi. Kontakt faqat `contact.user_id == from.id` bo'lsa
  qabul qilinadi (raqam faqat raqamlar, `phone_verified=True`), aks holda "Iltimos, o'z raqamingizni tugma orqali
  yuboring." va hech narsa saqlanmaydi. Boshqa har qanday xabar — holat matni, eski tugma — "Tugma eskirgan".
- **Ulash (web):** "Haridorlar → **Telegram so'rovlar**" (`/customers/telegram-requests/`, menyuda yangi so'rovlar soni —
  context processor, bitta `COUNT`, 30 s kesh). Kartada tasdiqlangan telefon haridor telefonining oxirgi 9 raqamiga mos
  kelsa "Mos keldi: … · qarz …" va haridor oldindan tanlangan; combobox — saytning haridor qidiruvi. "Rad etish" —
  tasdiq bilan. Haridor sahifasida "Telegram" bloki: holat, kim/qachon ulagan, oxirgi muvaffaqiyat, "Sinov xabari",
  "Uzish", kutilayotgan so'rovlar (mos kelgani birinchi), oxirgi 10 xabar. Haridorlar ro'yxatida Telegram ustuni va
  `?telegram=linked|unlinked|blocked` filtri. Servis `src/services/telegram_bot/linking.py` (`link_customer`,
  `unlink_customer`, `reject_request`): bitta tranzaksiya, so'rov va haridor qatorlari qulflanadi; haridorda boshqa
  hisob bo'lsa "Almashtirish" tasdig'i; uzilganda so'rov yana "Yangi", chatga hech narsa yuborilmaydi. Ruxsat bitta
  joyda — `can_manage_customer_telegram(user)` (hozir faqat superuser).
- **Haridor menyusi** (`src/services/telegram_bot/customer_menu.py`, callback'lar `v2:...`, egalik har bosishda
  qayta tekshiriladi): "💰 Qarzim", "🧾 Xaridlarim" (5 tadan, raqam → o'sha yuk xati PDF), "💵 To'lovlarim" (10 tadan,
  "Jami to'langan"), "Qarzli xaridlar", "Qo'shimcha qarzlar" (izoh 300 belgigacha qisqartiriladi, xabar ≤ 4096).
  Erkin matn — qisqa yordam (qidiruv faqat xodimlarda). Bloklagan haridor yozsa `is_blocked` o'zi olib tashlanadi.
- **Qarz tushuntirishi — bitta manba** `src/services/customer_debt.py:debt_breakdown()` (4 ta aggregate + 1 qator so'rov):
  `total` = `CustomerDebt.total_debt` (birinchi qator, yo'q bo'lsa 0);
  `from_purchases` = yakunlangan buyurtmalar bo'yicha Σ max(`total_sum − paid_amount`, 0) (+ `open_orders_count`);
  `manual_added` = Σ `CustomerManualDebt.amount`; `old_debt_paid` = Σ `PaymentHistory` (`payment`, `old_debt=True`);
  `additional` = `total − from_purchases`; `legacy` = `additional − (manual_added − old_debt_paid)`.
  Botda: "Xaridlardan" + "Qo'shimcha qarz" = umumiy; "qo'shilgan" (+ "avvalgi qarz", faqat `legacy ≠ 0`) − "to'langan"
  = "Qo'shimcha qarz". Manfiy balans — "Qarzingiz yo'q" + "Ortiqcha to'lovingiz". Faqat o'qiydigan buyruq
  `python manage.py customer_debt_check` — haridorlar soni, `legacy ≠ 0` lar soni, yig'indisi, eng katta farq (ism/telefon
  chiqarmaydi). **Client dump bu kompyuterda yo'q edi** — real ma'lumotdagi natijani client'da shu buyruq beradi.
- **Xabarlar navbati** `CustomerNotification` (`src/services/telegram_bot/customer_notify.py`): yuk xati (sotuv
  yakunlanganda, `DocOrderService.complete_order` ichida), to'lov (web to'lov formasi), qaytarish (`complete_order_return`),
  qo'shimcha qarz (yozildi / bekor qilindi), ulanish. Qator **o'sha tranzaksiya ichida** yoziladi, matn o'zgarishdan
  keyingi raqamlar bilan: rollback bo'lsa qator ham yo'q, kechikkan xabar o'sha paytdagi raqamni ko'rsatadi
  (`transaction.on_commit` o'rniga — kuchliroq kafolat; navbatga qo'yishdagi xato savepoint bilan qaytariladi va faqat
  logga yoziladi, sotuv/to'lov buzilmaydi). Faqat ulangan va bloklamagan haridorga; har tur Sozlamalar → Telegram →
  "5. Haridorlarga xabarlar" da o'chiriladi. Bot har aylanishda 20 tagacha yuboradi (eng eskisi birinchi,
  `skip_locked`): ok → sent; blocked / chat topilmadi → failed + `is_blocked`; internet yo'q / 5xx / 429 / 401 / 409 →
  pending, `attempts+1`, aylanish to'xtaydi; 7 kundan eski pending → "Eskirgan". Navbat bo'sh bo'lmasa `getUpdates`
  25 emas 5 s kutadi. 429 da `retry_after` gacha haridor xabarlari to'xtatiladi.
- **"Telegramga yuborish"** endi **sotuv haridoriga**: bir urinish sinxron; internet yo'q / Telegram javob bermasa →
  navbat, 202; ulanmagan / bloklagan → 409 sababi bilan; muvaffaqiyat → 200 va `CustomerNotification(sent)`. Xodimlar
  bu tugmadan yuk xati olmaydi (botdagi "👥 Haridorlar → 📄" orqali oladi). Chekda "Telegram: ulangan / ulanmagan /
  bloklagan" belgisi, o'chiq tugmada DaisyUI tooltip (komponent `frontend/app.css` ro'yxatiga qo'shildi), superuser
  uchun "Ulash" havolasi, oxirgi avtomatik yuborish holati. Sotuvlar ro'yxatida holat `EXISTS` annotatsiyasidan;
  JS sahifadagi hamma tugma holatini bitta `GET /api/telegram/status/?orders=...` bilan oladi.
- **Xodim kartasi:** "📱 Telegram: ulangan / ulanmagan / bloklagan" qatori (so'rovlar soni o'zgarmadi — JOIN).
- **Kunlik hisobot** avvalgidek faqat `TelegramRecipient` larga (test: `test_daily_report_goes_only_to_staff`).
- **Xatolar jadvali (15 holat)** — har biri test bilan; ro'yxat `src/apps/tests/test_customer_bot_failure_modes.py` da.
- **UI tekshiruvi:** `tools/ui_check.py` — yangi sahifalar (haridor sahifasi 3 holatda, chek 3 holatda, filtrli ro'yxat,
  rad etilganlar) va 4 ta yangi oqim; `--flows` uchun mahalliy soxta Telegram server (`TELEGRAM_API_URL`, faqat shu
  vosita uchun; client'da o'rnatilmaydi). 1366×768 va 1920×1080, yorug'/qorong'i: 0 console xato (eski favicon 404 dan
  tashqari), 0 tashqi so'rov, yon skroll yo'q, kontrast AA 0 xato; oflayn 0 muammo; oqimlar 22/22.
- **Boshqa:** `docker-compose.yml` — `postgres:17-bookworm` (client'da qo'lda o'zgartirilgan qiymat bilan bir xil);
  `docs/CLIENT_SETUP.md` — "0. Avval tekshiring" bloki, `web` to'xtagan paytdagi buyruqlar `docker compose run --rm -T web
  python manage.py … --no-color`. Migratsiya rejasi tartibi o'zgardi (`core.0019` `documents.0013` ga bog'liq): 24 ta.
- **Testlar:** yangi `test_customer_debt.py` (7), `test_customer_bot.py` (26), `test_customer_notify.py` (24),
  `test_customer_linking.py` (18), `test_customer_send_button.py` (12), `test_customer_bot_failure_modes.py` (1);
  `test_telegram_waybill.py` dan xodimlarga yuborish testlari olib tashlandi (xatti-harakat o'zgardi). Jami 402, OK
  (skipped=23). CSS 148.9 KB (chegara 150 KB — keyingi komponent uchun joy kam).

## 17. Telefon va kichik ekranlarga moslash (`feature/responsive`, 2026-10-20)

Mobil ilova yo'q — egasi **o'sha sahifalarni telefondan** ochadi (VPS'da), mijozning noutbuki esa HD (1366×768).
Backend'ga tegilmadi: migratsiya yo'q, `src/` da faqat bitta yangi test (`test_responsive.py`). Barcha `id`, `name`,
`data-*`, `js-*` ilgaklar, formset prefikslari va management-form maydonlari joyida; telefondan yuborilgan forma
kompyuterdagi bilan bir xil ma'lumotni yuboradi (har bir input DOM'da bitta).

**O'lchamlar:** phone-s 360×740, phone-l 414×896, tablet 768×1024, laptop-hd 1366×768, laptop-hd-s 1280×720,
desktop 1920×1080. Tailwind'ning standart nuqtalari (`sm` 640, `md` 768, `lg` 1024, `xl` 1280) va loyihaning `wide`
(1440) nuqtasi.

**Qobiq (`base.html`, `home.html`, `widgets/`):**
- `viewport-fit=cover`, yorug' va qorong'i tema uchun `theme-color`.
- Telefonda yuqori panel 56 px: ☰ menyu · sahifa nomi · 🔍 (o'sha Ctrl+K oynasi) · ＋ yangi sotuv · tema ·
  foydalanuvchi menyusi ("Chiqish" shu yerda). Internet yo'q belgisi telefonda faqat ikonka.
- 1024 px dan kichikda chap menyu yopiq drawer (`w-72`, ekranning 85% gacha); havola bosilsa yoki `Esc` — yopiladi.
  Ikonkalar qatori (rail) faqat `lg+` da.
- Telefonda (640 px dan kichik): asosiy shrift 16 px, barcha tugma / menyu bandi / tab kamida 44×44 px, barcha
  kiritish maydonlari 16 px; toastlar yuqorida, chetlardan 16 px; "non" qatori (breadcrumbs) yashirin. Planshetda
  15 px.
- 1440 px dan kichik (HD noutbuk): sahifa chetlari `px-4`, formalar ko'pi bilan 2 ustun. Shrift 14 px (1366) /
  13 px (1024–1279) — bu avvalgi "HD laptop layout" o'zgarishidan qolgan, qo'shimcha kichraytirish kerak bo'lmadi.
- Sahifalash telefonda `« ‹ x / y › »`.
- Foydalanuvchi menyusi va kartadagi "⋯" menyu uchun DaisyUI `dropdown` o'rniga kichik `details.pop` (4 KB CSS tejaldi); DaisyUI `tab`
  komponenti o'rniga loyihada ishlatiladigan yagona ko'rinish (`tabs-box tabs-sm`) — piksel-piksel bir xil
  (yorug' va qorong'i), 13 KB CSS tejaldi.

**Ro'yxatlar (14 ta):** sotuvlar, sotuv qaytarishlari, sotib olishlar, xarid qaytarishlari, omborxona, mahsulotlar,
kategoriyalar, o'lchov birliklari, haridorlar, haridor to'lovlari, tashkilot to'lovlari, qo'lda qarzlar, Telegram
so'rovlar (avvaldan kartalar), Sozlamalar → qabul qiluvchilar.
- `md` dan kichikda jadval o'rniga kartalar (o'sha tsikldan): nom/raqam + holat, katta raqam (summa/qarz/qoldiq),
  sana va qo'shimcha ma'lumot; karta bosilsa hujjat ochiladi. `md+` da jadval o'zgarmagan.
- "Saralash" ro'yxati (ustun sarlavhalaridagi tartiblar), filtrlar telefonda pastdan ochiladigan oynada (o'sha
  forma, `md+` da qatorda), "Filtr" tugmasida nechta filtr yoqilgani.
- Omborxona narxi: `md+` da jadvalda (avvalgidek), telefonda kartadagi ✎ → oyna (o'sha endpoint va tekshiruv).
- Qo'lda qarzni o'chirish va qabul qiluvchi amallari kartada jadvaldagi **o'sha** formani yuboradi (`form=`).
- Sotuvlar kartasida "Yuk xati (PDF)"; Telegramga yuborish chek sahifasida (ro'yxatda har bir sotuvga bitta tugma).

**Sotuv, qaytarish, sotib olish formalari:**
- Har bir mahsulot qatori karta: mahsulot (to'liq kenglik), miqdor − / + tugmalari bilan va narx, qoldiq, summa va
  o'chirish. Inputlar, nomlar va DOM tartibi o'zgarmagan, faqat joylashuv.
- O'ng panel telefonda pastga mahkamlangan qator: "Jami … · Qarz …" (qaytarishda "pul: …") va asosiy tugma; jamiga
  bosilsa butun panel pastdan ochiladi (haridor, to'lov usuli, summa, muddat). Haridor tanlanmagan bo'lsa
  "Sotuvni yakunlash" panelni o'zi ochadi.
- "+ Mahsulot qo'shish" to'liq kenglikda; mahsulot/haridor ro'yxati ekranning yarmigacha, har bir qator 44 px.
- "Yangi haridor" oynasi telefonda to'liq ekran, telefon maydoni `inputmode="tel"`.

**Chek, to'lov, qo'lda qarz, haridor sahifasi:**
- Chek: telefonda jami / to'langan / qarz va haridor tepada, amallar 2×2 katta tugmalar, mahsulotlar kartalarda.
- Teginishli ekranlarda (`html[data-touch]`) "Telegramga yuborish" sababi tugma ostida yozuv bo'lib chiqadi.
- To'lov: haridor qarzi katta yozuv, summa `inputmode="decimal"`, "Saqlash" pastda doim ko'rinadi.
- Haridor: telefon raqami bosilsa qo'ng'iroq (`tel:`), amallar 2×2, buyurtmalar kartalarda; buyurtmalar / to'lovlar /
  qo'lda qarzlar telefonda yig'ilgan bo'limlar, `md+` da ochiq.

**Bosh sahifa va hisobotlar:** "Bugun" kartalari telefonda 2 ustun; grafiklar telefonda 4:3, x o'qida ko'pi bilan
6 belgi; oxirgi buyurtmalar kartalarda; hisobot jadvallari panel ichida yonga suriladi, birinchi ustun joyida.

**Dialoglar:** tasdiqlash oynasi telefonda pastdan chiqadi, tugmalar to'liq kenglikda ustma-ust.

**Tekshiruv (`tools/ui_check.py`, 51 sahifa × 6 o'lcham × 2 tema):**

| Ekran | Yonga surilish (oldin → keyin) | 44 px dan kichik tugma (sahifa / dona) | 16 px dan kichik maydon (sahifa / dona) |
|---|---|---|---|
| phone-s 360 | 0 → 0 | 48 / 584 → **0 / 0** | 32 / 81 → **0 / 0** |
| phone-l 414 | 0 → 0 | 48 / 584 → **0 / 0** | 32 / 82 → **0 / 0** |
| tablet 768 | 0 → 0 | — | — |
| laptop-hd 1366, laptop-hd-s 1280, desktop 1920 | 0 → 0 | — | — |

(Ikkala temada bir xil; 49 ta CRM sahifasi, API hujjati `/docs/`, `/swagger/` hisobga olinmaydi. "Oldin" da yonga
surilish 0 edi, chunki telefonda shrift 13 px bo'lib, hammasi mayda sig'ib turgan edi.)

- Konsol xatolari 0, tashqi so'rovlar 0, internetsiz (`--offline`) ham. Yagona istisno — avvaldan ma'lum
  `/document/sales/test/waybill/` dagi `favicon.ico` 404.
- Matn ichidagi havolalar (3 ta: "Omborxona" izohda, "Mos keldi: …", qaytarish chekidagi yuk xati raqami) 44 px
  qoidasidan istisno (WCAG 2.5.8).
- Brauzer oqimlari (`--flows`) phone-s, laptop-hd va desktop da, internet bilan va internetsiz: 25 × 3 = 75 / 75 ok
  (ikki yangi telefon oqimi: filtr oynasi va sanog'i; − / + tugmalari va pastki panel).
- Desktop 1920×1080: oldingi va keyingi skrinshotlar piksel bo'yicha solishtirildi. Farq qilganlari faqat vaqtga
  bog'liq ("Telegram so'rovlar"dagi "… daqiqa oldin"), Chart.js animatsiyasi (animatsiya tugagach grafiklar
  piksel-piksel bir xil) va 2 piksellik shovqin. Ataylab qilingan desktop o'zgarishi yo'q.
- CSS: `static/css/app.css` 148 941 B → **145 567 B** (DaisyUI tab va dropdown o'rniga kichik qoidalar hisobiga
  kamaydi, chegara 160 KB).
- `python manage.py test src`: 407 test, OK (skipped=23); `makemigrations --check`: o'zgarish yo'q;
  `git diff --stat main -- src/`: faqat yangi `src/apps/tests/test_responsive.py`.

**Bilib turish kerak:**
- Grafik konteyneri telefonda 4:3, `md+` da avvalgi balandlik qoladi (topshiriqdagi `md:aspect-[16/9]` keng
  ekranda grafikni juda baland qilardi — desktop o'zgarmasligi uchun qo'llanmadi).
- Haridor sahifasidagi bo'limlar DaisyUI `collapse` emas, oddiy `<details>` (desktop ko'rinishi o'zgarmasligi uchun).
- Ba'zi formalar (qo'lda qarz, mahsulot) maydonlarni Django widget'idan oladi — ularga `inputmode` qo'shish uchun
  backend'ga tegish kerak, shuning uchun qo'shilmadi (shrift 16 px, summa `type=number` — klaviatura baribir
  raqamli). Qo'lda qarzning izohi bir qatorli `TextInput`; 3 qatorli maydon uchun ham formani o'zgartirish kerak.
- `docs/` dagi PDF shablonlar o'zgarmadi.

## 18. VPS va HTTPS (Caddy) (`feature/vps-deploy`, 2026-10-20)

Laptopdan internetdagi bitta VPS'ga ko'chish uchun tayyorgarlik. Laptopdagi ish (`config.settings.development`,
`docker-compose.yml`) o'zgarmadi — hammasi qo'shimcha. Qo'llanma: `docs/VPS_DEPLOY.md`.

- **Production sozlamalari** `config/settings/production.py` (`development.py` ustiga): `DEBUG=False` qat'iy;
  `SECRET_KEY` kamida 50 belgi, bo'lmasa ishga tushmaydi; `ALLOWED_HOSTS`/`CSRF_TRUSTED_ORIGINS` `SITE_DOMAIN` dan
  (+ `www.`); HTTPS'ga yo'naltirish (`/healthz` bundan mustasno); cookie'lar `Secure`, sessiya `HttpOnly`, `Lax`,
  12 soat; HSTS `.env.prod` dan (birinchi kun 0, ertasi kuni 31536000); `X-Frame-Options: DENY`, `nosniff`,
  `Referrer-Policy: same-origin`, `Cross-Origin-Opener-Policy: same-origin`; loglar stdout'ga, WARNING, SQL'siz;
  DRF faqat JSON; Swagger/ReDoc serverda yopiq (`ENABLE_API_DOCS=False`); admin panel `ADMIN_URL` dagi maxfiy yo'lda.
- **`/healthz`**: `SELECT 1` — 200 `ok` yoki 503; login talab qilmaydi, keshlanmaydi (Docker healthcheck va
  tekshiruv uchun).
- **Login himoyasi** (`django-axes 8.0.0`, barcha sozlamalarda): bir login + bir IP dan 5 marta noto'g'ri parol →
  15 daqiqa blok, muvaffaqiyatli kirish hisobni nolga tushiradi. Blokda odatdagi login sahifasi
  "Ko'p marta noto'g'ri urinish. 15 daqiqadan keyin qayta urinib ko'ring." xabari bilan chiqadi (status 429; shablon
  o'zgarmadi). IP — Caddy qo'ygan `X-Forwarded-For` ning o'ng chetidagi manzil (`CLIENT_IP_PROXY_COUNT=1`; laptopda 0,
  sarlavhaga ishonilmaydi). Yangi migratsiyalar faqat kutubxonaniki: `axes.0001_initial` … `axes.0009_add_session_hash`
  (9 ta); bizning migratsiya yo'q.
- **`docker-compose.prod.yml`**: `caddy:2.11.6-alpine` (faqat u 80/443/443udp ochadi), `web` (gunicorn, port
  ochilmaydi), `bot`, `db` (`postgres:17-bookworm`, port ochilmaydi). 1 GB RAM / 1 vCPU uchun: gunicorn 1×4,
  PostgreSQL `shared_buffers=64MB`, xotira chegaralari web 320m, bot 160m, db 300m, caddy 64m (swap bilan 2×) — hammasi
  `.env.prod` dan o'zgaradi. `deploy/Caddyfile`: avtomatik HTTPS, `www.` → asosiy manzil, admin API o'chiq.
- **Image**: laptop image'i o'zgarmadi (`python:3.11.1`); server image'i `python:3.11.14-bookworm` +
  `postgresql-client-17` (PGDG). Testlar shu image ichida ham o'tdi; yuk xati PDF'i sahifa soni va matni bilan bir xil.
- **Zaxira** `python manage.py backup_database`: `pg_dump -Fc` → `deploy/backups/ekopen_<sana>.dump`, `pg_restore
  --list` bilan tekshiriladi, `BACKUP_KEEP_DAYS` dan eskilari o'chadi; ixtiyoriy Telegram nusxasi faqat shifrlangan
  (`openssl aes-256-cbc -pbkdf2`), 45 MB dan kattasi yuborilmaydi; parollar buyruq qatoriga va logga tushmaydi.
  Har kuni 02:30 da host cron'idan. `deploy/restore_check.sh` — zaxirani vaqtinchalik bazaga tiklab sonlarini ko'rsatadi.
- **`deploy/deploy.sh`** — bitta buyruq bilan o'rnatish: 11 ta tekshiruv (`--check` — hech narsani o'zgartirmaydi),
  keyin build, restore (faqat bo'sh bazaga), migratsiyadan oldingi zaxira, migrate (tasdiq bilan), sonlar, HTTPS,
  cron. Qayta ishga tushirish xavfsiz. **`deploy/update.sh`** — keyingi yangilashlar uchun. SSH sozlamalari, to'la
  bazaning ustidan yozish va snapd'ni o'chirish hech qachon avtomatik qilinmaydi.
- **Testlar:** yangi `test_deploy_production.py` (7), `test_deploy_axes.py` (6), `test_deploy_backup.py` (6);
  `test_web_views.py` da `/healthz` ochiq yo'l sifatida qo'shildi. Jami 426 (responsive bilan birga), OK (skipped=23).

## 19. Haridor sahifasi va telefonda sotuv tuzatishlari (`fix/customer-detail-mobile-forms`, 2026-10-20)

Egasi kompyuter va telefonda sinab topgan 4 ta muammo. Migratsiya yo'q, model o'zgarmadi, pul hisobi o'zgarmadi
(raqamlar mavjud servislardan olinadi).

**F1 — "Umumiy qarzi" kartasi.** Katta raqam ostida qarz nimadan iboratligi: "Xariddan" (yakunlangan sotuvlarning
to'lanmagan qismi), "Qo'shimcha qarzdan" (qo'lda qo'shilgan qarzning to'lanmagan qismi) va faqat 0 bo'lmasa
"Avvalgi qarz" (dasturdan tashqarida kiritilgan qarz). Manba — botdagi "💰 Qarzim" bilan bir xil
`debt_breakdown()`; qatorlar yig'indisi har doim katta raqamga teng (qiymatlar view'da tayyorlanadi). Qarz 0 bo'lsa
"Qarz yo'q", balans manfiy bo'lsa "Ortiqcha to'lov". Boshqa kartalar o'zgarmadi. "To'lov va qarz tarixi"dagi har bir
qator avval 2 ta qo'shimcha so'rov qilardi (buyurtma nomi) — endi `select_related`.

**F2 — uzun ro'yxatlar.** Haridor sahifasida Telegram xabarlari, "To'lov va qarz tarixi" va "Qo'lda qo'shilgan
qarzlar" — oxirgi 10 ta. Ko'p bo'lsa ostida "Ko'proq ko'rish (N)" (Telegram uchun sonsiz):
- `/payments/customer/list?customer=<id>` — haridor to'lovlari, 20 tadan (avval 15);
- `/payments/manual-debt/list?customer=<id>` — qo'lda qarzlar, 20 tadan (avval 15), "Jami" filtr bo'yicha;
- `/customers/<id>/telegram-xabarlar/` — yangi sahifa "Telegram xabarlar — <ism>": tur, vaqt, holat, yuk xati, kim
  yuborgan; telefonda kartalar; 20 tadan; noma'lum haridor — 404.
Tartib haridor sahifasidagi bilan bir xil (yangilari avval). Filtrda haridor tanlangan holda turadi; telefonda filtr
pastki oynada bo'lgani uchun ro'yxat tepasida haridor ismi yozilgan tugma (bosilsa filtr olib tashlanadi). 10 tadan
ortiqligini bilish uchun 11-qator olinadi (alohida `count()` yo'q); "Moliyaviy yozuvlar" kartasidagi to'lov va qo'lda
qarz sonlari endi ikkita `count()` (avval hamma qatorlar yuklanardi) va tugma yozuvida ham shu son. Sahifa so'rovlari
qator soniga bog'liq emas (1 va 30 qator — bir xil, test bor).

**F3 — haridor sahifasidan qo'lda qarz.** "Qo'lda qarz" tugmalari (tepada va bo'lim sarlavhasida)
`/payments/manual-debt/create?customer=<id>&next=/customers/<id>` ochadi: haridor ismi va hozirgi qarzi formada
tayyor, saqlangach shu haridor sahifasiga qaytadi. `next` faqat shu saytning manzili bo'lsa qabul qilinadi
(`url_has_allowed_host_and_scheme`), xato bilan qaytgan formada yashirin maydonda saqlanadi; noma'lum haridor id —
oddiy bo'sh forma. To'lov formasining `?customer=` kodi ikkita yordamchiga ajratildi (`customer_from_query`,
`form_for_customer`) va hamma joyda shu ishlatiladi. Boshqa tugmalar: "To'lov qabul qilish" — avval ham haridor
tanlangan edi, endi saqlangach haridor sahifasiga qaytadi; "Yangi sotuv" — endi haridor tanlangan holda ochiladi
(saqlangach chek sahifasi, avvalgidek). Haridor sahifasida qaytarish tugmasi yo'q.

**F4 — telefonda sotuv va sotib olish.**
- *Sabab (qayta hosil qilish natijasi, Chromium 140, 360×740 va 414×896):* 768 px dan kichikda o'ng panel
  (haridor, to'lov usuli, to'lanayotgan summa, muddat) pastki oyna bo'lib, yopiq holatda CSS bilan butunlay
  yashiriladi — `frontend/app.css` dagi `.doc-sheet:not(.is-open) :is(.panel-body > :not(.sheet-foot), .sheet-only)
  {display: none}`. Pastda faqat "Jami … so'm / Qarz … ˄" yozuvi va "Sotuvni yakunlash" qolardi; panelni ochadigan
  yagona narsa shu yozuv edi — u tugmaga o'xshamaydi va haridor tanlanmaganini aytmaydi. Shuning uchun operator
  haridor va summani kiritadigan joyni ko'rmagan. "Yakunlash" bosilganda tekshiruv faqat formaning `submit`
  hodisasida edi va `event.submitter` ga (Safari < 15.4, eski Android WebView'da yo'q — haridor tekshiruvi umuman
  o'tkazib yuborilardi) hamda tasdiqdan keyin `form.requestSubmit()` ga (Safari < 16 da yo'q — "Yakunlash" tasdiqlangach
  hech narsa bo'lmasdi) tayanardi. Chromium'da bosish panelni ochib, xabar chiqarardi (skrinshotlar
  `fix_mobile_before/`) — ya'ni egasining telefonidagi "hech narsa bo'lmadi" holati shu ikki API yo'qligi yoki
  ochilish tugmasi ko'rinmasligi bilan izohlanadi; aynan qaysi brauzer ekanini bilish uchun telefon modeli kerak.
- *Tuzatish:* pastki panelda alohida qator — chapda sariq "Haridor tanlanmagan" yoki "Haridor: <ism>", o'ngda
  "Haridor va to'lov ˄" tugmasi; ostida "Jami … · Qarz …" va "Yakunlash". Ochilgan oynaning sarlavhasi va ✕ tugmasi
  bor. Har bir maydon DOM'da bitta (oyna faqat CSS; test bor). Kompyuterda (≥ 768 px) panel avvalgidek.
- "Yakunlash" bosilganda tasdiqdan oldin hamma tekshiruv: qatorlar, miqdor, ortiqcha to'lov, haridor. Muammo panelda
  bo'lsa — panel ochiladi, maydonga kursor, ostida qizil yozuv (haridor uchun yangi "Sotuvni yakunlash uchun haridorni
  tanlang"), tepada xabar; muammo qatorda bo'lsa — panel yopiladi, qator ekran o'rtasiga suriladi. Server xatosi
  panel ichida bo'lsa sahifa ochilganda panel ochiq turadi. `Ekopen.submitter()` / `Ekopen.submit()` — eski
  brauzerlar uchun zaxira yo'l. Panelda haridor tanlangach kursor summa maydoniga o'tadi (qatorga emas — u panel
  ostida qolardi). "Yangi haridor" oynasida `Esc` faqat oynani yopadi; panel maydoni fokus olganda ekran o'rtasiga
  suriladi (klaviatura ostida qolmaydi). Telefonda tugma yozuvi "Yakunlash" (jami summa kesilmasligi uchun).
- *Sotib olish:* xuddi shu qator — yetkazib beruvchi nomi yoki "Kiritilmagan" va "Yetkazib beruvchi" /
  "Yetkazib beruvchi, to'lov". Bo'sh narx endi brauzerda ushlanadi ("Narxni kiriting", avval server qaytarardi).
- *Qaytarish:* majburiy maydon (yuk xati raqami) panel tashqarisida — muammo yo'q edi; bir xillik uchun "Sabab va
  hisob-kitob" qatori qo'shildi. Xarid qaytarish formasida panel yo'q, faqat zaxira yo'l. To'lov formasi telefonda
  oddiy forma, "Saqlash" pastda — muammo yo'q.
- *Boshqa yashirin joylar (`templates/` bo'ylab qidiruv):* kichik ekranda yashirilgan konteyner ichidagi yagona input —
  omborxona ro'yxatidagi narx (`table-wrap max-md:hidden`); telefonda uning o'rnini kartadagi ✎ → oyna (o'sha
  endpoint) bosadi, o'zgartirilmadi. Filtr oynalari (`filter-sheet`) ixtiyoriy maydonlar, "Filtr" tugmasi sanog'i bilan.

**Tekshiruv:**
- `python manage.py test src`: 429 test, OK (skipped=23; avval 407); `main` dagi VPS o'zgarishlari bilan birga 448 test, OK. Yangi: `test_customer_page.py` (19),
  `test_responsive.py` ga 3 ta (har bir input DOM'da bitta, pastki panel holati). Query budjeti: haridor sahifasi
  11 → 16 so'rov (qarz kartasi `debt_breakdown` 5 ta, to'lov/qo'lda qarz soni 2 ta; ilgari 2 ta `get_total_debt`
  so'rovi ketdi) — qator soniga bog'liq emas. `makemigrations --check`: o'zgarish yo'q.
- `tools/ui_check.py --flows` (4 ta yangi oqim): 360×740, 414×896, 1366×768 yorug' va 360×740 qorong'i — 29/29 har birida.
- Sahifalar 6 o'lcham × 2 tema, internet bilan va internetsiz: yonga surilish 0, 44 px dan kichik tugma 0,
  16 px dan kichik maydon 0, tashqi so'rov 0, konsol xatosi 0 (avvaldan ma'lum `/document/sales/test/waybill/` dagi
  `favicon.ico` 404 dan tashqari).
- CSS: `static/css/app.css` 145 567 B → 147 102 B (chegara 160 KB); ikonka qo'shildi: `bi-arrow-right`.

---

## 20. Ommaviy sayt (1-bosqich) (`claude/practical-cray-qvquju`, 2026-10-20)

Ikkita domen, bitta Django loyihasi: **`ekopenchi.uz`** (va `www.`) — tashrif buyuruvchilar uchun ommaviy sayt,
**`crm.ekopenchi.uz`** — CRM. Qaysi biri ochilishini so'rov kelgan host nomi hal qiladi
(`src/core/middleware/public_site.py`). 1-bosqichda saytda faqat ustaning aloqalari va bajarilgan ishlar bor;
kalkulyator, narx hisoblash va forma **yo'q** (2-bosqich — konstruktor, uning modellari ham hali yo'q).

**Tashrif buyuruvchi nimani ko'radi (hammasi o'zbekcha, telefon uchun birinchi navbatda):**
- `/` — bosh sahifa: kompaniya nomi, shior, katta **"Qo'ng'iroq qilish"** (`tel:`) va **"Telegram"** tugmalari, ish
  vaqti; "Bajarilgan ishlar" (oxirgi 6 ta) va "Barcha ishlar"; "Xizmatlar" (har qatori — bitta xizmat, so'ziga qarab
  deraza / eshik / balkon ikonkasi); "Biz haqimizda"; "Aloqa" (telefonlar, Telegram, Instagram, manzil,
  "Xaritada ochish", ish vaqti).
- `/ishlar/` — barcha ishlar, 12 tadan; `?tur=window|door|balcony|other` — tur bo'yicha (noto'g'ri qiymat e'tiborsiz).
- `/ishlar/<id>-<slug>/` — bitta ish: rasmlar (telefonda barmoq bilan suriladigan qator, kompyuterda to'r; bosilsa
  1600 px rasm, `Esc`, ← →, surish), tavsif, narx (faqat ruxsat bo'lsa), "Shunga o'xshash ish kerakmi? Qo'ng'iroq
  qiling" va telefonlar, "Boshqa ishlar" (shu turdagi 4 ta). Slug noto'g'ri bo'lsa 301 bilan to'g'ri manzilga; yashirin
  yoki rasmsiz ish — 404.
- `/robots.txt`, `/sitemap.xml` (bosh sahifa, ro'yxat, har bir ko'rinadigan ish `lastmod` bilan), chiroyli 404 sahifa;
  "Sayt ochiq" o'chirilsa — hamma sahifa **503** "Sayt vaqtincha yopiq" (`Retry-After: 3600`).
- Telefonda pastda doim ko'rinib turadigan "Qo'ng'iroq" / "Telegram" qatori; sarlavhada menyu (☰).
- SEO: har sahifada o'z `<title>`, `description`, `canonical` (`PUBLIC_SITE_URL` dan), Open Graph va Twitter
  (ish sahifasida muqova rasmi — to'liq URL), bosh sahifada JSON-LD `HomeAndConstructionBusiness` (Andijon,
  Andijon viloyati, telefon, Instagram/Telegram, "Har kuni 8:00–20:00" → `Mo-Su 08:00-20:00`), ish sahifasida
  `CreativeWork` + `ImageObject`; har sahifada bitta `<h1>`, rasmlarda `alt` = ish nomi, `<html lang="uz">`.
- Saytda hech qanday forma, CSRF, login, CRM havolasi va `/admin/` yo'q (testda tekshiriladi). Matnlarning hammasi
  `templates/public/` da — rus tilini keyin qo'shishda Python'dan matn qidirish kerak bo'lmaydi.

**Usta qanday joylaydi (ustaga yo'riqnoma):**
1. Admin "Sozlamalar → Telegram" da ustaning Telegram ID sini qo'shadi va **"Saytga rasm joylay oladi"** ni yoqadi
   (usta oldin botga `/start` yozgan bo'lsin). Usta ham egasi kabi yuk xatini va 23:00 hisobotini oladi.
2. Usta botga **rasm** (yoki bir nechta rasmni **albom** qilib) yuboradi, izohga: 1-qator — sarlavha
   ("Oq deraza, 3 tavaqa"), qolgani — tavsif. Izoh bo'lmasa sarlavha "Bajarilgan ish".
3. Ish **darhol** saytda. Bot javobi: "Saytga joylandi: … / Rasmlar: N / Turi: … / havola". Albomga **bitta** javob,
   rasm qo'shilgan sari soni yangilanadi.
4. Javob ostidagi tugmalar: **Deraza / Eshik / Balkon / Boshqa** — turi; **Yashirish** (keyin **Ko'rsatish**);
   **O'chirish** → "Ha, o'chirish" / "Yo'q".
5. Avvalgi ishlar: menyudagi **"🖼 Saytdagi ishlar"** yoki `/ishlar` — oxirgi 5 ta, raqam bosilsa — o'sha tugmalar.
6. Xato bo'lsa bot qisqa yozadi, masalan "Rasmni saqlab bo'lmadi: Faqat JPG, PNG yoki WebP rasm yuboring." — rasmni
   oddiy **rasm** sifatida (fayl emas) qayta yuboring. iPhone'ning HEIC fayli qabul qilinmaydi; "rasm" qilib
   yuborilsa Telegram uni o'zi JPG qiladi.

**Admin (superuser) qayerda tahrirlaydi:** chap menyu pastida **"Sayt"** (faqat administrator ko'radi; sotuvchiga
`/site/...` — 403):
- **Ishlar** (`/site/works/`): 20 tadan, tur / holat / sarlavha bo'yicha filtr; muqova, sarlavha, tur, narx, rasmlar
  soni, qayerdan (bot / CRM), sana, holat; tahrirlash, yashirish/ko'rsatish, o'chirish (tasdiq bilan). Telefonda —
  kartalar. **Yangi ish** — sarlavha, tur, tavsif, narx, "Saytda ko'rinadi", sana va rasmlar (kamida 1 ta, bir
  martada 10 tagacha; har bir yomon fayl o'z nomi bilan xato). Tahrirlashda rasmlar: **Muqova qilish**,
  **← / →** (tartib), **O'chirish** (fayllari ham o'chadi).
- **Sayt sozlamalari** (`/site/settings/`): Kompaniya (nom, shior, biz haqimizda, xizmatlar), Aloqa (3 ta telefon —
  `+998901234567` ko'rinishida saqlanadi, Telegram username, Instagram, manzil, Yandex/Google xarita havolasi,
  ish vaqti), Ishlar (narx ko'rsatish), SEO (sarlavha, tavsif), Sayt holati (ochiq / yopiq).
- **Saytni ochish** — yangi oynada `PUBLIC_SITE_URL`.

**Narx:** har ishda **ixtiyoriy** (`price`, bo'sh bo'lishi mumkin, 0 — xato: "Narx 0 dan katta bo'lsin…").
"Ishlar narxini saytda ko'rsatish" **sukut bo'yicha o'chiq**: o'chiq paytda saytda hech qanday narx yo'q; yoqilsa —
faqat narxi kiritilgan ishlarda.

**Texnik (qisqa):**
- Migratsiya: **`core.0020_public_site`** (`site_settings`, `site_works`, `site_work_photos`,
  `telegram_recipients.can_post_to_site`). `makemigrations --check`: o'zgarish yo'q. `ekopen_ui` da
  0019 → 0020 → 0019 → 0020 sinab ko'rildi (seed ma'lumotlari bilan). Client dump bu muhitda **yo'q** — tekshirilmadi.
- `SiteSettings` — `TelegramSettings` kabi bitta qator (`singleton_key = 1`, unique + check constraint);
  `get_solo(request)` so'rov davomida bir marta o'qiydi.
- Rasmlar: `src/services/site_images.py` — har yuklangan rasm qayta kodlanadi (EXIF va GPS qolmaydi), uchta WebP:
  1600 / 900 / 480 px (sifat 80 / 78 / 75), nomi tasodifiy UUID; faqat JPEG, PNG, WebP; 20 MB va 40 MP dan katta
  — xato; PNG/WebP 8 MP dan katta — xato (bot konteyneri 256 MB: 16 MP PNG ~150 MB qo'shimcha xotira yeydi).
  JPEG 1600 px ni qoplaydigan eng kichik masshtabda ochiladi (`draft`). Rasmlar `PUBLIC_MEDIA_ROOT`
  (`public_media/`) da, `/public-media/` orqali login'siz va `Cache-Control: public, max-age=31536000, immutable`
  bilan beriladi; `/media/` (yuk xatlari) avvalgidek login talab qiladi va ommaviy hostda umuman yo'q (404).
- So'rovlar: ommaviy sahifada sozlamalar (1) + ishlar (1, umumiy son o'sha so'rovda `COUNT(*) OVER ()`) + muqovalar
  (1, `Prefetch`). 1 va 30 ishda bir xil (testda). Ish sahifasi 5 ta (o'xshash ish bo'lmasa 4).
- CSS: saytning o'z to'plami `frontend/site.css` → `static/css/site.css` **18.3 KB** (chegara 25 KB), JS
  `static/js/site.js` **3.7 KB** (chegara 5 KB), shriftlar tizimniki. CRM `app.css` sayt fayllarini va `docs/` ni
  endi skanerlamaydi: o'zgarish — faqat yangi CRM sahifalari klasslari qo'shildi va hech qayerda ishlatilmagan, faqat
  shu change log'da tilga olingan 14 ta selektor (`collapse*`, `bg-white`, `text-end`, `top-10`, `modal-end`) chiqib
  ketdi; CRM ko'rinishi o'zgarmadi.
- Bot: `handlers.py` toza qoldi (amallar qaytaradi): `SaveSitePhoto`, `DeleteSiteWork`, `SendOnce`; yuklab olish va
  saqlash runner'da `src/services/site_works.py` orqali, bitta-bitta. `api.get_file` / `api.download_file` —
  xato tashlamaydi, oqim bilan o'qiydi, 20 MB dan oshsa to'xtaydi, uzilgan faylni rad etadi; URL'dagi token hech
  qachon log'ga yozilmaydi (testda). Rasm yoki yuklab olish xatosi polling'ni to'xtatmaydi; rasmi qolmagan ish
  o'chiriladi. Callback'lar `sw:cat|hide|show|del|delok|no|open:<id>`, har bosishda ruxsat va id tekshiriladi.
  Ruxsatsiz xodimga albom uchun **bitta** "ruxsat yo'q" xabari; mehmon va haridor rasmiga javob avvalgidek.

**O'lchovlar (shu muhit, 4 yadro):**
- 4000×3000 telefon rasmi (sun'iy, shovqinli — eng og'ir holat): WebP 111 KB + 57 KB + 18 KB, **o'rtacha 62 KB**;
  qayta ishlash **0.4–0.5 s**, xotira cho'qqisi Django'dan tashqari **~33 MB**. 8 MP PNG (shaffof) — 0.5 s, ~86 MB.
- Bosh sahifa birinchi yuklanishi, rasmlarsiz: **25.5 KB** (HTML 20.2 KB siqilmagan — runserver siqmaydi, Caddy'da
  `encode gzip` bilan ~5 KB bo'ladi; CSS 4.1 KB va JS 1.1 KB — WhiteNoise brotli). LCP — birinchi ish rasmi
  (480 px WebP), localhost'da 130–220 ms. Lighthouse bu muhitda o'rnatilmagan — ishga tushirilmadi.

**Brauzer tekshiruvi** (`python tools/ui_check.py --site --out-dir /home/server/ekopen_ui_measure/public_site`):
360×740, 414×896, 768×1024, 1366×768, 1920×1080 — bosh sahifa, ishlar, `?tur=window`, ish sahifasi, 404, yopiq sayt:
yonga surilish 0, konsol xatosi 0, tashqi so'rov 0, hamma `<img>` da width/height/alt, bitta `<h1>`, canonical bor,
pastki qo'ng'iroq qatori faqat telefonda. CRM `/site/settings/`, `/site/works/`, ish tahriri — 360 va 1366, yorug' va
qorong'i: 200, yonga surilish yo'q, xato yo'q; sotuvchi — 403. **Jami muammo: 0.** Skrinshotlar —
`/home/server/ekopen_ui_measure/public_site/<o'lcham>/` va `.../crm/<o'lcham>/<tema>/`.

**Testlar:** `python manage.py test src` (`main` bilan birlashtirilgandan keyin) — **520 ta, OK (skipped=23)**;
shundan bu ishda yangi 72 ta: `test_public_site_routing`, `test_site_models`, `test_site_images`, `test_public_pages`,
`test_site_crm`, `test_site_bot`, `test_static_assets` ga 2 ta, `test_deploy_production` ga 2 ta,
`test_deploy_backup` ga 1 ta. Mobil API testlari avvalgidek o'tkazib yuboriladi.

**Server (VPS) — `deploy/` yangilandi** (VPS deploy branch'i shu ish davomida `main` ga merge qilindi, shuning
uchun `main` bilan birlashtirib, o'zgarishlar fayllarning o'ziga kiritildi):
- `config/settings/production.py`: `PUBLIC_DOMAIN` majburiy (bo'sh yoki `SITE_DOMAIN` bilan bir xil bo'lsa —
  `ImproperlyConfigured`), `PUBLIC_SITE_HOSTS` (sukut: `PUBLIC_DOMAIN`), `PUBLIC_SITE_URL` (sukut:
  `https://PUBLIC_DOMAIN`), `PUBLIC_MEDIA_ROOT=/var/www/ekopen-erp/public_media`; `ALLOWED_HOSTS` va
  `CSRF_TRUSTED_ORIGINS` ga ommaviy hostlar va ularning `www.` lari qo'shiladi.
- `docker-compose.prod.yml`: yangi `public_media_data` volume — `web` va `bot` ga yozish uchun
  (`/var/www/ekopen-erp/public_media`), Caddy'ga faqat o'qish uchun (`/srv/public_media:ro`); Caddy'ga
  `PUBLIC_DOMAIN` (majburiy).
- `deploy/Caddyfile`: `{$SITE_DOMAIN}` (CRM) bloki o'z joyida; CRM so'rov hajmi 25 → **100 MB** ("Sayt → Ishlar" da
  bir saqlashda 10 tagacha telefon rasmi). Yangi `www.{$PUBLIC_DOMAIN}` → `{$PUBLIC_DOMAIN}` (301) va
  `{$PUBLIC_DOMAIN}`: `encode zstd gzip`, so'rov hajmi 1 MB (faqat o'qiladigan sahifalar),
  `handle_path /public-media/*` → `root * /srv/public_media`, `file_server`,
  `Cache-Control: public, max-age=31536000, immutable`; qolgani `reverse_proxy web:8088`.
- `.env.prod.example`: `PUBLIC_DOMAIN`, `PUBLIC_SITE_HOSTS`, `PUBLIC_SITE_URL`. `deploy/lib.sh` (`.env.prod`
  tekshiruvi): domen formati, `SITE_DOMAIN` dan farqi, `PUBLIC_SITE_HOSTS` ichida domen borligi, `PUBLIC_SITE_URL` ≠
  `https://PUBLIC_DOMAIN` bo'lsa ogohlantirish. `deploy/deploy.sh`: DNS tekshiruvi 4 ta nom (`SITE_DOMAIN`,
  `www.`, `PUBLIC_DOMAIN`, `www.`), HTTPS qadami ikkala `/healthz` ni tekshiradi, yakunda ikkala manzil.
  `deploy/update.sh`: oxirida ikkala `https://.../healthz`. Ommaviy URLconf ham `/healthz` ga javob beradi.
- Zaxira: `backup_database` endi dump yonida `ekopen_<sana>_public_media.tar.gz` (sayt rasmlari) yozadi, o'sha
  `BACKUP_KEEP_DAYS` bo'yicha o'chiradi; Telegram'ga faqat baza (rasmlar ko'p MB). Tiklash buyrug'i —
  `docs/VPS_DEPLOY.md`, 11-bo'lim.
- DNS: `crm.ekopenchi.uz`, `www.crm.ekopenchi.uz`, `ekopenchi.uz`, `www.ekopenchi.uz` → VPS IP (A yozuvlar).
  `SITE_DOMAIN=crm.ekopenchi.uz`, `PUBLIC_DOMAIN=ekopenchi.uz`. Yangilash tartibi — `docs/VPS_DEPLOY.md`, 12-bo'lim.
- VPS'da bot konteyneri 160 MB (+swap 320 MB): 12 MP JPEG ~35 MB, 8 MP PNG ~86 MB qo'shimcha xotira — sig'adi.
- `bash -n` bilan sintaksis tekshirildi; skriptlar haqiqiy VPS'da ishga tushirilmadi (bu muhitda VPS yo'q).
  Testlar: `test_deploy_production` (ommaviy hostlar, sukut qiymatlar, xato holatlari, Caddyfile/compose/env
  namunasi), `test_deploy_backup` (rasmlar arxivi va uni o'chirish).

**Promptdagi faktlardan farq qilgan joylar:**
- Branch: sessiya faqat `claude/practical-cray-qvquju` ga push qila oladi, shuning uchun `feat/public-site` o'rniga
  shu branch'da ishlandi va `main` ga PR ochildi (`main` ga to'g'ridan-to'g'ri merge/push qilinmadi). Ish davomida
  `main` ga VPS deploy va haridor sahifasi tuzatishlari merge qilindi — ular birlashtirildi (merge commit).
- "Sozlamalar" sahifasi sotuvchini 403 emas, `/home` ga yo'naltiradi (302) — u o'zgartirilmadi; yangi "Sayt"
  sahifalari esa topshiriq bo'yicha **403** qaytaradi (tekshiruv o'sha: `request.user.is_superuser`).
- `SiteSettings.get_solo()` `pk=1` emas, loyihadagi naqsh bo'yicha `singleton_key=1` bilan ishlaydi.
- `public_price` xususiyat (property): sahifa allaqachon o'qigan sozlamani `work.attach_site(site)` bilan beradi;
  biriktirilmasa narx hech qachon ko'rinmaydi (so'rov yubormaydi).
- `save_from_telegram(action, api)`: muallif — `action.chat_id` (ruxsat handler'da tekshirilgan), yuklab olish uchun
  `api` beriladi.
- Qabul qiluvchini tahrirlash formasi yo'q edi: "Saytga rasm joylay oladi" qo'shish formasida va jadvaldagi
  "Saytga ruxsat / Saytni o'chirish" tugmasida.
- WeasyPrint `ImageFile.LOAD_TRUNCATED_IMAGES = True` ni butun jarayonga yoqadi, shuning uchun yarim kelgan JPEG
  kulrang qism bilan ochilishi mumkin; botda bunga yo'l qo'yilmaydi (yuklab olishda `Content-Length` bilan
  solishtiriladi).
- PostgreSQL bu muhitda 16 (client'da 17) — migratsiya va testlar 16 da o'tdi.

## 21. Kalkulyator (2-bosqich): konstruktor va taxminiy narx (`claude/practical-cray-qvquju`, 2026-10-20)

Saytda yangi sahifa **`/kalkulyator/`** ("Narx hisoblash"): tashrif buyuruvchi tayyor modelni tanlaydi (deraza,
eshik, balkon bloki), o'lchamni santimetrda yozadi va chizmani o'zi o'zgartiradi; **taxminiy narx serverda**
hisoblanadi va faqat yakuniy, yaxlitlangan son qaytadi. Sukut bo'yicha **o'chiq** — admin materiallar narxini
kiritib, "Tayyorlik" hammasi ✓ bo'lgandan keyin yoqadi. Qo'ng'iroq formasi ("meni chaqiring"), rang, laminatsiya,
to'r va bir nechta profil tizimi bu bosqichda **yo'q** (3-bosqich).

**Tashrif buyuruvchi nima qiladi:**
1. Yuqorida **Deraza / Eshik / Balkon bloki** va tayyor modellar kartochkalari (har birida kichik chizma).
2. **Eni (sm)**, **Bo'yi (sm)** va **Soni** (1–20). Chegaralar ostida yozilgan (sukut: 30–350 × 30–280 sm).
3. Chizma o'lchamga mos (masshtabda): rom, impostlar, oyna (och ko'k), panel (kulrang, chiziqli), ochilish
   belgilari, tutqichlar, umumiy en (tepada), bo'y (chapda), har bo'lakning eni (pastda), bo'yi (o'ngda) va
   bo'lak ichida "45 × 190".
4. Bo'lak bosilsa (yoki klaviaturada Tab + Enter) — **"Ochilishi"** (8 xil, rasmchalari bilan), **"To'ldirish"**
   (Oyna / Panel / Pasti panel), **"Tik bo'lish" / "Yotiq bo'lish"** (mumkin bo'lmasa — sababi yoziladi),
   **"Birlashtirish"** va qismlar o'lchami (sm). Telefonda pastdan chiqadigan panel, kompyuterda o'ng ustunda.
5. Impostni (bo'laklar orasidagi chiziqni) barmoq yoki sichqoncha bilan surish mumkin — 1 sm qadam, har bo'lak kamida
   30 sm. **"Orqaga"** (30 qadam), **"Qaytadan"** (tanlangan model), **"Havolani nusxalash"** (`?m=...` — shu chizma
   bilan ochiladi).
6. Pastda doim ko'rinadigan narx: **"Taxminiy narx: 2 450 000 so'm"**, izoh (*"Narx taxminiy. Olib borish va
   o'rnatish narxi kirmaydi. Aniq narx uchun qo'ng'iroq qiling:"* + telefonlar), qo'ng'iroq va Telegram tugmalari.
   O'zgarishdan 400 ms keyin so'raladi ("Hisoblanmoqda…"); o'lcham noto'g'ri bo'lsa xato yoziladi va **so'rov
   yuborilmaydi**; internet bo'lmasa "Internet yo'q — narxni keyinroq ko'ring".

**Ochilish belgilari (chizmada va tugmalarda bir xil):** uzuq chiziqlar **oshiq-moshiq tomonidagi ikki burchakdan**
boshlanib, **tutqich tomonining o'rtasida** uchrashadi. `*_left` — oshiq-moshiq chapda, tutqich o'ngda. Fortochka —
pastki ikki burchakdan tepaning o'rtasiga. Deraza tabaqasida tutqich yon tomonning o'rtasida (fortochkada — tepada),
eshik tabaqasida — pastdan **1000 mm** balandlikda richag. Ikki tabaqali eshik = yonma-yon `door_left` + `door_right`:
ikkala tabaqa ham ochiladi, ikkalasida tutqich bor, o'rtada uchrashadi.

**Narx qanday hisoblanadi** (`src/services/calculator/`):
1. Chizmadan bitta buyum uchun miqdorlar (mm da butun son, oxirida m va m² — `Decimal`, 0.001 aniqlik): rom
   perimetri, impostlar, ochiladigan deraza tabaqalari, eshik tabaqalari, jami profil (armatura), oyna yuzasi (har
   tomondan "Oyna chegarasi" — sukut 50 mm — ayiriladi), panel yuzasi, rezina, shtapik, tabaqa/fortochka/eshik soni,
   buyum yuzasi.
2. Har faol material: miqdor × koeffitsiyent × soni × (1 + chiqindi %). **Soni bar'ga yaxlitlashdan oldin
   ko'paytiriladi.**
3. **Bir xil CRM mahsulotidagi qatorlar qo'shiladi**, keyin **6 metrlik bar soniga yuqoriga** yaxlitlanadi; qo'lda
   narxli qatorlar alohida.
4. × narx → tannarx; + ustama (sukut 30 %); **10 000 so'mga yuqoriga** yaxlitlanadi.
5. Biror faol material narxsiz bo'lsa (yoki bu tur uchun faol material yo'q) — narx **chiqmaydi**, "Narxni aniqlash
   uchun qo'ng'iroq qiling" (yarim narx hech qachon ko'rsatilmaydi).

**Misollar** (Rom profili 6 m bar — 210 000 so'm, boshqa materiallar o'chiq):
- 100 × 100 sm deraza (1 m²), ochilmaydi: rom 4 m → **1 bar** → 210 000 → +30 % = 273 000 → **280 000 so'm**.
- O'rtasidan tik bo'lingan: impost 1 m. Impost **boshqa** mahsulot (150 000): 1 bar + 1 bar = 360 000 →
  468 000 → **470 000**. Impost **o'sha** mahsulot: 4 + 1 = 5 m → hali ham **1 bar** → **280 000**.
- 90 × 190 eshik: rom 5.6 m → 1 bar (chiqindi 0 %); chiqindi 10 % qo'yilsa 6.16 m → **2 bar** → 550 000. Shuning
  uchun bar bilan sotiladigan profillarda chiqindini 0 qoldiring — donaga yaxlitlash zaxirani o'zi beradi.
- 3 dona 100 × 100: 3 × 4 = 12 m → **2 bar** (har biriga alohida 1 bardan 3 bar emas).

**Narx manbai (CRM qoidasi):** sotuv formasi ombor qatorini tanlaydi va uning **`Warehouse.sell_price`** sini oladi
(`DocOrderItem.save`). Xarid omborga `Warehouse.objects.filter(product=...).first()` qatoriga yozadi — ya'ni
mahsulotda bitta qator bo'ladi; agar bir nechta bo'lsa, kalkulyator ham **o'sha qatorni** oladi (eng yangi
`added_at`, keyin eng katta id). Qoldiq (miqdor) qaralmaydi. Sotish narxi 0 bo'lsa — "narx yo'q".
Hozir CRM'da faqat profil mahsulotlari bor; oyna, furnitura, armatura, rezina uchun **qo'lda narx**
("Narx manbai: Qo'lda narx"). Keyin CRM'da mahsulot paydo bo'lsa, materialni "CRM mahsuloti" ga o'tkazasiz.

**Tashrif buyuruvchi hech qachon ko'rmaydi:** materiallar nomi, miqdori, birlik narxi, ustama va tannarx. Narx so'rovi
javobida faqat `ok`, `price`, `price_text`, `note`, `phones` (yoki `reason`) bor — testda kalitlar to'plami
tekshiriladi. Batafsil hisob faqat adminning **"Sinab ko'rish"** sahifasida.

**Admin: "Sayt → Kalkulyator"** (faqat administrator; sotuvchiga 403):
- **`/site/calculator/`** — "Tayyorlik" ro'yxati (har tur uchun faol material; har faol materialning narxi; har tur
  uchun faol model; ishlatilgan CRM mahsulotlarining omborda sotish narxi — har biri ✓/✗, ✗ larda tuzatish
  havolasi), "Materiallar va modellar" soni va **Sozlamalar**: ustama %, yaxlitlash, izoh, kalkulyator telefoni (bo'sh
  — sayt telefonlari), o'lcham chegaralari (mm), oyna chegarasi, **"Kalkulyator yoqilgan"**. Biror ✗ bo'lsa yoqib
  bo'lmaydi — xatoda nima yetishmasligi ro'yxat bo'lib chiqadi.
- **Materiallar** (`/site/calculator/components/`): guruh bo'yicha (Profil, Oyna va panel, Furnitura, Boshqa), 20
  tadan; nomi, turlar, miqdor, koeffitsiyent, chiqindi, narx manbai, **hozirgi birlik narxi** (yo'q bo'lsa sariq
  "narx yo'q"), dona uzunligi, holati. Formada CRM mahsuloti qidiruv bilan tanlanadi, "Qo'lda narx" tanlansa —
  narx maydoni; har bir "Miqdor" turining izohi ochiladigan ro'yxatda.
- **Modellar** (`/site/calculator/templates/`): kichik chizmalar bilan ro'yxat; tahrirlashda **saytdagi
  konstruktorning o'zi** (narxsiz) — chizasiz, "Saqlash" chizmani yashirin maydonga yozadi, server uni tekshiradi.
- **Sinab ko'rish** (`/site/calculator/test/`): saytdagi konstruktor + jadval: material, miqdor (1 dona), chiqindi,
  jami, dona uzunligi, barlar, birlik narxi, summa; pastida tannarx, ustama, jami, yaxlitlangan narx. Kalkulyator
  o'chiq bo'lsa ham ishlaydi. Yakuniy narx saytdagi bilan bir xil (brauzer tekshiruvida solishtirildi).

**Yoqishdan oldin admin nimalarni to'ldiradi** (migratsiya 13 ta materialni **o'chiq va narxsiz** yaratadi):
Rom profili, Impost, Deraza tabaqasi profili, Eshik profili — "CRM mahsuloti" (omborda sotish narxi bilan), dona
uzunligi 6; Armatura (m), Oyna (m²), Sendvich panel (m²), Rezina (m), Shtapik (m), Deraza furniturasi (dona),
Fortochka furniturasi (dona), Eshik furniturasi (dona), Porog (dona) — "Qo'lda narx". Har birini "Faol" qiling.

**Tayyor modellar** (migratsiya, faqat jadval bo'sh bo'lsa): Deraza 1 tabaqali (70 × 120, ochiladi-qiyalaydi),
Deraza 2 tabaqali (130 × 140), Deraza 3 tabaqali (200 × 140), Fortochkali deraza (130 × 140: ochilmaydigan + tepasi
fortochka), Eshik 1 tabaqali (90 × 200), Eshik pastki qismi panelli (90 × 200, "Pasti panel"), Eshik 2 tabaqali
(140 × 200, ikkala tabaqa ochiladi), Balkon bloki (160 × 210: pasti panelli eshik + tepasi ochiladigan deraza,
pasti panel). Hammasi qoidalarga sig'di — hech biri soddalashtirilmadi.

**Chizma qoidalari (Python va JS da bir xil, xabarlar ham):** en/bo'y sozlamadagi chegarada; har bo'lak kamida
30 sm; bo'lish chuqurligi 3 darajagacha; 8 bo'lakkacha; bitta bo'lish 2–4 qism, qismlar yig'indisi aynan teng; eshik
tabaqasi faqat eshik va balkon blokida va faqat pastki qismda; panel faqat eshik/balkonda; "Pasti panel" (panel
balandligi min(70 sm, tabaqaning yarmi)) faqat eshik tabaqasida; soni 1–20; noma'lum maydon — xato. Umumiy
namunalar: `src/services/calculator/fixtures/*.json` (25 ta) — ham `schema.py`, ham `calc-model.js` dan o'tadi.

**Xavfsizlik:** narx so'rovi (`POST /kalkulyator/narx/`, faqat ommaviy hostda): JSON 8 KB gacha (oshsa 413), qat'iy
tekshiruv (400, o'zbekcha xabar va yo'l `root.items[1]`), CSRF tokeni (sahifa cookie qo'yadi), bitta IP dan
daqiqada 60 ta (keyin 429 "Juda ko'p so'rov…"; Django cache — sukut bo'yicha har gunicorn jarayonida alohida),
kalkulyator o'chiq bo'lsa 404. Admin endpoint'i (`/site/calculator/estimate/`) faqat superuser.

**Texnik:**
- Migratsiyalar: **`core.0021_calculator`** (sxema: `site_settings` ga 10 ta `calc_*` ustun, `calc_components`,
  `calc_templates`, constraint'lar) va **`core.0022_calculator_defaults`** (ma'lumot: 8 model, 13 material; ikkinchi
  marta hech narsa qo'shmaydi). `makemigrations --check`: o'zgarish yo'q. `ekopen_ui` da 0020 → 0022 → 0020 →
  0022 sinab ko'rildi. Client dump bu muhitda yo'q — tekshirilmadi.
- So'rovlar: narx — ko'pi bilan 3 ta (sozlama, materiallar + mahsulotlar, ombor narxlari bitta `DISTINCT ON`);
  sahifa — 2 ta (sozlama, modellar); `sitemap.xml` — 4 ta (kalkulyator yoqilganmi — +1).
- Fayllar: `static/js/calc-model.js` **17.8 KB** (sof funksiyalar), `static/js/calc.js` **30.1 KB** (chegara 30 KB =
  30 720 B), `static/js/calc-test.js` 2.5 KB (faqat "Sinab ko'rish"), `frontend/calc.css` (ikkala CSS to'plamiga
  import; CRM qorong'i temada ham ishlaydi). `site.css` 18.3 → **24.9 KB** (+6.6 KB, chegara +8 KB). Kutubxona yo'q.
- Sayt sarlavhasidagi telefon tugmasi endi 1024 px dan (ilgari 768): menyuga "Narx hisoblash" qo'shilgach planshetda
  sarlavha sig'may qolardi; planshetda telefon bosh sahifa va "Aloqa" da bor.

**Brauzer tekshiruvi** (`UI_CHECK_CHROMIUM=/opt/pw-browsers/chromium python tools/ui_check.py --site --flows
--offline --out-dir /home/server/ekopen_ui_measure/calculator`): ommaviy sahifalar (endi `/kalkulyator/` bilan) 5 ta
o'lchamda, CRM "Sayt" sahifalari (kalkulyatorning 6 ta sahifasi bilan) 360 va 1366 da, yorug' va qorong'i; sotuvchi —
403. Oqimlar 360×740, 414×896, 1366×768 (sayt faqat yorug'), qorong'i — CRM "Sinab ko'rish" 360×740: "Eshik 1
tabaqali" 90 × 190 → chizma nisbati to'g'ri, narx chiqdi → tik bo'lish, `door_left` + `door_right` → **2 ta
tutqich**, narx o'zgardi (3 420 000 so'm, seed narxlari) → impost 10 sm chapga → **35 / 55**, "Orqaga" → 45 / 45 →
en 20 sm → xato, **so'rov yo'q** → havola yangi sahifada o'sha chizmani ochdi → "Sinab ko'rish" da o'sha chizma —
**narx bir xil**. Narx o'zgarishdan ~420 ms keyin (400 ms kutish + ~20 ms server). Yonga surilish, konsol xatosi,
tashqi so'rov — 0. **Jami muammo: 0.** Skrinshotlar — `/home/server/ekopen_ui_measure/calculator/` (`flows/` —
oqim qadamlari).

**Testlar:** `python manage.py test src` — **580 ta, OK (skipped=23)**, yangi 60 ta: `test_calculator_models`,
`test_calculator_estimator` (A–J misollar qo'lda hisoblangan raqamlar bilan, so'rovlar soni, xato xabarlari, umumiy
namunalar), `test_calculator_public` (sahifa, navigatsiya, endpoint: kalitlar, 400/413/429/404, CSRF),
`test_calculator_crm`, `test_calculator_js` (`node tools/test_calc_model.mjs` — node bor, ishladi: 31 tekshiruv,
25 namuna; node bo'lmasa o'tkazib yuboriladi).

**Promptdagi faktlardan farq qilgan joylar:**
- Branch: sessiya faqat `claude/practical-cray-qvquju` ga push qila oladi — `feat/calculator` o'rniga shu branch
  (oldingi PR merge qilingani uchun `main` dan qayta boshlangan) va `main` ga PR.
- Bo'lakni o'sha yo'nalishdagi bo'lishning ichida bo'lsangiz, yangi daraja ochilmaydi — qism shu bo'lishga qo'shiladi
  (4 tagacha); chuqurlik tejaladi. `resize`/`setSizes` qismlarni minimal o'lchamdan kichraytirmaydi (iloji bo'lsa).
- Ochilish turlarining tugma matnlari va ekran o'quvchi matnlari serverdan (`calc-config`) keladi, "Sinab ko'rish"
  jadvali alohida `calc-test.js` da — `calc.js` 30 KB chegarasiga sig'ishi uchun va sayt sahifasi admin kodini
  yuklamasligi uchun.
- Sayt faqat yorug' temada (1-bosqichdan), shuning uchun qorong'i oqim — CRM "Sinab ko'rish".

## 22. Saytdan arizalar (3-bosqich): "Menga qo'ng'iroq qiling" (`claude/practical-cray-qvquju`, 2026-10-20)

Saytdagi tashrif buyuruvchi ism va telefon qoldiradi — usta va ega darhol botda xabar oladi (kalkulyatordan bo'lsa,
**chizma rasmi** bilan). Ariza hech qachon yo'qolmaydi: bot o'chiq yoki internet yo'q bo'lsa ham CRM'ga yoziladi va
bot qaytganda yuboriladi; arizani oladigan odam belgilanmagan bo'lsa ham CRM'da "Arizalar" da badge bilan chiqadi.

**Tashrif buyuruvchi nimani ko'radi:**
1. **Kalkulyatorda** narx ostida asosiy tugma **"Menga qo'ng'iroq qiling"** (narx "aniqlanmagan" bo'lsa ham —
   aynan o'shanda qo'ng'iroq kerak). Telefonda pastdan chiqadigan oyna, kompyuterda o'rtada: tepada model nomi,
   "140 × 200 sm · 2 dona", narx (yoki "Narx aniqlanmagan") va chizmaning kichik nusxasi; ostida "Ismingiz",
   "Telefon raqamingiz" (yozayotganda "+998 90 123 45 67" ko'rinishiga keladi), "Izoh (ixtiyoriy)" va **"Yuborish"**.
   Yuborilgach — "Rahmat! Arizangiz qabul qilindi…" va "Qo'ng'iroq qilish" tugmasi. Chizma o'zgartirilsa, forma
   yana ochiladi. Esc yopadi, fokus tugmaga qaytadi.
2. **Bosh sahifada** "Aloqa" bo'limida telefonlar yonida qisqa forma "Qo'ng'iroq qilishimizni xohlaysizmi?".
3. **Har bir ish sahifasida** "Shunga o'xshash ish kerak — qo'ng'iroq qiling" formasi (ariza qaysi ishdan kelgani
   yoziladi). Bu ikkala forma JavaScript'siz ham ishlaydi: yuborilgach `/ariza/rahmat/` sahifasi ochiladi; xato
   bo'lsa — o'sha sahifa, xato maydon ostida, yozilganlar saqlangan.
4. "Sayt sozlamalari" → **"Saytda ariza formasi"** o'chirilsa — formalar yo'qoladi, faqat telefon tugmalari qoladi;
   matnni "Ariza qabul qilinganda matn" maydonida o'zgartirish mumkin.

**Usta botda nimani oladi** (oddiy matn; telefonni bosib qo'ng'iroq qilsa bo'ladi; misol — soxta ma'lumot):
```
Saytdan yangi ariza #57
Ism: Dilshod Karimov
Telefon: +998900001234
Model: Eshik 2 tabaqali, 140 × 200 sm, 2 dona
Taxminiy narx: 7 280 000 so'm
Izoh: Ertalab qo'ng'iroq qiling
Manba: Kalkulyator
Holati: Yangi
CRM: https://crm.ekopenchi.uz/site/leads/57/
```
Kalkulyatordan kelgan ariza — chizma rasmi (PNG) va shu matn rasm izohi sifatida; "Aloqa" va ish sahifasidan —
oddiy xabar (Model va narx qatorlarisiz; "Manba: Ish: <ish nomi>").
**Tugmalar:** **[Bog'landim] [Bekor]** → bosilsa holat "Bog'lanildi — <kim>, 14:05", tugmalar **[Kelishildi]
[Bekor]** ga almashadi; **Kelishildi** → tugmalar yo'qoladi. **Bekor** avval so'raydi: "Ariza #57 bekor
qilinsinmi?" → "Ha, bekor qilish" / "Yo'q". Bosgan odamning xabari darhol, boshqa qabul qiluvchilarniki botning
keyingi aylanishida yangilanadi. Eski xabardagi tugma holatni orqaga qaytarmaydi ("Holati allaqachon: Kelishildi").
Tugmani faqat "Saytdan arizalar keladi" belgilangan xodim bosa oladi, boshqalarga "Ruxsat yo'q.".

**Kimga boradi:** "Sozlamalar → Telegram" da qabul qiluvchiga **"Saytdan arizalar keladi"** (yangi qo'shishda
belgilash yoki ro'yxatdagi "Arizalar yuborilsin" tugmasi); ro'yxatda "Arizalar" belgisi. Migratsiya saytga rasm
joylay oladigan (usta) faol qabul qiluvchilarga buni o'zi yoqadi; egasi o'zini qo'lda belgilaydi.

**CRM: "Sayt → Arizalar"** (faqat administrator; sotuvchiga 403):
- Menyuda **"Arizalar"** va yangi arizalar soni (badge; "Sayt" yopiq bo'lsa — uning yonida). Son 30 soniya
  keshlanadi, yangi ariza yoki holat o'zgarsa darhol yangilanadi.
- **Ro'yxat** (20 tadan): Hammasi / Yangi / Bog'lanildi / Kelishildi / Bekor qilindi yorliqlari sonlari bilan,
  manba, sana oralig'i, telefon yoki ism bo'yicha qidiruv; ustunlar — sana, ism, telefon (bosib qo'ng'iroq), manba
  (ish nomi bilan), model va o'lcham, taxminiy narx, holat, "Botga: 2/2 yuborildi" (yetmagan bo'lsa sariq belgi).
  Tepada: bu oy nechta ariza, nechtasi kelishildi, nechtasi bekor va kelishuv foizi.
- **Batafsil:** chizma (saytdagi chizma bilan bir xil) va **"Rasmni yuklab olish"** (botdagi PNG); ism, telefon
  (qo'ng'iroq va nusxalash), izoh, manba, sana, IP izining 8 belgisi (bir qurilmadan qayta yuborganini ajratish
  uchun) va brauzer; **ariza paytidagi narx** va **hozirgi narx** (farq qilsa "Narxlar o'zgargan"); **"Sinab
  ko'rish'da ochish"** — o'sha chizma batafsil hisob-kitob bilan; holat tugmalari (botdagi xabarlar ham
  yangilanadi), ichki izoh; botga yuborilish jadvali (kimga, holat, urinish, xato, vaqt) va yuborilmagan yoki
  bloklangan qatorda **"Qayta yuborish"**.
- **"Haridor qilish"**: haridor qo'shish formasi ism (ism + familiya) va telefon bilan to'ldirilgan holda ochiladi;
  "Saqlash" dan keyin haridor shu arizaga bog'lanadi va ariza sahifasi qayta ochiladi. Shu raqamli haridor allaqachon
  bo'lsa (raqam qanday yozilganidan qat'i nazar), o'rniga "Bu raqamli haridor bor: <ism>" va **"Bog'lash"**.
- **"O'chirish"** (tasdiq bilan): ariza va uning bot yuborishlari butunlay o'chadi — bu shaxsiy ma'lumot, egasi
  o'chira olishi kerak.

**Spamdan himoya (captcha'siz):**
- Yashirin "website" maydoni: robot to'ldirsa, javob "qabul qilindi" kabi, lekin hech narsa saqlanmaydi.
- Forma ochilganiga **3 soniyadan kam** bo'lsa — "Iltimos, formani to'ldirib, qaytadan yuboring."; **6 soatdan
  ko'p** (yoki imzo soxta) bo'lsa — "Sahifa eskirgan. Sahifani yangilab, qaytadan yuboring." (vaqt serverda imzolanadi).
- Bir xil telefon va bir xil chizma (chizmasiz bo'lsa — bir xil manba/ish) **30 daqiqa** ichida — yangi ariza
  yaratilmaydi, tashrif buyuruvchi baribir "qabul qilindi" ni ko'radi.
- Bitta IP dan **soatiga 5 ta**, bitta telefondan **sutkasiga 3 ta**, butun saytga **sutkasiga 200 ta** ariza;
  oshsa — "Juda ko'p ariza. Iltimos, telefon orqali bog'laning: <telefon>". Bundan tashqari endpoint kalkulyator
  bilan umumiy daqiqasiga 60 so'rov cheklovida.
- Ism 2–60 belgi (harf, bo'sh joy, apostrof, chiziqcha), telefon +998 va 9 raqam, izoh 500 belgigacha (boshqaruv
  belgilari olib tashlanadi), chizma kalkulyator qoidalari bilan qayta tekshiriladi; narx **serverda qayta
  hisoblanadi** — brauzer yuborgan narxga qaralmaydi. JSON 8 KB gacha. CSRF himoyasi (cookie orqali, sessiyasiz:
  sayt sessiya ochmaydi).
- **IP manzil saqlanmaydi** — faqat `sha256(SECRET_KEY + IP)` (cheklov uchun). Javoblarda tannarx, materiallar,
  ustama, qabul qiluvchilar yoki ariza raqami yo'q. Loglarda ism, telefon va izoh yo'q — faqat ariza / yuborish
  raqami.

**Yetkazish ishonchliligi** (`SiteLeadDelivery` — `CustomerNotification` uslubidagi navbat): har qabul qiluvchiga
bitta qator. Internet yo'q, Telegram ishlamayapti, 429 yoki token xato — qator navbatda qoladi, bot qaytganda
yuboriladi (429 da Telegram aytgan vaqt kutiladi). Qabul qiluvchi botni bloklagan yoki chat topilmasa — faqat uning
qatori "Bloklangan", boshqalarga boradi. Boshqa xatoda 5, 10, 20, 40 soniyadan keyin qayta urinadi, 5-urinishdan
keyin "Yuborilmadi" (CRM'da "Qayta yuborish" bor). Bitta buzuq ariza botni to'xtatmaydi. Hech narsa bo'lmasa bot
aylanishi bitta so'rov qiladi.

**Texnik:**
- Migratsiyalar: **`core.0023_site_leads`** (sxema: `site_leads`, `site_lead_deliveries`, `telegram_recipients`
  ga `receives_site_leads`, `site_settings` ga `leads_enabled` va `lead_success_text`) va
  **`core.0024_site_leads_recipients`** (ma'lumot: faol, saytga rasm joylay oladigan qabul qiluvchilarga
  `receives_site_leads`; orqaga qaytarish hech narsa qilmaydi). `makemigrations --check`: o'zgarish yo'q.
- Yangi sozlama **`CRM_SITE_URL`** (botdagi "CRM:" havolasi): lokalda sukut `http://localhost:8088`, VPS'da
  sukut `https://<SITE_DOMAIN>` (`.env.prod` da o'zgartirish mumkin).
- Chizma rasmi (`src/services/calculator/render.py`, Pillow, shrift fayli yo'q — `ImageFont.load_default(size=…)`,
  Pillow 12.3): `calc.js` chizmasi bilan bir xil profil enlari, ochilish belgilari, tutqichlar va o'lcham
  chiziqlari; narx rasmda yo'q. 8 ta tayyor model: **9.7–20 KB**, bittasi **66–170 ms**. Brauzerdagi SVG bilan
  yonma-yon juftliklar — `/home/server/ekopen_ui_measure/leads/render/`. Farqlar: shrift boshqa (o'lcham
  yozuvlari oddiy, SVG da qalin), "×" o'rniga "x" (o'rnatilgan shriftda "×" belgisi yo'q), tutqich va o'lcham
  yozuvlari masshtabga qarab bir oz boshqacha kattalikda, SVG dagi impost "tutqichi" (yashil, surish uchun)
  rasmda yo'q.
- So'rovlar: ariza endpoint'i — ko'pi bilan **6** (sozlama, takror/cheklovlar bitta aggregate'da, narx 2,
  ariza, yuborishlar bitta `INSERT … SELECT`); CRM ro'yxati — arizalar soniga bog'liq emas; badge — 30 s kesh.
- Hajm: `site.css` 24.9 → **26.4 KB** (+1.5 KB, chegara +4 KB); `calc.js` 30.1 → **30.7 KB** (+0.6 KB) va yangi
  `static/js/lead.js` **6.4 KB** (jami +7 KB, chegara +8 KB). Kutubxona yo'q.
- CRM "Kalkulyator" chizmasidagi oyna rangi pushti chiqardi (2-bosqichdan): rang `oklch` da aralashtirilganda
  oq rangning "tusi" 0 bo'lgani uchun ko'k pushtiga burilardi — endi `oklab` da aralashtiriladi.

**Brauzer tekshiruvi** (`UI_CHECK_CHROMIUM=/opt/pw-browsers/chromium python tools/ui_check.py --site --flows
--render-pairs --offline --out-dir /home/server/ekopen_ui_measure/leads`; bot ishlamaydi — yuborishlar navbatda
qoladi va shu tekshiriladi): sayt sahifalari 5 ta o'lchamda, CRM "Sayt" sahifalari ("Arizalar" ro'yxati va
batafsil bilan) 360 va 1366 da, yorug' va qorong'i; sotuvchi — 403. Ariza oqimlari 360×740, 414×896, 1366×768:
kalkulyator → "Eshik 2 tabaqali", 140 × 200, soni 2 → "Menga qo'ng'iroq qiling" → oynada xulosa va chizma → darhol
yuborish rad etildi ("Iltimos, formani to'ldirib…") → 3 soniyadan keyin yuborildi → bazada 1 ta ariza, narxi
saytdagi bilan bir xil, 1 ta navbatdagi yuborish → Esc oynani yopdi, fokus tugmaga qaytdi → o'sha ariza qayta →
"qabul qilindi", bazada baribir 1 ta; bosh sahifa formasi JavaScript'siz → `/ariza/rahmat/`; ish sahifasi formasi →
`source=work` va to'g'ri ish. CRM: badge soni to'g'ri, ro'yxatda yangi arizalar, chizma chiqdi, "Sinab ko'rish'da
ochish" o'sha chizmani ochdi (JS `decode` = bazadagi chizma), "Bog'lanildi" → badge bittaga kamaydi. Yonga surilish,
konsol xatosi, tashqi so'rov — 0. **Jami muammo: 0.** Skrinshotlar — `/home/server/ekopen_ui_measure/leads/`
(`flows/` — oqim qadamlari, `render/` — PNG va SVG juftliklari, `crm/` — CRM sahifalari).

**Testlar:** `python manage.py test src` — **686 ta, OK (skipped=23)**, yangi 105 ta: `test_site_leads_models`,
`test_site_leads_service`, `test_calculator_render`, `test_site_leads_public`, `test_site_lead_bot`,
`test_site_leads_crm` (Python `encode` → `calc-model.js` `decode` node bilan ham). O'zgargan eski testlar: ommaviy
sahifada endi faqat `/ariza/` ga yuboradigan forma bo'lishi mumkin, kalkulyator config'ida `lead` kaliti, `site.css`
chegarasi (24 883 + 4 096 B), bosh sahifa so'rovlar testida badge keshi oldindan isitiladi, smoke testda yangi
yo'llar.

**Promptdan farq qilgan joylar:**
- Branch: sessiya faqat `claude/practical-cray-qvquju` ga push qila oladi — `feat/site-leads` o'rniga shu branch
  (`main` dan qayta boshlangan) va `main` ga PR.
- `CustomerNotification` da vaqtli qayta urinish (`next_attempt_at`) yo'q edi: arizada botning o'z kutish raqamlari
  (5 → 120 s, ikki baravardan) olindi; urinishlar soni (5) va "offline/bloklangan" qoidalari bir xil.
- Cheklovlar va takror tekshiruvi alohida `count()` lar o'rniga bitta aggregate so'rovda (6 so'rov chegarasi uchun).
- "Haridor qilish" — `next` usuli: haridor formasi to'ldirilib ochiladi va saqlangach arizaga bog'lanadi;
  combobox o'rniga bir xil raqamli haridor bo'lsa "Bog'lash" tugmasi.
- Client dump bu muhitda yo'q — `migrate` client bazasida tekshirilmadi (`ekopen_ui` da 0022 → 0024 o'tdi).

## 23. Sayt dizayni (yangilangan) (`claude/practical-cray-qvquju`, 2026-10-20)

Ommaviy sayt (`templates/public/`) yangi ko'rinishda: Ekopen ranglari (to'q ko'k + to'q sariq), o'z shrifti, o'z
belgisi, qorong'i rejim, telefonda pastki tugmalar va pastga aylantirganda ochiladigan bo'limlar. **CRM o'zgarmagan:**
`frontend/app.css`, `static/css/app.css` (sha256 test bilan qotirilgan), CRM shablonlari va JS'iga tegilmagan;
`frontend/calc.css` (CRM bilan umumiy) ham o'zgarmagan — sayt kalkulyatori faqat `site.css` dagi `.site-calc`
qoidalari bilan qayta bo'yalgan, `calc.js` xatti-harakati o'sha.

**Ranglar** (`frontend/site.css`, `@theme` da `light-dark()` tokenlar; shablonlarda xom rang yo'q):

| Token | Yorug' | Qorong'i | Qayerda |
|---|---|---|---|
| `paper` / `card` | `#fbf9f5` / `#fffdfa` | `#0c0e1c` / `#141728` | fon, kartalar |
| `ink` / `muted` | `#171b30` / `#535769` | `#e5e7f0` / `#a7aab8` | matn, ikkinchi darajali matn |
| `indigo` | `#2c317f` | `#909fe9` | sarlavha belgilari, ikkinchi tugma, raqamlar bloki |
| `flame` | `#e55b00` | `#f67f2f` | asosiy tugma, sarlavhaning oxirgi so'zi, fokus chizig'i |
| `flame-strong` / `flame-soft` | `#bf3c00` / `#ffebd9` | `#ff9b50` / `#411e0d` | kichik yorliqlar, nishonlar |

To'q sariq — ekranning ~8 % idan kami (faqat asosiy tugma, belgi va urg'u). Kontrast (WCAG AA): matn/fon 16.1 va
15.6, ikkinchi matn 6.8 va 8.3, tugma matni / to'q sariq 4.8 va 6.6, `flame-strong` / `flame-soft` 4.7 va 7.1;
to'q sariq matn faqat katta sarlavhada (3.4 : 1, yumshoq yog'du ustida ham ≥ 3). Yorug' `flame` 66 % → 64 %
(`#ec6100` → `#e55b00`) qilindi — sarlavha so'zi to'q sariq yog'du ustida 2.9 : 1 chiqardi.

**Shrift va belgi:** Onest (OFL, `static/fonts/OFL-Onest.txt`), o'zimizda — CDN yo'q: `onest-latin.woff2` 24.5 KB
(oldindan yuklanadi), `onest-latin-ext.woff2` 9.3 KB (o'zbek `oʻ gʻ` va boshqalar), `onest-cyrillic.woff2` 11.3 KB;
og'irlik o'qi 400–800, jami **45.1 KB** (46 208 B, chegara 60 KB). Shrift kelguncha Arial/Roboto `size-adjust 103.6 %` bilan —
almashganda matn surilmaydi. Belgi — `partials/logo.html` dagi SVG: ramka, impost va to'q sariq ochiladigan burchak
(Ekopen'ning "pazl" logotipi ishlatilmagan), "Ekopen**chi**" so'zi; `public-favicon.svg` (272 B) va
`public-apple-touch-icon.png` (180 px, 4 KB).

**Hamma sahifalarda:** shaffof (glass) yuqori panel, telefonda butun ekranli menyu (Esc yopadi, fokus qaytadi),
`aria-current` bilan menyu, "Asosiy qismga o'tish" havolasi, 44 px dan kichik bosiladigan joy yo'q, sahifa
tepasida aylantirish chizig'i, `@view-transition` (sahifalar orasida yumshoq o'tish; ish rasmi ro'yxatdan ish
sahifasiga "uchib" o'tadi). **Qorong'i rejim** qurilmaga ergashadi; pastdagi "Avtomatik / Yorug' / Qorong'i"
(radio guruh) tanlovi `localStorage` da (`try/catch`; maxfiy rejimda ham ishlaydi), `<head>` dagi 156 baytli skript
uni sahifa chizilishidan oldin qo'llaydi (oq chaqnash yo'q). Sayt **sessiyaga tegmaydi** (cookie faqat CSRF).
**Telefonda pastki panel:** "Qo'ng'iroq / Narx / Telegram" ("Narx" — kalkulyator yoqilgan bo'lsa); pastga
aylantirganda yashirinadi, tepaga — qaytadi, forma maydoniga yozayotganda chiqmaydi.

**Bosh sahifa bo'limlari** (tartib bilan):
1. **Bosh qism** — sarlavha (`hero_title`, oxirgi so'zi to'q sariq; bo'sh bo'lsa "Issiq va jim uy — Andijonda"),
   tugmalar, "Bepul o'lchov · Kafolat N yil · N yillik tajriba" belgilari, katta rasm: tanlangan ish (`hero_work`) →
   eng so'nggi ish → chizilgan deraza (SVG); "800+ bajarilgan ob'ekt" suzib turgan belgisi. Rasm `fetchpriority=high`
   va `<link rel=preload>` bilan.
2. **Raqamlar** (bento) — ob'ektlar, tajriba, kafolat, "Bepul o'lchov"; ko'ringanda 0 dan sanaydi (son HTML'da tayyor
   turadi; sanash ustiga chiziladi — joy o'zgarmaydi). Hamma raqam bo'sh bo'lsa blok yo'q.
3. **Bajarilgan ishlar** — telefonda yonga suriladigan qator va nuqtalar, kompyuterda 3 ustunli to'r (birinchisi
   katta); tur bo'yicha tugmalar.
4. **"Deraza qanday yasaladi"** — to'q fonli, ekranga mahkamlanadigan bo'lim: aylantirgan sari deraza 5 bosqichda
   yig'iladi (profil → armatura → impost va tabaqa → oyna → furnitura), chapda shu bosqich matni. CSS scroll
   timeline (`--build`) bilan; u yo'q brauzerda `site.js` `--p` va `.is-on` yozadi; "harakatni kamaytirish" yoki
   JavaScript'siz — oddiy ro'yxat va tayyor deraza.
5. **Qanday ishlaymiz** — 4 qadam, aylantirganda chiziq chizilib boradi va nuqtalar to'ladi.
6. **Kalkulyator** — qisqa matn va o'zi ochiladigan deraza animatsiyasi (kalkulyator yoqilgan bo'lsa).
7. **Xizmatlar**, 8. **Ko'p beriladigan savollar** (`faq_text`, `<details>`, FAQPage JSON-LD), 9. **Biz haqimizda**,
10. **Aloqa** — to'q fonli blok: telefonlar, Telegram, Instagram, manzil, ish vaqti, "Xaritada ochish" va ariza formasi.

**Boshqa sahifalar:** ishlar ro'yxati (masonry, yopishqoq tur tugmalari, pastda chaqiruv bloki), ish sahifasi (katta
rasm, galereya + lightbox, o'ngda "Shunga o'xshash ish kerak" kartasi, o'xshash ishlar qatori), kalkulyator
(tokenlar bilan; narx paneli shaffof, narx telefonda tugmalar ostiga kirmaydi), "Rahmat", 404 va "Sayt vaqtincha
yopiq" — rasmli kartalar.

**Animatsiyalar:** `.reveal`, `.reveal-stagger`, `.parallax-soft`, `.draw-line`, `.scroll-progress` — CSS scroll
timeline'lar bilan (asosiy oqimda ish yo'q); timeline yo'q brauzerda bitta `IntersectionObserver` va bitta passiv
scroll tinglovchi (`requestAnimationFrame`). Yashirin boshlang'ich holat faqat `html.js` ostida va birinchi ekrandagi
narsalar `.seen` — JavaScript'siz, eski brauzerda va to'liq sahifa skrinshotida hamma matn ko'rinadi.
`prefers-reduced-motion` — hech narsa qimirlamaydi.

**SiteSettings — yangi maydonlar** ("Sayt sozlamalari" → **"Bosh sahifa"** kartasi, oxirgi guruh): "Bosh sarlavha"
(90 belgi), "Bosh rasm" (faqat saytdagi ishlar; bo'sh — eng so'nggisi), "Tajriba, yil" (1–60), "Bajarilgan
ob'ektlar" (≤ 1 000 000), "Kafolat, yil" (1–30), "Bepul o'lchov" (sukut: ha), "Savol-javoblar" (har qatorda
`Savol? | Javob.`; buzuq qator raqami bilan xato: "2-qatorda savol yoki javob bo'sh…"). Migratsiya — bitta:
**`core.0025_site_home_content`** (faqat ustun qo'shadi). `makemigrations --check`: o'zgarish yo'q.

**"Qorong'i rejimda narx chiqmadi" (`ui_check`: "calculator phone-s dark price None" lekin "ok"):** sahifada xato
yo'q edi — `tools/ui_check.py` dagi `calc_flows()` sayt kalkulyatori oqimini faqat `theme == "light"` da ishlatardi;
qorong'i qatorda faqat CRM "Sinab ko'rish" ochilardi, `row["price"]` hech qachon yozilmas va hech narsa
solishtirilmasdi. Endi oqim har qatorda o'z rang sxemasida (360 va 1366 qorong'i ham) to'liq yuradi, narx bo'lmasa
"no public price" va narx admin narxidan farq qilsa — muammo (TOTAL > 0).

**Merge'dan keyingi tuzatishlar** (to'liq tekshiruv topdi): planshetda (768–1023 px) qo'ng'iroq tugmasi yo'q edi —
tepadagi panelda endi 768 px dan; ishlar ro'yxatida rasm kelganda sahifa surilardi (CLS 0.12) — rasmning o'z nisbati
oldindan band qilinadi; kalkulyatorda chizma chizilganda pastdagi matn surilardi (0.01–0.04) — chizma maydoni
`max(55vh, 220px)` balandlikda oldindan turadi; `site.js` ishga tushganda butun sahifani o'lchab yuborardi (4× sekin
protsessorda 78–239 ms) — endi `IntersectionObserver`, ishga tushish 5 ms dan kam; `ui_check` kalkulyator oqimi
bo'linishdan keyin eski narxni o'qib qolardi — endi yangi narxni kutadi.

**Tezlik — oldin → keyin** (bir xil o'lchov, `DEBUG=False`, sovuq kesh, rasmlarsiz birinchi yuklash; LCP — 3 ta
yuklashning medianasi; o'lchov `/home/server/ekopen_ui_measure/redesign/{before,after}-metrics.json`):

| Sahifa (360 / 1366) | Baytlar (siqilmagan) | LCP, ms | CLS |
|---|---|---|---|
| Bosh sahifa | 32.6 → 87.0 KB | 168 / 180 → 204 / 212 | 0 → 0 |
| Ishlar | 19.6 → 58.2 KB | 156 / 148 → 148 / 196 | 0 → 0 |
| Ish sahifasi | 24.5 → 63.8 KB | 200 / 212 → 204 / 216 | 0 → 0 |
| Kalkulyator | 42.1 → 79.4 KB | 144 / 156 → 144 / 188 | 0.004 / **0.36** → **0 / 0** |
| 404 | 11.8 → 49.8 KB | 128 / 136 → 140 / 164 | 0 → 0 |

Tarmoq orqali (Caddy `encode zstd gzip`, gzip 6): bosh sahifa HTML 5.2 → 9.5 KB, `site.css` 6.4 → 11.0 KB,
`site.js` 1.3 → 3.6 KB va yangi shrift 25 KB (oldin tizim shrifti edi) — jami ~13 → ~49 KB. Fayllar: `site.css`
26 375 → **46 032 B** (chegara 46 080), `site.js` 3 684 → **10 447 B** (12 KB), shriftlar **46 208 B** (60 KB),
`calc.js` o'zgarmagan **30 679 B** (31 KB), bezak rasmlari 4.3 KB (30 KB). Bosh sahifaning LCP elementi endi ish
rasmi (oldin matn). **Arzon telefon** (360×740, protsessor 4× sekin): yuklanishdagi uzun vazifa 78 → 205 ms — bu
skript emas, birinchi stil va joylashuv hisobi (HTML 23.6 → 46.8 KB: 49 ta ichki SVG belgi va yangi bo'limlar);
`site.js` ning o'zi 5 ms dan kam, sahifani aylantirganda uzun vazifa **yo'q**, "Deraza qanday yasaladi" orqali
**59.8 fps** (240 kadr, 2 tasi tushib qoldi), butun sahifa **60 fps**. Lighthouse bu muhitda yo'q — xom ko'rsatkichlar.

**Brauzer tekshiruvi** (`UI_CHECK_CHROMIUM=/opt/pw-browsers/chromium python tools/ui_check.py --site --contrast
--layout --motion --flows --out-dir /home/server/ekopen_ui_measure/redesign/after`): 8 ta sahifa × 5 o'lcham
(360, 414, 768, 1366, 1920) × yorug'/qorong'i = 80 ta tashrif — yonga surilish, konsol xatosi, tashqi so'rov 0;
**3 632 ta matn WCAG AA dan o'tdi** (yumshoq yog'du ustida eng yomon nuqta bilan); telefonda 44 px dan kichik tugma
va 16 px dan kichik maydon 0; CLS hamma joyda ≤ 0.0055 (bittasi: 414 px qorong'i 404, shrift almashuvi), qolgani 0;
harakatni kamaytirish va JavaScript'siz 24 ta sahifada yashirin matn 0; kalkulyator 5 qatorda (360/414/1366 yorug',
360/1366 qorong'i) narx bor va admin narxi bilan bir xil; ariza oqimlari, CRM "Sayt" sahifalari (360 va 1366, ikkala
tema), sotuvchiga 403. **Jami muammo: 0.** Skrinshotlar: `<o'lcham>/<tema>/`, `scroll/` (bosh sahifa 0–90 %),
`build_story/` (10/30/50/70/95 %), `reduced-motion/`, `no-js/`, `flows/`, `crm/`.

**Testlar:** `python manage.py test src` — **703 ta, OK (skipped=23)**. Yangi: `test_site_home_content` (FAQ
qatorlari va xatolari, sarlavhaning oxirgi so'zi, raqam chegaralari, bosh rasm tartibi so'rovlar soni bilan, "Bosh
sahifa" kartasi) va `test_public_pages` dagi dizayn testlari (bosh rasm tartibi HTML'da, raqamlar bloki, FAQ va
FAQPage JSON-LD, `<head>` skripti ≤ 300 B va sessiyasiz, belgi, tema tugmalari va "o'tish" havolasi, sahifada
`view-transition-name` takrorlanmaydi, pastki panel va `site.css`/`site.js` faqat saytda, CRM'da yo'q).
O'zgargan eski testlar: `test_calculator_public` (`calc-how` sarlavhasi endi `h-section` klassi bilan — regex),
`test_static_assets` (yangi chegaralar: `site.css` ≤ 45 KB, `site.js` ≤ 12 KB, `calc.js` ≤ 31 KB, shriftlar ≤ 60 KB
va litsenziya, bezak rasmlari ≤ 30 KB; `app.css` sha256 bilan qotirildi; `.action-bar` "app.css da bo'lmasin"
ro'yxatidan olindi — CRM ham shu nomni ishlatadi). `test_site_crm` o'zgarmagan ("Bosh sahifa" oxirgi guruh).

**Promptdan farq qilgan joylar:**
- Branch: sessiya faqat `claude/practical-cray-qvquju` ga push qila oladi — `feat/site-redesign` o'rniga shu.
- Yorug' `flame` `#ec6100` → `#e55b00` (AA uchun; belgi va favicon `#ec6100` da qoldi).
- `frontend/calc.css` CRM bilan umumiy — o'zgartirilmadi; sayt kalkulyatori `site.css` dagi `.site-calc` bilan.
- Kalkulyator ildizidagi `hidden` atributi ommaviy shablondan olindi (`html:not(.js)` da CSS yashiradi) — sahifa
  birinchi chizilishdan o'z balandligida turadi; `calc.js` o'zgarmagan.
- Client dump bu muhitda yo'q — `migrate` client bazasida tekshirilmadi (`ekopen_ui` da 0024 → 0025 o'tdi).
