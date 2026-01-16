import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import random
from typing import List, Dict
import json

class TransactionDataGenerator:
    """Generate synthetic transaction data for AML system development"""
    
    def __init__(self, n_customers: int = 1000, n_transactions: int = 50000, fraud_rate: float = 0.02):
        """
        Args:
            n_customers: Number of unique customers
            n_transactions: Total number of transactions
            fraud_rate: Percentage of fraudulent transactions
        """
        self.n_customers = n_customers
        self.n_transactions = n_transactions
        self.fraud_rate = fraud_rate
        
        # Define countries and risk levels
        self.low_risk_countries = ['US', 'UK', 'DE', 'FR', 'CA', 'AU', 'JP', 'SG']
        self.medium_risk_countries = ['BR', 'IN', 'ZA', 'MX', 'AR', 'TH']
        self.high_risk_countries = ['IR', 'KP', 'SY', 'AF', 'YE', 'SO']
        
        # Transaction types
        self.transaction_types = [
            'wire_transfer', 'ach_transfer', 'card_payment', 
            'atm_withdrawal', 'check_deposit', 'online_payment'
        ]
        
    def generate_customers(self) -> pd.DataFrame:
        """Generate customer profiles"""
        customers = []
        
        for i in range(self.n_customers):
            # Determine if this customer will be involved in fraud (10% of fraud_rate customers are fraudsters)
            is_fraudster = random.random() < (self.fraud_rate * 10)
            
            # Customer risk profile
            if is_fraudster:
                country = random.choice(self.high_risk_countries + self.medium_risk_countries)
                account_age_days = random.randint(1, 90)  # New accounts
                kyc_status = 'incomplete' if random.random() < 0.5 else 'complete'
            else:
                country = random.choice(self.low_risk_countries + self.medium_risk_countries)
                account_age_days = random.randint(90, 1825)  # 3 months to 5 years
                kyc_status = 'complete'
            
            customer = {
                'customer_id': f'CUST{i:06d}',
                'account_age_days': account_age_days,
                'country': country,
                'kyc_status': kyc_status,
                'risk_rating': self._calculate_risk_rating(country, account_age_days, kyc_status),
                'is_fraudster': is_fraudster,
                'typical_transaction_amount': np.random.lognormal(6, 2),  # Avg around $400
                'typical_monthly_transactions': int(np.random.gamma(5, 2))  # Avg around 10
            }
            customers.append(customer)
        
        return pd.DataFrame(customers)
    
    def _calculate_risk_rating(self, country: str, account_age: int, kyc_status: str) -> str:
        """Calculate customer risk rating"""
        score = 0
        
        if country in self.high_risk_countries:
            score += 3
        elif country in self.medium_risk_countries:
            score += 2
        else:
            score += 1
        
        if account_age < 30:
            score += 2
        elif account_age < 90:
            score += 1
        
        if kyc_status != 'complete':
            score += 2
        
        if score >= 5:
            return 'high'
        elif score >= 3:
            return 'medium'
        else:
            return 'low'
    
    def generate_transactions(self, customers_df: pd.DataFrame) -> pd.DataFrame:
        """Generate transaction data"""
        transactions = []
        
        start_date = datetime.now() - timedelta(days=365)
        n_fraud = int(self.n_transactions * self.fraud_rate)
        n_legitimate = self.n_transactions - n_fraud
        
        print(f"Generating {n_legitimate} legitimate transactions...")
        # Generate legitimate transactions
        for i in range(n_legitimate):
            customer = customers_df.sample(n=1).iloc[0]
            transaction = self._generate_legitimate_transaction(customer, start_date, i)
            transactions.append(transaction)
        
        print(f"Generating {n_fraud} fraudulent transactions...")
        # Generate fraudulent transactions
        fraudster_customers = customers_df[customers_df['is_fraudster'] == True]
        for i in range(n_fraud):
            if len(fraudster_customers) > 0:
                customer = fraudster_customers.sample(n=1).iloc[0]
            else:
                customer = customers_df.sample(n=1).iloc[0]
            
            transaction = self._generate_fraudulent_transaction(customer, start_date, i + n_legitimate)
            transactions.append(transaction)
        
        df = pd.DataFrame(transactions)
        
        # Sort by timestamp
        df = df.sort_values('timestamp').reset_index(drop=True)
        df['transaction_id'] = [f'TXN{i:08d}' for i in range(len(df))]
        
        return df
    
    def _generate_legitimate_transaction(self, customer: pd.Series, start_date: datetime, idx: int) -> Dict:
        """Generate a legitimate transaction"""
        # Normal transaction amount around customer's typical amount
        amount = abs(np.random.normal(customer['typical_transaction_amount'], 
                                      customer['typical_transaction_amount'] * 0.5))
        amount = round(max(10, min(amount, 10000)), 2)  # Between $10 and $10,000
        
        # Random timestamp within business hours mostly
        days_offset = random.randint(0, 365)
        hour = int(np.random.normal(14, 4))  # Peak around 2 PM
        hour = max(0, min(23, hour))
        
        timestamp = start_date + timedelta(days=days_offset, hours=hour, minutes=random.randint(0, 59))
        
        transaction = {
            'timestamp': timestamp,
            'customer_id': customer['customer_id'],
            'amount': amount,
            'currency': 'USD',
            'transaction_type': random.choice(self.transaction_types),
            'sender_country': customer['country'],
            'receiver_country': random.choice(self.low_risk_countries + self.medium_risk_countries),
            'is_fraud': 0,
            'fraud_type': None
        }
        
        return transaction
    
    def _generate_fraudulent_transaction(self, customer: pd.Series, start_date: datetime, idx: int) -> Dict:
        """Generate a fraudulent transaction"""
        fraud_patterns = ['structuring', 'unusual_amount', 'rapid_movement', 'high_risk_country']
        fraud_type = random.choice(fraud_patterns)
        
        if fraud_type == 'structuring':
            # Just below reporting threshold ($10,000)
            amount = round(random.uniform(9000, 9900), 2)
        elif fraud_type == 'unusual_amount':
            # Much larger than typical
            amount = round(customer['typical_transaction_amount'] * random.uniform(5, 20), 2)
        elif fraud_type == 'rapid_movement':
            amount = round(random.uniform(3000, 8000), 2)
        else:  # high_risk_country
            amount = round(random.uniform(5000, 15000), 2)
        
        # Unusual hours
        hour = random.choice([1, 2, 3, 4, 22, 23])
        days_offset = random.randint(0, 365)
        timestamp = start_date + timedelta(days=days_offset, hours=hour, minutes=random.randint(0, 59))
        
        # High risk recipient country
        receiver_country = random.choice(self.high_risk_countries + self.medium_risk_countries)
        
        transaction = {
            'timestamp': timestamp,
            'customer_id': customer['customer_id'],
            'amount': amount,
            'currency': 'USD',
            'transaction_type': random.choice(['wire_transfer', 'online_payment']),
            'sender_country': customer['country'],
            'receiver_country': receiver_country,
            'is_fraud': 1,
            'fraud_type': fraud_type
        }
        
        return transaction
    
    def save_data(self, customers_df: pd.DataFrame, transactions_df: pd.DataFrame, output_dir: str = 'data/raw'):
        """Save generated data to CSV files"""
        customers_df.to_csv(f'{output_dir}/customers.csv', index=False)
        transactions_df.to_csv(f'{output_dir}/transactions.csv', index=False)
        
        print(f"\n✅ Data saved successfully!")
        print(f"   - Customers: {len(customers_df)}")
        print(f"   - Transactions: {len(transactions_df)}")
        print(f"   - Fraud rate: {transactions_df['is_fraud'].mean():.2%}")
        print(f"   - Date range: {transactions_df['timestamp'].min()} to {transactions_df['timestamp'].max()}")


if __name__ == "__main__":
    print("🔄 Generating synthetic transaction data...\n")
    
    # Create generator
    generator = TransactionDataGenerator(
        n_customers=1000,
        n_transactions=50000,
        fraud_rate=0.02  # 2% fraud rate
    )
    
    # Generate data
    customers_df = generator.generate_customers()
    transactions_df = generator.generate_transactions(customers_df)
    
    # Save data
    generator.save_data(customers_df, transactions_df)
    
    print("\n📊 Sample transactions:")
    print(transactions_df.head(10))