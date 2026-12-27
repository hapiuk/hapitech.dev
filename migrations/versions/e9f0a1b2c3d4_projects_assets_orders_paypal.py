"""Projects, Asset Register, saved rig edits, shop orders (Kindred) and PayPal payments on HapiTech invoices.
Only adds new tables; nothing existing is changed.

Revision ID: e9f0a1b2c3d4
Revises: c7d8e9f0a1b2
"""
from alembic import op
import sqlalchemy as sa

revision = 'e9f0a1b2c3d4'
down_revision = 'c7d8e9f0a1b2'
branch_labels = None
depends_on = None


def _stamps():
    return [sa.Column("created_at", sa.DateTime, nullable=False), sa.Column("updated_at", sa.DateTime, nullable=False)]


def upgrade():
    op.create_table(
        "projects", sa.Column("id", sa.Integer, primary_key=True), sa.Column("slug", sa.String(40), nullable=False),
        sa.Column("name", sa.String(120), nullable=False), sa.Column("summary", sa.String(300)),
        sa.Column("status", sa.String(20), nullable=False), sa.Column("url", sa.String(300)),
        sa.Column("colour", sa.String(9), nullable=False), sa.Column("next_step", sa.Text),
        sa.Column("sort", sa.Integer, nullable=False), sa.Column("assets_synced_at", sa.DateTime), *_stamps())
    op.create_index("ix_projects_slug", "projects", ["slug"], unique=True)

    op.create_table(
        "assets", sa.Column("id", sa.Integer, primary_key=True), sa.Column("ref", sa.String(220), nullable=False),
        sa.Column("home_id", sa.Integer, sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("name", sa.String(160), nullable=False), sa.Column("category", sa.String(60), nullable=False),
        sa.Column("grp", sa.String(160)), sa.Column("status", sa.String(20), nullable=False),
        sa.Column("priority", sa.String(4)), sa.Column("summary", sa.Text), sa.Column("tags_json", sa.Text),
        sa.Column("notes_json", sa.Text), sa.Column("prompts_json", sa.Text), sa.Column("files_json", sa.Text),
        sa.Column("thumb", sa.Integer), sa.Column("search", sa.Text), sa.Column("sort", sa.Integer, nullable=False),
        sa.Column("retired_at", sa.DateTime), *_stamps())
    op.create_index("ix_assets_ref", "assets", ["ref"], unique=True)
    for c in ("home_id", "category", "status"):
        op.create_index(f"ix_assets_{c}", "assets", [c])

    op.create_table(
        "asset_projects",
        sa.Column("asset_id", sa.Integer, sa.ForeignKey("assets.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("project_id", sa.Integer, sa.ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True))

    op.create_table(
        "rig_edits", sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("asset_id", sa.Integer, sa.ForeignKey("assets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("file_path", sa.String(400), nullable=False), sa.Column("name", sa.String(120), nullable=False),
        sa.Column("ops_json", sa.Text, nullable=False), *_stamps())
    op.create_index("ix_rig_edits_asset_id", "rig_edits", ["asset_id"])

    op.create_table(
        "shop_orders", sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("project_id", sa.Integer, sa.ForeignKey("projects.id"), nullable=False),
        sa.Column("external_id", sa.String(64), nullable=False), sa.Column("title", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(60)), sa.Column("customer", sa.String(255)),
        sa.Column("status", sa.String(30), nullable=False), sa.Column("price_pence", sa.Integer),
        sa.Column("paid_pence", sa.Integer), sa.Column("voucher", sa.String(40)), sa.Column("paypal_ref", sa.String(64)),
        sa.Column("ordered_at", sa.DateTime), sa.Column("paid_at", sa.DateTime), sa.Column("refunded_at", sa.DateTime),
        *_stamps(), sa.UniqueConstraint("project_id", "external_id"))
    for c in ("project_id", "status", "ordered_at", "paid_at"):
        op.create_index(f"ix_shop_orders_{c}", "shop_orders", [c])

    op.create_table(
        "paypal_payments", sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("invoice_id", sa.Integer, sa.ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("order_id", sa.String(64), nullable=False, unique=True), sa.Column("capture_id", sa.String(64), unique=True),
        sa.Column("amount_pence", sa.Integer, nullable=False), sa.Column("status", sa.String(20), nullable=False),
        sa.Column("note", sa.String(300)), sa.Column("paid_at", sa.DateTime), *_stamps())
    op.create_index("ix_paypal_payments_invoice_id", "paypal_payments", ["invoice_id"])

    op.create_table(
        "sent_emails", sa.Column("id", sa.Integer, primary_key=True), sa.Column("batch", sa.String(16), nullable=False),
        sa.Column("account_id", sa.Integer, sa.ForeignKey("accounts.id", ondelete="SET NULL")),
        sa.Column("to_name", sa.String(160)), sa.Column("to_email", sa.String(255), nullable=False),
        sa.Column("subject", sa.String(150), nullable=False), sa.Column("body", sa.Text, nullable=False),
        sa.Column("error", sa.String(200)), *_stamps())
    op.create_index("ix_sent_emails_batch", "sent_emails", ["batch"])
    op.create_index("ix_sent_emails_account_id", "sent_emails", ["account_id"])


def downgrade():
    op.drop_table("sent_emails")
    for t in ("paypal_payments", "shop_orders", "rig_edits", "asset_projects", "assets", "projects"):
        op.drop_table(t)
