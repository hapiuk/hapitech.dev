# routes/store.py — the public store: products, basket, PayPal checkout and the customer's order page.
import datetime as dt
import re
import zoneinfo

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, send_file, session, url_for

from models import db
from models.store import StoreOrder, Supporter
from utils import buyers, paypal, store, supporters

store_bp = Blueprint("store", __name__, url_prefix="/store")
EMAIL = re.compile(r"[^@\s,;<>\"]+@[^@\s,;<>\"]+\.[^@\s,;<>\"]+")
ORDER_PAGES = ("store.order", "store.download", "store.paid", "store.account", "store.code", "store.leave", "store.supported", "store.support_cancel")
FLOATING = ("store.index", "store.product", "store.support", "store.view_basket")      # pages with their own basket button
PRIVATE = {"X-Robots-Tag": "noindex", "Referrer-Policy": "no-referrer", "Cache-Control": "private, no-store"}


@store_bp.before_request
def _open():
    if request.endpoint not in ORDER_PAGES and not store.visible():        # someone who has bought can always reach their order
        abort(404)


@store_bp.app_context_processor
def _nav():
    n = len(session.get("basket") or {})
    return {"store_open": store.visible, "store_vat": store.vat_number, "nav_basket": n if n and request.endpoint not in FLOATING else 0}


@store_bp.context_processor
def _page():
    return {"basket_n": len(store.basket()), "testing": paypal.mode() != "live", "can_pay": paypal.ready(), "when": store.when, "vat_number": store.vat_number()}


def _fetching():
    """Asked for by the basket pop-up, not a page load."""
    return request.headers.get("X-Requested-With") == "fetch"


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
    return _basket() if _fetching() else redirect(url_for("store.view_basket"))


@store_bp.route("/basket/remove", methods=["POST"])
def remove():
    store.put(request.form.get("slug", ""), 0)
    return _basket() if _fetching() else redirect(url_for("store.view_basket"))


def _answers(lines, form):
    """({slug: [[question, answer]]}, {slug: booked time}, first problem). Fields are named <slug>.<key>."""
    out, starts, error = {}, {}, None
    for x in lines:
        got = []
        for key, label, kind, needed, _ in x.get("ask", []):
            field = f"{x['slug']}.{key}"
            if kind == "when":
                try:
                    at = store.parse_when(form.get(field + ".day"), form.get(field + ".time"), form.get(field + ".tz"))
                    starts[x["slug"]] = {**at, "hours": (x.get("length") or 0) * x["qty"]}
                except ValueError as exc:
                    error = error or f"{x['name']}: {str(exc)[0].lower()}{str(exc)[1:]}"
                continue
            v = (form.get(field) or "").strip()[:2000]
            if kind.startswith("choice:") and v not in kind[7:].split("|"):
                v = ""
            if needed and not v and not error:
                error = f"{x['name']}: please fill in “{label}”."
            if v:
                got.append([label, v])
        out[x["slug"]] = got
    return out, starts, error


ZONES = sorted(z for z in zoneinfo.available_timezones() if "/" in z and not z.startswith(("Etc/", "SystemV/", "US/")))


def _basket(f=None, error=None):
    """The basket and checkout: inside the store's pop-up, or as a page when scripts are off."""
    lines, today = store.basket(), dt.date.today()
    return render_template("store/_basket.html" if _fetching() else "store/basket.html", lines=lines, f=f or {}, error=error, total=sum(x["line_pence"] for x in lines),
                           bundles=[x for x in lines if x["kind"] == "bundle"], services=[x for x in lines if x["kind"] == "service"], zones=ZONES,
                           first_day=(today + dt.timedelta(days=1)).isoformat(), last_day=(today + dt.timedelta(days=365)).isoformat()), 200, {"Cache-Control": "no-store"}


@store_bp.route("/basket", methods=["GET", "POST"])
def view_basket():
    if request.method == "GET":
        return _basket()
    lines, f, error = store.basket(), request.form, None
    bundles, services = [x for x in lines if x["kind"] == "bundle"], [x for x in lines if x["kind"] == "service"]
    name, email = (f.get("name") or "").strip()[:120], (f.get("email") or "").strip()[:240]
    answers, starts, problem = _answers(lines, f)
    soon = dt.datetime.utcnow() + dt.timedelta(days=14)
    if not lines:
        error = "Your basket is empty."
    elif not name or not EMAIL.fullmatch(email):
        error = "Please add your name and a working email address."
    elif problem:
        error = problem
    elif bundles and not f.get("download_ok"):
        error = "Please tick the box about your download."
    elif not f.get("start_now") and any(dt.datetime.fromisoformat(x["utc"]) < soon for x in starts.values()):
        error = "Your time is within the next 14 days, so please tick the box asking us to start early, or choose a later one."
    elif not f.get("terms_ok"):
        error = "Please agree to the terms."
    elif f.get("total") != str(sum(x["line_pence"] for x in lines)):
        error = "Something in your basket has changed. Please check it and try again."
    if not error:
        try:
            o, link = store.start(lines, name, email, answers, bool(services and f.get("start_now")), starts)
            buyers.bought_here(o)
            return jsonify({"go": link}) if _fetching() else redirect(link)
        except paypal.PayPalError as exc:
            error = str(exc)
    return _basket(f, error)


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
        session.pop("basket", None)
    except paypal.PayPalError as exc:
        flash(str(exc), "err")
    return redirect(url_for("store.order", token=token))


@store_bp.route("/order/<token>")
def order(token):
    o = _order(token)
    if not buyers.may_open(o):
        return _gate(o)
    return render_template("store/order.html", o=o, viewing=buyers.admin(), mine=buyers.email()), 200, PRIVATE


@store_bp.route("/order/<token>/<slug>.zip")
def download(token, slug):
    o = _order(token)
    if not buyers.may_open(o):
        return redirect(url_for("store.order", token=token))
    if not o.can_download or slug not in [x["slug"] for x in o.bundles]:
        abort(404)
    try:
        res = send_file(store.zip_path(slug), as_attachment=True, download_name=f"hapitech-{slug}.zip", max_age=0)
    except FileNotFoundError:
        abort(404)
    if not buyers.admin():
        o.downloads += 1
        db.session.commit()
    res.headers["Cache-Control"] = "private, no-store"
    return res


# ---------------------------------------------------------------- your orders: opened with a code sent to the email they ordered with

def _gate(o=None, sent=False):
    """Ask for the code. From an order's link we know the email, and show only enough of it to recognise."""
    hint = None
    if o:
        name, _, host = o.email.partition("@")
        hint = f"{name[:1]}•••@{host}"
    return render_template("store/gate.html", o=o, hint=hint, sent=sent, address=(session.get("buyer_code") or {}).get("e") if sent and not o else None), 200, PRIVATE


@store_bp.route("/orders")
def account():
    address = buyers.email()
    return account_page(address) if address else _gate()


def account_page(address, viewing=False):
    rows, got = buyers.orders(address), {}
    for o in rows:                                            # newest first; the same bundle bought twice shows once
        for x in o.bundles if o.can_download else []:
            got.setdefault(x["slug"], (o, x))
    return render_template("store/account.html", address=address, orders=rows, downloads=list(got.values()), jobs=[j for o in rows for j in o.jobs],
                           supporting=buyers.supporting(address), viewing=viewing, when=store.when), 200, PRIVATE


@store_bp.route("/orders/code", methods=["POST"])
def code():
    o = _order(request.form["order"]) if request.form.get("order") else None
    try:
        if "code" in request.form:
            buyers.check_code(request.form["code"])
            return redirect(url_for("store.order", token=o.token) if o else url_for("store.account"))
        address = buyers.clean(o.email if o else request.form.get("email"))
        if not EMAIL.fullmatch(address):
            raise buyers.CodeError("Enter your email address.")
        shown = buyers.send_code(address)
        if shown:
            flash(f"Local test mode: your code is {shown}", "ok")
        return _gate(o, sent=True)
    except buyers.CodeError as exc:
        flash(str(exc), "err")
        return _gate(o, sent="code" in request.form and "buyer_code" in session)


@store_bp.route("/orders/leave", methods=["POST"])
def leave():
    buyers.leave()
    return redirect(url_for("store.account"))


# ---------------------------------------------------------------- optional monthly support

@store_bp.route("/support", methods=["GET", "POST"])
def support():
    f = request.form
    if request.method == "POST":
        name, address = (f.get("name") or "").strip()[:120], (f.get("email") or "").strip()[:240]
        if not name or not EMAIL.fullmatch(address):
            flash("Please add your name and a working email address.", "err")
        else:
            try:
                return redirect(supporters.start(name, address)[1])
            except paypal.PayPalError as exc:
                flash(str(exc), "err")
    return render_template("store/support.html", f=f)


@store_bp.route("/support/<token>/done")
def supported(token):
    s = Supporter.query.filter_by(token=token).first() or abort(404)
    if not s.paypal_id or s.paypal_id != request.args.get("subscription_id"):
        abort(404)
    try:
        supporters.sync(s)
    except paypal.PayPalError as exc:
        flash(str(exc), "err")
    return render_template("store/supported.html", s=s), 200, PRIVATE


@store_bp.route("/support/<int:sid>/cancel", methods=["POST"])
def support_cancel(sid):
    s = db.session.get(Supporter, sid)
    own = bool(s) and buyers.clean(s.email) == buyers.email()
    if not own and not (s and buyers.admin()):
        abort(404)
    try:
        if s.status in ("active", "suspended"):
            supporters.cancel(s)
            flash("Cancelled. There won't be any more payments.", "ok")
    except paypal.PayPalError as exc:
        flash(str(exc), "err")
    return redirect(url_for("store.account") if own else url_for("admin.store_orders", show="supporters"))
