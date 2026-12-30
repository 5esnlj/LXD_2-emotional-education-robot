import yaml
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from app.api import router
from app.config import ROOT, Settings
from app.errors import Problem
from app.services.session import Sessions


def create_app(settings: Settings | None = None) -> FastAPI:
    sessions = Sessions(settings or Settings())
    app = FastAPI(
        lifespan=sessions.lifespan,
        title="LXD2 인형 대화 API",
        version="0.2.0",
        redirect_slashes=False,
    )
    app.state.sessions = sessions
    app.include_router(router)
    # Use the handoff schema (including all documented errors) on any local port.
    spec = yaml.safe_load((ROOT / "contracts/openapi.yaml").read_text(encoding="utf-8"))
    spec["servers"] = [{"url": "/api/v1"}]
    app.openapi = lambda: spec

    @app.get("/", include_in_schema=False)
    async def demo():
        return FileResponse(ROOT / "demo/index.html")

    app.mount("/demo", StaticFiles(directory=ROOT / "demo"), name="demo")

    @app.middleware("http")
    async def prevent_cache(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.exception_handler(Problem)
    async def problem(request: Request, exc: Problem):
        return JSONResponse(
            {"code": exc.code, "message": exc.message}, status_code=exc.status
        )

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc):
        return await problem(request, Problem("INVALID_BODY"))

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        if exc.status_code == 400:
            return await invalid(request, exc)
        return JSONResponse(
            {"code": "INVALID_BODY", "message": "요청 주소와 방법을 확인해 줘."},
            status_code=exc.status_code,
            headers=exc.headers,
        )

    return app


app = create_app()
