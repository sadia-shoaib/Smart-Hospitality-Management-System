"""
Application entry point: wires Models (init DB), Controllers (routers) and error -> JSON mapping.
Run:  uvicorn app.main:app --reload      then open http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import database
from app.routes import auth, booking, guest_requests, room, staff
from app.models.errors import HotelError

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    database.init_db()
    yield


app = FastAPI(title="Smart Hospitality Management System", version="1.0.0", lifespan=lifespan)
# The static frontend can run from its own dev server or directly from file:// during demos.
# No credentials are used by this API, so wildcard origins are safe and avoid local-origin
# mismatches (localhost vs 127.0.0.1) while keeping the service easy to run.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["*"],
)
app.include_router(room.router)
app.include_router(booking.router)
app.include_router(staff.router)
app.include_router(guest_requests.router)
app.include_router(auth.router)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
TEMPLATES_ROOT = PROJECT_ROOT / "templates"
STATIC_ROOT = PROJECT_ROOT / "static"
FRONTEND_PAGES = {
    "index", "login", "register", "dashboard", "housekeeping", "guest", "admin",
    "guest-login", "receptionist-login", "housekeeping-login", "admin-login",
}


def _frontend_file(name: str):
    path = TEMPLATES_ROOT / name
    if not path.is_file():
        return JSONResponse(
            status_code=404,
            content={"detail": "Frontend assets not found; API docs are at /docs"},
        )
    return FileResponse(path)


@app.get("/", include_in_schema=False)
def frontend_home():
    return _frontend_file("landing.html")


@app.get("/{page}.html", include_in_schema=False)
def frontend_page(page: str):
    if page not in FRONTEND_PAGES:
        return JSONResponse(status_code=404, content={"detail": "Not found"})
    return _frontend_file(f"{page}.html")


if (STATIC_ROOT / "css").is_dir():
    app.mount("/css", StaticFiles(directory=STATIC_ROOT / "css"), name="frontend-css")
if (STATIC_ROOT / "js").is_dir():
    app.mount("/js", StaticFiles(directory=STATIC_ROOT / "js"), name="frontend-js")


@app.exception_handler(HotelError)
async def hotel_error_handler(_: Request, exc: HotelError):
    """One place that maps domain errors (State/Strategy/Builder/Facade) to a uniform JSON error."""
    return JSONResponse(status_code=exc.status_code,
                        content={"error": {"type": type(exc).__name__, "message": exc.message}})


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={"error": {
        "type": "RequestValidationError", "message": "Invalid request body or parameters",
        "details": jsonable_encoder(exc.errors())}})


@app.get("/health", tags=["meta"])
def health():
    return {"status": "ok"}
