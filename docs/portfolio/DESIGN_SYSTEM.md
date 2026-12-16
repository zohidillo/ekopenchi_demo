# Ekopen ERP portfolio interface

The workspace uses Onest for Latin and Cyrillic UI text and tabular figures in stock, sales and debt ledgers. Onest, icons and Chart.js are served from local static files.

| Role | Light | Dark |
| --- | --- | --- |
| Workspace | `#edf2f3` | `#101d25` |
| Panel | `#ffffff` | `#182832` |
| Text | `#172b36` | `#eaf5f7` |
| Primary action | `#086a61` | `#7bd9c6` |
| Navigation | `#142a35` | `#101e27` |

- The overview puts today’s sales and receipts next to customer debt and inventory value. A linked watchlist sits alongside the 30-day and seven-month charts. The activity ledger and low-stock items have dedicated sections below.
- Catalog views group search and filters above the ledger. Product rows show category and unit. Document editors place line items beside settlement details on desktop and retain the existing mobile sheets.
- Customer details put contact actions and balance first. Payment entry keeps the debt selection beside the amount and remaining balance. Reports use adjacent charts and data tables on wide screens.
- Login offers one-click operator and administrator sessions, plus a username and password form. RU and UZ switch the web and PDF languages. Light and dark preferences are independent of the older CRM.

Run `scripts/build_css.sh` after template or CSS edits. `frontend/app.css` defines shared Tailwind and DaisyUI components. `frontend/portfolio.css` is built as a separate bundle loaded by the demo. WhiteNoise gives both stylesheets content-hashed URLs. Rebuild the Bootstrap Icons subset with `python scripts/build_icons.py` when adding icons. Compile the Russian and Uzbek `django.po` and `djangojs.po` catalogs with `python manage.py compilemessages`.
