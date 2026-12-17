import hashlib
import hmac
import secrets

from app.core.config import settings


def create_gateway_order() -> str:
    return f"order_mock_{secrets.token_hex(8)}"


def create_payment_id() -> str:
    return f"pay_mock_{secrets.token_hex(8)}"


def _sign(message: bytes) -> str:
    return hmac.new(
        settings.PAYMENT_SECRET.encode("utf-8"), message, hashlib.sha256
    ).hexdigest()


def sign_payment(gateway_order_id: str, gateway_payment_id: str) -> str:
    return _sign(f"{gateway_order_id}|{gateway_payment_id}".encode("utf-8"))


def verify_payment_signature(
    gateway_order_id: str, gateway_payment_id: str, signature: str
) -> bool:
    expected = sign_payment(gateway_order_id, gateway_payment_id)
    return hmac.compare_digest(expected, signature)


def sign_webhook(body: bytes) -> str:
    return _sign(body)


def verify_webhook_signature(body: bytes, signature: str) -> bool:
    return hmac.compare_digest(_sign(body), signature)