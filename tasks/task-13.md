# Task 13 — Dashboard

**Phase:** 3 — Dashboard and Budgets (also part of the MVP)
**Plan reference:** Module 6, Section 9 step 10
**Depends on:** Tasks 10, 11, 12
**Estimated effort:** 2–3 days

---

## 1. Goal

Create the primary post-login page: a useful financial overview with summary cards, charts, recent transactions, and (once available) upcoming payments and budget progress — without requiring users to visit the analytics page.

## 2. Scope

**In scope**
- Backend dashboard aggregation endpoint(s) with correct income/expense/transfer rules.
- Frontend dashboard page with cards, charts, and lists.
- Charting library integration (ECharts or Chart.js).

**Out of scope**
- Full analytics (Tasks 16–17).
- Budget and recurring data — build widgets with graceful "not set up yet" states; they are connected in Tasks 15 and 18.

## 3. Detailed Steps

### 3.1 Define financial semantics first (write `docs/analytics-definitions.md`)
Resolve the plan's warning about misleading charts **before** coding:
- **Income:** posted `income` transactions (excluding voided).
- **Expense:** posted `expense` transactions (excluding voided).
- **Transfers:** excluded from income, expenses, and savings rate.
- **Refunds:** decide treatment (e.g., income-type with category "Refund", or negative expense that reduces category spend). Pick one and document.
- **Credit-card purchases:** counted as expenses when made; **credit-card repayments** are transfers (bank → card) and are **not** expenses.
- **Net cash flow** = income − expenses.
- **Savings rate** = (income − expenses) / income, defined as 0/null when income = 0.
- **Total balance** = sum of account balances (assets) minus credit-card liabilities; document whether liabilities are included and how multi-currency totals are handled (MVP: single currency, or only accounts in the user's base currency).
- **Period boundaries** computed in the user's timezone (month start/end converted to UTC for querying).

### 3.2 Backend: `GET /dashboard`
Query params: `period` (default current month). Response contains:
- `summary`: total balance, monthly income, monthly expenses, net cash flow, remaining budget (nullable until Task 15), savings rate, plus previous-period comparison deltas.
- `income_vs_expenses`: per-month series (last 6–12 months) or per-day for the current month.
- `spending_trend`: daily/weekly cumulative expense series for the current month.
- `category_expenses`: category breakdown with amount and percentage (top N + "Other").
- `account_distribution`: balance per account type/account.
- `recent_transactions`: latest ~10.
- `upcoming_recurring`: empty until Task 18.
- `budget_progress`: empty until Task 15.
- `top_categories`.
- Implementation: SQL aggregates with indexed filters (`user_id`, `occurred_at`); avoid loading rows into Python. Consider a short-lived cache (Redis) keyed by user + period, invalidated on transaction writes — optional.
- All amounts as minor units + currency; the frontend only formats them.

### 3.3 Frontend layout (`features/dashboard`)
**Summary cards:** Total balance, Monthly income, Monthly expenses, Net cash flow, Remaining budget, Savings rate (with up/down indicators vs previous period).
**Charts** (reusable chart wrapper components with loading/empty/error states, theming for light/dark, responsive resize):
- Income vs expenses (grouped bar or dual line).
- Monthly spending trend (line/area).
- Category-wise expenses (donut) with legend and percentages.
- Account balance distribution (donut or bar).
**Lists:** recent transactions (link to details), upcoming recurring payments, budget progress bars, top spending categories.
- Month selector (previous/next month) — optional for MVP.
- Skeleton loaders; each widget handles its own error without breaking the page.
- Clicking a category or a "view all" link opens `/app/transactions` with filters in the query string (reusing Task 12 URL filters).

### 3.4 First-run experience
- If the user has no accounts/transactions, show an onboarding checklist: create an account → add first transaction → set up a budget.

## 4. Acceptance Criteria
- [ ] Dashboard figures match manually calculated totals for a seeded dataset (including transfers, voids, and month boundaries in IST).
- [ ] Transfers never appear in income, expense, savings rate, or category charts.
- [ ] Credit-card repayment is not counted as an expense.
- [ ] Page loads with a small, fixed number of queries and renders within a reasonable time for several thousand transactions.
- [ ] Empty states appear for new users; widgets degrade gracefully when sections are unavailable.
- [ ] Works on mobile and desktop; charts resize.

## 5. Tests
- Pytest: aggregate endpoint with seeded data; timezone boundary; transfers/voids excluded; savings rate with zero income; previous-period comparison; isolation (user B only sees B's data).
- Playwright: add data via the UI, verify card values and chart presence; empty state for a new account.

## 6. Deliverables
- `docs/analytics-definitions.md`, dashboard endpoint + tests, dashboard UI, chart components.

## 7. Notes and Pitfalls
- The definitions document is reused by Tasks 14, 16, and 17 — keep it the single source of truth.
- Do not calculate totals in the browser; the backend is authoritative.
