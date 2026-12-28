# utils/supporters.py — the optional £4.99 a month supporter subscription, through the same PayPal connection as everything else.
# PayPal is the master: every message, return or daily check re-reads the subscription from PayPal and copies what it says.
import datetime as dt

from flask import url_for

from models import db
from models.core import SystemState
from models.store import Supporter, SupporterPayment
from utils import paypal
from utils.links import public_url

PENCE = 499
STATES = {"APPROVAL_PENDING": "pending", "APPROVED": "pending", "ACTIVE": "active", "SUSPENDED": "suspended", "CANCELLED": "cancelled", "EXPIRED": "cancelled"}


def _plan():
    """The PayPal plan everyone joins. Made once for each PayPal app, then remembered."""
    key = f"paypal_plan_{paypal.mode()}_{PENCE}_{paypal._env('PAYPAL_CLIENT_ID')[-12:]}"
    row = db.session.get(SystemState, key)
    if row and row.value:
        return row.value
    product = paypal.call("POST", "/v1/catalogs/products", {"name": "HapiTech supporter", "type": "SERVICE",
                          "description": "Optional support for HapiTech's server costs and updates"}, request_id="ht-product-" + key)["id"]
    plan = paypal.call("POST", "/v1/billing/plans", {"product_id": product, "name": "HapiTech supporter, monthly", "status": "ACTIVE",
        "billing_cycles": [{"frequency": {"interval_unit": "MONTH", "interval_count": 1}, "tenure_type": "REGULAR", "sequence": 1, "total_cycles": 0,
                            "pricing_scheme": {"fixed_price": {"value": f"{PENCE // 100}.{PENCE % 100:02d}", "currency_code": "GBP"}}}],
        "payment_preferences": {"auto_bill_outstanding": True, "payment_failure_threshold": 2}}, request_id="ht-plan-" + key)["id"]
    db.session.merge(SystemState(key=key, value=plan))
    db.session.commit()
    return plan


def start(name, email):
    """Returns (supporter, PayPal address to approve it at)."""
    plan = _plan()
    s = Supporter(name=name, email=email, test=paypal.mode() != "live")
    db.session.add(s)
    db.session.commit()
    res = paypal.call("POST", "/v1/billing/subscriptions", {"plan_id": plan, "custom_id": f"support:{s.id}", "application_context": {
        "brand_name": "HapiTech", "shipping_preference": "NO_SHIPPING", "user_action": "SUBSCRIBE_NOW",
        "return_url": public_url(url_for("store.supported", token=s.token)), "cancel_url": public_url(url_for("store.support"))}}, request_id=f"ht-support-{s.token[:24]}")
    link = next((x["href"] for x in res.get("links", []) if x.get("rel") == "approve"), None)
    if not res.get("id") or not link:
        raise paypal.PayPalError("PayPal couldn't start the subscription. Please try again.")
    s.paypal_id = res["id"]
    db.session.commit()
    return s, link


def sync(s):
    """Copy the subscription's state and payments from PayPal. Safe to repeat."""
    if not s.paypal_id or s.test == (paypal.mode() == "live"):
        return s.status
    info = paypal.call("GET", "/v1/billing/subscriptions/" + s.paypal_id)
    before, s.status = s.status, STATES.get(info.get("status"), s.status)
    now = dt.datetime.utcnow()
    if s.status == "active" and not s.started_at:
        s.started_at = now
    if s.status == "cancelled" and not s.ended_at:
        s.ended_at = now
    if s.started_at:
        since = max(s.started_at - dt.timedelta(days=2), now - dt.timedelta(days=90)).strftime("%Y-%m-%dT%H:%M:%SZ")
        path = f"/v1/billing/subscriptions/{s.paypal_id}/transactions?start_time={since}&end_time={(now + dt.timedelta(days=1)).strftime('%Y-%m-%dT%H:%M:%SZ')}"
        have = {p.paypal_id: p for p in s.payments}
        for t in paypal.call("GET", path).get("transactions", []):
            if t.get("status") not in ("COMPLETED", "REFUNDED", "PARTIALLY_REFUNDED"):
                continue
            gross = t["amount_with_breakdown"]["gross_amount"]
            if gross["currency_code"] != "GBP" or str(gross["value"]).startswith("-"):
                continue
            p = have.get(t["id"]) or SupporterPayment(paypal_id=t["id"], pence=paypal.to_pence(gross["value"]), paid_at=dt.datetime.fromisoformat(t["time"].replace("Z", "+00:00")).replace(tzinfo=None))
            if t["status"] == "REFUNDED" and not p.refunded_at:
                p.refunded_at = now
            if t["id"] not in have:
                s.payments.append(p)
    db.session.commit()
    won = before == "pending" and s.status == "active"
    if won and Supporter.query.filter_by(id=s.id, thanked=False).update({"thanked": True}, synchronize_session=False):
        db.session.commit()
        _emails(s)
    return s.status


def cancel(s):
    if s.test == (paypal.mode() == "live"):                 # the other PayPal mode: nothing there will ever be charged from here
        if not s.test:
            raise paypal.PayPalError("PayPal is in test mode, so this can't be cancelled here. Cancel it in PayPal.")
        s.status, s.ended_at = "cancelled", dt.datetime.utcnow()
        db.session.commit()
        return
    try:
        paypal.call("POST", f"/v1/billing/subscriptions/{s.paypal_id}/cancel", {"reason": "Cancelled on hapitech.dev"})
    except paypal.PayPalError:
        if sync(s) != "cancelled":                          # already cancelled in PayPal is fine; anything else isn't
            raise
    s.status, s.ended_at = "cancelled", s.ended_at or dt.datetime.utcnow()
    db.session.commit()


def webhook(event):
    kind, res = event.get("event_type") or "", event.get("resource") or {}
    pid = res.get("id") if kind.startswith("BILLING.SUBSCRIPTION.") else res.get("billing_agreement_id") if kind.startswith("PAYMENT.SALE.") else None
    s = Supporter.query.filter_by(paypal_id=str(pid)).first() if pid else None
    return sync(s) if s else "ignored"


def daily():
    """Once a day, in case a PayPal message went missing. Subscriptions nobody approved are forgotten after 30 days."""
    today, row = dt.date.today().isoformat(), db.session.get(SystemState, "supporters_checked")
    if row and row.value == today:
        return 0
    db.session.merge(SystemState(key="supporters_checked", value=today))
    Supporter.query.filter(Supporter.status == "pending", Supporter.created_at < dt.datetime.utcnow() - dt.timedelta(days=30)).delete(synchronize_session=False)
    db.session.commit()
    n = 0
    if paypal.ready():
        for s in Supporter.query.filter(Supporter.status.in_(["pending", "active", "suspended"]), Supporter.paypal_id.isnot(None)):
            try:
                sync(s)
                n += 1
            except paypal.PayPalError:
                db.session.rollback()
    return n


def _emails(s):
    from utils import email_html
    try:
        from routes.reviews_public import ADMIN_EMAIL
        email_html.send(ADMIN_EMAIL, f"{'Test: new' if s.test else 'New'} supporter: {s.name}", heading="New supporter", lines=["£4.99 a month."], box=[("Name", s.name), ("Email", s.email)],
                        button={"label": "Open supporters", "url": public_url(url_for("admin.store_orders", show="supporters"))})
        email_html.send(s.email, "Thank you for supporting HapiTech", heading="Thank you", lines=[f"Hi {s.name.split()[0]},", "Your £4.99 a month helps pay for our servers and gives us time to make more updates.",
                        "It's optional and nothing depends on it. You can cancel whenever you like from the button below."],
                        button={"label": "Manage your subscription", "url": public_url(url_for("store.account"))})
    except Exception as exc:
        print(f"[SUPPORTER {s.id}] {exc}")
