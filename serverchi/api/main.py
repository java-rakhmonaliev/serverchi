"""serverchi control plane — FastAPI application."""

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request

from serverchi import __version__
from serverchi.api.routes import router
from serverchi.config import settings
from serverchi.db import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    settings.work_dir.mkdir(parents=True, exist_ok=True)
    yield


async def require_token(request: Request) -> None:
    if settings.api_token is None:
        return
    auth = request.headers.get("authorization", "")
    if auth != f"Bearer {settings.api_token}":
        raise HTTPException(status_code=401, detail="Invalid or missing API token.")


app = FastAPI(
    title="serverchi",
    description="The one who handles your servers.",
    version=__version__,
    lifespan=lifespan,
)
app.include_router(router, prefix="/api", dependencies=[Depends(require_token)])


@app.get("/healthz")
async def healthz():
    return {"ok": True, "version": __version__}


def main() -> None:
    import uvicorn

    uvicorn.run(app, host=settings.api_host, port=settings.api_port)


if __name__ == "__main__":
    main()
