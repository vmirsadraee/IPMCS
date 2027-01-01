"""Selectable authenticated mail transports for email enrollment. No secrets in logs."""
from dataclasses import dataclass, field
from email.message import EmailMessage
import http.client
import json
import logging
import os
import re
import smtplib
import ssl
from urllib.parse import urlsplit

log = logging.getLogger(__name__)
SAKOO_HOST = "api.sakoocloud.ir"
SAKOO_SEND_PATH = "/v1/email/emails"
VERIFICATION_SUBJECT = "IPMCS account verification | تأیید ایمیل"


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


@dataclass(frozen=True)
class SakooMailConfiguration:
    api_key: str = field(repr=False)
    sender: str
    public_origin: str


def load_mail_configuration() -> MailConfiguration | SakooMailConfiguration:
    """Require an explicit transport (SMTP default) and fixed HTTPS origin."""
    transport = os.getenv("IPMCS_EMAIL_TRANSPORT", "smtp").strip().lower()
    origin = os.getenv("IPMCS_PUBLIC_ORIGIN", "").strip().rstrip("/")
    parsed = urlsplit(origin)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username
            or parsed.password or parsed.path or parsed.query or parsed.fragment):
        raise ValueError("Registration email is not configured.")
    # Validate optional port before generating links.
    _ = parsed.port
    if transport == "sakoo_https":
        api_key = os.getenv("IPMCS_SAKOO_API_KEY", "")
        sender = normalize_email(os.getenv("IPMCS_SAKOO_FROM", ""))
        if (not api_key.startswith("sakoo_em_") or not 10 < len(api_key) <= 512
                or not all(33 <= ord(c) <= 126 for c in api_key)):
            raise ValueError("Registration email is not configured.")
        return SakooMailConfiguration(api_key, sender, origin)
    if transport != "smtp":
        raise ValueError("Unsupported registration email transport.")
    host = os.getenv("IPMCS_SMTP_HOST", "").strip()
    mode = os.getenv("IPMCS_SMTP_MODE", "starttls").strip().lower()
    username = os.getenv("IPMCS_SMTP_USERNAME", "")
    password = os.getenv("IPMCS_SMTP_PASSWORD", "")
    sender = normalize_email(os.getenv("IPMCS_SMTP_FROM", ""))
    port = int(os.getenv("IPMCS_SMTP_PORT", "465" if mode == "ssl" else "587"))
    if (not host or not username or not password or mode not in {"ssl", "starttls"}
            or not 1 <= port <= 65535):
        raise ValueError("Registration email is not configured.")
    return MailConfiguration(host, port, mode, username, password, sender, origin)


def verification_text(public_origin: str, token: str) -> str:
    # Fragment contents are not sent as part of the HTTP request to the site.
    link = public_origin + "/register#token=" + token
    return (
        "برای تکمیل ثبت‌نام در IPMCS از پیوند زیر استفاده کنید.\n"
        "این پیوند پس از ۳۰ دقیقه منقضی می‌شود. اگر درخواست نداده‌اید آن را نادیده بگیرید.\n\n"
        "Complete your IPMCS registration using the link below. "
        "It expires in 30 minutes. Ignore this email if you did not request it.\n\n"
        + link
    )


def send_sakoo_email(config: SakooMailConfiguration, email: str, body: str, context):
    """One fixed HTTPS submission; never follow redirects or expose response bodies."""
    connection = http.client.HTTPSConnection(SAKOO_HOST, 443, timeout=10, context=context)
    try:
        payload = json.dumps({
            "from": config.sender,
            "to": email,
            "subject": VERIFICATION_SUBJECT,
            "text": body,
        }, ensure_ascii=False).encode("utf-8")
        connection.request("POST", SAKOO_SEND_PATH, body=payload, headers={
            "Authorization": "Bearer " + config.api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        })
        response = connection.getresponse()
        try:
            if response.status != 201:
                raise ValueError("Email provider rejected submission.")
        finally:
            response.close()
    finally:
        connection.close()


def send_registration_email(config: MailConfiguration | SakooMailConfiguration, email: str, token: str):
    """Best-effort post-commit delivery; no automatic retries or fallback."""
    try:
        context = ssl.create_default_context()
        body = verification_text(config.public_origin, token)
        if isinstance(config, SakooMailConfiguration):
            send_sakoo_email(config, email, body, context)
            return
        message = EmailMessage()
        message["From"] = config.sender
        message["To"] = email
        message["Subject"] = VERIFICATION_SUBJECT
        message.set_content(body)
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
    except (OSError, smtplib.SMTPException, http.client.HTTPException, ValueError):
        # Exception messages can contain recipient addresses or provider details.
        log.warning("Registration email delivery failed.")
