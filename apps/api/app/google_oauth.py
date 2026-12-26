"""Google OAuth settings, scope checks, and token endpoint calls for the reader accounts."""

import base64
import hashlib
import json
import os
import secrets
import stat
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode

import httpx

from .crypto import Secret


CONFIG_DIR = Path.home() / ".config" / "al-safwa"
DEFAULT_REDIRECT_URI = "http://127.0.0.1:8000/admin/reader-accounts/callback"
AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URI = "https://oauth2.googleapis.com/token"
REVOKE_URI = "https://oauth2.googleapis.com/revoke"
GOOGLE_ISSUERS = frozenset({"https://accounts.google.com", "accounts.google.com"})

_CLASSROOM = "https://www.googleapis.com/auth/classroom."
READER_SCOPES = frozenset({
    "openid",
    _CLASSROOM + "courses.readonly",
    _CLASSROOM + "announcements.readonly",
    _CLASSROOM + "coursework.students.readonly",
    _CLASSROOM + "courseworkmaterials.readonly",
})
# Classroom Manager reported that Google may return this older name for the coursework scope.
SCOPE_ALIASES = {
    _CLASSROOM + "student-submissions.students.readonly": _CLASSROOM + "coursework.students.readonly",
}


class OAuthError(Exception):
    """A Google OAuth step failed. The message is safe to show to the administrator."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


class InvalidGrant(OAuthError):
    """Google rejected a code or refresh token as invalid, expired, or revoked."""


@dataclass(frozen=True)
class OAuthClient:
    client_id: str
    client_secret: str = field(repr=False)
    redirect_uri: str = DEFAULT_REDIRECT_URI


@dataclass(frozen=True)
class TokenGrant:
    access_token: Secret
    refresh_token: Secret | None
    scope: str
    id_token: str | None = field(default=None, repr=False)


def load_oauth_client(path: Path | None = None, redirect_uri: str | None = None) -> OAuthClient:
    """Read the Web client file downloaded from Google Cloud. It must be owner-only."""
    if path is None:
        configured = os.getenv("READER_OAUTH_CLIENT_FILE")
        if configured:
            path = Path(configured).expanduser()
        else:
            matches = sorted(CONFIG_DIR.glob("client_secret_*.json"))
            if len(matches) != 1:
                raise OAuthError(
                    "Expected one client_secret_*.json file in ~/.config/al-safwa, "
                    "or set READER_OAUTH_CLIENT_FILE.", 500,
                )
            path = matches[0]
    try:
        if path.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
            raise OAuthError("The OAuth client file must be readable only by its owner.", 500)
        web = json.loads(path.read_text(encoding="utf-8"))["web"]
        client_id, client_secret, redirect_uris = web["client_id"], web["client_secret"], web["redirect_uris"]
        if not (isinstance(client_id, str) and isinstance(client_secret, str) and isinstance(redirect_uris, list)):
            raise TypeError
    except (OSError, ValueError, KeyError, TypeError):
        raise OAuthError("The OAuth client file could not be read as a Web application client.", 500) from None
    redirect = redirect_uri or os.getenv("READER_REDIRECT_URI") or DEFAULT_REDIRECT_URI
    if redirect not in redirect_uris:
        raise OAuthError("The OAuth client does not list the configured redirect URI.", 500)
    return OAuthClient(client_id, client_secret, redirect)


def new_pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def authorization_url(client: OAuthClient, state: str, code_challenge: str) -> str:
    params = {
        "client_id": client.client_id,
        "redirect_uri": client.redirect_uri,
        "response_type": "code",
        "scope": " ".join(sorted(READER_SCOPES)),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "false",
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    return f"{AUTH_URI}?{urlencode(params)}"


def normalized_scopes(granted: str) -> str:
    """Require exactly the reader scopes, after mapping documented aliases."""
    scopes = {SCOPE_ALIASES.get(scope, scope) for scope in granted.split()}
    if scopes != READER_SCOPES:
        raise OAuthError(
            "The Google account granted different permissions than required. "
            "Start the link again and approve every requested permission."
        )
    return " ".join(sorted(scopes))


def id_token_subject(id_token: str | None, client_id: str, now: datetime) -> str:
    """Read the Google account ID from an ID token received directly from Google over TLS.

    OpenID Connect allows the TLS connection to the token endpoint to stand in for a
    signature check in this case. The issuer, audience, and expiry are still checked.
    """
    try:
        payload_part = (id_token or "").split(".")[1]
        payload = json.loads(base64.urlsafe_b64decode(payload_part + "=" * (-len(payload_part) % 4)))
        subject, expiry = payload["sub"], float(payload["exp"])
        valid = (
            payload.get("iss") in GOOGLE_ISSUERS and payload.get("aud") == client_id
            and isinstance(subject, str) and subject and expiry > now.timestamp()
        )
    except (IndexError, ValueError, KeyError, TypeError):
        valid = False
    if not valid:
        raise OAuthError("Google returned an account identity that could not be verified.", 502)
    return subject


def _token_request(form: dict[str, str], transport: httpx.BaseTransport | None) -> TokenGrant:
    try:
        with httpx.Client(transport=transport, timeout=15.0) as http:
            response = http.post(TOKEN_URI, data=form)
    except httpx.HTTPError:
        raise OAuthError("Could not reach Google. Try again.", 502) from None
    try:
        payload = response.json()
    except ValueError:
        payload = None
    if not isinstance(payload, dict):
        payload = {}
    if response.status_code == 400 and payload.get("error") == "invalid_grant":
        raise InvalidGrant("Google rejected the grant. Start the link again.")
    access = payload.get("access_token")
    if response.status_code != 200 or not isinstance(access, str) or not access:
        raise OAuthError("Google returned an unexpected token response.", 502)
    refresh = payload.get("refresh_token")
    scope = payload.get("scope")
    id_token = payload.get("id_token")
    return TokenGrant(
        access_token=Secret(access),
        refresh_token=Secret(refresh) if isinstance(refresh, str) and refresh else None,
        scope=scope if isinstance(scope, str) else "",
        id_token=id_token if isinstance(id_token, str) else None,
    )


def exchange_code(
    client: OAuthClient, code: str, verifier: Secret, transport: httpx.BaseTransport | None = None
) -> TokenGrant:
    return _token_request({
        "grant_type": "authorization_code",
        "code": code,
        "code_verifier": verifier.value,
        "client_id": client.client_id,
        "client_secret": client.client_secret,
        "redirect_uri": client.redirect_uri,
    }, transport)


def refresh_access(
    client: OAuthClient, refresh_token: Secret, transport: httpx.BaseTransport | None = None
) -> TokenGrant:
    return _token_request({
        "grant_type": "refresh_token",
        "refresh_token": refresh_token.value,
        "client_id": client.client_id,
        "client_secret": client.client_secret,
    }, transport)


def revoke(token: Secret, transport: httpx.BaseTransport | None = None) -> bool:
    """Ask Google to revoke a token. The token goes in the body, never in the URL."""
    try:
        with httpx.Client(transport=transport, timeout=15.0) as http:
            return http.post(REVOKE_URI, data={"token": token.value}).status_code == 200
    except httpx.HTTPError:
        return False
