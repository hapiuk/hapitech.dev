# routes/admin/store.py — Store: jobs to accept or decline, downloads to acknowledge, customers, supporters, and each product's
# name, price and whether it's on sale.
import datetime as dt
from decimal import Decimal, InvalidOperation

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from models import db
from models.store import StoreJob, StoreOrder, StoreProduct, Supporter
from utils import buyers, paypal, store

from . import admin_bp

SHOWS = [("todo", "To do"), ("doing", "In progress"), ("done", "Done"), ("customers", "Customers"), ("supporters", "Supporters"), ("products", "Products")]


@admin_bp.route("/store")
def store_orders():
    show = request.args.get("show", "todo")
    show = show if show in dict(SHOWS) else "todo"
    ctx = dict(show=show, shows=SHOWS, counts={k: store.showing(k).count() for k in ("todo", "doing")}, paypal_on=paypal.ready(), live=paypal.mode() == "live", webhook_on=paypal.webhook_ready())
    if show == "products":
        rows = store.products(everything=True)
        return render_template("admin/store/products.html", groups=[(label, [p for p in rows if p["group"] == k]) for k, label in store.catalogue()["groups"]], **ctx)
    if show == "supporters":
        return render_template("admin/store/supporters.html", rows=Supporter.query.filter(Supporter.status != "pending").order_by(Supporter.id.desc()).all(), **ctx)
    if show == "customers":
        people = {}
        for o in StoreOrder.query.filter(StoreOrder.status != "unpaid").order_by(StoreOrder.id.desc()):
            p = people.setdefault(buyers.clean(o.email), dict(name=o.name, email=o.email, last=o, orders=0, pence=0, test=True))
            p["orders"] += 1
            p["pence"] += o.total_pence - o.refunded_pence
            p["test"] = p["test"] and o.test
        return render_template("admin/store/customers.html", people=list(people.values()), **ctx)
    rows = store.showing(show).order_by(StoreOrder.id.desc()).limit(200).all()
    return render_template("admin/store/orders.html", rows=rows, clashes=store.clashes([j for o in rows for j in o.jobs]), uk=store.uk, when=store.when, timedelta=dt.timedelta, **ctx)


@admin_bp.route("/store/customers/<int:oid>")
def store_customer(oid):
    """Exactly what this customer sees on Your orders."""
    from routes.store import account_page
    return account_page((db.session.get(StoreOrder, oid) or abort(404)).email, viewing=True)


def _back(show="todo"):
    return redirect(url_for("admin.store_orders", show=show))


@admin_bp.route("/store/orders/<int:oid>", methods=["POST"])
def store_order_action(oid):
    o, do = db.session.get(StoreOrder, oid) or abort(404), request.form.get("do")
    if do == "seen" and o.status == "paid" and not o.jobs:
        o.seen_at = o.seen_at or dt.datetime.utcnow()
        db.session.commit()
    elif do == "ok" and o.status == "check":
        o.status = "paid"
        db.session.commit()
        flash(f"{o.ref}: payment accepted.", "ok")
    elif do == "refund" and o.status == "check":
        try:
            store.refund_all(o)
            flash(f"{o.ref}: refunded in full.", "ok")
        except paypal.PayPalError as exc:
            flash(str(exc), "err")
    return _back()


@admin_bp.route("/store/jobs/<int:jid>", methods=["POST"])
def store_job_action(jid):
    j, do = db.session.get(StoreJob, jid) or abort(404), request.form.get("do")
    if do == "accept":
        t = store.accept(j, current_user.id)
        if t:
            flash(f"Accepted. It's in Tasks as {t.ref}, and {j.order.name} has been emailed.", "ok")
            return redirect(url_for("admin.task", tid=t.id))
    elif do == "decline":
        was = j.status
        try:
            store.decline(j, (request.form.get("reason") or "").strip())
            flash(f"{j.order.ref}: £{j.pence / 100:,.2f} refunded, and {j.order.name} has been emailed.", "ok")
        except paypal.PayPalError as exc:
            flash(str(exc), "err")
        return _back("doing" if was == "accepted" else "todo")
    elif do == "task" and j.status == "accepted":
        t = store.add_task(j, current_user.id)
        db.session.commit()
        return redirect(url_for("admin.task", tid=t.id))
    elif do == "done" and j.status == "accepted":
        j.status = "done"
        if j.task:
            j.task.set_status("done")
        db.session.commit()
        flash(f"{j.name}: done.", "ok")
        return _back("doing")
    return _back()


@admin_bp.route("/store/products/<slug>", methods=["GET", "POST"])
def store_product(slug):
    row = StoreProduct.query.filter_by(slug=slug).first() or abort(404)
    p = next((x for x in store.products(everything=True) if x["slug"] == slug), None) or abort(404)
    if request.method == "POST":
        f, error = request.form, None
        name, summary = (f.get("name") or "").strip()[:120], (f.get("summary") or "").strip()[:300]
        price = (f.get("price") or "").strip().lstrip("£").replace(",", "")
        pence = None
        if price or "hours" not in p:
            try:
                pence = int(Decimal(price) * 100)
                error = None if 30 < pence <= 1_000_000 else "The price needs to be between 31p and £10,000."
            except (InvalidOperation, ValueError, OverflowError):
                error = "That price isn't a number."
        if not (name and summary):
            error = "It needs a name and a description."
        if error:
            flash(error, "err")
        else:
            row.name, row.summary, row.price_pence, row.on_sale = name, summary, pence, bool(f.get("on_sale"))
            db.session.commit()
            flash("Saved.", "ok")
            return redirect(url_for("admin.store_orders", show="products"))
    return render_template("admin/store/product.html", p=p, row=row)
