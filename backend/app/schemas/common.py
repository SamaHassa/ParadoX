from enum import Enum


class Severity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

class CrisisType(str, Enum):
    MATERIAL_SHORTAGE = "material_shortage"
    SUPPLIER_DELAY = "supplier_delay"
    DEMAND_SPIKE = "demand_spike"
    LINE_BREAKDOWN = "line_breakdown"


class CrisisStatus(str, Enum):
    DETECTED = "detected"
    NEGOTIATING = "negotiating"
    SIMULATING = "simulating"
    PLAN_READY = "plan_ready"
    AWAITING_APPROVAL = "awaiting_approval"
    RESOLVED = "resolved"


class AgentDecision(str, Enum):
    REQUEST = "request"
    OFFER = "offer"
    CONCEDE = "concede"
    COUNTER = "counter"
    ACCEPT = "accept"


class PlanStatus(str, Enum):
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXECUTED = "executed"


class StockFlag(str, Enum):
    OK = "ok"
    RESERVED = "reserved"
    UNDER_INSPECTION = "under_inspection"
    DAMAGED = "damaged"
    MISMATCH = "mismatch"