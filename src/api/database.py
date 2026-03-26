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
    """Customer profiles"""

    __tablename__ = "customers"

    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(String, unique=True, index=True)

    # KYC info
    name = Column(String)
    email = Column(String)
    country = Column(String)
    account_age_days = Column(Integer)
    kyc_status = Column(String)
    risk_rating = Column(String)

    # Statistics
    total_transactions = Column(Integer, default=0)
    total_flagged_transactions = Column(Integer, default=0)
    total_blocked_transactions = Column(Integer, default=0)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    last_transaction_at = Column(DateTime)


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
