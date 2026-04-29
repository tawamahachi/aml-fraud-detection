"""
sar_routes.py — SAR (Suspicious Activity Report) and CTR (Currency Transaction
Report) case management API.

Workflow
--------
    Analyst          →  POST /sar/cases          (DRAFT)
    Analyst          →  PUT  /sar/cases/{id}/submit       (UNDER_REVIEW)
    Senior/Admin     →  PUT  /sar/cases/{id}/review       (APPROVED | REJECTED)
    Senior/Admin     →  PUT  /sar/cases/{id}/file         (FILED)
    Any Investigator →  PUT  /sar/cases/{id}/close        (CLOSED)

Filing Deadlines (RBZ AML/CFT Guidelines)
------------------------------------------
    SAR : 30 days from detected_at
    CTR : 15 days from latest transaction date (for amounts ≥ USD 10,000)

Endpoints
---------
    POST   /sar/cases                         Create case (DRAFT)
    GET    /sar/cases                         List cases (paginated + filters)
    GET    /sar/cases/overdue                 Overdue cases dashboard
    GET    /sar/cases/{case_id}               Get full case detail
    PATCH  /sar/cases/{case_id}               Update narrative / details
    PUT    /sar/cases/{case_id}/submit        Submit for senior review
    PUT    /sar/cases/{case_id}/review        Approve or reject
    PUT    /sar/cases/{case_id}/file          Mark as filed with regulator
    PUT    /sar/cases/{case_id}/close         Close / archive case
    GET    /sar/cases/{case_id}/deadline      Get deadline info + overdue status
    POST   /sar/cases/auto-detect            Auto-create SAR from existing alert
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from api.auth import Roles, require_role, write_audit_log
from api.database import Alert, Customer, SARCase, Transaction, get_db

sar_router = APIRouter()

# ─── Pydantic Models ──────────────────────────────────────────────────────────

ReportType    = Literal["SAR", "CTR", "BOTH"]
SARStatus     = Literal["DRAFT", "UNDER_REVIEW", "APPROVED", "FILED", "CLOSED", "REJECTED"]
ActivityType  = Literal[
    "STRUCTURING", "LAYERING", "SMURFING", "ROUND_TRIPPING",
    "WIRE_FRAUD", "TRADE_BASED_ML", "CORRUPTION", "TERRORISM_FINANCING", "UNKNOWN",
]
FilingMethod  = Literal["GOAML", "EMAIL", "PORTAL", "MANUAL"]


class SARCaseCreateRequest(BaseModel):
    report_type:  ReportType = "SAR"
    title:        str        = Field(..., min_length=5)
    priority:     int        = Field(default=2, ge=1, le=5)

    # Subjects
    subject_customer_id: Optional[str] = None
    subject_company_id:  Optional[str] = None
    subject_name:        Optional[str] = None

    # Linked evidence
    linked_transaction_ids: Optional[List[str]] = None
    linked_alert_ids:       Optional[List[str]] = None

    # Narrative
    narrative:               Optional[str] = None
    suspicious_activity_type: Optional[ActivityType] = None

    # Amounts
    total_amount_usd:        Optional[float] = Field(None, ge=0)
    currency:                str             = "USD"
    transaction_period_start: Optional[datetime] = None
    transaction_period_end:   Optional[datetime] = None

    # Detection
    detection_method: Optional[Literal["ML", "RULE", "MANUAL", "GRAPH"]] = "MANUAL"

    class Config:
        json_schema_extra = {
            "example": {
                "report_type":    "SAR",
                "title":          "Suspected structuring — CUST000123",
                "priority":       4,
                "subject_customer_id": "CUST000123",
                "linked_alert_ids": ["ALT-001", "ALT-002"],
                "suspicious_activity_type": "STRUCTURING",
                "total_amount_usd": 48000.00,
                "detection_method": "ML",
            }
        }


class SARCaseUpdateRequest(BaseModel):
    title:                    Optional[str] = None
    priority:                 Optional[int] = Field(None, ge=1, le=5)
    narrative:                Optional[str] = None
    suspicious_activity_type: Optional[ActivityType] = None
    total_amount_usd:         Optional[float] = Field(None, ge=0)
    transaction_period_start: Optional[datetime] = None
    transaction_period_end:   Optional[datetime] = None
    assigned_to:              Optional[str] = None
    linked_transaction_ids:   Optional[List[str]] = None
    linked_alert_ids:         Optional[List[str]] = None
    subject_name:             Optional[str] = None


class SARReviewRequest(BaseModel):
    decision:     Literal["APPROVED", "REJECTED"]
    review_notes: Optional[str] = None
    rejection_reason: Optional[str] = None


class SARFileRequest(BaseModel):
    filing_reference: str   = Field(..., description="Regulator-issued reference number")
    filing_method:    FilingMethod = "GOAML"
    filed_by:         Optional[str] = None   # defaults to current_user


class SARDeadlineInfo(BaseModel):
    case_id:        str
    report_type:    str
    detected_at:    datetime
    sar_deadline:   Optional[datetime]
    ctr_deadline:   Optional[datetime]
    filing_due_at:  Optional[datetime]
    days_remaining: Optional[int]
    is_overdue:     bool
    status:         str


class SARCaseResponse(BaseModel):
    case_id:      str
    report_type:  str
    status:       str
    priority:     int
    assigned_to:  Optional[str]

    subject_customer_id: Optional[str]
    subject_company_id:  Optional[str]
    subject_name:        Optional[str]

    linked_transaction_ids: Optional[List[str]]
    linked_alert_ids:       Optional[List[str]]

    title:            str
    narrative:        Optional[str]
    suspicious_activity_type: Optional[str]

    total_amount_usd:   Optional[float]
    currency:           str
    transaction_period_start: Optional[datetime]
    transaction_period_end:   Optional[datetime]

    detected_at:      datetime
    detected_by:      Optional[str]
    detection_method: Optional[str]

    filing_due_at:  Optional[datetime]
    is_overdue:     bool

    submitted_at:   Optional[datetime]
    submitted_by:   Optional[str]
    reviewed_at:    Optional[datetime]
    reviewed_by:    Optional[str]
    review_notes:   Optional[str]
    rejection_reason: Optional[str]

    filed_at:         Optional[datetime]
    filed_by:         Optional[str]
    filing_reference: Optional[str]
    regulator:        Optional[str]
    filing_method:    Optional[str]

    created_at: datetime
    updated_at: Optional[datetime]
    closed_at:  Optional[datetime]

    class Config:
        from_attributes = True


# ─── Helpers ──────────────────────────────────────────────────────────────────

def _calc_deadlines(case: SARCase, txn_date: Optional[datetime] = None):
    """Compute SAR (30-day) and CTR (15-day) deadlines and set them on the model."""
    case.sar_deadline = case.detected_at + timedelta(days=30)

    if case.report_type in ("CTR", "BOTH") and txn_date:
        case.ctr_deadline = txn_date + timedelta(days=15)

    deadlines = [d for d in [case.sar_deadline, case.ctr_deadline] if d]
    case.filing_due_at = min(deadlines) if deadlines else case.sar_deadline
    case.is_overdue = (
        case.filing_due_at is not None
        and case.filing_due_at < datetime.utcnow()
        and case.status not in ("FILED", "CLOSED")
    )


def _get_case_or_404(db: Session, case_id: str) -> SARCase:
    case = db.query(SARCase).filter(SARCase.case_id == case_id).first()
    if not case:
        raise HTTPException(status_code=404, detail=f"Case '{case_id}' not found.")
    return case


# ─── Endpoints ────────────────────────────────────────────────────────────────

@sar_router.post(
    "/cases",
    response_model=SARCaseResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Open a new SAR / CTR case",
    tags=["SAR / CTR"],
)
async def create_sar_case(
    body: SARCaseCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    """Creates a DRAFT case. Deadlines are computed automatically."""
    case_id = f"CASE-{uuid.uuid4().hex[:8].upper()}"

    # Resolve latest txn date for CTR deadline
    txn_date = body.transaction_period_end or body.transaction_period_start

    case = SARCase(
        case_id=case_id,
        report_type=body.report_type,
        title=body.title,
        priority=body.priority,
        subject_customer_id=body.subject_customer_id,
        subject_company_id=body.subject_company_id,
        subject_name=body.subject_name,
        linked_transaction_ids=body.linked_transaction_ids,
        linked_alert_ids=body.linked_alert_ids,
        narrative=body.narrative,
        suspicious_activity_type=body.suspicious_activity_type,
        total_amount_usd=body.total_amount_usd,
        currency=body.currency,
        transaction_period_start=body.transaction_period_start,
        transaction_period_end=body.transaction_period_end,
        detected_at=datetime.utcnow(),
        detected_by=current_user.user_id,
        detection_method=body.detection_method,
        status="DRAFT",
    )
    _calc_deadlines(case, txn_date)

    db.add(case)
    write_audit_log(
        db, actor=current_user, action="SAR_CASE_CREATED",
        target_type="SARCase", target_id=case_id, request=request,
        details={"report_type": body.report_type, "title": body.title},
    )
    db.commit()
    db.refresh(case)
    return case


@sar_router.get(
    "/cases",
    response_model=List[SARCaseResponse],
    summary="List SAR/CTR cases",
    tags=["SAR / CTR"],
)
async def list_sar_cases(
    page:       int = Query(1, ge=1),
    page_size:  int = Query(20, ge=1, le=100),
    status:     Optional[str] = None,
    report_type: Optional[str] = None,
    priority:   Optional[int] = Query(None, ge=1, le=5),
    is_overdue: Optional[bool] = None,
    assigned_to: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    q = db.query(SARCase)
    if status:       q = q.filter(SARCase.status == status.upper())
    if report_type:  q = q.filter(SARCase.report_type == report_type.upper())
    if priority:     q = q.filter(SARCase.priority == priority)
    if is_overdue is not None: q = q.filter(SARCase.is_overdue == is_overdue)
    if assigned_to:  q = q.filter(SARCase.assigned_to == assigned_to)

    return (
        q.order_by(SARCase.priority.desc(), SARCase.filing_due_at.asc())
         .offset((page - 1) * page_size)
         .limit(page_size)
         .all()
    )


@sar_router.get(
    "/cases/overdue",
    response_model=List[SARCaseResponse],
    summary="List all overdue cases — missed filing deadlines",
    tags=["SAR / CTR"],
)
async def list_overdue_cases(
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    # Refresh overdue flags first
    unfiled = (
        db.query(SARCase)
        .filter(SARCase.status.notin_(["FILED", "CLOSED"]))
        .all()
    )
    changed = False
    for case in unfiled:
        new_flag = case.filing_due_at and case.filing_due_at < datetime.utcnow()
        if new_flag != case.is_overdue:
            case.is_overdue = new_flag
            changed = True
    if changed:
        db.commit()

    return db.query(SARCase).filter(SARCase.is_overdue == True).order_by(SARCase.filing_due_at.asc()).all()


@sar_router.get(
    "/cases/{case_id}",
    response_model=SARCaseResponse,
    summary="Get full case detail",
    tags=["SAR / CTR"],
)
async def get_sar_case(
    case_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    return _get_case_or_404(db, case_id)


@sar_router.patch(
    "/cases/{case_id}",
    response_model=SARCaseResponse,
    summary="Update case narrative / details",
    tags=["SAR / CTR"],
)
async def update_sar_case(
    case_id: str,
    body: SARCaseUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    case = _get_case_or_404(db, case_id)
    if case.status in ("FILED", "CLOSED"):
        raise HTTPException(400, detail="Cannot edit a FILED or CLOSED case.")

    update_data = body.model_dump(exclude_none=True)
    for field, value in update_data.items():
        setattr(case, field, value)

    # Recompute deadlines if period changed
    if body.transaction_period_end or body.transaction_period_start:
        _calc_deadlines(case, case.transaction_period_end or case.transaction_period_start)

    case.updated_at = datetime.utcnow()
    write_audit_log(
        db, actor=current_user, action="SAR_CASE_UPDATED",
        target_type="SARCase", target_id=case_id, request=request, details=update_data,
    )
    db.commit()
    db.refresh(case)
    return case


@sar_router.put(
    "/cases/{case_id}/submit",
    response_model=SARCaseResponse,
    summary="Submit case for senior review",
    tags=["SAR / CTR"],
)
async def submit_for_review(
    case_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    case = _get_case_or_404(db, case_id)
    if case.status != "DRAFT":
        raise HTTPException(400, detail=f"Case is '{case.status}', expected 'DRAFT'.")
    if not case.narrative:
        raise HTTPException(400, detail="A narrative is required before submission.")

    case.status       = "UNDER_REVIEW"
    case.submitted_by = current_user.user_id
    case.submitted_at = datetime.utcnow()
    case.updated_at   = datetime.utcnow()

    write_audit_log(
        db, actor=current_user, action="SAR_SUBMITTED_FOR_REVIEW",
        target_type="SARCase", target_id=case_id, request=request,
    )
    db.commit()
    db.refresh(case)
    return case


@sar_router.put(
    "/cases/{case_id}/review",
    response_model=SARCaseResponse,
    summary="Approve or reject a submitted case",
    tags=["SAR / CTR"],
)
async def review_sar_case(
    case_id: str,
    body: SARReviewRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_role("SENIOR_INVESTIGATOR", "SUPER_ADMIN")),
):
    case = _get_case_or_404(db, case_id)
    if case.status != "UNDER_REVIEW":
        raise HTTPException(400, detail=f"Case is '{case.status}', expected 'UNDER_REVIEW'.")

    case.status      = body.decision
    case.reviewed_by = current_user.user_id
    case.reviewed_at = datetime.utcnow()
    case.review_notes = body.review_notes
    case.updated_at  = datetime.utcnow()
    if body.decision == "REJECTED":
        case.rejection_reason = body.rejection_reason
        case.status = "REJECTED"

    write_audit_log(
        db, actor=current_user, action=f"SAR_{body.decision}",
        target_type="SARCase", target_id=case_id, request=request,
        details={"notes": body.review_notes, "rejection_reason": body.rejection_reason},
    )
    db.commit()
    db.refresh(case)
    return case


@sar_router.put(
    "/cases/{case_id}/file",
    response_model=SARCaseResponse,
    summary="Record that the case has been filed with the regulator",
    tags=["SAR / CTR"],
)
async def file_sar_case(
    case_id: str,
    body: SARFileRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_role("SENIOR_INVESTIGATOR", "SUPER_ADMIN")),
):
    case = _get_case_or_404(db, case_id)
    if case.status != "APPROVED":
        raise HTTPException(400, detail=f"Case is '{case.status}', expected 'APPROVED'.")

    case.status           = "FILED"
    case.filed_by         = body.filed_by or current_user.user_id
    case.filed_at         = datetime.utcnow()
    case.filing_reference = body.filing_reference
    case.filing_method    = body.filing_method
    case.is_overdue       = False   # filing after deadline still clears the flag
    case.updated_at       = datetime.utcnow()

    write_audit_log(
        db, actor=current_user, action="SAR_FILED",
        target_type="SARCase", target_id=case_id, request=request,
        details={"reference": body.filing_reference, "method": body.filing_method},
    )
    db.commit()
    db.refresh(case)
    return case


@sar_router.put(
    "/cases/{case_id}/close",
    response_model=SARCaseResponse,
    summary="Close / archive a case",
    tags=["SAR / CTR"],
)
async def close_sar_case(
    case_id: str,
    reason: str = Query(..., description="Reason for closing"),
    request: Request = None,
    db: Session = Depends(get_db),
    current_user=Depends(require_role("SENIOR_INVESTIGATOR", "SUPER_ADMIN")),
):
    case = _get_case_or_404(db, case_id)
    case.status     = "CLOSED"
    case.closed_at  = datetime.utcnow()
    case.updated_at = datetime.utcnow()
    case.review_notes = (case.review_notes or "") + f"\n[CLOSED] {reason}"

    write_audit_log(
        db, actor=current_user, action="SAR_CLOSED",
        target_type="SARCase", target_id=case_id, request=request,
        details={"reason": reason},
    )
    db.commit()
    db.refresh(case)
    return case


@sar_router.get(
    "/cases/{case_id}/deadline",
    response_model=SARDeadlineInfo,
    summary="Get deadline info and days-remaining for a case",
    tags=["SAR / CTR"],
)
async def get_case_deadline(
    case_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    case = _get_case_or_404(db, case_id)
    now  = datetime.utcnow()
    days_remaining = None
    if case.filing_due_at:
        days_remaining = (case.filing_due_at - now).days

    return SARDeadlineInfo(
        case_id=case.case_id,
        report_type=case.report_type,
        detected_at=case.detected_at,
        sar_deadline=case.sar_deadline,
        ctr_deadline=case.ctr_deadline,
        filing_due_at=case.filing_due_at,
        days_remaining=days_remaining,
        is_overdue=case.is_overdue,
        status=case.status,
    )


@sar_router.post(
    "/cases/auto-detect",
    response_model=SARCaseResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Auto-create SAR from an existing HIGH/CRITICAL alert",
    tags=["SAR / CTR"],
)
async def auto_detect_sar(
    alert_id: str = Query(..., description="Alert ID to escalate into a SAR"),
    request: Request = None,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    """
    Creates a pre-populated DRAFT SAR from an existing alert.
    Pulls linked transaction, customer, and amount data automatically.
    """
    alert = db.query(Alert).filter(Alert.alert_id == alert_id).first()
    if not alert:
        raise HTTPException(404, detail=f"Alert '{alert_id}' not found.")
    if alert.risk_level not in ("HIGH", "CRITICAL"):
        raise HTTPException(400, detail="Auto-detect only creates SARs for HIGH or CRITICAL alerts.")

    # Resolve linked transaction for amount / period info
    txn = db.query(Transaction).filter(Transaction.transaction_id == alert.transaction_id).first()
    customer_id = txn.customer_id if txn else None
    amount      = txn.amount if txn else None
    txn_date    = txn.timestamp if txn else None

    # Determine activity type from alert description
    activity_type = "UNKNOWN"
    desc = (alert.description or "").lower()
    for keyword, atype in [
        ("structur", "STRUCTURING"), ("layer", "LAYERING"), ("smurfing", "SMURFING"),
        ("round", "ROUND_TRIPPING"), ("wire", "WIRE_FRAUD"), ("sanction", "WIRE_FRAUD"),
    ]:
        if keyword in desc:
            activity_type = atype
            break

    report_type = "BOTH" if (amount and amount >= 10000) else "SAR"
    case_id     = f"CASE-{uuid.uuid4().hex[:8].upper()}"

    case = SARCase(
        case_id=case_id,
        report_type=report_type,
        title=f"[AUTO] {alert.title}",
        priority=5 if alert.risk_level == "CRITICAL" else 4,
        subject_customer_id=customer_id,
        linked_transaction_ids=[alert.transaction_id] if alert.transaction_id else None,
        linked_alert_ids=[alert_id],
        narrative=f"Auto-generated from alert {alert_id}.\n\n{alert.description or ''}",
        suspicious_activity_type=activity_type,
        total_amount_usd=amount,
        transaction_period_start=txn_date,
        transaction_period_end=txn_date,
        detected_at=datetime.utcnow(),
        detected_by=current_user.user_id,
        detection_method="ML",
        status="DRAFT",
    )
    _calc_deadlines(case, txn_date)

    db.add(case)
    write_audit_log(
        db, actor=current_user, action="SAR_AUTO_DETECTED",
        target_type="SARCase", target_id=case_id, request=request,
        details={"source_alert": alert_id, "report_type": report_type},
    )
    db.commit()
    db.refresh(case)
    return case
