import requests
import json
import time
from datetime import datetime
import pandas as pd

class AMLPresentationDemo:
    """Live demonstration script for AML system presentation"""
    
    def __init__(self, api_base="http://localhost:8000"):
        self.api_base = api_base
        self.scenarios = self.prepare_scenarios()
    
    def prepare_scenarios(self):
        """Prepare demonstration scenarios — Zimbabwe context"""
        return {
            "scenario_1_normal": {
                "name": "✅ Legitimate Transaction (EcoCash)",
                "description": "Normal EcoCash business payment — should pass all checks",
                "transaction": {
                    "transaction_id": "DEMO_NORMAL_001",
                    "customer_id": "CUST000123",
                    "amount": 273000.00,
                    "currency": "ZWL",
                    "transaction_type": "ecocash_transfer",
                    "sender_country": "ZW",
                    "receiver_country": "ZW",
                    "sender_name": "Tatenda Moyo",
                    "receiver_name": "OK Zimbabwe"
                }
            },
            
            "scenario_2_structuring": {
                "name": "⚠️ Potential Structuring (Just Below USD $10K)",
                "description": "EcoCash transfer just below reporting threshold — suspicious pattern",
                "transaction": {
                    "transaction_id": "DEMO_STRUCT_001",
                    "customer_id": "CUST000456",
                    "amount": 9850.00,
                    "currency": "USD",
                    "transaction_type": "ecocash_transfer",
                    "sender_country": "ZW",
                    "receiver_country": "ZW",
                    "sender_name": "Farai Mutasa",
                    "receiver_name": "Chenai Dziva"
                }
            },
            
            "scenario_3_high_risk_country": {
                "name": "🚨 High-Risk Country Transaction",
                "description": "Large RTGS transfer to sanctioned country",
                "transaction": {
                    "transaction_id": "DEMO_HIGHRISK_001",
                    "customer_id": "CUST000789",
                    "amount": 15000.00,
                    "currency": "USD",
                    "transaction_type": "nostro_usd",
                    "sender_country": "ZW",
                    "receiver_country": "IR",
                    "sender_name": "Hwange Investments",
                    "receiver_name": "Unknown Entity"
                }
            },
            
            "scenario_4_sanctioned_entity": {
                "name": "🚫 BLOCKED — Sanctioned Entity",
                "description": "ZiG (RBZ) transfer to entity on sanctions list",
                "transaction": {
                    "transaction_id": "DEMO_SANCTION_001",
                    "customer_id": "CUST000999",
                    "amount": 140000.00,
                    "currency": "ZWL",
                    "transaction_type": "zig_transfer",
                    "sender_country": "ZW",
                    "receiver_country": "IR",
                    "sender_name": "Kudakwashe Sibanda",
                    "receiver_name": None
                }
            },
            
            "scenario_5_rapid_sequence": {
                "name": "⚡ Rapid EcoCash Pattern",
                "description": "Multiple high-value EcoCash transactions in short time",
                "transaction": {
                    "transaction_id": "DEMO_RAPID_001",
                    "customer_id": "CUST001111",
                    "amount": 7500.00,
                    "currency": "USD",
                    "transaction_type": "ecocash_transfer",
                    "sender_country": "ZW",
                    "receiver_country": "SY",
                    "sender_name": "Nyasha Mapfumo",
                    "receiver_name": "Overseas Partner"
                }
            }
        }
    
    def print_header(self, text):
        """Print formatted header"""
        print("\n" + "="*70)
        print(f"{text:^70}")
        print("="*70)
    
    def print_section(self, text):
        """Print section header"""
        print(f"\n{'─'*70}")
        print(f"  {text}")
        print(f"{'─'*70}")
    
    def check_system_health(self):
        """Check if AML system is running"""
        self.print_header("CHECKING SYSTEM STATUS")
        
        print("⏳ Connecting to API server...")
        print("   (First request may take 30-60 seconds while models load)")
        
        # Try with increasing timeouts
        for attempt, timeout in enumerate([10, 30, 60], 1):
            try:
                print(f"\n   Attempt {attempt}/3 (timeout: {timeout}s)...", end=" ")
                response = requests.get(f"{self.api_base}/health", timeout=timeout)
                
                if response.status_code == 200:
                    print("✅ Connected!")
                    health = response.json()
                    print(f"\n✅ System Status: {health['status'].upper()}")
                    print(f"\n📊 Service Status:")
                    for service, status in health['services'].items():
                        icon = "✅" if status == "operational" else "❌"
                        print(f"   {icon} {service.replace('_', ' ').title()}: {status}")
                    return True
                else:
                    print(f"❌ Status: {response.status_code}")
                    if attempt < 3:
                        print(f"   Retrying...")
                        time.sleep(2)
            
            except requests.exceptions.Timeout:
                print(f"❌ Timeout after {timeout}s")
                if attempt < 3:
                    print(f"   Models may still be loading, retrying...")
                    time.sleep(3)
                else:
                    print("\n❌ System is not responding. Please ensure:")
                    print("   1. API server is running: python src/api/main.py")
                    print("   2. Server has had time to load models (30-60 seconds)")
                    return False
            
            except requests.exceptions.ConnectionError:
                print("❌ Connection refused")
                print("\n❌ ERROR: Cannot connect to AML system")
                print(f"   Make sure the API is running at {self.api_base}")
                print("\n   To start the server, run:")
                print("   cd src/api")
                print("   python main.py")
                return False
    
        return False
    
    def get_sanctioned_name(self):
        """Get a sanctioned entity name from the database"""
        try:
            sanctions = pd.read_csv('../../data/sanctions_lists/master_sanctions_list.csv')
            return sanctions.iloc[0]['name']
        except:
            return "Sanctioned Individual"
    
    def run_scenario(self, scenario_key, pause_after=True):
        """Run a demonstration scenario"""
        scenario = self.scenarios[scenario_key]
        
        self.print_header(scenario['name'])
        print(f"\n📝 Scenario: {scenario['description']}")
        
        transaction = scenario['transaction'].copy()
        
        # Special handling for sanctioned entity scenario
        if scenario_key == "scenario_4_sanctioned_entity" and transaction['receiver_name'] is None:
            transaction['receiver_name'] = self.get_sanctioned_name()
        
        print(f"\n💳 Transaction Details:")
        print(f"   ID: {transaction['transaction_id']}")
        currency_symbol = 'ZWL ' if transaction.get('currency') == 'ZWL' else 'US$'
        print(f"   Amount: {currency_symbol}{transaction['amount']:,.2f} {transaction.get('currency', 'USD')}")
        print(f"   Route: {transaction['sender_country']} → {transaction['receiver_country']}")
        print(f"   Sender: {transaction['sender_name']}")
        print(f"   Receiver: {transaction['receiver_name']}")
        
        print(f"\n🔄 Screening transaction...")
        
        try:
            start_time = time.time()
            response = requests.post(
                f"{self.api_base}/api/v1/screen",
                json=transaction,
                timeout=60
            )
            processing_time = (time.time() - start_time) * 1000
            
            if response.status_code == 200:
                result = response.json()
                
                self.print_section("SCREENING RESULTS")
                
                # Overall Status
                print(f"\n🎯 Overall Assessment:")
                if result['is_blocked']:
                    print(f"   🚫 STATUS: BLOCKED")
                elif result['is_flagged']:
                    print(f"   ⚠️  STATUS: FLAGGED FOR REVIEW")
                else:
                    print(f"   ✅ STATUS: APPROVED")
                
                print(f"   Risk Level: {result['overall_risk_level']}")
                print(f"   Processing Time: {processing_time:.2f}ms")
                
                # Fraud Detection
                print(f"\n🤖 AI Fraud Detection:")
                fraud = result['fraud_result']
                print(f"   Fraud Detected: {'YES ⚠️' if fraud['is_fraud'] else 'NO ✅'}")
                print(f"   Confidence: {fraud['confidence']:.1%}")
                print(f"   Isolation Forest Score: {fraud['isolation_forest_score']:.3f}")
                print(f"   LightGBM Probability: {fraud['lightgbm_probability']:.3f}")
                print(f"   Models Agree: {'YES' if fraud['models_agree'] else 'NO'}")
                
                # Sanctions Screening
                print(f"\n🔍 Sanctions Screening:")
                sanctions = result['sanctions_result']
                print(f"   Sanctioned Entity: {'YES 🚫' if sanctions['transaction_sanctioned'] else 'NO ✅'}")
                if sanctions['transaction_sanctioned']:
                    print(f"   Match Confidence: {sanctions['overall_confidence']:.1f}%")
                    print(f"   Sender Sanctioned: {'YES' if sanctions['sender_sanctioned'] else 'NO'}")
                    print(f"   Receiver Sanctioned: {'YES' if sanctions['receiver_sanctioned'] else 'NO'}")
                
                # Required Actions
                if result['actions']:
                    print(f"\n🔔 Required Actions:")
                    for action in result['actions'][:5]:  # Show first 5 actions
                        print(f"   {action}")
                
                return result
                
            else:
                print(f"❌ Error: API returned status code {response.status_code}")
                print(f"   {response.text}")
                return None
                
        except Exception as e:
            print(f"❌ Error during screening: {e}")
            return None
        
        finally:
            if pause_after:
                input("\n⏸️  Press Enter to continue...")
    
    def show_dashboard_stats(self):
        """Display dashboard statistics"""
        self.print_header("DASHBOARD STATISTICS")
        try:
            response = requests.get(f"{self.api_base}/api/v1/stats")
            if response.status_code == 200:
                stats = response.json()
                
                print(f"\n📊 System Metrics:")
                print(f"   Total Transactions Processed: {stats['total_transactions']:,}")
                print(f"   Flagged Transactions: {stats['flagged_transactions']:,}")
                print(f"   Blocked Transactions: {stats['blocked_transactions']:,}")
                print(f"   Open Alerts: {stats['open_alerts']:,}")
                print(f"   High-Risk Alerts: {stats['high_risk_alerts']:,}")
                
                print(f"\n📈 Today's Activity:")
                print(f"   Transactions: {stats['transactions_today']:,}")
                print(f"   Fraud Rate: {stats['fraud_rate_today']:.2f}%")
                print(f"   Sanctions Matches: {stats['sanctions_matches_today']:,}")
                
                return stats
        except Exception as e:
            print(f"❌ Error fetching stats: {e}")
            return None
    
    def show_recent_alerts(self, limit=5):
        """Show recent alerts"""
        self.print_header("RECENT ALERTS")
        try:
            response = requests.get(f"{self.api_base}/api/v1/alerts?limit={limit}")
            if response.status_code == 200:
                alerts = response.json()
                
                if not alerts:
                    print("\n✅ No alerts at this time")
                    return
                
                print(f"\n⚠️  Recent Alerts ({len(alerts)}):\n")
                for i, alert in enumerate(alerts, 1):
                    print(f"{i}. {alert['alert_id']} - {alert['title']}")
                    print(f"   Risk: {alert['risk_level']} | Status: {alert['status']}")
                    print(f"   Transaction: {alert['transaction_id']}")
                    print(f"   Created: {alert['created_at']}")
                    print()
                
                return alerts
        except Exception as e:
            print(f"❌ Error fetching alerts: {e}")
            return None
    
    def run_full_demo(self):
        """Run complete demonstration"""
        print("\n")
        print("╔═══════════════════════════════════════════════════════════════════╗")
        print("║                                                                   ║")
        print("║    🇿🇼  AML FRAUD DETECTION — ZIMBABWE — LIVE DEMO  🇿🇼            ║")
        print("║                                                                   ║")
        print("║         Machine Learning + RBZ Compliance Screening               ║")
        print("║                                                                   ║")
        print("╚═══════════════════════════════════════════════════════════════════╝")
        
        # Step 1: Health Check
        if not self.check_system_health():
            print("\n❌ Cannot proceed - system not available")
            return
        
        input("\n✅ System is ready. Press Enter to begin demonstration...")
        
        # Step 2: Show current statistics
        self.show_dashboard_stats()
        input("\n⏸️  Press Enter to continue...")
        
        # Step 3: Run scenarios
        print("\n")
        print("┌─────────────────────────────────────────────────────────────────┐")
        print("│  DEMONSTRATION SCENARIOS                                        │")
        print("└─────────────────────────────────────────────────────────────────┘")
        
        # Scenario 1: Normal transaction
        self.run_scenario("scenario_1_normal")
        
        # Scenario 2: Structuring attempt
        self.run_scenario("scenario_2_structuring")
        
        # Scenario 3: High-risk country
        self.run_scenario("scenario_3_high_risk_country")
        
        # Scenario 4: Sanctioned entity (most dramatic)
        self.run_scenario("scenario_4_sanctioned_entity")
        
        # Step 4: Show alerts generated
        self.show_recent_alerts()
        
        # Final summary
        self.print_header("DEMONSTRATION COMPLETE")
        print("\n✅ Key Capabilities Demonstrated:")
        print("   ✓ Real-time transaction screening (<100ms)")
        print("   ✓ ML-based fraud detection (Isolation Forest + LightGBM)")
        print("   ✓ Fuzzy name matching for sanctions screening")
        print("   ✓ ZWL & USD dual-currency support")
        print("   ✓ EcoCash, ZIPIT & ZiG (RBZ) transfer monitoring")
        print("   ✓ RBZ Financial Intelligence Unit compliance")
        print("   ✓ Risk-based decision making")
        print("   ✓ Automated alert generation")
        print("   ✓ RESTful API architecture")
        
        print(f"\n🌐 Live Dashboard: {self.api_base}/dashboard")
        print(f"📖 API Documentation: {self.api_base}/docs")
        
        print("\n" + "="*70)
        print("Thank you! Questions?")
        print("="*70 + "\n")


if __name__ == "__main__":
    demo = AMLPresentationDemo()
    demo.run_full_demo()