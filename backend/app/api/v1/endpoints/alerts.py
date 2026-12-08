
from fastapi import APIRouter, HTTPException

from app.services.shortage_monitor import get_material_alerts

router = APIRouter()


@router.get("/")
async def get_alerts():
    try:
        alerts = get_material_alerts()

        summary = {
            "total": len(alerts),
            "critical": sum(
                alert["severity"] == "CRITICAL"
                for alert in alerts
            ),
            "warning": sum(
                alert["severity"] == "WARNING"
                for alert in alerts
            ),
            "normal": sum(
                alert["severity"] == "NORMAL"
                for alert in alerts
            ),
        }

        return {
            "status": "success",
            "summary": summary,
            "alerts": alerts,
        }

    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=500,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to generate alerts: {str(exc)}",
        ) from exc
