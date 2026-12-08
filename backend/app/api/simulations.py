from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.api.auth import require_admin
from app.database import get_db
from app.schemas import SimulationRequest, SimulationResponse
from app.services.simulation import run_simulation
from app.services.versioning import version_manager

router = APIRouter(prefix="/api/v1/simulations", tags=["simulations"])


@router.post("", response_model=SimulationResponse, dependencies=[Depends(require_admin)])
def simulate_draft_rules(req: SimulationRequest, db: Session = Depends(get_db)):
    try:
        return run_simulation(db, version_manager, req)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
