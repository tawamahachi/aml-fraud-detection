from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from fraud_detection.hybrid_predictor import HybridFraudDetector


class DummyFeatureEngineer:
    def __init__(self, features):
        self.customer_profiles = {}
        self._features = features

    def transform(self, transaction_df, customer_df):
        return self._features.copy()


def test_predict_single_uses_mocked_models_and_history_branch():
    detector = HybridFraudDetector.__new__(HybridFraudDetector)
    detector.iso_threshold = 0.5
    detector.lgb_threshold = 0.5
    detector.use_ensemble = False
    detector.feature_engineer = DummyFeatureEngineer(
        pd.DataFrame([{"iso_feature": 0.0, "lgb_feature": 0.0}])
    )
    detector.iso_detector = SimpleNamespace(
        feature_names=["iso_feature"],
        predict=lambda _: (np.array([0]), np.array([0.1])),
    )
    detector.lgb_classifier = SimpleNamespace(
        feature_names=["lgb_feature"],
        predict_proba=lambda _: np.array([0.9]),
    )

    transaction = {
        "transaction_id": "TX-1",
        "customer_id": "C1",
        "amount": 100,
        "currency": "USD",
        "transaction_type": "ecocash_transfer",
        "sender_country": "ZW",
        "receiver_country": "ZW",
        "timestamp": "2026-03-26T10:00:00",
    }
    customer = {"customer_id": "C1"}
    history = [
        {
            "transaction_id": "TX-0",
            "customer_id": "C1",
            "amount": 50,
            "currency": "USD",
            "transaction_type": "ecocash_transfer",
            "sender_country": "ZW",
            "receiver_country": "ZW",
            "timestamp": "2026-03-26T09:00:00",
        }
    ]

    result = detector.predict_single(transaction, customer, transaction_history=history)

    assert result["is_fraud"] is True
    assert result["risk_level"] == "HIGH"
    assert result["models_agree"] is False
    assert result["fraud_patterns"][0]["code"] == "AI_ANOMALY"
    assert detector.feature_engineer.customer_profiles["C1"]["txn_count"] == 1


@pytest.mark.parametrize(
    ("iso_score", "lgb_prob", "expected"),
    [
        (0.9, 0.8, (True, "HIGH")),
        (0.1, 0.2, (False, "LOW")),
        (0.8, 0.4, (False, "MEDIUM")),
    ],
)
def test_ensemble_decision_covers_agree_and_disagree_branches(
    iso_score, lgb_prob, expected
):
    detector = HybridFraudDetector.__new__(HybridFraudDetector)
    detector.iso_threshold = 0.5
    detector.lgb_threshold = 0.5

    is_fraud, _, risk_level = detector._ensemble_decision(iso_score, lgb_prob)

    assert (is_fraud, risk_level) == expected
