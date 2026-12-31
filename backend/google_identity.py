"""Google OpenID Connect authorization code exchange and ID-token validation."""
import base64
from dataclasses import dataclass, field
import hashlib
import hmac
import os
import re
from urllib.parse import urlencode, urlsplit

from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token
import requests

from registration_email import normalize_email

ISSUER = "https://accounts.google.com"
AUTHORIZATION_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
CALLBACK_PATH = "/api/auth/google/callback"


class GoogleSignInError(Exception):
    """Sanitized failure. Never expose raw upstream errors or tokens."""


@dataclass(frozen=True)
class GoogleConfiguration:
    client_id: str
    client_secret: str = field(repr=False)
    public_origin: str

    @property
    def redirect_uri(self):
        return self.public_origin + CALLBACK_PATH


@dataclass(frozen=True)
class VerifiedGoogleIdentity:
    subject: str
    email: str
    display_name: str


def load_google_configuration():
    client_id = os.getenv("IPMCS_GOOGLE_CLIENT_ID", "").strip()
    secret = os.getenv("IPMCS_GOOGLE_CLIENT_SECRET", "")
    origin = os.getenv("IPMCS_PUBLIC_ORIGIN", "").strip().rstrip("/")
    parsed = urlsplit(origin)
    if (not re.fullmatch(r"[A-Za-z0-9_-]+\.apps\.googleusercontent\.com", client_id)
            or not secret or not re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]+)?", origin)
            or not parsed.hostname or parsed.path or parsed.query or parsed.fragment):
        raise ValueError("Google sign-in is not configured.")
    _ = parsed.port
    return GoogleConfiguration(client_id, secret, origin)


def authorization_url(config, state, nonce, verifier):
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return AUTHORIZATION_ENDPOINT + "?" + urlencode({
        "client_id": config.client_id,
        "redirect_uri": config.redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "access_type": "online",
        "prompt": "select_account",
    })


def exchange_id_token(config, code, verifier):
    # Fixed trusted endpoint, bounded network waits, no redirect of client secret.
    try:
        response = requests.post(TOKEN_ENDPOINT, data={
            "code": code,
            "client_id": config.client_id,
            "client_secret": config.client_secret,
            "redirect_uri": config.redirect_uri,
            "grant_type": "authorization_code",
            "code_verifier": verifier,
        }, timeout=(5, 10), allow_redirects=False)
        if response.status_code != 200:
            raise GoogleSignInError()
        data = response.json()
        token = data.get("id_token") if isinstance(data, dict) else None
        if not isinstance(token, str) or not 1 <= len(token) <= 16384:
            raise GoogleSignInError()
        return token
    except (requests.RequestException, ValueError):
        raise GoogleSignInError() from None


def verify_id_token(config, token):
    """Use Google's supported library for cryptographic verification."""
    try:
        with requests.Session() as session:
            transport = GoogleRequest(session=session)

            def bounded_request(url, method="GET", body=None, headers=None, **kwargs):
                kwargs.pop("timeout", None)
                kwargs["allow_redirects"] = False
                return transport(url, method=method, body=body, headers=headers, timeout=10, **kwargs)

            return id_token.verify_oauth2_token(token, bounded_request, config.client_id)
    except (GoogleAuthError, ValueError, TypeError, KeyError, requests.RequestException):
        raise GoogleSignInError() from None


def validate_verified_claims(config, claims, nonce_hash):
    # Called only after signature, expiry and audience verification. Normalize
    # the two documented Google issuer spellings to the same identity key.
    if not isinstance(claims, dict):
        raise GoogleSignInError()
    if (claims.get("iss") not in (ISSUER, "accounts.google.com")
            or claims.get("aud") != config.client_id
            or claims.get("azp", config.client_id) != config.client_id):
        raise GoogleSignInError()
    nonce = claims.get("nonce")
    if not isinstance(nonce, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", nonce):
        raise GoogleSignInError()
    if not hmac.compare_digest(hashlib.sha256(nonce.encode()).hexdigest(), nonce_hash):
        raise GoogleSignInError()
    subject = claims.get("sub")
    if not isinstance(subject, str) or not re.fullmatch(r"[\x21-\x7e]{1,255}", subject):
        raise GoogleSignInError()
    email_value = claims.get("email")
    verified = claims.get("email_verified")
    if not isinstance(email_value, str) or not (verified is True or verified == "true"):
        raise GoogleSignInError()
    try:
        email = normalize_email(email_value)
    except ValueError:
        raise GoogleSignInError() from None
    # Google is authoritative for Gmail or a verified hosted Workspace account.
    # Non-hosted third-party email ownership requires independent verification.
    hd = claims.get("hd")
    if not email.lower().endswith("@gmail.com") and not (isinstance(hd, str) and hd.strip()):
        raise GoogleSignInError()
    name = claims.get("name")
    name = name.strip()[:120] if isinstance(name, str) else ""
    return VerifiedGoogleIdentity(subject, email, name or email.split("@", 1)[0])


def authenticate_google_code(config, code, verifier, nonce_hash):
    token = exchange_id_token(config, code, verifier)
    return validate_verified_claims(config, verify_id_token(config, token), nonce_hash)
