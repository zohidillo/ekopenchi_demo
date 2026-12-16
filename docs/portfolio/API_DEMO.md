# Ekopen ERP Mobile API

Swagger manzili [http://127.0.0.1:18088/swagger/](http://127.0.0.1:18088/swagger/). Sxema faqat demo mobil API marshrutlarini ko‘rsatadi. Ma’lumotlar uchun JWT talab qilinadi.

## Autentifikatsiya

```bash
curl -fsS http://127.0.0.1:18088/api/mobile/auth/login/ \
  -H 'Content-Type: application/json' \
  -d '{"username":"demo-operator","password":"EkopenDemoOperator!"}'
```

Javob shakli. Token o‘rniga login javobida berilgan qiymatni ishlating.

```json
{
  "refresh": "<refresh-token>",
  "access": "<access-token>",
  "user": {
    "id": 2,
    "username": "demo-operator",
    "first_name": "Demo",
    "last_name": "Operator",
    "theme": "system",
    "has_app_password": false
  }
}
```

```bash
curl -fsS http://127.0.0.1:18088/api/mobile/products/ \
  -H "Authorization: Bearer $ACCESS_TOKEN"
```

| So‘rov | Javobning mazmuni |
| --- | --- |
| `POST /api/mobile/auth/refresh/` | Refresh tokendan yangi access token |
| `GET /api/mobile/auth/me/` | Demo foydalanuvchi profili |
| `GET /api/mobile/dashboard/?year=2026&month=12` | Oylik va bugungi savdo, qarz, undirilgan to‘lovlar, kunlar va kategoriyalar bo‘yicha qatorlar |
| `GET /api/mobile/products/?search=Rom` | Mahsulot, narx, kategoriya, ombor ID’si va qoldiq |
| `GET /api/mobile/category/`, `GET /api/mobile/measurement/` | Kategoriya va o‘lchov birliklari |
| `GET /api/mobile/orders/` | Savdolar, to‘lov holati va hujjat raqami |
| `GET /api/mobile/customers/` | Mijozlar ro‘yxati |
| `GET /api/mobile/debts/` | Mijozlar kesimida joriy qarz va jami |
| `GET /api/mobile/debts/{customer_id}/` | Mijoz qarzi va ochiq qoldiqli buyurtmalar |
| `GET /api/mobile/debts/{customer_id}/payments/` | ERP jurnalidagi qarz to‘lovlari |
| `GET /api/mobile/debts/{customer_id}/adjustments/` | Mobil qarz tuzatishlari tarixi |

Qarz to‘lovlari javobi sahifalangan. Quyidagi qiymatlar javob formatini ko‘rsatish uchun keltirilgan. ID va summalar seed sikliga qarab farq qiladi.

```json
{
  "count": 1,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 100,
      "amount": 120000.0,
      "created_at": "2026-11-03T10:00:00+05:00",
      "created_by": "demo-operator"
    }
  ],
  "total_paid": 120000.0
}
```

Ommaviy demo moliyaviy yozuvlarni o‘zgartirish so‘rovlariga `403` qaytaradi. Alohida yoziladigan demo instansiyasida quyidagi amallar mavjud.

| So‘rov | Natija |
| --- | --- |
| `POST /api/mobile/debts/pay/` | `customer_id` va `amount` orqali to‘lov qabul qiladi. Ochiq savdolarga eng eskisidan boshlab taqsimlaydi va ERP to‘lov jurnaliga yozadi. |
| `DELETE /api/mobile/debts/pay/{payment_id}/` | Mobil to‘lovni tarixdagi ID orqali bekor qiladi va o‘sha to‘lov taqsimotini qaytaradi. CRMda kiritilgan to‘lovlar bu endpoint orqali o‘chirilmaydi. |
| `POST /api/mobile/debts/adjust/` | `customer_id`, `amount` va `comment` orqali mijozning jami qarzini tuzatadi. |

Mobil qulf paroli demo rejimlarida bloklangan. Swagger real JWT tokenlari yoki maxfiy parametrlar bilan to‘ldirilmaydi.
