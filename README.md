# AML Fraud Detection System

netstat -ano | findstr :8000 | findstr LISTENING | ForEach-Object { taskkill /PID ($_ -split '\s+')[-1] /F }; python src/api/main.py


A complete end-to-end Anti-Money Laundering (AML) fraud detection and compliance screening solution with real-time transaction monitoring, ML-based fraud detection, and sanctions screening.

## Features

### Core Capabilities
- **Real-Time Fraud Detection**: Hybrid ML model (Isolation Forest + LightGBM) with 50-100ms processing time
- **Sanctions Screening**: Live API integration with OFAC, UN, and EU sanctions lists
- **Interactive Dashboard**: Real-time monitoring with risk-based color coding
- **Report Generation**: Export to Excel, CSV, JSON, and PDF formats
- **RESTful API**: Full FastAPI backend with auto-generated documentation

### Technical Highlights
- **Processing Speed**: <100ms per transaction
- **Model Agreement**: ~95% consensus between ML models
- **Fuzzy Matching**: 85%+ confidence threshold for sanctions screening
- **Risk Levels**: CRITICAL, HIGH, MEDIUM, LOW with automated actions
- **Synthetic Data Training**: Support for augmenting training data

## Quick Start

### 1. Install Dependencies

```bash
pip install -r requirements.txt
```

### 2. Start the API Server

```bash
python src/api/main.py
```

Wait for: `INFO: Uvicorn running on http://0.0.0.0:8000`

Note: First request takes 30-60 seconds for model loading.

### 3. Run the Demo

Choose one of these options:

**Option A - Quick Launch:**
```bash
python DEMO_LAUNCH.py
```

**Option B - Interactive Demo:**
```bash
python live_demo.py
```

**Option C - Quick Test (5 transactions):**
```bash
python quick_test.py
```

### 4. Access the Dashboard

Open your browser to:
- **Enhanced Dashboard**: http://localhost:8000/enhanced-dashboard
- **API Documentation**: http://localhost:8000/docs
- **Health Check**: http://localhost:8000/health

## Project Structure

```
aml-fraud-detection/
├── src/
│   ├── api/                      # FastAPI application
│   │   ├── main.py              # API server
│   │   ├── enhanced_dashboard.html
│   │   ├── index.html
│   │   └── database.py
│   ├── fraud_detection/          # ML models
│   │   ├── feature_engineering.py
│   │   ├── isolation_forest_detector.py
│   │   ├── lightgbm_classifier.py
│   │   ├── hybrid_predictor.py
│   │   ├── train_isolation_forest.py
│   │   ├── train_isolation_forest_combined.py
│   │   ├── train_lightgbm.py
│   │   └── train_lightgbm_combined.py
│   ├── sanctions_screening/      # Compliance
│   │   ├── sanctions_api_client.py
│   │   ├── sanctions_matcher.py
│   │   └── integrated_screening.py
│   └── utils/                    # Utilities
│       ├── data_combiner.py
│       ├── data_generator.py
│       └── sanctions_data_generator.py
├── configs/                      # Configuration
│   ├── settings.py
│   └── sanctions_config.py
├── data/                         # Data storage
│   ├── raw/
│   ├── processed/
│   ├── models/
│   ├── reports/
│   └── sanctions_lists/
├── docs/                         # Documentation
├── examples/                     # Example scripts
└── notebooks/                    # Jupyter notebooks

```

## API Endpoints

### Transaction Screening
```
POST /api/v1/screen
```
Screen a transaction for fraud and sanctions

### Get Alerts
```
GET /api/v1/alerts
```
Retrieve all alerts with filtering options

### Transaction Details
```
GET /api/v1/transactions/{transaction_id}
```
Get specific transaction details

### Export Reports
```
POST /api/v1/reports/export?format=excel&days=7
```
Generate and export reports (formats: excel, csv, json, pdf)

### Dashboard Statistics
```
GET /api/v1/stats
```
Get real-time dashboard statistics

## Training Models

### Standard Training

Train models with real data only:

```bash
# Isolation Forest
python src/fraud_detection/train_isolation_forest.py

# LightGBM
python src/fraud_detection/train_lightgbm.py
```

### Training with Synthetic Data

For improved performance, train with combined real + synthetic data:

```bash
# Isolation Forest (stratified strategy)
python src/fraud_detection/train_isolation_forest_combined.py \
    --synthetic-path data/raw/synthetic_transactions.csv \
    --strategy stratified \
    --real-ratio 0.7

# LightGBM (weighted strategy)
python src/fraud_detection/train_lightgbm_combined.py \
    --synthetic-path data/raw/synthetic_transactions.csv \
    --strategy weighted \
    --real-weight 2.0 \
    --synthetic-weight 1.0
```

**Training Strategies:**
- **concatenate**: Combine all data
- **stratified**: Mix in specific proportions (e.g., 70% real, 30% synthetic)
- **weighted**: Weight real data higher

See [docs/TRAINING_WITH_SYNTHETIC_DATA.md](docs/TRAINING_WITH_SYNTHETIC_DATA.md) for details.

## Dashboard Features

### Enhanced Dashboard
- **Live Transaction Monitoring**: Real-time updates every 5 seconds
- **Statistics Grid**: Total transactions, blocked count, fraud rate, sanctions matches
- **Filtering**: By risk level (CRITICAL/HIGH/MEDIUM/LOW) and status
- **Search**: Find specific transactions
- **Color Coding**: Red (CRITICAL), Orange (HIGH), Blue (MEDIUM), Green (LOW)

### Transaction Details
Click any transaction to see:
- Full transaction information
- Risk assessment and fraud confidence
- Sanctions match status
- Required actions based on risk level

### Sanctions Panel
- Real-time screening results
- Match details with confidence bars
- Entity information (name, type, nationality)
- Sanctions list source (OFAC, UN, EU)

### Export Reports
Generate comprehensive reports in multiple formats:
- **Excel**: Multi-sheet with summary, transactions, and risk analysis
- **CSV**: Simple spreadsheet format
- **JSON**: Machine-readable format
- **PDF**: Text-based report

## Demo Modes

### 1. Continuous Mode
Generates transactions continuously at specified intervals. Perfect for live presentations.

### 2. Scenario Mode
Step through specific fraud scenarios:
- Legitimate transactions
- Structuring attempts (below $10K threshold)
- High-value anomalies
- High-risk country transactions
- Sanctioned entity transactions

### 3. Quick Demo
Automatically runs 20 transactions with mixed patterns for quick demonstrations.

## Configuration

### Sanctions Screening

Edit [configs/sanctions_config.py](configs/sanctions_config.py):

```python
SANCTIONS_CONFIG = {
    'use_api': True,              # Enable API mode
    'cache_hours': 24,            # Cache duration
    'enabled_sources': [          # Select sources
        'OFAC_SDN',
        'UN_CONSOLIDATED',
        'EU_SANCTIONS'
    ],
    'fuzzy_match_threshold': 85,  # Match sensitivity (0-100)
}
```

### Application Settings

Edit [configs/settings.py](configs/settings.py) for general application configuration.

## Troubleshooting

### API Server Not Responding
- Ensure the server is running: `python src/api/main.py`
- Wait 30-60 seconds for models to load on first request
- Check health endpoint: http://localhost:8000/health

### Module Not Found
```bash
pip install -r requirements.txt
```

### Python Not Found
Use full path or try:
```bash
py live_demo.py
```

### No Transactions Showing
- Demo uses mock data by default
- Check browser console (F12) for errors
- Ensure JavaScript is enabled

### Export Not Working
- Check `data/reports/` directory exists
- Ensure write permissions
- Review API logs for errors

## Performance Metrics

- **Processing Time**: 50-100ms per transaction
- **Model Agreement**: ~95% consensus between models
- **False Positive Rate**: Optimized balance between security and user friction
- **Sanctions Matching**: Fuzzy matching with 85% confidence threshold
- **Cache Performance**: <10 seconds with valid cache, 2-5 minutes on first run

## Expected Improvements with Synthetic Data

- **Recall**: +5-15% (catches more fraud)
- **F1 Score**: +2-8% (better balance)
- **ROC AUC**: +1-5% (better discrimination)

## Technology Stack

- **ML Frameworks**: scikit-learn, LightGBM
- **API**: FastAPI, Uvicorn
- **Data Processing**: pandas, numpy
- **Fuzzy Matching**: fuzzywuzzy, python-Levenshtein
- **Visualization**: matplotlib, seaborn
- **Export**: openpyxl, reportlab

## Documentation

- [START_HERE.md](START_HERE.md) - Quick start guide
- [DEMO_README.md](DEMO_README.md) - Live demo instructions
- [DEMO_FEATURES.md](DEMO_FEATURES.md) - Feature showcase
- [TRAIN_NOW.md](TRAIN_NOW.md) - Model training guide
- [QUICK_START_COMBINED_TRAINING.md](QUICK_START_COMBINED_TRAINING.md) - Combined training reference
- [docs/TRAINING_WITH_SYNTHETIC_DATA.md](docs/TRAINING_WITH_SYNTHETIC_DATA.md) - Complete training guide
- [src/sanctions_screening/README.md](src/sanctions_screening/README.md) - Sanctions module details

## License

This is an educational/demonstration project for AML compliance purposes.

## Support

For issues or questions:
1. Check the documentation above
2. Review API docs at http://localhost:8000/docs (when server is running)
3. Check server console logs
4. Review browser console (F12) for frontend issues
