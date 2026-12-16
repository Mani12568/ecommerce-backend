from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from app.models.cart import Cart, CartItem
from app.models.order import Order, OrderItem, OrderStatus
from app.models.product import ProductVariant
from app.models.user import User
from app.services.order_status import (
    ADMIN_SETTABLE_STATUSES,
    can_transition,
)


class OrderError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def _lock_variants(db: Session, variant_ids: set[int]) -> dict[int, ProductVariant]:
    # Always lock in id order, so two transactions can never wait on each other in a circle
    rows = db.scalars(
        select(ProductVariant)
        .where(ProductVariant.id.in_(sorted(variant_ids)))
        .order_by(ProductVariant.id)
        .with_for_update()
    ).all()
    return {v.id: v for v in rows}


def _lock_order(db: Session, order_id: int) -> Order | None:
    return db.scalar(
        select(Order)
        .where(Order.id == order_id)
        .options(selectinload(Order.items))
        .with_for_update()
    )


def _release_stock(db: Session, order: Order) -> None:
    variants = _lock_variants(db, {item.variant_id for item in order.items})
    for item in order.items:
        variants[item.variant_id].stock += item.quantity


def checkout(db: Session, user: User, shipping_address: str) -> Order:
    # Lock the user's cart row first. A second checkout from the same user
    # (double click) waits here, then finds the cart already empty.
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id).with_for_update())
    if cart is None:
        raise OrderError("Your cart is empty")

    cart_items = db.scalars(
        select(CartItem).where(CartItem.cart_id == cart.id).order_by(CartItem.id)
    ).all()
    if not cart_items:
        db.rollback()
        raise OrderError("Your cart is empty")

    # Lock every variant being bought, so nobody else can change its stock
    # until this transaction finishes
    variants = _lock_variants(db, {ci.variant_id for ci in cart_items})

    problems = []
    for ci in cart_items:
        variant = variants.get(ci.variant_id)
        if variant is None or not variant.product.is_active:
            problems.append("An item in your cart is no longer available")
        elif variant.stock < ci.quantity:
            problems.append(
                f"{variant.product.name} ({variant.size}, {variant.color}): "
                f"only {variant.stock} left"
            )
    if problems:
        db.rollback()
        raise OrderError("; ".join(dict.fromkeys(problems)), 409)

    order = Order(
        user_id=user.id,
        status=OrderStatus.PENDING,
        total_amount=Decimal("0.00"),
        shipping_address=shipping_address,
    )
    total = Decimal("0.00")
    for ci in cart_items:
        variant = variants[ci.variant_id]
        product = variant.product
        variant.stock -= ci.quantity
        total += product.price * ci.quantity
        order.items.append(
            OrderItem(
                variant_id=variant.id,
                product_name=product.name,
                sku=variant.sku,
                size=variant.size,
                color=variant.color,
                unit_price=product.price,
                quantity=ci.quantity,
            )
        )
    order.total_amount = total

    db.add(order)
    db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    db.commit()
    db.refresh(order)
    return order


def cancel_order(db: Session, user: User, order_id: int) -> Order:
    order = _lock_order(db, order_id)
    if order is None or order.user_id != user.id:
        db.rollback()
        raise OrderError("Order not found", 404)

    if not can_transition(order.status, OrderStatus.CANCELLED):
        db.rollback()
        raise OrderError(
            f"An order that is {order.status.value} cannot be cancelled", 409
        )

    order.status = OrderStatus.CANCELLED
    _release_stock(db, order)
    db.commit()
    db.refresh(order)
    return order


def admin_update_status(db: Session, order_id: int, new_status: OrderStatus) -> Order:
    if new_status not in ADMIN_SETTABLE_STATUSES:
        raise OrderError("Admins can only set the status to shipped or delivered", 400)

    order = _lock_order(db, order_id)
    if order is None:
        db.rollback()
        raise OrderError("Order not found", 404)

    if not can_transition(order.status, new_status):
        db.rollback()
        raise OrderError(
            f"Cannot move an order from {order.status.value} to {new_status.value}",
            409,
        )

    order.status = new_status
    db.commit()
    db.refresh(order)
    return order