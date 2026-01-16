from fastapi import FastAPI, HTTPException, Depends, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, FileResponse
from sqlalchemy.orm import Session
from typing import List
import time
import sys
from pathlib import Path
import uuid
from datetime import datetime, timedelta

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from api.models import (
    TransactionRequest, CustomerInfo, ScreeningResponse,
    AlertResponse, DashboardStats, HealthCheck, FraudResult, SanctionsResult
)
from api.database import get_db, init_db, Transaction, Alert, Customer
from sanctions_screening.integrated_screening import IntegratedAMLSystem

# Initialize FastAPI app
app = FastAPI(
    title="AML Fraud Detection API",
    description="Real-time AML screening with ML-based fraud detection and sanctions screening",
    version="1.0.0"
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize AML system (lazy loading)
aml_system = None

def get_aml_system():
    """Get or initialize AML system"""
    global aml_system
    if aml_system is None:
        print("🔄 Initializing AML system...")

        # Use absolute paths
        base_dir = Path(__file__).resolve().parent.parent.parent
        models_dir = base_dir / "data" / "models"
        sanctions_dir = base_dir / "data" / "sanctions_lists"

        aml_system = IntegratedAMLSystem(
            isolation_forest_path=str(models_dir / "isolation_forest_detector.pkl"),
            lightgbm_path=str(models_dir / "lightgbm_classifier.pkl"),
            feature_engineer_path=str(models_dir / "feature_engineer.pkl"),
            sanctions_list_path=str(sanctions_dir / "master_sanctions_list.csv")
        )
        print("✅ AML system initialized")
    return aml_system


@app.on_event("startup")
async def startup_event():
    """Initialize database on startup"""
    init_db()
    print("✅ API Server Started")

@app.get("/", response_class=HTMLResponse)
async def root():
    """Serve main landing page"""
    index_path = Path(__file__).parent / "index.html"
    with open(index_path, 'r', encoding='utf-8') as f:
        return f.read()


@app.get("/aml-dashboard", response_class=HTMLResponse)
async def aml_dashboard():
    """Serve AML transaction monitoring dashboard (Enhanced with graphs and detailed reports)"""
    dashboard_path = Path(__file__).parent / "enhanced_dashboard.html"
    with open(dashboard_path, 'r', encoding='utf-8') as f:
        return f.read()


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard_redirect():
    """Main dashboard - Enhanced AML dashboard with visualizations and reporting"""
    dashboard_path = Path(__file__).parent / "enhanced_dashboard.html"
    with open(dashboard_path, 'r', encoding='utf-8') as f:
        return f.read()


@app.get("/health", response_model=HealthCheck)
async def health_check():
    """Health check endpoint"""
    try:
        system = get_aml_system()
        services_status = {
            "fraud_detection": "operational",
            "sanctions_screening": "operational",
            "database": "operational"
        }
    except Exception as e:
        services_status = {
            "fraud_detection": "error",
            "sanctions_screening": "error",
            "database": "error"
        }
    
    return HealthCheck(
        status="healthy" if all(v == "operational" for v in services_status.values()) else "degraded",
        timestamp=datetime.utcnow().isoformat(),
        services=services_status,
        version="1.0.0"
    )


@app.post("/api/v1/screen", response_model=ScreeningResponse)
async def screen_transaction(
    request: TransactionRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
):
    """
    Screen a transaction for fraud and sanctions
    
    This endpoint performs:
    1. ML-based fraud detection (Isolation Forest + LightGBM)
    2. Sanctions list screening with fuzzy matching
    3. Risk assessment and decision making
    """
    start_time = time.time()
    
    try:
        # Get AML system
        system = get_aml_system()
        
        # Get customer info (mock for now)
        customer_info = {
            'customer_id': request.customer_id,
            'account_age_days': 365,
            'country': request.sender_country,
            'kyc_status': 'complete',
            'risk_rating': 'low'
        }
        
        # Prepare transaction dict
        transaction_dict = {
            'transaction_id': request.transaction_id,
            'timestamp': request.timestamp,
            'customer_id': request.customer_id,
            'amount': request.amount,
            'currency': request.currency,
            'transaction_type': request.transaction_type,
            'sender_country': request.sender_country,
            'receiver_country': request.receiver_country
        }
        
        # Screen transaction
        result = system.screen_transaction(
            transaction=transaction_dict,
            customer=customer_info,
            sender_name=request.sender_name,
            receiver_name=request.receiver_name
        )
        
        # Calculate processing time
        processing_time_ms = (time.time() - start_time) * 1000
        
        # Save to database in background
        background_tasks.add_task(
            save_transaction_to_db,
            db=db,
            request=request,
            result=result
        )
        
        # Create alert if needed
        if result['is_flagged']:
            background_tasks.add_task(
                create_alert,
                db=db,
                transaction_id=request.transaction_id,
                result=result
            )
        
        # Format response
        response = ScreeningResponse(
            transaction_id=result['transaction_id'],
            timestamp=result['timestamp'],
            amount=result['amount'],
            is_blocked=result['is_blocked'],
            is_flagged=result['is_flagged'],
            overall_risk_level=result['overall_risk_level'],
            fraud_result=FraudResult(
                is_fraud=result['fraud_detected'],
                confidence=result['fraud_confidence'],
                risk_level=result['fraud_risk_level'],
                isolation_forest_score=result['iso_score'],
                lightgbm_probability=result['lgb_probability'],
                models_agree=result['fraud_details']['models_agree']
            ),
            sanctions_result=SanctionsResult(
                transaction_sanctioned=result['sanctions_match'],
                overall_confidence=result['sanctions_confidence'],
                risk_level=result['sanctions_risk_level'],
                sender_sanctioned=result['sender_sanctioned'],
                receiver_sanctioned=result['receiver_sanctioned']
            ),
            actions=result['actions'],
            processing_time_ms=processing_time_ms,
            processed_at=datetime.utcnow().isoformat()
        )
        
        return response
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Screening failed: {str(e)}")


@app.get("/api/v1/alerts", response_model=List[AlertResponse])
async def get_alerts(
    status: str = None,
    risk_level: str = None,
    limit: int = 50,
    db: Session = Depends(get_db)
):
    """Get alerts with optional filtering"""
    query = db.query(Alert)
    
    if status:
        query = query.filter(Alert.status == status)
    if risk_level:
        query = query.filter(Alert.risk_level == risk_level)
    
    alerts = query.order_by(Alert.created_at.desc()).limit(limit).all()
    return alerts


@app.get("/api/v1/alerts/{alert_id}", response_model=AlertResponse)
async def get_alert(alert_id: str, db: Session = Depends(get_db)):
    """Get specific alert by ID"""
    alert = db.query(Alert).filter(Alert.alert_id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    return alert


@app.put("/api/v1/alerts/{alert_id}/status")
async def update_alert_status(
    alert_id: str,
    status: str,
    notes: str = None,
    db: Session = Depends(get_db)
):
    """Update alert status"""
    alert = db.query(Alert).filter(Alert.alert_id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    
    alert.status = status
    alert.updated_at = datetime.utcnow()
    
    if status == "CLOSED":
        alert.closed_at = datetime.utcnow()
    
    if notes:
        alert.notes = notes
    
    db.commit()
    
    return {"message": "Alert updated", "alert_id": alert_id, "status": status}


@app.get("/api/v1/transactions/{transaction_id}")
async def get_transaction(transaction_id: str, db: Session = Depends(get_db)):
    """Get transaction details"""
    transaction = db.query(Transaction).filter(Transaction.transaction_id == transaction_id).first()
    if not transaction:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return transaction


@app.get("/api/v1/stats", response_model=DashboardStats)
async def get_stats(db: Session = Depends(get_db)):
    """Get dashboard statistics"""
    
    # Total counts
    total_transactions = db.query(Transaction).count()
    flagged_transactions = db.query(Transaction).filter(Transaction.is_flagged == True).count()
    blocked_transactions = db.query(Transaction).filter(Transaction.is_blocked == True).count()
    
    # Alert counts
    open_alerts = db.query(Alert).filter(Alert.status == "OPEN").count()
    high_risk_alerts = db.query(Alert).filter(Alert.risk_level.in_(["HIGH", "CRITICAL"])).count()
    
    # Today's stats
    today = datetime.utcnow().date()
    transactions_today = db.query(Transaction).filter(
        Transaction.created_at >= datetime.combine(today, datetime.min.time())
    ).count()
    
    fraud_today = db.query(Transaction).filter(
        Transaction.created_at >= datetime.combine(today, datetime.min.time()),
        Transaction.is_fraud == True
    ).count()
    
    fraud_rate_today = (fraud_today / transactions_today * 100) if transactions_today > 0 else 0
    
    sanctions_today = db.query(Transaction).filter(
        Transaction.created_at >= datetime.combine(today, datetime.min.time()),
        Transaction.is_sanctioned == True
    ).count()
    
    return DashboardStats(
        total_transactions=total_transactions,
        flagged_transactions=flagged_transactions,
        blocked_transactions=blocked_transactions,
        open_alerts=open_alerts,
        high_risk_alerts=high_risk_alerts,
        transactions_today=transactions_today,
        fraud_rate_today=fraud_rate_today,
        sanctions_matches_today=sanctions_today,
        avg_processing_time_ms=85.5  # Mock value
    )


# Background task functions
def save_transaction_to_db(db: Session, request: TransactionRequest, result: dict):
    """Save transaction to database"""
    try:
        # Check if transaction already exists
        existing = db.query(Transaction).filter(
            Transaction.transaction_id == request.transaction_id
        ).first()

        if existing:
            # Update existing transaction instead of inserting
            existing.is_fraud = result['fraud_detected']
            existing.fraud_confidence = result['fraud_confidence']
            existing.fraud_risk_level = result['fraud_risk_level']
            existing.is_sanctioned = result['sanctions_match']
            existing.sanctions_confidence = result['sanctions_confidence']
            existing.overall_risk_level = result['overall_risk_level']
            existing.is_blocked = result['is_blocked']
            existing.is_flagged = result['is_flagged']
            existing.fraud_details = result['fraud_details']
            existing.sanctions_details = result['sanctions_details']
        else:
            # Insert new transaction
            transaction = Transaction(
                transaction_id=request.transaction_id,
                timestamp=request.timestamp,
                customer_id=request.customer_id,
                amount=request.amount,
                currency=request.currency,
                transaction_type=request.transaction_type,
                sender_country=request.sender_country,
                receiver_country=request.receiver_country,
                is_fraud=result['fraud_detected'],
                fraud_confidence=result['fraud_confidence'],
                fraud_risk_level=result['fraud_risk_level'],
                is_sanctioned=result['sanctions_match'],
                sanctions_confidence=result['sanctions_confidence'],
                overall_risk_level=result['overall_risk_level'],
                is_blocked=result['is_blocked'],
                is_flagged=result['is_flagged'],
                fraud_details=result['fraud_details'],
                sanctions_details=result['sanctions_details']
            )
            db.add(transaction)

        db.commit()
    except Exception as e:
        print(f"Error saving transaction: {e}")
        db.rollback()


def create_alert(db: Session, transaction_id: str, result: dict):
    """Create alert for flagged transaction"""
    try:
        alert_type = []
        if result['fraud_detected']:
            alert_type.append("FRAUD")
        if result['sanctions_match']:
            alert_type.append("SANCTIONS")
        
        alert_type_str = "_".join(alert_type) if alert_type else "UNKNOWN"
        
        title = f"{result['overall_risk_level']} Risk Transaction Detected"
        
        description_parts = []
        if result['fraud_detected']:
            description_parts.append(f"Fraud confidence: {result['fraud_confidence']:.2%}")
        if result['sanctions_match']:
            description_parts.append(f"Sanctions match confidence: {result['sanctions_confidence']:.2%}")
        
        description = " | ".join(description_parts)
        
        alert = Alert(
            alert_id=f"ALR{uuid.uuid4().hex[:8].upper()}",
            transaction_id=transaction_id,
            alert_type=alert_type_str,
            risk_level=result['overall_risk_level'],
            title=title,
            description=description,
            status="OPEN",
            priority=5 if result['overall_risk_level'] == "CRITICAL" else 
                     4 if result['overall_risk_level'] == "HIGH" else 
                     3 if result['overall_risk_level'] == "MEDIUM" else 2,
            actions_required=result['actions']
        )
        
        db.add(alert)
        db.commit()
    except Exception as e:
        print(f"Error creating alert: {e}")
        db.rollback()

@app.get("/enhanced-dashboard", response_class=HTMLResponse)
async def enhanced_dashboard():
    """Serve enhanced demo dashboard"""
    dashboard_path = Path(__file__).parent / "enhanced_dashboard.html"
    with open(dashboard_path, 'r', encoding='utf-8') as f:
        return f.read()



if __name__ == "__main__":
    import uvicorn
    print("\n🚀 Starting AML API Server...")
    print("📊 Dashboard: http://localhost:8000/dashboard")
    print("🎯 Enhanced Demo: http://localhost:8000/enhanced-dashboard")
    print("📖 API Docs: http://localhost:8000/docs")
    uvicorn.run(app, host="0.0.0.0", port=8000)