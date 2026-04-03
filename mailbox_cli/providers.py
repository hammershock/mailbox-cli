"""Built-in provider presets for common email services.

When a user adds an account, the email domain is matched against these presets
to auto-fill SMTP/IMAP settings, reducing manual configuration.
"""

from __future__ import annotations

from typing import Dict, Optional

# Each preset contains default server settings for a provider.
# Keys are lowercase email domain names.
PROVIDER_PRESETS: Dict[str, dict] = {
    # Google Gmail
    "gmail.com": {
        "provider": "gmail",
        "auth_method": "app_password",
        "auth_hint": (
            "Gmail requires an App Password (not your account password).\n"
            "Generate one at: https://myaccount.google.com/apppasswords\n"
            "Make sure 2-Step Verification is enabled first."
        ),
        "smtp": {"host": "smtp.gmail.com", "port": 465, "security": "ssl"},
        "imap": {"host": "imap.gmail.com", "port": 993, "security": "ssl"},
    },
    # NetEase 163 Mail
    "163.com": {
        "provider": "163",
        "auth_method": "authorization_code",
        "auth_hint": (
            "163 Mail requires an Authorization Code (not your login password).\n"
            "Enable IMAP/SMTP and generate a code in: Settings → POP3/SMTP/IMAP"
        ),
        "smtp": {"host": "smtp.163.com", "port": 465, "security": "ssl"},
        "imap": {"host": "imap.163.com", "port": 993, "security": "ssl"},
    },
    # NetEase 126 Mail
    "126.com": {
        "provider": "126",
        "auth_method": "authorization_code",
        "auth_hint": (
            "126 Mail requires an Authorization Code.\n"
            "Enable IMAP/SMTP and generate a code in: Settings → POP3/SMTP/IMAP"
        ),
        "smtp": {"host": "smtp.126.com", "port": 465, "security": "ssl"},
        "imap": {"host": "imap.126.com", "port": 993, "security": "ssl"},
    },
    # NetEase Yeah Mail
    "yeah.net": {
        "provider": "yeah",
        "auth_method": "authorization_code",
        "auth_hint": "Yeah.net requires an Authorization Code from mail settings.",
        "smtp": {"host": "smtp.yeah.net", "port": 465, "security": "ssl"},
        "imap": {"host": "imap.yeah.net", "port": 993, "security": "ssl"},
    },
    # Tencent QQ Mail
    "qq.com": {
        "provider": "qq",
        "auth_method": "authorization_code",
        "auth_hint": (
            "QQ Mail requires an Authorization Code (not your QQ password).\n"
            "Enable IMAP/SMTP in: Settings → Account → POP3/IMAP/SMTP/Exchange/CardDAV/CalDAV"
        ),
        "smtp": {"host": "smtp.qq.com", "port": 465, "security": "ssl"},
        "imap": {"host": "imap.qq.com", "port": 993, "security": "ssl"},
    },
    # Tencent Foxmail (uses QQ Mail servers)
    "foxmail.com": {
        "provider": "foxmail",
        "auth_method": "authorization_code",
        "auth_hint": (
            "Foxmail accounts use QQ Mail servers and require an Authorization Code.\n"
            "Enable IMAP/SMTP via QQ Mail settings: https://mail.qq.com"
        ),
        "smtp": {"host": "smtp.qq.com", "port": 465, "security": "ssl"},
        "imap": {"host": "imap.qq.com", "port": 993, "security": "ssl"},
    },
    # Microsoft Outlook / Office 365
    "outlook.com": {
        "provider": "outlook",
        "auth_method": "password",
        "auth_hint": "Use your Microsoft account password.",
        "smtp": {"host": "smtp.office365.com", "port": 587, "security": "starttls"},
        "imap": {"host": "outlook.office365.com", "port": 993, "security": "ssl"},
    },
    "hotmail.com": {
        "provider": "outlook",
        "auth_method": "password",
        "auth_hint": "Use your Microsoft account password.",
        "smtp": {"host": "smtp.office365.com", "port": 587, "security": "starttls"},
        "imap": {"host": "outlook.office365.com", "port": 993, "security": "ssl"},
    },
    "live.com": {
        "provider": "outlook",
        "auth_method": "password",
        "auth_hint": "Use your Microsoft account password.",
        "smtp": {"host": "smtp.office365.com", "port": 587, "security": "starttls"},
        "imap": {"host": "outlook.office365.com", "port": 993, "security": "ssl"},
    },
    # Yahoo Mail
    "yahoo.com": {
        "provider": "yahoo",
        "auth_method": "app_password",
        "auth_hint": (
            "Yahoo Mail requires an App Password.\n"
            "Generate one at: https://login.yahoo.com/myaccount/security"
        ),
        "smtp": {"host": "smtp.mail.yahoo.com", "port": 465, "security": "ssl"},
        "imap": {"host": "imap.mail.yahoo.com", "port": 993, "security": "ssl"},
    },
    # iCloud Mail
    "icloud.com": {
        "provider": "icloud",
        "auth_method": "app_password",
        "auth_hint": (
            "iCloud Mail requires an App-Specific Password.\n"
            "Generate one at: https://appleid.apple.com/account/manage"
        ),
        "smtp": {"host": "smtp.mail.me.com", "port": 587, "security": "starttls"},
        "imap": {"host": "imap.mail.me.com", "port": 993, "security": "ssl"},
    },
    "me.com": {
        "provider": "icloud",
        "auth_method": "app_password",
        "auth_hint": "iCloud Mail requires an App-Specific Password.",
        "smtp": {"host": "smtp.mail.me.com", "port": 587, "security": "starttls"},
        "imap": {"host": "imap.mail.me.com", "port": 993, "security": "ssl"},
    },
    # SJTU (Shanghai Jiao Tong University)
    "sjtu.edu.cn": {
        "provider": "sjtu",
        "auth_method": "password",
        "auth_hint": "Use your SJTU Jaccount password.",
        "smtp": {"host": "mail.sjtu.edu.cn", "port": 587, "security": "starttls"},
        "imap": {"host": "mail.sjtu.edu.cn", "port": 993, "security": "ssl"},
    },
    # Zoho Mail
    "zoho.com": {
        "provider": "zoho",
        "auth_method": "password",
        "auth_hint": "Use your Zoho Mail password.",
        "smtp": {"host": "smtp.zoho.com", "port": 465, "security": "ssl"},
        "imap": {"host": "imap.zoho.com", "port": 993, "security": "ssl"},
    },
    # ProtonMail (via Proton Bridge)
    "proton.me": {
        "provider": "proton",
        "auth_method": "password",
        "auth_hint": (
            "ProtonMail requires Proton Mail Bridge to be running.\n"
            "Download Bridge from: https://proton.me/mail/bridge\n"
            "Use the Bridge SMTP/IMAP settings and Bridge password."
        ),
        "smtp": {"host": "127.0.0.1", "port": 1025, "security": "starttls"},
        "imap": {"host": "127.0.0.1", "port": 1143, "security": "starttls"},
    },
    "protonmail.com": {
        "provider": "proton",
        "auth_method": "password",
        "auth_hint": "ProtonMail requires Proton Mail Bridge. See https://proton.me/mail/bridge",
        "smtp": {"host": "127.0.0.1", "port": 1025, "security": "starttls"},
        "imap": {"host": "127.0.0.1", "port": 1143, "security": "starttls"},
    },
}

AUTH_METHOD_LABELS = {
    "password": "Password",
    "authorization_code": "Authorization Code",
    "app_password": "App Password",
}

AUTH_METHOD_CHOICES = list(AUTH_METHOD_LABELS.keys())


def detect_preset(email: str) -> Optional[dict]:
    """Return provider preset dict for the given email address, or None."""
    domain = email.split("@")[-1].lower()
    return PROVIDER_PRESETS.get(domain)
