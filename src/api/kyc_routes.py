"""
kyc_routes.py — KYC (individual) and KYB (corporate) management API.

Endpoints
---------
Customers (retail KYC)
  POST   /kyc/customers                      Create customer profile
  GET    /kyc/customers                      List customers (paginated)
  GET    /kyc/customers/{customer_id}        Get a single customer
  PATCH  /kyc/customers/{customer_id}        Update customer details
  PUT    /kyc/customers/{customer_id}/review Analyst KYC decision

Companies (corporate KYB)
  POST   /kyc/companies                      Create company profile
  GET    /kyc/companies                      List companies (paginated)
  GET    /kyc/companies/{company_id}         Get a single company
  PATCH  /kyc/companies/{company_id}         Update company details
  PUT    /kyc/companies/{company_id}/review  Analyst KYB decision
  GET    /kyc/companies/{company_id}/ubos    List all UBOs for a company

UBOs (Ultimate Beneficial Owners)
  POST   /kyc/ubos                           Add UBO to a company
  GET    /kyc/ubos/{ubo_id}                  Get a single UBO
  PUT    /kyc/ubos/{ubo_id}/verify           Analyst verification decision

Documents
  POST   /kyc/documents                      Register document metadata
  GET    /kyc/documents/{owner_id}           List documents for an owner
  PUT    /kyc/documents/{document_id}/review Review / accept / reject a document
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from api.auth import Roles, get_current_user, require_role, write_audit_log
from api.database import (
    Company,
    Customer,
    KYCDocument,
    UltimateBeneficialOwner,
    get_db,
)
from api.models import (
    CompanyCreateRequest,
    CompanyResponse,
    CompanyUpdateRequest,
    CustomerCreateRequest,
    CustomerResponse,
    CustomerUpdateRequest,
    KYCDocumentCreateRequest,
    KYCDocumentResponse,
    KYCDocumentReviewRequest,
    KybReviewRequest,
    KycReviewRequest,
    UBOCreateRequest,
    UBOResponse,
)

kyc_router = APIRouter()

# ─── Helper ───────────────────────────────────────────────────────────────────


def _short_id(prefix: str) -> str:
    """Generate a unique prefixed ID, e.g. CUST-A3F1B2C4."""
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


# =============================================================================
#  CUSTOMERS — Individual KYC
# =============================================================================

@kyc_router.post(
    "/customers",
    response_model=CustomerResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new individual KYC profile",
    tags=["KYC / KYB"],
)
async def create_customer(
    body: CustomerCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    """Create a retail customer KYC record. Requires ANALYST role or above."""
    # Ensure customer_id is unique
    if db.query(Customer).filter(Customer.customer_id == body.customer_id).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Customer '{body.customer_id}' already exists.",
        )

    customer = Customer(
        customer_id=body.customer_id,
        full_name=body.full_name,
        date_of_birth=body.date_of_birth,
        gender=body.gender,
        nationality=body.nationality,
        email=body.email,
        phone_number=body.phone_number,
        id_type=body.id_type,
        id_number=body.id_number,
        id_issue_date=body.id_issue_date,
        id_expiry_date=body.id_expiry_date,
        id_issuing_country=body.id_issuing_country,
        street_address=body.street_address,
        city=body.city,
        province=body.province,
        country=body.country,
        postal_code=body.postal_code,
        occupation=body.occupation,
        employer_name=body.employer_name,
        source_of_funds=body.source_of_funds,
        estimated_monthly_income_usd=body.estimated_monthly_income_usd,
        is_pep=body.is_pep,
        pep_details=body.pep_details,
        kyc_status="pending",
        kyc_tier=body.kyc_tier,
        risk_rating="medium",
        risk_score=50.0,
        account_age_days=0,
        linked_company_id=body.linked_company_id,
    )
    db.add(customer)

    write_audit_log(
        db,
        actor=current_user,
        action="KYC_CUSTOMER_CREATED",
        target_type="Customer",
        target_id=body.customer_id,
        request=request,
    )
    db.commit()
    db.refresh(customer)
    return customer


@kyc_router.get(
    "/customers",
    response_model=List[CustomerResponse],
    summary="List KYC customers (paginated)",
    tags=["KYC / KYB"],
)
async def list_customers(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    kyc_status: Optional[str] = None,
    risk_rating: Optional[str] = None,
    is_pep: Optional[bool] = None,
    search: Optional[str] = Query(None, description="Search by name, email, or customer_id"),
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    q = db.query(Customer)

    if kyc_status:
        q = q.filter(Customer.kyc_status == kyc_status)
    if risk_rating:
        q = q.filter(Customer.risk_rating == risk_rating)
    if is_pep is not None:
        q = q.filter(Customer.is_pep == is_pep)
    if search:
        like = f"%{search}%"
        q = q.filter(
            Customer.full_name.ilike(like)
            | Customer.email.ilike(like)
            | Customer.customer_id.ilike(like)
        )

    total = q.count()
    customers = q.order_by(Customer.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return customers


@kyc_router.get(
    "/customers/{customer_id}",
    response_model=CustomerResponse,
    summary="Get a single KYC customer profile",
    tags=["KYC / KYB"],
)
async def get_customer(
    customer_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    customer = db.query(Customer).filter(Customer.customer_id == customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail=f"Customer '{customer_id}' not found.")
    return customer


@kyc_router.patch(
    "/customers/{customer_id}",
    response_model=CustomerResponse,
    summary="Update customer KYC details",
    tags=["KYC / KYB"],
)
async def update_customer(
    customer_id: str,
    body: CustomerUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    customer = db.query(Customer).filter(Customer.customer_id == customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail=f"Customer '{customer_id}' not found.")

    update_data = body.model_dump(exclude_none=True)
    for field, value in update_data.items():
        setattr(customer, field, value)
    customer.updated_at = datetime.utcnow()

    write_audit_log(
        db,
        actor=current_user,
        action="KYC_CUSTOMER_UPDATED",
        target_type="Customer",
        target_id=customer_id,
        request=request,
        details=update_data,
    )
    db.commit()
    db.refresh(customer)
    return customer


@kyc_router.put(
    "/customers/{customer_id}/review",
    response_model=CustomerResponse,
    summary="Analyst KYC decision — approve, reject, or escalate tier",
    tags=["KYC / KYB"],
)
async def review_customer_kyc(
    customer_id: str,
    body: KycReviewRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_role("SENIOR_INVESTIGATOR", "SUPER_ADMIN")),
):
    """Requires SENIOR_INVESTIGATOR or SUPER_ADMIN."""
    customer = db.query(Customer).filter(Customer.customer_id == customer_id).first()
    if not customer:
        raise HTTPException(status_code=404, detail=f"Customer '{customer_id}' not found.")

    customer.kyc_status = body.status
    if body.kyc_tier:
        customer.kyc_tier = body.kyc_tier
    if body.status == "complete":
        customer.kyc_approved_at = datetime.utcnow()
        customer.kyc_reviewed_by = current_user.user_id
    if body.status == "rejected":
        customer.kyc_rejection_reason = body.rejection_reason
    customer.updated_at = datetime.utcnow()

    write_audit_log(
        db,
        actor=current_user,
        action=f"KYC_REVIEWED_{body.status.upper()}",
        target_type="Customer",
        target_id=customer_id,
        request=request,
        details={"status": body.status, "reason": body.rejection_reason},
    )
    db.commit()
    db.refresh(customer)
    return customer


# =============================================================================
#  COMPANIES — Corporate KYB
# =============================================================================

@kyc_router.post(
    "/companies",
    response_model=CompanyResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new corporate KYB profile",
    tags=["KYC / KYB"],
)
async def create_company(
    body: CompanyCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    if db.query(Company).filter(Company.company_id == body.company_id).first():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Company '{body.company_id}' already exists.",
        )

    company = Company(
        company_id=body.company_id,
        legal_name=body.legal_name,
        trading_name=body.trading_name,
        company_type=body.company_type,
        registration_number=body.registration_number,
        date_of_incorporation=body.date_of_incorporation,
        country_of_incorporation=body.country_of_incorporation,
        registered_address=body.registered_address,
        operating_address=body.operating_address,
        email=body.email,
        phone_number=body.phone_number,
        website=body.website,
        industry_code=body.industry_code,
        industry_description=body.industry_description,
        business_description=body.business_description,
        annual_revenue_usd=body.annual_revenue_usd,
        estimated_monthly_volume_usd=body.estimated_monthly_volume_usd,
        source_of_funds=body.source_of_funds,
        tax_id=body.tax_id,
        is_regulated_entity=body.is_regulated_entity,
        regulator_name=body.regulator_name,
        regulator_license=body.regulator_license,
        is_listed_company=body.is_listed_company,
        stock_exchange=body.stock_exchange,
        has_physical_presence=body.has_physical_presence,
        num_employees=body.num_employees,
        kyb_status="pending",
        kyb_tier=body.kyb_tier,
        risk_rating="medium",
        risk_score=50.0,
    )
    db.add(company)

    write_audit_log(
        db,
        actor=current_user,
        action="KYB_COMPANY_CREATED",
        target_type="Company",
        target_id=body.company_id,
        request=request,
    )
    db.commit()
    db.refresh(company)
    return company


@kyc_router.get(
    "/companies",
    response_model=List[CompanyResponse],
    summary="List KYB companies (paginated)",
    tags=["KYC / KYB"],
)
async def list_companies(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    kyb_status: Optional[str] = None,
    risk_rating: Optional[str] = None,
    is_shell_risk: Optional[bool] = None,
    search: Optional[str] = Query(None, description="Search by name, registration_number, or company_id"),
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    q = db.query(Company)
    if kyb_status:
        q = q.filter(Company.kyb_status == kyb_status)
    if risk_rating:
        q = q.filter(Company.risk_rating == risk_rating)
    if is_shell_risk is not None:
        q = q.filter(Company.is_shell_risk == is_shell_risk)
    if search:
        like = f"%{search}%"
        q = q.filter(
            Company.legal_name.ilike(like)
            | Company.trading_name.ilike(like)
            | Company.company_id.ilike(like)
            | Company.registration_number.ilike(like)
        )

    companies = q.order_by(Company.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return companies


@kyc_router.get(
    "/companies/{company_id}",
    response_model=CompanyResponse,
    summary="Get a single KYB company profile",
    tags=["KYC / KYB"],
)
async def get_company(
    company_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    company = db.query(Company).filter(Company.company_id == company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail=f"Company '{company_id}' not found.")
    return company


@kyc_router.patch(
    "/companies/{company_id}",
    response_model=CompanyResponse,
    summary="Update company KYB details",
    tags=["KYC / KYB"],
)
async def update_company(
    company_id: str,
    body: CompanyUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    company = db.query(Company).filter(Company.company_id == company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail=f"Company '{company_id}' not found.")

    update_data = body.model_dump(exclude_none=True)
    for field, value in update_data.items():
        setattr(company, field, value)
    company.updated_at = datetime.utcnow()

    write_audit_log(
        db,
        actor=current_user,
        action="KYB_COMPANY_UPDATED",
        target_type="Company",
        target_id=company_id,
        request=request,
        details=update_data,
    )
    db.commit()
    db.refresh(company)
    return company


@kyc_router.put(
    "/companies/{company_id}/review",
    response_model=CompanyResponse,
    summary="Analyst KYB decision — approve, reject, or escalate tier",
    tags=["KYC / KYB"],
)
async def review_company_kyb(
    company_id: str,
    body: KybReviewRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_role("SENIOR_INVESTIGATOR", "SUPER_ADMIN")),
):
    company = db.query(Company).filter(Company.company_id == company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail=f"Company '{company_id}' not found.")

    company.kyb_status = body.status
    if body.kyb_tier:
        company.kyb_tier = body.kyb_tier
    if body.status == "complete":
        company.kyb_approved_at = datetime.utcnow()
        company.kyb_reviewed_by = current_user.user_id
    if body.status == "rejected":
        company.kyb_rejection_reason = body.rejection_reason
    company.updated_at = datetime.utcnow()

    write_audit_log(
        db,
        actor=current_user,
        action=f"KYB_REVIEWED_{body.status.upper()}",
        target_type="Company",
        target_id=company_id,
        request=request,
        details={"status": body.status, "reason": body.rejection_reason},
    )
    db.commit()
    db.refresh(company)
    return company


@kyc_router.get(
    "/companies/{company_id}/ubos",
    response_model=List[UBOResponse],
    summary="List all UBOs for a company",
    tags=["KYC / KYB"],
)
async def list_company_ubos(
    company_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    company = db.query(Company).filter(Company.company_id == company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail=f"Company '{company_id}' not found.")
    return db.query(UltimateBeneficialOwner).filter(
        UltimateBeneficialOwner.company_id == company_id
    ).all()


# =============================================================================
#  UBOs — Ultimate Beneficial Owners
# =============================================================================

@kyc_router.post(
    "/ubos",
    response_model=UBOResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a UBO to a company",
    tags=["KYC / KYB"],
)
async def create_ubo(
    body: UBOCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    # Ensure the company exists
    company = db.query(Company).filter(Company.company_id == body.company_id).first()
    if not company:
        raise HTTPException(status_code=404, detail=f"Company '{body.company_id}' not found.")

    ubo = UltimateBeneficialOwner(
        ubo_id=_short_id("UBO"),
        company_id=body.company_id,
        full_name=body.full_name,
        date_of_birth=body.date_of_birth,
        nationality=body.nationality,
        country_of_residence=body.country_of_residence,
        id_type=body.id_type,
        id_number=body.id_number,
        id_expiry_date=body.id_expiry_date,
        ownership_percentage=body.ownership_percentage,
        control_type=body.control_type,
        role_title=body.role_title,
        linked_customer_id=body.linked_customer_id,
        is_pep=body.is_pep,
        pep_details=body.pep_details,
        is_sanctioned=body.is_sanctioned,
        verification_status="pending",
    )
    db.add(ubo)

    # Flag the company if any UBO is a PEP
    if body.is_pep:
        company.has_pep_connection = True

    write_audit_log(
        db,
        actor=current_user,
        action="UBO_CREATED",
        target_type="UBO",
        target_id=ubo.ubo_id,
        request=request,
        details={"company_id": body.company_id, "full_name": body.full_name},
    )
    db.commit()
    db.refresh(ubo)
    return ubo


@kyc_router.get(
    "/ubos/{ubo_id}",
    response_model=UBOResponse,
    summary="Get a single UBO record",
    tags=["KYC / KYB"],
)
async def get_ubo(
    ubo_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    ubo = db.query(UltimateBeneficialOwner).filter(
        UltimateBeneficialOwner.ubo_id == ubo_id
    ).first()
    if not ubo:
        raise HTTPException(status_code=404, detail=f"UBO '{ubo_id}' not found.")
    return ubo


@kyc_router.put(
    "/ubos/{ubo_id}/verify",
    response_model=UBOResponse,
    summary="Analyst UBO verification decision",
    tags=["KYC / KYB"],
)
async def verify_ubo(
    ubo_id: str,
    status: str = Query(..., description="verified | failed | pending"),
    notes: Optional[str] = Query(None),
    request: Request = None,
    db: Session = Depends(get_db),
    current_user=Depends(require_role("SENIOR_INVESTIGATOR", "SUPER_ADMIN")),
):
    if status not in ("verified", "failed", "pending"):
        raise HTTPException(status_code=400, detail="status must be 'verified', 'failed', or 'pending'.")

    ubo = db.query(UltimateBeneficialOwner).filter(
        UltimateBeneficialOwner.ubo_id == ubo_id
    ).first()
    if not ubo:
        raise HTTPException(status_code=404, detail=f"UBO '{ubo_id}' not found.")

    ubo.verification_status = status
    ubo.verified_by = current_user.user_id
    ubo.verified_at = datetime.utcnow() if status == "verified" else None
    if notes:
        ubo.notes = notes
    ubo.updated_at = datetime.utcnow()

    write_audit_log(
        db,
        actor=current_user,
        action=f"UBO_VERIFIED_{status.upper()}",
        target_type="UBO",
        target_id=ubo_id,
        request=request,
    )
    db.commit()
    db.refresh(ubo)
    return ubo


# =============================================================================
#  DOCUMENTS — KYC Document Registry
# =============================================================================

@kyc_router.post(
    "/documents",
    response_model=KYCDocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a KYC/KYB supporting document",
    tags=["KYC / KYB"],
)
async def register_document(
    body: KYCDocumentCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    doc = KYCDocument(
        document_id=_short_id("DOC"),
        owner_type=body.owner_type,
        owner_id=body.owner_id,
        document_type=body.document_type,
        document_number=body.document_number,
        issue_date=body.issue_date,
        expiry_date=body.expiry_date,
        issuing_authority=body.issuing_authority,
        file_name=body.file_name,
        file_path=body.file_path,
        file_hash_sha256=body.file_hash_sha256,
        file_size_bytes=body.file_size_bytes,
        mime_type=body.mime_type,
        status="pending",
    )
    db.add(doc)

    write_audit_log(
        db,
        actor=current_user,
        action="KYC_DOCUMENT_REGISTERED",
        target_type="KYCDocument",
        target_id=doc.document_id,
        request=request,
        details={"owner_type": body.owner_type, "owner_id": body.owner_id, "doc_type": body.document_type},
    )
    db.commit()
    db.refresh(doc)
    return doc


@kyc_router.get(
    "/documents/{owner_id}",
    response_model=List[KYCDocumentResponse],
    summary="List all documents for a customer, company, or UBO",
    tags=["KYC / KYB"],
)
async def list_documents(
    owner_id: str,
    owner_type: Optional[str] = Query(None, description="CUSTOMER | COMPANY | UBO"),
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    q = db.query(KYCDocument).filter(KYCDocument.owner_id == owner_id)
    if owner_type:
        q = q.filter(KYCDocument.owner_type == owner_type.upper())
    return q.order_by(KYCDocument.uploaded_at.desc()).all()


@kyc_router.put(
    "/documents/{document_id}/review",
    response_model=KYCDocumentResponse,
    summary="Accept, reject, or expire a document",
    tags=["KYC / KYB"],
)
async def review_document(
    document_id: str,
    body: KYCDocumentReviewRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_role("SENIOR_INVESTIGATOR", "SUPER_ADMIN")),
):
    doc = db.query(KYCDocument).filter(KYCDocument.document_id == document_id).first()
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document '{document_id}' not found.")

    doc.status = body.status
    doc.reviewed_by = current_user.user_id
    doc.reviewed_at = datetime.utcnow()
    if body.rejection_reason:
        doc.rejection_reason = body.rejection_reason
    doc.updated_at = datetime.utcnow()

    write_audit_log(
        db,
        actor=current_user,
        action=f"KYC_DOCUMENT_{body.status.upper()}",
        target_type="KYCDocument",
        target_id=document_id,
        request=request,
    )
    db.commit()
    db.refresh(doc)
    return doc
