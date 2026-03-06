"""Quick test: fetch OpenSanctions & show source inventory"""
import sys, os
sys.path.insert(0, 'src')
from sanctions_screening.sanctions_api_client import SanctionsAPIClient

client = SanctionsAPIClient(cache_dir='data/sanctions_lists', cache_hours=24)

# Show all available sources
print("\n--- Available Sources (%d total) ---" % len(client.SOURCES))
for key, info in client.get_source_info().items():
    print("  %-25s | %-15s | %s" % (key, info['region'], info['name']))

# Fetch OpenSanctions (should use cache)
print("\n--- Fetching OpenSanctions (using cached file) ---")
df = client.fetch_single_source('OPENSANCTIONS', force_refresh=False)
if df is not None and len(df) > 0:
    print("\n  Total entries: %d" % len(df))
    print("  Individuals : %d" % (df['entity_type'] == 'Individual').sum())
    print("  Entities    : %d" % (df['entity_type'] == 'Entity').sum())
    print("\n  Sample names:")
    for _, r in df.head(15).iterrows():
        print("    %-45s | %-5s | %s" % (r['name'], r['nationality'], r['entity_type']))
else:
    print("  No data retrieved from API")

# Fetch the regional fallback lists too
print("\n--- Regional Fallback Lists ---")
for src in ['ZW_SANCTIONS', 'SADC_WATCHLIST', 'AU_PEP', 'COMESA_WATCHLIST']:
    rdf = client.fetch_single_source(src)
    if rdf is not None:
        print("  %-25s : %d entries" % (src, len(rdf)))

print("\n Done!")
