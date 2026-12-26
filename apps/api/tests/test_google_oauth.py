import base64
import hashlib
import json
import time
import unittest
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, parse_qsl, urlsplit

import httpx

from app.crypto import Secret
from app.google_oauth import (
    DEFAULT_REDIRECT_URI, READER_SCOPES, InvalidGrant, OAuthClient, OAuthError, authorization_url,
    exchange_code, id_token_subject, load_oauth_client, new_pkce_pair, normalized_scopes, revoke,
)


CLIENT = OAuthClient("fake-client-id", "fake-client-secret")
CLASSROOM = "https://www.googleapis.com/auth/classroom."


def id_token(**changes):
    claims = {"iss": "https://accounts.google.com", "aud": CLIENT.client_id,
              "sub": "fake-subject", "exp": int(time.time()) + 3600}
    claims.update(changes)

    def part(value):
        return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()

    return f"{part({'alg': 'RS256'})}.{part(claims)}.fake-signature"


class ClientFileTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "client_secret_fake.json"

    def write(self, content, mode=0o600):
        self.path.write_text(json.dumps(content))
        self.path.chmod(mode)

    def web(self, redirect_uris=(DEFAULT_REDIRECT_URI,)):
        return {"web": {"client_id": "fake-client-id", "client_secret": "fake-client-secret",
                        "redirect_uris": list(redirect_uris)}}

    def test_reads_a_web_client_and_hides_the_secret(self):
        self.write(self.web())
        client = load_oauth_client(self.path, DEFAULT_REDIRECT_URI)
        self.assertEqual((client.client_id, client.redirect_uri), ("fake-client-id", DEFAULT_REDIRECT_URI))
        self.assertNotIn("fake-client-secret", repr(client))

    def test_rejects_unsafe_or_unsuitable_files(self):
        cases = {
            "readable by others": (self.web(), 0o644),
            "desktop client": ({"installed": self.web()["web"]}, 0o600),
            "missing redirect URI": (self.web(["http://localhost/other"]), 0o600),
            "not JSON": (None, 0o600),
        }
        for name, (content, mode) in cases.items():
            with self.subTest(name):
                if content is None:
                    self.path.write_text("not json")
                    self.path.chmod(mode)
                else:
                    self.write(content, mode)
                with self.assertRaises(OAuthError) as raised:
                    load_oauth_client(self.path, DEFAULT_REDIRECT_URI)
                self.assertNotIn("fake-client-secret", str(raised.exception))


class ScopeAndIdentityTests(unittest.TestCase):
    def test_requires_exactly_the_reader_scopes(self):
        exact = " ".join(READER_SCOPES)
        self.assertEqual(normalized_scopes(exact), " ".join(sorted(READER_SCOPES)))
        alias = exact.replace(CLASSROOM + "coursework.students.readonly",
                              CLASSROOM + "student-submissions.students.readonly")
        self.assertEqual(normalized_scopes(alias), " ".join(sorted(READER_SCOPES)))
        for granted in (exact.replace("openid", ""), exact + " " + CLASSROOM + "courses", ""):
            with self.subTest(granted=granted[-30:]):
                with self.assertRaises(OAuthError):
                    normalized_scopes(granted)

    def test_reads_the_subject_only_from_a_valid_google_identity(self):
        now = datetime.now(UTC)
        self.assertEqual(id_token_subject(id_token(), CLIENT.client_id, now), "fake-subject")
        invalid = {
            "wrong audience": id_token(aud="other-client"),
            "wrong issuer": id_token(iss="https://example.invalid"),
            "expired": id_token(exp=int(time.time()) - 1),
            "empty subject": id_token(sub=""),
            "malformed": "not-a-token",
            "missing": None,
        }
        for name, token in invalid.items():
            with self.subTest(name):
                with self.assertRaises(OAuthError):
                    id_token_subject(token, CLIENT.client_id, now)

    def test_authorization_url_requests_offline_read_only_access_with_pkce(self):
        verifier, challenge = new_pkce_pair()
        expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        self.assertEqual(challenge, expected)
        self.assertGreaterEqual(len(verifier), 43)
        query = {key: values[0] for key, values in parse_qs(urlsplit(authorization_url(CLIENT, "s", challenge)).query).items()}
        self.assertEqual(set(query["scope"].split()), READER_SCOPES)
        self.assertEqual(
            (query["access_type"], query["prompt"], query["code_challenge_method"], query["include_granted_scopes"]),
            ("offline", "consent", "S256", "false"),
        )
        self.assertEqual(query["code_challenge"], challenge)
        self.assertNotIn(verifier, authorization_url(CLIENT, "s", challenge))


class TokenEndpointTests(unittest.TestCase):
    def test_code_exchange_sends_the_verifier_and_parses_the_grant(self):
        seen = []

        def handle(request):
            seen.append(dict(parse_qsl(request.content.decode())))
            return httpx.Response(200, json={
                "access_token": "fake-access", "refresh_token": "fake-refresh",
                "scope": "openid", "id_token": "fake-id-token",
            })

        grant = exchange_code(CLIENT, "fake-code", Secret("fake-verifier"), httpx.MockTransport(handle))
        self.assertEqual(seen[0]["code_verifier"], "fake-verifier")
        self.assertEqual(seen[0]["grant_type"], "authorization_code")
        self.assertEqual((grant.access_token.value, grant.refresh_token.value), ("fake-access", "fake-refresh"))
        self.assertNotIn("fake-refresh", repr(grant))
        self.assertNotIn("fake-id-token", repr(grant))

    def test_token_errors_are_reported_without_details(self):
        cases = [
            (httpx.Response(400, json={"error": "invalid_grant", "error_description": "private"}), InvalidGrant),
            (httpx.Response(500, text="private"), OAuthError),
            (httpx.Response(200, json={"refresh_token": "fake"}), OAuthError),
        ]
        for response, error in cases:
            with self.subTest(status=response.status_code):
                with self.assertRaises(error) as raised:
                    exchange_code(CLIENT, "c", Secret("v"), httpx.MockTransport(lambda _r, r=response: r))
                self.assertNotIn("private", str(raised.exception))

        def unreachable(_request):
            raise httpx.ConnectError("private")

        with self.assertRaises(OAuthError) as raised:
            exchange_code(CLIENT, "c", Secret("v"), httpx.MockTransport(unreachable))
        self.assertEqual(raised.exception.status_code, 502)

    def test_revoke_sends_the_token_in_the_body(self):
        seen = []

        def handle(request):
            seen.append((str(request.url), request.content.decode()))
            return httpx.Response(200)

        self.assertTrue(revoke(Secret("fake-refresh"), httpx.MockTransport(handle)))
        url, body = seen[0]
        self.assertNotIn("fake-refresh", url)
        self.assertIn("token=fake-refresh", body)
