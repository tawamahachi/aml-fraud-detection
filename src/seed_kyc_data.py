"""
seed_kyc_data.py — Populate KYC/KYB profiles for all existing customer accounts.

Generates realistic Zimbabwean KYC data (names, ID numbers, addresses, etc.)
for every unique customer_id found in the transactions table.
Also seeds 10 corporate companies with UBOs to demonstrate KYB functionality.

Run once:
    python src/seed_kyc_data.py
"""

import sys
import uuid
import random
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from api.database import SessionLocal, Transaction, Customer, Company, UltimateBeneficialOwner

# ── Realistic Zimbabwean data pools ──────────────────────────────────────────

FIRST_NAMES = [
    "Tawanda", "Chiedza", "Farai", "Rutendo", "Tinashe", "Nyasha", "Simba",
    "Rudo", "Tatenda", "Takudzwa", "Munashe", "Tariro", "Kudzai", "Tendai",
    "Blessing", "Tapiwa", "Nhamo", "Chenai", "Makanaka", "Zvenyika",
    "Itai", "Yeukai", "Panashe", "Kudakwashe", "Tinotenda", "Nomore",
    "Gamuchirai", "Tapiwanashe", "Vimbai", "Munyaradzi",
]

LAST_NAMES = [
    "Moyo", "Ncube", "Dube", "Ndlovu", "Mpofu", "Sibanda", "Nkomo", "Phiri",
    "Chikwanda", "Mutasa", "Gumbo", "Mhuri", "Chigumba", "Zvobgo", "Biti",
    "Makoni", "Muzenda", "Chidhakwa", "Marongedze", "Madzivire",
    "Hungwe", "Murambinda", "Chirwa", "Chipunza", "Mwangi",
]

CITIES = ["Harare", "Bulawayo", "Mutare", "Gweru", "Kwekwe", "Masvingo", "Chinhoyi", "Bindura"]
PROVINCES = ["Harare", "Bulawayo", "Manicaland", "Midlands", "Mashonaland West", "Mashonaland East"]

OCCUPATIONS = [
    "Teacher", "Engineer", "Nurse", "Farmer", "Accountant", "Driver",
    "Trader", "Civil Servant", "Mechanic", "Business Owner", "Software Developer",
    "Police Officer", "Doctor", "Lawyer", "Security Guard", "Shop Keeper",
]

SOURCES_OF_FUNDS = ["SALARY", "BUSINESS", "INVESTMENT", "RENTAL", "PENSION"]

RISK_WEIGHTS = ["low"] * 55 + ["medium"] * 30 + ["high"] * 12 + ["critical"] * 3
KYC_STATUSES = ["complete"] * 60 + ["in_review"] * 25 + ["pending"] * 15

ID_TYPES = ["NATIONAL_ID", "PASSPORT", "DRIVERS_LICENSE"]

# 10 corporate entities to seed
COMPANIES_DATA = [
    {"name": "Mbare Trading (Pvt) Ltd",       "type": "LLC",         "industry": "5211", "desc": "Retail Trade"},
    {"name": "Zimbabwe Agro Exports Ltd",      "type": "PLC",         "industry": "0111", "desc": "Crop Production"},
    {"name": "Harare Property Investments",    "type": "LLC",         "industry": "6512", "desc": "Real Estate Leasing"},
    {"name": "Sunrise Money Transfer (Pvt)",   "type": "LLC",         "industry": "6099", "desc": "Money Transfer Services"},
    {"name": "Zim Logistics & Freight",        "type": "LLC",         "industry": "4731", "desc": "Freight Transportation"},
    {"name": "Bulawayo Steel Works Ltd",       "type": "PLC",         "industry": "3312", "desc": "Steel Manufacturing"},
    {"name": "Marondera Dairy Cooperative",   "type": "COOPERATIVE", "industry": "0241", "desc": "Dairy Farming"},
    {"name": "Victoria Falls Tourism Trust",   "type": "TRUST",       "industry": "7011", "desc": "Hotels & Hospitality"},
    {"name": "Tech Ventures Zimbabwe",         "type": "LLC",         "industry": "7372", "desc": "Software Development"},
    {"name": "AfroCare Health Foundation",     "type": "NGO",         "industry": "8099", "desc": "Health Services"},
]


def random_national_id():
    """Generate a fake Zimbabwean national ID (format: NN-NNNNNNA-NN)."""
    return f"{random.randint(10,79)}-{random.randint(100000,999999)}{random.choice('ABCDEFGH')}{random.randint(10,99)}"


def random_dob(min_age=18, max_age=75):
    days_back = random.randint(min_age * 365, max_age * 365)
    return datetime.utcnow() - timedelta(days=days_back)


def random_account_age():
    return random.randint(30, 2190)  # 1 month to 6 years


def seed(db):
    # ── 1. Individual KYC for all existing customer IDs ────────────────────────
    existing_ids = {c.customer_id for c in db.query(Customer.customer_id).all()}

    # Get all unique customer IDs from transactions
    txn_rows = db.query(Transaction.customer_id, Transaction.sender_country).all()
    seen = set()
    customers_to_create = []
    for row in txn_rows:
        cid = row.customer_id
        if cid and cid not in seen and cid not in existing_ids:
            seen.add(cid)
            customers_to_create.append((cid, row.sender_country or "ZWE"))

    # Also pull any pure-graph nodes from Neo4j (e.g. the ACC-xxx nodes from init_graph_db)
    try:
        from fraud_detection.graph_db import _get_driver
        driver = _get_driver()
        if driver:
            with driver.session() as session:
                res = session.run("MATCH (a:Account) RETURN a.id as id, a.country as country")
                for r in res:
                    cid = r["id"]
                    if cid and cid not in seen and cid not in existing_ids:
                        seen.add(cid)
                        customers_to_create.append((cid, r.get("country") or "ZWE"))
    except Exception as e:
        print(f"Warning: Could not fetch graph nodes from Neo4j: {e}")

    print(f"Found {len(customers_to_create)} customer IDs with no KYC profile.")

    created = 0
    for customer_id, country in customers_to_create:
        first  = random.choice(FIRST_NAMES)
        last   = random.choice(LAST_NAMES)
        dob    = random_dob()
        age_days = random_account_age()
        risk   = random.choice(RISK_WEIGHTS)
        kyc_st = random.choice(KYC_STATUSES)
        source = random.choice(SOURCES_OF_FUNDS)
        occ    = random.choice(OCCUPATIONS)
        city   = random.choice(CITIES)
        prov   = random.choice(PROVINCES)
        income = round(random.uniform(200, 5000), 2)
        is_pep = random.random() < 0.03  # 3% PEP rate

        # Assign risk scores
        risk_score_map = {"low": random.uniform(5, 30), "medium": random.uniform(31, 60),
                          "high": random.uniform(61, 85), "critical": random.uniform(86, 99)}
        risk_score = round(risk_score_map[risk], 1)

        # KYC tier based on risk
        kyc_tier = 1 if risk == "low" else (2 if risk == "medium" else 3)

        # Build risk reasons
        risk_reasons = []
        if is_pep:          risk_reasons.append("politically_exposed_person")
        if risk == "high":  risk_reasons.append("high_volume_transactions")
        if risk == "critical": risk_reasons.extend(["high_volume_transactions", "unusual_pattern"])
        if source == "INVESTMENT": risk_reasons.append("complex_source_of_funds")

        customer = Customer(
            customer_id=customer_id,
            full_name=f"{first} {last}",
            date_of_birth=dob,
            gender=random.choice(["M", "F"]),
            nationality="ZWE",
            email=f"{first.lower()}.{last.lower()}{random.randint(1,99)}@example.co.zw",
            phone_number=f"+2637{random.randint(10000000,99999999)}",
            id_type=random.choice(ID_TYPES),
            id_number=random_national_id(),
            id_expiry_date=datetime.utcnow() + timedelta(days=random.randint(180, 1825)),
            id_issuing_country="ZWE",
            street_address=f"{random.randint(1,200)} {random.choice(['Main', 'High', 'Park', 'Market', 'Church'])} St",
            city=city,
            province=prov,
            country="ZWE",
            postal_code=str(random.randint(100, 999)),
            occupation=occ,
            employer_name=f"{last} Enterprises" if source == "BUSINESS" else None,
            source_of_funds=source,
            estimated_monthly_income_usd=income,
            is_pep=is_pep,
            pep_details="Holds local government position" if is_pep else None,
            kyc_status=kyc_st,
            kyc_tier=kyc_tier,
            kyc_approved_at=datetime.utcnow() - timedelta(days=random.randint(1, 365)) if kyc_st == "complete" else None,
            kyc_expires_at=datetime.utcnow() + timedelta(days=365) if kyc_st == "complete" else None,
            risk_rating=risk,
            risk_score=risk_score,
            risk_reasons=risk_reasons if risk_reasons else None,
            account_age_days=age_days,
        )
        db.add(customer)
        created += 1

        if created % 20 == 0:
            db.flush()
            print(f"  ... {created} KYC profiles created")

    db.commit()
    print(f"[OK] {created} individual KYC profiles seeded.")

    # ── 2. Corporate KYB companies ─────────────────────────────────────────────
    print("\nSeeding corporate KYB records...")
    comp_created = 0
    for i, cd in enumerate(COMPANIES_DATA):
        comp_id = f"COMP-{str(i+1).zfill(4)}"
        if db.query(Company).filter(Company.company_id == comp_id).first():
            continue

        inc_date = datetime.utcnow() - timedelta(days=random.randint(365, 5000))
        company = Company(
            company_id=comp_id,
            legal_name=cd["name"],
            company_type=cd["type"],
            registration_number=f"{random.randint(1000,9999)}/{inc_date.year}",
            date_of_incorporation=inc_date,
            country_of_incorporation="ZWE",
            registered_address=f"{random.randint(1,50)} Rotten Row, Harare, Zimbabwe",
            operating_address=f"{random.randint(1,50)} {random.choice(CITIES)} CBD",
            email=f"info@{cd['name'].lower().replace(' ','').replace('(pvt)','')[:15]}.co.zw",
            phone_number=f"+2634{random.randint(100000,999999)}",
            industry_code=cd["industry"],
            industry_description=cd["desc"],
            business_description=f"{cd['name']} operates in the {cd['desc'].lower()} sector in Zimbabwe.",
            annual_revenue_usd=round(random.uniform(50000, 5000000), 2),
            estimated_monthly_volume_usd=round(random.uniform(5000, 200000), 2),
            source_of_funds=random.choice(["BUSINESS", "TRADE"]),
            has_physical_presence=True,
            num_employees=random.randint(2, 500),
            kyb_status=random.choice(["complete", "complete", "in_review"]),
            kyb_tier=random.randint(1, 3),
            risk_rating=random.choice(["low", "medium", "medium", "high"]),
            risk_score=round(random.uniform(10, 75), 1),
        )
        if company.kyb_status == "complete":
            company.kyb_approved_at = datetime.utcnow() - timedelta(days=random.randint(1, 180))
        db.add(company)
        comp_created += 1

        # Seed 1-3 UBOs per company
        num_ubos = random.randint(1, 3)
        for j in range(num_ubos):
            first = random.choice(FIRST_NAMES)
            last  = random.choice(LAST_NAMES)
            is_pep = random.random() < 0.05
            ubo = UltimateBeneficialOwner(
                ubo_id=f"UBO-{uuid.uuid4().hex[:8].upper()}",
                company_id=comp_id,
                full_name=f"{first} {last}",
                date_of_birth=random_dob(30, 70),
                nationality="ZWE",
                country_of_residence="ZWE",
                id_type="NATIONAL_ID",
                id_number=random_national_id(),
                id_expiry_date=datetime.utcnow() + timedelta(days=random.randint(180, 1825)),
                ownership_percentage=round(random.uniform(25, 60), 1),
                control_type=random.choice(["DIRECT", "INDIRECT", "VOTING"]),
                role_title=random.choice(["Director", "CEO", "Shareholder", "Managing Director"]),
                is_pep=is_pep,
                pep_details="Senior government official" if is_pep else None,
                verification_status="verified" if company.kyb_status == "complete" else "pending",
                verified_at=datetime.utcnow() - timedelta(days=30) if company.kyb_status == "complete" else None,
            )
            if is_pep:
                company.has_pep_connection = True
            db.add(ubo)

    db.commit()
    print(f"[OK] {comp_created} companies and their UBOs seeded.")


if __name__ == "__main__":
    print("=== AML Sentinel — KYC/KYB Seed Script ===\n")
    db = SessionLocal()
    try:
        seed(db)
    finally:
        db.close()

    print("\n=== Seed Complete ===")
