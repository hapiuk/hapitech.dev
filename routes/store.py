# routes/store.py — the public store: products, basket, PayPal checkout and the customer's order page.
import datetime as dt
import re

from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, url_for

from models import db
from models.store import StoreOrder
from utils import paypal, store

store_bp = Blueprint("store", __name__, url_prefix="/store")
EMAIL = re.compile(r"[^@\s,;<>\"]+@[^@\s,;<>\"]+\.[^@\s,;<>\"]+")
ORDER_PAGES = ("store.order", "store.download", "store.paid")


@store_bp.before_request
def _open():
    if request.endpoint not in ORDER_PAGES and not store.visible():        # someone who has bought can always reach their order
        abort(404)


@store_bp.app_context_processor
def _nav():
    return {"store_open": store.visible}


@store_bp.context_processor
def _page():
    return {"basket_n": len(store.basket()), "testing": paypal.mode() != "live", "can_pay": paypal.ready()}


@store_bp.route("")
def index():
    rows = store.products()
    return render_template("store/index.html", groups=[(k, label, [p for p in rows if p["group"] == k]) for k, label in store.catalogue()["groups"]])


@store_bp.route("/<slug>")
def product(slug):
    p = next((x for x in store.products() if x["slug"] == slug), None) or abort(404)
    return render_template("store/product.html", p=p, in_basket=slug in [x["slug"] for x in store.basket()])


@store_bp.route("/basket/add", methods=["POST"])
def add():
    slug = request.form.get("slug", "")
    if slug not in [p["slug"] for p in store.products()]:
        abort(404)
    store.put(slug, request.form.get("qty", 1, type=int) or 1)
    return redirect(url_for("store.view_basket"))


@store_bp.route("/basket/remove", methods=["POST"])
def remove():
    store.put(request.form.get("slug", ""), 0)
    return redirect(url_for("store.view_basket"))


def _answers(lines, form):
    """({slug: [[question, answer]]}, first problem). Fields are named <slug>.<key>."""
    out, error = {}, None
    for x in lines:
        got = []
        for key, label, kind, needed, _ in x.get("ask", []):
            v = (form.get(f"{x['slug']}.{key}") or "").strip()[:2000]
            if kind == "date" and v:
                try:
                    v = dt.date.fromisoformat(v).strftime("%-d %B %Y")
                except ValueError:
                    v = ""
            if kind.startswith("choice:") and v not in kind[7:].split("|"):
                v = ""
            if needed and not v and not error:
                error = f"{x['name']}: please fill in “{label}”."
            if v:
                got.append([label, v])
        out[x["slug"]] = got
    return out, error


@store_bp.route("/basket", methods=["GET", "POST"])
def view_basket():
    lines, f = store.basket(), request.form
    bundles, services = [x for x in lines if x["kind"] == "bundle"], [x for x in lines if x["kind"] == "service"]
    if request.method == "POST":
        name, email = (f.get("name") or "").strip()[:120], (f.get("email") or "").strip()[:255]
        answers, error = _answers(lines, f)
        if not lines:
            error = "Your basket is empty."
        elif not name or not EMAIL.fullmatch(email):
            error = "Please add your name and a working email address."
        elif bundles and not f.get("download_ok"):
            error = "Please tick the box to get your download straight away."
        elif not f.get("terms_ok"):
            error = "Please agree to the terms."
        elif f.get("total") != str(sum(x["line_pence"] for x in lines)):
            error = "Something in your basket has changed. Please check it and try again."
        if not error:
            try:
                return redirect(store.start(lines, name, email, answers, bool(services and f.get("start_now"))))
            except paypal.PayPalError as exc:
                error = str(exc)
        flash(error, "err")
    return render_template("store/basket.html", lines=lines, bundles=bundles, services=services, total=sum(x["line_pence"] for x in lines), f=f,
                           today=dt.date.today().isoformat()), 200


def _order(token):
    return StoreOrder.query.filter_by(token=token).first() or abort(404)


@store_bp.route("/order/<token>/paid")
def paid(token):
    """PayPal sends the customer back here. The money only counts when PayPal itself confirms it."""
    o = _order(token)
    if o.paypal_order != request.args.get("token"):
        abort(404)
    try:
        store.finish(o)
        from flask import session
        session.pop("basket", None)
    except paypal.PayPalError as exc:
        flash(str(exc), "err")
    return redirect(url_for("store.order", token=token))


@store_bp.route("/order/<token>")
def order(token):
    o = _order(token)
    return render_template("store/order.html", o=o, support=store.catalogue()), 200, {"X-Robots-Tag": "noindex", "Referrer-Policy": "no-referrer", "Cache-Control": "private, no-store"}


@store_bp.route("/order/<token>/<slug>.zip")
def download(token, slug):
    o = _order(token)
    if not o.can_download or slug not in [x["slug"] for x in o.bundles]:
        abort(404)
    try:
        res = send_file(store.zip_path(slug), as_attachment=True, download_name=f"hapitech-{slug}.zip", max_age=0)
    except FileNotFoundError:
        abort(404)
    o.downloads += 1
    db.session.commit()
    return res
