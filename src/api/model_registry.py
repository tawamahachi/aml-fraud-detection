"""
model_registry.py — In-database ML model version tracking.

Replaces tracking model files purely by file path with a proper registry that:
  • Records every training run (metrics, hyperparameters, dataset info)
  • Tracks which version is currently in production
  • Provides a promotion workflow (staging → production → archived)
  • Computes SHA-256 hashes of .pkl artifacts for integrity verification

On startup, the API calls `seed_current_models()` which registers any
existing .pkl files that are not yet in the registry.

Endpoints (mounted at /api/v1/models)
---------------------------------------
  GET    /models                          List all model versions
  GET    /models/{model_name}/production  Get the active production version
  POST   /models/register                 Register a new model artifact
  PUT    /models/{version_id}/promote     Promote to production
  PUT    /models/{version_id}/archive     Archive a version
  GET    /models/{version_id}/metrics     Get performance metrics
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from api.auth import Roles, require_role, write_audit_log
from api.database import ModelVersion, SessionLocal, get_db

model_registry_router = APIRouter()

# ─── Pydantic Models ──────────────────────────────────────────────────────────


class ModelRegisterRequest(BaseModel):
    model_name:   str = Field(..., description="e.g. isolation_forest, lightgbm_classifier")
    version_tag:  str = Field(..., description="Semantic version, e.g. '1.2.0'")
    artifact_path: str = Field(..., description="Path to .pkl file relative to project root")
    description:  Optional[str] = None
    trained_by:   Optional[str] = None
    training_dataset: Optional[str] = None
    training_rows:    Optional[int] = None
    training_duration_s: Optional[float] = None
    metrics:      Optional[Dict[str, Any]] = None
    hyperparameters: Optional[Dict[str, Any]] = None

    class Config:
        json_schema_extra = {
            "example": {
                "model_name":    "lightgbm_classifier",
                "version_tag":   "1.3.0",
                "artifact_path": "data/models/lightgbm_classifier.pkl",
                "description":   "Retrained with Q1-2026 feedback data",
                "training_rows": 52000,
                "metrics": {
                    "auc_roc": 0.952,
                    "precision": 0.891,
                    "recall": 0.913,
                    "f1": 0.902,
                    "false_positive_rate": 0.048,
                },
                "hyperparameters": {
                    "n_estimators": 200,
                    "learning_rate": 0.05,
                    "num_leaves": 31,
                },
            }
        }


class ModelVersionResponse(BaseModel):
    version_id:   str
    model_name:   str
    version_tag:  str
    description:  Optional[str]
    artifact_path: str
    artifact_hash: Optional[str]
    artifact_size_bytes: Optional[int]
    trained_by:   Optional[str]
    training_dataset: Optional[str]
    training_rows:    Optional[int]
    training_duration_s: Optional[float]
    metrics:      Optional[Dict[str, Any]]
    hyperparameters: Optional[Dict[str, Any]]
    stage:        str
    is_production: bool
    promoted_by:  Optional[str]
    promoted_at:  Optional[datetime]
    archived_at:  Optional[datetime]
    archived_reason: Optional[str]
    created_at:   datetime
    updated_at:   Optional[datetime]

    class Config:
        from_attributes = True


# ─── Artifact Hashing ─────────────────────────────────────────────────────────


def _hash_artifact(path: str) -> tuple[Optional[str], Optional[int]]:
    """Return (sha256_hex, size_bytes) for the artifact file, or (None, None)."""
    p = Path(path)
    if not p.exists():
        return None, None
    sha256 = hashlib.sha256()
    size   = 0
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            sha256.update(chunk)
            size += len(chunk)
    return sha256.hexdigest(), size


# ─── Startup Seeding ──────────────────────────────────────────────────────────

# Known .pkl files shipped with the system
_DEFAULT_MODELS = [
    {
        "model_name":    "isolation_forest",
        "version_tag":   "1.0.0",
        "artifact_path": "data/models/isolation_forest_detector.pkl",
        "description":   "Initial Isolation Forest anomaly detector",
    },
    {
        "model_name":    "lightgbm_classifier",
        "version_tag":   "1.0.0",
        "artifact_path": "data/models/lightgbm_classifier.pkl",
        "description":   "Initial LightGBM fraud classifier",
    },
    {
        "model_name":    "feature_engineer",
        "version_tag":   "1.0.0",
        "artifact_path": "data/models/feature_engineer.pkl",
        "description":   "Feature engineering pipeline",
    },
]


def seed_current_models(db: Session) -> None:
    """
    Register any known .pkl files that are not yet in the model_versions table.
    Called once during startup.  Safe to call multiple times (idempotent).
    """
    for m in _DEFAULT_MODELS:
        exists = (
            db.query(ModelVersion)
            .filter(
                ModelVersion.model_name == m["model_name"],
                ModelVersion.version_tag == m["version_tag"],
            )
            .first()
        )
        if exists:
            continue

        artifact_hash, artifact_size = _hash_artifact(m["artifact_path"])
        version = ModelVersion(
            version_id=f"MDL-{uuid.uuid4().hex[:8].upper()}",
            model_name=m["model_name"],
            version_tag=m["version_tag"],
            artifact_path=m["artifact_path"],
            description=m["description"],
            artifact_hash=artifact_hash,
            artifact_size_bytes=artifact_size,
            trained_by="system",
            stage="production",
            is_production=True,
            promoted_by="system",
            promoted_at=datetime.utcnow(),
        )
        db.add(version)

    try:
        db.commit()
    except Exception:
        db.rollback()


def get_production_model_path(db: Session, model_name: str) -> str:
    """
    Return the artifact_path of the production version for `model_name`.
    Falls back to the hardcoded default path if the registry has no entry.
    """
    version = (
        db.query(ModelVersion)
        .filter(
            ModelVersion.model_name == model_name,
            ModelVersion.is_production == True,
        )
        .first()
    )
    if version:
        return version.artifact_path

    # Fallback: derive from the default list
    defaults = {m["model_name"]: m["artifact_path"] for m in _DEFAULT_MODELS}
    return defaults.get(model_name, f"data/models/{model_name}.pkl")


# ─── API Endpoints ────────────────────────────────────────────────────────────


@model_registry_router.get(
    "",
    response_model=List[ModelVersionResponse],
    summary="List all model versions",
    tags=["Model Registry"],
)
async def list_model_versions(
    model_name:    Optional[str] = None,
    stage:         Optional[str] = None,
    is_production: Optional[bool] = None,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    q = db.query(ModelVersion)
    if model_name:    q = q.filter(ModelVersion.model_name == model_name)
    if stage:         q = q.filter(ModelVersion.stage == stage)
    if is_production is not None: q = q.filter(ModelVersion.is_production == is_production)
    return q.order_by(ModelVersion.model_name, ModelVersion.created_at.desc()).all()


@model_registry_router.get(
    "/{model_name}/production",
    response_model=ModelVersionResponse,
    summary="Get the active production version for a model",
    tags=["Model Registry"],
)
async def get_production_version(
    model_name: str,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    version = (
        db.query(ModelVersion)
        .filter(ModelVersion.model_name == model_name, ModelVersion.is_production == True)
        .first()
    )
    if not version:
        raise HTTPException(404, detail=f"No production version found for '{model_name}'.")
    return version


@model_registry_router.post(
    "/register",
    response_model=ModelVersionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new model artifact",
    tags=["Model Registry"],
)
async def register_model(
    body: ModelRegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_role("SENIOR_INVESTIGATOR", "SUPER_ADMIN")),
):
    # Check for duplicate version
    existing = (
        db.query(ModelVersion)
        .filter(
            ModelVersion.model_name == body.model_name,
            ModelVersion.version_tag == body.version_tag,
        )
        .first()
    )
    if existing:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail=f"Version '{body.version_tag}' of '{body.model_name}' already registered.",
        )

    artifact_hash, artifact_size = _hash_artifact(body.artifact_path)

    version = ModelVersion(
        version_id=f"MDL-{uuid.uuid4().hex[:8].upper()}",
        model_name=body.model_name,
        version_tag=body.version_tag,
        artifact_path=body.artifact_path,
        description=body.description,
        artifact_hash=artifact_hash,
        artifact_size_bytes=artifact_size,
        trained_by=body.trained_by or current_user.user_id,
        training_dataset=body.training_dataset,
        training_rows=body.training_rows,
        training_duration_s=body.training_duration_s,
        metrics=body.metrics,
        hyperparameters=body.hyperparameters,
        stage="staging",
        is_production=False,
    )
    db.add(version)

    write_audit_log(
        db, actor=current_user, action="MODEL_REGISTERED",
        target_type="ModelVersion", target_id=version.version_id, request=request,
        details={"model_name": body.model_name, "version_tag": body.version_tag},
    )
    db.commit()
    db.refresh(version)
    return version


@model_registry_router.put(
    "/{version_id}/promote",
    response_model=ModelVersionResponse,
    summary="Promote a staging model to production (demotes current production)",
    tags=["Model Registry"],
)
async def promote_model(
    version_id: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user=Depends(require_role("SUPER_ADMIN")),
):
    """Only SUPER_ADMIN can change which model version is live."""
    version = db.query(ModelVersion).filter(ModelVersion.version_id == version_id).first()
    if not version:
        raise HTTPException(404, detail=f"Version '{version_id}' not found.")
    if version.is_production:
        raise HTTPException(400, detail="This version is already in production.")

    # Demote current production
    db.query(ModelVersion).filter(
        ModelVersion.model_name == version.model_name,
        ModelVersion.is_production == True,
    ).update({"is_production": False, "stage": "archived", "archived_at": datetime.utcnow()})

    # Promote new version
    version.is_production = True
    version.stage         = "production"
    version.promoted_by   = current_user.user_id
    version.promoted_at   = datetime.utcnow()
    version.updated_at    = datetime.utcnow()

    write_audit_log(
        db, actor=current_user, action="MODEL_PROMOTED_TO_PRODUCTION",
        target_type="ModelVersion", target_id=version_id, request=request,
        details={"model_name": version.model_name, "version_tag": version.version_tag},
    )
    db.commit()
    db.refresh(version)
    return version


@model_registry_router.put(
    "/{version_id}/archive",
    response_model=ModelVersionResponse,
    summary="Archive a model version",
    tags=["Model Registry"],
)
async def archive_model(
    version_id: str,
    reason: str = Query(..., description="Reason for archiving"),
    request: Request = None,
    db: Session = Depends(get_db),
    current_user=Depends(require_role("SENIOR_INVESTIGATOR", "SUPER_ADMIN")),
):
    version = db.query(ModelVersion).filter(ModelVersion.version_id == version_id).first()
    if not version:
        raise HTTPException(404, detail=f"Version '{version_id}' not found.")
    if version.is_production:
        raise HTTPException(400, detail="Cannot archive the production model. Promote another version first.")

    version.stage          = "archived"
    version.is_production  = False
    version.archived_at    = datetime.utcnow()
    version.archived_reason = reason
    version.updated_at     = datetime.utcnow()

    write_audit_log(
        db, actor=current_user, action="MODEL_ARCHIVED",
        target_type="ModelVersion", target_id=version_id, request=request,
        details={"reason": reason},
    )
    db.commit()
    db.refresh(version)
    return version


@model_registry_router.get(
    "/{version_id}/metrics",
    summary="Get performance metrics for a model version",
    tags=["Model Registry"],
)
async def get_model_metrics(
    version_id: str,
    db: Session = Depends(get_db),
    current_user=Depends(require_role(*Roles.INVESTIGATORS)),
):
    version = db.query(ModelVersion).filter(ModelVersion.version_id == version_id).first()
    if not version:
        raise HTTPException(404, detail=f"Version '{version_id}' not found.")
    return {
        "version_id":    version.version_id,
        "model_name":    version.model_name,
        "version_tag":   version.version_tag,
        "stage":         version.stage,
        "is_production": version.is_production,
        "metrics":       version.metrics or {},
        "hyperparameters": version.hyperparameters or {},
        "artifact_hash": version.artifact_hash,
        "artifact_size_bytes": version.artifact_size_bytes,
        "trained_by":    version.trained_by,
        "training_rows": version.training_rows,
        "created_at":    version.created_at.isoformat() if version.created_at else None,
    }
