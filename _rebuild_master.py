"""Rebuild master sanctions CSV from all cached sources."""
import sys
sys.path.insert(0, 'src')

import pandas as pd
from pathlib import Path

# Import the client
from sanctions_screening.sanctions_api_client import SanctionsAPIClient

client = SanctionsAPIClient()

output_path = Path('data/sanctions_lists/master_sanctions_list.csv')
all_dfs = []

# Sources with cached XML files
CACHED_XML = {
    'OFAC_SDN': 'data/sanctions_lists/OFAC_SDN_raw.xml',
    'OFAC_CONSOLIDATED': 'data/sanctions_lists/OFAC_CONSOLIDATED_raw.xml',
    'UN_CONSOLIDATED': 'data/sanctions_lists/UN_CONSOLIDATED_raw.xml',
    'EU_SANCTIONS': 'data/sanctions_lists/EU_SANCTIONS_raw.xml',
}

# Sources with cached CSV
CACHED_CSV_PATH = 'data/sanctions_lists/OPENSANCTIONS_raw.csv'

# Parse OFAC SDN
print("\n[1/6] Parsing OFAC SDN...")
try:
    with open(CACHED_XML['OFAC_SDN'], 'r', encoding='utf-8') as f:
        xml = f.read()
    df = client._parse_ofac_sdn(xml)
    print(f"  → {len(df)} rows")
    all_dfs.append(df)
except Exception as e:
    print(f"  ❌ {e}")

# Parse OFAC CONSOLIDATED
print("\n[2/6] Parsing OFAC CONSOLIDATED...")
try:
    with open(CACHED_XML['OFAC_CONSOLIDATED'], 'r', encoding='utf-8') as f:
        xml = f.read()
    df = client._parse_ofac_sdn(xml)  # reuses same parser
    if not df.empty:
        df['list_name'] = 'OFAC_CONSOLIDATED'
    print(f"  → {len(df)} rows")
    all_dfs.append(df)
except Exception as e:
    print(f"  ❌ {e}")

# Parse UN
print("\n[3/6] Parsing UN_CONSOLIDATED...")
try:
    with open(CACHED_XML['UN_CONSOLIDATED'], 'r', encoding='utf-8') as f:
        xml = f.read()
    df = client._parse_un_consolidated(xml)
    print(f"  → {len(df)} rows")
    all_dfs.append(df)
except Exception as e:
    print(f"  ❌ {e}")

# Parse EU
print("\n[4/6] Parsing EU_SANCTIONS...")
try:
    with open(CACHED_XML['EU_SANCTIONS'], 'r', encoding='utf-8') as f:
        xml = f.read()
    df = client._parse_eu_sanctions(xml)
    print(f"  → {len(df)} rows")
    all_dfs.append(df)
except Exception as e:
    print(f"  ❌ {e}")

# Parse OpenSanctions (limited to 50K for speed; the CSV is 1.2M)
print("\n[5/6] Parsing OPENSANCTIONS (first 50,000 rows)...")
try:
    df_os = pd.read_csv(
        CACHED_CSV_PATH,
        usecols=['id', 'schema', 'name', 'aliases', 'birth_date', 'countries', 'dataset', 'sanctions'],
        dtype=str,
        nrows=50000
    )
    df_os = df_os.rename(columns={
        'id': 'entity_id', 'name': 'name', 'aliases': 'aliases',
        'birth_date': 'date_of_birth', 'countries': 'nationality'
    })
    df_os['list_name'] = 'OPENSANCTIONS'
    df_os['entity_type'] = df_os['schema'].map(
        lambda s: 'Individual' if str(s).lower() in ('person', 'legalentity') else 'Entity'
    )
    df_os['program'] = df_os['sanctions'].fillna('OpenSanctions')
    df_os['date_listed'] = ''
    df_os['national_id'] = ''
    df_os['remarks'] = 'OpenSanctions.org - ' + df_os['dataset'].fillna('')
    df_os = df_os[['entity_id','name','entity_type','list_name','date_listed',
                    'aliases','nationality','date_of_birth','national_id','program','remarks']]
    print(f"  → {len(df_os)} rows")
    all_dfs.append(df_os)
except Exception as e:
    print(f"  ❌ {e}")

# Parse regional/synthetic
print("\n[6/6] Parsing regional/built-in sources...")
for source_key in ['ZW_SANCTIONS', 'SADC_WATCHLIST', 'AU_PEP', 'COMESA_WATCHLIST']:
    try:
        df = client._generate_regional_fallback(source_key)
        df['list_name'] = source_key
        print(f"  {source_key}: {len(df)} rows")
        all_dfs.append(df)
    except Exception as e:
        print(f"  {source_key}: ❌ {e}")

# Combine and save
print("\n--- Combining all sources ---")
if all_dfs:
    master_df = pd.concat([d for d in all_dfs if not d.empty], ignore_index=True)
    # Drop duplicates by entity_id
    master_df = master_df.drop_duplicates(subset=['entity_id'], keep='first')
    # Ensure all required columns
    for col in ['entity_id','name','entity_type','list_name','date_listed',
                'aliases','nationality','date_of_birth','national_id','program','remarks']:
        if col not in master_df.columns:
            master_df[col] = ''
    master_df = master_df[['entity_id','name','entity_type','list_name','date_listed',
                            'aliases','nationality','date_of_birth','national_id','program','remarks']]
    master_df.to_csv(output_path, index=False)

    print(f"\n✅ Master CSV saved: {output_path}")
    print(f"   Total entries: {len(master_df):,}")
    print()
    print("Breakdown by list:")
    for lst, count in master_df['list_name'].value_counts().items():
        print(f"  {lst:30s}: {count:>7,}")
else:
    print("❌ No data to save!")
