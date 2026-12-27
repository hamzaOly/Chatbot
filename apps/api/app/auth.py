"""Google sign-in, the assistant's own sessions, and administrator session controls."""

import hashlib
import html
import os
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from google.auth.exceptions import GoogleAuthError
from google.auth.transport import Request as GoogleRequest
from google.auth.transport.requests import Request as RequestsTransport
from google.oauth2 import id_token as google_id_token
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from .crypto import DecryptionError, TokenCipher, load_cipher
from .db import make_engine, make_session_factory
from .models import AppUser, AuditEvent, FamilyMember, SignInNonce, UserSession


AMMAN = ZoneInfo("Asia/Amman")
NONCE_LIFETIME = timedelta(minutes=10)
SESSION_LIFETIMES = {
    "parent": timedelta(days=120),
    # No account has this role yet. Teachers keep the parent role, and messages.py asks them to
    # sign in again more often.
    "staff": timedelta(hours=12),
    "admin": timedelta(hours=12),
}
SESSION_CAP = timedelta(days=365)
LAST_USED_INTERVAL = timedelta(days=1)
COOKIE_NAME = "al_safwa_session"
GOOGLE_ISSUERS = frozenset({"accounts.google.com", "https://accounts.google.com"})
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
DEFAULT_ORIGINS = frozenset({"http://localhost:8000"})
DEMO_PAGE = Path(__file__).with_name("signin_demo.html")
NO_STORE = {"Cache-Control": "no-store"}

IdTokenVerifier = Callable[[str], dict[str, Any]]


class SignInError(Exception):
    """A Google sign-in was refused. The message is safe to show the user."""

    def __init__(self, message: str, status_code: int = 401) -> None:
        super().__init__(message)
        self.status_code = status_code


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _utc_now() -> datetime:
    return datetime.now(UTC)


def mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    return f"{local[:1]}***@{domain}" if local and domain else "***"


def google_id_token_verifier(client_id: str, request: GoogleRequest | None = None) -> IdTokenVerifier:
    """Verify the signature against Google's published keys, then the audience and expiry."""
    transport = request or RequestsTransport()

    def verify(token: str) -> dict[str, Any]:
        try:
            claims = google_id_token.verify_oauth2_token(
                token, transport, audience=client_id, clock_skew_in_seconds=10
            )
        except (ValueError, GoogleAuthError):
            raise SignInError("Google sign-in could not be verified. Try again.") from None
        return dict(claims)

    return verify


@dataclass(frozen=True)
class SignedInUser:
    user_id: int
    role: str
    session_id: int
    signed_in_at: datetime
    expires_at: datetime
    from_cookie: bool


@dataclass(frozen=True)
class SignInResult:
    user_id: int
    role: str
    name: str | None
    expires_at: datetime
    cookie_until: datetime
    session_token: str = field(repr=False)


@dataclass(frozen=True)
class ExtendResult:
    extended: int
    capped: int
    unchanged: int


@dataclass(frozen=True)
class SessionInfo:
    session_id: int
    user_id: int
    role: str
    email: str
    client: str
    signed_in_at: datetime
    expires_at: datetime
    cap_at: datetime
    last_used_at: datetime | None


@dataclass(frozen=True)
class UserInfo:
    user_id: int
    role: str
    status: str
    email: str
    last_sign_in_at: datetime | None


@dataclass(frozen=True)
class AccountInfo:
    user_id: int
    role: str
    status: str
    last_sign_in_at: datetime | None
    family_ids: list[int]


@dataclass
class Auth:
    client_id: str
    verify_id_token: IdTokenVerifier
    cipher: TokenCipher
    sessions: sessionmaker[Session]
    origins: frozenset[str] = DEFAULT_ORIGINS
    clock: Callable[[], datetime] = _utc_now
    demo_page: bool = False

    # Sign-in

    def new_nonce(self) -> str:
        nonce = secrets.token_urlsafe(32)
        now = self.clock()
        with self.sessions.begin() as session:
            session.execute(delete(SignInNonce).where(SignInNonce.expires_at <= now))
            session.add(SignInNonce(nonce_hash=_hash(nonce), expires_at=now + NONCE_LIFETIME))
        return nonce

    def _consume_nonce(self, nonce: str) -> bool:
        with self.sessions.begin() as session:
            row = session.execute(
                delete(SignInNonce).where(SignInNonce.nonce_hash == _hash(nonce))
                .returning(SignInNonce.expires_at)
            ).first()
        return row is not None and row[0] > self.clock()

    def sign_in(self, id_token: str, client: str) -> SignInResult:
        claims = self.verify_id_token(id_token)
        if claims.get("aud") != self.client_id or claims.get("iss") not in GOOGLE_ISSUERS:
            raise SignInError("Google sign-in could not be verified. Try again.")
        nonce = claims.get("nonce")
        if not isinstance(nonce, str) or not nonce or not self._consume_nonce(nonce):
            raise SignInError("This sign-in has expired or was already used. Sign in again.")
        subject, email = claims.get("sub"), claims.get("email")
        if not isinstance(subject, str) or not subject:
            raise SignInError("Google sign-in could not be verified. Try again.")
        if claims.get("email_verified") is not True or not isinstance(email, str) or "@" not in email:
            raise SignInError("A Google account with a verified email address is required.", 403)
        name = claims.get("name") if isinstance(claims.get("name"), str) else None

        now = self.clock()
        token = secrets.token_urlsafe(32)
        encrypted_name = self.cipher.encrypt(name) if name else None
        try:
            with self.sessions.begin() as session:
                user = session.scalar(
                    select(AppUser).where(AppUser.google_subject == subject).with_for_update()
                )
                if user is None:
                    user = AppUser(
                        google_subject=subject, role="parent", status="active",
                        encrypted_email=self.cipher.encrypt(email), encrypted_name=encrypted_name,
                        last_sign_in_at=now,
                    )
                    session.add(user)
                    session.flush()
                elif user.status != "active":
                    raise SignInError("This account is disabled. Contact the school.", 403)
                else:
                    user.encrypted_email = self.cipher.encrypt(email)
                    user.encrypted_name = encrypted_name
                    user.last_sign_in_at = now
                expires_at = now + SESSION_LIFETIMES[user.role]
                session.add(UserSession(
                    token_hash=_hash(token), user_id=user.id, client=client,
                    signed_in_at=now, expires_at=expires_at,
                ))
                result = SignInResult(user.id, user.role, name, expires_at, now + SESSION_CAP, token)
        except IntegrityError:
            raise SignInError("Another sign-in finished at the same time. Sign in again.", 409) from None
        return result

    # Sessions

    def authenticate(self, token: str, *, from_cookie: bool) -> SignedInUser | None:
        now = self.clock()
        with self.sessions.begin() as session:
            row = session.execute(
                select(UserSession, AppUser)
                .join(AppUser, AppUser.id == UserSession.user_id)
                .where(UserSession.token_hash == _hash(token))
            ).first()
            if row is None:
                return None
            stored, user = row
            if (
                stored.revoked_at is not None
                or stored.expires_at <= now
                or now >= stored.signed_in_at + SESSION_CAP
                or user.status != "active"
            ):
                return None
            if stored.last_used_at is None or now - stored.last_used_at >= LAST_USED_INTERVAL:
                stored.last_used_at = now
            return SignedInUser(
                user.id, user.role, stored.id, stored.signed_in_at, stored.expires_at, from_cookie)

    def sign_out(self, session_id: int) -> None:
        with self.sessions.begin() as session:
            session.execute(
                update(UserSession).where(UserSession.id == session_id, UserSession.revoked_at.is_(None))
                .values(revoked_at=self.clock())
            )

    def display_name(self, user_id: int) -> str | None:
        with self.sessions() as session:
            encrypted = session.scalar(select(AppUser.encrypted_name).where(AppUser.id == user_id))
        if encrypted is None:
            return None
        try:
            return self.cipher.decrypt(encrypted).value
        except DecryptionError:
            return None

    def _email(self, encrypted: bytes) -> str:
        try:
            return mask_email(self.cipher.decrypt(encrypted).value)
        except DecryptionError:
            return "unavailable"

    # Administration

    def list_sessions(self) -> list[SessionInfo]:
        now = self.clock()
        with self.sessions() as session:
            rows = session.execute(
                select(UserSession, AppUser)
                .join(AppUser, AppUser.id == UserSession.user_id)
                .where(
                    UserSession.revoked_at.is_(None), UserSession.expires_at > now,
                    AppUser.status == "active",
                )
                .order_by(UserSession.expires_at)
            ).all()
            return [
                SessionInfo(
                    stored.id, user.id, user.role, self._email(user.encrypted_email), stored.client,
                    stored.signed_in_at, stored.expires_at, stored.signed_in_at + SESSION_CAP,
                    stored.last_used_at,
                )
                for stored, user in rows
            ]

    def list_users(self) -> list[UserInfo]:
        with self.sessions() as session:
            users = session.scalars(select(AppUser).order_by(AppUser.last_sign_in_at.desc().nulls_last()))
            return [
                UserInfo(user.id, user.role, user.status, self._email(user.encrypted_email),
                         user.last_sign_in_at)
                for user in users
            ]

    def extend_sessions(
        self, actor_id: int | None, *, user_id: int | None = None, days: int | None = None,
        until: date | None = None,
    ) -> ExtendResult:
        """Extend active parent sessions, never past one year from their Google sign-in."""
        if (days is None) == (until is None):
            raise ValueError("Give either days or until.")
        now = self.clock()
        extended = capped = unchanged = 0
        with self.sessions.begin() as session:
            if user_id is not None:
                user = session.get(AppUser, user_id)
                if user is None:
                    raise LookupError(user_id)
                if user.role != "parent":
                    raise PermissionError("Only parent sessions can be extended.")
            query = (
                select(UserSession)
                .join(AppUser, AppUser.id == UserSession.user_id)
                .where(
                    AppUser.role == "parent", AppUser.status == "active",
                    UserSession.revoked_at.is_(None), UserSession.expires_at > now,
                )
                .with_for_update(of=UserSession)
            )
            if user_id is not None:
                query = query.where(AppUser.id == user_id)
            for stored in session.scalars(query):
                if days is not None:
                    target = stored.expires_at + timedelta(days=days)
                else:
                    target = datetime.combine(until + timedelta(days=1), time.min, AMMAN)
                cap = stored.signed_in_at + SESSION_CAP
                if target > cap:
                    capped += 1
                new_expiry = min(target, cap)
                if new_expiry > stored.expires_at:
                    stored.expires_at = new_expiry
                    extended += 1
                else:
                    unchanged += 1
            session.add(AuditEvent(
                actor_user_id=actor_id, target_user_id=user_id, action="extend_sessions",
                details={
                    "extended": extended, "capped": capped, "unchanged": unchanged,
                    "days": days, "until": until.isoformat() if until else None,
                    "scope": "user" if user_id is not None else "all_parents",
                },
            ))
        return ExtendResult(extended, capped, unchanged)

    def revoke_user_sessions(self, actor_id: int | None, user_id: int) -> int:
        with self.sessions.begin() as session:
            if session.get(AppUser, user_id) is None:
                raise LookupError(user_id)
            count = self._revoke_all(session, user_id)
            session.add(AuditEvent(
                actor_user_id=actor_id, target_user_id=user_id, action="revoke_sessions",
                details={"revoked": count},
            ))
        return count

    def disable_user(self, actor_id: int | None, user_id: int) -> int:
        if actor_id == user_id:
            raise PermissionError("An administrator cannot disable their own account.")
        with self.sessions.begin() as session:
            user = session.get(AppUser, user_id, with_for_update=True)
            if user is None:
                raise LookupError(user_id)
            user.status = "disabled"
            count = self._revoke_all(session, user_id)
            session.add(AuditEvent(
                actor_user_id=actor_id, target_user_id=user_id, action="disable_user",
                details={"revoked": count},
            ))
        return count

    def find_accounts(self, email: str) -> list[AccountInfo]:
        """Accounts with exactly this email. Emails are encrypted, so each one is compared."""
        wanted = email.strip().casefold()
        with self.sessions() as session:
            found = []
            for user in session.scalars(select(AppUser).order_by(AppUser.id)):
                try:
                    if self.cipher.decrypt(user.encrypted_email).value.casefold() != wanted:
                        continue
                except DecryptionError:
                    continue
                families = session.scalars(
                    select(FamilyMember.family_id).where(FamilyMember.user_id == user.id)
                    .order_by(FamilyMember.family_id)
                )
                found.append(AccountInfo(user.id, user.role, user.status, user.last_sign_in_at, list(families)))
            return found

    def delete_user(self, actor_id: int | None, user_id: int) -> None:
        """Delete an account with its sessions and family membership. Audit events keep only its number."""
        if actor_id == user_id:
            raise PermissionError("An administrator cannot delete their own account.")
        with self.sessions.begin() as session:
            user = session.get(AppUser, user_id, with_for_update=True)
            if user is None:
                raise LookupError(user_id)
            session.delete(user)
            session.add(AuditEvent(actor_user_id=actor_id, action="delete_user", details={"user_id": user_id}))

    def promote_to_admin(self, user_id: int) -> None:
        """Used by the local command. Existing sessions end so the next sign-in gets 12 hours."""
        with self.sessions.begin() as session:
            user = session.get(AppUser, user_id, with_for_update=True)
            if user is None:
                raise LookupError(user_id)
            if user.status != "active":
                raise PermissionError("A disabled account cannot become an administrator.")
            user.role = "admin"
            count = self._revoke_all(session, user_id)
            session.add(AuditEvent(
                actor_user_id=None, target_user_id=user_id, action="promote_admin",
                details={"revoked": count},
            ))

    def _revoke_all(self, session: Session, user_id: int) -> int:
        result = session.execute(
            update(UserSession)
            .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
            .values(revoked_at=self.clock())
        )
        return result.rowcount

    # Request checks

    def check_origin(self, request: Request) -> None:
        if request.headers.get("Origin") not in self.origins:
            raise HTTPException(status_code=403, detail="Request origin not allowed.", headers=NO_STORE)

    def current_user(self, request: Request) -> SignedInUser:
        header = request.headers.get("Authorization", "")
        if header.startswith("Bearer "):
            token, from_cookie = header.removeprefix("Bearer ").strip(), False
        else:
            token, from_cookie = request.cookies.get(COOKIE_NAME, ""), True
        if from_cookie and token and request.method not in SAFE_METHODS:
            self.check_origin(request)
        user = self.authenticate(token, from_cookie=from_cookie) if token else None
        if user is None:
            raise HTTPException(
                status_code=401, detail="Sign in required.",
                headers={"WWW-Authenticate": "Bearer", **NO_STORE},
            )
        return user

    def require_admin(self, request: Request) -> SignedInUser:
        user = self.current_user(request)
        if user.role != "admin":
            raise HTTPException(status_code=403, detail="Administrator access required.", headers=NO_STORE)
        return user


class GoogleSignIn(BaseModel):
    credential: str = Field(min_length=1, max_length=4096)
    client: Literal["web", "android"] = "web"


class ExtendRequest(BaseModel):
    user_id: int | None = None
    days: int | None = Field(default=None, ge=1, le=365)
    until: date | None = None

    @model_validator(mode="after")
    def one_target(self) -> "ExtendRequest":
        if (self.days is None) == (self.until is None):
            raise ValueError("Give either days or until.")
        return self


@dataclass(frozen=True)
class NonceReply:
    nonce: str


@dataclass(frozen=True)
class SignInReply:
    role: str
    name: str | None
    expires_at: datetime
    session_token: str | None = None


@dataclass(frozen=True)
class MeReply:
    user_id: int
    role: str
    name: str | None
    expires_at: datetime


@dataclass(frozen=True)
class CountReply:
    count: int


def auth_router(auth: Auth) -> APIRouter:
    router = APIRouter(include_in_schema=False)

    @router.post("/auth/nonce")
    def nonce(response: Response) -> NonceReply:
        response.headers.update(NO_STORE)
        return NonceReply(auth.new_nonce())

    @router.post("/auth/google")
    def google_sign_in(body: GoogleSignIn, request: Request, response: Response) -> SignInReply:
        if body.client == "web":
            auth.check_origin(request)
        try:
            result = auth.sign_in(body.credential, body.client)
        except SignInError as error:
            raise HTTPException(status_code=error.status_code, detail=str(error), headers=NO_STORE) from None
        response.headers.update(NO_STORE)
        if body.client == "android":
            return SignInReply(result.role, result.name, result.expires_at, result.session_token)
        # The cookie lives until the cap, so an extension needs no new cookie. The server
        # decides on every request whether the session is still valid.
        response.set_cookie(
            COOKIE_NAME, result.session_token,
            max_age=int((result.cookie_until - auth.clock()).total_seconds()),
            httponly=True, secure=True, samesite="lax", path="/",
        )
        return SignInReply(result.role, result.name, result.expires_at)

    @router.post("/auth/sign-out")
    def sign_out(response: Response, user: SignedInUser = Depends(auth.current_user)) -> CountReply:
        auth.sign_out(user.session_id)
        response.headers.update(NO_STORE)
        response.delete_cookie(COOKIE_NAME, path="/", secure=True, httponly=True, samesite="lax")
        return CountReply(1)

    @router.get("/me")
    def me(response: Response, user: SignedInUser = Depends(auth.current_user)) -> MeReply:
        response.headers.update(NO_STORE)
        return MeReply(user.user_id, user.role, auth.display_name(user.user_id), user.expires_at)

    @router.get("/admin/sessions")
    def sessions(response: Response, admin: SignedInUser = Depends(auth.require_admin)) -> list[SessionInfo]:
        response.headers.update(NO_STORE)
        return auth.list_sessions()

    @router.post("/admin/sessions/extend")
    def extend(
        body: ExtendRequest, response: Response, admin: SignedInUser = Depends(auth.require_admin),
    ) -> ExtendResult:
        response.headers.update(NO_STORE)
        try:
            return auth.extend_sessions(admin.user_id, user_id=body.user_id, days=body.days, until=body.until)
        except LookupError:
            raise HTTPException(status_code=404, detail="User not found.") from None
        except PermissionError as error:
            raise HTTPException(status_code=409, detail=str(error)) from None

    @router.post("/admin/users/{user_id}/revoke-sessions")
    def revoke(user_id: int, admin: SignedInUser = Depends(auth.require_admin)) -> CountReply:
        try:
            return CountReply(auth.revoke_user_sessions(admin.user_id, user_id))
        except LookupError:
            raise HTTPException(status_code=404, detail="User not found.") from None

    @router.post("/admin/users/{user_id}/disable")
    def disable(user_id: int, admin: SignedInUser = Depends(auth.require_admin)) -> CountReply:
        try:
            return CountReply(auth.disable_user(admin.user_id, user_id))
        except LookupError:
            raise HTTPException(status_code=404, detail="User not found.") from None
        except PermissionError as error:
            raise HTTPException(status_code=409, detail=str(error)) from None

    if auth.demo_page:

        @router.get("/signin-demo")
        def demo() -> HTMLResponse:
            page = DEMO_PAGE.read_text(encoding="utf-8").replace(
                "{{CLIENT_ID}}", html.escape(auth.client_id, quote=True)
            )
            return HTMLResponse(page, headers={**NO_STORE, "Referrer-Policy": "no-referrer"})

    return router


def auth_from_environment() -> Auth | None:
    """Enable sign-in only when SIGNIN_CLIENT_ID is set. Other settings must then be valid."""
    client_id = os.getenv("SIGNIN_CLIENT_ID", "").strip()
    if not client_id:
        return None
    origins = frozenset(
        origin.strip() for origin in os.getenv("SIGNIN_ORIGINS", "").split(",") if origin.strip()
    ) or DEFAULT_ORIGINS
    return Auth(
        client_id=client_id,
        verify_id_token=google_id_token_verifier(client_id),
        cipher=load_cipher(),
        sessions=make_session_factory(make_engine()),
        origins=origins,
        demo_page=os.getenv("SIGNIN_DEMO") == "1",
    )
