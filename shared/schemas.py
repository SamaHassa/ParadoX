#Position
from typing import Literal
from pydantic import BaseModel, Field

from shared.log import LogEntry

AgentName = Literal["inventory", "supplier", "production", "finance", "optimizer"]


class AllocationLine(BaseModel):
    order_id: str = Field(description="Order ID, e.g. ORD-005")
    units: int = Field(ge=0, description="Units of the scarce material given to this order")


class SupplierAction(BaseModel):
    supplier_id: str = Field(description="Supplier ID, e.g. SUP-20")
    qty: int = Field(ge=0, description="Units to order from this supplier now")


class Position(BaseModel):
    """What one agent proposes in Round 1."""
    agent: AgentName
    material_id: str = Field(description="The scarce material, e.g. MAT-009")
    allocation: list[AllocationLine] = Field(description="How the available stock is split across orders")
    supplier_actions: list[SupplierAction] = Field(default_factory=list)
    reasoning: str = Field(description="2-4 sentences: why this split, from this agent's point of view")
    red_lines: list[str] = Field(default_factory=list, description="Things this agent will not accept")
    confidence: float = Field(ge=0, le=1)


class Vote(BaseModel):
    """Round 2: one agent looks at all scored plans and picks one."""
    agent: AgentName
    plan_name: str
    reason: str
    objection: str = ""


class PlanRank(BaseModel):
    plan_name: str
    final_score: float = Field(description="Weighted score, 0 = perfect. Lower is better.")
    votes: int = 0


class DecisionPackage(BaseModel):
    """The single object Member C shows the human for approve / reject."""
    material_id: str
    strategy: str
    chosen_plan: str
    allocation: list[AllocationLine]
    supplier_actions: list[SupplierAction]
    headline: dict = Field(description="Key numbers of the chosen plan: penalty, late, unserved, profit, cost")
    ranking: list[PlanRank] = Field(description="All plans, best first. Items after the first are the alternatives.")
    scores: list[dict] = Field(description="Full PlanScore of every plan, incl. per-order outcomes")
    positions: list[Position] = Field(description="Round 1: what each agent proposed and why")
    votes: list[Vote] = Field(description="Round 2: which plan each agent backs, and objections")
    warnings: list[str] = Field(default_factory=list)
    run_id: str = ""
    trigger_event: dict | None = Field(default=None, description="b9: the event that caused this replan, if any")
    trigger_alert: dict | None = Field(default=None, description="The shortage alert that opened this meeting, if any")
    replanned_from: str = Field(default="", description="b9: run_id of the decision this one replaces")
    conversation: list[LogEntry] = Field(default_factory=list, description="b10: the whole meeting, in order")
    created_at: str