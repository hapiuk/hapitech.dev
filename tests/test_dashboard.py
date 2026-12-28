# tests/test_dashboard.py — Aaron's dashboard: Projects, Asset Register, Rig studio, Kindred orders, Money and PayPal.
import datetime as dt
import json
import re

import pytest

from test_platform import _form, _login, _outbox, app  # noqa: F401  (app is the shared fixture)


@pytest.fixture()
def admin(app):  # noqa: F811
    from utils.assets import ensure_projects
    with app.app_context():
        assert ensure_projects() == 4 and ensure_projects() == 0
    c = app.test_client()
    _login(c, "admin@test")
    return c


def _invoice(app, slug="hapitech", status="sent", price=120, for_client=None):  # noqa: F811
    from models import db
    from models.core import Account
    from models.work import Invoice, Lead
    from utils.hapitech_account import get
    with app.app_context():
        acc = get() if slug == "hapitech" else Account.query.filter_by(slug=slug).first()
        other = Account.query.filter_by(slug=for_client).first() if for_client else None
        lead = Lead(account_id=acc.id, name="Pat Payer", email="pat@test", title="New website", for_account_id=other.id if other else None)
        db.session.add(lead)
        db.session.flush()
        n = Invoice.query.filter_by(account_id=acc.id).count() + 1
        inv = Invoice(account_id=acc.id, lead_id=lead.id, number=f"INV-{n:04d}", status=status, sent_at=dt.datetime.utcnow(),
                      paid_at=dt.datetime.utcnow() if status == "paid" else None, items=json.dumps([{"desc": "Website", "qty": 1, "price": price}]))
        db.session.add(inv)
        db.session.commit()
        assert round(inv.totals[2] * 100) == price * 100
        return inv.id, inv.token


# ---------------------------------------------------------------- access

def test_every_new_page_is_admin_only(app, admin):  # noqa: F811
    owner = app.test_client()
    _login(owner, "roland@test")
    for path in ("money", "orders", "projects", "projects/new", "projects/kindred", "projects/kindred/edit", "assets", "rigs"):
        assert admin.get(f"/admin/{path}").status_code == 200, path
        assert owner.get(f"/admin/{path}").status_code == 403, path
        assert app.test_client().get(f"/admin/{path}").status_code == 302, path
    page = owner.get("/portal/").get_data(as_text=True)
    assert "admin.css" not in page and "Asset Register" not in page and "Kindred" not in page
    assert "admin.css" in admin.get("/admin/").get_data(as_text=True)


# ---------------------------------------------------------------- PayPal on invoices

class FakePayPal:
    def __init__(self, monkeypatch):
        from utils import paypal
        self.made, self.pence, self.currency, self.captures = [], None, "GBP", 0
        for k, v in dict(PAYPAL_CLIENT_ID="id", PAYPAL_SECRET="secret", PAYPAL_WEBHOOK_ID="wh", PAYPAL_MODE="live").items():
            monkeypatch.setenv(k, v)
        monkeypatch.setattr(paypal, "create_order", self.create)
        monkeypatch.setattr(paypal, "capture", self.capture)

    def create(self, pence, custom_id, *a, **kw):
        self.made.append(pence)
        n = len(self.made)
        return f"ORDER{n}", f"https://paypal.test/{n}"

    def capture(self, order_id):
        self.captures += 1
        n = int(order_id[5:])
        return {"id": f"CAP{n}", "status": "COMPLETED", "currency": self.currency, "pence": self.pence or self.made[n - 1]}


def _pay(c, token):
    r = _form(c, f"/i/{token}/paypal", {})
    assert r.status_code == 302 and r.location.startswith("https://paypal.test/")
    return "ORDER" + r.location.rsplit("/", 1)[1]


def _status(app, iid):  # noqa: F811
    from models import db
    from models.work import Invoice
    with app.app_context():
        return db.session.get(Invoice, iid).status


def test_no_button_without_keys_or_on_client_invoices(app, monkeypatch):  # noqa: F811
    c = app.test_client()
    _, ours = _invoice(app)
    assert "/paypal" not in c.get(f"/i/{ours}").get_data(as_text=True)
    assert _form(c, f"/i/{ours}/paypal", {}).status_code == 404
    FakePayPal(monkeypatch)
    assert f"/i/{ours}/paypal" in c.get(f"/i/{ours}").get_data(as_text=True)
    _, theirs = _invoice(app, "rolands")
    assert "/paypal" not in c.get(f"/i/{theirs}").get_data(as_text=True)
    assert _form(c, f"/i/{theirs}/paypal", {}).status_code == 404


def test_paypal_pays_once(app, admin, monkeypatch):  # noqa: F811
    pp, c = FakePayPal(monkeypatch), app.test_client()
    iid, token = _invoice(app, for_client="rolands")
    order = _pay(c, token)
    assert _status(app, iid) == "sent"                                      # starting is not paying
    assert c.get(f"/i/{token}/paypal/return?token=OTHER").status_code == 404
    for _ in range(2):
        assert c.get(f"/i/{token}/paypal/return?token={order}").status_code == 302
    assert _status(app, iid) == "paid" and pp.captures == 1
    page = admin.get("/admin/money").get_data(as_text=True)
    assert page.count("Invoice INV-0001") == 1 and "PayPal" in page          # not doubled by the client's Money tab copy
    with app.app_context(), app.test_request_context():
        from utils import ledger
        assert ledger.total(ledger.entries()) == 12000


@pytest.mark.parametrize("why", ["amount", "currency", "already"])
def test_odd_payments_are_flagged_not_settled(app, admin, monkeypatch, why):  # noqa: F811
    pp, c = FakePayPal(monkeypatch), app.test_client()
    iid, token = _invoice(app)
    order = _pay(c, token)
    if why == "amount":
        pp.pence = 100
    elif why == "currency":
        pp.currency = "USD"
    else:
        c.get(f"/i/{token}/paypal/return?token={_pay(c, token)}")
    c.get(f"/i/{token}/paypal/return?token={order}")
    assert _status(app, iid) == ("paid" if why == "already" else "sent")
    assert "Check a PayPal payment" in admin.get("/admin/money").get_data(as_text=True)
    _form(admin, "/admin/money/paypal/1/sorted", {}, page="/admin/money")
    assert "Check a PayPal payment" not in admin.get("/admin/money").get_data(as_text=True)


def test_webhook(app, admin, monkeypatch):  # noqa: F811
    from utils import paypal
    FakePayPal(monkeypatch)
    c = app.test_client()
    iid, token = _invoice(app)
    order = _pay(c, token)
    event = {"event_type": "CHECKOUT.ORDER.APPROVED", "resource": {"id": order}}
    monkeypatch.setattr(paypal, "webhook_genuine", lambda h, e: False)
    assert c.post("/api/v1/paypal/webhook", json=event).status_code == 400 and _status(app, iid) == "sent"
    monkeypatch.setattr(paypal, "webhook_genuine", lambda h, e: True)
    kindred = {"event_type": "CHECKOUT.ORDER.APPROVED", "resource": {"id": "SOMEONE-ELSES"}}
    assert c.post("/api/v1/paypal/webhook", json=kindred).json["result"] == "ignored"
    assert c.post("/api/v1/paypal/webhook", json=event).json["result"] == "paid" and _status(app, iid) == "paid"
    back = {"event_type": "PAYMENT.CAPTURE.REFUNDED", "resource": {"amount": {"value": "120.00"}, "links": [{"rel": "up", "href": "https://x/CAP1"}]}}
    assert c.post("/api/v1/paypal/webhook", json=back).json["result"] == "refunded"
    with app.app_context(), app.test_request_context():
        from utils import ledger
        rows = ledger.entries()
        assert sorted(r["pence"] for r in rows) == [-12000, 12000] and ledger.total(rows) == 0
    monkeypatch.delenv("PAYPAL_WEBHOOK_ID")
    assert c.post("/api/v1/paypal/webhook", json=event).status_code == 404


# ---------------------------------------------------------------- Kindred

def _order(**kw):
    return dict(dict(id="a" * 16, email="cat@test", name="Tibbles", kind="New cat", status="Review", created=1798000000, price_pence=1999,
                     paid_pence=1999, paid_at=1798000100, refunded_at=None, voucher=None, capture="CAPK", test=False), **kw)


def test_kindred_orders(app, admin, monkeypatch):  # noqa: F811
    from utils import kindred
    assert "Not connected yet" in admin.get("/admin/orders").get_data(as_text=True)
    monkeypatch.setenv("KINDRED_DASHBOARD_KEY", "k" * 40)
    shop, calls = [_order(), _order(id="b" * 16, name="Momo", status="Awaiting payment", paid_pence=None, paid_at=None, capture=None)], []

    def call(path, body=None):
        calls.append((path, body))
        if body:
            if body["id"] != "a" * 16:
                raise kindred.KindredError("Expected status: Review.")
            shop[0].update(status="Refunded", refunded_at=1798000200)
        return {"orders": [dict(o) for o in shop]}
    monkeypatch.setattr(kindred, "_call", call)
    page = admin.get("/admin/orders").get_data(as_text=True)
    assert "Tibbles" in page and "Momo" in page and "Decline and refund" in page
    assert "1 Kindred order to review" in admin.get("/admin/").get_data(as_text=True)
    admin.get("/admin/orders")
    assert len(calls) == 1                                                  # not asked again within a minute
    assert _form(admin, "/admin/orders/1/explode", {}, page="/admin/orders").status_code == 404
    page = _form(admin, "/admin/orders/2/accept", {}, page="/admin/orders", follow_redirects=True).get_data(as_text=True)
    assert "Expected status: Review." in page
    page = _form(admin, "/admin/orders/1/refund", {}, page="/admin/orders", follow_redirects=True).get_data(as_text=True)
    assert "declined and refunded" in page and calls[-2] == ("orders/refund", {"id": "a" * 16})
    with app.app_context(), app.test_request_context():
        from utils import ledger
        rows = ledger.entries()
        assert {r["source"] for r in rows} == {"Kindred"} and ledger.total(rows) == 0

    def down(path, body=None):
        raise kindred.KindredError("Couldn't reach Kindred just now.")
    monkeypatch.setattr(kindred, "_call", down)
    _form(admin, "/admin/orders/refresh", {}, page="/admin/orders")
    page = admin.get("/admin/orders?show=all").get_data(as_text=True)
    assert "reach Kindred just now" in page and "Momo" in page               # the last good copy stays


def test_money_csv_is_safe_to_open(app, admin):  # noqa: F811
    from models import db
    from models.projects import Project, ShopOrder
    with app.app_context():
        db.session.add(ShopOrder(project_id=Project.query.filter_by(slug="kindred").one().id, external_id="x", title="t", status="Accepted",
                                 customer="=HYPERLINK(1)", paid_pence=500, paid_at=dt.datetime.utcnow()))
        db.session.commit()
    text = admin.get("/admin/money?format=csv").get_data(as_text=True)
    assert "'=HYPERLINK(1)" in text and "5.00" in text


# ---------------------------------------------------------------- assets

GLB, PNG = "a" * 32 + ".glb", "b" * 32 + ".png"


def _manifest(*names):
    return {"version": 1, "projects": ["kindred", "verminfront"], "assets": [
        dict(id=f"verminfront:{n}", project="verminfront", name=n.title(), category="characters", status="complete", tags=["rat"],
             prompts=[{"label": "Main", "text": "<script>x</script>"}], notes=["n"], thumb=0,
             files=[dict(label="Pic", path=f"art/{n}.png", kind="image", mime="image/png", size=5, store=PNG),
                    dict(label="Model", path=f"art/{n}.glb", kind="model", mime="", size=9, store=GLB),
                    dict(label="Bad", path="x", kind="other", mime="", size=1, store="../../etc/passwd")]) for n in names]}


@pytest.fixture()
def register(app, admin, tmp_path):  # noqa: F811
    from utils.assets import load
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / GLB).write_bytes(b"glTF-body")
    (tmp_path / "assets" / PNG).write_bytes(b"image")
    with app.app_context():
        assert load(_manifest("rat", "cat")) == {"added": 2, "updated": 0, "retired": 0}
    return admin


def test_asset_register(app, register, tmp_path):  # noqa: F811
    from utils.assets import load
    extra = [dict(id="verminfront:fuel", project="verminfront", name="Fuel", category="icons", status="complete", files=[dict(label="i", path="i.png", kind="image", size=5, store="c" * 32 + ".png")]),
             dict(id="verminfront:plan", project="verminfront", name="Only planned", category="props", status="prompt", files=[]),
             dict(id="verminfront:song", project="verminfront", name="Song", category="audio", status="complete", files=[dict(label="s", path="s.mp3", kind="audio", size=5, store="d" * 32 + ".mp3")])]
    with app.app_context():
        load({**_manifest("rat", "cat"), "assets": _manifest("rat", "cat")["assets"] + extra})
    page = register.get("/admin/assets?q=rat").get_data(as_text=True)
    assert "Rat" in page and "/admin/assets/1/rig/1" in page and "/admin/assets/1/file/0" in page       # no drawn picture yet: its art
    (tmp_path / "assets" / ("a" * 32 + ".webp")).write_bytes(b"drawn")
    assert "/admin/assets/1/preview/1" in register.get("/admin/assets").get_data(as_text=True)
    assert register.get("/admin/assets/1/preview/1").data == b"drawn" and register.get("/admin/assets/1/preview/0").status_code == 404
    every = "".join(register.get(f"/admin/assets?kind={k}").get_data(as_text=True) for k in ("models", "icons", "art"))
    assert "Fuel" in every and "Only planned" not in every and "Song" not in every
    assert "Nothing here" in register.get("/admin/assets?project=kindred").get_data(as_text=True)
    page = register.get("/admin/assets/1").get_data(as_text=True)
    assert "&lt;script&gt;x" in page and "Open in 3D" in page
    _form(register, "/admin/assets/1/projects", {"project": "1"}, page="/admin/assets/1")
    assert "Rat" in register.get("/admin/assets?project=kindred").get_data(as_text=True)
    with app.app_context():                                                 # a later sync keeps the assignment, retires what's gone
        assert load(_manifest("rat")) == {"added": 0, "updated": 1, "retired": 4}
        with pytest.raises(ValueError):
            load({"version": 1, "projects": ["nope"], "assets": [{}]})
    assert "Rat" in register.get("/admin/assets?project=kindred").get_data(as_text=True)
    assert "Fuel" not in register.get("/admin/assets?kind=icons").get_data(as_text=True)


def test_one_tile_when_a_model_is_marked_use_this_one(app, register):  # noqa: F811
    from utils.assets import load
    files = [dict(label=label, path=f"{n}.glb", kind="model", size=5, store=str(n) * 32 + ".glb") for n, label in enumerate(("Source", "Finished (use this one)", "Base"))]
    with app.app_context():
        load({"version": 1, "projects": ["verminfront"], "assets": [dict(id="verminfront:minka", project="verminfront", name="Minka", category="characters", status="complete", files=files)]})
    page = register.get("/admin/assets?q=minka").get_data(as_text=True)
    assert page.count("/rig/1") and "/rig/0" not in page and "/rig/2" not in page


def test_versions_turnarounds_and_shared_assets(app, register):  # noqa: F811
    from models.projects import Asset
    from utils.assets import load
    f = lambda label, path, kind, c: dict(label=label, path=path, kind=kind, size=5, store=c * 32 + "." + path.rsplit(".", 1)[-1])  # noqa: E731
    files = [f("Portrait", "p.png", "image", "1"), f("Turnaround sheet", "t.png", "image", "2"), f("First version", "old/model.glb", "model", "3"),
             f("Finished model (use this one)", "public/pets/minka/model.glb", "model", "4"), f("Settings", "public/pets/minka/pet.json", "doc", "5")]
    cat = dict(id="kindred:minka", project="kindred", name="Minka", category="characters", status="complete", files=files, usedIn=["verminfront"])
    with app.app_context():
        load({"version": 1, "projects": ["kindred"], "assets": [cat]})
        a = Asset.query.filter_by(ref="kindred:minka").one()
        aid = a.id
        assert a.versions == [(3, "Latest: Finished model"), (2, "First version")] and [i for i, _ in a.pictures] == [1, 0]
        assert a.cat_settings(3) == 4 and a.cat_settings(2) is None
    for project in ("kindred", "verminfront"):
        assert f"/admin/assets/{aid}/rig/3" in register.get(f"/admin/assets?project={project}&q=minka").get_data(as_text=True)
    page = register.get(f"/admin/assets/{aid}/rig/3").get_data(as_text=True)
    assert "cat.bundle.js" in page and f'data-cat="/admin/assets/{aid}/file/4"' in page and "Latest: Finished model" in page
    assert page.index(f"/admin/assets/{aid}/file/1") < page.index(f"/admin/assets/{aid}/file/0")          # the turnaround comes first
    assert "rig.bundle.js" in register.get(f"/admin/assets/{aid}/rig/2").get_data(as_text=True)


def test_asset_files_are_private(app, register):  # noqa: F811
    r = register.get("/admin/assets/1/file/1", headers={"Range": "bytes=0-3"})
    assert r.status_code == 206 and r.data == b"glTF" and "private" in r.headers["Cache-Control"]
    assert register.get("/admin/assets/1/file/2").status_code == 404         # the bad path was never stored
    owner = app.test_client()
    _login(owner, "roland@test")
    assert owner.get("/admin/assets/1/file/1").status_code == 403 and app.test_client().get("/admin/assets/1/file/1").status_code == 302


def test_rig_edits(app, register):  # noqa: F811
    page = register.get("/admin/assets/1/rig/1").get_data(as_text=True)
    tok = re.search(r'name="csrf-token" content="([^"]+)"', page).group(1)

    def save(body):
        return register.post("/admin/assets/1/rig/1/save", json=body, headers={"X-CSRF-Token": tok})
    assert register.post("/admin/assets/1/rig/1/save", json={}).status_code == 400
    assert save({"name": "", "ops": [{}]}).status_code == 400 and save({"name": "x", "ops": []}).status_code == 400
    assert save({"name": "x", "ops": [{"op": "key"}] * 401}).status_code == 400
    ops = [{"op": "split", "bone": "a", "child": "b", "name": "</script>"}]
    assert save({"name": "Spine", "ops": ops}).json["id"] == save({"name": "Spine", "ops": ops * 2}).json["id"]
    assert '"</script>"' not in register.get("/admin/assets/1/rig/1").get_data(as_text=True)
    assert register.get("/admin/rigs/1/steps.json").json["ops"] == ops * 2
    assert "Spine" in register.get("/admin/rigs").get_data(as_text=True)
    _form(register, "/admin/rigs/1/delete", {}, page="/admin/rigs")
    assert register.get("/admin/rigs/1/steps.json").status_code == 404


def test_projects(app, admin):  # noqa: F811
    good = {"name": "Side thing", "status": "building", "colour": "#123456", "url": "https://x.test", "next_step": "Do it"}
    for bad in ({"name": ""}, {"url": "javascript:alert(1)"}, {"colour": "red;}"}, {"status": "zzz"}, {"name": "Kindred"}):
        assert _form(admin, "/admin/projects/new", {**good, **bad}, page="/admin/projects/new").status_code == 200
    assert _form(admin, "/admin/projects/new", good, page="/admin/projects/new").location.endswith("/admin/projects/side-thing")
    assert "Do it" in admin.get("/admin/projects/side-thing").get_data(as_text=True)


def test_showcase(app, admin):  # noqa: F811
    from models.projects import Project
    home = app.test_client().get("/").get_data(as_text=True)
    assert all(x in home for x in ("Kindred", "VerminFront", "FarmSense", "HapiTech Reviews", "Roland", 'href="/lab"')) and "Being built" in home
    assert "verminfront.online" not in home and 'href="/kindred/"' in home              # no link to something visitors can't open
    from PIL import Image
    import io
    buf = io.BytesIO()
    Image.new("RGB", (40, 30)).save(buf, "PNG")
    form = {"name": "VerminFront", "status": "building", "colour": "#199e70", "summary": "Rats", "tag": "Game"}
    _form(admin, "/admin/projects/verminfront/edit", {**form, "on_site": "1", "picture": (io.BytesIO(buf.getvalue()), "p.png")}, page="/admin/projects/verminfront/edit", content_type="multipart/form-data")
    with app.app_context():
        pic = Project.query.filter_by(slug="verminfront").one().picture
    assert pic.startswith("hapitech/project-") and pic in app.test_client().get("/").get_data(as_text=True)
    _form(admin, "/admin/projects/verminfront/edit", form, page="/admin/projects/verminfront/edit")
    assert "VerminFront" not in app.test_client().get("/").get_data(as_text=True)


# ---------------------------------------------------------------- tasks and checks

def test_tasks_for_projects_and_checks(app, admin):  # noqa: F811
    from models import db
    from models.tasks import Task, add_from_list
    rows = [dict(key="a", title="Look at the assets", check=True, url="/admin/assets", note="See **this**"), dict(key="b", title="Add a key", project="kindred", remind_on="2020-01-01")]
    with app.app_context():
        assert add_from_list(rows) == 2 and add_from_list(rows) == 0
        db.session.commit()
    page = admin.get("/admin/tasks").get_data(as_text=True)
    assert page.index("Add a key") < page.index("Look at the assets")
    only = admin.get("/admin/tasks?show=check").get_data(as_text=True)
    assert "Look at the assets" in only and "Add a key" not in only
    assert "Add a key" in admin.get("/admin/tasks?for=project:kindred").get_data(as_text=True) and "Add a key" in admin.get("/admin/projects/kindred").get_data(as_text=True)
    page = admin.get("/admin/tasks/2").get_data(as_text=True)
    assert 'href="/admin/assets" target' in page and "Looks good" in page
    _form(admin, "/admin/tasks/2", {"action": "status", "status": "done"}, page="/admin/tasks/2")
    _form(admin, "/admin/tasks/1", {"action": "save", "title": "Add a key", "for": "project:verminfront", "url": "javascript:alert(1)", "status": "todo"}, page="/admin/tasks/1")
    with app.app_context():
        assert db.session.get(Task, 2).status == "done" and add_from_list(rows) == 0
        t = db.session.get(Task, 1)
        assert t.tag == "VerminFront" and t.url is None and not t.is_check


def test_task_files_are_ready_to_load(app, admin):  # noqa: F811
    import glob
    from models.tasks import add_from_list
    with app.app_context():
        for p in glob.glob("docs/tasks/*.json"):
            rows = json.load(open(p, encoding="utf-8"))
            assert add_from_list(rows) == len(rows) == len({r["key"] for r in rows})
            assert all(r.get("note") and len(r["title"]) <= 90 and (not r.get("check") or r.get("url")) for r in rows)


# ---------------------------------------------------------------- the review add-on

def test_addon(app, admin, tmp_path):  # noqa: F811
    import io
    import zipfile
    assert "Install add-on" in admin.get("/admin/").get_data(as_text=True)
    z = zipfile.ZipFile(io.BytesIO(admin.get("/admin/addon/hapitech-reviews.zip").data))
    m = json.loads(z.read("manifest.json"))
    assert set(z.namelist()) == {"manifest.json", "bg.js", "dash.js", "reviews-tab.js", "icon.png", "google.js", "facebook.js"}
    assert m["content_scripts"][0]["matches"] == ["http://localhost/admin*"] and z.read("google.js").startswith(b'window.__HT_BASE = "http://localhost"')
    assert admin.get("/admin/addon/hapitech-reviews.xpi").status_code == 404

    def xpi(signed=True, ident=None):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as out:
            m["browser_specific_settings"]["gecko"]["id"] = ident or m["browser_specific_settings"]["gecko"]["id"]
            out.writestr("manifest.json", json.dumps(m))
            if signed:
                out.writestr("META-INF/mozilla.rsa", "x")
        return {"file": (io.BytesIO(buf.getvalue()), "a.xpi")}

    def send(data):
        return _form(admin, "/admin/addon", data, page="/admin/addon", content_type="multipart/form-data", follow_redirects=True).get_data(as_text=True)
    path = tmp_path / "addon" / "hapitech-reviews.xpi"
    assert "isn&#39;t an add-on file" in send({"file": (io.BytesIO(b"hello"), "a.xpi")}) and "Choose the .xpi" in send(xpi(signed=False)) and not path.exists()
    assert "works in one click" in send(xpi())
    r = admin.get("/admin/addon/hapitech-reviews.xpi")
    assert r.mimetype == "application/x-xpinstall" and "/admin/addon/hapitech-reviews.xpi" in admin.get("/admin/").get_data(as_text=True)
    assert "Choose the .xpi" in send(xpi(ident="{other}"))


# ---------------------------------------------------------------- Contact customers

def test_write_to_customers(app, admin):  # noqa: F811
    from models.projects import SentEmail
    page = admin.get("/admin/updates?to=rayg").get_data(as_text=True)
    assert 'name="to" value="rayg"' in page and "roland@test" not in page          # the page doesn't carry the whole address list
    people = lambda q: [p["v"] for p in admin.get(f"/admin/updates/people?{q}").json["people"]]
    assert people("q=ray") == ["rayg"] and set(people("all=1")) == {"rolands", "rayg"} and people("q=zzz") == []
    assert app.test_client().get("/admin/updates/people?q=ray").status_code == 302
    body = {"kind": "message", "subject": "Small update", "body": "Hi {name},\n\n- One **bold** thing\n\n<b>raw</b>", "to": ["rolands", "rayg", "Sue <sue@else.test>"]}
    d = _form(admin, "/admin/updates/preview", body, page="/admin/updates").json
    assert d["count"] == 3 and "Hi Roland" in d["html"] and "<strong>bold</strong>" in d["html"] and "<b>raw</b>" not in d["html"]
    n = len(_outbox(app))
    for bad in ({"subject": ""}, {"to": []}, {"to": ["rayg", "nope"]}, {"body": "On [date]"}):
        assert _form(admin, "/admin/updates", {**body, **bad, "action": "send"}, page="/admin/updates").status_code == 200
    assert len(_outbox(app)) == n
    _form(admin, "/admin/updates", {**body, "action": "test"}, page="/admin/updates")
    assert len(_outbox(app)) == n + 1
    assert _form(admin, "/admin/updates", {**body, "action": "send"}, page="/admin/updates").status_code == 302
    out = _outbox(app)[n + 1:]
    assert len(out) == 3 and all(any(x in m for m in out) for x in ("Hi Roland,", "Hi Ray,", "Hi Sue,"))
    with app.app_context():
        batch = SentEmail.query.first().batch
        assert SentEmail.query.filter_by(batch=batch, error=None).count() == 3
    assert "sue@else.test" in admin.get("/admin/updates?show=sent").get_data(as_text=True)
    assert "One **bold** thing" in admin.get(f"/admin/updates?again={batch}").get_data(as_text=True)


def test_one_refused_address_does_not_stop_the_rest(app, admin, monkeypatch):  # noqa: F811
    from utils import updates
    real = updates.send

    def send(who, sec, to=None, **kw):
        if to == "ray@test":
            raise OSError("550 no such user")
        return real(who, sec, to=to, **kw)
    monkeypatch.setattr(updates, "send", send)
    page = _form(admin, "/admin/updates", {"kind": "message", "subject": "S", "body": "B", "to": ["rayg", "rolands"], "action": "send"},
                 page="/admin/updates", follow_redirects=True).get_data(as_text=True)
    assert "Not sent to Ray G" in page and "Some not sent" in page and "Sent to Roland" in page and "550" not in page


@pytest.mark.parametrize("friends,features", [(True, "all"), (False, "reviews")])
def test_invite_to_dashboard(app, admin, friends, features):  # noqa: F811
    from models.core import Account, User
    new = {"business": "Smith Plumbing", "contact_name": "Dave Smith", "email": "Dave@Smith.test", "domain": "https://smithplumbing.co.uk/",
           "features": features}
    assert _form(admin, "/admin/updates/new", new, page="/admin/updates").status_code == 302
    page = admin.get("/admin/updates?show=invite").get_data(as_text=True)
    assert "Hi Dave" in page and "come in automatically" not in page
    send = {"kind": "invite", "client": "smith-plumbing", **({"friends": "1"} if friends else {})}
    _form(admin, "/admin/updates", {**send, "action": "test"}, page="/admin/updates")
    with app.app_context():                                                 # a test switches nothing on
        assert not User.query.filter_by(email="dave@smith.test").first().is_active_flag
    _form(admin, "/admin/updates", {**send, "action": "send"}, page="/admin/updates")
    with app.app_context():
        a = Account.query.filter_by(slug="smith-plumbing").first()
        assert a.domain == "smithplumbing.co.uk" and User.query.filter_by(email="dave@smith.test").first().is_active_flag
        assert (a.addon().status == "friends") is friends and a.has_feature("jobs") is (features == "all")
    assert "dave@smith.test" in _outbox(app)[-1] and "[[" not in _outbox(app)[-1]
    _form(admin, "/admin/updates/new", {**new, "business": "Other"}, page="/admin/updates")
    with app.app_context():
        assert not Account.query.filter_by(name="Other").first()


# ---------------------------------------------------------------- collecting reviews (no Google API)

def test_reviews_due_for_collection(app, admin):  # noqa: F811
    from models import db
    from models.core import Account
    from utils import review_collect
    from utils.review_import import import_file
    data = {"format": "hapitech-reviews/1", "source": "google", "items": [], "reviews": []}
    with app.app_context():
        a = Account.query.filter_by(slug="rolands").first()
        a.google_maps_url, a.facebook_url = "https://maps.example/r", "https://facebook.com/rolands"
        db.session.commit()
        assert [(p["source"], p["stale"]) for p in review_collect.pages()] == [("google", True), ("facebook", True)]
        import_file(a, data, photos=False, dry_run=True)
        db.session.rollback()
        assert review_collect.pages()[0]["stale"]                            # just checking doesn't count
    assert "Collect new reviews for Roland" in admin.get("/admin/").get_data(as_text=True)
    with app.app_context():
        import_file(Account.query.filter_by(slug="rolands").first(), data, photos=False)
        db.session.commit()
        assert [p["stale"] for p in review_collect.pages()] == [False, True]
    page = admin.get("/admin/reviews/import").get_data(as_text=True)
    assert "https://maps.example/r" in page and "https://facebook.com/rolands/reviews" in page and "Never" in page
    assert "Waiting on Google" not in admin.get("/admin/reviews/new").get_data(as_text=True)
    page = admin.get("/admin/clients/rolands?tab=reviews").get_data(as_text=True)
    assert 'data-scan="google"' in page and 'data-scan="facebook"' in page and "/admin/addon" in page
    assert "Scan reviews" in admin.get("/admin/clients/rolands").get_data(as_text=True)


def test_twice_daily_count_check(app, monkeypatch):  # noqa: F811
    from models import db
    from models.core import Account, SystemState
    from utils import review_collect, review_count
    url = "https://www.google.com/maps/place/Rolands+Handyman/@52.0,-6.3,6z/data=!3m8!1s0x6f434671a5700b47:0x2c335157677462ec!8m2!3d52.549!4d-1.981"
    cid = 0x2c335157677462ec
    assert review_count.place(url) == ("Rolands Handyman", cid, 52.549, -1.981) and review_count.place("https://google.com/search?q=x") is None
    calls, answer = [], {"n": 70, "cid": cid}

    def search(name, lat, lng):
        calls.append(name)
        return [{"googleMapsUri": "https://maps.google.com/?cid=1", "userRatingCount": 999},
                {"googleMapsUri": f"https://maps.google.com/?cid={answer['cid']}&g=x", "userRatingCount": answer["n"]}]
    monkeypatch.setattr(review_count, "_search", search)
    with app.test_request_context("/"):
        a = Account.query.filter_by(slug="rolands").first()
        a.google_maps_url, a.google_count = url, 70
        db.session.commit()
        n = len(_outbox(app))
        monkeypatch.delenv("GOOGLE_PLACES_KEY", raising=False)
        assert review_count.run(force=True) == [] and not calls              # off without a key
        monkeypatch.setenv("GOOGLE_PLACES_KEY", "k")
        assert review_count.run() == [] and len(calls) == 1                  # same number: nothing to say
        assert review_count.run() == [] and len(calls) == 1                  # not due again for 12 hours
        answer["n"] = 72
        assert review_count.run(force=True) == ["Rolands"] or review_count.is_new(a)
        assert review_count.is_new(a) and len(_outbox(app)) == n + 1
        assert review_count.run(force=True) == [] and len(_outbox(app)) == n + 1      # told once
        assert review_collect.pages(only=a)[0]["new"]
        assert "72" not in [s.value for s in SystemState.query]              # Google's number isn't kept
        review_collect.mark(a, "google")
        assert not review_count.is_new(a)
        answer["cid"] = 5
        assert review_count.run(force=True) == [] and "didn't return" in review_count.status()[1]

        def broken(*_):
            raise review_count.CountError("Google couldn't be reached.")
        monkeypatch.setattr(review_count, "_search", broken)
        assert review_count.run(force=True) == [] and "reached" in review_count.status()[1]


def test_kindred_pays_through_hapitech(app, admin, monkeypatch):  # noqa: F811
    from utils import kindred, ledger, paypal
    c, key, calls = app.test_client(), {"Authorization": "Bearer " + "k" * 40}, []
    url, oid = "/api/v1/kindred/pay/", "a" * 16
    assert c.get(url + "config", headers=key).status_code == 404                # off until the key is set
    monkeypatch.setenv("KINDRED_DASHBOARD_KEY", "k" * 40)
    assert c.get(url + "config", headers=key).json == {"clientId": None, "mode": "sandbox", "support": None}
    assert c.post(url + "create", json={"id": oid, "pence": 1999}, headers=key).status_code == 503
    fake = FakePayPal(monkeypatch)
    for bad in ({}, {"Authorization": "Bearer nope"}, {"Authorization": "Bearer " + "k" * 41}):
        assert c.get(url + "config", headers=bad).status_code == c.post(url + "refund", json={"capture": "CAP123"}, headers=bad).status_code == 404
    assert c.get(url + "config", headers=key).json == {"clientId": "id", "mode": "live", "support": "https://hapitech.test/store/support"}
    owner = {"PPORDER1": oid, "INVOICE1": "invoice:3", "CAPKIN": oid, "CAPSTORE": "store:1"}

    def call(method, path, body=None, request_id=None):
        calls.append((method, path, body))
        if path == "/v2/checkout/orders":
            return {"id": "PPORDER1"}
        name = path.split("/")[4]
        return {"status": "COMPLETED"} if path.endswith("/refund") else {"custom_id": owner[name], "purchase_units": [{"custom_id": owner[name]}]}
    monkeypatch.setattr(paypal, "call", call)
    monkeypatch.setattr(paypal, "capture", lambda o: {"id": "CAPKIN", "status": "COMPLETED", "currency": "GBP", "pence": 1999})
    assert c.post(url + "create", json={"id": oid, "pence": 1999, "description": "x"}, headers=key).json == {"order": "PPORDER1"}
    assert calls[-1][2]["purchase_units"][0]["amount"] == {"currency_code": "GBP", "value": "19.99"}
    for pence in (0, -5, 20001, "1999", True, None, 1.5):
        assert c.post(url + "create", json={"id": oid, "pence": pence}, headers=key).status_code == 400
    assert c.post(url + "create", json={"id": "../x", "pence": 5}, headers=key).status_code == 400
    assert c.post(url + "capture", json={"order": "PPORDER1"}, headers=key).json["pence"] == 1999
    assert c.post(url + "refund", json={"capture": "CAPKIN"}, headers=key).json == {"status": "COMPLETED"}
    n = len(calls)                                                              # an invoice or store payment can't be touched from here
    assert c.post(url + "capture", json={"order": "INVOICE1"}, headers=key).status_code == 404
    assert c.post(url + "refund", json={"capture": "CAPSTORE"}, headers=key).status_code == 404
    assert all(m == "GET" for m, *_ in calls[n:]) and fake.captures == 0
    assert c.post(url + "refund", json={"capture": "../../x"}, headers=key).status_code == 400

    import threading
    told, done = [], threading.Event()
    monkeypatch.setattr(paypal, "webhook_genuine", lambda h, e: True)
    monkeypatch.setattr(kindred, "_call", lambda path, body=None: (told.append((path, body)), done.set()))
    event = {"event_type": "CHECKOUT.ORDER.APPROVED", "resource": {"id": "PPORDER1", "purchase_units": [{"custom_id": oid}]}}
    assert c.post("/api/v1/paypal/webhook", json=event).json["result"] == "passed to Kindred" and done.wait(5)
    assert told == [("orders/approved", {"id": oid, "paypalOrderId": "PPORDER1"})]

    monkeypatch.setattr(kindred, "_call", lambda path, body=None: {"orders": [_order(test=True)]})
    assert "Test, no real money" in admin.get("/admin/orders?show=all").get_data(as_text=True)
    with app.app_context(), app.test_request_context():
        assert ledger.entries() == []                                           # pretend money never shows in Money
