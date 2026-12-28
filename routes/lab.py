# routes/lab.py — public HapiTech Lab: how well AI that runs on one PC does everyday jobs. See docs/LAB.md.
import base64
import json
import os

from flask import Blueprint, Response, abort, redirect, render_template, send_from_directory, url_for

from models import db
from models.bench import BenchResult
from utils import lab

lab_bp = Blueprint("lab", __name__)


def lab_news_items(limit=50):
    """Tested models shaped like AI-news items (credited to HapiTech Lab)."""
    return [{"id": f"lab-{x['model'].id}", "title": f"We tested {x['model'].display_name}", "link": url_for("lab.model", slug=x["model"].slug), "internal": True,
             "excerpt": f"It got {x['right']} of {x['total']} checks right on our PC, and writes about {x['wps'] or 0:.0f} words a second.", "content": "", "image": "",
             "date": x["when"].isoformat() + "+00:00", "source": "HapiTech Lab", "source_id": "hapitech-lab", "source_home": "/lab", "cat": "local"} for x in lab.board()[0][:limit]]


@lab_bp.route("/lab")
def index(slug=None):
    """Every model, with one of them opened: the best, or the one in the address."""
    models, tests = lab.board()
    used = {t[0]["group"] for t in tests}
    chosen = next((m for m in models if m["model"].slug == slug), None) or (abort(404) if slug else models[0] if models else None)
    return render_template("lab/index.html", models=models, chosen=chosen, named=bool(slug), groups=[g for g in lab.GROUPS if g in used])


@lab_bp.route("/lab/tests/<slug>")
def test(slug):
    _, tests = lab.board()
    cards = next((t for t in tests if t[0]["slug"] == slug), None) or abort(404)
    order = [t[0] for t in tests]
    at = next(i for i, c in enumerate(order) if c["slug"] == slug)
    for c in cards:
        c["items"] = [(r, json.loads(r.raw)) for r in c["run"].results]
    prompt = cards[0]["run"].prompt
    return render_template("lab/test.html", t=cards[0], cards=cards, prompt=prompt, about=json.loads(prompt.config), after=order[(at + 1) % len(order)] if len(order) > 1 else None)


@lab_bp.route("/lab/models/<slug>")
def model(slug):
    return index(slug)


@lab_bp.route("/lab/runs/<int:rid>")
def run(rid):
    return redirect(url_for("lab.index"))                    # reports from before the December 2026 rework


@lab_bp.route("/lab/pictures/<name>.png")
def picture(name):
    return send_from_directory(os.path.join(lab.ROOT, "pictures"), name + ".png", max_age=86400)


@lab_bp.route("/lab/made/<int:rid>")
def made(rid):
    """A game or drawing exactly as the AI wrote it, shut in a sandbox: no access to this site, no network, no forms."""
    r = db.session.get(BenchResult, rid)
    raw = json.loads(r.raw) if r and r.run.status == "published" else {}
    if not raw.get("artefact"):
        abort(404)
    if r.run.prompt.kind == "model":                          # our own picture of what it built
        return Response(base64.b64decode(raw["artefact"]), mimetype="image/png", headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "public, max-age=86400"})
    svg = r.run.prompt.kind == "svg"
    resp = Response(raw["artefact"], mimetype="image/svg+xml" if svg else "text/html")
    resp.headers["Content-Security-Policy"] = ("sandbox; default-src 'none'; style-src 'unsafe-inline'" if svg else
                                               "sandbox allow-scripts; default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; media-src data: blob:")
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp
