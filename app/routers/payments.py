from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.payment import (
    MockPayOut,
    MockPayRequest,
    PaymentStartOut,
    PaymentVerifyOut,
    PaymentVerifyRequest,
    WebhookAck,
)
from app.services import payment_service
from app.services.order_service import OrderError

router = APIRouter(prefix="/payments", tags=["Payments"])


def _raise_http(error: OrderError):
    raise HTTPException(error.status_code, error.message)


@router.post("/orders/{order_id}/start", response_model=PaymentStartOut)
def start_payment(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        order = payment_service.start_payment(db, current_user, order_id)
    except OrderError as e:
        _raise_http(e)
    return PaymentStartOut(
        order_id=order.id,
        gateway_order_id=order.gateway_order_id,
        amount=order.total_amount,
        currency="INR",
    )


@router.post("/mock-pay", response_model=MockPayOut)
def mock_pay(
    payload: MockPayRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Stands in for the gateway's checkout popup. A real gateway has no such endpoint."""
    try:
        return payment_service.mock_pay(
            db, current_user, payload.gateway_order_id, payload.outcome
        )
    except OrderError as e:
        _raise_http(e)


@router.post("/verify", response_model=PaymentVerifyOut)
def verify_payment(
    payload: PaymentVerifyRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        order, payment_status = payment_service.verify_payment(
            db,
            current_user,
            payload.gateway_order_id,
            payload.gateway_payment_id,
            payload.signature,
        )
    except OrderError as e:
        _raise_http(e)
    return PaymentVerifyOut(
        order_id=order.id,
        order_status=order.status,
        payment_status=payment_status,
    )


@router.post("/webhook", response_model=WebhookAck)
async def payment_webhook(
    request: Request,
    x_signature: str = Header(default=""),
    db: Session = Depends(get_db),
):
    body = await request.body()
    try:
        duplicate = payment_service.process_webhook(db, body, x_signature)
    except OrderError as e:
        _raise_http(e)
    return WebhookAck(duplicate=duplicate)