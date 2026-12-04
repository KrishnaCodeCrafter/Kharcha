# Task 15 — Budgets (Backend and Frontend)

**Phase:** 3 — Dashboard and Budgets (Version 2 features begin)
**Plan reference:** Module 5 (Budgets), Section 9 step 11
**Depends on:** Tasks 9, 10, 13
**Estimated effort:** 3 days

---

## 1. Goal

Let users plan spending with overall, category, and custom-period budgets, track actual spending against them, support optional rollover, and raise threshold alerts at 80%, 100%, and above 100%.

## 2. Scope

**In scope**
- `budgets` table, service, API, and spend calculation.
- Threshold evaluation and alert event generation.
- Budgets page and dashboard integration (remaining budget, progress).

**Out of scope**
- Notification delivery UI (Task 19) — this task emits events/records; Task 19 displays them.

## 3. Detailed Steps

### 3.1 Data model: `budgets`
| Column | Notes |
|---|---|
| id (UUID), user_id | |
| name | optional label |
| scope | `overall` or `category` |
| category_id | required for `category` scope; includes descendant sub-categories |
| period_type | `monthly` or `custom` |
| start_date, end_date | for custom periods (inclusive, in user's timezone) |
| amount_minor, currency | budget limit |
| rollover_enabled | bool |
| alert_thresholds | default `[80, 100]` (configurable per budget) |
| is_active / archived_at | |
- Constraints: one active monthly budget per (user, scope, category); custom periods must not have end < start; amount > 0; category budgets only for expense categories.
- Index on `(user_id, scope, category_id)`.

### 3.2 Spending calculation (backend, single source of truth)
- Actual spend = SUM of posted `expense` transactions in the budget period for the budget's category (and descendants) or all expenses for overall budgets. **Transfers and voided items excluded** (per `docs/analytics-definitions.md`).
- Refund handling follows the documented rule from Task 13.
- Period boundaries computed in the user's timezone, then converted to UTC.
- Provide: `spent_minor`, `remaining_minor`, `percent_used`, `status` (`within`, `approaching` ≥80%, `exhausted` ≥100%, `exceeded` >100%), `days_left`, and a simple projection (spent / elapsed days × total days).
- **Rollover:** if enabled, carry unused (or overspent, decide) amount from the previous period into the effective limit: `effective_limit = amount + rollover_from_previous`. Define whether negative rollover applies; document and test.

### 3.3 API endpoints
- `POST /budgets`, `GET /budgets?month=`, `GET /budgets/{id}`, `PATCH /budgets/{id}`, `POST /budgets/{id}/archive`.
- `GET /budgets/progress?month=` → all budgets with computed progress for dashboard/analytics (one aggregate query, no N+1).
- Validation: category ownership, duplicates, currency matches the user's budget currency.
- Optional convenience: "copy last month's budgets".

### 3.4 Threshold alerts
- Evaluate budgets whenever a transaction is created/edited/voided (service hook) and via a periodic safety job later (Task 18 workers).
- Create an alert record/event **once per threshold per period** (idempotency key: `budget_id + period + threshold`) so users are not spammed.
- Messages: 80% → approaching limit; 100% → exhausted; >100% → exceeded.
- Re-arm correctly when a transaction is edited/voided and spend drops below a threshold (decide; document).
- Events are stored (or passed to the notification service interface) and rendered in Task 19.

### 3.5 Frontend (`features/budgets`)
- Budgets page: month selector, overall budget card at the top, category budget list with progress bars colored by status (within / approaching / over).
- Create/edit dialog: scope, category, amount, period (monthly/custom), rollover toggle, thresholds.
- Example from the plan: Food ₹8,000, Transportation ₹3,000, Shopping ₹5,000, Entertainment ₹2,000.
- Clicking a budget opens transactions filtered by that category and period.
- Dashboard integration: "Remaining budget" card and budget progress widget now show real data.

## 4. Acceptance Criteria
- [ ] Spent amounts match manual calculation for seeded data, including sub-categories, transfers (excluded), and voided transactions (excluded).
- [ ] Status flips at exactly 80%, 100%, and >100% boundaries (integer-minor-unit comparisons, no floats).
- [ ] Each threshold alert fires once per period.
- [ ] Rollover calculated per documented rule.
- [ ] Budget periods respect the user's timezone at month edges.
- [ ] Users cannot see or modify other users' budgets (404).

## 5. Tests
- Pytest: spend calculation, thresholds (79.99%/80%/100%/100.01%), rollover, idempotent alerts, custom periods, timezone boundaries, isolation.
- Playwright: create category budget, add expenses, watch the progress bar and status change; dashboard remaining-budget card updates.

## 6. Deliverables
- Budgets module (backend + frontend), alert event generation, tests, updated dashboard widgets.

## 7. Notes and Pitfalls
- Use integer comparison for percentages: `spent * 100 >= limit * threshold`.
- Archived categories can still have historical budget data — keep them visible in past periods.
