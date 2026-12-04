# Task 25 — Production Deployment (Docker + Nginx) and Release

**Phase:** 6 — Security, Testing and Deployment
**Plan reference:** Section 2 (Deployment: Docker + Nginx), Section 6 Phase 6, Section 9 step 14, Section 10
**Depends on:** Tasks 23, 24
**Estimated effort:** 3 days

---

## 1. Goal

Deploy the application to production with Docker and Nginx over HTTPS, with repeatable releases, safe secrets handling, monitoring, and a rollback plan — then verify the Definition of Done and release.

## 2. Scope

**In scope**
- Production Docker images and Compose (or orchestrator) configuration.
- Nginx reverse proxy, TLS, security headers.
- CI/CD pipeline, migrations in deploy, secrets management.
- Post-deploy verification, monitoring, backups live, rollback.

## 3. Detailed Steps

### 3.1 Production images
- **Backend Dockerfile:** multi-stage build, slim base, non-root user, pinned dependencies, no dev tools, `HEALTHCHECK`, run via Gunicorn + Uvicorn workers (worker count from CPU).
- **Frontend:** build Angular in production mode (AOT, hashed assets), serve static files via Nginx.
- **Worker and beat:** same backend image, different commands (Celery worker, Celery beat — run exactly one beat instance).
- Image scanning (Trivy) in CI; tag images with the Git SHA and semantic version.

### 3.2 Service topology (Docker Compose for a single host, or equivalent)
```
nginx ─┬─> frontend (static)
       └─> backend (FastAPI)
backend, worker, beat ─> postgres, redis, object storage (S3/MinIO), clamav
```
- Postgres and Redis **not exposed publicly**; internal Docker network only.
- Persistent volumes for Postgres (and MinIO if self-hosted); resource limits and restart policies.
- Managed PostgreSQL/S3 recommended if available.
- Use a dedicated **non-superuser DB role** for the app (required for RLS) and a separate migration role.

### 3.3 Nginx configuration
- Reverse proxy `/api` → backend; serve SPA with `try_files` fallback to `index.html`.
- **TLS:** Let's Encrypt/Certbot (or cloud load balancer); redirect HTTP → HTTPS; HSTS; modern TLS config.
- Security headers: CSP (tuned for Angular/chart library), `X-Content-Type-Options`, `X-Frame-Options`/`frame-ancestors`, `Referrer-Policy`, `Permissions-Policy`.
- Gzip/Brotli, cache headers for hashed assets, no-cache for `index.html`.
- Request size limits (matching upload limits), timeouts, rate limiting at the edge, real-IP handling configured for the app's trusted proxy settings.
- Cookie domain/`Secure` flags verified for the production domain; CORS origins set to the real domain only.

### 3.4 Configuration and secrets
- Environment-specific config via env variables; **no secrets in images or Git**.
- Use a secrets manager or Docker/Compose secrets; rotate JWT secrets with a documented procedure (support key IDs/`kid` if rotating without logging everyone out).
- Production settings checklist: `DEBUG` off, Swagger/OpenAPI docs disabled or protected, strong random secrets, SMTP credentials, S3 credentials, Sentry DSN.

### 3.5 CI/CD pipeline
1. On pull request: lint, type-check, unit/integration tests, security scans, Playwright smoke.
2. On merge to main: build and push images, run full test suite.
3. On release tag: deploy to **staging** → run migrations → run E2E smoke tests → manual approval → deploy to **production**.
- Deploy order: run Alembic migrations (backward-compatible) → roll out backend/worker → roll out frontend.
- Zero/low-downtime: health-check-gated rollout; keep previous image for rollback.

### 3.6 Staging environment
- Mirror production configuration with test data and a separate domain; used for final regression, security scan (optional ZAP), and restore drills.

### 3.7 Post-deploy verification (smoke checklist)
- [ ] `/health/ready` OK; HTTPS valid; HTTP redirects.
- [ ] Register → verify email (real SMTP) → login → create account/transaction → balance correct.
- [ ] Refresh-cookie flags correct in browser dev tools.
- [ ] Background worker processing (recurring job, notification email, export job).
- [ ] Attachments upload/download via signed URL works.
- [ ] Metrics, logs, error monitoring, and alerts receiving data.
- [ ] Nightly backup ran; restore verified (Task 23 runbook).

### 3.8 Rollback and incident plan
- Document rollback: redeploy previous image tag; database rollback policy (prefer forward-fix; keep downgrades tested only where safe).
- Runbooks: incident response basics, how to disable a feature, how to rotate secrets, how to revoke all sessions, who to contact.

### 3.9 Release and Definition-of-Done sign-off
Confirm every item in plan Section 10:
- [ ] Users independently register and manage their accounts.
- [ ] No user can access another user's financial records.
- [ ] Expenses, income, and transfers produce correct account movements.
- [ ] Edits/deletions update derived balances correctly.
- [ ] Precise numeric representations everywhere.
- [ ] Timezone-aware analytics return correct period totals.
- [ ] Transfers excluded from income/expense calculations.
- [ ] Users can filter and export their records.
- [ ] Interface works on desktop and mobile.
- [ ] Critical financial and authentication workflows have automated tests.
- [ ] Database backups and recovery procedures are in place.

Tag the release (`v1.0.0`), publish release notes and a user-facing changelog, and schedule recurring maintenance (dependency updates, restore drills, secret rotation, log/backup retention review).

## 4. Acceptance Criteria
- [ ] App reachable over HTTPS on the production domain with an A-grade TLS configuration.
- [ ] CI/CD deploys a tagged release to staging and production with automated migrations.
- [ ] Post-deploy smoke checklist fully green.
- [ ] Secrets are absent from repositories, images, and logs.
- [ ] Rollback rehearsed successfully on staging.
- [ ] Definition-of-Done checklist signed off with evidence from Task 24.

## 5. Deliverables
- Production Dockerfiles/Compose, Nginx config, CI/CD workflows, staging environment, runbooks (`docs/runbooks/*`), release notes, `v1.0.0` tag.

## 6. Notes and Pitfalls
- Run exactly one Celery beat instance or scheduled jobs will duplicate (idempotency keys are the safety net, not the plan).
- Don't expose Swagger UI publicly unless intentionally protected.
- After launch, follow the plan's principle: financial correctness first, then UX, then advanced automation.
