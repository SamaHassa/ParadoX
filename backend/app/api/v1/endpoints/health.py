from fastapi import APIRouter

from app.core.exceptions import AppException

router = APIRouter()


@router.get("/health")
async def health_check():
    return {
        "status": "ok",
        "version": "1.0.0"
    }


@router.get("/test-error")
async def test_error():
    raise AppException(
        status_code=404,
        code="NOT_FOUND",
        message="Test error"
    )