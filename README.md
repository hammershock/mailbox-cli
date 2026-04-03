# mailbox-cli

A powerful, multi-account email CLI with secure credential management.

```
mbox inbox                         # List recent messages
mbox read 42                       # Read message UID 42
mbox send --to alice@example.com   # Send an email
```

## Features

- **Multi-account** — manage unlimited email accounts from a single CLI
- **Secure by design** — credentials stored in the OS keychain (macOS Keychain, Windows Credential Manager, Linux Secret Service), never in plain text
- **Auto-detection** — recognises Gmail, QQ, 163, Foxmail, Outlook, Yahoo, iCloud, ProtonMail, and more
- **Full SMTP/IMAP** — send, receive, search, delete, download attachments
- **Rich terminal UI** — coloured tables, panels, and progress indicators via [Rich](https://github.com/Textualize/rich)
- **pip-installable from Git** — zero-config install

---

## Installation

### From PyPI (once published)

```bash
pip install mailbox-cli
```

### From GitHub (latest)

```bash
pip install git+https://github.com/yourusername/mailbox-cli.git
```

### For development

```bash
git clone https://github.com/yourusername/mailbox-cli.git
cd mailbox-cli
pip install -e ".[dev]"
```

### Headless / server environments

If your environment has no native system keyring (Docker, CI, etc.):

```bash
pip install "mailbox-cli[alt-keyring]"
export PYTHON_KEYRING_BACKEND=keyrings.alt.file.PlaintextKeyring
```

> **Note:** `keyrings.alt` stores credentials in a plaintext file.
> Ensure the file is protected with appropriate filesystem permissions.

---

## Quick Start

### 1. Add an account

```bash
mbox account add
```

The wizard detects your provider from the email domain and pre-fills server settings. You only need to enter your email address and credential.

**Supported providers with auto-detection:**

| Provider | Domain(s) | Auth method |
|---|---|---|
| Gmail | gmail.com | App Password |
| QQ Mail | qq.com | Authorization Code |
| Foxmail | foxmail.com | Authorization Code |
| 163 Mail | 163.com | Authorization Code |
| 126 Mail | 126.com | Authorization Code |
| Outlook | outlook.com, hotmail.com, live.com | Password |
| Yahoo Mail | yahoo.com | App Password |
| iCloud | icloud.com, me.com | App-Specific Password |
| ProtonMail | proton.me, protonmail.com | Bridge Password |
| SJTU | sjtu.edu.cn | Password |

For any other provider, the wizard accepts custom SMTP/IMAP settings.

### 2. List your inbox

```bash
mbox inbox
mbox inbox --unread
mbox inbox --limit 50 --folder Sent
```

### 3. Read a message

```bash
mbox read 42
mbox read 42 --folder "Sent"
```

### 4. Send email

```bash
# One-liner
mbox send --to alice@example.com --subject "Hello" --body "Hi there!"

# With attachment
mbox send --to alice@example.com --subject "Report" --attach report.pdf

# Multiple recipients and CC
mbox send --to alice@example.com --to bob@example.com \
          --cc charlie@example.com \
          --subject "Team update" --body "..."

# Interactive mode (prompts for missing fields)
mbox send
```

### 5. Download attachments

```bash
mbox fetch 42                          # download all attachments from UID 42
mbox fetch 42 --index 0               # download first attachment only
mbox fetch 42 --output ~/Downloads
```

### 6. Delete messages

```bash
mbox delete 42                         # permanently delete
mbox delete 42 --trash                 # move to Trash
mbox delete 10 11 12 --yes            # delete multiple, skip confirmation
```

### 7. Search

```bash
mbox search --subject "invoice"
mbox search --from boss@company.com --unread
mbox search --since 2024-01-01 --before 2024-06-30
```

---

## Account Management

```bash
mbox account add                       # Add a new account (wizard)
mbox account list                      # List all accounts
mbox account show [email]              # Show account details
mbox account default [email]           # Get / set default account
mbox account passwd [email]            # Update stored credential
mbox account test [email]              # Test SMTP + IMAP connectivity
mbox account remove <email>            # Remove account and credential
```

---

## Credential Security

Credentials (passwords, app passwords, authorization codes) are **never stored in the config file**. They are stored exclusively in the OS keyring:

| Platform | Backend |
|---|---|
| macOS | Keychain |
| Windows | Credential Manager |
| Linux | Secret Service (GNOME Keyring / KWallet) |

The config file at `~/.config/mailbox-cli/accounts.json` contains only non-sensitive metadata (hostnames, ports, usernames). It is safe to back up or share (but keep it private as it reveals which email services you use).

---

## Configuration File

Location: `~/.config/mailbox-cli/accounts.json`
Override: set the `XDG_CONFIG_HOME` environment variable.

Example (credentials are NOT in this file):

```json
{
  "accounts": [
    {
      "email": "you@gmail.com",
      "display_name": "Your Name",
      "provider": "gmail",
      "auth_method": "app_password",
      "smtp": {
        "host": "smtp.gmail.com",
        "port": 465,
        "security": "ssl",
        "username": "you@gmail.com"
      },
      "imap": {
        "host": "imap.gmail.com",
        "port": 993,
        "security": "ssl",
        "username": "you@gmail.com"
      },
      "is_default": true
    }
  ]
}
```

---

## Requirements

- Python 3.9+
- Dependencies: `click`, `rich`, `keyring`, `imapclient`

---

## Development

```bash
# Install with dev dependencies
pip install -e ".[dev]"

# Run tests
pytest

# Lint
ruff check .

# Type check
mypy mailbox_cli
```

---

## Contributing

Pull requests are welcome! Please:

1. Fork the repository
2. Create a feature branch (`git checkout -b feat/my-feature`)
3. Add tests for new functionality
4. Run `pytest` and `ruff check .` before submitting
5. Open a pull request

---

## License

MIT — see [LICENSE](LICENSE).
