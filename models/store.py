# models/store.py — what the HapiTech store sells and who bought it. Descriptions live in utils/store_catalogue.json.
import json
import secrets

from . import db
from .core import TimestampMixin

ORDER_STATUSES = [("unpaid", "Not paid"), ("paid", "Paid"), ("check", "Check payment"), ("refunded", "Refunded")]
JOB_STATUSES = [("new", "New"), ("accepted", "Accepted"), ("done", "Done"), ("refunding", "Refund not confirmed"), ("declined", "Declined and refunded")]


class StoreProduct(TimestampMixin, db.Model):
    """The parts Aaron can change. Everything else about a product comes from the catalogue, by slug."""
    __tablename__ = "store_products"
    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(60), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    summary = db.Column(db.String(300), nullable=False)
    price_pence = db.Column(db.Integer)                       # None = worked out from its hours
    on_sale = db.Column(db.Boolean, nullable=False, default=True)


class StoreOrder(TimestampMixin, db.Model):
    """One checkout. Its lines are a copy of what was bought, so later price or name changes don't alter it."""
    __tablename__ = "store_orders"
    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(43), unique=True, nullable=False, default=lambda: secrets.token_urlsafe(32))
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), nullable=False)
    lines_json = db.Column(db.Text, nullable=False)           # [{slug, name, kind, group, qty, pence, answers: [[question, answer]]}]
    total_pence = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="unpaid", index=True)
    start_now = db.Column(db.Boolean, nullable=False, default=False)     # asked us to start inside the 14-day cancellation period
    test = db.Column(db.Boolean, nullable=False, default=False)          # paid with PayPal's sandbox: never counted as money
    paypal_order = db.Column(db.String(64), unique=True)
    capture_id = db.Column(db.String(64), unique=True)
    note = db.Column(db.String(300))
    vat_number = db.Column(db.String(40))                                # ours when it was ordered; blank = no VAT was charged
    seen_at = db.Column(db.DateTime)                                     # downloads only: Aaron pressed "Got it"
    refunded_pence = db.Column(db.Integer, nullable=False, default=0)    # everything given back so far
    downloads = db.Column(db.Integer, nullable=False, default=0)
    paid_at = db.Column(db.DateTime, index=True)
    refunded_at = db.Column(db.DateTime)

    ref = property(lambda s: f"S-{s.id}")
    lines = property(lambda s: json.loads(s.lines_json))
    status_label = property(lambda s: dict(ORDER_STATUSES).get(s.status, s.status))
    bundles = property(lambda s: [x for x in s.lines if x["kind"] == "bundle"])
    services = property(lambda s: [x for x in s.lines if x["kind"] == "service"])
    vat_pence = property(lambda s: round((s.total_pence - s.refunded_pence) / 6) if s.vat_number else 0)      # prices include it: a sixth of the total is 20%
    can_download = property(lambda s: bool(s.bundles) and s.status == "paid")
    jobs = db.relationship("StoreJob", back_populates="order", cascade="all, delete-orphan", order_by="StoreJob.n")

    @property
    def kind_label(self):
        b, s = self.bundles, self.services
        return "Job and download" if b and s else "Job" if s else "Download"


class StoreJob(TimestampMixin, db.Model):
    """One service in a paid order. Accepted, it becomes a task. Declined, its price goes back to the customer."""
    __tablename__ = "store_jobs"
    __table_args__ = (db.UniqueConstraint("order_id", "n"),)
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("store_orders.id", ondelete="CASCADE"), nullable=False, index=True)
    n = db.Column(db.Integer, nullable=False)                 # which of the order's lines it is
    status = db.Column(db.String(20), nullable=False, default="new", index=True)
    reason = db.Column(db.String(500))                        # what Aaron told the customer when declining
    refund_id = db.Column(db.String(64))
    order = db.relationship("StoreOrder", back_populates="jobs")
    task = db.relationship("Task", back_populates="store_job", uselist=False)

    line = property(lambda s: s.order.lines[s.n])
    name = property(lambda s: s.line["name"] + (f" × {s.line['qty']}" if s.line["qty"] > 1 else ""))
    pence = property(lambda s: s.line["pence"])
    start = property(lambda s: s.line.get("start"))           # {utc, tz, hours} when a time was booked
    status_label = property(lambda s: dict(JOB_STATUSES).get(s.status, s.status))


class Supporter(TimestampMixin, db.Model):
    """An optional £4.99 a month subscription. PayPal runs it; this is a copy."""
    __tablename__ = "supporters"
    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(43), unique=True, nullable=False, default=lambda: secrets.token_urlsafe(32))
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(20), nullable=False, default="pending", index=True)      # pending | active | suspended | cancelled
    paypal_id = db.Column(db.String(64), unique=True)
    test = db.Column(db.Boolean, nullable=False, default=False)
    thanked = db.Column(db.Boolean, nullable=False, default=False)
    started_at = db.Column(db.DateTime)
    ended_at = db.Column(db.DateTime)
    payments = db.relationship("SupporterPayment", cascade="all, delete-orphan", order_by="SupporterPayment.paid_at", backref="supporter")

    status_label = property(lambda s: {"pending": "Not finished", "active": "Active", "suspended": "Payment failed", "cancelled": "Cancelled"}.get(s.status, s.status))


class SupporterPayment(db.Model):
    __tablename__ = "supporter_payments"
    id = db.Column(db.Integer, primary_key=True)
    supporter_id = db.Column(db.Integer, db.ForeignKey("supporters.id", ondelete="CASCADE"), nullable=False, index=True)
    paypal_id = db.Column(db.String(64), unique=True, nullable=False)
    pence = db.Column(db.Integer, nullable=False)
    paid_at = db.Column(db.DateTime, nullable=False)
    refunded_at = db.Column(db.DateTime)
