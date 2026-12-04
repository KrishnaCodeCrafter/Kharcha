# Task 23 — Audit Logs and Production Readiness

**Phase:** 6 — Security, Testing and Deployment
**Plan reference:** Module 11, Section 6 Phase 6
**Depends on:** Most previous tasks (hooks placed in Tasks 4–6, 14, 22)
**Estimated effort:** 3–4 days

---

## 1. Goal

Record important events in an audit trail and put the operational foundations in place: centralized error handling, rate limiting, backups, migrations strategy, structured logs, health checks, monitoring, and account deletion.

## 2. Scope

**In scope**
- `audit_logs` table, service, and viewer.
- Centralized error handling and API rate limiting.
- Logging, health checks, monitoring/alerting.
- Automated backups and restore procedure.
- Account deletion job and migration strategy.

## 3. Detailed Steps

### 3.1 Audit logging
**Table `audit_logs`:** id, user_id (nullable for pre-auth events), `event_type`, `entity_type`, `entity_id`, `action`, `before` / `after` (JSONB, **redacted**), `ip_address`, `user_agent`, `request_id`, `created_at`.
- Append-only: no update/delete for the application DB role (enforce with grants/trigger); consider hash-chaining for tamper evidence (optional).
- Events to record (from the plan): account creation, transaction creation/modification/deletion (void), budget changes, password changes, login and logout events, data exports, account deletion — plus failed logins, session revocations, token reuse detection, and import confirmations.
- Implementation: an `AuditService.record(...)` called from the service layer (or via domain events) inside the same DB transaction as the change so the audit entry and the action succeed or fail together.
- **Redaction:** never store passwords, tokens, hashes, full signed URLs, or other secrets; mask sensitive fields.
- User-facing "Activity history" page (Settings → Security) listing the user's own events; retention policy documented.

### 3.2 Centralized error handling
- Global exception handlers: consistent JSON error shape (`code`, `message`, `details`, `request_id`); validation errors (422) formatted; unexpected errors return a generic 500 without stack traces.
- Request-ID middleware; propagate to logs, audit entries, and responses.
- Map domain exceptions (not found, conflict, forbidden, rule violations) to HTTP statuses in one place.
- Frontend: global error interceptor/toast showing user-friendly messages and the request ID for support.

### 3.3 API rate limiting
- Global per-IP and per-user limits, stricter limits for auth, export, upload, and import endpoints (Redis-backed sliding window/token bucket).
- Standard `429` with `Retry-After`; log abuse patterns.
- Behind proxies: trust `X-Forwarded-For` only from the configured proxy (Nginx).

### 3.4 Structured logging and monitoring
- JSON logs with timestamp, level, request_id, user_id (hashed or internal id only), route, status, duration. **Never log request bodies containing credentials, tokens, or financial notes.**
- Add a log-scrubbing filter and a test asserting secrets don't appear.
- Metrics (Prometheus/OpenTelemetry): request latency, error rates, DB pool usage, Celery queue length/failures, job durations.
- Error monitoring (e.g., Sentry) for backend and Angular, with PII scrubbing.
- Alerts: high 5xx rate, failing health check, queue backlog, backup failure, disk usage, certificate expiry.

### 3.5 Health checks
- `GET /health/live` (process up) and `GET /health/ready` (DB, Redis, storage reachable). Used by Docker/Nginx/orchestrator. No sensitive details in responses.

### 3.6 Backups and recovery
- Automated PostgreSQL backups (e.g., `pg_dump` nightly + WAL/PITR if hosting allows), encrypted, stored off-host; object storage versioning/replication for attachments.
- Retention schedule (daily/weekly/monthly).
- **Written restore runbook** (`docs/runbooks/restore.md`) and a **tested restore** into a scratch environment; record RTO/RPO targets and the test date. (Definition of Done: backups and recovery procedures are in place.)
- Backup-failure alerting.

### 3.7 Migration strategy
- Document: migrations run as a separate deploy step before the app starts; backward-compatible (expand → migrate → contract) changes for zero-downtime; downgrade testing; never edit applied migrations.
- CI job that applies all migrations to an empty DB and compares models to schema (no drift).

### 3.8 Account deletion job
- Celery task processes `pending_deletion` users after the grace period (Task 5): delete/anonymize all user data via `UserDataProvider` implementations, remove attachment objects, revoke sessions, keep minimal audit tombstone (deletion event without personal data), send final confirmation.
- Verify completeness with a test that no rows remain for the user in any user-owned table.

## 4. Acceptance Criteria
- [ ] Each listed event produces an audit entry with correct actor, entity, and redacted payload.
- [ ] Audit rows cannot be modified or deleted by the application role.
- [ ] Errors return a consistent shape with request IDs; no stack traces leak.
- [ ] Rate limits enforce and return 429 + `Retry-After`.
- [ ] Health endpoints report dependency status; monitoring alerts fire in a simulated failure.
- [ ] A backup is restored successfully in a test run with documented steps and timings.
- [ ] Account deletion removes all user data across all tables and storage.
- [ ] Logs contain no passwords/tokens (automated test).

## 5. Tests
- Pytest: audit coverage per event, redaction, immutability, error-handler mapping, rate limit behavior, health checks with dependencies down, deletion completeness.
- Manual/runbook drill: backup → restore → verify balances via the integrity command.

## 6. Deliverables
- Audit module + UI, error handling, rate limiting, observability setup, health checks, backup automation + runbook, deletion job, tests.

## 7. Notes and Pitfalls
- Audit writes inside the business transaction keep the trail consistent; don't make them fire-and-forget.
- An untested backup is not a backup — schedule periodic restore drills.
