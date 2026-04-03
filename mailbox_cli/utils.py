"""Shared display and formatting utilities."""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich import box

from .models import AttachmentInfo, FullMessage, MessageSummary

console = Console()
err_console = Console(stderr=True, style="bold red")


def print_error(msg: str) -> None:
    err_console.print(f"Error: {msg}")


def print_success(msg: str) -> None:
    console.print(f"[bold green]✓[/] {msg}")


def print_warning(msg: str) -> None:
    console.print(f"[bold yellow]![/] {msg}")


def print_info(msg: str) -> None:
    console.print(f"[dim]{msg}[/]")


def format_size(size_bytes: int) -> str:
    """Human-readable file size."""
    if size_bytes < 1024:
        return f"{size_bytes} B"
    elif size_bytes < 1024 ** 2:
        return f"{size_bytes / 1024:.1f} KB"
    elif size_bytes < 1024 ** 3:
        return f"{size_bytes / 1024 ** 2:.1f} MB"
    return f"{size_bytes / 1024 ** 3:.1f} GB"


def format_date(dt: Optional[datetime]) -> str:
    """Format a datetime for display."""
    if dt is None:
        return "—"
    now = datetime.now(tz=dt.tzinfo)
    if dt.date() == now.date():
        return dt.strftime("Today %H:%M")
    if (now - dt).days < 7:
        return dt.strftime("%a %H:%M")
    if dt.year == now.year:
        return dt.strftime("%b %d")
    return dt.strftime("%Y-%m-%d")


def print_inbox_table(
    summaries: List[MessageSummary],
    folder: str = "INBOX",
    account: str = "",
) -> None:
    """Render a rich table of message summaries."""
    if not summaries:
        console.print("[dim]No messages found.[/]")
        return

    title = f"[bold]{folder}[/]"
    if account:
        title += f"  [dim]({account})[/]"

    table = Table(
        title=title,
        box=box.ROUNDED,
        show_header=True,
        header_style="bold cyan",
        expand=True,
    )
    table.add_column("UID", style="dim", no_wrap=True, min_width=6, max_width=12)
    table.add_column("", width=2, no_wrap=True)          # read/unread indicator
    table.add_column("From", min_width=20, max_width=30)
    table.add_column("Subject", ratio=2)
    table.add_column("Date", no_wrap=True, min_width=10)
    table.add_column("Size", justify="right", no_wrap=True, width=8)

    for msg in summaries:
        unread_dot = "[bold blue]●[/]" if not msg.is_read else " "
        from_text = Text(
            _truncate(msg.from_name or msg.from_addr, 28),
            style="bold" if not msg.is_read else "",
        )
        subject_text = Text(
            _truncate(msg.subject or "(no subject)", 60),
            style="bold" if not msg.is_read else "",
        )
        date_text = format_date(msg.date)
        size_text = format_size(msg.size)

        table.add_row(
            str(msg.uid),
            unread_dot,
            from_text,
            subject_text,
            date_text,
            size_text,
        )

    console.print(table)


def print_full_message(msg: FullMessage) -> None:
    """Render a complete message in a rich panel."""
    header_lines: List[str] = [
        f"[bold]From:[/]     {_escape(msg.from_display)}",
        f"[bold]To:[/]       {_escape(', '.join(msg.to))}",
    ]
    if msg.cc:
        header_lines.append(f"[bold]Cc:[/]       {_escape(', '.join(msg.cc))}")
    header_lines += [
        f"[bold]Date:[/]     {format_date(msg.date)}",
        f"[bold]Subject:[/]  {_escape(msg.subject or '(no subject)')}",
    ]
    if msg.attachments:
        header_lines.append(
            f"[bold]Attachments:[/] {len(msg.attachments)} file(s)"
        )

    header = "\n".join(header_lines)

    # Body
    body = msg.body
    if len(body) > 4000:
        body = body[:4000] + "\n[dim]... (truncated)[/]"

    content = f"{header}\n{'─' * 60}\n{_escape(body)}"

    console.print(
        Panel(
            content,
            title=f"[bold]UID {msg.uid}[/]",
            subtitle=f"[dim]{msg.folder}[/]",
            border_style="cyan",
            expand=False,
        )
    )

    if msg.attachments:
        _print_attachment_table(msg.attachments)


def print_attachment_list(attachments: List[AttachmentInfo]) -> None:
    _print_attachment_table(attachments)


def _print_attachment_table(attachments: List[AttachmentInfo]) -> None:
    table = Table(title="Attachments", box=box.SIMPLE, header_style="bold yellow")
    table.add_column("#", width=4)
    table.add_column("Filename")
    table.add_column("Type", style="dim")
    table.add_column("Size", justify="right")

    for att in attachments:
        table.add_row(
            str(att.index),
            att.filename,
            att.content_type,
            format_size(att.size),
        )

    console.print(table)


def _truncate(s: str, max_len: int) -> str:
    s = s.strip().replace("\n", " ").replace("\r", "")
    if len(s) > max_len:
        return s[: max_len - 1] + "…"
    return s


def _escape(s: str) -> str:
    """Escape Rich markup characters in user-supplied strings."""
    return s.replace("[", "\\[").replace("]", "\\]")
