from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = None


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None


class VariantCreate(BaseModel):
    sku: str = Field(min_length=1, max_length=50)
    size: str = Field(min_length=1, max_length=20)
    color: str = Field(min_length=1, max_length=30)
    stock: int = Field(default=0, ge=0)


class VariantUpdate(BaseModel):
    sku: str | None = Field(default=None, min_length=1, max_length=50)
    size: str | None = Field(default=None, min_length=1, max_length=20)
    color: str | None = Field(default=None, min_length=1, max_length=30)
    stock: int | None = Field(default=None, ge=0)


class VariantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    sku: str
    size: str
    color: str
    stock: int


class ProductCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    brand: str | None = Field(default=None, max_length=100)
    fabric: str | None = Field(default=None, max_length=100)
    price: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    category_id: int | None = None
    variants: list[VariantCreate] = []

    @model_validator(mode="after")
    def no_duplicate_variants(self):
        combos = [(v.size.lower(), v.color.lower()) for v in self.variants]
        skus = [v.sku for v in self.variants]
        if len(combos) != len(set(combos)):
            raise ValueError("Duplicate size and color combination in variants")
        if len(skus) != len(set(skus)):
            raise ValueError("Duplicate SKU in variants")
        return self


class ProductUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    brand: str | None = Field(default=None, max_length=100)
    fabric: str | None = Field(default=None, max_length=100)
    price: Decimal | None = Field(default=None, ge=0, max_digits=10, decimal_places=2)
    category_id: int | None = None
    is_active: bool | None = None


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None
    brand: str | None
    fabric: str | None
    price: Decimal
    is_active: bool
    category: CategoryOut | None
    variants: list[VariantOut]
    created_at: datetime


class ProductList(BaseModel):
    items: list[ProductOut]
    total: int
    page: int
    page_size: int