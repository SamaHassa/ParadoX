# PARADOX X — API Contract (v1)

> Single source of truth between Backend (FastAPI) and Frontend (React).
> Any change to this file = tell the whole team first.

## 0. Conventions

| Item | Rule |
|---|---|
| Base URL | `http://localhost:8000/api/v1` |
| Format | JSON, `snake_case` keys |
| IDs | strings with prefix: `MAT-`, `PRD-`, `SUP-`, `LINE-`, `CRS-`, `NEG-`, `SIM-`, `PLAN-` |
| Time | ISO 8601 UTC, e.g. `2026-11-28T10:30:00Z` |
| Money | numbers in USD |
| Errors | always the shape in section 9 |

### Enums

```
crisis_type:    "material_shortage" | "supplier_delay" | "demand_spike" | "line_breakdown"
severity:       "low" | "medium" | "high" | "critical"
status (crisis):"detected" | "negotiating" | "simulating" | "plan_ready" | "awaiting_approval" | "resolved"
agent_decision: "request" | "offer" | "concede" | "counter" | "accept"
plan_status:    "pending_approval" | "approved" | "rejected" | "executed"
stock_flag:     "ok" | "reserved" | "under_inspection" | "damaged" | "mismatch"
```

---

## 1. Health

### `GET /health`
```json
{ "status": "ok", "version": "1.0.0" }
```

---

## 2. Material DNA

### `GET /materials`
```json
{
  "items": [
    {
      "id": "MAT-001",
      "name": "Steel Sheet 2mm",
      "unit": "kg",
      "stock_recorded": 12000,
      "stock_available": 9500,
      "used_by_products": 6,
      "risk_level": "high"
    }
  ],
  "total": 1
}
```

### `GET /materials/{material_id}/dna`
```json
{
  "id": "MAT-001",
  "name": "Steel Sheet 2mm",
  "unit": "kg",
  "products": [
    { "id": "PRD-101", "name": "Gearbox Housing", "qty_per_unit": 2.5, "line_id": "LINE-A" }
  ],
  "suppliers": [
    { "id": "SUP-01", "name": "Delta Steel", "lead_time_days": 7, "reliability": 0.92, "unit_price": 1.8 }
  ],
  "substitutes": [
    { "material_id": "MAT-007", "name": "Steel Sheet 2.2mm", "compatibility": 0.85, "extra_cost_pct": 6 }
  ],
  "risks": [
    { "type": "single_supplier", "severity": "medium", "note": "70% of supply from SUP-01" }
  ],
  "hidden_relations": [
    { "description": "MAT-001 shortage also affects PRD-205 through sub-assembly SA-33", "confidence": 0.78 }
  ]
}
```

### `GET /graph`  (for the network visualization)
```json
{
  "nodes": [ { "id": "MAT-001", "type": "material", "label": "Steel Sheet 2mm" } ],
  "edges": [ { "source": "MAT-001", "target": "PRD-101", "relation": "used_in", "weight": 2.5 } ]
}
```
`type`: `material | product | supplier | line`

---

## 3. Phantom Stock

### `GET /inventory/phantom`
```json
{
  "items": [
    {
      "material_id": "MAT-001",
      "recorded": 12000,
      "physical": 9800,
      "reserved": 1200,
      "under_inspection": 800,
      "damaged": 200,
      "truly_available": 7600,
      "phantom_qty": 4400,
      "flag": "mismatch"
    }
  ],
  "total_phantom_value": 7920.0
}
```
`truly_available = physical - reserved - under_inspection - damaged`
`phantom_qty = recorded - truly_available`

---

## 4. Crisis

### `POST /crises`  — trigger a crisis (used by the demo button)
Request:
```json
{
  "type": "material_shortage",
  "material_id": "MAT-001",
  "magnitude_pct": 40,
  "duration_days": 5
}
```
`magnitude_pct`: shortage % / demand increase % (depending on type). For `supplier_delay` use `duration_days`. For `line_breakdown` send `line_id` instead of `material_id`.

Response `201`:
```json
{
  "id": "CRS-001",
  "type": "material_shortage",
  "severity": "high",
  "status": "detected",
  "material_id": "MAT-001",
  "affected_products": ["PRD-101", "PRD-102", "PRD-103", "PRD-104", "PRD-105", "PRD-106"],
  "orders_at_risk": 14,
  "revenue_at_risk": 182000.0,
  "created_at": "2026-11-28T10:30:00Z"
}
```

### `GET /crises`  → `{ "items": [ ...crisis ], "total": n }`
### `GET /crises/{crisis_id}`  → same crisis object as above

---

## 5. Multi-Agent Negotiation

### `POST /crises/{crisis_id}/negotiate`  — start negotiation
Request: `{ "max_rounds": 3 }`  (optional)
Response `202`:
```json
{ "negotiation_id": "NEG-001", "status": "running" }
```

### `GET /negotiations/{negotiation_id}`
```json
{
  "id": "NEG-001",
  "crisis_id": "CRS-001",
  "status": "completed",
  "agents": [
    { "id": "AGT-101", "product_id": "PRD-101", "name": "Gearbox Agent", "priority_score": 0.91, "requested_qty": 3000 }
  ],
  "rounds": [
    {
      "round": 1,
      "messages": [
        {
          "agent_id": "AGT-101",
          "decision": "request",
          "qty": 3000,
          "reasoning": "Contract with penalty clause, delivery in 4 days.",
          "timestamp": "2026-11-28T10:30:05Z"
        }
      ]
    }
  ],
  "final_allocation": [
    { "agent_id": "AGT-101", "product_id": "PRD-101", "allocated_qty": 2400, "fulfilment_pct": 80 }
  ]
}
```

### `GET /negotiations/{negotiation_id}/stream`  (optional, Server-Sent Events)
Each event: `data: { ...message object from rounds[].messages[] }`
Final event: `data: { "event": "done" }`

---

## 6. Butterfly Effect

### `GET /crises/{crisis_id}/impact`
```json
{
  "crisis_id": "CRS-001",
  "chain": [
    {
      "level": 1,
      "entity_type": "product",
      "entity_id": "PRD-101",
      "effect": "Production stops 3 days",
      "cost": 24000.0
    },
    {
      "level": 2,
      "entity_type": "line",
      "entity_id": "LINE-A",
      "effect": "Line A idle, Order ORD-77 delayed",
      "cost": 9000.0
    }
  ],
  "total_cost": 63000.0,
  "affected_lines": ["LINE-A", "LINE-B"],
  "affected_orders": 14
}
```

---

## 7. ECHO Simulation (Digital Twin)

### `POST /simulations`
Request:
```json
{
  "crisis_id": "CRS-001",
  "scenarios": [
    { "name": "Allocate to PRD-101 first", "strategy": "priority_first" },
    { "name": "Split proportionally", "strategy": "proportional" },
    { "name": "Supplier delay +5 days", "strategy": "priority_first", "what_if": { "supplier_delay_days": 5 } },
    { "name": "Demand +30%", "strategy": "proportional", "what_if": { "demand_increase_pct": 30 } }
  ]
}
```
Response `202`: `{ "simulation_id": "SIM-001", "status": "running" }`

### `GET /simulations/{simulation_id}`
```json
{
  "id": "SIM-001",
  "status": "completed",
  "results": [
    {
      "scenario": "Allocate to PRD-101 first",
      "orders_saved": 11,
      "orders_lost": 3,
      "total_loss": 41000.0,
      "delay_days": 2,
      "line_utilization_pct": 78,
      "score": 0.84
    }
  ],
  "best_scenario": "Allocate to PRD-101 first"
}
```

---

## 8. Autonomous Recovery & Approvals

### `POST /crises/{crisis_id}/recovery-plan`
Request: `{ "simulation_id": "SIM-001" }`
Response `201`:
```json
{
  "id": "PLAN-001",
  "crisis_id": "CRS-001",
  "status": "pending_approval",
  "summary": "Save 11 of 14 orders with 41k loss",
  "actions": [
    {
      "step": 1,
      "type": "reallocate_material",
      "description": "Allocate 2400 kg to PRD-101",
      "requires_approval": false
    },
    {
      "step": 2,
      "type": "order_from_supplier",
      "description": "Emergency order 3000 kg from SUP-02",
      "cost": 5400.0,
      "requires_approval": true
    },
    {
      "step": 3,
      "type": "use_substitute",
      "description": "Switch PRD-104 to MAT-007",
      "requires_approval": true
    }
  ],
  "expected": { "orders_saved": 11, "total_loss": 41000.0, "recovery_days": 3 },
  "created_at": "2026-11-28T10:31:00Z"
}
```
`action.type`: `reallocate_material | order_from_supplier | use_substitute | reschedule_production`

### `GET /recovery-plans/{plan_id}`  → same plan object
### `POST /recovery-plans/{plan_id}/approve`
Request: `{ "approved_by": "plant_manager", "note": "ok" }`  → plan with `status: "approved"`
### `POST /recovery-plans/{plan_id}/reject`
Request: `{ "rejected_by": "plant_manager", "reason": "too expensive" }`  → plan with `status: "rejected"`

---

## 9. Dashboard

### `GET /dashboard/summary`
```json
{
  "active_crises": 1,
  "materials_at_risk": 4,
  "phantom_stock_value": 7920.0,
  "revenue_at_risk": 182000.0,
  "pending_approvals": 1,
  "latest_crisis_id": "CRS-001"
}
```

---

## 10. Error format (all endpoints)

```json
{
  "error": {
    "code": "NOT_FOUND",
    "message": "Material MAT-999 does not exist",
    "details": null
  }
}
```

| HTTP | code |
|---|---|
| 400 | `BAD_REQUEST` |
| 404 | `NOT_FOUND` |
| 409 | `INVALID_STATE` (e.g. approve a plan that is already rejected) |
| 422 | `VALIDATION_ERROR` |
| 500 | `INTERNAL_ERROR` |

---

## 11. Demo flow (order the frontend calls things)

1. `GET /dashboard/summary` + `GET /graph`
2. `POST /crises` (button: "Simulate shortage")
3. `POST /crises/{id}/negotiate` → poll `GET /negotiations/{id}` (or SSE)
4. `GET /crises/{id}/impact`
5. `POST /simulations` → `GET /simulations/{id}`
6. `POST /crises/{id}/recovery-plan`
7. `POST /recovery-plans/{id}/approve`
