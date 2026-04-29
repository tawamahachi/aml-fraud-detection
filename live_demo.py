"""
Live Demo Script for AML Fraud Detection System
Generates transactions in real-time and displays analysis results
"""

import sys
import io

# Set UTF-8 encoding for Windows console
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

import requests
import random
import time
from datetime import datetime
from typing import Dict, List
from collections import defaultdict

# Try to import colorama for colored output, fall back to plain text if not available
try:
    from colorama import Fore, Back, Style, init
    init(autoreset=True)
    HAS_COLOR = True
except ImportError:
    # Fallback: no colors
    class Fore:
        RED = GREEN = YELLOW = BLUE = MAGENTA = CYAN = WHITE = RESET = ""
    class Back:
        RED = GREEN = YELLOW = BLUE = MAGENTA = CYAN = WHITE = BLACK = RESET = ""
    class Style:
        BRIGHT = DIM = NORMAL = RESET_ALL = ""
    HAS_COLOR = False


class LiveTransactionDemo:
    """Live demonstration with continuous transaction generation"""

    def __init__(self, api_base="http://localhost:8000", delay=2.0,
                 username="superadmin", password="ChangeMe123!"):
        """
        Args:
            api_base: Base URL for the API
            delay: Delay between transactions (seconds)
            username: API username for authentication
            password: API password for authentication
        """
        self.api_base = api_base
        self.delay = delay
        self.username = username
        self.password = password
        self._auth_token: str | None = None  # JWT Bearer token
        # Use timestamp to make transaction IDs unique across restarts
        import time
        self.transaction_counter = int(time.time() * 1000) % 100000000  # Use millisecond timestamp
        self.transaction_sequence = 0  # Track sequence for fraud pattern rotation
        self.fraud_scenarios = ['structuring', 'high_value', 'high_risk_country', 'sanctioned_entity']
        self.fraud_scenario_index = 0  # Current fraud scenario index

        # Zimbabwe dual-currency config
        self.zwl_usd_rate = 28  # ZWL to USD exchange rate
        self.stats = {
            'total': 0,
            'approved': 0,
            'flagged': 0,
            'blocked': 0,
            'fraud_detected': 0,
            'sanctions_detected': 0
        }

        # Customer and entity data
        self.customers = self._generate_customer_pool()
        self.sanctioned_names = self._get_sanctioned_names()

        # High-risk countries for compliance screening
        self.high_risk_countries = ['IR', 'KP', 'SY', 'AF', 'YE', 'VE', 'CU']
        self.low_risk_countries = ['ZA', 'BW', 'MZ', 'GB', 'US', 'CN', 'DE', 'AU', 'SG', 'AE']

        # Transaction types (Zimbabwean payment methods)
        self.transaction_types = ['ecocash_transfer', 'zipit_transfer', 'zig_transfer',
                                   'nostro_usd', 'wire_transfer', 'card_payment']

    def _generate_customer_pool(self, n=100) -> List[Dict]:
        """Generate a pool of Zimbabwean customers (senders are always ZW)"""
        customers = []
        for i in range(n):
            customers.append({
                'customer_id': f'CUST{i:06d}',
                'name': self._name_for_country('ZW'),
                'country': 'ZW',
                'typical_amount': random.uniform(500, 5000)  # Base amount in USD
            })
        return customers

    def _pick_receiver_country(self) -> str:
        """Pick a receiver country — can be any country including ZW"""
        # Weights: ZW 30% (domestic), ZA 20%, GB 12%, US 12%, MZ 10%, BW 8%, CN 8%
        receiver_weights = [
            ('ZW', 30), ('ZA', 20), ('GB', 12), ('US', 12),
            ('MZ', 10), ('BW', 8), ('CN', 8)
        ]
        pool = [c for c, w in receiver_weights for _ in range(w)]
        return random.choice(pool)

    def _name_for_country(self, country: str) -> str:
        """Return a culturally appropriate name for a given country code"""
        names_by_country = {
            'ZW': [
                # Shona & Ndebele personal names
                'Tatenda Moyo', 'Rudo Chigumbura', 'Farai Mutasa', 'Tendai Ncube',
                'Nyasha Mapfumo', 'Chenai Dziva', 'Kudakwashe Sibanda', 'Tsitsi Mhaka',
                'Tinashe Chironga', 'Tambudzai Nkomo', 'Chiedza Mukono', 'Rumbidzai Banda',
                'Tafadzwa Chimedza', 'Munyaradzi Gumbo', 'Shamiso Zvobgo',
                # Zim businesses
                'Zunde Holdings (Pvt) Ltd', 'Ngoda Trading', 'Musasa Mining Co',
                'Hwange Investments', 'Jacaranda Logistics', 'Masvingo Enterprises',
                'Chimanimani Exports', 'Kariba Commodities (Pvt) Ltd'
            ],
            'ZA': [
                'Sipho Dlamini', 'Thabo Nkosi', 'Nomsa Zulu', 'Lerato Molefe',
                'Bongani Khumalo', 'Zanele Ndlovu', 'Kagiso Sithole', 'Ayanda Botha',
                'Standard Bank SA', 'Sasol Limited', 'MTN Group', 'Shoprite Holdings'
            ],
            'MZ': [
                'Carlos Machava', 'Dina Manjate', 'Eduardo Sitoe', 'Fatima Bila',
                'Inacio Chissano', 'Lurdes Nhantumbo', 'Mcel Mozambique', 'Hidroelectrica de Cahora Bassa'
            ],
            'BW': [
                'Kabo Mosibi', 'Lorato Seretse', 'Mpho Gaolekwe', 'Nneka Segosi',
                'Barclays Botswana', 'First National Bank Botswana'
            ],
            'GB': [
                'James Hargreaves', 'Charlotte Whitfield', 'Oliver Singh', 'Amelia Chen',
                'Barclays PLC', 'HSBC Holdings', 'Standard Chartered', 'Natwest Group'
            ],
            'US': [
                'Michael Johnson', 'Sarah Williams', 'David Brown', 'Emily Carter',
                'JPMorgan Chase', 'Citigroup Inc', 'Wells Fargo', 'Goldman Sachs'
            ],
            'CN': [
                'Li Wei', 'Wang Fang', 'Zhang Jian', 'Liu Yang',
                'Bank of China', 'China Construction Bank', 'Huawei Technologies'
            ],
        }
        return random.choice(names_by_country.get(country, names_by_country['ZW']))

    def _get_sanctioned_names(self) -> List[str]:
        """Get sanctioned entity names from the sanctions list"""
        try:
            import pandas as pd
            sanctions = pd.read_csv('data/sanctions_lists/master_sanctions_list.csv')
            return sanctions['name'].tolist()[:20]  # Get first 20
        except:
            # Fallback names if file not found
            return [
                'Sanctioned Individual', 'Blocked Entity', 'Prohibited Organization',
                'Restricted Company', 'Banned Trading Corp'
            ]

    def _generate_transaction(self, fraud_scenario=None) -> Dict:
        """Generate a single transaction with 1 fraud per 5 transactions"""
        self.transaction_counter += 1
        self.transaction_sequence += 1
        customer = random.choice(self.customers)

        # Determine fraud scenario if not specified
        if fraud_scenario is None:
            # Every 5th transaction is fraudulent, rotating through fraud types
            if self.transaction_sequence % 5 == 0:
                # Get current fraud scenario and rotate
                fraud_scenario = self.fraud_scenarios[self.fraud_scenario_index]
                self.fraud_scenario_index = (self.fraud_scenario_index + 1) % len(self.fraud_scenarios)
                print(f"\n🚨 Generating FRAUD scenario: {fraud_scenario.upper().replace('_', ' ')}")
            else:
                fraud_scenario = 'normal'

        # Generate transaction based on scenario
        if fraud_scenario == 'normal':
            return self._generate_normal_transaction(customer)
        elif fraud_scenario == 'structuring':
            return self._generate_structuring_transaction(customer)
        elif fraud_scenario == 'high_value':
            return self._generate_high_value_transaction(customer)
        elif fraud_scenario == 'high_risk_country':
            return self._generate_high_risk_country_transaction(customer)
        elif fraud_scenario == 'sanctioned_entity':
            return self._generate_sanctioned_transaction(customer)
        else:
            return self._generate_normal_transaction(customer)

    def _get_currency_and_amount(self, base_amount_usd: float) -> tuple:
        """Get currency and amount — 60% ZWL, 40% USD (Zimbabwe dual-currency)"""
        if random.random() < 0.6:
            return 'ZWL', round(base_amount_usd * self.zwl_usd_rate * random.uniform(0.8, 1.2), 2)
        else:
            return 'USD', round(base_amount_usd, 2)

    def _generate_normal_transaction(self, customer: Dict) -> Dict:
        """Generate a normal, legitimate transaction — sender always ZW, receiver any country"""
        receiver_country = self._pick_receiver_country()
        base_amount = customer['typical_amount'] * random.uniform(0.5, 2.0)
        currency, amount = self._get_currency_and_amount(base_amount)

        return {
            'transaction_id': f'TXN{self.transaction_counter:08d}',
            'customer_id': customer['customer_id'],
            'amount': amount,
            'currency': currency,
            'transaction_type': self._pick_transaction_type_for(currency),
            'sender_country': customer['country'],
            'receiver_country': receiver_country,
            'sender_name': customer['name'],
            'receiver_name': self._name_for_country(receiver_country),
            'timestamp': datetime.now().isoformat()
        }

    def _pick_transaction_type_for(self, currency: str) -> str:
        """
        Return a transaction type that is valid for the given currency.

        Business rules
        --------------
        * zig_transfer  → currency MUST be ZIG/ZWL
        * nostro_usd    → currency MUST be USD
        * ecocash_transfer, zipit_transfer, wire_transfer, card_payment → either currency
        """
        if currency in ('ZWL', 'ZIG'):
            # ZiG transactions can be ZiG types or general types (but NOT nostro_usd)
            allowed = ['zig_transfer', 'ecocash_transfer', 'zipit_transfer', 'wire_transfer', 'card_payment']
        else:  # USD
            # USD transactions can be NOSTRO or general types (but NOT zig_transfer)
            allowed = ['nostro_usd', 'ecocash_transfer', 'wire_transfer', 'card_payment']
        return random.choice(allowed)

    def _generate_structuring_transaction(self, customer: Dict) -> Dict:
        """Generate structuring attempt (just below reporting threshold)"""
        # In Zimbabwe, threshold can be USD or ZWL equivalent
        if random.random() < 0.5:
            currency, amount = 'USD', round(random.uniform(9000, 9999), 2)
        else:
            currency, amount = 'ZWL', round(random.uniform(252000, 279999), 2)  # ~$9k-$10k in ZWL at 28x

        return {
            'transaction_id': f'TXN{self.transaction_counter:08d}',
            'customer_id': customer['customer_id'],
            'amount': amount,
            'currency': currency,
            'transaction_type': 'ecocash_transfer',
            'sender_country': customer['country'],
            'receiver_country': random.choice(self.low_risk_countries),
            'sender_name': customer['name'],
            'receiver_name': 'Mbare Cash Trading',
            'timestamp': datetime.now().isoformat()
        }

    def _generate_high_value_transaction(self, customer: Dict) -> Dict:
        """Generate unusually high value transaction"""
        base_amount = customer['typical_amount'] * random.uniform(10, 30)
        currency, amount = self._get_currency_and_amount(base_amount)

        return {
            'transaction_id': f'TXN{self.transaction_counter:08d}',
            'customer_id': customer['customer_id'],
            'amount': amount,
            'currency': currency,
            'transaction_type': 'nostro_usd' if currency == 'USD' else 'zig_transfer',
            'sender_country': customer['country'],
            'receiver_country': random.choice(self.low_risk_countries + ['AE', 'MU', 'ZA']),
            'sender_name': customer['name'],
            'receiver_name': 'Offshore Holdings (Mauritius)',
            'timestamp': datetime.now().isoformat()
        }

    def _generate_high_risk_country_transaction(self, customer: Dict) -> Dict:
        """Generate transaction to high-risk country"""
        base_amount = random.uniform(5000, 20000)
        currency, amount = self._get_currency_and_amount(base_amount)

        return {
            'transaction_id': f'TXN{self.transaction_counter:08d}',
            'customer_id': customer['customer_id'],
            'amount': amount,
            'currency': currency,
            'transaction_type': 'wire_transfer',
            'sender_country': customer['country'],
            'receiver_country': random.choice(self.high_risk_countries),
            'sender_name': customer['name'],
            'receiver_name': 'Foreign Entity',
            'timestamp': datetime.now().isoformat()
        }

    def _generate_sanctioned_transaction(self, customer: Dict) -> Dict:
        """Generate transaction involving sanctioned entity"""
        base_amount = random.uniform(3000, 15000)
        currency, amount = self._get_currency_and_amount(base_amount)

        return {
            'transaction_id': f'TXN{self.transaction_counter:08d}',
            'customer_id': customer['customer_id'],
            'amount': amount,
            'currency': currency,
            'transaction_type': 'wire_transfer',
            'sender_country': customer['country'],
            'receiver_country': random.choice(self.high_risk_countries),
            'sender_name': customer['name'],
            'receiver_name': random.choice(self.sanctioned_names),
            'timestamp': datetime.now().isoformat()
        }

    def check_server_health(self) -> bool:
        """Check if the API server is running"""
        try:
            response = requests.get(f"{self.api_base}/health", timeout=5)
            return response.status_code == 200
        except:
            return False

    def authenticate(self) -> bool:
        """Login and store JWT token. Returns True on success."""
        try:
            response = requests.post(
                f"{self.api_base}/auth/login",
                json={"username": self.username, "password": self.password},
                timeout=10,
            )
            if response.status_code == 200:
                data = response.json()
                self._auth_token = data.get("access_token")
                role = data.get("role", "?")
                print(f"{Fore.GREEN}✅ Authenticated as '{self.username}' (role: {role}){Style.RESET_ALL}")
                return True
            else:
                print(f"{Fore.RED}❌ Authentication failed ({response.status_code}): {response.text}{Style.RESET_ALL}")
                return False
        except Exception as e:
            print(f"{Fore.RED}❌ Authentication error: {e}{Style.RESET_ALL}")
            return False

    def _auth_headers(self) -> dict:
        """Return Authorization header dict with current Bearer token."""
        if self._auth_token:
            return {"Authorization": f"Bearer {self._auth_token}"}
        return {}

    def screen_transaction(self, transaction: Dict) -> Dict:
        """Send transaction for screening (with automatic token refresh on 401)."""
        try:
            response = requests.post(
                f"{self.api_base}/api/v1/screen",
                json=transaction,
                headers=self._auth_headers(),
                timeout=30,
            )

            # Token expired — re-authenticate once and retry
            if response.status_code == 401:
                print(f"{Fore.YELLOW}  🔄 Token expired, re-authenticating...{Style.RESET_ALL}")
                if self.authenticate():
                    response = requests.post(
                        f"{self.api_base}/api/v1/screen",
                        json=transaction,
                        headers=self._auth_headers(),
                        timeout=30,
                    )

            if response.status_code == 200:
                return response.json()
            else:
                print(f"{Fore.RED}  ⚠ Screen API returned {response.status_code}: {response.text[:200]}{Style.RESET_ALL}")
                return None
        except Exception as e:
            print(f"{Fore.RED}Error screening transaction: {e}{Style.RESET_ALL}")
            return None

    def print_header(self):
        """Print demo header"""
        print("\n" + "="*80)
        print(f"{Fore.GREEN}{Style.BRIGHT}{'🇿🇼 AML FRAUD DETECTION SYSTEM — ZIMBABWE 🇿🇼':^80}{Style.RESET_ALL}")
        print(f"{Fore.YELLOW}{'Real-time Transaction Analysis & RBZ Compliance Screening':^80}{Style.RESET_ALL}")
        print("="*80)

    def print_transaction(self, transaction: Dict):
        """Print transaction details"""
        print(f"\n{Fore.YELLOW}{Style.BRIGHT}{'─'*80}{Style.RESET_ALL}")
        print(f"{Fore.WHITE}{Style.BRIGHT}💳 NEW TRANSACTION #{self.stats['total'] + 1}{Style.RESET_ALL}")
        print(f"{Fore.YELLOW}{'─'*80}{Style.RESET_ALL}")

        print(f"{Fore.WHITE}  ID:          {Fore.CYAN}{transaction['transaction_id']}{Style.RESET_ALL}")
        currency_symbol = 'ZWL ' if transaction['currency'] == 'ZWL' else 'US$'
        print(f"{Fore.WHITE}  Amount:      {Fore.GREEN}{currency_symbol}{transaction['amount']:,.2f} {transaction['currency']}{Style.RESET_ALL}")
        print(f"{Fore.WHITE}  Type:        {transaction['transaction_type']}{Style.RESET_ALL}")
        print(f"{Fore.WHITE}  Route:       {transaction['sender_country']} → {transaction['receiver_country']}{Style.RESET_ALL}")
        print(f"{Fore.WHITE}  Sender:      {transaction['sender_name']}{Style.RESET_ALL}")
        print(f"{Fore.WHITE}  Receiver:    {transaction['receiver_name']}{Style.RESET_ALL}")

    def print_result(self, result: Dict):
        """Print screening results with colors"""
        if result is None:
            print(f"{Fore.RED}  ❌ Failed to screen transaction{Style.RESET_ALL}")
            return

        # Overall decision
        print(f"\n{Fore.MAGENTA}{Style.BRIGHT}🔍 SCREENING RESULTS:{Style.RESET_ALL}")

        if result['is_blocked']:
            print(f"  {Back.RED}{Fore.WHITE}{Style.BRIGHT} 🚫 BLOCKED {Style.RESET_ALL} Transaction denied")
            status_color = Fore.RED
        elif result['is_flagged']:
            print(f"  {Back.YELLOW}{Fore.BLACK}{Style.BRIGHT} ⚠️  FLAGGED {Style.RESET_ALL} Requires review")
            status_color = Fore.YELLOW
        else:
            print(f"  {Back.GREEN}{Fore.WHITE}{Style.BRIGHT} ✅ APPROVED {Style.RESET_ALL} Transaction cleared")
            status_color = Fore.GREEN

        print(f"  {Fore.WHITE}Risk Level: {status_color}{Style.BRIGHT}{result['overall_risk_level']}{Style.RESET_ALL}")
        print(f"  {Fore.WHITE}Processing Time: {Fore.CYAN}{result.get('processing_time_ms', 0):.1f}ms{Style.RESET_ALL}")

        # Fraud detection results
        fraud = result['fraud_result']
        print(f"\n  {Fore.BLUE}🤖 AI Fraud Detection:{Style.RESET_ALL}")

        fraud_icon = "🚨" if fraud['is_fraud'] else "✓"
        fraud_color = Fore.RED if fraud['is_fraud'] else Fore.GREEN
        print(f"     {fraud_color}{fraud_icon} Fraud: {fraud['is_fraud']} (Confidence: {fraud['confidence']:.1%}){Style.RESET_ALL}")
        print(f"     {Fore.WHITE}Isolation Forest: {fraud['isolation_forest_score']:.3f}{Style.RESET_ALL}")
        print(f"     {Fore.WHITE}LightGBM: {fraud['lightgbm_probability']:.3f}{Style.RESET_ALL}")

        agreement_icon = "✓" if fraud['models_agree'] else "⚠"
        agreement_color = Fore.GREEN if fraud['models_agree'] else Fore.YELLOW
        print(f"     {agreement_color}{agreement_icon} Models Agreement: {fraud['models_agree']}{Style.RESET_ALL}")

        # Sanctions screening
        sanctions = result['sanctions_result']
        print(f"\n  {Fore.MAGENTA}🔍 Sanctions Screening (Compliance Check):{Style.RESET_ALL}")

        if sanctions['transaction_sanctioned']:
            print(f"     {Fore.RED}🚫 SANCTIONED ENTITY DETECTED!{Style.RESET_ALL}")
            print(f"     {Fore.WHITE}Confidence: {sanctions['overall_confidence']:.1f}%{Style.RESET_ALL}")
            if sanctions['sender_sanctioned']:
                print(f"     {Fore.RED}⚠ Sender is on sanctions list{Style.RESET_ALL}")
            if sanctions['receiver_sanctioned']:
                print(f"     {Fore.RED}⚠ Receiver is on sanctions list{Style.RESET_ALL}")
        else:
            print(f"     {Fore.GREEN}✓ No sanctions matches found{Style.RESET_ALL}")

        # Graph patterns
        graph_patterns = result.get('fraud_patterns', [])
        if not graph_patterns and 'graph_patterns' in result:
            graph_patterns = result['graph_patterns']
        if graph_patterns:
            print(f"\n  {Fore.MAGENTA}🕸️  Graph Patterns Detected:{Style.RESET_ALL}")
            for pattern in graph_patterns:
                pattern_type = pattern.get('pattern_type', 'Unknown')
                print(f"     • {Fore.YELLOW}{pattern_type}{Style.RESET_ALL}")

        # Actions
        if result.get('actions'):
            print(f"\n  {Fore.CYAN}🔔 Required Actions:{Style.RESET_ALL}")
            for action in result['actions'][:3]:  # Show first 3 actions
                print(f"     • {action}")

        # Update stats
        self.stats['total'] += 1
        if result['is_blocked']:
            self.stats['blocked'] += 1
        elif result['is_flagged']:
            self.stats['flagged'] += 1
        else:
            self.stats['approved'] += 1

        if fraud['is_fraud']:
            self.stats['fraud_detected'] += 1
        if sanctions['transaction_sanctioned']:
            self.stats['sanctions_detected'] += 1

    def print_stats(self):
        """Print current statistics"""
        print(f"\n{Fore.CYAN}{'─'*80}{Style.RESET_ALL}")
        print(f"{Fore.CYAN}{Style.BRIGHT}📊 SESSION STATISTICS:{Style.RESET_ALL}")
        print(f"{Fore.CYAN}{'─'*80}{Style.RESET_ALL}")

        total = self.stats['total']
        if total == 0:
            print("  No transactions processed yet")
            return

        print(f"  {Fore.WHITE}Total Processed:     {Fore.CYAN}{Style.BRIGHT}{total:,}{Style.RESET_ALL}")
        print(f"  {Fore.GREEN}✅ Approved:          {self.stats['approved']:,} ({self.stats['approved']/total*100:.1f}%){Style.RESET_ALL}")
        print(f"  {Fore.YELLOW}⚠️  Flagged:           {self.stats['flagged']:,} ({self.stats['flagged']/total*100:.1f}%){Style.RESET_ALL}")
        print(f"  {Fore.RED}🚫 Blocked:           {self.stats['blocked']:,} ({self.stats['blocked']/total*100:.1f}%){Style.RESET_ALL}")
        print(f"  {Fore.MAGENTA}🤖 Fraud Detected:    {self.stats['fraud_detected']:,} ({self.stats['fraud_detected']/total*100:.1f}%){Style.RESET_ALL}")
        print(f"  {Fore.RED}🚨 Sanctions Matches: {self.stats['sanctions_detected']:,} ({self.stats['sanctions_detected']/total*100:.1f}%){Style.RESET_ALL}")

    def run_continuous_demo(self, num_transactions=None, show_stats_every=10):
        """
        Run continuous demo with transaction generation

        Args:
            num_transactions: Number of transactions to generate (None = infinite)
            show_stats_every: Show statistics after this many transactions
        """
        self.print_header()

        # Check server health
        print(f"\n{Fore.YELLOW}⏳ Checking API server status...{Style.RESET_ALL}")
        if not self.check_server_health():
            print(f"{Fore.RED}❌ API server is not responding at {self.api_base}{Style.RESET_ALL}")
            print(f"{Fore.YELLOW}Please start the server first:{Style.RESET_ALL}")
            print(f"   python src/api/main.py")
            return

        print(f"{Fore.GREEN}✅ Connected to API server{Style.RESET_ALL}")

        # Authenticate before sending any screening requests
        print(f"{Fore.YELLOW}⏳ Authenticating with API...{Style.RESET_ALL}")
        if not self.authenticate():
            print(f"{Fore.RED}❌ Could not authenticate. Check username/password in .env{Style.RESET_ALL}")
            return

        print(f"\n{Fore.CYAN}Starting live transaction generation...{Style.RESET_ALL}")
        print(f"{Fore.WHITE}Press Ctrl+C to stop{Style.RESET_ALL}\n")

        time.sleep(2)

        count = 0
        try:
            while True:
                # Generate and screen transaction
                transaction = self._generate_transaction()
                self.print_transaction(transaction)

                print(f"{Fore.YELLOW}  ⏳ Analyzing...{Style.RESET_ALL}", end='', flush=True)
                result = self.screen_transaction(transaction)
                print(f"\r{' '*50}\r", end='')  # Clear the "Analyzing..." line

                self.print_result(result)

                count += 1

                # Show stats periodically
                if count % show_stats_every == 0:
                    self.print_stats()

                # Check if we've reached the limit
                if num_transactions and count >= num_transactions:
                    break

                # Wait before next transaction
                time.sleep(self.delay)

        except KeyboardInterrupt:
            print(f"\n\n{Fore.YELLOW}Demo stopped by user{Style.RESET_ALL}")

        # Final statistics
        self.print_stats()

        print(f"\n{Fore.CYAN}{'='*80}{Style.RESET_ALL}")
        print(f"{Fore.GREEN}{Style.BRIGHT}Demo Complete!{Style.RESET_ALL}")
        print(f"{Fore.CYAN}{'='*80}{Style.RESET_ALL}")
        print(f"\n{Fore.WHITE}🌐 View Dashboard: {Fore.CYAN}{self.api_base}/dashboard{Style.RESET_ALL}")
        print(f"{Fore.WHITE}📖 API Docs: {Fore.CYAN}{self.api_base}/docs{Style.RESET_ALL}\n")

    def run_scenario_demo(self):
        """Run specific fraud scenarios one by one"""
        self.print_header()

        # Check server health
        print(f"\n{Fore.YELLOW}⏳ Checking API server status...{Style.RESET_ALL}")
        if not self.check_server_health():
            print(f"{Fore.RED}❌ API server is not responding at {self.api_base}{Style.RESET_ALL}")
            print(f"{Fore.YELLOW}Please start the server first:{Style.RESET_ALL}")
            print(f"   python src/api/main.py")
            return

        print(f"{Fore.GREEN}✅ Connected to API server{Style.RESET_ALL}")

        # Authenticate before sending any screening requests
        print(f"{Fore.YELLOW}⏳ Authenticating with API...{Style.RESET_ALL}")
        if not self.authenticate():
            print(f"{Fore.RED}❌ Could not authenticate. Check username/password in .env{Style.RESET_ALL}")
            return

        scenarios = [
            ('normal', '✅ Legitimate Transaction'),
            ('structuring', '⚠️ Structuring Attempt (Just Below $10k)'),
            ('high_value', '🚨 Unusually High Value Transaction'),
            ('high_risk_country', '⚠️ Transaction to High-Risk Country'),
            ('sanctioned_entity', '🚫 Transaction with Sanctioned Entity'),
        ]

        for scenario_type, scenario_name in scenarios:
            print(f"\n{Fore.MAGENTA}{Style.BRIGHT}{'═'*80}{Style.RESET_ALL}")
            print(f"{Fore.MAGENTA}{Style.BRIGHT}{scenario_name:^80}{Style.RESET_ALL}")
            print(f"{Fore.MAGENTA}{Style.BRIGHT}{'═'*80}{Style.RESET_ALL}")

            transaction = self._generate_transaction(fraud_scenario=scenario_type)
            self.print_transaction(transaction)

            print(f"\n{Fore.YELLOW}  ⏳ Screening transaction...{Style.RESET_ALL}")
            result = self.screen_transaction(transaction)

            self.print_result(result)

            input(f"\n{Fore.CYAN}Press Enter to continue to next scenario...{Style.RESET_ALL}")

        # Final statistics
        self.print_stats()

        print(f"\n{Fore.CYAN}{'='*80}{Style.RESET_ALL}")
        print(f"{Fore.GREEN}{Style.BRIGHT}Scenario Demo Complete!{Style.RESET_ALL}")
        print(f"{Fore.CYAN}{'='*80}{Style.RESET_ALL}\n")



    # ─────────────────────────────────────────────────────────────────────────
    # MODE 4 — GRAPH NETWORK DEMO
    # ─────────────────────────────────────────────────────────────────────────

    def _inject_transactions(self, transactions, label):
        """Submit a batch of transactions. Returns success count."""
        ok = 0
        for txn in transactions:
            result = self.screen_transaction(txn)
            if result is not None:
                ok += 1
        print(f"  {Fore.GREEN}[OK] {ok}/{len(transactions)} submitted for {label}{Style.RESET_ALL}")
        return ok

    def _graph_txn(self, sender_id, sender_name, receiver_id, receiver_name,
                   amount, currency="ZWL", txn_type="ecocash_transfer",
                   sender_country="ZW", receiver_country="ZW"):
        """Build a transaction dict for graph injection."""
        self.transaction_counter += 1
        return {
            "transaction_id":   f"GDEMO{self.transaction_counter:08d}",
            "customer_id":      sender_id,
            "receiver_id":      receiver_id,
            "amount":           amount,
            "currency":         currency,
            "transaction_type": txn_type,
            "sender_country":   sender_country,
            "receiver_country": receiver_country,
            "sender_name":      sender_name,
            "receiver_name":    receiver_name,
            "timestamp":        datetime.now().isoformat(),
        }

    def _build_smurfing_network(self):
        """
        NETWORK A — Smurfing / Fan-In
        10 accounts each send ~ZWL 125,000 to aggregator CUST000042.
        """
        agg_id, agg_name = "CUST000042", "Mbare Cash Trading (Pvt)"
        smurfs = [
            ("CUST000020", "Tatenda Moyo"),
            ("CUST000021", "Rudo Chigumbura"),
            ("CUST000022", "Farai Mutasa"),
            ("CUST000023", "Tendai Ncube"),
            ("CUST000024", "Nyasha Mapfumo"),
            ("CUST000025", "Chenai Dziva"),
            ("CUST000026", "Kudakwashe Sibanda"),
            ("CUST000027", "Tsitsi Mhaka"),
            ("CUST000028", "Tinashe Chironga"),
            ("CUST000029", "Tambudzai Nkomo"),
        ]
        import random
        return [
            self._graph_txn(sid, sname, agg_id, agg_name,
                            round(random.uniform(120_000, 135_000), 2),
                            "ZWL", "ecocash_transfer")
            for sid, sname in smurfs
        ]

    def _build_layering_network(self):
        """
        NETWORK B — Layering Chain (4 hops)
        CUST000073 -> CUST000074 -> CUST000075 -> Offshore (MU)
        """
        chain = [
            ("CUST000073", "Zunde Holdings (Pvt) Ltd", "CUST000074", "Ngoda Trading",        "ZWL", "zipit_transfer", "ZW",  "ZW"),
            ("CUST000074", "Ngoda Trading",             "CUST000075", "Musasa Mining Co",      "ZWL", "zipit_transfer", "ZW",  "ZW"),
            ("CUST000075", "Musasa Mining Co",          "CUST000076", "Offshore Holdings (MU)","USD", "wire_transfer",  "ZW",  "MU"),
        ]
        txns = []
        amount_zwl = 280_000.0
        for i, (sid, sn, rid, rn, cur, ttype, sc, rc) in enumerate(chain):
            amt = round(amount_zwl / 28, 2) if cur == "USD" else round(amount_zwl, 2)
            txns.append(self._graph_txn(sid, sn, rid, rn, amt, cur, ttype, sc, rc))
            amount_zwl *= 0.98
        return txns

    def _build_round_trip_network(self):
        """
        NETWORK C — Round-Tripping / Cycle
        CUST000088 (Hwange Investments) <-> CUST000089 (UAE shell)
        """
        return [
            self._graph_txn("CUST000088", "Hwange Investments",
                            "CUST000089", "Global Venture Capital LLC",
                            18_500.00, "USD", "nostro_usd", "ZW", "AE"),
            self._graph_txn("CUST000089", "Global Venture Capital LLC",
                            "CUST000088", "Hwange Investments",
                            17_900.00, "USD", "wire_transfer", "AE", "ZW"),
            self._graph_txn("CUST000088", "Hwange Investments",
                            "CUST000089", "Global Venture Capital LLC",
                            9_200.00, "USD", "nostro_usd", "ZW", "AE"),
        ]

    def run_graph_demo(self):
        """MODE 4 — Graph Network Demo: inject 3 laundering networks."""
        self.print_header()

        sep = "=" * 80
        print(f"\n{Fore.MAGENTA}{Style.BRIGHT}{sep}{Style.RESET_ALL}")
        print(f"{Fore.MAGENTA}{Style.BRIGHT}{'  GRAPH NETWORK DEMO  —  AML PATTERN INJECTION':^80}{Style.RESET_ALL}")
        print(f"{Fore.MAGENTA}{Style.BRIGHT}{sep}{Style.RESET_ALL}")
        print(f"""
  This demo injects three pre-designed money laundering networks into the API
  so they appear in Neo4j and are visualisable on the Graph Network tab.

  Keep the dashboard open at: {Fore.CYAN}http://localhost:8000/dashboard{Style.RESET_ALL}
  Then click the {Fore.CYAN}[ GRAPH NETWORK ]{Style.RESET_ALL} tab.
""")

        print(f"{Fore.YELLOW}Checking server...{Style.RESET_ALL}")
        if not self.check_server_health():
            print(f"{Fore.RED}ERROR: Server offline at {self.api_base}{Style.RESET_ALL}")
            return
        print(f"{Fore.GREEN}[OK] Server online{Style.RESET_ALL}")

        print(f"{Fore.YELLOW}Authenticating...{Style.RESET_ALL}")
        if not self.authenticate():
            print(f"{Fore.RED}ERROR: Auth failed{Style.RESET_ALL}")
            return

        # ── NETWORK A — SMURFING ──────────────────────────────────────────────
        print(f"\n{Fore.YELLOW}{Style.BRIGHT}{sep}{Style.RESET_ALL}")
        print(f"{Fore.YELLOW}{Style.BRIGHT}  NETWORK A  —  SMURFING  (Fan-In Aggregation){Style.RESET_ALL}")
        print(f"{Fore.YELLOW}{sep}{Style.RESET_ALL}")
        print(f"""
  10 accounts each send ~ZWL 125,000 (~$4,500 USD) to aggregator CUST000042.
  Every transfer is below the $10,000 reporting threshold individually.
  Together: $45,000 consolidated — classic smurfing.

  {Fore.CYAN}Pattern:      Smurfing / Structuring{Style.RESET_ALL}
  {Fore.CYAN}Graph signal: High Degree-In + Rapid Fan-In flag{Style.RESET_ALL}
""")
        input(f"  {Fore.GREEN}Press Enter to inject smurfing network...{Style.RESET_ALL}")
        self._inject_transactions(self._build_smurfing_network(), "Smurfing Network A")
        print(f"""
  {Fore.GREEN}[DONE] Network A injected!{Style.RESET_ALL}

  {Fore.CYAN}IN THE BROWSER:{Style.RESET_ALL}
    1. Click [ GRAPH NETWORK ] tab
    2. Enter {Fore.MAGENTA}CUST000042{Style.RESET_ALL} -> Load Graph
    3. Look for:
       {Fore.YELLOW}  - Many blue nodes pointing INTO the cyan focus node{Style.RESET_ALL}
       {Fore.YELLOW}  - Degree In = 10+{Style.RESET_ALL}
       {Fore.RED}  - Rapid Fan-In WARNING{Style.RESET_ALL}

  NARRATE: "Ten people sending just-under-threshold amounts to one account.
  Individual transactions look clean. The graph exposes the aggregation."
""")
        input(f"  {Fore.GREEN}Press Enter for Network B (Layering Chain)...{Style.RESET_ALL}")

        # ── NETWORK B — LAYERING ──────────────────────────────────────────────
        print(f"\n{Fore.YELLOW}{Style.BRIGHT}{sep}{Style.RESET_ALL}")
        print(f"{Fore.YELLOW}{Style.BRIGHT}  NETWORK B  —  LAYERING CHAIN  (4 Hops){Style.RESET_ALL}")
        print(f"{Fore.YELLOW}{sep}{Style.RESET_ALL}")
        print(f"""
  ZWL 280,000 (~$10,000) passes through 3 Zimbabwean companies then exits
  to an offshore account in Mauritius as USD.

    CUST000073 -> CUST000074 -> CUST000075 -> Offshore (MU)
    Zunde Hold.   Ngoda Trade   Musasa Mine   Mauritius LLC

  {Fore.CYAN}Pattern:      Layering{Style.RESET_ALL}
  {Fore.CYAN}Graph signal: Chain Depth = 4, linear node chain{Style.RESET_ALL}
""")
        input(f"  {Fore.GREEN}Press Enter to inject layering network...{Style.RESET_ALL}")
        self._inject_transactions(self._build_layering_network(), "Layering Chain Network B")
        print(f"""
  {Fore.GREEN}[DONE] Network B injected!{Style.RESET_ALL}

  {Fore.CYAN}IN THE BROWSER:{Style.RESET_ALL}
    1. Enter {Fore.MAGENTA}CUST000073{Style.RESET_ALL} -> Load Graph
    2. Look for:
       {Fore.YELLOW}  - A LINEAR CHAIN of nodes across the canvas{Style.RESET_ALL}
       {Fore.YELLOW}  - Chain Depth = 3-4{Style.RESET_ALL}
       {Fore.YELLOW}  - Each middle node: Degree In = 1, Degree Out = 1{Style.RESET_ALL}

  NARRATE: "Four accounts in sequence, then money exits Zimbabwe as USD.
  Each account exists only to add distance. The graph shows it instantly."
""")
        input(f"  {Fore.GREEN}Press Enter for Network C (Round-Tripping)...{Style.RESET_ALL}")

        # ── NETWORK C — ROUND-TRIPPING ────────────────────────────────────────
        print(f"\n{Fore.YELLOW}{Style.BRIGHT}{sep}{Style.RESET_ALL}")
        print(f"{Fore.YELLOW}{Style.BRIGHT}  NETWORK C  —  ROUND-TRIPPING  (Cycle){Style.RESET_ALL}")
        print(f"{Fore.YELLOW}{sep}{Style.RESET_ALL}")
        print(f"""
  Hwange Investments (CUST000088) wires $18,500 to a UAE shell (CUST000089),
  which invoices it back as consulting revenue — now apparently clean income.

    CUST000088  --$18,500-->  CUST000089   (ZW to UAE)
    CUST000088  <--$17,900--  CUST000089   (UAE to ZW as revenue)

  {Fore.CYAN}Pattern:      Round-Tripping{Style.RESET_ALL}
  {Fore.CYAN}Graph signal: Cycle Detected WARNING + Graph Risk Score 0.80+{Style.RESET_ALL}
""")
        input(f"  {Fore.GREEN}Press Enter to inject round-tripping network...{Style.RESET_ALL}")
        self._inject_transactions(self._build_round_trip_network(), "Round-Tripping Network C")
        print(f"""
  {Fore.GREEN}[DONE] Network C injected!{Style.RESET_ALL}

  {Fore.CYAN}IN THE BROWSER:{Style.RESET_ALL}
    1. Enter {Fore.MAGENTA}CUST000088{Style.RESET_ALL} -> Load Graph
    2. Look for:
       {Fore.RED}  - A visible LOOP: nodes connected in BOTH directions{Style.RESET_ALL}
       {Fore.RED}  - Cycle Detected WARNING{Style.RESET_ALL}
       {Fore.RED}  - Graph Risk Score 0.80+{Style.RESET_ALL}
       {Fore.RED}  - Active Patterns: Round-Tripping CRITICAL{Style.RESET_ALL}

  NARRATE: "Money left Zimbabwe and came back. Classic round-tripping.
  Individual transactions looked like normal trade. The cycle detector
  flagged it automatically."
""")

        # ── WRAP-UP ───────────────────────────────────────────────────────────
        print(f"\n{Fore.CYAN}{sep}{Style.RESET_ALL}")
        print(f"{Fore.GREEN}{Style.BRIGHT}{'  GRAPH NETWORK DEMO COMPLETE  ':^80}{Style.RESET_ALL}")
        print(f"{Fore.CYAN}{sep}{Style.RESET_ALL}")
        print(f"""
  Quick Reference (reload any time in Graph Network tab):
    {Fore.MAGENTA}CUST000042{Style.RESET_ALL}  —  Smurfing aggregator       (10 inbound smurfs)
    {Fore.MAGENTA}CUST000073{Style.RESET_ALL}  —  Layering chain origin      (4-hop to Mauritius)
    {Fore.MAGENTA}CUST000088{Style.RESET_ALL}  —  Round-tripping account     (ZW<->UAE cycle)

  Cross-reference: Monitor tab -> filter BLOCKED/FLAGGED -> click any of
  these transactions to see ML scores alongside the Graph Risk Score.

  {Fore.WHITE}Dashboard:  {Fore.CYAN}http://localhost:8000/dashboard{Style.RESET_ALL}
""")

def _load_demo_credentials():
    """Read API credentials from .env file (falls back to defaults)."""
    import os
    from pathlib import Path

    env_path = Path(__file__).parent / ".env"
    username = "superadmin"
    password = "ChangeMe123!"

    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("SUPER_ADMIN_USERNAME="):
                username = line.split("=", 1)[1].strip()
            elif line.startswith("SUPER_ADMIN_PASSWORD="):
                password = line.split("=", 1)[1].strip()

    username = os.getenv("SUPER_ADMIN_USERNAME", username)
    password = os.getenv("SUPER_ADMIN_PASSWORD", password)
    return username, password


def main():
    """Main entry point"""
    print("""
================================================================================

          AML FRAUD DETECTION SYSTEM -- ZIMBABWE

         Real-time Transaction Generation & RBZ Compliance

================================================================================
    """)

    if not HAS_COLOR:
        print("Note: Install 'colorama' for colored output: pip install colorama\n")

    username, password = _load_demo_credentials()

    print("Select demo mode:")
    print("  1. Continuous Mode    - Generate transactions continuously")
    print("  2. Scenario Mode      - Step through specific fraud scenarios")
    print("  3. Quick Demo         - 20 transactions with mixed patterns")
    print("  4. Graph Network Demo - Inject 3 AML laundering networks for graph tab")
    print()

    try:
        choice = input("Enter choice (1-4) [default: 1]: ").strip() or "1"

        if choice == "1":
            num_txns = input("Number of transactions (Enter for infinite): ").strip()
            num_txns = int(num_txns) if num_txns else None
            delay = input("Delay between transactions in seconds [default: 2]: ").strip() or "2"
            delay = float(delay)
            demo = LiveTransactionDemo(delay=delay, username=username, password=password)
            demo.run_continuous_demo(num_transactions=num_txns)

        elif choice == "2":
            demo = LiveTransactionDemo(username=username, password=password)
            demo.run_scenario_demo()

        elif choice == "3":
            demo = LiveTransactionDemo(delay=1.5, username=username, password=password)
            demo.run_continuous_demo(num_transactions=20, show_stats_every=5)

        elif choice == "4":
            demo = LiveTransactionDemo(username=username, password=password)
            demo.run_graph_demo()

        else:
            print("Invalid choice")

    except KeyboardInterrupt:
        print("\n\nDemo cancelled by user")
    except Exception as e:
        print(f"\nError: {e}")


if __name__ == "__main__":
    main()
