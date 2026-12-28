# utils/ledger.py — every pound in or out, from all four places money is recorded, each counted once:
#   1. HapiTech invoices marked paid       (by hand, or by PayPal)
#   2. payments recorded on a client       (Payment; "invoice" ones are copies of 1, so they're skipped)
#   3. orders from a project's own shop    (Kindred)
#   4. orders from the HapiTech store      (test payments are left out)
import datetime as dt

from models.core import Payment
from models.projects import PaypalPayment, ShopOrder
from models.store import StoreOrder, Supporter, SupporterPayment
from models.work import Invoice
from utils.hapitech_account import get as hapitech


def entries(since=None):
    """[{day, pence, what, who, source, method, ref, url}] newest first. Refunds are their own negative line."""
    from flask import url_for
    out = []

    def add(day, pence, **kw):
        if day and pence and (since is None or day >= since):
            out.append({"day": day, "pence": pence, **kw})

    ht = hapitech(create=False)
    numbers = set()
    if ht:
        paypal = {p.invoice_id: p for p in PaypalPayment.query.filter(PaypalPayment.capture_id.isnot(None))
                  .order_by(PaypalPayment.status.in_(('paid', 'refunded')), PaypalPayment.id)}       # the one that paid it wins
        for i in Invoice.query.filter_by(account_id=ht.id, status="paid"):
            numbers.add(i.number)
            pp = paypal.get(i.id)
            who = i.lead.for_account.name if i.lead.for_account else i.lead.name
            url = url_for("customer.invoice", token=i.token)
            base = dict(what=f"Invoice {i.number} · {i.lead.label}", who=who, source="HapiTech", ref=pp.capture_id if pp else i.reference, url=url)
            add((i.paid_at or i.updated_at).date(), round(i.totals[2] * 100), method="PayPal" if pp else "Marked paid", **base)
            if pp and pp.status == "refunded":
                add(pp.updated_at.date(), -pp.amount_pence, method="PayPal", **{**base, "what": f"Refund · invoice {i.number}"})
    for p in Payment.query.all():
        if p.method == "invoice" and p.ref in numbers:
            continue
        what = p.job.title if p.job else p.subscription.title if p.subscription else "Payment"
        add(p.paid_at, round(float(p.amount_gbp or 0) * 100), what=what, who=p.account.name, source="HapiTech",
            method=(p.method or "other").capitalize(), ref=p.ref or "", url=url_for("admin.client", slug=p.account.slug, tab="money"))
    for o in ShopOrder.query.filter(ShopOrder.paid_pence > 0, ShopOrder.test.is_(False)):
        base = dict(who=o.customer, source=o.project.name, method="PayPal" if o.paypal_ref else "Marked paid", ref=o.paypal_ref or o.external_id,
                    url=url_for("admin.orders") + f"#o{o.id}")
        add(o.paid_at.date() if o.paid_at else None, o.paid_pence, what=f"{o.kind or 'Order'} · {o.title}", **base)
        if o.refunded_at:
            add(o.refunded_at.date(), -o.paid_pence, what=f"Refund · {o.title}", **base)
    for o in StoreOrder.query.filter(StoreOrder.capture_id.isnot(None), StoreOrder.test.is_(False)):
        base = dict(who=o.name, source="Store", method="PayPal", ref=o.capture_id, url=url_for("admin.store_orders", show="done") + f"#o{o.id}")
        add(o.paid_at.date(), o.total_pence, what=f"{o.ref} · {', '.join(x['name'] for x in o.lines)}", **base)
        if o.refunded_at:
            add(o.refunded_at.date(), -o.refunded_pence, what=f"Refund · {o.ref}", **base)
    for p in SupporterPayment.query.join(Supporter).filter(Supporter.test.is_(False)):
        base = dict(who=p.supporter.name, source="Supporters", method="PayPal", ref=p.paypal_id, url=url_for("admin.store_orders", show="supporters"))
        add(p.paid_at.date(), p.pence, what="Monthly support", **base)
        if p.refunded_at:
            add(p.refunded_at.date(), -p.pence, what="Refund · monthly support", **base)
    out.sort(key=lambda e: e["day"], reverse=True)
    return out


def total(rows, source=None):
    return sum(r["pence"] for r in rows if source in (None, r["source"]))


def months(rows, n=6, today=None):
    """[(first of month, {source: pence})] for the last n months, oldest first."""
    today = today or dt.date.today()
    keys, y, m = [], today.year, today.month
    for _ in range(n):
        keys.append(dt.date(y, m, 1))
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    got = {k: {} for k in reversed(keys)}
    for r in rows:
        k = r["day"].replace(day=1)
        if k in got:
            got[k][r["source"]] = got[k].get(r["source"], 0) + r["pence"]
    return list(got.items())
