import hashlib
import json
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.exceptions import AppException
from app.services.recovery_plan_service import get_or_generate

router = APIRouter()


class RecoveryPlanRequest(BaseModel):
    decision_data: dict[str, Any]
    language: Literal["en", "ar"] = "en"
    refresh: bool = False      # True = ignore the cache and ask the LLM again
    use_llm: bool = True       # False = template explanation only (no LLM call)


def decision_fingerprint(decision: dict) -> str:
    """Short hash of the decision, so a changed decision never gets an old cached explanation."""
    raw = json.dumps(decision, sort_keys=True, default=str)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:10]


# Plain `def` (not `async def`) on purpose: the LLM call blocks for seconds,
# and FastAPI runs plain functions in a thread pool so other requests keep working.
@router.post("/{material_id}/recovery-plan")
def create_recovery_plan(material_id: str, request: RecoveryPlanRequest):

    decision = request.decision_data

    if decision.get("material_id") != material_id:
        raise AppException(
            status_code=400,
            code="BAD_REQUEST",
            message="Material ID mismatch"
        )

    try:
        plan = get_or_generate(
            f"{material_id}:{decision_fingerprint(decision)}",
            decision,
            request.language,
            refresh=request.refresh,
            use_llm=request.use_llm,
        )
    except (KeyError, TypeError, ValueError, IndexError) as err:
        raise AppException(
            status_code=422,
            code="VALIDATION_ERROR",
            message="decision_data is not a valid decision package",
            details=f"{type(err).__name__}: {err}"
        )

    return {
        "status": "success",
        "material_id": material_id,
        "recovery_plan": plan
    }