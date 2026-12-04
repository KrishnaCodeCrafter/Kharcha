# Task 14 — MVP Completion: Basic Monthly Analytics and CSV Export

**Phase:** 3 (MVP wrap-up)
**Plan reference:** Section 8 (MVP), Module 9 (Export), Section 4 (Definition of Done)
**Depends on:** Tasks 12, 13
**Estimated effort:** 1.5–2 days

---

## 1. Goal

Finish the **MVP**: basic monthly analytics and CSV export, then verify the MVP checklist so the app is usable for real expense tracking.

## 2. Scope

**In scope**
- A lightweight monthly summary view (precursor to the full `/analytics` page).
- CSV export of transactions (all, filtered, date range, per account).
- MVP verification pass and bug-fix buffer.

**Out of scope**
- Excel/PDF exports (Task 22), full analytics (Tasks 16–17).

## 3. Detailed Steps

### 3.1 Basic monthly analytics
- Reuse the dashboard aggregation logic (do not duplicate SQL): add `GET /analytics/monthly?month=YYYY-MM` returning income, expenses, net, savings rate, transaction count, average daily spending, category breakdown, previous-month comparison.
- Frontend: a simple Analytics page with a month picker and the above KPIs plus a category chart. It will be expanded in Task 17 — keep components modular.

### 3.2 CSV export (backend)
Endpoint: `GET /exports/transactions.csv` (or `POST /exports` for large exports) with the same filter parameters as the transaction list, plus `account_id`.
- Export scopes: complete history, selected transaction ids, custom date range, account-specific.
- Columns: Date (user timezone), Type, Amount (decimal string with correct currency precision), Currency, Account, To Account (for transfers), Category, Sub-category, Merchant, Notes, Tags, Status, Transaction ID.
- Use **streaming** responses (generator) for memory safety.
- **CSV injection protection:** prefix cells beginning with `=`, `+`, `-`, `@`, tab, or carriage return with a single quote (or otherwise neutralize) — merchant names and notes are user-controlled.
- UTF-8 with BOM option for Excel compatibility; correct quoting/escaping; header row; filename like `transactions_2026-11-01_to_2026-11-30.csv`.
- Authorization: export only the current user's data; apply the same filters server-side.
- Emit an audit event "data exported" (hook for Task 23); rate-limit export endpoint.

### 3.3 Frontend
- "Export" button on the transactions page (respecting current filters) and a section under Settings → Import/Export.
- Options dialog: scope (current filters / date range / account), format (CSV for now; Excel/PDF disabled with "coming soon").
- Download via authenticated request (blob) with progress/spinner and error handling.

### 3.4 MVP verification checklist
Walk through the plan's MVP list and tick each item manually and via tests:
- [ ] Registration and login.
- [ ] User profile and preferences.
- [ ] Accounts.
- [ ] Categories.
- [ ] Income and expense transactions.
- [ ] Transfers.
- [ ] Transaction history and filters.
- [ ] Dashboard.
- [ ] Basic monthly analytics.
- [ ] CSV export.

Also verify the relevant **Definition of Done** items: user isolation, correct account movements, edits/deletes update balances, precise numerics, timezone-aware totals, transfers excluded, filter + export, mobile responsive.

### 3.5 Dogfooding
Use the app for a week or enter real recent data; log defects in an issue list; fix the high-priority ones before moving on.

## 4. Acceptance Criteria
- [ ] Monthly analytics endpoint matches dashboard totals for the same month.
- [ ] Exported CSV opens correctly in Excel/Google Sheets/LibreOffice with proper encoding and amounts.
- [ ] Malicious values such as `=HYPERLINK(...)` are neutralized in exports.
- [ ] Exported rows match the filtered transaction list exactly (count and totals).
- [ ] User cannot export another user's data.
- [ ] MVP checklist signed off with notes.

## 5. Tests
- Pytest: export content for seeded data, CSV injection cases, large-export streaming, filter parity with list endpoint, isolation.
- Playwright: export from the transactions page and verify the downloaded file's row count.

## 6. Deliverables
- Monthly analytics endpoint + basic UI, CSV export service + UI, MVP checklist document (`docs/mvp-checklist.md`), tag/release `v0.1.0` (MVP).

## 7. Notes and Pitfalls
- Amounts in CSV should be plain decimals (e.g., `1234.50`), not locale-formatted strings, so spreadsheets can sum them.
- Keep export column definitions in one place; Excel/PDF exports (Task 22) will reuse them.
