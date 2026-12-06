# Expense Tracker

A multi-user expense tracking web app: **Angular** frontend + **FastAPI** backend + **PostgreSQL**.
See [`plan.md`](plan.md) for the full product plan and [`tasks/README.md`](tasks/README.md) for the build order.

## Technology decisions (Task 1)

| Area | Decision |
|---|---|
| Backend | FastAPI, Python ≥ 3.12, **async** SQLAlchemy 2 + asyncpg, Alembic |
| Python dependencies | **uv** (`pyproject.toml` + `uv.lock`) |
| Frontend | Angular 21 (standalone components, signals), **Tailwind CSS 4** |
| Charts | To be decided in Task 13 (ECharts or Chart.js) |
| Tests | pytest (backend), Vitest (Angular unit), Playwright (E2E) |
| Local services | PostgreSQL 16 and Redis 7 via Docker Compose (plus Mailpit for dev email, see Email) |

## Repository layout

```
backend/    FastAPI app (app/core, app/api, app/db, app/modules/*), tests
frontend/   Angular app (src/app/core, shared, layout, features/*), e2e/
tasks/      Step-by-step implementation tasks derived from plan.md
docker-compose.yml   Local PostgreSQL + Redis + Mailpit
.env.example         Documented environment variables
```

## Prerequisites

Node 22+ (24 used here), npm, Python ≥ 3.12, [uv](https://docs.astral.sh/uv/) (`pip install uv`), Docker Desktop.

## First-time setup

```bash
cp .env.example .env          # then set JWT_SECRET and POSTGRES_PASSWORD (keep DATABASE_URL in sync)
docker compose up -d --wait   # PostgreSQL + Redis + Mailpit
cd backend && uv sync         # Python dependencies
cd ../frontend && npm install # Node dependencies
npx playwright install chromium
```

Generate a secret: `python -c "import secrets; print(secrets.token_urlsafe(48))"`

## Run

```bash
# Terminal 1 — API on :8000 (Swagger at http://localhost:8000/docs)
cd backend && uv run uvicorn app.main:app --reload

# Terminal 2 — Angular on :4200 (proxies /api to :8000)
cd frontend && npm start
```

Open http://localhost:4200 — the landing page shows **Backend OK** when both are connected.

## Test and quality checks

```bash
# Backend
cd backend
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run mypy

# Frontend
cd frontend
npm run lint && npm run format:check
npm test -- --watch=false
npm run build
npm run e2e          # starts backend + frontend automatically
```

Optional: `uv run --project backend pre-commit install` to run formatters on commit.

## Database conventions (Task 2)

| Topic | Decision |
|---|---|
| Primary keys | UUIDv4, generated **client-side** (`uuid.uuid4`); `gen_random_uuid()` server default for raw SQL. UUIDs are the public identifiers. |
| Timestamps | `timestamptz`, stored in **UTC**; connections are pinned to `timezone=UTC`. Never use naive datetimes. Convert to the user's timezone only at the edges. |
| Money | **Integer minor units** (`BigInteger`) + ISO 4217 `currency` (`String(3)`); exponent per currency (JPY 0, INR/USD 2, KWD 3). Use `app/core/money.py`; floats raise `TypeError`; no silent rounding. Column types: `app/db/types.py`. |
| Transactions | The **service layer** owns commit/rollback; repositories never commit. Financial writes (Task 10) run in a single DB transaction. `get_db` yields one session per request and rolls back on error. |
| Constraint names | Naming convention in `app/db/base.py`. Name every `CheckConstraint` explicitly. |
| Mixins | `UUIDPrimaryKeyMixin`, `TimestampMixin`, `SoftDeleteMixin`, `UserOwnedMixin` (needs the `users` table from Task 3). |

### Migrations (Alembic)

```bash
cd backend
uv run alembic revision --autogenerate -m "add accounts"   # 1. create
# 2. review the generated file in alembic/versions/ (and `uv run alembic upgrade head --sql`)
uv run alembic upgrade head                                 # 3. upgrade
uv run alembic downgrade -1 && uv run alembic upgrade head  # 4. downgrade test
uv run alembic check                                        # models and migrations agree
```

New models must be imported in `app/db/registry.py` so autogenerate sees them.
**Never edit a migration that has been applied beyond local dev** - add a new one.

### Test database

Set `TEST_DATABASE_URL` (see `.env.example`); its database name must end in `_test`.
Tests create the database if missing, build the schema from the ORM metadata once per
session, and wrap each test in a rolled-back transaction (service-style `commit()` is
isolated too). `tests/test_migrations.py` verifies the Alembic path on a scratch database.
Without `TEST_DATABASE_URL`, database tests are skipped.

## Authentication (Task 4)

| Topic | Decision |
|---|---|
| Passwords | Argon2id (64 MiB, 3 passes, 4 lanes); 12-128 chars, common passwords rejected; rehashed on login if parameters change. |
| Access token | HS256 JWT, 15 min, claims `sub`, `sid`, `iat`, `exp`, `jti`, `type`. Sent as `Authorization: Bearer`, **kept in memory** by the frontend (never a cookie, so no CSRF exposure). |
| `sid` claim | The refresh-token **family id** (one login). Rotation keeps in-flight access tokens valid; logout, logout-all and reuse detection revoke them at once. |
| Refresh token | Opaque random string, stored only as a SHA-256 hash. Cookie `refresh_token`: HttpOnly, `SameSite=Strict`, `Path=/api/v1/auth`, `Secure` in production. Rotates on every use; 30-day sliding life, 90-day absolute cap. |
| Reuse detection | Replaying a rotated or revoked refresh token revokes the whole family and returns 401. |
| CSRF | `/auth/refresh` and `/auth/logout` need an allowed `Origin` (or `Referer`) **and** an `X-CSRF-Token` header equal to the readable `csrf_token` cookie. |
| Lockout | 5 failed logins lock the account for 15 min. Every failure mode returns the same 401. |
| Rate limits | Per IP on login/register/refresh, plus per email on login; 429 with `Retry-After`. In-process for now (see `app/core/rate_limit.py`); move to Redis in Task 23. |

Endpoints under `/api/v1`: `POST /auth/register`, `/auth/login`, `/auth/refresh`, `/auth/logout`, `/auth/logout-all`, `GET /users/me`.

**Frontend contract (Task 7):** after login, keep `access_token` in memory. To refresh, call `POST /auth/refresh` with `credentials: 'include'` and `X-CSRF-Token` copied from the `csrf_token` cookie, and **only one refresh at a time** (a second concurrent use of the same token counts as reuse and ends the session).

## Email (Task 5)

Every account email (verification, "you already have an account", password reset, password
changed, deletion requested) goes through one `EmailSender` in `app/core/email.py`. Templates
(HTML + plain text, Jinja2) live in `app/core/email_templates/` and are rendered by
`app/core/email_render.py`.

| Topic | Decision |
|---|---|
| Backend selection | `EMAIL_BACKEND` = `smtp` \| `console` \| `memory`. Unset means `memory` when `ENVIRONMENT=test`, otherwise `smtp`. |
| Development | `smtp` to **Mailpit** (started by `docker compose up -d --wait`). SMTP on `127.0.0.1:1025`; read the mail at http://127.0.0.1:8025. |
| Tests | `memory`: use the `outbox` fixture to inspect what was sent. No network. |
| Production | Must be `smtp` with real `SMTP_*` settings (and usually `SMTP_STARTTLS=true`). Startup **fails** if `EMAIL_BACKEND` is `console`/`memory`, if `FRONTEND_BASE_URL` is not a public `https` URL, or if `SMTP_HOST` is localhost, so mail is never dropped or sent with dead links. |
| Links | Built from `FRONTEND_BASE_URL` with `build_frontend_link()`; HTML is autoescaped, text is raw so links stay copy-pasteable. |
| Logging | Only recipient, subject and exception type are logged. **Never the body or a token** (links carry live tokens), and never exception text. |
| Failures | `send_email_safely()` swallows and logs send errors so a delivery problem never changes an API response. Send only after the database commit succeeds. |
| Header injection | CR/LF in a recipient or subject is rejected before any SMTP connection. |

## Conventions

- Money is never a float; amounts are integer minor units (see Task 2).
- Every user-owned query is scoped by the authenticated user (see Task 6).
- Secrets live in `.env` only (gitignored); never commit them.
