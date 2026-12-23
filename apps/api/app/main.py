"""FastAPI entry point for the single-course Classroom probe."""

import os
from dataclasses import dataclass
from secrets import compare_digest
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .classroom import ClassroomPost, ClassroomReadError, ClassroomReader


@dataclass(frozen=True)
class ClassroomPosts:
    course_id: str
    posts: list[ClassroomPost]


def create_app(
    reader: ClassroomReader | None = None, *, probe_key: str | None = None
) -> FastAPI:
    app = FastAPI(title="Al Safwa School Assistant")
    bearer = HTTPBearer(auto_error=False)

    if reader is not None and probe_key:

        @app.get("/internal/classroom/posts", include_in_schema=False)
        def classroom_posts(
            response: Response,
            access: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        ) -> ClassroomPosts:
            if access is None or not compare_digest(
                access.credentials.encode("utf-8"), probe_key.encode("utf-8")
            ):
                raise HTTPException(
                    status_code=401,
                    detail="Probe authorization required.",
                    headers={"WWW-Authenticate": "Bearer"},
                )
            try:
                posts = reader.read_posts()
            except ClassroomReadError as error:
                raise HTTPException(status_code=502, detail=str(error)) from None

            response.headers["Cache-Control"] = "no-store"
            return ClassroomPosts(course_id=reader.course_id, posts=posts)

    return app


def app_from_environment() -> FastAPI:
    course_id = os.getenv("CLASSROOM_COURSE_ID")
    access_token = os.getenv("CLASSROOM_ACCESS_TOKEN")
    probe_key = os.getenv("CLASSROOM_PROBE_KEY")
    if not (course_id and access_token and probe_key):
        return create_app()
    return create_app(ClassroomReader(course_id, access_token), probe_key=probe_key)


app = app_from_environment()
