# Ekopen CRM — view'lar bo'yicha audit hisoboti

Branch: `fix/migrations-web-audit` · Sana: 2026-09-21

Tekshiruv usuli: har bir web route'ning view kodi va shabloni o'qildi, so'ng avtomatik testlar yozildi
(`src/apps/tests/`). Bundan tashqari hamma route client bazasining nusxasida (`ekopen_verify`,
`10_09_2026_ekopen.sql` dan tiklangan) login qilingan holda ochib ko'rildi.

Belgilar: **Mehmon (anon)** — login qilmagan foydalanuvchi GET so'rovi natijasi. **Login bilan** — login qilingan GET natijasi.
`302→login` = `/?next=<url>` ga yo'naltiradi.

> **2026-09-23 (Tailwind + DaisyUI):** jadvaldagi hamma web sahifa (43 ta URL, `logout` va faqat-POST endpointlardan tashqari)
> **headless Chrome'da** (`tools/ui_check.py`, `DEBUG=False`, `collectstatic` dan keyin, client dump nusxasi) onlayn va
> **oflayn** rejimda ochildi: har birida **0 console xato, 0 muvaffaqiyatsiz so'rov, 0 tashqi (internet) so'rov**; kalit
> JS oqimlari (sotuv formasida kategoriya → mahsulot, "+" qator, takror bloklash, Telegram tugmasi, qaytarishda buyurtma
> raqami → mahsulotlar, to'lovda haridor → buyurtmalar) ishladi. Istisno: `/document/sales/test/waybill/<pk>` (PDF
> shabloni) — brauzerning o'zi `favicon.ico` so'raydi, 404. So'rovlar soni: 19-qator (haridorlar ro'yxati) 34 → 4,
> 38-qator (savdo hisoboti) 69 → 15, 39-qator (haridor hisoboti) 178 → 6 (`test_page_queries.py`).

---

## 1. Web route'lar (har biri uchun bitta qator)

Hamma web route'lar uchun umumiy topilma: **B1 — login himoyasi umuman yo'q edi.** Bu `ProjectLoginRequiredMiddleware`
bilan bir joyda tuzatildi, shuning uchun jadvalda har qatorda takrorlanmaydi — "Topilgan muammo" ustunida faqat
shu view'ning **o'ziga xos** muammolari yozilgan.

| # | URL | View (fayl:funksiya) | Mehmon (anon) | Login bilan | Topilgan muammo | Tuzatildimi | Izoh |
|---|---|---|---|---|---|---|---|
| 1 | `/home` | `src/apps/core/views/auth/login.py:home` | 302→login | 200 | Oxirgi buyurtmalarda mijoz ismi va to'lov holati, "eng kam mahsulotlar"da mahsulot nomi/o'lchov birligi **bo'sh chiqardi** (`.values()` lug'at qaytaradi, shablon esa obyekt kutadi) | Ha | `select_related("customer")` / `select_related("product__measurement")` bilan model obyektlari uzatiladi. Test: `test_dashboard_shows_customer_and_product_names` |
| 2 | `/` | `…/auth/login.py:custom_login_view` | **200** (ochiq) | 302→`/home` | — | — | `@login_not_required` qo'yildi, boshqa hech narsa o'zgarmadi |
| 3 | `/logout` | `…/auth/logout.py:custom_logout_view` | 302→login | 302→`/` | Logout GET so'rovi bilan ishlaydi (CSRF'siz chiqarib yuborish mumkin) | Yo'q | Xavfi past, dizayn/shablon o'zgarishi kerak — texnik qarz |
| 4 | `/product/list` | `…/products/product.py:ProductListView` | 302→login | 200 | N+1: har qatorda `category` uchun alohida so'rov | Ha | `select_related("category")` |
| 5 | `/product/create` | `…/products/product.py:create_product` | 302→login | 200 | Forma xato bo'lsa xabar chiqmaydi (faqat forma qayta ochiladi) | Yo'q | Uslub masalasi |
| 6 | `/product/update/<pk>` | `…/products/product.py:update_product` | 302→login | 200 | — | — | `get_object_or_404` bor edi |
| 7 | `/product/category/list` | `…/products/category.py:CategoryListView` | 302→login | 200 | — | — | |
| 8 | `/product/category/create` | `…/products/category.py:create_product_category` | 302→login | 200 | — | — | |
| 9 | `/product/category/update/<pk>` | `…/products/category.py:update_product_category` | 302→login | 200 | — | — | 404 to'g'ri |
| 10 | `/product/measurement/list` | `…/products/measurements.py:MeasurementListView` | 302→login | 200 | — | — | |
| 11 | `/product/measurement/create` | `…/products/measurements.py:create_measurement` | 302→login | 200 | — | — | |
| 12 | `/product/measurement/update/<pk>` | `…/products/measurements.py:update_measurement` | 302→login | 200 | — | — | 404 to'g'ri |
| 13 | `/payments/customer/create` | `src/apps/core/views/payments/customer.py:create_payment_history` | 302→login | 200 | `CustomerDebt.objects.get()` — qarz qatori bo'lmasa 500; qatorlar lock'siz o'zgartirilardi | Ha | `select_for_update()` + qator yo'q bo'lsa o'tkazib yuboradi. Test: `test_customer_payment_without_debt_row_does_not_crash` |
| 14 | `/payments/customer/list` | `…/payments/customer.py:CustomerPaymentsListView` | 302→login | 200 | N+1 (`customer`, `doc_order`) | Ha | `select_related("customer", "doc_order")` |
| 15 | `/payments/customer/update/<pk>` | `…/payments/customer.py:update_payment_history` | 302→login | 200 | Yo'q pk → **500**; qarz va buyurtma `transaction.atomic`'siz o'zgartirilardi (yarim yozilish xavfi) | Ha | `get_object_or_404`, `@transaction.atomic`, lock. Izoh: bu sahifaga shablonda havola yo'q (kommentga olingan) |
| 16 | `/payments/organization/list` | `…/payments/organization.py:OrganizationPaymentsListView` | 302→login | 200 | N+1 (`doc_purchase`) | Ha | `select_related("doc_purchase")` |
| 17 | `/payments/organization/create` | `…/payments/organization.py:create_organization_payment_history` | 302→login | 200 | `OrganizationDebt.objects.last()` `None` bo'lsa 500; xarid tanlanmasa `payment.doc_purchase.id` → 500 | Ha | `None` tekshiruvi + lock. Test: `test_organization_payment_reduces_debt` |
| 18 | `/payments/organization/update/<pk>` | `…/payments/organization.py:update_organization_payment_history` | 302→login | 200 | Yo'q pk → **500**; yuqoridagi `None` xatolari | Ha | `get_object_or_404` + o'sha himoyalar |
| 19 | `/customers/list` | `src/apps/core/views/customers/customer.py:CustomerListView` | 302→login | 200 | N+1: shablon `get_total_debt` ni chaqiradi (qatoriga 2 so'rov), holbuki queryset'da `total_debt` annotatsiyasi bor | Yo'q | Texnik qarz: shablonda `object.total_debt` ishlatish kerak |
| 20 | `/customers/create` | `…/customers/customer.py:CustomerCreateView` | 302→login | 200 | `created_by` to'ldirilmaydi | Yo'q | Texnik qarz |
| 21 | `/customers/<pk>` | `…/customers/customer.py:CustomerDetailView` | 302→login | 200 | To'lovlar tarixida `order.doc_order` har qatorda so'rov (N+1) | Yo'q | Texnik qarz |
| 22 | `/customers/update/<pk>` | `…/customers/customer.py:CustomerUpdateView` | 302→login | 200 | — | — | |
| 23 | `/document/warehouse/list` | `src/apps/documents/views/warehouse.py:WarehouseListView` | 302→login | 200 | N+1 (`product`, `modified_by`) | Ha | `select_related("product", "modified_by")` |
| 24 | `/document/warehouse/update/<pk>` | `…/views/warehouse.py:update_quantity` | 302→login | **405** | GET so'rovida view `None` qaytarib **500** berardi | Ha | POST bo'lmasa 405 JSON. Bu faqat POST (JSON) endpoint — narxni o'zgartiradi, miqdorni emas. `@csrf_exempt` qoldi (pastga qarang). Test: `test_warehouse_price_update_endpoint` |
| 25 | `/document/purchase/create` | `src/apps/documents/views/purchase/doc_purchase.py:create_doc_purchase` | 302→login | 200 | POST'da formset queryset berilmagan (soxta `form-0-id` bilan begona qatorni o'zgartirish mumkin edi) | Ha | `queryset=...objects.none()` |
| 26 | `/document/purchase/list` | `…/purchase/doc_purchase.py:DocPurchaseListView` | 302→login | 200 | N+1 (`created_by`) | Ha | `select_related("created_by")` |
| 27 | `/document/purchase/update/<pk>` | `…/purchase/doc_purchase.py:update_doc_purchase` | 302→login | 200 | **(a)** Yakunlangan xaridni qayta POST qilib tahrirlash mumkin edi — ombor o'zgarmaydi, hujjat o'zgaradi. **(b)** Bitta POST'da "qator qo'shish + holatni Sotib olindi qilish" → yangi qator **omborga yozilmasdi** (sarlavha qatorlardan oldin saqlanardi). **(c)** `can_delete` yo'q edi — "Delete" belgilangan yangi qator baribir saqlanardi | Ha | (a) `writen_to_warehouse` bo'lsa POST bloklanadi; (b) sarlavha qatorlardan **keyin** saqlanadi; (c) `can_delete=True` + `deleted_forms`. Testlar: `test_completing_purchase_with_new_row_writes_every_row_to_warehouse`, `test_post_to_completed_purchase_is_blocked` |
| 28 | `/document/purchase-return/create` | `…/purchase/doc_purchase_return.py:create_doc_purchase_return` | 302→login | 200 | Forma `product` select'i har mahsulot uchun 2 ta so'rov qilardi (`Product.__str__`) | Ha | Formada `select_related("category", "measurement")` |
| 29 | `/document/purchase-return/list` | `…/purchase/doc_purchase_return.py:ListDocPurchaseReturn` | 302→login | 200 | N+1 (`doc_purchase`) | Ha | `select_related("doc_purchase")` |
| 30 | `/document/purchase-return/update/<pk>` | `…/purchase/doc_purchase_return.py:update_doc_purchase_return` | 302→login | 200 | `OrganizationDebt.last()` `None` → 500; omborda yo'q mahsulot → 500 (`Warehouse.get`); ombor manfiyga tushsa → 500 (IntegrityError); sotib olinganidan ko'p qaytarish tekshirilmasdi; yakunlanmagan xarid bo'yicha qaytarish mumkin edi; "Delete" belgilangan qator saqlanardi; yakunlangan hujjatni qayta POST qilish mumkin edi | Ha | `DocPurchaseReturn.calculation()` ga himoya va lock'lar (formulalar o'zgarmagan), view'da `ValidationError` → `messages.error` + rollback. Testlar: `test_purchase_return_*` (3 ta) |
| 31 | `/document/sales/create` | `src/apps/documents/views/sale/order.py:create_order` | 302→login | 200 | **5.1.6 javobi:** bu yerda haqiqiy xato bor edi — formset `can_delete`'siz yaratilgan, shuning uchun "Delete" belgilangan qator **baribir saqlanardi** | Ha | `can_delete=True`, POST'da `queryset=none()`. Test: `test_create_order_skips_row_marked_for_delete` |
| 32 | `/document/sales/update/<pk>` | `…/sale/order.py:update_order` | 302→login | 200 | **B3** yakunlangan buyurtmani tahrirlash mumkin edi; **B4** DELETE qatorlari o'chirilmasdi; **B8** `print(formset.data)`; yo'q pk → 500; omborda yetmasa **500** (`ValidationError` ushlanmagan); "To'langan miqdor" bo'sh qoldirilsa **500** (`TypeError`) | Ha | POST'da buyurtma qatori lock qilinadi, `is_completed` bo'lsa bloklanadi, `deleted_forms` o'chiriladi, `ValidationError` → qizil xabar + rollback, `paid_amount=None` → 0. Testlar: `OrderFormTests` (8 ta) |
| 33 | `/document/sales/test/waybill/<pk>` | `…/sale/order.py:waybill` | 302→login | 200 | Yo'q pk → 500; mijozning qarz qatori bo'lmasa `None.total_debt` → 500 | Ha | `get_object_or_404`, `customer.get_total_debt`. Test: `test_waybill_page_without_customer_debt_row` |
| 34 | `/document/sales/list` | `…/sale/order.py:SaleOrderListView` | 302→login | 200 | N+1: `customer`, `created_by`, `items` (har qatorda 3 so'rov) | Ha | `select_related("customer", "created_by").prefetch_related("items")` |
| 35 | `/document/sales-return/create` | `src/apps/documents/views/sale/order_return.py:create_order_return` | 302→login | 200 | — | — | Buyurtma yakunlanganmi — tekshiruv `fix_amounts()` ichida (yakunlash paytida). 2026-09-23: `status=completed` bo'lsa shu so'rovda `complete_order_return()` bilan yakunlanadi (xatoda savepoint bekor, forma qayta ko'rsatiladi) |
| 36 | `/document/sales-return/list` | `…/sale/order_return.py:ReturnOrderListView` | 302→login | 200 | N+1 (`created_by`, `doc_order.customer`) | Ha | `select_related("created_by", "doc_order__customer")` |
| 37 | `/document/sales-return/update/<pk>` | `…/sale/order_return.py:update_order_return` | 302→login | 200 | **B5** (`None.total_debt`, `None.quantity` → 500, sotilganidan ko'p qaytarish, lock yo'q); yo'q pk → 500; yakunlanmagan buyurtma bo'yicha qaytarish omborni **sun'iy ko'paytirardi**; yakunlangan hujjatni qayta POST qilish mumkin edi; DELETE qatorlari o'chirilmasdi; forma select'lari N+1 (`doc_order` — hamma buyurtmalar, `product` — hamma ombor) | Ha | `fix_amounts()` ga himoya + lock, view'da `ValidationError` ushlanadi. Testlar: `OrderReturnTests` (6 ta) |
| 38 | `/reports/sales/` | `src/apps/documents/views/reports/sale.py:report_sale` | 302→login | 200 | **(a)** Sana va oylik hisobot **modul import qilinganda bir marta** hisoblanardi — server qayta yoqilmaguncha eski ma'lumot ko'rinardi. **(b)** Yig'indisi 0 bo'lgan buyurtmasi bor mijoz → `division by zero` → 500 | Ha | Hisob-kitob view ichiga ko'chirildi (`get_month_report`), `NullIf`. Test: `test_sales_report_with_zero_sum_order_does_not_crash` |
| 39 | `/reports/customer/` | `src/apps/documents/views/reports/customer.py:report_customer` | 302→login | 200 | **Client'ning hozirgi bazasida 500 berardi**: hamma qarzlar 0 → `division by zero`. Yil ham import paytida "qotib" qolardi | Ha | Jami qarz 0/`None` bo'lsa foiz 0. Test: `test_customer_report_with_zero_total_debt_does_not_crash` |
| 40 | `/api-auth/login/` | `django.contrib.auth.views:LoginView` (DRF) | **200** (ochiq) | 200 | — | — | Bu DRF'ning login formasi, Django 5.1'da `login_not_required`. Login sahifasi ochiq bo'lishi normal |
| 41 | `/api-auth/logout/` | `django.contrib.auth.views:LogoutView` (DRF) | 302→login | 405 (faqat POST) | — | — | |
| 42 | `/docs/` | `drf_yasg.views:SchemaView` (redoc) | 302→login | 200 | Ilgari hammaga ochiq edi (API sxemasi) | Ha | Middleware himoya qiladi. Test: `test_swagger_and_redoc_need_web_login` |
| 43 | `/swagger/` | `drf_yasg.views:SchemaView` (swagger) | 302→login | 200 | Ilgari hammaga ochiq edi | Ha | — |
| 44 | `/payments/manual-debt/list` | `src/apps/core/views/payments/manual_debt.py:ManualDebtListView` | 302→login | 200 | — (yangi, 2026-09-22) | — | `select_related("customer", "created_by")`, `paginate_by=15`, filtr (haridor, sana oralig'i), jami `aggregate(Sum)`. Testlar: `test_manual_debt_list_filter_by_customer_and_date`, `test_manual_debt_pages_require_login` |
| 45 | `/payments/manual-debt/create` | `…/payments/manual_debt.py:create_manual_debt_view` | 302→login | 200 | — (yangi) | — | Forma tekshiruvi (sana majburiy va kelajak emas, izoh majburiy, summa > 0) + servis `select_for_update()` ostida balansni oshiradi. Testlar: `test_manual_debt_increases_customer_debt`, `test_manual_debt_requires_date`, `…_requires_note`, `…_amount_must_be_positive` |
| 46 | ~~`/payments/manual-debt/update/<pk>`~~ | ~~`…/payments/manual_debt.py:update_manual_debt_view`~~ | 302→login | **404** | — | — | **Olib tashlandi (2026-09-22, F4):** qo'lda qarz tahrirlanmaydi — xato qator o'chiriladi va qaytadan qo'shiladi. Test: `test_manual_debt_has_no_edit_route` |
| 47 | `/payments/manual-debt/delete/<pk>` | `…/payments/manual_debt.py:delete_manual_debt_view` | 302→login | **405** (faqat POST) | — (yangi) | — | `@require_POST` + CSRF; summa jami qarzdan **har doim** ayiriladi (2026-09-22: rad etish olib tashlandi), jami 0 dan past bo'lsa `messages.warning`; `CustomerDebt` qatori yo'q bo'lsa yaratiladi. Testlar: `test_manual_debt_delete_reverses_balance`, `…_delete_after_partial_payment_subtracts_amount`, `…_delete_works_when_debt_row_missing`, `…_delete_requires_post` |
| 48 | `/settings/telegram` | `src/apps/core/views/settings.py:telegram_settings_view` | 302→login | 200 (superuser) / 302→`/home` (boshqalar) | — (yangi) | — | Token faqat maskalangan (`••••••••` + 4 belgi), `PasswordInput(render_value=False)`; `save` — regex + lock ostida saqlash; `check` — `getMe` (`timeout=5`), token javobda/logda yo'q. Testlar: `test_telegram_page_superuser_only`, `…_never_shows_full_token`, `…_token_save_valid`, `…_invalid_format_rejected`, `…_empty_input_keeps_old_token`, `…_check_success`, `…_check_network_error_message` |
| 48a | `/settings/telegram` (POST `add_recipient` / `toggle_recipient` / `delete_recipient` / `test_recipient`) | `src/apps/core/views/settings.py:telegram_settings_view` | 302→login | 302→`/settings/telegram` (superuser) | — (yangi, 2026-09-22) | — | Qabul qiluvchilar (`TelegramRecipient`): forma (ism majburiy, `chat_id` ≠ 0, takror rad), `recipient_id` → `get_object_or_404`, `test_recipient` oflaynda "Kompyuterda internet yo'q.", aks holda `sendMessage` (xatolar qat'iy o'zbekcha matn, token yo'q). Testlar: `test_recipient_add_toggle_delete_superuser_only`, `…_duplicate_chat_id_rejected`, `…_invalid_chat_id_rejected`, `test_test_message_to_recipient` |
| 48b | `/settings/telegram` (POST `send_report_now`; GET bloklari "Bot holati", "Kunlik hisobot", "Yuborish holati" ustuni) | `src/apps/core/views/settings.py:telegram_settings_view` | 302→login | 302→`/settings/telegram` (superuser) / 302→`/home` (boshqalar) | — (yangi, 2026-09-23) | — | `send_report_now` faqat bugungi `DailyReportDelivery` qatorlarini faol qabul qiluvchilar uchun `pending` qiladi (`mark_today_pending`), Telegramga web so'rovidan murojaat yo'q — bot keyingi aylanishda yuboradi. Bot holati `TelegramBotState.last_seen_at` (2 daqiqa) dan. Testlar: `test_send_now_marks_pending_without_sending_from_web`, `test_send_now_superuser_only`, `test_settings_shows_bot_stopped_when_no_heartbeat`, `test_settings_shows_recipient_error`, `test_daily_report_table` |

Middleware'dan ozod prefikslar: `/api/` (DRF o'zi himoya qiladi), `/admin/` (o'z login'i bor), `/static/`, `/media/`, `/__debug__/`
(faqat `DEBUG=True` bo'lganda mavjud).

Yo'naltirilmagan (o'lik) kod: `src/apps/documents/views/warehouse.py:update_warehouse` va `templates/pages/documents/warehouse/form.html`
hech bir URL'ga ulanmagan.

---

## 2. API ruxsatlari (4B.4)

Standart ruxsat `AllowAny` → **`IsAuthenticated`** ga o'zgartirildi (`config/settings/development.py`).
Autentifikatsiya sinflari o'zgarmadi: JWT (mobil) → Session (web sahifalar ichidagi AJAX) → Basic.

| Endpoint | Ruxsat | Sabab |
|---|---|---|
| `POST /api/mobile/auth/login/` | **AllowAny** (aniq yozildi) | Token olish — login'dan oldin chaqiriladi **o'chirilgan (MOBILE_API_ENABLED=False)** — route ulanmagan, 404 |
| `POST /api/mobile/auth/refresh/` | **AllowAny** (aniq yozildi) | Token yangilash — access token eskirganda chaqiriladi **o'chirilgan (MOBILE_API_ENABLED=False)** — route ulanmagan, 404 |
| `GET/PATCH /api/mobile/auth/me/` | IsAuthenticated | `request.user` ni qaytaradi **o'chirilgan (MOBILE_API_ENABLED=False)** — route ulanmagan, 404 |
| `POST /api/mobile/auth/app-password/` | IsAuthenticated | `request.user.password_2` ni o'zgartiradi → ochiq bo'la olmaydi **o'chirilgan (MOBILE_API_ENABLED=False)** — route ulanmagan, 404 |
| `POST /api/mobile/auth/app-password/verify/` | IsAuthenticated | `request.user.password_2` ni tekshiradi **o'chirilgan (MOBILE_API_ENABLED=False)** — route ulanmagan, 404 |
| `POST /api/mobile/auth/app-password/reset/` | IsAuthenticated | `request.user.check_password` **o'chirilgan (MOBILE_API_ENABLED=False)** — route ulanmagan, 404 |
| `/api/mobile/orders/` (CRUD), `/api/mobile/orders/change-status/` | IsAuthenticated | change-status'da aniq ruxsat yo'q edi → ilgari **anonim ham buyurtmani yakunlay olardi**; endi standart orqali yopiq **o'chirilgan (MOBILE_API_ENABLED=False)** — route ulanmagan, 404 |
| `/api/mobile/debts/…` (7 ta) | IsAuthenticated | aniq yozilgan **o'chirilgan (MOBILE_API_ENABLED=False)** — route ulanmagan, 404 |
| `/api/mobile/dashboard/`, `/api/mobile/customers/`, `/api/mobile/products/`, `/category/`, `/measurement/`, `/warehouse/create/`, `/warehouse/update/` | IsAuthenticated | aniq yoki standart orqali **o'chirilgan (MOBILE_API_ENABLED=False)** — route ulanmagan, 404 |
| `/api/products/list/`, `/api/products/warehouse/list/`, `/api/products/category/list/` | IsAuthenticated (standart) | Ilgari **anonimga ochiq** edi. Web formalar session cookie bilan chaqiradi |
| `/api/customer/list/`, `/api/customer/pay` | IsAuthenticated (standart) | Ilgari anonimga ochiq (mijozlar ro'yxati!) |
| `POST /api/settings/theme/` | IsAuthenticated + session CSRF (yangi, 2026-09-23) | `{"theme": "light"\|"dark"\|"system"}` → `CustomUser.theme` (faqat shu maydon, `update()`); noto'g'ri qiymat → `400 {"detail", "fields"}`. Test: `test_theme_is_saved_on_the_user` |
| `POST /api/customer/create/` | IsAuthenticated + session CSRF (yangi, 2026-09-23) | Sotuv formasidagi "Yangi haridor" oynasi. `CustomerForm` qoidalari (ism majburiy); telefon aniq mos kelsa bor haridor `200 {"existing": true}`; yangi → `201 {id, name, phone_number, debt}`; xato → `400 {"detail", "fields"}`. Testlar: `test_customer_create_api_*` (3 ta) |
| `/api/sales/list/`, `/api/sales/get-waybill/<id>`, `/api/sales/orders/…`, `/api/sales/create/`, `/api/sales/detail/<pk>/` | IsAuthenticated | `list` va `get-waybill` ilgari anonimga ochiq edi |
| `GET /api/sales/list/?waybill=<raqam>` | IsAuthenticated (yangi parametr, 2026-09-23) | Yangi qaytarish sahifasi uchun: shu raqamli **yakunlangan** buyurtma, `remaining_balances` bilan (topilmasa `[]`) |
| `POST /api/sales/send-waybill-telegram/<id>` | IsAuthenticated + session CSRF (yangi, 2026-09-22) | Yakunlangan buyurtma yuk xati PDF'ini faol `TelegramRecipient`larga yuboradi; yakunlanmagan → 400, oflayn → 503, token/qabul qiluvchi yo'q → 400, hech kimga yuborilmasa → 502; fayl `MEDIA_ROOT` ichida tekshiriladi. Testlar: `test_send_waybill_*` (7 ta), `test_waybill_path_cannot_escape_media_root` |
| `GET /api/telegram/status/` | IsAuthenticated (yangi, 2026-09-22) | `{online, configured, recipients, reason}` — tugma holati uchun, `api.telegram.org` tekshiruvi 30 s kesh. Testlar: `test_status_*` (3 ta) |
| `/api/report/…`, `/api/analytics/…`, `/api/purchase/…` | IsAuthenticated (standart) | Ilgari anonimga ochiq (savdo hisobotlari!) |
| `/api/warehouse/` | IsAuthenticated | aniq yozilgan |
| `PATCH /api/warehouse/<pk>/price/` | IsAuthenticated + IsWarehouseOwnerOrSuperuser | aniq yozilgan |
| `/docs/`, `/swagger/` | DRF'da AllowAny, lekin web login middleware ortida | `/api/` ostida emas |

**Xato formati (2026-09-23):** web sahifalar chaqiradigan endpoint'lar (`/api/customer/…`, `/api/products/list/`,
`/api/products/warehouse/list/`, `/api/sales/list/`, `get-waybill`, `send-waybill-telegram`, `/api/telegram/status/`,
`/api/report/customer/top/`, `/api/analytics/…`, `/api/purchase/list/`, `POST /document/warehouse/update/<pk>`) xatoni
`{"detail": "<o'zbekcha gap>", "fields": {...}}` ko'rinishida qaytaradi (`src/apps/core/api/errors.py`); status kodlari
o'zgarmadi. Mobil API DRF'ning standart formatida qoladi. Test: `test_api_error_shape_is_uniform`.

Test: `test_api_anonymous_is_rejected` (4 ta web endpoint → 401), `test_api_works_with_web_session`,
`test_mobile_api_is_closed_by_default` (mobil yopiq → 404), `test_mobile_login_and_refresh_are_public` (faqat `MOBILE_API_ENABLED=True` da).

---

## 3. `Warehouse.quantity` ni o'zgartiradigan hamma joylar

| Joy (fayl:qator) | Nima qiladi | To'g'rimi |
|---|---|---|
| `src/services/doc_order_service.py:66-68` (`complete_order`) | Sotuv: miqdorni kamaytiradi, `select_for_update`, yetmasa `ValidationError` | **To'g'ri.** Web, ichki API (`/api/sales/orders/<pk>/complete/`) va endi mobil ham shu yerdan o'tadi. **Tuzatildi:** PostgreSQL'da `FOR UPDATE … nullable side of an outer join` xatosi bilan **har doim yiqilardi** (`select_for_update(of=("self",))`) |
| `src/documents/models/doc_order_return.py:72` (`fix_amounts`) | Sotuvdan qaytarish: miqdorni oshiradi | **To'g'ri** (endi lock, sotilganidan ko'p emas, buyurtma yakunlangan bo'lishi shart) |
| `src/documents/models/doc_purchase.py:42` → `src/documents/signals/product_residual.py:13,16` | Xarid yakunlanganda `ProductResidual` yaratiladi → signal omborga qo'shadi yoki yangi `Warehouse` qatori ochadi | **Shartli to'g'ri.** Lock yo'q; signal `created` ni tekshirmaydi — admin'da `ProductResidual` qayta saqlansa miqdor **ikkinchi marta** qo'shiladi. Tuzatilmadi (texnik qarz) |
| `src/documents/models/doc_purchase_return.py:85` (`calculation`) | Xariddan qaytarish: miqdorni kamaytiradi | **To'g'ri** (endi lock, manfiyga tushmaydi, sotib olinganidan ko'p emas) |
| `src/mobile_api/serializers/products.py:71-76` (`ProductCreateSerializer.create`) | Mobil orqali mahsulot yaratilganda `Warehouse(quantity=2)` | **Noto'g'ri:** xaridsiz "yo'qdan" 2 dona paydo bo'ladi. Mobil ishlatilmaydi — tuzatilmadi, egasi qaror qiladi |
| `src/documents/admin.py:16` (`WarehouseAdmin.list_editable`) | Admin panelda `quantity` ni qo'lda tahrirlash | Qo'lda tuzatish vositasi — hujjatsiz o'zgarish, ehtiyot bo'lish kerak |
| `src/documents/management/commands/increase.py` | Hamma mahsulotga 2 donadan "Auto Sale" xaridi ochadi | Dev vositasi. Client bazasida **ishlatmang** |
| ~~`src/mobile_api/orders/views.py` (change-status)~~ | Ilgari omborni **kamaytirmasdan** `is_completed=True` qilardi (M1) | **Tuzatildi** — endi `complete_order` chaqiriladi |

`/document/warehouse/update/<pk>` (`update_quantity`) nomiga qaramay miqdorni emas, faqat `sell_price` ni o'zgartiradi.

---

## 4. Mobil (M1, M2) — olib tashlangan qatorlar izohi

- `src/mobile_api/orders/views.py` — `MobileOrderChangeStatusAPIView.post`: qo'lda yozilgan qarz kodi
  (`CustomerDebt.get_or_create`, `total_debt += remaining`, `order.debt_amount = …`, `order.is_completed = True`)
  **olib tashlandi**. O'rniga `transaction.atomic` ichida `order.status = "completed"; order.save(); DocOrderService.complete_order(order)`.
  Django `ValidationError` → `400 {"detail": …}`. Natija: ombor kamayadi, `PaymentHistory` yoziladi, qarz bir marta qo'shiladi.
- `src/mobile_api/orders/services.py` — `create_order`: `if debt_amount > 0: _apply_debt_delta(...)` **olib tashlandi**
  (M2: qarz yaratishda ham, yakunlashda ham qo'shilib, ikki marta sanalardi).
- `update_order`: qarzga tegmas edi (faqat `debt_amount` ni qayta hisoblaydi) — o'zgarmadi.
- `delete_order`: `max_debt/current_debt` tekshiruvi va `_apply_debt_delta(customer_id, -current_debt)` **olib tashlandi**.
  Kutilayotgan buyurtma qarz yaratmaydi → qaytaradigan narsa yo'q. Yakunlangan buyurtmani o'chirish endi **rad etiladi** (400):
  u ombor, qarz va to'lov tarixini o'zgartirgan, ilgarigi kod esa faqat qarzni qaytarib, omborni tiklamas edi.
- `_apply_debt_delta`, `_lock_customer_debt` — chaqiruvchisi qolmagani uchun o'lik kod sifatida olib tashlandi.
- `src/mobile_api/debts/services.py`, `debts/views.py` — qarz yig'indilari va ro'yxatlariga `is_completed=True` filtri qo'shildi:
  kutilayotgan buyurtmaning `debt_amount` qiymati — faqat "reja", haqiqiy qarz emas.

---

## 5. Topilgan, lekin o'zgartirilmagan masalalar (texnik qarz)

**Ma'lumot to'g'riligiga ta'sir qilishi mumkin — egasi qaror qilishi kerak**

1. **Hal qilindi — `3091ac5`** (R3: `max_digits=15`, migratsiya `core.0007_widen_money_fields`). `CustomerDebt.total_debt` — `max_digits=10` → eng ko'pi 99 999 999.99 so'm. Bitta mijoz qarzi 100 mln so'mdan oshsa baza xato beradi. Migratsiya kerak.
2. **Hal qilindi — `515353e`** (R1: narx hujjatda saqlanadi, qaytarish sotilgan narx bo'yicha). `DocOrderItem.save()` va `DocOrderReturnItem.save()` har saqlashda narxni **hozirgi** `Warehouse.sell_price` dan oladi. Narx o'zgargandan keyin eski buyurtma qatori qayta saqlansa (masalan, qaytarishda) uning narxi ham o'zgaradi; qaytarish summasi sotilgan narx bo'yicha emas, hozirgi narx bo'yicha hisoblanadi.
3. Mobil qarz moduli (`sync_customer_debt`) `CustomerDebt.total_debt` ni `sum(order.debt_amount) + adjustments` bilan **ustidan yozadi**. Web oqimlari (to'lovlar, qaytarish, "eski qarz") `debt_amount` ni yuritmaydi → mobil qarz endpoint'lari web bilan birga ishlatilsa web'dagi qarzlar buziladi. Mobil ishlatilmas ekan, bu endpoint'larni o'chirib qo'yish tavsiya etiladi.
4. **Hal qilindi — `805b57a`** (R4: `source` maydoni, avtomatik qatorlar tahrirlanmaydi, qo'lda kiritilganida faqat summa). To'lovlar ro'yxatida avtomatik yaratilgan yozuvlar (`complete_order` yaratgan "debt"/"payment" qatorlari) ham tahrirlanishi mumkin (tashkilot to'lovlarida havola ochiq) — tahrir ularni oddiy to'lov deb hisoblab qarzni o'zgartiradi.
5. **Hal qilindi — `376ebf8`** (R5: har bir xaridning o'z qarz qatori, `first()`/`last()` yo'q). `OrganizationDebt`: xarid `first()` (eng yangi qator)ga qo'shadi, to'lov va qaytarish `last()` (eng eski qator)dan ayiradi. Hozir jadvalda 1 ta qator bo'lgani uchun farqi yo'q.
6. **Hal qilindi — `02d3636`** (R2: `Decimal(15,2)` + `CHECK quantity >= 0`). `Warehouse.quantity` — butun son, hujjat qatorlari esa `Decimal(15,2)`. 2.5 dona sotuv `complete_order` da rad etiladi, qaytarish/xaridda esa kasr qismi tashlab yuboriladi.
7. **Hal qilindi — `781ab75`** (R6: baza cheklovi + forma tekshiruvi + sahifadagi JS). Bir buyurtmada bitta mahsulot ikki qatorda bo'lsa, qaytarish faqat birinchi qator bilan solishtiriladi.
8. Buyurtma formasida **saqlangan** qatorlar uchun "O'chirish" belgisi shablonda yo'q (faqat JS bilan qo'shilgan yangi qatorlarda bor). Backend endi o'chirishni qo'llaydi (B4), lekin tugmani qo'shish dizayn o'zgarishi bo'lgani uchun qilinmadi. Bu hamma hujjat formalariga tegishli.
9. `/api/sales/orders/<pk>/complete/` — `status` ni o'zgartirmasdan `complete_order` chaqiradi va Django `ValidationError` ni ushlamaydi (500). Web ishlatmaydi.

**Xavfsizlik / sozlama**

10. **Hal qilindi — `2450982`** (BUG-9: 19 joy nisbiy `/api/...` va `${response.waybill_path}` ga o'tkazildi). Shablonlarda API manzili qattiq yozilgan: `http://127.0.0.1:8088/...` (19 joy). Sayt faqat shu manzilda to'liq ishlaydi; boshqa kompyuterdan yoki boshqa portdan ochilsa ro'yxatlar yuklanmaydi. Nisbiy `/api/...` ga o'tkazish kerak.
11. **Hal qilindi — `9d22ecc`** (BUG-10: whitenoise + `/media/` har rejimda, login bilan). `DEBUG=False` bo'lganda `/static/` va `/media/` (yuk xati PDF) uzatilmaydi — nginx yoki whitenoise kerak (`CLIENT_SETUP.md` 6-qadam).
12. `update_quantity` — `@csrf_exempt`. Shablon `X-CSRFToken` ni yuboradi, demak dekoratorni olib tashlash mumkin. Xavfi past (SameSite cookie), shuning uchun tegilmadi.
13. `config/settings/base.py` da `SECRET_KEY` qattiq yozilgan (development.py uni `.env.dev` dan qayta o'qiydi). `config/wsgi.py` standart `config.settings` — bu paket `__init__.py` siz, ya'ni `DJANGO_SETTINGS_MODULE` berilmasa gunicorn ishga tushmaydi (`entrypoint.sh` uni eksport qiladi).
14. `docker-compose.yml` da baza paroli ochiq yozilgan.
15. `.env.dev` oxirida izoh ko'rinishida login/parolga o'xshash qatorlar bor — olib tashlash kerak.

**Uslub / samaradorlik**

16. `src/mobile_api/pagination_tests.py` — fayl nomi `test*.py` ga mos emas, shuning uchun `manage.py test` uni **hech qachon ishga tushirmaydi**; qo'lda ishga tushirilsa 2 ta testi ham yiqiladi (eski kodda ham shunday).
17. Xabarlar aralash tilda (`'You are now logged in!'`, `"Product created successfully!"`, o'zbekcha). `complete_order` xatolari inglizcha — web'da "Buyurtmani yakunlab bo'lmadi: …" prefiksi bilan ko'rsatiladi.
18. `update_doc_purchase` tahrirda `created_by` ni qayta yozadi (`modified_by` bo'lishi kerak). `CustomerCreateView`, `create_product` va boshqalar `created_by` ni to'ldirmaydi.
19. `report_sale` kategoriya bo'yicha siklda 3 tadan so'rov qiladi (18 kategoriya → 54 so'rov); `select_related("category")` u yerda foydasiz.
20. **Hal qilindi — `805b57a`** (izoh o'rniga `source == "manual"` sharti bilan haqiqiy tahrirlash havolasi). `templates/pages/payments/customer/list.html` da eski `{# … #}` izohi bor (men qo'shmaganman).
21. Mobil dashboard'dagi "bugun qarzga ketgan" summa kutilayotgan buyurtmalarni ham qo'shadi.

---

## 6. Test natijasi

```
python manage.py test src
Found 72 test(s).
Ran 72 tests
OK
```

| Paket | Testlar | Izoh |
|---|---|---|
| `src/apps/tests/test_web_views.py` | 11 | Hamma web route uchun smoke (route'lar URL resolver'dan avtomatik olinadi — yangi route qo'shilsa test uni ham tekshiradi), API ruxsatlari |
| `src/apps/tests/test_order_flows.py` | 35 | Buyurtma, qaytarish, waybill, xarid, to'lov, hisobot |
| `src/apps/documents/tests/test_warehouse_api.py` | 4 | 2 tasi eskirgan edi (paginatsiyadan keyin yangilanmagan) — to'g'rilandi |
| `src/mobile_api/orders/tests.py` | 10 | Yangi qoidaga qayta yozildi (+`test_mobile_complete_decreases_stock_and_counts_debt_once`) |
| `src/mobile_api/debts/tests.py` | 6 | Eskirgan kutilmalar to'g'rilandi, +1 yangi |
| `src/mobile_api/auth/tests.py` | 6 | O'zgarmadi |

**Muhim:** ishni boshlaganda mavjud 20 testdan **9 tasi toza `main` kodida ham yiqilardi** (Phase 4 ruxsatlari sababli emas):
testlar narxni so'rovdagi `price` dan kutardi, kod esa `Warehouse.sell_price` dan oladi; `adjust` endpoint'i "farq" emas,
"yangi jami qarz" qabul qiladi; warehouse API paginatsiyali bo'lgan. Testlar kodning **hozirgi** xatti-harakatiga moslandi,
ilova mantig'i (M1/M2 dan tashqari) o'zgartirilmadi.

Yangi testlar haqiqatan xato ushlashini tekshirish uchun ular tuzatilmagan kod nusxasida ishga tushirildi:
**55 ta yiqilish + 20 ta xato** (yangi kodda — 0).

Talab qilingan regressiya testlari: `test_anonymous_web_redirects_to_login`, `test_api_anonymous_is_rejected`,
`test_complete_order_decreases_stock`, `test_complete_order_with_insufficient_stock_fails_and_changes_nothing`,
`test_complete_order_sets_debt_amount`, `test_post_to_completed_order_is_blocked`,
`test_deleting_row_in_pending_order_removes_item`, `test_return_of_fully_paid_order_without_customer_debt_does_not_crash`,
`test_return_restores_warehouse_stock`, `test_return_more_than_sold_is_rejected`,
`test_waybill_generation_with_null_previous_waybill` — hammasi bor va o'tadi.

**2026-09-22 (qo'lda qarz va Telegram sozlamalari):** `python manage.py test src` → **144 test, OK**
(+17 `src/apps/tests/test_manual_debt.py`, +9 `src/apps/tests/test_telegram_settings.py`; route smoke testi yangi 5 route'ni
avtomatik qamrab oldi — `manual-debt-delete` uchun kutilgan holat 405).

**2026-09-22 (Telegram orqali yuk xati, oylik grafik, mobil API yopildi, qo'lda qarz faqat o'chiriladi):**
`python manage.py test src` → **163 test, OK (skipped=23)** (+18 `test_telegram_waybill.py`, +1 `test_reports_template.py`,
+1 `test_mobile_api_is_closed_by_default`, +3/−4 `test_manual_debt.py`; 23 skip — mobil API testlari).
`MOBILE_API_ENABLED=True` bilan mobil testlar: **25 ta o'tdi**. Hisobot shabloni: `/api/report/sale/month/` va
`/api/report/sale/category/` → `sales/...` (ikkalasi 404 berar edi, `test_sales_report_page_uses_existing_month_endpoint`).

---

## 7. 2026-09-23 o'zgarishlari (operator UX, 2-to'plam)

- Yangi route: `POST /api/customer/create/` (yuqoridagi API jadvalida). Yangi web route yo'q.
- `/api/sales/list/` ga `?waybill=` parametri.
- Ro'yxatlar `?o=<ustun>` parametrini qabul qiladi (ruxsat ro'yxati har view'da `ORDERING_FIELDS`): `/document/sales/list`,
  `/document/warehouse/list`, `/customers/list`, `/payments/customer/list`, `/payments/manual-debt/list`, `/document/purchase/list`.
- `/payments/customer/create` `?customer=` / `?order=` ni qabul qiladi (noto'g'ri qiymat e'tiborsiz qoladi).
- `/document/warehouse/list`: `select_related("product__category", "product__measurement", "modified_by")` —
  so'rovlar soni qatorlar soniga bog'liq emas (`test_warehouse_list_query_count_stable`).
- `POST /document/warehouse/update/<pk>`: narx `Decimal` sifatida tekshiriladi (manfiy, 2 xonadan ko'p kasr → maydon
  xatosi), `modified_by` yoziladi. `@csrf_exempt` olib tashlandi: tokensiz POST → 403; omborxona sahifasi
  `{% csrf_token %}` ni chiqaradi (cookie ham o'rnatiladi). Test: `test_warehouse_price_update_requires_csrf_token`.
- `/reports/customer/` va `/api/report/customer/top/`: top-haridorlar ism emas, `customer_id` bo'yicha guruhlanadi
  (bir xil ismli ikki haridor — ikki qator). Test: `test_top_customers_grouped_by_customer_not_name`.


## 8. 2026-09-23 o'zgarishlari (Telegram bot)

- Yangi web route yo'q; `/settings/telegram` ga `send_report_now` amali va uchta ko'rinish bloki (48b qatori).
- Bot web jarayonida emas: `python manage.py run_telegram_bot` (Docker `bot` servisi). U foydalanuvchi ma'lumotini
  faqat faol `TelegramRecipient` chatlariga beradi; boshqa chatlar bitta rad javobini oladi.
- Bosh sahifaning "Bugun" raqamlari `src/services/daily_summary.py` dan (qiymatlar o'zgarmadi, test bilan).
- `/document/sales/list` ga `?completed_on=YYYY-MM-DD` filtri (shu mahalliy kunda yakunlangan sotuvlar); bosh sahifaning
  "Bugungi savdo" kartasi shunga bog'langan. Test: `test_today_link_lists_orders_completed_that_day`.


## 9. 2026-10-19 o'zgarishlari (haridorlar uchun Telegram bot, `feature/customer-bot`)

| URL | View (fayl:funksiya) | Mehmon (anon) | Login bilan | Ruxsat | Izoh |
|---|---|---|---|---|---|
| `/customers/telegram-requests/` | `src/apps/core/views/customers/telegram.py:telegram_requests_view` | 302→login | 200 (`?status=pending\|rejected`) | Ko'rish — hamma xodim; **POST** (`link`, `reject`) — faqat `can_manage_customer_telegram()` (hozir superuser) | Kartalar: Telegram ismi, @username, ID, telefon (✓ tasdiqlangan), "qachon"; tasdiqlangan telefon haridor telefonining oxirgi 9 raqamiga mos kelsa "Mos keldi: …" va haridor oldindan tanlangan (bitta so'rov, `linking.suggestions_for`). Bo'sh holatda bot nomi (`getMe`, 1 soat kesh). Test: `test_customer_linking.py` |
| `POST /customers/<pk>/telegram` | `…/customers/telegram.py:customer_telegram_action` | 302→login | GET 405 | `test` — hamma xodim; `link` / `unlink` — `can_manage_customer_telegram()` | Haridor sahifasidagi "Telegram" bloki amallari. `link`: kutilayotgan so'rov tanlanadi, haridorda boshqa hisob bo'lsa "Almashtirish" tasdig'i. `unlink`: ulanish o'chadi, so'rov yana "Yangi" bo'ladi, chatga hech narsa yuborilmaydi |
| `GET /api/telegram/status/?order=<id>` / `?orders=1,2,3` | `src/apps/core/api/view/telegram.py:TelegramStatusAPIView` | 401 | 200 | `IsAuthenticated` | Parametrsiz javob o'zgarmadi. `order` — bitta buyurtma uchun `customer_linked`, `customer_blocked`, `customer_name`, `reason`, `can_send`; `orders` — 50 tagacha buyurtma bitta so'rovda (`order_telegram_states`) |
| `POST /api/sales/send-waybill-telegram/<id>` | `src/apps/documents/api/views/sales/sale.py:SendWaybillTelegramAPIView` | 401/403 | 200 / 202 / 409 | `IsAuthenticated` + CSRF | **O'zgardi:** PDF endi xodimlarga emas, **sotuv haridoriga** boradi. 200 — yuborildi (`CustomerNotification` "sent" yoziladi); 202 — internet yo'q / Telegram javob bermadi → navbat; 409 — "Haridor hali botga ulanmagan." / "Haridor botni bloklagan." / sotuvda haridor yo'q; 400 — yakunlanmagan / token yo'q. Test: `test_customer_send_button.py` |

O'zgargan sahifalar:

- `/customers/list` — "Telegram" ustuni (ulangan / bloklagan / —) va `?telegram=linked|unlinked|blocked` filtri
  (qidiruv va `?o=` saralash saqlanadi). Ikki `EXISTS` annotatsiya — qatorlar soni so'rovlar soniga ta'sir qilmaydi
  (`test_customer_list_telegram_filter_keeps_search_and_sorting`).
- `/customers/<pk>` — "Telegram" bloki: holat belgisi, ulangan hisob, kim/qachon ulagan, oxirgi yuborilgan vaqt, "Sinov
  xabari", "Uzish" (tasdiq bilan); ulanmagan bo'lsa kutilayotgan so'rovlar (telefoni mos kelgani birinchi) va "Ulash";
  oxirgi 10 ta xabar (turi, vaqti, holati). +3 so'rov (`test_customer_detail_shows_manual_debts_without_n_plus_1`: 8 → 11).
- `/document/sales/update/<pk>` (chek) — "Telegramga yuborish" yonida "Telegram: ulangan / ulanmagan / bloklagan"
  belgisi, o'chiq tugmada DaisyUI tooltip bilan sabab, superuser uchun "Ulash" havolasi; "Haridor" blokida oxirgi
  yuk xati xabari ("yuborildi · vaqt" / "navbatda" / "yuborilmadi: sabab").
- `/document/sales/list` — har qatordagi Telegram tugmasi shu qoidalar bilan; holat `EXISTS` + `Case` annotatsiyasi
  (`test_sales_list_telegram_state_no_n_plus_1`).
- `/settings/telegram` — haridorga ulangan chat ID xodim sifatida qo'shilmaydi ("Bu Telegram hisob haridorga ulangan"),
  bunday o'chirilgan xodimni qayta yoqib bo'lmaydi.
- Chap menyu: "Haridorlar" ostida "Telegram so'rovlar" va yangi so'rovlar soni (context processor
  `src/apps/core/context_processors.py:telegram_requests`, bitta `COUNT`, 30 s kesh).

Headless tekshiruv (`tools/ui_check.py`, ushbu kompyuterdagi `ekopen_ui` seed bazasi, client dump emas): yangi va o'zgargan
21 sahifa 1366×768 va 1920×1080 da, yorug' va qorong'i temada — 0 console xato (istisno o'sha `test/waybill` favicon
404), 0 tashqi so'rov, yon tomonga skroll yo'q, WCAG AA kontrast 0 xato; `--offline` — 0 muammo; `--flows` — 22/22
(4 ta yangi: so'rovdan ulash, haridor sahifasidan uzish, ulangan haridorga yuborish — mahalliy soxta Telegram server bilan,
ulanmagan haridorda tugma o'chiq + tooltip).
