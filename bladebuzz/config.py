"""Settings, read from environment variables (see README)."""
import os
from dataclasses import dataclass, field


def _env(name, default=""):
    return field(default_factory=lambda: os.environ.get(name, default))


@dataclass
class Config:
    data_dir: str = _env("BLADEBUZZ_DATA", "data")
    base_url: str = _env("BLADEBUZZ_URL", "http://localhost:8080")
    smtp_host: str = _env("SMTP_HOST", "smtp.gmail.com")
    smtp_port: int = field(default_factory=lambda: int(os.environ.get("SMTP_PORT", "465")))
    smtp_user: str = _env("SMTP_USER")
    smtp_password: str = _env("SMTP_PASSWORD")
    admin_password: str = _env("ADMIN_PASSWORD")
    # A normal Gmail account may send about 500 emails a day. Stay below it.
    daily_emails: int = field(default_factory=lambda: int(os.environ.get("DAILY_EMAILS", "450")))
    trust_proxy: bool = field(default_factory=lambda: os.environ.get("TRUST_PROXY") == "1")
    max_followers: int = 3
    warn_minutes: int = 15
    poll_seconds: int = 45
    signup_days_before: int = 14
