"""
Train Both Models with Real PIX Data + Synthetic Data
Simple script to train both Isolation Forest and LightGBM
"""

import sys
import subprocess

# Paths
REAL_TRANSACTIONS = 'data/raw/real_transactions_processed.csv'
REAL_CUSTOMERS = 'data/raw/real_customers_processed.csv'
SYNTHETIC_TRANSACTIONS = 'data/raw/transactions.csv'
SYNTHETIC_CUSTOMERS = 'data/raw/customers.csv'

def train_isolation_forest(strategy='stratified', real_ratio=0.7):
    """Train Isolation Forest with combined data"""
    print("\n" + "="*70)
    print("TRAINING ISOLATION FOREST")
    print("="*70)

    cmd = [
        sys.executable,
        'src/fraud_detection/train_isolation_forest_combined.py',
        '--synthetic-path', SYNTHETIC_TRANSACTIONS,
        '--strategy', strategy
    ]

    if strategy == 'stratified':
        cmd.extend(['--real-ratio', str(real_ratio)])

    subprocess.run(cmd)


def train_lightgbm(strategy='weighted', real_weight=2.0, synthetic_weight=1.0, real_ratio=0.7):
    """Train LightGBM with combined data"""
    print("\n" + "="*70)
    print("TRAINING LIGHTGBM")
    print("="*70)

    cmd = [
        sys.executable,
        'src/fraud_detection/train_lightgbm_combined.py',
        '--synthetic-path', SYNTHETIC_TRANSACTIONS,
        '--strategy', strategy
    ]

    if strategy == 'weighted':
        cmd.extend([
            '--real-weight', str(real_weight),
            '--synthetic-weight', str(synthetic_weight)
        ])
    elif strategy == 'stratified':
        cmd.extend(['--real-ratio', str(real_ratio)])

    subprocess.run(cmd)


if __name__ == "__main__":
    print("\n" + "="*70)
    print("TRAINING FRAUD DETECTION MODELS")
    print("Real Data + Synthetic Data")
    print("="*70)

    print(f"\n[DATA] Real transactions: {REAL_TRANSACTIONS}")
    print(f"[DATA] Real customers: {REAL_CUSTOMERS}")
    print(f"[DATA] Synthetic transactions: {SYNTHETIC_TRANSACTIONS}")
    print(f"[DATA] Synthetic customers: {SYNTHETIC_CUSTOMERS}")

    # Ask user what to train
    print("\nWhat would you like to do?")
    print("1. Train Isolation Forest only")
    print("2. Train LightGBM only")
    print("3. Train both models (recommended)")
    print("4. Train baseline (real data only)")

    choice = input("\nEnter choice (1-4): ").strip()

    if choice == '1':
        # Train Isolation Forest
        strategy = input("\nStrategy (concatenate/stratified/weighted) [stratified]: ").strip() or 'stratified'
        if strategy == 'stratified':
            real_ratio = float(input("Real ratio (0.0-1.0) [0.7]: ").strip() or '0.7')
            train_isolation_forest(strategy=strategy, real_ratio=real_ratio)
        else:
            train_isolation_forest(strategy=strategy)

    elif choice == '2':
        # Train LightGBM
        strategy = input("\nStrategy (concatenate/stratified/weighted) [weighted]: ").strip() or 'weighted'
        if strategy == 'weighted':
            real_weight = float(input("Real weight [2.0]: ").strip() or '2.0')
            synthetic_weight = float(input("Synthetic weight [1.0]: ").strip() or '1.0')
            train_lightgbm(strategy=strategy, real_weight=real_weight, synthetic_weight=synthetic_weight)
        elif strategy == 'stratified':
            real_ratio = float(input("Real ratio (0.0-1.0) [0.7]: ").strip() or '0.7')
            train_lightgbm(strategy=strategy, real_ratio=real_ratio)
        else:
            train_lightgbm(strategy=strategy)

    elif choice == '3':
        # Train both models
        print("\n[*] Training both models with recommended settings...")
        print("    - Isolation Forest: Stratified (70% real, 30% synthetic)")
        print("    - LightGBM: Weighted (2x weight for real data)")

        train_isolation_forest(strategy='stratified', real_ratio=0.7)
        train_lightgbm(strategy='weighted', real_weight=2.0, synthetic_weight=1.0)

        print("\n" + "="*70)
        print("TRAINING COMPLETE!")
        print("="*70)
        print("\nCheck results in:")
        print("  - data/models/*_combined.pkl (trained models)")
        print("  - data/models/*_metrics_combined.json (performance metrics)")
        print("  - data/models/*_performance_combined.png (ROC/PR curves)")

    elif choice == '4':
        # Train baseline (real only)
        print("\n[*] Training baseline models (real data only)...")

        subprocess.run([
            sys.executable,
            'src/fraud_detection/train_isolation_forest_combined.py',
            '--no-synthetic'
        ])

        subprocess.run([
            sys.executable,
            'src/fraud_detection/train_lightgbm_combined.py',
            '--no-synthetic'
        ])

        print("\n[*] Baseline training complete!")
        print("    Models saved as *_real_only.pkl")

    else:
        print("Invalid choice")

    print("\n[DONE]")
