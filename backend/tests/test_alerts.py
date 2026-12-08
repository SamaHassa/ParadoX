"""Alerts (Member A's shortage monitor) and the alert -> agents link (no LLM calls: the negotiation is faked)."""
from fastapi.testclient import TestClient

from app.main import app
from app.api.v1.endpoints import alerts as alerts_endpoint
from agents.orchestrator import log_alert, pick_alert
from shared.log import ConversationLog

client = TestClient(app)


def test_alerts_list_is_sorted_and_flags_the_chip_shortage():
    body = client.get("/api/v1/alerts/").json()
    assert body["status"] == "success"
    assert body["summary"]["total"] == len(body["alerts"])
    first = body["alerts"][0]
    assert first["material_id"] == "MAT-009" and first["severity"] == "CRITICAL"
    assert first["projected_gap"] == 14400   # 52,200 demand - 17,800 usable - 20,000 incoming


def test_pick_alert_skips_normal_and_picks_worst():
    alerts = [{"material_id": "A", "severity": "CRITICAL"}, {"material_id": "B", "severity": "WARNING"},
              {"material_id": "C", "severity": "NORMAL"}]
    assert pick_alert(alerts)["material_id"] == "A"
    assert pick_alert(alerts, "B")["material_id"] == "B"
    assert pick_alert(alerts, "C") is None


def test_alert_is_first_message_of_the_meeting():
    log = ConversationLog()
    log_alert(log, {"material_id": "MAT-009", "material": "Chip", "unit": "pieces", "severity": "CRITICAL",
                    "open_demand": 52200, "usable_stock": 17800, "incoming_qty": 20000, "projected_gap": 14400})
    entry = log.entries[0]
    assert entry.speaker == "alert_monitor" and entry.round == "detect"
    assert "14,400" in entry.message and entry.data["severity"] == "CRITICAL"


def test_start_recovery_passes_the_alert_to_the_agents(monkeypatch):
    seen = {}

    class FakeDecision:
        def model_dump(self, mode="json"):
            return {"material_id": "MAT-009", "trigger_alert": seen["alert"]}

    def fake_negotiation(**kwargs):
        seen.update(kwargs, alert=kwargs["trigger_alert"])
        return FakeDecision()

    monkeypatch.setattr(alerts_endpoint, "execute_negotiation", fake_negotiation)
    res = client.post("/api/v1/alerts/MAT-009/start-recovery", json={"with_votes": False})
    assert res.status_code == 200
    assert seen["material_id"] == "MAT-009" and seen["alert"]["severity"] == "CRITICAL"
    assert res.json()["decision"]["trigger_alert"]["material_id"] == "MAT-009"


def test_start_recovery_refuses_a_material_without_alert():
    res = client.post("/api/v1/alerts/MAT-001/start-recovery", json={})
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "BAD_REQUEST"
