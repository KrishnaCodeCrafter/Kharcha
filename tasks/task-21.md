# Task 21 — CSV Statement Import

**Phase:** 5 — Advanced Functionality (Version 3 feature)
**Plan reference:** Module 9 (Import), Section 4 (`import_jobs`, `import_rows`)
**Depends on:** Tasks 10, 11, 12, 9
**Estimated effort:** 4 days

---

## 1. Goal

Build a safe, previewable statement-import workflow: upload → map → preview → validate → detect duplicates → categorize → confirm → report. Duplicates must never be imported automatically.

## 2. Scope

**In scope**
- `import_jobs`, `import_rows` tables and service.
- CSV parsing with format detection and column mapping.
- Validation, duplicate detection, categorization.
- Confirm step creating transactions through the ledger service.
- Import wizard UI and import report.

**Out of scope**
- PDF/OFX/bank-API imports (future).

## 3. Detailed Steps

### 3.1 Data model
**import_jobs:** id, user_id, target `account_id`, original filename, file reference (private storage, Task 20 abstraction) or parsed payload, `status` (`uploaded`, `mapped`, `previewed`, `confirmed`, `completed`, `failed`, `cancelled`), saved `mapping` (JSONB), `detected_format`, counts (total/valid/invalid/duplicate/imported/skipped), timestamps.
**import_rows:** id, import_job_id, user_id, row_number, raw_data (JSONB), parsed fields (date, amount_minor, currency, description/merchant, type), `category_id` (suggested/assigned), `status` (`valid`, `invalid`, `duplicate`, `skipped`, `imported`), `errors[]`, `duplicate_of_transaction_id`, `fingerprint`.

### 3.2 Workflow (maps to the plan's 9 steps)
1. **Upload CSV:** validate file type/size (reuse upload hardening from Task 20); store privately; sniff encoding (UTF-8/BOM, Windows-1252) and delimiter (`,` `;` tab).
2. **Select or detect bank format:** keep a profile registry (header signatures) for known banks (e.g., HDFC, SBI, ICICI, generic); fall back to manual mapping. Users can **save mapping profiles** per bank.
3. **Map columns:** date, description/merchant, amount (single signed column, **or** separate debit/credit columns), balance (ignored), reference. Settings: date format (`DD/MM/YYYY`, etc.), decimal and thousands separators, sign convention (debit negative/positive), header rows to skip.
4. **Preview parsed transactions:** paginated preview of first N rows with parsed values next to raw values; summary counts.
5. **Validate dates and monetary amounts:** parse amounts with `Decimal` (never float), handle currency symbols and parentheses negatives; reject unparsable dates/amounts with per-row error messages; enforce account currency; flag dates outside sane range.
6. **Detect potential duplicates:** compute a fingerprint (account + date + amount + normalized description) and compare against existing transactions in a date window (±N days, same amount) and against other rows in the same file; also optionally check the bank reference id. Mark matches `duplicate` with a link to the existing transaction. Provide confidence level (exact vs probable).
7. **Allow category assignment:** auto-suggest categories using rules (keyword → category, previous merchant → category mapping); let users edit per row or in bulk, and optionally save rules for future imports.
8. **Confirm import:** only rows with status `valid` (and user-approved "probable duplicates") are imported; **exact duplicates are skipped by default and never auto-imported**. Creation runs through the ledger service in batches inside DB transactions; the job is **idempotent** — re-confirming cannot double-import (rows get `imported` status + transaction link; unique fingerprint per job).
9. **Generate import report:** counts, list of skipped/invalid rows with reasons, downloadable CSV of errors, link to the imported transactions (filter by `import_job_id`).

### 3.3 API
- `POST /imports` (upload) → job id.
- `PUT /imports/{id}/mapping`; `GET /imports/{id}/preview?page=`; `POST /imports/{id}/validate`.
- `PATCH /imports/{id}/rows/{row_id}` (category, skip, approve-duplicate); `POST /imports/{id}/rows/bulk`.
- `POST /imports/{id}/confirm` (async via Celery for large files, with progress polling); `GET /imports/{id}/report`; `DELETE /imports/{id}` (cancel/cleanup).
- Row-count and file-size limits; rate limiting.

### 3.4 Security
- Treat CSV content as untrusted: escape on display, no formula execution, no path usage from content.
- Limit memory: stream/parse incrementally.
- Imported merchant/notes sanitized; imported data subject to the same validation as manually entered transactions.
- Isolation: jobs, rows, and mapping profiles are user-scoped.

### 3.5 Frontend wizard (`/app/settings/import-export`)
Stepper UI: Upload → Map columns → Preview & fix → Duplicates & categories → Confirm → Report. Show inline row errors, counts per status, bulk category assignment, "skip all duplicates" default, progress indicator, and a final summary with a link to the imported transactions.

## 4. Acceptance Criteria
- [ ] Sample files for at least two bank formats and one generic CSV import correctly.
- [ ] Separate debit/credit columns and signed single-column amounts both produce correct transaction types/amounts.
- [ ] Re-uploading the same statement imports **zero** new transactions (all flagged duplicates).
- [ ] Invalid rows are reported with row numbers and reasons; valid rows still importable.
- [ ] Confirm is idempotent (double-click or retry safe).
- [ ] Imported transactions update balances/analytics correctly and are tagged with the import job.
- [ ] No floats used in parsing; locale separators handled.

## 5. Tests
- Pytest: parser matrix (encodings, delimiters, date formats, decimal separators, negative formats), mapping, duplicate detection (exact, probable, in-file), idempotent confirm, large-file limits, malicious CSV cells, isolation.
- Playwright: complete wizard with a fixture file; verify report and resulting balances; re-import shows duplicates.

## 6. Deliverables
- Import module (backend + wizard UI), bank profile registry, sample fixtures, tests, user documentation.

## 7. Notes and Pitfalls
- Duplicate detection must be conservative: prefer asking the user over silently importing or silently dropping.
- Keep the importer a client of the ledger service — never write entries directly.
