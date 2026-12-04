# Task 20 — Receipts and Attachments

**Phase:** 5 — Advanced Functionality (Version 3 feature)
**Plan reference:** Module 8 (Receipts and Attachments), Section 2 (S3-compatible private storage)
**Depends on:** Tasks 10, 12
**Estimated effort:** 2–3 days

---

## 1. Goal

Allow users to attach receipts, invoices, and statements to transactions with secure, private storage and strict per-user authorization.

## 2. Scope

**In scope**
- S3-compatible private storage integration (MinIO locally).
- Upload, list, download (signed URL), delete.
- Validation, size limits, malware scanning hook.
- Transaction UI integration.

**Out of scope**
- OCR/auto-extraction of receipt data (future enhancement).

## 3. Detailed Steps

### 3.1 Infrastructure
- Add **MinIO** to Docker Compose for local S3-compatible storage; production uses any S3-compatible provider.
- Private bucket only (no public ACLs, "block public access" on); credentials via env variables.
- Storage abstraction `FileStorage` (`put`, `get_signed_url`, `delete`) with S3 and in-memory/local implementations for tests.

### 3.2 Data model: `attachments`
| Column | Notes |
|---|---|
| id (UUID), user_id | |
| transaction_id | FK; nullable until attached (optional upload-first flow) |
| object_key | randomized (e.g., `users/{user_id}/{uuid4}`); **never derived from the original filename** |
| original_filename | stored as metadata only, sanitized |
| content_type, detected_mime | |
| size_bytes, sha256 | |
| scan_status | `pending`, `clean`, `infected`, `failed` |
| created_at, deleted_at | |
- Index `(user_id, transaction_id)`.

### 3.3 Upload pipeline
1. `POST /transactions/{id}/attachments` (multipart) — verify the transaction belongs to the current user.
2. Enforce **maximum upload size** (e.g., 10 MB) at the proxy and application level (stream with a hard cap; reject early).
3. **MIME-type validation:** allow-list (`image/jpeg`, `image/png`, `image/webp`, `application/pdf`; optionally CSV for statements). Detect the real type from file content (magic bytes, e.g., `python-magic`/`filetype`) — do not trust the client's `Content-Type` or extension. Reject mismatches, polyglots, and SVG/HTML uploads.
4. Limit attachments per transaction and per-user storage quota.
5. Generate a random object key; store the object privately; compute SHA-256.
6. **Malware scanning where appropriate:** enqueue a Celery task to scan with ClamAV (Docker service); mark `scan_status`; hide/quarantine infected files and notify the user. Files are downloadable only when `clean` (or `pending` per documented policy).
7. Strip image metadata (EXIF/GPS) optionally for privacy.

### 3.4 Download and delete
- `GET /attachments/{id}/download` → verifies ownership (user from token, not input) → returns a **short-lived signed URL** (e.g., 60–300 seconds) or streams through the API with proper headers.
- Response headers when streaming: `Content-Disposition: attachment`, `X-Content-Type-Options: nosniff`, correct `Content-Type`.
- `DELETE /attachments/{id}` → soft-delete metadata and remove the object (immediately or via cleanup job).
- Voiding a transaction keeps attachments; hard-deleting data (account deletion, Task 23) removes objects too.
- Orphan cleanup job for uploads never linked or failed.

### 3.5 Frontend
- On the transaction form/detail page: drag-and-drop/camera capture upload (mobile friendly), progress bar, thumbnail preview for images, PDF icon + name, remove button.
- Client-side pre-checks (type, size) for UX only — server is authoritative.
- Download opens the signed URL; handle expiry by requesting a new one.
- Show scan status badges (Scanning…, Blocked).

### 3.6 Security checklist
- [ ] User A cannot download or delete User B's attachments (404).
- [ ] Guessing object keys or signed URLs of other users is impossible (random keys; URLs short-lived; bucket not public).
- [ ] No directory traversal or filename injection (sanitize, never use filename in path).
- [ ] Logs never include signed URLs.
- [ ] Upload endpoint rate-limited.

## 4. Acceptance Criteria
- [ ] Valid images/PDFs upload, preview, and download.
- [ ] Wrong type, spoofed extension, oversize, and EXE/HTML/SVG files are rejected with clear errors.
- [ ] Signed URLs expire; expired URL fails.
- [ ] Infected test file (EICAR) is quarantined and not downloadable.
- [ ] Cross-user access attempts fail.

## 5. Tests
- Pytest: validation matrix (type spoofing, size, empty files), authorization/isolation, signed URL generation, scan status transitions, cleanup job, storage abstraction with fake backend.
- Playwright: attach a receipt to a transaction, view it, delete it.

## 6. Deliverables
- Storage service, attachments module (backend + UI), ClamAV/MinIO Compose services, tests, security notes.

## 7. Notes and Pitfalls
- Serve user files from a separate origin/domain or with `attachment` disposition to prevent stored-XSS.
- Don't store files in PostgreSQL; store metadata only.
