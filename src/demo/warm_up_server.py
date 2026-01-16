import requests
import time
import sys

def warm_up_server(api_base="http://localhost:8000"):
    """Pre-warm the API server by triggering model loading"""
    print("="*70)
    print("🔥 WARMING UP AML SYSTEM")
    print("="*70)
    print("\nThis will load all ML models into memory...")
    print("This may take 30-60 seconds on first run.\n")
    
    # Try health check with long timeout
    for attempt in range(3):
        try:
            print(f"Attempt {attempt + 1}/3: Connecting to server...", end=" ")
            response = requests.get(f"{api_base}/health", timeout=60)
            
            if response.status_code == 200:
                print("✅")
                health = response.json()
                
                print(f"\n✅ System is ready!")
                print(f"   Status: {health['status']}")
                
                # Send a test transaction to fully initialize models
                print("\n🧪 Sending test transaction to load models...", end=" ")
                test_txn = {
                    "transaction_id": "WARMUP_001",
                    "customer_id": "CUST_WARMUP",
                    "amount": 1000.00,
                    "currency": "USD",
                    "transaction_type": "wire_transfer",
                    "sender_country": "US",
                    "receiver_country": "UK",
                    "sender_name": "Test Sender",
                    "receiver_name": "Test Receiver"
                }
                
                screen_response = requests.post(
                    f"{api_base}/api/v1/screen",
                    json=test_txn,
                    timeout=120
                )
                
                if screen_response.status_code == 200:
                    print("✅")
                    result = screen_response.json()
                    print(f"   Processing time: {result['processing_time_ms']:.2f}ms")
                    print("\n🎉 System is fully warmed up and ready for demo!")
                    return True
                else:
                    print(f"❌ Status {screen_response.status_code}")
                    
            else:
                print(f"❌ Status {response.status_code}")
                
        except requests.exceptions.Timeout:
            print("❌ Timeout")
            if attempt < 2:
                print("   Waiting 10 seconds before retry...")
                time.sleep(10)
                
        except requests.exceptions.ConnectionError:
            print("❌ Connection refused")
            print("\n❌ API server is not running!")
            print("\nPlease start the server first:")
            print("   cd src/api")
            print("   python main.py")
            return False
    
    print("\n❌ Failed to warm up system after 3 attempts")
    return False


if __name__ == "__main__":
    api_base = "http://localhost:8000"
    if len(sys.argv) > 1:
        api_base = sys.argv[1]
    
    success = warm_up_server(api_base)
    sys.exit(0 if success else 1)