"""switch to product variants for clothing shop

Revision ID: c44b36ef60dc
Revises: 7f389c08c77e
Create Date: 2026-12-16 12:34:18.856259

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c44b36ef60dc'
down_revision: Union[str, Sequence[str], None] = '7f389c08c77e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('product_variants',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('product_id', sa.Integer(), nullable=False),
    sa.Column('sku', sa.String(length=50), nullable=False),
    sa.Column('size', sa.String(length=20), nullable=False),
    sa.Column('color', sa.String(length=30), nullable=False),
    sa.Column('stock', sa.Integer(), nullable=False),
    sa.CheckConstraint('stock >= 0', name='ck_variants_stock_non_negative'),
    sa.ForeignKeyConstraint(['product_id'], ['products.id'], ),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('product_id', 'size', 'color', name='uq_variants_product_size_color'),
    sa.UniqueConstraint('sku')
    )
    op.create_index(op.f('ix_product_variants_product_id'), 'product_variants', ['product_id'], unique=False)

    op.add_column('cart_items', sa.Column('variant_id', sa.Integer(), nullable=False))
    op.drop_constraint(op.f('uq_cart_items_cart_product'), 'cart_items', type_='unique')
    op.create_unique_constraint('uq_cart_items_cart_variant', 'cart_items', ['cart_id', 'variant_id'])
    op.drop_constraint(op.f('cart_items_product_id_fkey'), 'cart_items', type_='foreignkey')
    op.create_foreign_key('cart_items_variant_id_fkey', 'cart_items', 'product_variants', ['variant_id'], ['id'])
    op.drop_column('cart_items', 'product_id')

    op.add_column('order_items', sa.Column('variant_id', sa.Integer(), nullable=False))
    op.add_column('order_items', sa.Column('sku', sa.String(length=50), nullable=False))
    op.add_column('order_items', sa.Column('size', sa.String(length=20), nullable=False))
    op.add_column('order_items', sa.Column('color', sa.String(length=30), nullable=False))
    op.drop_constraint(op.f('order_items_product_id_fkey'), 'order_items', type_='foreignkey')
    op.create_foreign_key('order_items_variant_id_fkey', 'order_items', 'product_variants', ['variant_id'], ['id'])
    op.drop_column('order_items', 'product_id')

    op.add_column('products', sa.Column('brand', sa.String(length=100), nullable=True))
    op.add_column('products', sa.Column('fabric', sa.String(length=100), nullable=True))
    op.drop_column('products', 'stock')


def downgrade() -> None:
    """Downgrade schema."""
    op.add_column('products', sa.Column('stock', sa.INTEGER(), autoincrement=False, nullable=False))
    op.drop_column('products', 'fabric')
    op.drop_column('products', 'brand')

    op.add_column('order_items', sa.Column('product_id', sa.INTEGER(), autoincrement=False, nullable=False))
    op.drop_constraint('order_items_variant_id_fkey', 'order_items', type_='foreignkey')
    op.create_foreign_key(op.f('order_items_product_id_fkey'), 'order_items', 'products', ['product_id'], ['id'])
    op.drop_column('order_items', 'color')
    op.drop_column('order_items', 'size')
    op.drop_column('order_items', 'sku')
    op.drop_column('order_items', 'variant_id')

    op.add_column('cart_items', sa.Column('product_id', sa.INTEGER(), autoincrement=False, nullable=False))
    op.drop_constraint('cart_items_variant_id_fkey', 'cart_items', type_='foreignkey')
    op.create_foreign_key(op.f('cart_items_product_id_fkey'), 'cart_items', 'products', ['product_id'], ['id'])
    op.drop_constraint('uq_cart_items_cart_variant', 'cart_items', type_='unique')
    op.create_unique_constraint(op.f('uq_cart_items_cart_product'), 'cart_items', ['cart_id', 'product_id'])
    op.drop_column('cart_items', 'variant_id')

    op.drop_index(op.f('ix_product_variants_product_id'), table_name='product_variants')
    op.drop_table('product_variants')