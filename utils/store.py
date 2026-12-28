# utils/store.py — the HapiTech store: products, basket prices, PayPal checkout and orders. See docs/STORE.md.
import datetime as dt
import json
import os
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache

from flask import current_app, session, url_for
from flask_login import current_user

from models import db
from models.store import StoreOrder, StoreProduct
from utils import paypal
from utils.links import public_url

# UK minimum wage for 21 and over, in pence an hour, from each date (gov.uk). Support is charged at this plus 35%.
WAGE = [(dt.date(2026, 4, 1), 1271), (dt.date(2027, 4, 1), 1321)]
SUPPORT_EXTRA = Decimal("1.35")


@lru_cache(maxsize=1)
def catalogue():
    with open(os.path.join(os.path.dirname(__file__), "store_catalogue.json"), encoding="utf-8") as f:
        return json.load(f)


def hourly(day=None):
    day = day or dt.date.today()
    wage = [w for d, w in WAGE if d <= day] or [WAGE[0][1]]
    return int((wage[-1] * SUPPORT_EXTRA).quantize(Decimal(1), ROUND_HALF_UP))


def ensure_products():
    """Add catalogue products that aren't in the database yet. Never changes one Aaron has edited. Returns how many were added."""
    have = {s for (s,) in db.session.query(StoreProduct.slug)}
    new = [x for x in catalogue()["products"] if x["slug"] not in have]
    db.session.add_all(StoreProduct(slug=x["slug"], name=x["name"], summary=x["summary"], price_pence=x.get("price")) for x in new)
    return len(new)


def zip_path(slug):
    return os.path.join(current_app.instance_path, "store", slug + ".zip")


def products(everything=False):
    """[{…catalogue entry, name, summary, pence, on_sale}] in catalogue order. A bundle shows only once its files are on the server."""
    rows, out = {p.slug: p for p in StoreProduct.query.all()}, []
    for x in catalogue()["products"]:
        p = rows.get(x["slug"])
        if not p:
            continue
        ready = x["kind"] != "bundle" or os.path.exists(zip_path(x["slug"]))
        pence = p.price_pence if p.price_pence is not None else int((hourly() * Decimal(str(x["hours"]))).quantize(Decimal(1), ROUND_HALF_UP))
        if everything or (p.on_sale and ready):
            out.append({**x, "name": p.name, "summary": p.summary, "pence": pence, "on_sale": p.on_sale, "ready": ready, "auto_price": p.price_pence is None})
    return out


def _admin():
    return bool(current_user and current_user.is_authenticated and current_user.is_admin)


def visible():
    """Visitors see the store only when they can really buy: PayPal connected with live keys. Aaron always sees it."""
    return _admin() or (paypal.ready() and paypal.mode() == "live")


# ---------------------------------------------------------------- basket (kept in the visitor's session)

def basket():
    known, out = {p["slug"]: p for p in products()}, []
    for slug, qty in (session.get("basket") or {}).items():
        p = known.get(slug)
        if p:
            q = max(1, min(int(qty), p.get("max_qty", 1)))
            out.append({**p, "qty": q, "line_pence": p["pence"] * q})
    return out


def put(slug, qty=1):
    b = dict(session.get("basket") or {})
    if qty < 1:
        b.pop(slug, None)
    elif len(b) < 30 or slug in b:
        b[slug] = min(qty, 99)
    session["basket"] = b


# ---------------------------------------------------------------- paying

def start(lines, name, email, answers, start_now):
    """Save the order and start its PayPal checkout. Returns the PayPal address to send the customer to."""
    if not lines:
        raise paypal.PayPalError("Your basket is empty.")
    o = StoreOrder(name=name, email=email, total_pence=sum(x["line_pence"] for x in lines), start_now=start_now, test=paypal.mode() != "live",
                   lines_json=json.dumps([{"slug": x["slug"], "name": x["name"], "kind": x["kind"], "group": x["group"], "qty": x["qty"], "pence": x["line_pence"],
                                           "answers": answers.get(x["slug"], [])} for x in lines], ensure_ascii=False))
    db.session.add(o)
    db.session.commit()                                  # its number goes to PayPal
    what = lines[0]["name"] if len(lines) == 1 else f"{len(lines)} items"
    o.paypal_order, link = paypal.create_order(o.total_pence, f"store:{o.id}", f"HapiTech {o.ref}: {what}", public_url(url_for("store.paid", token=o.token)),
                                               public_url(url_for("store.view_basket")), request_id=f"ht-store-{o.token[:24]}")
    db.session.commit()
    return link


def finish(o):
    """Take the approved payment. Safe to call twice."""
    return o.status if o.status != "unpaid" else settle(o, paypal.capture(o.paypal_order))


def settle(o, cap):
    if cap["status"] != "COMPLETED":
        raise paypal.PayPalError("PayPal is still processing this payment. We'll email you when it clears.", "PENDING")
    wrong = cap["currency"] != "GBP" or cap["pence"] != o.total_pence
    status = "check" if wrong else "new" if o.services else "done"          # bundles deliver themselves
    note = f"PayPal took {cap['pence'] / 100:.2f} {cap['currency']}, not the £{o.total_pence / 100:.2f} asked for." if wrong else None
    # one winner if the customer's return and PayPal's webhook land together
    won = StoreOrder.query.filter_by(id=o.id, status="unpaid").update(
        {"status": status, "capture_id": cap["id"], "paid_at": dt.datetime.utcnow(), "note": note}, synchronize_session=False)
    db.session.commit()
    db.session.refresh(o)
    if won:
        _emails(o)
    return o.status


def webhook(event):
    """A verified PayPal event that wasn't about an invoice."""
    kind, res = event.get("event_type"), event.get("resource") or {}
    if kind == "CHECKOUT.ORDER.APPROVED":
        o = StoreOrder.query.filter_by(paypal_order=str(res.get("id") or "")).first()
        return finish(o) if o else "ignored"
    if kind == "PAYMENT.CAPTURE.COMPLETED":
        oid = ((res.get("supplementary_data") or {}).get("related_ids") or {}).get("order_id")
        o = StoreOrder.query.filter_by(paypal_order=str(oid or "")).first()
        return settle(o, {"id": res["id"], "status": res.get("status"), "currency": res["amount"]["currency_code"],
                          "pence": paypal.to_pence(res["amount"]["value"])}) if o and o.status == "unpaid" else "ignored"
    if kind == "PAYMENT.CAPTURE.REFUNDED":
        up = next((x["href"] for x in res.get("links", []) if x.get("rel") == "up"), "")
        o = StoreOrder.query.filter_by(capture_id=up.rsplit("/", 1)[-1]).first() if up else None
        if not o or o.status == "refunded":
            return "ignored"
        back = paypal.to_pence(res["amount"]["value"])
        o.note = f"£{back / 100:.2f} refunded in PayPal."
        if back >= o.total_pence:
            o.status, o.refunded_at = "refunded", dt.datetime.utcnow()
        else:
            o.status = "check"
        db.session.commit()
        return o.status
    return "ignored"


def _emails(o):
    """Tell Aaron, and send the customer their confirmation. The money is in, so a failed email changes nothing."""
    from utils import email_html
    money = f"£{o.total_pence / 100:,.2f}"
    items = ", ".join(x["name"] + (f" × {x['qty']}" if x["qty"] > 1 else "") for x in o.lines)
    try:
        from routes.reviews_public import ADMIN_EMAIL
        email_html.send(ADMIN_EMAIL, f"{'Test order' if o.test else 'Order'} {o.ref}: {items}"[:150], heading="Check this payment" if o.status == "check" else "New store order",
                        lines=[o.note] if o.note else ["There's work to do for this one." if o.services else "Nothing to do: the download is already with them."],
                        box=[("Order", o.ref), ("Type", o.kind_label), ("Bought", items), ("Paid", money), ("Customer", f"{o.name}, {o.email}")],
                        button={"label": "Open the order", "url": public_url(url_for("admin.store_orders", show="all") + f"#o{o.id}")})
    except Exception as exc:
        print(f"[STORE notify {o.ref}] {exc}")
    try:
        lines = [f"Hi {o.name.split()[0]},", "Thank you for your order."]
        if o.bundles:
            lines.append("Your models are ready to download from the button below. Keep this email: the link keeps working. You agreed to get them straight away, which means a download can't be cancelled once you have it. If something is wrong with a file, we'll fix it or refund you.")
        if o.services:
            lines.append("We'll email you within 2 working days to arrange the work. You can cancel within 14 days for a refund by replying to this email."
                         + (" You asked us to start straight away, so if you cancel after we've started, we'll keep a fair amount for the work already done." if o.start_now else " We'll start after those 14 days, or on your chosen date if that's later."))
        email_html.send(o.email, f"Your HapiTech order {o.ref}", heading="Order confirmed", lines=lines,
                        box=[("Order", o.ref), *[(x["name"] + (f" × {x['qty']}" if x["qty"] > 1 else ""), f"£{x['pence'] / 100:,.2f}") for x in o.lines], ("Total paid", money)],
                        button={"label": "Download your models" if o.bundles else "View your order", "url": public_url(url_for("store.order", token=o.token))},
                        after=["Sold by HapiTech. The full terms are at " + public_url(url_for("public.terms"))])
    except Exception as exc:
        print(f"[STORE receipt {o.ref}] {exc}")


def tidy(now):
    """Checkouts nobody paid for hold someone's details: gone after 30 days."""
    n = StoreOrder.query.filter(StoreOrder.status == "unpaid", StoreOrder.created_at < now - dt.timedelta(days=30)).delete(synchronize_session=False)
    db.session.commit()
    return n
