import unittest

import httpx
from fastapi.testclient import TestClient

from app.classroom import ClassroomReader
from app.main import create_app


PATH = "/internal/classroom/posts"
PROBE_HEADERS = {"Authorization": "Bearer fake-probe-key"}
COURSE_PATH = "/v1/courses/1234/"


def test_app(handler):
    reader = ClassroomReader("1234", "fake-google-token", transport=httpx.MockTransport(handler))
    return create_app(reader, probe_key="fake-probe-key")


class ClassroomProbeTests(unittest.TestCase):
    def test_reads_three_collections_and_follows_pages(self):
        calls = []

        def handle(request):
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.url.host, "classroom.googleapis.com")
            self.assertEqual(request.headers["Authorization"], "Bearer fake-google-token")
            collection = request.url.path.removeprefix(COURSE_PATH)
            calls.append(collection)
            query = request.url.params
            if collection == "announcements":
                self.assertEqual(query["announcementStates"], "PUBLISHED")
                if query.get("pageToken") == "second":
                    return httpx.Response(
                        200, json={"announcements": [{"id": "a2", "state": "PUBLISHED"}]}
                    )
                return httpx.Response(
                    200,
                    json={
                        "announcements": [
                            {
                                "id": "a1",
                                "state": "PUBLISHED",
                                "courseId": "1234",
                                "text": "We learned how to add fractions today.",
                                "creationTime": "2026-12-21T13:00:00Z",
                                "scheduledTime": "2026-12-21T16:00:00Z",
                                "alternateLink": "https://classroom.google.com/example/a1",
                                "creatorUserId": "fake-creator",
                            },
                            {"id": "draft", "state": "DRAFT", "text": "Do not include"},
                        ],
                        "nextPageToken": "second",
                    },
                )
            if collection == "courseWork":
                self.assertEqual(query["courseWorkStates"], "PUBLISHED")
                return httpx.Response(
                    200,
                    json={"courseWork": [{"id": "w1", "state": "PUBLISHED", "title": "Complete the exercises"}]},
                )
            self.assertEqual(collection, "courseWorkMaterials")
            self.assertEqual(query["courseWorkMaterialStates"], "PUBLISHED")
            return httpx.Response(
                200,
                json={
                    "courseWorkMaterial": [
                        {
                            "id": "m1",
                            "state": "PUBLISHED",
                            "title": "Fractions recap",
                            "description": "Extra examples",
                        }
                    ]
                },
            )

        with TestClient(test_app(handle)) as client:
            response = client.get(PATH, headers=PROBE_HEADERS)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(calls, ["announcements", "announcements", "courseWork", "courseWorkMaterials"])
        payload = response.json()
        self.assertEqual(payload["course_id"], "1234")
        posts = payload["posts"]
        self.assertEqual([post["post_id"] for post in posts], ["a1", "a2", "w1", "m1"])
        self.assertEqual([post["kind"] for post in posts], ["announcement", "announcement", "coursework", "material"])
        self.assertEqual(posts[0]["text"], "We learned how to add fractions today.")
        self.assertIsNone(posts[0]["title"])
        self.assertEqual(posts[0]["created_at"], "2026-12-21T13:00:00Z")
        self.assertEqual(posts[0]["scheduled_at"], "2026-12-21T16:00:00Z")
        self.assertNotIn("published_at", posts[0])
        self.assertNotIn("creatorUserId", posts[0])
        self.assertIsNone(posts[1]["link"])
        self.assertIsNone(posts[2]["text"])
        self.assertEqual(posts[3]["text"], "Extra examples")

    def test_probe_requires_key_before_reading(self):
        def handle(_request):
            self.fail("Unauthorized requests must not reach Google.")

        with TestClient(test_app(handle)) as client:
            self.assertEqual(client.get(PATH).status_code, 401)
            self.assertEqual(
                client.get(PATH, headers={"Authorization": "Bearer wrong-key"}).status_code, 401
            )

    def test_probe_is_disabled_without_configuration(self):
        with TestClient(create_app()) as client:
            self.assertEqual(client.get(PATH, headers=PROBE_HEADERS).status_code, 404)

    def test_empty_workspace_returns_no_posts(self):
        with TestClient(test_app(lambda _request: httpx.Response(200, json={}))) as client:
            response = client.get(PATH, headers=PROBE_HEADERS)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"course_id": "1234", "posts": []})

    def test_upstream_failure_is_not_a_successful_partial_read(self):
        def handle(request):
            if request.url.path.endswith("/announcements"):
                return httpx.Response(
                    200, json={"announcements": [{"id": "a1", "state": "PUBLISHED"}]}
                )
            return httpx.Response(403, json={"error": "fake upstream error body"})

        with TestClient(test_app(handle)) as client:
            response = client.get(PATH, headers=PROBE_HEADERS)
        self.assertEqual(response.status_code, 502)
        self.assertNotIn("fake upstream error body", response.text)
        self.assertNotIn("posts", response.json())

    def test_repeated_page_token_fails(self):
        def handle(_request):
            return httpx.Response(200, json={"nextPageToken": "same"})

        with TestClient(test_app(handle)) as client:
            self.assertEqual(client.get(PATH, headers=PROBE_HEADERS).status_code, 502)

    def test_post_from_other_course_is_rejected(self):
        def handle(_request):
            return httpx.Response(
                200,
                json={"announcements": [{"id": "a1", "state": "PUBLISHED", "courseId": "4321"}]},
            )

        with TestClient(test_app(handle)) as client:
            self.assertEqual(client.get(PATH, headers=PROBE_HEADERS).status_code, 502)
