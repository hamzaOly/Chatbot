"""Try the post sync with invented classes from a JSON file, without contacting Google.

The file stands in for Google Classroom and uses Google's names. The normal sync code reads it
through simulated replies and stores the posts in the local database.

{"courses": [{
    "name": "Mathematics 5 B", "alternateLink": "https://classroom.google.com/c/FAKE501",
    "announcements": [{"text": "The mathematics exam is on Sunday."}],
    "courseWork": [{"title": "Exercises 1 to 4"}],
    "courseWorkMaterial": [{"title": "Fractions worksheet"}]
}]}

A post without creationTime counts as published now, or just before 18:00 when the day's summary
is already closed, so it appears in the answers that are shown at that moment. On another day the
same file counts as published again.
"""

import argparse
import hashlib
import json
import re
from collections.abc import Callable, Sequence
from datetime import datetime, timedelta
from pathlib import Path
from sys import stdout
from typing import Any, TextIO

import httpx

from .crypto import Secret, SecretKeyError, load_cipher
from .db import make_engine, make_session_factory
from .homework import AMMAN, school_now, summary_window
from .sync import Post, PostSync, SyncError, run_sync
from .sync_measure import POST_TYPES, parse_time


COURSE_NAMES = {"name", "alternateLink", *(post_type.result_key for post_type in POST_TYPES)}
POST_NAMES = {"id", "state", "assigneeMode", "alternateLink", "creationTime", "updateTime"}


def demo_time(now: datetime) -> datetime:
    """A moment that belongs to the summary shown now, whether or not the days around it are holidays."""
    _, _, end = summary_window(now, frozenset())
    return min(now, end - timedelta(minutes=1))


def load_courses(path: Path, now: datetime) -> list[dict[str, Any]]:
    """The invented courses in Google's format, with the IDs and times the file leaves out."""
    try:
        courses = json.loads(path.read_text(encoding="utf-8-sig"))["courses"]
    except (OSError, UnicodeDecodeError):
        raise SyncError("The file could not be read.") from None
    except json.JSONDecodeError as error:
        raise SyncError(f"The file is not valid JSON. Look near line {error.lineno}.") from None
    except (KeyError, TypeError):
        raise SyncError('The file must be an object with a "courses" list.') from None
    if not isinstance(courses, list) or not all(isinstance(course, dict) for course in courses):
        raise SyncError('"courses" must be a list of objects.')

    def check_names(item: dict[str, Any], allowed: set[str], number: int) -> None:
        if unknown := sorted(item.keys() - allowed):
            raise SyncError(f"Course {number} has an unknown name: {', '.join(unknown)}.")

    day, _, _ = summary_window(now, frozenset())
    published = demo_time(now).isoformat()
    loaded = []
    for number, course in enumerate(courses, start=1):
        check_names(course, COURSE_NAMES, number)
        course_id, link = f"demo-{number}", course.get("alternateLink")
        if not isinstance(link, str):
            raise SyncError(f"Course {number} has no alternateLink.")
        result = {"id": course_id, "courseState": "ACTIVE", "name": course.get("name", ""), "alternateLink": link}
        for post_type in POST_TYPES:
            posts = course.get(post_type.result_key, [])
            body = "text" if post_type.kind == "announcement" else "title"
            if not isinstance(posts, list) or not all(
                isinstance(post, dict) and isinstance(post.get(body), str) for post in posts
            ):
                raise SyncError(f'Every post in {post_type.result_key} of course {number} needs a "{body}".')
            result[post_type.result_key] = []
            for post in posts:
                check_names(post, POST_NAMES | {body}, number)
                # The same text keeps its ID for one summary day, so a second run recognizes the post.
                post_id = hashlib.sha256(f"{day} {link} {post_type.kind} {post[body]}".encode()).hexdigest()[:16]
                post = {
                    "id": post_id, "courseId": course_id, "state": "PUBLISHED", "creationTime": published,
                    "alternateLink": f"{link}/p/{post_id}", **post,
                }
                if parse_time(post["creationTime"]) is None:
                    raise SyncError(f"A creationTime of course {number} is not like 2027-02-01T09:00:00+03:00.")
                result[post_type.result_key].append(post)
        loaded.append(result)
    return loaded


def simulated_classroom(courses: list[dict[str, Any]]) -> httpx.MockTransport:
    """Answers the sync's requests from the file. Nothing is sent over the network."""
    by_id = {course["id"]: course for course in courses}

    def reply(request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/v1/").split("/")
        if path == ["courses"]:
            key = "courses"
            items = [] if request.url.params.get("teacherId") else courses
        else:
            post_type = next(item for item in POST_TYPES if item.path == path[2])
            key = post_type.result_key
            states = request.url.params.get_list(post_type.state_parameter)
            items = [post for post in by_id[path[1]][key] if post["state"] in states]
        # Like Google, return only the requested fields.
        fields = set(re.search(r"\((.*)\)", request.url.params["fields"])[1].split(","))
        return httpx.Response(200, json={
            key: [{name: value for name, value in item.items() if name in fields} for item in items]})

    return httpx.MockTransport(reply)


class SimulatedSync(PostSync):
    """The file says when each post was published, so nothing has to be worked out."""

    def publication_time(self, post: Post, previous_read: datetime | None, now: datetime) -> datetime:
        return post.created_at


def main(
    argv: Sequence[str] | None = None, output: TextIO = stdout, now: Callable[[], datetime] = school_now,
) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("file", type=Path, help="JSON file with invented classes, outside the repository.")
    path = parser.parse_args(argv).file.expanduser()
    try:
        transport = simulated_classroom(load_courses(path, now().astimezone(AMMAN)))
        sessions = make_session_factory(make_engine())
        sync = SimulatedSync(lambda number: Secret("simulated"), sessions, load_cipher(), transport, now=now)
        return run_sync(sync, [1], output)
    except (SyncError, SecretKeyError) as error:
        print(str(error), file=output)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
