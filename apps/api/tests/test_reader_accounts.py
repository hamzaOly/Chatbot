import base64
import hashlib
import json
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, parse_qsl, urlsplit

import httpx
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.crypto import TokenCipher
from app.google_oauth import READER_SCOPES, OAuthClient
from app.main import create_app
from app.models import OAuthState, ReaderAccount
from app.reader_accounts import ReaderLinking, ReconnectRequired
from db_support import MigratedDatabaseCase


ADMIN_KEY = "fake-admin-key-" + "x" * 32
ADMIN = {"Authorization": f"Bearer {ADMIN_KEY}"}
CALLBACK = "/admin/reader-accounts/callback"
CLIENT = OAuthClient("fake-client-id", "fake-client-secret")
SCOPES = " ".join(sorted(READER_SCOPES))
LOCAL = ("127.0.0.1", 50000)
WRITE_SCOPE = "https://www.googleapis.com/auth/classroom.courses"


def id_token(subject, audience=CLIENT.client_id):
    def part(value):
        return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()

    claims = {"iss": "https://accounts.google.com", "aud": audience, "sub": subject,
              "exp": int(time.time()) + 3600}
    return f"{part({'alg': 'RS256'})}.{part(claims)}.fake-signature"


def code_reply(subject="fake-subject-a", refresh="fake-refresh-a", scope=SCOPES, audience=CLIENT.client_id):
    payload = {"access_token": "fake-access-token", "expires_in": 3599, "token_type": "Bearer",
               "scope": scope, "id_token": id_token(subject, audience)}
    if refresh:
        payload["refresh_token"] = refresh
    return 200, payload


def challenge_of(verifier):
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


class FakeGoogle:
    """Simulates Google's token and revoke endpoints."""

    def __init__(self):
        self.code_reply = code_reply()
        self.refresh_reply = (200, {"access_token": "fake-fresh-access", "expires_in": 3599})
        self.calls = []

    def __call__(self, request):
        form = dict(parse_qsl(request.content.decode()))
        self.calls.append((request.url.path, form))
        if request.url.path == "/revoke":
            return httpx.Response(200)
        status, payload = self.code_reply if form.get("grant_type") == "authorization_code" else self.refresh_reply
        return httpx.Response(status, json=payload)

    def revoked(self):
        return [form["token"] for path, form in self.calls if path == "/revoke"]

    def token_requests(self):
        return [form for path, form in self.calls if path == "/token"]


class ReaderLinkingTests(MigratedDatabaseCase):
    def setUp(self):
        super().setUp()
        self.google = FakeGoogle()
        self.cipher = TokenCipher(Fernet.generate_key())
        self.linking = ReaderLinking(
            CLIENT, self.cipher, self.sessions, ADMIN_KEY, transport=httpx.MockTransport(self.google)
        )
        self.client = self.enterContext(TestClient(create_app(reader_linking=self.linking), client=LOCAL))

    def start(self, number=1):
        response = self.client.post(f"/admin/reader-accounts/{number}/link", headers=ADMIN)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        query = parse_qs(urlsplit(response.json()["authorization_url"]).query)
        return {key: values[0] for key, values in query.items()}

    def link(self, number=1, reply=None):
        if reply is not None:
            self.google.code_reply = reply
        params = self.start(number)
        return self.client.get(CALLBACK, params={"state": params["state"], "code": "fake-code"})

    def account(self, number):
        with self.sessions() as session:
            return session.scalar(select(ReaderAccount).where(ReaderAccount.account_number == number))

    def test_admin_routes_require_the_key_and_a_local_client(self):
        for headers in ({}, {"Authorization": "Bearer wrong-key"}):
            with self.subTest(headers=headers):
                self.assertEqual(self.client.post("/admin/reader-accounts/1/link", headers=headers).status_code, 401)
                self.assertEqual(self.client.get("/admin/reader-accounts", headers=headers).status_code, 401)
        self.assertEqual(self.client.post("/admin/reader-accounts/5/link", headers=ADMIN).status_code, 422)
        with TestClient(create_app(reader_linking=self.linking), client=("203.0.113.5", 50000)) as remote:
            self.assertEqual(remote.post("/admin/reader-accounts/1/link", headers=ADMIN).status_code, 404)
            self.assertEqual(remote.get(CALLBACK, params={"state": "s", "code": "c"}).status_code, 404)
        self.assertEqual(self.google.calls, [])

    def test_start_stores_only_a_state_hash_and_an_encrypted_verifier(self):
        params = self.start()
        self.assertEqual(params["client_id"], CLIENT.client_id)
        self.assertEqual(set(params["scope"].split()), READER_SCOPES)
        with self.sessions() as session:
            pending, = session.scalars(select(OAuthState)).all()
        self.assertEqual(pending.state_hash, hashlib.sha256(params["state"].encode()).hexdigest())
        self.assertEqual(pending.account_number, 1)
        verifier = self.cipher.decrypt(pending.encrypted_code_verifier).value
        self.assertNotIn(verifier.encode(), pending.encrypted_code_verifier)
        self.assertEqual(challenge_of(verifier), params["code_challenge"])

    def test_successful_link_stores_an_encrypted_token_and_consumes_the_state(self):
        params = self.start()
        response = self.client.get(CALLBACK, params={"state": params["state"], "code": "fake-code"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("Reader account 1 is linked", response.text)
        self.assertEqual(response.headers["Referrer-Policy"], "no-referrer")

        request, = self.google.token_requests()
        self.assertEqual((request["code"], request["client_secret"]), ("fake-code", CLIENT.client_secret))
        self.assertEqual(challenge_of(request["code_verifier"]), params["code_challenge"])

        account = self.account(1)
        self.assertEqual((account.status, account.google_subject), ("linked", "fake-subject-a"))
        self.assertEqual(account.granted_scopes, SCOPES)
        self.assertNotIn(b"fake-refresh-a", account.encrypted_refresh_token)
        self.assertEqual(self.cipher.decrypt(account.encrypted_refresh_token).value, "fake-refresh-a")
        self.assertEqual(self.google.revoked(), [])

        reused = self.client.get(CALLBACK, params={"state": params["state"], "code": "fake-code"})
        self.assertEqual(reused.status_code, 400)
        self.assertIn("expired or was already used", reused.text)
        self.assertEqual(len(self.google.token_requests()), 1)

    def test_unknown_or_expired_state_never_reaches_google(self):
        self.assertEqual(self.client.get(CALLBACK, params={"state": "unknown", "code": "c"}).status_code, 400)
        params = self.start()
        self.linking.clock = lambda: datetime.now(UTC) + timedelta(minutes=11)
        self.assertEqual(self.client.get(CALLBACK, params={"state": params["state"], "code": "c"}).status_code, 400)
        self.assertEqual(self.google.calls, [])

    def test_cancelled_consent_consumes_the_state(self):
        params = self.start()
        response = self.client.get(CALLBACK, params={"state": params["state"], "error": "access_denied"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("cancelled", response.text)
        self.assertEqual(self.client.get(CALLBACK, params={"state": params["state"], "code": "c"}).status_code, 400)
        self.assertEqual(self.google.calls, [])

    def test_wrong_scopes_are_rejected_and_the_new_grant_revoked(self):
        for name, scope in {
            "missing a scope": SCOPES.replace("openid", ""),
            "extra write scope": SCOPES + " " + WRITE_SCOPE,
        }.items():
            with self.subTest(name):
                self.google.calls.clear()
                response = self.link(reply=code_reply(scope=scope))
                self.assertEqual(response.status_code, 400)
                self.assertIn("different permissions", response.text)
                self.assertEqual(self.google.revoked(), ["fake-refresh-a"])
                self.assertIsNone(self.account(1))

    def test_older_coursework_scope_name_is_accepted(self):
        alias = SCOPES.replace(
            "classroom.coursework.students.readonly", "classroom.student-submissions.students.readonly"
        )
        self.assertEqual(self.link(reply=code_reply(scope=alias)).status_code, 200)
        self.assertEqual(self.account(1).granted_scopes, SCOPES)

    def test_missing_refresh_token_is_rejected(self):
        response = self.link(reply=code_reply(refresh=None))
        self.assertEqual(response.status_code, 400)
        self.assertIn("did not return a refresh token", response.text)
        self.assertEqual(self.google.revoked(), ["fake-access-token"])
        self.assertIsNone(self.account(1))

    def test_unverifiable_identity_is_rejected(self):
        response = self.link(reply=code_reply(audience="another-client"))
        self.assertEqual(response.status_code, 502)
        self.assertIsNone(self.account(1))

    def test_one_google_account_cannot_take_two_numbers(self):
        self.assertEqual(self.link(1).status_code, 200)
        response = self.link(2, reply=code_reply(refresh="fake-refresh-a2"))
        self.assertEqual(response.status_code, 409)
        self.assertIn("already linked as reader account 1", response.text)
        # Revoking would also end account 1's grant at Google, so it must not happen.
        self.assertEqual(self.google.revoked(), [])
        self.assertIsNone(self.account(2))
        self.assertEqual(self.cipher.decrypt(self.account(1).encrypted_refresh_token).value, "fake-refresh-a")

    def test_a_number_linked_to_another_account_is_refused(self):
        self.assertEqual(self.link(1).status_code, 200)
        response = self.link(1, reply=code_reply(subject="fake-subject-b", refresh="fake-refresh-b"))
        self.assertEqual(response.status_code, 409)
        self.assertIn("Unlink it first", response.text)
        self.assertEqual(self.google.revoked(), ["fake-refresh-b"])
        self.assertEqual(self.account(1).google_subject, "fake-subject-a")

    def test_relinking_the_same_account_replaces_the_token(self):
        self.assertEqual(self.link(1).status_code, 200)
        with self.sessions.begin() as session:
            session.scalar(select(ReaderAccount)).status = "reconnect_required"
        self.assertEqual(self.link(1, reply=code_reply(refresh="fake-refresh-new")).status_code, 200)
        account = self.account(1)
        self.assertEqual(account.status, "linked")
        self.assertEqual(self.cipher.decrypt(account.encrypted_refresh_token).value, "fake-refresh-new")

    def test_google_errors_during_code_exchange(self):
        for reply, status in [((400, {"error": "invalid_grant"}), 400), ((500, {"error": "private"}), 502)]:
            with self.subTest(status=status):
                response = self.link(reply=reply)
                self.assertEqual(response.status_code, status)
                self.assertNotIn("private", response.text)
                self.assertIsNone(self.account(1))

    def test_account_list_never_returns_tokens(self):
        self.link(1)
        response = self.client.get("/admin/reader-accounts", headers=ADMIN)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        entry, = response.json()
        self.assertEqual(set(entry), {"account_number", "label", "status", "linked_at", "last_refreshed_at"})
        self.assertNotIn("fake-refresh-a", response.text)
        self.assertNotIn("fake-subject-a", response.text)

    def test_unlink_revokes_at_google_and_deletes_the_record(self):
        self.link(1)
        response = self.client.delete("/admin/reader-accounts/1", headers=ADMIN)
        self.assertEqual(response.json(), {"account_number": 1, "revoked_at_google": True})
        self.assertEqual(self.google.revoked(), ["fake-refresh-a"])
        self.assertIsNone(self.account(1))
        self.assertEqual(self.client.delete("/admin/reader-accounts/1", headers=ADMIN).status_code, 404)

    def test_refresh_updates_one_account_and_invalid_grant_marks_only_that_account(self):
        self.link(1)
        self.link(2, reply=code_reply(subject="fake-subject-b", refresh="fake-refresh-b"))
        self.assertEqual(self.linking.access_token(1).value, "fake-fresh-access")
        self.assertIsNotNone(self.account(1).last_refreshed_at)

        self.google.refresh_reply = (400, {"error": "invalid_grant"})
        with self.assertRaises(ReconnectRequired):
            self.linking.access_token(2)
        self.assertEqual(self.account(2).status, "reconnect_required")
        self.assertEqual(self.account(1).status, "linked")

        calls = len(self.google.calls)
        with self.assertRaises(ReconnectRequired):
            self.linking.access_token(2)
        self.assertEqual(len(self.google.calls), calls)

    def test_tokens_and_secrets_never_reach_logs(self):
        with self.assertLogs(level="DEBUG") as logs:
            params = self.start()
            self.client.get(CALLBACK, params={"state": params["state"], "code": "fake-code"})
            self.linking.access_token(1)
            self.client.get("/admin/reader-accounts", headers=ADMIN)
        output = "\n".join(logs.output)
        verifier = self.google.token_requests()[0]["code_verifier"]
        for secret in ("fake-refresh-a", "fake-access-token", "fake-fresh-access",
                       CLIENT.client_secret, verifier, ADMIN_KEY):
            self.assertNotIn(secret, output)

    def test_linking_is_disabled_without_configuration_and_needs_a_long_key(self):
        with TestClient(create_app(), client=LOCAL) as plain:
            self.assertEqual(plain.post("/admin/reader-accounts/1/link", headers=ADMIN).status_code, 404)
            self.assertEqual(plain.get(CALLBACK).status_code, 404)
        with self.assertRaises(ValueError):
            ReaderLinking(CLIENT, self.cipher, self.sessions, "short-key")
