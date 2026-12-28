# models/store.py — what the HapiTech store sells and who bought it. Descriptions live in utils/store_catalogue.json.
import json
import secrets

from . import db
from .core import TimestampMixin

ORDER_STATUSES = [("unpaid", "Not paid"), ("new", "New"), ("doing", "In progress"), ("done", "Done"), ("check", "Check payment"), ("refunded", "Refunded")]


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
    downloads = db.Column(db.Integer, nullable=False, default=0)
    paid_at = db.Column(db.DateTime, index=True)
    refunded_at = db.Column(db.DateTime)

    ref = property(lambda s: f"S-{s.id}")
    lines = property(lambda s: json.loads(s.lines_json))
    status_label = property(lambda s: dict(ORDER_STATUSES).get(s.status, s.status))
    bundles = property(lambda s: [x for x in s.lines if x["kind"] == "bundle"])
    services = property(lambda s: [x for x in s.lines if x["kind"] == "service"])
    can_download = property(lambda s: bool(s.bundles) and s.status in ("new", "doing", "done"))

    @property
    def kind_label(self):
        b, s = self.bundles, self.services
        return "Service and models" if b and s else "Service" if s else "3D models"
