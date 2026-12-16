# Lokal demo

Izolyatsiyalangan bridge gateway rejimini qo‘llaydigan Docker Engine va Compose plaginidan foydalaning. Fresh clone ichida quyidagi buyruqlarni ishlating.

```bash
git clone https://github.com/zohidillo/ekopenchi_demo.git
cd ekopenchi_demo
cp .env.demo.example .env.demo
chmod 600 .env.demo
```

`.env.demo` faylidagi `DEMO_SECRET_KEY`, `DEMO_DB_PASSWORD` va `DEMO_DB_ADMIN_PASSWORD` uchun alohida qiymatlar yarating. Har biri uchun `openssl rand -hex 32` ishlatish mumkin.

```bash
make demo-seed
```

Bu komanda Compose servislarini ishga tushiradi, migratsiyalarni bajaradi va bo‘sh demoni sintetik ma’lumotlar bilan to‘ldiradi. Brauzerda [http://127.0.0.1:18088/](http://127.0.0.1:18088/) ni oching. Standart til ruscha. Login va navbar orqali `RU` yoki `UZ` tanlovi brauzer cookie’sida saqlanadi.

| Rol | Login | Demo parol |
| --- | --- | --- |
| Operator | `demo-operator` | `EkopenDemoOperator!` |
| Administrator | `demo-admin` | `EkopenDemoAdmin!` |

Login sahifasidagi rol tugmalari bir marta bosish bilan sessiya ochadi. Bu hisoblar faqat namoyish uchun yaratilgan.

| Komanda | Natija |
| --- | --- |
| `make demo-up` | Konteynerlarni quradi va ishga tushiradi |
| `make demo-seed` | Birinchi seed’ni yuklaydi yoki mavjud seed’ni saqlaydi |
| `make demo-reset` | Belgilangan demo bazasidagi ma’lumotlarni yangidan yaratadi |
| `make demo-logs` | Nginx, Django va PostgreSQL jurnallarini ko‘rsatadi |
| `make demo-down` | Servislarni to‘xtatadi. Volume saqlanadi |

Savdo yoki xaridni amalda kiritish uchun shaxsiy lokal instansiyada `DEMO_READ_ONLY=false` qilib, `make demo-up` ni qayta ishlating. Portni `DEMO_PORT` orqali almashtirish mumkin. Maxsus Docker loyihasi nomi `ekopen-erp-portfolio`.

Make ishlatilmasa, xuddi shu Compose konfiguratsiyasini bevosita ishlating.

```bash
docker compose --env-file .env.demo -f docker-compose.demo.yml up -d --build --wait
docker compose --env-file .env.demo -f docker-compose.demo.yml exec -T erp-demo-web python manage.py seed_demo
docker compose --env-file .env.demo -f docker-compose.demo.yml exec -T erp-demo-web python manage.py seed_demo --reset
```
