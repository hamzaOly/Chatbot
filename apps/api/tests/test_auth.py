import io
import json
import logging
import time
from datetime import UTC, datetime, timedelta
from unittest import TestCase

from cryptography import x509
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient
from google.auth import crypt
from google.auth import jwt as google_jwt
from sqlalchemy import select, text

from app.auth import (
    AMMAN, COOKIE_NAME, SESSION_CAP, Auth, google_id_token_verifier, mask_email,
)
from app.crypto import TokenCipher
from app.google_oauth import OAuthClient
from app.homework import HomeworkAnswers
from app.main import create_app
from app.models import AppUser, AuditEvent, UserSession
from app.reader_accounts import ReaderLinking
from app.users import main as users_main
from db_support import MigratedDatabaseCase


CLIENT_ID = "fake-signin-client.apps.googleusercontent.com"
ORIGIN = {"Origin": "http://localhost:8000"}
EMAIL_A = "parent.a@example.test"
EMAIL_B = "parent.b@example.test"


def signing_key(key_id):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "fake-google-signer")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(1).not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    return crypt.RSASigner.from_string(pem, key_id=key_id), cert.public_bytes(serialization.Encoding.PEM).decode()


SIGNER, CERT = signing_key("fake-key-1")
OTHER_SIGNER, _ = signing_key("fake-key-1")


class FakeCertsResponse:
    status = 200
    headers = {}

    def __init__(self, certs):
        self.data = json.dumps(certs).encode()


class FakeCerts:
    """Stands in for Google's certificate endpoint, publishing only the fake signing key."""

    def __call__(self, url, method="GET", body=None, headers=None, timeout=None, **kwargs):
        return FakeCertsResponse({"fake-key-1": CERT})


def id_token(nonce, *, sub="fake-subject-a", email=EMAIL_A, name="Fake Parent A", aud=CLIENT_ID,
             iss="https://accounts.google.com", email_verified=True, expires_in=3600, signer=SIGNER):
    issued = int(time.time())
    claims = {"iss": iss, "aud": aud, "sub": sub, "email": email, "email_verified": email_verified,
              "name": name, "iat": issued, "exp": issued + expires_in}
    if nonce is not None:
        claims["nonce"] = nonce
    if expires_in < 0:
        claims["iat"] = issued - 7200
    return google_jwt.encode(signer, claims).decode()


class AuthTests(MigratedDatabaseCase):
    def setUp(self):
        super().setUp()
        self.now = datetime.now(UTC)
        self.cipher = TokenCipher(Fernet.generate_key())
        self.auth = Auth(
            CLIENT_ID, google_id_token_verifier(CLIENT_ID, request=FakeCerts()), self.cipher,
            self.sessions, clock=lambda: self.now,
        )
        self.grants = {}
        homework = HomeworkAnswers(parent_grants=self.grants, read_assignments=lambda *args: [])
        # Lessons carry no grants of their own here: access must come from the homework grants.
        lessons = HomeworkAnswers(parent_grants={}, read_assignments=lambda *args: [], topic="lessons")
        linking = ReaderLinking(OAuthClient("fake-client-id", "fake-client-secret"), self.cipher, self.sessions)
        self.app = create_app(homework=homework, lessons=lessons, reader_linking=linking, auth=self.auth)
        self.client = self.enterContext(TestClient(self.app, base_url="https://testserver"))

    # Helpers

    def nonce(self):
        return self.client.post("/auth/nonce").json()["nonce"]

    def sign_in(self, client="android", **claims):
        token = id_token(claims.pop("nonce", None) or self.nonce(), **claims)
        return self.client.post("/auth/google", json={"credential": token, "client": client}, headers=ORIGIN)

    def bearer(self, **claims):
        response = self.sign_in(**claims)
        self.assertEqual(response.status_code, 200, response.text)
        return {"Authorization": f"Bearer {response.json()['session_token']}"}

    def user_id(self, headers):
        return self.client.get("/me", headers=headers).json()["user_id"]

    def admin(self):
        headers = self.bearer(sub="fake-subject-admin", email="admin@example.test", name="Fake Admin")
        self.auth.promote_to_admin(self.user_id(headers))
        return self.bearer(sub="fake-subject-admin", email="admin@example.test", name="Fake Admin")

    def stored(self, sql):
        with self.engine.connect() as connection:
            return connection.execute(text(sql)).all()

    # Sign-in

    def test_web_sign_in_sets_a_protected_cookie_and_stores_only_hashes(self):
        nonce = self.nonce()
        response = self.sign_in(client="web", nonce=nonce)

        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual((body["role"], body["name"], body["session_token"]), ("parent", "Fake Parent A", None))
        cookie = response.headers["set-cookie"]
        for attribute in ("HttpOnly", "Secure", "SameSite=lax", "Path=/"):
            self.assertIn(attribute.lower(), cookie.lower())
        self.assertIn(f"Max-Age={int(SESSION_CAP.total_seconds())}", cookie)
        self.assertEqual(response.headers["cache-control"], "no-store")

        me = self.client.get("/me")
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["role"], "parent")

        token = self.client.cookies.get(COOKIE_NAME)
        rows = self.stored("SELECT * FROM user_session") + self.stored("SELECT * FROM sign_in_nonce")
        dump = json.dumps([[str(value) for value in row] for row in rows])
        self.assertNotIn(token, dump)
        self.assertNotIn(nonce, dump)
        users = self.stored("SELECT encrypted_email, encrypted_name FROM app_user")
        self.assertEqual(len(users), 1)
        self.assertNotIn(EMAIL_A.encode(), bytes(users[0][0]))
        self.assertEqual(self.cipher.decrypt(bytes(users[0][0])).value, EMAIL_A)

    def test_android_sign_in_returns_a_bearer_token_and_no_cookie(self):
        response = self.sign_in(client="android")

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("set-cookie", response.headers)
        headers = {"Authorization": f"Bearer {response.json()['session_token']}"}
        self.assertEqual(self.client.get("/me", headers=headers).json()["name"], "Fake Parent A")

    def test_invalid_id_tokens_are_refused(self):
        cases = {
            "wrong audience": {"aud": "another-client"},
            "wrong issuer": {"iss": "https://accounts.example.test"},
            "expired": {"expires_in": -3600},
            "bad signature": {"signer": OTHER_SIGNER},
        }
        for case, claims in cases.items():
            with self.subTest(case):
                self.assertEqual(self.sign_in(**claims).status_code, 401)
        self.assertEqual(self.sign_in(email_verified=False).status_code, 403)
        self.assertEqual(self.stored("SELECT count(*) FROM user_session")[0][0], 0)

    def test_nonce_must_exist_be_fresh_and_be_used_once(self):
        missing = id_token(None)
        unknown = id_token("fake-unknown-nonce")
        for token in (missing, unknown):
            response = self.client.post("/auth/google", json={"credential": token, "client": "android"})
            self.assertEqual(response.status_code, 401)

        token = id_token(self.nonce())
        first = self.client.post("/auth/google", json={"credential": token, "client": "android"})
        replay = self.client.post("/auth/google", json={"credential": token, "client": "android"})
        self.assertEqual((first.status_code, replay.status_code), (200, 401))

        stale = self.nonce()
        self.now += timedelta(minutes=11)
        self.assertEqual(self.sign_in(nonce=stale).status_code, 401)

    def test_web_sign_in_from_another_origin_is_refused(self):
        token = id_token(self.nonce())
        response = self.client.post("/auth/google", json={"credential": token, "client": "web"},
                                    headers={"Origin": "https://attacker.example.test"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.stored("SELECT count(*) FROM user_session")[0][0], 0)

    # Sessions

    def test_parent_session_expires_after_120_days_and_admin_after_12_hours(self):
        parent = self.bearer()
        admin = self.admin()

        self.now += timedelta(hours=12)
        self.assertEqual(self.client.get("/me", headers=admin).status_code, 401)
        self.assertEqual(self.client.get("/me", headers=parent).status_code, 200)
        self.now += timedelta(days=120)
        self.assertEqual(self.client.get("/me", headers=parent).status_code, 401)

    def test_sign_out_revokes_the_session(self):
        self.assertEqual(self.sign_in(client="web").status_code, 200)
        token = self.client.cookies.get(COOKIE_NAME)

        refused = self.client.post("/auth/sign-out", headers={"Origin": "https://attacker.example.test"})
        self.assertEqual(refused.status_code, 403)
        response = self.client.post("/auth/sign-out", headers=ORIGIN)
        self.assertEqual(response.status_code, 200)
        self.assertIn(f'{COOKIE_NAME}=""', response.headers["set-cookie"])
        self.assertEqual(self.client.get("/me").status_code, 401)
        # The server revoked the session itself, not only the browser's cookie.
        self.assertEqual(self.client.get("/me", headers={"Authorization": f"Bearer {token}"}).status_code, 401)

    def test_disabled_user_loses_sessions_and_cannot_sign_in(self):
        admin = self.admin()
        parent = self.bearer()
        parent_id = self.user_id(parent)

        response = self.client.post(f"/admin/users/{parent_id}/disable", headers=admin)

        self.assertEqual(response.json(), {"count": 1})
        self.assertEqual(self.client.get("/me", headers=parent).status_code, 401)
        self.assertEqual(self.sign_in().status_code, 403)
        own = self.client.post(f"/admin/users/{self.user_id(admin)}/disable", headers=admin)
        self.assertEqual(own.status_code, 409)

    def test_revoking_a_users_sessions_takes_effect_on_the_next_request(self):
        admin = self.admin()
        parent = self.bearer()

        response = self.client.post(f"/admin/users/{self.user_id(parent)}/revoke-sessions", headers=admin)

        self.assertEqual(response.json(), {"count": 1})
        self.assertEqual(self.client.get("/me", headers=parent).status_code, 401)

    # Extensions

    def test_extension_moves_expiry_but_never_past_one_year(self):
        admin = self.admin()
        parent = self.bearer()
        parent_id = self.user_id(parent)
        signed_in = self.now

        first = self.client.post("/admin/sessions/extend", json={"user_id": parent_id, "days": 100}, headers=admin)
        self.assertEqual(first.json(), {"extended": 1, "capped": 0, "unchanged": 0})
        self.now = signed_in + timedelta(days=200)
        expires_at = datetime.fromisoformat(self.client.get("/me", headers=parent).json()["expires_at"])
        self.assertEqual(expires_at, signed_in + timedelta(days=220))

        admin = self.admin()
        second = self.client.post("/admin/sessions/extend", json={"user_id": parent_id, "days": 365}, headers=admin)
        self.assertEqual(second.json(), {"extended": 1, "capped": 1, "unchanged": 0})
        third = self.client.post("/admin/sessions/extend", json={"user_id": parent_id, "days": 30}, headers=admin)
        self.assertEqual(third.json(), {"extended": 0, "capped": 1, "unchanged": 1})

        self.now = signed_in + SESSION_CAP - timedelta(minutes=1)
        self.assertEqual(self.client.get("/me", headers=parent).status_code, 200)
        self.now = signed_in + SESSION_CAP
        self.assertEqual(self.client.get("/me", headers=parent).status_code, 401)

        with self.sessions() as session:
            events = session.scalars(select(AuditEvent).where(AuditEvent.action == "extend_sessions").order_by(AuditEvent.id)).all()
        self.assertEqual([e.details["extended"] for e in events], [1, 1, 0])
        self.assertTrue(all(e.target_user_id == parent_id for e in events))
        self.assertNotIn("example.test", json.dumps([e.details for e in events]))

    def test_extension_to_a_date_and_for_all_parents_skips_staff_and_admins(self):
        admin = self.admin()
        self.bearer(sub="fake-subject-a")
        self.bearer(sub="fake-subject-b", email=EMAIL_B)
        until = (self.now.astimezone(AMMAN) + timedelta(days=150)).date()

        response = self.client.post("/admin/sessions/extend", json={"until": until.isoformat()}, headers=admin)

        self.assertEqual(response.json(), {"extended": 2, "capped": 0, "unchanged": 0})
        with self.sessions() as session:
            rows = session.execute(select(AppUser.role, UserSession.expires_at)
                                   .join(UserSession, UserSession.user_id == AppUser.id)
                                   .where(UserSession.revoked_at.is_(None))).all()
        expected = datetime.combine(until + timedelta(days=1), datetime.min.time(), AMMAN)
        self.assertEqual(sorted(expires == expected for role, expires in rows if role == "parent"), [True, True])
        self.assertTrue(all(expires < self.now + timedelta(days=1) for role, expires in rows if role == "admin"))

        admin_id = self.user_id(admin)
        refused = self.client.post("/admin/sessions/extend", json={"user_id": admin_id, "days": 30}, headers=admin)
        self.assertEqual(refused.status_code, 409)
        invalid = self.client.post("/admin/sessions/extend", json={"days": 30, "until": until.isoformat()},
                                   headers=admin)
        self.assertEqual(invalid.status_code, 422)

    def test_only_an_administrator_can_manage_sessions(self):
        parent = self.bearer()
        parent_id = self.user_id(parent)
        for method, path, body in (
            ("get", "/admin/sessions", None),
            ("post", "/admin/sessions/extend", {"days": 30}),
            ("post", f"/admin/users/{parent_id}/revoke-sessions", None),
            ("post", f"/admin/users/{parent_id}/disable", None),
        ):
            with self.subTest(path):
                kwargs = {"json": body} if body else {}
                self.assertEqual(getattr(self.client, method)(path, headers=parent, **kwargs).status_code, 403)
                self.assertEqual(getattr(self.client, method)(path, **kwargs).status_code, 401)

    def test_cookie_requests_that_change_state_need_the_assistants_origin(self):
        admin = self.admin()
        self.auth.revoke_user_sessions(None, self.user_id(admin))
        self.assertEqual(self.sign_in(client="web", sub="fake-subject-admin", email="admin@example.test").status_code, 200)

        refused = self.client.post("/admin/sessions/extend", json={"days": 30},
                                   headers={"Origin": "https://attacker.example.test"})
        missing = self.client.post("/admin/sessions/extend", json={"days": 30})
        allowed = self.client.post("/admin/sessions/extend", json={"days": 30}, headers=ORIGIN)
        self.assertEqual((refused.status_code, missing.status_code, allowed.status_code), (403, 403, 200))

    def test_session_list_masks_emails_and_never_shows_tokens(self):
        admin = self.admin()
        parent = self.bearer()

        response = self.client.get("/admin/sessions", headers=admin)

        text_body = response.text
        self.assertIn("p***@example.test", text_body)
        self.assertNotIn(EMAIL_A, text_body)
        self.assertNotIn(parent["Authorization"].removeprefix("Bearer "), text_body)
        self.assertNotIn("token_hash", text_body)

    def test_tokens_never_reach_the_logs(self):
        records = []
        handler = logging.Handler(level=logging.DEBUG)
        handler.emit = records.append
        root = logging.getLogger()
        previous = root.level
        root.addHandler(handler)
        root.setLevel(logging.DEBUG)
        try:
            token = id_token(self.nonce())
            response = self.client.post("/auth/google", json={"credential": token, "client": "android"})
            session_token = response.json()["session_token"]
            self.client.get("/me", headers={"Authorization": f"Bearer {session_token}"})
        finally:
            root.removeHandler(handler)
            root.setLevel(previous)
        logged = "\n".join(record.getMessage() for record in records)
        for secret in (token, session_token, EMAIL_A):
            self.assertNotIn(secret, logged)

    # Other routes

    def test_reader_routes_need_the_administrator_role(self):
        parent = self.bearer()
        admin = self.admin()

        self.assertEqual(self.client.get("/admin/reader-accounts", headers=parent).status_code, 403)
        self.assertEqual(self.client.get("/admin/reader-accounts").status_code, 401)
        self.assertEqual(self.client.get("/admin/reader-accounts", headers=admin).json(), [])

    def test_children_list_only_the_signed_in_parents_current_grants(self):
        parent_a = self.bearer()
        parent_b = self.bearer(sub="fake-subject-b", email=EMAIL_B, name="Fake Parent B")
        self.grants[str(self.user_id(parent_a))] = {"fake-child-a": "fake-section-5b"}

        response = self.client.get("/children", headers=parent_a)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [{"child_id": "fake-child-a", "name": "fake-child-a"}])
        self.assertNotIn("fake-section-5b", response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(self.client.get("/children", headers=parent_b).json(), [])
        self.assertEqual(self.client.get("/children").status_code, 401)

        self.grants.clear()
        self.assertEqual(self.client.get("/children", headers=parent_a).json(), [])

    def test_lessons_follow_the_session_and_current_grants(self):
        path = "/children/fake-child-a/lessons"
        parent_a = self.bearer()
        parent_b = self.bearer(sub="fake-subject-b", email=EMAIL_B, name="Fake Parent B")
        self.grants[str(self.user_id(parent_a))] = {"fake-child-a": "fake-section-5b"}

        response = self.client.get(path, headers=parent_a)
        self.assertEqual((response.status_code, response.json()["status"]), (200, "empty"))
        self.assertIn("No published lessons were found", response.json()["message"])
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(self.client.get(path, headers=parent_b).status_code, 404)
        self.assertEqual(self.client.get(path).status_code, 401)
        self.grants.clear()
        self.assertEqual(self.client.get(path, headers=parent_a).status_code, 404)

    def test_homework_follows_the_session_and_current_grants(self):
        parent_a = self.bearer(sub="fake-subject-a")
        parent_b = self.bearer(sub="fake-subject-b", email=EMAIL_B)
        self.grants[str(self.user_id(parent_a))] = {"fake-child-a": "fake-section-5b"}

        self.assertEqual(self.client.get("/children/fake-child-a/homework", headers=parent_a).status_code, 200)
        self.assertEqual(self.client.get("/children/fake-child-a/homework", headers=parent_b).status_code, 404)
        self.assertEqual(self.client.get("/children/fake-child-a/homework").status_code, 401)

        self.grants.clear()
        self.assertEqual(self.client.get("/children/fake-child-a/homework", headers=parent_a).status_code, 404)

    def test_demo_page_is_served_only_when_switched_on(self):
        self.assertEqual(self.client.get("/signin-demo").status_code, 404)

        self.auth.demo_page = True
        with TestClient(create_app(auth=self.auth)) as client:
            page = client.get("/signin-demo")
        self.assertEqual(page.status_code, 200)
        self.assertIn(f'data-client-id="{CLIENT_ID}"', page.text)
        self.assertEqual(page.headers["cache-control"], "no-store")

    def test_local_command_lists_masked_users_and_promotes_one(self):
        parent = self.bearer()
        parent_id = self.user_id(parent)

        listed = io.StringIO()
        self.assertEqual(users_main(["list"], listed, self.auth), 0)
        self.assertIn("p***@example.test", listed.getvalue())
        self.assertNotIn(EMAIL_A, listed.getvalue())

        promoted = io.StringIO()
        self.assertEqual(users_main(["promote", str(parent_id)], promoted, self.auth), 0)
        self.assertEqual(self.client.get("/me", headers=parent).status_code, 401)
        self.assertEqual(self.client.get("/me", headers=self.bearer()).json()["role"], "admin")
        self.assertEqual(users_main(["promote", "9999"], io.StringIO(), self.auth), 1)
        with self.sessions() as session:
            event = session.scalars(select(AuditEvent).where(AuditEvent.action == "promote_admin")).one()
        self.assertEqual((event.actor_user_id, event.target_user_id), (None, parent_id))


class EmailMaskTests(TestCase):
    def test_mask_email(self):
        self.assertEqual(mask_email("parent.a@example.test"), "p***@example.test")
        self.assertEqual(mask_email("broken"), "***")
