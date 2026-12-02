from fastapi import APIRouter
from pydantic import BaseModel, Field
from typing import Literal, Optional, Any
from datetime import datetime, timezone
from uuid import uuid4
from copy import deepcopy

from app.core.exceptions import AppException

router = APIRouter()


# Allocation structure
class AllocationItem(BaseModel):
    order_id: str
    units: int = Field(gt=0)   # 0 or negative is rejected automatically (422)


# Request body
class ReviewRequest(BaseModel):
    action: Literal["approve", "modify", "reject"]
    reviewer_id: str
    reason: Optional[str] = None
    decision_data: dict[str, Any]
    modified_allocation: Optional[list[AllocationItem]] = None


def validate_modified_allocation(items: list[AllocationItem], decision: dict) -> None:
    """Checks the human's edited allocation against the original decision package."""
    # 1) every order must exist in the package (orders are listed under scores[].orders)
    known_orders = {
        o["order_id"]
        for plan in decision.get("scores", [])
        for o in plan.get("orders", [])
    }
    unknown = sorted({i.order_id for i in items} - known_orders)
    if unknown:
        raise AppException(
            status_code=400,
            code="BAD_REQUEST",
            message=f"Unknown order(s): {', '.join(unknown)}"
        )

    # 2) no order may appear twice
    ids = [i.order_id for i in items]
    duplicates = sorted({x for x in ids if ids.count(x) > 1})
    if duplicates:
        raise AppException(
            status_code=400,
            code="BAD_REQUEST",
            message=f"Duplicate order(s): {', '.join(duplicates)}"
        )

    # 3) no order may get more than it needs
    needed = {
        o["order_id"]: o["chips_needed"]
        for plan in decision.get("scores", [])
        for o in plan.get("orders", [])
    }
    for i in items:
        if i.units > needed.get(i.order_id, i.units):
            raise AppException(
                status_code=400,
                code="BAD_REQUEST",
                message=f"{i.order_id} gets {i.units:,} units but needs only {needed[i.order_id]:,}"
            )

    # 4) the human can redistribute stock but cannot create more than the plan allocated
    original_total = sum(a["units"] for a in decision.get("allocation", []))
    new_total = sum(i.units for i in items)
    if new_total > original_total:
        raise AppException(
            status_code=400,
            code="BAD_REQUEST",
            message=f"Modified allocation ({new_total:,} units) exceeds the original total ({original_total:,} units)"
        )


# Past tense of each action, used in the response message
ACTION_PAST_TENSE = {
    "approve": "approved",
    "modify": "modified",
    "reject": "rejected",
}

# Temporary storage for demo
review_records = {}


@router.post("/{material_id}/review")
async def review_decision(
    material_id: str,
    request: ReviewRequest
):

    decision = deepcopy(request.decision_data)

    if decision.get("material_id") != material_id:
        raise AppException(
            status_code=400,
            code="BAD_REQUEST",
            message="Material ID mismatch"
        )

    if request.action == "reject" and not request.reason:
        raise AppException(
            status_code=400,
            code="BAD_REQUEST",
            message="Rejection reason is required"
        )

    if request.action == "modify":

        if not request.reason:
            raise AppException(
                status_code=400,
                code="BAD_REQUEST",
                message="Modification reason is required"
            )

        if not request.modified_allocation:
            raise AppException(
                status_code=400,
                code="BAD_REQUEST",
                message="Modified allocation is required"
            )

        validate_modified_allocation(request.modified_allocation, decision)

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
        "message": f"Decision {ACTION_PAST_TENSE[request.action]} successfully",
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