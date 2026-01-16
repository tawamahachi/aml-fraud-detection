# Train Models with Your Real PIX Data + Synthetic Data

## ✅ Your Data is Ready!

```
data/raw/
├── real_transactions_processed.csv    # Your REAL PIX data (9,976 transactions)
├── real_customers_processed.csv       # Your real customers (9,465 customers)
├── synthetic_transactions.csv         # SYNTHETIC data (50,000 transactions)
└── synthetic_customers.csv            # Synthetic customers
```

## 🚀 Quick Start (Choose One)

### Option 1: Train Both Models (Recommended)

```bash
python train_with_real_and_synthetic.py
# Then select option "3"
```

This will train:
- **Isolation Forest** with stratified strategy (70% real, 30% synthetic)
- **LightGBM** with weighted strategy (2x weight for real data)

### Option 2: Manual Training

**Train Isolation Forest:**
```bash
cd src/fraud_detection

# Replace default data with your processed real data
cp ../../data/raw/real_transactions_processed.csv ../../data/raw/transactions_for_training.csv
cp ../../data/raw/real_customers_processed.csv ../../data/raw/customers_for_training.csv

python train_isolation_forest_combined.py \
    --synthetic-path ../../data/raw/synthetic_transactions.csv \
    --strategy stratified \
    --real-ratio 0.7
```

**Train LightGBM:**
```bash
python train_lightgbm_combined.py \
    --synthetic-path ../../data/raw/synthetic_transactions.csv \
    --strategy weighted \
    --real-weight 2.0 \
    --synthetic-weight 1.0
```

### Option 3: Simple Python Script

Create and run this script:

```python
# train_my_models.py
import pandas as pd
import sys
sys.path.append('src')

from fraud_detection.train_isolation_forest_combined import main as train_iso
from fraud_detection.train_lightgbm_combined import main as train_lgb

# Temporarily replace the data files
import shutil
shutil.copy('data/raw/real_transactions_processed.csv', 'data/raw/transactions.csv')
shutil.copy('data/raw/real_customers_processed.csv', 'data/raw/customers.csv')

print("\n" + "="*70)
print("TRAINING WITH REAL PIX DATA + SYNTHETIC DATA")
print("="*70)

# Train Isolation Forest
print("\n[1/2] Training Isolation Forest...")
iso_detector, iso_metrics = train_iso(
    synthetic_data_path='data/raw/synthetic_transactions.csv',
    combination_strategy='stratified',
    real_ratio=0.7,
    use_synthetic=True
)

# Train LightGBM
print("\n[2/2] Training LightGBM...")
lgb_classifier, lgb_metrics = train_lgb(
    synthetic_data_path='data/raw/synthetic_transactions.csv',
    combination_strategy='weighted',
    real_weight=2.0,
    synthetic_weight=1.0,
    use_synthetic=True
)

print("\n" + "="*70)
print("✅ TRAINING COMPLETE!")
print("="*70)

print("\n📊 Results Summary:")
print(f"\nIsolation Forest:")
print(f"  - F1 Score: {iso_metrics['f1_score']:.4f}")
print(f"  - Precision: {iso_metrics['precision']:.4f}")
print(f"  - Recall: {iso_metrics['recall']:.4f}")

print(f"\nLightGBM:")
print(f"  - F1 Score: {lgb_metrics['f1_score']:.4f}")
print(f"  - Precision: {lgb_metrics['precision']:.4f}")
print(f"  - Recall: {lgb_metrics['recall']:.4f}")
print(f"  - ROC AUC: {lgb_metrics['roc_auc']:.4f}")

print("\n📁 Models saved in: data/models/")
print("  - isolation_forest_detector_combined.pkl")
print("  - lightgbm_classifier_combined.pkl")
```

Then run:
```bash
python train_my_models.py
```

## 📊 After Training

Check your results:

```python
import json

# Load metrics
with open('data/models/lightgbm_metrics_combined.json') as f:
    metrics = json.load(f)

print(f"F1 Score: {metrics['f1_score']:.4f}")
print(f"Precision: {metrics['precision']:.4f}")
print(f"Recall: {metrics['recall']:.4f}")
print(f"ROC AUC: {metrics['roc_auc']:.4f}")

# Check training composition
print(f"\nTraining data:")
print(f"  Real samples: {metrics['training_info']['real_train_samples']:,}")
print(f"  Synthetic samples: {metrics['training_info']['synthetic_train_samples']:,}")
```

## 🎯 Expected Results

With your data:
- **Real data**: 9,976 transactions (0.76% fraud = 76 cases)
- **Synthetic data**: 50,000 transactions (2% fraud = 1,000 cases)

Using **stratified 70:30**:
- Training set: ~7,000 real + ~3,000 synthetic = ~10,000 total
- Test set: ~2,500 real transactions only

Using **weighted 2:1**:
- Training set: All data (~60,000 transactions)
- Real data weighted 2x higher

## ⚠️ Important Notes

1. **Test set is ALWAYS real data only** (this is automatic)
2. Your real data has low fraud rate (0.76% = 76 cases total)
3. Synthetic data will help add more fraud examples
4. Compare against baseline (real-only) to see improvement

## 🔧 Troubleshooting

### Issue: Can't find real_transactions_processed.csv

Run the preprocessing again:
```bash
cd src/utils
python preprocess_real_data.py
```

### Issue: Module not found

Make sure you're in the project root directory:
```bash
cd c:\Users\tawan\Documents\aml-fraud-detection
python train_with_real_and_synthetic.py
```

### Issue: Low performance

Try different strategies:
```bash
# More synthetic data
--strategy stratified --real-ratio 0.5

# Higher weight for real data
--strategy weighted --real-weight 5.0
```

## 📚 Next Steps

After training:
1. Check `data/models/*_metrics_combined.json` for performance
2. Compare with baseline (train with `--no-synthetic`)
3. Review visualizations in `data/models/*_performance_combined.png`
4. Use the models in production!
