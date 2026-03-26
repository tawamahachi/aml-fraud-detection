import pandas as pd
import pytest

from fraud_detection.feature_engineering import FeatureEngineer


def test_normalize_customers_derives_missing_fields():
    customers = pd.DataFrame([{"customer_id": "C1", "risk_score": 0.85}])

    normalized = FeatureEngineer._normalize_customers(customers)

    assert str(normalized.loc[0, "risk_rating"]) == "high"
    assert normalized.loc[0, "kyc_status"] == "complete"
    assert normalized.loc[0, "country"] == "ZW"
    assert normalized.loc[0, "account_age_days"] == 365


def test_transform_generates_amount_velocity_and_risk_features():
    engineer = FeatureEngineer()
    engineer.customer_profiles["C1"] = {"avg_amount": 1000}

    transactions = pd.DataFrame(
        [
            {
                "transaction_id": "T1",
                "customer_id": "C1",
                "amount": 500,
                "currency": "USD",
                "timestamp": "2026-03-26T09:00:00",
                "transaction_type": "ecocash_transfer",
                "sender_country": "ZW",
                "receiver_country": "ZW",
            },
            {
                "transaction_id": "T2",
                "customer_id": "C1",
                "amount": 9500,
                "currency": "USD",
                "timestamp": "2026-03-26T09:20:00",
                "transaction_type": "wire_transfer",
                "sender_country": "ZW",
                "receiver_country": "IR",
            },
        ]
    )
    customers = pd.DataFrame([{"customer_id": "C1"}])

    transformed = engineer.transform(transactions, customers).reset_index(drop=True)
    second_row = transformed.iloc[1]

    assert second_row["is_structured"] == 1
    assert second_row["is_rapid_sequence"] == 1
    assert second_row["txn_count_1h"] == 1
    assert second_row["receiver_is_high_risk"] == 1
    assert second_row["is_wire_transfer"] == 1
    assert second_row["amount_usd"] == 9500
    assert second_row["amount_to_customer_avg_ratio"] == pytest.approx(9.5)
