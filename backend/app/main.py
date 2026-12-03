from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, FileResponse

from app.core.exceptions import AppException
from app.api.v1.router import api_router
from app.core.config import settings

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DASHBOARD_PATH = PROJECT_ROOT / "frontend" / "index.html"

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Backend API for PARADOX X Recovery System"
)

app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.exception_handler(AppException)
async def app_exception_handler(request: Request, exc: AppException):
    return JSONResponse(
        status_code=exc.status_code,
        content=exc.detail
    )


@app.get("/dashboard", include_in_schema=False)
async def dashboard():
    if not DASHBOARD_PATH.exists():
        return JSONResponse(
            status_code=404,
            content={"detail": "Dashboard file not found"}
        )
    return FileResponse(DASHBOARD_PATH)


@app.get("/")
async def root():
    return {
        "message": "Welcome to PARADOX X API",
        "status": "running",
        "dashboard": "/dashboard"
    }
