"""Mail operation commands: send, inbox, read, delete, fetch, folders, search."""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from typing import List, Optional

import click
from rich.console import Console
from rich.prompt import Prompt

from ..config import DEFAULT_DOWNLOAD_DIR, DEFAULT_INBOX_LIMIT
from ..imap_client import IMAPClient, IMAPError
from ..models import OutgoingMessage
from ..smtp_client import SMTPClient, SMTPError
from ..store import AccountStore
from ..utils import (
    console,
    format_size,
    print_error,
    print_info,
    print_success,
    print_warning,
    print_full_message,
    print_inbox_table,
)

_err = Console(stderr=True)


def _get_store_and_account(account_email: Optional[str]):
    """Return (store, account, credential) or exit on error."""
    store = AccountStore()
    if account_email:
        acct = store.get_account(account_email)
        if acct is None:
            print_error(f"Account '{account_email}' not found.")
            sys.exit(1)
    else:
        acct = store.get_default()
        if acct is None:
            print_error("No accounts configured. Run: mbox account add")
            sys.exit(1)

    try:
        credential = store.get_credential(acct.email)
    except Exception as exc:
        print_error(str(exc))
        sys.exit(1)

    return store, acct, credential


# ---------------------------------------------------------------------------
# mbox send
# ---------------------------------------------------------------------------

@click.command("send")
@click.option("--to", "-t", "recipients", multiple=True, required=False,
              metavar="EMAIL", help="Recipient(s). Can be repeated.")
@click.option("--cc", multiple=True, metavar="EMAIL", help="CC recipient(s).")
@click.option("--bcc", multiple=True, metavar="EMAIL", help="BCC recipient(s).")
@click.option("--subject", "-s", default="", help="Email subject.")
@click.option("--body", "-b", "body_text", default="",
              help="Plain-text body. Use --body-file to read from a file.")
@click.option("--body-file", type=click.Path(exists=True),
              help="Read body from a file (plain text or HTML).")
@click.option("--html", "is_html", is_flag=True,
              help="Treat --body / --body-file content as HTML.")
@click.option("--attach", "-a", "attachments", multiple=True,
              type=click.Path(exists=True), metavar="FILE",
              help="File(s) to attach. Can be repeated.")
@click.option("--account", "account_email", default=None, metavar="EMAIL",
              help="Sender account (default: default account).")
@click.option("--reply-to", default=None, metavar="EMAIL",
              help="Reply-To header.")
def cmd_send(
    recipients: tuple,
    cc: tuple,
    bcc: tuple,
    subject: str,
    body_text: str,
    body_file: Optional[str],
    is_html: bool,
    attachments: tuple,
    account_email: Optional[str],
    reply_to: Optional[str],
) -> None:
    """Compose and send an email.

    \b
    Examples:
      mbox send --to alice@example.com --subject "Hi" --body "Hello!"
      mbox send --to alice@example.com --subject "Report" --attach report.pdf
      mbox send  # interactive mode
    """
    _, acct, credential = _get_store_and_account(account_email)

    # ── Interactive fill-in ────────────────────────────────────────────────
    if not recipients:
        raw = click.prompt("To (comma-separated)").strip()
        recipients = tuple(r.strip() for r in raw.split(",") if r.strip())

    if not subject:
        subject = click.prompt("Subject", default="").strip()

    if not body_text and not body_file:
        console.print("[dim]Enter body (Ctrl-D / Ctrl-Z to finish):[/]")
        lines = []
        try:
            while True:
                lines.append(input())
        except EOFError:
            pass
        body_text = "\n".join(lines)

    # ── Read body from file ────────────────────────────────────────────────
    html_body = ""
    if body_file:
        content = Path(body_file).read_text(encoding="utf-8")
        if is_html:
            html_body = content
        else:
            body_text = content
    elif is_html:
        html_body = body_text
        body_text = ""

    # ── Build and send ─────────────────────────────────────────────────────
    message = OutgoingMessage(
        from_addr=acct.email,
        from_name=acct.display_name,
        to=list(recipients),
        subject=subject,
        text_body=body_text,
        html_body=html_body,
        cc=list(cc),
        bcc=list(bcc),
        reply_to=reply_to,
        attachments=list(attachments),
    )

    with console.status(f"Sending via {acct.smtp.host}…"):
        try:
            SMTPClient(acct, credential).send(message)
        except SMTPError as exc:
            print_error(str(exc))
            sys.exit(1)

    print_success(
        f"Sent to {', '.join(recipients)}"
        + (f" (+{len(attachments)} attachment(s))" if attachments else "")
    )


# ---------------------------------------------------------------------------
# mbox inbox
# ---------------------------------------------------------------------------

@click.command("inbox")
@click.option("--account", "-a", "account_email", default=None, metavar="EMAIL")
@click.option("--folder", "-f", default="INBOX", show_default=True,
              help="Mailbox folder to list.")
@click.option("--limit", "-n", default=DEFAULT_INBOX_LIMIT, show_default=True,
              type=int, help="Maximum number of messages to display.")
@click.option("--unread", is_flag=True, help="Show only unread messages.")
def cmd_inbox(
    account_email: Optional[str],
    folder: str,
    limit: int,
    unread: bool,
) -> None:
    """List messages in a mailbox folder.

    \b
    Examples:
      mbox inbox
      mbox inbox --unread --limit 50
      mbox inbox --folder "Sent"
    """
    _, acct, credential = _get_store_and_account(account_email)

    if acct.imap is None:
        print_error(f"Account '{acct.email}' has no IMAP configuration.")
        sys.exit(1)

    with console.status(f"Connecting to {acct.imap.host}…"):
        try:
            with IMAPClient(acct, credential) as client:
                summaries = client.list_messages(
                    folder=folder, limit=limit, unread_only=unread
                )
        except IMAPError as exc:
            print_error(str(exc))
            sys.exit(1)

    print_inbox_table(summaries, folder=folder, account=acct.email)
    if summaries:
        print_info(f"Showing {len(summaries)} message(s). Use 'mbox read <UID>' to read.")


# ---------------------------------------------------------------------------
# mbox read
# ---------------------------------------------------------------------------

@click.command("read")
@click.argument("uid", type=int)
@click.option("--account", "-a", "account_email", default=None, metavar="EMAIL")
@click.option("--folder", "-f", default="INBOX", show_default=True)
@click.option("--raw", is_flag=True, help="Print the raw RFC 822 message bytes.")
def cmd_read(uid: int, account_email: Optional[str], folder: str, raw: bool) -> None:
    """Read a message by UID.

    \b
    Example:
      mbox read 42
      mbox read 42 --folder Sent
    """
    _, acct, credential = _get_store_and_account(account_email)

    if acct.imap is None:
        print_error(f"Account '{acct.email}' has no IMAP configuration.")
        sys.exit(1)

    with console.status(f"Fetching UID {uid}…"):
        try:
            with IMAPClient(acct, credential) as client:
                if raw:
                    # For raw mode, fetch RFC822 directly
                    client.connect()
                    import imapclient as _imap
                    client._client.select_folder(folder)
                    resp = client._client.fetch([uid], ["RFC822"])
                    data = resp.get(uid)
                    if data is None:
                        print_error(f"Message UID {uid} not found.")
                        sys.exit(1)
                    click.echo(data[b"RFC822"].decode("utf-8", errors="replace"))
                    return
                msg = client.fetch_message(uid, folder=folder)
        except IMAPError as exc:
            print_error(str(exc))
            sys.exit(1)

    print_full_message(msg)


# ---------------------------------------------------------------------------
# mbox delete
# ---------------------------------------------------------------------------

@click.command("delete")
@click.argument("uids", nargs=-1, type=int, required=True)
@click.option("--account", "-a", "account_email", default=None, metavar="EMAIL")
@click.option("--folder", "-f", default="INBOX", show_default=True)
@click.option("--trash", is_flag=True,
              help="Move to Trash folder instead of permanently deleting.")
@click.option("--yes", "-y", is_flag=True, help="Skip confirmation.")
def cmd_delete(
    uids: tuple,
    account_email: Optional[str],
    folder: str,
    trash: bool,
    yes: bool,
) -> None:
    """Delete one or more messages by UID.

    \b
    Examples:
      mbox delete 42
      mbox delete 10 11 12 --trash
      mbox delete 5 --yes
    """
    _, acct, credential = _get_store_and_account(account_email)

    if acct.imap is None:
        print_error(f"Account '{acct.email}' has no IMAP configuration.")
        sys.exit(1)

    uid_list = list(uids)
    action = "move to Trash" if trash else "permanently delete"

    if not yes:
        click.confirm(
            f"Are you sure you want to {action} {len(uid_list)} message(s)? "
            f"(UIDs: {', '.join(map(str, uid_list))})",
            abort=True,
        )

    with console.status(f"Deleting…"):
        try:
            with IMAPClient(acct, credential) as client:
                client.delete_messages(uid_list, folder=folder, use_trash=trash)
        except IMAPError as exc:
            print_error(str(exc))
            sys.exit(1)

    print_success(
        f"{'Moved to Trash' if trash else 'Deleted'}: {len(uid_list)} message(s)."
    )


# ---------------------------------------------------------------------------
# mbox fetch
# ---------------------------------------------------------------------------

@click.command("fetch")
@click.argument("uid", type=int)
@click.option("--account", "-a", "account_email", default=None, metavar="EMAIL")
@click.option("--folder", "-f", default="INBOX", show_default=True)
@click.option("--output", "-o", "output_dir", default=".", show_default=True,
              type=click.Path(file_okay=False), metavar="DIR",
              help="Directory to save attachments (default: current directory).")
@click.option("--index", "-i", "att_index", default=None, type=int,
              help="Download only the attachment at this index (0-based). "
                   "Default: download all.")
def cmd_fetch(
    uid: int,
    account_email: Optional[str],
    folder: str,
    output_dir: str,
    att_index: Optional[int],
) -> None:
    """Download attachment(s) from a message.

    \b
    Examples:
      mbox fetch 42                       # download all attachments
      mbox fetch 42 --index 0            # download first attachment only
      mbox fetch 42 --output ~/Downloads
    """
    _, acct, credential = _get_store_and_account(account_email)

    if acct.imap is None:
        print_error(f"Account '{acct.email}' has no IMAP configuration.")
        sys.exit(1)

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    with console.status(f"Fetching UID {uid}…"):
        try:
            with IMAPClient(acct, credential) as client:
                if att_index is not None:
                    # Single attachment
                    filename, data = client.fetch_attachment(uid, att_index, folder=folder)
                    _save_attachment(out, filename, data)
                    print_success(f"Saved: {out / filename}  ({format_size(len(data))})")
                else:
                    # All attachments — first get the list, then download each
                    msg = client.fetch_message(uid, folder=folder)
                    if not msg.attachments:
                        print_info("This message has no attachments.")
                        return
                    saved = []
                    for att in msg.attachments:
                        filename, data = client.fetch_attachment(uid, att.index, folder=folder)
                        _save_attachment(out, filename, data)
                        saved.append((filename, len(data)))
                        console.print(f"  ↓ {filename}  ({format_size(len(data))})")
                    print_success(f"Downloaded {len(saved)} attachment(s) to {out}")
        except IMAPError as exc:
            print_error(str(exc))
            sys.exit(1)


# ---------------------------------------------------------------------------
# mbox folders
# ---------------------------------------------------------------------------

@click.command("folders")
@click.option("--account", "-a", "account_email", default=None, metavar="EMAIL")
def cmd_folders(account_email: Optional[str]) -> None:
    """List all folders / mailboxes for an account."""
    _, acct, credential = _get_store_and_account(account_email)

    if acct.imap is None:
        print_error(f"Account '{acct.email}' has no IMAP configuration.")
        sys.exit(1)

    with console.status("Listing folders…"):
        try:
            with IMAPClient(acct, credential) as client:
                folders = client.list_folders()
        except IMAPError as exc:
            print_error(str(exc))
            sys.exit(1)

    console.print(f"\n[bold]Folders for {acct.email}:[/]\n")
    for folder in folders:
        console.print(f"  {folder}")


# ---------------------------------------------------------------------------
# mbox search
# ---------------------------------------------------------------------------

@click.command("search")
@click.option("--account", "-a", "account_email", default=None, metavar="EMAIL")
@click.option("--folder", "-f", default="INBOX", show_default=True)
@click.option("--subject", "-s", default=None, help="Search by subject keyword.")
@click.option("--from", "from_addr", default=None, metavar="EMAIL",
              help="Search by sender address.")
@click.option("--since", default=None, metavar="YYYY-MM-DD",
              help="Messages after this date.")
@click.option("--before", default=None, metavar="YYYY-MM-DD",
              help="Messages before this date.")
@click.option("--unread", is_flag=True, help="Only unread messages.")
@click.option("--limit", "-n", default=50, show_default=True, type=int)
def cmd_search(
    account_email: Optional[str],
    folder: str,
    subject: Optional[str],
    from_addr: Optional[str],
    since: Optional[str],
    before: Optional[str],
    unread: bool,
    limit: int,
) -> None:
    """Search messages in a folder.

    \b
    Examples:
      mbox search --subject "invoice"
      mbox search --from boss@company.com --unread
      mbox search --since 2024-01-01 --before 2024-06-30
    """
    _, acct, credential = _get_store_and_account(account_email)

    if acct.imap is None:
        print_error(f"Account '{acct.email}' has no IMAP configuration.")
        sys.exit(1)

    since_dt = _parse_date_arg(since)
    before_dt = _parse_date_arg(before)

    with console.status("Searching…"):
        try:
            with IMAPClient(acct, credential) as client:
                summaries = client.search_messages(
                    folder=folder,
                    subject=subject,
                    from_addr=from_addr,
                    since=since_dt,
                    before=before_dt,
                    unread_only=unread,
                    limit=limit,
                )
        except IMAPError as exc:
            print_error(str(exc))
            sys.exit(1)

    print_inbox_table(summaries, folder=f"{folder} [search]", account=acct.email)
    if summaries:
        print_info(f"Found {len(summaries)} message(s).")
    else:
        print_info("No messages matched your search criteria.")


# ---------------------------------------------------------------------------
# mbox mark
# ---------------------------------------------------------------------------

@click.command("mark")
@click.argument("uids", nargs=-1, required=True, type=int, metavar="UID [UID …]")
@click.option("--account", "-a", "account_email", default=None, metavar="EMAIL")
@click.option("--folder", "-f", default="INBOX", show_default=True)
@click.option("--unread", "state", flag_value="unread", help="Mark as unread.")
@click.option("--read",   "state", flag_value="read",   default=True, help="Mark as read (default).")
@click.option("--flag",   "state", flag_value="flag",   help="Star / flag the message(s).")
@click.option("--unflag", "state", flag_value="unflag", help="Remove star / flag.")
def cmd_mark(
    uids: tuple,
    account_email: Optional[str],
    folder: str,
    state: str,
) -> None:
    """Mark messages as read, unread, flagged, or unflagged.

    \b
    Examples:
      mbox mark 42                     # mark as read
      mbox mark 42 43 44 --unread      # mark multiple as unread
      mbox mark 42 --flag              # star a message
      mbox mark 42 --unflag
    """
    _, acct, credential = _get_store_and_account(account_email)
    if acct.imap is None:
        print_error(f"Account '{acct.email}' has no IMAP configuration.")
        sys.exit(1)

    uid_list = list(uids)
    actions = {
        "read":   ("Marked as read",    lambda c: c.mark_read(uid_list, folder)),
        "unread": ("Marked as unread",  lambda c: c.mark_unread(uid_list, folder)),
        "flag":   ("Flagged",           lambda c: c.flag_messages(uid_list, folder)),
        "unflag": ("Unflagged",         lambda c: c.unflag_messages(uid_list, folder)),
    }
    label, action = actions[state]

    try:
        with IMAPClient(acct, credential) as client:
            action(client)
    except IMAPError as exc:
        print_error(str(exc))
        sys.exit(1)

    print_success(f"{label}: {len(uid_list)} message(s).")


# ---------------------------------------------------------------------------
# mbox move
# ---------------------------------------------------------------------------

@click.command("move")
@click.argument("uids", nargs=-1, required=True, type=int, metavar="UID [UID …]")
@click.argument("dest")
@click.option("--account", "-a", "account_email", default=None, metavar="EMAIL")
@click.option("--folder", "-f", default="INBOX", show_default=True,
              help="Source folder.")
def cmd_move(
    uids: tuple,
    dest: str,
    account_email: Optional[str],
    folder: str,
) -> None:
    """Move messages to another folder.

    \b
    Examples:
      mbox move 42 Work
      mbox move 10 11 12 "[Gmail]/All Mail"
      mbox move 42 --folder Sent Archive
    """
    _, acct, credential = _get_store_and_account(account_email)
    if acct.imap is None:
        print_error(f"Account '{acct.email}' has no IMAP configuration.")
        sys.exit(1)

    uid_list = list(uids)
    try:
        with IMAPClient(acct, credential) as client:
            client.move_messages(uid_list, dest_folder=dest, src_folder=folder)
    except IMAPError as exc:
        print_error(str(exc))
        sys.exit(1)

    print_success(f"Moved {len(uid_list)} message(s) → {dest}")


# ---------------------------------------------------------------------------
# mbox mkdir / rmdir
# ---------------------------------------------------------------------------

@click.command("mkdir")
@click.argument("folder")
@click.option("--account", "-a", "account_email", default=None, metavar="EMAIL")
def cmd_mkdir(folder: str, account_email: Optional[str]) -> None:
    """Create a new mail folder."""
    _, acct, credential = _get_store_and_account(account_email)
    if acct.imap is None:
        print_error(f"Account '{acct.email}' has no IMAP configuration.")
        sys.exit(1)
    try:
        with IMAPClient(acct, credential) as client:
            client.create_folder(folder)
    except IMAPError as exc:
        print_error(str(exc))
        sys.exit(1)
    print_success(f"Created folder: {folder}")


@click.command("rmdir")
@click.argument("folder")
@click.option("--account", "-a", "account_email", default=None, metavar="EMAIL")
@click.option("--yes", "-y", is_flag=True, help="Skip confirmation prompt.")
def cmd_rmdir(folder: str, account_email: Optional[str], yes: bool) -> None:
    """Delete a mail folder (folder must be empty)."""
    _, acct, credential = _get_store_and_account(account_email)
    if acct.imap is None:
        print_error(f"Account '{acct.email}' has no IMAP configuration.")
        sys.exit(1)
    if not yes:
        click.confirm(f"Delete folder '{folder}'?", abort=True)
    try:
        with IMAPClient(acct, credential) as client:
            client.delete_folder(folder)
    except IMAPError as exc:
        print_error(str(exc))
        sys.exit(1)
    print_success(f"Deleted folder: {folder}")


# ---------------------------------------------------------------------------
# mbox empty-trash
# ---------------------------------------------------------------------------

@click.command("empty-trash")
@click.option("--account", "-a", "account_email", default=None, metavar="EMAIL")
@click.option("--yes", "-y", is_flag=True, help="Skip confirmation prompt.")
def cmd_empty_trash(account_email: Optional[str], yes: bool) -> None:
    """Permanently delete all messages in the Trash folder."""
    _, acct, credential = _get_store_and_account(account_email)
    if acct.imap is None:
        print_error(f"Account '{acct.email}' has no IMAP configuration.")
        sys.exit(1)
    if not yes:
        click.confirm("Permanently delete all messages in Trash?", abort=True)
    try:
        with IMAPClient(acct, credential) as client:
            count = client.empty_trash()
    except IMAPError as exc:
        print_error(str(exc))
        sys.exit(1)
    if count:
        print_success(f"Emptied Trash: {count} message(s) permanently deleted.")
    else:
        print_info("Trash is already empty.")


# ---------------------------------------------------------------------------
# mbox info
# ---------------------------------------------------------------------------

@click.command("info")
@click.option("--account", "-a", "account_email", default=None, metavar="EMAIL")
def cmd_info(account_email: Optional[str]) -> None:
    """Show mailbox quota, folder statistics, and account metadata."""
    from rich.table import Table
    from rich import box as rbox
    from rich.text import Text

    _, acct, credential = _get_store_and_account(account_email)

    if acct.imap is None:
        print_error(f"Account '{acct.email}' has no IMAP configuration.")
        sys.exit(1)

    with console.status("Fetching mailbox info…"):
        try:
            with IMAPClient(acct, credential) as client:
                quota = client.get_quota()
                folder_stats = client.get_folder_stats()
        except IMAPError as exc:
            print_error(str(exc))
            sys.exit(1)

    # Account details
    console.print(f"\n[bold cyan]Account:[/] {acct.email}")
    if acct.display_name:
        console.print(f"[bold cyan]Name:[/]    {acct.display_name}")
    if acct.provider:
        console.print(f"[bold cyan]Provider:[/] {acct.provider}")

    # Quota
    if quota:
        console.print()
        for resource, used, limit in quota:
            if limit == 0:
                console.print(f"[bold]{resource}:[/] {used} (no limit)")
                continue
            pct = used / limit
            bar_width = 30
            filled = int(bar_width * pct)
            bar = "█" * filled + "░" * (bar_width - filled)
            color = "red" if pct >= 0.9 else "yellow" if pct >= 0.7 else "green"
            if resource == "STORAGE":
                used_str = format_size(used * 1024)
                limit_str = format_size(limit * 1024)
            else:
                used_str, limit_str = str(used), str(limit)
            console.print(
                f"[bold]{resource}:[/] [{color}]{bar}[/] "
                f"{used_str} / {limit_str} ({pct:.1%})"
            )
    else:
        console.print("\n[dim]Quota information not available for this server.[/]")

    # Folder stats
    if folder_stats:
        console.print()
        table = Table(
            title="Folder Statistics",
            box=rbox.ROUNDED,
            header_style="bold cyan",
            show_header=True,
        )
        table.add_column("Folder", ratio=2)
        table.add_column("Messages", justify="right")
        table.add_column("Unread", justify="right")
        table.add_column("Recent", justify="right")

        for folder, s in sorted(folder_stats.items()):
            unread_str = (
                Text(str(s["unseen"]), style="bold yellow")
                if s["unseen"] > 0
                else str(s["unseen"])
            )
            table.add_row(
                folder,
                str(s["messages"]),
                unread_str,
                str(s["recent"]),
            )

        console.print(table)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _save_attachment(directory: Path, filename: str, data: bytes) -> None:
    """Save attachment data to a file, avoiding name collisions."""
    target = directory / filename
    if target.exists():
        stem = target.stem
        suffix = target.suffix
        counter = 1
        while target.exists():
            target = directory / f"{stem}_{counter}{suffix}"
            counter += 1
    target.write_bytes(data)


def _parse_date_arg(s: Optional[str]) -> Optional[datetime]:
    if not s:
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d")
    except ValueError:
        print_error(f"Invalid date format: '{s}'. Expected YYYY-MM-DD.")
        sys.exit(1)
