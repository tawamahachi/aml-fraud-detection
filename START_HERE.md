# 🚀 Quick Start Guide - Live Demo

## ✅ First: Verify Your Setup

Run this to check if everything is ready:
```bash
python check_setup.py
```

This will verify:
- All required packages are installed
- Data files exist
- API server is running (when you start it)

## Step-by-Step Instructions

### 1️⃣ Install Dependencies

Open a terminal and run:
```bash
C:\Users\tawan\AppData\Local\Programs\Python\Python312\python.exe -m pip install -r requirements.txt
```

Or simply:
```bash
pip install -r requirements.txt
```

### 2️⃣ Start the API Server

In Terminal 1, run:
```bash
C:\Users\tawan\AppData\Local\Programs\Python\Python312\python.exe src/api/main.py
```

**⏳ Wait for the server to start** - you should see:
```
INFO:     Uvicorn running on http://0.0.0.0:8000 (Press CTRL+C to quit)
```

### 3️⃣ Run the Live Demo

In Terminal 2 (new window), run **ONE** of these:

**Option A - Using batch file:**
```bash
run_demo.bat
```

**Option B - Direct command:**
```bash
C:\Users\tawan\AppData\Local\Programs\Python\Python312\python.exe live_demo.py
```

**Option C - Using py launcher:**
```bash
py live_demo.py
```

**Option D - Quick test (non-interactive, 5 transactions):**
```bash
python quick_test.py
```

## 🎯 Demo Modes

When the demo starts, you'll see 3 options:

1. **Continuous Mode** - Generates transactions continuously
   - Good for live presentations
   - Press Ctrl+C to stop

2. **Scenario Mode** - Step through specific fraud scenarios
   - Shows each fraud pattern one by one
   - Best for explaining how it works

3. **Quick Demo** - 20 transactions automatically
   - Fast overview (1-2 minutes)
   - Good for quick demonstrations

## ⚠️ Troubleshooting

### "API server is not responding"
- Make sure Terminal 1 is still running the server
- Wait 30-60 seconds for models to load on first request
- Check http://localhost:8000/health in your browser

### "Module not found" errors
- Run: `pip install -r requirements.txt`
- Make sure you're in the project directory

### Python not found
- Use the full path: `C:\Users\tawan\AppData\Local\Programs\Python\Python312\python.exe`
- Or use: `py` instead of `python`

## 🎨 What You'll See

The demo will show for each transaction:
- ✅ **APPROVED** - Legitimate transaction (green)
- ⚠️ **FLAGGED** - Suspicious, needs review (yellow)
- 🚫 **BLOCKED** - Sanctioned entity detected (red)

With detailed analysis:
- 🤖 AI Fraud Detection (2 ML models)
- 🔍 Sanctions Screening (compliance check)
- 📊 Real-time statistics

## 🌐 Additional Resources

After starting:
- **Web Dashboard**: http://localhost:8000/dashboard
- **API Documentation**: http://localhost:8000/docs
- **Health Check**: http://localhost:8000/health

## 💡 Quick Command Reference

**Terminal 1 (API Server):**
```bash
python src/api/main.py
```

**Terminal 2 (Demo):**
```bash
python live_demo.py
```

That's it! Enjoy the demo! 🎉
