from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, ValidationError

from app.core.exceptions import AppException
from app.integrations.engine import decision_to_dict, execute_replan
from app.services import dashboard_service as svc

router = APIRouter()


@router.get("/summary")
async def get_summary():
    return {"status": "success", **svc.summary()}


@router.get("/inventory")
async def get_inventory():
    items = svc.inventory_rows()
    return {"status": "success", "total": len(items), "items": items}


@router.get("/events")
async def get_events():
    items = svc.crisis_events()
    return {"status": "success", "total": len(items), "items": items}


@router.get("/decision/{which}")
async def get_saved_decision(which: str):
    """which = latest | replan. Saved package from the agents, so the UI can open without calling the LLM."""
    decision = svc.load_decision(which)
    if decision is None:
        raise AppException(404, "NOT_FOUND", f"No saved decision called '{which}'")
    return {"status": "success", "decision": decision}


class ReplanRequest(BaseModel):
    decision_data: dict[str, Any]   
    fast: bool = True              
    with_votes: bool = True


@router.post("/replan/{event_id}")
def replan_after_event(event_id: str, request: ReplanRequest):
    """b9: an event happened (e.g. EVT-02) -> agents re-open the meeting -> NEW decision for human review."""
    try:
        new_decision = execute_replan(event_id, request.decision_data, request.fast, request.with_votes)
    except ValidationError as exc:
        raise AppException(422, "VALIDATION_ERROR", "decision_data is not a valid decision package", str(exc)) from exc
    except ValueError as exc:       # unknown event id
        raise AppException(404, "NOT_FOUND", str(exc)) from exc
    except Exception as exc:
        raise AppException(500, "ENGINE_ERROR", "Replanning failed", str(exc)) from exc
    return {"status": "success", "event_id": event_id, "decision": decision_to_dict(new_decision)}
