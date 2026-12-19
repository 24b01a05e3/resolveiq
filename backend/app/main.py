"""ResolveIQ FastAPI application. Run: uvicorn app.main:app --reload (from backend/)."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routers.incidents import router as incidents_router
from app.api.routers.workflow import (
    agents_router, dashboard_router, memory_router, pm_router, rec_router, remediation_router,
)
from app.config import settings
from app.database import init_db, session_scope
from app.llm.providers import provider_status
from app.memory.service import DuplicateMemoryError, get_memory_service
from app.parsing.log_parser import ParseError
from app.services.incidents import ConflictError, NotFoundError

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    if settings.seed_on_startup:
        from app.seed.seeder import seed
        with session_scope() as db:
            seed(db, get_memory_service())
    from app.services.postmortem import backfill_failed_attempts
    with session_scope() as db:
        n = backfill_failed_attempts(db, get_memory_service())
        if n:
            logging.getLogger(__name__).info("learned %d failed fix attempt(s) from earlier post-mortems", n)
    yield


app = FastAPI(
    title="ResolveIQ API",
    description="Evidence-grounded multi-agent incident response. All remediation is SIMULATED. "
                "MVP: no authentication is implemented - do not expose publicly.",
    version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])

for r in (incidents_router, rec_router, remediation_router, pm_router, memory_router, agents_router, dashboard_router):
    app.include_router(r)


@app.exception_handler(NotFoundError)
async def _nf(_: Request, exc: NotFoundError):
    return JSONResponse(status_code=404, content={"detail": str(exc)})


@app.exception_handler(ConflictError)
async def _conflict(_: Request, exc: ConflictError):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.exception_handler(DuplicateMemoryError)
async def _dup(_: Request, exc: DuplicateMemoryError):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.exception_handler(ParseError)
async def _parse(_: Request, exc: ParseError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.get("/api/health", tags=["system"])
def health():
    with session_scope() as db:
        mem = get_memory_service().status(db)
    return {"status": "ok", "llm": provider_status(), "memory": mem, "simulation_only": True}
