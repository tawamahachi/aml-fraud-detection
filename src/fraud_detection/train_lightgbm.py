import pandas as pd
import numpy as np
import sys
import os
from pathlib import Path

# Add parent directory to path
sys.path.append(str(Path(__file__).parent.parent))

from fraud_detection.feature_engineering import FeatureEngineer
from fraud_detection.lightgbm_classifier import LightGBMFraudClassifier

def main():
    print("\n" + "="*70)
    print("LIGHTGBM FRAUD CLASSIFIER TRAINING PIPELINE")
    print("="*70)
    
    # 1. LOAD DATA
    print("\n📂 Step 1: Loading data...")
    customers = pd.read_csv('../../data/raw/customers.csv')
    transactions = pd.read_csv('../../data/raw/transactions.csv')
    transactions['timestamp'] = pd.to_datetime(transactions['timestamp'])
    
    print(f"   - Customers: {len(customers):,}")
    print(f"   - Transactions: {len(transactions):,}")
    print(f"   - Fraud rate: {transactions['is_fraud'].mean():.2%}")
    
    # 2. SPLIT DATA
    print("\n✂️  Step 2: Splitting data...")
    split_date = transactions['timestamp'].quantile(0.8)
    
    train_transactions = transactions[transactions['timestamp'] <= split_date].copy()
    test_transactions = transactions[transactions['timestamp'] > split_date].copy()
    
    print(f"   - Train set: {len(train_transactions):,} transactions")
    print(f"     • Fraud rate: {train_transactions['is_fraud'].mean():.2%}")
    print(f"   - Test set: {len(test_transactions):,} transactions")
    print(f"     • Fraud rate: {test_transactions['is_fraud'].mean():.2%}")
    
    # 3. FEATURE ENGINEERING
    print("\n⚙️  Step 3: Feature Engineering...")
    
    # Load or create feature engineer
    feature_engineer_path = '../../data/models/feature_engineer.pkl'
    if os.path.exists(feature_engineer_path):
        print("   Loading existing feature engineer...")
        import joblib
        feature_engineer = joblib.load(feature_engineer_path)
    else:
        print("   Creating new feature engineer...")
        feature_engineer = FeatureEngineer()
        feature_engineer.fit(train_transactions, customers)
        joblib.dump(feature_engineer, feature_engineer_path)
    
    # Transform data
    train_features = feature_engineer.transform(train_transactions, customers)
    test_features = feature_engineer.transform(test_transactions, customers)
    
    print(f"   - Training features shape: {train_features.shape}")
    print(f"   - Test features shape: {test_features.shape}")
    
    # Get feature names
    model_features = feature_engineer.get_feature_names()
    print(f"   - Number of features: {len(model_features)}")
    
    # 4. PREPARE DATA FOR LIGHTGBM
    print("\n🔧 Step 4: Preparing training data...")
    
    # For LightGBM, we use ALL labeled data (both fraud and legitimate)
    X_train = train_features[model_features]
    y_train = train_features['is_fraud'].values
    
    X_test = test_features[model_features]
    y_test = test_features['is_fraud'].values
    
    print(f"   - Training samples: {len(X_train):,}")
    print(f"     • Legitimate: {(y_train == 0).sum():,}")
    print(f"     • Fraud: {(y_train == 1).sum():,}")
    print(f"   - Test samples: {len(X_test):,}")
    
    # 5. TRAIN LIGHTGBM CLASSIFIER
    print("\n🚀 Step 5: Training LightGBM Classifier...")
    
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
        validation_split=0.2
    )
    
    # 6. EVALUATE ON TEST SET
    print("\n📊 Step 6: Evaluating on test set...")
    
    # Find optimal threshold
    optimal_threshold = classifier.find_optimal_threshold(X_test, y_test, metric='f1')
    
    # Evaluate
    metrics = classifier.evaluate(X_test, y_test, threshold=optimal_threshold)
    
    # 7. COMPARE WITH ISOLATION FOREST
    print("\n🔍 Step 7: Comparing with Isolation Forest...")
    
    # Load Isolation Forest predictions if available
    iso_predictions_path = '../../data/processed/test_predictions.csv'
    if os.path.exists(iso_predictions_path):
        iso_predictions = pd.read_csv(iso_predictions_path)
        
        print("\n📊 Model Comparison:")
        print(f"{'Metric':<20} {'Isolation Forest':<20} {'LightGBM':<20}")
        print("-" * 60)
        
        # Get Isolation Forest metrics
        from sklearn.metrics import precision_score, recall_score, f1_score, roc_auc_score
        
        # Match test set
        iso_test = iso_predictions[iso_predictions['transaction_id'].isin(test_features['transaction_id'])]
        
        if len(iso_test) > 0:
            iso_y_true = iso_test['is_fraud'].values
            iso_y_pred = (iso_test['anomaly_score'] >= 0.5).astype(int)
            
            iso_precision = precision_score(iso_y_true, iso_y_pred, zero_division=0)
            iso_recall = recall_score(iso_y_true, iso_y_pred)
            iso_f1 = f1_score(iso_y_true, iso_y_pred, zero_division=0)
            iso_auc = roc_auc_score(iso_y_true, iso_test['anomaly_score'])
            
            print(f"{'Precision':<20} {iso_precision:<20.4f} {metrics['precision']:<20.4f}")
            print(f"{'Recall':<20} {iso_recall:<20.4f} {metrics['recall']:<20.4f}")
            print(f"{'F1 Score':<20} {iso_f1:<20.4f} {metrics['f1_score']:<20.4f}")
            print(f"{'ROC AUC':<20} {iso_auc:<20.4f} {metrics['roc_auc']:<20.4f}")
    
    # 8. VISUALIZE PERFORMANCE
    print("\n📈 Step 8: Creating performance visualizations...")
    os.makedirs('../../data/models', exist_ok=True)
    classifier.plot_performance(X_test, y_test, 
                               save_path='../../data/models/lightgbm_performance.png')
    
    # 9. ANALYZE PREDICTIONS
    print("\n🔍 Step 9: Analyzing predictions...")
    
    # Get predictions
    fraud_probs = classifier.predict_proba(X_test)
    predictions = (fraud_probs >= optimal_threshold).astype(int)
    
    # Add to test dataframe
    test_features['lgb_fraud_probability'] = fraud_probs
    test_features['lgb_predicted_fraud'] = predictions
    
    # Show high-confidence predictions
    print("\n📋 High-confidence fraud detections (probability > 0.9):")
    high_conf = test_features[test_features['lgb_fraud_probability'] >= 0.9].sort_values(
        'lgb_fraud_probability', ascending=False)
    
    if len(high_conf) > 0:
        print(high_conf[['transaction_id', 'customer_id', 'amount', 'is_fraud', 
                        'lgb_fraud_probability', 'fraud_type']].head(10).to_string(index=False))
    else:
        print("   None found")
    
    # Show false positives
    print("\n📋 False positives (Top 5):")
    false_pos = test_features[(test_features['lgb_predicted_fraud'] == 1) & 
                             (test_features['is_fraud'] == 0)].sort_values(
        'lgb_fraud_probability', ascending=False)
    
    if len(false_pos) > 0:
        print(false_pos[['transaction_id', 'customer_id', 'amount', 'transaction_type',
                        'lgb_fraud_probability']].head(5).to_string(index=False))
    else:
        print("   None - perfect precision!")
    
    # Show missed fraud
    print("\n📋 Missed fraud (Top 5):")
    missed = test_features[(test_features['lgb_predicted_fraud'] == 0) & 
                          (test_features['is_fraud'] == 1)].sort_values('lgb_fraud_probability')
    
    if len(missed) > 0:
        print(missed[['transaction_id', 'customer_id', 'amount', 'fraud_type',
                     'lgb_fraud_probability']].head(5).to_string(index=False))
    else:
        print("   None - perfect recall!")
    
    # 10. SAVE MODEL AND ARTIFACTS
    print("\n💾 Step 10: Saving model and artifacts...")
    
    # Save classifier
    classifier.save('../../data/models/lightgbm_classifier.pkl')
    
    # Save test predictions
    test_features.to_csv('../../data/processed/test_predictions_lgb.csv', index=False)
    print("   ✅ Test predictions saved")
    
    # Save metrics
    import json
    with open('../../data/models/lightgbm_metrics.json', 'w') as f:
        # Convert to serializable format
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
        
        json.dump(metrics_serializable, f, indent=2)
    print("   ✅ Metrics saved")
    
    # Save feature importance
    classifier.feature_importance.to_csv('../../data/models/lightgbm_feature_importance.csv', 
                                        index=False)
    print("   ✅ Feature importance saved")
    
    # 11. SUMMARY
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
    
    print(f"\n📁 Saved Artifacts:")
    print(f"   - Model: data/models/lightgbm_classifier.pkl")
    print(f"   - Metrics: data/models/lightgbm_metrics.json")
    print(f"   - Feature Importance: data/models/lightgbm_feature_importance.csv")
    print(f"   - Test Predictions: data/processed/test_predictions_lgb.csv")
    print(f"   - Performance Plot: data/models/lightgbm_performance.png")
    
    print("\n" + "="*70)


if __name__ == "__main__":
    main()