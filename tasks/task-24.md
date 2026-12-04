# Task 24 — Security Testing, End-to-End Tests and Performance/Responsiveness Pass

**Phase:** 6 — Security, Testing and Deployment
**Plan reference:** Section 7 (Testing Strategy), Section 6 Phase 6, Section 10 (Definition of Done)
**Depends on:** Tasks 1–23
**Estimated effort:** 4–5 days

---

## 1. Goal

Verify the whole system: complete the plan's essential security tests, the full Playwright end-to-end flow, backend regression coverage, mobile responsiveness, and performance — then fix what is found.

## 2. Scope

**In scope**
- Security test suite and review.
- Full E2E flow in Playwright.
- Backend test coverage audit.
- Performance and mobile responsiveness optimization.

## 3. Detailed Steps

### 3.1 Essential security tests (from the plan)
Automate each as a named test:
- [ ] User A cannot access User B's transactions (GET/PATCH/DELETE/list/search/export).
- [ ] User A cannot download User B's receipts.
- [ ] Expired refresh tokens cannot create new sessions.
- [ ] Replayed refresh tokens are rejected (and the family revoked).
- [ ] Unauthorized requests cannot modify account records.
- [ ] Invalid uploads are rejected.
- [ ] Sensitive credentials never appear in logs.

### 3.2 Extended isolation sweep
- Programmatically enumerate every route from the OpenAPI schema; for each route with an ID path parameter or user-owned data, run the cross-tenant harness (Task 6) — a test fails if a new route isn't covered or classified as public.
- Verify every user-owned table has `user_id`, an index on it, and (if adopted) an RLS policy — via a schema-inspection test.
- IDOR checks on nested references (transaction → account/category/tag, budget → category, import row → transaction, export job, notification).
- Mass-assignment tests: payloads with `user_id`, `status`, `is_email_verified`, balance fields are ignored/rejected.

### 3.3 Web security review
- Authentication: brute-force/lockout, rate limits, password policy, reset-token misuse, session fixation, logout invalidation.
- CSRF on cookie-authenticated endpoints; CORS strictness; cookie flags (`HttpOnly`, `Secure`, `SameSite`).
- Security headers via Nginx/FastAPI: HSTS, CSP, `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, frame protection.
- XSS: ensure Angular templates never use `innerHTML` with user content; test merchant/notes/category names containing `<script>`.
- SQL injection: confirm no raw string-built SQL; test search/filter inputs.
- SSRF/file issues: uploads and imports (path traversal, zip bombs, oversized CSVs).
- Dependency scanning: `pip-audit`/`safety`, `npm audit`, container image scan (Trivy); secrets scanning (gitleaks) in CI.
- Static analysis: `bandit` for Python, ESLint security rules.
- Optionally run OWASP ZAP baseline scan against a staging deployment.

### 3.4 Playwright end-to-end suite (plan's 11 flows)
1. Register a new user.
2. Verify email and log in.
3. Create a bank account.
4. Add an expense.
5. Add income.
6. Transfer money between accounts.
7. Verify account balances.
8. Create a budget.
9. Verify analytics.
10. Export transactions.
11. Log out and revoke a session.
- Add extras: recurring payment confirmation, receipt upload, CSV import with duplicate detection, notification bell flow, account deletion request.
- Test data: use API helpers for setup, unique users per test, parallel-safe; run on Chromium + Firefox + WebKit, desktop and mobile viewports; capture traces/screenshots on failure; run in CI.

### 3.5 Backend coverage audit
- Review coverage report; required modules: ledger, money, budgets, recurrence, auth/token rotation, importer, exports, analytics reconciliation ≥ 90% (ledger/money ≥ 95%).
- Add regression tests for every bug found in this task.
- Run the balance-integrity command against a large synthetic dataset after random operations.

### 3.6 Performance
- Load-test critical endpoints (k6 or Locust): login, transaction list with filters, dashboard, analytics summary/trends, create transaction, import confirm. Define targets (e.g., p95 < 500 ms for reads with 100k transactions).
- Fix N+1 queries (log query counts in tests), add missing indexes, review slow queries (`pg_stat_statements`).
- Frontend: bundle size budget, lazy-loaded routes, `OnPush`/signals, virtual scrolling for long lists, image optimization; Lighthouse score targets (Performance/Accessibility ≥ 90).

### 3.7 Mobile responsiveness and accessibility
- Manual and automated checks at 360/375/768/1024/1440 widths; verify navigation, forms, tables (card layout), charts, dialogs.
- Accessibility: axe checks in Playwright, keyboard navigation, focus traps, contrast, ARIA labels on charts and icon buttons.

### 3.8 Definition-of-Done verification
Walk through each item in plan Section 10 and record evidence (test name or manual check) in `docs/release-checklist.md`.

## 4. Acceptance Criteria
- [ ] All seven plan security tests exist and pass in CI.
- [ ] Route-coverage test confirms every non-public route has cross-tenant tests.
- [ ] No critical/high findings remain from dependency, static, and (optional) ZAP scans.
- [ ] All 11 plan E2E flows pass on desktop and mobile viewports across browsers.
- [ ] Coverage thresholds met; CI enforces them.
- [ ] Performance targets met on the large dataset.
- [ ] `docs/release-checklist.md` has evidence for every Definition-of-Done item.

## 5. Deliverables
- Security and E2E test suites, CI pipeline updates, scan reports, performance report, fixes, release checklist.

## 6. Notes and Pitfalls
- Treat every failed security test as a release blocker.
- E2E tests should be deterministic: control time (clock mocking), seed data via API, avoid sleeps.
