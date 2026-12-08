from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.api.auth import require_admin
from app.database import get_db
from app.models import RuleVersion
from app.schemas import RuleDefinition, RuleVersionCreate, RuleVersionResponse
from app.services.versioning import version_manager

router = APIRouter(prefix="/api/v1/rules", tags=["rules"])


@router.post("/versions", response_model=RuleVersionResponse, dependencies=[Depends(require_admin)])
def create_rule_version(req: RuleVersionCreate, db: Session = Depends(get_db)):
    rv = version_manager.create_draft_version(db, req.rules, req.created_by)
    return RuleVersionResponse(
        version_id=rv.version_id,
        status=rv.status,
        checksum=rv.checksum,
        created_by=rv.created_by,
        rule_count=len(rv.rules_json),
        rules=[RuleDefinition.model_validate(r) for r in rv.rules_json],
    )


@router.post("/versions/{version_id}/publish", dependencies=[Depends(require_admin)])
def publish_rule_version(version_id: int, db: Session = Depends(get_db)):
    try:
        idx = version_manager.publish_version(db, version_id)
        return {"version_id": idx.version_id, "status": "PUBLISHED", "active_rules": len(idx.all_rules)}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/versions", response_model=list[RuleVersionResponse])
def list_rule_versions(db: Session = Depends(get_db)):
    rows = db.query(RuleVersion).order_by(RuleVersion.version_id.desc()).limit(50).all()
    return [
        RuleVersionResponse(
            version_id=rv.version_id,
            status=rv.status,
            checksum=rv.checksum,
            created_by=rv.created_by,
            rule_count=len(rv.rules_json),
            rules=[RuleDefinition.model_validate(r) for r in rv.rules_json],
        )
        for rv in rows
    ]


@router.get("/versions/{version_id}", response_model=RuleVersionResponse)
def get_rule_version(version_id: int, db: Session = Depends(get_db)):
    rv = db.get(RuleVersion, version_id)
    if rv is None:
        raise HTTPException(status_code=404, detail=f"RuleVersion {version_id} not found")
    return RuleVersionResponse(
        version_id=rv.version_id,
        status=rv.status,
        checksum=rv.checksum,
        created_by=rv.created_by,
        rule_count=len(rv.rules_json),
        rules=[RuleDefinition.model_validate(r) for r in rv.rules_json],
    )
