"""
Preprocess Real PIX Transaction Data
Converts real_data.csv (PIX format) to the format expected by training scripts
"""

import pandas as pd
import numpy as np
from datetime import datetime

def preprocess_real_pix_data(input_path: str, output_path: str, customers_output_path: str = None):
    """
    Convert real PIX data to training format

    Args:
        input_path: Path to real_data.csv (PIX format)
        output_path: Where to save converted transactions
        customers_output_path: Where to save extracted customers (optional)
    """
    print("\n" + "="*70)
    print("PREPROCESSING REAL PIX TRANSACTION DATA")
    print("="*70)

    # Step 1: Load real PIX data (semicolon-delimited)
    print("\n[*] Step 1: Loading real PIX data...")
    df = pd.read_csv(input_path, delimiter=';', encoding='utf-8')

    print(f"   - Loaded {len(df):,} transactions")
    print(f"   - Columns: {list(df.columns)}")

    # Step 2: Create transactions in expected format
    print("\n[*] Step 2: Converting to training format...")

    # First, parse and clean timestamps
    df['timestamp_parsed'] = pd.to_datetime(df['DataHora'], errors='coerce')

    # Drop rows with invalid dates
    invalid_dates = df['timestamp_parsed'].isna().sum()
    if invalid_dates > 0:
        print(f"   - Warning: {invalid_dates} rows with invalid dates will be removed")
        df = df.dropna(subset=['timestamp_parsed']).reset_index(drop=True)

    transactions = pd.DataFrame()

    # Map columns
    transactions['transaction_id'] = df['EndToEndId'].values
    transactions['timestamp'] = df['timestamp_parsed'].values
    transactions['amount'] = df['Valor'].values
    transactions['currency'] = df['Moeda'].values

    # Transaction type mapping
    transactions['transaction_type'] = 'pix_transfer'

    # Sender/Receiver info
    transactions['sender_name'] = df['Pagador_Nome']
    transactions['sender_id'] = df['Pagador_CPF_CNPJ']
    transactions['sender_bank'] = df['Pagador_Banco']

    transactions['receiver_name'] = df['Recebedor_Nome']
    transactions['receiver_id'] = df['Recebedor_CPF_CNPJ']
    transactions['receiver_bank'] = df['Recebedor_Banco']

    # PIX specific
    transactions['pix_key'] = df['ChavePix_Utilizada']
    transactions['pix_key_type'] = df['TipoChave']
    transactions['description'] = df['Descricao']
    transactions['status'] = df['Status']

    # Fraud label (Anomalia column: 0 = normal, 1 = fraud)
    transactions['is_fraud'] = df['Anomalia'].astype(int)

    # Add placeholder columns that training scripts expect
    # (You can enhance these based on your actual data)
    transactions['sender_country'] = 'BR'  # Brazil
    transactions['receiver_country'] = 'BR'  # Assume domestic unless you have this info

    # Create customer_id from sender CPF/CNPJ
    # Use hash to create consistent customer IDs
    transactions['customer_id'] = transactions['sender_id'].apply(
        lambda x: hash(str(x)) % 100000 if pd.notna(x) else np.nan
    ).astype(int)

    # Add fraud_type (you can categorize based on your domain knowledge)
    transactions['fraud_type'] = transactions.apply(
        lambda row: _categorize_fraud(row) if row['is_fraud'] == 1 else 'legitimate',
        axis=1
    )

    # Reorder columns to match expected format
    column_order = [
        'timestamp', 'customer_id', 'amount', 'currency', 'transaction_type',
        'sender_country', 'receiver_country', 'is_fraud', 'fraud_type', 'transaction_id',
        # Additional columns
        'sender_name', 'sender_id', 'sender_bank',
        'receiver_name', 'receiver_id', 'receiver_bank',
        'pix_key', 'pix_key_type', 'description', 'status'
    ]

    transactions = transactions[column_order]

    print(f"   - Converted {len(transactions):,} transactions")
    print(f"   - Fraud rate: {transactions['is_fraud'].mean():.2%}")
    print(f"   - Fraud cases: {transactions['is_fraud'].sum():,}")
    print(f"   - Legitimate cases: {(transactions['is_fraud'] == 0).sum():,}")

    # Step 3: Create customers DataFrame
    if customers_output_path:
        print("\n[*] Step 3: Creating customers DataFrame...")

        customers = pd.DataFrame()

        # Get unique senders
        unique_customers = transactions.groupby('customer_id').agg({
            'sender_name': 'first',
            'sender_id': 'first',
            'sender_bank': 'first',
            'timestamp': ['min', 'max', 'count']
        }).reset_index()

        customers['customer_id'] = unique_customers['customer_id']
        customers['customer_name'] = unique_customers['sender_name']['first']
        customers['cpf_cnpj'] = unique_customers['sender_id']['first']
        customers['bank'] = unique_customers['sender_bank']['first']
        customers['first_transaction'] = unique_customers['timestamp']['min']
        customers['last_transaction'] = unique_customers['timestamp']['max']
        customers['total_transactions'] = unique_customers['timestamp']['count']

        # Calculate account age in days
        customers['account_age_days'] = (
            pd.to_datetime('today') - pd.to_datetime(customers['first_transaction'])
        ).dt.days

        # Placeholder for age (you may have this in your data)
        customers['customer_age'] = 35  # Default placeholder

        # Risk score (based on transaction patterns)
        fraud_counts = transactions.groupby('customer_id')['is_fraud'].sum()
        customers['fraud_count'] = customers['customer_id'].map(fraud_counts).fillna(0)
        customers['risk_score'] = (customers['fraud_count'] / customers['total_transactions']).fillna(0)

        print(f"   - Created {len(customers):,} customer records")

        # Save customers
        customers.to_csv(customers_output_path, index=False)
        print(f"   - Saved to: {customers_output_path}")

    # Step 4: Save converted transactions
    print(f"\n[*] Step 4: Saving converted data...")
    transactions.to_csv(output_path, index=False)
    print(f"   - Saved to: {output_path}")

    # Step 5: Summary statistics
    print(f"\n[*] Step 5: Data Summary:")
    print(f"   Date range: {transactions['timestamp'].min()} to {transactions['timestamp'].max()}")
    print(f"   Amount range: {transactions['amount'].min():.2f} to {transactions['amount'].max():.2f}")
    print(f"   Average amount: {transactions['amount'].mean():.2f}")
    print(f"   Unique customers: {transactions['customer_id'].nunique():,}")
    print(f"   Transaction types: {transactions['transaction_type'].unique()}")

    print(f"\n[SUCCESS] Preprocessing complete!")
    print(f"\nNext steps:")
    print(f"   1. Use {output_path} as your REAL dataset")
    print(f"   2. Use data/raw/transactions.csv as your SYNTHETIC dataset")
    print(f"   3. Run combined training scripts")

    return transactions, customers if customers_output_path else None


def _categorize_fraud(row):
    """Categorize fraud type based on transaction characteristics"""
    amount = row['amount']

    # Simple heuristic categorization (customize based on your domain knowledge)
    if amount > 10000:
        return 'high_value_fraud'
    elif 'test' in str(row['description']).lower() or 'teste' in str(row['description']).lower():
        return 'test_fraud'
    elif row.get('pix_key_type') == 'CPF':
        return 'identity_fraud'
    else:
        return 'suspicious_pattern'


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description='Preprocess real PIX transaction data')
    parser.add_argument('--input', type=str, default='../../data/raw/real_data.csv',
                       help='Path to real_data.csv')
    parser.add_argument('--output', type=str, default='../../data/raw/real_transactions_processed.csv',
                       help='Where to save processed transactions')
    parser.add_argument('--customers', type=str, default='../../data/raw/real_customers_processed.csv',
                       help='Where to save processed customers')

    args = parser.parse_args()

    # Run preprocessing
    transactions, customers = preprocess_real_pix_data(
        input_path=args.input,
        output_path=args.output,
        customers_output_path=args.customers
    )

    print("\n" + "="*70)
    print("Ready to train!")
    print("="*70)
    print(f"\nUse these commands:")
    print(f"\n# Train Isolation Forest")
    print(f"python src/fraud_detection/train_isolation_forest_combined.py \\")
    print(f"    --real-path {args.output} \\")
    print(f"    --synthetic-path data/raw/transactions.csv \\")
    print(f"    --strategy stratified \\")
    print(f"    --real-ratio 0.7")

    print(f"\n# Train LightGBM")
    print(f"python src/fraud_detection/train_lightgbm_combined.py \\")
    print(f"    --real-path {args.output} \\")
    print(f"    --synthetic-path data/raw/transactions.csv \\")
    print(f"    --strategy weighted \\")
    print(f"    --real-weight 2.0")
