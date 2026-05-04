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
    """Minimal customer info used internally by the ML screening pipeline."""

    customer_id: str
    account_age_days: int
    country: str
    kyc_status: str
    risk_rating: str


# ─── KYC / KYB Request & Response Models ──────────────────────────────────────

# ── Shared enums (represented as Literals for Pydantic v2 compatibility) ──────

KycStatus    = Literal["pending", "in_review", "complete", "rejected", "expired"]
KybStatus    = Literal["pending", "in_review", "complete", "rejected", "expired"]
RiskRating   = Literal["low", "medium", "high", "critical"]
IdType       = Literal["NATIONAL_ID", "PASSPORT", "DRIVERS_LICENSE", "BIRTH_CERTIFICATE", "OTHER"]
SourceOfFunds = Literal["SALARY", "BUSINESS", "INVESTMENT", "RENTAL", "PENSION", "INHERITANCE", "OTHER"]
ControlType  = Literal["DIRECT", "INDIRECT", "VOTING", "BOARD"]
CompanyType  = Literal["LLC", "PLC", "NGO", "TRUST", "PARTNERSHIP", "SOLE_TRADER", "COOPERATIVE", "OTHER"]
DocOwnerType = Literal["CUSTOMER", "COMPANY", "UBO"]
DocumentType = Literal[
    "NATIONAL_ID", "PASSPORT", "DRIVERS_LICENSE", "BIRTH_CERTIFICATE",
    "PROOF_OF_ADDRESS", "BANK_STATEMENT", "COMPANY_CERTIFICATE",
    "SHAREHOLDER_REGISTER", "FINANCIAL_STATEMENTS", "SOURCE_OF_FUNDS",
    "MEMORANDUM_OF_ASSOCIATION", "BOARD_RESOLUTION", "TAX_CLEARANCE", "OTHER",
]


# ── Customer (Individual KYC) ─────────────────────────────────────────────────

class CustomerCreateRequest(BaseModel):
    """Create a new retail / individual KYC profile."""

    customer_id:   str = Field(..., description="Unique customer ID, e.g. CUST-000123")
    full_name:     str = Field(..., min_length=2, description="Full legal name")
    date_of_birth: Optional[datetime] = None
    gender:        Optional[Literal["M", "F", "Other"]] = None
    nationality:   Optional[str] = Field(None, max_length=3, description="ISO-3166-1 alpha-3")
    email:         Optional[str] = None
    phone_number:  Optional[str] = None

    # ID document
    id_type:           Optional[IdType] = None
    id_number:         Optional[str] = None
    id_issue_date:     Optional[datetime] = None
    id_expiry_date:    Optional[datetime] = None
    id_issuing_country: Optional[str] = Field(None, max_length=3)

    # Address
    street_address: Optional[str] = None
    city:           Optional[str] = None
    province:       Optional[str] = None
    country:        Optional[str] = Field(None, max_length=3, description="ISO-3166-1 alpha-3")
    postal_code:    Optional[str] = None

    # Employment & Source of Funds
    occupation:                  Optional[str] = None
    employer_name:               Optional[str] = None
    source_of_funds:             Optional[SourceOfFunds] = None
    estimated_monthly_income_usd: Optional[float] = Field(None, ge=0)

    # Risk flags
    is_pep:              bool = False
    pep_details:         Optional[str] = None

    # KYC tier (1=Basic, 2=Enhanced, 3=Full EDD)
    kyc_tier: int = Field(default=1, ge=1, le=3)

    # Link to a company this person is a signatory for
    linked_company_id: Optional[str] = None

    class Config:
        json_schema_extra = {
            "example": {
                "customer_id":    "CUST-000123",
                "full_name":      "Tawanda Moyo",
                "date_of_birth":  "1990-03-15T00:00:00",
                "nationality":    "ZWE",
                "email":          "tawanda@example.com",
                "phone_number":   "+263772000000",
                "id_type":        "NATIONAL_ID",
                "id_number":      "63-123456A78",
                "country":        "ZWE",
                "city":           "Harare",
                "occupation":     "Engineer",
                "source_of_funds":"SALARY",
                "estimated_monthly_income_usd": 800,
                "is_pep":         False,
                "kyc_tier":       1,
            }
        }


class CustomerUpdateRequest(BaseModel):
    """Partial update — all fields optional (PATCH semantics)."""

    full_name:     Optional[str] = None
    email:         Optional[str] = None
    phone_number:  Optional[str] = None
    street_address: Optional[str] = None
    city:           Optional[str] = None
    province:       Optional[str] = None
    country:        Optional[str] = Field(None, max_length=3)
    occupation:     Optional[str] = None
    source_of_funds: Optional[SourceOfFunds] = None
    estimated_monthly_income_usd: Optional[float] = Field(None, ge=0)
    is_pep:         Optional[bool] = None
    pep_details:    Optional[str] = None
    linked_company_id: Optional[str] = None


class KycReviewRequest(BaseModel):
    """Analyst decision on a pending KYC application."""

    status:           KycStatus
    kyc_tier:         Optional[int] = Field(None, ge=1, le=3)
    rejection_reason: Optional[str] = None
    notes:            Optional[str] = None


class CustomerResponse(BaseModel):
    """Full customer profile returned by the API."""

    customer_id:   str
    full_name:     str
    date_of_birth: Optional[datetime] = None
    gender:        Optional[str] = None
    nationality:   Optional[str] = None
    email:         Optional[str] = None
    phone_number:  Optional[str] = None

    id_type:           Optional[str] = None
    id_number:         Optional[str] = None
    id_expiry_date:    Optional[datetime] = None
    id_issuing_country: Optional[str] = None

    street_address: Optional[str] = None
    city:           Optional[str] = None
    province:       Optional[str] = None
    country:        Optional[str] = None
    postal_code:    Optional[str] = None

    occupation:     Optional[str] = None
    employer_name:  Optional[str] = None
    source_of_funds: Optional[str] = None
    estimated_monthly_income_usd: Optional[float] = None

    is_pep:          bool = False
    is_adverse_media: bool = False

    kyc_status:      str
    kyc_tier:        int
    kyc_approved_at: Optional[datetime] = None
    kyc_expires_at:  Optional[datetime] = None

    risk_rating:     str
    risk_score:      float
    risk_reasons:    Optional[List[str]] = None

    account_age_days: int
    linked_company_id: Optional[str] = None

    total_transactions:         int = 0
    total_flagged_transactions:  int = 0
    total_blocked_transactions:  int = 0

    created_at:          datetime
    updated_at:          Optional[datetime] = None
    last_transaction_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# ── Company (Corporate KYB) ───────────────────────────────────────────────────

class CompanyCreateRequest(BaseModel):
    """Create a new corporate KYB profile."""

    company_id:   str = Field(..., description="Unique company ID, e.g. COMP-000456")
    legal_name:   str = Field(..., min_length=2, description="Full registered legal name")
    trading_name: Optional[str] = None
    company_type: Optional[CompanyType] = None

    registration_number:      Optional[str] = None
    date_of_incorporation:    Optional[datetime] = None
    country_of_incorporation: Optional[str] = Field(None, max_length=3)
    registered_address:       Optional[str] = None
    operating_address:        Optional[str] = None

    email:        Optional[str] = None
    phone_number: Optional[str] = None
    website:      Optional[str] = None

    industry_code:        Optional[str] = None
    industry_description: Optional[str] = None
    business_description: Optional[str] = None

    annual_revenue_usd:            Optional[float] = Field(None, ge=0)
    estimated_monthly_volume_usd:  Optional[float] = Field(None, ge=0)
    source_of_funds:               Optional[SourceOfFunds] = None
    tax_id:                        Optional[str] = None

    is_regulated_entity: bool = False
    regulator_name:      Optional[str] = None
    regulator_license:   Optional[str] = None
    is_listed_company:   bool = False
    stock_exchange:      Optional[str] = None

    has_physical_presence: bool = True
    num_employees:         Optional[int] = Field(None, ge=0)

    kyb_tier: int = Field(default=1, ge=1, le=3)

    class Config:
        json_schema_extra = {
            "example": {
                "company_id":                "COMP-000456",
                "legal_name":                "Mbare Trading (Pvt) Ltd",
                "company_type":              "LLC",
                "registration_number":       "5678/2020",
                "date_of_incorporation":     "2020-06-01T00:00:00",
                "country_of_incorporation":  "ZWE",
                "registered_address":        "12 Rotten Row, Harare",
                "industry_code":             "5211",
                "industry_description":      "Retail Trade",
                "source_of_funds":           "BUSINESS",
                "estimated_monthly_volume_usd": 25000,
                "has_physical_presence":     True,
                "num_employees":             15,
                "kyb_tier":                  2,
            }
        }


class CompanyUpdateRequest(BaseModel):
    """Partial update for a company profile."""

    trading_name:         Optional[str] = None
    operating_address:    Optional[str] = None
    email:                Optional[str] = None
    phone_number:         Optional[str] = None
    website:              Optional[str] = None
    business_description: Optional[str] = None
    annual_revenue_usd:   Optional[float] = Field(None, ge=0)
    estimated_monthly_volume_usd: Optional[float] = Field(None, ge=0)
    has_physical_presence: Optional[bool] = None
    num_employees:         Optional[int] = Field(None, ge=0)
    is_shell_risk:         Optional[bool] = None


class KybReviewRequest(BaseModel):
    """Analyst decision on a pending KYB application."""

    status:           KybStatus
    kyb_tier:         Optional[int] = Field(None, ge=1, le=3)
    rejection_reason: Optional[str] = None
    notes:            Optional[str] = None


class CompanyResponse(BaseModel):
    """Full company profile returned by the API."""

    company_id:   str
    legal_name:   str
    trading_name: Optional[str] = None
    company_type: Optional[str] = None

    registration_number:      Optional[str] = None
    date_of_incorporation:    Optional[datetime] = None
    country_of_incorporation: Optional[str] = None
    registered_address:       Optional[str] = None
    operating_address:        Optional[str] = None

    email:        Optional[str] = None
    phone_number: Optional[str] = None
    website:      Optional[str] = None

    industry_code:        Optional[str] = None
    industry_description: Optional[str] = None
    business_description: Optional[str] = None

    annual_revenue_usd:           Optional[float] = None
    estimated_monthly_volume_usd: Optional[float] = None
    source_of_funds:              Optional[str] = None
    tax_id:                       Optional[str] = None

    is_regulated_entity:  bool = False
    is_listed_company:    bool = False
    has_physical_presence: bool = True
    num_employees:        Optional[int] = None
    is_shell_risk:        bool = False

    is_sanctioned:      bool = False
    has_pep_connection: bool = False

    kyb_status:      str
    kyb_tier:        int
    kyb_approved_at: Optional[datetime] = None
    kyb_expires_at:  Optional[datetime] = None

    risk_rating: str
    risk_score:  float

    total_transactions:         int = 0
    total_flagged_transactions:  int = 0
    total_blocked_transactions:  int = 0

    created_at:          datetime
    updated_at:          Optional[datetime] = None
    last_transaction_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# ── UBO ───────────────────────────────────────────────────────────────────────

class UBOCreateRequest(BaseModel):
    """Add a UBO to a company."""

    company_id:  str = Field(..., description="Parent company ID")
    full_name:   str = Field(..., min_length=2)
    date_of_birth: Optional[datetime] = None
    nationality:   Optional[str] = Field(None, max_length=3)
    country_of_residence: Optional[str] = Field(None, max_length=3)
    id_type:       Optional[IdType] = None
    id_number:     Optional[str] = None
    id_expiry_date: Optional[datetime] = None

    ownership_percentage: Optional[float] = Field(None, ge=0, le=100)
    control_type:  Optional[ControlType] = None
    role_title:    Optional[str] = None

    linked_customer_id: Optional[str] = None

    is_pep:       bool = False
    pep_details:  Optional[str] = None
    is_sanctioned: bool = False

    class Config:
        json_schema_extra = {
            "example": {
                "company_id":            "COMP-000456",
                "full_name":             "John Mupamhanga",
                "date_of_birth":         "1975-11-20T00:00:00",
                "nationality":           "ZWE",
                "id_type":               "NATIONAL_ID",
                "id_number":             "63-456789B22",
                "ownership_percentage":  55.0,
                "control_type":          "DIRECT",
                "role_title":            "Director",
                "is_pep":                False,
            }
        }


class UBOResponse(BaseModel):
    """UBO record returned by the API."""

    ubo_id:      str
    company_id:  str
    full_name:   str
    date_of_birth: Optional[datetime] = None
    nationality:   Optional[str] = None
    country_of_residence: Optional[str] = None
    id_type:      Optional[str] = None
    id_expiry_date: Optional[datetime] = None

    ownership_percentage: Optional[float] = None
    control_type:  Optional[str] = None
    role_title:    Optional[str] = None

    linked_customer_id: Optional[str] = None

    is_pep:       bool = False
    is_sanctioned: bool = False
    is_adverse_media: bool = False

    verification_status: str
    verified_at:  Optional[datetime] = None
    notes:        Optional[str] = None

    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# ── KYC Document ─────────────────────────────────────────────────────────────

class KYCDocumentCreateRequest(BaseModel):
    """Register a supporting document for a customer, company, or UBO."""

    owner_type:    DocOwnerType
    owner_id:      str
    document_type: DocumentType
    document_number:   Optional[str] = None
    issue_date:        Optional[datetime] = None
    expiry_date:       Optional[datetime] = None
    issuing_authority: Optional[str] = None

    # File metadata (actual upload handled separately via multipart)
    file_name:        Optional[str] = None
    file_path:        Optional[str] = None
    file_hash_sha256: Optional[str] = None
    file_size_bytes:  Optional[int] = None
    mime_type:        Optional[str] = None


class KYCDocumentReviewRequest(BaseModel):
    """Analyst accept/reject a document."""

    status:           Literal["accepted", "rejected", "expired"]
    rejection_reason: Optional[str] = None


class KYCDocumentResponse(BaseModel):
    """Document metadata returned by the API."""

    document_id:   str
    owner_type:    str
    owner_id:      str
    document_type: str
    document_number: Optional[str] = None
    issue_date:    Optional[datetime] = None
    expiry_date:   Optional[datetime] = None
    issuing_authority: Optional[str] = None

    file_name:      Optional[str] = None
    file_hash_sha256: Optional[str] = None
    file_size_bytes:  Optional[int] = None
    mime_type:        Optional[str] = None

    status:      str
    reviewed_by: Optional[str] = None
    reviewed_at: Optional[datetime] = None

    uploaded_at: datetime
    updated_at:  Optional[datetime] = None

    class Config:
        from_attributes = True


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
    # Per-currency breakdown (Zimbabwe dual-currency aware)
    volume_usd_24h:         float = 0.0
    volume_zwl_24h:         float = 0.0
    total_volume_24h_normalised_usd: float = 0.0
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
    transaction_id: Optional[str] = None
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
