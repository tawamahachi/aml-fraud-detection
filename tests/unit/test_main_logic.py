import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from api import main
from api.database import Alert, CustomerCooldown, FeedbackEntry, Transaction
from api.models import ManualDecisionRequest


class FakeQuery:
    def __init__(self, first_result=None):
        self.first_result = first_result
        self.updated_values = None

    def filter(self, *args, **kwargs):
        return self

    def order_by(self, *args, **kwargs):
        return self

    def first(self):
        return self.first_result

    def update(self, values):
        self.updated_values = values
        return 1


class FakeDB:
    def __init__(self, query_map):
        self.query_map = query_map
        self.added = []
        self.committed = False
        self.rolled_back = False

    def query(self, model):
        return self.query_map[model]

    def add(self, obj):
        self.added.append(obj)

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True


def build_request():
    return SimpleNamespace(headers={}, client=SimpleNamespace(host="127.0.0.1"))


def test_apply_manual_decision_approve_updates_transaction_and_creates_cooldown(
    monkeypatch,
):
    monkeypatch.setattr(main, "write_audit_log", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        main,
        "_live_thresholds",
        {
            "lgb_fraud_threshold": 0.55,
            "iso_anomaly_threshold": 0.55,
            "cooldown_days": 30,
        },
    )

    transaction = SimpleNamespace(
        transaction_id="TX-APPROVE",
        customer_id="C1",
        is_flagged=True,
        is_blocked=False,
        overall_risk_level="HIGH",
        fraud_details={"lightgbm_probability": 0.8, "isolation_forest_score": 0.2},
        amount=5000,
        processed_by=None,
        processed_at=None,
    )
    alert = SimpleNamespace(
        alert_id="AL-1",
        transaction_id="TX-APPROVE",
        status="OPEN",
        updated_at=None,
        closed_at=None,
        notes=None,
    )
    db = FakeDB(
        {
            Transaction: FakeQuery(transaction),
            Alert: FakeQuery(alert),
            CustomerCooldown: FakeQuery(),
        }
    )

    result = asyncio.run(
        main.apply_manual_decision(
            "TX-APPROVE",
            ManualDecisionRequest(decision="APPROVE", reason="False positive"),
            build_request(),
            db=db,
            current_user=SimpleNamespace(username="investigator"),
        )
    )

    assert result.decision == "APPROVE"
    assert transaction.is_flagged is False
    assert transaction.is_blocked is False
    assert transaction.overall_risk_level == "LOW"
    assert alert.status == "FALSE_POSITIVE"
    assert db.committed is True
    assert any(isinstance(obj, FeedbackEntry) for obj in db.added)
    assert any(isinstance(obj, CustomerCooldown) for obj in db.added)


def test_apply_manual_decision_block_closes_alert_and_deactivates_cooldowns(
    monkeypatch,
):
    monkeypatch.setattr(main, "write_audit_log", lambda *args, **kwargs: None)

    transaction = SimpleNamespace(
        transaction_id="TX-BLOCK",
        customer_id="C2",
        is_flagged=False,
        is_blocked=False,
        overall_risk_level="LOW",
        fraud_details={"lightgbm_probability": 0.6, "isolation_forest_score": 0.4},
        amount=1200,
        processed_by=None,
        processed_at=None,
    )
    alert = SimpleNamespace(
        alert_id="AL-2",
        transaction_id="TX-BLOCK",
        status="OPEN",
        updated_at=None,
        closed_at=None,
        notes=None,
    )
    cooldown_query = FakeQuery()
    db = FakeDB(
        {
            Transaction: FakeQuery(transaction),
            Alert: FakeQuery(alert),
            CustomerCooldown: cooldown_query,
        }
    )

    result = asyncio.run(
        main.apply_manual_decision(
            "TX-BLOCK",
            ManualDecisionRequest(decision="BLOCK", reason="Confirmed fraud"),
            build_request(),
            db=db,
            current_user=SimpleNamespace(username="investigator"),
        )
    )

    assert result.decision == "BLOCK"
    assert transaction.is_flagged is True
    assert transaction.is_blocked is True
    assert transaction.overall_risk_level == "HIGH"
    assert alert.status == "CLOSED"
    assert cooldown_query.updated_values == {"is_active": False}
    assert any(isinstance(obj, FeedbackEntry) for obj in db.added)


def test_update_thresholds_accepts_valid_values(monkeypatch):
    monkeypatch.setattr(
        main,
        "_live_thresholds",
        {
            "lgb_fraud_threshold": 0.55,
            "iso_anomaly_threshold": 0.55,
            "cooldown_days": 30,
        },
    )
    monkeypatch.setattr(
        main,
        "aml_system",
        SimpleNamespace(
            fraud_detector=SimpleNamespace(lgb_threshold=0.55, iso_threshold=0.55)
        ),
    )

    result = asyncio.run(
        main.update_thresholds(
            lgb_fraud_threshold=0.7,
            iso_anomaly_threshold=0.6,
            cooldown_days=14,
            current_user=SimpleNamespace(username="admin"),
        )
    )

    assert result["updated"] == {
        "lgb_fraud_threshold": 0.7,
        "iso_anomaly_threshold": 0.6,
        "cooldown_days": 14,
    }
    assert main._live_thresholds["cooldown_days"] == 14
    assert main.aml_system.fraud_detector.lgb_threshold == 0.7
    assert main.aml_system.fraud_detector.iso_threshold == 0.6


@pytest.mark.parametrize(
    "kwargs",
    [
        {"lgb_fraud_threshold": 1.5},
        {"iso_anomaly_threshold": 0.0},
        {"cooldown_days": 0},
    ],
)
def test_update_thresholds_rejects_invalid_values(monkeypatch, kwargs):
    monkeypatch.setattr(
        main,
        "_live_thresholds",
        {
            "lgb_fraud_threshold": 0.55,
            "iso_anomaly_threshold": 0.55,
            "cooldown_days": 30,
        },
    )
    monkeypatch.setattr(main, "aml_system", None)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            main.update_thresholds(
                current_user=SimpleNamespace(username="admin"),
                **kwargs,
            )
        )

    assert exc.value.status_code == 422
