"""Account storage — non-sensitive config in JSON, credentials in OS keyring."""

from __future__ import annotations

import json
from typing import List, Optional

import keyring
import keyring.errors

from .config import ACCOUNTS_FILE, CONFIG_DIR, KEYRING_SERVICE
from .models import AccountConfig


class CredentialError(Exception):
    """Raised when credential storage or retrieval fails."""


class AccountNotFoundError(Exception):
    """Raised when an account is not found in the store."""


class AccountStore:
    """Manages email account configurations and credentials.

    Configuration (non-sensitive metadata) is persisted to:
        ~/.config/mailbox-cli/accounts.json

    Credentials (passwords / auth codes) are stored in the OS keyring:
        - macOS  : Keychain
        - Windows: Credential Manager
        - Linux  : Secret Service (e.g. GNOME Keyring / KWallet)

    For headless/server environments without a native keyring, install:
        pip install keyrings.alt
    """

    def __init__(self) -> None:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        self._accounts: List[AccountConfig] = []
        self._load()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def add_account(self, account: AccountConfig, credential: str) -> None:
        """Register a new account and securely store its credential.

        Args:
            account:    Account configuration (no sensitive data).
            credential: The password / auth-code / app-password.

        Raises:
            CredentialError: If the keyring backend rejects the credential.
            ValueError:      If an account with the same email already exists.
        """
        if self.get_account(account.email) is not None:
            raise ValueError(
                f"Account '{account.email}' already exists. "
                "Use 'mbox account remove' first, then re-add."
            )
        self._set_credential(account.email, credential)
        # Set as default if it's the first account
        if not self._accounts:
            account.is_default = True
        self._accounts.append(account)
        self._save()

    def update_credential(self, email: str, credential: str) -> None:
        """Update the stored credential for an existing account."""
        if self.get_account(email) is None:
            raise AccountNotFoundError(email)
        self._set_credential(email, credential)

    def get_credential(self, email: str) -> str:
        """Retrieve the credential for an account from the keyring.

        Raises:
            AccountNotFoundError: If the account does not exist.
            CredentialError:      If the credential cannot be found in keyring.
        """
        if self.get_account(email) is None:
            raise AccountNotFoundError(email)
        credential = keyring.get_password(KEYRING_SERVICE, email)
        if credential is None:
            raise CredentialError(
                f"No credential found in keyring for '{email}'.\n"
                "The account config exists but the credential is missing.\n"
                "Run: mbox account passwd <email>  to re-enter the credential."
            )
        return credential

    def remove_account(self, email: str) -> None:
        """Remove an account configuration and delete its credential from keyring.

        Raises:
            AccountNotFoundError: If the account does not exist.
        """
        if self.get_account(email) is None:
            raise AccountNotFoundError(email)

        # Delete credential from keyring (best-effort)
        try:
            keyring.delete_password(KEYRING_SERVICE, email)
        except keyring.errors.PasswordDeleteError:
            pass  # Already gone

        was_default = any(
            a.email == email and a.is_default for a in self._accounts
        )
        self._accounts = [a for a in self._accounts if a.email != email]

        # If the removed account was default, assign default to the first remaining
        if was_default and self._accounts:
            self._accounts[0].is_default = True

        self._save()

    def get_account(self, email: str) -> Optional[AccountConfig]:
        """Return the AccountConfig for the given email, or None."""
        return next((a for a in self._accounts if a.email == email), None)

    def get_default(self) -> Optional[AccountConfig]:
        """Return the default account, or the first account if none is marked default."""
        default = next((a for a in self._accounts if a.is_default), None)
        if default is None and self._accounts:
            return self._accounts[0]
        return default

    def set_default(self, email: str) -> None:
        """Mark an account as the default.

        Raises:
            AccountNotFoundError: If the account does not exist.
        """
        if self.get_account(email) is None:
            raise AccountNotFoundError(email)
        for account in self._accounts:
            account.is_default = account.email == email
        self._save()

    def list_accounts(self) -> List[AccountConfig]:
        """Return a copy of all registered accounts."""
        return list(self._accounts)

    def update_account(self, updated: AccountConfig) -> None:
        """Replace the config for an existing account (e.g. after editing).

        Raises:
            AccountNotFoundError: If the account does not exist.
        """
        for i, account in enumerate(self._accounts):
            if account.email == updated.email:
                self._accounts[i] = updated
                self._save()
                return
        raise AccountNotFoundError(updated.email)

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _set_credential(self, email: str, credential: str) -> None:
        try:
            keyring.set_password(KEYRING_SERVICE, email, credential)
        except Exception as exc:
            raise CredentialError(
                f"Failed to store credential in keyring: {exc}\n\n"
                "If you are on a headless server or Docker container, install:\n"
                "    pip install keyrings.alt\n"
                "and set the environment variable:\n"
                "    export PYTHON_KEYRING_BACKEND=keyrings.alt.file.PlaintextKeyring"
            ) from exc

    def _load(self) -> None:
        if not ACCOUNTS_FILE.exists():
            return
        try:
            data = json.loads(ACCOUNTS_FILE.read_text(encoding="utf-8"))
            self._accounts = [
                AccountConfig.from_dict(a) for a in data.get("accounts", [])
            ]
        except (json.JSONDecodeError, KeyError, ValueError) as exc:
            # Corrupt config — warn but don't crash
            import sys
            print(
                f"[mailbox-cli] Warning: Could not parse accounts file: {exc}",
                file=sys.stderr,
            )

    def _save(self) -> None:
        data = {"accounts": [a.to_dict() for a in self._accounts]}
        ACCOUNTS_FILE.write_text(
            json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8"
        )
