import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.config import get_settings
from app.db import Base, engine
from app.routers import me, org, requests

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("docflow")


@asynccontextmanager
async def lifespan(_: FastAPI):
    if engine.url.get_backend_name() == "sqlite":
        Base.metadata.create_all(engine)  # production Postgres is migrated by Alembic
    yield


app = FastAPI(title="DocFlow API", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins.split(","),
                   allow_methods=["*"], allow_headers=["*"], allow_credentials=True)


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.exception("unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse({"detail": "Internal server error"}, status_code=500)


@app.get("/health", tags=["ops"])
def health():
    s = get_settings()
    try:
        with engine.connect() as c:
            c.execute(text("select 1"))
        db_ok = True
    except Exception:  # noqa: BLE001
        db_ok = False
    return JSONResponse({"status": "ok" if db_ok else "degraded", "db": db_ok, "env": s.env,
                         "agent_model": s.agent_model, "extraction_model": s.extraction_model,
                         "prompt_versions": [s.extraction_prompt_version, s.agent_prompt_version]},
                        status_code=200 if db_ok else 503)


app.include_router(me.router)
app.include_router(org.router)
app.include_router(requests.router)
