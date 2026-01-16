"""
Visualize Real and Synthetic Data Before Training
Shows data distributions and statistics
"""

import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
import numpy as np

print("\n" + "="*70)
print("DATA VISUALIZATION")
print("="*70)

# Load data
print("\n[*] Loading data...")
real_df = pd.read_csv('data/raw/real_transactions_processed.csv')
synth_df = pd.read_csv('data/raw/synthetic_transactions.csv')

print(f"  Real: {len(real_df):,} transactions")
print(f"  Synthetic: {len(synth_df):,} transactions")

# Create figure with subplots
fig, axes = plt.subplots(2, 3, figsize=(18, 10))
fig.suptitle('Real vs Synthetic Transaction Data Comparison', fontsize=16, fontweight='bold')

# 1. Amount Distribution
ax = axes[0, 0]
ax.hist(real_df['amount'], bins=50, alpha=0.6, label='Real', color='blue', density=True)
ax.hist(synth_df['amount'], bins=50, alpha=0.6, label='Synthetic', color='orange', density=True)
ax.set_xlabel('Transaction Amount')
ax.set_ylabel('Density')
ax.set_title('Amount Distribution')
ax.legend()
ax.grid(alpha=0.3)

# 2. Fraud Rate Comparison
ax = axes[0, 1]
fraud_rates = [real_df['is_fraud'].mean() * 100, synth_df['is_fraud'].mean() * 100]
bars = ax.bar(['Real', 'Synthetic'], fraud_rates, color=['blue', 'orange'], alpha=0.7)
ax.set_ylabel('Fraud Rate (%)')
ax.set_title('Fraud Rate Comparison')
ax.grid(axis='y', alpha=0.3)
# Add value labels on bars
for bar, rate in zip(bars, fraud_rates):
    height = bar.get_height()
    ax.text(bar.get_x() + bar.get_width()/2., height,
            f'{rate:.2f}%', ha='center', va='bottom', fontweight='bold')

# 3. Transaction Count by Type
ax = axes[0, 2]
real_types = real_df['transaction_type'].value_counts()
synth_types = synth_df['transaction_type'].value_counts()
x = np.arange(len(real_types))
width = 0.35
ax.bar(x - width/2, real_types.values, width, label='Real', alpha=0.7, color='blue')
ax.bar(x + width/2, synth_types.values, width, label='Synthetic', alpha=0.7, color='orange')
ax.set_ylabel('Count')
ax.set_title('Transaction Types')
ax.set_xticks(x)
ax.set_xticklabels(real_types.index, rotation=45, ha='right')
ax.legend()
ax.grid(axis='y', alpha=0.3)

# 4. Amount by Fraud Status (Real Data)
ax = axes[1, 0]
real_legitimate = real_df[real_df['is_fraud'] == 0]['amount']
real_fraud = real_df[real_df['is_fraud'] == 1]['amount']
ax.boxplot([real_legitimate, real_fraud], labels=['Legitimate', 'Fraud'])
ax.set_ylabel('Amount')
ax.set_title('Real Data: Amount by Fraud Status')
ax.grid(alpha=0.3)

# 5. Amount by Fraud Status (Synthetic Data)
ax = axes[1, 1]
synth_legitimate = synth_df[synth_df['is_fraud'] == 0]['amount']
synth_fraud = synth_df[synth_df['is_fraud'] == 1]['amount']
ax.boxplot([synth_legitimate, synth_fraud], labels=['Legitimate', 'Fraud'])
ax.set_ylabel('Amount')
ax.set_title('Synthetic Data: Amount by Fraud Status')
ax.grid(alpha=0.3)

# 6. Data Summary Table
ax = axes[1, 2]
ax.axis('off')
summary_data = [
    ['Metric', 'Real', 'Synthetic'],
    ['Total Transactions', f'{len(real_df):,}', f'{len(synth_df):,}'],
    ['Fraud Cases', f'{real_df["is_fraud"].sum():,}', f'{synth_df["is_fraud"].sum():,}'],
    ['Fraud Rate', f'{real_df["is_fraud"].mean():.2%}', f'{synth_df["is_fraud"].mean():.2%}'],
    ['Avg Amount', f'${real_df["amount"].mean():.2f}', f'${synth_df["amount"].mean():.2f}'],
    ['Max Amount', f'${real_df["amount"].max():.2f}', f'${synth_df["amount"].max():.2f}'],
]
table = ax.table(cellText=summary_data, loc='center', cellLoc='left')
table.auto_set_font_size(False)
table.set_fontsize(10)
table.scale(1, 2)
# Style header row
for i in range(3):
    table[(0, i)].set_facecolor('#40466e')
    table[(0, i)].set_text_props(weight='bold', color='white')

plt.tight_layout()
output_path = 'data/models/data_comparison.png'
plt.savefig(output_path, dpi=150, bbox_inches='tight')
print(f"\n[SUCCESS] Visualization saved to: {output_path}")

# Print detailed statistics
print("\n" + "="*70)
print("DATA STATISTICS")
print("="*70)

print("\n[REAL DATA]")
print(f"  Total: {len(real_df):,}")
print(f"  Fraud: {real_df['is_fraud'].sum():,} ({real_df['is_fraud'].mean():.2%})")
print(f"  Legitimate: {(real_df['is_fraud']==0).sum():,} ({(real_df['is_fraud']==0).mean():.2%})")
print(f"  Amount range: ${real_df['amount'].min():.2f} - ${real_df['amount'].max():.2f}")
print(f"  Average amount: ${real_df['amount'].mean():.2f}")
print(f"  Unique customers: {real_df['customer_id'].nunique():,}")

print("\n[SYNTHETIC DATA]")
print(f"  Total: {len(synth_df):,}")
print(f"  Fraud: {synth_df['is_fraud'].sum():,} ({synth_df['is_fraud'].mean():.2%})")
print(f"  Legitimate: {(synth_df['is_fraud']==0).sum():,} ({(synth_df['is_fraud']==0).mean():.2%})")
print(f"  Amount range: ${synth_df['amount'].min():.2f} - ${synth_df['amount'].max():.2f}")
print(f"  Average amount: ${synth_df['amount'].mean():.2f}")
print(f"  Unique customers: {synth_df['customer_id'].nunique():,}")

print("\n[COMBINED (if using stratified 70:30)]")
combined_count = int(len(real_df) * 0.7 + len(synth_df) * 0.3)
print(f"  Estimated training set size: ~{combined_count:,} transactions")
print(f"  Estimated test set size: ~{int(len(real_df) * 0.3):,} transactions (real only)")

print("\n" + "="*70)
print(f"View the visualization: {output_path}")
print("="*70)
