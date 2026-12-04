# Task 4 — Authentication Backend: Registration, Login, Tokens

**Phase:** 1 — Foundation and Authentication
**Plan reference:** Module 1, Section 9 step 4
**Depends on:** Tasks 2, 3
**Estimated effort:** 2–3 days

---

## 1. Goal

Implement secure email/password authentication with short-lived JWT access tokens and rotating refresh tokens delivered through HttpOnly cookies, including reuse detection, rate limiting, and CSRF protection.

## 2. Scope

**In scope**
- Registration, login, logout, logout-all, refresh, `GET /me`.
- Argon2id password hashing.
- JWT access tokens; rotating refresh tokens with hash storage and reuse detection.
- Rate limiting and account lockout on auth endpoints.
- CSRF protection for cookie-based endpoints.
- Reusable `get_current_user` dependency.

**Out of scope**
- Email verification and password reset (Task 5).
- Session/device list UI and preferences endpoints (Task 6).
- Google OAuth (optional, Task 5).

## 3. Detailed Steps

### 3.1 Password hashing (`app/core/security.py`)
- Use `argon2-cffi` `PasswordHasher` (Argon2id) with documented parameters (time cost, memory cost, parallelism).
- Implement `hash_password`, `verify_password`, and `needs_rehash` (rehash on login when parameters change).
- Enforce password policy: minimum length 10–12, reject extremely common passwords, maximum length cap (e.g., 128) to avoid DoS.

### 3.2 Token design
**Access token (JWT)**
- Lifetime: ~10–15 minutes.
- Claims: `sub` (user id), `sid` (session id), `iat`, `exp`, `jti`, `type=access`.
- Signed with a strong secret (HS256) or key pair (RS256/EdDSA); secret loaded from env.
- Sent in the `Authorization: Bearer` header **or** an HttpOnly cookie (decide; document trade-offs).

**Refresh token**
- Opaque, cryptographically random (`secrets.token_urlsafe(48)`), **not** a JWT.
- Stored **hashed** (SHA-256) in `sessions.refresh_token_hash`.
- Delivered in a cookie: `HttpOnly; Secure; SameSite=Lax/Strict; Path=/api/v1/auth`.
- Lifetime: e.g., 14–30 days with absolute maximum session age.

**Rotation and reuse detection**
1. On `POST /auth/refresh`: look up session by hash.
2. If valid → create a new session row/refresh token in the same `token_family_id`, mark the old one revoked with `replaced_by_session_id`.
3. If the presented token is already revoked/rotated → **reuse detected** → revoke the entire token family (all related sessions) and return 401.
4. Expired or unknown tokens → 401, no new session created.

### 3.3 Endpoints (`app/modules/auth/router.py`)
| Method | Path | Behavior |
|---|---|---|
| POST | `/auth/register` | Validate, hash password, create user + default preferences, send verification email (Task 5). Generic response; do not reveal whether the email exists. |
| POST | `/auth/login` | Verify credentials, create session, set refresh cookie, return access token. Uniform error message and timing for wrong email vs wrong password. |
| POST | `/auth/refresh` | Rotate refresh token as above. |
| POST | `/auth/logout` | Revoke current session, clear cookie. |
| POST | `/auth/logout-all` | Revoke all of the user's sessions. |
| GET | `/users/me` | Return current user profile. |

Capture `user_agent` and IP on session creation for later device management.

### 3.4 Current-user dependency
- `get_current_user` validates the access token, checks that the session (`sid`) is not revoked, loads the user, and rejects disabled/pending-deletion users.
- **Never accept a user ID from the client as proof of ownership** (plan rule). All handlers derive the user from this dependency only.
- Provide `get_current_verified_user` for endpoints requiring a verified email (decide which endpoints need it).

### 3.5 Rate limiting and lockout
- Add rate limiting (e.g., `slowapi` or Redis-based) to register, login, refresh, and later password-reset endpoints. Key by IP and by email for login.
- Account lockout/backoff after N failed attempts (`failed_login_count`, `locked_until`); keep messages generic.

### 3.6 CSRF protection
Because the refresh token lives in a cookie:
- Use `SameSite` cookies plus a **double-submit CSRF token** or a custom required header (e.g., `X-CSRF-Token`) on `/auth/refresh` and `/auth/logout`.
- Validate `Origin`/`Referer` for state-changing cookie-authenticated requests.
- Document the chosen scheme for the frontend (Task 7).

### 3.7 Audit hooks (placeholders)
Emit internal events for register/login/logout/failed login so Task 23 can persist them in `audit_logs`.

## 4. Acceptance Criteria
- [ ] Register creates user + preferences; duplicate email returns a safe, non-enumerating response.
- [ ] Login returns an access token and sets an HttpOnly, Secure, SameSite refresh cookie.
- [ ] Refresh rotates the token; the old token is revoked.
- [ ] Replaying a rotated refresh token revokes the whole family and returns 401.
- [ ] Expired refresh tokens cannot create new sessions.
- [ ] Raw refresh tokens never appear in the database or logs (DB contains hashes only).
- [ ] Rate limit returns 429 after the configured threshold.
- [ ] CSRF-less cookie requests are rejected.
- [ ] Protected route without/with invalid token returns 401.

## 5. Tests (Pytest)
- Password hashing/verification/rehash.
- Register → login → `/users/me` happy path.
- Wrong password / unknown email produce identical responses.
- Token rotation, reuse detection, expiry, revoked session.
- Rate limiting and lockout.
- CSRF rejection.
- Log capture test: assert passwords/tokens never appear in logs.

## 6. Deliverables
- `core/security.py`, `modules/auth/*`, `get_current_user` dependency, migrations (if schema tweaks), full auth test suite.

## 7. Notes and Pitfalls
- Return the same error and similar response time for unknown email and wrong password.
- Keep access tokens short-lived; revocation of access tokens relies on the `sid` session check.
- Do not put sensitive data in JWT claims.
