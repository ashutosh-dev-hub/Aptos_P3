from __future__ import annotations
from datetime import timedelta
from sqlalchemy.orm import Session
from app.engine.evaluator import price_cart
from app.models import Quote, utcnow
from app.schemas import (
    CartLineInput,
    CustomerContext,
    SimulationDiffSample,
    SimulationRequest,
    SimulationResponse,
)
from app.services.versioning import RuleVersionManager


def run_simulation(
    db: Session,
    manager: RuleVersionManager,
    req: SimulationRequest,
) -> SimulationResponse:
    draft_index = manager.get_index_for_version(db, req.draft_version_id)
    cutoff = utcnow() - timedelta(days=req.lookback_days)

    quotes = (
        db.query(Quote)
        .filter(Quote.created_at >= cutoff)
        .order_by(Quote.created_at.desc())
        .limit(req.max_quotes)
        .all()
    )

    baseline_total = 0
    simulated_total = 0
    affected = 0
    samples: list[SimulationDiffSample] = []

    for q in quotes:
        lines = [CartLineInput.model_validate(item) for item in q.cart_snapshot]
        ctx = CustomerContext.model_validate(q.customer_context_snapshot)
        _, _, new_total, _, _ = price_cart(draft_index, lines, ctx)

        baseline_total += q.total_minor
        simulated_total += new_total
        delta = new_total - q.total_minor
        if delta != 0:
            affected += 1
            if len(samples) < 25:
                samples.append(
                    SimulationDiffSample(
                        quote_id=q.quote_id,
                        old_total_minor=q.total_minor,
                        new_total_minor=new_total,
                        delta_minor=delta,
                    )
                )

    return SimulationResponse(
        draft_version_id=req.draft_version_id,
        quotes_evaluated=len(quotes),
        baseline_total_minor=baseline_total,
        simulated_total_minor=simulated_total,
        total_delta_minor=simulated_total - baseline_total,
        affected_quotes=affected,
        samples=samples,
    )
