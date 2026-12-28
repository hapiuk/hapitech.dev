# utils/kindred.py — the link to Kindred's own order service. Kindred takes the orders; its payments go through
# routes/kindred_pay.py. This copies its orders here and passes on accept / decline / cancel. See docs/PAYMENTS.md.
# Settings: KINDRED_DASHBOARD_KEY (the same value on both sides), KINDRED_URL (default https://hapitech.dev/kindred/).
import datetime as dt
import json
import os
import urllib.error
import urllib.request

from models import db
from models.core import SystemState
from models.projects import Project, ShopOrder

ACTIONS = ("accept", "refund", "cancel")
STALE = dt.timedelta(seconds=60)


class KindredError(Exception):
    pass


def ready():
    return len((os.getenv("KINDRED_DASHBOARD_KEY") or "").strip()) >= 32


def _call(path, body=None):
    if not ready():
        raise KindredError("Kindred isn't connected yet.")
    base = (os.getenv("KINDRED_URL") or "https://hapitech.dev/kindred/").rstrip("/") + "/"
    req = urllib.request.Request(base + "api/dashboard/" + path, method="POST" if body is not None else "GET",
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + os.environ["KINDRED_DASHBOARD_KEY"].strip(),
                                          "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30 if body is not None else 8) as res:
            return json.loads(res.read())
    except urllib.error.HTTPError as exc:
        try:
            msg = json.loads(exc.read()).get("error")
        except (ValueError, OSError, AttributeError):
            msg = None
        raise KindredError(msg or f"Kindred answered with an error ({exc.code}).")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        print(f"[KINDRED] {type(exc).__name__}")
        raise KindredError("Couldn't reach Kindred just now.")


def _state(key, value=None):
    row = db.session.get(SystemState, key)
    if value is not None:
        row = row or SystemState(key=key)
        row.value = value
        db.session.add(row)
    return row


def last_sync():
    """(when it last worked, latest error or None)"""
    ok, err = _state("kindred_synced"), _state("kindred_error")
    return (dt.datetime.fromisoformat(ok.value) if ok and ok.value else None), (err.value or None) if err else None


def _when(ts):
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).replace(tzinfo=None) if ts else None


def sync(force=False):
    """Refresh our copy of Kindred's orders. Quiet when it isn't connected; keeps the old copy if Kindred is down."""
    if not ready():
        return False
    when, _ = last_sync()
    now = dt.datetime.utcnow()
    if not force and when and now - when < STALE:
        return False
    try:
        orders = _call("orders")["orders"]
        project = Project.query.filter_by(slug="kindred").first()
        if not project:
            raise KindredError("The Kindred project is missing. Run: flask deploy")
        have = {o.external_id: o for o in ShopOrder.query.filter_by(project_id=project.id)}
        for o in orders:
            row = have.pop(o["id"], None) or ShopOrder(project_id=project.id, external_id=o["id"])
            row.title, row.kind, row.customer = (o["name"] or "Order")[:200], o["kind"], o["email"]
            row.status, row.voucher, row.paypal_ref = o["status"], o["voucher"], o["capture"]
            row.test = bool(o.get("test"))
            row.price_pence, row.paid_pence = o["price_pence"], o["paid_pence"]
            row.ordered_at, row.paid_at, row.refunded_at = _when(o["created"]), _when(o["paid_at"]), _when(o["refunded_at"])
            db.session.add(row)
        for gone in have.values():                       # removed in Kindred (an account deletion): drop our copy too
            db.session.delete(gone)
        _state("kindred_synced", now.isoformat())
        _state("kindred_error", "")
        db.session.commit()
        return True
    except (KindredError, KeyError, TypeError) as exc:
        db.session.rollback()
        _state("kindred_error", str(exc)[:300] if isinstance(exc, KindredError) else "Kindred sent something unexpected.")
        db.session.commit()
        return False


def act(order, action):
    if action not in ACTIONS:
        raise KindredError("Unknown action.")
    _call("orders/" + action, {"id": order.external_id})
    sync(force=True)
