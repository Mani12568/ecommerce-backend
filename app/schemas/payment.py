from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

from app.models.order import OrderStatus
from app.models.payment import PaymentStatus


class PaymentStartOut(BaseModel):
    order_id: int
    gateway_order_id: str
    amount: Decimal
    currency: str


class MockPayRequest(BaseModel):
    gateway_order_id: str
    outcome: Literal["success", "failure"] = "success"


class MockPayOut(BaseModel):
    gateway_order_id: str
    gateway_payment_id: str
    signature: str | None
    webhook_body: str
    webhook_signature: str


class PaymentVerifyRequest(BaseModel):
    gateway_order_id: str
    gateway_payment_id: str
    signature: str


class PaymentVerifyOut(BaseModel):
    order_id: int
    order_status: OrderStatus
    payment_status: PaymentStatus


class WebhookAck(BaseModel):
    received: bool = True
    duplicate: bool = False