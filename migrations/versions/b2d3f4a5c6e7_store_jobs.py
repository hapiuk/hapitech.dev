"""Store jobs: each service in an order is accepted or declined on its own, and can become a task.
Also the optional monthly supporter subscription.

Revision ID: b2d3f4a5c6e7
Revises: a1c2e3f4b5d6
"""
import json

from alembic import op
import sqlalchemy as sa

revision = 'b2d3f4a5c6e7'
down_revision = 'a1c2e3f4b5d6'
branch_labels = None
depends_on = None

PRICES = {'rat-station-crew': 499, 'rat-pilots': 499, 'airfield-buildings': 299, 'airfield-supply': 299, 'base-defences': 299, 'airfield-props': 299, 'radar-towers': 199, 'landmarks-harbour': 299, 'country-military-vehicles': 299, 'tintable-village': 299, 'tintable-town': 299, 'tintable-airfield': 299, 'tintable-1940s-traffic': 299, 'tintable-french-traffic': 199, 'retro-living-room': 299, 'cat-corner': 199, 'cottage-extras': 199}
REMAKE = {"kindred:soft_canopy_foliage": "Trees and hedges.", "kindred:plot_woodland_accents": "Pine, fern, foxglove and stone.",
          "kindred:forest_trees_and_wildflowers": "Flowers and trees.", "kindred:blossom_hollow_payoff": "The cherry tree only (the bench is still on sale)."}


def upgrade():
    jobs = op.create_table(
        "store_jobs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("order_id", sa.Integer, sa.ForeignKey("store_orders.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("n", sa.Integer, nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="new", index=True),
        sa.Column("reason", sa.String(500)),
        sa.Column("refund_id", sa.String(64)),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("order_id", "n"))
    with op.batch_alter_table("store_orders") as t:
        t.add_column(sa.Column("vat_number", sa.String(40)))
        t.add_column(sa.Column("seen_at", sa.DateTime))
        t.add_column(sa.Column("refunded_pence", sa.Integer, nullable=False, server_default="0"))
    with op.batch_alter_table("assets") as t:
        t.add_column(sa.Column("my_note", sa.Text))
    with op.batch_alter_table("tasks") as t:
        t.add_column(sa.Column("store_job_id", sa.Integer))
        t.create_foreign_key("fk_tasks_store_job", "store_jobs", ["store_job_id"], ["id"], ondelete="SET NULL")
        t.create_unique_constraint("uq_tasks_store_job", ["store_job_id"])
    op.create_table(
        "supporters",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("token", sa.String(43), nullable=False, unique=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending", index=True),
        sa.Column("paypal_id", sa.String(64), unique=True),
        sa.Column("test", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("thanked", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("started_at", sa.DateTime),
        sa.Column("ended_at", sa.DateTime),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()))
    op.create_table(
        "supporter_payments",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("supporter_id", sa.Integer, sa.ForeignKey("supporters.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("paypal_id", sa.String(64), nullable=False, unique=True),
        sa.Column("pence", sa.Integer, nullable=False),
        sa.Column("paid_at", sa.DateTime, nullable=False),
        sa.Column("refunded_at", sa.DateTime))
    con = op.get_bind()
    to = {"new": "new", "check": "new", "doing": "accepted", "done": "done", "refunded": "declined"}
    for oid, status, lines in con.execute(sa.text("SELECT id, status, lines_json FROM store_orders")).fetchall():
        if status in to:
            rows = [dict(order_id=oid, n=n, status=to[status]) for n, x in enumerate(json.loads(lines)) if x["kind"] == "service"]
            if rows:
                op.bulk_insert(jobs, rows)
    # bundle prices, where Aaron hasn't set his own; and the two bundles he took out, with a note on their assets
    for slug, pence in PRICES.items():
        con.execute(sa.text("UPDATE store_products SET price_pence = :p WHERE slug = :s AND price_pence = 99"), {"p": pence, "s": slug})
    con.execute(sa.text("DELETE FROM store_products WHERE slug IN ('woodland-foliage', 'cottage-garden')"))
    for ref, what in REMAKE.items():
        con.execute(sa.text("UPDATE assets SET my_note = :n WHERE ref = :r"), {"n": what + " To be remade in Meshy. Taken out of the store on 28 December 2026.", "r": ref})
    con.execute(sa.text("UPDATE store_orders SET refunded_pence = total_pence WHERE status = 'refunded'"))
    con.execute(sa.text("UPDATE store_orders SET seen_at = updated_at WHERE status = 'done'"))
    con.execute(sa.text("UPDATE store_orders SET status = 'paid' WHERE status IN ('new', 'doing', 'done')"))


def downgrade():
    con = op.get_bind()
    con.execute(sa.text("UPDATE store_orders SET status = 'done' WHERE status = 'paid' AND id NOT IN (SELECT order_id FROM store_jobs WHERE status IN ('new', 'accepted', 'refunding'))"))
    con.execute(sa.text("UPDATE store_orders SET status = 'doing' WHERE status = 'paid' AND id IN (SELECT order_id FROM store_jobs WHERE status = 'accepted')"))
    con.execute(sa.text("UPDATE store_orders SET status = 'new' WHERE status = 'paid'"))
    with op.batch_alter_table("tasks") as t:
        t.drop_constraint("uq_tasks_store_job", type_="unique")
        t.drop_constraint("fk_tasks_store_job", type_="foreignkey")
        t.drop_column("store_job_id")
    with op.batch_alter_table("store_orders") as t:
        t.drop_column("refunded_pence")
        t.drop_column("seen_at")
        t.drop_column("vat_number")
    with op.batch_alter_table("assets") as t:
        t.drop_column("my_note")
    op.drop_table("store_jobs")
    op.drop_table("supporter_payments")
    op.drop_table("supporters")
