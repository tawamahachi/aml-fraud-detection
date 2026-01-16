"""
Isolation Forest Training with Combined Real + Synthetic Data
Train anomaly detection model using both real and synthetic transaction data
"""

import pandas as pd
import numpy as np
import sys
import os
from pathlib import Path

# Add parent directory to path
sys.path.append(str(Path(__file__).parent.parent))

from fraud_detection.feature_engineering import FeatureEngineer
from fraud_detection.isolation_forest_detector import IsolationForestDetector
from utils.data_combiner import DataCombiner


def main(synthetic_data_path: str = None,
         combination_strategy: str = 'stratified',
         real_ratio: float = 0.7,
         use_synthetic: bool = True):
    """
    Train Isolation Forest with real + synthetic data

    Args:
        synthetic_data_path: Path to synthetic transaction data
        combination_strategy: How to combine data ('concatenate', 'stratified', 'weighted')
        real_ratio: Ratio of real data in training set (for stratified strategy)
        use_synthetic: If False, train on real data only (baseline)
    """
    print("\n" + "="*70)
    print("ISOLATION FOREST TRAINING - REAL + SYNTHETIC DATA")
    print("="*70)

    # STEP 1: LOAD REAL DATA
    print("\n📂 Step 1: Loading real transaction data...")
    customers = pd.read_csv('../../data/raw/customers.csv')
    transactions = pd.read_csv('../../data/raw/transactions.csv')
    transactions['timestamp'] = pd.to_datetime(transactions['timestamp'])

    print(f"   - Customers: {len(customers):,}")
    print(f"   - Real Transactions: {len(transactions):,}")
    print(f"   - Real Fraud rate: {transactions['is_fraud'].mean():.2%}")

    # STEP 2: LOAD SYNTHETIC DATA (if provided)
    synthetic_transactions = None
    if use_synthetic and synthetic_data_path:
        print(f"\n📂 Step 2: Loading synthetic transaction data...")

        if os.path.exists(synthetic_data_path):
            synthetic_transactions = pd.read_csv(synthetic_data_path)
            synthetic_transactions['timestamp'] = pd.to_datetime(synthetic_transactions['timestamp'])

            print(f"   - Synthetic Transactions: {len(synthetic_transactions):,}")
            print(f"   - Synthetic Fraud rate: {synthetic_transactions['is_fraud'].mean():.2%}")
        else:
            print(f"   ⚠️  Synthetic data file not found: {synthetic_data_path}")
            print(f"   Continuing with real data only...")
            use_synthetic = False
    else:
        print(f"\n📂 Step 2: No synthetic data provided, using real data only")
        use_synthetic = False

    # STEP 3: COMBINE DATASETS
    if use_synthetic and synthetic_transactions is not None:
        print(f"\n🔄 Step 3: Combining real and synthetic data...")
        print(f"   Strategy: {combination_strategy}")

        combiner = DataCombiner(verbose=True)

        # Combine data
        if combination_strategy == 'stratified':
            combined_train, test_transactions = combiner.combine_datasets(
                real_data=transactions,
                synthetic_data=synthetic_transactions,
                strategy='stratified',
                real_ratio=real_ratio,
                test_real_only=True,  # Test on real data only!
                test_size=0.2
            )
        elif combination_strategy == 'concatenate':
            combined_train, test_transactions = combiner.combine_datasets(
                real_data=transactions,
                synthetic_data=synthetic_transactions,
                strategy='concatenate',
                test_real_only=True,
                test_size=0.2
            )
        elif combination_strategy == 'weighted':
            combined_train, test_transactions = combiner.combine_datasets(
                real_data=transactions,
                synthetic_data=synthetic_transactions,
                strategy='weighted',
                real_weight=2.0,  # Give real data 2x weight
                synthetic_weight=1.0,
                test_real_only=True,
                test_size=0.2
            )

        train_transactions = combined_train

        # Check distribution similarity
        print(f"\n🔍 Checking distribution similarity...")
        numeric_cols = ['amount', 'customer_age', 'account_age_days']
        combiner.check_distribution_similarity(
            transactions[numeric_cols],
            synthetic_transactions[numeric_cols],
            numeric_cols=numeric_cols
        )

    else:
        # Use real data only (baseline)
        print(f"\n✂️  Step 3: Splitting real data only...")
        split_date = transactions['timestamp'].quantile(0.8)

        train_transactions = transactions[transactions['timestamp'] <= split_date].copy()
        test_transactions = transactions[transactions['timestamp'] > split_date].copy()

        print(f"   - Train set: {len(train_transactions):,}")
        print(f"   - Test set: {len(test_transactions):,}")

    # STEP 4: FEATURE ENGINEERING
    print("\n⚙️  Step 4: Feature Engineering...")
    feature_engineer = FeatureEngineer()

    # Get real training data for fitting (exclude synthetic)
    if '_data_source' in train_transactions.columns:
        real_train_for_fit = train_transactions[train_transactions['_data_source'] == 'real']
    else:
        real_train_for_fit = train_transactions

    # Fit on real training data only
    feature_engineer.fit(real_train_for_fit, customers)

    # Transform both sets
    train_features = feature_engineer.transform(train_transactions, customers)
    test_features = feature_engineer.transform(test_transactions, customers)

    print(f"   - Training features shape: {train_features.shape}")
    print(f"   - Test features shape: {test_features.shape}")

    model_features = feature_engineer.get_feature_names()
    print(f"   - Number of features: {len(model_features)}")

    # STEP 5: PREPARE CLEAN DATA (Legitimate transactions only for Isolation Forest)
    print("\n🧹 Step 5: Preparing clean training data...")
    # Isolation Forest trains only on legitimate (non-fraud) transactions
    train_clean = train_features[train_features['is_fraud'] == 0].copy()

    print(f"   - Clean training samples: {len(train_clean):,}")
    print(f"   - Removed fraud samples: {len(train_features) - len(train_clean):,}")

    if '_data_source' in train_clean.columns:
        n_real = (train_clean['_data_source'] == 'real').sum()
        n_synthetic = (train_clean['_data_source'] == 'synthetic').sum()
        print(f"   - Real legitimate samples: {n_real:,}")
        print(f"   - Synthetic legitimate samples: {n_synthetic:,}")

    # STEP 6: TRAIN ISOLATION FOREST
    print("\n🌲 Step 6: Training Isolation Forest...")

    detector = IsolationForestDetector(
        n_estimators=200,
        contamination=0.05,
        max_samples=256,
        random_state=42
    )

    # Train on clean data
    detector.fit(train_clean[model_features], feature_names=model_features)

    # STEP 7: EVALUATE ON REAL TEST SET
    print("\n📊 Step 7: Evaluating on real test set...")

    X_test = test_features[model_features]
    y_test = test_features['is_fraud'].values

    # Find optimal threshold
    optimal_threshold = detector.find_optimal_threshold(X_test, y_test, metric='f1')

    # Evaluate
    metrics = detector.evaluate(X_test, y_test, threshold=optimal_threshold)

    # STEP 8: ANALYZE PERFORMANCE
    print("\n📈 Step 8: Analyzing performance...")

    # Get predictions
    predictions, anomaly_scores = detector.predict(X_test)
    test_features['anomaly_score'] = anomaly_scores
    test_features['predicted_fraud'] = (anomaly_scores >= optimal_threshold).astype(int)

    # Show examples
    print("\n📋 High-confidence fraud detections:")
    high_risk = test_features[test_features['anomaly_score'] >= 0.8].sort_values(
        'anomaly_score', ascending=False)
    if len(high_risk) > 0:
        print(high_risk[['transaction_id', 'customer_id', 'amount', 'is_fraud',
                        'anomaly_score']].head(10).to_string(index=False))

    # STEP 9: VISUALIZE
    print("\n📊 Step 9: Creating visualizations...")
    os.makedirs('../../data/models', exist_ok=True)

    suffix = '_combined' if use_synthetic else '_real_only'
    detector.plot_performance(
        X_test, y_test,
        save_path=f'../../data/models/isolation_forest_performance{suffix}.png'
    )

    # STEP 10: SAVE MODEL
    print("\n💾 Step 10: Saving model and artifacts...")

    model_suffix = '_combined' if use_synthetic else '_real_only'

    # Save detector
    detector.save(f'../../data/models/isolation_forest_detector{model_suffix}.pkl')

    # Save feature engineer
    import joblib
    joblib.dump(feature_engineer, f'../../data/models/feature_engineer{model_suffix}.pkl')
    print("   ✅ Feature engineer saved")

    # Save test predictions
    test_features.to_csv(f'../../data/processed/test_predictions{model_suffix}.csv', index=False)
    print("   ✅ Test predictions saved")

    # Save metrics
    import json
    metrics_serializable = {}
    for key, value in metrics.items():
        if isinstance(value, np.integer):
            metrics_serializable[key] = int(value)
        elif isinstance(value, np.floating):
            metrics_serializable[key] = float(value)
        elif isinstance(value, np.ndarray):
            metrics_serializable[key] = value.tolist()
        else:
            metrics_serializable[key] = value

    # Add training info
    metrics_serializable['training_info'] = {
        'used_synthetic': use_synthetic,
        'combination_strategy': combination_strategy if use_synthetic else 'real_only',
        'real_ratio': real_ratio if use_synthetic else 1.0,
        'total_train_samples': len(train_clean),
        'real_train_samples': n_real if use_synthetic else len(train_clean),
        'synthetic_train_samples': n_synthetic if use_synthetic else 0
    }

    with open(f'../../data/models/isolation_forest_metrics{model_suffix}.json', 'w') as f:
        json.dump(metrics_serializable, f, indent=2)
    print("   ✅ Metrics saved")

    # STEP 11: SUMMARY
    print("\n" + "="*70)
    print("TRAINING COMPLETE! 🎉")
    print("="*70)
    print(f"\n✅ Model Performance Summary:")
    print(f"   - F1 Score: {metrics['f1_score']:.4f}")
    print(f"   - Precision: {metrics['precision']:.4f}")
    print(f"   - Recall: {metrics['recall']:.4f}")
    print(f"   - ROC AUC: {metrics['roc_auc']:.4f}")
    print(f"   - Optimal Threshold: {optimal_threshold:.4f}")

    print(f"\n📊 Training Data Composition:")
    print(f"   - Used synthetic data: {'Yes' if use_synthetic else 'No'}")
    if use_synthetic:
        print(f"   - Combination strategy: {combination_strategy}")
        print(f"   - Real training samples: {n_real:,}")
        print(f"   - Synthetic training samples: {n_synthetic:,}")

    print(f"\n📁 Saved Artifacts:")
    print(f"   - Model: data/models/isolation_forest_detector{model_suffix}.pkl")
    print(f"   - Feature Engineer: data/models/feature_engineer{model_suffix}.pkl")
    print(f"   - Metrics: data/models/isolation_forest_metrics{model_suffix}.json")

    print("\n" + "="*70)

    return detector, metrics


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description='Train Isolation Forest with real + synthetic data')
    parser.add_argument('--synthetic-path', type=str, default=None,
                       help='Path to synthetic transaction data CSV')
    parser.add_argument('--strategy', type=str, default='stratified',
                       choices=['concatenate', 'stratified', 'weighted'],
                       help='Data combination strategy')
    parser.add_argument('--real-ratio', type=float, default=0.7,
                       help='Ratio of real data in training (for stratified strategy)')
    parser.add_argument('--no-synthetic', action='store_true',
                       help='Train on real data only (baseline)')

    args = parser.parse_args()

    # Run training
    detector, metrics = main(
        synthetic_data_path=args.synthetic_path,
        combination_strategy=args.strategy,
        real_ratio=args.real_ratio,
        use_synthetic=not args.no_synthetic
    )
