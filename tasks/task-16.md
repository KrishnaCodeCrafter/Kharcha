# Task 16 — Analytics Backend

**Phase:** 4 — Analytics
**Plan reference:** Module 7 (sections A–G), Section 9 step 11
**Depends on:** Tasks 11 (gate must be green), 13, 15
**Estimated effort:** 3–4 days

---

## 1. Goal

Build the independent analytics module's API: financial summary, trends, category/merchant/account breakdowns, and budget performance — all driven by shared global filters and the definitions in `docs/analytics-definitions.md`.

## 2. Scope

**In scope**
- `modules/analytics` backend (router, service, repository, schemas).
- Global filter model and query builder.
- Endpoints for each analytics section (A–F).
- Performance indexes and optional caching.

**Out of scope**
- Frontend (Task 17).

## 3. Detailed Steps

### 3.1 Global filter model (G)
Shared Pydantic model `AnalyticsFilter` used by every endpoint:
- `preset`: `this_month`, `last_30_days`, `last_3_months`, `this_year`, `previous_year`, `custom`.
- `from`, `to` for custom ranges (validated; max range limit).
- `account_ids[]`, `category_ids[]` (include descendants), `tag_ids[]`.
- Resolve presets **in the user's timezone** into UTC `[start, end)` intervals in one helper (`resolve_period(filter, user_tz)`), also producing the **previous equivalent period** for comparisons (e.g., last 30 days → the 30 days before that; this month → last month).
- One reusable base query applying: user scope, posted status, period, and filters. Transfers excluded for income/expense metrics.

### 3.2 A. Financial summary — `GET /analytics/summary`
Returns for the period and the previous period, with deltas (absolute and percentage; null when previous = 0):
- total expenses, total income, net cash flow, savings rate, average daily spending, average monthly spending, transaction count.
- Average daily spending uses days in the period (or elapsed days for the current partial period — document).

### 3.7 B. Spending trends — `GET /analytics/trends`
- `group_by`: `day | week | month` (week start per user preference/ISO; document), `metric`: `expenses | income | net`.
- Return a **gap-filled** series (zero for empty buckets) with bucket labels in the user's timezone.
- Bucketing via `date_trunc` on `occurred_at AT TIME ZONE user_tz`.

### 3.3 C. Category breakdown — `GET /analytics/categories`
- Per category and sub-category: amount, percentage of total expenses, transaction count, and budget utilization (join with Task 15 budgets for the period).
- Support drill-down: `parent_id` param returns sub-categories.
- Output suitable for donut and horizontal bar charts; collapse tail into "Other" (optional param `top_n`).
- Include category ids so the frontend can navigate with filters.

### 3.4 D. Merchant analysis — `GET /analytics/merchants`
- Top merchants by spend, most frequent merchants, average transaction amount per merchant, and a spending-over-time series for a selected merchant (`merchant` param).
- Normalize merchant names (trim, case-insensitive grouping); consider a `normalized_merchant` column with an index. Document that fuzzy merging is future work.

### 3.5 E. Account breakdown — `GET /analytics/accounts`
- Current distribution across bank accounts, cash, credit cards, digital wallets (balances at period end or current — document); show per-account inflow/outflow within the period.
- Credit cards shown as liabilities (owed amount), clearly separated from assets.

### 3.6 F. Budget performance — `GET /analytics/budgets`
- For the period: budgeted vs actual per category with status buckets: within, approaching, over; overall budget summary.
- Reuse the budget spend service from Task 15 (no duplicate logic).

### 3.8 Correctness rules (must hold for every endpoint)
- Transfers excluded from income/expense; credit-card repayments are transfers.
- Voided transactions excluded.
- Currency: single-currency totals; if multiple currencies exist, either group by currency or convert using stored converted amounts — document behavior and never sum mixed currencies silently.
- All sums in integer minor units.
- Totals across different endpoints for the same filter must reconcile (e.g., sum of category amounts = summary total expenses). Add reconciliation tests.

### 3.9 Performance
- Add/verify indexes: `(user_id, occurred_at)`, `(user_id, category_id, occurred_at)`, `(user_id, account_id, occurred_at)`, merchant index.
- Run `EXPLAIN ANALYZE` on a seeded dataset (e.g., 100k transactions) and record results; target responses well under a second.
- Optional Redis cache keyed by user + filter hash, invalidated on any ledger write.

## 4. Acceptance Criteria
- [ ] All presets resolve correctly in non-UTC timezones, including previous-period logic.
- [ ] Category totals, trend totals, and summary totals reconcile for the same filter.
- [ ] Transfers, credit-card repayments, and voided items never affect income/expense metrics.
- [ ] Gap-filled trends contain every bucket in range.
- [ ] Filters by account, category (with descendants), and tag work individually and combined.
- [ ] Isolation verified for every endpoint.
- [ ] Performance target met on the 100k-row dataset.

## 5. Tests (Pytest)
- Seeded fixture dataset with known expected values for each endpoint.
- Property test: random datasets → reconciliation invariants hold.
- Timezone/DST/week-boundary tests; leap-year and year-boundary tests for `previous_year`.
- Isolation tests via the shared harness.

## 6. Deliverables
- Analytics module, filter/period utilities, indexes/migrations, documented definitions, performance notes, tests.

## 7. Notes and Pitfalls
- Don't build this until the ledger gate (Task 11) is green.
- Keep one query-builder path; duplicated filter logic is where analytics numbers drift.
