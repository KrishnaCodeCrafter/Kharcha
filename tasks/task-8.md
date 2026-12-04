# Task 8 — Financial Accounts Module

**Phase:** 2 — Financial Core
**Plan reference:** Module 2, Section 9 step 5
**Depends on:** Tasks 3, 6, 7
**Estimated effort:** 2 days

---

## 1. Goal

Let users create and manage financial accounts (cash, bank, credit card, wallet) with **balances derived from ledger entries**, never stored as an independently editable field.

## 2. Scope

**In scope**
- `accounts` table, models, repository (user-scoped), service, router.
- Balance derivation logic (opening balance + posted entries).
- Credit-card semantics.
- Frontend accounts page.

**Out of scope**
- Creating transactions/entries (Task 10) — balances will be tested using test-inserted entries until then.

## 3. Detailed Steps

### 3.1 Data model: `accounts`
| Column | Notes |
|---|---|
| id (UUID), user_id | scoped to owner |
| name | required, unique per user among non-archived accounts |
| type | `cash`, `savings`, `current`, `credit_card`, `digital_wallet`, `other` |
| currency | ISO 4217; fixed after creation if entries exist |
| opening_balance_minor | integer minor units (signed) |
| credit_limit_minor | nullable; only valid for `credit_card` |
| institution_name | nullable |
| status | `active`, `archived` (closed) |
| created_at, updated_at | |
- Check constraints: currency length; `credit_limit_minor` only for credit cards and ≥ 0.
- Indexes: `(user_id)`, `(user_id, status)`.

### 3.2 Balance semantics (document in code and docs)
- **Current balance = opening_balance_minor + SUM(account_entries.amount_minor WHERE status = posted AND account_id = X)**.
- Entries are signed: credits positive, debits negative (decided in Task 3).
- **Cash/bank/wallet:** balance can be negative only if allowed (overdraft) — decide whether to warn or block.
- **Credit card:** define clearly. Recommended: balance is stored as a signed value where **negative = amount owed**. Provide computed fields:
  - `amount_owed = max(-balance, 0)`
  - `available_credit = credit_limit + balance` (balance negative reduces availability)
  - Purchase → entry negative; repayment (transfer from bank) → entry positive on the card; refund → positive.
- Add a unit-tested pure function `compute_balance(opening, entries)` and a SQL aggregate query used by the repository; both must agree.

### 3.3 API endpoints
| Method | Path | Behavior |
|---|---|---|
| POST | `/accounts` | Create account (validate type-specific rules). |
| GET | `/accounts` | List with computed balances; filter by status/type. |
| GET | `/accounts/{id}` | Details + balance. |
| PATCH | `/accounts/{id}` | Edit name, institution, credit limit; **disallow changing currency/opening balance once entries exist** (or require an explicit adjustment entry). |
| POST | `/accounts/{id}/archive` | Archive; block if non-zero balance unless confirmed (decide policy). |
| GET | `/accounts/summary` | Totals per type and net worth (assets − liabilities) in user currency. |

- Balances are computed in the backend; the response includes `balance_minor`, `currency`, and display-ready fields. **Frontend must never recompute balances.**
- Efficient list query: single aggregate join/subquery rather than N+1.

### 3.4 Opening balance changes
Because opening balance affects derived balances, restrict editing: either lock after first entry or allow editing with an audit log event. Document the decision.

### 3.5 Frontend (`features/accounts`)
- Accounts list: cards or table grouped by type with balance, currency, and status; credit cards show owed amount and available credit.
- Create/edit dialog with type-aware fields (credit limit appears only for credit cards).
- Archive action with confirmation.
- Empty state guiding the user to create their first account (also part of onboarding).
- Currency formatting via the shared pipe (minor units → string).

### 3.6 Onboarding hook
After the first login, if the user has no accounts, prompt them to create one (e.g., "Cash" quick-create).

## 4. Acceptance Criteria
- [ ] Users can create each account type; invalid combinations (credit limit on cash) are rejected.
- [ ] Balance equals opening balance + posted entries (verified with test entries, excluding voided ones).
- [ ] Credit-card owed/available credit values are correct for purchase, repayment, refund scenarios.
- [ ] No endpoint allows directly setting `current_balance`.
- [ ] User B cannot view, edit, or archive User A's accounts (404).
- [ ] Account list uses a constant number of queries regardless of account count.

## 5. Tests
- Pytest: CRUD, validation, balance computation (unit + DB aggregate), credit-card scenarios, archive rules, isolation harness registration, no float usage.
- Playwright: create bank account and see opening balance; create credit card and see available credit.

## 6. Deliverables
- Accounts module (backend + frontend), migration, balance utilities, tests, documentation of credit-card semantics.

## 7. Notes and Pitfalls
- Do not add a `balance` column to `accounts`; any cached balance must be a derived, rebuildable value.
- Currency is part of the account identity — mixing currencies in one account is not allowed.
