import time
import uuid
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.database import SessionLocal, get_db
from app.engine.evaluator import price_cart
from app.models import Quote, utcnow
from app.schemas import (
    CartLineInput,
    CustomerContext,
    PricingTrace,
    QuoteRequest,
    QuoteResponse,
    ReplayResponse,
)
from app.services.audit_queue import audit_queue
from app.services.orders import get_customer_context
from app.services.versioning import version_manager

router = APIRouter(prefix="/api/v1/quotes", tags=["quotes"])


@router.post("", response_model=QuoteResponse)
async def create_quote(req: QuoteRequest):
    # Capture active index atomically once at request start (checks Redis version pointer if available)
    index = version_manager.get_active_index() if version_manager._active_index is not None else None
    if index is None:
        db = SessionLocal()
        try:
            index = version_manager.get_active_index(db)
        finally:
            db.close()

    if req.customer_context is not None:
        ctx = req.customer_context
    else:
        db = SessionLocal()
        try:
            ctx = get_customer_context(db, req.customer_id, req.branch_id)
        finally:
            db.close()

    subtotal, discount, total, line_allocs, trace = price_cart(index, req.lines, ctx)

    quote_id = str(uuid.uuid4())
    audit_queue.enqueue(
        {
            "quote_id": quote_id,
            "customer_id": req.customer_id,
            "branch_id": req.branch_id,
            "version_id": index.version_id,
            "cart_snapshot": [line.model_dump(mode="json") for line in req.lines],
            "customer_context_snapshot": ctx.model_dump(mode="json"),
            "subtotal_minor": subtotal,
            "discount_minor": discount,
            "total_minor": total,
            "line_allocations": [a.model_dump(mode="json") for a in line_allocs],
            "trace": trace.model_dump(mode="json"),
            "created_at": utcnow(),
        }
    )

    return QuoteResponse(
        quote_id=quote_id,
        version_id=index.version_id,
        subtotal_minor=subtotal,
        discount_minor=discount,
        total_minor=total,
        line_allocations=line_allocs,
        trace=trace,
    )


@router.get("/{quote_id}/replay", response_model=ReplayResponse)
def replay_quote(quote_id: str, db: Session = Depends(get_db)):
    recent = audit_queue.get_recent(quote_id)
    if recent is not None:
        version_id = recent["version_id"]
        cart_snap = recent["cart_snapshot"]
        ctx_snap = recent["customer_context_snapshot"]
        orig_total = recent["total_minor"]
        orig_trace_raw = recent["trace"]
    else:
        q = db.get(Quote, quote_id)
        if q is None:
            # Cross-replica immediate replay: wait briefly for peer's 10ms audit flush
            time.sleep(0.03)
            db.expire_all()
            q = db.get(Quote, quote_id)
        if q is None:
            raise HTTPException(status_code=404, detail=f"Quote {quote_id} not found")
        version_id = q.version_id
        cart_snap = q.cart_snapshot
        ctx_snap = q.customer_context_snapshot
        orig_total = q.total_minor
        orig_trace_raw = q.trace

    index = version_manager.get_index_for_version(db, version_id)
    lines = [CartLineInput.model_validate(item) for item in cart_snap]
    ctx = CustomerContext.model_validate(ctx_snap)

    _, _, replayed_total, _, replayed_trace = price_cart(index, lines, ctx)
    orig_trace = PricingTrace.model_validate(orig_trace_raw)

    matches = (replayed_total == orig_total) and (replayed_trace == orig_trace)
    return ReplayResponse(
        quote_id=quote_id,
        version_id=version_id,
        matches_original=matches,
        original_total_minor=orig_total,
        replayed_total_minor=replayed_total,
        original_trace=orig_trace,
        replayed_trace=replayed_trace,
    )
