"""CareerPilot AI backend. Run:  python -m uvicorn app.main:app --reload --port 8000"""
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.exceptions import HTTPException

from app.api.routes import (analysis, analytics, applications, cover_letters, jobs, live_jobs, recommendations, resumes,
                            roadmap, settings as settings_routes, skills, workspace)
from app.config import settings
from app.database import SessionLocal, init_db
from app.ml.semantic_matching import semantic
from app.repositories import ensure_user, seed_reference_data
from app.services.job_matcher import get_index
from app.utils.exceptions import AppError
from app.utils.file_handler import logger

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
STARTED = {}
HAS_FRONTEND = (settings.frontend_dist / "index.html").exists()


@asynccontextmanager
async def lifespan(app):
    """Startup: migrate the database, load (or build) the ML index, seed jobs when the dataset changed.
    The optional semantic model is NOT loaded here, so it can never block startup."""
    began = time.perf_counter()
    init_db()
    index = get_index()
    with SessionLocal() as db:
        ensure_user(db)
        seed_reference_data(db, index)
    STARTED.update(seconds=round(time.perf_counter() - began, 2), at=time.time())
    logger.info("Ready: %s jobs, startup %.2fs", len(index.frame), STARTED["seconds"])
    yield


app = FastAPI(title="CareerPilot AI", version="1.0.0", lifespan=lifespan,
              description="Resume analysis and job recommendation API (TF-IDF, cosine similarity, K-Means, "
                          "skill-aware hybrid matching). Scores are heuristics, not hiring predictions.")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=False,
                   allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
                   allow_headers=["Content-Type", "X-Filename"])


# Log each request with its status and time taken
@app.middleware("http")
async def log_requests(request: Request, call_next):
    began = time.perf_counter()
    response = await call_next(request)
    logger.info("%s %s -> %s in %.0f ms", request.method, request.url.path, response.status_code,
                (time.perf_counter() - began) * 1000)      # path only: no query string, no body
    return response


# Build one standard JSON error response
def _error(status, message, code, **extra):
    return JSONResponse(status_code=status, content={"error": message, "code": code, "detail": message, **extra})   # detail: what the React frontend reads


# Handle errors raised on purpose by the app
@app.exception_handler(AppError)
async def app_error(_, error: AppError):
    return _error(error.status, error.message, error.code)


# Handle invalid user input
@app.exception_handler(RequestValidationError)
async def validation_error(_, error: RequestValidationError):
    details = [{"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]} for e in error.errors()]
    first = details[0] if details else {"field": "", "message": "Invalid request."}
    return _error(422, f"Invalid input: {first['field']} - {first['message']}".replace(":  -", ":"),
                  "VALIDATION_ERROR", details=details)


# Handle HTTP errors such as 404 Not Found
@app.exception_handler(HTTPException)
async def http_error(_, error: HTTPException):
    code = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(error.status_code, f"HTTP_{error.status_code}")
    return _error(error.status_code, str(error.detail), code)


# Handle unexpected errors without showing details to the user
@app.exception_handler(Exception)
async def unexpected_error(_, error: Exception):
    logger.exception("Unhandled error: %s", type(error).__name__)
    return _error(500, "Something went wrong on the server.", "INTERNAL_ERROR")


# Simple check that the server is running
@app.get("/api/health", tags=["Core"])
def health():
    return {"status": "ok"}


# Show what is loaded: dataset, index and AI features
@app.get("/api/status", tags=["Core"], summary="What is loaded: dataset, index, optional AI features")
def status():
    index = get_index()
    with SessionLocal() as db:
        database_ok = db.execute(text("SELECT 1")).scalar() == 1
    selected = next((r for r in index.k_report if r["selected"]), {})
    return {"status": "ok", "version": app.version, "database": "ok" if database_ok else "error",
            "startup_seconds": STARTED.get("seconds"),
            "dataset": {"file": settings.jobs_csv.name, "jobs": len(index.frame), "hash": index.hash,
                        "is_sample": settings.jobs_csv == settings.sample_csv,
                        "sources": sorted(set(index.frame.source.dropna()))},
            "index": {"tfidf_shape": list(index.tfidf.shape), "skills": len(index.skill_names),
                      "clusters": len(index.clusters), "silhouette": selected.get("silhouette")},
            "matching": {"methods": ["tfidf", "hybrid", "semantic"],
                         "hybrid_weights": {"skill_coverage": settings.w_skill, "tfidf": settings.w_tfidf},
                         "semantic": semantic.status(index.hash)},
            "frontend_served": HAS_FRONTEND,
            "generative_ai": {"provider": "gemini", "configured": bool(settings.gemini_api_key),
                              "fallback": "local_template"}}


for module in (resumes, analysis, jobs, recommendations, skills, roadmap, applications, cover_letters, analytics,
               settings_routes, workspace, live_jobs):
    app.include_router(module.router)

# Serve the prebuilt React app at / when it is present (mounted last, so /api and /docs win).
if HAS_FRONTEND:
    app.mount("/", StaticFiles(directory=settings.frontend_dist, html=True), name="frontend")
