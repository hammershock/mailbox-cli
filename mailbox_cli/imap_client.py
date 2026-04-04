"""IMAP client for reading, searching, and managing email."""

from __future__ import annotations

import email as email_lib
import ssl
from datetime import datetime
from email.header import decode_header as _decode_header
from typing import Dict, List, Optional, Tuple

import imapclient
import imapclient.exceptions

from .models import (
    AccountConfig,
    AttachmentInfo,
    FullMessage,
    MessageSummary,
    SecurityType,
)


class IMAPError(Exception):
    """Raised when an IMAP operation fails."""


class IMAPClient:
    """Read and manage email via IMAP.

    Designed as a context manager for automatic connection teardown::

        with IMAPClient(account, credential) as client:
            summaries = client.list_messages("INBOX", limit=20)
    """

    def __init__(self, account: AccountConfig, credential: str) -> None:
        if account.imap is None:
            raise IMAPError(
                f"Account '{account.email}' has no IMAP configuration. "
                "Edit the account to add IMAP settings."
            )
        self.account = account
        self._credential = credential
        self._client: Optional[imapclient.IMAPClient] = None

    # ------------------------------------------------------------------
    # Context manager
    # ------------------------------------------------------------------

    def __enter__(self) -> "IMAPClient":
        self.connect()
        return self

    def __exit__(self, *_) -> None:
        self.disconnect()

    def connect(self) -> None:
        cfg = self.account.imap
        ctx = ssl.create_default_context()

        try:
            if cfg.security == SecurityType.SSL:
                self._client = imapclient.IMAPClient(
                    cfg.host, port=cfg.port, ssl=True, ssl_context=ctx, timeout=30
                )
            else:
                self._client = imapclient.IMAPClient(
                    cfg.host, port=cfg.port, ssl=False, timeout=30
                )
                if cfg.security == SecurityType.STARTTLS:
                    self._client.starttls(ctx)

            self._client.login(cfg.username, self._credential)
            self._announce_client()
        except imapclient.exceptions.LoginError as exc:
            raise IMAPError(
                f"Authentication failed for {self.account.email}.\n"
                "Check that your credential is correct."
            ) from exc
        except OSError as exc:
            raise IMAPError(
                f"Could not connect to IMAP server {cfg.host}:{cfg.port}: {exc}"
            ) from exc

    def disconnect(self) -> None:
        if self._client is not None:
            try:
                self._client.logout()
            except Exception:
                pass
            self._client = None

    # ------------------------------------------------------------------
    # Folder operations
    # ------------------------------------------------------------------

    def list_folders(self) -> List[str]:
        """Return a list of folder names on the server."""
        self._ensure_connected()
        folders = self._client.list_folders()  # type: ignore[union-attr]
        return [name for _, _, name in folders]

    # ------------------------------------------------------------------
    # Message listing
    # ------------------------------------------------------------------

    def list_messages(
        self,
        folder: str = "INBOX",
        limit: int = 20,
        unread_only: bool = False,
        search_criteria: Optional[List] = None,
    ) -> List[MessageSummary]:
        """Return message summaries for the given folder.

        Messages are returned newest-first.

        Args:
            folder:          The mailbox folder name (e.g. "INBOX").
            limit:           Maximum number of messages to return.
            unread_only:     If True, only return unseen messages.
            search_criteria: Custom IMAP search criteria (overrides unread_only).
        """
        self._ensure_connected()
        self._select_folder(folder, readonly=True)

        if search_criteria is not None:
            criteria = search_criteria
        elif unread_only:
            criteria = ["UNSEEN"]
        else:
            criteria = ["ALL"]

        uids: List[int] = self._client.search(criteria)  # type: ignore[union-attr]
        if not uids:
            return []

        # Fetch most recent `limit` messages (uids are in ascending order)
        uids = uids[-limit:]
        uids.reverse()  # newest first

        response = self._client.fetch(  # type: ignore[union-attr]
            uids, ["FLAGS", "ENVELOPE", "RFC822.SIZE"]
        )

        summaries: List[MessageSummary] = []
        for uid in uids:
            data = response.get(uid)
            if data is None:
                continue
            summaries.append(self._parse_summary(uid, data))

        return summaries

    def search_messages(
        self,
        folder: str = "INBOX",
        subject: Optional[str] = None,
        from_addr: Optional[str] = None,
        since: Optional[datetime] = None,
        before: Optional[datetime] = None,
        unread_only: bool = False,
        limit: int = 50,
    ) -> List[MessageSummary]:
        """Search messages.

        Use server-side IMAP SEARCH only for coarse filters that are broadly
        interoperable (date range / unread). Then filter decoded subject/from
        locally. This avoids provider-specific SEARCH bugs and charset issues
        (e.g. 163/Foxmail quirks, non-ASCII subjects).
        """
        self._ensure_connected()
        self._select_folder(folder, readonly=True)

        server_criteria: List = []
        if unread_only:
            server_criteria.append("UNSEEN")
        if since:
            server_criteria += ["SINCE", since.strftime("%d-%b-%Y")]
        if before:
            server_criteria += ["BEFORE", before.strftime("%d-%b-%Y")]
        if not server_criteria:
            server_criteria = ["ALL"]

        uids: List[int] = self._client.search(server_criteria)  # type: ignore[union-attr]
        if not uids:
            return []

        # Cap the candidate pool to avoid fetching thousands of envelopes;
        # take the newest N messages and do client-side text filtering within them.
        _FETCH_CAP = limit * 10
        uids = uids[-_FETCH_CAP:]
        uids.reverse()  # newest first

        response = self._client.fetch(  # type: ignore[union-attr]
            uids, ["FLAGS", "ENVELOPE", "RFC822.SIZE"]
        )

        subject_query = (subject or "").casefold()
        from_query = (from_addr or "").casefold()
        matches: List[MessageSummary] = []

        for uid in uids:
            data = response.get(uid)
            if data is None:
                continue
            summary = self._parse_summary(uid, data)

            if subject_query and subject_query not in summary.subject.casefold():
                continue
            if from_query and from_query not in summary.from_addr.casefold():
                continue

            matches.append(summary)
            if len(matches) >= limit:
                break

        return matches

    # ------------------------------------------------------------------
    # Message fetching
    # ------------------------------------------------------------------

    def fetch_message(self, uid: int, folder: str = "INBOX") -> FullMessage:
        """Fetch and parse a complete message by UID.

        Also marks the message as \\Seen on the server.
        """
        self._ensure_connected()
        self._select_folder(folder)

        response = self._client.fetch([uid], ["FLAGS", "RFC822"])  # type: ignore[union-attr]
        data = response.get(uid)
        if data is None:
            raise IMAPError(f"Message UID {uid} not found in folder '{folder}'.")

        raw_bytes: bytes = data[b"RFC822"]
        flags = data[b"FLAGS"]
        parsed = email_lib.message_from_bytes(raw_bytes)

        text_body, html_body = _extract_body(parsed)
        attachments = _extract_attachment_info(parsed)
        from_name, from_addr = _parse_address_header(parsed.get("From", ""))
        to_list = _parse_address_list(parsed.get("To", ""))
        cc_list = _parse_address_list(parsed.get("Cc", ""))
        date = _parse_date(parsed.get("Date", ""))
        subject = _decode_header_value(parsed.get("Subject", ""))
        message_id = parsed.get("Message-ID", "")
        is_read = b"\\Seen" in flags

        return FullMessage(
            uid=uid,
            subject=subject,
            from_addr=from_addr,
            from_name=from_name,
            to=to_list,
            cc=cc_list,
            date=date,
            text_body=text_body,
            html_body=html_body,
            attachments=attachments,
            message_id=message_id,
            is_read=is_read,
            folder=folder,
        )

    def fetch_attachment(self, uid: int, attachment_index: int, folder: str = "INBOX") -> Tuple[str, bytes]:
        """Download a specific attachment from a message.

        Args:
            uid:              Message UID.
            attachment_index: Zero-based index from the attachment list.
            folder:           Mail folder.

        Returns:
            A tuple of (filename, raw_bytes).
        """
        self._ensure_connected()
        self._select_folder(folder)

        response = self._client.fetch([uid], ["RFC822"])  # type: ignore[union-attr]
        data = response.get(uid)
        if data is None:
            raise IMAPError(f"Message UID {uid} not found in folder '{folder}'.")

        raw_bytes: bytes = data[b"RFC822"]
        parsed = email_lib.message_from_bytes(raw_bytes)

        attachment_parts = [
            part for part in parsed.walk()
            if part.get_content_disposition() in ("attachment", "inline")
            and part.get_filename() is not None
        ]

        if attachment_index >= len(attachment_parts):
            raise IMAPError(
                f"Attachment index {attachment_index} out of range "
                f"(message has {len(attachment_parts)} attachment(s))."
            )

        part = attachment_parts[attachment_index]
        filename = _decode_header_value(part.get_filename() or f"attachment_{attachment_index}")
        payload = part.get_payload(decode=True)
        if payload is None:
            raise IMAPError(f"Attachment {attachment_index} has no data.")

        return filename, payload

    # ------------------------------------------------------------------
    # Message management
    # ------------------------------------------------------------------

    def delete_messages(self, uids: List[int], folder: str = "INBOX", use_trash: bool = False) -> None:
        """Permanently delete messages or move them to the Trash folder.

        Args:
            uids:      List of message UIDs to delete.
            folder:    Source folder.
            use_trash: If True, attempt to move to Trash instead of hard-deleting.
        """
        self._ensure_connected()
        self._select_folder(folder, readonly=False)

        if use_trash:
            trash_candidates = [
                "Trash",
                "[Gmail]/Trash",
                "[Gmail]/已删除邮件",
                "Deleted Messages",
                "Deleted Items",
                "已删除",
            ]
            folders = self.list_folders()
            trash_folder = next((f for f in trash_candidates if f in folders), None)
            if trash_folder:
                try:
                    self._client.move(uids, trash_folder)  # type: ignore[union-attr]
                    return
                except Exception:
                    try:
                        # MOVE not supported — fall back to COPY + DELETE
                        self._client.copy(uids, trash_folder)  # type: ignore[union-attr]
                        self._client.delete_messages(uids)  # type: ignore[union-attr]
                        self._client.expunge()  # type: ignore[union-attr]
                        return
                    except Exception:
                        pass  # Fall through to hard delete

        self._client.delete_messages(uids)  # type: ignore[union-attr]
        self._client.expunge()  # type: ignore[union-attr]

    def mark_read(self, uids: List[int], folder: str = "INBOX") -> None:
        self._ensure_connected()
        self._select_folder(folder, readonly=False)
        self._client.add_flags(uids, [b"\\Seen"])  # type: ignore[union-attr]

    def mark_unread(self, uids: List[int], folder: str = "INBOX") -> None:
        self._ensure_connected()
        self._select_folder(folder, readonly=False)
        self._client.remove_flags(uids, [b"\\Seen"])  # type: ignore[union-attr]

    def flag_messages(self, uids: List[int], folder: str = "INBOX") -> None:
        """Star / flag messages (sets \\Flagged)."""
        self._ensure_connected()
        self._select_folder(folder, readonly=False)
        self._client.add_flags(uids, [b"\\Flagged"])  # type: ignore[union-attr]

    def unflag_messages(self, uids: List[int], folder: str = "INBOX") -> None:
        """Remove star / flag from messages (clears \\Flagged)."""
        self._ensure_connected()
        self._select_folder(folder, readonly=False)
        self._client.remove_flags(uids, [b"\\Flagged"])  # type: ignore[union-attr]

    def move_messages(self, uids: List[int], dest_folder: str, src_folder: str = "INBOX") -> None:
        """Move messages to another folder (MOVE extension or COPY+DELETE fallback)."""
        self._ensure_connected()
        self._select_folder(src_folder, readonly=False)
        try:
            self._client.move(uids, dest_folder)  # type: ignore[union-attr]
        except Exception:
            self._client.copy(uids, dest_folder)  # type: ignore[union-attr]
            self._client.delete_messages(uids)  # type: ignore[union-attr]
            self._client.expunge()  # type: ignore[union-attr]

    def create_folder(self, folder: str) -> None:
        """Create a new mail folder."""
        self._ensure_connected()
        try:
            self._client.create_folder(folder)  # type: ignore[union-attr]
        except Exception as exc:
            raise IMAPError(f"Could not create folder '{folder}': {exc}") from exc

    def delete_folder(self, folder: str) -> None:
        """Delete a mail folder (must be empty on most servers)."""
        self._ensure_connected()
        try:
            self._client.delete_folder(folder)  # type: ignore[union-attr]
        except Exception as exc:
            raise IMAPError(f"Could not delete folder '{folder}': {exc}") from exc

    def empty_trash(self) -> int:
        """Permanently delete all messages in the Trash folder. Returns count deleted."""
        self._ensure_connected()
        trash_candidates = [
            "Trash",
            "[Gmail]/Trash",
            "[Gmail]/已删除邮件",
            "Deleted Messages",
            "Deleted Items",
            "已删除",
        ]
        folders = self.list_folders()
        trash_folder = next((f for f in trash_candidates if f in folders), None)
        if trash_folder is None:
            raise IMAPError("No Trash folder found for this account.")
        self._select_folder(trash_folder, readonly=False)
        uids = self._client.search("ALL")  # type: ignore[union-attr]
        if not uids:
            return 0
        self._client.delete_messages(uids)  # type: ignore[union-attr]
        self._client.expunge()  # type: ignore[union-attr]
        return len(uids)

    def test_connection(self) -> None:
        """Test IMAP connectivity and authentication. Raises IMAPError on failure."""
        self.connect()
        try:
            self._select_folder("INBOX", readonly=True)
        finally:
            self.disconnect()

    def get_quota(self) -> Optional[List[Tuple[str, int, int]]]:
        """Return [(resource, used, limit)] from IMAP QUOTA, or None if unsupported.

        STORAGE resource values are in KB (per RFC 2087).
        """
        self._ensure_connected()
        try:
            _, quotas = self._client.get_quota_root("INBOX")  # type: ignore[union-attr]
            result = []
            for q in quotas:
                name = q.resource if isinstance(q.resource, str) else q.resource.decode()
                result.append((name, q.usage, q.limit))
            return result or None
        except Exception:
            return None

    def get_folder_stats(self) -> Dict[str, Dict[str, int]]:
        """Return MESSAGES/RECENT/UNSEEN counts per folder via IMAP STATUS."""
        self._ensure_connected()
        stats: Dict[str, Dict[str, int]] = {}
        for folder in self.list_folders():
            try:
                status = self._client.folder_status(  # type: ignore[union-attr]
                    folder, ["MESSAGES", "RECENT", "UNSEEN"]
                )
                stats[folder] = {
                    "messages": status.get(b"MESSAGES", 0),
                    "recent":   status.get(b"RECENT",   0),
                    "unseen":   status.get(b"UNSEEN",   0),
                }
            except Exception:
                pass
        return stats

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _ensure_connected(self) -> None:
        if self._client is None:
            raise IMAPError("Not connected. Use as a context manager or call connect() first.")

    def _announce_client(self) -> None:
        """Send IMAP ID when supported (best-effort, silently skipped on failure).

        163/Coremail servers accept LOGIN but reject SELECT/EXAMINE as
        "Unsafe Login" unless the client identifies itself via IMAP ID first.
        """
        try:
            caps = self._client.capabilities()  # type: ignore[union-attr]
            if b"ID" not in caps:
                return
            self._client.id_({"name": "mailbox-cli", "version": "0.1.0"})  # type: ignore[union-attr]
        except Exception:
            pass

    def _select_folder(self, folder: str, readonly: bool = True) -> None:
        """Select a folder, falling back to read-write if EXAMINE is blocked.

        Some providers (e.g., 163 Mail) reject the IMAP EXAMINE command
        (read-only SELECT). We retry with SELECT (read-write) in that case.

        All underlying IMAP errors are wrapped as IMAPError for consistent
        handling by callers.
        """
        try:
            self._client.select_folder(folder, readonly=readonly)  # type: ignore[union-attr]
        except imapclient.exceptions.IMAPClientError as exc:
            err_str = str(exc)
            if readonly and "EXAMINE" in err_str:
                # Fall back to regular SELECT (read-write mode)
                try:
                    self._client.select_folder(folder, readonly=False)  # type: ignore[union-attr]
                    return
                except imapclient.exceptions.IMAPClientError as exc2:
                    raise IMAPError(
                        f"Cannot access folder '{folder}': {exc2}\n"
                        "The server rejected both EXAMINE and SELECT commands.\n"
                        "This may be a provider security restriction (e.g., IP block).\n"
                        "Try enabling IMAP access in your mail provider's settings."
                    ) from exc2
            raise IMAPError(f"Failed to select folder '{folder}': {exc}") from exc

    def _parse_summary(self, uid: int, data: dict) -> MessageSummary:
        envelope = data.get(b"ENVELOPE")
        flags = data.get(b"FLAGS", [])
        size = data.get(b"RFC822.SIZE", 0)

        subject = ""
        from_addr = ""
        from_name = ""
        date: Optional[datetime] = None

        if envelope:
            raw_subject = envelope.subject
            if raw_subject:
                subject = _decode_header_value(
                    raw_subject.decode("utf-8", errors="replace")
                    if isinstance(raw_subject, bytes)
                    else str(raw_subject)
                )

            if envelope.from_:
                addr = envelope.from_[0]
                mailbox = addr.mailbox or b""
                host = addr.host or b""
                name_raw = addr.name or b""
                if isinstance(mailbox, bytes):
                    mailbox = mailbox.decode("utf-8", errors="replace")
                if isinstance(host, bytes):
                    host = host.decode("utf-8", errors="replace")
                if isinstance(name_raw, bytes):
                    name_raw = name_raw.decode("utf-8", errors="replace")
                from_addr = f"{mailbox}@{host}" if host else mailbox
                from_name = _decode_header_value(name_raw)

            if envelope.date:
                date = envelope.date if isinstance(envelope.date, datetime) else None

        is_read = b"\\Seen" in flags

        return MessageSummary(
            uid=uid,
            subject=subject,
            from_addr=from_addr,
            from_name=from_name,
            date=date,
            size=size,
            is_read=is_read,
        )


# ---------------------------------------------------------------------------
# Module-level parsing helpers
# ---------------------------------------------------------------------------

def _decode_header_value(value: str) -> str:
    """Decode RFC 2047 encoded header value (e.g. =?UTF-8?B?...?=)."""
    if not value:
        return ""
    parts = []
    for data, charset in _decode_header(value):
        if isinstance(data, bytes):
            enc = charset or "utf-8"
            try:
                parts.append(data.decode(enc))
            except (UnicodeDecodeError, LookupError):
                parts.append(data.decode("latin-1", errors="replace"))
        else:
            parts.append(str(data))
    return "".join(parts)


def _parse_address_header(header_value: str) -> Tuple[str, str]:
    """Parse a single address header into (name, email)."""
    from email.utils import parseaddr
    name, addr = parseaddr(header_value)
    name = _decode_header_value(name)
    return name, addr


def _parse_address_list(header_value: str) -> List[str]:
    """Parse a comma-separated address header into a list of email strings."""
    from email.utils import getaddresses
    if not header_value:
        return []
    pairs = getaddresses([header_value])
    return [addr for _, addr in pairs if addr]


def _parse_date(date_str: str) -> Optional[datetime]:
    from email.utils import parsedate_to_datetime
    if not date_str:
        return None
    try:
        return parsedate_to_datetime(date_str)
    except Exception:
        return None


def _extract_body(msg: email_lib.message.Message) -> Tuple[Optional[str], Optional[str]]:
    """Walk the MIME tree and extract text/plain and text/html bodies."""
    text_body: Optional[str] = None
    html_body: Optional[str] = None

    for part in msg.walk():
        ctype = part.get_content_type()
        disposition = str(part.get("Content-Disposition", ""))

        # Skip attachments
        if "attachment" in disposition:
            continue

        payload = part.get_payload(decode=True)
        if payload is None:
            continue

        charset = part.get_content_charset() or "utf-8"
        try:
            text = payload.decode(charset)
        except (UnicodeDecodeError, LookupError):
            text = payload.decode("latin-1", errors="replace")

        if ctype == "text/plain" and text_body is None:
            text_body = text
        elif ctype == "text/html" and html_body is None:
            html_body = text

    return text_body, html_body


def _extract_attachment_info(msg: email_lib.message.Message) -> List[AttachmentInfo]:
    """Return metadata for all attachments in the message."""
    attachments: List[AttachmentInfo] = []
    index = 0

    for part in msg.walk():
        disposition = str(part.get("Content-Disposition", ""))
        filename = part.get_filename()

        if filename is None and "attachment" not in disposition:
            continue
        if filename is None:
            continue

        filename = _decode_header_value(filename)
        ctype = part.get_content_type()
        data = part.get_payload(decode=True)
        size = len(data) if data else 0

        attachments.append(
            AttachmentInfo(index=index, filename=filename, content_type=ctype, size=size)
        )
        index += 1

    return attachments
