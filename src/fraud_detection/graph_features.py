"""
graph_features.py — Extract 10 numeric graph features for a given account.

Each feature is computed with a single parameterised Cypher query.
Total query time is logged; if it exceeds 50 ms a warning is emitted.

Fail-open design: if Neo4j is unreachable, get_graph_features() returns
a zeroed feature dict so new accounts / offline scenarios don't break
the screening pipeline.
"""

import time
import logging
from typing import Dict, Any

from fraud_detection.graph_db import _run

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Zero-value fallback (returned when Neo4j is unreachable)
# ---------------------------------------------------------------------------

# Zimbabwe dual-currency exchange rate (ZWL per 1 USD)
# Used to normalise mixed-currency volumes to a single USD equivalent.
ZWL_USD_RATE = 28

ZEROED_FEATURES: Dict[str, Any] = {
    "degree_in":              0,
    "degree_out":             0,
    "unique_counterparties":  0,
    "shared_device_accounts": 0,
    "shared_ip_accounts":     0,
    "has_cycle":              False,
    "max_chain_depth":        0,
    "rapid_fan_in":           False,
    "total_volume_24h":       0.0,
    "volume_usd_24h":         0.0,
    "volume_zwl_24h":         0.0,
    "total_volume_24h_normalised_usd": 0.0,
    "graph_risk_score":       0.0,
}


# ---------------------------------------------------------------------------
# Individual Cypher queries
# ---------------------------------------------------------------------------

def _degree_in(account_id: str) -> int:
    """
    Number of incoming SENT transactions to this account.
    High degree_in with many sources is a smurfing signal.
    """
    rows = _run(
        "MATCH (:Account)-[t:SENT]->(a:Account {id: $id}) "
        "RETURN count(t) AS n",
        {"id": account_id},
    )
    return int(rows[0]["n"]) if rows else 0


def _degree_out(account_id: str) -> int:
    """
    Number of outgoing SENT transactions from this account.
    High degree_out may indicate layering / rapid dispersal.
    """
    rows = _run(
        "MATCH (a:Account {id: $id})-[t:SENT]->(:Account) "
        "RETURN count(t) AS n",
        {"id": account_id},
    )
    return int(rows[0]["n"]) if rows else 0


def _unique_counterparties(account_id: str) -> int:
    """
    Distinct accounts this account has transacted with (in or out).
    Many unique counterparties in a short window → dispersal typology.
    """
    rows = _run(
        """
        MATCH (a:Account {id: $id})-[:SENT]-(b:Account)
        RETURN count(DISTINCT b) AS n
        """,
        {"id": account_id},
    )
    return int(rows[0]["n"]) if rows else 0


def _shared_device_accounts(account_id: str) -> int:
    """
    Accounts sharing at least one device with this account.
    Shared device across many accounts is a SIM-swap / mule-network signal.
    """
    rows = _run(
        """
        MATCH (a:Account {id: $id})-[:USES_DEVICE]->(d:Device)<-[:USES_DEVICE]-(b:Account)
        WHERE b.id <> $id
        RETURN count(DISTINCT b) AS n
        """,
        {"id": account_id},
    )
    return int(rows[0]["n"]) if rows else 0


def _shared_ip_accounts(account_id: str) -> int:
    """
    Accounts sharing at least one IP address with this account.
    Same IP + multiple accounts → coordinated money-mule activity.
    """
    rows = _run(
        """
        MATCH (a:Account {id: $id})-[:USES_IP]->(ip:IPAddress)<-[:USES_IP]-(b:Account)
        WHERE b.id <> $id
        RETURN count(DISTINCT b) AS n
        """,
        {"id": account_id},
    )
    return int(rows[0]["n"]) if rows else 0


def _has_cycle(account_id: str) -> bool:
    """
    Detect round-trip / circular fund flow: A→B→...→A (2–6 hops).
    Classic layering / round-tripping AML typology.
    """
    rows = _run(
        """
        MATCH path = (a:Account {id: $id})-[:SENT*2..6]->(a)
        RETURN count(path) > 0 AS has_cycle
        """,
        {"id": account_id},
    )
    return bool(rows[0]["has_cycle"]) if rows else False


def _max_chain_depth(account_id: str) -> int:
    """
    Longest outgoing chain of SENT relationships starting from this account.
    Depth > 4 is the layering-chain detection threshold.
    """
    rows = _run(
        """
        MATCH path = (a:Account {id: $id})-[:SENT*1..10]->(b:Account)
        WHERE b.id <> $id
        RETURN length(path) AS depth
        ORDER BY depth DESC
        LIMIT 1
        """,
        {"id": account_id},
    )
    return int(rows[0]["depth"]) if rows else 0


def _rapid_fan_in(account_id: str) -> bool:
    """
    True when 5+ distinct senders transact to this account within 24 hours,
    OR structurally (degree-in >= 5) as a fallback for demo injections.
    """
    # Time-windowed check (24 hours)
    rows = _run(
        """
        MATCH (sender:Account)-[t:SENT]->(target:Account {id: $id})
        WHERE t.timestamp > datetime() - duration('P1D')
        WITH count(DISTINCT sender) AS sender_count
        WHERE sender_count >= 5
        RETURN sender_count
        """,
        {"id": account_id},
    )
    if rows and rows[0].get("sender_count", 0) >= 5:
        return True
    # Structural fallback: degree-in >= 5 regardless of timestamp
    rows2 = _run(
        "MATCH (:Account)-[:SENT]->(a:Account {id: $id}) "
        "RETURN count(*) AS n",
        {"id": account_id},
    )
    return bool(rows2 and rows2[0].get("n", 0) >= 5)


def _volume_by_currency_24h(account_id: str) -> Dict[str, float]:
    """
    Total amounts sent BY this account in the last 24 hours, grouped by
    currency.  Returns e.g. ``{"USD": 18500.0, "ZWL": 350000.0}``.

    Falls back to a single un-grouped sum (labelled ``USD``) if Neo4j
    does not store a ``currency`` property on the :SENT relationship.
    """
    rows = _run(
        """
        MATCH (a:Account {id: $id})-[t:SENT]->(:Account)
        WHERE t.timestamp > datetime() - duration('P1D')
        RETURN coalesce(t.currency, 'USD') AS currency,
               coalesce(sum(t.amount), 0.0) AS total
        """,
        {"id": account_id},
    )
    if not rows:
        return {}
    return {r["currency"]: float(r["total"]) for r in rows}


def _total_volume_24h(account_id: str) -> float:
    """
    Total **USD-normalised** volume sent BY this account in 24 hours.

    ZWL amounts are converted using the ZWL_USD_RATE so the composite
    risk score operates on a single consistent unit.
    """
    by_cur = _volume_by_currency_24h(account_id)
    total_usd = 0.0
    for cur, amt in by_cur.items():
        if cur in ("ZWL", "ZIG"):
            total_usd += amt / ZWL_USD_RATE
        else:
            total_usd += amt
    return round(total_usd, 2)


# ---------------------------------------------------------------------------
# Composite risk score
# ---------------------------------------------------------------------------

def _compute_risk_score(features: Dict[str, Any]) -> float:
    """
    Combine raw graph features into a single 0.0–1.0 composite score.
    Updated to enforce stronger penalties for structural money laundering patterns (layering, shared IDs)
    and utilize transaction volume as a strong risk multiplier to avoid false positives on zero-volume testing.
    """
    base_score = 0.0

    # Boolean flags (structural signals)
    if features["has_cycle"]:
        base_score += 0.50        # Round-trip
    if features["rapid_fan_in"]:
        base_score += 0.40        # Smurfing

    # Chain depth (layering)
    depth = features["max_chain_depth"]
    if depth >= 5:
        base_score += 0.60
    elif depth >= 3:
        base_score += 0.35

    # Shared infrastructure (mule network)
    if features["shared_device_accounts"] >= 3:
        base_score += 0.40
    elif features["shared_device_accounts"] >= 1:
        base_score += 0.15

    if features["shared_ip_accounts"] >= 3:
        base_score += 0.40
    elif features["shared_ip_accounts"] >= 1:
        base_score += 0.15

    # High counterparty count
    if features["unique_counterparties"] >= 20:
        base_score += 0.15
    elif features["unique_counterparties"] >= 10:
        base_score += 0.10
    elif features["unique_counterparties"] >= 5:
        base_score += 0.05

    # Volume Multiplier
    # Zero/negligible volume suppresses structural risks safely. 
    # High volume preserves or amplifies the base structural risk.
    vol = features["total_volume_24h"]
    multiplier = 0.2  # Extremely low volume heavily suppresses structural risk
    
    if vol >= 50_000:
        multiplier = 1.5  # Amplify risk for high volume
    elif vol >= 10_000:
        multiplier = 1.0  # Normal evaluation
    elif vol >= 1_000:
        multiplier = 0.8  # Slight suppression for lower volumes
    elif vol >= 100:
        multiplier = 0.5  # Moderate suppression

    # Final score calculation
    score = base_score * multiplier
    
    return round(min(score, 1.0), 4)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def get_graph_features(account_id: str) -> Dict[str, Any]:
    """
    Extract all 10 graph features for ``account_id``.

    Runs each Cypher query sequentially and logs total time.
    Returns ZEROED_FEATURES if Neo4j is unreachable (fail-open).

    Args:
        account_id: The account identifier (matches Account.id in Neo4j).

    Returns:
        Dict with keys: degree_in, degree_out, unique_counterparties,
        shared_device_accounts, shared_ip_accounts, has_cycle,
        max_chain_depth, rapid_fan_in, total_volume_24h, graph_risk_score.
    """
    t_start = time.perf_counter()

    try:
        by_cur = _volume_by_currency_24h(account_id)
        vol_usd = by_cur.get("USD", 0.0)
        vol_zwl = sum(v for k, v in by_cur.items() if k in ("ZWL", "ZIG"))
        normalised_usd = round(
            vol_usd + vol_zwl / ZWL_USD_RATE, 2
        )

        features: Dict[str, Any] = {
            "degree_in":              _degree_in(account_id),
            "degree_out":             _degree_out(account_id),
            "unique_counterparties":  _unique_counterparties(account_id),
            "shared_device_accounts": _shared_device_accounts(account_id),
            "shared_ip_accounts":     _shared_ip_accounts(account_id),
            "has_cycle":              _has_cycle(account_id),
            "max_chain_depth":        _max_chain_depth(account_id),
            "rapid_fan_in":           _rapid_fan_in(account_id),
            "total_volume_24h":       normalised_usd,  # backward compat
            "volume_usd_24h":         round(vol_usd, 2),
            "volume_zwl_24h":         round(vol_zwl, 2),
            "total_volume_24h_normalised_usd": normalised_usd,
        }
    except Exception as exc:
        logger.warning(
            "Graph feature extraction failed for %s: %s — using zeroed features",
            account_id, exc,
        )
        return dict(ZEROED_FEATURES)

    elapsed_ms = (time.perf_counter() - t_start) * 1000
    if elapsed_ms > 50:
        logger.warning(
            "⏱️  Graph feature extraction exceeded 50 ms (%.1f ms) for %s",
            elapsed_ms, account_id,
        )
    else:
        logger.debug(
            "Graph features for %s extracted in %.1f ms", account_id, elapsed_ms
        )

    # Compute composite score after all raw features are available
    features["graph_risk_score"] = _compute_risk_score(features)
    return features
