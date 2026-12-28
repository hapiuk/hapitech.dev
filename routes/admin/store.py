# routes/admin/store.py — Store: orders to fulfil, and each product's name, price and whether it's on sale.
from decimal import Decimal, InvalidOperation

from flask import abort, flash, redirect, render_template, request, url_for

from models import db
from models.store import ORDER_STATUSES, StoreOrder, StoreProduct
from utils import paypal, store

from . import admin_bp

SHOWS = [("todo", "To do"), ("done", "Done"), ("all", "All"), ("products", "Products")]
STATES = {"todo": ["new", "doing", "check"], "done": ["done", "refunded"]}


@admin_bp.route("/store")
def store_orders():
    show = request.args.get("show", "todo")
    show = show if show in dict(SHOWS) else "todo"
    counts = dict(db.session.query(StoreOrder.status, db.func.count()).group_by(StoreOrder.status).all())
    ctx = dict(show=show, shows=SHOWS, counts={k: sum(counts.get(s, 0) for s in v) for k, v in STATES.items()}, paypal_on=paypal.ready(), live=paypal.mode() == "live", webhook_on=paypal.webhook_ready())
    if show == "products":
        rows = store.products(everything=True)
        return render_template("admin/store/products.html", groups=[(label, [p for p in rows if p["group"] == k]) for k, label in store.catalogue()["groups"]], **ctx)
    q = StoreOrder.query.filter(StoreOrder.status.in_(STATES[show])) if show in STATES else StoreOrder.query
    import datetime as dt
    return render_template("admin/store/orders.html", timedelta=dt.timedelta, rows=q.order_by(StoreOrder.id.desc()).limit(200).all(), **ctx)


@admin_bp.route("/store/orders/<int:oid>", methods=["POST"])
def store_order_status(oid):
    o = db.session.get(StoreOrder, oid) or abort(404)
    to = request.form.get("status")
    if o.status in ("new", "doing", "done", "check") and to in ("new", "doing", "done"):
        o.status = to
        db.session.commit()
        flash(f"{o.ref}: {dict(ORDER_STATUSES)[to].lower()}.", "ok")
    return redirect(request.form.get("back") if request.form.get("back") == url_for("admin.store_orders", show="all") else url_for("admin.store_orders"))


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
