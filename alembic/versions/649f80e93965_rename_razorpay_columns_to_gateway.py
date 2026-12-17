"""rename razorpay columns to gateway

Revision ID: 649f80e93965
Revises: c44b36ef60dc
Create Date: 2026-12-17 12:04:47.552679

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '649f80e93965'
down_revision: Union[str, Sequence[str], None] = 'c44b36ef60dc'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column("orders", "razorpay_order_id", new_column_name="gateway_order_id")
    op.alter_column("payments", "razorpay_order_id", new_column_name="gateway_order_id")
    op.alter_column(
        "payments", "razorpay_payment_id", new_column_name="gateway_payment_id"
    )
    op.drop_index("ix_payments_razorpay_order_id", table_name="payments")
    op.create_index(
        "ix_payments_gateway_order_id", "payments", ["gateway_order_id"], unique=False
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_payments_gateway_order_id", table_name="payments")
    op.create_index(
        "ix_payments_razorpay_order_id", "payments", ["razorpay_order_id"], unique=False
    )
    op.alter_column(
        "payments", "gateway_payment_id", new_column_name="razorpay_payment_id"
    )
    op.alter_column("payments", "gateway_order_id", new_column_name="razorpay_order_id")
    op.alter_column("orders", "gateway_order_id", new_column_name="razorpay_order_id")