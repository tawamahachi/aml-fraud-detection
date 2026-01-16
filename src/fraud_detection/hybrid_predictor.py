import pandas as pd
import numpy as np
import joblib
from typing import Dict, Tuple
import warnings
warnings.filterwarnings('ignore')

# Fix module path issues
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

class HybridFraudDetector:
    """
    Hybrid fraud detection system combining Isolation Forest and LightGBM.
    
    Strategy:
    1. Isolation Forest screens all transactions (fast, unsupervised)
    2. High anomaly scores trigger LightGBM classification (accurate, supervised)
    3. Final decision combines both models' outputs
    """
    
    def __init__(self,
                 isolation_forest_path: str,
                 lightgbm_path: str,
                 feature_engineer_path: str,
                 iso_threshold: float = 0.5,
                 lgb_threshold: float = 0.5,
                 use_ensemble: bool = True):
        """
        Initialize hybrid detector
        
        Args:
            isolation_forest_path: Path to Isolation Forest model
            lightgbm_path: Path to LightGBM model
            feature_engineer_path: Path to feature engineer
            iso_threshold: Isolation Forest anomaly score threshold
            lgb_threshold: LightGBM probability threshold
            use_ensemble: Whether to use ensemble decision logic
        """
        print("🔄 Loading hybrid fraud detection system...")
        
        # Load models
        from fraud_detection.isolation_forest_detector import IsolationForestDetector
        from fraud_detection.lightgbm_classifier import LightGBMFraudClassifier
        
        self.iso_detector = IsolationForestDetector.load(isolation_forest_path)
        self.lgb_classifier = LightGBMFraudClassifier.load(lightgbm_path)
        self.feature_engineer = joblib.load(feature_engineer_path)
        
        # ... rest of the code stays the same
        
        self.iso_threshold = iso_threshold
        self.lgb_threshold = lgb_threshold
        self.use_ensemble = use_ensemble
        
        print(f"✅ Hybrid system loaded!")
        print(f"   - Isolation Forest threshold: {iso_threshold}")
        print(f"   - LightGBM threshold: {lgb_threshold}")
        print(f"   - Ensemble mode: {use_ensemble}")
    
    def predict_single(self, transaction: Dict, customer: Dict) -> Dict:
        """
        Predict fraud for a single transaction using hybrid approach
        
        Args:
            transaction: Transaction data
            customer: Customer data
            
        Returns:
            Comprehensive prediction result
        """
        # Convert to DataFrames
        transaction_df = pd.DataFrame([transaction])
        customer_df = pd.DataFrame([customer])
        
        # Ensure timestamp
        transaction_df['timestamp'] = pd.to_datetime(transaction_df['timestamp'])
        
        # Engineer features
        features = self.feature_engineer.transform(transaction_df, customer_df)
        
        # STAGE 1: Isolation Forest screening (fast)
        X_iso = features[self.iso_detector.feature_names]
        _, iso_scores = self.iso_detector.predict(X_iso)
        iso_score = float(iso_scores[0])
        
        # STAGE 2: LightGBM classification (if warranted)
        X_lgb = features[self.lgb_classifier.feature_names]
        lgb_prob = float(self.lgb_classifier.predict_proba(X_lgb)[0])
        
        # DECISION LOGIC
        if self.use_ensemble:
            # Hybrid decision: both models must agree for high confidence
            is_fraud, confidence, risk_level = self._ensemble_decision(iso_score, lgb_prob)
        else:
            # Use LightGBM only (more accurate)
            is_fraud = lgb_prob >= self.lgb_threshold
            confidence = lgb_prob
            risk_level = self._get_risk_level(lgb_prob)
        
        # Compile result
        result = {
            'transaction_id': transaction.get('transaction_id', 'N/A'),
            'customer_id': transaction['customer_id'],
            'amount': transaction['amount'],
            'timestamp': str(transaction['timestamp']),
            
            # Predictions
            'is_fraud': bool(is_fraud),
            'confidence': round(confidence, 4),
            'risk_level': risk_level,
            
            # Model scores
            'isolation_forest_score': round(iso_score, 4),
            'lightgbm_probability': round(lgb_prob, 4),
            
            # Thresholds used
            'iso_threshold': self.iso_threshold,
            'lgb_threshold': self.lgb_threshold,
            
            # Actions
            'requires_review': bool(is_fraud),
            'escalate_to_tier2': risk_level == 'HIGH',
            'run_sanctions_check': bool(is_fraud),
            
            # Model agreement
            'models_agree': (iso_score >= self.iso_threshold) == (lgb_prob >= self.lgb_threshold)
        }
        
        return result
    
    def _ensemble_decision(self, iso_score: float, lgb_prob: float) -> Tuple[bool, float, str]:
        """
        Make ensemble decision based on both models
        
        Args:
            iso_score: Isolation Forest anomaly score
            lgb_prob: LightGBM fraud probability
            
        Returns:
            (is_fraud, confidence, risk_level)
        """
        # Check if both models agree on fraud
        iso_fraud = iso_score >= self.iso_threshold
        lgb_fraud = lgb_prob >= self.lgb_threshold
        
        if iso_fraud and lgb_fraud:
            # Both agree it's fraud - HIGH confidence
            confidence = (iso_score + lgb_prob) / 2
            
            if confidence >= 0.8:
                risk_level = 'HIGH'
            elif confidence >= 0.6:
                risk_level = 'MEDIUM'
            else:
                risk_level = 'MEDIUM'
            
            return True, confidence, risk_level
        
        elif not iso_fraud and not lgb_fraud:
            # Both agree it's legitimate - LOW risk
            confidence = 1 - ((iso_score + lgb_prob) / 2)
            return False, confidence, 'LOW'
        
        else:
            # Models disagree - use LightGBM (more accurate) but flag for review
            is_fraud = lgb_fraud
            confidence = lgb_prob if lgb_fraud else (1 - lgb_prob)
            
            # When models disagree, elevate risk level
            if lgb_prob >= 0.7 or iso_score >= 0.7:
                risk_level = 'MEDIUM'
            else:
                risk_level = 'LOW' if not is_fraud else 'MEDIUM'
            
            return is_fraud, confidence, risk_level
    
    def _get_risk_level(self, probability: float) -> str:
        """Determine risk level from probability"""
        if probability >= 0.8:
            return 'HIGH'
        elif probability >= 0.5:
            return 'MEDIUM'
        else:
            return 'LOW'
    
    def predict_batch(self, transactions: pd.DataFrame, customers: pd.DataFrame) -> pd.DataFrame:
        """
        Predict fraud for batch of transactions
        
        Args:
            transactions: Transaction DataFrame
            customers: Customer DataFrame
            
        Returns:
            DataFrame with predictions
        """
        print(f"🔄 Processing {len(transactions)} transactions with hybrid system...")
        
        # Engineer features
        features = self.feature_engineer.transform(transactions, customers)
        
        # Get predictions from both models
        X_iso = features[self.iso_detector.feature_names]
        _, iso_scores = self.iso_detector.predict(X_iso)
        
        X_lgb = features[self.lgb_classifier.feature_names]
        lgb_probs = self.lgb_classifier.predict_proba(X_lgb)
        
        # Add to results
        results = transactions.copy()
        results['iso_anomaly_score'] = iso_scores
        results['lgb_fraud_probability'] = lgb_probs
        
        # Apply ensemble logic for each transaction
        if self.use_ensemble:
            ensemble_results = [
                self._ensemble_decision(iso, lgb) 
                for iso, lgb in zip(iso_scores, lgb_probs)
            ]
            
            results['predicted_fraud'] = [r[0] for r in ensemble_results]
            results['confidence'] = [r[1] for r in ensemble_results]
            results['risk_level'] = [r[2] for r in ensemble_results]
        else:
            results['predicted_fraud'] = (lgb_probs >= self.lgb_threshold).astype(int)
            results['confidence'] = lgb_probs
            results['risk_level'] = pd.cut(
                lgb_probs,
                bins=[0, 0.5, 0.8, 1.0],
                labels=['LOW', 'MEDIUM', 'HIGH']
            )
        
        # Add model agreement flag
        results['models_agree'] = (
            (iso_scores >= self.iso_threshold) == 
            (lgb_probs >= self.lgb_threshold)
        )
        
        # Summary
        n_fraud = results['predicted_fraud'].sum()
        n_high = (results['risk_level'] == 'HIGH').sum()
        n_medium = (results['risk_level'] == 'MEDIUM').sum()
        n_low = (results['risk_level'] == 'LOW').sum()
        agreement_rate = results['models_agree'].mean()
        
        print(f"\n✅ Batch prediction complete!")
        print(f"   - Fraud detected: {n_fraud} ({n_fraud/len(results)*100:.1f}%)")
        print(f"   - HIGH risk: {n_high}")
        print(f"   - MEDIUM risk: {n_medium}")
        print(f"   - LOW risk: {n_low}")
        print(f"   - Model agreement: {agreement_rate*100:.1f}%")
        
        return results


if __name__ == "__main__":
    print("\n" + "="*70)
    print("HYBRID FRAUD DETECTOR - TEST")
    print("="*70)
    
    # Load test data
    print("\n📂 Loading test data...")
    test_data = pd.read_csv('../../data/processed/test_predictions.csv')
    test_data['timestamp'] = pd.to_datetime(test_data['timestamp'])  # ADD THIS LINE
    customers = pd.read_csv('../../data/raw/customers.csv')
    
    # Initialize hybrid detector
    detector = HybridFraudDetector(
        isolation_forest_path='../../data/models/isolation_forest_detector.pkl',
        lightgbm_path='../../data/models/lightgbm_classifier.pkl',
        feature_engineer_path='../../data/models/feature_engineer.pkl',
        iso_threshold=0.5,
        lgb_threshold=0.5,
        use_ensemble=True
    )
    
    # Test single prediction
    print("\n" + "="*70)
    print("TEST: Single Transaction (Hybrid Approach)")
    print("="*70)
    
    fraud_txn = test_data[test_data['is_fraud'] == 1].iloc[0]
    customer = customers[customers['customer_id'] == fraud_txn['customer_id']].iloc[0]
    
    transaction_dict = {
        'transaction_id': fraud_txn['transaction_id'],
        'timestamp': fraud_txn['timestamp'],
        'customer_id': fraud_txn['customer_id'],
        'amount': fraud_txn['amount'],
        'currency': fraud_txn['currency'],
        'transaction_type': fraud_txn['transaction_type'],
        'sender_country': fraud_txn['sender_country'],
        'receiver_country': fraud_txn['receiver_country']
    }
    
    result = detector.predict_single(transaction_dict, customer.to_dict())
    
    print("\n📋 Hybrid Analysis Result:")
    print(f"   - Fraud Detected: {'YES ⚠️' if result['is_fraud'] else 'NO ✅'}")
    print(f"   - Confidence: {result['confidence']:.4f}")
    print(f"   - Risk Level: {result['risk_level']}")
    print(f"\n   Model Scores:")
    print(f"   - Isolation Forest: {result['isolation_forest_score']:.4f}")
    print(f"   - LightGBM: {result['lightgbm_probability']:.4f}")
    print(f"   - Models Agree: {result['models_agree']}")
    print(f"\n   Actions:")
    print(f"   - Requires Review: {result['requires_review']}")
    print(f"   - Escalate to Tier 2: {result['escalate_to_tier2']}")
    print(f"   - Run Sanctions Check: {result['run_sanctions_check']}")
    
    print(f"\n📊 Ground Truth: {'Fraud' if fraud_txn['is_fraud'] == 1 else 'Legitimate'}")
    
    # Test batch
    print("\n" + "="*70)
    print("TEST: Batch Prediction")
    print("="*70)
    
    sample = test_data.sample(n=100, random_state=42)
    batch_results = detector.predict_batch(sample, customers)
    
    print("\n📊 High Risk Transactions:")
    high_risk = batch_results[batch_results['risk_level'] == 'HIGH'].sort_values('confidence', ascending=False)
    if len(high_risk) > 0:
        print(high_risk[['transaction_id', 'amount', 'is_fraud', 'confidence', 
                        'models_agree']].head(5).to_string(index=False))
    
    print("\n✅ Testing complete!")
    