"""
AML Fraud Detection System - Demo Launcher
Prepares and launches the enhanced demo dashboard
"""

import subprocess
import sys
import time
from pathlib import Path

print("\n" + "="*70)
print("🛡️  AML FRAUD DETECTION SYSTEM - DEMO LAUNCHER")
print("="*70)

# Check if models exist
models_dir = Path("data/models")
required_models = [
    "isolation_forest_detector.pkl",
    "lightgbm_classifier.pkl",
    "feature_engineer.pkl"
]

print("\n[1/4] Checking system requirements...")
missing_models = []
for model in required_models:
    model_path = models_dir / model
    if model_path.exists():
        print(f"   ✅ {model}")
    else:
        print(f"   ❌ {model} - MISSING!")
        missing_models.append(model)

if missing_models:
    print("\n⚠️  Warning: Some models are missing!")
    print("   Run training first:")
    print("   python train_models_simple.py")
    response = input("\n   Continue anyway? (y/n): ")
    if response.lower() != 'y':
        sys.exit(0)

# Check sanctions lists
print("\n[2/4] Checking sanctions data...")
sanctions_path = Path("data/sanctions_lists/master_sanctions_list.csv")
if sanctions_path.exists():
    print(f"   ✅ Sanctions list found")
else:
    print(f"   ⚠️  Sanctions list not found")
    print("   The system will try to download from APIs on first use")

# Create required directories
print("\n[3/4] Setting up directories...")
directories = [
    "data/reports",
    "logs"
]

for dir_path in directories:
    Path(dir_path).mkdir(parents=True, exist_ok=True)
    print(f"   ✅ {dir_path}")

# Start the server
print("\n[4/4] Starting demo server...")
print("\n" + "="*70)
print("🚀 LAUNCHING AML DEMO DASHBOARD")
print("="*70)
print("\n📊 Access the demo at:")
print("   🎯 Enhanced Dashboard: http://localhost:8000/enhanced-dashboard")
print("   📊 Standard Dashboard: http://localhost:8000/dashboard")
print("   📖 API Documentation: http://localhost:8000/docs")
print("\n🔑 Features:")
print("   ✅ Real-time transaction monitoring")
print("   ✅ Clickable alerts with full details")
print("   ✅ Sanctions screening panel")
print("   ✅ Exportable blocked transaction reports")
print("\n⌨️  Press CTRL+C to stop the server")
print("="*70)

try:
    # Run the API server
    subprocess.run([
        sys.executable,
        "src/api/main.py"
    ])
except KeyboardInterrupt:
    print("\n\n🛑 Server stopped")
    print("Demo session ended")
except Exception as e:
    print(f"\n❌ Error: {e}")
    print("Make sure all dependencies are installed:")
    print("   pip install -r requirements.txt")
