from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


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
    receiver_id: Optional[str] = Field(None, description="Receiver customer/account ID (used for graph linking)")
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
                "receiver_name": "Jane Smith",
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


class GraphFeatures(BaseModel):
    """Raw graph network features extracted for an account from Neo4j."""

    degree_in:              int   = 0
    degree_out:             int   = 0
    unique_counterparties:  int   = 0
    shared_device_accounts: int   = 0
    shared_ip_accounts:     int   = 0
    has_cycle:              bool  = False
    max_chain_depth:        int   = 0
    rapid_fan_in:           bool  = False
    total_volume_24h:       float = 0.0
    graph_risk_score:       float = 0.0


class GraphPattern(BaseModel):
    """A single detected AML typology pattern from graph analysis."""

    pattern:  str                   # e.g. 'round_tripping'
    severity: str                   # 'critical' | 'high' | 'medium' | 'low'
    details:  Dict[str, Any] = {}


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

    # Graph network intelligence (populated when Neo4j is available)
    graph_risk_score:      Optional[float]              = None
    graph_features:        Optional[GraphFeatures]      = None
    graph_patterns:        Optional[List[GraphPattern]] = None
    graph_penalty_applied: Optional[bool]               = None

    # Processing info
    processing_time_ms: float
    processed_at: str


# ---------------------------------------------------------------------------
# New graph endpoint response models
# ---------------------------------------------------------------------------

class GraphRiskResponse(BaseModel):
    """Response for GET /api/v1/graph/risk/{account_id}"""

    account_id:       str
    graph_features:   GraphFeatures
    graph_patterns:   List[GraphPattern] = []
    graph_risk_score: float
    neo4j_available:  bool = True


class GraphSubgraphResponse(BaseModel):
    """Response for GET /api/v1/graph/subgraph/{account_id}"""

    account_id: str
    depth:      int
    nodes:      List[Dict[str, Any]] = []
    links:      List[Dict[str, Any]] = []
    node_count: int = 0
    link_count: int = 0


class GraphPatternPage(BaseModel):
    """One entry in the paginated patterns list."""

    account_id:   str
    pattern:      str
    severity:     str
    details:      Dict[str, Any] = {}


class GraphPatternListResponse(BaseModel):
    """Response for GET /api/v1/graph/patterns"""

    total:    int
    page:     int
    page_size: int
    results:  List[GraphPatternPage] = []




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
    reviewed_by: Optional[str] = Field(
        default="analyst", description="Reviewer username or identifier"
    )
    reason: Optional[str] = Field(
        default=None, description="Decision rationale for audit trail"
    )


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
    flagged_transactions: int  # flagged but NOT blocked
    blocked_transactions: int
    approved_transactions: int  # neither flagged nor blocked
    open_alerts: int
    high_risk_alerts: int

    transactions_today: int
    fraud_rate_today: float  # overall fraud rate across all transactions
    sanctions_matches_today: int

    avg_processing_time_ms: float


class HealthCheck(BaseModel):
    """Health check response"""

    status: str
    timestamp: str
    services: Dict[str, str]
    version: str


# ─── Auth / IAM models ────────────────────────────────────────────────────────


class UserLoginRequest(BaseModel):
    """Credentials submitted to POST /auth/login"""

    username: str = Field(..., min_length=1, description="Login username")
    password: str = Field(..., min_length=1, description="Account password")

    class Config:
        json_schema_extra = {
            "example": {"username": "superadmin", "password": "ChangeMe123!"}
        }


class TokenResponse(BaseModel):
    """Returned by POST /auth/login on success"""

    access_token: str
    token_type: str = "bearer"
    expires_in: int  # seconds until expiry
    role: str
    username: str
    user_id: str
    must_change_password: bool = False


class CreateUserRequest(BaseModel):
    """Body for POST /auth/users (SUPER_ADMIN only)"""

    username: str = Field(..., min_length=3, max_length=64)
    email: str = Field(..., description="Valid e-mail address")
    password: str = Field(
        ...,
        min_length=8,
        description="Initial password (user must change on first login)",
    )
    role: Literal["SUPER_ADMIN", "SENIOR_INVESTIGATOR", "ANALYST"] = Field(
        default="ANALYST", description="RBAC role assigned to the new user"
    )

    class Config:
        json_schema_extra = {
            "example": {
                "username": "jane.investigator",
                "email": "jane@aml-system.local",
                "password": "Secure@Pass1",
                "role": "SENIOR_INVESTIGATOR",
            }
        }


class UpdateUserRequest(BaseModel):
    """Body for PUT /auth/users/{user_id} (SUPER_ADMIN only) — all fields optional"""

    email: Optional[str] = Field(None, description="New e-mail address")
    role: Optional[Literal["SUPER_ADMIN", "SENIOR_INVESTIGATOR", "ANALYST"]] = None
    is_active: Optional[bool] = Field(
        None, description="Activate or deactivate the account"
    )


class UserResponse(BaseModel):
    """Public user profile — password hash is NEVER included"""

    user_id: str
    username: str
    email: str
    role: str
    is_active: bool
    must_change_password: bool
    created_by: Optional[str] = None
    last_login_at: Optional[datetime] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class ChangePasswordRequest(BaseModel):
    """Body for PUT /auth/me/password"""

    current_password: str = Field(
        ..., min_length=1, description="Current password for verification"
    )
    new_password: str = Field(
        ..., min_length=8, description="New password (min 8 characters)"
    )

    class Config:
        json_schema_extra = {
            "example": {
                "current_password": "ChangeMe123!",
                "new_password": "MyNewSecure@Pass99",
            }
        }


class AuditLogResponse(BaseModel):
    """Single audit-log entry returned by GET /auth/audit-logs"""

    log_id: str
    actor_user_id: str
    actor_username: str
    actor_role: str
    action: str
    target_type: Optional[str] = None
    target_id: Optional[str] = None
    details: Optional[Dict[str, Any]] = None
    ip_address: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True
