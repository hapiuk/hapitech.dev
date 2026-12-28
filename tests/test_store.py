# tests/test_store.py — the public store, its PayPal checkout and Admin → Store.
import datetime as dt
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
        assert store.ensure_products() == 29 and store.ensure_products() == 0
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


def test_prices_follow_minimum_wage(app):  # noqa: F811
    from utils import store
    assert store.hourly(dt.date(2026, 12, 28)) == 1716 and store.hourly(dt.date(2027, 4, 1)) == 1783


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
    assert "Thank you" in html and "£1.98" in html and "rat-pilots.zip" in html
    r = app.test_client().get(page + "/rat-pilots.zip")                       # the link in the email works on any device
    assert r.data == b"PKrat-pilots" and "attachment" in r.headers["Content-Disposition"]
    assert c.get(page + "/base-defences.zip").status_code == 404              # not bought
    assert "It's empty" in c.get("/store/basket").get_data(as_text=True)
    c.get(back)                                                               # refreshing the return page charges and emails once
    assert shop.captures == 1 and len(_outbox(app)) == n + 2
    with app.test_request_context():
        o = StoreOrder.query.one()
        assert (o.status, o.total_pence, o.downloads, o.kind_label) == ("done", 198, 1, "3D models")
        assert [e["pence"] for e in ledger.entries() if e["source"] == "Store"] == [198]
    assert "Nothing to do" in admin.get("/admin/store").get_data(as_text=True)


def test_service_order_shows_its_answers(app, shop, admin):  # noqa: F811
    c = app.test_client()
    _add(c, "support-hour", qty="3")
    base = {"name": "Pat", "email": "pat@buyer.test", "terms_ok": "1", "total": "5148"}
    good = {"support-hour.work": "Wi-Fi keeps\ndropping <b>", "support-hour.where": "On site", "support-hour.phone": "07700 900111", "support-hour.start": "2027-01-11"}
    for bad, says in (({}, "please fill in"), ({**good, "support-hour.where": "Moon"}, "please fill in"), ({**good, "email": "nope"}, "working email"),
                      ({**good, "terms_ok": ""}, "agree to the terms"), ({**good, "total": "1"}, "has changed")):
        r = _form(c, "/store/basket", {**base, **bad}, page="/store/basket")
        assert r.status_code == 200 and says in r.get_data(as_text=True)
    assert not shop.made
    _pay(app, shop, c, start_now="1", **good)
    page = admin.get("/admin/store").get_data(as_text=True)
    assert all(x in page for x in ("Wi-Fi keeps\ndropping &lt;b&gt;", "On site", "11 January 2027", "£51.48", "start straight away", "Service")) and "waiting for you" in admin.get("/admin/").get_data(as_text=True)
    _form(admin, "/admin/store/orders/1", {"status": "doing"}, page="/admin/store")
    _form(admin, "/admin/store/orders/1", {"status": "done"}, page="/admin/store")
    assert "Nothing to do" in admin.get("/admin/store").get_data(as_text=True) and "Reopen" in admin.get("/admin/store?show=done").get_data(as_text=True)


def test_wrong_amount_and_refund(app, shop, admin):  # noqa: F811
    from models.store import StoreOrder
    from utils import ledger, store
    c = app.test_client()
    _add(c, "rat-pilots")
    page, _ = _pay(app, shop, c)
    with app.test_request_context():
        cap = StoreOrder.query.one().capture_id
        refund = {"event_type": "PAYMENT.CAPTURE.REFUNDED", "resource": {"amount": {"value": "0.99", "currency_code": "GBP"}, "links": [{"rel": "up", "href": "https://x/captures/" + cap}]}}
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
    _form(c, "/store/basket", {"name": "Pat", "email": "pat@buyer.test", "terms_ok": "1", "download_ok": "1", "total": "99"}, page="/store/basket")
    with app.app_context():
        order = StoreOrder.query.one().paypal_order
    shop.pence = 99
    assert "Not paid yet" in c.get(f"/store/order/{_token(app)}").get_data(as_text=True)
    r = c.post("/api/v1/paypal/webhook", json={"event_type": "CHECKOUT.ORDER.APPROVED", "resource": {"id": order}})
    assert r.json["result"] == "done" and c.get(f"/store/order/{_token(app)}/rat-pilots.zip").status_code == 200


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
    assert "Test, no real money" in admin.get("/admin/store?show=all").get_data(as_text=True)


def test_editing_a_product(app, shop, admin):  # noqa: F811
    from utils import store
    url, c = "/admin/store/products/support-week", app.test_client()
    form = {"name": "A week of support", "summary": "Five days", "price": "700", "on_sale": "1"}
    _form(admin, url, form, page=url)
    assert "£700" in c.get("/store").get_data(as_text=True)
    _form(admin, url, {**form, "price": ""}, page=url)
    assert "£643.50" in c.get("/store/support-week").get_data(as_text=True)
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
