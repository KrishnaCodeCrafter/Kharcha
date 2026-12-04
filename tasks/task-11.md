# Task 11 — Ledger Test Suite (Thorough Verification)

**Phase:** 2 — Financial Core
**Plan reference:** Section 7 (Testing Strategy), Section 9 step 8; closing note: *"Do not begin building the analytics page until transaction and transfer calculations are thoroughly tested."*
**Depends on:** Task 10
**Estimated effort:** 2 days

---

## 1. Goal

Prove that expense, income, and transfer calculations — and the balances derived from them — are correct under normal and adversarial conditions. This task is a **gate**: Analytics (Tasks 16–17) must not start until it passes.

## 2. Scope

**In scope**
- Unit, integration, property-based, and concurrency tests for the ledger.
- Timezone/date boundary tests.
- Currency precision tests.
- Isolation tests for transactions and related resources.

**Out of scope**
- Frontend E2E (Task 12 and Task 24).

## 3. Detailed Steps

### 3.1 Test data builders
Create factories/fixtures: users, accounts of each type, categories, tags, and a `TransactionBuilder` to create transactions concisely. Include a helper `assert_balance(account, expected_minor)` that checks both the API and the SQL-derived value.

### 3.2 Core calculation tests
- Expense, income each change balance by exactly the amount.
- Opening balance + sequence of mixed transactions → expected final balance (hand-calculated table).
- **Transfers:** A −5,000, B +5,000, total expense 0, total income 0 (the plan's own example, ₹5,000).
- Transfer to the same account rejected; transfer with category rejected.
- Credit card: purchase increases amount owed; repayment via transfer reduces it; refund restores available credit; limit calculations correct.
- Archived account cannot receive new transactions; existing balances still computed.

### 3.3 Edit and void tests
For each, assert balances **before and after**:
- Change amount (increase/decrease).
- Change account (expense moved A → B).
- Change type (expense → income).
- Edit transfer: change amount, from-account, to-account.
- Change date across month boundary.
- Void then verify exclusion from balances and totals; restore (if implemented).
- Edit/void repeated many times → `recompute_account_balance` still matches.

### 3.4 Precision tests
- Amounts like `0.1 + 0.2` scenarios using decimal strings; sum of many small amounts equals exact expected value.
- JSON float input rejected (e.g., `12.34` as number) with a clear 422.
- Currency exponent tests: INR/USD (2), JPY (0), KWD (3); rounding rules for conversions documented and tested.
- Entry currency must match account currency.
- Very large and very small amounts; zero and negative amounts rejected.

### 3.5 Date and timezone tests
- User in `Asia/Kolkata`: transaction at 23:30 IST on the last day of a month belongs to that month (UTC timestamp is the same day or next — verify month assignment uses the user's timezone).
- DST-observing timezone (e.g., `America/New_York`) across DST change; month/week boundaries.
- Filters by date range are inclusive/exclusive as documented.
- Future-date limit enforced.

### 3.6 Atomicity and concurrency
- Force a failure mid-operation (e.g., mocked exception after inserting the transaction) → no partial rows remain.
- Run concurrent create/edit/void operations on the same account (threads/async gather) → final balance equals the serial result.
- Stale update (older `updated_at`) returns 409.

### 3.7 Property-based tests (Hypothesis)
- Generate random sequences of create/edit/void/transfer operations; invariants after every sequence:
  1. Sum of balances across all accounts changes only by income − expenses (transfers net to zero).
  2. Every transfer has exactly two entries summing to zero.
  3. Derived balance equals opening + sum of posted entries.
  4. No voided transaction contributes to any total.

### 3.8 Filter/query tests
- Each filter individually and combined (date, type, account, category incl. descendants, tags any/all, amount range, merchant text).
- Pagination consistency (no duplicates/skips across pages), sorting stability.
- Filter totals exclude transfers and voided items.

### 3.9 Isolation tests
Using the harness from Task 6: user B cannot get/patch/void/list user A's transactions; cannot attach A's account, category, or tag to B's transaction; bulk endpoint ignores/rejects foreign ids.

## 4. Acceptance Criteria
- [ ] All tests above exist and pass in CI.
- [ ] Coverage on the ledger service and money utilities ≥ 95% (line and branch).
- [ ] Property-based tests run with a meaningful number of examples (e.g., ≥ 200) and a fixed regression seed file.
- [ ] No floating-point types are used anywhere in the ledger code path (verified by a lint/grep test).
- [ ] The balance-verification command reports zero discrepancies after the full suite.
- [ ] Gate recorded in README/CI: analytics work is blocked until this suite is green.

## 5. Deliverables
- `tests/ledger/*`, test factories, Hypothesis strategies, CI configuration, coverage report, short `docs/ledger-testing.md` listing invariants.

## 6. Notes and Pitfalls
- Any bug found here is cheap; the same bug found after analytics exists corrupts every chart.
- Keep the invariants list in the docs — future modules (recurring, imports) must also satisfy them.
