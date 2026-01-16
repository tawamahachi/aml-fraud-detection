"""
Sanctions API Client
Downloads and processes sanctions lists from official sources:
- OFAC (Office of Foreign Assets Control - US)
- UN (United Nations Security Council)
- EU (European Union)
- UK HM Treasury
"""

import requests
import pandas as pd
import xml.etree.ElementTree as ET
from typing import Dict, List, Optional
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import warnings
warnings.filterwarnings('ignore')


class SanctionsAPIClient:
    """Client for fetching sanctions lists from multiple official sources"""

    # API endpoints for sanctions lists
    SOURCES = {
        'OFAC_SDN': {
            'name': 'OFAC Specially Designated Nationals (SDN)',
            'url': 'https://www.treasury.gov/ofac/downloads/sdn.xml',
            'format': 'xml',
            'country': 'US'
        },
        'OFAC_CONSOLIDATED': {
            'name': 'OFAC Consolidated Sanctions List',
            'url': 'https://www.treasury.gov/ofac/downloads/consolidated/consolidated.xml',
            'format': 'xml',
            'country': 'US'
        },
        'UN_CONSOLIDATED': {
            'name': 'UN Security Council Consolidated List',
            'url': 'https://scsanctions.un.org/resources/xml/en/consolidated.xml',
            'format': 'xml',
            'country': 'UN'
        },
        'EU_SANCTIONS': {
            'name': 'EU Financial Sanctions Files',
            'url': 'https://webgate.ec.europa.eu/fsd/fsf/public/files/xmlFullSanctionsList/content?token=dG9rZW4tMjAxNw',
            'format': 'xml',
            'country': 'EU'
        }
    }

    def __init__(self, cache_dir: str = 'data/sanctions_lists', cache_hours: int = 24):
        """
        Initialize API client

        Args:
            cache_dir: Directory to cache downloaded lists
            cache_hours: Hours before cache expires (default: 24)
        """
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.cache_hours = cache_hours

        print(f"✅ Sanctions API Client initialized")
        print(f"   - Cache directory: {self.cache_dir}")
        print(f"   - Cache duration: {cache_hours} hours")
        print(f"   - Available sources: {len(self.SOURCES)}")

    def fetch_all_lists(self, force_refresh: bool = False) -> pd.DataFrame:
        """
        Fetch all sanctions lists and combine into single DataFrame

        Args:
            force_refresh: Force download even if cache is valid

        Returns:
            Combined DataFrame with all sanctions
        """
        print("\n" + "="*70)
        print("📥 FETCHING SANCTIONS LISTS FROM OFFICIAL SOURCES")
        print("="*70)

        all_sanctions = []

        for source_key, source_info in self.SOURCES.items():
            try:
                print(f"\n🔍 Fetching: {source_info['name']}")

                sanctions_df = self._fetch_source(source_key, force_refresh)

                if sanctions_df is not None and len(sanctions_df) > 0:
                    all_sanctions.append(sanctions_df)
                    print(f"   ✅ Loaded {len(sanctions_df)} entries from {source_key}")
                else:
                    print(f"   ⚠️  No data retrieved from {source_key}")

            except Exception as e:
                print(f"   ❌ Error fetching {source_key}: {str(e)}")
                continue

        if not all_sanctions:
            raise Exception("Failed to fetch any sanctions lists")

        # Combine all lists
        print(f"\n🔄 Combining {len(all_sanctions)} sanctions lists...")
        combined_df = pd.concat(all_sanctions, ignore_index=True)

        # Deduplicate
        original_count = len(combined_df)
        combined_df = self._deduplicate_entries(combined_df)

        print(f"\n✅ SANCTIONS LISTS LOADED SUCCESSFULLY")
        print(f"   - Total entries: {len(combined_df)}")
        print(f"   - Duplicates removed: {original_count - len(combined_df)}")
        print(f"   - Individuals: {(combined_df['entity_type'] == 'Individual').sum()}")
        print(f"   - Entities: {(combined_df['entity_type'] == 'Entity').sum()}")
        print(f"   - Sources: {combined_df['list_name'].nunique()}")

        # Save combined list
        output_path = self.cache_dir / 'master_sanctions_list.csv'
        combined_df.to_csv(output_path, index=False)
        print(f"   - Saved to: {output_path}")

        return combined_df

    def _fetch_source(self, source_key: str, force_refresh: bool = False) -> Optional[pd.DataFrame]:
        """Fetch from a specific source"""
        source_info = self.SOURCES[source_key]

        # Check cache first
        cache_file = self.cache_dir / f"{source_key}_raw.xml"

        if not force_refresh and cache_file.exists():
            # Check if cache is still valid
            cache_age = datetime.now() - datetime.fromtimestamp(cache_file.stat().st_mtime)

            if cache_age < timedelta(hours=self.cache_hours):
                print(f"   📦 Using cached data (age: {cache_age.seconds // 3600}h)")
                with open(cache_file, 'r', encoding='utf-8') as f:
                    xml_content = f.read()
                return self._parse_source(source_key, xml_content)

        # Download fresh data
        try:
            print(f"   🌐 Downloading from {source_info['url']}")
            response = requests.get(source_info['url'], timeout=30)
            response.raise_for_status()

            # Save to cache
            with open(cache_file, 'w', encoding='utf-8') as f:
                f.write(response.text)

            print(f"   💾 Cached to {cache_file}")

            return self._parse_source(source_key, response.text)

        except requests.exceptions.RequestException as e:
            print(f"   ❌ Download failed: {str(e)}")

            # Try to use expired cache as fallback
            if cache_file.exists():
                print(f"   ⚠️  Using expired cache as fallback")
                with open(cache_file, 'r', encoding='utf-8') as f:
                    xml_content = f.read()
                return self._parse_source(source_key, xml_content)

            return None

    def _parse_source(self, source_key: str, xml_content: str) -> pd.DataFrame:
        """Parse XML content based on source type"""

        if source_key == 'OFAC_SDN':
            return self._parse_ofac_sdn(xml_content)
        elif source_key == 'OFAC_CONSOLIDATED':
            return self._parse_ofac_consolidated(xml_content)
        elif source_key == 'UN_CONSOLIDATED':
            return self._parse_un_consolidated(xml_content)
        elif source_key == 'EU_SANCTIONS':
            return self._parse_eu_sanctions(xml_content)
        else:
            raise ValueError(f"Unknown source: {source_key}")

    def _parse_ofac_sdn(self, xml_content: str) -> pd.DataFrame:
        """Parse OFAC SDN XML format"""
        try:
            root = ET.fromstring(xml_content)
            entries = []

            # Find all SDN entries
            for sdn_entry in root.findall('.//sdnEntry'):
                entry = {}

                # Extract UID
                uid = sdn_entry.find('uid')
                entry['entity_id'] = f"OFAC_SDN_{uid.text if uid is not None else 'UNKNOWN'}"

                # Extract name (concatenate first, last names)
                first_name = sdn_entry.find('firstName')
                last_name = sdn_entry.find('lastName')

                if first_name is not None and last_name is not None:
                    entry['name'] = f"{first_name.text} {last_name.text}".strip()
                    entry['entity_type'] = 'Individual'
                else:
                    # Try to get full name or entity name
                    full_name = sdn_entry.find('fullName')
                    if full_name is not None:
                        entry['name'] = full_name.text
                        entry['entity_type'] = 'Entity'
                    else:
                        continue  # Skip if no name found

                # Extract SDN type
                sdn_type = sdn_entry.find('sdnType')
                if sdn_type is not None:
                    entry['entity_type'] = 'Individual' if 'individual' in sdn_type.text.lower() else 'Entity'

                # Extract programs
                programs = sdn_entry.find('programList')
                if programs is not None:
                    program_list = [p.text for p in programs.findall('program')]
                    entry['program'] = '; '.join(program_list) if program_list else 'N/A'
                else:
                    entry['program'] = 'N/A'

                # Extract aliases
                aka_list = sdn_entry.find('akaList')
                if aka_list is not None:
                    aliases = []
                    for aka in aka_list.findall('aka'):
                        aka_name = aka.find('fullName')
                        if aka_name is not None:
                            aliases.append(aka_name.text)
                    entry['aliases'] = '; '.join(aliases) if aliases else ''
                else:
                    entry['aliases'] = ''

                # Extract nationality/citizenship
                citizenship = sdn_entry.find('citizenshipList')
                if citizenship is not None:
                    countries = []
                    for country in citizenship.findall('citizenship'):
                        country_elem = country.find('country')
                        if country_elem is not None:
                            countries.append(country_elem.text)
                    entry['nationality'] = countries[0] if countries else ''
                else:
                    entry['nationality'] = ''

                # Extract date of birth
                dob_list = sdn_entry.find('dateOfBirthList')
                if dob_list is not None:
                    dob_item = dob_list.find('dateOfBirthItem')
                    if dob_item is not None:
                        dob = dob_item.find('dateOfBirth')
                        if dob is not None:
                            entry['date_of_birth'] = dob.text
                        else:
                            entry['date_of_birth'] = ''
                    else:
                        entry['date_of_birth'] = ''
                else:
                    entry['date_of_birth'] = ''

                # Metadata
                entry['list_name'] = 'OFAC_SDN'
                entry['date_listed'] = datetime.now().strftime('%Y-%m-%d')
                entry['national_id'] = ''
                entry['remarks'] = f"OFAC SDN - {entry['program']}"

                entries.append(entry)

            return pd.DataFrame(entries)

        except Exception as e:
            print(f"   ❌ Error parsing OFAC SDN: {str(e)}")
            return pd.DataFrame()

    def _parse_ofac_consolidated(self, xml_content: str) -> pd.DataFrame:
        """Parse OFAC Consolidated XML format"""
        # Similar structure to SDN, can reuse the same parser
        return self._parse_ofac_sdn(xml_content)

    def _parse_un_consolidated(self, xml_content: str) -> pd.DataFrame:
        """Parse UN Consolidated List XML format"""
        try:
            root = ET.fromstring(xml_content)
            entries = []

            # UN uses namespace
            ns = {'ns': 'https://scsanctions.un.org/resources/xml/en/consolidated.xml'}

            # Find all individuals
            for individual in root.findall('.//INDIVIDUAL'):
                entry = {}

                # Extract reference number
                dataid = individual.find('DATAID')
                entry['entity_id'] = f"UN_{dataid.text if dataid is not None else 'UNKNOWN'}"

                # Extract name
                first_name = individual.find('FIRST_NAME')
                second_name = individual.find('SECOND_NAME')
                third_name = individual.find('THIRD_NAME')

                name_parts = []
                if first_name is not None and first_name.text:
                    name_parts.append(first_name.text)
                if second_name is not None and second_name.text:
                    name_parts.append(second_name.text)
                if third_name is not None and third_name.text:
                    name_parts.append(third_name.text)

                entry['name'] = ' '.join(name_parts) if name_parts else 'UNKNOWN'
                entry['entity_type'] = 'Individual'

                # Extract designation
                designation = individual.find('DESIGNATION')
                entry['program'] = designation.text if designation is not None and designation.text else 'UN Sanctions'

                # Extract nationality
                nationality = individual.find('NATIONALITY')
                entry['nationality'] = nationality.text if nationality is not None and nationality.text else ''

                # Extract date of birth
                dob = individual.find('INDIVIDUAL_DATE_OF_BIRTH')
                entry['date_of_birth'] = dob.text if dob is not None and dob.text else ''

                # Metadata
                entry['list_name'] = 'UN_CONSOLIDATED'
                entry['date_listed'] = datetime.now().strftime('%Y-%m-%d')
                entry['aliases'] = ''
                entry['national_id'] = ''
                entry['remarks'] = 'UN Security Council Consolidated List'

                entries.append(entry)

            # Find all entities
            for entity in root.findall('.//ENTITY'):
                entry = {}

                # Extract reference number
                dataid = entity.find('DATAID')
                entry['entity_id'] = f"UN_ENT_{dataid.text if dataid is not None else 'UNKNOWN'}"

                # Extract name
                name_elem = entity.find('FIRST_NAME')
                entry['name'] = name_elem.text if name_elem is not None and name_elem.text else 'UNKNOWN'
                entry['entity_type'] = 'Entity'

                # Extract designation
                designation = entity.find('DESIGNATION')
                entry['program'] = designation.text if designation is not None and designation.text else 'UN Sanctions'

                # Metadata
                entry['list_name'] = 'UN_CONSOLIDATED'
                entry['date_listed'] = datetime.now().strftime('%Y-%m-%d')
                entry['nationality'] = ''
                entry['date_of_birth'] = ''
                entry['aliases'] = ''
                entry['national_id'] = ''
                entry['remarks'] = 'UN Security Council Consolidated List'

                entries.append(entry)

            return pd.DataFrame(entries)

        except Exception as e:
            print(f"   ❌ Error parsing UN Consolidated: {str(e)}")
            return pd.DataFrame()

    def _parse_eu_sanctions(self, xml_content: str) -> pd.DataFrame:
        """Parse EU Sanctions XML format"""
        try:
            root = ET.fromstring(xml_content)
            entries = []

            # Find all sanctioned entities
            for entity in root.findall('.//sanctionEntity'):
                entry = {}

                # Extract ID
                entity_id = entity.get('euReferenceNumber')
                entry['entity_id'] = f"EU_{entity_id if entity_id else 'UNKNOWN'}"

                # Extract name
                name_alias = entity.find('.//nameAlias')
                if name_alias is not None:
                    whole_name = name_alias.find('wholeName')
                    if whole_name is not None:
                        entry['name'] = whole_name.text
                    else:
                        # Try first/last name
                        first = name_alias.find('firstName')
                        last = name_alias.find('lastName')
                        if first is not None and last is not None:
                            entry['name'] = f"{first.text} {last.text}".strip()
                        else:
                            continue
                else:
                    continue

                # Determine entity type
                subject_type = entity.find('.//subjectType')
                if subject_type is not None:
                    entry['entity_type'] = 'Individual' if 'person' in subject_type.get('classificationCode', '').lower() else 'Entity'
                else:
                    entry['entity_type'] = 'Entity'

                # Extract nationality
                citizenship = entity.find('.//citizenship')
                if citizenship is not None:
                    country = citizenship.get('countryIso2Code')
                    entry['nationality'] = country if country else ''
                else:
                    entry['nationality'] = ''

                # Extract date of birth
                dob = entity.find('.//birthdate')
                entry['date_of_birth'] = dob.get('birthdate') if dob is not None else ''

                # Extract regulation (program)
                regulation = entity.find('.//regulation')
                entry['program'] = regulation.get('programme') if regulation is not None else 'EU Sanctions'

                # Metadata
                entry['list_name'] = 'EU_SANCTIONS'
                entry['date_listed'] = datetime.now().strftime('%Y-%m-%d')
                entry['aliases'] = ''
                entry['national_id'] = ''
                entry['remarks'] = 'EU Financial Sanctions'

                entries.append(entry)

            return pd.DataFrame(entries)

        except Exception as e:
            print(f"   ❌ Error parsing EU Sanctions: {str(e)}")
            return pd.DataFrame()

    def _deduplicate_entries(self, df: pd.DataFrame) -> pd.DataFrame:
        """Remove duplicate entries based on normalized names"""

        # Create normalized name for deduplication
        df['_normalized'] = df['name'].str.lower().str.strip()

        # Remove exact duplicates
        df = df.drop_duplicates(subset=['_normalized', 'nationality'], keep='first')

        # Remove normalization column
        df = df.drop(columns=['_normalized'])

        return df

    def get_source_info(self) -> Dict:
        """Get information about all available sources"""
        return {
            key: {
                'name': info['name'],
                'country': info['country'],
                'format': info['format']
            }
            for key, info in self.SOURCES.items()
        }

    def fetch_single_source(self, source_key: str, force_refresh: bool = False) -> pd.DataFrame:
        """
        Fetch from a single source

        Args:
            source_key: Key of the source to fetch (e.g., 'OFAC_SDN')
            force_refresh: Force download even if cache is valid

        Returns:
            DataFrame with sanctions from that source
        """
        if source_key not in self.SOURCES:
            raise ValueError(f"Unknown source: {source_key}. Available: {list(self.SOURCES.keys())}")

        print(f"\n📥 Fetching {self.SOURCES[source_key]['name']}")
        return self._fetch_source(source_key, force_refresh)


if __name__ == "__main__":
    print("\n" + "="*70)
    print("SANCTIONS API CLIENT - TEST")
    print("="*70)

    # Initialize client
    client = SanctionsAPIClient(
        cache_dir='../../data/sanctions_lists',
        cache_hours=24
    )

    # Display available sources
    print("\n📋 Available Sources:")
    for key, info in client.get_source_info().items():
        print(f"   - {key}: {info['name']} ({info['country']})")

    # Fetch all lists
    try:
        print("\n⏳ This may take a few minutes on first run...")
        combined_df = client.fetch_all_lists(force_refresh=False)

        print("\n📊 Sample entries:")
        print(combined_df[['name', 'entity_type', 'list_name', 'program']].head(10))

        print("\n✅ Test complete!")

    except Exception as e:
        print(f"\n❌ Error: {str(e)}")
        print("Note: Some sources may be temporarily unavailable")
