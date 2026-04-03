"""Unit tests for AccountStore (using a temp directory and a mock keyring)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from mailbox_cli.models import AccountConfig, AuthMethod, SecurityType, ServerConfig
from mailbox_cli.store import AccountNotFoundError, AccountStore, CredentialError


def _make_account(email="user@example.com", is_default=False) -> AccountConfig:
    smtp = ServerConfig("smtp.example.com", 465, SecurityType.SSL, email)
    imap = ServerConfig("imap.example.com", 993, SecurityType.SSL, email)
    return AccountConfig(
        email=email,
        display_name="Test User",
        provider="custom",
        auth_method=AuthMethod.PASSWORD,
        smtp=smtp,
        imap=imap,
        is_default=is_default,
    )


@pytest.fixture()
def store(tmp_path, monkeypatch):
    """Return an AccountStore backed by a temp dir with a mock keyring."""
    monkeypatch.setattr("mailbox_cli.store.CONFIG_DIR", tmp_path)
    monkeypatch.setattr("mailbox_cli.store.ACCOUNTS_FILE", tmp_path / "accounts.json")

    # Mock keyring so tests don't touch the real OS keychain
    mock_keyring_db: dict = {}

    def mock_set(service, username, password):
        mock_keyring_db[(service, username)] = password

    def mock_get(service, username):
        return mock_keyring_db.get((service, username))

    def mock_delete(service, username):
        mock_keyring_db.pop((service, username), None)

    with (
        patch("mailbox_cli.store.keyring.set_password", side_effect=mock_set),
        patch("mailbox_cli.store.keyring.get_password", side_effect=mock_get),
        patch("mailbox_cli.store.keyring.delete_password", side_effect=mock_delete),
    ):
        yield AccountStore()


class TestAccountStore:
    def test_add_and_get(self, store):
        acct = _make_account()
        store.add_account(acct, "secret123")
        found = store.get_account(acct.email)
        assert found is not None
        assert found.email == acct.email

    def test_get_credential(self, store):
        acct = _make_account()
        store.add_account(acct, "mysecret")
        assert store.get_credential(acct.email) == "mysecret"

    def test_first_account_becomes_default(self, store):
        acct = _make_account()
        store.add_account(acct, "pw")
        assert store.get_default().email == acct.email

    def test_second_account_not_default(self, store):
        a1 = _make_account("a@a.com")
        a2 = _make_account("b@b.com")
        store.add_account(a1, "pw1")
        store.add_account(a2, "pw2")
        assert store.get_default().email == "a@a.com"

    def test_set_default(self, store):
        a1 = _make_account("a@a.com")
        a2 = _make_account("b@b.com")
        store.add_account(a1, "pw1")
        store.add_account(a2, "pw2")
        store.set_default("b@b.com")
        assert store.get_default().email == "b@b.com"

    def test_duplicate_add_raises(self, store):
        acct = _make_account()
        store.add_account(acct, "pw")
        with pytest.raises(ValueError, match="already exists"):
            store.add_account(acct, "pw2")

    def test_remove_account(self, store):
        acct = _make_account()
        store.add_account(acct, "pw")
        store.remove_account(acct.email)
        assert store.get_account(acct.email) is None

    def test_remove_default_promotes_next(self, store):
        a1 = _make_account("a@a.com")
        a2 = _make_account("b@b.com")
        store.add_account(a1, "pw1")
        store.add_account(a2, "pw2")
        store.remove_account("a@a.com")
        assert store.get_default().email == "b@b.com"

    def test_remove_nonexistent_raises(self, store):
        with pytest.raises(AccountNotFoundError):
            store.remove_account("nobody@nowhere.com")

    def test_list_accounts(self, store):
        store.add_account(_make_account("a@a.com"), "pw1")
        store.add_account(_make_account("b@b.com"), "pw2")
        accounts = store.list_accounts()
        assert len(accounts) == 2

    def test_persistence(self, tmp_path, monkeypatch):
        """Accounts survive a store reload."""
        monkeypatch.setattr("mailbox_cli.store.CONFIG_DIR", tmp_path)
        accounts_file = tmp_path / "accounts.json"
        monkeypatch.setattr("mailbox_cli.store.ACCOUNTS_FILE", accounts_file)

        stored_creds: dict = {}

        with (
            patch("mailbox_cli.store.keyring.set_password",
                  side_effect=lambda s, u, p: stored_creds.__setitem__((s, u), p)),
            patch("mailbox_cli.store.keyring.get_password",
                  side_effect=lambda s, u: stored_creds.get((s, u))),
            patch("mailbox_cli.store.keyring.delete_password",
                  side_effect=lambda s, u: stored_creds.pop((s, u), None)),
        ):
            s1 = AccountStore()
            s1.add_account(_make_account("persist@test.com"), "pw")

            s2 = AccountStore()
            assert s2.get_account("persist@test.com") is not None

    def test_update_credential(self, store):
        acct = _make_account()
        store.add_account(acct, "old_pw")
        store.update_credential(acct.email, "new_pw")
        assert store.get_credential(acct.email) == "new_pw"

    def test_set_default_nonexistent_raises(self, store):
        with pytest.raises(AccountNotFoundError):
            store.set_default("ghost@nowhere.com")

    def test_empty_store_returns_no_default(self, store):
        assert store.get_default() is None
