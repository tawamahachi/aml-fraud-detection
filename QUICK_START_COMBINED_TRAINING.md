# Quick Start: Training with Real + Synthetic Data

This is a quick reference guide. For the complete guide, see [docs/TRAINING_WITH_SYNTHETIC_DATA.md](docs/TRAINING_WITH_SYNTHETIC_DATA.md)

## 🚀 Quick Start (3 Steps)

### Step 1: Prepare Your Synthetic Data

Place your synthetic transaction data in `data/raw/synthetic_transactions.csv`

**Required**: Same columns as `data/raw/transactions.csv`

### Step 2: Train Isolation Forest

```bash
cd src/fraud_detection

python train_isolation_forest_combined.py \
    --synthetic-path ../../data/raw/synthetic_transactions.csv \
    --strategy stratified \
    --real-ratio 0.7
```

### Step 3: Train LightGBM

```bash
python train_lightgbm_combined.py \
    --synthetic-path ../../data/raw/synthetic_transactions.csv \
    --strategy weighted \
    --real-weight 2.0 \
    --synthetic-weight 1.0
```

## 📊 Training Strategies

| Strategy | Description | Command | When to Use |
|----------|-------------|---------|-------------|
| **Concatenate** | Combine all data | `--strategy concatenate` | Limited real data |
| **Stratified** | Mix in proportions | `--strategy stratified --real-ratio 0.7` | Controlled augmentation |
| **Weighted** | Weight real data higher | `--strategy weighted --real-weight 2.0` | Uncertain synthetic quality |

## 🎯 Recommended Settings

### For Isolation Forest

```bash
python train_isolation_forest_combined.py \
    --synthetic-path ../../data/raw/synthetic_transactions.csv \
    --strategy stratified \
    --real-ratio 0.7  # 70% real, 30% synthetic
```

### For LightGBM

```bash
python train_lightgbm_combined.py \
    --synthetic-path ../../data/raw/synthetic_transactions.csv \
    --strategy weighted \
    --real-weight 2.0 \
    --synthetic-weight 1.0
```

## 📁 Output Files

After training, you'll find:

```
data/models/
├── isolation_forest_detector_combined.pkl     # Trained Isolation Forest
├── lightgbm_classifier_combined.pkl           # Trained LightGBM
├── *_metrics_combined.json                    # Performance metrics
└── *_performance_combined.png                 # ROC/PR curves
```

## ✅ Verify Training

Check metrics:

```python
import json

# LightGBM metrics
with open('data/models/lightgbm_metrics_combined.json') as f:
    metrics = json.load(f)

print(f"F1 Score: {metrics['f1_score']:.4f}")
print(f"Precision: {metrics['precision']:.4f}")
print(f"Recall: {metrics['recall']:.4f}")
print(f"ROC AUC: {metrics['roc_auc']:.4f}")
```

## 🔍 Compare with Baseline

Train baseline (real only):

```bash
# Baseline - Isolation Forest
python train_isolation_forest_combined.py --no-synthetic

# Baseline - LightGBM
python train_lightgbm_combined.py --no-synthetic
```

Compare metrics:

```python
import json
import pandas as pd

# Load both
with open('data/models/lightgbm_metrics_real_only.json') as f:
    baseline = json.load(f)

with open('data/models/lightgbm_metrics_combined.json') as f:
    combined = json.load(f)

# Compare
comparison = pd.DataFrame({
    'Metric': ['F1', 'Precision', 'Recall', 'ROC AUC'],
    'Real Only': [
        baseline['f1_score'],
        baseline['precision'],
        baseline['recall'],
        baseline['roc_auc']
    ],
    'Combined': [
        combined['f1_score'],
        combined['precision'],
        combined['recall'],
        combined['roc_auc']
    ]
})

comparison['Improvement %'] = (
    (comparison['Combined'] - comparison['Real Only']) / comparison['Real Only'] * 100
)

print(comparison.to_string(index=False))
```

## ⚠️ Important Rules

1. **Always test on real data only** (scripts do this automatically)
2. **Check distribution similarity** before training
3. **Start with small synthetic ratios** (10-30%)
4. **Compare against baseline** (real-only model)
5. **Monitor production performance**

## 🛠️ Advanced Options

### All Command-Line Options

**Isolation Forest:**
```bash
python train_isolation_forest_combined.py \
    --synthetic-path PATH              # Path to synthetic data
    --strategy {concatenate|stratified|weighted}
    --real-ratio FLOAT                 # For stratified (0.0-1.0)
    --no-synthetic                     # Train baseline (real only)
```

**LightGBM:**
```bash
python train_lightgbm_combined.py \
    --synthetic-path PATH              # Path to synthetic data
    --strategy {concatenate|stratified|weighted}
    --real-ratio FLOAT                 # For stratified (0.0-1.0)
    --real-weight FLOAT                # For weighted (default: 2.0)
    --synthetic-weight FLOAT           # For weighted (default: 1.0)
    --no-synthetic                     # Train baseline (real only)
```

## 📚 Full Documentation

For complete details, see:
- [docs/TRAINING_WITH_SYNTHETIC_DATA.md](docs/TRAINING_WITH_SYNTHETIC_DATA.md) - Complete guide
- [src/utils/data_combiner.py](src/utils/data_combiner.py) - Data combination utility
- [src/fraud_detection/train_isolation_forest_combined.py](src/fraud_detection/train_isolation_forest_combined.py) - Isolation Forest training
- [src/fraud_detection/train_lightgbm_combined.py](src/fraud_detection/train_lightgbm_combined.py) - LightGBM training

## 🐛 Troubleshooting

### Issue: Poor performance with synthetic data

**Solution**: Reduce synthetic ratio or increase real weight

```bash
# Reduce ratio to 10%
--strategy stratified --real-ratio 0.9

# Increase real weight
--strategy weighted --real-weight 5.0 --synthetic-weight 1.0
```

### Issue: Distribution warnings

**Solution**: Check and improve synthetic data generation

```python
from src.utils.data_combiner import DataCombiner

combiner = DataCombiner()
combiner.check_distribution_similarity(
    real_data,
    synthetic_data,
    numeric_cols=['amount', 'customer_age']
)
```

### Issue: Memory error

**Solution**: Use stratified strategy with lower ratio

```bash
--strategy stratified --real-ratio 0.8
```

## 💡 Tips

1. **Start conservative**: Begin with `--real-ratio 0.9` (90% real)
2. **Use stratified for Isolation Forest**: More predictable results
3. **Use weighted for LightGBM**: Benefits from all data with proper weighting
4. **Always compare**: Train baseline first, then combined
5. **Monitor in production**: Real-world performance is what matters

---

**Ready to train?** Run the commands above and check `data/models/` for your trained models!
