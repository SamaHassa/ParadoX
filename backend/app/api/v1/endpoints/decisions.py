from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Literal, Optional, Any
from datetime import datetime, timezone
from uuid import uuid4
from copy import deepcopy

router = APIRouter()

from app.integrations.engine import execute_negotiation, decision_to_dict
from app.core.exceptions import AppException


class GenerateRequest(BaseModel):
    strategy: str = "balanced"
    with_votes: bool = True
    reuse_round1: bool = False


@router.post("/{material_id}/generate")
async def generate_decision(material_id: str, request: GenerateRequest):
    try:
        decision = execute_negotiation(
            material_id=material_id,
            strategy=request.strategy,
            with_votes=request.with_votes,
            reuse_round1=request.reuse_round1,
        )
        return {
            "status": "success",
            "material_id": material_id,
            "decision": decision_to_dict(decision),
        }
    except Exception as exc:
        raise AppException(
            status_code=500,
            code="ENGINE_ERROR",
            message="Decision generation failed",
            details=str(exc),
        ) from exc



# Allocation structure
class AllocationItem(BaseModel):
    order_id: str
    units: int


# Request body
class ReviewRequest(BaseModel):
    action: Literal["approve", "modify", "reject"]
    reviewer_id: str
    reason: Optional[str] = None
    decision_data: dict[str, Any]
    modified_allocation: Optional[list[AllocationItem]] = None


# Temporary storage for demo
review_records = {}


@router.post("/{material_id}/review")
async def review_decision(
    material_id: str,
    request: ReviewRequest
):

    decision = deepcopy(request.decision_data)

    if decision.get("material_id") != material_id:
        raise HTTPException(
            status_code=400,
            detail="Material ID mismatch"
        )

    if request.action == "reject" and not request.reason:
        raise HTTPException(
            status_code=400,
            detail="Rejection reason is required"
        )

    if request.action == "modify":

        if not request.reason:
            raise HTTPException(
                status_code=400,
                detail="Modification reason is required"
            )

        if not request.modified_allocation:
            raise HTTPException(
                status_code=400,
                detail="Modified allocation is required"
            )

    original_allocation = decision.get("allocation", [])

    if request.action == "modify":

        decision["allocation"] = [
            item.model_dump()
            for item in request.modified_allocation
        ]

        decision["chosen_plan"] = "human_modified_plan"

    review_id = str(uuid4())

    review_record = {
        "review_id": review_id,
        "material_id": material_id,
        "action": request.action,
        "reviewer_id": request.reviewer_id,
        "reason": request.reason,
        "decision_data": decision,
        "created_at": datetime.now(timezone.utc).isoformat()
    }

    audit_entry = {
        "review_id": review_id,
        "action": request.action,
        "reviewer_id": request.reviewer_id,
        "reason": request.reason,
        "before_allocation": original_allocation,
        "after_allocation": decision.get("allocation", []),
        "timestamp": datetime.now(timezone.utc).isoformat()
    }

    if material_id not in review_records:
        review_records[material_id] = []

    review_records[material_id].append({
        "review": review_record,
        "audit": audit_entry
    })

    return {
        "status": "success",
        "message": f"Decision {request.action}d successfully",
        "review": review_record
    }


@router.get("/{material_id}/audit-log")
async def get_audit_log(material_id: str):

    records = review_records.get(material_id, [])

    return {
        "material_id": material_id,
        "audit_logs": [
            record["audit"]
            for record in records
        ]
    }


@router.get("/{material_id}/reviews")
async def get_reviews(material_id: str):

    records = review_records.get(material_id, [])

    return {
        "material_id": material_id,
        "reviews": [
            record["review"]
            for record in records
        ]
    }