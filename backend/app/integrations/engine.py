import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agents.orchestrator import pick_alert, run_negotiation
from agents.replanner import replan
from shared.data import load_data
from shared.events import get_event
from shared.schemas import DecisionPackage


def execute_negotiation(
    material_id="MAT-009",
    strategy="balanced",
    with_votes=True,
    reuse_round1=False,
    trigger_alert=None,
) -> DecisionPackage:
    return run_negotiation(
        material_id=material_id,
        strategy=strategy,
        with_votes=with_votes,
        reuse_round1=reuse_round1,
        trigger_alert=trigger_alert,
    )


def decision_to_dict(decision: DecisionPackage) -> dict:
    return decision.model_dump(mode="json")


def execute_replan(event_id, decision_data, fast=True, with_votes=True) -> DecisionPackage:
    """Re-open the agent meeting after an event (b9). Returns a NEW decision for the human to review."""
    previous = DecisionPackage(**decision_data)
    try:
        return replan(get_event(event_id), previous, strategy=previous.strategy,
                      fast=fast, with_votes=with_votes)
    finally:
        # apply_event changes the cached data in place; reset it so the next click starts from the original data
        load_data.cache_clear()
