# tests/test_lab.py — the Lab's pages, admin and loading of results.
import copy
import io
import json

import pytest

from test_platform import _csrf, _form, _login, app  # noqa: F401


@pytest.fixture()
def admin(app):  # noqa: F811
    c = app.test_client()
    _login(c, "admin@test")
    return c


@pytest.fixture()
def results():
    """A made-up results file that gets the first question of each test wrong."""
    from utils import lab
    tests = {}
    for t in lab.tasks():
        items = []
        for n, i in enumerate(t["items"]):
            made = {"html": "<!doctype html><html><script>1</script></html>", "svg": '<svg xmlns="http://www.w3.org/2000/svg"/>'}.get(t.get("artefact"))
            items.append({"label": i["label"], "prompt": "Q <b>raw</b>", "image": i.get("image"), "answer": "A <script>alert(1)</script>", "thinking_chars": 5, "tools_used": [], "seconds": 4.0,
                          "tokens": 80, "tokens_read": 10, "tokens_per_second": 40.0, "first_wait_ms": 100, "passed": None if t["slug"] == "drawing" else n > 0 or t["slug"] == "game",
                          "reason": "Because.", **({"artefact": made} if made else {})})
        tests[t["slug"]] = {"version": t["version"], "ran_at": "2026-12-28T00:10:00+00:00", "items": items}
    return {"format": "hapitech-lab/2", "model": "qwen4-35b-a3b", "tests": tests, "setup": {"engine": "llama.cpp b1", "quant": "IQ4", "context": 4096, "gpu": "RTX", "gpu_mb": 14000}}


def _upload(c, data):
    return c.post("/admin/lab", data={"csrf_token": _csrf(c, "/admin/lab"), "file": (io.BytesIO(json.dumps(data).encode()), "r.json")},
                  content_type="multipart/form-data", follow_redirects=True).get_data(as_text=True)


def test_results_go_from_file_to_public_page(app, admin, results):  # noqa: F811
    from models.bench import BenchModel, BenchResult, BenchRun
    public = app.test_client()
    assert "New tests are running" in public.get("/lab").get_data(as_text=True)
    assert "11 tests loaded as drafts" in _upload(admin, results)
    assert "Qwen4" not in public.get("/lab").get_data(as_text=True)                     # drafts stay private
    with app.app_context():
        mid = BenchModel.query.one().id
        game = next(r.id for r in BenchResult.query if r.run.prompt.slug == "game")
        art = next(r.id for r in BenchResult.query if r.run.prompt.slug == "drawing")
    assert public.get(f"/lab/made/{game}").status_code == 404
    _form(admin, f"/admin/lab/{mid}/publish", {}, page="/admin/lab")
    page = public.get("/lab").get_data(as_text=True)
    assert "Qwen4 35B" in page and "10× faster" not in page and "8× faster" in page and "9/10" in page and "You decide" in page
    for t in results["tests"]:
        r = public.get(f"/lab/tests/{t}")
        text = r.get_data(as_text=True)
        assert r.status_code == 200 and "Copy prompt" in text and "<script>alert(1)" not in text and "<b>raw</b>" not in text
    assert "Because." in public.get("/lab/tests/maths").get_data(as_text=True)
    assert "All the numbers" in public.get("/lab/models/qwen4-35b-a3b").get_data(as_text=True)
    g, a = public.get(f"/lab/made/{game}"), public.get(f"/lab/made/{art}")
    assert "sandbox allow-scripts; default-src 'none'" in g.headers["Content-Security-Policy"] and "allow-same-origin" not in g.headers["Content-Security-Policy"]
    assert a.headers["Content-Security-Policy"].startswith("sandbox; default-src 'none'") and a.mimetype == "image/svg+xml"
    assert public.get("/lab/pictures/clock.png").status_code == 200 and public.get("/lab/pictures/..%2fmodels.png").status_code == 404
    assert public.get("/lab/runs/4").headers["Location"].endswith("/lab") and public.get("/lab/tests/nope").status_code == 404
    assert "We tested Qwen4 35B" in public.get("/news").get_data(as_text=True)
    # a second go at one test replaces only that test
    again = {**results, "tests": {"maths": copy.deepcopy(results["tests"]["maths"])}}
    again["tests"]["maths"]["items"][0]["passed"] = True
    _upload(admin, again)
    _form(admin, f"/admin/lab/{mid}/publish", {}, page="/admin/lab")
    with app.app_context():
        assert BenchRun.query.count() == 11 and {r.status for r in BenchRun.query} == {"published"}
    assert "10/10" in public.get("/lab").get_data(as_text=True)
    _form(admin, f"/admin/lab/{mid}/hide", {}, page="/admin/lab")
    assert "Qwen4 35B" not in public.get("/lab").get_data(as_text=True) and public.get(f"/lab/made/{game}").status_code == 404
    _form(admin, f"/admin/lab/{mid}/delete", {}, page="/admin/lab")
    with app.app_context():
        assert not BenchModel.query.count() and not BenchResult.query.count()


def test_bad_results_change_nothing(app, admin, results):  # noqa: F811
    from models.bench import BenchModel
    short, old, other = copy.deepcopy(results), copy.deepcopy(results), {**results, "model": "nobody"}
    short["tests"]["maths"]["items"].pop()
    old["tests"]["email"]["version"] = 0
    broken = copy.deepcopy(results)
    del broken["tests"]["email"]["items"][0]["seconds"]
    for bad, why in ((short, "isn&#39;t finished"), (old, "different version"), (other, "isn&#39;t in lab/models.json"), (broken, "missing"), ({"a": 1}, "isn&#39;t a results file"), ([], "isn&#39;t a results file")):
        assert why in _upload(admin, bad)
    with app.app_context():
        assert not BenchModel.query.count()
    assert app.test_client().post("/admin/lab").status_code in (302, 400, 403)


def test_clear_saves_first(app, admin, results, tmp_path):  # noqa: F811
    from models import db
    from models.bench import BenchModel, BenchPrompt, BenchRun
    from utils import lab
    _upload(admin, results)
    with app.app_context():
        path, n = lab.clear(str(tmp_path))
        db.session.commit()
        assert n == 11 and not BenchRun.query.count() and not BenchPrompt.query.count() and not BenchModel.query.count()
    saved = json.load(open(path, encoding="utf-8"))
    assert len(saved["bench_runs"]) == 11 and len(saved["bench_results"]) == 66 and saved["bench_models"][0]["slug"] == "qwen4-35b-a3b"
