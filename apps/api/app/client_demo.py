"""Opt-in local app that serves the built web client with real sign-in, families, and stored posts."""

from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from .auth import Auth, auth_from_environment
from .families import Families, families_for
from .main import create_app


CLIENT_BUILD = Path(__file__).resolve().parents[2] / "client" / "dist"


class ClientFiles(StaticFiles):
    """The built client. Every build gives the other files new names, so only the page can be out of date."""

    def file_response(self, full_path, stat_result, scope, status_code=200) -> Response:
        response = super().file_response(full_path, stat_result, scope, status_code)
        if Path(full_path).name == "index.html":
            # A stored copy may name files that no longer exist, so the browser asks before it uses one.
            response.headers["Cache-Control"] = "no-cache"
        return response


def create_client_demo(auth: Auth, families: Families, build: Path = CLIENT_BUILD) -> FastAPI:
    if not (build / "index.html").is_file():
        raise RuntimeError("The web client is not built. Run npm run build in apps/client first.")
    app = create_app(auth=auth, families=families)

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

    # Mounted last, so API routes take precedence over files.
    app.mount("/", ClientFiles(directory=build, html=True), name="client")
    return app


def app_from_environment() -> FastAPI:
    auth = auth_from_environment()
    if auth is None:
        raise RuntimeError("Set SIGNIN_CLIENT_ID to run the web client demo.")
    return create_client_demo(auth, families_for(auth))
