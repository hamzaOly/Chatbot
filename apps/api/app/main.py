"""FastAPI entry point for the Classroom probe, reader account linking, and homework answers."""

import os
from dataclasses import dataclass
from secrets import compare_digest
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .classroom import ClassroomPost, ClassroomReadError, ClassroomReader
from .homework import HomeworkAnswer, HomeworkAnswers
from .reader_accounts import ReaderLinking, reader_account_router, reader_linking_from_environment


@dataclass(frozen=True)
class ClassroomPosts:
    course_id: str
    posts: list[ClassroomPost]


def create_app(
    reader: ClassroomReader | None = None,
    *,
    probe_key: str | None = None,
    homework: HomeworkAnswers | None = None,
    reader_linking: ReaderLinking | None = None,
) -> FastAPI:
    app = FastAPI(title="Al Safwa School Assistant")
    bearer = HTTPBearer(auto_error=False)

    if reader_linking is not None:
        app.include_router(reader_account_router(reader_linking))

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

    if homework is not None:

        @app.get("/children/{child_id}/homework")
        def child_homework(
            child_id: str,
            response: Response,
            access: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
        ) -> HomeworkAnswer:
            children = homework.parent_grants.get(access.credentials) if access else None
            if children is None:
                raise HTTPException(
                    status_code=401,
                    detail="Homework authorization required.",
                    headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"},
                )
            section_id = children.get(child_id)
            if section_id is None:
                raise HTTPException(
                    status_code=404,
                    detail="Child not found.",
                    headers={"Cache-Control": "no-store"},
                )

            response.headers["Cache-Control"] = "no-store"
            return homework.answer_for(section_id)

    return app


def app_from_environment() -> FastAPI:
    course_id = os.getenv("CLASSROOM_COURSE_ID")
    access_token = os.getenv("CLASSROOM_ACCESS_TOKEN")
    probe_key = os.getenv("CLASSROOM_PROBE_KEY")
    reader = None
    if course_id and access_token and probe_key:
        reader = ClassroomReader(course_id, access_token)
    return create_app(reader, probe_key=probe_key, reader_linking=reader_linking_from_environment())


app = app_from_environment()
