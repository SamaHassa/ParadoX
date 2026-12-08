from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

URL = "/api/v1/decisions/MAT-009/review"

DECISION = {
    "material_id": "MAT-009",
    "chosen_plan": "optimizer_plan",
    "allocation": [
        {"order_id": "ORD-001", "units": 1000},
        {"order_id": "ORD-003", "units": 7500},
    ],
    "scores": [
        {
            "plan_name": "optimizer_plan",
            "orders": [
                {"order_id": "ORD-001", "chips_needed": 6000},
                {"order_id": "ORD-003", "chips_needed": 7500},
            ],
        }
    ],
}


def review(**overrides):
    body = {"action": "approve", "reviewer_id": "u1", "decision_data": DECISION}
    body.update(overrides)
    return client.post(URL, json=body)


def assert_error(response, status, code):
    assert response.status_code == status
    error = response.json()["error"]
    assert error["code"] == code
    assert isinstance(error["message"], str) and error["message"]
    assert "details" in error


# ---- messages (problem 5) ----
def test_messages_use_correct_past_tense():
    assert review().json()["message"] == "Decision approved successfully"
    assert review(action="reject", reason="x").json()["message"] == "Decision rejected successfully"
    modified = review(action="modify", reason="x",
                      modified_allocation=[{"order_id": "ORD-001", "units": 500}])
    assert modified.json()["message"] == "Decision modified successfully"


# ---- modify validation (problem 4) ----
def test_modify_rejects_unknown_order():
    r = review(action="modify", reason="x",
               modified_allocation=[{"order_id": "ORD-XXX", "units": 10}])
    assert_error(r, 400, "BAD_REQUEST")


def test_modify_rejects_more_than_needed():
    r = review(action="modify", reason="x",
               modified_allocation=[{"order_id": "ORD-003", "units": 9000}])
    assert_error(r, 400, "BAD_REQUEST")


def test_modify_rejects_total_above_original():
    r = review(action="modify", reason="x",
               modified_allocation=[{"order_id": "ORD-001", "units": 6000},
                                    {"order_id": "ORD-003", "units": 7000}])
    assert_error(r, 400, "BAD_REQUEST")


def test_modify_rejects_duplicate_orders():
    r = review(action="modify", reason="x",
               modified_allocation=[{"order_id": "ORD-001", "units": 10},
                                    {"order_id": "ORD-001", "units": 20}])
    assert_error(r, 400, "BAD_REQUEST")


def test_modify_accepts_valid_redistribution():
    r = review(action="modify", reason="x",
               modified_allocation=[{"order_id": "ORD-001", "units": 3000},
                                    {"order_id": "ORD-003", "units": 5500}])
    assert r.status_code == 200


# ---- error shape (problem 6) ----
def test_material_mismatch_uses_contract_error_shape():
    r = client.post("/api/v1/decisions/MAT-001/review",
                    json={"action": "approve", "reviewer_id": "u1", "decision_data": DECISION})
    assert_error(r, 400, "BAD_REQUEST")


def test_reject_without_reason_uses_contract_error_shape():
    assert_error(review(action="reject"), 400, "BAD_REQUEST")


def test_negative_units_is_validation_error():
    r = review(action="modify", reason="x",
               modified_allocation=[{"order_id": "ORD-001", "units": -5}])
    assert_error(r, 422, "VALIDATION_ERROR")


def test_missing_fields_is_validation_error():
    r = client.post(URL, json={"action": "approve"})
    assert_error(r, 422, "VALIDATION_ERROR")


def test_unknown_route_is_not_found_error():
    assert_error(client.get("/api/v1/nope"), 404, "NOT_FOUND")


# ---- audit log ----
def test_audit_log_records_before_and_after():
    review(action="modify", reason="audit-check",
           modified_allocation=[{"order_id": "ORD-001", "units": 100}])
    logs = client.get("/api/v1/decisions/MAT-009/audit-log").json()["audit_logs"]
    last = logs[-1]
    assert last["reason"] == "audit-check"
    assert last["before_allocation"] == DECISION["allocation"]
    assert last["after_allocation"] == [{"order_id": "ORD-001", "units": 100}]