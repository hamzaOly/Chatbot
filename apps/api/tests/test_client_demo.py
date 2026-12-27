import os
import tempfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.auth import Auth
from app.client_demo import app_from_environment, create_client_demo
from app.crypto import TokenCipher
from app.families import Families
from app.main import create_app
from app.names import NameIndex
from app.student_list import ListedStudent, StudentLists
from db_support import MigratedDatabaseCase


CHILDREN = ["Maya Sami Adam Fakename", "Omar Sami Adam Fakename", "Lina Sami Adam Fakename"]


class ClientDemoTests(MigratedDatabaseCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.build = Path(folder.name)
        (self.build / "index.html").write_text("<title>fake build</title>", encoding="utf-8")
        self.nonce = ""
        cipher, names = TokenCipher(Fernet.generate_key()), NameIndex(b"k" * 32)
        self.auth = Auth("fake-client-id", self.claims, cipher, self.sessions)
        self.families = Families(cipher, names, self.sessions)
        lists = StudentLists(cipher, names, self.sessions)
        lists.set_term("Fake term", date.today() - timedelta(days=30), date.today() + timedelta(days=90))
        students = [ListedStudent(str(grade), "A", name) for grade, name in enumerate(CHILDREN, 1)]
        lists.replace(students, lists.preview(students))
        self.client = self.enterContext(
            TestClient(create_client_demo(self.auth, self.families, self.build), base_url="https://testserver")
        )

    def claims(self, token):
        return {"aud": "fake-client-id", "iss": "https://accounts.google.com", "nonce": self.nonce,
                "sub": "fake-subject", "email": "parent@example.test", "email_verified": True,
                "name": "Fake Parent"}

    def sign_in(self):
        self.nonce = self.client.post("/auth/nonce").json()["nonce"]
        response = self.client.post(
            "/auth/google", json={"credential": "fake", "client": "web"},
            headers={"Origin": "http://localhost:8000"},
        )
        self.assertEqual(response.status_code, 200, response.text)

    def join(self):
        self.sign_in()
        token = self.families.create(3).token
        user_id = self.client.get("/me").json()["user_id"]
        for name in CHILDREN:
            self.assertEqual(self.families.submit_name(token, user_id, name).status, "member")
        return {child["name"].split()[0].lower(): child["child_id"] for child in self.client.get("/children").json()}

    def test_serves_the_build_and_public_configuration(self):
        self.assertIn("fake build", self.client.get("/").text)
        self.assertEqual(self.client.get("/client-config").json(), {"google_client_id": "fake-client-id"})

    def test_the_numeric_local_address_redirects_to_the_one_google_accepts(self):
        reply = self.client.get("http://127.0.0.1:8000/", follow_redirects=False)
        self.assertEqual((reply.status_code, reply.headers["location"]), (307, "http://localhost:8000/"))
        self.assertEqual(self.client.get("http://127.0.0.1:8000/client-config").status_code, 200)

    def test_lessons_need_sign_in_and_link_to_their_source(self):
        self.assertEqual(self.client.get("/children/1/lessons").status_code, 401)
        ids = self.join()
        for child, status in [("maya", "found"), ("omar", "found"), ("lina", "unverified")]:
            answer = self.client.get(f"/children/{ids[child]}/lessons").json()
            self.assertEqual(answer["status"], status)
            self.assertIn("essons", answer["message"])
            for item in answer["assignments"]:
                self.assertIn(item["title"], self.client.get(item["source_link"]).text)
        self.assertEqual(self.client.get("/children/unknown/lessons").status_code, 404)
        self.assertEqual(self.client.get("/sources/lesson-unknown").status_code, 404)

    def test_children_and_homework_need_sign_in_and_cover_three_outcomes(self):
        self.assertEqual(self.client.get("/children").status_code, 401)
        self.assertEqual(self.client.get("/children/1/homework").status_code, 401)
        self.sign_in()
        self.assertEqual(self.client.get("/children").json(), [])
        self.assertEqual(self.client.get("/children/1/homework").status_code, 404)

        self.join()
        children = self.client.get("/children").json()
        self.assertEqual([child["name"] for child in children], CHILDREN)
        for child, status in zip(children, ["found", "empty", "unverified"], strict=True):
            answer = self.client.get(f"/children/{child['child_id']}/homework").json()
            self.assertEqual(answer["status"], status)
            for item in answer["assignments"]:
                self.assertIn(item["title"], self.client.get(item["source_link"]).text)
        self.assertEqual(self.client.get("/children/unknown/homework").status_code, 404)


class ClientDemoSetupTests(TestCase):
    def test_refuses_to_start_without_a_build_or_sign_in(self):
        auth = Auth("fake-client-id", None, None, None)
        with tempfile.TemporaryDirectory() as folder, self.assertRaisesRegex(RuntimeError, "not built"):
            create_client_demo(auth, None, Path(folder))
        with patch.dict(os.environ, {"SIGNIN_CLIENT_ID": ""}), self.assertRaisesRegex(RuntimeError, "SIGNIN"):
            app_from_environment()

    def test_default_app_excludes_the_client(self):
        with TestClient(create_app()) as client:
            for path in ("/", "/client-config", "/children"):
                self.assertEqual(client.get(path).status_code, 404)
