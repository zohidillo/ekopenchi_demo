# Portfolio demo sinovlari

## Ishga tushirish va dastlabki holat

Dastlab `127.0.0.1:18088` dagi host Gunicorn jarayoni `portfolio/ekopen-erp-demo` worktree va `config.settings.demo` bilan ishlayotgan edi. Alohida Docker VM’da avvalgi portfolio image ishlayotgan edi. Boshlang‘ich yangi Chromium sessiyasi ruscha ochildi. Saqlangan UZ cookie’si keyingi sahifalarda o‘zbek tilini qo‘llaydi.

Eski CRM’ning `ba307e7` reviziyasi alohida nusxa va lokal test bazasida ochildi. Yangi ekranlar `http://127.0.0.1:18088/` dagi Docker demosidan olindi. HTML javobi portfolio identifikatori, `Content-Language: ru` va `Cache-Control: no-store` yuboradi. Tailwind va DaisyUI qayta build qilindi. WhiteNoise hash bilan versiyalangan CSS’ni immutable kesh siyosati bilan yuboradi.

## Brauzer va tarjima

Chrome va Playwright tekshiruvi 1920×1080, 1440×900, 1366×768, 768×1024 va 390×844 o‘lchamlarda RU, UZ, och va qorong‘i rejimlarni qamrab oldi. Skript tashqi resurslarni blokladi va brauzerning afzal tili o‘zbekcha bo‘lsa ham yangi sessiya ruscha ochilishini tasdiqladi. 44 ta sahifa 20 ta kombinatsiyada tekshirildi. 880 tashrifda konsol xatosi, tashqi resurs so‘rovi, sahifa overflow’i yoki tekshirilgan tizim matnlarida tarjima kamchiligi topilmadi. Sintetik mijoz, mahsulot va yetkazib beruvchi nomlari ish ma’lumotlari sifatida saqlanadi.

Operator va administrator kirishi, server va JavaScript forma xatolari, Ctrl+K, F2, telefon menyusi, til va mavzuni almashtirish, jonli hisob, ombor va qarz ko‘rsatkichlari, grafik davrlari, Telegram simulyatsiyasi hamda ruscha va o‘zbekcha PDF matni tekshirildi. Savdoni yakunlash shaxsiy yoziladigan sinov nusxasida bajarildi. Yakuniy image’dagi savdo hisobotining raqam va oy formatlari to‘rtta ekran o‘lchamida har ikki tilda qayta tekshirildi.

```bash
python -m pip install -r requirements-dev.txt
python tools/check_demo_browser.py --output output/playwright/ekopen-erp
```

## Django va Docker

Oddiy Django konfiguratsiyasi, demo testlari va Chrome sinovlari alohida lokal bazalarda bajarildi. Umumiy to‘plamda 718 testdan 707 tasi o‘tdi, 11 tasi skip qilindi. Demo sozlamalaridagi 11 testning barchasi o‘tdi. Demo testlari seed himoyasi, bazaning markeri, rollar, CSRF, JWT, faqat ko‘rish rejimi va simulyatsiya transportini qamrab oladi.

Docker’da Nginx, Gunicorn va PostgreSQL 17 servislarining sog‘lom holati tasdiqlandi. Alohida bo‘sh volume bilan PostgreSQL yaratilib, marker tekshiruvidan o‘tdi. Django konteynerida tashqi TCP ulanish yo‘l yo‘qligi sababli rad etildi. DB porti hostga chiqarilmagan. Container UID, CPU, RAM, PID, read-only filesystem, capability va `no-new-privileges` holatlari tekshirildi. Nginx limitdan ortiq login so‘rovlariga `429` va `Retry-After` qaytardi. Admin, ommaviy sayt kalkulyatori va lead marshrutlari `404` qaytardi.

## Skrinshotlar

| Sahifa | Eski CRM | Yangi demo |
| --- | --- | --- |
| Login | [Oldingi](screenshots/before/login.png) | [Yangi](screenshots/after/login.png) |
| Dashboard | [Oldingi](screenshots/before/dashboard.png) | [Yangi](screenshots/after/dashboard.png) |
| Ombor | [Oldingi](screenshots/before/warehouse.png) | [Yangi](screenshots/after/warehouse.png) |
| Savdo formasi | [Oldingi](screenshots/before/sales-create.png) | [Yangi](screenshots/after/sales-create.png) |

- [Avvalgi portfolio dashboardi](screenshots/before/dashboard-portfolio.png)
- [Mahsulotlar](screenshots/after/products.png), [kategoriyalar](screenshots/after/categories.png), [o‘lchov birliklari](screenshots/after/units.png)
- [Savdolar tarixi](screenshots/after/sales-history.png), [savdo tafsiloti](screenshots/after/sale-detail.png), [savdo qaytarishlari](screenshots/after/sales-returns.png)
- [Xaridlar](screenshots/after/purchases.png), [xarid formasi](screenshots/after/purchase-create.png), [xarid tafsiloti](screenshots/after/purchase-detail.png), [xarid qaytarishlari](screenshots/after/purchase-returns.png)
- [Mijozlar](screenshots/after/customers.png), [mijoz tafsiloti](screenshots/after/customer-detail.png), [Telegram so‘rovlari](screenshots/after/telegram.png)
- [Qarzdorlik](screenshots/after/debt.png), [qo‘lda qarz](screenshots/after/manual-debt.png), [mijoz to‘lovlari](screenshots/after/customer-payments.png), [to‘lov formasi](screenshots/after/customer-payment-create.png), [yetkazib beruvchilarga to‘lovlar](screenshots/after/organization-payments.png)
- [Savdo hisoboti](screenshots/after/reports.png), [ruscha PDF](screenshots/after/waybill.png), [o‘zbekcha PDF](screenshots/after/waybill-uz.png), [profil](screenshots/after/profile.png), [Swagger](screenshots/after/api.png)
- [Qorong‘i dashboard](screenshots/after/dashboard-dark.png), [qorong‘i login](screenshots/after/login-dark.png), [qorong‘i savdo formasi](screenshots/after/sales-create-dark.png)
- [1920×1080](screenshots/after/dashboard-1920.png), [1366×768](screenshots/after/dashboard-1366.png), [768×1024](screenshots/after/dashboard-768.png), [390×844](screenshots/after/dashboard-mobile.png), [planshetda savdo formasi](screenshots/after/sales-create-tablet.png)
