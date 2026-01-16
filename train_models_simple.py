"""
Simple Training Script
Train both models with your real PIX data + synthetic data
"""

import pandas as pd
import sys
import shutil
import os

# Add src to path
sys.path.append('src')

print("\n" + "="*70)
print("FRAUD DETECTION MODEL TRAINING")
print("Real PIX Data + Synthetic Data")
print("="*70)

# Step 1: Verify data files exist
print("\n[*] Checking data files...")

real_txn = 'data/raw/real_transactions_processed.csv'
real_cust = 'data/raw/real_customers_processed.csv'
synth_txn = 'data/raw/synthetic_transactions.csv'
synth_cust = 'data/raw/synthetic_customers.csv'

if not os.path.exists(real_txn):
    print(f"\n[ERROR] Real transaction data not found: {real_txn}")
    print("Run preprocessing first:")
    print("  cd src/utils && python preprocess_real_data.py")
    sys.exit(1)

if not os.path.exists(synth_txn):
    print(f"\n[ERROR] Synthetic transaction data not found: {synth_txn}")
    print("Expected synthetic data in: {synth_txn}")
    sys.exit(1)

print(f"  ✓ Real transactions: {real_txn}")
print(f"  ✓ Real customers: {real_cust}")
print(f"  ✓ Synthetic transactions: {synth_txn}")
print(f"  ✓ Synthetic customers: {synth_cust}")

# Step 2: Load data info
real_df = pd.read_csv(real_txn)
synth_df = pd.read_csv(synth_txn)

print(f"\n[*] Data Summary:")
print(f"  Real data:")
print(f"    - Transactions: {len(real_df):,}")
print(f"    - Fraud rate: {real_df['is_fraud'].mean():.2%}")
print(f"    - Fraud cases: {real_df['is_fraud'].sum():,}")
print(f"  Synthetic data:")
print(f"    - Transactions: {len(synth_df):,}")
print(f"    - Fraud rate: {synth_df['is_fraud'].mean():.2%}")
print(f"    - Fraud cases: {synth_df['is_fraud'].sum():,}")

# Step 3: Setup data files for training
print(f"\n[*] Setting up data for training...")

# Backup originals
if os.path.exists('data/raw/transactions.csv'):
    shutil.copy('data/raw/transactions.csv', 'data/raw/transactions_backup_orig.csv')
    print("  - Backed up original transactions.csv")

if os.path.exists('data/raw/customers.csv'):
    shutil.copy('data/raw/customers.csv', 'data/raw/customers_backup_orig.csv')
    print("  - Backed up original customers.csv")

# Use processed real data as the base
shutil.copy(real_txn, 'data/raw/transactions.csv')
shutil.copy(real_cust, 'data/raw/customers.csv')
print("  - Set up real data as base for training")

# Step 4: Train models
print(f"\n" + "="*70)
print("STARTING TRAINING")
print("="*70)

from fraud_detection.train_isolation_forest_combined import main as train_iso
from fraud_detection.train_lightgbm_combined import main as train_lgb

# Train Isolation Forest
print("\n[1/2] TRAINING ISOLATION FOREST")
print("      Strategy: Stratified (70% real, 30% synthetic)")
print("-" * 70)

try:
    iso_detector, iso_metrics = train_iso(
        synthetic_data_path=synth_txn,
        combination_strategy='stratified',
        real_ratio=0.7,
        use_synthetic=True
    )
    iso_success = True
except Exception as e:
    print(f"\n[ERROR] Isolation Forest training failed: {e}")
    iso_success = False
    iso_metrics = None

# Train LightGBM
print("\n[2/2] TRAINING LIGHTGBM")
print("      Strategy: Weighted (2x weight for real data)")
print("-" * 70)

try:
    lgb_classifier, lgb_metrics = train_lgb(
        synthetic_data_path=synth_txn,
        combination_strategy='weighted',
        real_weight=2.0,
        synthetic_weight=1.0,
        use_synthetic=True
    )
    lgb_success = True
except Exception as e:
    print(f"\n[ERROR] LightGBM training failed: {e}")
    lgb_success = False
    lgb_metrics = None

# Step 5: Summary
print("\n" + "="*70)
print("TRAINING COMPLETE!")
print("="*70)

if iso_success and iso_metrics:
    print(f"\n✓ Isolation Forest:")
    print(f"    F1 Score:  {iso_metrics['f1_score']:.4f}")
    print(f"    Precision: {iso_metrics['precision']:.4f}")
    print(f"    Recall:    {iso_metrics['recall']:.4f}")
    print(f"    ROC AUC:   {iso_metrics['roc_auc']:.4f}")

if lgb_success and lgb_metrics:
    print(f"\n✓ LightGBM:")
    print(f"    F1 Score:  {lgb_metrics['f1_score']:.4f}")
    print(f"    Precision: {lgb_metrics['precision']:.4f}")
    print(f"    Recall:    {lgb_metrics['recall']:.4f}")
    print(f"    ROC AUC:   {lgb_metrics['roc_auc']:.4f}")
    print(f"    PR AUC:    {lgb_metrics['pr_auc']:.4f}")

print(f"\n📁 Output Files:")
print(f"  Models:")
print(f"    - data/models/isolation_forest_detector_combined.pkl")
print(f"    - data/models/lightgbm_classifier_combined.pkl")
print(f"  Metrics:")
print(f"    - data/models/*_metrics_combined.json")
print(f"  Visualizations:")
print(f"    - data/models/*_performance_combined.png")
print(f"  Predictions:")
print(f"    - data/processed/test_predictions_combined.csv")
print(f"    - data/processed/test_predictions_lgb_combined.csv")

print(f"\n" + "="*70)
print("Next: Check the metrics files and visualizations!")
print("="*70)
