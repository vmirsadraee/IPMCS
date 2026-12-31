"""SMTP transport for explicitly enabled email enrollment. No secrets in logs."""
from dataclasses import dataclass, field
from email.message import EmailMessage
import logging
import os
import re
import smtplib
import ssl
from urllib.parse import urlsplit

log = logging.getLogger(__name__)


def normalize_email(value: str) -> str:
    """Conservative ASCII dot-atom address; preserve local part and lowercase domain.

    The account database compares email case-insensitively. Do not remove dots
    or plus tags and do not infer identity equivalence across providers.
    """
    email = value.strip()
    if len(email) > 254 or not email.isascii() or email.count("@") != 1:
        raise ValueError("Invalid email address.")
    local, domain = email.rsplit("@", 1)
    atom = r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+"
    label = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    if len(local) > 64 or not re.fullmatch(atom + r"(?:\." + atom + r")*", local):
        raise ValueError("Invalid email address.")
    if not re.fullmatch(label + r"(?:\." + label + r")+", domain):
        raise ValueError("Invalid email address.")
    return local + "@" + domain.lower()


@dataclass(frozen=True)
class MailConfiguration:
    host: str
    port: int
    mode: str
    username: str = field(repr=False)
    password: str = field(repr=False)
    sender: str
    public_origin: str


def load_mail_configuration() -> MailConfiguration:
    """Require a fixed HTTPS origin and authenticated TLS SMTP; no implicit enable."""
    host = os.getenv("IPMCS_SMTP_HOST", "").strip()
    mode = os.getenv("IPMCS_SMTP_MODE", "starttls").strip().lower()
    username = os.getenv("IPMCS_SMTP_USERNAME", "")
    password = os.getenv("IPMCS_SMTP_PASSWORD", "")
    sender = normalize_email(os.getenv("IPMCS_SMTP_FROM", ""))
    origin = os.getenv("IPMCS_PUBLIC_ORIGIN", "").strip().rstrip("/")
    parsed = urlsplit(origin)
    port = int(os.getenv("IPMCS_SMTP_PORT", "465" if mode == "ssl" else "587"))
    if (not host or not username or not password or mode not in {"ssl", "starttls"}
            or not 1 <= port <= 65535 or parsed.scheme != "https"
            or not parsed.hostname or parsed.username or parsed.password
            or parsed.path or parsed.query or parsed.fragment):
        raise ValueError("Registration email is not configured.")
    # Validate optional port before generating links.
    _ = parsed.port
    return MailConfiguration(host, port, mode, username, password, sender, origin)


def send_registration_email(config: MailConfiguration, email: str, token: str):
    """Best-effort post-commit delivery; the token is never logged or returned."""
    # Fragment contents are not sent as part of the HTTP request to the site.
    # The future registration page will POST the token with the chosen password.
    link = config.public_origin + "/register#token=" + token
    message = EmailMessage()
    message["From"] = config.sender
    message["To"] = email
    message["Subject"] = "IPMCS account verification | تأیید ایمیل"
    message.set_content(
        "برای تکمیل ثبت‌نام در IPMCS از پیوند زیر استفاده کنید.\n"
        "این پیوند پس از ۳۰ دقیقه منقضی می‌شود. اگر درخواست نداده‌اید آن را نادیده بگیرید.\n\n"
        "Complete your IPMCS registration using the link below. "
        "It expires in 30 minutes. Ignore this email if you did not request it.\n\n"
        + link
    )
    try:
        context = ssl.create_default_context()
        if config.mode == "ssl":
            with smtplib.SMTP_SSL(config.host, config.port, timeout=10, context=context) as smtp:
                smtp.login(config.username, config.password)
                smtp.send_message(message)
        else:
            with smtplib.SMTP(config.host, config.port, timeout=10) as smtp:
                smtp.ehlo()
                smtp.starttls(context=context)
                smtp.ehlo()
                smtp.login(config.username, config.password)
                smtp.send_message(message)
    except (OSError, smtplib.SMTPException, ValueError):
        # Exception messages can contain recipient addresses or provider details.
        log.warning("Registration email delivery failed.")
