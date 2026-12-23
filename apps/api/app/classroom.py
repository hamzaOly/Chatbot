"""Read published Google Classroom posts for one configured course."""

import re
from dataclasses import dataclass
from typing import Literal

import httpx


PostKind = Literal["announcement", "coursework", "material"]


class ClassroomReadError(Exception):
    """Classroom did not return a complete set of posts."""


@dataclass(frozen=True)
class ClassroomPost:
    course_id: str
    post_id: str
    kind: PostKind
    title: str | None
    text: str | None
    created_at: str | None
    scheduled_at: str | None
    updated_at: str | None
    link: str | None


@dataclass(frozen=True)
class Collection:
    kind: PostKind
    path: str
    result_key: str
    state_parameter: str
    text_key: str


COLLECTIONS = (
    Collection("announcement", "announcements", "announcements", "announcementStates", "text"),
    Collection("coursework", "courseWork", "courseWork", "courseWorkStates", "description"),
    Collection(
        "material",
        "courseWorkMaterials",
        "courseWorkMaterial",
        "courseWorkMaterialStates",
        "description",
    ),
)


def optional_string(payload: dict, key: str) -> str | None:
    value = payload.get(key)
    return value if isinstance(value, str) and value.strip() else None


class ClassroomReader:
    def __init__(
        self,
        course_id: str,
        access_token: str,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", course_id):
            raise ValueError("Expected a Classroom course ID.")
        if not access_token or any(char.isspace() for char in access_token):
            raise ValueError("Expected a Google OAuth access token.")
        self.course_id = course_id
        self._access_token = access_token
        self._transport = transport

    def read_posts(self) -> list[ClassroomPost]:
        with httpx.Client(
            base_url="https://classroom.googleapis.com/v1/",
            headers={"Authorization": f"Bearer {self._access_token}"},
            transport=self._transport,
            timeout=10.0,
        ) as client:
            posts = []
            for collection in COLLECTIONS:
                posts.extend(self._read_collection(client, collection))
        return posts

    def _read_collection(
        self, client: httpx.Client, collection: Collection
    ) -> list[ClassroomPost]:
        posts: dict[str, ClassroomPost] = {}
        params = {collection.state_parameter: "PUBLISHED"}
        seen_tokens: set[str] = set()
        path = f"courses/{self.course_id}/{collection.path}"

        while True:
            try:
                response = client.get(path, params=params)
                response.raise_for_status()
                payload = response.json()
            except (httpx.HTTPError, ValueError):
                raise ClassroomReadError("Could not read Google Classroom posts.") from None

            if not isinstance(payload, dict):
                raise ClassroomReadError("Google Classroom returned an unexpected response.")
            items = payload.get(collection.result_key, [])
            if not isinstance(items, list):
                raise ClassroomReadError("Google Classroom returned an invalid post list.")

            for item in items:
                if not isinstance(item, dict):
                    raise ClassroomReadError("Google Classroom returned an invalid post.")
                if item.get("state") != "PUBLISHED":
                    continue
                post_id = optional_string(item, "id")
                if not post_id or item.get("courseId", self.course_id) != self.course_id:
                    raise ClassroomReadError("Could not verify the post ID or course.")
                posts[post_id] = ClassroomPost(
                    course_id=self.course_id,
                    post_id=post_id,
                    kind=collection.kind,
                    title=optional_string(item, "title"),
                    text=optional_string(item, collection.text_key),
                    created_at=optional_string(item, "creationTime"),
                    scheduled_at=optional_string(item, "scheduledTime"),
                    updated_at=optional_string(item, "updateTime"),
                    link=optional_string(item, "alternateLink"),
                )

            next_token = payload.get("nextPageToken")
            if next_token is None or next_token == "":
                return list(posts.values())
            if not isinstance(next_token, str) or next_token in seen_tokens:
                raise ClassroomReadError("Could not complete Google Classroom pagination.")
            seen_tokens.add(next_token)
            params["pageToken"] = next_token
