#Position
from typing import Literal
from pydantic import BaseModel, Field

AgentName = Literal["inventory", "supplier", "production", "finance"]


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