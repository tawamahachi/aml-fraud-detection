from sqlalchemy import create_engine, Column, Integer, String, Float, Boolean, DateTime, Text, JSON
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from datetime import datetime
import os
from pathlib import Path

# Database setup - use absolute path
BASE_DIR = Path(__file__).resolve().parent.parent.parent
DB_PATH = BASE_DIR / "data" / "aml_system.db"
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DB_PATH}")

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False} if "sqlite" in DATABASE_URL else {})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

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
    status = Column(String, default="OPEN")  # OPEN, INVESTIGATING, CLOSED, FALSE_POSITIVE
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


# Create all tables
def init_db():
    """Initialize database"""
    # Ensure data directory exists
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    print("✅ Database initialized")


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