"""Email sending layer (Task 5).

Every account flow (verification, password reset, password changed, deletion) sends mail
through an ``EmailSender``, so none of them touches SMTP directly.

Safety properties
-----------------
* **No secrets in logs.** The log redactor only masks extra-field *names*; it cannot clean
  message text. So senders and ``send_email_safely`` log recipient and subject only, never
  the body (verification/reset/cancel links carry live tokens) and never exception text.
* **Failures never reach the caller's response.** ``send_email_safely`` swallows and logs
  the exception type. Registration and password-reset responses are deliberately generic,
  so a delivery problem must not change them.
* **Header injection is impossible.** ``SmtpEmailSender`` builds the message (the stdlib
  rejects CR/LF in header values) and checks that the recipient is exactly one address
  (a comma-separated ``To`` would mail everyone in it) before it opens any connection.
* **Backends:** ``smtp`` (Mailpit in development), ``console`` (logs only), ``memory``
  (tests). Production must use ``smtp`` (enforced in ``Settings``).

Callers should send only after their database commit has succeeded.
"""

import asyncio
import logging
import smtplib
import ssl
from collections.abc import Mapping
from dataclasses import dataclass
from email.message import EmailMessage as MimeMessage
from email.utils import getaddresses
from functools import lru_cache
from typing import Protocol
from urllib.parse import urlencode

from app.core.config import get_settings

logger = logging.getLogger("app.email")


@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str
    html: str
    text: str


class EmailSender(Protocol):
    async def send(self, message: EmailMessage) -> None: ...


class InMemoryEmailSender:
    """Keeps sent messages in ``outbox``; used by tests."""

    def __init__(self) -> None:
        self.outbox: list[EmailMessage] = []

    async def send(self, message: EmailMessage) -> None:
        self.outbox.append(message)

    def clear(self) -> None:
        self.outbox.clear()


class ConsoleEmailSender:
    """Logs that a mail was "sent". The body is never logged: it contains live tokens."""

    async def send(self, message: EmailMessage) -> None:
        logger.info(
            "email (console backend)",
            extra={"email_to": message.to, "email_subject": message.subject},
        )


class SmtpEmailSender:
    """Plain SMTP using the stdlib, with the blocking call run in a worker thread."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        from_address: str,
        username: str | None = None,
        password: str | None = None,
        starttls: bool = False,
        timeout: float = 10.0,
    ) -> None:
        self._host = host
        self._port = port
        self._from_address = from_address
        self._username = username
        self._password = password
        self._starttls = starttls
        self._timeout = timeout

    def _build(self, message: EmailMessage) -> MimeMessage:
        mime = MimeMessage()
        mime["From"] = self._from_address
        mime["To"] = message.to
        mime["Subject"] = message.subject
        # Setting the headers above already rejected CR/LF. A comma-separated "To" would still
        # be delivered to every address in it, so insist on exactly one recipient.
        recipients = [addr for _, addr in getaddresses([message.to]) if addr]
        if len(recipients) != 1 or "@" not in recipients[0]:
            raise ValueError("The recipient must be a single email address")
        mime.set_content(message.text)
        mime.add_alternative(message.html, subtype="html")
        return mime

    def _deliver(self, mime: MimeMessage) -> None:
        with smtplib.SMTP(self._host, self._port, timeout=self._timeout) as smtp:
            if self._starttls:
                smtp.starttls(context=ssl.create_default_context())
            if self._username:
                smtp.login(self._username, self._password or "")
            smtp.send_message(mime)

    async def send(self, message: EmailMessage) -> None:
        mime = self._build(message)  # raises ValueError on CR/LF, before any connection
        await asyncio.to_thread(self._deliver, mime)


@lru_cache
def get_email_sender() -> EmailSender:
    settings = get_settings()
    backend = settings.resolved_email_backend
    if backend == "memory":
        return InMemoryEmailSender()
    if backend == "console":
        return ConsoleEmailSender()
    return SmtpEmailSender(
        host=settings.smtp_host,
        port=settings.smtp_port,
        from_address=settings.email_from,
        username=settings.smtp_username,
        password=settings.smtp_password,
        starttls=settings.smtp_starttls,
    )


async def send_email_safely(sender: EmailSender, message: EmailMessage) -> None:
    """Send, but never raise. Logs recipient, subject and exception type only."""
    try:
        await sender.send(message)
    except Exception as exc:
        logger.error(
            "email send failed",
            extra={
                "email_to": message.to,
                "email_subject": message.subject,
                "error_type": type(exc).__name__,
            },
        )


def build_frontend_link(path: str, query: Mapping[str, str], *, base_url: str | None = None) -> str:
    """Absolute link into the Angular app, e.g. ``/auth/verify-email?token=...``."""
    base = (base_url if base_url is not None else get_settings().frontend_base_url).rstrip("/")
    return f"{base}{path}?{urlencode(query)}"
