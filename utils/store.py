# utils/store.py — the HapiTech store: products, basket prices, PayPal checkout and orders. See docs/STORE.md.
import datetime as dt
import json
import os
import zoneinfo
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache

from flask import current_app, session, url_for
from flask_login import current_user

from models import db
from models.store import StoreJob, StoreOrder, StoreProduct
from utils import paypal
from utils.links import public_url

HOURLY = 1875                      # IT support, pence an hour. Weeks and months are this times their hours.


@lru_cache(maxsize=1)
def catalogue():
    with open(os.path.join(os.path.dirname(__file__), "store_catalogue.json"), encoding="utf-8") as f:
        return json.load(f)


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
        pence = p.price_pence if p.price_pence is not None else int((HOURLY * Decimal(str(x["hours"]))).quantize(Decimal(1), ROUND_HALF_UP))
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

def vat_number():
    """HapiTech's VAT number from Your business settings. Blank means not registered, and then VAT must not be shown or charged."""
    from utils.hapitech_account import get
    return (get().vat_number or "").strip() or None


def start(lines, name, email, answers, start_now, starts=()):
    """Save the order and start its PayPal checkout. Returns (order, the PayPal address to send the customer to)."""
    if not lines:
        raise paypal.PayPalError("Your basket is empty.")
    o = StoreOrder(vat_number=vat_number(), name=name, email=email, total_pence=sum(x["line_pence"] for x in lines), start_now=start_now, test=paypal.mode() != "live",
                   lines_json=json.dumps([{"slug": x["slug"], "name": x["name"], "kind": x["kind"], "group": x["group"], "qty": x["qty"], "pence": x["line_pence"],
                                           "answers": answers.get(x["slug"], []), **({"start": starts[x["slug"]]} if x["slug"] in starts else {})} for x in lines], ensure_ascii=False))
    db.session.add(o)
    db.session.commit()                                  # its number goes to PayPal
    what = lines[0]["name"] if len(lines) == 1 else f"{len(lines)} items"
    o.paypal_order, link = paypal.create_order(o.total_pence, f"store:{o.id}", f"HapiTech {o.ref}: {what}", public_url(url_for("store.paid", token=o.token)),
                                               public_url(url_for("store.index", basket=1)), request_id=f"ht-store-{o.token[:24]}")
    db.session.commit()
    return o, link


def finish(o):
    """Take the approved payment. Safe to call twice."""
    return o.status if o.status != "unpaid" else settle(o, paypal.capture(o.paypal_order))


def settle(o, cap):
    if cap["status"] != "COMPLETED":
        raise paypal.PayPalError("PayPal is still processing this payment. We'll email you when it clears.", "PENDING")
    wrong = cap["currency"] != "GBP" or cap["pence"] != o.total_pence
    note = f"PayPal took {cap['pence'] / 100:.2f} {cap['currency']}, not the £{o.total_pence / 100:.2f} asked for." if wrong else None
    # one winner if the customer's return and PayPal's webhook land together
    won = StoreOrder.query.filter_by(id=o.id, status="unpaid").update(
        {"status": "check" if wrong else "paid", "capture_id": cap["id"], "paid_at": dt.datetime.utcnow(), "note": note}, synchronize_session=False)
    if won:
        db.session.add_all(StoreJob(order_id=o.id, n=n, status="new") for n, x in enumerate(o.lines) if x["kind"] == "service")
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
        # PayPal says how much has gone back in all, so our own refunds (already counted) change nothing here
        back = paypal.to_pence(((res.get("seller_payable_breakdown") or {}).get("total_refunded_amount") or res["amount"])["value"])
        if back <= o.refunded_pence:
            return "ignored"
        o.refunded_pence, o.refunded_at, o.note = min(back, o.total_pence), dt.datetime.utcnow(), f"£{back / 100:.2f} refunded in PayPal."
        if back >= o.total_pence:
            _all_refunded(o)
        db.session.commit()
        return o.status
    return "ignored"


# ---------------------------------------------------------------- what's waiting for Aaron

def showing(show):
    """todo: needs an answer or a "Got it" · doing: accepted and not finished · done: nothing left. Checkouts nobody paid for are never listed."""
    J, O = StoreJob, StoreOrder
    todo = db.or_(O.status == "check", db.and_(O.status == "paid", db.or_(O.jobs.any(J.status.in_(["new", "refunding"])), db.and_(~O.jobs.any(), O.seen_at.is_(None)))))
    doing = db.and_(O.status == "paid", O.jobs.any(J.status == "accepted"), ~todo)
    return O.query.filter({"todo": todo, "doing": doing, "done": db.and_(O.status != "unpaid", ~todo, ~doing)}[show])


def accept(job, user_id=None):
    """Aaron takes the job: it goes to Tasks with everything the customer told us, and they get an email."""
    from models.tasks import Task, TaskNote
    if job.order.status != "paid" or not StoreJob.query.filter_by(id=job.id, status="new").update({"status": "accepted"}, synchronize_session=False):
        db.session.rollback()
        return job.task
    db.session.refresh(job)
    t = add_task(job, user_id)
    db.session.commit()
    _tell(job, f"We've accepted your order {job.order.ref}", "Your order is accepted", [f"We're taking on {job.name}." + (f" It starts {when(job.start)}." if job.start else " We'll email you to agree the next steps.")])
    return t


def add_task(job, user_id=None):
    from models.tasks import Task, TaskNote
    if job.task:
        return job.task
    o = job.order
    t = Task(title=f"{job.name} for {o.name}"[:200], store_job=job, url=url_for("admin.store_orders", show="doing") + f"#o{o.id}", created_by=user_id)
    if job.start:
        t.set_remind_on(uk(job.start).date())
    facts = [f"Order {o.ref}, £{job.pence / 100:,.2f} paid" + (" (test, no real money)" if o.test else ""), f"{o.name}, {o.email}"]
    facts += [f"Starts {uk(job.start):%A %-d %B %Y, %H:%M} UK time"] if job.start else []
    t.notes.append(TaskNote(author_kind="client", body="\n".join(facts) + "".join(f"\n\n{q}\n{a}" for q, a in job.line["answers"])))
    db.session.add(t)
    return t


UNSURE = ("UNREACHABLE", "INTERNAL_SERVER_ERROR", "ERROR")     # PayPal may or may not have done it: keep the claim and let Aaron try again


def _send_back(o, pence, key):
    """Refund through PayPal. A test payment has nothing to give back once PayPal is live."""
    live = paypal.mode() == "live"
    if o.test and live:
        return None
    if not o.test and not live:
        raise paypal.PayPalError("This was paid with real money, and PayPal is in test mode. Switch PayPal to live first.", "MODE")
    return paypal.refund(o.capture_id, pence, key)


def decline(job, reason=""):
    """Say no to a job, or stop one already accepted: its price goes back to the customer. Downloads in the same order are untouched."""
    o, was = job.order, job.status
    if o.status not in ("paid", "check") or was not in ("new", "accepted", "refunding"):
        raise paypal.PayPalError("This job can't be declined any more.")
    if was != "refunding":                    # claim it first, so two clicks or PayPal's own message can't count it twice
        if not StoreJob.query.filter_by(id=job.id, status=was).update({"status": "refunding", "reason": reason[:500] or None}, synchronize_session=False):
            db.session.rollback()
            raise paypal.PayPalError("This job has just changed. Look again.")
        StoreOrder.query.filter_by(id=o.id).update({"refunded_pence": StoreOrder.refunded_pence + job.pence}, synchronize_session=False)
        db.session.commit()
    try:
        ref = _send_back(o, job.pence, f"ht-store-job-{job.id}")
    except paypal.PayPalError as exc:
        if exc.issue in UNSURE:
            raise paypal.PayPalError("PayPal didn't answer, so the refund isn't confirmed. Press Try the refund again: it can't refund twice.")
        StoreJob.query.filter_by(id=job.id, status="refunding").update({"status": "new" if was == "refunding" else was}, synchronize_session=False)
        StoreOrder.query.filter_by(id=o.id).update({"refunded_pence": StoreOrder.refunded_pence - job.pence}, synchronize_session=False)
        db.session.commit()
        raise paypal.PayPalError(f"{exc} Nothing was refunded." + (f" PayPal's reason: {exc.issue}." if exc.issue and exc.issue != "MODE" else ""))
    db.session.refresh(job)
    db.session.refresh(o)
    job.status, job.refund_id, o.refunded_at = "declined", ref, dt.datetime.utcnow()
    _close_task(job)
    if o.refunded_pence >= o.total_pence:
        o.status = "refunded"
    db.session.commit()
    _tell(job, f"Your order {o.ref}: refunded", "We can't take this one on" if was != "accepted" else "Your booking is cancelled",
          [f"We're sorry, we can't do {job.name}, so we've refunded £{job.pence / 100:,.2f} to your PayPal or card. It can take a few days to show."], quote=job.reason)


def refund_all(o):
    """For a payment that didn't add up: give all of it back."""
    if o.status != "check":
        raise paypal.PayPalError("Only a payment that needs checking can be refunded in full here.")
    taken = paypal.call("GET", "/v2/payments/captures/" + o.capture_id)["amount"] if o.test == (paypal.mode() != "live") else {"value": "0", "currency_code": "GBP"}
    if taken["currency_code"] != "GBP":
        raise paypal.PayPalError("This wasn't paid in pounds, so refund it in PayPal.")
    _send_back(o, paypal.to_pence(taken["value"]), f"ht-store-all-{o.id}")
    o.refunded_pence, o.refunded_at = o.total_pence, dt.datetime.utcnow()
    _all_refunded(o)
    db.session.commit()


def _all_refunded(o):
    o.status = "refunded"
    for j in o.jobs:
        if j.status != "declined":
            j.status = "declined"
            _close_task(j)


def _close_task(job):
    from models.tasks import TaskNote
    if job.task and job.task.status != "done":
        job.task.notes.append(TaskNote(author_kind="aaron", body="Declined and refunded in the store."))
        job.task.set_status("done")


# ---------------------------------------------------------------- booked times (stored as UTC, with the customer's time zone)

UK = "Europe/London"
NOTICE = dt.timedelta(hours=24)


def parse_when(day, time, tz):
    """The customer's day, time and time zone -> {utc, tz}. Raises ValueError with words they can read."""
    if tz not in zoneinfo.available_timezones():
        raise ValueError("Please choose your time zone.")
    try:
        at = dt.datetime.combine(dt.date.fromisoformat(day or ""), dt.time.fromisoformat(time or ""), zoneinfo.ZoneInfo(tz)).astimezone(dt.timezone.utc)
    except (ValueError, OverflowError):
        raise ValueError("Please choose a day and a time.")
    now = dt.datetime.now(dt.timezone.utc)
    if at < now + NOTICE:
        raise ValueError("Please choose a time at least 24 hours from now.")
    if at > now + dt.timedelta(days=366):
        raise ValueError("Please choose a date within the next year.")
    return {"utc": at.strftime("%Y-%m-%dT%H:%M"), "tz": tz}


def _at(start, tz):
    return dt.datetime.fromisoformat(start["utc"]).replace(tzinfo=dt.timezone.utc).astimezone(zoneinfo.ZoneInfo(tz))


def uk(start):
    return _at(start, UK)


def when(start):
    """In the customer's own time: Monday 11 January 2027, 21:30 (New York time)"""
    place = "UK" if start["tz"] == UK else start["tz"].rsplit("/", 1)[-1].replace("_", " ")
    return f"{_at(start, start['tz']):%A %-d %B %Y, %H:%M} ({place} time)"


def clashes(jobs):
    """{job id: other order's ref} for booked jobs that overlap another one still open."""
    def span(j):
        a = dt.datetime.fromisoformat(j.start["utc"])
        return a, a + dt.timedelta(hours=j.start["hours"])
    timed = [(j, *span(j)) for j in StoreJob.query.filter(StoreJob.status.in_(["new", "accepted"])) if j.start and j.start.get("hours")]
    ids = {j.id for j in jobs}
    return {j.id: k.order.ref for j, a, b in timed if j.id in ids for k, c, d in timed if k.id != j.id and a < d and c < b}


# ---------------------------------------------------------------- emails

def _tell(job, subject, heading, lines, quote=None):
    from utils import email_html
    o = job.order
    try:
        email_html.send(o.email, subject, heading=heading, lines=[f"Hi {o.name.split()[0]},", *lines, *([f"Our note: {quote}"] if quote else []), "Any questions? Just reply to this email."],
                        button={"label": "View your order", "url": public_url(url_for("store.order", token=o.token))})
    except Exception as exc:
        print(f"[STORE {o.ref}] {exc}")


def _emails(o):
    """Tell Aaron, and send the customer their confirmation. The money is in, so a failed email changes nothing."""
    from utils import email_html
    money = f"£{o.total_pence / 100:,.2f}"
    items = ", ".join(x["name"] + (f" × {x['qty']}" if x["qty"] > 1 else "") for x in o.lines)
    try:
        from routes.reviews_public import ADMIN_EMAIL
        email_html.send(ADMIN_EMAIL, f"{'Test order' if o.test else 'Order'} {o.ref}: {items}"[:150], heading="Check this payment" if o.status == "check" else "New store order",
                        lines=[o.note] if o.note else ["Accept or decline the job in your dashboard." if o.services else "They already have the download, so there's nothing to make or send."],
                        box=[("Order", o.ref), ("Type", o.kind_label), ("Bought", items), ("Paid", money), ("Customer", f"{o.name}, {o.email}")],
                        button={"label": "Open the order", "url": public_url(url_for("admin.store_orders") + f"#o{o.id}")})
    except Exception as exc:
        print(f"[STORE notify {o.ref}] {exc}")
    try:
        lines = [f"Hi {o.name.split()[0]},", "Thank you for your order."]
        if o.bundles:
            lines.append("Your download is ready. Keep this email: the button always brings you back to it. To keep it private, we'll email you a 6-digit code to open it. Downloads can't be refunded, but if something is wrong with a file we'll fix it.")
        if o.services:
            lines.append("We'll email you within 2 working days to say we've accepted your job. If we can't take it on, you'll get your money back."
                         + " You can also cancel within 14 days by replying to this email." + (" You asked us to start within those 14 days, so if you cancel after we've started, we'll keep a fair amount for the work done." if o.start_now else ""))
        email_html.send(o.email, f"Order confirmation and receipt: {o.ref}", heading="Order confirmed", lines=lines,
                        box=[("Order", o.ref), ("Date", o.paid_at.strftime("%-d %B %Y")),
                             *[(x["name"] + (f" × {x['qty']}" if x["qty"] > 1 else ""), f"£{x['pence'] / 100:,.2f}") for x in o.lines],
                             *[("Starts", when(x["start"])) for x in o.lines if x.get("start")],
                             ("Total paid", money + (" (test, no real money)" if o.test else "")), *([("Of which 20% VAT", f"£{o.vat_pence / 100:,.2f}"), ("Our VAT number", o.vat_number)] if o.vat_number else []), ("Paid with", f"PayPal, {o.capture_id}"), ("Bought by", f"{o.name}, {o.email}")],
                        button={"label": "Get your download" if o.bundles else "View your order", "url": public_url(url_for("store.order", token=o.token))},
                        after=["This is your receipt. Sold by HapiTech. Our address and full terms are at " + public_url(url_for("public.terms"))])
    except Exception as exc:
        print(f"[STORE receipt {o.ref}] {exc}")


def tidy(now):
    """Checkouts nobody paid for hold someone's details: gone after 30 days."""
    n = StoreOrder.query.filter(StoreOrder.status == "unpaid", StoreOrder.created_at < now - dt.timedelta(days=30)).delete(synchronize_session=False)
    db.session.commit()
    return n
