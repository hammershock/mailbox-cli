"""Configuration paths and global constants."""

import os
from pathlib import Path

# Respect XDG_CONFIG_HOME if set
_xdg_config = os.environ.get("XDG_CONFIG_HOME")
if _xdg_config:
    CONFIG_DIR = Path(_xdg_config) / "mailbox-cli"
else:
    CONFIG_DIR = Path.home() / ".config" / "mailbox-cli"

ACCOUNTS_FILE = CONFIG_DIR / "accounts.json"

# Keyring service name — all credentials are stored under this service
KEYRING_SERVICE = "mailbox-cli"

# Default limits
DEFAULT_INBOX_LIMIT = 20
DEFAULT_DOWNLOAD_DIR = Path.cwd()
