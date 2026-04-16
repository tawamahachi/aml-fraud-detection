import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List
import warnings
warnings.filterwarnings('ignore')

class FeatureEngineer:
    """Feature engineering for fraud detection"""
    
    def __init__(self):
        self.customer_profiles = {}
        
    def fit(self, transactions_df: pd.DataFrame, customers_df: pd.DataFrame):
        """
        Learn customer profiles from historical data
        
        Args:
            transactions_df: Historical transactions
            customers_df: Customer information
        """
        print("🔄 Learning customer profiles...")
        
        # Normalize customer data: derive missing columns from available data
        customers_df = self._normalize_customers(customers_df)
        
        # Merge customer data
        df = transactions_df.merge(customers_df, on='customer_id', how='left')
        
        # Fill missing values after merge
        df['risk_rating'] = df['risk_rating'].fillna('low')
        df['account_age_days'] = df['account_age_days'].fillna(365)
        
        # Calculate customer profiles
        for customer_id in df['customer_id'].unique():
            customer_txns = df[df['customer_id'] == customer_id]
            
            self.customer_profiles[customer_id] = {
                'avg_amount': customer_txns['amount'].mean(),
                'std_amount': customer_txns['amount'].std(),
                'median_amount': customer_txns['amount'].median(),
                'total_transactions': len(customer_txns),
                'unique_receivers': customer_txns['receiver_country'].nunique(),
                'preferred_hours': customer_txns['timestamp'].dt.hour.mode().values[0] if len(customer_txns) > 0 else 12,
                'account_age_days': customer_txns['account_age_days'].iloc[0],
                'risk_rating': customer_txns['risk_rating'].iloc[0],
                'primary_country': customer_txns['sender_country'].iloc[0]
            }
        
        print(f"✅ Learned profiles for {len(self.customer_profiles)} customers")
        
    @staticmethod
    def _normalize_customers(customers_df: pd.DataFrame) -> pd.DataFrame:
        """Derive missing columns from available data so both synthetic and real datasets work."""
        df = customers_df.copy()
        # Derive risk_rating from risk_score if needed
        if 'risk_rating' not in df.columns and 'risk_score' in df.columns:
            df['risk_rating'] = pd.cut(df['risk_score'], bins=[-0.01, 0.3, 0.7, 1.01],
                                       labels=['low', 'medium', 'high'])
        if 'risk_rating' not in df.columns:
            df['risk_rating'] = 'low'
        # Derive kyc_status if missing
        if 'kyc_status' not in df.columns:
            df['kyc_status'] = 'complete'
        # Derive country if missing
        if 'country' not in df.columns:
            df['country'] = 'ZW'  # default for Zimbabwe PIX data
        # Ensure account_age_days exists
        if 'account_age_days' not in df.columns:
            df['account_age_days'] = 365
        return df

    def transform(self, transactions_df: pd.DataFrame, customers_df: pd.DataFrame) -> pd.DataFrame:
        """
        Engineer features for transactions
        
        Args:
            transactions_df: Transactions to engineer features for
            customers_df: Customer information
            
        Returns:
            DataFrame with engineered features
        """
        print("🔄 Engineering features...")
        
        df = transactions_df.copy()
        
        # Normalize customer data
        customers_df = self._normalize_customers(customers_df)
        
        # ENSURE TIMESTAMP IS DATETIME (ADD THIS SECTION)
        if 'timestamp' in df.columns:
            if not pd.api.types.is_datetime64_any_dtype(df['timestamp']):
                print("   - Converting timestamp to datetime...")
                df['timestamp'] = pd.to_datetime(df['timestamp'])
        
        # Merge customer data (only if not already present)
        customer_cols = ['account_age_days', 'country', 'kyc_status', 'risk_rating']
        cols_to_merge = ['customer_id'] + [col for col in customer_cols if col not in df.columns]

        if len(cols_to_merge) > 1:  # More than just customer_id
            print(f"   - Merging customer data: {cols_to_merge[1:]}")
            available = [c for c in cols_to_merge if c in customers_df.columns]
            df = df.merge(customers_df[available], on='customer_id', how='left')
        else:
            print("   - Customer data already present, skipping merge")
        
        # Fill any remaining nulls for required columns
        df['risk_rating'] = df['risk_rating'].fillna('low')
        df['kyc_status'] = df['kyc_status'].fillna('complete')
        df['account_age_days'] = df['account_age_days'].fillna(365)
        
        # Sort by timestamp for sequential features
        df = df.sort_values('timestamp').reset_index(drop=True)
        
        # 1. AMOUNT-BASED FEATURES
        print("   - Amount features...")
        # Normalise to USD equivalent so ZWL amounts are compared on the same scale
        df['amount_usd'] = df.apply(lambda r: r['amount'] / 28 if r.get('currency') == 'ZWL' else r['amount'], axis=1)
        df['amount'] = df['amount_usd']  # Normalise amount feature itself so models don't break on RAW ZWL scale
        df['amount_log'] = np.log1p(df['amount'])
        df['amount_rounded'] = (df['amount'] // 1000) * 1000  # Round to nearest $1000
        df['is_high_value'] = (df['amount'] > 10000).astype(int)
        df['is_structured'] = ((df['amount'] >= 9000) & (df['amount'] < 10000)).astype(int)
        
        # Customer-relative amount features
        df['amount_to_customer_avg_ratio'] = df.apply(
            lambda row: row['amount'] / self.customer_profiles.get(row['customer_id'], {}).get('avg_amount', row['amount'])
            if self.customer_profiles.get(row['customer_id'], {}).get('avg_amount', 0) > 0 else 1, 
            axis=1
        )
        
        df['amount_deviation_from_typical'] = df.apply(
            lambda row: abs(row['amount'] - self.customer_profiles.get(row['customer_id'], {}).get('avg_amount', row['amount'])),
            axis=1
        )
        
        # 2. TEMPORAL FEATURES
        print("   - Temporal features...")
        df['hour'] = df['timestamp'].dt.hour
        df['day_of_week'] = df['timestamp'].dt.dayofweek
        df['is_weekend'] = (df['day_of_week'] >= 5).astype(int)
        df['is_business_hours'] = ((df['hour'] >= 9) & (df['hour'] <= 17)).astype(int)
        df['is_night_time'] = ((df['hour'] >= 22) | (df['hour'] <= 5)).astype(int)
        
        # 3. VELOCITY FEATURES (transaction frequency)
        print("   - Velocity features...")
        df = self._add_velocity_features(df)
        
        # 4. GEOGRAPHICAL FEATURES
        print("   - Geographical features...")
        df['sender_receiver_same_country'] = (df['sender_country'] == df['receiver_country']).astype(int)
        df['receiver_is_high_risk'] = df['receiver_country'].isin(['IR', 'KP', 'SY', 'AF', 'YE', 'SO']).astype(int)
        df['sender_is_high_risk'] = df['sender_country'].isin(['IR', 'KP', 'SY', 'AF', 'YE', 'SO']).astype(int)
        
        # 5. CUSTOMER PROFILE FEATURES
        print("   - Customer profile features...")
        df['account_age_category'] = pd.cut(df['account_age_days'], 
                                            bins=[0, 30, 90, 365, np.inf],
                                            labels=['very_new', 'new', 'established', 'mature'])
        
        df['kyc_incomplete'] = (df['kyc_status'] != 'complete').astype(int)
        df['customer_risk_high'] = (df['risk_rating'] == 'high').astype(int)
        df['customer_risk_medium'] = (df['risk_rating'] == 'medium').astype(int)
        
        # 6. TRANSACTION TYPE FEATURES
        print("   - Transaction type features...")
        df['is_wire_transfer'] = (df['transaction_type'] == 'wire_transfer').astype(int)
        df['is_online_payment'] = (df['transaction_type'] == 'online_payment').astype(int)
        
        print(f"✅ Engineered {len(df.columns)} features")
        
        return df
    
    def _add_velocity_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Add transaction velocity features"""
        
        # Calculate time since last transaction for each customer
        df['time_since_last_txn'] = df.groupby('customer_id')['timestamp'].diff().dt.total_seconds() / 3600  # hours
        df['time_since_last_txn'] = df['time_since_last_txn'].fillna(24)  # Default to 24 hours for first transaction
        
        # Cap time_since_last_txn to prevent extreme values from simulated time gaps
        # (e.g., when demo runs months after the history data)
        df['time_since_last_txn'] = df['time_since_last_txn'].clip(upper=24 * 30)  # max 30 days
        
        # Count transactions in various windows
        df['txn_count_1h'] = 0
        df['txn_count_24h'] = 0
        df['txn_count_7d'] = 0
        
        for idx, row in df.iterrows():
            customer_txns = df[(df['customer_id'] == row['customer_id']) & 
                              (df['timestamp'] < row['timestamp'])]
            
            if len(customer_txns) > 0:
                # Last 1 hour
                df.at[idx, 'txn_count_1h'] = len(customer_txns[
                    customer_txns['timestamp'] >= row['timestamp'] - timedelta(hours=1)
                ])
                
                # Last 24 hours
                df.at[idx, 'txn_count_24h'] = len(customer_txns[
                    customer_txns['timestamp'] >= row['timestamp'] - timedelta(days=1)
                ])
                
                # Last 7 days
                df.at[idx, 'txn_count_7d'] = len(customer_txns[
                    customer_txns['timestamp'] >= row['timestamp'] - timedelta(days=7)
                ])
        
        # Velocity indicators
        df['is_rapid_sequence'] = (df['time_since_last_txn'] < 0.5).astype(int)  # Less than 30 minutes
        df['high_frequency_24h'] = (df['txn_count_24h'] > 10).astype(int)
        
        return df
    
    def get_feature_names(self) -> List[str]:
        """Get list of engineered feature names"""
        feature_names = [
            # Amount features
            'amount', 'amount_log', 'is_high_value', 'is_structured',
            'amount_to_customer_avg_ratio', 'amount_deviation_from_typical',
            
            # Temporal features
            'hour', 'day_of_week', 'is_weekend', 'is_business_hours', 'is_night_time',
            
            # Velocity features
            'time_since_last_txn', 'txn_count_1h', 'txn_count_24h', 'txn_count_7d',
            'is_rapid_sequence', 'high_frequency_24h',
            
            # Geographical features
            'sender_receiver_same_country', 'receiver_is_high_risk', 'sender_is_high_risk',
            
            # Customer features
            'account_age_days', 'kyc_incomplete', 'customer_risk_high', 'customer_risk_medium',
            
            # Transaction type features
            'is_wire_transfer', 'is_online_payment'
        ]
        
        return feature_names


if __name__ == "__main__":
    # Test feature engineering
    print("Testing Feature Engineering Module\n")
    
    # Load data
    customers = pd.read_csv('../../data/raw/customers.csv')
    transactions = pd.read_csv('../../data/raw/transactions.csv')
    transactions['timestamp'] = pd.to_datetime(transactions['timestamp'])
    
    # Split into train and test
    split_date = transactions['timestamp'].quantile(0.8)
    train_txns = transactions[transactions['timestamp'] <= split_date]
    test_txns = transactions[transactions['timestamp'] > split_date]
    
    print(f"Train transactions: {len(train_txns)}")
    print(f"Test transactions: {len(test_txns)}\n")
    
    # Initialize and fit feature engineer
    feature_engineer = FeatureEngineer()
    feature_engineer.fit(train_txns, customers)
    
    # Transform test data
    test_features = feature_engineer.transform(test_txns, customers)
    
    print(f"\nEngineered features shape: {test_features.shape}")
    print(f"\nSample features:")
    print(test_features[feature_engineer.get_feature_names()].head())
    
    # Save
    test_features.to_csv('../../data/processed/test_features.csv', index=False)
    print("\n✅ Features saved to data/processed/test_features.csv")