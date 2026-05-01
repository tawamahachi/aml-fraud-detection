import asyncio
import os
import sys
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from sqlalchemy.orm import Session
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

# Set UTF-8 encoding for Windows console (prevents emoji UnicodeEncodeError)
os.environ["PYTHONIOENCODING"] = "utf-8"

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

# Configure structured logging as early as possible (before other imports log anything)
from api.logging_config import configure_logging
configure_logging(
    log_level=os.getenv("LOG_LEVEL", "INFO"),
    log_file=os.getenv("LOG_FILE", "logs/aml_system.log"),
)

import logging
_logger = logging.getLogger(__name__)

from api.auth import Roles, get_current_user, require_role, write_audit_log
from api.auth_routes import auth_router
from api.kyc_routes import kyc_router
from api.sar_routes import sar_router
from api.model_registry import model_registry_router, seed_current_models, get_production_model_path
from api.database import (
    Alert,
    AuditLog,
    Base,
    Company,
    Customer,
    CustomerCooldown,
    FeedbackEntry,
    KYCDocument,
    ModelVersion,
    SARCase,
    SessionLocal,
    Transaction,
    UltimateBeneficialOwner,
    User,
    get_db,
    init_db,
)
from api.models import (
    AlertResponse,
    CustomerInfo,
    DashboardStats,
    FraudResult,
    GraphRiskResponse,
    GraphSubgraphResponse,
    GraphPatternListResponse,
    GraphPatternPage,
    GraphFeatures,
    GraphPattern,
    HealthCheck,
    ManualDecisionRequest,
    ManualDecisionResponse,
    SanctionsResult,
    ScreeningResponse,
    TransactionRequest,
)
from sanctions_screening.integrated_screening import IntegratedAMLSystem

# Graph DB layer — fail-open: imported lazily so the API boots without Neo4j
try:
    import fraud_detection.graph_db as graph_db
    from fraud_detection.graph_features import get_graph_features
    from fraud_detection.aml_patterns import detect_patterns
    _GRAPH_AVAILABLE = True
except ImportError:
    _GRAPH_AVAILABLE = False
    graph_db = None

# Initialize FastAPI app
app = FastAPI(
    title="AML Fraud Detection API — Zimbabwe",
    description="Real-time AML screening with ML-based fraud detection, sanctions screening, and RBZ compliance for Zimbabwe",
    version="1.0.0",
)

# Rate limiter — key by client IP address
limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# CORS — read allowed origins from env; never use wildcard with credentials in production
_raw_origins = os.getenv("ALLOWED_ORIGINS", "http://localhost:8000,http://127.0.0.1:8000")
_allowed_origins = [o.strip() for o in _raw_origins.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)

# Mount static assets (auth.js, etc.) — directory is created automatically if absent
_static_dir = Path(__file__).parent / "static"
_static_dir.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(_static_dir)), name="static")

# Auth router — all /auth/* endpoints (login, logout, user management, audit logs)
app.include_router(auth_router, prefix="/auth", tags=["Authentication"])

# KYC/KYB router — customer profiles, companies, UBOs, documents
app.include_router(kyc_router, prefix="/kyc", tags=["KYC / KYB"])

# SAR/CTR case management
app.include_router(sar_router, prefix="/sar", tags=["SAR / CTR"])

# ML model registry
app.include_router(model_registry_router, prefix="/api/v1/models", tags=["Model Registry"])

# ─── Global exception handlers ───────────────────────────────────────────────


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    """Standardised JSON error body for all HTTP errors."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error_code": f"HTTP_{exc.status_code}",
            "message": exc.detail,
            "timestamp": datetime.utcnow().isoformat(),
        },
        headers=getattr(exc, "headers", None),
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Return 422 validation errors in a clean, consistent format."""
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "error_code": "VALIDATION_ERROR",
            "message": "Request validation failed.",
            "detail": exc.errors(),
            "timestamp": datetime.utcnow().isoformat(),
        },
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Catch-all: log the error but never expose internal stack traces."""
    import logging
    logging.getLogger(__name__).exception(
        "Unhandled exception on %s %s", request.method, request.url.path
    )
    return JSONResponse(
        status_code=500,
        content={
            "error_code": "INTERNAL_SERVER_ERROR",
            "message": "An unexpected error occurred. Please contact support.",
            "timestamp": datetime.utcnow().isoformat(),
        },
    )


# Live-tunable thresholds (initialized from env, updated via admin endpoints without restart)
_live_thresholds = {
    "lgb_fraud_threshold": float(os.getenv("LGB_FRAUD_THRESHOLD", 0.55)),
    "iso_anomaly_threshold": float(os.getenv("ISO_ANOMALY_THRESHOLD", 0.55)),
    "cooldown_days": int(os.getenv("COOLDOWN_DAYS", 30)),
}

# Initialize AML system (lazy loading)
aml_system = None


def get_aml_system():
    """Get or initialize AML system — reads model paths from the registry."""
    global aml_system
    if aml_system is None:
        print("Initializing AML system...")

        base_dir = Path(__file__).resolve().parent.parent.parent

        # Resolve paths through the model registry (falls back to hardcoded path)
        _reg_db = SessionLocal()
        try:
            iso_path  = get_production_model_path(_reg_db, "isolation_forest")
            lgb_path  = get_production_model_path(_reg_db, "lightgbm_classifier")
            feat_path = get_production_model_path(_reg_db, "feature_engineer")
        finally:
            _reg_db.close()

        # Resolve relative paths against base_dir
        def _abs(p: str) -> str:
            resolved = Path(p)
            return str(resolved if resolved.is_absolute() else base_dir / resolved)

        sanctions_dir = base_dir / "data" / "sanctions_lists"

        aml_system = IntegratedAMLSystem(
            isolation_forest_path=_abs(iso_path),
            lightgbm_path=_abs(lgb_path),
            feature_engineer_path=_abs(feat_path),
            sanctions_list_path=str(sanctions_dir / "master_sanctions_list.csv"),
            use_api_sanctions=False,
            iso_threshold=_live_thresholds["iso_anomaly_threshold"],
            lgb_threshold=_live_thresholds["lgb_fraud_threshold"],
        )
        print("[OK] AML system initialized")
    return aml_system


@app.on_event("startup")
async def startup_event():
    """Initialize database, seed model registry, and connect to Neo4j."""
    init_db()
    print("[OK] Database initialized")

    # Seed model registry with existing .pkl files (idempotent)
    _reg_db = SessionLocal()
    try:
        seed_current_models(_reg_db)
        print("[OK] Model registry seeded")
    finally:
        _reg_db.close()

    # Attempt Neo4j connection (non-blocking: API boots regardless)
    if _GRAPH_AVAILABLE:
        try:
            connected = graph_db.is_connected()
            neo4j_status = "connected" if connected else "unreachable — graph features disabled (fail-open)"
            print(f"[{'OK' if connected else 'WARN'}] Neo4j {neo4j_status}")

            # Incremental backfill: only sync transactions newer than the last
            # synced watermark stored in a small sentinel file.
            if connected:
                try:
                    _watermark_file = Path(__file__).resolve().parent.parent.parent / "data" / ".neo4j_watermark"
                    _watermark = None
                    if _watermark_file.exists():
                        try:
                            _watermark = datetime.fromisoformat(_watermark_file.read_text().strip())
                        except Exception:
                            _watermark = None

                    _db = SessionLocal()
                    try:
                        query = _db.query(Transaction)
                        if _watermark:
                            query = query.filter(Transaction.created_at > _watermark)
                        txns = query.order_by(Transaction.created_at.asc()).all()
                        count = 0
                        _newest_ts = _watermark
                        for t in txns:
                            details = t.fraud_details or {}
                            receiver_name = details.get("receiver_name", "UNKNOWN")
                            receiver_id = (
                                details.get("receiver_id")
                                or (receiver_name.upper().replace(" ", "_") if receiver_name else "UNKNOWN")
                            )
                            graph_db.upsert_transaction({
                                "sender_id":        t.customer_id or "UNKNOWN",
                                "receiver_id":      receiver_id,
                                "transaction_id":   t.transaction_id,
                                "amount":           t.amount or 0,
                                "currency":         t.currency or "USD",
                                "timestamp":        t.timestamp.isoformat() if t.timestamp else "",
                                "sender_country":   t.sender_country,
                                "receiver_country": t.receiver_country,
                            })
                            count += 1
                            if t.created_at and (_newest_ts is None or t.created_at > _newest_ts):
                                _newest_ts = t.created_at
                        if _newest_ts:
                            _watermark_file.parent.mkdir(parents=True, exist_ok=True)
                            _watermark_file.write_text(_newest_ts.isoformat())
                        print(f"[OK] Neo4j incremental sync: {count} new transactions pushed")
                    finally:
                        _db.close()
                except Exception as exc:
                    print(f"[WARN] Neo4j auto-backfill failed: {exc}")
        except Exception as exc:
            print(f"[WARN] Neo4j startup check failed: {exc}")
    else:
        print("[INFO] neo4j driver not installed — graph features disabled")

    # Launch background Neo4j watchdog (auto-reconnects if Neo4j restarts)
    if _GRAPH_AVAILABLE:
        app.state.neo4j_reconnect_task = asyncio.create_task(_neo4j_reconnect_loop())
        print("[OK] Neo4j watchdog started (auto-reconnect every 30s)")

    print("[OK] API Server Started")


@app.on_event("shutdown")
async def shutdown_event():
    """Gracefully close Neo4j driver and cancel reconnect task on app shutdown."""
    # Cancel background reconnect loop
    task = getattr(app.state, "neo4j_reconnect_task", None)
    if task and not task.done():
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    if _GRAPH_AVAILABLE and graph_db:
        graph_db.close()
        print("[OK] Neo4j driver closed")


async def _neo4j_reconnect_loop():
    """
    Background coroutine that monitors Neo4j connectivity.

    - Checks every 30 s while Neo4j is DOWN.
    - Calls graph_db.reconnect() when a reconnect is needed.
    - Backs off to a 60 s heartbeat once Neo4j is UP.
    - Logs a clear message on first successful reconnect so the operator
      knows the graph features came back online without restarting the API.
    """
    if not _GRAPH_AVAILABLE or graph_db is None:
        return

    was_connected = graph_db.is_connected()
    _logger.info("[Neo4j watchdog] started (initial state: %s)",
                 "connected" if was_connected else "disconnected")

    while True:
        try:
            now_connected = graph_db.is_connected()

            if not now_connected:
                _logger.warning("[Neo4j watchdog] connection lost — attempting reconnect...")
                success = graph_db.reconnect()
                if success:
                    _logger.info("[Neo4j watchdog] reconnected successfully — graph endpoints restored")
                    was_connected = True
                    await asyncio.sleep(60)   # heartbeat when healthy
                else:
                    was_connected = False
                    await asyncio.sleep(30)   # retry sooner when still down
            else:
                if not was_connected:
                    _logger.info("[Neo4j watchdog] connection restored externally")
                was_connected = True
                await asyncio.sleep(60)       # regular heartbeat

        except asyncio.CancelledError:
            _logger.info("[Neo4j watchdog] shutting down")
            return
        except Exception as exc:
            _logger.error("[Neo4j watchdog] unexpected error: %s", exc)
            await asyncio.sleep(30)



@app.get("/login", response_class=HTMLResponse, include_in_schema=False)
async def login_page_redirect():
    """Convenience shortcut — redirects the browser to the /auth/login page."""
    from fastapi.responses import RedirectResponse

    return RedirectResponse(url="/auth/login", status_code=302)


@app.get("/access-control", response_class=HTMLResponse, include_in_schema=False)
async def access_control_page():
    """
    Access Control Console — SUPER_ADMIN only.

    The HTML shell is served without a server-side token check so that the
    browser can receive the page and let auth.js run.  auth.js immediately
    redirects unauthenticated visitors to /auth/login, and the inline
    client-side role guard redirects non-SUPER_ADMIN users back to /.

    All data endpoints this page calls (/auth/users, /auth/audit-logs, etc.)
    are still fully protected server-side by require_role(SUPER_ADMIN).
    """
    path = Path(__file__).parent / "access_control.html"
    if not path.exists():
        raise HTTPException(status_code=404, detail="Access control page not found.")
    return path.read_text(encoding="utf-8")


@app.get("/", response_class=HTMLResponse)
async def root():
    """Serve AML Sentinel dashboard as main landing page"""
    path = Path(__file__).parent / "aml_monitor.html"
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard_redirect():
    """Main dashboard — AML Sentinel command center"""
    path = Path(__file__).parent / "aml_monitor.html"
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


@app.get("/aml-dashboard", response_class=HTMLResponse)
async def aml_dashboard():
    """AML Sentinel dashboard (alias)"""
    path = Path(__file__).parent / "aml_monitor.html"
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


@app.get("/submit", response_class=HTMLResponse)
async def manual_submit():
    """Manual transaction submission form"""
    path = Path(__file__).parent / "manual_submit.html"
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


@app.get("/enhanced-dashboard", response_class=HTMLResponse)
async def enhanced_dashboard():
    """Legacy enhanced dashboard"""
    dashboard_path = Path(__file__).parent / "enhanced_dashboard.html"
    with open(dashboard_path, "r", encoding="utf-8") as f:
        return f.read()


@app.get("/classic", response_class=HTMLResponse)
async def classic_landing():
    """Classic landing page"""
    index_path = Path(__file__).parent / "index.html"
    with open(index_path, "r", encoding="utf-8") as f:
        return f.read()


# --- New Dashboard Designs ---


@app.get("/dashboard-hub", response_class=HTMLResponse)
async def dashboard_hub():
    """Hub to select different dashboard designs"""
    path = Path(__file__).parent / "dashboard_hub.html"
    if not path.exists():
        return HTMLResponse(content="<h1>Dashboard Hub not found</h1>", status_code=404)
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


@app.get("/dashboard-design-1", response_class=HTMLResponse)
async def dashboard_design_1():
    """Dark Fintech / Cyberpunk Design"""
    path = Path(__file__).parent / "dashboard_design_1_dark_fintech.html"
    if not path.exists():
        return HTMLResponse(content="<h1>Design 1 not found</h1>", status_code=404)
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


@app.get("/dashboard-design-2", response_class=HTMLResponse)
async def dashboard_design_2():
    """Enterprise Light / Corporate Design"""
    path = Path(__file__).parent / "dashboard_design_2_enterprise_light.html"
    if not path.exists():
        return HTMLResponse(content="<h1>Design 2 not found</h1>", status_code=404)
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


@app.get("/dashboard-design-3", response_class=HTMLResponse)
async def dashboard_design_3():
    """Analyst Dense / Data Heavy Design"""
    path = Path(__file__).parent / "dashboard_design_3_analyst_dense.html"
    if not path.exists():
        return HTMLResponse(content="<h1>Design 3 not found</h1>", status_code=404)
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


@app.get("/dashboard-design-4", response_class=HTMLResponse)
async def dashboard_design_4():
    """Minimalist Design"""
    path = Path(__file__).parent / "dashboard_design_4_minimalist.html"
    if not path.exists():
        return HTMLResponse(content="<h1>Design 4 not found</h1>", status_code=404)
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


@app.get("/dashboard-design-5", response_class=HTMLResponse)
async def dashboard_design_5():
    """Glassmorphism / Modern Design"""
    path = Path(__file__).parent / "dashboard_design_5_glassmorphism.html"
    if not path.exists():
        return HTMLResponse(content="<h1>Design 5 not found</h1>", status_code=404)
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


@app.get("/dashboard-design-6", response_class=HTMLResponse)
async def dashboard_design_6():
    """Command Center Design"""
    path = Path(__file__).parent / "dashboard_design_6_command_center.html"
    if not path.exists():
        return HTMLResponse(content="<h1>Design 6 not found</h1>", status_code=404)
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


@app.get("/dashboard-design-7", response_class=HTMLResponse)
async def dashboard_design_7():
    """Retro CRT Terminal Design"""
    path = Path(__file__).parent / "dashboard_design_7_retro_terminal.html"
    if not path.exists():
        return HTMLResponse(content="<h1>Design 7 not found</h1>", status_code=404)
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


@app.get("/dashboard-design-8", response_class=HTMLResponse)
async def dashboard_design_8():
    """Neon Horizon Design"""
    path = Path(__file__).parent / "dashboard_design_8_neon_horizon.html"
    if not path.exists():
        return HTMLResponse(content="<h1>Design 8 not found</h1>", status_code=404)
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


@app.get("/dashboard-design-9", response_class=HTMLResponse)
async def dashboard_design_9():
    """Nordic Clean Design"""
    path = Path(__file__).parent / "dashboard_design_9_nordic_clean.html"
    if not path.exists():
        return HTMLResponse(content="<h1>Design 9 not found</h1>", status_code=404)
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


@app.get("/dashboard-design-10", response_class=HTMLResponse)
async def dashboard_design_10():
    """Sentinel Pro Design"""
    path = Path(__file__).parent / "dashboard_design_10_sentinel_pro.html"
    if not path.exists():
        return HTMLResponse(content="<h1>Design 10 not found</h1>", status_code=404)
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


@app.get("/health")
async def health_check():
    """
    Detailed health check — reports status of each dependency individually.
    Returns 200 when all healthy, 503 when any dependency is degraded.
    """
    from api.database import SessionLocal, engine
    import sqlalchemy

    result: Dict[str, Any] = {
        "timestamp": datetime.utcnow().isoformat(),
        "version": "1.0.0",
        "services": {},
    }

    # --- Database ---
    try:
        t0 = time.perf_counter()
        with engine.connect() as conn:
            conn.execute(sqlalchemy.text("SELECT 1"))
        db_ms = round((time.perf_counter() - t0) * 1000, 1)
        result["services"]["database"] = {"status": "ok", "latency_ms": db_ms}
    except Exception as e:
        result["services"]["database"] = {"status": "error", "detail": str(e)}

    # --- Neo4j ---
    if _GRAPH_AVAILABLE:
        try:
            t0 = time.perf_counter()
            neo4j_ok = graph_db.is_connected()
            neo4j_ms = round((time.perf_counter() - t0) * 1000, 1)
            result["services"]["neo4j"] = (
                {"status": "ok", "latency_ms": neo4j_ms}
                if neo4j_ok
                else {"status": "unreachable"}
            )
        except Exception as e:
            result["services"]["neo4j"] = {"status": "error", "detail": str(e)}
    else:
        result["services"]["neo4j"] = {"status": "disabled", "detail": "driver not installed"}

    # --- ML models ---
    try:
        _ = get_aml_system()
        result["services"]["ml_models"] = {"status": "ok"}
    except Exception as e:
        result["services"]["ml_models"] = {"status": "error", "detail": str(e)}

    all_ok = all(
        s.get("status") in ("ok", "disabled")
        for s in result["services"].values()
    )
    result["status"] = "healthy" if all_ok else "degraded"

    return JSONResponse(
        status_code=200 if all_ok else 503,
        content=result,
    )


@app.post("/api/v1/screen", response_model=ScreeningResponse)
async def screen_transaction(
    request: TransactionRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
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

        # Get real customer info from the database
        customer = db.query(Customer).filter(Customer.customer_id == request.customer_id).first()
        
        if customer:
            customer_info = {
                "customer_id": customer.customer_id,
                "account_age_days": customer.account_age_days if customer.account_age_days is not None else 365,
                "country": customer.country or request.sender_country,
                "kyc_status": customer.kyc_status or "complete",
                "risk_rating": customer.risk_rating or "low",
            }
            
            # Optionally update last transaction timestamp
            customer.last_transaction_at = datetime.utcnow()
            customer.total_transactions = (customer.total_transactions or 0) + 1
            db.commit()
        else:
            # First-time customer: create a real record with default risk assumptions
            customer_info = {
                "customer_id": request.customer_id,
                "account_age_days": 1,
                "country": request.sender_country,
                "kyc_status": "pending",
                "risk_rating": "medium",
            }
            
            new_customer = Customer(
                customer_id=request.customer_id,
                name=request.sender_name or request.customer_id,
                country=request.sender_country,
                account_age_days=1,
                kyc_status="pending",
                risk_rating="medium",
                total_transactions=1,
                last_transaction_at=datetime.utcnow()
            )
            db.add(new_customer)
            db.commit()

        # Prepare transaction dict
        transaction_dict = {
            "transaction_id": request.transaction_id,
            "timestamp": request.timestamp,
            "customer_id": request.customer_id,
            "amount": request.amount,
            "currency": request.currency,
            "transaction_type": request.transaction_type,
            "sender_country": request.sender_country,
            "receiver_country": request.receiver_country,
        }

        # Check if customer is on cooldown (suppresses rule-based checks)
        cooldown_active = (
            db.query(CustomerCooldown)
            .filter(
                CustomerCooldown.customer_id == request.customer_id,
                CustomerCooldown.is_active == True,
                CustomerCooldown.expires_at > datetime.utcnow(),
            )
            .first()
            is not None
        )

        # Fetch customer's recent transaction history from the DB so that the
        # fraud models can compute real velocity and amount-relative features
        # instead of neutral defaults (which caused the same LGB % every time).
        history_cutoff = datetime.utcnow() - timedelta(days=30)
        history_rows = (
            db.query(Transaction)
            .filter(
                Transaction.customer_id == request.customer_id,
                Transaction.timestamp >= history_cutoff,
                Transaction.transaction_id != request.transaction_id,
            )
            .order_by(Transaction.timestamp)
            .limit(50)
            .all()
        )

        transaction_history = [
            {
                "transaction_id": t.transaction_id,
                "customer_id": t.customer_id,
                "amount": t.amount or 0.0,
                "currency": t.currency or "USD",
                "transaction_type": t.transaction_type or "ecocash_transfer",
                "sender_country": t.sender_country or "ZW",
                "receiver_country": t.receiver_country or "ZW",
                "timestamp": t.timestamp,
            }
            for t in history_rows
        ] or None

        # Screen transaction
        result = system.screen_transaction(
            transaction=transaction_dict,
            customer=customer_info,
            sender_name=request.sender_name,
            receiver_name=request.receiver_name,
            on_cooldown=cooldown_active,
            transaction_history=transaction_history,
        )

        # Calculate processing time
        processing_time_ms = (time.time() - start_time) * 1000

        # Save to database in background
        background_tasks.add_task(
            save_transaction_to_db, db=db, request=request, result=result
        )

        # Create alert if needed
        if result["is_flagged"]:
            background_tasks.add_task(
                create_alert,
                db=db,
                transaction_id=request.transaction_id,
                result=result,
            )

        # Format response
        response = ScreeningResponse(
            transaction_id=result["transaction_id"],
            timestamp=result["timestamp"],
            amount=result["amount"],
            is_blocked=result["is_blocked"],
            is_flagged=result["is_flagged"],
            overall_risk_level=result["overall_risk_level"],
            fraud_result=FraudResult(
                is_fraud=result["fraud_detected"],
                confidence=result["fraud_confidence"],
                risk_level=result["fraud_risk_level"],
                isolation_forest_score=result["iso_score"],
                lightgbm_probability=result["lgb_probability"],
                models_agree=result["fraud_details"]["models_agree"],
            ),
            sanctions_result=SanctionsResult(
                transaction_sanctioned=result["sanctions_match"],
                overall_confidence=result["sanctions_confidence"],
                risk_level=result["sanctions_risk_level"],
                sender_sanctioned=result["sender_sanctioned"],
                receiver_sanctioned=result["receiver_sanctioned"],
                matched_entities=result.get("matched_entities", []),
            ),
            actions=result["actions"],
            explanations=result.get("explanations", []),
            fraud_patterns=result.get("fraud_patterns", []),
            processing_time_ms=processing_time_ms,
            processed_at=datetime.utcnow().isoformat(),
        )

        return response

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Screening failed: {str(e)}")


@app.get("/api/v1/alerts", response_model=List[AlertResponse])
async def get_alerts(
    status: str = None,
    risk_level: str = None,
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.ALL)),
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
async def get_alert(
    alert_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.ALL)),
):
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
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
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
async def get_transaction(
    transaction_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.ALL)),
):
    """Get transaction details"""
    transaction = (
        db.query(Transaction)
        .filter(Transaction.transaction_id == transaction_id)
        .first()
    )
    if not transaction:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return transaction


@app.post(
    "/api/v1/transactions/{transaction_id}/decision",
    response_model=ManualDecisionResponse,
)
async def apply_manual_decision(
    transaction_id: str,
    payload: ManualDecisionRequest,
    http_request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    """Apply analyst decision (APPROVE/BLOCK) and sync alert state."""
    transaction = (
        db.query(Transaction)
        .filter(Transaction.transaction_id == transaction_id)
        .first()
    )
    if not transaction:
        raise HTTPException(status_code=404, detail="Transaction not found")

    decision = payload.decision.upper()
    reviewed_by = current_user.username
    reason = (payload.reason or "").strip()

    # Prefer unresolved alert for this transaction; if none, fall back to latest alert.
    alert = (
        db.query(Alert)
        .filter(
            Alert.transaction_id == transaction_id,
            Alert.status.in_(["OPEN", "INVESTIGATING"]),
        )
        .order_by(Alert.created_at.desc())
        .first()
    )
    if not alert:
        alert = (
            db.query(Alert)
            .filter(Alert.transaction_id == transaction_id)
            .order_by(Alert.created_at.desc())
            .first()
        )

    now = datetime.utcnow()

    if decision == "APPROVE":
        transaction.is_flagged = False
        transaction.is_blocked = False
        if transaction.overall_risk_level in ["HIGH", "CRITICAL"]:
            transaction.overall_risk_level = "LOW"
        message = "Transaction approved by analyst"
        target_alert_status = "FALSE_POSITIVE"
    else:
        transaction.is_flagged = True
        transaction.is_blocked = True
        if transaction.overall_risk_level == "LOW":
            transaction.overall_risk_level = "HIGH"
        message = "Transaction blocked by analyst"
        target_alert_status = "CLOSED"

    transaction.processed_by = reviewed_by
    transaction.processed_at = now

    fraud_details = transaction.fraud_details or {}
    fraud_details["manual_decision"] = {
        "decision": decision,
        "reviewed_by": reviewed_by,
        "reason": reason or None,
        "reviewed_at": now.isoformat(),
    }
    transaction.fraud_details = fraud_details

    alert_id = None
    alert_status = None
    if alert:
        alert.status = target_alert_status
        alert.updated_at = now
        if target_alert_status in ["CLOSED", "FALSE_POSITIVE"]:
            alert.closed_at = now

        note_line = f"[{now.isoformat()}] Decision={decision}, reviewer={reviewed_by}"
        if reason:
            note_line += f", reason={reason}"
        alert.notes = (
            f"{alert.notes}\n{note_line}".strip() if alert.notes else note_line
        )

        alert_id = alert.alert_id
        alert_status = alert.status

    # --- Feedback loop: record analyst label for future retraining ---
    fraud_details_snap = transaction.fraud_details or {}
    feedback = FeedbackEntry(
        transaction_id=transaction.transaction_id,
        customer_id=transaction.customer_id or "",
        label=0 if decision == "APPROVE" else 1,
        lgb_probability=fraud_details_snap.get("lightgbm_probability", 0.0),
        iso_score=fraud_details_snap.get("isolation_forest_score", 0.0),
        amount=transaction.amount or 0.0,
        reviewed_by=reviewed_by,
        reason=reason or None,
    )
    db.add(feedback)

    if decision == "APPROVE":
        # Cooldown: suppress rule-based alerts for this customer for N days
        cooldown_days = _live_thresholds["cooldown_days"]
        cooldown = CustomerCooldown(
            customer_id=transaction.customer_id or "",
            expires_at=now + timedelta(days=cooldown_days),
            reason=reason or f"Approved by {reviewed_by}",
            reviewed_by=reviewed_by,
            is_active=True,
        )
        db.add(cooldown)
    else:
        # Block: cancel any existing cooldowns for the customer
        db.query(CustomerCooldown).filter(
            CustomerCooldown.customer_id == transaction.customer_id,
            CustomerCooldown.is_active == True,
        ).update({"is_active": False})

    write_audit_log(
        db,
        actor=current_user,
        action="TRANSACTION_APPROVED"
        if decision == "APPROVE"
        else "TRANSACTION_BLOCKED",
        target_type="Transaction",
        target_id=transaction_id,
        details={"decision": decision, "reason": reason or None, "alert_id": alert_id},
        request=http_request,
    )

    try:
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=500, detail=f"Failed to apply decision: {str(e)}"
        )

    return ManualDecisionResponse(
        transaction_id=transaction.transaction_id,
        decision=decision,
        is_flagged=transaction.is_flagged,
        is_blocked=transaction.is_blocked,
        alert_id=alert_id,
        alert_status=alert_status,
        reviewed_by=reviewed_by,
        message=message,
    )


@app.get("/api/v1/recent-transactions")
async def get_recent_transactions(
    limit: int = 50,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.ALL)),
):
    """Get recent transactions for the live feed"""
    txns = (
        db.query(Transaction).order_by(Transaction.created_at.desc()).limit(limit).all()
    )
    results = []
    for t in txns:
        results.append(
            {
                "transaction_id": t.transaction_id,
                "customer_id": t.customer_id or "",
                "timestamp": t.timestamp.isoformat() if t.timestamp else None,
                "amount": t.amount,
                "currency": t.currency,
                "sender_country": t.sender_country,
                "receiver_country": t.receiver_country,
                "transaction_type": t.transaction_type,
                "risk_level": t.overall_risk_level or t.fraud_risk_level or "LOW",
                "overall_risk_level": t.overall_risk_level or "LOW",
                "is_blocked": t.is_blocked,
                "is_flagged": t.is_flagged,
                "fraud_confidence": t.fraud_confidence or 0,
                "sanctions_match": t.is_sanctioned,
                "sanctions_confidence": t.sanctions_confidence or 0,
                "sender_name": (t.fraud_details or {}).get(
                    "sender_name", t.customer_id or "—"
                ),
                "receiver_name": (t.fraud_details or {}).get("receiver_name", "—"),
                "iso_score": (t.fraud_details or {}).get("isolation_forest_score", "—"),
                "lgb_probability": (t.fraud_details or {}).get(
                    "lightgbm_probability", "—"
                ),
                "explanations": (t.fraud_details or {}).get("explanations", []),
                "priority_tier": (t.fraud_details or {}).get("priority_tier", "LOW"),
                "fraud_patterns": (t.fraud_details or {}).get("fraud_patterns", []),
                "manual_decision": (t.fraud_details or {}).get("manual_decision", None),
            }
        )
    return results


@app.get("/api/v1/watchlists")
async def get_watchlists(
    search: str = None,
    entity_type: str = None,
    list_name: str = None,
    program: str = None,
    page: int = 1,
    page_size: int = 50,
    current_user=Depends(require_role(*Roles.ALL)),
):
    """
    Get sanctions/watchlist entries from the master sanctions list.
    Supports search, filtering, and pagination.
    """
    import pandas as pd

    csv_path = (
        Path(__file__).resolve().parent.parent.parent
        / "data"
        / "sanctions_lists"
        / "master_sanctions_list.csv"
    )
    if not csv_path.exists():
        raise HTTPException(status_code=404, detail="Master sanctions list not found")

    df = pd.read_csv(csv_path)

    # Replace all NaN / NaT with None, then clean whitespace in string columns
    df = df.where(pd.notnull(df), None)
    for col in df.columns:
        df[col] = df[col].apply(lambda v: v.strip() if isinstance(v, str) else v)
        # Convert remaining empty strings to None
        df[col] = df[col].apply(lambda v: None if isinstance(v, str) and v == "" else v)

    # Helper: return None-safe string for JSON
    def safe(val):
        if val is None:
            return None
        if isinstance(val, float) and (pd.isna(val) or val != val):
            return None
        s = str(val).strip()
        return s if s else None

    # Search by name (case-insensitive partial match)
    if search:
        mask = df["name"].astype(str).str.contains(search, case=False, na=False)
        mask |= df["aliases"].astype(str).str.contains(search, case=False, na=False)
        df = df[mask]

    # Filter by entity_type
    if entity_type:
        df = df[df["entity_type"].astype(str).str.lower() == entity_type.lower()]

    # Filter by list_name
    if list_name:
        df = df[df["list_name"].astype(str).str.lower() == list_name.lower()]

    # Filter by program
    if program:
        df = df[df["program"].astype(str).str.contains(program, case=False, na=False)]

    total = len(df)

    # Summary stats (computed on filtered set)
    individuals = int((df["entity_type"] == "Individual").sum())
    entities = int((df["entity_type"] == "Entity").sum())
    by_list = {str(k): int(v) for k, v in df["list_name"].value_counts().items()}
    prog_col = df["program"].copy()
    prog_col = prog_col.fillna("Unspecified")
    prog_col = prog_col.replace("", "Unspecified")
    by_program = {str(k): int(v) for k, v in prog_col.value_counts().items()}

    # Pagination
    start = (page - 1) * page_size
    end = start + page_size
    page_df = df.iloc[start:end]

    # Build entries
    entries = []
    for _, row in page_df.iterrows():
        entries.append(
            {
                "entity_id": safe(row.get("entity_id")),
                "name": safe(row.get("name")),
                "entity_type": safe(row.get("entity_type")),
                "program": safe(row.get("program")),
                "nationality": safe(row.get("nationality")),
                "date_of_birth": safe(row.get("date_of_birth")),
                "list_name": safe(row.get("list_name")),
                "date_listed": safe(row.get("date_listed")),
                "aliases": safe(row.get("aliases")),
                "national_id": safe(row.get("national_id")),
                "remarks": safe(row.get("remarks")),
            }
        )

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size,
        "summary": {
            "individuals": individuals,
            "entities": entities,
            "by_list": by_list,
            "by_program": by_program,
        },
        "entries": entries,
    }


@app.get("/api/v1/watchlist-sources")
async def get_watchlist_sources(current_user=Depends(require_role(*Roles.ALL))):
    """
    Return metadata + entry counts for every configured sanctions source,
    organised by region. Reads per-source cache files so it is fast even
    when the master CSV is large.
    """
    import sys

    import pandas as pd

    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

    # Pull source definitions from the API-client SOURCES dict
    try:
        from sanctions_screening.sanctions_api_client import SanctionsAPIClient

        source_defs = SanctionsAPIClient.SOURCES
    except Exception:
        source_defs = {}

    cache_dir = (
        Path(__file__).resolve().parent.parent.parent / "data" / "sanctions_lists"
    )
    master_csv = cache_dir / "master_sanctions_list.csv"

    # Counts from per-source cache files (fast – no full load)
    source_counts: dict = {}
    ext_map = {
        "xml": ".xml",
        "csv": ".csv",
        "json": ".json",
        "xls": ".xls",
        "synthetic": "",
    }
    for key, info in source_defs.items():
        fmt = info.get("format", "xml")
        ext = ext_map.get(fmt, ".dat")
        cache_file = cache_dir / f"{key}_raw{ext}"
        if fmt == "synthetic" or not cache_file.exists():
            source_counts[key] = None  # will come from master
        else:
            try:
                # Count lines quickly without loading full file
                if fmt in ("csv",):
                    with open(cache_file, "r", encoding="utf-8", errors="replace") as f:
                        count = sum(1 for _ in f) - 1  # subtract header
                    source_counts[key] = max(0, count)
                else:
                    source_counts[key] = None  # defer to master
            except Exception:
                source_counts[key] = None

    # Supplement with counts from master CSV for sources without direct counts
    master_by_list: dict = {}
    if master_csv.exists():
        try:
            mdf = pd.read_csv(master_csv, usecols=["list_name", "entity_type"])
            for lst, cnt in mdf["list_name"].value_counts().items():
                master_by_list[str(lst)] = int(cnt)
        except Exception:
            pass

    # Build response grouped by region
    regions: dict = {}
    for key, info in source_defs.items():
        region = info.get("region", "Global")
        count = source_counts.get(key)
        if count is None:
            count = master_by_list.get(key)

        entry = {
            "key": key,
            "name": info.get("name", key),
            "country": info.get("country", ""),
            "format": info.get("format", ""),
            "url": info.get("url"),
            "entry_count": count,
            "cached": (
                cache_dir / f"{key}_raw{ext_map.get(info.get('format', ''), '.dat')}"
            ).exists()
            or info.get("format") == "synthetic",
            "in_master": key in master_by_list,
        }
        regions.setdefault(region, []).append(entry)

    total_sources = len(source_defs)
    total_entries = sum(v for v in source_counts.values() if v is not None)
    total_entries += sum(
        v
        for k, v in master_by_list.items()
        if k not in source_counts or source_counts[k] is None
    )

    return {
        "total_sources": total_sources,
        "total_entries_estimate": total_entries,
        "regions": regions,
        "master_csv_rows": sum(master_by_list.values()) if master_by_list else 0,
        "master_by_list": master_by_list,
    }


@app.get("/api/v1/stats", response_model=DashboardStats)
async def get_stats(
    db: Session = Depends(get_db), current_user=Depends(require_role(*Roles.ALL))
):
    """Get dashboard statistics"""

    # Total counts
    total_transactions = db.query(Transaction).count()
    blocked_transactions = (
        db.query(Transaction).filter(Transaction.is_blocked == True).count()
    )
    # Flagged = suspicious but NOT blocked (blocked txns are also marked is_flagged=True,
    # so we exclude them here to avoid double-counting in the APPROVED calculation)
    flagged_transactions = (
        db.query(Transaction)
        .filter(Transaction.is_flagged == True, Transaction.is_blocked == False)
        .count()
    )
    approved_transactions = (
        total_transactions - blocked_transactions - flagged_transactions
    )

    # Alert counts
    open_alerts = db.query(Alert).filter(Alert.status == "OPEN").count()
    high_risk_alerts = (
        db.query(Alert).filter(Alert.risk_level.in_(["HIGH", "CRITICAL"])).count()
    )

    # Today's stats
    today = datetime.utcnow().date()
    transactions_today = (
        db.query(Transaction)
        .filter(Transaction.created_at >= datetime.combine(today, datetime.min.time()))
        .count()
    )

    # Overall fraud rate (all transactions, not just today — avoids 0% when no txns today)
    fraud_total = db.query(Transaction).filter(Transaction.is_fraud == True).count()
    fraud_rate_today = (
        (fraud_total / total_transactions * 100) if total_transactions > 0 else 0
    )

    sanctions_today = (
        db.query(Transaction)
        .filter(
            Transaction.created_at >= datetime.combine(today, datetime.min.time()),
            Transaction.is_sanctioned == True,
        )
        .count()
    )

    return DashboardStats(
        total_transactions=total_transactions,
        flagged_transactions=flagged_transactions,
        blocked_transactions=blocked_transactions,
        approved_transactions=approved_transactions,
        open_alerts=open_alerts,
        high_risk_alerts=high_risk_alerts,
        transactions_today=transactions_today,
        fraud_rate_today=fraud_rate_today,
        sanctions_matches_today=sanctions_today,
        avg_processing_time_ms=85.5,  # Mock value
    )


# Background task functions
def save_transaction_to_db(db: Session, request: TransactionRequest, result: dict):
    """
    Persist a screening result to the database.

    Opens its own session so it is safe to run as a FastAPI BackgroundTask
    (the request's session is closed before the background task runs).
    """
    from api.database import SessionLocal
    _db = SessionLocal()
    try:
        # Check if transaction already exists
        existing = (
            _db.query(Transaction)
            .filter(Transaction.transaction_id == request.transaction_id)
            .first()
        )

        if existing:
            # Update existing transaction instead of inserting
            existing.is_fraud = result["fraud_detected"]
            existing.fraud_confidence = result["fraud_confidence"]
            existing.fraud_risk_level = result["fraud_risk_level"]
            existing.is_sanctioned = result["sanctions_match"]
            existing.sanctions_confidence = result["sanctions_confidence"]
            existing.overall_risk_level = result["overall_risk_level"]
            existing.is_blocked = result["is_blocked"]
            existing.is_flagged = result["is_flagged"]
            existing.fraud_details = {
                **result["fraud_details"],
                "sender_name": request.sender_name,
                "receiver_name": request.receiver_name,
                "receiver_id": request.receiver_id,
                "explanations": result.get("explanations", []),
                "priority_tier": result.get("priority_tier", "LOW"),
                "fraud_patterns": result.get("fraud_patterns", []),
            }
            existing.sanctions_details = result["sanctions_details"]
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
                is_fraud=result["fraud_detected"],
                fraud_confidence=result["fraud_confidence"],
                fraud_risk_level=result["fraud_risk_level"],
                is_sanctioned=result["sanctions_match"],
                sanctions_confidence=result["sanctions_confidence"],
                overall_risk_level=result["overall_risk_level"],
                is_blocked=result["is_blocked"],
                is_flagged=result["is_flagged"],
                fraud_details={
                    **result["fraud_details"],
                    "sender_name": request.sender_name,
                    "receiver_name": request.receiver_name,
                    "receiver_id": request.receiver_id,
                    "explanations": result.get("explanations", []),
                    "priority_tier": result.get("priority_tier", "LOW"),
                    "fraud_patterns": result.get("fraud_patterns", []),
                },
                sanctions_details=result["sanctions_details"],
            )
            _db.add(transaction)

        _db.commit()
    except Exception as e:
        import logging
        logging.getLogger(__name__).error("Error saving transaction %s: %s", request.transaction_id, e)
        _db.rollback()
    finally:
        _db.close()

    # ── Push to Neo4j graph (fail-open) ──
    if _GRAPH_AVAILABLE and graph_db and graph_db.is_connected():
        try:
            # Prefer explicit receiver_id (from graph demo); fall back to name-hash
            receiver_name = request.receiver_name or "UNKNOWN"
            receiver_id = (
                request.receiver_id
                or receiver_name.upper().replace(" ", "_")
            )
            graph_db.upsert_transaction({
                "sender_id":        request.customer_id,
                "receiver_id":      receiver_id,
                "transaction_id":   request.transaction_id,
                "amount":           request.amount,
                "currency":         request.currency,
                "timestamp":        (request.timestamp or datetime.utcnow()).isoformat(),
                "sender_country":   request.sender_country,
                "receiver_country": request.receiver_country,
            })
        except Exception as e:
            print(f"[WARN] Neo4j graph upsert failed (non-fatal): {e}")


def create_alert(db: Session, transaction_id: str, result: dict):
    """
    Create an alert for a flagged transaction.

    Opens its own session so it is safe to run as a FastAPI BackgroundTask.
    """
    from api.database import SessionLocal
    _db = SessionLocal()
    try:
        alert_type = []
        if result.get("fraud_detected"):
            alert_type.append("FRAUD")
        if result.get("sanctions_match"):
            alert_type.append("SANCTIONS")
        if result.get("graph_penalty_applied") or result.get("graph_patterns"):
            alert_type.append("GRAPH_NETWORK")

        alert_type_str = "_".join(alert_type) if alert_type else "UNKNOWN"

        title = f"{result['overall_risk_level']} Risk Transaction Detected"

        description_parts = []
        if result.get("fraud_detected"):
            description_parts.append(
                f"Fraud confidence: {result.get('fraud_confidence', 0):.2%}"
            )
        if result.get("sanctions_match"):
            description_parts.append(
                f"Sanctions match confidence: {result.get('sanctions_confidence', 0):.2%}"
            )
        if result.get("graph_patterns"):
            patterns = [p.get("pattern_type", "Unknown") for p in result["graph_patterns"]]
            description_parts.append(f"Graph Patterns: {', '.join(patterns)}")
        elif result.get("graph_penalty_applied"):
            description_parts.append(f"Graph Risk Score: {result.get('graph_risk_score', 0):.2f}")

        description = " | ".join(description_parts) if description_parts else "Review required based on risk assessment"

        alert = Alert(
            alert_id=f"ALR{uuid.uuid4().hex[:8].upper()}",
            transaction_id=transaction_id,
            alert_type=alert_type_str,
            risk_level=result["overall_risk_level"],
            title=title,
            description=description,
            status="OPEN",
            priority=5
            if result["overall_risk_level"] == "CRITICAL"
            else 4
            if result["overall_risk_level"] == "HIGH"
            else 3
            if result["overall_risk_level"] == "MEDIUM"
            else 2,
            actions_required=result["actions"],
        )

        _db.add(alert)
        _db.commit()
    except Exception as e:
        import logging
        logging.getLogger(__name__).error("Error creating alert for %s: %s", transaction_id, e)
        _db.rollback()
    finally:
        _db.close()


# ─── Admin: threshold management ──────────────────────────────────────────────


@app.get("/api/v1/admin/thresholds")
async def get_thresholds(current_user=Depends(require_role(*Roles.ADMINS_ONLY))):
    """Return the current live fraud-detection thresholds."""
    detector = aml_system.fraud_detector if aml_system else None
    return {
        "lgb_fraud_threshold": detector.lgb_threshold
        if detector
        else _live_thresholds["lgb_fraud_threshold"],
        "iso_anomaly_threshold": detector.iso_threshold
        if detector
        else _live_thresholds["iso_anomaly_threshold"],
        "cooldown_days": _live_thresholds["cooldown_days"],
        "note": "Changes via PUT take effect immediately without server restart",
    }


@app.put("/api/v1/admin/thresholds")
async def update_thresholds(
    lgb_fraud_threshold: float = None,
    iso_anomaly_threshold: float = None,
    cooldown_days: int = None,
    current_user=Depends(require_role(*Roles.ADMINS_ONLY)),
):
    """Update fraud-detection thresholds at runtime (no restart required)."""
    global _live_thresholds, aml_system
    updated = {}

    if lgb_fraud_threshold is not None:
        if not 0.0 < lgb_fraud_threshold < 1.0:
            raise HTTPException(
                status_code=422, detail="lgb_fraud_threshold must be between 0 and 1"
            )
        _live_thresholds["lgb_fraud_threshold"] = lgb_fraud_threshold
        if aml_system is not None:
            aml_system.fraud_detector.lgb_threshold = lgb_fraud_threshold
        updated["lgb_fraud_threshold"] = lgb_fraud_threshold

    if iso_anomaly_threshold is not None:
        if not 0.0 < iso_anomaly_threshold < 1.0:
            raise HTTPException(
                status_code=422, detail="iso_anomaly_threshold must be between 0 and 1"
            )
        _live_thresholds["iso_anomaly_threshold"] = iso_anomaly_threshold
        if aml_system is not None:
            aml_system.fraud_detector.iso_threshold = iso_anomaly_threshold
        updated["iso_anomaly_threshold"] = iso_anomaly_threshold

    if cooldown_days is not None:
        if cooldown_days < 1:
            raise HTTPException(
                status_code=422, detail="cooldown_days must be at least 1"
            )
        _live_thresholds["cooldown_days"] = cooldown_days
        updated["cooldown_days"] = cooldown_days

    if not updated:
        raise HTTPException(
            status_code=422, detail="No valid threshold fields provided"
        )

    return {
        "message": "Thresholds updated",
        "updated": updated,
        "current": _live_thresholds,
    }


@app.get("/api/v1/admin/cooldowns")
async def get_active_cooldowns(
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.ADMINS_ONLY)),
):
    """List all currently active customer cooldowns."""
    now = datetime.utcnow()
    cooldowns = (
        db.query(CustomerCooldown)
        .filter(CustomerCooldown.is_active == True, CustomerCooldown.expires_at > now)
        .order_by(CustomerCooldown.created_at.desc())
        .all()
    )
    return [
        {
            "id": c.id,
            "customer_id": c.customer_id,
            "expires_at": c.expires_at.isoformat(),
            "days_remaining": max(0, (c.expires_at - now).days),
            "reason": c.reason,
            "reviewed_by": c.reviewed_by,
            "created_at": c.created_at.isoformat(),
        }
        for c in cooldowns
    ]


# ─── Legacy HTML routes ────────────────────────────────────────────────────────


@app.get("/dashboard_hub.html", response_class=HTMLResponse)
async def dashboard_hub_html():
    """Serve dashboard hub (legacy designs)"""
    path = Path(__file__).parent / "dashboard_hub.html"
    if path.exists():
        return path.read_text(encoding="utf-8")
    raise HTTPException(status_code=404, detail="Dashboard hub not found")


@app.get("/{design_file}.html", response_class=HTMLResponse)
async def serve_design_file(design_file: str):
    """Serve legacy dashboard design files"""
    allowed_designs = [
        "dashboard_design_1_dark_fintech",
        "dashboard_design_2_enterprise_light",
        "dashboard_design_3_analyst_dense",
        "dashboard_design_4_minimalist",
        "dashboard_design_5_glassmorphism",
    ]
    if design_file in allowed_designs:
        path = Path(__file__).parent / f"{design_file}.html"
        if path.exists():
            return path.read_text(encoding="utf-8")
    raise HTTPException(status_code=404, detail="Dashboard design not found")


# =============================================================================
# GRAPH NETWORK ENDPOINTS
# =============================================================================


@app.post(
    "/api/v1/graph/freeze/{account_id}",
    tags=["Graph Network"],
    summary="Freeze an account — place indefinite cooldown + create a CRITICAL alert",
)
async def freeze_account(
    account_id: str,
    reason: str = "Graph pattern — manual freeze",
    request: Request = None,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    """
    Places an indefinite cooldown on the account (blocking future rule-based
    approvals) and raises a CRITICAL alert tagged as ACCOUNT_FROZEN so the
    action is visible across the whole system.
    Requires INVESTIGATOR role or above.
    """
    now = datetime.utcnow()
    reviewed_by = current_user.user_id

    # Deactivate any existing cooldowns first
    db.query(CustomerCooldown).filter(
        CustomerCooldown.customer_id == account_id,
        CustomerCooldown.is_active == True,
    ).update({"is_active": False})

    # Create a long-lived (365-day) freeze cooldown
    freeze = CustomerCooldown(
        customer_id=account_id,
        expires_at=now + timedelta(days=365),
        reason=f"FROZEN — {reason}",
        reviewed_by=reviewed_by,
        is_active=True,
    )
    db.add(freeze)

    # Update customer risk_reasons to record the freeze
    customer = db.query(Customer).filter(Customer.customer_id == account_id).first()
    if customer:
        reasons = list(customer.risk_reasons or [])
        if "account_frozen" not in reasons:
            reasons.append("account_frozen")
        customer.risk_reasons = reasons
        customer.risk_rating = "critical"

    # Create a visible alert
    alert = Alert(
        alert_id=f"ALT-FREEZE-{uuid.uuid4().hex[:8].upper()}",
        transaction_id=None,
        alert_type="ACCOUNT_FROZEN",
        risk_level="CRITICAL",
        title=f"Account Frozen — {account_id}",
        description=f"Account {account_id} was manually frozen by {reviewed_by}. Reason: {reason}",
        status="OPEN",
        created_at=now,
    )
    db.add(alert)

    write_audit_log(
        db, actor=current_user, action="ACCOUNT_FROZEN",
        target_type="Customer", target_id=account_id, request=request,
        details={"reason": reason},
    )
    db.commit()

    return {
        "status": "frozen",
        "account_id": account_id,
        "frozen_by": reviewed_by,
        "expires_at": freeze.expires_at.isoformat(),
        "alert_id": alert.alert_id,
        "message": f"Account {account_id} has been frozen. All future rule-based approvals are blocked.",
    }


@app.post(
    "/api/v1/graph/watchlist/{account_id}",
    tags=["Graph Network"],
    summary="Add an account to the internal AML watchlist and create a HIGH alert",
)
async def add_to_watchlist(
    account_id: str,
    reason: str = "Graph pattern — watchlist addition",
    request: Request = None,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    """
    Tags a customer account for enhanced monitoring (watchlist) and raises a
    HIGH alert.  Unlike a freeze, the account can still transact but every
    transaction will be flagged for human review.
    Requires INVESTIGATOR role or above.
    """
    now = datetime.utcnow()
    reviewed_by = current_user.user_id

    customer = db.query(Customer).filter(Customer.customer_id == account_id).first()
    if customer:
        reasons = list(customer.risk_reasons or [])
        if "aml_watchlist" not in reasons:
            reasons.append("aml_watchlist")
        customer.risk_reasons = reasons
        if customer.risk_rating in (None, "low"):
            customer.risk_rating = "high"
    else:
        # Create a stub customer record so the watchlist flag is persisted
        customer = Customer(
            customer_id=account_id,
            risk_rating="high",
            risk_reasons=["aml_watchlist"],
            kyc_status="in_review",
        )
        db.add(customer)

    alert = Alert(
        alert_id=f"ALT-WL-{uuid.uuid4().hex[:8].upper()}",
        transaction_id=None,
        alert_type="WATCHLIST_ADDED",
        risk_level="HIGH",
        title=f"Watchlist — {account_id}",
        description=f"Account {account_id} added to AML internal watchlist by {reviewed_by}. Reason: {reason}",
        status="OPEN",
        created_at=now,
    )
    db.add(alert)

    write_audit_log(
        db, actor=current_user, action="WATCHLIST_ADDED",
        target_type="Customer", target_id=account_id, request=request,
        details={"reason": reason},
    )
    db.commit()

    return {
        "status": "watchlisted",
        "account_id": account_id,
        "added_by": reviewed_by,
        "alert_id": alert.alert_id,
        "message": f"Account {account_id} added to internal AML watchlist.",
    }


@app.post(
    "/api/v1/graph/backfill",
    tags=["Graph Network"],
    summary="Backfill Neo4j with existing SQLite transactions",
)
async def backfill_graph(
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.ADMINS_ONLY)),
):
    """
    One-time backfill: push all transactions from SQLite into Neo4j.
    Creates Account nodes and SENT relationships for every transaction.
    Requires SUPER_ADMIN role.
    """
    if not _GRAPH_AVAILABLE or not graph_db or not graph_db.is_connected():
        raise HTTPException(status_code=503, detail="Neo4j is not available")

    txns = db.query(Transaction).all()
    pushed = 0
    errors = 0
    for t in txns:
        try:
            details = t.fraud_details or {}
            receiver_name = details.get("receiver_name", "UNKNOWN")
            receiver_id = receiver_name.upper().replace(" ", "_") if receiver_name else "UNKNOWN"
            graph_db.upsert_transaction({
                "sender_id":        t.customer_id or "UNKNOWN",
                "receiver_id":      receiver_id,
                "transaction_id":   t.transaction_id,
                "amount":           t.amount or 0,
                "currency":         t.currency or "USD",
                "timestamp":        t.timestamp.isoformat() if t.timestamp else datetime.utcnow().isoformat(),
                "sender_country":   t.sender_country,
                "receiver_country": t.receiver_country,
            })
            pushed += 1
        except Exception as e:
            errors += 1
            print(f"[backfill] error on {t.transaction_id}: {e}")

    return {
        "message": f"Backfill complete: {pushed} transactions pushed to Neo4j, {errors} errors",
        "total": len(txns),
        "pushed": pushed,
        "errors": errors,
    }


@app.get(
    "/api/v1/graph/risk/{account_id}",
    response_model=GraphRiskResponse,
    tags=["Graph Network"],
    summary="Graph risk assessment for an account",
)
async def get_graph_risk(
    account_id: str,
    current_user=Depends(get_current_user),
):
    """
    Return the 10 graph features + triggered AML patterns for a given account.

    - **account_id**: The account ID to assess (matches Account.id in Neo4j)
    - Returns 503 if Neo4j is unreachable
    """
    if not _GRAPH_AVAILABLE or not graph_db.is_connected():
        raise HTTPException(
            status_code=503,
            detail="Graph database is not available",
        )

    features_raw  = get_graph_features(account_id)
    patterns_raw  = detect_patterns(account_id)

    features_model = GraphFeatures(**features_raw)
    patterns_model = [
        GraphPattern(
            pattern=p["pattern"],
            severity=p["severity"],
            details=p.get("details", {}),
        )
        for p in patterns_raw
    ]

    return GraphRiskResponse(
        account_id=account_id,
        graph_features=features_model,
        graph_patterns=patterns_model,
        graph_risk_score=features_raw.get("graph_risk_score", 0.0),
        neo4j_available=True,
    )


@app.get(
    "/api/v1/graph/subgraph/{account_id}",
    response_model=GraphSubgraphResponse,
    tags=["Graph Network"],
    summary="D3.js-compatible subgraph for an account",
)
async def get_graph_subgraph(
    account_id: str,
    depth: int = 2,
    current_user=Depends(get_current_user),
):
    """
    Return the transaction network within `depth` hops of `account_id`
    in D3.js-compatible `{nodes, links}` format.

    - **depth**: Number of hops (1–4, default 2)
    - Returns 503 if Neo4j is unreachable
    """
    if not _GRAPH_AVAILABLE or not graph_db.is_connected():
        raise HTTPException(
            status_code=503,
            detail="Graph database is not available",
        )

    subgraph = graph_db.get_account_subgraph(account_id, depth=min(max(depth, 1), 4))
    if subgraph is None:
        raise HTTPException(status_code=503, detail="Graph query failed")

    return GraphSubgraphResponse(
        account_id=account_id,
        depth=depth,
        nodes=subgraph["nodes"],
        links=subgraph["links"],
        node_count=len(subgraph["nodes"]),
        link_count=len(subgraph["links"]),
    )


@app.get(
    "/api/v1/graph/patterns",
    response_model=GraphPatternListResponse,
    tags=["Graph Network"],
    summary="Paginated list of accounts with active AML patterns",
)
async def get_graph_patterns(
    page: int = 1,
    page_size: int = 20,
    severity: str = None,
    refresh: bool = False,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    """
    Return accounts with active AML graph patterns.

    Results are cached for 5 minutes to avoid running 3 Cypher queries
    per account on every request (the O(N×M) scan).  Pass ``?refresh=true``
    to force an immediate cache refresh.

    - **severity**: Filter by 'critical', 'high', 'medium', 'low' (optional)
    - **refresh**: Set true to bypass the cache and re-scan immediately
    - Requires **INVESTIGATOR** role or above
    - Returns 503 if Neo4j is unreachable
    """
    if not _GRAPH_AVAILABLE or not graph_db.is_connected():
        raise HTTPException(
            status_code=503,
            detail="Graph database is not available",
        )

    # ── Initialise per-function cache (thread-safe, single-process) ──────────
    import threading as _threading
    if not hasattr(get_graph_patterns, "_cache_lock"):
        get_graph_patterns._cache_lock = _threading.Lock()
        get_graph_patterns._cache_entries = None
        get_graph_patterns._cache_ts = None

    _CACHE_TTL_SECONDS = 300  # 5 minutes

    with get_graph_patterns._cache_lock:
        cached_ts: Optional[float] = get_graph_patterns._cache_ts
        cached_entries: Optional[list] = get_graph_patterns._cache_entries
        cache_valid = (
            cached_ts is not None
            and (time.time() - cached_ts) < _CACHE_TTL_SECONDS
            and not refresh
        )

    if not cache_valid:
        # Pull recent unique customer IDs from SQLite
        cutoff = datetime.utcnow() - timedelta(days=7)
        recent_rows = (
            db.query(Transaction.customer_id)
            .filter(Transaction.timestamp >= cutoff)
            .distinct()
            .limit(500)
            .all()
        )
        account_ids = list({r.customer_id for r in recent_rows if r.customer_id})

        # Also include accounts from Neo4j that aren't in SQLite (e.g. seeded ACC-xxx)
        try:
            from fraud_detection.graph_db import _run as _graph_run
            neo4j_rows = _graph_run("MATCH (a:Account) RETURN a.id AS id LIMIT 200") or []
            neo4j_ids = {r["id"] for r in neo4j_rows if r.get("id")}
            account_ids = list(set(account_ids) | neo4j_ids)
        except Exception:
            pass

        # Compute patterns across all accounts and collect
        all_entries: list = []
        for acc_id in account_ids:
            patterns = detect_patterns(acc_id)
            for p in patterns:
                all_entries.append(
                    GraphPatternPage(
                        account_id=acc_id,
                        pattern=p["pattern"],
                        severity=p["severity"],
                        details=p.get("details", {}),
                    )
                )

        # Sort: critical first
        _ord = {"critical": 0, "high": 1, "medium": 2, "low": 3}
        all_entries.sort(key=lambda e: _ord.get(e.severity, 9))

        # Store in cache
        with get_graph_patterns._cache_lock:
            get_graph_patterns._cache_entries = all_entries
            get_graph_patterns._cache_ts = time.time()
        cached_entries = all_entries

    # Apply severity filter on cached list
    filtered = (
        [e for e in cached_entries if e.severity.lower() == severity.lower()]
        if severity
        else list(cached_entries or [])
    )

    total = len(filtered)
    start = (page - 1) * page_size
    page_entries = filtered[start: start + page_size]

    return GraphPatternListResponse(
        total=total,
        page=page,
        page_size=page_size,
        results=page_entries,
    )


if __name__ == "__main__":
    import uvicorn

    # Reconfigure stdout for UTF-8 on Windows
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    print("\n[ZW] Starting AML API Server -- Zimbabwe...")
    print("[Sentinel]      http://localhost:8000/dashboard")
    print("[Classic]       http://localhost:8000/classic")
    print("[API Docs]      http://localhost:8000/docs")
    uvicorn.run(app, host="0.0.0.0", port=8000)
