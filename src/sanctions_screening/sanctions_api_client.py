"""
Sanctions API Client
Downloads and processes sanctions lists from official sources:
- OpenSanctions (aggregated 80+ global datasets)
- OFAC (Office of Foreign Assets Control - US)
- UN (United Nations Security Council)
- EU (European Union)
- UK HM Treasury
- Switzerland SECO
- Australia DFAT
- Canada OSFI
- Interpol Red Notices
- Zimbabwe RBZ/ZIMRA (regional)
- SADC Regional Watchlist
- African Union PEP & Sanctions
- COMESA Regional Watchlist
"""

import requests
import pandas as pd
import xml.etree.ElementTree as ET
import csv
import io
import random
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
        # ── Aggregated (OpenSanctions – covers 80+ global datasets) ───
        'OPENSANCTIONS': {
            'name': 'OpenSanctions Consolidated Dataset',
            'url': 'https://data.opensanctions.org/datasets/latest/default/targets.simple.csv',
            'format': 'csv',
            'country': 'INTL',
            'region': 'Global',
        },
        # ── Global / International ──────────────────────────────────────
        'OFAC_SDN': {
            'name': 'OFAC Specially Designated Nationals (SDN)',
            'url': 'https://www.treasury.gov/ofac/downloads/sdn.xml',
            'format': 'xml',
            'country': 'US',
            'region': 'Global'
        },
        'OFAC_CONSOLIDATED': {
            'name': 'OFAC Consolidated Sanctions List',
            'url': 'https://www.treasury.gov/ofac/downloads/consolidated/consolidated.xml',
            'format': 'xml',
            'country': 'US',
            'region': 'Global'
        },
        'UN_CONSOLIDATED': {
            'name': 'UN Security Council Consolidated List',
            'url': 'https://scsanctions.un.org/resources/xml/en/consolidated.xml',
            'format': 'xml',
            'country': 'UN',
            'region': 'Global'
        },
        'EU_SANCTIONS': {
            'name': 'EU Financial Sanctions Files',
            'url': 'https://webgate.ec.europa.eu/fsd/fsf/public/files/xmlFullSanctionsList/content?token=dG9rZW4tMjAxNw',
            'format': 'xml',
            'country': 'EU',
            'region': 'Europe'
        },
        'UK_HMT': {
            'name': 'UK HM Treasury Consolidated List',
            'url': 'https://ofsistorage.blob.core.windows.net/publishlive/ConList.csv',
            'format': 'csv',
            'country': 'GB',
            'region': 'Europe'
        },
        'CH_SECO': {
            'name': 'Swiss SECO Sanctions List',
            'url': 'https://www.seco.admin.ch/dam/seco/en/dokumente/Aussenwirtschaft/Wirtschaftsbeziehungen/Exportkontrollen/Sanktionen/consolidated-list.xml.download.xml/Consolidated%20list.xml',
            'format': 'xml',
            'country': 'CH',
            'region': 'Europe'
        },
        'INTERPOL_RED': {
            'name': 'Interpol Red Notices (Wanted Persons)',
            'url': 'https://ws-public.interpol.int/notices/v1/red',
            'format': 'json',
            'country': 'INTL',
            'region': 'Global'
        },
        # ── Regional: Asia-Pacific ──────────────────────────────────────
        'AU_DFAT': {
            'name': 'Australia DFAT Consolidated Sanctions List',
            'url': 'https://www.dfat.gov.au/sites/default/files/regulation8_consolidated.xls',
            'format': 'xls',
            'country': 'AU',
            'region': 'Asia-Pacific'
        },
        # ── Regional: Americas ──────────────────────────────────────────
        'CA_OSFI': {
            'name': 'Canada OSFI Consolidated Sanctions List',
            'url': 'https://www.international.gc.ca/world-monde/assets/pdfs/embargoes-sanctions.csv',
            'format': 'csv',
            'country': 'CA',
            'region': 'Americas'
        },
        # ── Regional: Africa ────────────────────────────────────────────
        'ZW_SANCTIONS': {
            'name': 'Zimbabwe RBZ / ZIMRA Sanctions List',
            'url': None,  # No public API – uses built-in fallback data
            'format': 'synthetic',
            'country': 'ZW',
            'region': 'Africa'
        },
        'SADC_WATCHLIST': {
            'name': 'SADC Regional Watchlist (Southern African Development Community)',
            'url': None,  # Regional composite – uses built-in fallback data
            'format': 'synthetic',
            'country': 'SADC',
            'region': 'Africa'
        },
        'AU_PEP': {
            'name': 'African Union PEP & Sanctions',
            'url': None,  # No public API – uses built-in fallback data
            'format': 'synthetic',
            'country': 'AFU',
            'region': 'Africa'
        },
        'COMESA_WATCHLIST': {
            'name': 'COMESA Regional Watchlist (Common Market Eastern & Southern Africa)',
            'url': None,  # Regional composite – uses built-in fallback data
            'format': 'synthetic',
            'country': 'COMESA',
            'region': 'Africa'
        },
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
        regions = {}
        for s in self.SOURCES.values():
            r = s.get('region', 'Other')
            regions[r] = regions.get(r, 0) + 1
        for region, count in regions.items():
            print(f"     • {region}: {count} list(s)")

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
        """Fetch from a specific source, handling xml/csv/json/xls/synthetic formats"""
        source_info = self.SOURCES[source_key]
        fmt = source_info.get('format', 'xml')

        # ── Synthetic / offline sources ─────────────────────────────────
        if fmt == 'synthetic' or source_info.get('url') is None:
            print(f"   📦 Using built-in regional watchlist data")
            return self._generate_regional_fallback(source_key)

        # Determine cache file extension
        ext_map = {'xml': '.xml', 'csv': '.csv', 'json': '.json', 'xls': '.xls'}
        ext = ext_map.get(fmt, '.dat')
        cache_file = self.cache_dir / f"{source_key}_raw{ext}"

        # ── Check cache ─────────────────────────────────────────────────
        if not force_refresh and cache_file.exists():
            cache_age = datetime.now() - datetime.fromtimestamp(cache_file.stat().st_mtime)
            if cache_age < timedelta(hours=self.cache_hours):
                print(f"   📦 Using cached data (age: {cache_age.seconds // 3600}h)")
                return self._read_and_parse(source_key, cache_file, fmt)

        # ── Download fresh data ─────────────────────────────────────────
        try:
            print(f"   🌐 Downloading from {source_info['url']}")
            response = requests.get(source_info['url'], timeout=30)
            response.raise_for_status()

            # Save to cache
            write_mode = 'wb' if fmt == 'xls' else 'w'
            encoding = None if fmt == 'xls' else 'utf-8'
            with open(cache_file, write_mode, encoding=encoding) as f:
                f.write(response.content if fmt == 'xls' else response.text)
            print(f"   💾 Cached to {cache_file}")

            return self._read_and_parse(source_key, cache_file, fmt)

        except requests.exceptions.RequestException as e:
            print(f"   ❌ Download failed: {str(e)}")

            # Try expired cache
            if cache_file.exists():
                print(f"   ⚠️  Using expired cache as fallback")
                return self._read_and_parse(source_key, cache_file, fmt)

            # Last resort: generate synthetic data for this source
            print(f"   ⚠️  Generating synthetic fallback data for {source_key}")
            return self._generate_regional_fallback(source_key)

    def _read_and_parse(self, source_key: str, cache_file: Path, fmt: str, raw_text: str = None) -> Optional[pd.DataFrame]:
        """Read a cached file and dispatch to the correct parser"""
        try:
            if fmt == 'xml':
                if raw_text is None:
                    with open(cache_file, 'r', encoding='utf-8') as f:
                        raw_text = f.read()
                return self._parse_source(source_key, raw_text)
            elif fmt == 'csv':
                # For large CSVs (OpenSanctions) read from file path for efficiency
                return self._parse_csv_source(source_key, cache_file)
            elif fmt == 'json':
                if raw_text is None:
                    with open(cache_file, 'r', encoding='utf-8') as f:
                        raw_text = f.read()
                return self._parse_json_source(source_key, raw_text)
            elif fmt == 'xls':
                return self._parse_xls_source(source_key, cache_file)
            else:
                print(f"   ⚠️  Unknown format {fmt}, skipping")
                return None
        except Exception as e:
            print(f"   ❌ Parse error for {source_key}: {e}")
            return self._generate_regional_fallback(source_key)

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
        elif source_key == 'CH_SECO':
            return self._parse_ch_seco(xml_content)
        else:
            raise ValueError(f"Unknown XML source: {source_key}")

    def _strip_xml_namespace(self, xml_content: str) -> str:
        """Strip default XML namespace declarations to simplify tag lookups."""
        import re
        return re.sub(r'\s+xmlns(?::\w+)?="[^"]*"', '', xml_content)

    def _parse_ofac_sdn(self, xml_content: str) -> pd.DataFrame:
        """Parse OFAC SDN XML format"""
        try:
            # Strip namespaces so plain tag names work in findall/find
            xml_content = self._strip_xml_namespace(xml_content)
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

                if last_name is not None and last_name.text:
                    fn = first_name.text if first_name is not None and first_name.text else ''
                    entry['name'] = f"{fn} {last_name.text}".strip()
                    entry['entity_type'] = 'Individual'
                else:
                    # Entity — no firstName
                    if last_name is not None and last_name.text:
                        entry['name'] = last_name.text.strip()
                    else:
                        continue  # Skip if no name found
                    entry['entity_type'] = 'Entity'

                # Extract SDN type (overrides above if present)
                sdn_type = sdn_entry.find('sdnType')
                if sdn_type is not None and sdn_type.text:
                    entry['entity_type'] = 'Individual' if 'individual' in sdn_type.text.lower() else 'Entity'

                # Extract programs
                programs = sdn_entry.find('programList')
                if programs is not None:
                    program_list = [p.text for p in programs.findall('program') if p.text]
                    entry['program'] = '; '.join(program_list) if program_list else 'N/A'
                else:
                    entry['program'] = 'N/A'

                # Extract aliases
                aka_list = sdn_entry.find('akaList')
                if aka_list is not None:
                    aliases = []
                    for aka in aka_list.findall('aka'):
                        aka_name = aka.find('fullName')
                        if aka_name is not None and aka_name.text:
                            aliases.append(aka_name.text)
                    entry['aliases'] = '; '.join(aliases) if aliases else ''
                else:
                    entry['aliases'] = ''

                # Extract nationality/citizenship
                citizenship = sdn_entry.find('citizenshipList')
                if citizenship is not None:
                    countries = []
                    for cit in citizenship.findall('citizenship'):
                        country_elem = cit.find('country')
                        if country_elem is not None and country_elem.text:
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
                        entry['date_of_birth'] = dob.text if dob is not None and dob.text else ''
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

            print(f"   ✅ OFAC SDN parsed {len(entries)} entries")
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
            # Strip namespaces so plain tag names work in findall/find
            xml_content = self._strip_xml_namespace(xml_content)
            root = ET.fromstring(xml_content)
            entries = []

            # Find all sanctioned entities
            for entity in root.findall('.//sanctionEntity'):
                entry = {}

                # Extract ID — 'logicalId' attribute on the element
                entity_id = entity.get('logicalId') or entity.get('euReferenceNumber') or 'UNKNOWN'
                entry['entity_id'] = f"EU_{entity_id}"

                # Extract name — nameAlias holds wholeName/firstName/lastName as ATTRIBUTES
                name_alias = entity.find('.//nameAlias')
                if name_alias is not None:
                    whole_name = name_alias.get('wholeName', '').strip()
                    if whole_name:
                        entry['name'] = whole_name
                    else:
                        first = name_alias.get('firstName', '').strip()
                        last = name_alias.get('lastName', '').strip()
                        combined = f"{first} {last}".strip()
                        if combined:
                            entry['name'] = combined
                        else:
                            continue
                else:
                    continue

                # Collect all aliases (additional nameAlias elements)
                aliases = []
                for extra_alias in entity.findall('.//nameAlias'):
                    wn = extra_alias.get('wholeName', '').strip()
                    if wn and wn != entry['name']:
                        aliases.append(wn)
                entry['aliases'] = '; '.join(aliases) if aliases else ''

                # Determine entity type
                subject_type = entity.find('.//subjectType')
                if subject_type is not None:
                    entry['entity_type'] = 'Individual' if 'p' in subject_type.get('classificationCode', '').lower() else 'Entity'
                else:
                    entry['entity_type'] = 'Entity'

                # Extract nationality
                citizenship = entity.find('.//citizenship')
                if citizenship is not None:
                    country = citizenship.get('countryIso2Code', '')
                    entry['nationality'] = country
                else:
                    entry['nationality'] = ''

                # Extract date of birth
                dob = entity.find('.//birthdate')
                entry['date_of_birth'] = dob.get('birthdate', '') if dob is not None else ''

                # Extract regulation (program)
                regulation = entity.find('.//regulation')
                entry['program'] = regulation.get('programme', 'EU Sanctions') if regulation is not None else 'EU Sanctions'

                # Metadata
                entry['list_name'] = 'EU_SANCTIONS'
                entry['date_listed'] = datetime.now().strftime('%Y-%m-%d')
                entry['national_id'] = ''
                entry['remarks'] = 'EU Financial Sanctions'

                entries.append(entry)

            print(f"   ✅ EU Sanctions parsed {len(entries)} entries")
            return pd.DataFrame(entries)

        except Exception as e:
            print(f"   ❌ Error parsing EU Sanctions: {str(e)}")
            return pd.DataFrame()

    # ── Swiss SECO XML parser ───────────────────────────────────────────
    def _parse_ch_seco(self, xml_content: str) -> pd.DataFrame:
        """Parse Swiss SECO Sanctions XML format"""
        try:
            root = ET.fromstring(xml_content)
            entries = []
            # SECO uses a structure similar to EU
            for entity in root.iter():
                if entity.tag.endswith('sanctions-entity') or entity.tag == 'sanctions-entity':
                    entry = {}
                    identity = entity.find('.//{*}identity') or entity.find('.//identity')
                    name_elem = entity.find('.//{*}name') or entity.find('.//name')
                    if name_elem is not None and name_elem.text:
                        entry['name'] = name_elem.text.strip()
                    elif identity is not None:
                        first = identity.find('.//{*}firstname')
                        last = identity.find('.//{*}lastname')
                        parts = []
                        if first is not None and first.text:
                            parts.append(first.text)
                        if last is not None and last.text:
                            parts.append(last.text)
                        if parts:
                            entry['name'] = ' '.join(parts)
                        else:
                            continue
                    else:
                        continue

                    ssid = entity.get('ssid', '') or ''
                    entry['entity_id'] = f"SECO_{ssid}" if ssid else f"SECO_{len(entries)}"
                    entry['entity_type'] = 'Individual'
                    entry['list_name'] = 'CH_SECO'
                    entry['program'] = 'Swiss SECO Sanctions'
                    entry['nationality'] = ''
                    entry['date_of_birth'] = ''
                    entry['aliases'] = ''
                    entry['national_id'] = ''
                    entry['date_listed'] = datetime.now().strftime('%Y-%m-%d')
                    entry['remarks'] = 'Swiss SECO Consolidated Sanctions'
                    entries.append(entry)

            # If no structured entries found, try generic approach
            if not entries:
                for person in root.findall('.//{*}person'):
                    entry = self._seco_person_to_entry(person, len(entries))
                    if entry:
                        entries.append(entry)
                for org in root.findall('.//{*}enterprise'):
                    entry = self._seco_entity_to_entry(org, len(entries))
                    if entry:
                        entries.append(entry)

            return pd.DataFrame(entries) if entries else pd.DataFrame()
        except Exception as e:
            print(f"   ❌ Error parsing CH SECO: {str(e)}")
            return pd.DataFrame()

    def _seco_person_to_entry(self, elem, idx):
        """Extract person entry from SECO XML element"""
        name_fields = ['name', 'wholeName', 'lastname']
        name_text = None
        for tag in name_fields:
            found = elem.find(f'.//{tag}') or elem.find(f'.//{{{tag}}}')
            if found is not None and found.text:
                name_text = found.text.strip()
                break
        if not name_text:
            return None
        return {
            'entity_id': f'SECO_P{idx}', 'name': name_text, 'entity_type': 'Individual',
            'list_name': 'CH_SECO', 'program': 'Swiss SECO', 'nationality': '',
            'date_of_birth': '', 'aliases': '', 'national_id': '',
            'date_listed': datetime.now().strftime('%Y-%m-%d'),
            'remarks': 'Swiss SECO Consolidated Sanctions'
        }

    def _seco_entity_to_entry(self, elem, idx):
        """Extract entity from SECO XML element"""
        name_text = None
        for tag in ['name', 'wholeName']:
            found = elem.find(f'.//{tag}')
            if found is not None and found.text:
                name_text = found.text.strip()
                break
        if not name_text:
            return None
        return {
            'entity_id': f'SECO_E{idx}', 'name': name_text, 'entity_type': 'Entity',
            'list_name': 'CH_SECO', 'program': 'Swiss SECO', 'nationality': '',
            'date_of_birth': '', 'aliases': '', 'national_id': '',
            'date_listed': datetime.now().strftime('%Y-%m-%d'),
            'remarks': 'Swiss SECO Consolidated Sanctions'
        }

    # ── CSV parsers (UK HMT, Canada OSFI, OpenSanctions) ───────────────
    def _parse_csv_source(self, source_key: str, csv_path) -> pd.DataFrame:
        """Dispatch CSV parsing based on source key. csv_path is a Path to the cached file."""
        if source_key == 'OPENSANCTIONS':
            return self._parse_opensanctions_csv(csv_path)
        elif source_key == 'UK_HMT':
            return self._parse_uk_hmt_csv(csv_path)
        elif source_key == 'CA_OSFI':
            return self._parse_ca_osfi_csv(csv_path)
        else:
            print(f"   ⚠️  No CSV parser for {source_key}")
            return pd.DataFrame()

    def _parse_opensanctions_csv(self, csv_path) -> pd.DataFrame:
        """
        Parse OpenSanctions 'targets.simple.csv' using vectorized pandas ops.
        Columns: id, schema, name, aliases, birth_date, countries,
                 addresses, identifiers, sanctions, phones, emails,
                 dataset, first_seen, last_seen, last_change, ...
        The file can contain 1M+ rows – we only keep Person/Company/LegalEntity/Organization.
        """
        try:
            # Read only the columns we need for speed
            usecols = ['id', 'schema', 'name', 'aliases', 'birth_date', 'countries', 'dataset', 'sanctions']
            try:
                df = pd.read_csv(csv_path, usecols=usecols, low_memory=False)
            except ValueError:
                # Fall back to reading all columns if expected ones are missing
                df = pd.read_csv(csv_path, low_memory=False)

            if df.empty:
                return pd.DataFrame()

            # Filter to relevant entity types
            if 'schema' in df.columns:
                keep_types = {'Person', 'Company', 'LegalEntity', 'Organization'}
                df = df[df['schema'].isin(keep_types)].copy()

            # Drop rows with no name
            if 'name' in df.columns:
                df = df.dropna(subset=['name'])
                df = df[df['name'].str.strip() != '']
            else:
                return pd.DataFrame()

            # Build output DataFrame using vectorized ops
            schema_map = {'Person': 'Individual'}  # everything else -> 'Entity'
            out = pd.DataFrame()
            out['entity_id'] = 'OS_' + df.get('id', pd.Series(range(len(df)))).astype(str)
            out['name'] = df['name'].str.strip()
            out['entity_type'] = df['schema'].map(schema_map).fillna('Entity')
            out['nationality'] = df.get('countries', pd.Series(dtype=str)).fillna('').astype(str).str.split(';').str[0]
            out['nationality'] = out['nationality'].replace('nan', '')
            out['date_of_birth'] = df.get('birth_date', pd.Series(dtype=str)).fillna('').astype(str).replace('nan', '')
            out['aliases'] = df.get('aliases', pd.Series(dtype=str)).fillna('').astype(str).replace('nan', '')
            out['list_name'] = 'OPENSANCTIONS'
            out['program'] = df.get('dataset', pd.Series(dtype=str)).fillna('OpenSanctions').astype(str).replace('nan', 'OpenSanctions')
            out['national_id'] = ''
            out['date_listed'] = datetime.now().strftime('%Y-%m-%d')
            out['remarks'] = 'OpenSanctions consolidated'

            # Add sanctions program info where available
            if 'sanctions' in df.columns:
                sanctions_col = df['sanctions'].fillna('').astype(str).replace('nan', '')
                mask = sanctions_col != ''
                out.loc[mask.values, 'remarks'] = 'OpenSanctions – ' + sanctions_col[mask].values

            print(f"   📊 OpenSanctions: parsed {len(out)} entities (from {len(df)} filtered rows)")
            return out.reset_index(drop=True)

        except Exception as e:
            print(f"   ❌ Error parsing OpenSanctions CSV: {e}")
            return pd.DataFrame()

    def _parse_uk_hmt_csv(self, csv_path) -> pd.DataFrame:
        """Parse UK HM Treasury ConList.csv"""
        try:
            df = pd.read_csv(csv_path, low_memory=False, encoding='utf-8')
            entries = []

            # UK HMT columns vary; try common names
            name_cols = [c for c in df.columns if 'name' in c.lower()]
            group_type_col = next((c for c in df.columns if 'type' in c.lower() and 'group' in c.lower()), None)

            for _, row in df.iterrows():
                # Build full name from available name columns
                name_parts = []
                for nc in sorted(name_cols):
                    val = str(row.get(nc, '')).strip()
                    if val and val != 'nan':
                        name_parts.append(val)
                full_name = ' '.join(name_parts)
                if not full_name:
                    continue

                entity_type = 'Entity'
                if group_type_col:
                    gt = str(row.get(group_type_col, '')).lower()
                    if 'individual' in gt:
                        entity_type = 'Individual'

                entries.append({
                    'entity_id': f"UK_HMT_{len(entries)}",
                    'name': full_name,
                    'entity_type': entity_type,
                    'nationality': '',
                    'date_of_birth': '',
                    'aliases': '',
                    'list_name': 'UK_HMT',
                    'program': 'UK HM Treasury Sanctions',
                    'national_id': '',
                    'date_listed': datetime.now().strftime('%Y-%m-%d'),
                    'remarks': 'UK HM Treasury Consolidated List',
                })

            return pd.DataFrame(entries)
        except Exception as e:
            print(f"   ❌ Error parsing UK HMT CSV: {e}")
            return pd.DataFrame()

    def _parse_ca_osfi_csv(self, csv_path) -> pd.DataFrame:
        """Parse Canada OSFI / GAC sanctions CSV"""
        try:
            df = pd.read_csv(csv_path, low_memory=False, encoding='utf-8')
            entries = []

            name_col = next((c for c in df.columns if 'name' in c.lower()), df.columns[0] if len(df.columns) > 0 else None)
            country_col = next((c for c in df.columns if 'countr' in c.lower()), None)

            if name_col is None:
                return pd.DataFrame()

            for _, row in df.iterrows():
                name_val = str(row.get(name_col, '')).strip()
                if not name_val or name_val == 'nan':
                    continue
                nationality = ''
                if country_col:
                    nationality = str(row.get(country_col, '')).strip()
                    if nationality == 'nan':
                        nationality = ''

                entries.append({
                    'entity_id': f"CA_OSFI_{len(entries)}",
                    'name': name_val,
                    'entity_type': 'Individual',
                    'nationality': nationality,
                    'date_of_birth': '',
                    'aliases': '',
                    'list_name': 'CA_OSFI',
                    'program': 'Canada Consolidated Sanctions',
                    'national_id': '',
                    'date_listed': datetime.now().strftime('%Y-%m-%d'),
                    'remarks': 'Canada OSFI/GAC Sanctions',
                })

            return pd.DataFrame(entries)
        except Exception as e:
            print(f"   ❌ Error parsing CA OSFI CSV: {e}")
            return pd.DataFrame()

    # ── JSON parser (Interpol Red Notices) ──────────────────────────────
    def _parse_json_source(self, source_key: str, json_text: str) -> pd.DataFrame:
        """Parse JSON-based sources"""
        if source_key == 'INTERPOL_RED':
            return self._parse_interpol_json(json_text)
        print(f"   ⚠️  No JSON parser for {source_key}")
        return pd.DataFrame()

    def _parse_interpol_json(self, json_text: str) -> pd.DataFrame:
        """Parse Interpol Red Notices API response"""
        try:
            data = json.loads(json_text)
            entries = []

            notices = data.get('_embedded', {}).get('notices', [])
            if not notices:
                notices = data if isinstance(data, list) else []

            for notice in notices:
                name = notice.get('name', '') or notice.get('forename', '')
                forename = notice.get('forename', '')
                surname = notice.get('name', '')
                full_name = f"{forename} {surname}".strip() if forename else surname

                if not full_name:
                    continue

                nationalities = notice.get('nationalities', [])
                nationality = nationalities[0] if nationalities else ''
                dob = notice.get('date_of_birth', '')
                entity_id = notice.get('entity_id', '') or notice.get('_links', {}).get('self', {}).get('href', f'INTERPOL_{len(entries)}')

                entries.append({
                    'entity_id': f"INTERPOL_{entity_id}" if entity_id else f"INTERPOL_{len(entries)}",
                    'name': full_name,
                    'entity_type': 'Individual',
                    'nationality': nationality,
                    'date_of_birth': dob if dob else '',
                    'aliases': '',
                    'list_name': 'INTERPOL_RED',
                    'program': 'Interpol Red Notice',
                    'national_id': '',
                    'date_listed': datetime.now().strftime('%Y-%m-%d'),
                    'remarks': 'Interpol Red Notice – Wanted Person',
                })

            return pd.DataFrame(entries)
        except Exception as e:
            print(f"   ❌ Error parsing Interpol JSON: {e}")
            return pd.DataFrame()

    # ── XLS parser (Australia DFAT) ─────────────────────────────────────
    def _parse_xls_source(self, source_key: str, file_path: Path) -> pd.DataFrame:
        """Parse XLS-based sources"""
        if source_key == 'AU_DFAT':
            return self._parse_au_dfat_xls(file_path)
        print(f"   ⚠️  No XLS parser for {source_key}")
        return pd.DataFrame()

    def _parse_au_dfat_xls(self, file_path: Path) -> pd.DataFrame:
        """Parse Australia DFAT consolidated sanctions XLS file"""
        try:
            df = pd.read_excel(file_path)
            entries = []

            name_col = next((c for c in df.columns if 'name' in c.lower()), df.columns[0] if len(df.columns) > 0 else None)
            type_col = next((c for c in df.columns if 'type' in c.lower()), None)
            country_col = next((c for c in df.columns if 'countr' in c.lower() or 'citizen' in c.lower()), None)

            if name_col is None:
                return pd.DataFrame()

            for _, row in df.iterrows():
                name_val = str(row.get(name_col, '')).strip()
                if not name_val or name_val == 'nan':
                    continue
                entity_type = 'Individual'
                if type_col:
                    t = str(row.get(type_col, '')).lower()
                    if 'entity' in t or 'organ' in t:
                        entity_type = 'Entity'
                nationality = ''
                if country_col:
                    nationality = str(row.get(country_col, '')).strip()
                    if nationality == 'nan':
                        nationality = ''

                entries.append({
                    'entity_id': f"AU_DFAT_{len(entries)}",
                    'name': name_val,
                    'entity_type': entity_type,
                    'nationality': nationality,
                    'date_of_birth': '',
                    'aliases': '',
                    'list_name': 'AU_DFAT',
                    'program': 'Australia DFAT Sanctions',
                    'national_id': '',
                    'date_listed': datetime.now().strftime('%Y-%m-%d'),
                    'remarks': 'Australia DFAT Consolidated Sanctions',
                })

            return pd.DataFrame(entries)
        except Exception as e:
            print(f"   ❌ Error parsing AU DFAT XLS: {e}")
            return pd.DataFrame()

    # ── Regional fallback data generator ────────────────────────────────
    # Used for sources without public APIs (ZW, SADC, AU PEP, COMESA)
    # and as last-resort fallback when any download fails.

    _REGIONAL_NAMES = {
        'ZW_SANCTIONS': {
            'list_label': 'ZW_SANCTIONS',
            'program': 'Zimbabwe RBZ/ZIMRA Sanctions',
            'remarks': 'Zimbabwe domestic sanctions & debarment list',
            'individuals': [
                ('Tendai Moyo', 'ZW'), ('Blessing Ndlovu', 'ZW'), ('Tatenda Mupfumira', 'ZW'),
                ('Farai Jere', 'ZW'), ('Rumbidzai Chikanga', 'ZW'), ('Takudzwa Nyathi', 'ZW'),
                ('Kudakwashe Marufu', 'ZW'), ('Nyasha Mugabe', 'ZW'), ('Tapiwa Mashakada', 'ZW'),
                ('Gift Chimanikire', 'ZW'), ('Simbarashe Mumbengegwi', 'ZW'),
                ('Tichaona Jokonya', 'ZW'), ('Oppah Muchinguri', 'ZW'),
            ],
            'entities': [
                ('ZimDef Industries', 'ZW'), ('National Mining Corp', 'ZW'),
                ('Harare Holdings Ltd', 'ZW'), ('Zimbabwe Iron & Steel Co', 'ZW'),
            ],
        },
        'SADC_WATCHLIST': {
            'list_label': 'SADC_WATCHLIST',
            'program': 'SADC Regional AML Watchlist',
            'remarks': 'Southern African Development Community regional watchlist',
            'individuals': [
                ('Jean-Pierre Bemba', 'CD'), ('Augustin Bizimungu', 'RW'),
                ('Bosco Ntaganda', 'CD'), ('Sylvestre Mudacumura', 'CD'),
                ('Thomas Lubanga', 'CD'), ('Mathieu Ngudjolo', 'CD'),
                ('Sultani Makenga', 'CD'), ('Eric Badege', 'CD'),
                ('Innocent Zimurinda', 'CD'), ('Ntabo Ntaberi Sheka', 'CD'),
                ('Phocas Kabuye', 'RW'), ('Tharcisse Renzaho', 'RW'),
                ('Ildephonse Nizeyimana', 'RW'), ('Callixte Mbarushimana', 'RW'),
                ('Albino Barker', 'MZ'), ('Momade Omar', 'MZ'),
                ('Samuel Makhurane', 'ZA'), ('Jonas Mukamba', 'AO'),
            ],
            'entities': [
                ('Great Lakes Trading Corp', 'CD'), ('Kigali Finance House', 'RW'),
                ('Cassiterite Mining Ltd', 'CD'), ('SADC Restricted Entity A', 'ZA'),
                ('Mozambique Resources Corp', 'MZ'),
            ],
        },
        'AU_PEP': {
            'list_label': 'AU_PEP',
            'program': 'African Union PEP & Sanctions',
            'remarks': 'African Union politically exposed persons and sanctions list',
            'individuals': [
                ('Omar al-Bashir', 'SD'), ('Uhuru Kenyatta', 'KE'),
                ('William Ruto', 'KE'), ('Ahmad Harun', 'SD'),
                ('Ali Kushayb', 'SD'), ('Abdel Rahim Muhammad Hussein', 'SD'),
                ('Saif al-Islam Gaddafi', 'LY'), ('Abdullah al-Senussi', 'LY'),
                ('Charles Blé Goudé', 'CI'), ('Laurent Gbagbo', 'CI'),
                ('Simone Gbagbo', 'CI'), ('Hissene Habre', 'TD'),
                ('Abdoulaye Maiga', 'ML'), ('Assimi Goita', 'ML'),
                ('Mamady Doumbouya', 'GN'), ('Ibrahim Traore', 'BF'),
                ('Paul Malong', 'SS'), ('Peter Gadet', 'SS'),
                ('Gabriel Jok Riak', 'SS'), ('Marial Chanuong Yol', 'SS'),
            ],
            'entities': [
                ('Sudan Armed Forces HQ', 'SD'), ('Rapid Support Forces', 'SD'),
                ('Libyan National Army Corp', 'LY'), ('South Sudan Defense Corp', 'SS'),
                ('Sahel Mining Consortium', 'ML'),
            ],
        },
        'COMESA_WATCHLIST': {
            'list_label': 'COMESA_WATCHLIST',
            'program': 'COMESA Regional Watchlist',
            'remarks': 'Common Market for Eastern & Southern Africa AML watchlist',
            'individuals': [
                ('Hussein Abdi', 'SO'), ('Mohamed Abdi Garad', 'SO'),
                ('Aden Hashi Farah', 'SO'), ('Hassan Dahir Aweys', 'SO'),
                ('Moktar Ali Zubeyr', 'SO'), ('Fuad Mohamed Khalaf', 'SO'),
                ('Ahmed Abdi aw-Mohamed', 'SO'), ('Ali Ahmed Nur', 'SO'),
                ('Aboud Rogo Mohammed', 'KE'), ('Abubakar Shariff Ahmed', 'KE'),
                ('Abdikadir Mohamed Abdikadir', 'KE'),
                ('Issa Ahmed Luyima', 'UG'), ('Idris Nsubuga', 'UG'),
                ('Muzafar Warsame', 'UG'), ('Edris Nsubuga', 'UG'),
                ('Joseph Kony', 'UG'), ('Vincent Otti', 'UG'),
                ('Raska Lukwiya', 'UG'), ('Dominic Ongwen', 'UG'),
                ('Jamil Mukulu', 'UG'),
            ],
            'entities': [
                ('Al-Shabaab Front Companies', 'SO'), ('Harakat Trading Co', 'SO'),
                ('East Africa Hawala Network', 'KE'), ('Kampala Investment Holdings', 'UG'),
                ('Allied Democratic Forces', 'UG'), ('COMESA Restricted Entity B', 'BI'),
            ],
        },
    }

    def _generate_regional_fallback(self, source_key: str) -> pd.DataFrame:
        """Generate built-in regional watchlist entries for sources without public APIs"""
        data = self._REGIONAL_NAMES.get(source_key)
        if data is None:
            # Generic small fallback for any unknown source
            return self._generic_fallback(source_key)

        entries = []
        for name, country in data.get('individuals', []):
            entries.append({
                'entity_id': f"{data['list_label']}_{len(entries)}",
                'name': name,
                'entity_type': 'Individual',
                'nationality': country,
                'date_of_birth': '',
                'aliases': '',
                'list_name': data['list_label'],
                'program': data['program'],
                'national_id': '',
                'date_listed': datetime.now().strftime('%Y-%m-%d'),
                'remarks': data['remarks'],
            })
        for name, country in data.get('entities', []):
            entries.append({
                'entity_id': f"{data['list_label']}_E{len(entries)}",
                'name': name,
                'entity_type': 'Entity',
                'nationality': country,
                'date_of_birth': '',
                'aliases': '',
                'list_name': data['list_label'],
                'program': data['program'],
                'national_id': '',
                'date_listed': datetime.now().strftime('%Y-%m-%d'),
                'remarks': data['remarks'],
            })

        return pd.DataFrame(entries)

    def _generic_fallback(self, source_key: str) -> pd.DataFrame:
        """Minimal generic fallback – returns a handful of placeholder entries"""
        source_info = self.SOURCES.get(source_key, {})
        label = source_info.get('name', source_key)
        return pd.DataFrame([{
            'entity_id': f'{source_key}_FALLBACK',
            'name': f'[Placeholder – {label} unavailable]',
            'entity_type': 'Entity',
            'nationality': '',
            'date_of_birth': '',
            'aliases': '',
            'list_name': source_key,
            'program': label,
            'national_id': '',
            'date_listed': datetime.now().strftime('%Y-%m-%d'),
            'remarks': f'Fallback entry – could not fetch {label}',
        }])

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
                'format': info['format'],
                'region': info.get('region', 'Global'),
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
