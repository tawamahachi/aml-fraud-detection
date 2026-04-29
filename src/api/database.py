import os
import uuid
from datetime import datetime
from pathlib import Path

from passlib.context import CryptContext
from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    create_engine,
)
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker

_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Database setup - use absolute path
BASE_DIR = Path(__file__).resolve().parent.parent.parent
DB_PATH = BASE_DIR / "data" / "aml_system.db"
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DB_PATH}")

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if "sqlite" in DATABASE_URL else {},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

# ─── Auth / IAM tables ────────────────────────────────────────────────────────


class User(Base):
    """System users — every human who interacts with the AML platform."""

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String, unique=True, index=True, nullable=False)
    username = Column(String, unique=True, index=True, nullable=False)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)

    # SUPER_ADMIN | SENIOR_INVESTIGATOR | ANALYST
    role = Column(String, nullable=False, default="ANALYST")

    is_active = Column(Boolean, default=True, nullable=False)

    # Forces a password change on next login (set True for new accounts)
    must_change_password = Column(Boolean, default=True, nullable=False)

    # Who created this account (user_id of the admin, or "system" for seed)
    created_by = Column(String, default="system")

    last_login_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AuditLog(Base):
    """Immutable, append-only record of every sensitive action in the system."""

    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    log_id = Column(String, unique=True, index=True, nullable=False)

    # Who did it
    actor_user_id = Column(String, index=True, nullable=False)
    actor_username = Column(String, nullable=False)
    actor_role = Column(String, nullable=False)

    # What they did — e.g. LOGIN, LOGOUT, TRANSACTION_APPROVED, USER_CREATED …
    action = Column(String, nullable=False, index=True)

    # What was affected
    target_type = Column(String, nullable=True)  # "Transaction" | "User" | "Alert" …
    target_id = Column(String, nullable=True)

    # Free-form JSON: old_value / new_value / extra context
    details = Column(JSON, nullable=True)

    ip_address = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


# ─── Core AML tables ──────────────────────────────────────────────────────────


class Transaction(Base):
    """Transaction records"""

    __tablename__ = "transactions"

    id = Column(Integer, primary_key=True, index=True)
    transaction_id = Column(String, unique=True, index=True)
    timestamp = Column(DateTime, default=datetime.utcnow)
    customer_id = Column(String, index=True)
    amount = Column(Float)
    currency = Column(String, default="USD")
    transaction_type = Column(String)
    sender_country = Column(String)
    receiver_country = Column(String)

    # Screening results
    is_fraud = Column(Boolean, default=False)
    fraud_confidence = Column(Float, default=0.0)
    fraud_risk_level = Column(String, default="LOW")

    is_sanctioned = Column(Boolean, default=False)
    sanctions_confidence = Column(Float, default=0.0)

    overall_risk_level = Column(String, default="LOW")
    is_blocked = Column(Boolean, default=False)
    is_flagged = Column(Boolean, default=False)

    # Full results (JSON)
    fraud_details = Column(JSON)
    sanctions_details = Column(JSON)

    # Processing info
    processed_at = Column(DateTime, default=datetime.utcnow)
    processed_by = Column(String, default="system")

    created_at = Column(DateTime, default=datetime.utcnow)


class Alert(Base):
    """Alert records for flagged transactions"""

    __tablename__ = "alerts"

    id = Column(Integer, primary_key=True, index=True)
    alert_id = Column(String, unique=True, index=True)
    transaction_id = Column(String, index=True)

    alert_type = Column(String)  # FRAUD, SANCTIONS, BOTH
    risk_level = Column(String)  # LOW, MEDIUM, HIGH, CRITICAL

    title = Column(String)
    description = Column(Text)

    # Status
    status = Column(
        String, default="OPEN"
    )  # OPEN, INVESTIGATING, CLOSED, FALSE_POSITIVE
    priority = Column(Integer, default=1)  # 1-5

    assigned_to = Column(String)

    # Actions taken
    actions_required = Column(JSON)
    actions_taken = Column(JSON)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    closed_at = Column(DateTime, nullable=True)

    # Investigation notes
    notes = Column(Text)


class FeedbackEntry(Base):
    """Analyst decisions stored as labelled rows for model retraining."""

    __tablename__ = "feedback_entries"

    id = Column(Integer, primary_key=True, index=True)
    transaction_id = Column(String, index=True)
    customer_id = Column(String, index=True)
    label = Column(Integer)  # 0 = legitimate, 1 = fraud
    lgb_probability = Column(Float, default=0.0)
    iso_score = Column(Float, default=0.0)
    amount = Column(Float, default=0.0)
    reviewed_by = Column(String)
    reason = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class CustomerCooldown(Base):
    """Suppress rule-based anomaly flagging for recently-approved customers."""

    __tablename__ = "customer_cooldowns"

    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(String, index=True)
    expires_at = Column(DateTime)
    reason = Column(Text, nullable=True)
    reviewed_by = Column(String, default="system")
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class Customer(Base):
    """
    Retail / individual customer profile (KYC — Know Your Customer).

    Stores the full due-diligence data required under FATF Recommendation 10
    and RBZ AML/CFT Guidelines 2023.
    """

    __tablename__ = "customers"

    id          = Column(Integer, primary_key=True, index=True)
    customer_id = Column(String, unique=True, index=True, nullable=False)

    # ── Identity ─────────────────────────────────────────────────────────────
    full_name       = Column(String, nullable=False)
    date_of_birth   = Column(DateTime, nullable=True)
    gender          = Column(String(10), nullable=True)           # M | F | Other
    nationality     = Column(String(3), nullable=True)            # ISO-3166-1 alpha-3
    email           = Column(String, nullable=True)
    phone_number    = Column(String, nullable=True)

    # ── ID Documents ─────────────────────────────────────────────────────────
    id_type         = Column(String, nullable=True)   # NATIONAL_ID | PASSPORT | DRIVERS_LICENSE
    id_number       = Column(String, nullable=True)   # stored hashed in prod — plain text only for demo
    id_issue_date   = Column(DateTime, nullable=True)
    id_expiry_date  = Column(DateTime, nullable=True)
    id_issuing_country = Column(String(3), nullable=True)

    # ── Address ──────────────────────────────────────────────────────────────
    street_address  = Column(String, nullable=True)
    city            = Column(String, nullable=True)
    province        = Column(String, nullable=True)
    country         = Column(String(3), nullable=True)            # ISO-3166-1 alpha-3
    postal_code     = Column(String, nullable=True)

    # ── Employment & Source of Funds (FATF R.10) ─────────────────────────────
    occupation      = Column(String, nullable=True)
    employer_name   = Column(String, nullable=True)
    source_of_funds = Column(String, nullable=True)               # SALARY | BUSINESS | INVESTMENT | OTHER
    estimated_monthly_income_usd = Column(Float, nullable=True)

    # ── PEP / Adverse Media Flags ────────────────────────────────────────────
    is_pep          = Column(Boolean, default=False)              # Politically Exposed Person
    pep_details     = Column(Text, nullable=True)
    is_adverse_media = Column(Boolean, default=False)
    adverse_media_notes = Column(Text, nullable=True)

    # ── KYC Compliance ───────────────────────────────────────────────────────
    kyc_status      = Column(String, default="pending")   # pending | in_review | complete | rejected | expired
    kyc_tier        = Column(Integer, default=1)          # 1=Basic, 2=Enhanced, 3=Full EDD
    kyc_reviewed_by = Column(String, nullable=True)       # user_id of analyst who approved
    kyc_approved_at = Column(DateTime, nullable=True)
    kyc_expires_at  = Column(DateTime, nullable=True)     # periodic re-verification date
    kyc_rejection_reason = Column(Text, nullable=True)

    # ── Risk Classification ──────────────────────────────────────────────────
    risk_rating     = Column(String, default="medium")    # low | medium | high | critical
    risk_score      = Column(Float, default=0.0)          # 0.0 – 100.0
    risk_reasons    = Column(JSON, nullable=True)          # list of contributing factors
    account_age_days = Column(Integer, default=0)

    # ── Linked Company (optional) ─────────────────────────────────────────────
    # customer can be an authorised signatory for a corporate account
    linked_company_id = Column(String, nullable=True, index=True)

    # ── Statistics ───────────────────────────────────────────────────────────
    total_transactions        = Column(Integer, default=0)
    total_flagged_transactions = Column(Integer, default=0)
    total_blocked_transactions = Column(Integer, default=0)

    # ── Timestamps ───────────────────────────────────────────────────────────
    created_at          = Column(DateTime, default=datetime.utcnow)
    updated_at          = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    last_transaction_at = Column(DateTime, nullable=True)


# ─── Corporate KYB tables ──────────────────────────────────────────────────────


class Company(Base):
    """
    Corporate entity profile (KYB — Know Your Business).

    Captures the institutional due-diligence data required for corporate
    account-holders: registration, beneficial ownership, and industry codes.
    """

    __tablename__ = "companies"

    id         = Column(Integer, primary_key=True, index=True)
    company_id = Column(String, unique=True, index=True, nullable=False)

    # ── Registration Details ─────────────────────────────────────────────────
    legal_name          = Column(String, nullable=False)
    trading_name        = Column(String, nullable=True)            # "doing business as"
    company_type        = Column(String, nullable=True)            # LLC | PLC | NGO | TRUST | PARTNERSHIP | SOLE_TRADER
    registration_number = Column(String, nullable=True, index=True)
    date_of_incorporation = Column(DateTime, nullable=True)
    country_of_incorporation = Column(String(3), nullable=True)   # ISO-3166-1 alpha-3
    registered_address  = Column(String, nullable=True)
    operating_address   = Column(String, nullable=True)           # may differ from registered

    # ── Contact ──────────────────────────────────────────────────────────────
    email               = Column(String, nullable=True)
    phone_number        = Column(String, nullable=True)
    website             = Column(String, nullable=True)

    # ── Industry Classification ───────────────────────────────────────────────
    industry_code       = Column(String, nullable=True)    # NAICS or SIC code
    industry_description = Column(String, nullable=True)
    business_description = Column(Text, nullable=True)

    # ── Financial Profile ────────────────────────────────────────────────────
    annual_revenue_usd  = Column(Float, nullable=True)
    estimated_monthly_volume_usd = Column(Float, nullable=True)
    source_of_funds     = Column(String, nullable=True)   # TRADE | INVESTMENT | LOANS | OTHER
    tax_id              = Column(String, nullable=True)    # VAT / TIN

    # ── Regulatory Status ────────────────────────────────────────────────────
    is_regulated_entity = Column(Boolean, default=False)   # bank, insurer, etc.
    regulator_name      = Column(String, nullable=True)
    regulator_license   = Column(String, nullable=True)
    is_listed_company   = Column(Boolean, default=False)   # stock exchange listed
    stock_exchange      = Column(String, nullable=True)

    # ── Shell / Holding Company Flags ────────────────────────────────────────
    has_physical_presence = Column(Boolean, default=True)
    num_employees       = Column(Integer, nullable=True)
    is_shell_risk       = Column(Boolean, default=False)   # analyst-flagged as potential shell

    # ── PEP / Sanctions ──────────────────────────────────────────────────────
    is_sanctioned       = Column(Boolean, default=False)
    sanctions_details   = Column(Text, nullable=True)
    has_pep_connection  = Column(Boolean, default=False)   # any director/UBO is a PEP

    # ── KYB Compliance ───────────────────────────────────────────────────────
    kyb_status          = Column(String, default="pending")  # pending | in_review | complete | rejected | expired
    kyb_tier            = Column(Integer, default=1)         # 1=Standard, 2=Enhanced, 3=Full EDD
    kyb_reviewed_by     = Column(String, nullable=True)
    kyb_approved_at     = Column(DateTime, nullable=True)
    kyb_expires_at      = Column(DateTime, nullable=True)
    kyb_rejection_reason = Column(Text, nullable=True)

    # ── Risk Classification ──────────────────────────────────────────────────
    risk_rating         = Column(String, default="medium")   # low | medium | high | critical
    risk_score          = Column(Float, default=0.0)
    risk_reasons        = Column(JSON, nullable=True)

    # ── Statistics ───────────────────────────────────────────────────────────
    total_transactions         = Column(Integer, default=0)
    total_flagged_transactions  = Column(Integer, default=0)
    total_blocked_transactions  = Column(Integer, default=0)

    # ── Timestamps ───────────────────────────────────────────────────────────
    created_at          = Column(DateTime, default=datetime.utcnow)
    updated_at          = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    last_transaction_at = Column(DateTime, nullable=True)


class UltimateBeneficialOwner(Base):
    """
    Ultimate Beneficial Owner (UBO) record.

    FATF Recommendation 24 / RBZ AML Guidelines require identifying every
    natural person who owns or controls ≥ 25% of a company (or a lower
    threshold set by the compliance team).  UBOs are also the key nodes for
    detecting shell-company networks in the Neo4j graph.
    """

    __tablename__ = "ubos"

    id         = Column(Integer, primary_key=True, index=True)
    ubo_id     = Column(String, unique=True, index=True, nullable=False)

    # Which company this UBO belongs to
    company_id = Column(String, nullable=False, index=True)

    # ── Identity (mirrors Customer KYC fields) ────────────────────────────────
    full_name           = Column(String, nullable=False)
    date_of_birth       = Column(DateTime, nullable=True)
    nationality         = Column(String(3), nullable=True)       # ISO-3166-1 alpha-3
    country_of_residence = Column(String(3), nullable=True)
    id_type             = Column(String, nullable=True)          # NATIONAL_ID | PASSPORT
    id_number           = Column(String, nullable=True)
    id_expiry_date      = Column(DateTime, nullable=True)

    # ── Ownership & Control ───────────────────────────────────────────────────
    ownership_percentage = Column(Float, nullable=True)          # e.g. 45.0 for 45%
    control_type         = Column(String, nullable=True)         # DIRECT | INDIRECT | VOTING | BOARD
    role_title           = Column(String, nullable=True)         # CEO | Director | Shareholder | Trustee

    # ── Links to existing Customer record (if UBO also transacts directly) ────
    linked_customer_id   = Column(String, nullable=True, index=True)

    # ── Risk Flags ───────────────────────────────────────────────────────────
    is_pep               = Column(Boolean, default=False)
    pep_details          = Column(Text, nullable=True)
    is_sanctioned        = Column(Boolean, default=False)
    sanctions_details    = Column(Text, nullable=True)
    is_adverse_media     = Column(Boolean, default=False)

    # ── Verification Status ──────────────────────────────────────────────────
    verification_status  = Column(String, default="pending")     # pending | verified | failed
    verified_by          = Column(String, nullable=True)
    verified_at          = Column(DateTime, nullable=True)
    notes                = Column(Text, nullable=True)

    # ── Timestamps ───────────────────────────────────────────────────────────
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class KYCDocument(Base):
    """
    Document registry for both retail KYC and corporate KYB.

    Tracks every supporting document submitted: proof of identity,
    proof of address, company registration certificates, etc.
    Actual file storage uses object storage (S3 / Wasabi / local FS);
    this table stores metadata and the storage reference.
    """

    __tablename__ = "kyc_documents"

    id          = Column(Integer, primary_key=True, index=True)
    document_id = Column(String, unique=True, index=True, nullable=False)

    # Who submitted this document (customer or company)
    owner_type  = Column(String, nullable=False)   # CUSTOMER | COMPANY | UBO
    owner_id    = Column(String, nullable=False, index=True)

    # ── Document Metadata ────────────────────────────────────────────────────
    document_type     = Column(String, nullable=False)
    # Examples: NATIONAL_ID | PASSPORT | DRIVERS_LICENSE |
    #           PROOF_OF_ADDRESS | BANK_STATEMENT | COMPANY_CERTIFICATE |
    #           SHAREHOLDER_REGISTER | FINANCIAL_STATEMENTS | SOURCE_OF_FUNDS
    document_number   = Column(String, nullable=True)     # e.g. passport number
    issue_date        = Column(DateTime, nullable=True)
    expiry_date       = Column(DateTime, nullable=True)
    issuing_authority = Column(String, nullable=True)     # e.g. "Zimbabwe Registrar General"

    # ── Storage Reference ────────────────────────────────────────────────────
    file_name       = Column(String, nullable=True)
    file_path       = Column(String, nullable=True)       # relative path or S3 key
    file_hash_sha256 = Column(String, nullable=True)      # integrity check
    file_size_bytes = Column(Integer, nullable=True)
    mime_type       = Column(String, nullable=True)       # application/pdf | image/jpeg …

    # ── Review Status ────────────────────────────────────────────────────────
    status          = Column(String, default="pending")   # pending | accepted | rejected | expired
    rejection_reason = Column(Text, nullable=True)
    reviewed_by     = Column(String, nullable=True)       # user_id of analyst
    reviewed_at     = Column(DateTime, nullable=True)

    # ── Timestamps ───────────────────────────────────────────────────────────
    uploaded_at = Column(DateTime, default=datetime.utcnow)
    updated_at  = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


# ─── SAR / CTR Case Management ────────────────────────────────────────────────


class SARCase(Base):
    """
    Suspicious Activity Report (SAR) and Currency Transaction Report (CTR) case.

    Lifecycle:  DRAFT → UNDER_REVIEW → APPROVED → FILED → CLOSED
                                     ↘ REJECTED

    Filing deadlines (RBZ / FATF):
      - SAR: 30 days from detection of suspicious activity
      - CTR: 15 days from transaction date (for transactions ≥ USD 10,000)
    """

    __tablename__ = "sar_cases"

    id      = Column(Integer, primary_key=True, index=True)
    case_id = Column(String, unique=True, index=True, nullable=False)

    # ── Report type ──────────────────────────────────────────────────────────
    report_type = Column(String, nullable=False)   # SAR | CTR | BOTH

    # ── Status & workflow ────────────────────────────────────────────────────
    status      = Column(String, default="DRAFT", index=True)
    # DRAFT | UNDER_REVIEW | APPROVED | FILED | CLOSED | REJECTED

    priority    = Column(Integer, default=2)        # 1=Low … 5=Critical
    assigned_to = Column(String, nullable=True)     # user_id of analyst

    # ── Linked subjects ──────────────────────────────────────────────────────
    subject_customer_id = Column(String, nullable=True, index=True)
    subject_company_id  = Column(String, nullable=True, index=True)
    subject_name        = Column(String, nullable=True)   # free-text if not in system

    # ── Linked transactions / alerts ─────────────────────────────────────────
    # Stored as JSON arrays of IDs
    linked_transaction_ids = Column(JSON, nullable=True)  # ["TXN001", "TXN002", …]
    linked_alert_ids       = Column(JSON, nullable=True)  # ["ALT001", …]

    # ── Narrative ────────────────────────────────────────────────────────────
    title            = Column(String, nullable=False)
    narrative        = Column(Text, nullable=True)   # full SAR narrative (written by analyst)
    suspicious_activity_type = Column(String, nullable=True)
    # e.g. STRUCTURING | LAYERING | SMURFING | ROUND_TRIPPING | WIRE_FRAUD | UNKNOWN

    # ── Amounts ──────────────────────────────────────────────────────────────
    total_amount_usd   = Column(Float, nullable=True)
    currency           = Column(String, default="USD")
    transaction_period_start = Column(DateTime, nullable=True)
    transaction_period_end   = Column(DateTime, nullable=True)

    # ── Detection info ───────────────────────────────────────────────────────
    detected_at          = Column(DateTime, default=datetime.utcnow)
    detected_by          = Column(String, nullable=True)  # user_id or "system"
    detection_method     = Column(String, nullable=True)  # ML | RULE | MANUAL | GRAPH

    # ── Filing deadlines ─────────────────────────────────────────────────────
    sar_deadline         = Column(DateTime, nullable=True)   # detected_at + 30 days
    ctr_deadline         = Column(DateTime, nullable=True)   # txn_date + 15 days
    filing_due_at        = Column(DateTime, nullable=True)   # min(sar_deadline, ctr_deadline)
    is_overdue           = Column(Boolean, default=False)

    # ── Review chain ─────────────────────────────────────────────────────────
    submitted_by         = Column(String, nullable=True)   # analyst who submitted for review
    submitted_at         = Column(DateTime, nullable=True)
    reviewed_by          = Column(String, nullable=True)   # senior who approved
    reviewed_at          = Column(DateTime, nullable=True)
    review_notes         = Column(Text, nullable=True)
    rejection_reason     = Column(Text, nullable=True)

    # ── Regulatory filing ────────────────────────────────────────────────────
    filed_by             = Column(String, nullable=True)   # compliance officer
    filed_at             = Column(DateTime, nullable=True)
    filing_reference     = Column(String, nullable=True)   # regulator's reference number
    regulator            = Column(String, default="RBZ-FIU")  # Reserve Bank of Zimbabwe FIU
    filing_method        = Column(String, nullable=True)   # GOAML | EMAIL | PORTAL | MANUAL

    # ── Attachments & supporting evidence ────────────────────────────────────
    attachments          = Column(JSON, nullable=True)  # list of file paths / doc IDs

    # ── Timestamps ───────────────────────────────────────────────────────────
    created_at  = Column(DateTime, default=datetime.utcnow)
    updated_at  = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    closed_at   = Column(DateTime, nullable=True)


# ─── ML Model Registry ────────────────────────────────────────────────────────


class ModelVersion(Base):
    """
    In-database ML model registry — replaces raw .pkl file tracking.

    Each row represents one trained version of a model artifact.
    The 'is_production' flag marks the version currently served by the API;
    only ONE version per model_name may be production at a time.

    Inspired by MLflow's model registry concept but without the MLflow dependency.
    """

    __tablename__ = "model_versions"

    id           = Column(Integer, primary_key=True, index=True)
    version_id   = Column(String, unique=True, index=True, nullable=False)

    # ── Identity ─────────────────────────────────────────────────────────────
    model_name   = Column(String, nullable=False, index=True)
    # e.g. isolation_forest | lightgbm_classifier | feature_engineer
    version_tag  = Column(String, nullable=False)
    # semantic version, e.g. "1.0.0", "1.2.3"
    description  = Column(Text, nullable=True)

    # ── Artifact location ────────────────────────────────────────────────────
    artifact_path = Column(String, nullable=False)   # relative path, e.g. data/models/v1.2/…
    artifact_hash = Column(String, nullable=True)    # SHA-256 of the serialised file
    artifact_size_bytes = Column(Integer, nullable=True)

    # ── Training provenance ──────────────────────────────────────────────────
    trained_by        = Column(String, nullable=True)   # user_id or "system"
    training_dataset  = Column(String, nullable=True)   # path or dataset label
    training_rows     = Column(Integer, nullable=True)
    training_duration_s = Column(Float, nullable=True)

    # ── Performance metrics (JSON so schema stays flexible) ──────────────────
    metrics = Column(JSON, nullable=True)
    # e.g. {"auc_roc": 0.94, "precision": 0.87, "recall": 0.91, "f1": 0.89,
    #        "false_positive_rate": 0.06, "threshold": 0.55}

    # ── Hyperparameters ──────────────────────────────────────────────────────
    hyperparameters = Column(JSON, nullable=True)

    # ── Lifecycle ────────────────────────────────────────────────────────────
    stage           = Column(String, default="staging")
    # staging | production | archived | failed
    is_production   = Column(Boolean, default=False, index=True)

    promoted_by     = Column(String, nullable=True)   # user_id who moved to production
    promoted_at     = Column(DateTime, nullable=True)
    archived_at     = Column(DateTime, nullable=True)
    archived_reason = Column(Text, nullable=True)

    # ── Timestamps ───────────────────────────────────────────────────────────
    created_at  = Column(DateTime, default=datetime.utcnow)
    updated_at  = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


# ─── Helpers ──────────────────────────────────────────────────────────────────


def _seed_super_admin(db_session):
    """
    Create the one-and-only SUPER_ADMIN account on a fresh install.
    Credentials are read from environment variables so they are never
    hard-coded in source.  Change them via .env before first run.
    """
    if db_session.query(User).count() > 0:
        return  # Already seeded — do nothing

    username = os.getenv("SUPER_ADMIN_USERNAME", "superadmin")
    email = os.getenv("SUPER_ADMIN_EMAIL", "admin@aml-system.local")
    password = os.getenv("SUPER_ADMIN_PASSWORD", "ChangeMe123!")

    admin = User(
        user_id="USR-" + uuid.uuid4().hex[:12].upper(),
        username=username,
        email=email,
        hashed_password=_pwd_context.hash(password),
        role="SUPER_ADMIN",
        is_active=True,
        must_change_password=True,  # force password change on first login
        created_by="system",
    )
    db_session.add(admin)
    db_session.commit()
    print(f"✅ Super Admin seeded  →  username: '{username}'")
    print("⚠️  Change SUPER_ADMIN_PASSWORD in your .env before going to production!")


# ─── Init ─────────────────────────────────────────────────────────────────────


# Create all tables
def init_db():
    """Initialize database and seed the super-admin on a fresh install."""
    # Ensure data directory exists
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    print("✅ Database initialized")

    # Seed super admin (no-op if users table already has rows)
    db = SessionLocal()
    try:
        _seed_super_admin(db)
    finally:
        db.close()


# Dependency for getting database session
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


if __name__ == "__main__":
    print("🔄 Initializing database...")
    init_db()
    print("✅ Done!")
