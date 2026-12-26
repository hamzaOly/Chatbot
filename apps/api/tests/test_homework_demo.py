import unittest

from fastapi.testclient import TestClient

from app.homework_demo import app
from app.main import create_app


class HomeworkDemoTests(unittest.TestCase):
    def test_demo_choices_and_local_source(self):
        with TestClient(app) as client:
            self.assertEqual(client.get("/").status_code, 200)
            for child, status in [("maya", "found"), ("omar", "empty"), ("lina", "unverified")]:
                with self.subTest(child=child):
                    response = client.get(
                        f"/children/{child}/homework",
                        headers={"Authorization": "Bearer demo-parent"},
                    )
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.json()["status"], status)
                    if status == "found":
                        item, = response.json()["assignments"]
                        self.assertTrue(item["source_link"].startswith("/sources/"))
                        self.assertIn(item["title"], client.get(item["source_link"]).text)

    def test_default_app_excludes_demo(self):
        with TestClient(create_app()) as client:
            for path in ("/", "/sources/fractions", "/children/maya/homework"):
                self.assertEqual(client.get(path).status_code, 404)
