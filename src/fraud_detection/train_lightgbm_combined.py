"""
LightGBM Training with Combined Real + Synthetic Data
Train supervised fraud classifier using both real and synthetic transaction data
"""

import pandas as pd
import numpy as np
import sys
import os
from pathlib import Path

# Add parent directory to path
sys.path.append(str(Path(__file__).parent.parent))

from fraud_detection.feature_engineering import FeatureEngineer
from fraud_detection.lightgbm_classifier import LightGBMFraudClassifier
from utils.data_combiner import DataCombiner


def main(synthetic_data_path: str = None,
         combination_strategy: str = 'stratified',
         real_ratio: float = 0.7,
         real_weight: float = 2.0,
         synthetic_weight: float = 1.0,
         use_synthetic: bool = True):
    """
    Train LightGBM with real + synthetic data

    Args:
        synthetic_data_path: Path to synthetic transaction data
        combination_strategy: How to combine data ('concatenate', 'stratified', 'weighted')
        real_ratio: Ratio of real data in training set (for stratified strategy)
        real_weight: Sample weight for real data (for weighted strategy)
        synthetic_weight: Sample weight for synthetic data (for weighted strategy)
        use_synthetic: If False, train on real data only (baseline)
    """
    print("\n" + "="*70)
    print("LIGHTGBM TRAINING - REAL + SYNTHETIC DATA")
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

        # Combine data based on strategy
        if combination_strategy == 'stratified':
            combined_train, test_transactions = combiner.combine_datasets(
                real_data=transactions,
                synthetic_data=synthetic_transactions,
                strategy='stratified',
                real_ratio=real_ratio,
                test_real_only=True,  # CRITICAL: Test on real data only!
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
                real_weight=real_weight,
                synthetic_weight=synthetic_weight,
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

    # Load existing feature engineer or create new one
    feature_engineer_path = '../../data/models/feature_engineer.pkl'
    if os.path.exists(feature_engineer_path):
        print("   Loading existing feature engineer...")
        import joblib
        feature_engineer = joblib.load(feature_engineer_path)
    else:
        print("   Creating new feature engineer...")
        feature_engineer = FeatureEngineer()

        # Fit on real training data only (not synthetic)
        if '_data_source' in train_transactions.columns:
            real_train_for_fit = train_transactions[train_transactions['_data_source'] == 'real']
        else:
            real_train_for_fit = train_transactions

        feature_engineer.fit(real_train_for_fit, customers)

    # Transform both sets
    train_features = feature_engineer.transform(train_transactions, customers)
    test_features = feature_engineer.transform(test_transactions, customers)

    print(f"   - Training features shape: {train_features.shape}")
    print(f"   - Test features shape: {test_features.shape}")

    model_features = feature_engineer.get_feature_names()
    print(f"   - Number of features: {len(model_features)}")

    # STEP 5: PREPARE TRAINING DATA
    print("\n🔧 Step 5: Preparing training data...")

    # For LightGBM, we use ALL labeled data (both fraud and legitimate)
    X_train = train_features[model_features]
    y_train = train_features['is_fraud'].values

    X_test = test_features[model_features]
    y_test = test_features['is_fraud'].values

    print(f"   - Training samples: {len(X_train):,}")
    print(f"     • Legitimate: {(y_train == 0).sum():,}")
    print(f"     • Fraud: {(y_train == 1).sum():,}")

    if '_data_source' in train_features.columns:
        n_real = (train_features['_data_source'] == 'real').sum()
        n_synthetic = (train_features['_data_source'] == 'synthetic').sum()
        print(f"     • Real: {n_real:,}")
        print(f"     • Synthetic: {n_synthetic:,}")

    print(f"   - Test samples: {len(X_test):,} (real data only)")

    # Get sample weights if using weighted strategy
    sample_weights = None
    if combination_strategy == 'weighted' and '_sample_weight' in train_features.columns:
        from utils.data_combiner import DataCombiner
        combiner = DataCombiner()
        sample_weights = combiner.get_sample_weights(train_features)
        print(f"   - Using sample weights (real={real_weight}, synthetic={synthetic_weight})")

    # STEP 6: TRAIN LIGHTGBM CLASSIFIER
    print("\n🚀 Step 6: Training LightGBM Classifier...")

    classifier = LightGBMFraudClassifier(
        learning_rate=0.05,
        n_estimators=300,
        max_depth=7,
        num_leaves=31,
        min_child_samples=20,
        subsample=0.8,
        colsample_bytree=0.8,
        random_state=42
    )

    # Train with automatic class imbalance handling
    classifier.fit(
        X_train,
        y_train,
        feature_names=model_features,
        handle_imbalance=True,
        validation_split=0.2,
        sample_weight=sample_weights  # Pass sample weights if available
    )

    # STEP 7: EVALUATE ON REAL TEST SET
    print("\n📊 Step 7: Evaluating on real test set...")

    # Find optimal threshold
    optimal_threshold = classifier.find_optimal_threshold(X_test, y_test, metric='f1')

    # Evaluate
    metrics = classifier.evaluate(X_test, y_test, threshold=optimal_threshold)

    # STEP 8: ANALYZE PREDICTIONS
    print("\n🔍 Step 8: Analyzing predictions...")

    # Get predictions
    fraud_probs = classifier.predict_proba(X_test)
    predictions = (fraud_probs >= optimal_threshold).astype(int)

    # Add to test dataframe
    test_features['lgb_fraud_probability'] = fraud_probs
    test_features['lgb_predicted_fraud'] = predictions

    # Show examples
    print("\n📋 High-confidence fraud detections (probability > 0.9):")
    high_conf = test_features[test_features['lgb_fraud_probability'] >= 0.9].sort_values(
        'lgb_fraud_probability', ascending=False)

    if len(high_conf) > 0:
        print(high_conf[['transaction_id', 'customer_id', 'amount', 'is_fraud',
                        'lgb_fraud_probability']].head(10).to_string(index=False))
    else:
        print("   None found")

    # STEP 9: VISUALIZE PERFORMANCE
    print("\n📈 Step 9: Creating performance visualizations...")
    os.makedirs('../../data/models', exist_ok=True)

    suffix = '_combined' if use_synthetic else '_real_only'
    classifier.plot_performance(
        X_test, y_test,
        save_path=f'../../data/models/lightgbm_performance{suffix}.png'
    )

    # STEP 10: SAVE MODEL AND ARTIFACTS
    print("\n💾 Step 10: Saving model and artifacts...")

    model_suffix = '_combined' if use_synthetic else '_real_only'

    # Save classifier
    classifier.save(f'../../data/models/lightgbm_classifier{model_suffix}.pkl')

    # Save test predictions
    test_features.to_csv(f'../../data/processed/test_predictions_lgb{model_suffix}.csv', index=False)
    print("   ✅ Test predictions saved")

    # Save metrics
    import json
    metrics_serializable = {}
    for key, value in metrics.items():
        if isinstance(value, (np.integer, np.int64)):
            metrics_serializable[key] = int(value)
        elif isinstance(value, (np.floating, np.float64)):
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
        'real_weight': real_weight if combination_strategy == 'weighted' else None,
        'synthetic_weight': synthetic_weight if combination_strategy == 'weighted' else None,
        'total_train_samples': len(X_train),
        'real_train_samples': n_real if use_synthetic else len(X_train),
        'synthetic_train_samples': n_synthetic if use_synthetic else 0
    }

    with open(f'../../data/models/lightgbm_metrics{model_suffix}.json', 'w') as f:
        json.dump(metrics_serializable, f, indent=2)
    print("   ✅ Metrics saved")

    # Save feature importance
    classifier.feature_importance.to_csv(
        f'../../data/models/lightgbm_feature_importance{model_suffix}.csv',
        index=False
    )
    print("   ✅ Feature importance saved")

    # STEP 11: SUMMARY
    print("\n" + "="*70)
    print("TRAINING COMPLETE! 🎉")
    print("="*70)
    print(f"\n✅ Model Performance Summary:")
    print(f"   - F1 Score: {metrics['f1_score']:.4f}")
    print(f"   - Precision: {metrics['precision']:.4f}")
    print(f"   - Recall: {metrics['recall']:.4f}")
    print(f"   - ROC AUC: {metrics['roc_auc']:.4f}")
    print(f"   - PR AUC: {metrics['pr_auc']:.4f}")
    print(f"   - Optimal Threshold: {optimal_threshold:.4f}")

    print(f"\n📊 Training Data Composition:")
    print(f"   - Used synthetic data: {'Yes' if use_synthetic else 'No'}")
    if use_synthetic:
        print(f"   - Combination strategy: {combination_strategy}")
        print(f"   - Real training samples: {n_real:,}")
        print(f"   - Synthetic training samples: {n_synthetic:,}")
        if combination_strategy == 'weighted':
            print(f"   - Real data weight: {real_weight}")
            print(f"   - Synthetic data weight: {synthetic_weight}")

    print(f"\n📁 Saved Artifacts:")
    print(f"   - Model: data/models/lightgbm_classifier{model_suffix}.pkl")
    print(f"   - Metrics: data/models/lightgbm_metrics{model_suffix}.json")
    print(f"   - Feature Importance: data/models/lightgbm_feature_importance{model_suffix}.csv")

    print("\n" + "="*70)

    return classifier, metrics


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description='Train LightGBM with real + synthetic data')
    parser.add_argument('--synthetic-path', type=str, default=None,
                       help='Path to synthetic transaction data CSV')
    parser.add_argument('--strategy', type=str, default='stratified',
                       choices=['concatenate', 'stratified', 'weighted'],
                       help='Data combination strategy')
    parser.add_argument('--real-ratio', type=float, default=0.7,
                       help='Ratio of real data in training (for stratified strategy)')
    parser.add_argument('--real-weight', type=float, default=2.0,
                       help='Sample weight for real data (for weighted strategy)')
    parser.add_argument('--synthetic-weight', type=float, default=1.0,
                       help='Sample weight for synthetic data (for weighted strategy)')
    parser.add_argument('--no-synthetic', action='store_true',
                       help='Train on real data only (baseline)')

    args = parser.parse_args()

    # Run training
    classifier, metrics = main(
        synthetic_data_path=args.synthetic_path,
        combination_strategy=args.strategy,
        real_ratio=args.real_ratio,
        real_weight=args.real_weight,
        synthetic_weight=args.synthetic_weight,
        use_synthetic=not args.no_synthetic
    )
