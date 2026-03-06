"""
Sanctions Screening Configuration
Central configuration for sanctions API settings
"""

import os
from pathlib import Path

# Base paths
BASE_DIR = Path(__file__).parent.parent
DATA_DIR = BASE_DIR / 'data'
SANCTIONS_DIR = DATA_DIR / 'sanctions_lists'

# Ensure directories exist
SANCTIONS_DIR.mkdir(parents=True, exist_ok=True)

# API Settings
SANCTIONS_CONFIG = {
    # Mode selection
    'use_api': True,  # True = fetch from APIs, False = use local CSV file

    # Cache settings
    'cache_dir': str(SANCTIONS_DIR),
    'cache_hours': 24,  # Hours before cache expires (24 = daily update)

    # Fallback file (used when use_api=False or API fails)
    'fallback_file': str(SANCTIONS_DIR / 'master_sanctions_list.csv'),

    # Matching thresholds
    'exact_match_threshold': 100,
    'fuzzy_match_threshold': 85,
    'phonetic_match_threshold': 80,

    # Data sources to use (can be disabled individually)
    'enabled_sources': [
        # ── Aggregated (OpenSanctions – 80+ datasets in one) ──
        'OPENSANCTIONS',      # OpenSanctions.org consolidated dataset
        # ── Global / International ──
        'OFAC_SDN',           # US Treasury OFAC SDN List
        'OFAC_CONSOLIDATED',  # US Treasury Consolidated List
        'UN_CONSOLIDATED',    # UN Security Council List
        'EU_SANCTIONS',       # EU Financial Sanctions
        'UK_HMT',             # UK HM Treasury Consolidated List
        'CH_SECO',            # Swiss SECO Sanctions
        'INTERPOL_RED',       # Interpol Red Notices
        # ── Regional: Asia-Pacific ──
        'AU_DFAT',            # Australia DFAT Consolidated List
        # ── Regional: Americas ──
        'CA_OSFI',            # Canada OSFI Consolidated List
        # ── Regional: Africa ──
        'ZW_SANCTIONS',       # RBZ / ZIMRA Sanctions (Zimbabwe)
        'SADC_WATCHLIST',     # Southern African Dev. Community
        'AU_PEP',             # African Union PEP & Sanctions
        'COMESA_WATCHLIST',   # Common Market for Eastern & Southern Africa
    ],

    # Auto-refresh settings
    'auto_refresh_on_startup': False,  # Force refresh when system starts
    'force_refresh_days': 7,           # Force full refresh every N days

    # Network settings
    'timeout_seconds': 30,
    'max_retries': 3,
    'retry_delay_seconds': 5,
}

# Risk level configuration
RISK_LEVELS = {
    'CRITICAL': {
        'min_confidence': 95,
        'actions': [
            'Block transaction immediately',
            'File STR (Suspicious Transaction Report) with RBZ FIU',
            'Notify Zimbabwe Republic Police (ZRP)',
            'Freeze related accounts',
            'Report to ZIMRA for tax compliance review'
        ]
    },
    'HIGH': {
        'min_confidence': 85,
        'actions': [
            'Hold transaction for Tier 2 review',
            'Conduct enhanced due diligence (EDD)',
            'Request additional KYC documentation',
            'Notify RBZ Financial Intelligence Unit'
        ]
    },
    'MEDIUM': {
        'min_confidence': 70,
        'actions': [
            'Flag for Tier 1 review',
            'Monitor customer activity (48 hours)',
            'Cross-reference with ZIMRA records'
        ]
    },
    'LOW': {
        'min_confidence': 0,
        'actions': [
            'Standard screening only'
        ]
    }
}

# Screening rules
SCREENING_RULES = {
    # Always screen transactions to these countries
    'high_risk_countries': ['IR', 'KP', 'SY', 'CU', 'VE', 'AF', 'YE'],

    # Always screen transactions above this amount (USD)
    'high_value_threshold': 5000,

    # Screen all fraud-flagged transactions
    'screen_fraud_flagged': True,

    # Screen all cross-border transactions
    'screen_cross_border': True,
}

# Logging configuration
LOGGING_CONFIG = {
    'log_level': 'INFO',
    'log_file': str(BASE_DIR / 'logs' / 'sanctions_screening.log'),
    'log_format': '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
}


def get_config():
    """Get the current configuration"""
    return SANCTIONS_CONFIG.copy()


def update_config(**kwargs):
    """Update configuration settings"""
    global SANCTIONS_CONFIG
    SANCTIONS_CONFIG.update(kwargs)


def reset_config():
    """Reset configuration to defaults"""
    global SANCTIONS_CONFIG
    SANCTIONS_CONFIG = {
        'use_api': True,
        'cache_dir': str(SANCTIONS_DIR),
        'cache_hours': 24,
        'fallback_file': str(SANCTIONS_DIR / 'master_sanctions_list.csv'),
        'exact_match_threshold': 100,
        'fuzzy_match_threshold': 85,
        'phonetic_match_threshold': 80,
        'enabled_sources': [
            'OPENSANCTIONS',
            'OFAC_SDN',
            'OFAC_CONSOLIDATED',
            'UN_CONSOLIDATED',
            'EU_SANCTIONS',
            'UK_HMT',
            'CH_SECO',
            'INTERPOL_RED',
            'AU_DFAT',
            'CA_OSFI',
            'ZW_SANCTIONS',
            'SADC_WATCHLIST',
            'AU_PEP',
            'COMESA_WATCHLIST',
        ],
        'auto_refresh_on_startup': False,
        'force_refresh_days': 7,
        'timeout_seconds': 30,
        'max_retries': 3,
        'retry_delay_seconds': 5,
    }


# Environment variable overrides
if os.getenv('SANCTIONS_USE_API'):
    SANCTIONS_CONFIG['use_api'] = os.getenv('SANCTIONS_USE_API').lower() == 'true'

if os.getenv('SANCTIONS_CACHE_HOURS'):
    SANCTIONS_CONFIG['cache_hours'] = int(os.getenv('SANCTIONS_CACHE_HOURS'))

if os.getenv('SANCTIONS_CACHE_DIR'):
    SANCTIONS_CONFIG['cache_dir'] = os.getenv('SANCTIONS_CACHE_DIR')


if __name__ == "__main__":
    print("\n" + "="*70)
    print("SANCTIONS CONFIGURATION")
    print("="*70)

    config = get_config()

    print("\n📋 Current Configuration:")
    for key, value in config.items():
        print(f"   {key}: {value}")

    print("\n🎯 Risk Levels:")
    for level, settings in RISK_LEVELS.items():
        print(f"   {level}:")
        print(f"      Min Confidence: {settings['min_confidence']}%")
        print(f"      Actions: {len(settings['actions'])}")

    print("\n🛡️  Screening Rules:")
    for key, value in SCREENING_RULES.items():
        print(f"   {key}: {value}")
