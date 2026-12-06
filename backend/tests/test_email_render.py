"""Tests for email template rendering (Task 5, step 1). No database needed."""

import pytest

from app.core.email_render import EmailTemplate, render_email

LINK = "https://app.test/x?token=abc"
TO = "u@example.com"

SUBJECTS = {
    EmailTemplate.VERIFY_EMAIL: "Verify your email address",
    EmailTemplate.ALREADY_REGISTERED: "You already have an account",
    EmailTemplate.RESET_PASSWORD: "Reset your password",
    EmailTemplate.PASSWORD_CHANGED: "Your password was changed",
    EmailTemplate.DELETION_REQUESTED: "Account deletion requested",
}
LINK_REQUIRED = [
    EmailTemplate.VERIFY_EMAIL,
    EmailTemplate.RESET_PASSWORD,
    EmailTemplate.DELETION_REQUESTED,
]


@pytest.mark.parametrize("template", list(EmailTemplate))
def test_each_template_renders_subject_and_both_parts(template: EmailTemplate) -> None:
    message = render_email(template, to=TO, link=LINK, expires_in="24 hours")
    assert message.to == TO
    assert message.subject == SUBJECTS[template]
    assert "Expense Tracker" in message.html
    assert "Expense Tracker" in message.text


@pytest.mark.parametrize("template", LINK_REQUIRED)
def test_link_templates_include_link_in_both_parts(template: EmailTemplate) -> None:
    message = render_email(template, to=TO, link=LINK, expires_in="24 hours")
    assert LINK in message.text
    assert f'href="{LINK}"' in message.html


def test_expires_in_is_shown() -> None:
    message = render_email(EmailTemplate.VERIFY_EMAIL, to=TO, link=LINK, expires_in="24 hours")
    assert "24 hours" in message.text
    assert "24 hours" in message.html


def test_html_is_autoescaped_but_text_is_raw() -> None:
    link = 'https://x.test/?a=1&b="><script>alert(1)</script>'
    message = render_email(EmailTemplate.VERIFY_EMAIL, to=TO, link=link)
    assert "<script>" not in message.html
    assert "&amp;" in message.html
    assert "&gt;&lt;script&gt;" in message.html
    assert link in message.text


@pytest.mark.parametrize("template", LINK_REQUIRED)
def test_link_required_templates_raise_without_link(template: EmailTemplate) -> None:
    with pytest.raises(ValueError, match="link"):
        render_email(template, to=TO)


def test_password_changed_renders_without_link() -> None:
    message = render_email(EmailTemplate.PASSWORD_CHANGED, to=TO)
    assert "http" not in message.text


def test_already_registered_renders_with_and_without_link() -> None:
    with_link = render_email(EmailTemplate.ALREADY_REGISTERED, to=TO, link=LINK)
    without_link = render_email(EmailTemplate.ALREADY_REGISTERED, to=TO)
    assert LINK in with_link.text
    assert "http" not in without_link.text
