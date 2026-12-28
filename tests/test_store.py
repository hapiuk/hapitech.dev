# tests/test_store.py — the public store, its PayPal checkout and Admin → Store.
import email
import email.policy
import io
import os
import re

import pytest

from test_dashboard import FakePayPal, admin  # noqa: F401
from test_platform import _form, _outbox, app  # noqa: F401


@pytest.fixture()
def shop(app, monkeypatch):  # noqa: F811
    from models import db
    from utils import store
    with app.app_context():
        assert store.ensure_products() == 27 and store.ensure_products() == 0
        db.session.commit()
        os.makedirs(os.path.dirname(store.zip_path("x")), exist_ok=True)
        for p in store.catalogue()["products"]:
            if p["kind"] == "bundle":
                open(store.zip_path(p["slug"]), "wb").write(b"PK" + p["slug"].encode())
    return FakePayPal(monkeypatch)


def _add(c, slug, **kw):
    return _form(c, "/store/basket/add", {"slug": slug, **kw}, page=f"/store/{slug}")


def _pay(app, shop, c, **data):  # noqa: F811
    """Check out what's in the basket, then come back from PayPal. Returns the customer's order page address."""
    from models.store import StoreOrder
    total = re.search(r'name="total" value="(\d+)"', c.get("/store/basket").get_data(as_text=True)).group(1)
    r = _form(c, "/store/basket", {"name": "Pat Buyer", "email": "pat@buyer.test", "terms_ok": "1", "download_ok": "1", "total": total, **data}, page="/store/basket")
    assert r.status_code == 302, re.findall(r'st-note--err[^>]*>([^<]+)', r.get_data(as_text=True))
    with app.app_context():
        o = StoreOrder.query.order_by(StoreOrder.id.desc()).first()
        shop.pence = o.total_pence
        back = f"/store/order/{o.token}/paid?token={o.paypal_order}"
    return c.get(back).headers["Location"], back


def test_support_prices_follow_the_hourly_rate(app, shop):  # noqa: F811
    from utils import store
    with app.app_context():
        got = {p["slug"]: p["pence"] for p in store.products() if p.get("hours")}
    assert got == {"support-hour": 1875, "support-week": 70313, "support-two-weeks": 140625, "support-month": 281250}


def test_only_aaron_sees_it_until_paypal_is_live(app, shop, admin, monkeypatch):  # noqa: F811
    c = app.test_client()
    assert c.get("/store").status_code == 200 and 'href="/store"' in c.get("/").get_data(as_text=True)
    monkeypatch.setenv("PAYPAL_MODE", "sandbox")
    assert c.get("/store").status_code == 404 and c.get("/store/basket").status_code == 404 and 'href="/store"' not in c.get("/").get_data(as_text=True)
    assert "test mode" in admin.get("/store").get_data(as_text=True)
    for path in ("/admin/store", "/admin/store?show=products", "/admin/store/products/rat-pilots"):
        assert admin.get(path).status_code == 200 and c.get(path).status_code == 302


def test_buying_models_delivers_itself(app, shop, admin):  # noqa: F811
    from models.store import StoreOrder
    from utils import ledger
    c, n = app.test_client(), len(_outbox(app))
    _add(c, "rat-pilots"), _add(c, "cat-corner"), _add(c, "cat-corner")
    page, back = _pay(app, shop, c)
    html = c.get(page).get_data(as_text=True)
    assert "Thank you" in html and "£6.98" in html and "rat-pilots.zip" in html
    r = c.get(page + "/rat-pilots.zip")
    assert r.data == b"PKrat-pilots" and "attachment" in r.headers["Content-Disposition"]
    assert c.get(page + "/base-defences.zip").status_code == 404              # not bought
    assert "It's empty" in c.get("/store/basket").get_data(as_text=True)
    c.get(back)                                                               # refreshing the return page charges and emails once
    assert shop.captures == 1 and len(_outbox(app)) == n + 2
    with app.test_request_context():
        o = StoreOrder.query.one()
        assert (o.status, o.total_pence, o.downloads, o.kind_label) == ("paid", 698, 1, "Download")
        assert [e["pence"] for e in ledger.entries() if e["source"] == "Store"] == [698]
    receipt = email.message_from_string(_outbox(app)[-1], policy=email.policy.default)
    receipt = receipt["subject"] + receipt.get_body(("plain", "html")).get_content()
    assert "receipt" in receipt and "S-1" in receipt and "£6.98" in receipt and "VAT" not in receipt
    todo = admin.get("/admin/store").get_data(as_text=True)
    assert "Got it" in todo and "Decline" not in todo                         # downloads are only acknowledged, never refunded here
    _form(admin, "/admin/store/orders/1", {"do": "seen"}, page="/admin/store")
    assert "Nothing to do" in admin.get("/admin/store").get_data(as_text=True) and "S-1" in admin.get("/admin/store?show=done").get_data(as_text=True)
    assert c.get(page + "/rat-pilots.zip").status_code == 200


def test_service_order_shows_its_answers(app, shop, admin):  # noqa: F811
    c = app.test_client()
    _add(c, "support-hour", qty="3")
    base = {"name": "Pat", "email": "pat@buyer.test", "terms_ok": "1", "total": "5625"}
    good = {"support-hour.work": "Wi-Fi keeps\ndropping <b>", "support-hour.where": "On site", "support-hour.phone": "07700 900111", **_when("support-hour", 30, "21:30", "America/New_York")}
    soon = _when("support-hour", 3)
    for bad, says in (({}, "please fill in"), ({**good, "support-hour.where": "Moon"}, "please fill in"), ({**good, "email": "nope"}, "working email"), ({**good, "support-hour.start.day": ""}, "choose a day"),
                      ({**good, **_when("support-hour", 0)}, "24 hours from now"), ({**good, **_when("support-hour", 800)}, "next year"), ({**good, "support-hour.start.tz": "Mars/Base"}, "time zone"),
                      ({**good, **soon}, "start early"), ({**good, "terms_ok": ""}, "agree to the terms"), ({**good, "total": "1"}, "has changed")):
        r = _form(c, "/store/basket", {**base, **bad}, page="/store/basket")
        assert r.status_code == 200 and says in r.get_data(as_text=True), says
    assert not shop.made
    page, _ = _pay(app, shop, c, **good)
    assert "21:30 (New York time)" in c.get(page).get_data(as_text=True) and "Waiting for us to accept" in c.get(page).get_data(as_text=True)
    html = admin.get("/admin/store").get_data(as_text=True)
    assert all(x in html for x in ("Wi-Fi keeps\ndropping &lt;b&gt;", "On site", "UK time", "(New York time) for them", "£56.25", "Accept and add to Tasks")) and "waiting for you" in admin.get("/admin/").get_data(as_text=True)


def _when(slug, days, time="10:00", tz="Europe/London"):
    import datetime as dt
    return {f"{slug}.start.day": (dt.date.today() + dt.timedelta(days=days)).isoformat(), f"{slug}.start.time": time, f"{slug}.start.tz": tz}


def _job(app, shop, c, *also, days=30, time="10:00"):  # noqa: F811
    """A paid order with an hour of support, and anything else named."""
    _add(c, "support-hour")
    for slug in also:
        _add(c, slug)
    return _pay(app, shop, c, **{"support-hour.work": "Slow PC", "support-hour.where": "Remote", "support-hour.phone": "07700 900111", **_when("support-hour", days, time)})[0]


def test_accepting_a_job_makes_a_task(app, shop, admin):  # noqa: F811
    from models import db
    from models.store import StoreJob
    from models.tasks import Task
    c = app.test_client()
    page = _job(app, shop, c)
    n = len(_outbox(app))
    for _ in range(2):                                                        # a double click makes one task and one email
        r = _form(admin, "/admin/store/jobs/1", {"do": "accept"}, page="/admin/store")
        assert r.status_code == 302 and "/admin/tasks/" in r.location
    assert len(_outbox(app)) == n + 1 and "accepted" in _outbox(app)[-1]
    task = admin.get(r.location).get_data(as_text=True)
    assert all(x in task for x in ("Slow PC", "07700 900111", "pat@buyer.test", "UK time", "IT support"))
    assert "Accepted" in c.get(page).get_data(as_text=True) and "Open T-" in admin.get("/admin/store?show=doing").get_data(as_text=True)
    with app.app_context():
        t = Task.query.filter(Task.store_job_id == 1).one()
        t.set_status("done")
        db.session.commit()
        assert db.session.get(StoreJob, 1).status == "done"
        t.set_status("todo")
        db.session.commit()
        assert db.session.get(StoreJob, 1).status == "accepted"
        db.session.delete(t)
        db.session.commit()
        assert db.session.get(StoreJob, 1).status == "accepted"               # deleting the task leaves the order alone
    assert _form(admin, "/admin/store/jobs/1", {"do": "task"}, page="/admin/store").status_code == 302


def test_declining_refunds_only_the_job(app, shop, admin, monkeypatch):  # noqa: F811
    from models.store import StoreOrder
    from utils import ledger, paypal, store
    asked = []
    monkeypatch.setattr(paypal, "refund", lambda cap, pence, key: asked.append((cap, pence, key)) or "REF1")
    c = app.test_client()
    page = _job(app, shop, c, "rat-pilots")
    n = len(_outbox(app))
    for _ in range(2):
        _form(admin, "/admin/store/jobs/1", {"do": "decline", "reason": "Fully booked"}, page="/admin/store")
    assert asked == [("CAP1", 1875, "ht-store-job-1")] and len(_outbox(app)) == n + 1
    html = c.get(page).get_data(as_text=True)
    assert "Fully booked" in html and "£18.75 refunded" in html and c.get(page + "/rat-pilots.zip").status_code == 200        # the download is still theirs
    with app.test_request_context():
        o = StoreOrder.query.one()
        assert (o.status, o.refunded_pence) == ("paid", 1875) and sum(e["pence"] for e in ledger.entries()) == 499
        own = {"event_type": "PAYMENT.CAPTURE.REFUNDED", "resource": {"amount": {"value": "18.75", "currency_code": "GBP"}, "seller_payable_breakdown": {"total_refunded_amount": {"value": "18.75"}},
                                                                      "links": [{"rel": "up", "href": "https://x/captures/CAP1"}]}}
        assert store.webhook(own) == "ignored" and StoreOrder.query.one().refunded_pence == 1875      # PayPal telling us about our own refund


def test_a_refund_paypal_refuses_or_never_answers(app, shop, admin, monkeypatch):  # noqa: F811
    from models import db
    from models.store import StoreJob
    from utils import paypal
    issue, keys = ["CAPTURE_DISPUTED"], []

    def refund(cap, pence, key):
        keys.append(key)
        if issue[0]:
            raise paypal.PayPalError("No.", issue[0])
        return "REF1"
    monkeypatch.setattr(paypal, "refund", refund)
    c = app.test_client()
    page = _job(app, shop, c)
    no = lambda: _form(admin, "/admin/store/jobs/1", {"do": "decline"}, page="/admin/store")

    def state():
        with app.app_context():
            j = db.session.get(StoreJob, 1)
            return j.status, j.order.refunded_pence, j.order.status
    n = len(_outbox(app))
    no()
    assert state() == ("new", 0, "paid")
    issue[0] = "UNREACHABLE"
    no(), no()
    assert state() == ("refunding", 1875, "paid") and "Try the refund again" in admin.get("/admin/store").get_data(as_text=True) and "Being refunded" in c.get(page).get_data(as_text=True)
    assert len(_outbox(app)) == n                                             # nobody is told until it's certain
    issue[0] = None
    no()
    assert state() == ("declined", 1875, "refunded") and set(keys) == {"ht-store-job-1"} and len(_outbox(app)) == n + 1


def test_overlapping_bookings_are_flagged(app, shop, admin):  # noqa: F811
    _job(app, shop, app.test_client()), _job(app, shop, app.test_client(), time="10:30")
    assert admin.get("/admin/store").get_data(as_text=True).count("Overlaps with") == 2
    _job(app, shop, app.test_client(), time="13:00")
    assert admin.get("/admin/store").get_data(as_text=True).count("Overlaps with") == 2


def _code(app):  # noqa: F811
    return re.search(r"order code: (\d{6})", _outbox(app)[-1]).group(1)


def test_downloads_need_a_code_sent_to_the_buyer(app, shop, admin):  # noqa: F811
    c = app.test_client()
    _add(c, "rat-pilots")
    page, _ = _pay(app, shop, c, email="Pat@Buyer.test")
    token, other = page.rsplit("/", 1)[1], app.test_client()
    html = other.get(page).get_data(as_text=True)
    assert "P•••@Buyer.test" in html and "Pat Buyer" not in html and "Rat Pilots" not in html
    assert other.get(page + "/rat-pilots.zip").status_code == 302
    _form(other, "/store/orders/code", {"order": token}, page=page)
    code = _code(app)
    assert "pat@buyer.test" in _outbox(app)[-1].lower()
    wrong = f"{(int(code) + 1) % 1000000:06d}"
    assert "isn&#39;t right" in _form(other, "/store/orders/code", {"order": token, "code": wrong}, page=page).get_data(as_text=True)
    assert _form(other, "/store/orders/code", {"order": token, "code": code}, page=page).status_code == 302
    assert other.get(page + "/rat-pilots.zip").data == b"PKrat-pilots"
    mine = other.get("/store/orders").get_data(as_text=True)
    assert "Your downloads" in mine and "Rat Pilots" in mine
    assert other.get("/admin/").status_code == 302 and other.get("/portal/").status_code in (302, 404)       # it opens orders, not a dashboard
    _form(other, "/store/orders/leave", {}, page="/store/orders")
    assert other.get(page + "/rat-pilots.zip").status_code == 302


def test_codes_are_limited_and_say_nothing_about_strangers(app, shop):  # noqa: F811
    from models.store import StoreOrder
    c, n = app.test_client(), len(_outbox(app))
    ask = lambda who: _form(c, "/store/orders/code", {"email": who}, page="/store/orders").get_data(as_text=True)
    assert "If nobody@x.test has any orders" in ask("nobody@x.test") and len(_outbox(app)) == n
    _add(c, "rat-pilots")
    page, _ = _pay(app, shop, c)
    d = app.test_client()
    for _ in range(5):
        _form(d, "/store/orders/code", {"email": "pat@buyer.test"}, page="/store/orders")
    code, sent = _code(app), len(_outbox(app))
    assert "Too many codes" in _form(d, "/store/orders/code", {"email": "pat@buyer.test"}, page="/store/orders").get_data(as_text=True) and len(_outbox(app)) == sent
    wrong = f"{(int(code) + 1) % 1000000:06d}"
    for _ in range(5):
        _form(d, "/store/orders/code", {"code": wrong}, page=page)
    assert "Too many wrong codes" in _form(d, "/store/orders/code", {"code": code}, page=page).get_data(as_text=True)          # even the right one, now
    assert d.get(page + "/rat-pilots.zip").status_code == 302


def test_aaron_sees_the_customers_page(app, shop, admin):  # noqa: F811
    c = app.test_client()
    page = _job(app, shop, c, "rat-pilots")
    assert "Pat Buyer" in admin.get("/admin/store?show=customers").get_data(as_text=True)
    html = admin.get("/admin/store/customers/1").get_data(as_text=True)
    assert "You're seeing what" in html and "Rat Pilots" in html and "Waiting for us to accept" in html and "Sign out" not in html
    admin.get(page + "/rat-pilots.zip")
    with app.app_context():
        from models.store import StoreOrder
        assert StoreOrder.query.one().downloads == 0                          # his look doesn't count as theirs
    assert c.get("/admin/store/customers/1").status_code == 302


def test_basket_is_a_popup_with_a_page_behind_it(app, shop):  # noqa: F811
    c, fetch = app.test_client(), {"X-Requested-With": "fetch"}
    assert "st-fab" in c.get("/store").get_data(as_text=True) and "nav__basket" not in c.get("/").get_data(as_text=True)
    _add(c, "rat-pilots")
    part = c.get("/store/basket", headers=fetch).get_data(as_text=True)
    assert "<html" not in part and 'data-count="1"' in part and "<html" in c.get("/store/basket").get_data(as_text=True)
    assert "nav__basket" in c.get("/").get_data(as_text=True) and "nav__basket" not in c.get("/store").get_data(as_text=True)
    csrf = re.search(r'name="csrf_token" value="([^"]+)"', part).group(1)
    r = c.post("/store/basket", data={"csrf_token": csrf, "name": "Pat", "email": "p@x.test", "terms_ok": "1", "download_ok": "1", "total": "499"}, headers=fetch)
    assert r.json["go"].startswith("https://paypal.test/")


def test_optional_monthly_support(app, shop, admin, monkeypatch):  # noqa: F811
    from models.store import Supporter
    from utils import ledger, paypal, supporters
    calls, state = [], ["APPROVAL_PENDING"]

    def call(method, path, body=None, request_id=None):
        calls.append((method, path))
        if path.endswith("/products"):
            return {"id": "PROD1"}
        if path.endswith("/plans"):
            assert body["billing_cycles"][0]["pricing_scheme"]["fixed_price"] == {"value": "4.99", "currency_code": "GBP"}
            return {"id": "P-1"}
        if path.endswith("/subscriptions"):
            return {"id": "I-1", "links": [{"rel": "approve", "href": "https://paypal.test/sub"}]}
        if path.endswith("/cancel"):
            state[0] = "CANCELLED"
            return {}
        if "/transactions" in path:
            return {"transactions": [{"id": "T1", "status": "COMPLETED", "time": "2026-12-28T10:00:00Z", "amount_with_breakdown": {"gross_amount": {"value": "4.99", "currency_code": "GBP"}}}]}
        if "/webhooks/" in path:
            return {}
        return {"status": state[0]}
    monkeypatch.setattr(paypal, "call", call)
    monkeypatch.setattr(paypal, "webhook_genuine", lambda h, e: True)
    c = app.test_client()
    form = {"name": "Sam Kind", "email": "sam@kind.test"}
    assert _form(c, "/store/support", form, page="/store/support").location == "https://paypal.test/sub"
    with app.app_context():
        assert supporters._plan() == "P-1"
    assert sum(p.endswith("/plans") for _, p in calls) == 1                   # one plan, reused
    with app.app_context():
        token = Supporter.query.one().token
    n = len(_outbox(app))
    assert "Almost there" in c.get(f"/store/support/{token}/done?subscription_id=I-1").get_data(as_text=True)
    assert c.get(f"/store/support/{token}/done?subscription_id=I-2").status_code == 404
    state[0] = "ACTIVE"
    for _ in range(2):
        r = c.post("/api/v1/paypal/webhook", json={"event_type": "BILLING.SUBSCRIPTION.ACTIVATED", "resource": {"id": "I-1"}})
        assert r.json["result"] == "active"
    assert len(_outbox(app)) == n + 2                                         # one to Aaron, one thank-you
    with app.test_request_context():
        assert [e["pence"] for e in ledger.entries() if e["source"] == "Supporters"] == [499]
    assert "Sam Kind" in admin.get("/admin/store?show=supporters").get_data(as_text=True)
    assert _form(c, "/store/support/1/cancel", {}, page="/store/support").status_code == 404        # not without proving it's them
    _form(c, "/store/orders/code", {"email": "sam@kind.test"}, page="/store/orders")
    _form(c, "/store/orders/code", {"code": _code(app)}, page="/store/orders")
    assert "Cancel my subscription" in c.get("/store/orders").get_data(as_text=True)
    _form(c, "/store/support/1/cancel", {}, page="/store/orders")
    with app.app_context():
        assert Supporter.query.first().status == "cancelled"


def test_wrong_amount_and_refund(app, shop, admin):  # noqa: F811
    from models.store import StoreOrder
    from utils import ledger, store
    c = app.test_client()
    _add(c, "rat-pilots")
    page, _ = _pay(app, shop, c)
    with app.test_request_context():
        cap = StoreOrder.query.one().capture_id
        refund = {"event_type": "PAYMENT.CAPTURE.REFUNDED", "resource": {"amount": {"value": "4.99", "currency_code": "GBP"}, "links": [{"rel": "up", "href": "https://x/captures/" + cap}]}}
        assert store.webhook(refund) == "refunded" and store.webhook(refund) == "ignored"
        assert sum(e["pence"] for e in ledger.entries()) == 0
    assert c.get(page + "/rat-pilots.zip").status_code == 404 and "Refunded" in c.get(page).get_data(as_text=True)
    with app.test_request_context():
        from models import db
        o = StoreOrder(name="A", email="a@b.test", lines_json=StoreOrder.query.one().lines_json, total_pence=99, paypal_order="ORD-X")
        db.session.add(o)
        db.session.commit()
        assert store.settle(o, {"id": "C2", "status": "COMPLETED", "currency": "GBP", "pence": 1}) == "check" and not o.can_download


def test_webhook_finishes_an_order_when_the_tab_was_closed(app, shop, admin, monkeypatch):  # noqa: F811
    from models.store import StoreOrder
    from utils import paypal
    monkeypatch.setattr(paypal, "webhook_genuine", lambda h, e: True)
    c = app.test_client()
    _add(c, "rat-pilots")
    _form(c, "/store/basket", {"name": "Pat", "email": "pat@buyer.test", "terms_ok": "1", "download_ok": "1", "total": "499"}, page="/store/basket")
    with app.app_context():
        order = StoreOrder.query.one().paypal_order
    shop.pence = 499
    assert "Not paid yet" in c.get(f"/store/order/{_token(app)}").get_data(as_text=True)
    r = c.post("/api/v1/paypal/webhook", json={"event_type": "CHECKOUT.ORDER.APPROVED", "resource": {"id": order}})
    assert r.json["result"] == "paid" and c.get(f"/store/order/{_token(app)}/rat-pilots.zip").status_code == 200


def _token(app):  # noqa: F811
    from models.store import StoreOrder
    with app.app_context():
        return StoreOrder.query.one().token


def test_test_payments_are_not_money(app, shop, admin, monkeypatch):  # noqa: F811
    from utils import ledger
    monkeypatch.setenv("PAYPAL_MODE", "sandbox")
    _add(admin, "rat-pilots")
    _pay(app, shop, admin)
    with app.test_request_context():
        assert ledger.entries() == []
    assert "Test, no real money" in admin.get("/admin/store").get_data(as_text=True)


def test_editing_a_product(app, shop, admin):  # noqa: F811
    from utils import store
    url, c = "/admin/store/products/support-week", app.test_client()
    form = {"name": "A week of support", "summary": "Five days", "price": "700", "on_sale": "1"}
    _form(admin, url, form, page=url)
    assert "£700" in c.get("/store").get_data(as_text=True)
    _form(admin, url, {**form, "price": ""}, page=url)
    assert "£703.13" in c.get("/store/support-week").get_data(as_text=True)
    for bad in ("abc", "0", "-5", "NaN", "Infinity", "99999999"):
        assert _form(admin, url, {**form, "price": bad}, page=url).status_code == 200
    _form(admin, url, {**form, "on_sale": ""}, page=url)
    assert c.get("/store/support-week").status_code == 404
    with app.app_context():
        os.remove(store.zip_path("rat-pilots"))                               # no files on the server: not for sale
    assert c.get("/store/rat-pilots").status_code == 404 and "Files not uploaded" in admin.get("/admin/store?show=products").get_data(as_text=True)


def test_catalogue_matches_the_pictures(app):  # noqa: F811
    from utils import store
    for p in store.catalogue()["products"]:
        if p["kind"] == "bundle":
            assert 3 <= len(p["items"]) <= 7 and os.path.exists(f"static/media/store/{p['slug']}.webp"), p["slug"]
            assert all(os.path.exists(f"static/media/store/{p['slug']}/{n}.{x}") for n in range(len(p["items"])) for x in ("glb", "webp")), p["slug"]
        else:
            assert p["ask"] and ("price" in p) != ("hours" in p), p["slug"]


def test_deleting_a_job_takes_its_task(app, admin):  # noqa: F811
    from models import db
    from models.tasks import Task
    from models.work import Lead
    from utils.hapitech_account import get
    with app.app_context():
        lead = Lead(account_id=get().id, name="Test Ltd", title="Test", status="done")
        db.session.add_all([lead, Task(title="Test", lead=lead)])
        db.session.commit()
        db.session.delete(lead)
        db.session.commit()
        assert Task.query.count() == 0


def test_sandbox_invoice_button_is_only_for_aaron(app, admin, monkeypatch):  # noqa: F811
    from test_dashboard import _invoice
    FakePayPal(monkeypatch)
    monkeypatch.setenv("PAYPAL_MODE", "sandbox")
    _, token = _invoice(app)
    assert "/paypal" not in app.test_client().get(f"/i/{token}").get_data(as_text=True) and "/paypal" in admin.get(f"/i/{token}").get_data(as_text=True)


def test_vat_is_shown_only_with_a_vat_number(app, shop):  # noqa: F811
    from models import db
    from utils.hapitech_account import get
    c = app.test_client()
    assert "VAT" not in c.get("/store/rat-pilots").get_data(as_text=True)
    with app.app_context():
        get().vat_number = "GB123456789"
        db.session.commit()
    assert "Includes 20% VAT" in c.get("/store/rat-pilots").get_data(as_text=True)
    _add(c, "rat-pilots")
    page, _ = _pay(app, shop, c)
    html = c.get(page).get_data(as_text=True)
    assert "Includes £0.83 VAT at 20%" in html and "£4.99" in html            # inside the price, not on top
    assert "GB123456789" in _outbox(app)[-1]


def test_front_page_opens_on_the_models(app, shop):  # noqa: F811
    html = app.test_client().get("/store").get_data(as_text=True)
    assert html.index('href="#models"') < html.index('href="#web"') and html.index('id="models"') < html.index('id="web"')
    assert "From £1.99 a bundle" in html and "Woodland Foliage" not in html and "resell" not in html.lower()


def test_notes_on_assets(app, admin):  # noqa: F811
    from models import db
    from models.projects import Asset, Project
    with app.app_context():
        p = Project.query.first() or Project(slug="t", name="T")
        db.session.add(p)
        db.session.flush()
        a = Asset(ref="t:tree", home_id=p.id, name="Tree")
        db.session.add(a)
        db.session.commit()
        url = f"/admin/assets/{a.id}"
    _form(admin, url + "/note", {"note": "Redo in Meshy"}, page=url)
    assert "Redo in Meshy" in admin.get(url).get_data(as_text=True)
