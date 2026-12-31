from email import policy
from email.parser import BytesParser
from types import SimpleNamespace

import pytest

from backend.services.notifications import welcome as welcome_email


def _settings(url="https://buddy.example.org"):
    return SimpleNamespace(
        buddy_web_url=url, app_env="production", welcome_smtp_from="hr@example.org",
        welcome_smtp_host="smtp.example.org", welcome_smtp_port=587,
        welcome_smtp_username="hr", welcome_smtp_password="secret",
        welcome_smtp_security="starttls",
    )


def test_welcome_message_has_recipient_position_login_and_link(monkeypatch):
    monkeypatch.setattr(welcome_email, "get_settings", _settings)
    message = welcome_email._message(
        recipient="new@example.org", name="Nguyễn An", position="Điều dưỡng",
        login="nguyenan@buddy.vn", initial_password="temporary-secret",
    )
    body = message.get_content()
    assert message["To"] == "new@example.org"
    assert all(value in body for value in (
        "Nguyễn An", "Điều dưỡng", "nguyenan@buddy.vn", "https://buddy.example.org",
        "temporary-secret",
    ))
    assert "HR chuyển riêng" not in body
    decoded = BytesParser(policy=policy.default).parsebytes(message.as_bytes(policy=policy.SMTP))
    assert str(decoded["Subject"]) == "Chào mừng bạn đến với Buddy"
    assert decoded.get_content_charset() == "utf-8"
    assert decoded.get_content().replace("\r\n", "\n") == body.replace("\r\n", "\n")


def test_welcome_link_requires_https_outside_local_development(monkeypatch):
    monkeypatch.setattr(welcome_email, "get_settings", lambda: _settings("http://buddy.example.org"))
    with pytest.raises(ValueError, match="HTTPS"):
        welcome_email._message(
            recipient="new@example.org", name="A", position="B", login="c@buddy.vn",
            initial_password="temporary-secret",
        )


@pytest.mark.asyncio
async def test_missing_smtp_configuration_does_not_touch_database(monkeypatch):
    settings = _settings()
    settings.welcome_smtp_host = ""
    monkeypatch.setattr(welcome_email, "get_settings", lambda: settings)
    status, error, password = await welcome_email.send_for_item(None, batch_id=None, item_id=None)
    assert status == "not_configured"
    assert error
    assert password is None
