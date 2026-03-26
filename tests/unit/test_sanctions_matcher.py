import pandas as pd

from sanctions_screening.sanctions_matcher import SanctionsMatcher


def build_matcher():
    matcher = SanctionsMatcher(use_api=False)
    matcher.sanctions_list = pd.DataFrame(
        [
            {
                "entity_id": "E1",
                "name": "John Doe",
                "entity_type": "Individual",
                "nationality": "US",
                "list_name": "OFAC_SDN",
                "program": "SDN",
                "date_listed": "2024-01-01",
                "remarks": "Listed entity",
                "aliases": "Jon Doe;J. Doe",
                "date_of_birth": "1990-01-01",
                "national_id": "A123",
            },
            {
                "entity_id": "E2",
                "name": "Acme Holdings",
                "entity_type": "Entity",
                "nationality": "ZW",
                "list_name": "UN",
                "program": "UNSC",
                "date_listed": "2023-05-01",
                "remarks": "Corporate listing",
                "aliases": "",
                "date_of_birth": None,
                "national_id": None,
            },
        ]
    )
    matcher.sanctions_list["normalized_name"] = matcher.sanctions_list["name"].apply(
        matcher._normalize_name
    )
    matcher.sanctions_dict = {
        row["entity_id"]: row.to_dict() for _, row in matcher.sanctions_list.iterrows()
    }
    return matcher


def test_check_entity_returns_exact_match():
    matcher = build_matcher()

    result = matcher.check_entity("John Doe")

    assert result["is_match"] is True
    assert result["match_type"] == "EXACT"
    assert result["confidence"] == 100
    assert result["matched_entity_id"] == "E1"


def test_check_entity_returns_alias_match():
    matcher = build_matcher()

    result = matcher.check_entity("J. Doe")

    assert result["is_match"] is True
    assert result["match_type"] == "ALIAS"
    assert result["confidence"] == 95
    assert result["matched_alias"] == "J. Doe"


def test_check_entity_returns_no_match_for_unlisted_name():
    matcher = build_matcher()

    result = matcher.check_entity("Completely Legitimate Person")

    assert result["is_match"] is False
    assert result["match_type"] == "NO_MATCH"
    assert result["confidence"] == 0


def test_check_transaction_returns_receiver_hit_and_critical_risk():
    matcher = build_matcher()

    result = matcher.check_transaction(
        sender_name="Normal Sender",
        receiver_name="John Doe",
        sender_country="ZW",
        receiver_country="US",
    )

    assert result["transaction_sanctioned"] is True
    assert result["sender_check"]["is_match"] is False
    assert result["receiver_check"]["is_match"] is True
    assert result["overall_confidence"] == 100
    assert result["risk_level"] == "CRITICAL"
