# Ekopen ERP

Ekopen ERP supports an internal workflow for selling window profiles, glass, hardware and installation materials. Operators can receive stock, complete sales, collect payments and produce PDF waybills. Finance teams can review outstanding balances, returns and receipts.

- PostgreSQL transactions keep inventory and financial movements consistent when operators complete documents.
- Dashboard charts use recorded sales and cash receipts grouped by transaction date. The synthetic dataset includes 894 sales and 180 purchases.
- The Django interface offers Russian and Uzbek, light and dark themes, keyboard shortcuts and a searchable command palette.
- JWT-authenticated REST endpoints expose products, inventory, customer records, sales, debt and payment history. Swagger documents the mobile interface.
- The demo records Telegram waybill delivery attempts in a local simulation log.

[Setup](DEMO_SETUP.md) · [API examples](API_DEMO.md) · [Verification](TEST_REPORT.md)

![Ekopen ERP inventory](screenshots/after/warehouse.png)
