# routes/admin/money.py — Money (everything in and out, from all sources) and Orders (Kindred's shop). See docs/PAYMENTS.md.
import csv
import datetime as dt
import io

from flask import Response, abort, flash, redirect, render_template, request, url_for

from models import db
from models.projects import PaypalPayment, ShopOrder
from models.work import Invoice
from utils import kindred, ledger, paypal
from utils.hapitech_account import get as hapitech

from . import admin_bp

ORDER_SHOWS = [("open", "Open"), ("review", "To review"), ("unpaid", "Awaiting payment"), ("accepted", "In progress"),
               ("closed", "Finished"), ("all", "All")]
ORDER_STATES = {"review": ["Review"], "unpaid": ["Awaiting payment"], "accepted": ["Accepted"],
                "closed": ["Delivered", "Refunded", "Cancelled"], "open": ["Review", "Awaiting payment", "Accepted"]}


def money_chart(rows, n=6):
    """Bars for templates/admin/_chart.html. Months where refunds beat income are drawn as zero and listed in the table."""
    months = ledger.months(rows, n)
    sources = [s for s in ("HapiTech", "Store", "Supporters", "Kindred", "VerminFront") if any(m.get(s) for _, m in months)]
    sources += sorted({s for _, m in months for s in m} - set(sources))
    top = max([sum(max(v, 0) for v in m.values()) for _, m in months] + [0])
    step = next((s for s in (1000, 2500, 5000, 10000, 15000, 20000, 25000, 50000, 100000, 250000, 500000, 1000000) if s * 4 >= top), top or 1)
    return {"sources": sources, "months": months, "max": step * 4, "ticks": [step * i for i in range(4, -1, -1)], "empty": not top}


def money_context():
    today = dt.date.today()
    rows = ledger.entries()
    ht = hapitech(create=False)
    unpaid = Invoice.query.filter_by(account_id=ht.id, status="sent").order_by(Invoice.sent_at).all() if ht else []
    return {"rows": rows, "unpaid": unpaid, "unpaid_total": sum(round(i.totals[2] * 100) for i in unpaid),
            "month_total": ledger.total([r for r in rows if r["day"] >= today.replace(day=1)]),
            "year_total": ledger.total([r for r in rows if r["day"] >= today.replace(month=1, day=1)]),
            "to_check": PaypalPayment.query.filter_by(status="check").order_by(PaypalPayment.id.desc()).all()}


@admin_bp.route("/money")
def money():
    ctx = money_context()
    source = request.args.get("source", "")
    chart = money_chart(ctx["rows"])
    sources = sorted({r["source"] for r in ctx["rows"]})
    ctx["rows"] = [r for r in ctx["rows"] if source in ("", r["source"])]
    if request.args.get("format") == "csv":
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["Date", "What", "Who", "Source", "Method", "Reference", "Amount GBP"])
        # a leading = + - @ would run as a formula in a spreadsheet
        safe = lambda v: "'" + v if str(v or "")[:1] in "=+-@" and v else v or ""  # noqa: E731
        for r in ctx["rows"]:
            w.writerow([r["day"].isoformat(), *(safe(r[k]) for k in ("what", "who", "source", "method", "ref")), f"{r['pence'] / 100:.2f}"])
        return Response(out.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="hapitech-money-{dt.date.today()}.csv"'})
    return render_template("admin/money/money.html", chart=chart, source=source, sources=sources, paypal_on=paypal.ready(),
                           webhook_on=paypal.webhook_ready(), paypal_mode=paypal.mode(), kindred_on=kindred.ready(), **ctx)


@admin_bp.route("/money/paypal/<int:pid>/sorted", methods=["POST"])
def paypal_sorted(pid):
    p = db.session.get(PaypalPayment, pid) or abort(404)
    if p.status == "check":
        p.status = "sorted"
        db.session.commit()
        flash("Marked as sorted.", "ok")
    return redirect(url_for("admin.money"))


@admin_bp.route("/orders")
def orders():
    kindred.sync()
    show = request.args.get("show", "open")
    show = show if show in dict(ORDER_SHOWS) else "open"
    q = ShopOrder.query
    if show != "all":
        q = q.filter(ShopOrder.status.in_(ORDER_STATES[show]))
    rows = q.order_by(db.case((ShopOrder.status == "Review", 0), else_=1), ShopOrder.ordered_at.desc()).all()
    counts = dict(db.session.query(ShopOrder.status, db.func.count()).group_by(ShopOrder.status).all())
    when, error = kindred.last_sync()
    return render_template("admin/money/orders.html", rows=rows, show=show, shows=ORDER_SHOWS, ready=kindred.ready(), when=when, error=error,
                           counts={k: sum(counts.get(s, 0) for s in v) for k, v in ORDER_STATES.items()} | {"all": sum(counts.values())})


@admin_bp.route("/orders/refresh", methods=["POST"])
def orders_refresh():
    if kindred.sync(force=True):
        flash("Orders are up to date.", "ok")
    else:
        flash(kindred.last_sync()[1] or "Kindred isn't connected yet.", "err")
    return redirect(url_for("admin.orders"))


@admin_bp.route("/orders/<int:oid>/<action>", methods=["POST"])
def order_action(oid, action):
    order = db.session.get(ShopOrder, oid) or abort(404)
    if action not in kindred.ACTIONS or order.project.slug != "kindred":
        abort(404)
    title = order.title
    try:
        kindred.act(order, action)
        flash({"accept": f"{title}: accepted. Work can start.", "refund": f"{title}: declined and refunded through PayPal.",
               "cancel": f"{title}: cancelled."}[action], "ok")
    except kindred.KindredError as exc:
        flash(f"{title}: {exc}", "err")
    return redirect(url_for("admin.orders"))
