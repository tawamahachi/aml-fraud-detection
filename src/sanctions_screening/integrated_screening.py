import pandas as pd
import numpy as np
from typing import Dict
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

# Graph network layer — imported lazily so the system boots
# even without neo4j installed (fail-open design).
try:
    from fraud_detection.graph_features import get_graph_features, ZEROED_FEATURES
    from fraud_detection.aml_patterns import detect_patterns
    from fraud_detection.graph_db import upsert_transaction as graph_upsert
    _GRAPH_AVAILABLE = True
except ImportError:
    _GRAPH_AVAILABLE = False
    ZEROED_FEATURES = {
        "degree_in": 0, "degree_out": 0, "unique_counterparties": 0,
        "shared_device_accounts": 0, "shared_ip_accounts": 0,
        "has_cycle": False, "max_chain_depth": 0, "rapid_fan_in": False,
        "total_volume_24h": 0.0, "graph_risk_score": 0.0,
    }

from sanctions_screening.sanctions_matcher import SanctionsMatcher

class IntegratedAMLSystem:
    """
    Integrated AML system combining fraud detection and sanctions screening
    """
    
    def __init__(self,
                 isolation_forest_path: str,
                 lightgbm_path: str,
                 feature_engineer_path: str,
                 sanctions_list_path: str = None,
                 use_api_sanctions: bool = True,
                 cache_dir: str = 'data/sanctions_lists',
                 cache_hours: int = 24,
                 iso_threshold: float = 0.3,
                 lgb_threshold: float = 0.15):
        """
        Initialize integrated system

        Args:
            isolation_forest_path: Path to Isolation Forest model
            lightgbm_path: Path to LightGBM model
            feature_engineer_path: Path to feature engineer
            sanctions_list_path: Path to sanctions list CSV (optional if using API)
            use_api_sanctions: Use API to fetch live sanctions lists (default: True)
            cache_dir: Directory to cache downloaded sanctions lists
            cache_hours: Hours before sanctions cache expires
        """
        print("="*70)
        print("🛡️  INITIALIZING INTEGRATED AML SYSTEM")
        print("="*70)

        # Load fraud detection system
        print("\n📊 Loading fraud detection models...")
        from fraud_detection.hybrid_predictor import HybridFraudDetector

        self.fraud_detector = HybridFraudDetector(
            isolation_forest_path=isolation_forest_path,
            lightgbm_path=lightgbm_path,
            feature_engineer_path=feature_engineer_path,
            iso_threshold=iso_threshold,
            lgb_threshold=lgb_threshold,
            use_ensemble=False  # Use LightGBM only (more accurate)
        )

        # Load sanctions matcher
        print("\n🔍 Loading sanctions screening...")
        self.sanctions_matcher = SanctionsMatcher(
            exact_match_threshold=100,
            fuzzy_match_threshold=85,
            phonetic_match_threshold=80,
            use_api=use_api_sanctions,
            cache_dir=cache_dir,
            cache_hours=cache_hours
        )

        # Load sanctions list (from API or file)
        if use_api_sanctions:
            self.sanctions_matcher.load_sanctions_list()
        else:
            if sanctions_list_path is None:
                raise ValueError("sanctions_list_path is required when use_api_sanctions=False")
            self.sanctions_matcher.load_sanctions_list(sanctions_list_path)

        print("\n✅ Integrated AML system ready!")
    
    def screen_transaction(self,
                          transaction: Dict,
                          customer: Dict,
                          sender_name: str = None,
                          receiver_name: str = None,
                          on_cooldown: bool = False,
                          transaction_history: list = None) -> Dict:
        """
        Complete AML screening: fraud detection + sanctions check + graph analysis.

        Args:
            transaction: Transaction data
            customer: Customer data
            sender_name: Sender's name (optional, defaults to customer)
            receiver_name: Receiver's name (required)
            transaction_history: Optional list of prior transaction dicts for the
                same customer. Passed to the fraud detector so velocity and
                customer-relative features are computed from real history.

        Returns:
            Complete screening result
        """
        # ── Graph pre-fetch (fail-open) ──────────────────────────────────────
        # Run BEFORE the ML models so graph features are available for
        # post-model risk score adjustment. Returns zeroed dict if Neo4j is
        # unreachable.
        sender_id = str(transaction.get('customer_id', 'UNKNOWN'))
        if _GRAPH_AVAILABLE:
            graph_features = get_graph_features(sender_id)
            graph_patterns = detect_patterns(sender_id)
        else:
            graph_features = dict(ZEROED_FEATURES)
            graph_patterns = []

        # Step 1: Fraud Detection
        fraud_result = self.fraud_detector.predict_single(
            transaction, customer,
            transaction_history=transaction_history
        )

        # Debug: Print fraud detection results
        print(f"💳 TXN {transaction.get('transaction_id')}: Amount=${transaction['amount']:.2f} | "
              f"LGB Prob={fraud_result['lightgbm_probability']:.3f} | "
              f"ISO Score={fraud_result['isolation_forest_score']:.3f} | "
              f"Fraud={fraud_result['is_fraud']}")

        # Rule-based fraud detection (complement ML model)
        rule_triggered = False
        if not on_cooldown:
            rule_based_fraud = self._check_rule_based_fraud(transaction, customer)
            if rule_based_fraud['is_suspicious']:
                rule_triggered = True
                fraud_result['is_fraud'] = True
                fraud_result['confidence'] = max(fraud_result['confidence'], rule_based_fraud['confidence'])
                fraud_result['risk_level'] = rule_based_fraud['risk_level']
                print(f"  🚨 RULE-BASED FRAUD DETECTED: {rule_based_fraud['reason']}")
        else:
            print(f"  ⏸  Customer on cooldown — rule-based checks skipped")
        fraud_result['rule_triggered'] = rule_triggered

        # Convert to USD equivalent for rule thresholds
        usd_equiv = transaction['amount']
        if transaction.get('currency') == 'ZWL':
            usd_equiv = transaction['amount'] / 28

        # Step 2: Sanctions Screening (only if fraud detected or high value)
        run_sanctions_check = (
            fraud_result['is_fraud'] or 
            usd_equiv > 10000 or
            transaction['receiver_country'] in ['IR', 'KP', 'SY', 'CU', 'VE']
        )
        
        if run_sanctions_check:
            # Use customer name if sender_name not provided
            if sender_name is None:
                sender_name = f"Customer {customer['customer_id']}"
            
            # Check sanctions
            sanctions_result = self.sanctions_matcher.check_transaction(
                sender_name=sender_name,
                receiver_name=receiver_name if receiver_name else "Unknown Receiver",
                sender_country=transaction.get('sender_country'),
                receiver_country=transaction.get('receiver_country')
            )
        else:
            sanctions_result = {
                'transaction_sanctioned': False,
                'overall_confidence': 0,
                'sender_check': {'is_match': False, 'match_type': 'SKIPPED'},
                'receiver_check': {'is_match': False, 'match_type': 'SKIPPED'},
                'risk_level': 'NOT_CHECKED'
            }
        
        # Step 3: Combine Results (with graph features)
        combined_result = self._combine_results(
            fraud_result, sanctions_result, transaction,
            graph_features=graph_features,
            graph_patterns=graph_patterns,
        )

        # ── Graph post-write (background, non-blocking) ──────────────────────
        # Upsert this transaction into the graph AFTER screening completes
        # so the graph reflects the current state on the next screen call.
        if _GRAPH_AVAILABLE:
            try:
                graph_upsert({
                    **transaction,
                    "sender_id":   sender_id,
                    "receiver_id": transaction.get('receiver_id', 'UNKNOWN'),
                })
            except Exception:
                pass  # fail-open: graph write failure never breaks screening

        return combined_result

    def _compute_priority_tier(self, iso_score: float, lgb_prob: float,
                               rule_triggered: bool, sanctions_hit: bool) -> str:
        """Assign a priority tier used to sort the analyst queue."""
        if sanctions_hit or (lgb_prob >= 0.7 and iso_score >= 0.6):
            return 'CRITICAL'
        if lgb_prob >= 0.4 or (rule_triggered and iso_score >= 0.3):
            return 'HIGH'
        if lgb_prob >= 0.15 or rule_triggered:
            return 'MEDIUM'
        return 'LOW'

    def _check_rule_based_fraud(self, transaction: Dict, customer: Dict) -> Dict:
        """
        Rule-based fraud detection for known patterns
        Complements ML model with explicit rules
        """
        amount = transaction.get('amount', 0)
        currency = transaction.get('currency', 'USD')
        usd_equiv = amount / 28 if currency == 'ZWL' else amount
        receiver_country = transaction.get('receiver_country', '')

        # Rule 1: Structuring (just below $10k reporting threshold)
        if 9000 <= usd_equiv < 10000:
            return {
                'is_suspicious': True,
                'confidence': 0.75,
                'risk_level': 'HIGH',
                'reason': 'Structuring - Amount just below $10k threshold'
            }

        # Rule 2: Unusually high value (>$20k)
        if usd_equiv > 20000:
            return {
                'is_suspicious': True,
                'confidence': 0.70,
                'risk_level': 'HIGH',
                'reason': f'High value transaction - ${usd_equiv:,.2f}'
            }

        # Rule 3: High-risk country
        high_risk_countries = ['IR', 'KP', 'SY', 'AF', 'YE', 'VE', 'CU']
        if receiver_country in high_risk_countries:
            return {
                'is_suspicious': True,
                'confidence': 0.65,
                'risk_level': 'HIGH',
                'reason': f'High-risk destination country: {receiver_country}'
            }

        # Rule 4: Moderate high value
        if usd_equiv > 15000:
            return {
                'is_suspicious': True,
                'confidence': 0.55,
                'risk_level': 'MEDIUM',
                'reason': f'Elevated transaction amount - ${usd_equiv:,.2f}'
            }

        return {
            'is_suspicious': False,
            'confidence': 0,
            'risk_level': 'LOW',
            'reason': None
        }

    def _generate_explanation(self, fraud_result: Dict, sanctions_result: Dict, 
                               transaction: Dict, is_blocked: bool, is_flagged: bool,
                               overall_risk: str) -> list:
        """
        Generate plain-English explanations for why a transaction was 
        approved, flagged, or blocked. Designed so a non-expert can understand.
        """
        explanations = []
        amount = transaction.get('amount', 0)
        currency = transaction.get('currency', 'USD')
        receiver_country = transaction.get('receiver_country', '')
        sender_country = transaction.get('sender_country', '')
        iso_score = fraud_result.get('isolation_forest_score', 0)
        lgb_prob = fraud_result.get('lightgbm_probability', 0)

        high_risk_countries = {
            'IR': 'Iran', 'KP': 'North Korea', 'SY': 'Syria',
            'AF': 'Afghanistan', 'YE': 'Yemen', 'VE': 'Venezuela', 'CU': 'Cuba'
        }

        # --- 2. Amount analysis (moved up for usd_equiv) ---
        if currency == 'ZWL':
            usd_equiv = amount / 28
            amt_display = f"ZWL {amount:,.2f} (approximately US${usd_equiv:,.0f})"
        else:
            usd_equiv = amount
            amt_display = f"US${amount:,.2f}"

        # --- 1. Overall verdict (always first) ---
        if is_blocked:
            explanations.append("🚫 This transaction was BLOCKED because a person or entity involved matches an international sanctions list.")
        elif is_flagged:
            reasons = []
            if fraud_result.get('is_fraud'):
                reasons.append("suspicious patterns were detected")
            if 9000 <= usd_equiv < 10000:
                reasons.append("the amount appears structured to avoid reporting thresholds")
            if usd_equiv > 20000:
                reasons.append("the amount is unusually high")
            elif usd_equiv > 15000:
                reasons.append("the amount is elevated")
            if receiver_country in high_risk_countries:
                reasons.append(f"the destination is a high-risk country ({high_risk_countries[receiver_country]})")
            if not reasons:
                reasons.append("the system detected potential risk factors")
            explanations.append(f"⚠️ This transaction was FLAGGED for review because {', '.join(reasons)}.")
        else:
            explanations.append("✅ This transaction was APPROVED — no significant risk factors were identified.")

        if 9000 <= usd_equiv < 10000:
            explanations.append(f"💰 The amount ({amt_display}) is just below the US$10,000 reporting threshold. This pattern is known as 'structuring' — a common technique used to avoid triggering mandatory reports.")
        elif usd_equiv > 20000:
            explanations.append(f"💰 The amount ({amt_display}) is very high and exceeds the US$20,000 elevated-risk threshold, which requires additional scrutiny.")
        elif usd_equiv > 15000:
            explanations.append(f"💰 The amount ({amt_display}) is above the US$15,000 monitoring threshold, which warrants closer attention.")
        elif usd_equiv > 10000:
            explanations.append(f"💰 The amount ({amt_display}) is moderate and within the range that triggers standard compliance checks.")
        else:
            explanations.append(f"💰 The amount ({amt_display}) is relatively small and within normal transaction ranges.")

        # --- 3. AI model analysis (simplified for non-experts) ---
        if iso_score >= 0.6 and lgb_prob >= 0.15:
            explanations.append("🤖 Both AI models agree this transaction looks suspicious — it has unusual characteristics AND matches known fraud patterns.")
        elif iso_score >= 0.6 and lgb_prob < 0.15:
            explanations.append("🤖 The AI found this transaction to be unusual compared to typical transactions, but it does not closely match known fraud patterns. This could be a legitimate but uncommon transaction.")
        elif iso_score < 0.3 and lgb_prob < 0.15:
            explanations.append("🤖 The AI analysis shows this transaction looks normal — it matches typical transaction patterns and does not resemble known fraud.")
        elif lgb_prob >= 0.15:
            explanations.append("🤖 The AI detected patterns in this transaction that match known fraud behavior, even though the transaction doesn't appear highly unusual on the surface.")
        else:
            explanations.append("🤖 The AI models did not detect strong indicators of fraud in this transaction.")

        # --- 4. Geography analysis ---
        if receiver_country in high_risk_countries:
            country_name = high_risk_countries[receiver_country]
            explanations.append(f"🌍 The money is being sent to {country_name} ({receiver_country}), which is on the international high-risk countries list due to sanctions or terrorism financing concerns.")
        elif sender_country == receiver_country:
            explanations.append(f"🌍 This is a domestic transaction within {sender_country} — domestic transfers are generally lower risk.")
        else:
            explanations.append(f"🌍 The transaction route ({sender_country} → {receiver_country}) is a common corridor and is not associated with elevated risk.")

        # --- 5. Sanctions screening ---
        if sanctions_result.get('transaction_sanctioned'):
            confidence = sanctions_result.get('overall_confidence', 0)
            sender_hit = sanctions_result.get('sender_check', {}).get('is_match', False)
            receiver_hit = sanctions_result.get('receiver_check', {}).get('is_match', False)
            who = "sender" if sender_hit else "receiver" if receiver_hit else "a party"
            explanations.append(f"🔍 The {who}'s name matched an entry on an international sanctions list with {confidence:.0f}% confidence. Transactions with sanctioned individuals or entities are automatically blocked by law.")
        else:
            explanations.append("🔍 Neither the sender nor receiver matched any entries on international sanctions lists (UN, OFAC, EU).")

        return explanations

    def _combine_results(self, fraud_result: Dict, sanctions_result: Dict, transaction: Dict,
                         graph_features: Dict = None, graph_patterns: list = None) -> Dict:
        """Combine fraud detection, sanctions, and graph network results."""
        
        # Determine final decision
        is_blocked = sanctions_result['transaction_sanctioned']

        # Determine overall risk
        if sanctions_result['transaction_sanctioned']:
            if sanctions_result['risk_level'] == 'CRITICAL':
                overall_risk = 'CRITICAL'
            else:
                overall_risk = 'HIGH'
        elif fraud_result['risk_level'] == 'HIGH':
            overall_risk = 'HIGH'
        elif fraud_result['risk_level'] == 'MEDIUM' or sanctions_result['risk_level'] == 'HIGH':
            overall_risk = 'MEDIUM'
        else:
            overall_risk = 'LOW'

        # ── Graph risk adjustment ────────────────────────────────────────────
        # Apply 0.3 penalty to the composite risk signal when the graph
        # confirms round-tripping or smurfing — regardless of LightGBM output.
        # This elevates the overall_risk without retraining the existing model.
        gf = graph_features or {}
        graph_penalty = 0.0
        if gf.get('has_cycle', False):
            graph_penalty += 0.3     # Round-trip = strongest AML signal
        if gf.get('rapid_fan_in', False):
            graph_penalty += 0.3     # Smurfing signal
        graph_penalty = min(graph_penalty, 0.5)  # cap combined penalty

        graph_risk_score = float(gf.get('graph_risk_score', 0.0))

        # Elevate overall_risk based on graph signals
        if graph_penalty >= 0.3 or graph_risk_score >= 0.8:
            if overall_risk in ('LOW', 'MEDIUM'):
                overall_risk = 'HIGH'
        elif graph_risk_score >= 0.6 and overall_risk == 'LOW':
            overall_risk = 'MEDIUM'

        # Only flag transactions that actually need analyst review (MEDIUM or above).
        # Using raw fraud_result['is_fraud'] caused LOW-risk transactions to be flagged
        # when the LGB probability barely crossed the very low 0.15 threshold.
        is_flagged = is_blocked or overall_risk in ('MEDIUM', 'HIGH', 'CRITICAL')

        # Determine priority tier for analyst queue
        priority_tier = self._compute_priority_tier(
            iso_score=fraud_result.get('isolation_forest_score', 0),
            lgb_prob=fraud_result.get('lightgbm_probability', 0),
            rule_triggered=fraud_result.get('rule_triggered', False),
            sanctions_hit=sanctions_result['transaction_sanctioned']
        )

        # Determine actions
        actions = self._determine_actions(is_blocked, overall_risk, fraud_result, sanctions_result)

        # Generate human-readable explanations
        explanations = self._generate_explanation(
            fraud_result, sanctions_result, transaction,
            is_blocked, is_flagged, overall_risk
        )
        
        # Build matched entities explicitly
        matched_entities = []
        if sanctions_result.get('sender_check', {}).get('is_match'):
            sc = sanctions_result['sender_check']
            sc['party'] = 'Sender'
            matched_entities.append(sc)
        if sanctions_result.get('receiver_check', {}).get('is_match'):
            rc = sanctions_result['receiver_check']
            rc['party'] = 'Receiver'
            matched_entities.append(rc)

        return {
            'transaction_id': transaction.get('transaction_id', 'N/A'),
            'timestamp': str(transaction.get('timestamp', '')),
            'amount': transaction.get('amount', 0),

            # Overall assessment
            'is_blocked': is_blocked,
            'is_flagged': is_flagged,
            'overall_risk_level': overall_risk,

            # Fraud detection results
            'fraud_detected': fraud_result['is_fraud'],
            'fraud_confidence': fraud_result['confidence'],
            'fraud_risk_level': fraud_result['risk_level'],
            'iso_score': fraud_result['isolation_forest_score'],
            'lgb_probability': fraud_result['lightgbm_probability'],

            # Sanctions results
            'sanctions_match': sanctions_result['transaction_sanctioned'],
            'sanctions_confidence': sanctions_result['overall_confidence'],
            'sanctions_risk_level': sanctions_result['risk_level'],
            'sender_sanctioned': sanctions_result['sender_check']['is_match'],
            'receiver_sanctioned': sanctions_result['receiver_check']['is_match'],
            'matched_entities': matched_entities,

            # Priority tier (CRITICAL / HIGH / MEDIUM / LOW)
            'priority_tier': priority_tier,

            # Named fraud patterns from feature analysis (ML + graph combined)
            'fraud_patterns': fraud_result.get('fraud_patterns', []),

            # Graph network intelligence
            'graph_features': gf,
            'graph_patterns': graph_patterns or [],
            'graph_risk_score': graph_risk_score,
            'graph_penalty_applied': graph_penalty > 0,

            # Actions
            'actions': actions,

            # Human-readable explanations
            'explanations': explanations,

            # Full details
            'fraud_details': fraud_result,
            'sanctions_details': sanctions_result
        }
    
    def _determine_actions(self, is_blocked: bool, overall_risk: str, 
                          fraud_result: Dict, sanctions_result: Dict) -> list[str]:
        """Determine required actions"""
        actions = []
        
        if is_blocked:
            actions.append("🚫 BLOCK TRANSACTION IMMEDIATELY")
            actions.append("📋 File Suspicious Activity Report (SAR)")
            actions.append("👮 Notify law enforcement")
            actions.append("🔒 Freeze related accounts")
        
        if overall_risk == 'CRITICAL':
            actions.append("🚨 CRITICAL ALERT - Immediate escalation required")
            actions.append("📞 Contact compliance officer")
        
        if overall_risk == 'HIGH':
            actions.append("⚠️  Hold transaction for Tier 2 review")
            actions.append("🔍 Conduct enhanced due diligence")
            actions.append("📄 Request additional documentation")
        
        if overall_risk == 'MEDIUM':
            actions.append("📌 Flag for Tier 1 review")
            actions.append("👁️  Monitor customer activity (48 hours)")
        
        if fraud_result['is_fraud']:
            actions.append("🔎 Investigate fraud patterns")
            actions.append("📊 Review customer transaction history")
        
        if sanctions_result['transaction_sanctioned']:
            actions.append("📋 Document sanctions match details")
            actions.append("✉️  Report to OFAC (if US-related)")
        
        if not actions:
            actions.append("✅ Process transaction normally")
        
        return actions


if __name__ == "__main__":
    print("\n" + "="*70)
    print("INTEGRATED AML SYSTEM - TEST")
    print("="*70)
    
    # Initialize integrated system
    system = IntegratedAMLSystem(
        isolation_forest_path='../../data/models/isolation_forest_detector.pkl',
        lightgbm_path='../../data/models/lightgbm_classifier.pkl',
        feature_engineer_path='../../data/models/feature_engineer.pkl',
        sanctions_list_path='../../data/sanctions_lists/master_sanctions_list.csv'
    )
    
    # Load test data
    print("\n📂 Loading test data...")
    transactions = pd.read_csv('../../data/processed/test_predictions.csv')
    transactions['timestamp'] = pd.to_datetime(transactions['timestamp'])
    customers = pd.read_csv('../../data/raw/customers.csv')
    sanctions = pd.read_csv('../../data/sanctions_lists/master_sanctions_list.csv')
    
    # Test 1: Normal transaction
    print("\n" + "="*70)
    print("TEST 1: Normal Transaction")
    print("="*70)
    
    normal_txn = transactions[transactions['is_fraud'] == 0].iloc[0]
    customer = customers[customers['customer_id'] == normal_txn['customer_id']].iloc[0]
    
    txn_dict = {
        'transaction_id': normal_txn['transaction_id'],
        'timestamp': normal_txn['timestamp'],
        'customer_id': normal_txn['customer_id'],
        'amount': normal_txn['amount'],
        'currency': 'USD',
        'transaction_type': normal_txn['transaction_type'],
        'sender_country': normal_txn['sender_country'],
        'receiver_country': normal_txn['receiver_country']
    }
    
    result = system.screen_transaction(
        transaction=txn_dict,
        customer=customer.to_dict(),
        sender_name="John Doe",
        receiver_name="Jane Smith"
    )
    
    print(f"\n📋 Screening Result:")
    print(f"   - Transaction ID: {result['transaction_id']}")
    print(f"   - Amount: ${result['amount']:,.2f}")
    print(f"   - Overall Risk: {result['overall_risk_level']}")
    print(f"   - Blocked: {result['is_blocked']}")
    print(f"   - Fraud Detected: {result['fraud_detected']}")
    print(f"   - Sanctions Match: {result['sanctions_match']}")
    print(f"\n🔔 Required Actions:")
    for action in result['actions']:
        print(f"   {action}")
    
    # Test 2: Transaction with sanctioned entity
    print("\n" + "="*70)
    print("TEST 2: Transaction with Sanctioned Entity")
    print("="*70)
    
    sanctioned_name = sanctions.iloc[0]['name']
    print(f"\nUsing sanctioned entity: {sanctioned_name}")
    
    result = system.screen_transaction(
        transaction=txn_dict,
        customer=customer.to_dict(),
        sender_name="John Doe",
        receiver_name=sanctioned_name
    )
    
    print(f"\n📋 Screening Result:")
    print(f"   - Overall Risk: {result['overall_risk_level']}")
    print(f"   - Blocked: {'YES 🚫' if result['is_blocked'] else 'NO'}")
    print(f"   - Sanctions Match: {'YES ⚠️' if result['sanctions_match'] else 'NO'}")
    print(f"   - Match Confidence: {result['sanctions_confidence']}%")
    print(f"\n🔔 Required Actions:")
    for action in result['actions']:
        print(f"   {action}")
    
    print("\n✅ Testing complete!")