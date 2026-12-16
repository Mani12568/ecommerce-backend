from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.deps import require_admin
from app.db.session import get_db
from app.models.product import Category, Product, ProductVariant
from app.models.user import User
from app.schemas.product import (
    ProductCreate,
    ProductList,
    ProductOut,
    ProductUpdate,
    VariantCreate,
    VariantOut,
    VariantUpdate,
)

router = APIRouter(prefix="/products", tags=["Products"])


def _load_product(db: Session, product_id: int) -> Product | None:
    return db.scalar(
        select(Product)
        .where(Product.id == product_id)
        .options(joinedload(Product.category), selectinload(Product.variants))
    )


def _check_category(db: Session, category_id: int | None) -> None:
    if category_id is not None and db.get(Category, category_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Category not found")


@router.get("", response_model=ProductList)
def list_products(
    q: str | None = Query(default=None, description="Search name, brand or description"),
    category_id: int | None = None,
    min_price: Decimal | None = Query(default=None, ge=0),
    max_price: Decimal | None = Query(default=None, ge=0),
    size: str | None = None,
    color: str | None = None,
    in_stock: bool = False,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    conditions = [Product.is_active.is_(True)]

    if q:
        pattern = f"%{q}%"
        conditions.append(
            or_(
                Product.name.ilike(pattern),
                Product.brand.ilike(pattern),
                Product.description.ilike(pattern),
            )
        )
    if category_id is not None:
        conditions.append(Product.category_id == category_id)
    if min_price is not None:
        conditions.append(Product.price >= min_price)
    if max_price is not None:
        conditions.append(Product.price <= max_price)

    variant_conditions = []
    if size:
        variant_conditions.append(func.lower(ProductVariant.size) == size.lower())
    if color:
        variant_conditions.append(func.lower(ProductVariant.color) == color.lower())
    if in_stock:
        variant_conditions.append(ProductVariant.stock > 0)
    if variant_conditions:
        conditions.append(
            exists().where(ProductVariant.product_id == Product.id, *variant_conditions)
        )

    total = db.scalar(select(func.count()).select_from(Product).where(*conditions))

    products = db.scalars(
        select(Product)
        .where(*conditions)
        .options(joinedload(Product.category), selectinload(Product.variants))
        .order_by(Product.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    return ProductList(items=products, total=total, page=page, page_size=page_size)


@router.get("/{product_id}", response_model=ProductOut)
def get_product(product_id: int, db: Session = Depends(get_db)):
    product = _load_product(db, product_id)
    if product is None or not product.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
    return product


@router.post("", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    _check_category(db, payload.category_id)

    skus = [v.sku for v in payload.variants]
    if skus:
        taken = db.scalar(select(ProductVariant.sku).where(ProductVariant.sku.in_(skus)))
        if taken:
            raise HTTPException(status.HTTP_409_CONFLICT, f"SKU already exists: {taken}")

    product = Product(
        name=payload.name,
        description=payload.description,
        brand=payload.brand,
        fabric=payload.fabric,
        price=payload.price,
        category_id=payload.category_id,
        variants=[ProductVariant(**v.model_dump()) for v in payload.variants],
    )
    db.add(product)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Duplicate SKU or variant")
    return _load_product(db, product.id)


@router.patch("/{product_id}", response_model=ProductOut)
def update_product(
    product_id: int,
    payload: ProductUpdate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    product = _load_product(db, product_id)
    if product is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")

    data = payload.model_dump(exclude_unset=True)
    for field in ("name", "price", "is_active"):
        if field in data and data[field] is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY, f"{field} cannot be null"
            )
    if "category_id" in data:
        _check_category(db, data["category_id"])

    for field, value in data.items():
        setattr(product, field, value)
    db.commit()
    return _load_product(db, product_id)


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(
    product_id: int,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
    product.is_active = False
    db.commit()


@router.post(
    "/{product_id}/variants",
    response_model=VariantOut,
    status_code=status.HTTP_201_CREATED,
)
def add_variant(
    product_id: int,
    payload: VariantCreate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    product = db.get(Product, product_id)
    if product is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")

    variant = ProductVariant(product_id=product_id, **payload.model_dump())
    db.add(variant)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "SKU already exists, or this size and color already exists for the product",
        )
    db.refresh(variant)
    return variant


@router.patch("/variants/{variant_id}", response_model=VariantOut)
def update_variant(
    variant_id: int,
    payload: VariantUpdate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    variant = db.get(ProductVariant, variant_id)
    if variant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Variant not found")

    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        if value is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_ENTITY, f"{field} cannot be null"
            )
        setattr(variant, field, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "SKU already exists, or this size and color already exists for the product",
        )
    db.refresh(variant)
    return variant