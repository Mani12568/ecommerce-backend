import json
import secrets

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.order import Order, OrderStatus
from app.models.payment import Payment, PaymentStatus, WebhookEvent
from app.models.user import User
from app.services import mock_gateway
from app.services.order_service import OrderError
from app.services.order_status import can_transition

PAID_OR_LATER = {OrderStatus.PAID, OrderStatus.SHIPPED, OrderStatus.DELIVERED}


def _lock_order_by_gateway_id(db: Session, gateway_order_id: str) -> Order | None:
    return db.scalar(
        select(Order)
        .where(Order.gateway_order_id == gateway_order_id)
        .with_for_update()
    )


def _record_payment(
    db: Session, order: Order, gateway_payment_id: str, status: PaymentStatus
) -> Payment:
    existing = db.scalar(
        select(Payment).where(Payment.gateway_payment_id == gateway_payment_id)
    )
    if existing is not None:
        return existing

    attempt = db.scalar(
        select(Payment)
        .where(
            Payment.gateway_order_id == order.gateway_order_id,
            Payment.status == PaymentStatus.CREATED,
        )
        .order_by(Payment.id.desc())
    )
    if attempt is None:
        attempt = Payment(
            order_id=order.id,
            gateway_order_id=order.gateway_order_id,
            amount=order.total_amount,
            currency="INR",
        )
        db.add(attempt)
    attempt.gateway_payment_id = gateway_payment_id
    attempt.status = status
    return attempt


def _apply_success(db: Session, order: Order, gateway_payment_id: str) -> str:
    if order.status in PAID_OR_LATER:
        return "already_paid"
    if not can_transition(order.status, OrderStatus.PAID):
        return "order_closed"
    _record_payment(db, order, gateway_payment_id, PaymentStatus.SUCCESS)
    order.status = OrderStatus.PAID
    return "paid"


def _apply_failure(db: Session, order: Order, gateway_payment_id: str) -> None:
    # A failed attempt is recorded, but the order stays pending so the
    # customer can try again. Stock stays reserved until they pay or cancel.
    if order.status == OrderStatus.PENDING:
        _record_payment(db, order, gateway_payment_id, PaymentStatus.FAILED)


def start_payment(db: Session, user: User, order_id: int) -> Order:
    order = db.scalar(select(Order).where(Order.id == order_id).with_for_update())
    if order is None or order.user_id != user.id:
        db.rollback()
        raise OrderError("Order not found", 404)
    if order.status != OrderStatus.PENDING:
        db.rollback()
        raise OrderError(
            f"Cannot pay for an order that is {order.status.value}", 409
        )

    if order.gateway_order_id is None:
        order.gateway_order_id = mock_gateway.create_gateway_order()

    open_attempt = db.scalar(
        select(Payment).where(
            Payment.gateway_order_id == order.gateway_order_id,
            Payment.status == PaymentStatus.CREATED,
        )
    )
    if open_attempt is None:
        db.add(
            Payment(
                order_id=order.id,
                gateway_order_id=order.gateway_order_id,
                amount=order.total_amount,
                currency="INR",
            )
        )
    db.commit()
    return order


def mock_pay(db: Session, user: User, gateway_order_id: str, outcome: str) -> dict:
    order = db.scalar(select(Order).where(Order.gateway_order_id == gateway_order_id))
    if order is None or order.user_id != user.id:
        raise OrderError("Payment order not found", 404)

    payment_id = mock_gateway.create_payment_id()
    if outcome == "success":
        signature = mock_gateway.sign_payment(gateway_order_id, payment_id)
        event_type = "payment.captured"
    else:
        signature = None
        event_type = "payment.failed"

    body = json.dumps(
        {
            "event_id": f"evt_mock_{secrets.token_hex(8)}",
            "event": event_type,
            "gateway_order_id": gateway_order_id,
            "gateway_payment_id": payment_id,
        },
        separators=(",", ":"),
    )
    return {
        "gateway_order_id": gateway_order_id,
        "gateway_payment_id": payment_id,
        "signature": signature,
        "webhook_body": body,
        "webhook_signature": mock_gateway.sign_webhook(body.encode("utf-8")),
    }


def verify_payment(
    db: Session,
    user: User,
    gateway_order_id: str,
    gateway_payment_id: str,
    signature: str,
) -> tuple[Order, PaymentStatus]:
    if not mock_gateway.verify_payment_signature(
        gateway_order_id, gateway_payment_id, signature
    ):
        raise OrderError("Invalid payment signature", 400)

    order = _lock_order_by_gateway_id(db, gateway_order_id)
    if order is None or order.user_id != user.id:
        db.rollback()
        raise OrderError("Payment order not found", 404)

    outcome = _apply_success(db, order, gateway_payment_id)
    if outcome == "order_closed":
        db.rollback()
        raise OrderError(
            f"This order is {order.status.value}, so the payment cannot be applied",
            409,
        )

    payment = db.scalar(
        select(Payment).where(Payment.gateway_payment_id == gateway_payment_id)
    )
    payment_status = payment.status if payment else PaymentStatus.SUCCESS
    db.commit()
    db.refresh(order)
    return order, payment_status


def process_webhook(db: Session, body: bytes, signature: str) -> bool:
    """Returns True if this event was already processed (a duplicate)."""
    if not mock_gateway.verify_webhook_signature(body, signature):
        raise OrderError("Invalid webhook signature", 400)

    try:
        data = json.loads(body)
        event_id = data["event_id"]
        event_type = data["event"]
    except (ValueError, KeyError, TypeError):
        raise OrderError("Malformed webhook body", 400)

    if not all(
        isinstance(v, str) and 0 < len(v) <= 100 for v in (event_id, event_type)
    ):
        raise OrderError("Malformed webhook body", 400)

    # The event record and everything it changes commit together. If processing
    # fails halfway, the record is rolled back too, so the retry is not mistaken
    # for a duplicate.
    try:
        db.add(WebhookEvent(event_id=event_id, event_type=event_type))
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            return True

        gateway_order_id = data.get("gateway_order_id")
        payment_id = data.get("gateway_payment_id")
        if (
            isinstance(gateway_order_id, str)
            and isinstance(payment_id, str)
            and 0 < len(payment_id) <= 100
        ):
            order = _lock_order_by_gateway_id(db, gateway_order_id)
            if order is not None:
                if event_type == "payment.captured":
                    _apply_success(db, order, payment_id)
                elif event_type == "payment.failed":
                    _apply_failure(db, order, payment_id)

        db.commit()
        return False
    except Exception:
        db.rollback()
        raise