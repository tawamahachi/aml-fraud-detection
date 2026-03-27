import pandas as pd
import random
from datetime import datetime
from typing import List, Dict

class SanctionsDataGenerator:
    """Generate synthetic sanctions list data for testing"""
    
    def __init__(self):
        # Common name components for realistic generation
        self.first_names = [
            'Ahmed', 'Ali', 'Mohammad', 'Hassan', 'Omar', 'Abdul', 'Yusuf',
            'Ivan', 'Vladimir', 'Dmitri', 'Sergei', 'Boris', 'Viktor',
            'Kim', 'Park', 'Lee', 'Chen', 'Wang', 'Zhang', 'Liu',
            'Carlos', 'Juan', 'Jose', 'Luis', 'Miguel', 'Antonio',
            # Zimbabwean Names
            'Tendai', 'Rutendo', 'Chipo', 'Tatenda', 'Nyasha', 'Farai', 'Tawanda',
            'Simbarashe', 'Rudo', 'Kumbirai', 'Munya', 'Tinashe', 'Garikai', 'Tafadzwa'
        ]
        
        self.last_names = [
            'Al-Rashid', 'Al-Mansour', 'Al-Said', 'Hussein', 'Khan', 'Rahman',
            'Petrov', 'Ivanov', 'Kozlov', 'Volkov', 'Sokolov', 'Popov',
            'Jong-un', 'Jong-il', 'Sung', 'Li', 'Wei', 'Ming',
            'Garcia', 'Rodriguez', 'Martinez', 'Hernandez', 'Lopez',
            # Zimbabwean Names
            'Moyo', 'Ncube', 'Ndlovu', 'Sibanda', 'Dube', 'Tshuma', 'Nyathi', 'Nkomo',
            'Phiri', 'Mutasa', 'Chigumba', 'Mapfumo', 'Chiwenga', 'Mnangagwa', 'Mugabe'
        ]
        
        self.entity_types = ['Individual', 'Entity', 'Vessel', 'Aircraft']
        
        self.sanction_lists = [
            'OPENSANCTIONS', 'OFAC_SDN', 'UN_SECURITY_COUNCIL', 'EU_CONSOLIDATED',
            'UK_HMT', 'CH_SECO', 'INTERPOL_RED', 'AU_DFAT', 'CA_OSFI',
            'ZW_SANCTIONS', 'SADC_WATCHLIST', 'AU_PEP', 'COMESA_WATCHLIST',
            # Local Zimbabwean Watchlists
            'RBZ_FIU_WATCHLIST', 'ZRP_WANTED_LIST', 'ZACC_INVESTIGATION'
        ]
        
        self.countries = ['IR', 'KP', 'SY', 'RU', 'BY', 'VE', 'CU', 'IQ', 'AF', 'ZW']
        
        self.programs = [
            'Counter Terrorism',
            'Counter Narcotics',
            'Non-Proliferation',
            'Human Rights Violations',
            'Cyber Activities',
            'Foreign Interference'
        ]
    
    def generate_individual(self) -> Dict:
        """Generate a sanctioned individual"""
        first_name = random.choice(self.first_names)
        last_name = random.choice(self.last_names)
        
        # Generate aliases (variations of the name)
        aliases = []
        if random.random() > 0.5:
            aliases.append(f"{first_name[0]}. {last_name}")
        if random.random() > 0.7:
            # Add alternate spelling
            aliases.append(f"{first_name.replace('a', 'e')} {last_name}")
        
        return {
            'entity_id': f'IND{random.randint(10000, 99999)}',
            'entity_type': 'Individual',
            'name': f"{first_name} {last_name}",
            'aliases': '; '.join(aliases) if aliases else None,
            'date_of_birth': f"{random.randint(1950, 1990)}-{random.randint(1,12):02d}-{random.randint(1,28):02d}",
            'nationality': random.choice(self.countries),
            'passport_number': f"{random.choice(self.countries)}{random.randint(100000, 999999)}",
            'national_id': f"{random.randint(10000000, 99999999)}",
            'address': f"{random.randint(1, 999)} Main St, {random.choice(['Tehran', 'Pyongyang', 'Damascus', 'Moscow', 'Caracas', 'Harare', 'Bulawayo', 'Mutare', 'Gweru'])}",
            'list_name': random.choice(self.sanction_lists),
            'program': random.choice(self.programs),
            'remarks': 'Sanctioned for ' + random.choice(self.programs).lower(),
            'date_listed': f"20{random.randint(15, 24)}-{random.randint(1,12):02d}-{random.randint(1,28):02d}"
        }
    
    def generate_entity(self) -> Dict:
        """Generate a sanctioned entity/company"""
        entity_prefixes = ['National', 'State', 'Central', 'Federal', 'Military', 'Defense']
        entity_types = ['Bank', 'Oil Company', 'Trading Corp', 'Industries', 'Holdings', 'Enterprises']
        
        name = f"{random.choice(entity_prefixes)} {random.choice(entity_types)} of {random.choice(['Iran', 'North Korea', 'Syria', 'Russia', 'Zimbabwe'])}"
        
        return {
            'entity_id': f'ENT{random.randint(10000, 99999)}',
            'entity_type': 'Entity',
            'name': name,
            'aliases': None,
            'date_of_birth': None,
            'nationality': random.choice(self.countries),
            'passport_number': None,
            'national_id': f"REG{random.randint(1000000, 9999999)}",
            'address': f"{random.randint(1, 999)} Government Plaza, Capital City",
            'list_name': random.choice(self.sanction_lists),
            'program': random.choice(self.programs),
            'remarks': 'Sanctioned entity - ' + random.choice(['Weapons proliferation', 'Money laundering', 'Terrorism financing']),
            'date_listed': f"20{random.randint(15, 24)}-{random.randint(1,12):02d}-{random.randint(1,28):02d}"
        }
    
    def generate_sanctions_list(self, n_individuals: int = 100, n_entities: int = 50) -> pd.DataFrame:
        """Generate complete sanctions list"""
        print(f"🔄 Generating sanctions list data...")
        print(f"   - Individuals: {n_individuals}")
        print(f"   - Entities: {n_entities}")
        
        records = []
        
        # Generate individuals
        for _ in range(n_individuals):
            records.append(self.generate_individual())
        
        # Generate entities
        for _ in range(n_entities):
            records.append(self.generate_entity())
        
        df = pd.DataFrame(records)
        
        print(f"\n✅ Generated {len(df)} sanctions records")
        print(f"   - By List:")
        for list_name, count in df['list_name'].value_counts().items():
            print(f"     • {list_name}: {count}")
        
        return df
    
    def save_sanctions_list(self, df: pd.DataFrame, output_path: str = '../../data/sanctions_lists/master_sanctions_list.csv'):
        """Save sanctions list to CSV"""
        import os
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        
        df.to_csv(output_path, index=False)
        print(f"\n💾 Sanctions list saved to: {output_path}")


if __name__ == "__main__":
    print("\n" + "="*70)
    print("SANCTIONS LIST DATA GENERATOR")
    print("="*70)
    
    generator = SanctionsDataGenerator()
    sanctions_df = generator.generate_sanctions_list(n_individuals=100, n_entities=50)
    
    print("\n📊 Sample records:")
    print(sanctions_df.head(10)[['entity_id', 'entity_type', 'name', 'nationality', 'list_name']])
    
    generator.save_sanctions_list(sanctions_df)
    
    print("\n✅ Done!")