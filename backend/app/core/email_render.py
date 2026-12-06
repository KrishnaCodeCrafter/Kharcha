"""Render the account emails (Task 5) into ``EmailMessage`` objects.

Each email has an HTML and a plain-text Jinja2 template in ``email_templates/``. HTML is
autoescaped (a link containing ``&`` or ``"`` cannot break out of its attribute); plain
text is not, so the link stays copy-pasteable. Undefined variables are errors, not blanks.

The caller builds the link (see ``build_frontend_link``) and passes it in; this module only
formats. Verification, reset and deletion-cancel emails are useless without their link, so
rendering them without one raises ``ValueError`` instead of sending a dead email.
"""

from enum import StrEnum
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from app.core.config import get_settings
from app.core.email import EmailMessage


class EmailTemplate(StrEnum):
    VERIFY_EMAIL = "verify_email"
    ALREADY_REGISTERED = "already_registered"
    RESET_PASSWORD = "reset_password"  # noqa: S105 - template name, not a secret
    PASSWORD_CHANGED = "password_changed"  # noqa: S105 - template name, not a secret
    DELETION_REQUESTED = "deletion_requested"


_SUBJECTS: dict[EmailTemplate, str] = {
    EmailTemplate.VERIFY_EMAIL: "Verify your email address",
    EmailTemplate.ALREADY_REGISTERED: "You already have an account",
    EmailTemplate.RESET_PASSWORD: "Reset your password",
    EmailTemplate.PASSWORD_CHANGED: "Your password was changed",
    EmailTemplate.DELETION_REQUESTED: "Account deletion requested",
}

# Emails that carry no purpose without their link (verify, reset, cancel-deletion).
_LINK_REQUIRED = frozenset(
    {EmailTemplate.VERIFY_EMAIL, EmailTemplate.RESET_PASSWORD, EmailTemplate.DELETION_REQUESTED}
)


_env = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "email_templates"),
    # Escape only the HTML templates (``*.html.j2``); the plain-text ones stay raw.
    autoescape=select_autoescape(enabled_extensions=("html.j2",), default=False),
    undefined=StrictUndefined,
    keep_trailing_newline=True,
)


def render_email(
    template: EmailTemplate,
    *,
    to: str,
    link: str | None = None,
    expires_in: str | None = None,
) -> EmailMessage:
    """Render ``template`` for ``to``. ``expires_in`` is human text such as ``"24 hours"``."""
    if link is None and template in _LINK_REQUIRED:
        raise ValueError(f"The {template.value} email requires a link")
    context = {"app_name": get_settings().app_name, "link": link, "expires_in": expires_in}
    html = _env.get_template(f"{template.value}.html.j2").render(context)
    text = _env.get_template(f"{template.value}.txt.j2").render(context)
    return EmailMessage(to=to, subject=_SUBJECTS[template], html=html, text=text)
