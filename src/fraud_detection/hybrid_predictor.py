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
    
    def predict_single(self, transaction: Dict, customer: Dict,
                       transaction_history: list = None) -> Dict:
        """
        Predict fraud for a single transaction using hybrid approach.

        Args:
            transaction: Transaction data dict for the current transaction.
            customer: Customer data dict.
            transaction_history: Optional list of prior transaction dicts for the
                same customer (from DB). When provided, velocity and
                customer-relative amount features are computed from real history
                rather than neutral defaults, so the model output actually
                reflects the transaction amount and behaviour.

        Returns:
            Comprehensive prediction result
        """
        customer_df = pd.DataFrame([customer])

        if transaction_history:
            # Build a combined DataFrame: history rows first, current row last.
            all_txns = transaction_history + [transaction]
            transaction_df = pd.DataFrame(all_txns)

            # Compute a temporary customer profile from real history so that
            # amount_to_customer_avg_ratio reflects actual behaviour.
            # We patch the feature_engineer profile in a thread-safe manner
            # (copy-on-write) to avoid mutating shared global state.
            hist_amounts = [
                (t['amount'] / 28) if t.get('currency') == 'ZWL' else t['amount']
                for t in transaction_history if t.get('amount')
            ]
            if hist_amounts:
                import numpy as _np
                import threading as _th
                cid = transaction['customer_id']
                temp_profile = {
                    'avg_amount':    float(_np.mean(hist_amounts)),
                    'std_amount':    float(_np.std(hist_amounts)) if len(hist_amounts) > 1 else 0.0,
                    'median_amount': float(_np.median(hist_amounts)),
                    'txn_count':     len(hist_amounts),
                }
                # Use a per-instance lock to prevent concurrent requests from
                # corrupting the shared customer_profiles dict.
                if not hasattr(self, '_profile_lock'):
                    self._profile_lock = _th.Lock()
                with self._profile_lock:
                    previous = self.feature_engineer.customer_profiles.get(cid)
                    self.feature_engineer.customer_profiles[cid] = temp_profile
                    try:
                        features = self.feature_engineer.transform(transaction_df, customer_df)
                    finally:
                        # Always restore original state
                        if previous is None:
                            self.feature_engineer.customer_profiles.pop(cid, None)
                        else:
                            self.feature_engineer.customer_profiles[cid] = previous
            else:
                features = self.feature_engineer.transform(transaction_df, customer_df)
        else:
            transaction_df = pd.DataFrame([transaction])

        # Ensure timestamp is datetime across all rows
        transaction_df['timestamp'] = pd.to_datetime(transaction_df['timestamp'])

        # Engineer features on the full frame (history gives real velocity context)
        features = self.feature_engineer.transform(transaction_df, customer_df)

        # We only want the prediction for the LAST row (the current transaction)
        features = features.tail(1).reset_index(drop=True)
        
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
        
        # Identify which specific fraud patterns are triggered by the feature values
        fraud_patterns = self._identify_fraud_patterns(features, transaction)

        # Ensure that if the ML models flag the transaction as fraud, a pattern is explicitly named
        if is_fraud and not fraud_patterns:
            fraud_patterns.append({
                'code': 'AI_ANOMALY',
                'label': 'AI-Detected Anomaly',
                'detail': 'The machine learning models detected anomalous behavior consistent with fraud, although it did not match strictly hardcoded typologies.',
                'severity': 'HIGH' if risk_level in ['HIGH', 'CRITICAL'] else 'MEDIUM'
            })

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
            'models_agree': (iso_score >= self.iso_threshold) == (lgb_prob >= self.lgb_threshold),

            # Named fraud patterns identified from feature values
            'fraud_patterns': fraud_patterns
        }
        
        return result
    
    def _identify_fraud_patterns(self, features: 'pd.DataFrame', transaction: Dict) -> list:
        """
        Examine the engineered feature values for the current transaction and
        return a list of named fraud-pattern dicts that are triggered.

        Each dict has:
            code     – machine-readable identifier
            label    – short analyst-facing name
            detail   – one-sentence explanation
            severity – CRITICAL | HIGH | MEDIUM | LOW
        """
        patterns = []
        row = features.iloc[0]
        amount = transaction.get('amount', 0)
        currency = transaction.get('currency', 'USD')
        usd = amount / 28 if currency == 'ZWL' else amount

        HIGH_RISK = {'IR', 'KP', 'SY', 'AF', 'YE', 'VE', 'CU', 'SO'}
        HIGH_RISK_NAMES = {
            'IR': 'Iran', 'KP': 'North Korea', 'SY': 'Syria',
            'AF': 'Afghanistan', 'YE': 'Yemen', 'VE': 'Venezuela',
            'CU': 'Cuba', 'SO': 'Somalia'
        }

        # 1. Structuring / Smurfing
        if row.get('is_structured', 0) == 1 or (9000 <= usd < 10000):
            patterns.append({
                'code': 'STRUCTURING',
                'label': 'Structuring / Smurfing',
                'detail': f'Amount (${usd:,.0f}) is just below the $10,000 reporting threshold — a classic technique to avoid mandatory filing.',
                'severity': 'HIGH'
            })

        # 2. Amount anomaly vs customer profile
        ratio = float(row.get('amount_to_customer_avg_ratio', 1.0))
        if ratio >= 5.0:
            patterns.append({
                'code': 'AMOUNT_ANOMALY',
                'label': 'Extreme Amount Deviation',
                'detail': f'Amount is {ratio:.1f}× the customer\'s typical transaction — highly unusual behaviour.',
                'severity': 'HIGH'
            })
        elif ratio >= 3.0:
            patterns.append({
                'code': 'AMOUNT_ANOMALY',
                'label': 'Unusual Amount vs Profile',
                'detail': f'Amount is {ratio:.1f}× the customer\'s typical transaction, which is outside normal behaviour.',
                'severity': 'MEDIUM'
            })

        # 3. High value (use USD-equivalent so the condition matches the displayed figure)
        if usd >= 10000 and 'STRUCTURING' not in [p['code'] for p in patterns]:
            patterns.append({
                'code': 'HIGH_VALUE',
                'label': 'High-Value Transaction',
                'detail': f'Amount (${usd:,.0f}) exceeds the $10,000 elevated-risk threshold.',
                'severity': 'MEDIUM'
            })

        # 4. Rapid transaction sequence (velocity in 1 hour)
        txn_1h = int(row.get('txn_count_1h', 0))
        if txn_1h >= 3:
            patterns.append({
                'code': 'VELOCITY_RAPID',
                'label': 'Rapid Transaction Sequence',
                'detail': f'{txn_1h} transactions from this customer in the last hour — possible layering.',
                'severity': 'HIGH'
            })
        elif row.get('is_rapid_sequence', 0) == 1:
            patterns.append({
                'code': 'VELOCITY_RAPID',
                'label': 'Rapid Transaction Sequence',
                'detail': 'Transaction occurred less than 30 minutes after previous transaction — possible layering.',
                'severity': 'HIGH'
            })

        # 5. High daily frequency
        txn_24h = int(row.get('txn_count_24h', 0))
        if (row.get('high_frequency_24h', 0) == 1 or txn_24h >= 5) and txn_1h < 3:
            patterns.append({
                'code': 'HIGH_FREQUENCY',
                'label': 'High Transaction Frequency',
                'detail': f'{txn_24h} transactions from this customer in 24 hours — possible layering.',
                'severity': 'MEDIUM'
            })

        # 6. Off-hours activity
        if row.get('is_night_time', 0) == 1:
            hour = int(row.get('hour', 0))
            patterns.append({
                'code': 'OFF_HOURS',
                'label': 'Off-Hours Activity',
                'detail': f'Transaction submitted at {hour:02d}:00 (22:00–05:00 window) — outside normal business hours.',
                'severity': 'LOW'
            })

        # 7. High-risk destination
        recv = transaction.get('receiver_country', '')
        if row.get('receiver_is_high_risk', 0) == 1 or recv in HIGH_RISK:
            name = HIGH_RISK_NAMES.get(recv, recv)
            patterns.append({
                'code': 'HIGH_RISK_DEST',
                'label': 'High-Risk Destination',
                'detail': f'Funds routed to {name} ({recv}), which is subject to AML restrictions.',
                'severity': 'CRITICAL'
            })

        # 8. High-risk sender
        send = transaction.get('sender_country', '')
        if row.get('sender_is_high_risk', 0) == 1 or send in HIGH_RISK:
            name = HIGH_RISK_NAMES.get(send, send)
            patterns.append({
                'code': 'HIGH_RISK_SENDER',
                'label': 'High-Risk Origin',
                'detail': f'Funds originating from {name} ({send}), which is subject to AML restrictions.',
                'severity': 'CRITICAL'
            })

        # 9. New account
        age = float(row.get('account_age_days', 365))
        if age < 30:
            patterns.append({
                'code': 'NEW_ACCOUNT',
                'label': 'New Account Behaviour',
                'detail': f'Account is only {int(age)} days old — new accounts making large transfers are a risk indicator.',
                'severity': 'MEDIUM'
            })

        # 10. KYC incomplete
        if row.get('kyc_incomplete', 0) == 1:
            patterns.append({
                'code': 'KYC_INCOMPLETE',
                'label': 'Incomplete KYC',
                'detail': 'This customer\'s Know Your Customer verification is not complete.',
                'severity': 'HIGH'
            })

        # 11. Wire transfer risk
        if row.get('is_wire_transfer', 0) == 1 and usd >= 1000:
            patterns.append({
                'code': 'WIRE_TRANSFER_RISK',
                'label': 'Wire Transfer Risk',
                'detail': f'International wire transfer of ${usd:,.0f} — wire transfers are a common vehicle for money laundering.',
                'severity': 'LOW'
            })

        # Sort: CRITICAL first, then HIGH, MEDIUM, LOW
        order = {'CRITICAL': 0, 'HIGH': 1, 'MEDIUM': 2, 'LOW': 3}
        patterns.sort(key=lambda p: order.get(p['severity'], 9))
        return patterns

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
    