from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any, Literal
from datetime import datetime

# Request Models
class TransactionRequest(BaseModel):
    """Request model for transaction screening"""
    transaction_id: str = Field(..., description="Unique transaction ID")
    customer_id: str = Field(..., description="Customer ID")
    amount: float = Field(..., gt=0, description="Transaction amount")
    currency: str = Field(default="USD", description="Currency code")
    transaction_type: str = Field(..., description="Type of transaction")
    sender_country: str = Field(..., description="Sender country code")
    receiver_country: str = Field(..., description="Receiver country code")
    sender_name: Optional[str] = Field(None, description="Sender name")
    receiver_name: Optional[str] = Field(None, description="Receiver name")
    timestamp: Optional[datetime] = Field(default_factory=datetime.utcnow)
    
    class Config:
        json_schema_extra = {
            "example": {
                "transaction_id": "TXN00001234",
                "customer_id": "CUST000123",
                "amount": 5000.00,
                "currency": "USD",
                "transaction_type": "wire_transfer",
                "sender_country": "US",
                "receiver_country": "UK",
                "sender_name": "John Doe",
                "receiver_name": "Jane Smith"
            }
        }


class CustomerInfo(BaseModel):
    """Customer information"""
    customer_id: str
    account_age_days: int
    country: str
    kyc_status: str
    risk_rating: str


# Response Models
class FraudResult(BaseModel):
    """Fraud detection result"""
    is_fraud: bool
    confidence: float
    risk_level: str
    isolation_forest_score: float
    lightgbm_probability: float
    models_agree: bool


class SanctionsResult(BaseModel):
    """Sanctions screening result"""
    transaction_sanctioned: bool
    overall_confidence: float
    risk_level: str
    sender_sanctioned: bool
    receiver_sanctioned: bool
    matched_entities: List[Dict[str, Any]] = []


class ScreeningResponse(BaseModel):
    """Complete screening response"""
    transaction_id: str
    timestamp: str
    amount: float
    
    # Overall assessment
    is_blocked: bool
    is_flagged: bool
    overall_risk_level: str
    
    # Results
    fraud_result: FraudResult
    sanctions_result: SanctionsResult
    
    # Actions
    actions: List[str]

    # Human-readable explanations
    explanations: List[str] = []

    # Fraud pattern analysis (LightGBM feature-driven)
    fraud_patterns: List[Dict[str, Any]] = []
    
    # Processing info
    processing_time_ms: float
    processed_at: str


class AlertResponse(BaseModel):
    """Alert information"""
    alert_id: str
    transaction_id: str
    alert_type: str
    risk_level: str
    title: str
    description: str
    status: str
    priority: int
    created_at: datetime
    assigned_to: Optional[str] = None
    
    class Config:
        from_attributes = True


class ManualDecisionRequest(BaseModel):
    """Analyst decision for a flagged transaction"""
    decision: Literal["APPROVE", "BLOCK"]
    reviewed_by: Optional[str] = Field(default="analyst", description="Reviewer username or identifier")
    reason: Optional[str] = Field(default=None, description="Decision rationale for audit trail")


class ManualDecisionResponse(BaseModel):
    """Result of applying an analyst decision"""
    transaction_id: str
    decision: str
    is_flagged: bool
    is_blocked: bool
    alert_id: Optional[str] = None
    alert_status: Optional[str] = None
    reviewed_by: Optional[str] = None
    message: str


class DashboardStats(BaseModel):
    """Dashboard statistics"""
    total_transactions: int
    flagged_transactions: int   # flagged but NOT blocked
    blocked_transactions: int
    approved_transactions: int  # neither flagged nor blocked
    open_alerts: int
    high_risk_alerts: int
    
    transactions_today: int
    fraud_rate_today: float     # overall fraud rate across all transactions
    sanctions_matches_today: int
    
    avg_processing_time_ms: float


class HealthCheck(BaseModel):
    """Health check response"""
    status: str
    timestamp: str
    services: Dict[str, str]
    version: str