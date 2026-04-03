"""Account management commands: add, list, remove, default, show, passwd, test."""

from __future__ import annotations

import click
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from ..imap_client import IMAPClient, IMAPError
from ..models import AccountConfig, AuthMethod, SecurityType, ServerConfig
from ..providers import AUTH_METHOD_CHOICES, AUTH_METHOD_LABELS, detect_preset
from ..smtp_client import SMTPClient, SMTPError
from ..store import AccountNotFoundError, AccountStore, CredentialError
from ..utils import print_error, print_info, print_success, print_warning

console = Console()


@click.group("account")
def account_group() -> None:
    """Manage email accounts."""


# ---------------------------------------------------------------------------
# mbox account add
# ---------------------------------------------------------------------------

@account_group.command("add")
def cmd_add() -> None:
    """Add a new email account (interactive wizard)."""
    store = AccountStore()

    console.rule("[bold cyan]Add Email Account[/]")

    # ── Email address ──────────────────────────────────────────────────────
    email = click.prompt("Email address").strip()
    if "@" not in email:
        print_error("Invalid email address.")
        raise SystemExit(1)

    if store.get_account(email):
        print_error(f"Account '{email}' already exists.")
        print_info("Use 'mbox account remove' first, then re-add.")
        raise SystemExit(1)

    # ── Display name ───────────────────────────────────────────────────────
    default_name = email.split("@")[0].capitalize()
    display_name = click.prompt("Display name", default=default_name).strip()

    # ── Detect provider preset ─────────────────────────────────────────────
    preset = detect_preset(email)
    if preset:
        console.print(
            f"\n[bold green]Provider detected:[/] {preset['provider'].upper()} "
            f"— pre-filled server settings.\n"
        )

    # ── SMTP settings ──────────────────────────────────────────────────────
    console.rule("[dim]SMTP (Outgoing)[/]")
    smtp_host_default = preset["smtp"]["host"] if preset else ""
    smtp_port_default = preset["smtp"]["port"] if preset else 465
    smtp_sec_default = preset["smtp"]["security"] if preset else "ssl"

    smtp_host = click.prompt("SMTP host", default=smtp_host_default).strip()
    smtp_port = click.prompt("SMTP port", default=smtp_port_default, type=int)
    smtp_sec = _prompt_security("SMTP security", smtp_sec_default)
    smtp_user = click.prompt("SMTP username", default=email).strip()

    smtp_config = ServerConfig(
        host=smtp_host, port=smtp_port, security=smtp_sec, username=smtp_user
    )

    # ── IMAP settings ──────────────────────────────────────────────────────
    console.rule("[dim]IMAP (Incoming)[/]")
    setup_imap = click.confirm("Configure IMAP for receiving email?", default=True)
    imap_config: ServerConfig | None = None

    if setup_imap:
        imap_host_default = preset["imap"]["host"] if preset and "imap" in preset else ""
        imap_port_default = preset["imap"]["port"] if preset and "imap" in preset else 993
        imap_sec_default = preset["imap"]["security"] if preset and "imap" in preset else "ssl"

        imap_host = click.prompt("IMAP host", default=imap_host_default).strip()
        imap_port = click.prompt("IMAP port", default=imap_port_default, type=int)
        imap_sec = _prompt_security("IMAP security", imap_sec_default)
        imap_user = click.prompt("IMAP username", default=email).strip()

        imap_config = ServerConfig(
            host=imap_host, port=imap_port, security=imap_sec, username=imap_user
        )

    # ── Authentication / Credential ────────────────────────────────────────
    console.rule("[dim]Credential[/]")

    auth_default = preset["auth_method"] if preset else "password"
    auth_hint = preset.get("auth_hint") if preset else None

    console.print(f"Auth methods: {', '.join(AUTH_METHOD_CHOICES)}")
    auth_method_str = click.prompt(
        "Auth method", default=auth_default,
        type=click.Choice(AUTH_METHOD_CHOICES, case_sensitive=False),
    )
    auth_method = AuthMethod(auth_method_str)

    if auth_hint:
        console.print(Panel(auth_hint, title="[bold yellow]Note[/]", border_style="yellow"))

    credential_label = AUTH_METHOD_LABELS.get(auth_method_str, "Credential")
    credential = click.prompt(
        credential_label, hide_input=True, confirmation_prompt=False
    ).strip()

    # ── Provider name ──────────────────────────────────────────────────────
    provider = preset["provider"] if preset else email.split("@")[-1].split(".")[0]

    account = AccountConfig(
        email=email,
        display_name=display_name,
        provider=provider,
        auth_method=auth_method,
        smtp=smtp_config,
        imap=imap_config,
    )

    # ── Test connection ────────────────────────────────────────────────────
    test = click.confirm("\nTest connection before saving?", default=True)
    if test:
        _test_account_connections(account, credential, test_imap=setup_imap)

    # ── Save ───────────────────────────────────────────────────────────────
    try:
        store.add_account(account, credential)
    except CredentialError as exc:
        print_error(str(exc))
        raise SystemExit(1)
    except ValueError as exc:
        print_error(str(exc))
        raise SystemExit(1)

    print_success(f"Account [bold]{email}[/] added successfully.")
    if account.is_default:
        print_info("This is now your default account.")


# ---------------------------------------------------------------------------
# mbox account list
# ---------------------------------------------------------------------------

@account_group.command("list")
def cmd_list() -> None:
    """List all configured email accounts."""
    store = AccountStore()
    accounts = store.list_accounts()

    if not accounts:
        console.print("[dim]No accounts configured. Run: mbox account add[/]")
        return

    table = Table(box=box.ROUNDED, header_style="bold cyan", show_header=True)
    table.add_column("", width=3)          # default marker
    table.add_column("Email")
    table.add_column("Display Name")
    table.add_column("Provider")
    table.add_column("Auth Method")
    table.add_column("SMTP")
    table.add_column("IMAP")

    for acct in accounts:
        default_mark = "[bold green]★[/]" if acct.is_default else " "
        imap_info = (
            f"{acct.imap.host}:{acct.imap.port}" if acct.imap else "[dim]—[/]"
        )
        table.add_row(
            default_mark,
            acct.email,
            acct.display_name,
            acct.provider,
            AUTH_METHOD_LABELS.get(acct.auth_method.value, acct.auth_method.value),
            f"{acct.smtp.host}:{acct.smtp.port}",
            imap_info,
        )

    console.print(table)


# ---------------------------------------------------------------------------
# mbox account show
# ---------------------------------------------------------------------------

@account_group.command("show")
@click.argument("email", required=False)
def cmd_show(email: str | None) -> None:
    """Show detailed configuration for an account."""
    store = AccountStore()
    acct = _resolve_account(store, email)

    lines = [
        f"[bold]Email:[/]        {acct.email}",
        f"[bold]Display Name:[/] {acct.display_name}",
        f"[bold]Provider:[/]     {acct.provider}",
        f"[bold]Auth Method:[/]  {AUTH_METHOD_LABELS.get(acct.auth_method.value, acct.auth_method.value)}",
        f"[bold]Default:[/]      {'Yes' if acct.is_default else 'No'}",
        "",
        f"[bold cyan]SMTP[/]",
        f"  Host:     {acct.smtp.host}",
        f"  Port:     {acct.smtp.port}",
        f"  Security: {acct.smtp.security.value}",
        f"  Username: {acct.smtp.username}",
    ]

    if acct.imap:
        lines += [
            "",
            f"[bold cyan]IMAP[/]",
            f"  Host:     {acct.imap.host}",
            f"  Port:     {acct.imap.port}",
            f"  Security: {acct.imap.security.value}",
            f"  Username: {acct.imap.username}",
        ]

    console.print(Panel("\n".join(lines), title=f"Account: {acct.email}", border_style="cyan"))


# ---------------------------------------------------------------------------
# mbox account remove
# ---------------------------------------------------------------------------

@account_group.command("remove")
@click.argument("email")
@click.option("--yes", "-y", is_flag=True, help="Skip confirmation prompt.")
def cmd_remove(email: str, yes: bool) -> None:
    """Remove an account and delete its stored credential."""
    store = AccountStore()
    acct = store.get_account(email)
    if acct is None:
        print_error(f"Account '{email}' not found.")
        raise SystemExit(1)

    if not yes:
        click.confirm(
            f"Remove account '{email}' and delete its credential?",
            abort=True,
        )

    store.remove_account(email)
    print_success(f"Account [bold]{email}[/] removed.")


# ---------------------------------------------------------------------------
# mbox account default
# ---------------------------------------------------------------------------

@account_group.command("default")
@click.argument("email", required=False)
def cmd_default(email: str | None) -> None:
    """Set or show the default account.

    With no argument, shows the current default.
    With an email argument, sets that account as default.
    """
    store = AccountStore()

    if email is None:
        acct = store.get_default()
        if acct is None:
            console.print("[dim]No accounts configured.[/]")
        else:
            console.print(f"Default account: [bold]{acct.email}[/] ({acct.display_name})")
        return

    try:
        store.set_default(email)
        print_success(f"[bold]{email}[/] is now the default account.")
    except AccountNotFoundError:
        print_error(f"Account '{email}' not found.")
        raise SystemExit(1)


# ---------------------------------------------------------------------------
# mbox account passwd
# ---------------------------------------------------------------------------

@account_group.command("passwd")
@click.argument("email", required=False)
def cmd_passwd(email: str | None) -> None:
    """Update the stored credential (password / auth-code) for an account."""
    store = AccountStore()
    acct = _resolve_account(store, email)

    label = AUTH_METHOD_LABELS.get(acct.auth_method.value, "Credential")
    new_cred = click.prompt(f"New {label}", hide_input=True, confirmation_prompt=True).strip()

    try:
        store.update_credential(acct.email, new_cred)
        print_success(f"Credential updated for [bold]{acct.email}[/].")
    except CredentialError as exc:
        print_error(str(exc))
        raise SystemExit(1)


# ---------------------------------------------------------------------------
# mbox account test
# ---------------------------------------------------------------------------

@account_group.command("test")
@click.argument("email", required=False)
def cmd_test(email: str | None) -> None:
    """Test SMTP and IMAP connectivity for an account."""
    store = AccountStore()
    acct = _resolve_account(store, email)

    try:
        credential = store.get_credential(acct.email)
    except Exception as exc:
        print_error(str(exc))
        raise SystemExit(1)

    _test_account_connections(acct, credential, test_imap=acct.imap is not None)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _prompt_security(label: str, default: str) -> SecurityType:
    choices = ["ssl", "starttls", "none"]
    val = click.prompt(
        label,
        default=default,
        type=click.Choice(choices, case_sensitive=False),
    )
    return SecurityType(val)


def _resolve_account(store: AccountStore, email: str | None) -> AccountConfig:
    """Return the named account, or the default account if email is None."""
    if email:
        acct = store.get_account(email)
        if acct is None:
            print_error(f"Account '{email}' not found. Run: mbox account list")
            raise SystemExit(1)
        return acct
    acct = store.get_default()
    if acct is None:
        print_error("No accounts configured. Run: mbox account add")
        raise SystemExit(1)
    return acct


def _test_account_connections(
    account: AccountConfig, credential: str, test_imap: bool = True
) -> None:
    """Test SMTP (and optionally IMAP) and print results."""
    with console.status(f"Testing SMTP ({account.smtp.host})…"):
        try:
            SMTPClient(account, credential).test_connection()
            print_success("SMTP connection OK.")
        except SMTPError as exc:
            print_error(f"SMTP failed: {exc}")

    if test_imap and account.imap:
        with console.status(f"Testing IMAP ({account.imap.host})…"):
            try:
                IMAPClient(account, credential).test_connection()
                print_success("IMAP connection OK.")
            except IMAPError as exc:
                print_error(f"IMAP failed: {exc}")
