"""Opt-in local app that serves the built web client with real sign-in and synthetic homework and lessons."""

from collections.abc import Iterator, Mapping
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import PlainTextResponse
from fastapi.staticfiles import StaticFiles

from .auth import Auth, auth_from_environment
from .families import Families, families_for
from .homework import HomeworkAnswers, HomeworkAssignment, HomeworkReadError
from .homework_demo import fractions_source, read_demo_assignments
from .main import create_app


CLIENT_BUILD = Path(__file__).resolve().parents[2] / "client" / "dist"
DEMO_CHILDREN = {"maya": "cedar", "omar": "olive", "lina": "palm"}
DEMO_NAMES = {"maya": "Maya", "omar": "Omar", "lina": "Lina"}


DEMO_LESSONS = {
    "cedar": ("Mathematics: Equivalent fractions", "/sources/lesson-fractions"),
    "olive": ("Science: Parts of a plant", "/sources/lesson-plants"),
}


def read_demo_lessons(section_id: str, start: datetime, end: datetime) -> list[HomeworkAssignment]:
    if section_id not in DEMO_LESSONS:
        raise HomeworkReadError("Synthetic section read failed.")
    title, link = DEMO_LESSONS[section_id]
    return [HomeworkAssignment(section_id, title, link, start)]


class EveryUserGetsDemoChildren(Mapping[str, Mapping[str, str]]):
    """Grants the three synthetic children to any signed-in user. For this local demo only."""

    def __getitem__(self, user_id: str) -> Mapping[str, str]:
        return DEMO_CHILDREN

    def __iter__(self) -> Iterator[str]:
        return iter(())

    def __len__(self) -> int:
        return 0


def create_client_demo(
    auth: Auth, build: Path = CLIENT_BUILD, families: Families | None = None,
) -> FastAPI:
    if not (build / "index.html").is_file():
        raise RuntimeError("The web client is not built. Run npm run build in apps/client first.")
    grants = EveryUserGetsDemoChildren()
    app = create_app(
        homework=HomeworkAnswers(grants, read_demo_assignments),
        lessons=HomeworkAnswers(grants, read_demo_lessons, topic="lessons"),
        auth=auth, child_names=DEMO_NAMES, families=families,
    )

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
    return create_client_demo(auth, families=families_for(auth))
