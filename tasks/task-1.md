# Task 1 — Project Setup and Repository Structure

**Phase:** 1 — Foundation and Authentication
**Plan reference:** Section 2 (Technology Stack), Section 9 step 1
**Depends on:** Nothing (first task)
**Estimated effort:** 0.5–1 day

---

## 1. Goal

Create the Angular frontend and FastAPI backend projects, wire up local development with Docker, and establish the tooling (linting, formatting, testing, environment config) that every later task depends on.

## 2. Scope

**In scope**
- Repository layout, Git setup, `.gitignore`, README.
- FastAPI project skeleton with modular structure.
- Angular project skeleton with routing and styling library.
- Docker Compose for PostgreSQL and Redis (local dev).
- Environment configuration and secrets handling.
- Linting, formatting, pre-commit hooks.
- Frontend ↔ backend communication check (health endpoint).

**Out of scope**
- Database models and migrations (Task 2/3).
- Any authentication logic (Task 4+).

## 3. Detailed Steps

### 3.1 Repository layout
```
expense-tracker/
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── core/            # config, security, logging, dependencies
│   │   ├── db/              # session, base, migrations helpers
│   │   ├── modules/
│   │   │   ├── auth/        # router.py, service.py, schemas.py, repository.py, models.py
│   │   │   ├── accounts/
│   │   │   ├── transactions/
│   │   │   ├── categories/
│   │   │   ├── budgets/
│   │   │   ├── analytics/
│   │   │   └── ...
│   │   └── api/             # api router aggregation (v1)
│   ├── tests/
│   ├── alembic/
│   ├── pyproject.toml
│   └── Dockerfile
├── frontend/                # Angular app
├── docker-compose.yml
├── .env.example
├── tasks/
├── plan.md
└── README.md
```
Each backend module follows the same internal layout: **router → service → repository → models/schemas** (plan: "each business domain has its own routers, services, schemas, and data-access layer").

### 3.2 Backend (FastAPI)
1. Create a virtual environment; use Python 3.12+.
2. Manage dependencies with `pyproject.toml` (uv, Poetry, or pip-tools — pick one and document it).
3. Install: `fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `sqlalchemy[asyncio]` (or sync, decide now), `asyncpg`/`psycopg`, `alembic`, `argon2-cffi`, `python-jose` or `pyjwt`, `pytest`, `pytest-asyncio`, `httpx`, `ruff`, `mypy`.
4. Decide **sync vs async SQLAlchemy** now and record the decision in `README.md` (async is recommended with FastAPI; keep it consistent across all tasks).
5. Create `app/core/config.py` using `pydantic-settings` reading from environment variables (`DATABASE_URL`, `JWT_SECRET`, `ENVIRONMENT`, `CORS_ORIGINS`, `REDIS_URL`).
6. Create `app/main.py` with the FastAPI app, CORS middleware (explicit origins only, credentials enabled), and API versioning prefix `/api/v1`.
7. Add `GET /api/v1/health` returning `{ "status": "ok" }`.
8. Configure structured (JSON) logging from the start; make sure secrets and tokens are never logged.

### 3.3 Frontend (Angular)
1. Create the project with the Angular CLI using standalone components, routing, and strict TypeScript.
2. Choose UI styling: **Angular Material or Tailwind CSS** (decide now; record in README).
3. Choose chart library: **Apache ECharts or Chart.js** (decision can be deferred to Task 13 but note it).
4. Create folder structure:
```
src/app/
├── core/        # auth service, interceptors, guards, api client
├── shared/      # reusable components, pipes, directives
├── layout/      # shell, sidebar, mobile nav
├── features/
│   ├── auth/
│   ├── dashboard/
│   ├── transactions/
│   ├── accounts/
│   ├── categories/
│   ├── budgets/
│   ├── recurring/
│   ├── analytics/
│   ├── notifications/
│   └── settings/
└── environments/
```
5. Add an `ApiService` wrapper around `HttpClient` using a base URL from the environment config.
6. Add a temporary landing component that calls `/api/v1/health` and shows the result, to prove frontend/backend connectivity.
7. Set up a dev proxy (`proxy.conf.json`) so `/api` goes to the FastAPI server.

### 3.4 Docker Compose (local dev)
- `postgres:16` with a named volume, healthcheck, credentials from `.env`.
- `redis:7` for later background jobs (Celery).
- Optional: containers for backend and frontend (can be added later; running them natively is fine during development).

### 3.5 Tooling and quality gates
- Backend: `ruff` (lint + format), `mypy`, `pytest` configured in `pyproject.toml`.
- Frontend: ESLint + Prettier; Playwright installed and configured (`npx playwright install`), with one placeholder smoke test.
- `pre-commit` hooks for formatting and lint.
- `.env.example` committed; `.env` ignored by Git.
- Basic CI file (GitHub Actions) running backend tests and frontend lint/build (optional but recommended).

## 4. Acceptance Criteria
- [ ] `docker compose up` starts PostgreSQL and Redis successfully.
- [ ] Backend starts and `GET /api/v1/health` returns 200.
- [ ] Swagger UI is available at `/docs`.
- [ ] Angular app starts and displays the backend health status via the dev proxy.
- [ ] `ruff`, `mypy`, `pytest`, ESLint, and the Playwright smoke test all run without errors.
- [ ] `.env` is gitignored; `.env.example` documents every variable.
- [ ] README explains how to install, run, and test both apps.

## 5. Deliverables
- Working monorepo skeleton, Docker Compose file, README, `.env.example`, lint/test tooling, recorded technology decisions (sync/async, Material/Tailwind, chart library).

## 6. Notes and Pitfalls
- Do not hardcode secrets, even for local development.
- Keep CORS strict from day one — wildcard origins are incompatible with cookie-based auth.
- Decisions made here (async vs sync, UI library) are expensive to change later; write them down.
