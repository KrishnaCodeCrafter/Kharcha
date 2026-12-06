# Email Service Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an email-sending layer (SMTP / console / in-memory senders, Jinja2 templates, Mailpit for local inspection) that Task 5's verification, reset and deletion flows will use.

**Architecture:** `app/core/email.py` defines the message type, sender interface, three senders and a failure-safe send helper; `app/core/email_render.py` renders HTML + text templates into an `EmailMessage`. Backend choice comes from settings (memory under test, SMTP/Mailpit in development). Nothing is wired into endpoints yet.

**Tech Stack:** Python 3.12, FastAPI settings via pydantic-settings, stdlib `smtplib`, Jinja2, pytest, Mailpit (Docker).

**Spec:** `docs/superpowers/specs/2026-12-06-email-service-design.md`

## Global Constraints

- Python `>=3.12`; ruff `line-length = 100` with rules `E,F,W,I,B,UP,S,ASYNC,SIM`; mypy `strict` on `app` and `tests`; pytest `asyncio_mode = "auto"`.
- Run all commands from `backend/` (Windows `cmd`) with `uv run ...`.
- Logs must never contain tokens, passwords or email bodies. The log redactor only masks extra-field *names* containing `password`, `token`, `secret`, `authorization`, `cookie`, `api_key`.
- Configuration only through env / `.env` (pydantic-settings); nothing secret hardcoded.
- CI runs `uv sync --frozen`: commit `uv.lock` with any dependency change.
- Work on branch `task-5`. Commit messages are conventional (`feat(email): ...`) and end with the trailers:
  `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` and
  `Claude-Session: https://claude.ai/code/session_011XznJSaDNhat9P3fsj4x6x`.

## Review Focus

- A recipient or subject containing CR/LF (`"a@b.com\r\nBcc: x@y.com"`) must be rejected before any SMTP connection (header injection). Pinned in Task 1.
- SMTP server down or timing out must not raise out of `send_email_safely`, and must log no body or token. Pinned in Task 1.
- Non-ASCII content (`₹`) must encode as UTF-8 in the SMTP message. Pinned in Task 1.
- `EMAIL_BACKEND=console` or `memory` in production must fail settings validation instead of silently dropping mail. Pinned in Task 1.
- A link containing `&`, quotes or `<script>` must be HTML-escaped in the HTML part and left raw in the text part. Pinned in Task 2.

---

## File Structure

| File | Responsibility |
|---|---|
| `backend/app/core/config.py` (modify) | Email/SMTP/frontend settings, backend resolution, production guard |
| `backend/app/core/email.py` (create) | `EmailMessage`, `EmailSender`, senders, `get_email_sender`, `send_email_safely`, `build_frontend_link` |
| `backend/app/core/email_render.py` (create) | `EmailTemplate`, `render_email` |
| `backend/app/core/email_templates/*.j2` (create) | `_layout.html.j2` plus `.html.j2` / `.txt.j2` for each of the five emails |
| `backend/tests/conftest.py` (modify) | `outbox` fixture |
| `backend/tests/test_email.py`, `backend/tests/test_email_render.py` (create) | Unit tests |
| `docker-compose.yml`, `.env.example`, `README.md` (modify) | Mailpit service, new variables, docs |

---

### Task 1: Settings and sender layer

**Files:**
- Modify: `backend/app/core/config.py`, `backend/tests/conftest.py`
- Create: `backend/app/core/email.py`
- Test: `backend/tests/test_email.py`

**Interfaces:**
- Produces (used by Tasks 2, 3 and Task 5 step 2):
  - `Settings` fields: `email_backend: Literal["smtp","console","memory"] | None = None`, `smtp_host: str = "localhost"`, `smtp_port: int = 1025`, `smtp_username: str | None = None`, `smtp_password: str | None = None`, `smtp_starttls: bool = False`, `email_from: str = "Expense Tracker <no-reply@expense-tracker.local>"`, `frontend_base_url: str = "http://localhost:4200"`, `app_name: str = "Expense Tracker"`; property `resolved_email_backend -> Literal["smtp","console","memory"]`.
  - `@dataclass(frozen=True) class EmailMessage: to: str; subject: str; html: str; text: str`
  - `class EmailSender(Protocol): async def send(self, message: EmailMessage) -> None`
  - `class InMemoryEmailSender` with `outbox: list[EmailMessage]` and `clear() -> None`; `class ConsoleEmailSender`; `class SmtpEmailSender(*, host: str, port: int, from_address: str, username: str | None = None, password: str | None = None, starttls: bool = False, timeout: float = 10.0)`
  - `get_email_sender() -> EmailSender` (`lru_cache`), `async send_email_safely(sender: EmailSender, message: EmailMessage) -> None`, `build_frontend_link(path: str, query: Mapping[str, str], *, base_url: str | None = None) -> str`
  - pytest fixture `outbox -> list[EmailMessage]` (cleared before and after each use).

- [ ] **Step 1: Add the `outbox` fixture to `tests/conftest.py`.** It gets `get_email_sender()`, asserts it is an `InMemoryEmailSender`, calls `clear()`, yields `sender.outbox`, then clears again.

- [ ] **Step 2: Write the failing tests in `tests/test_email.py`.** Use a small `_message(body="body", link="")` helper returning an `EmailMessage(to="u@example.com", subject="Subject", html=..., text=...)`. Tests and their key assertions:
  - `test_build_frontend_link_trims_slash_and_encodes_query`: `build_frontend_link("/auth/verify-email", {"token": "a+b&c"}, base_url="http://localhost:4200/") == "http://localhost:4200/auth/verify-email?token=a%2Bb%26c"`.
  - `test_in_memory_sender_records_and_clears`: after `send`, `outbox == [msg]`; after `clear()`, empty.
  - `test_get_email_sender_is_in_memory_under_test`: `isinstance(get_email_sender(), InMemoryEmailSender)`.
  - `test_console_sender_logs_recipient_and_subject_only` (caplog at INFO): message body contains `SECRET-TOKEN-123`; logs contain `u@example.com` and `Subject`, never `SECRET-TOKEN-123`.
  - `test_smtp_sender_builds_utf8_multipart_message`: monkeypatch `app.core.email.smtplib.SMTP` with a `FakeSMTP(host, port, timeout)` context-manager class that records `starttls`, `login`, `send_message` calls. With `body="Total ₹1,000"`, `starttls=True`, username/password set: exactly one message sent; headers `From`, `To`, `Subject` match; it has a `text/plain` and a `text/html` part; the text part decodes to contain `₹1,000`; `starttls` and `login` were each called once; constructed with `timeout=10.0`.
  - `test_smtp_sender_skips_starttls_and_login_when_not_configured`: neither is called.
  - `test_smtp_sender_rejects_header_injection`: `to="a@b.com\r\nBcc: x@y.com"` raises `ValueError` and `FakeSMTP` is never constructed.
  - `test_send_email_safely_swallows_failures_without_leaking` (caplog): a sender whose `send` raises `ConnectionRefusedError`; no exception escapes; logs contain `email send failed`, `ConnectionRefusedError` and the recipient; never the body or `SECRET-TOKEN-123`.
  - `test_send_email_safely_passes_through_success`: message lands in an `InMemoryEmailSender`.
  - `test_backend_resolution`: `Settings(environment="test").resolved_email_backend == "memory"`; `"development"` and `"production"` resolve to `"smtp"`; an explicit `email_backend="console"` is respected in development.
  - `test_production_rejects_console_and_memory_backends`: `Settings(environment="production", email_backend=<each>)` raises `ValueError` (pydantic's `ValidationError` subclasses it).

- [ ] **Step 3: Run `uv run pytest tests/test_email.py -v`.** Expected: FAIL (collection error, `app.core.email` does not exist).

- [ ] **Step 4: Add the settings fields, the `resolved_email_backend` property and a `model_validator(mode="after")` to `config.py`** that raises `ValueError` when `environment == "production"` and `email_backend in {"console", "memory"}`. Follow the existing `_reject_wildcard_cors` validator.

- [ ] **Step 5: Implement `app/core/email.py`** with the signatures above. Approach notes:
  - `SmtpEmailSender.send` builds a stdlib `email.message.EmailMessage` (import it as `MimeMessage` to avoid confusion with ours): headers first (this is what raises `ValueError` on CR/LF), `set_content(text)`, `add_alternative(html, subtype="html")`; then runs the blocking `smtplib.SMTP(host, port, timeout=timeout)` block (optional `starttls` with `ssl.create_default_context()`, optional `login`, `send_message`) in `asyncio.to_thread`. Refer to it as `smtplib.SMTP` through the module (`import smtplib`) so the test's monkeypatch applies.
  - `ConsoleEmailSender` and `send_email_safely` log through `logging.getLogger("app.email")` using extra fields `email_to`, `email_subject` and (failure only) `error_type`. They never log `html` or `text`.
  - `send_email_safely` catches `Exception`, logs `"email send failed"` at ERROR with no `exc_info`, and returns.
  - `get_email_sender` picks the implementation from `get_settings().resolved_email_backend`.
  - `build_frontend_link` defaults `base_url` to `get_settings().frontend_base_url`, strips a trailing `/`, and uses `urllib.parse.urlencode`.

- [ ] **Step 6: Run `uv run pytest tests/test_email.py -v`, then `uv run ruff check . && uv run ruff format --check . && uv run mypy`.** Expected: all tests PASS; ruff and mypy clean.

- [ ] **Step 7: Commit** `backend/app/core/config.py backend/app/core/email.py backend/tests/conftest.py backend/tests/test_email.py` as `feat(email): add sender layer with SMTP, console and in-memory backends` (with the trailers).

---

### Task 2: Templates and rendering

**Files:**
- Modify: `backend/pyproject.toml`, `backend/uv.lock` (via `uv add jinja2`)
- Create: `backend/app/core/email_render.py`, `backend/app/core/email_templates/_layout.html.j2`, and `{verify_email,already_registered,reset_password,password_changed,deletion_requested}.{html,txt}.j2`
- Test: `backend/tests/test_email_render.py`

**Interfaces:**
- Consumes: `EmailMessage` from `app.core.email`; `get_settings().app_name`.
- Produces: `class EmailTemplate(StrEnum)` with members `VERIFY_EMAIL`, `ALREADY_REGISTERED`, `RESET_PASSWORD`, `PASSWORD_CHANGED`, `DELETION_REQUESTED`; `render_email(template: EmailTemplate, *, to: str, link: str | None = None, expires_in: str | None = None) -> EmailMessage`.

Pinned subjects: `VERIFY_EMAIL` "Verify your email address", `ALREADY_REGISTERED` "You already have an account", `RESET_PASSWORD` "Reset your password", `PASSWORD_CHANGED` "Your password was changed", `DELETION_REQUESTED` "Account deletion requested". `link` is required for `VERIFY_EMAIL`, `RESET_PASSWORD` and `DELETION_REQUESTED` (the cancel link); optional for `ALREADY_REGISTERED` (sign-in link); unused for `PASSWORD_CHANGED`.

- [ ] **Step 1: Write the failing tests in `tests/test_email_render.py`:**
  - `test_each_template_renders_subject_and_both_parts` (parametrized over all five, with `link="https://app.test/x?token=abc"`, `expires_in="24 hours"`): `message.to == "u@example.com"`; `message.subject` equals the pinned subject; `message.html` and `message.text` are non-empty and contain `"Expense Tracker"`.
  - `test_link_templates_include_link_in_both_parts` (parametrized over `VERIFY_EMAIL`, `RESET_PASSWORD`, `DELETION_REQUESTED`): the text part contains the raw link; the html part contains `href="https://app.test/x?token=abc"`.
  - `test_expires_in_is_shown`: text contains `"24 hours"` when given.
  - `test_html_is_autoescaped_but_text_is_raw`: with `link='https://x.test/?a=1&b="><script>alert(1)</script>'`, html does not contain `<script>` and contains `&amp;` and `&gt;&lt;script&gt;`; text contains the link exactly.
  - `test_link_required_templates_raise_without_link` (the three required ones): `pytest.raises(ValueError)`.
  - `test_password_changed_renders_without_link`: renders, and its text contains no `http`.

- [ ] **Step 2: Run `uv run pytest tests/test_email_render.py -v`.** Expected: FAIL (module not found).

- [ ] **Step 3: Run `uv add jinja2`** and confirm `pyproject.toml` and `uv.lock` changed.

- [ ] **Step 4: Implement `email_render.py`.** One Jinja `Environment` with `FileSystemLoader(Path(__file__).parent / "email_templates")`, `autoescape=lambda name: bool(name) and name.endswith(".html.j2")`, `StrictUndefined`. `render_email` raises `ValueError` if a link-required template gets `link=None`, then renders `<name>.html.j2` and `<name>.txt.j2` with context `app_name`, `link`, `expires_in`, and returns an `EmailMessage` with the pinned subject (kept in a module-level dict).

- [ ] **Step 5: Write the ten templates plus the layout.** The HTML templates extend `_layout.html.j2` (header with `app_name`, content block, footer line "If you didn't expect this email, you can ignore it."). Each content block has one short paragraph, the link as `<a href="{{ link }}">` when present, and `This link expires in {{ expires_in }}.` when given. Text versions carry the same content with the raw link on its own line. Wording is the builder's choice within these elements.

- [ ] **Step 6: Run `uv run pytest tests/test_email_render.py tests/test_email.py -v`, then ruff (check and format check) and mypy.** Expected: all PASS, tools clean.

- [ ] **Step 7: Commit** the new files plus `pyproject.toml` and `uv.lock` as `feat(email): add Jinja2 templates and renderer` (with the trailers).

---

### Task 3: Mailpit, configuration docs and smoke check

**Files:**
- Modify: `docker-compose.yml`, `.env.example`, `README.md`

**Interfaces:**
- Consumes: `get_email_sender`, `render_email`, `EmailTemplate` from Tasks 1-2.
- Produces: a `mailpit` Compose service (SMTP `127.0.0.1:1025`, UI `127.0.0.1:8025`) and documented env variables.

- [ ] **Step 1: Add a `mailpit` service to `docker-compose.yml`.** Image `axllent/mailpit`, `restart: unless-stopped`, ports `127.0.0.1:${MAILPIT_SMTP_PORT:-1025}:1025` and `127.0.0.1:${MAILPIT_UI_PORT:-8025}:8025`, a healthcheck using the image's `readyz` command (match the style of the existing services' healthchecks).

- [ ] **Step 2: Document the variables in `.env.example`:** `EMAIL_BACKEND` (commented; unset = smtp in development, memory under test), `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_STARTTLS`, `EMAIL_FROM`, `FRONTEND_BASE_URL`, `APP_NAME`, `MAILPIT_SMTP_PORT`, `MAILPIT_UI_PORT`.

- [ ] **Step 3: Add an "Email (Task 5)" section to `README.md`:** backend selection rules, the Mailpit URLs, the production restriction, and the rule that emails are never logged with bodies.

- [ ] **Step 4: Start Mailpit.** Run `docker compose up -d --wait mailpit` from the repo root. Expected: the container reports healthy.

- [ ] **Step 5: Smoke test through the real SMTP path.** From `backend/`:
  `uv run python -c "import asyncio; from app.core.email import get_email_sender; from app.core.email_render import EmailTemplate, render_email; asyncio.run(get_email_sender().send(render_email(EmailTemplate.VERIFY_EMAIL, to='smoke@example.com', link='http://localhost:4200/auth/verify-email?token=smoke', expires_in='24 hours')))"`
  then `curl -s http://127.0.0.1:8025/api/v1/messages`. Expected: JSON with `"total":1` and the subject `Verify your email address`. Clean up with `curl -s -X DELETE http://127.0.0.1:8025/api/v1/messages`.

- [ ] **Step 6: Run the full verification:** `uv run ruff check . && uv run ruff format --check . && uv run mypy`, then `uv run pytest -q`. Expected: ruff and mypy clean; all tests pass (the 120 existing plus the new email tests).

- [ ] **Step 7: Commit** `docker-compose.yml .env.example README.md` as `chore(email): add Mailpit and document email configuration` (with the trailers).
