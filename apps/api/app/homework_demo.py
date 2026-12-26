"""Opt-in local FastAPI app with three synthetic homework scenarios."""

from datetime import datetime
from pathlib import Path

from fastapi.responses import FileResponse, PlainTextResponse

from .homework import HomeworkAnswers, HomeworkAssignment, HomeworkReadError
from .main import create_app


def read_demo_assignments(section_id: str, start: datetime, end: datetime) -> list[HomeworkAssignment]:
    if section_id == "cedar":
        return [
            HomeworkAssignment("cedar", "Equivalent fractions", "/sources/fractions", start)
        ]
    if section_id == "olive":
        return []
    raise HomeworkReadError("Synthetic section read failed.")


app = create_app(homework=HomeworkAnswers(
    parent_grants={"demo-parent": {"maya": "cedar", "omar": "olive", "lina": "palm"}},
    read_assignments=read_demo_assignments,
))


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(Path(__file__).with_name("homework_demo.html"), media_type="text/html")


@app.get("/sources/fractions", response_class=PlainTextResponse, include_in_schema=False)
def fractions_source():
    return (
        "Equivalent fractions\n\n"
        "Draw two ways to show one half. Label each drawing with an equivalent fraction.\n\n"
        "Synthetic assignment for the local homework demo.\n"
    )
