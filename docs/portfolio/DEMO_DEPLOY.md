# Demo serverga o‘rnatish

`zohidillo/ekopenchi_demo` reposini yangi katalogga clone qiling. Demo uchun alohida hostname va `.env.demo` qiymatlarini yarating. [Lokal sozlash qadamlarini](DEMO_SETUP.md) bajaring.

## Tashqi kirish

Nginx ingress porti standart holatda `127.0.0.1` ga bog‘langan. Internetdan ochish uchun alohida HTTPS reverse proxy orqali `127.0.0.1:18088` ga yo‘naltiring. Quyidagi qiymatlardagi namunaviy domenni o‘z domeningiz bilan almashtiring.

```dotenv
DEMO_ALLOWED_HOSTS=demo.example.test,localhost,127.0.0.1
DEMO_CSRF_TRUSTED_ORIGINS=https://demo.example.test
DEMO_HTTPS=true
DEMO_PROXY_COUNT=1
DEMO_READ_ONLY=true
```

```caddyfile
demo.example.test {
    reverse_proxy 127.0.0.1:18088
}
```

Reverse proxy `X-Forwarded-Proto` va `X-Forwarded-For` ni o‘zi shakllantirsin. `DEMO_PROXY_COUNT` Nginx ingress oldidagi ishonchli proxy qatlamlari soni. Compose ingress qatlamini o‘zi hisobga oladi. Portni ommaviy interfeysga bog‘lamang. Health check uchun `localhost` ni `DEMO_ALLOWED_HOSTS` ro‘yxatida qoldiring.

## Izolyatsiya va tashrif buyuruvchilar

- Django va PostgreSQL ichki Docker bridge’da ishlaydi. Tarmoq tashqi gateway bermaydi. Nginx boshqa tarmoqda va Django’ga Unix socket orqali ulanadi. PostgreSQL porti host’ga chiqarilmaydi. Django bazaga alohida demo roli bilan ulanadi.
- Ommaviy demo umumiy hisoblar bilan ishlaydi va standart holatda yozuvlarni faqat ko‘rishga ruxsat beradi. Til va web mavzusi tashrif buyuruvchining brauzeriga bog‘langan. Alohida yozuv rejimini faqat shaxsiy instansiyada yoqing.
- Nginx umumiy so‘rovlar, bir IP so‘rovlari, login va parallel ulanishlarni cheklaydi. Django Axes parol urinishlarini, DRF esa API so‘rovlarini nazorat qiladi. Admin, sayt boshqaruvi, Telegram sozlamalari va mobil parol amallari yopiq.
- Uch konteynerda CPU, RAM va PID limitlari hamda read-only root filesystem yoqilgan. Django va Nginx root huquqisiz va Linux capability’larisiz ishlaydi. PostgreSQL ishga tushirishda zarur minimal huquqlardan foydalanadi va keyin postgres foydalanuvchisiga o‘tadi.
- Telegram bot servisi yo‘q. Yuborish tugmasi simulyatsiyani web jurnaliga yozadi. Jurnalga hujjat va demo foydalanuvchi identifikatori yoziladi.
- Server operatori reset’ni Compose orqali bajaradi. Reset ma’lumotlar o‘rnini bitta DB tranzaksiyasida almashtiradi. Media va PostgreSQL volume’lari saqlanadi.

Joylashtirishdan oldin login, `/healthz`, JWT autentifikatsiya va PDF sessiya himoyasini HTTPS domenida tekshiring. Ommaviy demo konfiguratsiyasi amaldagi ERP deployment’i bilan alohida yuritiladi.

Avvalgi Compose demo yangilanganda PostgreSQL volume’i saqlanadi. Yangi non-root konteyner hujjatlarni alohida volume’da kerak bo‘lganda qayta yaratadi. Eski PDF volume’i joyida qoladi.
