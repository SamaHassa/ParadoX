from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, FileResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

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


def error_body(code: str, message: str, details=None) -> dict:
    """The one error shape from API_CONTRACT.md section 10."""
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details
        }
    }


@app.exception_handler(AppException)
async def app_exception_handler(request: Request, exc: AppException):
    return JSONResponse(
        status_code=exc.status_code,
        content=exc.detail
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request,
    exc: RequestValidationError
):
    # Wrong / missing fields in the request body -> 422
    return JSONResponse(
        status_code=422,
        content=error_body(
            "VALIDATION_ERROR",
            "Request validation failed",
            jsonable_encoder(exc.errors()),
        ),
    )


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(
    request: Request,
    exc: StarletteHTTPException
):
    # Unknown route (404), wrong method (405), etc.
    code = {
        404: "NOT_FOUND",
        405: "BAD_REQUEST"
    }.get(exc.status_code, "INTERNAL_ERROR")

    return JSONResponse(
        status_code=exc.status_code,
        content=error_body(code, str(exc.detail)),
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(
    request: Request,
    exc: Exception
):
    return JSONResponse(
        status_code=500,
        content=error_body(
            "INTERNAL_ERROR",
            "Unexpected server error"
        ),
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
