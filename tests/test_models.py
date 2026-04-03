"""Unit tests for data models (serialization round-trips, helpers)."""

import pytest

from mailbox_cli.models import (
    AccountConfig,
    AuthMethod,
    OutgoingMessage,
    SecurityType,
    ServerConfig,
    _strip_html,
)


# ---------------------------------------------------------------------------
# ServerConfig
# ---------------------------------------------------------------------------

class TestServerConfig:
    def _make(self, security="ssl"):
        return ServerConfig(
            host="smtp.example.com",
            port=465,
            security=SecurityType(security),
            username="user@example.com",
        )

    def test_to_dict(self):
        cfg = self._make()
        d = cfg.to_dict()
        assert d["host"] == "smtp.example.com"
        assert d["port"] == 465
        assert d["security"] == "ssl"
        assert d["username"] == "user@example.com"

    def test_round_trip(self):
        cfg = self._make("starttls")
        restored = ServerConfig.from_dict(cfg.to_dict())
        assert restored.host == cfg.host
        assert restored.port == cfg.port
        assert restored.security == cfg.security
        assert restored.username == cfg.username

    def test_security_enum(self):
        for val in ("ssl", "starttls", "none"):
            cfg = self._make(val)
            assert cfg.security == SecurityType(val)


# ---------------------------------------------------------------------------
# AccountConfig
# ---------------------------------------------------------------------------

class TestAccountConfig:
    def _make(self, with_imap=True):
        smtp = ServerConfig("smtp.example.com", 465, SecurityType.SSL, "user@example.com")
        imap = ServerConfig("imap.example.com", 993, SecurityType.SSL, "user@example.com") if with_imap else None
        return AccountConfig(
            email="user@example.com",
            display_name="Test User",
            provider="custom",
            auth_method=AuthMethod.PASSWORD,
            smtp=smtp,
            imap=imap,
            is_default=False,
        )

    def test_round_trip_with_imap(self):
        acct = self._make(with_imap=True)
        restored = AccountConfig.from_dict(acct.to_dict())
        assert restored.email == acct.email
        assert restored.display_name == acct.display_name
        assert restored.provider == acct.provider
        assert restored.auth_method == acct.auth_method
        assert restored.smtp.host == acct.smtp.host
        assert restored.imap is not None
        assert restored.imap.host == acct.imap.host

    def test_round_trip_without_imap(self):
        acct = self._make(with_imap=False)
        restored = AccountConfig.from_dict(acct.to_dict())
        assert restored.imap is None

    def test_short_info_default(self):
        acct = self._make()
        acct.is_default = True
        assert "[default]" in acct.short_info
        assert "user@example.com" in acct.short_info

    def test_short_info_not_default(self):
        acct = self._make()
        assert "[default]" not in acct.short_info

    def test_from_dict_defaults(self):
        # Minimal dict — check that missing optional fields use defaults
        d = {
            "email": "x@y.com",
            "smtp": {"host": "smtp.y.com", "port": 587, "security": "starttls", "username": "x@y.com"},
        }
        acct = AccountConfig.from_dict(d)
        assert acct.display_name == "x@y.com"
        assert acct.provider == "custom"
        assert acct.auth_method == AuthMethod.PASSWORD
        assert acct.imap is None
        assert acct.is_default is False


# ---------------------------------------------------------------------------
# OutgoingMessage
# ---------------------------------------------------------------------------

class TestOutgoingMessage:
    def test_defaults(self):
        msg = OutgoingMessage(
            from_addr="a@b.com",
            from_name="Alice",
            to=["c@d.com"],
            subject="Hello",
        )
        assert msg.text_body == ""
        assert msg.html_body == ""
        assert msg.cc == []
        assert msg.bcc == []
        assert msg.reply_to is None
        assert msg.attachments == []


# ---------------------------------------------------------------------------
# HTML stripping
# ---------------------------------------------------------------------------

class TestStripHtml:
    def test_basic_tags(self):
        result = _strip_html("<p>Hello <b>world</b></p>")
        assert "Hello" in result
        assert "world" in result
        assert "<" not in result

    def test_entities(self):
        result = _strip_html("&amp; &lt; &gt; &nbsp; &quot; &#39;")
        assert "&" in result
        assert "<" in result
        assert ">" in result

    def test_br_becomes_newline(self):
        result = _strip_html("line1<br/>line2<br>line3")
        assert "\n" in result

    def test_empty(self):
        assert _strip_html("") == ""

    def test_plain_text_unchanged(self):
        assert _strip_html("no html here") == "no html here"
