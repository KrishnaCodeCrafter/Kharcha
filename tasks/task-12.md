# Task 12 — Transaction Management UI

**Phase:** 2 — Financial Core
**Plan reference:** Module 3, Section 5 (routes `transactions`, `transactions/:id`), Section 9 step 9
**Depends on:** Tasks 9, 10, 11
**Estimated effort:** 3 days

---

## 1. Goal

Build the transaction list, filters, detail view, and the fast "Add Transaction" experience so common actions need minimal clicks — all backed by the tested ledger API.

## 2. Scope

**In scope**
- Transactions list page with filters, search, sorting, pagination/infinite scroll.
- Add/Edit transaction dialog/form (expense, income, transfer).
- Transaction detail page.
- Void/restore, bulk actions.
- Shareable URL-driven filters (needed later for analytics drill-down).

**Out of scope**
- Attachments upload UI (Task 20), import UI (Task 21).

## 3. Detailed Steps

### 3.1 Transactions list (`/app/transactions`)
- Table on desktop, card list on mobile.
- Columns: date, merchant/payee, category (chip), account, amount (colored by type; transfers neutral), tags, status.
- Group by day with a daily subtotal (optional); transfers displayed as "Account A → Account B".
- Summary strip for the current filter: income, expenses, net (from API totals — **not recalculated in the browser**).
- Pagination or virtual scroll; remembers scroll position when returning from the detail page.
- Empty and "no results" states.

### 3.2 Filters
- Controls: date range presets + custom range, type, account(s), category (with sub-categories), tags, amount range, text search (debounced).
- **Filters live in URL query params** (e.g., `?from=2026-11-01&to=2026-11-30&category=<id>&tag=<id>`) so that links and analytics drill-down (Task 17) can open the page pre-filtered.
- "Clear all" and active-filter chips.
- Saved/default filter: last-used (optional).

### 3.3 Add/Edit transaction form
- Opened from the prominent global **Add Transaction** button, keyboard shortcut (e.g., `N`), and from the list.
- Segmented control: Expense | Income | Transfer.
- Fields by type:
  - Expense/Income: amount, date/time (default now, user timezone), account, category/sub-category, merchant (autocomplete from previous merchants), notes, tags.
  - Transfer: amount, from account, to account, date, notes (no category).
- UX details: amount field focused first, numeric keyboard on mobile, defaults to last-used account, "Save & add another".
- **Amount input:** parse as a decimal string → send as minor units/decimal string; never use JS floating-point arithmetic for money (use a small decimal utility or integer parsing on the string).
- Validation messages mirror backend rules (same-account transfer, currency mismatch, archived account).
- Show resulting balance preview **only if provided by the API** (do not compute locally).

### 3.4 Detail page (`/app/transactions/:id`)
- All fields, linked entries (for transfers show both legs), created/updated timestamps, status.
- Actions: edit, void/restore, duplicate (prefill new form).
- Placeholder section for attachments (Task 20) and audit history (Task 23).

### 3.5 Bulk actions
- Multi-select rows → bulk categorize, add/remove tags, void. Show per-item success/failure report from the API.

### 3.6 Frontend state and API
- Typed `TransactionsApi` service and a store (signals/NgRx) with optimistic UI only where safe; after create/edit/void, refetch affected lists and account balances so numbers always come from the backend.
- Handle 409 (stale edit) by prompting the user to reload.
- Reuse `CategorySelect`, `TagInput`, and the currency pipe from earlier tasks.

### 3.7 Accessibility and responsiveness
- Form fields labelled, keyboard navigable, focus management in dialogs.
- Usable at 375px width; touch-friendly targets.

## 4. Acceptance Criteria
- [ ] User can add an expense, income, and transfer in a few clicks and see them in the list immediately.
- [ ] Account balances (accounts page) update correctly after each action.
- [ ] Filters combine correctly and are reflected in the URL; opening a copied URL reproduces the same results.
- [ ] Edit and void flows work and totals/balances update.
- [ ] Transfers are not shown as income/expense in the summary strip.
- [ ] Money never passes through JS floating-point arithmetic.
- [ ] Works on mobile and desktop.

## 5. Tests (Playwright)
Cover the plan's E2E flow steps 3–7:
1. Create a bank account.
2. Add an expense.
3. Add income.
4. Transfer between two accounts.
5. Verify account balances.
Plus: filter by category/date via URL, edit amount and verify balance change, void and verify removal from totals, bulk categorize, keyboard shortcut to open the form.

## 6. Deliverables
- Transactions feature module, form components, filters, store/API services, Playwright specs.

## 7. Notes and Pitfalls
- Keep the form fast: avoid loading all merchants/categories on every keystroke.
- Always display amounts using the account/transaction currency, not blindly the user's default currency.
