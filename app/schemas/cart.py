from decimal import Decimal

from pydantic import BaseModel, Field


class CartItemAdd(BaseModel):
    variant_id: int
    quantity: int = Field(default=1, ge=1, le=20)


class CartItemUpdate(BaseModel):
    quantity: int = Field(ge=1, le=20)


class CartItemOut(BaseModel):
    id: int
    variant_id: int
    product_id: int
    product_name: str
    sku: str
    size: str
    color: str
    unit_price: Decimal
    quantity: int
    line_total: Decimal
    available_stock: int


class CartOut(BaseModel):
    id: int
    items: list[CartItemOut]
    total_items: int
    total_amount: Decimal