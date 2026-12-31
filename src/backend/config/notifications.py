"""Thông báo ra ngoài: welcome mail cho người mới."""

from typing import Literal

from pydantic import Field


class NotificationSection:
    # Welcome mail is sent only when all delivery settings are supplied.
    buddy_web_url: str = ""
    welcome_smtp_host: str = ""
    welcome_smtp_port: int = Field(default=587, ge=1, le=65535)
    welcome_smtp_username: str = ""
    welcome_smtp_password: str = ""
    welcome_smtp_from: str = ""
    welcome_smtp_security: Literal["starttls", "ssl"] = "starttls"
