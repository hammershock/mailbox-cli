"""Main CLI entry point for mailbox-cli (command: mbox)."""

from __future__ import annotations

import sys

import click

from . import __version__
from .commands.account import account_group
from .commands.mail import (
    cmd_delete,
    cmd_empty_trash,
    cmd_fetch,
    cmd_folders,
    cmd_inbox,
    cmd_info,
    cmd_mark,
    cmd_mkdir,
    cmd_move,
    cmd_read,
    cmd_rmdir,
    cmd_search,
    cmd_send,
)


@click.group(invoke_without_command=True)
@click.version_option(version=__version__, prog_name="mbox")
@click.pass_context
def main(ctx: click.Context) -> None:
    """mbox — A multi-account email CLI.

    \b
    Run without arguments to open the interactive mail client.

    \b
    Quick start:
      mbox account add          # Register your first email account
      mbox inbox                # List recent messages
      mbox read <UID>           # Read a message
      mbox send --to <addr>     # Send an email

    Run 'mbox <command> --help' for detailed options.
    """
    if ctx.invoked_subcommand is None:
        _launch_tui()


def _launch_tui() -> None:
    from .store import AccountStore, CredentialError
    from .tui import launch

    store = AccountStore()
    acct = store.get_default()
    if acct is None:
        click.echo("No accounts configured. Run: mbox account add", err=True)
        sys.exit(1)
    if acct.imap is None:
        click.echo(
            f"Account '{acct.email}' has no IMAP configuration. "
            "Run: mbox account add",
            err=True,
        )
        sys.exit(1)
    try:
        credential = store.get_credential(acct.email)
    except CredentialError as exc:
        click.echo(str(exc), err=True)
        sys.exit(1)

    launch(store, acct, credential)


main.add_command(account_group)
main.add_command(cmd_send,        name="send")
main.add_command(cmd_inbox,       name="inbox")
main.add_command(cmd_read,        name="read")
main.add_command(cmd_delete,      name="delete")
main.add_command(cmd_fetch,       name="fetch")
main.add_command(cmd_folders,     name="folders")
main.add_command(cmd_search,      name="search")
main.add_command(cmd_info,        name="info")
main.add_command(cmd_mark,        name="mark")
main.add_command(cmd_move,        name="move")
main.add_command(cmd_mkdir,       name="mkdir")
main.add_command(cmd_rmdir,       name="rmdir")
main.add_command(cmd_empty_trash, name="empty-trash")
