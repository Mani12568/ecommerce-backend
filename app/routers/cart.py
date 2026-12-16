from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.deps import get_current_user
from app.db.session import get_db
from app.models.cart import Cart, CartItem
from app.models.product import ProductVariant
from app.models.user import User
from app.schemas.cart import CartItemAdd, CartItemOut, CartItemUpdate, CartOut

router = APIRouter(prefix="/cart", tags=["Cart"])

MAX_QTY_PER_LINE = 20


def _get_or_create_cart(db: Session, user: User) -> Cart:
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    if cart is None:
        cart = Cart(user_id=user.id)
        db.add(cart)
        try:
            db.commit()
        except IntegrityError:
            # two first requests arrived together; the other one created the cart
            db.rollback()
            cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
        else:
            db.refresh(cart)
    return cart


def _build_cart_out(db: Session, cart: Cart) -> CartOut:
    items = db.scalars(
        select(CartItem)
        .where(CartItem.cart_id == cart.id)
        .options(joinedload(CartItem.variant).joinedload(ProductVariant.product))
        .order_by(CartItem.id)
    ).all()

    out_items = []
    total_amount = Decimal("0.00")
    total_items = 0
    for item in items:
        variant = item.variant
        product = variant.product
        line_total = product.price * item.quantity
        total_amount += line_total
        total_items += item.quantity
        out_items.append(
            CartItemOut(
                id=item.id,
                variant_id=variant.id,
                product_id=product.id,
                product_name=product.name,
                sku=variant.sku,
                size=variant.size,
                color=variant.color,
                unit_price=product.price,
                quantity=item.quantity,
                line_total=line_total,
                available_stock=variant.stock,
            )
        )

    return CartOut(
        id=cart.id,
        items=out_items,
        total_items=total_items,
        total_amount=total_amount,
    )


def _get_item(db: Session, cart: Cart, item_id: int) -> CartItem:
    item = db.scalar(
        select(CartItem).where(CartItem.id == item_id, CartItem.cart_id == cart.id)
    )
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cart item not found")
    return item


@router.get("", response_model=CartOut)
def view_cart(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
):
    cart = _get_or_create_cart(db, current_user)
    return _build_cart_out(db, cart)


@router.post("/items", response_model=CartOut)
def add_item(
    payload: CartItemAdd,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    variant = db.get(ProductVariant, payload.variant_id)
    if variant is None or not variant.product.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product variant not found")

    cart = _get_or_create_cart(db, current_user)
    item = db.scalar(
        select(CartItem).where(
            CartItem.cart_id == cart.id, CartItem.variant_id == variant.id
        )
    )

    new_quantity = payload.quantity + (item.quantity if item else 0)
    if new_quantity > MAX_QTY_PER_LINE:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"You can add at most {MAX_QTY_PER_LINE} of one item",
        )
    if new_quantity > variant.stock:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Only {variant.stock} in stock"
        )

    if item:
        item.quantity = new_quantity
    else:
        db.add(CartItem(cart_id=cart.id, variant_id=variant.id, quantity=new_quantity))

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Cart was changed at the same time, try again"
        )
    return _build_cart_out(db, cart)


@router.patch("/items/{item_id}", response_model=CartOut)
def update_item(
    item_id: int,
    payload: CartItemUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    cart = _get_or_create_cart(db, current_user)
    item = _get_item(db, cart, item_id)

    if payload.quantity > item.variant.stock:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Only {item.variant.stock} in stock"
        )

    item.quantity = payload.quantity
    db.commit()
    return _build_cart_out(db, cart)


@router.delete("/items/{item_id}", response_model=CartOut)
def remove_item(
    item_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    cart = _get_or_create_cart(db, current_user)
    item = _get_item(db, cart, item_id)
    db.delete(item)
    db.commit()
    return _build_cart_out(db, cart)


@router.delete("", response_model=CartOut)
def clear_cart(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
):
    cart = _get_or_create_cart(db, current_user)
    db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    db.commit()
    return _build_cart_out(db, cart)