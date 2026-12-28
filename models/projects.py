# models/projects.py — HapiTech's own projects (Kindred, VerminFront, …), the Asset Register, saved rig edits,
# orders taken by a project's own shop, and PayPal payments on HapiTech's invoices.
# All of this is admin-only: nothing here is shown on a client's dashboard or website.
import json
import re

from . import db
from .core import TimestampMixin

ASSET_STATUSES = [("needed", "Needed"), ("prompt", "Prompt ready"), ("reference", "Reference art"),
                  ("generated", "Generated"), ("complete", "Complete")]
PROJECT_STATUSES = [("live", "Live"), ("testing", "Testing"), ("building", "Building"), ("paused", "Paused")]

# Which projects use an asset. The project it was made for (Asset.home_id) is always one of them.
asset_projects = db.Table(
    "asset_projects",
    db.Column("asset_id", db.Integer, db.ForeignKey("assets.id", ondelete="CASCADE"), primary_key=True),
    db.Column("project_id", db.Integer, db.ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True))


def _json(text, default):
    try:
        v = json.loads(text or "null")
    except ValueError:
        v = None
    return v if isinstance(v, type(default)) else default


class Project(TimestampMixin, db.Model):
    __tablename__ = "projects"
    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(40), unique=True, nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    summary = db.Column(db.String(300))
    status = db.Column(db.String(20), nullable=False, default="building")
    url = db.Column(db.String(300))
    colour = db.Column(db.String(9), nullable=False, default="#6b97ff")
    next_step = db.Column(db.Text)                       # Aaron's own "what's next" note
    sort = db.Column(db.Integer, nullable=False, default=0)
    on_site = db.Column(db.Boolean, nullable=False, default=False)      # shown in "Our work" on hapitech.dev
    tag = db.Column(db.String(80))                                      # what kind of thing it is, e.g. "Android app"
    picture = db.Column(db.String(200))                                 # static/… path, or an uploaded photo's path
    assets_synced_at = db.Column(db.DateTime)
    assets = db.relationship("Asset", secondary=asset_projects, back_populates="projects", lazy="dynamic")

    @property
    def status_label(self):
        return dict(PROJECT_STATUSES).get(self.status, self.status)

    @property
    def picture_url(self):
        from flask import url_for
        if not self.picture:
            return None
        return url_for("static", filename=self.picture[7:]) if self.picture.startswith("static/") else url_for("reviews_public.media_file", path=self.picture)

    @property
    def public_url(self):
        """Only link visitors to something they can open."""
        return self.url if self.url and self.status in ("live", "testing") else None


class Asset(TimestampMixin, db.Model):
    """One entry of a project's register.json (see tools/assets/push.mjs). `ref` is "<project>:<id in the register>"."""
    __tablename__ = "assets"
    id = db.Column(db.Integer, primary_key=True)
    ref = db.Column(db.String(220), unique=True, nullable=False, index=True)
    home_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=False, index=True)
    name = db.Column(db.String(160), nullable=False)
    category = db.Column(db.String(60), nullable=False, default="other", index=True)
    group = db.Column("grp", db.String(160))
    status = db.Column(db.String(20), nullable=False, default="needed", index=True)
    priority = db.Column(db.String(4))
    summary = db.Column(db.Text)
    tags_json = db.Column(db.Text)
    notes_json = db.Column(db.Text)
    my_note = db.Column(db.Text)                        # written in the dashboard; a register push never touches it
    prompts_json = db.Column(db.Text)                    # [{label, text}]
    files_json = db.Column(db.Text)                      # [{label, path, kind, mime, size, store}]; store = file on this server
    thumb = db.Column(db.Integer)                        # index into files
    search = db.Column(db.Text)                          # lower-case text the search box looks through
    sort = db.Column(db.Integer, nullable=False, default=0)
    retired_at = db.Column(db.DateTime)                  # no longer in the project's register
    home = db.relationship("Project", foreign_keys=[home_id])
    projects = db.relationship("Project", secondary=asset_projects, back_populates="assets", order_by="Project.sort")
    rigs = db.relationship("RigEdit", back_populates="asset", cascade="all, delete-orphan", order_by="RigEdit.updated_at.desc()")

    files = property(lambda s: _json(s.files_json, []))
    tags = property(lambda s: _json(s.tags_json, []))
    notes = property(lambda s: _json(s.notes_json, []))
    prompts = property(lambda s: _json(s.prompts_json, []))

    @property
    def status_label(self):
        return dict(ASSET_STATUSES).get(self.status, self.status)

    @property
    def thumb_index(self):
        f = self.files
        return self.thumb if self.thumb is not None and self.thumb < len(f) and f[self.thumb].get("store") \
            and f[self.thumb].get("kind") == "image" else None

    @property
    def latest(self):
        """The index of the file labelled "use this one". Its other models are older versions of the same thing."""
        return next((i for i, f in self.models if "use this one" in (f.get("label") or "").lower()), None)

    @property
    def versions(self):
        """[(index, name)] for the version list, latest first. Empty when the models are different things, or there's only one."""
        top, all_ = self.latest, self.models
        if top is None or len(all_) < 2:
            return []
        name = lambda f: re.sub(r"\s*\(use this one\)", "", f.get("label") or f["path"].rsplit("/", 1)[-1], flags=re.I)  # noqa: E731
        return sorted(((i, ("Latest: " if i == top else "") + name(f)) for i, f in all_), key=lambda v: v[0] != top)

    @property
    def pictures(self):
        """[(index, file)] of its pictures, turnaround sheets first."""
        found = [(i, f) for i, f in enumerate(self.files) if f.get("store") and f.get("kind") == "image"]
        return sorted(found, key=lambda p: "turnaround" not in (p[1].get("label") or "").lower())

    def cat_settings(self, n):
        """The index of the pet.json beside model n, for a finished Kindred cat (tools/rig/cat.mjs draws it as the app does)."""
        path = self.files[n]["path"].rsplit("/", 1)[0] + "/pet.json"
        return next((i for i, f in enumerate(self.files) if f["path"] == path and f.get("store")), None)

    @property
    def models(self):
        """[(index, file)] of 3D models that can be opened in the browser."""
        return [(i, f) for i, f in enumerate(self.files) if f.get("store") and f["path"].lower().endswith(".glb")]


class RigEdit(TimestampMixin, db.Model):
    """A saved list of rig changes for one model. The model file itself is never altered: the changes are replayed on it
    (in the browser, or by tools/rig/apply.mjs) to make a new GLB."""
    __tablename__ = "rig_edits"
    id = db.Column(db.Integer, primary_key=True)
    asset_id = db.Column(db.Integer, db.ForeignKey("assets.id", ondelete="CASCADE"), nullable=False, index=True)
    file_path = db.Column(db.String(400), nullable=False)     # the model it was made for, as listed in the register
    name = db.Column(db.String(120), nullable=False)
    ops_json = db.Column(db.Text, nullable=False, default="[]")
    asset = db.relationship("Asset", back_populates="rigs")

    ops = property(lambda s: _json(s.ops_json, []))


class ShopOrder(TimestampMixin, db.Model):
    """A copy of an order held by a project's own shop (Kindred). The shop is the master; this is refreshed from it."""
    __tablename__ = "shop_orders"
    __table_args__ = (db.UniqueConstraint("project_id", "external_id"),)
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=False, index=True)
    external_id = db.Column(db.String(64), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    kind = db.Column(db.String(60))
    customer = db.Column(db.String(255))
    status = db.Column(db.String(30), nullable=False, index=True)
    price_pence = db.Column(db.Integer)                  # None = not agreed yet
    paid_pence = db.Column(db.Integer)
    voucher = db.Column(db.String(40))
    paypal_ref = db.Column(db.String(64))                # PayPal capture ID, to match against PayPal's own statement
    ordered_at = db.Column(db.DateTime, index=True)
    paid_at = db.Column(db.DateTime, index=True)
    refunded_at = db.Column(db.DateTime)
    test = db.Column(db.Boolean, nullable=False, default=False, server_default=db.false())     # paid in PayPal's test mode: never counted
    project = db.relationship("Project")

    needs_review = property(lambda s: s.status == "Review")


class SentEmail(TimestampMixin, db.Model):
    """A message Aaron wrote on Contact customers, one row per person it went to."""
    __tablename__ = "sent_emails"
    id = db.Column(db.Integer, primary_key=True)
    batch = db.Column(db.String(16), nullable=False, index=True)          # the same message to several people
    account_id = db.Column(db.Integer, db.ForeignKey("accounts.id", ondelete="SET NULL"), index=True)
    to_name = db.Column(db.String(160))
    to_email = db.Column(db.String(255), nullable=False)
    subject = db.Column(db.String(150), nullable=False)
    body = db.Column(db.Text, nullable=False)
    error = db.Column(db.String(200))                                      # None = the mail server took it


class PaypalPayment(TimestampMixin, db.Model):
    """One PayPal checkout started from a HapiTech invoice."""
    __tablename__ = "paypal_payments"
    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True)
    order_id = db.Column(db.String(64), unique=True, nullable=False)
    capture_id = db.Column(db.String(64), unique=True)
    amount_pence = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(20), nullable=False, default="created")   # created | paid | check (Aaron to look) | sorted | refunded
    note = db.Column(db.String(300))
    paid_at = db.Column(db.DateTime)
    invoice = db.relationship("Invoice", backref=db.backref("paypal_payments", cascade="all, delete-orphan"))
