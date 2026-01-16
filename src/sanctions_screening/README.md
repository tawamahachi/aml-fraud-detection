# Sanctions Screening Module

Real-time sanctions screening system that pulls live sanctions lists from official sources and matches them against transaction holders.

## Features

- **Live API Integration**: Automatically fetches sanctions lists from:
  - OFAC (US Treasury - Specially Designated Nationals)
  - UN Security Council Consolidated List
  - EU Financial Sanctions
  - UK HM Treasury (optional)

- **Smart Caching**: Downloads lists once and caches them locally for 24 hours (configurable)

- **Fuzzy Matching**: Advanced matching algorithms to catch variations in names:
  - Exact matching (100% accuracy)
  - Fuzzy matching (85%+ similarity)
  - Alias matching (checks known aliases)
  - Phonetic matching (similar-sounding names)

- **Comprehensive Screening**: Checks both sender and receiver in transactions

## Quick Start

### 1. Using API-based Sanctions Lists (Recommended)

```python
from sanctions_screening.sanctions_matcher import SanctionsMatcher

# Initialize with API mode (default)
matcher = SanctionsMatcher(
    use_api=True,              # Fetch from APIs
    cache_hours=24,            # Cache for 24 hours
    fuzzy_match_threshold=85   # 85% similarity minimum
)

# Load sanctions lists (downloads from APIs)
matcher.load_sanctions_list()

# Check a transaction
result = matcher.check_transaction(
    sender_name="John Doe",
    receiver_name="Suspicious Entity Ltd",
    sender_country="US",
    receiver_country="IR"
)

print(f"Sanctioned: {result['transaction_sanctioned']}")
print(f"Risk Level: {result['risk_level']}")
```

### 2. Using Static CSV File

```python
from sanctions_screening.sanctions_matcher import SanctionsMatcher

# Initialize with file mode
matcher = SanctionsMatcher(use_api=False)

# Load from CSV file
matcher.load_sanctions_list('data/sanctions_lists/master_sanctions_list.csv')

# Check entity
result = matcher.check_entity(
    name="Suspicious Person",
    nationality="IR"
)

print(f"Match Found: {result['is_match']}")
print(f"Confidence: {result['confidence']}%")
```

### 3. Integrated AML System

```python
from sanctions_screening.integrated_screening import IntegratedAMLSystem

# Initialize with API-based sanctions
system = IntegratedAMLSystem(
    isolation_forest_path='data/models/isolation_forest_detector.pkl',
    lightgbm_path='data/models/lightgbm_classifier.pkl',
    feature_engineer_path='data/models/feature_engineer.pkl',
    use_api_sanctions=True,    # Use API for sanctions
    cache_hours=24
)

# Screen a transaction (fraud detection + sanctions check)
result = system.screen_transaction(
    transaction=transaction_dict,
    customer=customer_dict,
    sender_name="Alice Smith",
    receiver_name="Bob Jones"
)

print(f"Blocked: {result['is_blocked']}")
print(f"Actions: {result['actions']}")
```

## API Sources

### OFAC SDN (US Treasury)
- **URL**: https://www.treasury.gov/ofac/downloads/sdn.xml
- **Format**: XML
- **Coverage**: US sanctions - individuals and entities
- **Update Frequency**: Daily

### UN Consolidated List
- **URL**: https://scsanctions.un.org/resources/xml/en/consolidated.xml
- **Format**: XML
- **Coverage**: UN Security Council sanctions
- **Update Frequency**: Regular updates

### EU Financial Sanctions
- **URL**: https://webgate.ec.europa.eu/fsd/fsf/public/files/xmlFullSanctionsList/
- **Format**: XML
- **Coverage**: EU sanctions programs
- **Update Frequency**: Daily

## Configuration

Edit [config/sanctions_config.py](../../config/sanctions_config.py) to customize:

```python
SANCTIONS_CONFIG = {
    'use_api': True,              # Enable API mode
    'cache_hours': 24,            # Cache duration
    'enabled_sources': [          # Select sources
        'OFAC_SDN',
        'UN_CONSOLIDATED',
        'EU_SANCTIONS'
    ],
    'fuzzy_match_threshold': 85,  # Match sensitivity
}
```

## Match Types

| Type | Description | Confidence |
|------|-------------|------------|
| EXACT | Perfect name match | 100% |
| FUZZY | Similar names (typos, variations) | 85-99% |
| ALIAS | Matches known alias | 90-95% |
| ALIAS_FUZZY | Similar to known alias | 85-89% |
| NO_MATCH | No sanctions match found | 0% |

## Risk Levels

| Level | Confidence | Actions |
|-------|-----------|---------|
| CRITICAL | 95%+ | Block immediately, file SAR, notify law enforcement |
| HIGH | 85-94% | Hold for review, enhanced due diligence |
| MEDIUM | 70-84% | Flag for review, monitor activity |
| CLEAR | 0-69% | No sanctions match |

## Example: Fetch Fresh Sanctions Lists

```python
from sanctions_screening.sanctions_api_client import SanctionsAPIClient

# Initialize API client
client = SanctionsAPIClient(
    cache_dir='data/sanctions_lists',
    cache_hours=24
)

# Fetch all lists (uses cache if valid)
sanctions_df = client.fetch_all_lists(force_refresh=False)

print(f"Total entries: {len(sanctions_df)}")
print(sanctions_df.head())

# Force refresh (download fresh data)
sanctions_df = client.fetch_all_lists(force_refresh=True)
```

## Testing

### Test API Client

```bash
cd src/sanctions_screening
python sanctions_api_client.py
```

### Test Sanctions Matcher

```bash
python sanctions_matcher.py
```

### Test Integrated System

```bash
python integrated_screening.py
```

## Cache Management

Sanctions lists are cached locally to reduce API calls:

- **Location**: `data/sanctions_lists/`
- **Files**:
  - `OFAC_SDN_raw.xml` - OFAC SDN cache
  - `UN_CONSOLIDATED_raw.xml` - UN cache
  - `EU_SANCTIONS_raw.xml` - EU cache
  - `master_sanctions_list.csv` - Combined list

- **Refresh**: Automatically refreshes after `cache_hours` expires
- **Force Refresh**: Use `force_refresh=True` to download immediately

## Error Handling

The system handles API failures gracefully:

1. **First attempt**: Download from API
2. **On failure**: Use cached file (even if expired)
3. **Fallback**: Use static CSV file if configured

```python
# Example with fallback
try:
    matcher.load_sanctions_list()  # Try API
except Exception as e:
    print(f"API failed: {e}")
    matcher.load_sanctions_list('fallback.csv')  # Use fallback
```

## Performance

- **First run**: 2-5 minutes (downloads all lists)
- **Cached runs**: <10 seconds (uses local cache)
- **Single check**: <100ms (exact match)
- **Fuzzy matching**: <500ms per entity

## Best Practices

1. **Daily Updates**: Set `cache_hours=24` for daily automatic updates
2. **Fallback File**: Keep a recent CSV file as backup
3. **Monitor Logs**: Check for API failures or outdated caches
4. **Test Matches**: Regularly test with known sanctioned entities
5. **Review Thresholds**: Adjust fuzzy matching thresholds based on false positive rate

## Troubleshooting

### Issue: API Download Fails

**Solution**: Check internet connection, try force refresh:
```python
matcher.load_sanctions_list(force_refresh=True)
```

### Issue: Too Many False Positives

**Solution**: Increase fuzzy match threshold:
```python
matcher = SanctionsMatcher(fuzzy_match_threshold=90)
```

### Issue: Missing Matches

**Solution**: Lower fuzzy match threshold:
```python
matcher = SanctionsMatcher(fuzzy_match_threshold=80)
```

### Issue: Cache Not Updating

**Solution**: Delete cache files or force refresh:
```bash
rm data/sanctions_lists/*_raw.xml
```

## License & Compliance

- **Data Sources**: Official government sanctions lists (public domain)
- **Usage**: For AML/CFT compliance purposes
- **Updates**: User is responsible for ensuring lists are current
- **Liability**: This is a screening tool; final decisions require human review

## Support

For issues or questions:
1. Check this README
2. Review configuration in `config/sanctions_config.py`
3. Test with example scripts
4. Check logs in `logs/sanctions_screening.log`
