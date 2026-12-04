# Task 22 — Excel and PDF Exports, Full Data Export

**Phase:** 5 — Advanced Functionality (Version 3 feature)
**Plan reference:** Module 9 (Export), Section 8 (Version 3: Excel/PDF exports, full data export)
**Depends on:** Tasks 14, 18
**Estimated effort:** 2–3 days

---

## 1. Goal

Extend the CSV export from Task 14 with Excel and PDF formats, support large exports through background jobs, and provide a complete personal-data export.

## 2. Scope

**In scope**
- Excel (`.xlsx`) and PDF export of transactions.
- Shared export column definitions and filters.
- Asynchronous export jobs for large datasets (Celery) with download links.
- Scheduled exports (plan mentions scheduled exports as a worker use case).
- Full account data export (all modules) as a ZIP.

## 3. Detailed Steps

### 3.1 Refactor export architecture
- Create an `ExportService` with pluggable writers: `CsvWriter`, `XlsxWriter`, `PdfWriter` — all consume the **same row iterator and column definitions** from Task 14 so formats never disagree.
- Export scopes remain: complete history, selected transactions, custom date range, account-specific, and "current filters".
- Decide the threshold: small exports (< N rows) synchronous; larger ones become **export jobs**.

### 3.2 Excel export
- Library: `openpyxl` (write-only mode for memory) or `XlsxWriter`.
- Sheets: `Transactions`, `Summary` (totals by category/month — computed by backend using analytics definitions), optional `Accounts`.
- Amounts written as **numeric cells with number format** (derived from `Decimal`, not float arithmetic where avoidable) so users can sum them; dates as real Excel dates in the user's timezone.
- Formatting: frozen header row, column widths, autofilter, currency format per currency exponent.
- **Formula-injection protection** for text cells (same rule as CSV): strings starting with `=`, `+`, `-`, `@` are written as plain strings/escaped.

### 3.3 PDF export
- Library: `reportlab` or `WeasyPrint` (HTML → PDF).
- Report layout: title, user name/period/filters applied, summary block (income, expenses, net — transfers excluded), transactions table paginated with repeating headers, page numbers, generation timestamp.
- Handle long text wrapping, RTL/Unicode fonts (embed a Unicode font for ₹ and other symbols), and a sensible row cap (e.g., prompt to narrow the range beyond N rows).
- Escape all user-controlled text.

### 3.4 Export jobs
- Table `export_jobs`: id, user_id, format, filters (JSONB), status (`queued`, `running`, `completed`, `failed`, `expired`), file reference (private storage), row_count, created/completed/expires_at.
- Endpoints: `POST /exports` (create), `GET /exports/{id}` (status), `GET /exports/{id}/download` (ownership check + short-lived signed URL), `GET /exports` (history).
- Files expire and are purged after a retention period (e.g., 24–72 h); cleanup job.
- Notify the user (Task 19) when the export is ready.
- Rate-limit and cap concurrent export jobs per user; emit audit event for each export (Task 23).

### 3.5 Scheduled exports (optional but listed in the plan)
- `export_schedules`: frequency (weekly/monthly), format, filters, delivery (in-app download link; email link optional).
- Celery beat creates jobs; same permission/audit rules apply.

### 3.6 Full data export
- `POST /users/me/export` produces a ZIP containing JSON/CSV for: profile & preferences, accounts, categories, tags, transactions & entries, budgets, recurring rules, notifications, import history, attachment metadata (and attachment files optionally), audit history summary.
- Each module implements the `UserDataProvider` interface defined in Task 6.
- Require recent password confirmation; send a security notification; link expires quickly.
- Include a README/schema description inside the ZIP.

### 3.7 Frontend
- Export dialog from the transactions page, analytics page, and Settings → Import/Export: choose format (CSV/Excel/PDF), scope, and date range.
- Show job progress and history list with download buttons and expiry notes.
- Full data export button under Settings → Account with confirmation.

## 4. Acceptance Criteria
- [ ] The same filter produces identical rows/totals in CSV, Excel, and PDF.
- [ ] Excel amounts are numeric and sum correctly; dates are real dates.
- [ ] PDF renders ₹ and non-ASCII characters correctly and paginates properly.
- [ ] Large exports run as background jobs and can be downloaded after completion; expired files are gone.
- [ ] Malicious cell values cannot execute formulas in Excel/CSV.
- [ ] Users can only download their own export files.
- [ ] Full data export contains all of the user's data and nothing from other users.

## 5. Tests
- Pytest: writer parity tests (read back XLSX/PDF text and compare to CSV), job lifecycle, expiry cleanup, injection cases, isolation, full export completeness (each provider contributes).
- Playwright: export Excel and PDF from the UI; verify download occurs and job history updates.

## 6. Deliverables
- Export service with three writers, export jobs/schedules, full data export, UI, tests.

## 7. Notes and Pitfalls
- Format parity is the main risk — drive all three writers from one data pipeline.
- Large PDF generation is memory-heavy; always cap rows or paginate in chunks.
