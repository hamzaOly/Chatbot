"""Opt-in local app that serves the built web client with real sign-in and families, and synthetic posts."""

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .auth import Auth, auth_from_environment
from .families import Families, families_for
from .homework import HomeworkAnswers, HomeworkAssignment, HomeworkReadError
from .homework_demo import fractions_source, read_demo_assignments
from .main import create_app


CLIENT_BUILD = Path(__file__).resolve().parents[2] / "client" / "dist"
# Imported sections take turns between the three synthetic sections, by section ID.
DEMO_SECTIONS = ("cedar", "olive", "palm")


DEMO_LESSONS = {
    "cedar": ("Mathematics: Equivalent fractions", "/sources/lesson-fractions"),
    "olive": ("Science: Parts of a plant", "/sources/lesson-plants"),
}


def read_demo_lessons(section_id: str, start: datetime, end: datetime) -> list[HomeworkAssignment]:
    if section_id not in DEMO_LESSONS:
        raise HomeworkReadError("Synthetic section read failed.")
    title, link = DEMO_LESSONS[section_id]
    return [HomeworkAssignment(section_id, title, link, start)]


DemoReader = Callable[[str, datetime, datetime], list[HomeworkAssignment]]


def for_imported_sections(read: DemoReader) -> DemoReader:
    """Answer for a real section ID with the posts of a synthetic section."""
    def read_section(section_id: str, start: datetime, end: datetime) -> list[HomeworkAssignment]:
        demo = DEMO_SECTIONS[(int(section_id) - 1) % len(DEMO_SECTIONS)]
        return [replace(item, section_id=section_id) for item in read(demo, start, end)]

    return read_section


def create_client_demo(auth: Auth, families: Families, build: Path = CLIENT_BUILD) -> FastAPI:
    if not (build / "index.html").is_file():
        raise RuntimeError("The web client is not built. Run npm run build in apps/client first.")
    app = create_app(
        homework=HomeworkAnswers({}, for_imported_sections(read_demo_assignments)),
        lessons=HomeworkAnswers({}, for_imported_sections(read_demo_lessons), topic="lessons"),
        auth=auth, families=families,
    )

    @app.middleware("http")
    async def use_localhost(request: Request, call_next):
        # Google accepts only localhost. Browsers keep the invitation after # when redirected.
        if request.method == "GET" and request.url.path == "/" and request.url.hostname == "127.0.0.1":
            return RedirectResponse(str(request.url.replace(hostname="localhost")))
        return await call_next(request)

    @app.get("/client-config")
    def client_config(response: Response) -> dict[str, str]:
        # The client ID is public. Serving it keeps it out of the repository and the build.
        response.headers["Cache-Control"] = "no-store"
        return {"google_client_id": auth.client_id}

    app.get("/sources/fractions", response_class=PlainTextResponse, include_in_schema=False)(
        fractions_source
    )

    @app.get("/sources/lesson-{name}", response_class=PlainTextResponse, include_in_schema=False)
    def lesson_source(name: str) -> str:
        for title, link in DEMO_LESSONS.values():
            if link == f"/sources/lesson-{name}":
                return f"{title}\n\nSynthetic lesson for the local client demo.\n"
        raise HTTPException(status_code=404, detail="Source not found.")

    # Mounted last, so API routes take precedence over files.
    app.mount("/", StaticFiles(directory=build, html=True), name="client")
    return app


def app_from_environment() -> FastAPI:
    auth = auth_from_environment()
    if auth is None:
        raise RuntimeError("Set SIGNIN_CLIENT_ID to run the web client demo.")
    return create_client_demo(auth, families_for(auth))
