# Handoff

Portfolio kodi `portfolio/ekopen-erp-demo` branchida. Asos `ba307e727f0d217a61c24ead949f237bca3f7e79`. GitHub va GitLab `main` branchlari auditdagi shu commitga mos kelgan.

- [O‘zbekcha portfolio](PORTFOLIO_UZ.md)
- [Русское описание](PORTFOLIO_RU.md)
- [English portfolio](PORTFOLIO_EN.md)
- [Design system](DESIGN_SYSTEM.md)
- [Lokal demo](DEMO_SETUP.md)
- [Serverga o‘rnatish](DEMO_DEPLOY.md)
- [Mobile API](API_DEMO.md)
- [Sinov va skrinshotlar](TEST_REPORT.md)

## Ish boshlashdan oldingi audit

| Lokal papka | Natija |
| --- | --- |
| `/home/server/Desktop/ekopen_crm` | ERP checkout. GitHub `zohidillo/ekopenchi` va GitLab `erp3430444/ekopen-erp` remote’lari ulanishi tasdiqlangan. Audit boshida toza, stash bo‘lmagan. |
| `/home/server/Desktop/StreetProjects/ekopenchi` | Next.js va Django REST asosidagi marketing prototipi. Lokal Git metadata, branch, remote yoki stash mavjud emas. Ichki ERP modullari bu papkada yo‘q. |

ERP checkout’ida GitHub va GitLab `main` bilan bir xil commit tekshirildi. Public `zohidillo/ekopen_crm` GitHub reposi alohida eski tarixga ega. 62 ta lokal hujjat va 12 ta ommaviy media fayli ERP checkout’ida, to‘rtta media varianti marketing prototipida qoldi.

Lokal `fix/purchase-create-completed` branchidagi `3523cde` commit remote’larda yo‘q edi. Xarid yaratishda yakunlangan holat berilganda omborga kirim yozilmay qoladigan xato va uning regressiya testi portfolio branchiga kiritildi. Dastlabki worktree saqlandi.

Ikkala loyiha katalogida joriy database dump topilmadi. ERP Git tarixidagi `25_04_2026.sql` joriy snapshotdan avval olib tashlangan. Tarixiy faylda mijoz, foydalanuvchi, sessiya va tranzaksiya yozuvlari bor. O‘sha commit tekshirilgan private remote’larning mavjud tarixiga kirgan. Demo seed va skrinshotlari uchun tarixiy fayl yoki lokal media ishlatilmadi.

`docs/VPS_DEPLOY.md` ERP checkout’iga mos deployment ko‘rsatmalarini saqlaydi. Amaldagi production server checkout’i va deploy qilingan SHA lokal audit doirasida tekshirilmagan. Marketing papkasi ERP portfoliosi uchun ortiqcha, ammo mustaqil prototip va lokal media saqlaydi.
