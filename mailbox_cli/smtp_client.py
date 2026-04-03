"""SMTP client for sending email."""

from __future__ import annotations

import mimetypes
import smtplib
import ssl
from email import encoders
from email.header import Header
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr, formatdate, make_msgid
from pathlib import Path
from typing import TYPE_CHECKING

from .models import AccountConfig, OutgoingMessage, SecurityType

if TYPE_CHECKING:
    pass


class SMTPError(Exception):
    """Raised when an SMTP operation fails."""


class SMTPClient:
    """Sends email via SMTP using an AccountConfig.

    Usage::

        client = SMTPClient(account, credential)
        client.send(message)
    """

    def __init__(self, account: AccountConfig, credential: str) -> None:
        self.account = account
        self._credential = credential

    def send(self, message: OutgoingMessage) -> None:
        """Build and send the email message.

        Raises:
            SMTPError: On any SMTP-level failure.
        """
        raw = self._build_mime(message)
        recipients = message.to + message.cc + message.bcc

        try:
            smtp = self._connect()
            try:
                smtp.sendmail(
                    self.account.smtp.username,
                    recipients,
                    raw.as_bytes(),
                )
            finally:
                try:
                    smtp.quit()
                except Exception:
                    pass
        except smtplib.SMTPAuthenticationError as exc:
            raise SMTPError(
                f"Authentication failed for {self.account.email}.\n"
                "Check that your credential (password / auth-code / app-password) is correct."
            ) from exc
        except smtplib.SMTPException as exc:
            raise SMTPError(f"SMTP error: {exc}") from exc
        except OSError as exc:
            raise SMTPError(
                f"Could not connect to SMTP server {self.account.smtp.host}:{self.account.smtp.port}: {exc}"
            ) from exc

    def test_connection(self) -> None:
        """Open a connection and authenticate, then close. Raises SMTPError on failure."""
        try:
            smtp = self._connect()
            smtp.quit()
        except smtplib.SMTPAuthenticationError as exc:
            raise SMTPError("Authentication failed. Check your credential.") from exc
        except smtplib.SMTPException as exc:
            raise SMTPError(f"SMTP error: {exc}") from exc
        except OSError as exc:
            raise SMTPError(
                f"Could not connect to {self.account.smtp.host}:{self.account.smtp.port}: {exc}"
            ) from exc

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _connect(self) -> smtplib.SMTP:
        cfg = self.account.smtp
        ctx = ssl.create_default_context()

        if cfg.security == SecurityType.SSL:
            smtp: smtplib.SMTP = smtplib.SMTP_SSL(cfg.host, cfg.port, context=ctx, timeout=30)
        else:
            smtp = smtplib.SMTP(cfg.host, cfg.port, timeout=30)
            if cfg.security == SecurityType.STARTTLS:
                smtp.ehlo()
                smtp.starttls(context=ctx)
                smtp.ehlo()

        smtp.login(cfg.username, self._credential)
        return smtp

    def _build_mime(self, msg: OutgoingMessage) -> MIMEMultipart:
        # Top-level container
        root = MIMEMultipart("mixed")
        root["From"] = formataddr((msg.from_name, msg.from_addr))
        root["To"] = ", ".join(msg.to)
        if msg.cc:
            root["Cc"] = ", ".join(msg.cc)
        root["Subject"] = Header(msg.subject, "utf-8")
        root["Date"] = formatdate(localtime=True)
        root["Message-ID"] = make_msgid()
        if msg.reply_to:
            root["Reply-To"] = msg.reply_to

        # Body part
        if msg.html_body:
            alternative = MIMEMultipart("alternative")
            if msg.text_body:
                alternative.attach(MIMEText(msg.text_body, "plain", "utf-8"))
            alternative.attach(MIMEText(msg.html_body, "html", "utf-8"))
            root.attach(alternative)
        else:
            root.attach(MIMEText(msg.text_body or "", "plain", "utf-8"))

        # Attachments
        for file_path_str in msg.attachments:
            path = Path(file_path_str)
            if not path.exists():
                raise SMTPError(f"Attachment not found: {path}")
            self._attach_file(root, path)

        return root

    @staticmethod
    def _attach_file(mime: MIMEMultipart, path: Path) -> None:
        ctype, encoding = mimetypes.guess_type(str(path))
        if ctype is None or encoding is not None:
            ctype = "application/octet-stream"
        maintype, subtype = ctype.split("/", 1)

        with open(path, "rb") as fh:
            data = fh.read()

        part = MIMEBase(maintype, subtype)
        part.set_payload(data)
        encoders.encode_base64(part)
        part.add_header(
            "Content-Disposition",
            "attachment",
            filename=path.name,
        )
        mime.attach(part)
