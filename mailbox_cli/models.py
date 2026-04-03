"""Data models for mailbox-cli."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from typing import List, Optional


class SecurityType(str, Enum):
    SSL = "ssl"
    STARTTLS = "starttls"
    NONE = "none"


class AuthMethod(str, Enum):
    PASSWORD = "password"
    AUTHORIZATION_CODE = "authorization_code"
    APP_PASSWORD = "app_password"


@dataclass
class ServerConfig:
    host: str
    port: int
    security: SecurityType
    username: str

    def to_dict(self) -> dict:
        return {
            "host": self.host,
            "port": self.port,
            "security": self.security.value,
            "username": self.username,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ServerConfig":
        return cls(
            host=data["host"],
            port=int(data["port"]),
            security=SecurityType(data["security"]),
            username=data["username"],
        )


@dataclass
class AccountConfig:
    """An email account configuration (non-sensitive data only)."""

    email: str
    display_name: str
    provider: str
    auth_method: AuthMethod
    smtp: ServerConfig
    imap: Optional[ServerConfig] = None
    is_default: bool = False

    def to_dict(self) -> dict:
        d: dict = {
            "email": self.email,
            "display_name": self.display_name,
            "provider": self.provider,
            "auth_method": self.auth_method.value,
            "smtp": self.smtp.to_dict(),
            "is_default": self.is_default,
        }
        if self.imap:
            d["imap"] = self.imap.to_dict()
        return d

    @classmethod
    def from_dict(cls, data: dict) -> "AccountConfig":
        return cls(
            email=data["email"],
            display_name=data.get("display_name", data["email"]),
            provider=data.get("provider", "custom"),
            auth_method=AuthMethod(data.get("auth_method", "password")),
            smtp=ServerConfig.from_dict(data["smtp"]),
            imap=ServerConfig.from_dict(data["imap"]) if data.get("imap") else None,
            is_default=data.get("is_default", False),
        )

    @property
    def short_info(self) -> str:
        default_marker = " [default]" if self.is_default else ""
        return f"{self.display_name} <{self.email}>{default_marker}"


@dataclass
class AttachmentInfo:
    """Metadata about an email attachment (no data loaded yet)."""

    index: int          # part index in the message
    filename: str
    content_type: str
    size: int           # bytes


@dataclass
class MessageSummary:
    """Lightweight summary of a message for inbox listing."""

    uid: int
    subject: str
    from_addr: str
    from_name: str
    date: Optional[datetime]
    size: int           # bytes
    is_read: bool
    has_attachments: bool = False

    @property
    def from_display(self) -> str:
        if self.from_name:
            return f"{self.from_name} <{self.from_addr}>"
        return self.from_addr


@dataclass
class FullMessage:
    """Complete parsed email message."""

    uid: int
    subject: str
    from_addr: str
    from_name: str
    to: List[str]
    cc: List[str]
    date: Optional[datetime]
    text_body: Optional[str]
    html_body: Optional[str]
    attachments: List[AttachmentInfo]
    message_id: str
    is_read: bool
    folder: str = "INBOX"

    @property
    def from_display(self) -> str:
        if self.from_name:
            return f"{self.from_name} <{self.from_addr}>"
        return self.from_addr

    @property
    def body(self) -> str:
        """Return plain text body, or strip basic HTML tags as fallback."""
        if self.text_body:
            return self.text_body
        if self.html_body:
            return _strip_html(self.html_body)
        return "(empty)"


@dataclass
class OutgoingMessage:
    """A message to be sent via SMTP."""

    from_addr: str
    from_name: str
    to: List[str]
    subject: str
    text_body: str = ""
    html_body: str = ""
    cc: List[str] = field(default_factory=list)
    bcc: List[str] = field(default_factory=list)
    reply_to: Optional[str] = None
    attachments: List[str] = field(default_factory=list)  # file paths


def _strip_html(html: str) -> str:
    """Very basic HTML tag stripper for fallback display."""
    import re
    # Replace block elements with newlines
    html = re.sub(r"<br\s*/?>", "\n", html, flags=re.IGNORECASE)
    html = re.sub(r"</p>", "\n\n", html, flags=re.IGNORECASE)
    html = re.sub(r"</div>", "\n", html, flags=re.IGNORECASE)
    # Remove all other tags
    html = re.sub(r"<[^>]+>", "", html)
    # Decode common HTML entities
    html = html.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    html = html.replace("&nbsp;", " ").replace("&quot;", '"').replace("&#39;", "'")
    return html.strip()
