# Email Service — Design (Task 5, step 1)

**Status:** approved by the project owner in conversation, 2026-12-06.
**Scope:** the email layer only. Wiring it into endpoints is Task 5 step 2.

## Intent and why

Every Task 5 flow (email verification, "you already have an account", password reset,
password-changed notice, account-deletion confirmation) has to send email. One small layer
means those flows never touch SMTP, and it is safe by default: token links never reach the
logs, a failed send never changes an API response, and emails can be inspected locally.

## Goals
- An `EmailSender` interface with SMTP, console and in-memory implementations.
- Jinja2 templates (HTML + plain text) for the five emails above.
- Mailpit in Docker Compose so developers can read sent mail.
- A `FRONTEND_BASE_URL` setting and a link builder for verify/reset/cancel links.

## Non-goals
- Endpoint wiring, `BackgroundTasks` usage, and the token tables' services (step 2+).
- Celery (Task 18), a provider API sender (production, later), the new-device email (Task 19).
- Google OAuth (deferred until the frontend exists).

## Anti-goals (failure even if it "works")
- An email failure that changes or delays an API response, or reveals whether an account exists.
- A token or email body appearing in any log line.
- Production silently dropping mail because a dev-only backend is selected.

## Constraints
- The log redactor (`app/core/logging.py`) masks only *field names* containing `password`,
  `token`, `secret`, `authorization`, `cookie`, `api_key`. It cannot protect message text.
- Services own `commit()`; callers send email only after the commit succeeds.
- No new async SMTP dependency; Jinja2 is the only new dependency.

## Approaches considered
| Approach | Trade-off | Verdict |
|---|---|---|
| A. stdlib `smtplib` in `asyncio.to_thread` | No new dependency; blocking call runs off the event loop | **Chosen** (builder's call) |
| B. `aiosmtplib` | Native async, but an extra dependency for no real gain here | Rejected |
| C. Provider HTTP API | Needed for production deliverability, not for dev | Deferred |
| Console sender that logs the full body | Convenient, but leaks tokens into logs | Rejected; console logs recipient and subject only |

## Decisions
- **Module:** `app/core/email.py` holds `EmailMessage`, `EmailSender`, the three senders,
  `get_email_sender()`, `send_email_safely()` and `build_frontend_link()`. Rendering lives in
  `app/core/email_render.py` with templates in `app/core/email_templates/`.
- **Backend selection:** `EMAIL_BACKEND` = `smtp` | `console` | `memory`. Unset resolves to
  `memory` when `ENVIRONMENT=test`, otherwise `smtp` (Mailpit in development). Settings reject
  `console`/`memory` in production.
- **Failures:** `send_email_safely()` swallows and logs only recipient, subject and exception
  type. SMTP uses a 10 s timeout. CR/LF in any header value is rejected before connecting.
- **Mailpit:** SMTP on `127.0.0.1:1025`, inbox UI on `127.0.0.1:8025`.
- **Templates:** `verify_email`, `already_registered`, `reset_password`, `password_changed`,
  `deletion_requested`; HTML is autoescaped, text is not.
- **Settings:** `email_backend`, `smtp_host`, `smtp_port`, `smtp_username`, `smtp_password`,
  `smtp_starttls`, `email_from`, `frontend_base_url`, `app_name`.

## Left to the builder
Email copy and HTML styling, the Mailpit healthcheck form, and exact log message wording.
