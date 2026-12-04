# Expense Tracker — Task Index

Derived from `plan.md`. Work through the tasks **in order**; each file lists its dependencies, detailed steps, acceptance criteria, tests, and deliverables.

| # | Task | Phase | Key outcome |
|---|------|-------|-------------|
| 1 | [Project setup and repository structure](task-1.md) | 1 | Angular + FastAPI skeleton, Docker, tooling |
| 2 | [PostgreSQL, SQLAlchemy, Alembic](task-2.md) | 1 | DB layer, mixins, money helper, migrations |
| 3 | [Initial database schema design](task-3.md) | 1 | Full schema doc, users/preferences/sessions tables |
| 4 | [Authentication backend](task-4.md) | 1 | Register/login, JWT, rotating refresh tokens |
| 5 | [Email verification, password reset, OAuth](task-5.md) | 1 | Account lifecycle flows |
| 6 | [Preferences, sessions, tenant isolation](task-6.md) | 1 | User-scoped repositories, optional RLS |
| 7 | [Frontend foundation: auth pages and shell](task-7.md) | 1 | Guards, interceptors, layout — **Phase 1 milestone** |
| 8 | [Financial accounts](task-8.md) | 2 | Accounts with derived balances |
| 9 | [Categories and tags](task-9.md) | 2 | Default/custom categories, tags |
| 10 | [Transaction and ledger engine](task-10.md) | 2 | Expense/income/transfer with account entries |
| 11 | [Ledger test suite (gate)](task-11.md) | 2 | Proof of calculation correctness |
| 12 | [Transaction management UI](task-12.md) | 2 | List, filters, add/edit forms — **Phase 2 milestone** |
| 13 | [Dashboard](task-13.md) | 3 | Summary cards, charts, definitions doc |
| 14 | [MVP completion: monthly analytics + CSV export](task-14.md) | 3 | **MVP release (v0.1.0)** |
| 15 | [Budgets](task-15.md) | 3 | Budgets, rollover, threshold alerts |
| 16 | [Analytics backend](task-16.md) | 4 | Summary, trends, categories, merchants, accounts, budgets |
| 17 | [Analytics frontend](task-17.md) | 4 | Interactive analytics page — **Phase 4 milestone** |
| 18 | [Recurring transactions and workers](task-18.md) | 5 | Celery, idempotent generation, reminders |
| 19 | [Notifications](task-19.md) | 5 | In-app then email notifications |
| 20 | [Receipts and attachments](task-20.md) | 5 | Private storage, validation, scanning |
| 21 | [CSV statement import](task-21.md) | 5 | Map, preview, dedupe, confirm, report |
| 22 | [Excel/PDF and full data export](task-22.md) | 5 | Export jobs and parity across formats |
| 23 | [Audit logs and production readiness](task-23.md) | 6 | Audit trail, rate limits, backups, monitoring |
| 24 | [Security, E2E and performance testing](task-24.md) | 6 | Plan's security tests + 11 E2E flows |
| 25 | [Production deployment and release](task-25.md) | 6 | Docker + Nginx, CI/CD, v1.0.0 |

## Milestones
- **After Task 7:** secure multi-user app with protected routes (Phase 1).
- **After Task 12:** reliable financial core (Phase 2).
- **After Task 14:** MVP — usable for real expense tracking.
- **After Task 15 / 17:** budgets, dashboard, and full analytics (Phases 3–4).
- **After Task 22:** feature-rich app (Phase 5).
- **After Task 25:** production-ready release (Phase 6).

## Rules carried from the plan
1. Never use floating-point for money (integer minor units / decimals only).
2. Balances are derived from ledger entries; the backend is the source of truth.
3. Transfers are never income or expenses; credit-card repayments are transfers.
4. Every user-owned query is scoped by the authenticated user (404 for foreign resources).
5. **Do not start analytics (Task 16) until the ledger gate (Task 11) is green.**
