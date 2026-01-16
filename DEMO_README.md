# Live Demo - AML Fraud Detection System

This live demo script generates transactions in real-time and demonstrates the system's ability to detect fraudulent transactions and cross-reference them with compliance/sanctions lists.

## Features

- **Real-time Transaction Generation**: Automatically generates realistic transactions
- **AI Fraud Detection**: Uses Isolation Forest + LightGBM hybrid model
- **Sanctions Screening**: Cross-references transactions against compliance lists
- **Visual Output**: Color-coded results for easy understanding
- **Multiple Demo Modes**: Continuous, scenario-based, or quick demo
- **Live Statistics**: Track detection rates and system performance

## Quick Start

### Step 1: Install Dependencies

```bash
pip install -r requirements.txt
```

This includes the new dependency `colorama` for colored terminal output.

### Step 2: Start the API Server

In one terminal window, start the API server:

```bash
python src/api/main.py
```

Wait for the server to load (it will load ML models on first request, which takes 30-60 seconds).

### Step 3: Run the Demo

In another terminal window, run the demo:

**Windows:**
```bash
run_demo.bat
```

**Linux/Mac:**
```bash
chmod +x run_demo.sh
./run_demo.sh
```

**Or directly:**
```bash
python live_demo.py
```

## Demo Modes

### 1. Continuous Mode (Default)
Generates transactions continuously at a specified interval.

- You can set the number of transactions (or run infinitely)
- Adjust delay between transactions (default: 2 seconds)
- Perfect for live presentations

### 2. Scenario Mode
Steps through specific fraud scenarios one by one:

- ✅ Legitimate Transaction
- ⚠️ Structuring Attempt (just below $10k threshold)
- 🚨 Unusually High Value Transaction
- ⚠️ Transaction to High-Risk Country
- 🚫 Transaction with Sanctioned Entity

Press Enter to advance through each scenario.

### 3. Quick Demo
Runs 20 transactions with a mix of patterns automatically.
- Shows statistics every 5 transactions
- Faster pace (1.5 second delay)
- Great for quick demonstrations

## Understanding the Output

### Transaction Display
Each transaction shows:
- **Transaction ID**: Unique identifier
- **Amount**: Transaction value in USD
- **Type**: Wire transfer, ACH, online payment, etc.
- **Route**: Sender country → Receiver country
- **Sender/Receiver Names**: Party names

### Screening Results

#### Overall Status
- 🚫 **BLOCKED**: Transaction denied (sanctioned entity)
- ⚠️ **FLAGGED**: Requires manual review (suspicious patterns)
- ✅ **APPROVED**: Transaction cleared

#### AI Fraud Detection
Shows results from the hybrid ML model:
- **Fraud Detected**: Yes/No with confidence percentage
- **Isolation Forest Score**: Anomaly detection score
- **LightGBM Probability**: Supervised model fraud probability
- **Models Agreement**: Whether both models agree (higher confidence)

#### Sanctions Screening (Compliance Check)
Cross-references against sanctions lists:
- **Sanctioned Entity Detected**: Match found on compliance list
- **Match Confidence**: Fuzzy matching confidence %
- **Sender/Receiver Status**: Which party is sanctioned

#### Required Actions
Recommended actions based on risk level:
- BLOCKED: File SAR, notify law enforcement
- HIGH RISK: Enhanced due diligence, Tier 2 review
- MEDIUM RISK: Tier 1 review, 48-hour monitoring
- FRAUD: Pattern investigation

### Statistics
Periodically displays:
- Total transactions processed
- Approval/flagged/blocked rates
- Fraud detection rate
- Sanctions match rate

## Transaction Patterns

The demo generates realistic fraud patterns:

### Normal Transactions (85%)
- Amounts within customer typical range
- Low-risk countries
- Business hours

### Structuring (5%)
- Amounts just below $10,000 reporting threshold
- Multiple similar transactions
- Designed to avoid detection

### High Value (3%)
- 10-30x customer's typical amount
- Sudden large transactions
- Unusual behavior

### High-Risk Country (5%)
- Transactions to Iran, North Korea, Syria, etc.
- Large amounts
- Sanctions risk

### Sanctioned Entity (2%)
- Transactions involving names on sanctions lists
- Automatically blocked
- Highest risk level

## Customization

You can customize the demo by editing `live_demo.py`:

```python
# Change transaction delay
demo = LiveTransactionDemo(delay=1.0)  # 1 second between transactions

# Adjust fraud rate distribution
# In _generate_transaction method, modify probabilities:
if rand < 0.85:  # 85% normal (adjust this)
    fraud_scenario = 'normal'
```

## Troubleshooting

### "API server is not responding"
- Make sure the API server is running: `python src/api/main.py`
- Check the server is on http://localhost:8000
- Wait for models to load (30-60 seconds on first request)

### No colored output
- Install colorama: `pip install colorama`
- The demo will work without colors, just less visually appealing

### ImportError for pandas
- Install pandas: `pip install pandas`
- Or reinstall all requirements: `pip install -r requirements.txt`

### Sanctioned names not loading
- Make sure sanctions list exists: `data/sanctions_lists/master_sanctions_list.csv`
- Run the sanctions data generator if needed

## Use Cases

### Live Presentations
Use **Scenario Mode** to walk through each fraud pattern step-by-step.

### System Testing
Use **Continuous Mode** with a high transaction count to stress test the system.

### Demos for Stakeholders
Use **Quick Demo** to show capabilities in 1-2 minutes.

### Development/Testing
Run with custom delays to test API performance and model accuracy.

## Architecture

```
┌─────────────┐
│ live_demo.py│  Generates transactions
└──────┬──────┘
       │ HTTP POST /api/v1/screen
       ▼
┌─────────────────┐
│   API Server    │  FastAPI application
│  (main.py)      │
└────────┬────────┘
         │
    ┌────┴────┐
    │         │
    ▼         ▼
┌─────────┐ ┌──────────────┐
│ Fraud   │ │ Sanctions    │
│Detection│ │ Screening    │
│(Hybrid) │ │ (Fuzzy Match)│
└─────────┘ └──────────────┘
```

## Performance

- **Processing Time**: Typically 50-100ms per transaction
- **Model Agreement**: ~95% of transactions have model agreement
- **False Positive Rate**: Tuned to balance security vs. user friction
- **Sanctions Matching**: Fuzzy matching with 85% confidence threshold

## Next Steps

After the demo:
1. View the web dashboard: http://localhost:8000/dashboard
2. Check API documentation: http://localhost:8000/docs
3. Review alerts: http://localhost:8000/api/v1/alerts
4. Analyze statistics: http://localhost:8000/api/v1/stats

## Questions?

The demo showcases:
- ✓ Real-time transaction screening (<100ms)
- ✓ ML-based fraud detection (Isolation Forest + LightGBM)
- ✓ Fuzzy name matching for sanctions screening
- ✓ Risk-based decision making
- ✓ Automated alert generation
- ✓ RESTful API architecture

For more information, check the main project documentation.
