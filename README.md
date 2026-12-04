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
| Local services | PostgreSQL 16 and Redis 7 via Docker Compose |

## Repository layout

```
backend/    FastAPI app (app/core, app/api, app/db, app/modules/*), tests
frontend/   Angular app (src/app/core, shared, layout, features/*), e2e/
tasks/      Step-by-step implementation tasks derived from plan.md
docker-compose.yml   Local PostgreSQL + Redis
.env.example         Documented environment variables
```

## Prerequisites

Node 22+ (24 used here), npm, Python ≥ 3.12, [uv](https://docs.astral.sh/uv/) (`pip install uv`), Docker Desktop.

## First-time setup

```bash
cp .env.example .env          # then set JWT_SECRET and POSTGRES_PASSWORD (keep DATABASE_URL in sync)
docker compose up -d --wait   # PostgreSQL + Redis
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

## Conventions

- Money is never a float; amounts are integer minor units (see Task 2).
- Every user-owned query is scoped by the authenticated user (see Task 6).
- Secrets live in `.env` only (gitignored); never commit them.
