# tests/test_testing_ground.py: the public range page and the files it needs.
import re

import pytest

from app import create_app


@pytest.fixture()
def client(tmp_path):
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path}/t.db", "UPLOAD_ROOT": str(tmp_path)})
    from models import db
    with app.app_context():
        db.create_all()
    return app.test_client()


def test_page_is_public_with_both_watermarks(client):
    r = client.get("/testing-ground")
    html = r.get_data(as_text=True)
    assert r.status_code == 200
    assert "WIP" in html and "HapiTech" in html


def test_every_file_it_uses_is_there(client):
    html = client.get("/testing-ground").get_data(as_text=True)
    files = re.findall(r'(?:src|href|data-model)="(/static/[^"]+)"', html)
    assert len(files) >= 5
    for f in files:
        assert client.get(f).status_code == 200, f
    js = client.get("/static/testing-ground/range.bundle.js").get_data(as_text=True)
    names = re.findall(r'"((?:shot|click|back|home)[12]|dry|magout|magin)"', js)
    assert len(set(names)) == 11
    for n in set(names):
        assert client.get(f"/static/testing-ground/sounds/{n}.wav").status_code == 200, n


def _token(client):
    return re.search(r'csrf-token" content="([^"]+)"', client.get("/testing-ground").get_data(as_text=True)).group(1)


def _release(client, ready):
    import json
    import os
    d = os.path.join(client.application.instance_path, "testing-ground")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "a.zip"), "wb") as f:
        f.write(b"PK")
    with open(os.path.join(d, "release.json"), "w") as f:
        json.dump({"ready": ready, "file": "a.zip", "version": "v9"}, f)


def test_download_is_greyed_out_until_ready(client, tmp_path):
    client.application.instance_path = str(tmp_path)
    for ready in (None, False):
        if ready is not None:
            _release(client, ready)
        html = client.get("/testing-ground").get_data(as_text=True)
        assert re.search(r'<button[^>]*id="download"[^>]*disabled', html) and "/testing-ground/download" not in html
        assert client.get("/testing-ground/download").status_code == 404
    _release(client, True)
    html = client.get("/testing-ground").get_data(as_text=True)
    assert 'href="/testing-ground/download"' in html and "v9" in html
    r = client.get("/testing-ground/download")
    assert r.status_code == 200 and r.data == b"PK" and "a.zip" in r.headers["Content-Disposition"]


def test_comment_becomes_a_task(client):
    from models.tasks import Task
    h = {"X-CSRF-Token": _token(client)}
    send = lambda **d: client.post("/testing-ground/comment", json=d, headers=h)
    assert client.post("/testing-ground/comment", json={"message": "hi"}).status_code == 400            # no token
    assert send(message="  ").status_code == 400
    assert send(message="buy", website="x").get_json()["ok"] is True                                    # a bot: nothing saved
    assert send(name="Eren", message="Make the sights brighter").get_json()["ok"] is True
    with client.application.app_context():
        t = Task.query.one()
        assert "Eren" in t.title and "sights brighter" in t.notes[0].body and t.url == "/testing-ground"
    codes = [send(message=f"note {i}").status_code for i in range(9)]
    assert codes[0] == 200 and codes[-1] == 429
