from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session
from app.database import get_db
from app.models import OrderLine
from app.schemas import OrderReserveRequest, OrderResponse, ReturnLineRequest, ReturnResponse
from app.services.orders import cancel_order, confirm_order, reserve_order, return_order_line
from app.services.versioning import version_manager

router = APIRouter(prefix="/api/v1/orders", tags=["orders"])


@router.post("/reserve", response_model=OrderResponse)
def api_reserve_order(
    req: OrderReserveRequest,
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
):
    index = version_manager.get_active_index(db)
    return reserve_order(db, index, req, idempotency_key=idempotency_key)


@router.post("/{order_id}/confirm")
def api_confirm_order(order_id: str, db: Session = Depends(get_db)):
    try:
        order = confirm_order(db, order_id)
        return {"order_id": order.order_id, "status": order.status}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/{order_id}/cancel")
def api_cancel_order(order_id: str, db: Session = Depends(get_db)):
    try:
        order = cancel_order(db, order_id)
        return {"order_id": order.order_id, "status": order.status}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/{order_id}/return", response_model=ReturnResponse)
def api_return_order_line(order_id: str, req: ReturnLineRequest, db: Session = Depends(get_db)):
    try:
        return return_order_line(db, order_id, req)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/{order_id}/lines")
def api_get_order_lines(order_id: str, db: Session = Depends(get_db)):
    lines = db.query(OrderLine).filter(OrderLine.order_id == order_id).order_by(OrderLine.line_index).all()
    return [
        {
            "line_id": l.line_id,
            "sku": l.sku,
            "qty": l.qty,
            "gross_minor": l.gross_minor,
            "discount_minor": l.discount_minor,
            "net_minor": l.net_minor,
            "returned_qty": l.returned_qty,
        }
        for l in lines
    ]
