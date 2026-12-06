"""Tests for the email layer (Task 5, step 1). No database needed."""

import logging
import ssl
from email.message import EmailMessage as MimeMessage
from typing import Any, ClassVar

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.email import (
    ConsoleEmailSender,
    EmailMessage,
    InMemoryEmailSender,
    SmtpEmailSender,
    build_frontend_link,
    get_email_sender,
    send_email_safely,
)

SECRET = "SECRET-TOKEN-123"


def _message(
    *, to: str = "u@example.com", text: str = "body", html: str = "<p>body</p>"
) -> EmailMessage:
    return EmailMessage(to=to, subject="Subject", html=html, text=text)


def _settings(**overrides: Any) -> Settings:
    return Settings(database_url="postgresql+asyncpg://u:p@h/db", jwt_secret="x" * 32, **overrides)


def _logged(caplog: pytest.LogCaptureFixture) -> str:
    return "\n".join(
        record.getMessage() + " " + " ".join(str(v) for v in record.__dict__.values())
        for record in caplog.records
    )


class FakeSMTP:
    """Stands in for ``smtplib.SMTP`` and records what the sender does with it."""

    instances: ClassVar[list["FakeSMTP"]] = []

    def __init__(self, host: str, port: int, timeout: float) -> None:
        self.host, self.port, self.timeout = host, port, timeout
        self.starttls_calls = 0
        self.login_args: list[tuple[str, str]] = []
        self.sent: list[MimeMessage] = []
        FakeSMTP.instances.append(self)

    def __enter__(self) -> "FakeSMTP":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def starttls(self, *, context: ssl.SSLContext) -> None:
        self.starttls_calls += 1

    def login(self, user: str, password: str) -> None:
        self.login_args.append((user, password))

    def send_message(self, msg: MimeMessage) -> None:
        self.sent.append(msg)


@pytest.fixture
def fake_smtp(monkeypatch: pytest.MonkeyPatch) -> type[FakeSMTP]:
    FakeSMTP.instances.clear()
    monkeypatch.setattr("app.core.email.smtplib.SMTP", FakeSMTP)
    return FakeSMTP


# ---- links ---------------------------------------------------------------------------


def test_build_frontend_link_trims_slash_and_encodes_query() -> None:
    link = build_frontend_link(
        "/auth/verify-email", {"token": "a+b&c"}, base_url="http://localhost:4200/"
    )
    assert link == "http://localhost:4200/auth/verify-email?token=a%2Bb%26c"


# ---- in-memory and console senders ---------------------------------------------------


async def test_in_memory_sender_records_and_clears() -> None:
    sender = InMemoryEmailSender()
    msg = _message()
    await sender.send(msg)
    assert sender.outbox == [msg]
    sender.clear()
    assert sender.outbox == []


def test_get_email_sender_is_in_memory_under_test() -> None:
    assert isinstance(get_email_sender(), InMemoryEmailSender)


async def test_console_sender_logs_recipient_and_subject_only(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    msg = _message(text=f"https://app.test/x?token={SECRET}", html=f"<a href='?t={SECRET}'>x</a>")
    await ConsoleEmailSender().send(msg)
    logged = _logged(caplog)
    assert "u@example.com" in logged
    assert "Subject" in logged
    assert SECRET not in logged


# ---- SMTP sender ---------------------------------------------------------------------


async def test_smtp_sender_builds_utf8_multipart_message(fake_smtp: type[FakeSMTP]) -> None:
    sender = SmtpEmailSender(
        host="smtp.test",
        port=2525,
        from_address="App <no-reply@app.test>",
        username="user",
        password="pw",
        starttls=True,
    )
    await sender.send(_message(text="Total ₹1,000", html="<p>Total ₹1,000</p>"))

    smtp = fake_smtp.instances[0]
    assert (smtp.host, smtp.port, smtp.timeout) == ("smtp.test", 2525, 10.0)
    assert smtp.starttls_calls == 1
    assert smtp.login_args == [("user", "pw")]
    assert len(smtp.sent) == 1

    msg = smtp.sent[0]
    assert msg["From"] == "App <no-reply@app.test>"
    assert msg["To"] == "u@example.com"
    assert msg["Subject"] == "Subject"
    plain = msg.get_body(preferencelist=("plain",))
    html = msg.get_body(preferencelist=("html",))
    assert plain is not None
    assert html is not None
    assert "₹1,000" in plain.get_content()
    assert "₹1,000" in html.get_content()
    assert plain.get_content_charset() == "utf-8"


async def test_smtp_sender_skips_starttls_and_login_when_not_configured(
    fake_smtp: type[FakeSMTP],
) -> None:
    sender = SmtpEmailSender(host="smtp.test", port=2525, from_address="no-reply@app.test")
    await sender.send(_message())
    smtp = fake_smtp.instances[0]
    assert smtp.starttls_calls == 0
    assert smtp.login_args == []
    assert len(smtp.sent) == 1


async def test_smtp_sender_rejects_header_injection(fake_smtp: type[FakeSMTP]) -> None:
    sender = SmtpEmailSender(host="smtp.test", port=2525, from_address="no-reply@app.test")
    with pytest.raises(ValueError, match="linefeed|carriage"):
        await sender.send(_message(to="a@b.com\r\nBcc: x@y.com"))
    assert fake_smtp.instances == []  # rejected before any connection was made


# ---- failure-safe sending ------------------------------------------------------------


class _FailingSender:
    async def send(self, message: EmailMessage) -> None:
        raise ConnectionRefusedError(f"cannot send {SECRET}")


async def test_send_email_safely_swallows_failures_without_leaking(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    await send_email_safely(_FailingSender(), _message(text=f"?token={SECRET}"))
    logged = _logged(caplog)
    assert "email send failed" in logged
    assert "ConnectionRefusedError" in logged
    assert "u@example.com" in logged
    assert SECRET not in logged  # neither the body nor the exception text is logged


async def test_send_email_safely_passes_through_success() -> None:
    sender = InMemoryEmailSender()
    msg = _message()
    await send_email_safely(sender, msg)
    assert sender.outbox == [msg]


# ---- settings ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("environment", "expected"),
    [("test", "memory"), ("development", "smtp"), ("production", "smtp")],
)
def test_backend_resolution_defaults(environment: str, expected: str) -> None:
    settings = _settings(environment=environment, email_backend=None)
    assert settings.resolved_email_backend == expected


def test_explicit_backend_is_respected_in_development() -> None:
    settings = _settings(environment="development", email_backend="console")
    assert settings.resolved_email_backend == "console"


@pytest.mark.parametrize("backend", ["console", "memory"])
def test_production_rejects_console_and_memory_backends(backend: str) -> None:
    with pytest.raises(ValidationError):
        _settings(environment="production", email_backend=backend)


def test_production_allows_smtp_backend() -> None:
    assert _settings(environment="production", email_backend="smtp").resolved_email_backend == (
        "smtp"
    )
