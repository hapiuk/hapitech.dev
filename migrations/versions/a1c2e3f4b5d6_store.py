"""The HapiTech store: products (price and on/off) and their orders. Also marks Kindred's test payments.

Revision ID: a1c2e3f4b5d6
Revises: f0a1b2c3d4e5
"""
from alembic import op
import sqlalchemy as sa

revision = 'a1c2e3f4b5d6'
down_revision = 'f0a1b2c3d4e5'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("shop_orders", sa.Column("test", sa.Boolean, nullable=False, server_default=sa.false()))
    op.create_table(
        "store_products",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("slug", sa.String(60), nullable=False, unique=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("summary", sa.String(300), nullable=False),
        sa.Column("price_pence", sa.Integer),
        sa.Column("on_sale", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()))
    op.create_table(
        "store_orders",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("token", sa.String(43), nullable=False, unique=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("lines_json", sa.Text, nullable=False),
        sa.Column("total_pence", sa.Integer, nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="unpaid", index=True),
        sa.Column("start_now", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("test", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("paypal_order", sa.String(64), unique=True),
        sa.Column("capture_id", sa.String(64), unique=True),
        sa.Column("note", sa.String(300)),
        sa.Column("downloads", sa.Integer, nullable=False, server_default="0"),
        sa.Column("paid_at", sa.DateTime, index=True),
        sa.Column("refunded_at", sa.DateTime),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()))


def downgrade():
    op.drop_table("store_orders")
    op.drop_table("store_products")
    with op.batch_alter_table("shop_orders") as t:
        t.drop_column("test")
