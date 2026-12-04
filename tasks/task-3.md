# Task 3 — Initial Database Schema Design

**Phase:** 1 — Foundation and Authentication
**Plan reference:** Section 4 (Database Design), Section 9 step 3
**Depends on:** Task 2
**Estimated effort:** 1 day

---

## 1. Goal

Design the **complete** target schema on paper (so later modules fit together without rework), then implement and migrate only the Phase 1 tables: `users`, `user_preferences`, and `sessions`.

## 2. Scope

**In scope**
- A schema design document covering all tables listed in the plan.
- ER diagram (Mermaid is fine).
- Migration + models for `users`, `user_preferences`, `sessions`.
- Index, constraint, and ownership strategy.

**Out of scope**
- Creating finance tables (each is created in its own task).

## 3. Detailed Steps

### 3.1 Write `docs/database-schema.md`
Document every table from the plan with columns, types, constraints, and indexes:

`users`, `user_preferences`, `sessions`, `accounts`, `categories`, `tags`, `transactions`, `account_entries`, `transaction_tags`, `budgets`, `recurring_rules`, `attachments`, `notifications`, `import_jobs`, `import_rows`, `audit_logs`, `exchange_rates`.

Include an ER diagram showing relationships. Apply these rules from the plan to every table:
1. `user_id` on every user-owned resource.
2. UUIDs for public identifiers.
3. Indexes on user ID, transaction date, account ID, category ID, and common filters.
4. Foreign-key constraints everywhere.
5. Uniqueness constraints preventing duplicate recurring generation.
6. UTC timestamps.

### 3.2 Design decisions to settle in the document
- **Ledger model:** `transactions` (business event) → `account_entries` (signed balance movements). Balance = opening balance + sum of posted entries. A transfer creates **two** entries under one transaction.
- **Credit card balance semantics:** decide sign convention (e.g., liability stored as negative balance or "amount owed" positive) and document how purchases, repayments, refunds behave.
- **Soft delete / void:** status column (`posted`, `voided`) vs `deleted_at`; entries of voided transactions are excluded from balances.
- **Multi-currency:** columns for original amount/currency, `exchange_rate`, converted amount (nullable for MVP, plan Version 3).
- **Category tree:** parent/child via `parent_id`; system categories have `user_id = NULL` or are copied per user at onboarding (decide; document trade-off).
- **Row-Level Security:** decide whether RLS will be enabled (plan rule 7) and how the current user is passed to the DB session (e.g., `SET LOCAL app.current_user_id`).
- **Enums:** use PostgreSQL enums or check constraints/varchar + Python enums (recommended: varchar + check for easy migrations).

### 3.3 Implement Phase 1 tables

**users**
| Column | Notes |
|---|---|
| id (UUID PK) | |
| email | unique, stored lowercase, case-insensitive uniqueness |
| password_hash | Argon2id hash |
| is_email_verified | bool, default false |
| email_verified_at | nullable timestamptz |
| status | active / pending_deletion / disabled |
| google_sub | nullable, unique (optional OAuth) |
| failed_login_count, locked_until | for lockout |
| created_at, updated_at, deleted_at | |

**user_preferences** (1:1 with users)
- `user_id` PK/FK, `currency` (ISO 4217, default `INR`), `timezone` (IANA, default `Asia/Kolkata`), `date_format`, `locale`.

**sessions**
- `id` UUID, `user_id` FK, `refresh_token_hash`, `token_family_id` (for reuse detection), `user_agent`, `ip_address`, `device_label`, `created_at`, `last_used_at`, `expires_at`, `revoked_at`, `replaced_by_session_id`.
- Indexes: `(user_id)`, unique `(refresh_token_hash)`, `(token_family_id)`.

Also create supporting tables needed in Task 5: `email_verification_tokens` and `password_reset_tokens` (store **hashes** of tokens, expiry, used_at).

### 3.4 Migration and models
1. Write SQLAlchemy models using the mixins from Task 2.
2. Generate the migration with Alembic, review the SQL by hand, apply it, test downgrade.
3. Add a `citext` extension (or functional unique index on `lower(email)`) for email uniqueness.
4. Add DB-level check constraints (e.g., currency length = 3, status in allowed set).

## 4. Acceptance Criteria
- [ ] `docs/database-schema.md` covers all 17 tables with an ER diagram.
- [ ] Ledger and credit-card semantics are explicitly documented with worked examples (expense, income, transfer, card purchase, card repayment, refund).
- [ ] Phase 1 migration applies and rolls back cleanly.
- [ ] Email uniqueness is case-insensitive (test: `A@x.com` and `a@x.com` conflict).
- [ ] Model unit tests verify constraints (duplicate email rejected, invalid currency rejected).

## 5. Deliverables
- `docs/database-schema.md`, Phase 1 models + migration, constraint tests.

## 6. Notes and Pitfalls
- Spending time here prevents painful migrations later; resolve the credit-card sign convention before Task 8.
- Never store raw refresh/reset/verification tokens — hashes only.
