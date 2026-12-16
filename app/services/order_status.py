from app.models.order import OrderStatus

ALLOWED_TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.PENDING: {OrderStatus.PAID, OrderStatus.CANCELLED, OrderStatus.FAILED},
    OrderStatus.PAID: {OrderStatus.SHIPPED},
    OrderStatus.SHIPPED: {OrderStatus.DELIVERED},
    OrderStatus.DELIVERED: set(),
    OrderStatus.CANCELLED: set(),
    OrderStatus.FAILED: set(),
}

# Statuses after which the reserved stock goes back on the shelf
STOCK_RELEASING_STATUSES = {OrderStatus.CANCELLED, OrderStatus.FAILED}

# Statuses an admin may set by hand. PAID comes only from a verified payment,
# and CANCELLED / FAILED are handled by the cancel flow and the payment flow.
ADMIN_SETTABLE_STATUSES = {OrderStatus.SHIPPED, OrderStatus.DELIVERED}


def can_transition(current: OrderStatus, new: OrderStatus) -> bool:
    return new in ALLOWED_TRANSITIONS[current]