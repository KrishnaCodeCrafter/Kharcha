# Task 2 — PostgreSQL, SQLAlchemy and Alembic Configuration

**Phase:** 1 — Foundation and Authentication
**Plan reference:** Section 2, Section 4 (Database Design rules), Section 9 step 2
**Depends on:** Task 1
**Estimated effort:** 0.5–1 day

---

## 1. Goal

Establish the database layer: connection management, ORM base classes with shared conventions, a migration workflow, and a test database strategy. Every later module builds on these conventions, so they must be right.

## 2. Scope

**In scope**
- SQLAlchemy engine/session setup and FastAPI dependency.
- Declarative base and reusable mixins (UUID, timestamps).
- Naming conventions for constraints and indexes.
- Alembic configuration and first (empty/baseline) migration.
- Test database setup with per-test isolation.

**Out of scope**
- Actual domain tables (Task 3 onwards).

## 3. Detailed Steps

### 3.1 Connection and session management
1. Create `app/db/session.py` with the engine and session factory configured from `DATABASE_URL`.
2. Provide a `get_db()` FastAPI dependency that yields a session and guarantees close/rollback.
3. Configure connection pooling (`pool_size`, `max_overflow`, `pool_pre_ping=True`).
4. Define the **transaction policy**: the service layer owns the transaction boundary; repositories never commit. Financial writes (Task 10) must run inside a single database transaction.

### 3.2 Base model and mixins
Create `app/db/base.py`:
- `Base` with a **naming convention** for constraints (so Alembic autogenerates stable names):
  ```python
  convention = {
      "ix": "ix_%(column_0_label)s",
      "uq": "uq_%(table_name)s_%(column_0_name)s",
      "ck": "ck_%(table_name)s_%(constraint_name)s",
      "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
      "pk": "pk_%(table_name)s",
  }
  ```
- `UUIDPrimaryKeyMixin` — UUID primary key (`uuid4`, generated server- or client-side; decide and document). Plan rule: *use UUIDs for public-facing identifiers*.
- `TimestampMixin` — `created_at`, `updated_at` as `timestamptz`, stored in **UTC** (plan rule 8).
- `SoftDeleteMixin` (for later use) — `deleted_at` nullable timestamp.
- `UserOwnedMixin` — non-null indexed `user_id` FK to `users.id` (plan rule 1). Used by every user-owned table.

### 3.3 Money type
Define a shared helper/type for monetary values now so later tasks do not diverge:
- Store amounts as **integer minor units** (`BigInteger`) together with a `currency` code (ISO 4217, 3 chars), **or** `NUMERIC(19, 4)`. **Pick one and document it** — the plan forbids floating point.
- Recommended: `BigInteger` minor units + currency-specific exponent lookup (JPY = 0, INR/USD = 2, KWD = 3).
- Create `app/core/money.py` with helpers: `to_minor_units(Decimal, currency)`, `from_minor_units(int, currency)`, and a `Money` value object. Forbid `float` inputs (raise `TypeError`).

### 3.4 Alembic
1. `alembic init` inside `backend/`; point `env.py` at `Base.metadata` and the `DATABASE_URL` from settings.
2. Enable `compare_type=True` and `compare_server_default=True`.
3. Configure file naming template with timestamps for readable history.
4. Create the baseline migration (can be empty) and run `alembic upgrade head`.
5. Document the migration workflow in the README: create → review SQL → upgrade → downgrade test.
6. Decide the rule: **never edit a migration that has been applied beyond local dev**; add a new one.

### 3.5 Test database
- Separate `TEST_DATABASE_URL` (never run tests against the dev database).
- `conftest.py` creates the schema via Alembic (or `metadata.create_all` for speed, with one Alembic-based CI check).
- Per-test isolation using a transaction that is rolled back after each test, or truncate between tests.
- Provide fixtures: `db_session`, `client` (httpx `AsyncClient`/TestClient with dependency override).

## 4. Acceptance Criteria
- [ ] App connects to PostgreSQL via `get_db()`.
- [ ] `alembic upgrade head` and `alembic downgrade base` both run cleanly.
- [ ] Base mixins exist with unit tests (UUID generated, timestamps timezone-aware UTC).
- [ ] Money helper rejects floats and round-trips Decimal ↔ minor units correctly for INR, USD, JPY, KWD.
- [ ] Pytest runs against an isolated test database and leaves no data behind.
- [ ] Naming convention is verified by inspecting a generated migration.

## 5. Deliverables
- `app/db/session.py`, `app/db/base.py`, `app/core/money.py`, Alembic setup, test fixtures, documented transaction and money-storage policy.

## 6. Notes and Pitfalls
- Timestamps must be timezone-aware; naive datetimes are a classic source of period-boundary bugs later (analytics, budgets).
- Decide the money representation **now** — changing it after transactions exist requires a data migration.
