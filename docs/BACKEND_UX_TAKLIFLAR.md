# Backendni o'zgartirish mumkin bo'lganda UX'ni yana qanday yaxshilash mumkin edi

Sana: 2026-09-23 · Asos: `feature/ux-redesign` (6e9c912) · Holat yangilandi: `feature/backend-ux-batch2` (2026-09-23)

`feature/ux-redesign` ishida **backendga tegilmadi**: `git diff 965e697 6e9c912 -- src/` bo'sh, yangi migratsiya yo'q, `makemigrations --check` → `No changes detected`. Shuning uchun ba'zi UX muammolari frontendda aylanib o'tildi, ba'zilari esa umuman hal qilinmadi. Bu hujjatda backend o'zgartirilsa qayerini qanday tuzatish mumkinligi yozilgan. Har bandda aniq fayl va funksiya, hozirgi holat, taklif, operatorga foydasi va xavfi ko'rsatilgan.

Belgilar: **Muhimlik** — 🔴 yuqori (har kuni seziladi yoki noto'g'ri raqam ko'rsatadi), 🟡 o'rta, 🟢 past. **Migratsiya** — ha yoki yo'q.

---

## Qisqa ro'yxat (tartib bo'yicha)

| # | Nima | Muhimlik | Migratsiya | Taxminiy hajm |
|---|---|---|---|---|
| 1 | Sotuv yakunlangach chek sahifasiga qaytish ("success screen") — **Bajarildi — 3945cc3** | 🔴 | yo'q | 1 qator |
| 2 | Yangi xarid ro'yxatda 0 so'm ko'rinadi (`calculate_total` saqlanmaydi) — **Bajarildi — 2b94a0d** | 🔴 | yo'q | 1 qator |
| 3 | Xatoda forma tozalanib ketadi (redirect o'rniga qayta ko'rsatish) — **Bajarildi — 26a55ad** | 🔴 | yo'q | kichik |
| 4 | Qaytarishni yaratish sahifasining o'zida yakunlash — **Bajarildi — ee9d20e** | 🟡 | yo'q | kichik |
| 5 | Haridor qidiruvi: to'liq ism va telefon, sahifalash, N+1 — **Bajarildi — 8ffa915** | 🔴 | yo'q | kichik |
| 6 | Omborxonada kategoriya ustuni va qidiruv — **Bajarildi — 86e79f9** | 🟡 | yo'q | kichik |
| 7 | Xato xabarlari o'zbekcha va maydonga bog'langan (JSON xatolar) — **Bajarildi — 6ca7dcd** | 🟡 | yo'q | o'rta |
| 8 | Yangi haridorni sotuv formasidan chiqmasdan qo'shish — **Bajarildi — 981a9c3** | 🟡 | yo'q | kichik |
| 9 | To'lov formasi `?customer=` / `?order=` bilan ochilsin — **Bajarildi — ae36c1b** | 🟡 | yo'q | kichik |
| 10 | Top-haridorlar summa bo'yicha tartiblansin — **Bajarildi — 88227c3** | 🟢 | yo'q | 1 qator |
| 11 | Login xatosi o'zbekcha — **Bajarildi — 88227c3** | 🟢 | yo'q | 2 qator |
| 12 | Shtrix-kod (skaner) — **Egasining qarori: qilinmaydi** | 🟡 | **ha** | o'rta |
| 13 | Ustun bo'yicha saralash (server tomonda) — **Bajarildi — 1f728c6** | 🟡 | yo'q | kichik |
| 14 | Excel'ga eksport (o'chirilgan "Export" tugmalari o'rniga) — **Egasining qarori: qilinmaydi** | 🟡 | yo'q | o'rta |
| 15 | Bosh sahifa: bugungi savdo, bugungi to'lovlar, qarz muddati o'tganlar — **Bajarildi — 320f1b6** | 🟡 | yo'q | kichik |
| 16 | Foydalanuvchi nomi "ui_check - None" — **Bajarildi — 88227c3** | 🟢 | yo'q | 1 qator |
| 17 | Mayda matn xatolari ("Naqt pull", "Malumotlatlar") — **Bajarildi — 88227c3** ("Haridor" → "Xaridor" ochiq — egasi qaror qiladi) | 🟢 | yo'q | bir necha qator |
| 18 | Telegram forma widgetlaridagi `mb-3` — **Bajarildi — 88227c3** | 🟢 | yo'q | 2 qator |
| 19 | Sotuv narxini sotuv formasida o'zgartirish (chegirma) — **Egasining qarori: qilinmaydi** | 🟡 | ehtimol | o'rta, biznes qarori |
| 20 | Yuk xatini fonda tayyorlash — **Bajarildi — f96cccc** | 🟢 | yo'q | o'rta |

---

## 1. Sotuv yakunlangach chek sahifasiga qaytish 🔴

**Bajarildi — 3945cc3.** `create_order()` va `update_order()` yakunlangandan keyin `/document/sales/update/<id>` ga yo'naltiradi, toast: "Sotuv yakunlandi". Qoralama avvalgidek. Test: `test_completed_sale_redirects_to_receipt_page`.

- **Joy:** `src/apps/documents/views/sale/order.py` → `create_order()` va `update_order()`, `if doc.status == "completed":` bloki.
- **Hozir:** yakunlangandan keyin `redirect("/document/sales/list")`. Operator ro'yxatda o'z sotuvini qidirib, uni ochib, keyin "Yuk xati" yoki "Telegram" ni bosadi.
- **Taklif:** `redirect(f"/document/sales/update/{doc.id}")`. Yakunlangan sotuv sahifasi allaqachon chek ko'rinishida qilingan va unda PDF, Telegram, To'lov, Qaytarish va Yangi sotuv tugmalari bor.
- **Foyda:** har sotuvdan keyin 2–3 bosish va qidirish tejaladi. Promtdagi "success screen with next actions, print and share actions after completion" to'liq bajariladi.
- **Xavf:** yo'q. Testlarda `assertRedirects(... "/document/sales/list")` bo'lsa, ular yangilanadi.

## 2. Yangi xarid ro'yxatda 0 so'm ko'rinadi 🔴

**Bajarildi — 2b94a0d.** `save(update_fields=[...])` ishlatilmadi: `DocPurchase.save()` `update_fields` bilan ham `calculation()` ni (omborga yozish) chaqiradi. O'rniga `DocPurchase.objects.filter(pk=...).update(total_purchase_sum=...)` — faqat shu ustun yoziladi. Testlar: `test_new_purchase_total_is_saved_immediately`, `test_purchase_total_visible_in_list_after_create`.

- **Joy:** `src/apps/documents/views/purchase/doc_purchase.py` → `create_doc_purchase()`, 51-qator. `src/documents/models/doc_purchase.py` → `calculate_total()`.
- **Hozir:** `calculate_total()` faqat `self.total_purchase_sum` ni o'rnatadi, `save()` chaqirilmaydi. Yangi xarid qayta saqlanmaguncha ro'yxatda va bosh sahifadagi "Xarid sarfi"da **0** turadi. Bu noto'g'ri raqam.
- **Taklif:** `doc_purchase.calculate_total()` dan keyin `doc_purchase.save(update_fields=["total_purchase_sum"])`.
- **Foyda:** ro'yxat va statistika darhol to'g'ri bo'ladi.
- **Xavf:** past. `save()` signal'larini tekshirish kerak (`update_fields` bilan faqat shu maydon yoziladi).

## 3. Xatoda forma tozalanib ketadi 🔴

**Bajarildi — 26a55ad.** Sotuv, xarid va sotuv qaytarish (create va update) yozuvlari ichki savepoint'da bajariladi; xatoda u bekor qilinadi va o'sha bog'langan forma qayta ko'rsatiladi. Ombor/miqdor xatosi o'sha qatorning miqdori ostida, ortiqcha to'lov "To'lanayotgan summa" ostida, topilmagan yuk xati raqam maydoni ostida. `DocOrderService` xabarlari o'zbekcha. Testlar: `test_order_create_error_keeps_lines`, `test_purchase_create_error_keeps_lines`, `test_order_return_create_error_keeps_lines`.

- **Joy:** `create_order()`: ortiqcha to'lov va `complete_order` xatosi → `redirect("/document/sales/create")`. `create_doc_purchase()` → `redirect('/document/purchase/create')`. `create_order_return()` → `redirect("/document/sales-return/create")`.
- **Hozir:** "To'langan summa oshmasligi kerak" yoki "Omborda yetarli emas" kabi xatoda operator **butun sotuvni qaytadan teradi**: haridor, 10 ta mahsulot, miqdorlar. Frontend bu xatolarning ko'pini yuborishdan oldin ushlaydi (ortiqcha to'lov, qoldiq). Lekin server tomondagi holatni (boshqa kassir shu payt sotgan bo'lsa) oldindan bilib bo'lmaydi.
- **Taklif:** `transaction.set_rollback(True)` dan keyin redirect qilmasdan, o'sha `doc_order_form` va `formset` bilan `render(...)` qilish. Xatoni `doc_order_form.add_error("paid_amount", ...)` yoki qator formasiga `form.add_error("quantity", ...)` qilib berish kerak. Shablon bog'langan (bound) formani ko'rsatishga tayyor: `doc-lines.js` faqat id bilan kelgan qatorlarning nomini, narxini va qoldig'ini o'zi to'ldiradi.
- **Foyda:** xatoda hech narsa yo'qolmaydi, xato aynan kerakli maydon ostida chiqadi.
- **Xavf:** past. Ichki `transaction.atomic` tuzilishini saqlash kerak.

## 4. Qaytarishni yaratish sahifasining o'zida yakunlash 🟡

**Bajarildi — ee9d20e.** Yakunlash bloki `src/services/order_return.py` → `complete_order_return(order_return, user)` ga ko'chdi (`@transaction.atomic`, `select_for_update()`, `returned` bo'lsa hech narsa qilmaydi). Ichida o'sha `DocOrderReturn.fix_amounts()` — arifmetika o'zgarmagan. Update sahifasi ham shu servisni chaqiradi. Yaratish sahifasida "Qaytarishni yakunlash" (tasdiqlash oynasi bilan) va "Qoralama sifatida saqlash"; "Haridorga pul qaytariladi" uchun buyurtma summasi `/api/sales/list/?waybill=` dan olinadi. Testlar: `test_return_completed_directly_from_create_restores_stock_and_debt` (ikki bosqichli yo'l bilan bir xil ombor, qarz, `PaymentHistory`), `test_return_create_error_keeps_lines`, `test_complete_order_return_is_idempotent`.

- **Joy:** `src/apps/documents/views/sale/order_return.py` → `create_order_return()`.
- **Hozir:** create view `fix_amounts()` ni va yakunlash mantiqini chaqirmaydi (ular faqat `update_order_return()` da bor, 149-qator). Shuning uchun forma yaratishda doim `status=pending` yuboradi va operator ikkinchi sahifada yana "Qaytarishni yakunlash" ni bosadi.
- **Taklif:** update'dagi yakunlash blokini (`fix_amounts()` + ombor/qarz yangilanishi) servis funksiyasiga chiqarish (`src/services/` da, `DocOrderService.complete_order` ga o'xshash) va create'da ham `status == "completed"` bo'lsa chaqirish.
- **Foyda:** qaytarish sotuv kabi bir bosqichda tugaydi.
- **Xavf:** o'rta. Ombor va qarz hisoblari; testlar bilan yopish kerak.

## 5. Haridor qidiruvi 🔴

**Bajarildi — 8ffa915.** Har so'z ism/familiya/telefonda (AND), telefon bo'sh joy, `+`, `-`, `(`, `)` siz solishtiriladi; faqat raqamdan iborat so'rov bitta telefon deb qidiriladi. Qarz bitta subquery bilan, `?limit=` (standart 30, ko'pi 100), qarzdorlar birinchi. Endpoint natija soniga bog'liq bo'lmagan holda **1 ta SQL so'rov** qiladi. Frontend (`Ekopen.searchCustomers`) brauzerdagi filtrsiz.

- **Joy:** `src/apps/core/api/view/customer.py` → `CustomerListAPIView.get_queryset()`. `src/core/models/customers.py` → `get_total_debt`. `src/apps/core/api/serializers/customer.py`.
- **Hozir:**
  - `first_name`, `last_name` va `phone_number` alohida qidiriladi, shuning uchun "Ali Valiyev" topilmaydi. Frontend buni aylanib o'tadi: eng uzun so'z bilan so'rab, qolganini brauzerda filtrlaydi.
  - Sahifalash yo'q: `?search=a` minglab haridorni qaytaradi.
  - `get_total_debt` har haridor uchun 2 ta so'rov qiladi (`debts.exists()` + `debts.first()`), ya'ni N+1.
- **Taklif:**
  - Har so'z bo'yicha `Q(first_name__icontains=w) | Q(last_name__icontains=w) | Q(phone_number__icontains=w)` ni AND bilan birlashtirish. Telefondan bo'sh joy va `+` ni olib tashlab solishtirish.
  - `Subquery` yoki `annotate` bilan qarzni bitta so'rovda olish.
  - `?limit=30` (yoki DRF pagination) qo'shish.
  - Natijani qarzdorlar va oxirgi xaridi bor haridorlar birinchi bo'ladigan qilib tartiblash.
- **Foyda:** sotuv va to'lov formasida haridor tezroq va aniqroq topiladi, katta bazada ham sekinlashmaydi.
- **Xavf:** past. Mobil API alohida serializer ishlatadi.

## 6. Omborxonada kategoriya ustuni va qidiruv 🟡

**Bajarildi — 86e79f9.** `select_related("product__category", "product__measurement", "modified_by")`, "Kategoriya" va "O'lchov" ustunlari, filtr `product__category` bo'yicha, nom va miqdor oralig'i filtrlari o'zbekcha. So'rovlar soni qatorlar soniga bog'liq emas. Testlar: `test_warehouse_list_shows_category`, `test_warehouse_filter_by_category_and_name`, `test_warehouse_list_query_count_stable`.

- **Joy:** `src/apps/documents/views/warehouse.py` → `WarehouseListView.queryset` (13-qator). `src/apps/documents/filters/warehouse.py`.
- **Hozir:** `select_related("product", "modified_by")`. Nomdosh mahsulotlar (masalan, KOSA ikki kategoriyada) ajratib bo'lmaydi. Kategoriyani ko'rsatsak, har qator uchun qo'shimcha so'rov ketadi.
- **Taklif:** `select_related("product__category", "product__measurement", "modified_by")`, shablonga "Kategoriya" va "O'lchov" ustunlari. Filtrga `product__name__icontains` va miqdor oralig'i.
- **Foyda:** omborchi to'g'ri qatorni darhol topadi.
- **Xavf:** yo'q.

## 7. Xato xabarlari o'zbekcha va maydonga bog'langan 🟡

**Bajarildi — 6ca7dcd.** `LANGUAGE_CODE` o'zgarmadi. `src/apps/core/forms/base.py` → `UzbekErrorsMixin` hamma 19 ta formada: `required`, `invalid`, `invalid_choice`, `max_length`, `min/max_value`, raqamlar soni — o'zbekcha; forma o'zi yozgan xabar saqlanadi. Toast'da xom lug'at yo'q: forma xatolar maydon ostida bilan qaytadi + bitta qisqa toast (Telegram sozlamalari ham redirect o'rniga qayta ko'rsatadi). `src/apps/core/api/errors.py`: `{"detail", "fields"}` — sahifalar chaqiradigan endpoint'larda (`UniformErrorsMixin`, mobil API o'z formatida qoladi); status kodlari o'zgarmadi. `app.js`: `Ekopen.getJSON / postJSON / showErrors / clearErrors`. Testlar: `test_form_errors_are_rendered_on_fields_not_in_toast`, `test_api_error_shape_is_uniform`, `test_required_field_message_is_uzbek`.

- **Joy:** `create_order()` / `update_order()`: `messages.error(request, f'order error: {doc_order_form.errors}')`. `create_doc_purchase()`: `f"Xato {formset.errors}"`. API'lar (`send-waybill-telegram`, warehouse price) turli formatda javob beradi.
- **Hozir:** ba'zi xatolar toast'da xom lug'at ko'rinishida chiqadi (`order error: <ul class="errorlist">…`) yoki inglizcha ("This field is required.").
- **Taklif:**
  - `messages.error` o'rniga formani qayta ko'rsatish (3-band bilan birga).
  - `LANGUAGE_CODE = "uz"` yoki model/forma maydonlariga `error_messages={"required": "...majburiy"}`.
  - API'lar uchun yagona format: `{"detail": "...", "fields": {"quantity": ["..."]}}`. Frontend uni maydon ostiga qo'ya oladi.
- **Foyda:** operator nima noto'g'ri ekanini tushunadi.
- **Xavf:** past.

## 8. Yangi haridorni sotuv formasidan chiqmasdan qo'shish 🟡

**Bajarildi — 981a9c3 (variant A).** `POST /api/customer/create/` (`IsAuthenticated`, session CSRF) — `CustomerForm` qoidalari (ism endi majburiy, haridor sahifasida ham). Telefon bazada unikal emas, migratsiya qo'shilmadi: raqam (bo'sh joy, `+`, `-`, qavslarsiz) aniq mos kelsa yangi yaratilmaydi, bor haridor `"existing": true` bilan qaytadi (200). Sotuv formasida haridor ro'yxati ostida "Yangi haridor qo'shish" va "+ yangi haridor" → DaisyUI oyna; saqlangach haridor darhol tanlanadi. To'lov formasiga qo'shilmadi: yangi haridorning qarzi yo'q. Testlar: `test_customer_create_api_*` (3 ta), brauzer oqimi `order_form_quick_customer_created`.

- **Joy:** `src/apps/core/views/customers/customer.py` (`success_url = "/customers/list"`). Yangi API endpoint.
- **Hozir:** sotuv formasidagi "+ yangi haridor" yangi oynada ochiladi. Saqlagach ro'yxatga o'tadi, operator oynani yopib, sotuv formasida qayta qidiradi.
- **Taklif (variant A):** `POST /api/customer/create/` (ism, familiya, telefon) → `{id, name, debt}`. Sotuv formasida DaisyUI modal ichidagi kichik forma orqali yaratiladi va darhol tanlanadi.
- **Taklif (variant B, sodda):** create view `?next=` ni hurmat qilsin (`get_success_url`) va `?customer=<id>` bilan sotuv formasiga qaytsin. Sotuv formasi esa `?customer=` ni o'qib, haridorni tanlab qo'ysin.
- **Foyda:** yangi haridorga sotuv 1 ekranda.
- **Xavf:** past.

## 9. To'lov formasi `?customer=` / `?order=` bilan ochilsin 🟡

**Bajarildi — ae36c1b.** `?customer=` va `?order=` forma `initial`iga tushadi (buyurtma o'sha haridorniki, yakunlangan va qarzi bor bo'lishi shart; noto'g'ri id — oddiy bo'sh forma). "To'lov" tugmalari: chek sahifasi, haridor sahifasi, haridorlar ro'yxati, hisobotdagi qarzdorlar. Testlar: `test_payment_form_prefilled_from_customer_and_order`, `test_payment_form_ignores_foreign_order`, `test_payment_links_carry_customer_id`.

- **Joy:** `src/apps/core/views/payments/customer.py`, create view. Mijoz API'sida bitta haridorni id bo'yicha olish (`/api/customer/list/<id>/` yoki `?id=`).
- **Hozir:** yakunlangan sotuv, haridor sahifasi va hisobotdagi "To'lov" tugmalari bo'sh to'lov formasini ochadi, operator haridorni qayta qidiradi.
- **Taklif:** view `?customer=<id>&order=<id>` ni forma `initial` ga qo'ysin, shablonga haridor nomi va qarzi uzatilsin (frontend tayyor: combobox `value` va `data-debt` ni o'qiydi).
- **Foyda:** qarzdordan pul olish 1 bosishda boshlanadi.
- **Xavf:** yo'q.

## 10. Top-haridorlar summa bo'yicha tartiblansin 🟢

**Bajarildi — 88227c3.** `.order_by("-total_sum", "full_name")`, yil mahalliy sana bo'yicha. Test: `test_top_customers_sorted_by_amount`. Keyin (egasining so'rovi): guruhlash ism emas, haridor id bo'yicha — API'da ham, hisobot sahifasi jadvalida ham.

- **Joy:** `src/apps/documents/api/views/report/customer.py` → `TopCustomerReportView`, 41-qator `.order_by("full_name")`.
- **Taklif:** `.order_by("-total_sum")`. Jadvaldagi "#" haqiqiy o'rin bo'ladi. Hozir grafik brauzerda saralanadi, jadval esa yo'q.

## 11. Login xatosi o'zbekcha 🟢

**Bajarildi — 88227c3.** "Login yoki parol noto'g'ri" (forma va toast), muvaffaqiyatli kirish toast'i olib tashlandi. Test: `test_login_error_message_is_uzbek`.

- **Joy:** `src/apps/core/views/auth/login.py` → `custom_login_view()`: `messages.error(request, 'Invalid username or password')` va `messages.success(request, 'You are now logged in!')`. `CustomLoginForm.clean()`.
- **Taklif:** "Login yoki parol noto'g'ri". Muvaffaqiyatli kirish toast'ini umuman olib tashlash (keraksiz shovqin).

## 12. Shtrix-kod (skaner) 🟡 · migratsiya: ha

**Egasining qarori: qilinmaydi.**

- **Joy:** `src/core/models/products.py` → `Product`, `WarehouseProductListAPIView`.
- **Hozir:** mahsulotda kod maydoni yo'q. Qidiruv maydoni skanerga tayyor (tez yozish + Enter birinchi mosini tanlaydi), lekin skaner nom emas, raqam yuboradi.
- **Taklif:** `Product.barcode = CharField(max_length=64, blank=True, db_index=True)` va serializerga `barcode`. Frontendda `doc-lines.js` normalise'ga `barcode` qo'shiladi va aniq mos kelsa darhol tanlanib, miqdor +1 qilinadi.
- **Foyda:** kassada skaner bilan sotish, qo'lda qidirish yo'q.
- **Xavf:** migratsiya kerak (`CLIENT_SETUP.md` rejasiga +1 migratsiya).

## 13. Ustun bo'yicha saralash 🟡

**Bajarildi — 1f728c6.** `src/apps/core/views/mixins.py` → `SortableListMixin`, har view'da `ORDERING_FIELDS` (ruxsat berilgan ro'yxat), `?o=` / `?o=-`. Sotuvlar, omborxona, haridorlar, haridor to'lovlari, qo'lda qarzlar, xaridlar. Sarlavha havolasi `{% querystring %}` — filtr va sahifa saqlanadi; faol ustunda ↑/↓. Testlar: `test_sales_list_sorted_by_total_desc`, `test_invalid_ordering_param_is_ignored`, `test_sorting_keeps_filters_and_page`.

- **Joy:** ro'yxat view'lari (`SaleOrderListView`, `WarehouseListView`, haridorlar va boshqalar).
- **Hozir:** sahifalash serverda, shuning uchun faqat brauzerda saralash joriy 15 qatorni saralar edi va chalg'itardi. Qilinmadi.
- **Taklif:** `django_filters.OrderingFilter(fields=(("total_sum","summa"),("added_at","sana"),...))` yoki `get_ordering()` da `?o=` parametri (ruxsat berilgan ro'yxat bilan). Frontend: sarlavhadagi `?o=` havolasi, ↑/↓ belgi (sahifalash `{% querystring %}` bilan filtrlarni allaqachon saqlaydi).
- **Foyda:** "eng katta qarz", "eng kam qoldiq" kabi savollarga bir bosishda javob.

## 14. Excel'ga eksport 🟡

**Egasining qarori: qilinmaydi.**

- **Joy:** yangi view'lar. `openpyxl` yoki oddiy CSV.
- **Hozir:** ishlamaydigan "Export" tugmalari UX ishida olib tashlandi.
- **Taklif:** har ro'yxatda `?format=xlsx` (joriy filtr bilan), `Content-Disposition: attachment`. Frontendda toolbar'ga "Excel" tugmasi.
- **Foyda:** hisobchiga ma'lumot berish qo'lda ko'chirmasdan.
- **Xavf:** `requirements.txt` ga kutubxona (oflayn o'rnatish: wheel'ni oldindan olib qo'yish kerak).

## 15. Bosh sahifaga kunlik ko'rsatkichlar 🟡

**Bajarildi — 320f1b6.** "Bugun" qatori: bugungi savdo va soni, bugun kelgan pul (`PaymentHistory` `payment`, manba `sale` + `manual`), muddati o'tgan qarzlar (`due_date < bugun`, to'liq to'lanmagan), kam qolgan (≤5). Har model uchun bitta `aggregate`. `TIME_ZONE = Asia/Tashkent`, `timezone.localdate()`. "Muddati o'tgan" filtri ham endi shu qoida bilan ishlaydi, sana filtrlari oxirgi kunni ham oladi. Testlar: `test_dashboard_today_metrics`, `test_dashboard_query_count_does_not_grow`.

- **Joy:** `src/apps/core/views/auth/login.py` → `home()`.
- **Hozir:** hamma savdo ko'rsatkichlari **yillik**. Kassir uchun eng kerakli savol — "bugun qancha sotdik, qancha pul keldi".
- **Taklif:** kontekstga `today_sold_sum`, `today_paid_sum`, `today_orders`, `overdue_orders_count` (muddati o'tgan qarzlar, `due_date < today`) va `low_stock_count`. Barchasi bitta `aggregate` ichida `Case/When` bilan hisoblanadi. Shablonda birinchi qator "Bugun" bo'ladi.
- **Foyda:** kun oxiridagi kassa tekshiruvi bosh sahifada.

## 16. Foydalanuvchi nomi "ui_check - None" 🟢

**Bajarildi — 88227c3.** To'liq ism yoki login, rol faqat bo'lsa qavsda (`admin` / `sotuvchi`); yuk xati PDF'ida ism bo'lmasa login. Test: `test_user_str_without_role`.

- **Joy:** `src/core/models/users.py` → `__str__`: `f"{self.username} - {self.role}"`.
- **Hozir:** "Sotuvchi" ustunlarida `role` bo'sh bo'lsa "ali - None" chiqadi.
- **Taklif:** `get_full_name() or username`, rol faqat bo'lsa qavsda.

## 17. Mayda matn xatolari 🟢

**Bajarildi — 88227c3.** "Naqd pul", "Muddati o'tgan", "Ma'lumotlar saqlandi", "Qoralama saqlandi" ("Hisoblandi" o'rniga), "Kategoriyani tanlang"; sotuv holati hamma joyda "Sotilgan". `documents.0011_fix_choice_labels` — faqat 3 ta `AlterField` (choices yorliqlari), `sqlmigrate` → no-op, saqlangan qiymatlar o'zgarmagan. **"Haridor" → "Xaridor" — ochiq, egasi qaror qiladi.**

- `src/documents/models/doc_order.py` → `get_payment_method`: "Naqt pull" → "Naqd pul" (`CHOICES` da "Naqt pul").
- `order.py`: "Malumotlatlar saqlandi" → "Ma'lumotlar saqlandi"; "Hisoblandi".
- `get_payment_status`: "Muddati o'tkan" → "Muddati o'tgan".
- `DOC_ORDER_STATUS` "Sotildi" va `get_status()` "Sotilgan" bir xil bo'lsin.
- "Haridor" → "Xaridor" (butun loyiha bo'yicha; biznes egasi qaroriga ko'ra). — **ochiq: egasi qaror qiladi, bu ishda tegilmadi.**

## 18. Telegram forma widgetlaridagi `mb-3` 🟢

**Bajarildi — 88227c3.** Python widget `attrs` ichida `mb-3` qolmadi (Telegram, to'lov, qo'lda qarz, tashkilot formalari). Test: `test_widgets_have_no_bootstrap_margins`.

- **Joy:** `src/apps/core/forms/settings.py`, widget `attrs`.
- **Taklif:** `mb-3` ni olib tashlash (Bootstrap qoldig'i). Yordam matni oldidagi ortiqcha bo'shliq yo'qoladi.

## 19. Sotuv narxini formada o'zgartirish (chegirma) 🟡 · biznes qarori

**Egasining qarori: qilinmaydi.**

- **Joy:** `DocOrderItem.save()` (sotuv narxi har doim `Warehouse.sell_price` dan olinadi), `DocOrderItemForm.fields`.
- **Hozir:** kassir narxni o'zgartira olmaydi. Chegirma uchun omborxonadagi narxni o'zgartirib, keyin qaytarish kerak.
- **Taklif:** formaga `sale_price` (ruxsat bo'lsa) yoki hujjat darajasida `discount` maydoni. Faqat ma'lum rolga ruxsat berish.
- **Xavf:** hisob-kitob va hisobotlarga ta'sir qiladi, testlar va egasining qarori kerak.

## 20. Yuk xatini fonda tayyorlash 🟢

**Bajarildi — f96cccc.** Sotuv yakunlangach `transaction.on_commit` → fon thread (o'z DB ulanishi, xato faqat log'ga). `ensure_waybill_pdf()` endi PDF'ni u chop etadigan ma'lumot (buyurtma, qatorlar, haridor, qarz, shablon) o'zgarmaguncha qayta ishlatadi, aks holda avvalgidek darhol yaratadi; fayl vaqtinchalik nomga yozilib `os.replace` qilinadi. `ekopen_ui` da o'lchov: fonda tayyorlangan PDF'ni ochish 0.03 s, bosilganda yaratish 0.18 s (serverdan keyingi birinchisi 0.4–0.85 s). Testlar: `test_waybill_is_ready_after_completion`, `test_waybill_endpoint_still_builds_when_missing`, `test_background_failure_does_not_break_completion`.

- **Joy:** `src/services/waybill.py` → `ensure_waybill_pdf`, `GetWaybillDocument`.
- **Hozir:** PDF birinchi "Yuk xati" bosilganda WeasyPrint bilan yaratiladi, bu zaif noutbukda bir necha soniya oladi (frontend spinner ko'rsatadi).
- **Taklif:** yakunlashda `transaction.on_commit` bilan fonda (oddiy thread yoki navbat) tayyorlash.
- **Foyda:** tugma bosilganda PDF darhol ochiladi.

---

## Tavsiya etilgan tartib — holat

Hamma bandlar yopildi: 1–11, 13, 15–18, 20 bajarildi; 12, 14, 19 — egasining qarori bilan qilinmaydi.
Ochiq qolgan yagona savol: **"Haridor" → "Xaridor"** nomini butun loyihada almashtirish (17-band ichida) — egasi qaror qiladi.
