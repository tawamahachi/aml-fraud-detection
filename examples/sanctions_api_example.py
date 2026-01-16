"""
Example: Using Sanctions API to Screen Transactions
Demonstrates how to use the real-time API-based sanctions screening
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent / 'src'))

from sanctions_screening.sanctions_matcher import SanctionsMatcher
from sanctions_screening.sanctions_api_client import SanctionsAPIClient


def example_1_fetch_api_lists():
    """Example 1: Fetch sanctions lists from APIs"""
    print("\n" + "="*70)
    print("EXAMPLE 1: Fetching Sanctions Lists from APIs")
    print("="*70)

    # Initialize API client
    client = SanctionsAPIClient(
        cache_dir='../data/sanctions_lists',
        cache_hours=24  # Cache for 24 hours
    )

    # Show available sources
    print("\n📋 Available Sources:")
    for source, info in client.get_source_info().items():
        print(f"   - {source}: {info['name']} ({info['country']})")

    # Fetch all lists (this may take a few minutes on first run)
    print("\n⏳ Fetching sanctions lists (this may take a few minutes)...")
    print("Note: Subsequent runs will use cached data\n")

    try:
        sanctions_df = client.fetch_all_lists(force_refresh=False)

        print("\n📊 Sanctions Lists Summary:")
        print(f"   Total Entries: {len(sanctions_df)}")
        print(f"   Individuals: {(sanctions_df['entity_type'] == 'Individual').sum()}")
        print(f"   Entities: {(sanctions_df['entity_type'] == 'Entity').sum()}")
        print(f"   Sources: {sanctions_df['list_name'].nunique()}")

        print("\n📄 Sample Entries:")
        print(sanctions_df[['name', 'entity_type', 'list_name', 'nationality']].head(10))

    except Exception as e:
        print(f"\n❌ Error: {str(e)}")
        print("Note: This is normal if you don't have internet connection.")
        print("The system will use cached data if available.")


def example_2_basic_screening():
    """Example 2: Basic sanctions screening with API"""
    print("\n" + "="*70)
    print("EXAMPLE 2: Basic Sanctions Screening")
    print("="*70)

    # Initialize matcher with API mode
    matcher = SanctionsMatcher(
        use_api=True,                # Use API to fetch lists
        cache_hours=24,              # Cache for 24 hours
        fuzzy_match_threshold=85     # 85% similarity minimum
    )

    # Load sanctions lists (uses API)
    print("\n⏳ Loading sanctions lists...")
    try:
        matcher.load_sanctions_list()
    except Exception as e:
        print(f"⚠️  API load failed, using fallback: {e}")
        matcher.load_sanctions_list('../data/sanctions_lists/master_sanctions_list.csv')

    # Test cases
    test_names = [
        "John Smith",           # Should not match (clean)
        "Vladimir Putin",       # Might match (high-profile)
        "Kim Jong Un",          # Might match (sanctioned leader)
        "Muhammad Ali"          # Should not match (clean)
    ]

    print("\n🔍 Screening Test Names:")
    for name in test_names:
        result = matcher.check_entity(name)

        status = "⚠️  MATCH" if result['is_match'] else "✅ CLEAR"
        print(f"\n{status}: {name}")
        print(f"   Match Type: {result['match_type']}")
        print(f"   Confidence: {result['confidence']}%")

        if result['is_match']:
            print(f"   Matched Name: {result.get('matched_name', 'N/A')}")
            print(f"   List: {result.get('list_name', 'N/A')}")
            print(f"   Program: {result.get('program', 'N/A')}")


def example_3_transaction_screening():
    """Example 3: Screen a complete transaction"""
    print("\n" + "="*70)
    print("EXAMPLE 3: Transaction Screening")
    print("="*70)

    # Initialize matcher
    matcher = SanctionsMatcher(use_api=True, cache_hours=24)

    # Load sanctions lists
    print("\n⏳ Loading sanctions lists...")
    try:
        matcher.load_sanctions_list()
    except:
        print("Using cached data...")

    # Test transactions
    transactions = [
        {
            'sender': 'Alice Johnson',
            'receiver': 'Bob Williams',
            'sender_country': 'US',
            'receiver_country': 'GB',
            'amount': 1000
        },
        {
            'sender': 'John Doe',
            'receiver': 'Suspicious Trading Ltd',
            'sender_country': 'US',
            'receiver_country': 'IR',  # Iran - high risk
            'amount': 50000
        }
    ]

    for i, txn in enumerate(transactions, 1):
        print(f"\n{'='*70}")
        print(f"Transaction {i}")
        print(f"{'='*70}")
        print(f"Sender: {txn['sender']} ({txn['sender_country']})")
        print(f"Receiver: {txn['receiver']} ({txn['receiver_country']})")
        print(f"Amount: ${txn['amount']:,.2f}")

        # Check both parties
        result = matcher.check_transaction(
            sender_name=txn['sender'],
            receiver_name=txn['receiver'],
            sender_country=txn['sender_country'],
            receiver_country=txn['receiver_country']
        )

        print(f"\n📋 Screening Result:")
        print(f"   Sanctioned: {'YES ⚠️' if result['transaction_sanctioned'] else 'NO ✅'}")
        print(f"   Risk Level: {result['risk_level']}")
        print(f"   Overall Confidence: {result['overall_confidence']}%")

        print(f"\n   Sender Check:")
        print(f"      Match: {'YES' if result['sender_check']['is_match'] else 'NO'}")
        print(f"      Type: {result['sender_check']['match_type']}")

        print(f"\n   Receiver Check:")
        print(f"      Match: {'YES' if result['receiver_check']['is_match'] else 'NO'}")
        print(f"      Type: {result['receiver_check']['match_type']}")

        if result['transaction_sanctioned']:
            print(f"\n   ⚠️  ACTIONS REQUIRED:")
            print(f"      - Block transaction immediately")
            print(f"      - File Suspicious Activity Report (SAR)")
            print(f"      - Notify compliance officer")


def example_4_force_refresh():
    """Example 4: Force refresh sanctions lists"""
    print("\n" + "="*70)
    print("EXAMPLE 4: Force Refresh Sanctions Lists")
    print("="*70)

    matcher = SanctionsMatcher(use_api=True)

    print("\n🔄 Forcing fresh download from all API sources...")
    print("This will bypass cache and download latest data.\n")

    try:
        matcher.load_sanctions_list(force_refresh=True)
        print("\n✅ Successfully refreshed sanctions lists!")

    except Exception as e:
        print(f"\n❌ Refresh failed: {e}")


def example_5_file_mode():
    """Example 5: Using static CSV file instead of API"""
    print("\n" + "="*70)
    print("EXAMPLE 5: Using Static CSV File (No API)")
    print("="*70)

    # Initialize in file mode (no API)
    matcher = SanctionsMatcher(
        use_api=False,  # Disable API
        fuzzy_match_threshold=85
    )

    # Load from CSV file
    print("\n📂 Loading from CSV file...")
    try:
        matcher.load_sanctions_list('../data/sanctions_lists/master_sanctions_list.csv')

        # Test screening
        result = matcher.check_entity("Test Name")
        print(f"\n✅ Screening working with static file")
        print(f"   Lists loaded: {len(matcher.sanctions_list)} entries")

    except Exception as e:
        print(f"\n❌ Error: {e}")


if __name__ == "__main__":
    print("\n" + "="*70)
    print("SANCTIONS API SCREENING - EXAMPLES")
    print("="*70)

    print("\nSelect an example to run:")
    print("1. Fetch sanctions lists from APIs")
    print("2. Basic sanctions screening")
    print("3. Transaction screening")
    print("4. Force refresh lists")
    print("5. Use static CSV file (no API)")
    print("6. Run all examples")

    choice = input("\nEnter choice (1-6): ").strip()

    examples = {
        '1': example_1_fetch_api_lists,
        '2': example_2_basic_screening,
        '3': example_3_transaction_screening,
        '4': example_4_force_refresh,
        '5': example_5_file_mode,
    }

    if choice == '6':
        # Run all examples
        for func in examples.values():
            func()
            print("\n" + "="*70 + "\n")
    elif choice in examples:
        examples[choice]()
    else:
        print("Invalid choice")

    print("\n✅ Examples complete!")
