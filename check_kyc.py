import sys
sys.path.insert(0, 'src')
from api.database import SessionLocal, Customer, Transaction

db = SessionLocal()

# Check if CUST000028 specifically exists
c = db.query(Customer).filter(Customer.customer_id == "CUST000028").first()
print(f"CUST000028 in Customer table: {c is not None}")
if c:
    print(f"  kyc_status: {c.kyc_status}, full_name: {c.full_name}")

# Find ALL customer IDs that appear as senders in transactions but have NO Customer record
from sqlalchemy import func
txn_sender_ids = set(r[0] for r in db.query(Transaction.customer_id).distinct().all() if r[0])
txn_receiver_ids = set(r[0] for r in db.query(Transaction.receiver_id).distinct().all() if r[0])
cust_ids = set(r[0] for r in db.query(Customer.customer_id).all() if r[0])

# All account node IDs that could appear in the graph
all_graph_ids = txn_sender_ids | txn_receiver_ids
missing_kyc = all_graph_ids - cust_ids

print(f"\nTotal unique sender IDs in transactions:   {len(txn_sender_ids)}")
print(f"Total unique receiver IDs in transactions: {len(txn_receiver_ids)}")
print(f"Total Customer records with KYC:           {len(cust_ids)}")
print(f"\nGraph node IDs with NO KYC profile:        {len(missing_kyc)}")
if missing_kyc:
    print("Sample (first 15):")
    for cid in sorted(missing_kyc)[:15]:
        print(f"  {cid}")

db.close()
