from fastapi import APIRouter

from app.core.exceptions import AppException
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
