"""FastAPI entry point for sign-in, families, messages, reader accounts, and lesson and homework answers."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from secrets import compare_digest
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .admin import admin_router
from .auth import NO_STORE, Auth, SignedInUser, auth_from_environment, auth_router
from .classes import Classes, classes_router
from .classroom import ClassroomPost, ClassroomReadError, ClassroomReader
from .families import Families, FamilyGrants, families_for, family_router
from .homework import HomeworkAnswer, HomeworkAnswers
from .messages import Messages, messages_router
from .posts import StoredPosts
from .reader_accounts import ReaderLinking, reader_account_router, reader_linking_from_environment


@dataclass(frozen=True)
class ClassroomPosts:
    course_id: str
    posts: list[ClassroomPost]


@dataclass(frozen=True)
class Child:
    child_id: str
    name: str


def create_app(
    reader: ClassroomReader | None = None,
    *,
    probe_key: str | None = None,
    homework: HomeworkAnswers | None = None,
    reader_linking: ReaderLinking | None = None,
    auth: Auth | None = None,
    lessons: HomeworkAnswers | None = None,
    families: Families | None = None,
) -> FastAPI:
    app = FastAPI(title="Al Safwa School Assistant")
    bearer = HTTPBearer(auto_error=False)

    @app.exception_handler(RequestValidationError)
    def invalid_request(_: Request, error: RequestValidationError) -> JSONResponse:
        # The standard answer repeats what was sent. That may be a private message, or text that cannot be encoded.
        problems = [{key: item[key] for key in ("type", "loc", "msg")} for item in error.errors()]
        return JSONResponse({"detail": problems}, status_code=422, headers=NO_STORE)

    if auth is not None:
        app.include_router(auth_router(auth))
        if families is not None:
            app.include_router(family_router(families, auth))
            classes, messages = Classes(families), Messages(families)
            app.include_router(classes_router(classes, auth))
            app.include_router(messages_router(messages, auth))
            app.include_router(admin_router(families, classes, messages, auth))

    if reader_linking is not None:
        admin = auth.require_admin if auth is not None else None
        app.include_router(reader_account_router(reader_linking, admin))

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

    def answer_for_child(
        source: HomeworkAnswers | StoredPosts, children: Mapping[str, str], child_id: str, response: Response,
        whole_week: bool = False,
    ) -> HomeworkAnswer:
        section_id = children.get(child_id)
        if section_id is None:
            raise HTTPException(
                status_code=404,
                detail="Child not found.",
                headers={"Cache-Control": "no-store"},
            )
        response.headers["Cache-Control"] = "no-store"
        return source.answer_for(section_id, whole_week)

    if auth is not None and (homework is not None or families is not None):

        # With sign-in on, the parent comes from the session. Grants are read on every request.
        # Family records decide access whenever they are available. Synthetic grants are for tests.
        grants = FamilyGrants(families) if families is not None else homework.parent_grants

        @app.get("/children")
        def signed_in_children(
            response: Response,
            user: Annotated[SignedInUser, Depends(auth.current_user)],
        ) -> list[Child]:
            response.headers["Cache-Control"] = "no-store"
            if families is not None:
                return [Child(*item) for item in families.child_names(user.user_id).items()]
            return [Child(child_id, child_id) for child_id in grants.get(str(user.user_id), {})]

        def add_topic(path: str, source: HomeworkAnswers | StoredPosts) -> None:
            # Lessons and homework use the same grants, so access cannot differ between them.
            @app.get(f"/children/{{child_id}}/{path}")
            def signed_in_child_answer(
                child_id: str,
                response: Response,
                user: Annotated[SignedInUser, Depends(auth.current_user)],
                period: Literal["week"] | None = None,
            ) -> HomeworkAnswer:
                children = grants.get(str(user.user_id), {})
                return answer_for_child(source, children, child_id, response, period == "week")

        for path, source in (("homework", homework), ("lessons", lessons)):
            if source is None and families is not None:
                source = StoredPosts(families, path)
            if source is not None:
                add_topic(path, source)

    elif homework is not None:

        # Without sign-in, only the synthetic demo runs, with a bearer value per parent.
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
            return answer_for_child(homework, children, child_id, response)

    return app


def app_from_environment() -> FastAPI:
    course_id = os.getenv("CLASSROOM_COURSE_ID")
    access_token = os.getenv("CLASSROOM_ACCESS_TOKEN")
    probe_key = os.getenv("CLASSROOM_PROBE_KEY")
    reader = None
    if course_id and access_token and probe_key:
        reader = ClassroomReader(course_id, access_token)
    auth = auth_from_environment()
    return create_app(
        reader, probe_key=probe_key, reader_linking=reader_linking_from_environment(),
        auth=auth, families=families_for(auth),
    )


app = app_from_environment()
