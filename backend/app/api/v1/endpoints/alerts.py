
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.core.exceptions import AppException
from app.integrations.engine import decision_to_dict, execute_negotiation, pick_alert
from engine.shortage_monitor import get_material_alerts  # repo root is on sys.path via app.integrations.engine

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


class StartRecoveryRequest(BaseModel):
    strategy: str = "balanced"
    with_votes: bool = True
    reuse_round1: bool = False


# Plain `def` on purpose (like /decisions/generate): the agents call the LLM and block for minutes.
@router.post("/{material_id}/start-recovery")
def start_recovery(material_id: str, request: StartRecoveryRequest):
    """Alert -> agents: open the recovery meeting for an alerted material.
    The alert is passed to the agents, shown as the first message of the conversation,
    and saved in the decision as `trigger_alert`."""
    alert = pick_alert(get_material_alerts(), material_id)
    if alert is None:
        raise AppException(
            status_code=400,
            code="BAD_REQUEST",
            message=f"{material_id} has no CRITICAL or WARNING alert, so there is nothing to recover.",
        )
    try:
        decision = execute_negotiation(
            material_id=material_id,
            strategy=request.strategy,
            with_votes=request.with_votes,
            reuse_round1=request.reuse_round1,
            trigger_alert=alert,
        )
    except Exception as exc:
        raise AppException(
            status_code=500,
            code="ENGINE_ERROR",
            message="Recovery from alert failed",
            details=str(exc),
        ) from exc
    return {
        "status": "success",
        "material_id": material_id,
        "alert": alert,
        "decision": decision_to_dict(decision),
    }
