# Task 17 — Analytics Frontend (`/app/analytics`)

**Phase:** 4 — Analytics
**Plan reference:** Module 7, Section 6 Phase 4
**Depends on:** Task 16
**Estimated effort:** 3–4 days

---

## 1. Goal

Deliver a comprehensive, interactive analytics experience with global filters, KPI cards, charts, and drill-down navigation to filtered transaction lists.

## 2. Scope

**In scope**
- Analytics page with sections A–F and global filters (G).
- Chart components, comparisons, tooltips, legends.
- Drill-down links to `/app/transactions` with pre-applied filters.
- Responsive layout, loading/empty/error states.

**Out of scope**
- New backend metrics (all come from Task 16).

## 3. Detailed Steps

### 3.1 Page structure
- Sticky **filter bar** at the top; sections below (tabs or scrollable cards): Summary, Trends, Categories, Merchants, Accounts, Budgets.
- Route: `/app/analytics` with filters mirrored in the URL query string (shareable/bookmarkable, back/forward works).
- Filter state held in one store; each section fetches independently so a slow/failed section does not block others.

### 3.2 Global filters (G)
- Period presets: This month, Last 30 days, Last 3 months, This year, Previous year, Custom range (date picker with validation).
- Multi-select: Account, Category (hierarchical), Tag.
- "Reset" button and active filter chips; show the resolved date range text (in user timezone) next to the preset.

### 3.3 A. Summary KPI cards
Total expenses, total income, net cash flow, savings rate, average daily spending, average monthly spending, transaction count — each with comparison vs the previous equivalent period (▲/▼ with percent and color semantics: higher expenses = unfavorable, higher income = favorable). Handle "no previous data".

### 3.4 B. Spending trends
- Interactive line/bar chart; toggle group by Day / Week / Month; toggle metric Expenses / Income / Net cash flow.
- Tooltips show formatted currency; zoom/brush for long ranges (optional).
- Clicking a data point navigates to transactions for that bucket's date range with the active filters.

### 3.5 C. Category breakdown
- Donut chart + horizontal bar chart side by side (stack on mobile).
- Table listing category, amount, % of total, transaction count, budget utilization (progress bar).
- Expand a category to show sub-categories (calls `parent_id` drill-down).
- **Clicking a segment/bar/row opens `/app/transactions` with the category and current period/filters applied.**

### 3.6 D. Merchant analysis
- Top merchants by spend (bar), most frequent merchants (list), average amount; selecting a merchant shows a spending-over-time chart. Click-through to transactions filtered by merchant text.

### 3.7 E. Account breakdown
- Distribution chart across bank, cash, credit cards, wallets; credit cards displayed as liabilities in a distinct style; per-account inflow/outflow table.

### 3.8 F. Budget performance
- Budgeted vs actual bars per category; badges: Within budget, Approaching limit, Over budget; link to Budgets page.

### 3.9 Chart infrastructure
- Reuse wrapper components from Task 13; ensure accessible fallbacks (data table toggle, aria-labels, color-blind-safe palette and non-color cues like icons/labels).
- Consistent number formatting from minor units via the shared pipe; no money math in the browser.
- Theme (light/dark) aware; resize handling.
- Lazy-load the chart library bundle with the analytics route.

### 3.10 Export from analytics (optional)
- "Export this view" linking to CSV export with the current filters (Task 14).

## 4. Acceptance Criteria
- [ ] Changing any filter updates all sections and the URL; loading that URL restores the same view.
- [ ] Values shown equal the backend responses (spot-check against Task 16 fixtures); totals reconcile across sections visually.
- [ ] Clicking category segments, trend points, and merchants opens the transactions page with correct filters, and the resulting transaction count/total matches the clicked figure.
- [ ] Previous-period comparison indicators render correctly (including zero/none).
- [ ] Usable on mobile; charts readable and scrollable.
- [ ] Empty state for users without data; per-section error handling.

## 5. Tests (Playwright)
- Seed data via API; verify KPI values and chart presence.
- Change preset and custom range; verify URL and values.
- Drill-down: click category → transactions page filtered; count matches.
- Plan E2E step 9: "Verify analytics".
- Mobile viewport smoke test.

## 6. Deliverables
- Analytics feature module, chart components, filter bar, drill-down navigation, Playwright specs.

## 7. Notes and Pitfalls
- Debounce filter changes to avoid request storms; cancel in-flight requests when filters change.
- Make sure drill-down passes the *same* resolved period the chart used, not a re-computed one that may differ at timezone edges.

**Milestone check (end of Phase 4):** a comprehensive analytics experience.
