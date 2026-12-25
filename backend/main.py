"""ResumeIt FastAPI application entry point."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.config import CORS_ORIGINS
from backend.db.database import init_db
from backend.routers import archive, jds, jobs, profile, projects, resumes, sources, templates


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="ResumeIt API",
    version="0.1.0",
    description="Local-first, read-only-safe automated LaTeX resume builder API",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(profile.router)
app.include_router(sources.router)
app.include_router(templates.router)
app.include_router(jds.router)
app.include_router(projects.router)
app.include_router(resumes.router)
app.include_router(archive.router)
app.include_router(jobs.jobs_router)
app.include_router(jobs.system_router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
