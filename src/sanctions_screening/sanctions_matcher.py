import pandas as pd
import numpy as np
from fuzzywuzzy import fuzz, process
from typing import Dict, List, Tuple, Optional
import re
from datetime import datetime
import warnings
warnings.filterwarnings('ignore')

# Import API client for fetching live sanctions lists
try:
    from sanctions_screening.sanctions_api_client import SanctionsAPIClient
except ImportError:
    from sanctions_api_client import SanctionsAPIClient

class SanctionsMatcher:
    """
    Sanctions screening engine with fuzzy matching capabilities.
    Checks entities (individuals/companies) against sanctions lists.
    """
    
    def __init__(self,
                 exact_match_threshold: int = 100,
                 fuzzy_match_threshold: int = 85,
                 phonetic_match_threshold: int = 80,
                 use_api: bool = True,
                 cache_dir: str = 'data/sanctions_lists',
                 cache_hours: int = 24):
        """
        Initialize sanctions matcher

        Args:
            exact_match_threshold: Score for exact matches (100)
            fuzzy_match_threshold: Minimum score for fuzzy matches (85)
            phonetic_match_threshold: Minimum score for phonetic matches (80)
            use_api: Use API to fetch live sanctions lists (default: True)
            cache_dir: Directory to cache downloaded lists
            cache_hours: Hours before cache expires
        """
        self.exact_match_threshold = exact_match_threshold
        self.fuzzy_match_threshold = fuzzy_match_threshold
        self.phonetic_match_threshold = phonetic_match_threshold
        self.use_api = use_api

        self.sanctions_list = None
        self.sanctions_dict = {}  # For quick lookups
        self.load_date = None

        # Initialize API client if using API mode
        if use_api:
            self.api_client = SanctionsAPIClient(
                cache_dir=cache_dir,
                cache_hours=cache_hours
            )
        else:
            self.api_client = None

        print("✅ Sanctions Matcher initialized")
        print(f"   - Mode: {'API-based (live updates)' if use_api else 'File-based (static)'}")
        print(f"   - Exact match threshold: {exact_match_threshold}")
        print(f"   - Fuzzy match threshold: {fuzzy_match_threshold}")
        print(f"   - Phonetic match threshold: {phonetic_match_threshold}")
    
    def load_sanctions_list(self, filepath: str = None, force_refresh: bool = False):
        """
        Load sanctions list from CSV or API

        Args:
            filepath: Path to sanctions list CSV file (optional if using API)
            force_refresh: Force API refresh even if cache is valid (API mode only)
        """
        if self.use_api:
            # Fetch from API
            print(f"\n🌐 Loading sanctions lists from API sources...")
            self.sanctions_list = self.api_client.fetch_all_lists(force_refresh=force_refresh)
        else:
            # Load from file
            if filepath is None:
                raise ValueError("filepath is required when use_api=False")

            print(f"\n📂 Loading sanctions list from: {filepath}")
            self.sanctions_list = pd.read_csv(filepath)

        self.load_date = datetime.now()

        # Create normalized names for faster matching
        self.sanctions_list['normalized_name'] = self.sanctions_list['name'].apply(self._normalize_name)

        # Create lookup dictionary
        for idx, row in self.sanctions_list.iterrows():
            self.sanctions_dict[row['entity_id']] = row.to_dict()

        print(f"\n✅ Loaded {len(self.sanctions_list)} sanctions records")
        print(f"   - Individuals: {(self.sanctions_list['entity_type'] == 'Individual').sum()}")
        print(f"   - Entities: {(self.sanctions_list['entity_type'] == 'Entity').sum()}")
        print(f"   - Lists: {self.sanctions_list['list_name'].nunique()}")
        print(f"   - Load date: {self.load_date.strftime('%Y-%m-%d %H:%M:%S')}")
    
    def _normalize_name(self, name: str) -> str:
        """
        Normalize name for matching
        
        Args:
            name: Original name
            
        Returns:
            Normalized name
        """
        if pd.isna(name):
            return ""
        
        # Convert to lowercase
        normalized = name.lower()
        
        # Remove special characters but keep spaces
        normalized = re.sub(r'[^a-z0-9\s]', '', normalized)
        
        # Remove extra whitespace
        normalized = ' '.join(normalized.split())
        
        return normalized
    
    def check_entity(self, 
                    name: str, 
                    entity_type: str = None,
                    date_of_birth: str = None,
                    nationality: str = None,
                    national_id: str = None) -> Dict:
        """
        Check if an entity matches sanctions list
        
        Args:
            name: Entity name to check
            entity_type: Type of entity ('Individual' or 'Entity')
            date_of_birth: Date of birth (for individuals)
            nationality: Country code
            national_id: National ID or registration number
            
        Returns:
            Dictionary with match results
        """
        if self.sanctions_list is None:
            raise ValueError("Sanctions list not loaded. Call load_sanctions_list() first.")
        
        # Normalize input name
        normalized_input = self._normalize_name(name)
        
        # 1. EXACT MATCH (fastest)
        exact_matches = self.sanctions_list[
            self.sanctions_list['normalized_name'] == normalized_input
        ]
        
        if len(exact_matches) > 0:
            best_match = exact_matches.iloc[0]
            return self._create_match_result(
                is_match=True,
                match_type='EXACT',
                confidence=100,
                matched_entity=best_match,
                input_name=name
            )
        
        # 2. FUZZY MATCHING (slower but more flexible)
        fuzzy_matches = []
        
        for idx, row in self.sanctions_list.iterrows():
            # Calculate fuzzy match score
            score = fuzz.ratio(normalized_input, row['normalized_name'])
            
            if score >= self.fuzzy_match_threshold:
                # Additional checks for higher confidence
                additional_score = 0
                
                # Check nationality match
                if nationality and not pd.isna(row['nationality']):
                    if nationality == row['nationality']:
                        additional_score += 10
                
                # Check date of birth match (for individuals)
                if date_of_birth and not pd.isna(row['date_of_birth']):
                    if date_of_birth == row['date_of_birth']:
                        additional_score += 15
                
                # Check national ID match
                if national_id and not pd.isna(row['national_id']):
                    if national_id == str(row['national_id']):
                        additional_score += 20
                
                # Calculate final confidence
                confidence = min(100, score + additional_score)
                
                fuzzy_matches.append({
                    'entity': row,
                    'score': score,
                    'confidence': confidence
                })
        
        # Return best fuzzy match if found
        if fuzzy_matches:
            best_match = max(fuzzy_matches, key=lambda x: x['confidence'])
            
            if best_match['confidence'] >= self.fuzzy_match_threshold:
                return self._create_match_result(
                    is_match=True,
                    match_type='FUZZY',
                    confidence=best_match['confidence'],
                    matched_entity=best_match['entity'],
                    input_name=name,
                    fuzzy_score=best_match['score']
                )
        
        # 3. ALIAS MATCHING
        for idx, row in self.sanctions_list.iterrows():
            if pd.notna(row['aliases']):
                aliases = [alias.strip() for alias in str(row['aliases']).split(';')]
                
                for alias in aliases:
                    normalized_alias = self._normalize_name(alias)
                    
                    # Check exact alias match
                    if normalized_input == normalized_alias:
                        return self._create_match_result(
                            is_match=True,
                            match_type='ALIAS',
                            confidence=95,
                            matched_entity=row,
                            input_name=name,
                            matched_alias=alias
                        )
                    
                    # Check fuzzy alias match
                    score = fuzz.ratio(normalized_input, normalized_alias)
                    if score >= self.fuzzy_match_threshold:
                        return self._create_match_result(
                            is_match=True,
                            match_type='ALIAS_FUZZY',
                            confidence=score,
                            matched_entity=row,
                            input_name=name,
                            matched_alias=alias,
                            fuzzy_score=score
                        )
        
        # NO MATCH FOUND
        return self._create_match_result(
            is_match=False,
            match_type='NO_MATCH',
            confidence=0,
            matched_entity=None,
            input_name=name
        )
    
    def _create_match_result(self, 
                            is_match: bool, 
                            match_type: str,
                            confidence: float,
                            matched_entity: Optional[pd.Series],
                            input_name: str,
                            fuzzy_score: float = None,
                            matched_alias: str = None) -> Dict:
        """Create standardized match result"""
        
        result = {
            'is_match': is_match,
            'match_type': match_type,
            'confidence': confidence,
            'input_name': input_name,
            'check_date': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }
        
        if is_match and matched_entity is not None:
            result.update({
                'matched_entity_id': matched_entity['entity_id'],
                'matched_name': matched_entity['name'],
                'matched_entity_type': matched_entity['entity_type'],
                'nationality': matched_entity['nationality'],
                'list_name': matched_entity['list_name'],
                'program': matched_entity['program'],
                'date_listed': matched_entity['date_listed'],
                'remarks': matched_entity['remarks']
            })
            
            if fuzzy_score:
                result['fuzzy_score'] = fuzzy_score
            
            if matched_alias:
                result['matched_alias'] = matched_alias
        
        return result
    
    def check_transaction(self, 
                         sender_name: str, 
                         receiver_name: str,
                         sender_country: str = None,
                         receiver_country: str = None) -> Dict:
        """
        Check both sender and receiver in a transaction
        
        Args:
            sender_name: Sender's name
            receiver_name: Receiver's name
            sender_country: Sender's country
            receiver_country: Receiver's country
            
        Returns:
            Dictionary with results for both parties
        """
        sender_result = self.check_entity(
            name=sender_name,
            nationality=sender_country
        )
        
        receiver_result = self.check_entity(
            name=receiver_name,
            nationality=receiver_country
        )
        
        # Determine overall risk
        is_sanctioned = sender_result['is_match'] or receiver_result['is_match']
        
        max_confidence = max(
            sender_result['confidence'],
            receiver_result['confidence']
        )
        
        return {
            'transaction_sanctioned': is_sanctioned,
            'overall_confidence': max_confidence,
            'sender_check': sender_result,
            'receiver_check': receiver_result,
            'risk_level': self._calculate_risk_level(max_confidence, is_sanctioned)
        }
    
    def _calculate_risk_level(self, confidence: float, is_sanctioned: bool) -> str:
        """Calculate risk level based on match confidence"""
        if not is_sanctioned:
            return 'CLEAR'
        
        if confidence >= 95:
            return 'CRITICAL'
        elif confidence >= 85:
            return 'HIGH'
        else:
            return 'MEDIUM'
    
    def batch_check(self, entities_df: pd.DataFrame, name_column: str = 'name') -> pd.DataFrame:
        """
        Check multiple entities at once
        
        Args:
            entities_df: DataFrame with entities to check
            name_column: Column name containing entity names
            
        Returns:
            DataFrame with match results
        """
        print(f"\n🔍 Batch checking {len(entities_df)} entities...")
        
        results = []
        
        for idx, row in entities_df.iterrows():
            name = row[name_column]
            
            result = self.check_entity(
                name=name,
                nationality=row.get('country', None),
                date_of_birth=row.get('date_of_birth', None),
                national_id=row.get('national_id', None)
            )
            
            result['original_index'] = idx
            results.append(result)
        
        results_df = pd.DataFrame(results)
        
        n_matches = results_df['is_match'].sum()
        print(f"✅ Batch check complete!")
        print(f"   - Matches found: {n_matches} ({n_matches/len(entities_df)*100:.1f}%)")
        
        return results_df


if __name__ == "__main__":
    print("\n" + "="*70)
    print("SANCTIONS MATCHER - TEST")
    print("="*70)
    
    # Initialize matcher
    matcher = SanctionsMatcher(
        exact_match_threshold=100,
        fuzzy_match_threshold=85,
        phonetic_match_threshold=80
    )
    
    # Load sanctions list
    matcher.load_sanctions_list('../../data/sanctions_lists/master_sanctions_list.csv')
    
    # Test 1: Exact match
    print("\n" + "="*70)
    print("TEST 1: Check Known Sanctioned Entity")
    print("="*70)
    
    # Get a sample entity from the list
    sample_entity = matcher.sanctions_list.iloc[0]
    print(f"\nChecking: {sample_entity['name']}")
    
    result = matcher.check_entity(sample_entity['name'])
    
    print(f"\n📋 Result:")
    print(f"   - Match: {'YES ⚠️' if result['is_match'] else 'NO ✅'}")
    print(f"   - Match Type: {result['match_type']}")
    print(f"   - Confidence: {result['confidence']}%")
    if result['is_match']:
        print(f"   - List: {result['list_name']}")
        print(f"   - Program: {result['program']}")
    
    # Test 2: Fuzzy match with typo
    print("\n" + "="*70)
    print("TEST 2: Fuzzy Match (with typo)")
    print("="*70)
    
    # Introduce a typo
    typo_name = sample_entity['name'].replace('a', 'e', 1)
    print(f"\nChecking: {typo_name} (typo of {sample_entity['name']})")
    
    result = matcher.check_entity(typo_name)
    
    print(f"\n📋 Result:")
    print(f"   - Match: {'YES ⚠️' if result['is_match'] else 'NO ✅'}")
    print(f"   - Match Type: {result['match_type']}")
    print(f"   - Confidence: {result['confidence']}%")
    
    # Test 3: Clean entity
    print("\n" + "="*70)
    print("TEST 3: Clean Entity (should not match)")
    print("="*70)
    
    clean_name = "John Smith"
    print(f"\nChecking: {clean_name}")
    
    result = matcher.check_entity(clean_name)
    
    print(f"\n📋 Result:")
    print(f"   - Match: {'YES ⚠️' if result['is_match'] else 'NO ✅'}")
    print(f"   - Match Type: {result['match_type']}")
    
    print("\n✅ Testing complete!")