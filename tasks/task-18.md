# Task 18 — Recurring Transactions and Background Workers

**Phase:** 5 — Advanced Functionality
**Plan reference:** Module 5 (Recurring transactions), Section 2 (Celery + Redis), Section 9 step 12
**Depends on:** Tasks 10, 11, 15
**Estimated effort:** 3–4 days

---

## 1. Goal

Support recurring income/expenses/transfers with two modes — automatic generation and reminder-with-one-click-confirmation — using Celery workers and strict idempotency so duplicates can never be created.

## 2. Scope

**In scope**
- Celery + Redis worker infrastructure and beat scheduler.
- `recurring_rules` model, schedule calculation, generation service.
- Upcoming-payments API, confirm/skip actions.
- Recurring management UI and dashboard widget.

**Out of scope**
- Notification UI (Task 19) — this task emits events.

## 3. Detailed Steps

### 3.1 Worker infrastructure
- Add Celery app (`app/worker.py`), Redis broker/result backend, `celery beat` scheduler; add `worker` and `beat` services to Docker Compose.
- Tasks must be **idempotent and retry-safe** (`acks_late`, bounded retries with backoff, dead-letter logging).
- Worker context sets the user explicitly for tenant isolation / RLS (`SET LOCAL app.current_user_id`) — background code has no request context.
- Structured logging for every job run (rule id, user id, outcome; no sensitive data).

### 3.2 Data model: `recurring_rules`
| Column | Notes |
|---|---|
| id, user_id | |
| template fields | type (expense/income/transfer), amount_minor, currency, account_id/to_account_id, category_id, merchant, notes, tags |
| frequency | `daily`, `weekly`, `monthly`, `yearly`, `custom` |
| interval_n, interval_unit | for custom intervals (e.g., every 2 weeks) |
| by_weekday / day_of_month | for weekly/monthly anchors |
| start_date, end_date (nullable), max_occurrences (nullable) | |
| next_due_at | next occurrence (UTC, computed from user timezone) |
| mode | `auto_create` or `remind_confirm` |
| status | `active`, `paused`, `ended` |
| last_generated_at | |
- Examples to support: monthly rent, internet subscription, salary credit, insurance premium, streaming subscription.

### 3.3 Schedule calculation (`recurrence.py`, pure and heavily tested)
- Compute occurrences in the **user's timezone**, store UTC.
- Edge cases: month-end (rule on the 31st → last day of shorter months), leap day (Feb 29 yearly), DST transitions, rule edits mid-series, end conditions.
- Provide `occurrences_between(rule, start, end)` for catch-up and for upcoming lists.

### 3.4 Idempotent generation
- Each generated transaction carries `recurring_rule_id` + `recurring_occurrence_key` (e.g., the occurrence date/ISO timestamp).
- **Unique constraint** on `(recurring_rule_id, recurring_occurrence_key)` (plan rule 5) — duplicates are impossible even if the job runs twice or concurrently.
- Generation uses `INSERT ... ON CONFLICT DO NOTHING` semantics inside the ledger service's DB transaction (reuse Task 10 service; do not write entries directly).
- Row lock the rule (`FOR UPDATE SKIP LOCKED`) so parallel workers don't process the same rule.
- Catch-up: if workers were down, generate missed occurrences up to a safe cap, in order.

### 3.5 Modes
1. **auto_create:** Beat job (e.g., every 5–15 minutes) finds due rules → creates posted transactions → advances `next_due_at`. Failure (e.g., archived account) → mark occurrence failed, emit `scheduled_transaction_failed` event, pause or retry per policy.
2. **remind_confirm:** Create a *pending occurrence* record (or compute upcoming ones) and emit an `upcoming_payment` reminder N days before due (configurable). User can **Confirm** (one click → creates the transaction via ledger service, allowing amount/date adjustment), **Skip**, or **Snooze**.

### 3.6 API
- CRUD: `POST/GET/PATCH /recurring`, `POST /recurring/{id}/pause|resume|end`.
- `GET /recurring/upcoming?days=30` — upcoming occurrences with amounts (used by dashboard).
- `POST /recurring/occurrences/{key}/confirm|skip`.
- Editing a rule affects future occurrences only; past generated transactions remain unchanged.
- Preview endpoint: next 5 occurrences for a draft rule.

### 3.7 Frontend (`features/recurring`)
- List of rules with status, next due date, amount, frequency, mode.
- Create/edit form with a human-readable schedule summary ("Every month on the 1st") and next-occurrences preview.
- Upcoming payments section with Confirm / Skip actions; dashboard "Upcoming recurring payments" widget now live.
- Transactions generated from rules show a "recurring" badge linking to the rule.

## 4. Acceptance Criteria
- [ ] Running the generation job multiple times (or concurrently) never creates duplicate transactions.
- [ ] Monthly rule on the 31st behaves correctly in 30-day months and February; leap-day rule handled.
- [ ] Correct local-time behavior across DST changes.
- [ ] Missed occurrences are caught up after worker downtime without duplicates.
- [ ] Confirm creates exactly one transaction and is itself idempotent (double-click safe).
- [ ] Failures emit an event and don't block other rules.
- [ ] Isolation holds inside workers (no cross-user generation).

## 5. Tests
- Pytest: recurrence unit tests (table-driven), idempotency under concurrency, catch-up, confirm/skip, failure paths, tenant context in workers, endpoint isolation.
- Playwright: create monthly rule, confirm upcoming payment, verify transaction and balance.

## 6. Deliverables
- Celery infrastructure, recurring module (backend + frontend), recurrence engine with tests, Docker Compose worker/beat services.

## 7. Notes and Pitfalls
- Never compute "next occurrence" by repeatedly adding 30 days — use calendar-aware logic.
- Time-based tests should use an injectable clock rather than real time.
