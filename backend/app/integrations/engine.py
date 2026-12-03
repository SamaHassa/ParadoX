import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agents.orchestrator import run_negotiation
from shared.schemas import DecisionPackage


def execute_negotiation(
    material_id="MAT-009",
    strategy="balanced",
    with_votes=True,
    reuse_round1=False,
) -> DecisionPackage:
    return run_negotiation(
        material_id=material_id,
        strategy=strategy,
        with_votes=with_votes,
        reuse_round1=reuse_round1,
    )


def decision_to_dict(decision: DecisionPackage) -> dict:
    return decision.model_dump(mode="json")