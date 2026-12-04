# Task 10 — Transaction and Ledger Engine (Backend)

**Phase:** 2 — Financial Core
**Plan reference:** Module 3 (the most important module), Section 9 step 7
**Depends on:** Tasks 8, 9
**Estimated effort:** 3–4 days

---

## 1. Goal

Build the transaction and account-entry engine: expenses, income, and transfers that produce correct, consistent, auditable account movements. The backend is the single source of truth for balances.

## 2. Scope

**In scope**
- `transactions`, `account_entries`, `transaction_tags` tables.
- Create / read / edit / void operations with atomic ledger updates.
- Transfer logic (two entries, excluded from income/expense).
- Search, filter, pagination, sorting, bulk update.
- Integer minor-unit money and timezone-safe dates.

**Out of scope**
- UI (Task 12), attachments (Task 20), multi-currency conversion UI (Version 3 — but schema fields must be ready).

## 3. Detailed Steps

### 3.1 Data model
**transactions**
| Column | Notes |
|---|---|
| id (UUID), user_id | |
| type | `expense`, `income`, `transfer` |
| amount_minor | positive integer; sign comes from type/entries |
| currency | currency of the transaction |
| occurred_at | timestamptz (UTC) |
| merchant / payee | nullable text |
| category_id, subcategory handled via category tree | required for income/expense; null for transfers |
| account_id | source account (expense/income) or `from_account_id` for transfer |
| to_account_id | transfer destination (null otherwise) |
| notes | |
| status | `posted`, `voided` |
| exchange_rate, converted_amount_minor | nullable; for multi-currency later |
| import_job_id, recurring_rule_id, recurring_occurrence_key | nullable; hooks for Tasks 18/21 |
| created_at, updated_at, voided_at | |

**account_entries** (the ledger)
- id, user_id, `transaction_id` FK, `account_id` FK, `amount_minor` (signed), `currency`, `occurred_at`, `entry_role` (`primary`, `transfer_out`, `transfer_in`), `status` (mirrors transaction), created_at.
- Constraints: amount ≠ 0; entry currency must equal the account currency.
- Indexes: `(user_id, occurred_at)`, `(account_id, occurred_at)`, `(transaction_id)`.

**transaction_tags** — composite PK, both ids verified to belong to the user.

### 3.2 Posting rules
| Type | Entries produced |
|---|---|
| Expense ₹X from account A | A: −X |
| Income ₹X into account A | A: +X |
| Transfer ₹X from A to B | A: −X, B: +X (same transaction id) |
- Transfer: `account_id ≠ to_account_id`; no category; **excluded from income/expense totals**.
- Cross-currency transfer: require a stored exchange rate and converted amount for the destination entry (can be gated until Version 3; reject with a clear error until then).
- Credit card account semantics follow Task 8 (purchase = negative entry; repayment = transfer into the card).

### 3.3 Service layer (all inside ONE DB transaction)
- `create_transaction(user, payload)` → validate ownership of accounts, category, tags → insert transaction → insert entries → commit atomically.
- `update_transaction(user, id, payload)` → either (a) rewrite entries inside the same DB transaction (delete/void old entries, insert new) or (b) post reversing entries. **Choose and document one approach**; derived balances must remain correct after edit (changing amount, account, date, type, or from/to accounts).
- `void_transaction(user, id)` → set `status = voided`, mark entries voided so balances/analytics exclude them; keep the record for history. Optional `restore`.
- Optimistic concurrency: `updated_at`/version column; reject stale edits (409).
- Use `SELECT ... FOR UPDATE` on affected accounts when needed to avoid race conditions between concurrent edits.

### 3.4 Validation
- Amount > 0, within a sane max; currency matches account currency (for expenses/income).
- Category kind matches transaction type (expense ↔ expense category).
- Archived accounts/categories cannot be used for new transactions.
- Date handling: accept ISO-8601 with offset or a date + user timezone; store UTC; reject far-future dates beyond a configured limit.
- Money input via decimal string/minor units only — **reject JSON floats** at the schema level (custom Pydantic validator).

### 3.5 Query API
| Method | Path | Behavior |
|---|---|---|
| POST | `/transactions` | Create (income/expense/transfer). |
| GET | `/transactions/{id}` | Details incl. category, accounts, tags, entries. |
| PATCH | `/transactions/{id}` | Edit (with concurrency check). |
| POST | `/transactions/{id}/void` | Void. |
| GET | `/transactions` | Search + filter + sort + cursor/offset pagination. |
| POST | `/transactions/bulk` | Bulk categorize / tag / void with per-item result report. |
- **Filters:** date range (interpreted in user timezone), type, account(s), category/sub-category (include descendants), tags (any/all), merchant text, amount range, status, free-text notes search.
- **Sorting:** date, amount, created.
- Return totals for the filtered set (income, expense, net — transfers excluded).
- Indexes to support filters; add trigram index (pg_trgm) for merchant/notes search if needed.

### 3.6 Balance integrity tooling
- `recompute_account_balance(account_id)` utility and a CLI/management command that verifies derived balances against entries — used in tests and as an operational check.
- DB-level safeguard: a constraint or deferred trigger ensuring each transfer has exactly two entries summing to zero (same currency) — recommended.

## 4. Acceptance Criteria
- [ ] Expense decreases, income increases the account balance by exactly the amount.
- [ ] Transfer moves money between accounts; net total across both accounts unchanged; transfer does not appear as income or expense.
- [ ] Editing amount/account/date/type updates balances correctly with no stale entries.
- [ ] Voiding removes the effect from balances and totals but keeps the record.
- [ ] Partial failure (e.g., invalid second account) leaves no transaction or entry (atomicity).
- [ ] Floats are rejected; stored values are integer minor units.
- [ ] Concurrent edits cannot corrupt balances.
- [ ] A user cannot reference another user's account/category/tag (404/422).

## 5. Deliverables
- Migrations, models, repository, ledger service, router, schemas, balance-verification utility, documentation of edit/void strategy.

## 6. Notes and Pitfalls
- Never update an account balance field directly — only entries change balances.
- Date-boundary bugs (transactions near midnight) are common: always test with non-UTC timezones.
- Keep the ledger service free of HTTP concerns so recurring jobs and imports (Tasks 18, 21) can reuse it.
