# Database Schema Design

Status: **design complete for all 17 tables; Phase 1 tables are implemented** (Task 3).
Implemented now: `users`, `user_preferences`, `sessions` (+ `email_verification_tokens`, `password_reset_tokens`, which Task 5 needs). Every other table is created in its own task using this document as the contract.

Stack: PostgreSQL, SQLAlchemy 2 (async), Alembic. Conventions come from `backend/app/db/base.py`.

---

## 1. Global rules

| # | Rule (plan section 4) | How it is applied |
|---|---|---|
| 1 | `user_id` on every user-owned resource | `UserOwnedMixin` (`user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE`, indexed). Child tables that are only reachable through an owned parent (`import_rows`, `transaction_tags`) still carry `user_id` so every query and RLS policy can filter on it directly. |
| 2 | UUIDs for public identifiers | All PKs are UUIDv4 (client-generated, `gen_random_uuid()` server default). Integer ids never leave the database. |
| 3 | Indexes | Every `user_id`; `transaction_date`; `account_id`; `category_id`; common filters (see each table). Composite indexes lead with `user_id`. |
| 4 | Foreign keys everywhere | Every reference is a real FK with an explicit `ON DELETE` (see 1.2). |
| 5 | DB transactions for financial updates | Service layer owns commits; a transaction and its entries are written in one DB transaction. |
| 6 | No duplicate recurring generation | Unique `(recurring_rule_id, occurrence_date)` on `transactions` (see 3.10). |
| 7 | Row-Level Security | Decided in section 2.6. |
| 8 | UTC timestamps | `timestamptz` everywhere, stored in UTC. Dates that are *business* dates (a transaction's date) are `date` in the user's timezone. |

### 1.1 Naming and typing

* Naming convention (`ix_`, `uq_`, `ck_`, `fk_`, `pk_`); every `CheckConstraint` has an explicit name.
* Money: `BIGINT` minor units + `char(3)` ISO 4217 currency (`app/core/money.py`). Never floats or numerics.
* Enumerations: `varchar` + named CHECK constraint (not Postgres enums), mirrored by a Python `StrEnum`.
* Standard columns on mutable tables: `id`, `created_at`, `updated_at` (`TimestampMixin`).

### 1.2 Delete behaviour

| Relationship | `ON DELETE` | Reason |
|---|---|---|
| anything -> `users` | `CASCADE` | Account erasure removes all of a user's data. |
| `transactions` -> `accounts` / `categories` (via entries or direct) | `RESTRICT` | Accounts and categories with history are archived, not deleted. |
| child -> parent it cannot exist without (`account_entries`, `transaction_tags`, `import_rows`) | `CASCADE` | |
| optional pointers (`parent_id`, `replaced_by_session_id`, `attachments.transaction_id`) | `SET NULL` | |

---

## 2. Design decisions

### 2.1 Ledger model

`transactions` is the **business event** (what the user did); `account_entries` are **signed balance movements** (what happened to each account).

```
balance(account) = accounts.opening_balance_minor
                 + SUM(account_entries.amount_minor)
                   WHERE account_id = :id AND the parent transaction is status = 'posted'
```

* One transaction has one or more entries. Expense and income: **one** entry. Transfer: **two** entries (one negative on the source, one positive on the destination) under the same transaction.
* Entry `amount_minor` is signed: negative reduces the account's balance, positive increases it. It is never zero (CHECK).
* All entries of one transaction are written in the same DB transaction, and a transfer's entries must sum to zero when both accounts share a currency (enforced in the service layer and covered by tests).
* Entries are immutable. Editing a transaction voids it and posts a replacement, or rewrites its entries inside one DB transaction; never edit an entry in place.
* Denormalised caching of balances is **not** done in the MVP. If reporting needs it later, add a `balance_minor` column maintained in the same DB transaction and verified against the sum by a test.

### 2.2 Credit-card (liability) sign convention

**Decision: one rule for every account type. A liability is stored as a negative balance.**

* `accounts.type` is one of `cash`, `bank`, `wallet`, `credit_card`, `loan` (extensible via the CHECK).
* The formula in 2.1 is identical for all types; no per-type branching in balance maths.
* Presentation: for liability types the UI shows "amount owed" = `-balance` and available credit = `credit_limit_minor + balance`.
* Net worth = sum of balances across all non-archived accounts (liabilities subtract automatically).

See the worked examples in section 5.

### 2.3 Void vs soft delete

**Decision: transactions use a `status` column (`posted`, `voided`), plus `voided_at`; there is no `deleted_at` on transactions.**

* Entries of voided transactions are excluded from every balance and report (`JOIN transactions ... WHERE status = 'posted'`).
* Voided rows stay for audit and undo. A "delete" in the UI is a void.
* Other tables: `accounts`, `categories`, `tags`, `budgets`, `recurring_rules` use `archived_at` / `is_active` rather than deleting (they are referenced by history). `users` uses `deleted_at` (`SoftDeleteMixin`) together with `status = 'pending_deletion'` for the grace period before hard erasure.

### 2.4 Multi-currency

Columns exist from day one so no migration is needed for Version 3, but the MVP only populates the first pair.

* On `transactions`: `amount_minor` + `currency` = the amount **as entered**; `fx_rate` (`numeric(20,10)`, nullable) = original -> account currency; `converted_amount_minor` (nullable) = amount in the account currency.
* On `account_entries`: `amount_minor` is **always in the account's currency**, so balances never need conversion.
* MVP rule: transaction currency must equal the account currency; `fx_rate` and `converted_amount_minor` stay NULL.
* `exchange_rates` caches daily rates for reporting in the user's preferred currency.

### 2.5 Category tree and system categories

* Tree through `parent_id` (self-FK, `SET NULL`; max depth 2 enforced in the service layer).
* **Decision: system categories are copied per user at onboarding** (`is_system = true`, `user_id` set), not shared rows with `user_id = NULL`.
  * Pro: every category row is user-owned, so ownership checks, RLS and `UserOwnedMixin` need no exceptions; users can rename, hide or reorganise freely; deleting a user cascades cleanly.
  * Con: ~20 extra rows per user and default changes do not propagate automatically. Mitigation: `system_key` (e.g. `food.groceries`) identifies the origin so a data migration can update or add defaults.

### 2.6 Row-Level Security

**Decision: enable RLS as defence in depth on all user-owned tables, after the auth module lands (Task 5), not in Task 3.**

* The application remains the primary control (every query scoped by `user_id` in repositories).
* Mechanism: per request, inside the DB transaction, `SELECT set_config('app.current_user_id', :uid, true)` (equivalent to `SET LOCAL`, transaction-scoped so pooled connections cannot leak it).
* Policy per table: `USING (user_id = current_setting('app.current_user_id', true)::uuid)`; `FORCE ROW LEVEL SECURITY` so the table owner is covered too.
* Requires the app to connect as a role that is **not** a superuser and does not have `BYPASSRLS`; migrations run as a separate owner role.
* `users` and `sessions` need a login-time exception (looked up before the user is known): use a dedicated `SECURITY DEFINER` lookup function or policies keyed on `id`/`refresh_token_hash` rather than the setting.
* Tests will assert that a query without the setting returns zero rows.

### 2.7 Enums

`varchar` + CHECK constraints, Python `StrEnum` in code. Adding a value is a one-line constraint change instead of `ALTER TYPE`, which is awkward inside transactions and cannot drop values.

### 2.8 Email uniqueness

Unique index on `lower(email)` (no `citext` dependency). Emails are also lowercased by the service on write. Soft-deleted users keep their email reserved until hard erasure.

---

## 3. Tables

Legend: **PK** primary key, **FK** foreign key, **UQ** unique, **CK** check. `ts` = `timestamptz`. All tables also have the standard `created_at` / `updated_at` unless noted.

### 3.1 `users` *(implemented)*

| Column | Type | Notes |
|---|---|---|
| id | uuid | PK |
| email | varchar(320) | NOT NULL; UQ on `lower(email)` (`uq_users_email_lower`) |
| password_hash | varchar(255) | NULL for Google-only accounts; Argon2id |
| is_email_verified | boolean | default false |
| email_verified_at | ts | NULL |
| status | varchar(20) | CK `active` / `pending_deletion` / `disabled`, default `active` |
| google_sub | varchar(255) | NULL, UQ |
| failed_login_count | int | default 0, CK >= 0 |
| locked_until | ts | NULL |
| created_at, updated_at, deleted_at | ts | |

CK `credential_present`: `password_hash IS NOT NULL OR google_sub IS NOT NULL`.

### 3.2 `user_preferences` *(implemented)*

| Column | Type | Notes |
|---|---|---|
| user_id | uuid | PK and FK -> users (CASCADE); 1:1 |
| currency | char(3) | default `INR`; CK `^[A-Z]{3}$` |
| timezone | varchar(64) | IANA, default `Asia/Kolkata` |
| date_format | varchar(20) | default `DD/MM/YYYY` |
| locale | varchar(35) | default `en-IN` |

### 3.3 `sessions` *(implemented)*

| Column | Type | Notes |
|---|---|---|
| id | uuid | PK |
| user_id | uuid | FK -> users (CASCADE); index |
| refresh_token_hash | varchar(64) | UQ; SHA-256 hex, never the raw token |
| token_family_id | uuid | index; shared by every rotation of one login (reuse detection) |
| user_agent, device_label | varchar | NULL |
| ip_address | inet | NULL |
| created_at, last_used_at | ts | |
| expires_at | ts | CK `expires_at > created_at` |
| revoked_at | ts | NULL |
| replaced_by_session_id | uuid | FK -> sessions (SET NULL) |

Also implemented for Task 5: `email_verification_tokens` and `password_reset_tokens` (`id`, `user_id` FK, `token_hash` UQ, `expires_at`, `used_at`, `created_at`; index on `user_id`).

### 3.4 `accounts`

| Column | Type | Notes |
|---|---|---|
| id | uuid | PK |
| user_id | uuid | FK |
| name | varchar(100) | UQ `(user_id, lower(name))` among non-archived |
| type | varchar(20) | CK `cash`/`bank`/`wallet`/`credit_card`/`loan` |
| currency | char(3) | CK format; immutable once entries exist |
| opening_balance_minor | bigint | signed (liabilities negative), default 0 |
| credit_limit_minor | bigint | NULL; CK `>= 0`; only for `credit_card` |
| institution | varchar(100) | NULL |
| last4 | char(4) | NULL; digits only; never a full number |
| archived_at | ts | NULL |

Indexes: `(user_id)`, `(user_id, archived_at)`.

### 3.5 `categories`

| Column | Type | Notes |
|---|---|---|
| id | uuid | PK |
| user_id | uuid | FK |
| parent_id | uuid | FK -> categories (SET NULL), NULL for roots |
| name | varchar(100) | |
| kind | varchar(10) | CK `expense` / `income`; a child must match its parent (service) |
| is_system | boolean | default false |
| system_key | varchar(100) | NULL; origin of a copied default |
| icon, color | varchar | NULL; colour CK `^#[0-9A-Fa-f]{6}$` |
| archived_at | ts | NULL |

Constraints: UQ `(user_id, parent_id, lower(name))` (with `COALESCE(parent_id, ...)` expression for roots). Indexes: `(user_id)`, `(parent_id)`.

### 3.6 `tags`

| Column | Type | Notes |
|---|---|---|
| id | uuid | PK |
| user_id | uuid | FK |
| name | varchar(50) | UQ `(user_id, lower(name))` |
| color | varchar(7) | NULL |

### 3.7 `transactions`

| Column | Type | Notes |
|---|---|---|
| id | uuid | PK |
| user_id | uuid | FK |
| type | varchar(10) | CK `expense` / `income` / `transfer` |
| status | varchar(10) | CK `posted` / `voided`, default `posted` |
| transaction_date | date | business date in the user's timezone |
| amount_minor | bigint | CK `> 0`; as entered |
| currency | char(3) | as entered |
| fx_rate | numeric(20,10) | NULL (MVP) |
| converted_amount_minor | bigint | NULL (MVP) |
| category_id | uuid | FK -> categories (RESTRICT); NULL for transfers |
| description | varchar(255) | |
| notes | text | NULL |
| merchant | varchar(150) | NULL |
| recurring_rule_id | uuid | FK -> recurring_rules (SET NULL), NULL if manual |
| occurrence_date | date | NULL; set for generated transactions |
| import_row_id | uuid | FK -> import_rows (SET NULL); NULL if manual |
| voided_at | ts | NULL; CK `(status = 'voided') = (voided_at IS NOT NULL)` |

Constraints:
* **UQ `(recurring_rule_id, occurrence_date)`** (rows with NULLs are exempt), so a rule can never generate the same occurrence twice, even under concurrent workers.
* CK `category_required_unless_transfer`.

Indexes: `(user_id, transaction_date DESC)`, `(user_id, category_id, transaction_date)`, `(user_id, status)`, `(recurring_rule_id)`. Optional `pg_trgm` GIN on `description` for search (Task on search).

### 3.8 `account_entries`

| Column | Type | Notes |
|---|---|---|
| id | uuid | PK |
| user_id | uuid | FK |
| transaction_id | uuid | FK -> transactions (CASCADE) |
| account_id | uuid | FK -> accounts (RESTRICT) |
| amount_minor | bigint | signed; CK `<> 0`; always in the account's currency |
| entry_date | date | copy of the transaction date, for range queries without a join |
| created_at | ts | no `updated_at`: immutable |

Constraints: UQ `(transaction_id, account_id)`: a transaction touches an account at most once (transfers use two *different* accounts).
Indexes: `(user_id)`, `(account_id, entry_date)`, `(transaction_id)`.

### 3.9 `transaction_tags`

| Column | Type | Notes |
|---|---|---|
| transaction_id | uuid | FK (CASCADE) |
| tag_id | uuid | FK (CASCADE) |
| user_id | uuid | FK |

PK `(transaction_id, tag_id)`. Index `(tag_id)`, `(user_id)`. The service verifies both rows belong to `user_id`.

### 3.10 `recurring_rules`

| Column | Type | Notes |
|---|---|---|
| id | uuid | PK |
| user_id | uuid | FK |
| template fields | | `type`, `amount_minor`, `currency`, `account_id`, `to_account_id` (transfers), `category_id`, `description` |
| frequency | varchar(10) | CK `daily`/`weekly`/`monthly`/`yearly` |
| interval | int | CK `>= 1` |
| start_date | date | |
| end_date | date | NULL; CK `>= start_date` |
| next_run_date | date | index with `is_active` for the scheduler |
| last_generated_date | date | NULL |
| is_active | boolean | default true |

Duplicate protection lives on `transactions` (3.7). The scheduler inserts with `ON CONFLICT DO NOTHING` and advances `next_run_date` in the same DB transaction.

### 3.11 `budgets`

| Column | Type | Notes |
|---|---|---|
| id | uuid | PK |
| user_id | uuid | FK |
| category_id | uuid | FK (CASCADE); NULL = overall budget |
| period | varchar(10) | CK `monthly` / `yearly` |
| amount_minor | bigint | CK `> 0` |
| currency | char(3) | |
| start_month | date | first day of month; |
| rollover | boolean | default false |
| archived_at | ts | NULL |

UQ `(user_id, category_id, period, start_month)` using `COALESCE(category_id, uuid_nil())` so overall budgets are also unique. Index `(user_id, category_id)`.

### 3.12 `attachments`

| Column | Type | Notes |
|---|---|---|
| id | uuid | PK |
| user_id | uuid | FK |
| transaction_id | uuid | FK (SET NULL / CASCADE per retention policy); index |
| storage_key | varchar(500) | UQ; object-store key, random, not user-supplied |
| original_filename | varchar(255) | display only |
| content_type | varchar(100) | validated against an allow-list |
| size_bytes | bigint | CK `> 0` |
| sha256 | char(64) | |

### 3.13 `notifications`

| Column | Type | Notes |
|---|---|---|
| id | uuid | PK |
| user_id | uuid | FK |
| type | varchar(40) | e.g. `budget_exceeded`, `new_login` |
| title, body | varchar / text | |
| data | jsonb | NULL; ids needed for deep links |
| read_at | ts | NULL |

Index `(user_id, read_at, created_at DESC)`.

### 3.14 `import_jobs`

| Column | Type | Notes |
|---|---|---|
| id | uuid | PK |
| user_id | uuid | FK |
| account_id | uuid | FK (RESTRICT) |
| source | varchar(10) | CK `csv` / `ofx` / `pdf` |
| status | varchar(15) | CK `uploaded`/`parsed`/`reviewed`/`committed`/`failed` |
| file_hash | char(64) | UQ `(user_id, account_id, file_hash)` stops re-importing the same file |
| row_count, error_count | int | |
| committed_at | ts | NULL |

### 3.15 `import_rows`

| Column | Type | Notes |
|---|---|---|
| id | uuid | PK |
| user_id | uuid | FK |
| import_job_id | uuid | FK (CASCADE); index |
| row_number | int | UQ `(import_job_id, row_number)` |
| raw | jsonb | original parsed row |
| parsed_date | date | NULL |
| parsed_amount_minor | bigint | NULL |
| parsed_description | varchar(255) | NULL |
| dedupe_hash | char(64) | index `(user_id, dedupe_hash)` for duplicate detection |
| status | varchar(15) | CK `pending`/`accepted`/`skipped`/`duplicate`/`error` |
| error | text | NULL |

### 3.16 `audit_logs`

Append-only; no `updated_at`.

| Column | Type | Notes |
|---|---|---|
| id | uuid | PK |
| user_id | uuid | FK (**SET NULL**) so history survives erasure requests where policy requires |
| event | varchar(60) | e.g. `login_success`, `password_changed`, `account_deleted` |
| entity_type, entity_id | varchar / uuid | NULL |
| ip_address | inet | NULL |
| user_agent | varchar(512) | NULL |
| metadata | jsonb | never contains secrets, tokens or full card numbers |
| created_at | ts | |

Indexes: `(user_id, created_at DESC)`, `(event, created_at)`. Application DB role gets `INSERT`/`SELECT` only.

### 3.17 `exchange_rates`

Global reference data, **not user-owned** (exception to rule 1).

| Column | Type | Notes |
|---|---|---|
| id | uuid | PK |
| base_currency, quote_currency | char(3) | |
| rate | numeric(20,10) | CK `> 0` |
| rate_date | date | |
| source | varchar(50) | |

UQ `(base_currency, quote_currency, rate_date)`; index `(rate_date)`.

---

## 4. ER diagram

```mermaid
erDiagram
    users ||--|| user_preferences : has
    users ||--o{ sessions : has
    users ||--o{ email_verification_tokens : has
    users ||--o{ password_reset_tokens : has
    users ||--o{ accounts : owns
    users ||--o{ categories : owns
    users ||--o{ tags : owns
    users ||--o{ transactions : owns
    users ||--o{ budgets : owns
    users ||--o{ recurring_rules : owns
    users ||--o{ attachments : owns
    users ||--o{ notifications : receives
    users ||--o{ import_jobs : runs
    users ||--o{ audit_logs : generates

    sessions |o--o| sessions : replaced_by
    categories |o--o{ categories : parent_of
    categories |o--o{ transactions : classifies
    categories |o--o{ budgets : limits

    transactions ||--|{ account_entries : posts
    accounts ||--o{ account_entries : moves
    transactions ||--o{ transaction_tags : labelled
    tags ||--o{ transaction_tags : applied
    transactions ||--o{ attachments : has

    recurring_rules ||--o{ transactions : generates
    accounts ||--o{ recurring_rules : source
    import_jobs ||--o{ import_rows : contains
    accounts ||--o{ import_jobs : target
    import_rows |o--o| transactions : becomes
```

`exchange_rates` is standalone reference data and has no relationships.

---

## 5. Worked examples (ledger and credit card)

Setup: `HDFC` (bank, opening 50,000.00), `Cash` (cash, opening 2,000.00), `Visa` (credit_card, opening 0, limit 1,00,000.00). Amounts shown in major units for readability; stored as minor units (paise).

| # | Event | Transaction | Entries | Resulting balances |
|---|---|---|---|---|
| 1 | **Expense**: 1,200 groceries from HDFC | `expense`, 1,200 | HDFC **-1,200** | HDFC 48,800 |
| 2 | **Income**: 30,000 salary into HDFC | `income`, 30,000 | HDFC **+30,000** | HDFC 78,800 |
| 3 | **Transfer**: 5,000 HDFC -> Cash | `transfer`, 5,000 (no category) | HDFC **-5,000**, Cash **+5,000** (same transaction) | HDFC 73,800; Cash 7,000 |
| 4 | **Card purchase**: 3,000 shopping on Visa | `expense`, 3,000 | Visa **-3,000** | Visa **-3,000** (owed 3,000; available 97,000) |
| 5 | **Card repayment**: 3,000 from HDFC | `transfer`, 3,000 | HDFC **-3,000**, Visa **+3,000** | HDFC 70,800; Visa **0** (owed 0) |
| 6 | **Refund**: 500 returned to Visa after purchase | `income` in category *Refunds* (or reversal of the original) | Visa **+500** | owed reduces by 500 |

Rules these examples establish:

* Purchases on a card are **expenses** (they count toward budgets and spending reports). Repayments are **transfers**, so paying the card bill is never counted as spending (no double counting).
* A refund is an `income` entry linked to the original purchase's category (or a void of the original if refunded in full on the same event); it raises the card's balance toward zero.
* Voiding example 1 sets the transaction to `voided`; its HDFC entry stops counting and HDFC returns to 50,000 + other posted entries.
* Net worth after example 5: HDFC 70,800 + Cash 7,000 + Visa 0 = 77,800.

---

## 6. Open items for later tasks

* Final column lists for `recurring_rules` template fields and `notifications.type` values are settled in their own tasks; constraints above are the minimum.
* RLS rollout (2.6) is scheduled after Task 5; the application role split should be set up with it.
* `pg_trgm` search index to be added with the transaction search task if needed.
