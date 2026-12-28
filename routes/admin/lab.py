# routes/admin/lab.py — HapiTech Lab admin: load results from tools/lab/run.py, check them, publish. See docs/LAB.md.
import json

from flask import abort, flash, redirect, render_template, request, url_for

from models import db
from models.bench import BenchModel
from utils import lab

from . import admin_bp

MAX_UPLOAD = 8 * 1024 * 1024


@admin_bp.route("/lab", methods=["GET", "POST"])
def lab_home():
    if request.method == "POST":
        up = request.files.get("file")
        raw = up.read(MAX_UPLOAD + 1) if up and up.filename else b""
        try:
            if not raw or len(raw) > MAX_UPLOAD:
                raise lab.LabError("Choose a results file (up to 8 MB).")
            m, n = lab.load(json.loads(raw))
            db.session.commit()
            flash(f"{m.display_name}: {n} tests loaded as drafts. Check them, then publish.", "ok")
        except (lab.LabError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            db.session.rollback()
            flash(str(exc) if isinstance(exc, lab.LabError) else "That file couldn't be read.", "err")
        return redirect(url_for("admin.lab_home"))
    rows = []
    for m in BenchModel.query.order_by(BenchModel.display_name):
        cards = sorted((lab.card(r) for r in m.runs), key=lambda c: (c["order"], c["run"].status != "draft"))
        rows.append({"model": m, "cards": cards, "drafts": sum(c["run"].status == "draft" for c in cards), "live": sum(c["run"].status == "published" for c in cards),
                     "wrong": [(c, r, json.loads(r.raw)) for c in cards for r in c["run"].results if r.passed is False]})
    return render_template("admin/lab/home.html", rows=rows, tasks=lab.tasks())


@admin_bp.route("/lab/<int:mid>/<action>", methods=["POST"])
def lab_action(mid, action):
    m = db.session.get(BenchModel, mid) or abort(404)
    if action == "publish":
        lab.publish(m)
        flash(f"{m.display_name} is on the public Lab page.", "ok")
    elif action == "hide":
        for r in m.runs:
            r.status = "withdrawn" if r.status == "published" else r.status
        flash(f"{m.display_name} is hidden from the public page.", "ok")
    elif action == "delete":
        for r in list(m.runs):
            db.session.delete(r)
        db.session.flush()
        db.session.delete(m)
        flash(f"{m.display_name} and its results are deleted.", "ok")
    else:
        abort(404)
    db.session.commit()
    return redirect(url_for("admin.lab_home"))
