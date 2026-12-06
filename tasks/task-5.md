# Task 5 — Email Verification, Password Reset, Password Change, Optional Google OAuth

**Phase:** 1 — Foundation and Authentication
**Plan reference:** Module 1 (features and implementation details)
**Depends on:** Task 4
**Estimated effort:** 1.5–2 days

---

## 1. Goal

Complete the account lifecycle: verify email ownership, allow safe password recovery, allow password changes, handle account-deletion requests, and (optionally) support Google sign-in.

## 2. Scope

**In scope**
- Email sending abstraction (console/mailhog in dev, SMTP/provider in prod).
- Email verification flow with time-limited, single-use tokens.
- Forgot/reset password flow.
- Change password (authenticated).
- Account deletion request (initiation + cooldown design).
- Optional: Google OAuth login.

**Out of scope**
- Notifications UI (Task 19).
- Frontend pages (Task 7 — consumes these endpoints).

## 3. Detailed Steps

### 3.1 Email service (`app/core/email.py`)
- Define an `EmailSender` interface with `send(to, subject, html, text)`.
- Dev implementation: log to console or send to **MailHog/Mailpit** (add to Docker Compose).
- Prod implementation: SMTP or provider API, configured via env variables.
- Use templated emails (Jinja2) for verification, reset, password-changed, and new-device notices.
- Send emails through a background task (FastAPI `BackgroundTasks` now; Celery in Task 18) so requests do not block.

### 3.2 Email verification
1. On registration, generate a random token (`secrets.token_urlsafe(32)`); store **only its hash** in `email_verification_tokens` with `expires_at` (e.g., 24h) and `used_at`.
2. Email contains a link to the frontend `/auth/verify-email?token=...`.
3. `POST /auth/verify-email` consumes the token: checks hash, expiry, unused → sets `is_email_verified = true`, `email_verified_at`, marks token used.
4. `POST /auth/resend-verification` with rate limiting; invalidates earlier unused tokens.
5. **Policy (decided): unverified users are blocked until verified.** They never get a session.
   - `POST /auth/login`: check credentials first (rate limit and lockout still apply). Wrong password or unknown email → the same generic 401 as before. Correct password but unverified → **no session, no cookies**, return `403` with code `email_not_verified`. This only happens after a correct password, so it does not reveal whether an email is registered.
   - `POST /auth/refresh` also rejects unverified users.
   - Because unverified users never hold a session, `get_current_user` only ever sees verified users. Remove or alias `get_current_verified_user` from Task 4 §3.4.
   - `POST /auth/resend-verification` is **unauthenticated** (takes an email), always returns the same generic response, and is rate-limited by IP and email. It is how a blocked user gets a new link.
   - Update the Task 4 register message: it must no longer say "You can now sign in". Use wording like "If this email can be registered, check your inbox to verify it."
   - Duplicate registration: send an "you already have an account" email instead of a verification link, keeping the response non-enumerating.
   - Google OAuth users start verified and skip the block.
   - Update the Task 4 tests: add a helper/fixture that creates a verified user, and use it in the register → login → `/users/me` and refresh/logout tests.

### 3.3 Password reset
1. `POST /auth/forgot-password` with email → always return the same generic response; if the user exists, create a reset token (hash stored, expiry 30–60 min, single-use) and send the email.
2. `POST /auth/reset-password` with token + new password → validate, apply password policy, update hash, mark token used, **revoke all sessions** for the user, send "password changed" notification email.
3. Rate-limit both endpoints by IP and email.

### 3.4 Change password (authenticated)
- `POST /users/me/password` requires current password + new password.
- On success: revoke all other sessions (keep current optionally), emit security notification (Task 19) and audit event (Task 23).

### 3.5 Account deletion request
- `POST /users/me/delete-request` requires password re-entry.
- Set `status = pending_deletion`, record `deletion_requested_at`, send confirmation email, allow cancellation within a grace period (e.g., 7 days).
- Scheduled hard-delete/anonymization job is implemented in Task 23; here define the state machine and endpoints (`request`, `cancel`).
- Document what data is deleted vs retained (e.g., audit logs of deletion event).

### 3.6 Optional: Google OAuth
- Authorization-code flow with PKCE; validate `state` and ID token (issuer, audience, expiry).
- Link by verified Google email + `google_sub`; if an email/password account already exists, require explicit linking after authentication to avoid account takeover.
- Google users start with a verified email; they can set a password later.

## 4. Acceptance Criteria
- [ ] Verification link works once, expires after TTL, and cannot be reused.
- [ ] Unverified users cannot get a session: login with a correct password returns 403 `email_not_verified` and sets no cookies; wrong password/unknown email still return the generic 401.
- [ ] Resend-verification works without login, is rate-limited, and gives the same response for known and unknown emails.
- [ ] Register message no longer implies the user can sign in immediately.
- [ ] Reset link works once, expires, and revokes all sessions after use.
- [ ] Forgot-password does not reveal whether an email is registered.
- [ ] Tokens are stored hashed; plain tokens only exist in the email.
- [ ] Changing password requires the current password and revokes other sessions.
- [ ] Deletion request sets `pending_deletion`, can be cancelled, and blocks login behavior as documented.
- [ ] (Optional) Google login creates/links account safely.

## 5. Tests (Pytest)
- Verify: valid, expired, reused, tampered tokens.
- Unverified login: correct password → 403 and no session row/cookies; wrong password → same 401 as unknown email; verifying then logging in succeeds.
- Unverified user cannot refresh.
- Resend-verification: old unused tokens invalidated, generic response for unknown email.
- Reset: valid, expired, reused, session revocation, generic responses.
- Password change with wrong current password.
- Rate limiting on resend/forgot endpoints.
- Deletion request/cancel state transitions.
- Email sender mocked; assert content contains a link but logs never contain the token.

## 6. Deliverables
- Email service + templates, verification/reset/change/deletion endpoints, token tables in use, tests.

## 7. Notes and Pitfalls
- Always invalidate old tokens when issuing new ones of the same type.
- Do not leak token values in logs, error messages, or analytics URLs.
- Account-linking via email alone is a known takeover vector — require authentication before linking.
