"""
retrain_from_feedback.py
------------------------
Standalone script to retrain the LightGBM fraud classifier using analyst
feedback accumulated in the feedback_entries database table.

Usage:
    python src/fraud_detection/retrain_from_feedback.py [--min-rows 20] [--dry-run]

Requirements:
    - data/aml_system.db must exist and contain feedback_entries rows
    - data/models/lightgbm_classifier.pkl must be a valid saved model
    - data/models/feature_engineer.pkl must be a valid saved feature engineer
    - data/raw/transactions.csv (base training data for augmentation)

What it does:
    1. Load analyst labels from feedback_entries (APPROVE→0, BLOCK→1)
    2. Join to full transaction records to reconstruct feature inputs
    3. Augment with the original training CSV so small feedback sets
       don't overfit
    4. Re-fit the existing LightGBMFraudClassifier on the merged dataset
    5. Save a timestamped backup and overwrite the active model file
"""

import argparse
import sys
import json
from pathlib import Path
from datetime import datetime

import joblib
import numpy as np
import pandas as pd
from sqlalchemy import create_engine, text

# ── Path setup ────────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent.parent  # project root
sys.path.insert(0, str(BASE_DIR / "src"))

from fraud_detection.lightgbm_classifier import LightGBMFraudClassifier
from fraud_detection.feature_engineering import FeatureEngineer

# ── Paths ─────────────────────────────────────────────────────────────────────
DB_PATH      = BASE_DIR / "data" / "aml_system.db"
MODELS_DIR   = BASE_DIR / "data" / "models"
MODEL_PATH   = MODELS_DIR / "lightgbm_classifier.pkl"
FE_PATH      = MODELS_DIR / "feature_engineer.pkl"
BASE_TXN_CSV = BASE_DIR / "data" / "raw" / "transactions.csv"


# ─────────────────────────────────────────────────────────────────────────────
def load_feedback(engine) -> pd.DataFrame:
    """Return analyst feedback joined with transaction details."""
    query = text("""
        SELECT
            fe.transaction_id,
            fe.customer_id,
            fe.label,
            fe.lgb_probability,
            fe.iso_score,
            fe.amount         AS fb_amount,
            fe.reviewed_by,
            fe.created_at,
            t.amount,
            t.currency,
            t.transaction_type,
            t.sender_country,
            t.receiver_country,
            t.timestamp,
            t.fraud_details
        FROM feedback_entries fe
        LEFT JOIN transactions t ON t.transaction_id = fe.transaction_id
        ORDER BY fe.created_at
    """)
    return pd.read_sql(query, engine)


def build_synthetic_customer(customer_id: str) -> dict:
    """Return a minimal customer profile matching the API's mock profile."""
    return {
        "customer_id": customer_id,
        "account_age_days": 365,
        "country": "ZW",
        "kyc_status": "complete",
        "risk_rating": "low",
    }


def reconstruct_transactions_df(fb: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Build transaction / customer DataFrames suitable for FeatureEngineer
    from feedback rows that have been joined to the transactions table.
    """
    # Prefer data from Transaction table; fall back to FeedbackEntry fields
    records = []
    for _, row in fb.iterrows():
        records.append({
            "transaction_id": row["transaction_id"],
            "customer_id":    row["customer_id"],
            "amount":         row["amount"] if pd.notna(row["amount"]) else row["fb_amount"],
            "currency":       row.get("currency", "USD") or "USD",
            "transaction_type": row.get("transaction_type", "transfer") or "transfer",
            "sender_country": row.get("sender_country", "ZW") or "ZW",
            "receiver_country": row.get("receiver_country", "ZW") or "ZW",
            "timestamp":      pd.to_datetime(row["timestamp"]) if pd.notna(row.get("timestamp")) else datetime.utcnow(),
            "is_fraud":       int(row["label"]),
        })

    txn_df = pd.DataFrame(records)

    # Build unique customer stub records
    cust_rows = [build_synthetic_customer(cid) for cid in txn_df["customer_id"].unique()]
    cust_df = pd.DataFrame(cust_rows)

    return txn_df, cust_df


def load_base_training_data() -> tuple[pd.DataFrame, pd.DataFrame] | tuple[None, None]:
    """Load the original training CSV (transactions.csv) for augmentation."""
    if not BASE_TXN_CSV.exists():
        print(f"  ⚠  Base CSV not found at {BASE_TXN_CSV}; skipping augmentation")
        return None, None

    print(f"  📂 Loading base training data from {BASE_TXN_CSV} …")
    df = pd.read_csv(BASE_TXN_CSV)

    if "timestamp" in df.columns:
        df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")

    # Derive is_fraud from available columns
    if "is_fraud" not in df.columns:
        for col in ("fraud_label", "label", "fraud"):
            if col in df.columns:
                df = df.rename(columns={col: "is_fraud"})
                break
        else:
            df["is_fraud"] = 0

    required = ["customer_id", "amount", "transaction_type", "sender_country",
                "receiver_country", "timestamp", "is_fraud"]
    for c in required:
        if c not in df.columns:
            df[c] = None

    cust_df = pd.DataFrame([
        build_synthetic_customer(cid) for cid in df["customer_id"].dropna().unique()
    ])

    print(f"     Base rows: {len(df):,}  |  fraud rate: {df['is_fraud'].mean():.2%}")
    return df, cust_df


# ─────────────────────────────────────────────────────────────────────────────
def retrain(min_rows: int = 20, dry_run: bool = False):
    print("\n" + "=" * 70)
    print("  RETRAIN LIGHTGBM FROM ANALYST FEEDBACK")
    print("=" * 70)

    # 1 ── Connect to DB ───────────────────────────────────────────────────────
    if not DB_PATH.exists():
        print(f"❌ Database not found: {DB_PATH}")
        sys.exit(1)

    engine = create_engine(f"sqlite:///{DB_PATH}", connect_args={"check_same_thread": False})
    print(f"\n✅ Connected to: {DB_PATH}")

    # 2 ── Load feedback ───────────────────────────────────────────────────────
    fb = load_feedback(engine)
    n_feedback = len(fb)
    n_classes  = fb["label"].nunique()

    print(f"\n📊 Feedback entries: {n_feedback}")
    print(f"   Labels: {fb['label'].value_counts().to_dict()}  "
          f"(0=legitimate, 1=fraud)")

    if n_feedback < min_rows:
        print(f"\n⏸  Need at least {min_rows} feedback rows to retrain "
              f"(have {n_feedback}). Exiting.")
        sys.exit(0)

    if n_classes < 2:
        print(f"\n⏸  Only one class present in feedback — cannot retrain yet.")
        sys.exit(0)

    # 3 ── Reconstruct feedback feature inputs ─────────────────────────────────
    print("\n🔧 Reconstructing feature inputs from feedback …")
    fb_txn_df, fb_cust_df = reconstruct_transactions_df(fb)

    # 4 ── Augment with base training data ─────────────────────────────────────
    base_txn_df, base_cust_df = load_base_training_data()

    if base_txn_df is not None:
        combined_txn = pd.concat([base_txn_df, fb_txn_df], ignore_index=True)
        combined_cust = pd.concat([base_cust_df, fb_cust_df], ignore_index=True).drop_duplicates("customer_id")
    else:
        combined_txn  = fb_txn_df
        combined_cust = fb_cust_df

    print(f"\n📐 Combined dataset: {len(combined_txn):,} rows "
          f"| fraud rate: {combined_txn['is_fraud'].mean():.2%}")

    # 5 ── Load feature engineer ───────────────────────────────────────────────
    if not FE_PATH.exists():
        print(f"❌ Feature engineer not found: {FE_PATH}")
        sys.exit(1)

    print(f"\n🗂  Loading feature engineer from {FE_PATH} …")
    feature_engineer: FeatureEngineer = joblib.load(FE_PATH)

    # Re-fit customer profiles on the combined dataset so feedback customers
    # get a proper profile.
    feature_engineer.fit(combined_txn, combined_cust)

    X = feature_engineer.transform(combined_txn, combined_cust)
    y = combined_txn["is_fraud"].values.astype(int)

    # Align lengths (transform may drop rows)
    if len(X) != len(y):
        min_len = min(len(X), len(y))
        X, y = X.iloc[:min_len], y[:min_len]

    print(f"\n   Feature matrix: {X.shape}"
          f"  |  fraud rate in final set: {y.mean():.2%}")

    # 6 ── Load existing model and retrain ──────────────────────────────────────
    if not MODEL_PATH.exists():
        print(f"❌ Existing model not found: {MODEL_PATH}")
        sys.exit(1)

    print(f"\n🤖 Loading existing LightGBM model from {MODEL_PATH} …")
    classifier: LightGBMFraudClassifier = LightGBMFraudClassifier.load(str(MODEL_PATH))

    print("\n🚀 Retraining …")

    if dry_run:
        print("  [DRY-RUN] — skipping actual training and save")
        return

    classifier.fit(X, y, handle_imbalance=True, validation_split=0.2)

    # 7 ── Backup + overwrite ──────────────────────────────────────────────────
    timestamp = datetime.utcnow().strftime("%Y%m%dT%H%M%S")
    backup_path = MODELS_DIR / f"lightgbm_classifier_backup_{timestamp}.pkl"

    print(f"\n💾 Saving backup → {backup_path}")
    import shutil
    shutil.copy2(MODEL_PATH, backup_path)

    print(f"💾 Overwriting active model → {MODEL_PATH}")
    classifier.save(str(MODEL_PATH))

    print("\n✅ Retraining complete!")
    print(f"   Backup:  {backup_path.name}")
    print(f"   Active:  {MODEL_PATH.name}")
    print(f"   Trained: {timestamp}")


# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Retrain LightGBM from analyst feedback")
    parser.add_argument("--min-rows", type=int, default=20,
                        help="Minimum feedback rows required to trigger retraining (default: 20)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Run all checks but skip actual training and saving")
    args = parser.parse_args()

    retrain(min_rows=args.min_rows, dry_run=args.dry_run)
