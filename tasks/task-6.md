# Task 6 — User Preferences, Session Management and Tenant Isolation

**Phase:** 1 — Foundation and Authentication
**Plan reference:** Module 1 (preferences, sessions), Section 4 (ownership rules), Section 9 step 4
**Depends on:** Tasks 4, 5
**Estimated effort:** 1.5–2 days

---

## 1. Goal

Finish Phase 1 on the backend: user preferences, device/session management, and — most importantly — a **tenant isolation foundation** that every later module will reuse so that no user can ever read or modify another user's data.

## 2. Scope

**In scope**
- Profile and preferences endpoints.
- Session/device list and revocation endpoints.
- Ownership-enforcing data-access pattern.
- Optional PostgreSQL Row-Level Security (RLS).
- Isolation test harness reusable by later tasks.

**Out of scope**
- Frontend screens (Task 7).

## 3. Detailed Steps

### 3.1 Profile and preferences
- `GET /users/me`, `PATCH /users/me` (display name, etc.).
- `GET/PUT /users/me/preferences`: `currency` (ISO 4217 validated), `timezone` (valid IANA name via `zoneinfo`), `date_format`, `locale`.
- Validate and reject unknown timezone/currency values.
- Create a reusable `get_user_timezone` dependency/helper — used by analytics and budgets later (timestamps stored in UTC, period boundaries computed in the user's timezone).

### 3.2 Session and device management
- `GET /users/me/sessions` → list active sessions: device label (parsed from user agent), IP (consider masking), created, last used, `is_current` flag.
- `DELETE /users/me/sessions/{session_id}` → revoke a specific session (only if it belongs to the current user — return 404 otherwise, not 403).
- Reuse existing `logout-all` for "revoke all other sessions".
- Update `last_used_at` on refresh.
- Detect **new device login** (unfamiliar user agent/IP fingerprint) and emit a security event for Task 19.

### 3.3 Tenant isolation architecture
This is the most important part of this task.

**Application-level rules**
1. Every repository method for a user-owned resource **requires** `user_id` as an explicit argument and includes it in the `WHERE` clause. A valid record ID alone must never return data.
2. Create a base repository class, e.g. `UserScopedRepository[T]`, with `get(user_id, id)`, `list(user_id, filters)`, `create(user_id, data)`, `update(user_id, id, data)`, `delete(user_id, id)`. Concrete repositories inherit from it so isolation is the default, not an afterthought.
3. Return **404** (not 403) for resources owned by other users to avoid leaking existence.
4. Service functions receive the user from `get_current_user` only; request bodies must never contain `user_id` for ownership (strip/ignore it in schemas).
5. When a request references another resource (e.g., `account_id` on a transaction), verify that referenced resource also belongs to the same user.

**Database-level defense (recommended)**
- Enable PostgreSQL **Row-Level Security** on user-owned tables as defense in depth:
  - Policy: `USING (user_id = current_setting('app.current_user_id')::uuid)`.
  - Set it per request/transaction: `SET LOCAL app.current_user_id = '<uuid>'` inside the DB dependency after authentication.
  - Use a dedicated non-superuser application DB role (superusers bypass RLS). Use `FORCE ROW LEVEL SECURITY` where appropriate.
- If RLS is deferred, record this decision in `docs/database-schema.md` with reasons.

### 3.4 Reusable isolation test harness
Create `tests/isolation/` utilities:
- Fixtures `user_a`, `user_b` with authenticated clients.
- A helper `assert_cross_tenant_denied(resource_factory, endpoints)` that creates a resource as A and verifies B gets 404 on GET/PATCH/DELETE and does not see it in lists.
- Document in `tests/README.md` that **every new user-owned module must register itself with this harness**.

### 3.5 Account export/anonymization hooks (placeholder)
Define an interface (`UserDataProvider`) each module can implement later so full data export and account deletion (Task 23) can enumerate that module's data.

## 4. Acceptance Criteria
- [ ] Preferences can be read and updated; invalid timezone/currency rejected.
- [ ] Users can list their sessions, see the current one marked, and revoke others.
- [ ] Revoking a session invalidates its refresh token and access token (via `sid` check).
- [ ] Attempting to revoke another user's session returns 404.
- [ ] `UserScopedRepository` exists and is used by the sessions repository.
- [ ] (If RLS adopted) Direct SQL as the app role without `app.current_user_id` returns no rows.
- [ ] Isolation test harness exists with at least one passing example.

## 5. Tests (Pytest)
- Preference validation (valid/invalid timezone/currency).
- Sessions list/revoke, including cross-user attempt.
- New-device detection event emitted.
- RLS behavior test (if enabled).
- Harness example: User B cannot access User A's session.

## 6. Deliverables
- Preferences + sessions endpoints, `UserScopedRepository`, optional RLS migration, isolation test utilities, documentation of the tenant isolation policy.

## 7. Notes and Pitfalls
- Retrofitting isolation after building many modules is error-prone — this task exists so every later repository starts scoped.
- Beware of background jobs and admin scripts: they bypass request context, so they must set the user context explicitly.
- Mark Phase 1 backend milestone: *"A secure multi-user application with protected routes"* once Task 7 is done too.
