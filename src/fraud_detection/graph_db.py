"""
graph_db.py — Neo4j connection and graph management for AML Sentinel.

Provides a singleton driver, node/relationship upsert functions, and
subgraph queries.  All Cypher uses parameterised statements (no string
formatting) to prevent injection.

Fail-open design: every public function catches Neo4j driver exceptions
and returns None / empty structures so the screening pipeline keeps
running if the graph database is unreachable.
"""

import os
import time
import logging
from typing import Any, Dict, List, Optional
from pathlib import Path

# Load .env from the project root so NEO4J_* vars are available
# whether this module is imported by the API or a standalone script.
try:
    from dotenv import load_dotenv
    # Walk up from src/fraud_detection/ to project root
    _env_path = Path(__file__).resolve().parent.parent.parent / ".env"
    load_dotenv(dotenv_path=_env_path, override=False)
except ImportError:
    pass  # python-dotenv not installed — rely on real env vars


logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Lazy import — only fail at call-time, not at module-import time.
# This means the API boots even without neo4j installed or reachable.
# ---------------------------------------------------------------------------
_neo4j_available = False
try:
    from neo4j import GraphDatabase, basic_auth
    _neo4j_available = True
except ImportError:
    logger.warning("neo4j driver not installed — graph features disabled")


# ---------------------------------------------------------------------------
# Singleton driver
# ---------------------------------------------------------------------------

_driver = None


def _get_driver():
    """Return the shared Neo4j driver, creating it on first call."""
    global _driver
    if _driver is not None:
        return _driver

    if not _neo4j_available:
        return None

    uri      = os.getenv("NEO4J_URI",      "bolt://localhost:7687")
    user     = os.getenv("NEO4J_USER",     "neo4j")
    password = os.getenv("NEO4J_PASSWORD", "password")

    try:
        drv = GraphDatabase.driver(uri, auth=basic_auth(user, password))
        # Verify connectivity before accepting the driver
        drv.verify_connectivity()
        _driver = drv
        logger.info("Neo4j driver connected  ->  %s", uri)
    except Exception as exc:
        logger.warning("Neo4j unreachable (%s) — graph features disabled", exc)
        _driver = None

    return _driver


def reconnect() -> bool:
    """
    Force-close any stale driver and attempt a fresh connection.
    Returns True if the new connection succeeds, False otherwise.
    Called by the background retry task in main.py.
    """
    global _driver
    # Close the stale driver first (ignore errors)
    if _driver is not None:
        try:
            _driver.close()
        except Exception:
            pass
        _driver = None
    # Attempt fresh connect
    drv = _get_driver()
    if drv is not None:
        logger.info("Neo4j reconnect: SUCCESS")
        return True
    logger.warning("Neo4j reconnect: FAILED — will retry later")
    return False


def close():
    """Gracefully shut down the Neo4j driver (call on app shutdown)."""
    global _driver
    if _driver:
        try:
            _driver.close()
        except Exception:
            pass
        _driver = None
        logger.info("Neo4j driver closed")


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _run(query: str, params: Dict[str, Any] = None) -> Optional[List[Dict]]:
    """
    Execute a Cypher query and return all result records as a list of dicts.
    Returns None if Neo4j is unreachable, letting callers default gracefully.
    """
    driver = _get_driver()
    if driver is None:
        return None

    params = params or {}
    t0 = time.perf_counter()
    try:
        with driver.session() as session:
            result = session.run(query, params)
            records = [dict(r) for r in result]
        elapsed_ms = (time.perf_counter() - t0) * 1000
        if elapsed_ms > 50:
            logger.warning("⏱️  Slow Cypher query (%.1f ms): %.120s", elapsed_ms, query.strip())
        return records
    except Exception as exc:
        logger.error("Neo4j query error: %s | query: %.80s", exc, query.strip())
        return None


# ---------------------------------------------------------------------------
# Schema initialisation (called once by init_graph_db.py)
# ---------------------------------------------------------------------------

def create_constraints() -> bool:
    """
    Create uniqueness constraints and indexes.
    Idempotent — safe to call multiple times.
    """
    driver = _get_driver()
    if driver is None:
        return False

    statements = [
        # Uniqueness constraints (also create an index automatically)
        "CREATE CONSTRAINT account_id_unique IF NOT EXISTS "
        "FOR (a:Account) REQUIRE a.id IS UNIQUE",

        "CREATE CONSTRAINT device_id_unique IF NOT EXISTS "
        "FOR (d:Device) REQUIRE d.id IS UNIQUE",

        "CREATE CONSTRAINT ip_value_unique IF NOT EXISTS "
        "FOR (ip:IPAddress) REQUIRE ip.value IS UNIQUE",

        # Composite index on SENT.timestamp for time-window queries
        "CREATE INDEX sent_timestamp IF NOT EXISTS "
        "FOR ()-[r:SENT]-() ON (r.timestamp)",
    ]

    try:
        with driver.session() as session:
            for stmt in statements:
                session.run(stmt)
        logger.info("✅ Neo4j constraints and indexes created")
        return True
    except Exception as exc:
        logger.error("Failed to create constraints: %s", exc)
        return False


# ---------------------------------------------------------------------------
# Node / relationship upserts
# ---------------------------------------------------------------------------

def upsert_transaction(tx_data: Dict[str, Any]) -> bool:
    """
    Add or update a transaction in the graph after screening completes.

    Creates:
      - (Account {id: sender}) -[:SENT {amount, currency, timestamp, tx_id}]->
        (Account {id: receiver})
    Also sets kyc_tier, country, created_at on Account nodes if provided.

    Uses MERGE so re-submitting the same tx_id is idempotent.

    Args:
        tx_data: dict with keys:
            sender_id  (str)
            receiver_id (str)
            transaction_id (str)
            amount (float)
            currency (str)
            timestamp (str | datetime)
            sender_country (str, optional)
            receiver_country (str, optional)
            sender_kyc (str, optional)
            device_id (str, optional)
            ip_address (str, optional)

    Returns:
        True on success, False on failure (fail-open).
    """
    # Upsert both Account nodes + the SENT relationship
    cypher = """
    // Upsert sender account
    MERGE (sender:Account {id: $sender_id})
    ON CREATE SET
        sender.kyc_tier   = $sender_kyc,
        sender.country    = $sender_country,
        sender.created_at = datetime()
    ON MATCH SET
        sender.country    = CASE WHEN $sender_country IS NOT NULL
                                 THEN $sender_country ELSE sender.country END

    // Upsert receiver account
    MERGE (receiver:Account {id: $receiver_id})
    ON CREATE SET
        receiver.country    = $receiver_country,
        receiver.created_at = datetime()
    ON MATCH SET
        receiver.country    = CASE WHEN $receiver_country IS NOT NULL
                                   THEN $receiver_country ELSE receiver.country END

    // Merge the SENT relationship keyed on tx_id to stay idempotent
    MERGE (sender)-[r:SENT {tx_id: $tx_id}]->(receiver)
    ON CREATE SET
        r.amount    = $amount,
        r.currency  = $currency,
        r.timestamp = datetime($timestamp)
    """

    params = {
        "sender_id":       str(tx_data.get("sender_id") or tx_data.get("customer_id", "UNKNOWN")),
        "receiver_id":     str(tx_data.get("receiver_id", "UNKNOWN")),
        "tx_id":           str(tx_data.get("transaction_id", "")),
        "amount":          float(tx_data.get("amount", 0)),
        "currency":        str(tx_data.get("currency", "USD")),
        "timestamp":       str(tx_data.get("timestamp", "")),
        "sender_country":  tx_data.get("sender_country"),
        "receiver_country": tx_data.get("receiver_country"),
        "sender_kyc":      tx_data.get("sender_kyc", "unknown"),
    }

    result = _run(cypher, params)
    if result is None:
        return False

    # Optionally link device and IP nodes
    device_id  = tx_data.get("device_id")
    ip_address = tx_data.get("ip_address")

    if device_id:
        upsert_device(params["sender_id"], device_id)
    if ip_address:
        upsert_ip(params["sender_id"], ip_address)

    return True


def upsert_device(account_id: str, device_id: str) -> bool:
    """Link an Account to a Device node (USES_DEVICE relationship)."""
    cypher = """
    MERGE (a:Account {id: $account_id})
    MERGE (d:Device  {id: $device_id})
    MERGE (a)-[:USES_DEVICE]->(d)
    """
    result = _run(cypher, {"account_id": account_id, "device_id": device_id})
    return result is not None


def upsert_ip(account_id: str, ip_value: str) -> bool:
    """Link an Account to an IPAddress node (USES_IP relationship)."""
    cypher = """
    MERGE (a:Account    {id: $account_id})
    MERGE (ip:IPAddress {value: $ip_value})
    MERGE (a)-[:USES_IP]->(ip)
    """
    result = _run(cypher, {"account_id": account_id, "ip_value": ip_value})
    return result is not None


# ---------------------------------------------------------------------------
# Subgraph query (for frontend D3 visualization)
# ---------------------------------------------------------------------------

def get_account_subgraph(account_id: str, depth: int = 2) -> Optional[Dict]:
    """
    Return nodes and edges within `depth` hops of `account_id`.

    Format is D3.js-compatible:
        {
            "nodes": [{"id": ..., "type": ..., "label": ..., "country": ...}],
            "links": [{"source": ..., "target": ..., "amount": ..., "tx_id": ...}]
        }

    Returns None if Neo4j is unreachable (fail-open).
    """
    # Clamp depth to prevent runaway queries
    depth = min(max(int(depth), 1), 4)

    # Fetch SENT relationships within depth hops
    # NOTE: Cypher does NOT support parameterised variable-length paths,
    # so we interpolate `depth` directly (safe — already clamped to 1-4).
    cypher_txn = f"""
    MATCH path = (a:Account {{id: $account_id}})-[:SENT*1..{depth}]-(b:Account)
    UNWIND relationships(path) AS r
    WITH startNode(r) AS src, endNode(r) AS tgt, r
    RETURN DISTINCT
        src.id         AS source_id,
        src.country    AS source_country,
        tgt.id         AS target_id,
        tgt.country    AS target_country,
        r.amount       AS amount,
        r.currency     AS currency,
        r.tx_id        AS tx_id,
        r.timestamp    AS timestamp
    LIMIT 200
    """

    # Fetch device linkages
    cypher_dev = f"""
    MATCH (a:Account {{id: $account_id}})-[:SENT*0..{depth}]-(b:Account)
    MATCH (b)-[:USES_DEVICE]->(d:Device)
    RETURN DISTINCT b.id AS account_id, d.id AS device_id
    LIMIT 50
    """

    # Fetch IP linkages
    cypher_ip = f"""
    MATCH (a:Account {{id: $account_id}})-[:SENT*0..{depth}]-(b:Account)
    MATCH (b)-[:USES_IP]->(ip:IPAddress)
    RETURN DISTINCT b.id AS account_id, ip.value AS ip_value
    LIMIT 50
    """

    params = {"account_id": account_id}

    rows_txn = _run(cypher_txn, params) or []
    rows_dev = _run(cypher_dev, params) or []
    rows_ip  = _run(cypher_ip,  params) or []

    # Build node and link sets
    node_map: Dict[str, Dict] = {}
    links: List[Dict] = []

    def _add_account(node_id: str, country: str = None):
        if node_id not in node_map:
            node_map[node_id] = {
                "id":      node_id,
                "type":    "account",
                "label":   node_id,
                "country": country,
            }

    for row in rows_txn:
        _add_account(row["source_id"], row.get("source_country"))
        _add_account(row["target_id"], row.get("target_country"))
        links.append({
            "source":    row["source_id"],
            "target":    row["target_id"],
            "amount":    row.get("amount", 0),
            "currency":  row.get("currency", "USD"),
            "tx_id":     row.get("tx_id", ""),
            "timestamp": str(row.get("timestamp", "")),
            "type":      "SENT",
        })

    for row in rows_dev:
        dev_id = f"DEV:{row['device_id']}"
        if dev_id not in node_map:
            node_map[dev_id] = {"id": dev_id, "type": "device", "label": row["device_id"]}
        links.append({"source": row["account_id"], "target": dev_id, "type": "USES_DEVICE"})

    for row in rows_ip:
        ip_id = f"IP:{row['ip_value']}"
        if ip_id not in node_map:
            node_map[ip_id] = {"id": ip_id, "type": "ip", "label": row["ip_value"]}
        links.append({"source": row["account_id"], "target": ip_id, "type": "USES_IP"})

    return {"nodes": list(node_map.values()), "links": links}


# ---------------------------------------------------------------------------
# Connectivity check (used by /health endpoint)
# ---------------------------------------------------------------------------

def is_connected() -> bool:
    """
    Return True if the Neo4j driver is available and responsive.

    If the connectivity check fails, the stale driver is cleared so that
    the next call to _get_driver() (or reconnect()) creates a fresh one
    instead of re-using a dead TCP connection.
    """
    global _driver
    driver = _get_driver()
    if driver is None:
        return False
    try:
        driver.verify_connectivity()
        return True
    except Exception as exc:
        logger.warning("Neo4j connectivity check failed (%s) — clearing stale driver", exc)
        # Reset so the next _get_driver() call creates a fresh connection
        try:
            driver.close()
        except Exception:
            pass
        _driver = None
        return False
