import pytest

from sanctions_screening.integrated_screening import IntegratedAMLSystem


@pytest.mark.parametrize(
    ("transaction", "expected_suspicious", "expected_risk"),
    [
        (
            {"amount": 9500, "currency": "USD", "receiver_country": "ZW"},
            True,
            "HIGH",
        ),
        (
            {"amount": 25000, "currency": "USD", "receiver_country": "ZW"},
            True,
            "HIGH",
        ),
        (
            {"amount": 16000, "currency": "USD", "receiver_country": "ZW"},
            True,
            "MEDIUM",
        ),
        (
            {"amount": 100, "currency": "USD", "receiver_country": "IR"},
            True,
            "HIGH",
        ),
        (
            {"amount": 100, "currency": "USD", "receiver_country": "ZW"},
            False,
            "LOW",
        ),
    ],
)
def test_check_rule_based_fraud_covers_all_branches(
    transaction, expected_suspicious, expected_risk
):
    system = IntegratedAMLSystem.__new__(IntegratedAMLSystem)

    result = system._check_rule_based_fraud(transaction, customer={})

    assert result["is_suspicious"] is expected_suspicious
    assert result["risk_level"] == expected_risk


def test_combine_results_blocks_sanctioned_transaction_and_collects_matches():
    system = IntegratedAMLSystem.__new__(IntegratedAMLSystem)
    fraud_result = {
        "is_fraud": True,
        "confidence": 0.65,
        "risk_level": "HIGH",
        "isolation_forest_score": 0.7,
        "lightgbm_probability": 0.8,
        "rule_triggered": True,
        "fraud_patterns": [{"code": "STRUCTURING"}],
    }
    sanctions_result = {
        "transaction_sanctioned": True,
        "overall_confidence": 100,
        "risk_level": "CRITICAL",
        "sender_check": {"is_match": False, "match_type": "NO_MATCH"},
        "receiver_check": {
            "is_match": True,
            "match_type": "EXACT",
            "matched_name": "John Doe",
        },
    }
    transaction = {
        "transaction_id": "TX-1",
        "timestamp": "2026-03-26T10:00:00",
        "amount": 9500,
        "currency": "USD",
        "sender_country": "ZW",
        "receiver_country": "IR",
    }

    combined = system._combine_results(fraud_result, sanctions_result, transaction)

    assert combined["is_blocked"] is True
    assert combined["is_flagged"] is True
    assert combined["overall_risk_level"] == "CRITICAL"
    assert combined["priority_tier"] == "CRITICAL"
    assert combined["matched_entities"][0]["party"] == "Receiver"
    assert any("BLOCK TRANSACTION" in action for action in combined["actions"])
    assert combined["explanations"]


def test_combine_results_keeps_low_risk_non_sanctioned_transaction_unflagged():
    system = IntegratedAMLSystem.__new__(IntegratedAMLSystem)
    fraud_result = {
        "is_fraud": False,
        "confidence": 0.1,
        "risk_level": "LOW",
        "isolation_forest_score": 0.1,
        "lightgbm_probability": 0.05,
        "rule_triggered": False,
        "fraud_patterns": [],
    }
    sanctions_result = {
        "transaction_sanctioned": False,
        "overall_confidence": 0,
        "risk_level": "CLEAR",
        "sender_check": {"is_match": False, "match_type": "NO_MATCH"},
        "receiver_check": {"is_match": False, "match_type": "NO_MATCH"},
    }
    transaction = {
        "transaction_id": "TX-2",
        "timestamp": "2026-03-26T11:00:00",
        "amount": 100,
        "currency": "USD",
        "sender_country": "ZW",
        "receiver_country": "ZW",
    }

    combined = system._combine_results(fraud_result, sanctions_result, transaction)

    assert combined["is_blocked"] is False
    assert combined["is_flagged"] is False
    assert combined["overall_risk_level"] == "LOW"
    assert combined["actions"] == ["✅ Process transaction normally"]
