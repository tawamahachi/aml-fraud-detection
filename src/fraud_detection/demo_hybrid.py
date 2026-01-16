import pandas as pd
from hybrid_predictor import HybridFraudDetector
from datetime import datetime

def print_banner():
    print("\n" + "="*70)
    print("🛡️  HYBRID AML FRAUD DETECTION SYSTEM - DEMO")
    print("="*70)
    print("Combining Isolation Forest + LightGBM for maximum accuracy")
    print("="*70)

def print_hybrid_result(result: dict):
    """Pretty print hybrid prediction result"""
    print("\n" + "-"*70)
    print("📋 HYBRID ANALYSIS RESULT")
    print("-"*70)
    
    # Transaction info
    print(f"\n🔖 Transaction Details:")
    print(f"   ID: {result['transaction_id']}")
    print(f"   Customer: {result['customer_id']}")
    print(f"   Amount: ${result['amount']:,.2f}")
    print(f"   Time: {result['timestamp']}")
    
    # Hybrid prediction
    print(f"\n🎯 Hybrid Fraud Detection:")
    fraud_status = "⚠️  FRAUD DETECTED" if result['is_fraud'] else "✅ LEGITIMATE"
    print(f"   Status: {fraud_status}")
    print(f"   Confidence: {result['confidence']:.4f}")
    print(f"   Risk Level: {result['risk_level']}")
    
    # Visual confidence bar
    conf = result['confidence']
    bar_length = 40
    filled = int(conf * bar_length)
    bar = '█' * filled + '░' * (bar_length - filled)
    print(f"   [{bar}] {conf*100:.1f}%")
    
    # Model scores
    print(f"\n🔍 Model Analysis:")
    print(f"   Isolation Forest Score: {result['isolation_forest_score']:.4f}")
    iso_bar_filled = int(result['isolation_forest_score'] * 20)
    iso_bar = '█' * iso_bar_filled + '░' * (20 - iso_bar_filled)
    print(f"   [{iso_bar}]")
    
    print(f"   LightGBM Probability:   {result['lightgbm_probability']:.4f}")
    lgb_bar_filled = int(result['lightgbm_probability'] * 20)
    lgb_bar = '█' * lgb_bar_filled + '░' * (20 - lgb_bar_filled)
    print(f"   [{lgb_bar}]")
    
    print(f"\n   Models Agreement: {'✅ YES' if result['models_agree'] else '⚠️  NO (flagged for review)'}")
    
    # Actions
    print(f"\n🔔 Recommended Actions:")
    if result['risk_level'] == 'HIGH':
        print("   ⚠️  IMMEDIATE ACTION REQUIRED")
        print("   1. HOLD transaction pending investigation")
        print("   2. Escalate to Tier 2 fraud investigation team")
        print("   3. Run comprehensive sanctions screening")
        print("   4. Review customer's recent transaction history")
        print("   5. Consider account freeze")
    elif result['risk_level'] == 'MEDIUM':
        print("   ⚡ REVIEW RECOMMENDED")
        print("   1. Queue for Tier 1 compliance review")
        print("   2. Run sanctions screening")
        print("   3. Monitor customer activity (24-48 hours)")
        print("   4. Flag for pattern analysis")
    else:
        print("   ✅ NO IMMEDIATE ACTION REQUIRED")
        print("   - Transaction appears legitimate")
        print("   - Continue standard monitoring")
    
    print("-"*70)

def main():
    print_banner()
    
    # Load system
    print("\n🔄 Initializing hybrid fraud detection system...")
    detector = HybridFraudDetector(
        isolation_forest_path='../../data/models/isolation_forest_detector.pkl',
        lightgbm_path='../../data/models/lightgbm_classifier.pkl',
        feature_engineer_path='../../data/models/feature_engineer.pkl',
        iso_threshold=0.5,
        lgb_threshold=0.5,
        use_ensemble=True
    )
    
    # Load data
    test_data = pd.read_csv('../../data/processed/test_predictions.csv')
    customers = pd.read_csv('../../data/raw/customers.csv')
    
    print("\n✅ System ready!")
    
    while True:
        print("\n" + "="*70)
        print("DEMO OPTIONS")
        print("="*70)
        print("1. Analyze random transaction")
        print("2. Analyze known fraud")
        print("3. Analyze legitimate transaction")
        print("4. Analyze high-value transaction (>$5000)")
        print("5. Batch analysis (20 transactions)")
        print("6. Show model comparison statistics")
        print("0. Exit")
        print("="*70)
        
        try:
            choice = input("\nEnter your choice (0-6): ").strip()
            
            if choice == '0':
                print("\n👋 Thank you for using the Hybrid AML System!")
                break
            
            elif choice in ['1', '2', '3', '4']:
                # Select transaction based on choice
                if choice == '1':
                    txn = test_data.sample(n=1).iloc[0]
                elif choice == '2':
                    fraud_txns = test_data[test_data['is_fraud'] == 1]
                    txn = fraud_txns.sample(n=1).iloc[0] if len(fraud_txns) > 0 else test_data.iloc[0]
                elif choice == '3':
                    legit_txns = test_data[test_data['is_fraud'] == 0]
                    txn = legit_txns.sample(n=1).iloc[0]
                else:  # choice == '4'
                    high_value = test_data[test_data['amount'] > 5000]
                    txn = high_value.sample(n=1).iloc[0] if len(high_value) > 0 else test_data.iloc[0]
                
                customer = customers[customers['customer_id'] == txn['customer_id']].iloc[0]
                
                transaction_dict = {
                    'transaction_id': txn['transaction_id'],
                    'timestamp': txn['timestamp'],
                    'customer_id': txn['customer_id'],
                    'amount': txn['amount'],
                    'currency': txn['currency'],
                    'transaction_type': txn['transaction_type'],
                    'sender_country': txn['sender_country'],
                    'receiver_country': txn['receiver_country']
                }
                
                result = detector.predict_single(transaction_dict, customer.to_dict())
                print_hybrid_result(result)
                
                print(f"\n📊 Ground Truth: {'Fraud' if txn['is_fraud'] == 1 else 'Legitimate'}")
                if txn['is_fraud'] == 1:
                    print(f"   Fraud Type: {txn['fraud_type']}")
            
            elif choice == '5':
                print("\n📊 Running batch analysis...")
                sample = test_data.sample(n=20, random_state=None)
                results = detector.predict_batch(sample, customers)
                
                print("\n" + "="*70)
                print("BATCH ANALYSIS SUMMARY")
                print("="*70)
                
                # Show high risk
                print("\n⚠️  HIGH RISK Transactions:")
                high_risk = results[results['risk_level'] == 'HIGH']
                if len(high_risk) > 0:
                    print(high_risk[['transaction_id', 'amount', 'confidence', 
                                    'models_agree', 'is_fraud']].to_string(index=False))
                else:
                    print("   None detected")
                
                # Show disagreements
                print("\n⚡ Model Disagreements (require attention):")
                disagreements = results[~results['models_agree']]
                if len(disagreements) > 0:
                    print(disagreements[['transaction_id', 'amount', 'iso_anomaly_score',
                                        'lgb_fraud_probability', 'is_fraud']].head().to_string(index=False))
                else:
                    print("   None - models in full agreement!")
            
            elif choice == '6':
                print("\n📊 Model Comparison Statistics")
                print("="*70)
                
                # Load both prediction sets
                iso_preds = pd.read_csv('../../data/processed/test_predictions.csv')
                lgb_preds = pd.read_csv('../../data/processed/test_predictions_lgb.csv')
                
                # Merge
                comparison = iso_preds[['transaction_id', 'is_fraud', 'anomaly_score']].merge(
                    lgb_preds[['transaction_id', 'lgb_fraud_probability']], 
                    on='transaction_id'
                )
                
                # Calculate metrics
                from sklearn.metrics import precision_score, recall_score, f1_score, roc_auc_score
                
                y_true = comparison['is_fraud'].values
                
                iso_pred = (comparison['anomaly_score'] >= 0.5).astype(int)
                lgb_pred = (comparison['lgb_fraud_probability'] >= 0.5).astype(int)
                
                print(f"\n{'Metric':<25} {'Isolation Forest':<20} {'LightGBM':<20}")
                print("-" * 65)
                print(f"{'Precision':<25} {precision_score(y_true, iso_pred, zero_division=0):<20.4f} "
                      f"{precision_score(y_true, lgb_pred, zero_division=0):<20.4f}")
                print(f"{'Recall':<25} {recall_score(y_true, iso_pred):<20.4f} "
                      f"{recall_score(y_true, lgb_pred):<20.4f}")
                print(f"{'F1 Score':<25} {f1_score(y_true, iso_pred, zero_division=0):<20.4f} "
                      f"{f1_score(y_true, lgb_pred, zero_division=0):<20.4f}")
                print(f"{'ROC AUC':<25} {roc_auc_score(y_true, comparison['anomaly_score']):<20.4f} "
                      f"{roc_auc_score(y_true, comparison['lgb_fraud_probability']):<20.4f}")
                
                # Agreement rate
                agreement = (iso_pred == lgb_pred).mean()
                print(f"\n{'Model Agreement Rate':<25} {agreement*100:.1f}%")
            
            else:
                print("\n❌ Invalid choice.")
            
            input("\nPress Enter to continue...")
            
        except KeyboardInterrupt:
            print("\n\n👋 Goodbye!")
            break
        except Exception as e:
            print(f"\n❌ Error: {e}")
            input("\nPress Enter to continue...")

if __name__ == "__main__":
    main()