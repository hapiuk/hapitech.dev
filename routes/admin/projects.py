# routes/admin/projects.py — Projects, the Asset Register and the Rig studio. Admin-only, like everything under /admin.
import json
import os
import re

from flask import Response, abort, flash, jsonify, redirect, render_template, request, send_from_directory, url_for

from models import db
from models.projects import ASSET_STATUSES, PROJECT_STATUSES, Asset, Project, RigEdit, ShopOrder
from utils import ledger
from utils.assets import folder

from . import admin_bp

PER_PAGE = 60


def project_list():
    return Project.query.order_by(Project.sort, Project.name).all()


def project_stats(p):
    live = p.assets.filter(Asset.retired_at.is_(None))
    by = dict(live.with_entities(Asset.status, db.func.count()).group_by(Asset.status).order_by(None).all())
    total = sum(by.values())
    return {"total": total, "by": [(k, label, by.get(k, 0)) for k, label in ASSET_STATUSES if by.get(k)],
            "done": round(100 * by.get("complete", 0) / total) if total else 0,
            "review": ShopOrder.query.filter_by(project_id=p.id, status="Review").count()}


# ---------------------------------------------------------------- projects

@admin_bp.route("/projects")
def projects():
    return render_template("admin/projects/list.html", rows=[(p, project_stats(p)) for p in project_list()])


@admin_bp.route("/projects/new", methods=["GET", "POST"])
@admin_bp.route("/projects/<slug>/edit", methods=["GET", "POST"])
def project_edit(slug=None):
    p = (Project.query.filter_by(slug=slug).first() or abort(404)) if slug else Project(name="", status="building", colour="#6b97ff")
    if request.method == "POST":
        f = request.form
        name, url, colour = (f.get("name") or "").strip()[:120], (f.get("url") or "").strip()[:300], f.get("colour") or ""
        error = None
        if not name:
            error = "Give the project a name."
        elif url and not re.match(r"https?://", url):
            error = "The web address should start with https://"
        elif f.get("status") not in dict(PROJECT_STATUSES) or not re.fullmatch(r"#[0-9a-fA-F]{6}", colour):
            error = "Pick a stage and a colour from the lists."
        if not error and not p.id:
            p.slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40]
            if not p.slug or p.slug in ("new",) or Project.query.filter_by(slug=p.slug).first():
                error = "There is already a project with that name."
        if error:
            flash(error, "err")
        else:
            p.name, p.url, p.colour, p.status = name, url or None, colour, f["status"]
            p.summary = (f.get("summary") or "").strip()[:300] or None
            p.next_step, p.tag, p.on_site = (f.get("next_step") or "").strip() or None, (f.get("tag") or "").strip()[:80] or None, bool(f.get("on_site"))
            up = request.files.get("picture")
            if up and up.filename:
                from utils.hapitech_account import get as own
                from utils.uploads import UploadError, save_image
                try:
                    p.picture = save_image(up, own(), prefix="project")[0]
                except UploadError as exc:
                    flash(str(exc), "err")
                    return render_template("admin/projects/edit.html", p=p, statuses=PROJECT_STATUSES)
            db.session.add(p)
            db.session.commit()
            flash("Saved.", "ok")
            return redirect(url_for("admin.project", slug=p.slug))
    return render_template("admin/projects/edit.html", p=p, statuses=PROJECT_STATUSES)


@admin_bp.route("/projects/<slug>")
def project(slug):
    p = Project.query.filter_by(slug=slug).first() or abort(404)
    live = p.assets.filter(Asset.retired_at.is_(None))
    made = gallery(live.order_by(None).order_by(Asset.sort).all())
    recent = (made["models"] or made["art"] or made["icons"])[:8]
    from models.tasks import Task
    todo = Task.query.filter(Task.project_id == p.id, Task.status != "done").order_by(Task.created_at.desc()).all()
    rows = [r for r in ledger.entries() if r["source"] == p.name]
    orders = ShopOrder.query.filter_by(project_id=p.id).order_by(ShopOrder.ordered_at.desc()).limit(6).all()
    return render_template("admin/projects/detail.html", p=p, s=project_stats(p), made=[(k, label, len(made[k])) for k, label in KINDS if made[k]], recent=recent, todo=todo,
                           orders=orders, earned=ledger.total(rows))


# ---------------------------------------------------------------- the Asset Register

KINDS = [("models", "3D models"), ("icons", "Icons"), ("art", "Artwork")]


def _preview(store):
    """The picture tools/assets/previews.mjs drew of a model, if there is one."""
    name = store.rsplit(".", 1)[0] + ".webp"
    return name if os.path.exists(os.path.join(folder(), name)) else None


def _picture(a, n):
    return url_for("admin.asset_file", aid=a.id, n=n)


FILE_LABEL = re.compile(r"(rigged|runtime|source|base|optimi[sz]ed|game) .*(model|glb|clips)|^(model|glb)\b", re.I)


def _title(name, label):
    """(title, small print) for one of several models: a label like "Rigged base model" describes the file, not the thing."""
    short = re.sub(r"\s*\([^)]*\)$", "", name)
    if label and not FILE_LABEL.search(label):
        return label, short
    return short, re.sub(r"\s*\([^)]*\)$", "", label or "")


def gallery(rows):
    """{kind: [tile]} for things that have actually been made: every model with its picture, icons, and artwork
    (reference and turnaround pictures of a model are on that model's own page)."""
    out, seen = {k: [] for k, _ in KINDS}, set()
    for a in rows:
        page, models = url_for("admin.asset", aid=a.id), a.models
        if a.latest is not None:                                  # older versions are in the version list inside
            models = [m for m in models if m[0] == a.latest]
        for n, f in models:
            if f["store"] in seen:
                continue
            seen.add(f["store"])
            drawn = a.cat_settings(n) is None                     # a finished cat's file has no fur or whiskers: use its picture from the app
            pic = url_for("admin.asset_preview", aid=a.id, n=n) if _preview(f["store"]) and (drawn or a.thumb_index is None) else _picture(a, a.thumb_index) if a.thumb_index is not None else None
            name, small = _title(a.name, f.get("label")) if len(models) > 1 else (a.name, a.group)
            out["models"].append({"a": a, "pic": pic, "page": page, "href": url_for("admin.rig", aid=a.id, n=n), "name": name, "sub": small})
        if not models and a.thumb_index is not None:
            icon, name = a.category == "icons" or re.search(r"\bicons?\b", a.name, re.I), re.sub(r"\s+\d{2,4}$", "", a.name)
            if icon and (a.home_id, name) in seen:                # the same icon saved at other sizes
                continue
            seen.add((a.home_id, name))
            out["icons" if icon else "art"].append({"a": a, "pic": _picture(a, a.thumb_index), "page": page, "href": page, "name": name if icon else a.name, "sub": a.group})
    return out


@admin_bp.route("/assets")
def assets():
    a, every = request.args, project_list()
    q = Asset.query.filter(Asset.retired_at.is_(None))
    picked = next((p for p in every if p.slug == a.get("project")), None)
    if picked:
        q = q.filter(Asset.projects.any(Project.id == picked.id))
    for word in (a.get("q") or "").lower().split()[:6]:
        q = q.filter(Asset.search.contains(word, autoescape=True))
    found = gallery(q.order_by(Asset.home_id, Asset.sort).all())
    kind = a.get("kind") if a.get("kind") in found else next((k for k, _ in KINDS if found[k]), "models")
    tiles, page = found[kind], max(1, a.get("page", 1, type=int))
    keep = {k: v for k, v in a.items() if v and k in ("q", "project", "kind")}
    return render_template("admin/assets/list.html", tiles=tiles[(page - 1) * PER_PAGE:page * PER_PAGE], page=page, pages=max(1, -(-len(tiles) // PER_PAGE)), kinds=KINDS,
                           counts={k: len(v) for k, v in found.items()}, kind=kind, projects=[p for p in every if p.assets.first()], keep=keep, args=a)


def _asset(aid):
    return db.session.get(Asset, aid) or abort(404)


@admin_bp.route("/assets/<int:aid>")
def asset(aid):
    return render_template("admin/assets/detail.html", a=_asset(aid), projects=project_list())


@admin_bp.route("/assets/<int:aid>/projects", methods=["POST"])
def asset_assign(aid):
    a = _asset(aid)
    want = set(request.form.getlist("project", type=int)) | {a.home_id}
    a.projects = [p for p in project_list() if p.id in want]
    db.session.commit()
    flash(f"{a.name} is assigned to {', '.join(p.name for p in a.projects)}.", "ok")
    return redirect(url_for("admin.asset", aid=a.id))


@admin_bp.route("/assets/<int:aid>/note", methods=["POST"])
def asset_note(aid):
    a = _asset(aid)
    a.my_note = (request.form.get("note") or "").strip()[:2000] or None
    db.session.commit()
    flash("Note saved.", "ok")
    return redirect(url_for("admin.asset", aid=a.id))


@admin_bp.route("/assets/<int:aid>/file/<int:n>")
def asset_file(aid, n):
    files = _asset(aid).files
    if n >= len(files) or not files[n].get("store"):
        abort(404)
    f = files[n]
    resp = send_from_directory(folder(), f["store"], conditional=True, max_age=60 * 60 * 24 * 30,
                               as_attachment="download" in request.args, download_name=f["path"].rsplit("/", 1)[-1])
    resp.headers["Cache-Control"] = "private, max-age=2592000"          # never kept by a shared cache
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Content-Security-Policy"] = "sandbox; default-src 'none'; style-src 'unsafe-inline'"   # an SVG can't run scripts
    return resp


@admin_bp.route("/assets/<int:aid>/preview/<int:n>")
def asset_preview(aid, n):
    name = _preview((dict(_asset(aid).models).get(n) or abort(404))["store"]) or abort(404)
    resp = send_from_directory(folder(), name, max_age=60 * 60 * 24 * 30)
    resp.headers["Cache-Control"] = "private, max-age=2592000"
    return resp


# ---------------------------------------------------------------- Rig studio

@admin_bp.route("/rigs")
def rigs():
    q = Asset.query.filter(Asset.retired_at.is_(None), Asset.files_json.like("%.glb%"))
    tiles = gallery(q.order_by(Asset.home_id, Asset.sort).all())["models"]
    tiles.sort(key=lambda t: t["a"].category != "characters")            # the ones most likely to have a skeleton first
    return render_template("admin/assets/rigs.html", tiles=tiles, saved=RigEdit.query.order_by(RigEdit.updated_at.desc()).limit(20).all())


@admin_bp.route("/assets/<int:aid>/rig/<int:n>")
def rig(aid, n):
    a = _asset(aid)
    f = dict(a.models).get(n) or abort(404)
    saved = [{"id": r.id, "name": r.name, "ops": r.ops} for r in a.rigs if r.file_path == f["path"]]
    return render_template("admin/assets/rig.html", a=a, n=n, f=f, saved=saved, cat=a.cat_settings(n), open_id=request.args.get("edit", type=int))


@admin_bp.route("/assets/<int:aid>/rig/<int:n>/save", methods=["POST"])
def rig_save(aid, n):
    a = _asset(aid)
    f = dict(a.models).get(n) or abort(404)
    data = request.get_json(silent=True) or {}
    name, ops = str(data.get("name") or "").strip()[:120], data.get("ops")
    if not name:
        return jsonify({"ok": False, "message": "Give it a name first."}), 400
    text = json.dumps(ops)
    if not isinstance(ops, list) or not ops or len(ops) > 400 or len(text) > 200_000 or not all(isinstance(o, dict) for o in ops):
        return jsonify({"ok": False, "message": "There are no changes to save, or too many."}), 400
    r = RigEdit.query.filter_by(asset_id=a.id, file_path=f["path"], name=name).first() or RigEdit(asset_id=a.id, file_path=f["path"], name=name)
    r.ops_json = text
    db.session.add(r)
    db.session.commit()
    return jsonify({"ok": True, "id": r.id, "message": f"Saved “{name}”."})


@admin_bp.route("/rigs/<int:rid>/steps.json")
def rig_steps(rid):
    r = db.session.get(RigEdit, rid) or abort(404)
    name = re.sub(r"[^a-z0-9]+", "-", f"{r.asset.name} {r.name}".lower()).strip("-")
    return Response(json.dumps({"model": r.file_path, "name": r.name, "ops": r.ops}, indent=2), mimetype="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{name}.rig.json"'})


@admin_bp.route("/rigs/<int:rid>/delete", methods=["POST"])
def rig_delete(rid):
    r = db.session.get(RigEdit, rid) or abort(404)
    name = r.name
    db.session.delete(r)
    db.session.commit()
    flash(f"Deleted “{name}”. The model itself is unchanged.", "ok")
    return redirect(url_for("admin.rigs"))
