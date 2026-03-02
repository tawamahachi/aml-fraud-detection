import requests
import json
from datetime import datetime

API_BASE = "http://localhost:8000"

def test_health_check():
    """Test health check endpoint"""
    print("\n🔍 Testing Health Check...")
    response = requests.get(f"{API_BASE}/health")
    print(f"Status: {response.status_code}")
    print(json.dumps(response.json(), indent=2))

def test_screen_transaction():
    """Test transaction screening"""
    print("\n🔍 Testing Transaction Screening...")
    
    transaction = {
        "transaction_id": "TXN_TEST_001",
        "customer_id": "CUST000123",
        "amount": 266000.00,
        "currency": "ZWL",
        "transaction_type": "zipit_transfer",
        "sender_country": "ZW",
        "receiver_country": "IR",
        "sender_name": "Tatenda Moyo",
        "receiver_name": "Test Receiver"
    }
    
    response = requests.post(f"{API_BASE}/api/v1/screen", json=transaction)
    print(f"Status: {response.status_code}")
    
    if response.status_code == 200:
        result = response.json()
        print(f"\n📋 Screening Result:")
        print(f"   - Transaction ID: {result['transaction_id']}")
        print(f"   - Overall Risk: {result['overall_risk_level']}")
        print(f"   - Blocked: {result['is_blocked']}")
        print(f"   - Flagged: {result['is_flagged']}")
        print(f"   - Fraud Detected: {result['fraud_result']['is_fraud']}")
        print(f"   - Fraud Confidence: {result['fraud_result']['confidence']:.2%}")
        print(f"   - Sanctions Match: {result['sanctions_result']['transaction_sanctioned']}")
        print(f"   - Processing Time: {result['processing_time_ms']:.2f}ms")
        print(f"\n🔔 Actions:")
        for action in result['actions']:
            print(f"   {action}")
    else:
        print(f"Error: {response.text}")

def test_get_stats():
    """Test statistics endpoint"""
    print("\n🔍 Testing Statistics...")
    response = requests.get(f"{API_BASE}/api/v1/stats")
    print(f"Status: {response.status_code}")
    
    if response.status_code == 200:
        stats = response.json()
        print(f"\n📊 Dashboard Statistics:")
        print(f"   - Total Transactions: {stats['total_transactions']}")
        print(f"   - Flagged: {stats['flagged_transactions']}")
        print(f"   - Blocked: {stats['blocked_transactions']}")
        print(f"   - Open Alerts: {stats['open_alerts']}")
        print(f"   - Today: {stats['transactions_today']} transactions")
        print(f"   - Fraud Rate Today: {stats['fraud_rate_today']:.2f}%")

def test_get_alerts():
    """Test alerts endpoint"""
    print("\n🔍 Testing Alerts...")
    response = requests.get(f"{API_BASE}/api/v1/alerts?limit=5")
    print(f"Status: {response.status_code}")
    
    if response.status_code == 200:
        alerts = response.json()
        print(f"\n⚠️  Recent Alerts ({len(alerts)}):")
        for alert in alerts:
            print(f"   - {alert['alert_id']}: {alert['title']} [{alert['risk_level']}]")

if __name__ == "__main__":
    print("="*70)
    print("🇿🇼 AML API TEST SUITE — ZIMBABWE")
    print("="*70)
    
    try:
        test_health_check()
        test_screen_transaction()
        test_get_stats()
        test_get_alerts()
        
        print("\n" + "="*70)
        print("✅ All tests completed!")
        print("="*70)
        print(f"\n🌐 Dashboard: {API_BASE}/dashboard")
        print(f"📖 API Docs: {API_BASE}/docs")
        
    except requests.exceptions.ConnectionError:
        print("\n❌ Error: Could not connect to API server")
        print("   Make sure the server is running: python src/api/main.py")
    except Exception as e:
        print(f"\n❌ Error: {e}")