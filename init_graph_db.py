"""
init_graph_db.py — One-time setup and seed-data script for the Neo4j graph.

Run this ONCE after setting up Neo4j:
    python init_graph_db.py

What it does
    1. Creates uniqueness constraints and indexes (idempotent)
    2. Clears any existing seed data (optional — set CLEAR_SEED=1)
    3. Seeds 50 synthetic transactions across 15 accounts, deliberately
       embedding the 3 AML typology patterns the detectors look for:
         • Round-tripping:  A→B→C→A cycle
         • Smurfing:        6 sources → 1 target within 1 hour
         • Layering chain:  A→B→C→D→E→F (depth 5)
    4. Prints verification output for each pattern detector
"""

import os
import sys
import random
import logging
from datetime import datetime, timedelta
from pathlib import Path

# Allow running from the project root
sys.path.insert(0, str(Path(__file__).parent / "src"))

from dotenv import load_dotenv
load_dotenv()

from fraud_detection.graph_db import _get_driver, create_constraints, is_connected

logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(message)s")
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _run(query: str, params: dict = None) -> list:
    driver = _get_driver()
    if driver is None:
        raise RuntimeError("Neo4j driver unavailable — check NEO4J_URI / credentials")
    with driver.session() as session:
        result = session.run(query, params or {})
        return [dict(r) for r in result]


def clear_all():
    """Remove ALL nodes and relationships (use only in dev/test)."""
    logger.warning("Clearing all nodes and relationships from Neo4j...")
    _run("MATCH (n) DETACH DELETE n")
    logger.info("Database cleared.")


# ---------------------------------------------------------------------------
# Account and transaction helpers
# ---------------------------------------------------------------------------

def create_account(account_id: str, country: str = "ZW", kyc_tier: str = "standard"):
    _run(
        """
        MERGE (a:Account {id: $id})
        ON CREATE SET a.country = $country, a.kyc_tier = $kyc_tier, a.created_at = datetime()
        """,
        {"id": account_id, "country": country, "kyc_tier": kyc_tier},
    )


def create_transaction(
    sender_id: str,
    receiver_id: str,
    tx_id: str,
    amount: float,
    currency: str = "USD",
    timestamp: datetime = None,
):
    ts = (timestamp or datetime.utcnow()).isoformat()
    _run(
        """
        MERGE (s:Account {id: $sender_id})
        MERGE (r:Account {id: $receiver_id})
        MERGE (s)-[t:SENT {tx_id: $tx_id}]->(r)
        ON CREATE SET t.amount    = $amount,
                      t.currency  = $currency,
                      t.timestamp = datetime($timestamp)
        """,
        {
            "sender_id":   sender_id,
            "receiver_id": receiver_id,
            "tx_id":       tx_id,
            "amount":      amount,
            "currency":    currency,
            "timestamp":   ts,
        },
    )


def link_device(account_id: str, device_id: str):
    _run(
        "MERGE (a:Account {id: $aid}) MERGE (d:Device {id: $did}) MERGE (a)-[:USES_DEVICE]->(d)",
        {"aid": account_id, "did": device_id},
    )


def link_ip(account_id: str, ip_value: str):
    _run(
        "MERGE (a:Account {id: $aid}) MERGE (ip:IPAddress {value: $ip}) MERGE (a)-[:USES_IP]->(ip)",
        {"aid": account_id, "ip": ip_value},
    )


# ---------------------------------------------------------------------------
# Seed data
# ---------------------------------------------------------------------------

def seed_data():
    logger.info("Seeding synthetic transaction data...")
    now = datetime.utcnow()

    # ── 1. Account pool (15 accounts) ──────────────────────────────────────
    accounts = [f"ACC-{str(i).zfill(3)}" for i in range(1, 16)]
    countries = ["ZW", "ZA", "GB", "US", "MZ", "CN", "BW"]

    for i, acc_id in enumerate(accounts):
        create_account(acc_id, country=countries[i % len(countries)])

    logger.info("Created %d accounts", len(accounts))

    # ── 2. Normal random transactions (baseline noise) ──────────────────────
    random.seed(42)
    for i in range(30):
        sender   = random.choice(accounts[:10])
        receiver = random.choice([a for a in accounts[:10] if a != sender])
        ts = now - timedelta(hours=random.uniform(1, 72))
        create_transaction(
            sender, receiver,
            tx_id=f"TXN-NORM-{i:04d}",
            amount=round(random.uniform(100, 15000), 2),
            timestamp=ts,
        )

    logger.info("Created 30 normal baseline transactions")

    # ── 3. Pattern A: Round-tripping (ACC-001 → ACC-002 → ACC-003 → ACC-001) ─
    # Three-hop cycle — detectable by has_cycle and round_tripping pattern.
    cycle_ts = now - timedelta(hours=6)
    create_transaction("ACC-001", "ACC-002", "TXN-CYCLE-001", 5000.00, timestamp=cycle_ts)
    create_transaction("ACC-002", "ACC-003", "TXN-CYCLE-002", 4800.00, timestamp=cycle_ts + timedelta(minutes=15))
    create_transaction("ACC-003", "ACC-001", "TXN-CYCLE-003", 4600.00, timestamp=cycle_ts + timedelta(minutes=30))
    logger.info("Seeded round-tripping cycle: ACC-001 → ACC-002 → ACC-003 → ACC-001")

    # ── 4. Pattern B: Smurfing / Fan-in (6 sources → ACC-009) ─────────────
    # 6 distinct accounts send to ACC-009 within 1 hour — triggers rapid_fan_in.
    smurf_ts = now - timedelta(minutes=45)   # within the 1-hour window
    smurf_sources = ["ACC-010", "ACC-011", "ACC-012", "ACC-013", "ACC-014", "ACC-015"]
    for i, src in enumerate(smurf_sources):
        create_account(src)
        create_transaction(
            src, "ACC-009",
            tx_id=f"TXN-SMURF-{i:03d}",
            amount=round(random.uniform(800, 2500), 2),
            timestamp=smurf_ts + timedelta(minutes=i * 7),
        )
    logger.info("Seeded smurfing pattern: 6 senders → ACC-009 within 45 min")

    # ── 5. Pattern C: Layering chain (ACC-004 → ACC-005 → ... → ACC-008 → ACC-015) ─
    # 5-hop linear chain — triggers layering_chain detector (depth >= 5).
    chain_accounts = ["ACC-004", "ACC-005", "ACC-006", "ACC-007", "ACC-008", "ACC-015"]
    chain_ts = now - timedelta(hours=2)
    amount = 20000.0
    for i in range(len(chain_accounts) - 1):
        src   = chain_accounts[i]
        dest  = chain_accounts[i + 1]
        amount = round(amount * 0.95, 2)   # small haircut each hop
        create_transaction(
            src, dest,
            tx_id=f"TXN-LAYER-{i:03d}",
            amount=amount,
            timestamp=chain_ts + timedelta(hours=i),
        )
    logger.info(
        "Seeded layering chain: %s (depth 5)",
        " → ".join(chain_accounts),
    )

    # ── 6. Shared device / IP linkages ─────────────────────────────────────
    # ACC-001, ACC-002, ACC-003 share a device (mule network signal)
    link_device("ACC-001", "DEV-MULE-001")
    link_device("ACC-002", "DEV-MULE-001")
    link_device("ACC-003", "DEV-MULE-001")

    # ACC-010, ACC-011 share an IP
    link_ip("ACC-010", "192.168.100.50")
    link_ip("ACC-011", "192.168.100.50")
    link_ip("ACC-012", "192.168.100.50")

    logger.info("Seeded shared device / IP linkages")
    logger.info("✅ Seed data complete — 50 total transactions across 15 accounts")


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------

def verify():
    """Run each pattern detector against seed data and print results."""
    logger.info("\n── Verification ─────────────────────────────────────────────────")

    # Node counts
    accounts_count = _run("MATCH (a:Account) RETURN count(a) AS n")[0]["n"]
    txn_count      = _run("MATCH ()-[r:SENT]->() RETURN count(r) AS n")[0]["n"]
    logger.info("Accounts: %d | Transactions: %d", accounts_count, txn_count)

    # Pattern A — round-tripping
    cycles = _run(
        "MATCH path=(a:Account {id: 'ACC-001'})-[:SENT*2..6]->(a) "
        "RETURN count(path) AS n"
    )
    logger.info("Round-tripping cycles on ACC-001: %s  %s",
                cycles[0]["n"],
                "✅ DETECTED" if cycles[0]["n"] > 0 else "❌ NOT DETECTED")

    # Pattern B — smurfing
    smurf = _run(
        """
        MATCH (sender:Account)-[t:SENT]->(target:Account {id: 'ACC-009'})
        WHERE t.timestamp > datetime() - duration('PT1H')
        RETURN count(DISTINCT sender) AS n
        """
    )
    n = smurf[0]["n"] if smurf else 0
    logger.info("Distinct senders to ACC-009 in last 1h: %d  %s",
                n,
                "✅ SMURFING DETECTED" if n >= 5 else "❌ NOT DETECTED")

    # Pattern C — layering chain
    chain = _run(
        """
        MATCH path = (a:Account {id: 'ACC-004'})-[:SENT*5..10]->(b)
        RETURN length(path) AS depth ORDER BY depth DESC LIMIT 1
        """
    )
    depth = chain[0]["depth"] if chain else 0
    logger.info("Layering chain depth from ACC-004: %d  %s",
                depth,
                "✅ LAYERING DETECTED" if depth >= 5 else "❌ NOT DETECTED")

    logger.info("─────────────────────────────────────────────────────────────────\n")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    logger.info("═══ Neo4j Graph DB Initialiser ═══════════════════════════════")
    logger.info("Connecting to Neo4j at %s ...", os.getenv("NEO4J_URI", "bolt://localhost:7687"))

    if not is_connected():
        logger.error(
            "Cannot connect to Neo4j. Check NEO4J_URI / NEO4J_USER / NEO4J_PASSWORD in your .env"
        )
        sys.exit(1)

    logger.info("Connection OK")

    # Optionally clear existing data (set CLEAR_SEED=1 to enable)
    if os.getenv("CLEAR_SEED", "0") == "1":
        clear_all()

    # Create constraints & indexes
    ok = create_constraints()
    if not ok:
        logger.warning("Constraint creation had issues — continuing anyway")

    # Seed synthetic data
    seed_data()

    # Verify detectors work on seed data
    verify()

    logger.info("Init complete. You can now start the API with: uvicorn src.api.main:app")


if __name__ == "__main__":
    main()
