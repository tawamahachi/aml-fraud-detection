# Training Models with Real + Synthetic Data

**Complete Step-by-Step Guide**

This guide explains how to train both the Isolation Forest and LightGBM models using a combination of real and synthetic transaction data.

---

## Table of Contents

1. [Why Combine Real and Synthetic Data?](#why-combine-real-and-synthetic-data)
2. [Prerequisites](#prerequisites)
3. [Data Preparation](#data-preparation)
4. [Training Strategies](#training-strategies)
5. [Step-by-Step: Isolation Forest](#step-by-step-isolation-forest)
6. [Step-by-Step: LightGBM](#step-by-step-lightgbm)
7. [Comparing Results](#comparing-results)
8. [Best Practices](#best-practices)
9. [Troubleshooting](#troubleshooting)

---

## Why Combine Real and Synthetic Data?

### Benefits

1. **Address Class Imbalance**: Fraud cases are typically <5% of transactions
2. **Increase Training Data**: More examples improve model generalization
3. **Augment Rare Patterns**: Generate specific fraud scenarios
4. **Cost-Effective**: Cheaper than collecting more real data
5. **Test Model Robustness**: Evaluate performance on varied data

### Important Principles

✅ **DO:**
- Always test on **real data only**
- Use synthetic data to **augment** (not replace) real data
- Check distribution similarity between real and synthetic data
- Start with small synthetic ratios and increase gradually
- Monitor production performance

❌ **DON'T:**
- Include synthetic data in test set
- Replace real data with synthetic data
- Assume synthetic data perfectly represents real patterns
- Ignore distribution differences

---

## Prerequisites

### 1. Required Data Files

```
data/
├── raw/
│   ├── transactions.csv        # Real transaction data
│   ├── customers.csv           # Customer data
│   └── synthetic_transactions.csv  # Synthetic transaction data (your generated data)
```

### 2. Verify Data Structure

Your synthetic data must have the **same columns** as real data:

```python
import pandas as pd

# Check real data
real = pd.read_csv('data/raw/transactions.csv')
print("Real data columns:", real.columns.tolist())

# Check synthetic data
synthetic = pd.read_csv('data/raw/synthetic_transactions.csv')
print("Synthetic data columns:", synthetic.columns.tolist())

# Must match!
assert set(real.columns) == set(synthetic.columns), "Column mismatch!"
```

### 3. Check Data Quality

```python
# Check fraud distribution
print(f"Real fraud rate: {real['is_fraud'].mean():.2%}")
print(f"Synthetic fraud rate: {synthetic['is_fraud'].mean():.2%}")

# Check distributions
for col in ['amount', 'customer_age']:
    print(f"\n{col}:")
    print(f"  Real: mean={real[col].mean():.2f}, std={real[col].std():.2f}")
    print(f"  Synthetic: mean={synthetic[col].mean():.2f}, std={synthetic[col].std():.2f}")
```

---

## Data Preparation

### Step 1: Generate or Load Synthetic Data

If you don't have synthetic data yet, you can generate it using SMOTE or other techniques:

```python
from imblearn.over_sampling import SMOTE
import pandas as pd

# Load real data
real_data = pd.read_csv('data/raw/transactions.csv')

# Separate features and target
X = real_data.drop('is_fraud', axis=1)
y = real_data['is_fraud']

# Generate synthetic fraud cases
smote = SMOTE(sampling_strategy=0.3, random_state=42)
X_resampled, y_resampled = smote.fit_resample(X, y)

# Get only the synthetic samples
n_original = len(real_data)
synthetic_data = X_resampled[n_original:].copy()
synthetic_data['is_fraud'] = y_resampled[n_original:]

# Save
synthetic_data.to_csv('data/raw/synthetic_transactions.csv', index=False)
print(f"Generated {len(synthetic_data):,} synthetic transactions")
```

### Step 2: Verify Distribution Similarity

```python
from src.utils.data_combiner import DataCombiner

combiner = DataCombiner()

# Check if synthetic data matches real data distribution
numeric_cols = ['amount', 'customer_age', 'account_age_days']
results = combiner.check_distribution_similarity(
    real_data[numeric_cols],
    synthetic_data[numeric_cols],
    numeric_cols=numeric_cols
)

# Review results
for col, result in results.items():
    if not result['is_similar']:
        print(f"⚠️  Warning: {col} distribution differs significantly")
```

---

## Training Strategies

### Strategy 1: Concatenate (Simple)

**Description**: Combine all real + all synthetic data

**When to use**: When you have limited real data and need maximum augmentation

**Pros**:
- Simple
- Maximum training data

**Cons**:
- May dilute real signal if synthetic data is low quality

```bash
python src/fraud_detection/train_isolation_forest_combined.py \
    --synthetic-path data/raw/synthetic_transactions.csv \
    --strategy concatenate
```

### Strategy 2: Stratified (Controlled Mix)

**Description**: Mix real and synthetic in specific proportions (e.g., 70% real, 30% synthetic)

**When to use**: When you want controlled augmentation

**Pros**:
- Controlled balance between real and synthetic
- Prevents synthetic data from overwhelming real patterns

**Cons**:
- Wastes synthetic data if ratio is low

```bash
python src/fraud_detection/train_isolation_forest_combined.py \
    --synthetic-path data/raw/synthetic_transactions.csv \
    --strategy stratified \
    --real-ratio 0.7  # 70% real, 30% synthetic
```

### Strategy 3: Weighted (Importance Weighting)

**Description**: Use all data but give real data higher importance

**When to use**: When you want to use all data but trust real data more

**Pros**:
- Uses all available data
- Prioritizes real patterns
- Flexible weight adjustment

**Cons**:
- Not all algorithms support sample weights well

```bash
python src/fraud_detection/train_lightgbm_combined.py \
    --synthetic-path data/raw/synthetic_transactions.csv \
    --strategy weighted \
    --real-weight 2.0 \
    --synthetic-weight 1.0
```

---

## Step-by-Step: Isolation Forest

### Option A: Command Line (Recommended for Quick Training)

```bash
cd src/fraud_detection

# Train with stratified strategy (70% real, 30% synthetic)
python train_isolation_forest_combined.py \
    --synthetic-path ../../data/raw/synthetic_transactions.csv \
    --strategy stratified \
    --real-ratio 0.7

# Train with concatenate strategy (all data)
python train_isolation_forest_combined.py \
    --synthetic-path ../../data/raw/synthetic_transactions.csv \
    --strategy concatenate

# Train with real data only (baseline for comparison)
python train_isolation_forest_combined.py --no-synthetic
```

### Option B: Python Script (More Control)

```python
import sys
sys.path.append('src')

from fraud_detection.train_isolation_forest_combined import main

# Train with combined data
detector, metrics = main(
    synthetic_data_path='data/raw/synthetic_transactions.csv',
    combination_strategy='stratified',
    real_ratio=0.7,
    use_synthetic=True
)

print(f"F1 Score: {metrics['f1_score']:.4f}")
print(f"Precision: {metrics['precision']:.4f}")
print(f"Recall: {metrics['recall']:.4f}")
```

### What Happens During Training:

1. ✅ Loads real transaction data
2. ✅ Loads synthetic transaction data
3. ✅ Combines data using chosen strategy
4. ✅ **Checks distribution similarity** (warns if synthetic differs too much)
5. ✅ Splits into train (combined) and test (real only)
6. ✅ Engineers features
7. ✅ Trains Isolation Forest on **legitimate transactions only**
8. ✅ Evaluates on **real test data**
9. ✅ Saves model as `isolation_forest_detector_combined.pkl`

### Output Files:

```
data/
├── models/
│   ├── isolation_forest_detector_combined.pkl     # Trained model
│   ├── feature_engineer_combined.pkl              # Feature transformer
│   ├── isolation_forest_metrics_combined.json     # Performance metrics
│   └── isolation_forest_performance_combined.png  # ROC/PR curves
└── processed/
    └── test_predictions_combined.csv              # Test set predictions
```

---

## Step-by-Step: LightGBM

### Option A: Command Line

```bash
cd src/fraud_detection

# Train with stratified strategy (70% real, 30% synthetic)
python train_lightgbm_combined.py \
    --synthetic-path ../../data/raw/synthetic_transactions.csv \
    --strategy stratified \
    --real-ratio 0.7

# Train with weighted strategy (2x weight for real data)
python train_lightgbm_combined.py \
    --synthetic-path ../../data/raw/synthetic_transactions.csv \
    --strategy weighted \
    --real-weight 2.0 \
    --synthetic-weight 1.0

# Train with concatenate strategy
python train_lightgbm_combined.py \
    --synthetic-path ../../data/raw/synthetic_transactions.csv \
    --strategy concatenate

# Train with real data only (baseline)
python train_lightgbm_combined.py --no-synthetic
```

### Option B: Python Script

```python
import sys
sys.path.append('src')

from fraud_detection.train_lightgbm_combined import main

# Train with combined data
classifier, metrics = main(
    synthetic_data_path='data/raw/synthetic_transactions.csv',
    combination_strategy='weighted',
    real_weight=2.0,
    synthetic_weight=1.0,
    use_synthetic=True
)

print(f"F1 Score: {metrics['f1_score']:.4f}")
print(f"ROC AUC: {metrics['roc_auc']:.4f}")
```

### What Happens During Training:

1. ✅ Loads real transaction data
2. ✅ Loads synthetic transaction data
3. ✅ Combines data using chosen strategy
4. ✅ **Checks distribution similarity**
5. ✅ Splits into train (combined) and test (real only)
6. ✅ Engineers features
7. ✅ Trains LightGBM on **all labeled data** (fraud + legitimate)
8. ✅ Applies sample weights (if weighted strategy)
9. ✅ Evaluates on **real test data**
10. ✅ Saves model as `lightgbm_classifier_combined.pkl`

### Output Files:

```
data/
├── models/
│   ├── lightgbm_classifier_combined.pkl           # Trained model
│   ├── lightgbm_metrics_combined.json             # Performance metrics
│   ├── lightgbm_feature_importance_combined.csv   # Feature importance
│   └── lightgbm_performance_combined.png          # ROC/PR curves
└── processed/
    └── test_predictions_lgb_combined.csv          # Test set predictions
```

---

## Comparing Results

### Step 1: Train Baseline (Real Data Only)

```bash
# Isolation Forest - real only
python src/fraud_detection/train_isolation_forest_combined.py --no-synthetic

# LightGBM - real only
python src/fraud_detection/train_lightgbm_combined.py --no-synthetic
```

### Step 2: Train with Combined Data

```bash
# Isolation Forest - combined
python src/fraud_detection/train_isolation_forest_combined.py \
    --synthetic-path data/raw/synthetic_transactions.csv \
    --strategy stratified \
    --real-ratio 0.7

# LightGBM - combined
python src/fraud_detection/train_lightgbm_combined.py \
    --synthetic-path data/raw/synthetic_transactions.csv \
    --strategy stratified \
    --real-ratio 0.7
```

### Step 3: Compare Metrics

```python
import json
import pandas as pd

# Load metrics
with open('data/models/lightgbm_metrics_real_only.json') as f:
    baseline = json.load(f)

with open('data/models/lightgbm_metrics_combined.json') as f:
    combined = json.load(f)

# Compare
comparison = pd.DataFrame({
    'Metric': ['F1 Score', 'Precision', 'Recall', 'ROC AUC'],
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

comparison['Improvement'] = (
    (comparison['Combined'] - comparison['Real Only']) / comparison['Real Only'] * 100
)

print(comparison)
```

Expected output:
```
     Metric  Real Only  Combined  Improvement
0  F1 Score     0.8234    0.8567        4.04%
1 Precision     0.7891    0.8123        2.94%
2    Recall     0.8601    0.9045        5.16%
3   ROC AUC     0.9123    0.9289        1.82%
```

---

## Best Practices

### 1. Start Conservative

Begin with small synthetic data ratios and increase gradually:

```bash
# Start with 10% synthetic
python train_lightgbm_combined.py \
    --synthetic-path data/raw/synthetic_transactions.csv \
    --strategy stratified \
    --real-ratio 0.9

# Then try 30%
--real-ratio 0.7

# Then try 50%
--real-ratio 0.5
```

### 2. Always Validate on Real Data

**CRITICAL**: Never include synthetic data in your test set!

The training scripts automatically ensure this, but if you write custom code:

```python
# ✅ CORRECT
train_combined, test_real_only = combiner.combine_datasets(
    real_data=real,
    synthetic_data=synthetic,
    test_real_only=True  # ← CRITICAL!
)

# ❌ WRONG
# Don't mix synthetic data in test set
```

### 3. Monitor Distribution Similarity

Before training, check if synthetic data matches real data:

```python
from utils.data_combiner import DataCombiner

combiner = DataCombiner()
combiner.check_distribution_similarity(
    real_data,
    synthetic_data,
    numeric_cols=['amount', 'customer_age', 'account_age_days']
)
```

### 4. Track Experiments

Keep a log of your experiments:

```python
experiments = []

for real_ratio in [0.9, 0.7, 0.5]:
    classifier, metrics = main(
        synthetic_data_path='data/raw/synthetic_transactions.csv',
        combination_strategy='stratified',
        real_ratio=real_ratio
    )

    experiments.append({
        'real_ratio': real_ratio,
        'f1_score': metrics['f1_score'],
        'precision': metrics['precision'],
        'recall': metrics['recall']
    })

# Save results
pd.DataFrame(experiments).to_csv('experiments.csv', index=False)
```

### 5. Recommended Ratios

| Real Data Amount | Recommended Strategy | Real:Synthetic Ratio |
|------------------|---------------------|---------------------|
| >10,000 samples | Stratified | 90:10 or 80:20 |
| 5,000-10,000 | Stratified | 70:30 |
| 1,000-5,000 | Stratified or Weighted | 50:50 |
| <1,000 | Weighted (2:1) | Use all data |

### 6. Model-Specific Tips

**Isolation Forest:**
- Trains only on legitimate transactions
- Less sensitive to synthetic data quality
- Use stratified strategy with 70-80% real data

**LightGBM:**
- Trains on all labeled data (fraud + legitimate)
- More sensitive to synthetic data quality
- Use weighted strategy (2x weight for real data)
- Benefits more from synthetic fraud cases

---

## Troubleshooting

### Issue 1: Poor Performance with Synthetic Data

**Symptom**: Model performs worse with synthetic data than without

**Solutions**:
1. Check distribution similarity
2. Reduce synthetic ratio
3. Increase real data weight
4. Improve synthetic data generation

```python
# Reduce synthetic ratio
--real-ratio 0.9  # Only 10% synthetic

# Increase real weight
--strategy weighted --real-weight 5.0 --synthetic-weight 1.0
```

### Issue 2: Distribution Warnings

**Symptom**: Many columns show distribution differences

**Solutions**:
1. Review synthetic data generation process
2. Use only well-matching features
3. Apply distribution matching techniques

```python
# Check which columns differ
results = combiner.check_distribution_similarity(real, synthetic)
bad_cols = [col for col, res in results.items() if not res['is_similar']]
print(f"Problematic columns: {bad_cols}")
```

### Issue 3: Out of Memory

**Symptom**: Training crashes due to memory

**Solutions**:
1. Use stratified strategy with lower ratio
2. Sample synthetic data
3. Reduce LightGBM n_estimators

```python
# Sample synthetic data
synthetic_sample = synthetic_data.sample(frac=0.5, random_state=42)
```

### Issue 4: Training Very Slow

**Symptom**: Training takes too long

**Solutions**:
1. Use stratified strategy
2. Reduce training data size
3. Lower LightGBM parameters

```bash
# Use less synthetic data
--strategy stratified --real-ratio 0.8
```

---

## Quick Reference

### Train Both Models (Recommended)

```bash
# 1. Train Isolation Forest with 70% real, 30% synthetic
python src/fraud_detection/train_isolation_forest_combined.py \
    --synthetic-path data/raw/synthetic_transactions.csv \
    --strategy stratified \
    --real-ratio 0.7

# 2. Train LightGBM with weighted strategy
python src/fraud_detection/train_lightgbm_combined.py \
    --synthetic-path data/raw/synthetic_transactions.csv \
    --strategy weighted \
    --real-weight 2.0 \
    --synthetic-weight 1.0
```

### Compare with Baseline

```bash
# Baseline (real only)
python src/fraud_detection/train_isolation_forest_combined.py --no-synthetic
python src/fraud_detection/train_lightgbm_combined.py --no-synthetic

# Combined
python src/fraud_detection/train_isolation_forest_combined.py \
    --synthetic-path data/raw/synthetic_transactions.csv \
    --strategy stratified --real-ratio 0.7

python src/fraud_detection/train_lightgbm_combined.py \
    --synthetic-path data/raw/synthetic_transactions.csv \
    --strategy stratified --real-ratio 0.7
```

---

## Summary

✅ **Key Takeaways:**

1. Always test on **real data only**
2. Start with **small synthetic ratios** (10-30%)
3. **Check distribution similarity** before training
4. Use **stratified** strategy for controlled augmentation
5. Use **weighted** strategy when synthetic quality is uncertain
6. **Compare** against real-only baseline
7. **Monitor production** performance after deployment

📊 **Expected Improvements:**

- Recall: +5-15% (catches more fraud)
- F1 Score: +2-8% (better balance)
- ROC AUC: +1-5% (better discrimination)

⚠️ **Remember:**

- Synthetic data augments, doesn't replace real data
- Quality of synthetic data matters
- Always validate improvements on real test data
- Production performance is the ultimate test

---

**Need Help?**

- Check the example outputs in `data/models/*_metrics_combined.json`
- Review visualizations in `data/models/*_performance_combined.png`
- Compare with baseline metrics in `*_real_only` files
