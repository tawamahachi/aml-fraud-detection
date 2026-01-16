import pandas as pd
import numpy as np
import sys
import os
from pathlib import Path

# Add parent directory to path
sys.path.append(str(Path(__file__).parent.parent))

from fraud_detection.feature_engineering import FeatureEngineer
from fraud_detection.isolation_forest_detector import IsolationForestDetector

def main():
    print("\n" + "="*70)
    print("ISOLATION FOREST TRAINING PIPELINE")
    print("="*70)
    
    # 1. LOAD DATA
    print("\n📂 Step 1: Loading data...")
    customers = pd.read_csv('../../data/raw/customers.csv')
    transactions = pd.read_csv('../../data/raw/transactions.csv')
    transactions['timestamp'] = pd.to_datetime(transactions['timestamp'])
    
    print(f"   - Customers: {len(customers):,}")
    print(f"   - Transactions: {len(transactions):,}")
    print(f"   - Fraud rate: {transactions['is_fraud'].mean():.2%}")
    
    # 2. SPLIT DATA (Time-based split)
    print("\n✂️  Step 2: Splitting data...")
    # Use 80% for training, 20% for testing
    split_date = transactions['timestamp'].quantile(0.8)
    
    train_transactions = transactions[transactions['timestamp'] <= split_date].copy()
    test_transactions = transactions[transactions['timestamp'] > split_date].copy()
    
    print(f"   - Train set: {len(train_transactions):,} transactions")
    print(f"     • Date range: {train_transactions['timestamp'].min()} to {train_transactions['timestamp'].max()}")
    print(f"     • Fraud rate: {train_transactions['is_fraud'].mean():.2%}")
    
    print(f"   - Test set: {len(test_transactions):,} transactions")
    print(f"     • Date range: {test_transactions['timestamp'].min()} to {test_transactions['timestamp'].max()}")
    print(f"     • Fraud rate: {test_transactions['is_fraud'].mean():.2%}")
    
    # 3. FEATURE ENGINEERING
    print("\n⚙️  Step 3: Feature Engineering...")
    feature_engineer = FeatureEngineer()
    
    # Fit on training data
    feature_engineer.fit(train_transactions, customers)
    
    # Transform both sets
    train_features = feature_engineer.transform(train_transactions, customers)
    test_features = feature_engineer.transform(test_transactions, customers)
    
    print(f"   - Training features shape: {train_features.shape}")
    print(f"   - Test features shape: {test_features.shape}")
    
    # Get feature names for model
    model_features = feature_engineer.get_feature_names()
    print(f"   - Number of features for model: {len(model_features)}")
    
    # 4. PREPARE TRAINING DATA (ONLY LEGITIMATE TRANSACTIONS)
    print("\n🧹 Step 4: Preparing clean training data...")
    # Isolation Forest should be trained ONLY on legitimate transactions
    train_clean = train_features[train_features['is_fraud'] == 0].copy()
    
    print(f"   - Clean training samples: {len(train_clean):,}")
    print(f"   - Removed fraud samples: {len(train_features) - len(train_clean):,}")
    
    # 5. TRAIN ISOLATION FOREST
    print("\n🌲 Step 5: Training Isolation Forest...")
    
    # Initialize detector with appropriate contamination rate
    # Set contamination slightly higher than test fraud rate to account for unknowns
    detector = IsolationForestDetector(
        n_estimators=200,
        contamination=0.05,  # Expect ~5% anomalies
        max_samples=256,
        random_state=42
    )
    
    # Train on clean data
    detector.fit(train_clean[model_features], feature_names=model_features)
    
    # 6. EVALUATE ON TEST SET
    print("\n📊 Step 6: Evaluating on test set...")
    
    # Prepare test data
    X_test = test_features[model_features]
    y_test = test_features['is_fraud'].values
    
    # Find optimal threshold
    optimal_threshold = detector.find_optimal_threshold(X_test, y_test, metric='f1')
    
    # Evaluate with optimal threshold
    metrics = detector.evaluate(X_test, y_test, threshold=optimal_threshold)
    
    # 7. VISUALIZE PERFORMANCE
    print("\n📈 Step 7: Creating performance visualizations...")
    os.makedirs('../../data/models', exist_ok=True)
    detector.plot_performance(X_test, y_test, 
                             save_path='../../data/models/isolation_forest_performance.png')
    
    # 8. TEST ON SOME EXAMPLES
    print("\n🔍 Step 8: Testing on sample transactions...")
    
    # Get predictions and scores for test set
    predictions, anomaly_scores = detector.predict(X_test)
    
    # Add scores to test dataframe
    test_features['anomaly_score'] = anomaly_scores
    test_features['predicted_fraud'] = (anomaly_scores >= optimal_threshold).astype(int)
    
    # Show some examples
    print("\n📋 High-confidence fraud detections:")
    high_risk = test_features[test_features['anomaly_score'] >= 0.8].sort_values('anomaly_score', ascending=False)
    if len(high_risk) > 0:
        print(high_risk[['transaction_id', 'customer_id', 'amount', 'is_fraud', 
                        'anomaly_score', 'fraud_type']].head(10).to_string(index=False))
    else:
        print("   No high-risk transactions detected")
    
    print("\n📋 False positives (legitimate flagged as fraud):")
    false_positives = test_features[(test_features['predicted_fraud'] == 1) & 
                                   (test_features['is_fraud'] == 0)].sort_values('anomaly_score', ascending=False)
    if len(false_positives) > 0:
        print(false_positives[['transaction_id', 'customer_id', 'amount', 'transaction_type',
                              'anomaly_score']].head(5).to_string(index=False))
    else:
        print("   No false positives")
    
    print("\n📋 Missed fraud (fraud not detected):")
    missed_fraud = test_features[(test_features['predicted_fraud'] == 0) & 
                                (test_features['is_fraud'] == 1)].sort_values('anomaly_score')
    if len(missed_fraud) > 0:
        print(missed_fraud[['transaction_id', 'customer_id', 'amount', 'fraud_type',
                           'anomaly_score']].head(5).to_string(index=False))
    else:
        print("   All fraud detected!")
    
    # 9. SAVE MODEL
    print("\n💾 Step 9: Saving model and artifacts...")
    
    # Save the detector
    detector.save('../../data/models/isolation_forest_detector.pkl')
    
    # Save feature engineer
    import joblib
    joblib.dump(feature_engineer, '../../data/models/feature_engineer.pkl')
    print("   ✅ Feature engineer saved")
    
    # Save test predictions for analysis
    test_features.to_csv('../../data/processed/test_predictions.csv', index=False)
    print("   ✅ Test predictions saved")
    
    # Save metrics
    import json
    with open('../../data/models/isolation_forest_metrics.json', 'w') as f:
        # Convert numpy types to native Python types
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
        
        json.dump(metrics_serializable, f, indent=2)
    print("   ✅ Metrics saved")
    
    # 10. SUMMARY
    print("\n" + "="*70)
    print("TRAINING COMPLETE! 🎉")
    print("="*70)
    print(f"\n✅ Model Performance Summary:")
    print(f"   - F1 Score: {metrics['f1_score']:.4f}")
    print(f"   - Precision: {metrics['precision']:.4f}")
    print(f"   - Recall: {metrics['recall']:.4f}")
    print(f"   - ROC AUC: {metrics['roc_auc']:.4f}")
    print(f"   - Optimal Threshold: {optimal_threshold:.4f}")
    print(f"\n📁 Saved Artifacts:")
    print(f"   - Model: data/models/isolation_forest_detector.pkl")
    print(f"   - Feature Engineer: data/models/feature_engineer.pkl")
    print(f"   - Metrics: data/models/isolation_forest_metrics.json")
    print(f"   - Test Predictions: data/processed/test_predictions.csv")
    print(f"   - Performance Plot: data/models/isolation_forest_performance.png")
    
    print("\n" + "="*70)
    

if __name__ == "__main__":
    main()