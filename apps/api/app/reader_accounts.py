"""Link the four reader accounts to Google once and keep their refresh tokens encrypted."""

import hashlib
import html
import os
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from .crypto import DecryptionError, Secret, TokenCipher, load_cipher
from .db import make_engine, make_session_factory
from .google_oauth import (
    InvalidGrant, OAuthClient, OAuthError, authorization_url, exchange_code, id_token_subject,
    load_oauth_client, new_pkce_pair, normalized_scopes, refresh_access, revoke,
)
from .models import OAuthState, ReaderAccount


STATE_LIFETIME = timedelta(minutes=10)
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1"})
MIN_ADMIN_KEY_LENGTH = 32
AccountNumber = Annotated[int, Path(ge=1, le=4)]


class ReconnectRequired(Exception):
    """The reader account must be linked again before it can be read."""

    def __init__(self, number: int) -> None:
        super().__init__(f"Reader account {number} must be linked again.")
        self.number = number


@dataclass(frozen=True)
class LinkStart:
    authorization_url: str


@dataclass(frozen=True)
class ReaderAccountStatus:
    account_number: int
    label: str | None
    status: str
    linked_at: datetime
    last_refreshed_at: datetime | None


@dataclass(frozen=True)
class UnlinkResult:
    account_number: int
    revoked_at_google: bool


def _hash(state: str) -> str:
    return hashlib.sha256(state.encode("utf-8")).hexdigest()


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass
class ReaderLinking:
    client: OAuthClient
    cipher: TokenCipher
    sessions: sessionmaker[Session]
    # Needed only while administrator sign-in is off. With sign-in on, the role decides.
    admin_key: str | None = field(default=None, repr=False)
    transport: httpx.BaseTransport | None = None
    clock: Callable[[], datetime] = _utc_now

    def __post_init__(self) -> None:
        if self.admin_key is not None and len(self.admin_key) < MIN_ADMIN_KEY_LENGTH:
            raise ValueError(f"ADMIN_SETUP_KEY must be at least {MIN_ADMIN_KEY_LENGTH} characters.")

    def start(self, number: int) -> str:
        """Create a one-time state and PKCE verifier, and return Google's consent URL."""
        state = secrets.token_urlsafe(32)
        verifier, challenge = new_pkce_pair()
        now = self.clock()
        with self.sessions.begin() as session:
            session.execute(delete(OAuthState).where(OAuthState.expires_at <= now))
            session.add(OAuthState(
                state_hash=_hash(state),
                account_number=number,
                encrypted_code_verifier=self.cipher.encrypt(verifier),
                expires_at=now + STATE_LIFETIME,
            ))
        return authorization_url(self.client, state, challenge)

    def cancel(self, state: str | None) -> None:
        if state:
            try:
                self._consume(state)
            except OAuthError:
                pass

    def complete(self, state: str, code: str) -> int:
        """Finish a link from Google's callback and store the encrypted refresh token."""
        number, verifier = self._consume(state)
        grant = exchange_code(self.client, code, verifier, self.transport)
        subject = id_token_subject(grant.id_token, self.client.client_id, self.clock())
        try:
            if grant.refresh_token is None:
                raise OAuthError(
                    "Google did not return a refresh token. Remove this app's access from the "
                    "Google account settings, then start the link again."
                )
            scopes = normalized_scopes(grant.scope)
            self._store(number, subject, scopes, grant.refresh_token)
        except OAuthError:
            # Revoking ends the whole grant at Google. Never do that to an account already linked.
            if not self._is_linked(subject):
                revoke(grant.refresh_token or grant.access_token, self.transport)
            raise
        return number

    def list_accounts(self) -> list[ReaderAccountStatus]:
        with self.sessions() as session:
            accounts = session.scalars(select(ReaderAccount).order_by(ReaderAccount.account_number))
            return [
                ReaderAccountStatus(
                    account.account_number, account.label, account.status,
                    account.linked_at, account.last_refreshed_at,
                )
                for account in accounts
            ]

    def unlink(self, number: int) -> UnlinkResult:
        with self.sessions.begin() as session:
            account = session.scalar(select(ReaderAccount).where(ReaderAccount.account_number == number))
            if account is None:
                raise LookupError(number)
            encrypted = account.encrypted_refresh_token
            session.delete(account)
        try:
            revoked = revoke(self.cipher.decrypt(encrypted), self.transport)
        except DecryptionError:
            revoked = False
        return UnlinkResult(number, revoked)

    def access_token(self, number: int) -> Secret:
        """Return a fresh access token, or mark the account for reconnection."""
        with self.sessions() as session:
            account = session.scalar(select(ReaderAccount).where(ReaderAccount.account_number == number))
            if account is None or account.status != "linked":
                raise ReconnectRequired(number)
            encrypted = account.encrypted_refresh_token
        try:
            grant = refresh_access(self.client, self.cipher.decrypt(encrypted), self.transport)
        except (InvalidGrant, DecryptionError):
            with self.sessions.begin() as session:
                session.execute(
                    update(ReaderAccount)
                    .where(ReaderAccount.account_number == number)
                    .values(status="reconnect_required")
                )
            raise ReconnectRequired(number) from None
        values: dict[str, object] = {"last_refreshed_at": self.clock()}
        if grant.refresh_token is not None:
            values["encrypted_refresh_token"] = self.cipher.encrypt(grant.refresh_token.value)
        with self.sessions.begin() as session:
            session.execute(
                update(ReaderAccount).where(ReaderAccount.account_number == number).values(**values)
            )
        return grant.access_token

    def _consume(self, state: str) -> tuple[int, Secret]:
        """Delete the pending state in its own transaction so it can never be reused."""
        found = None
        with self.sessions.begin() as session:
            pending = session.get(OAuthState, _hash(state), with_for_update=True)
            if pending is not None:
                found = (pending.account_number, pending.expires_at, pending.encrypted_code_verifier)
                session.delete(pending)
        if found is None or found[1] <= self.clock():
            raise OAuthError("This link has expired or was already used. Start the link again.")
        try:
            return found[0], self.cipher.decrypt(found[2])
        except DecryptionError:
            raise OAuthError("This link could not be verified. Start the link again.") from None

    def _is_linked(self, subject: str) -> bool:
        with self.sessions() as session:
            return session.scalar(
                select(ReaderAccount.id).where(ReaderAccount.google_subject == subject)
            ) is not None

    def _store(self, number: int, subject: str, scopes: str, refresh_token: Secret) -> None:
        try:
            with self.sessions.begin() as session:
                other = session.scalar(select(ReaderAccount).where(ReaderAccount.google_subject == subject))
                if other is not None and other.account_number != number:
                    raise OAuthError(
                        f"This Google account is already linked as reader account {other.account_number}.", 409
                    )
                account = session.scalar(select(ReaderAccount).where(ReaderAccount.account_number == number))
                if account is not None and account.google_subject != subject:
                    raise OAuthError(
                        f"Reader account {number} is linked to a different Google account. Unlink it first.", 409
                    )
                encrypted = self.cipher.encrypt(refresh_token.value)
                if account is None:
                    session.add(ReaderAccount(
                        account_number=number, google_subject=subject, status="linked",
                        encrypted_refresh_token=encrypted, granted_scopes=scopes, linked_at=self.clock(),
                    ))
                else:
                    account.status = "linked"
                    account.encrypted_refresh_token = encrypted
                    account.granted_scopes = scopes
                    account.linked_at = self.clock()
                    account.last_refreshed_at = None
        except IntegrityError:
            raise OAuthError("Another link for this account finished at the same time. Check the list.", 409) from None


def _page(message: str, status_code: int) -> HTMLResponse:
    body = (
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        "<title>Reader account link</title>"
        f"<p>{html.escape(message)}</p></html>"
    )
    return HTMLResponse(
        body, status_code=status_code,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


def reader_account_router(
    linking: ReaderLinking, admin: Callable[..., object] | None = None
) -> APIRouter:
    """Serve the linking routes. `admin` is the administrator role check when sign-in is on.

    Without it, the routes fall back to ADMIN_SETUP_KEY and answer only loopback clients.
    """
    router = APIRouter(prefix="/admin/reader-accounts", include_in_schema=False)
    bearer = HTTPBearer(auto_error=False)

    def local_only(request: Request) -> None:
        if request.client is None or request.client.host not in LOOPBACK_HOSTS:
            raise HTTPException(status_code=404)

    def setup_key_only(
        request: Request,
        access: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> None:
        local_only(request)
        key = linking.admin_key
        if key is None or access is None or not secrets.compare_digest(
            access.credentials.encode("utf-8"), key.encode("utf-8")
        ):
            raise HTTPException(
                status_code=401, detail="Admin authorization required.",
                headers={"WWW-Authenticate": "Bearer"},
            )

    admin_only = admin or setup_key_only

    @router.post("/{number}/link", dependencies=[Depends(admin_only)])
    def start_link(number: AccountNumber, response: Response) -> LinkStart:
        response.headers["Cache-Control"] = "no-store"
        return LinkStart(linking.start(number))

    @router.get("/callback", dependencies=[Depends(local_only)])
    def callback(state: str | None = None, code: str | None = None, error: str | None = None) -> HTMLResponse:
        if error or not state or not code:
            linking.cancel(state)
            return _page("Google sign-in was cancelled or did not complete. Start the link again.", 400)
        try:
            number = linking.complete(state, code)
        except OAuthError as failure:
            return _page(str(failure), failure.status_code)
        return _page(f"Reader account {number} is linked. You can close this tab.", 200)

    @router.get("", dependencies=[Depends(admin_only)])
    def list_accounts(response: Response) -> list[ReaderAccountStatus]:
        response.headers["Cache-Control"] = "no-store"
        return linking.list_accounts()

    @router.delete("/{number}", dependencies=[Depends(admin_only)])
    def unlink(number: AccountNumber) -> UnlinkResult:
        try:
            return linking.unlink(number)
        except LookupError:
            raise HTTPException(status_code=404, detail="Reader account not linked.") from None

    return router


def reader_linking_from_environment() -> ReaderLinking | None:
    """Enable linking when ADMIN_SETUP_KEY or sign-in is configured. Other settings must then be valid."""
    admin_key = os.getenv("ADMIN_SETUP_KEY") or None
    if admin_key is None and not os.getenv("SIGNIN_CLIENT_ID", "").strip():
        return None
    return ReaderLinking(
        client=load_oauth_client(),
        cipher=load_cipher(),
        sessions=make_session_factory(make_engine()),
        admin_key=admin_key,
    )
