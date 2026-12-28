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
