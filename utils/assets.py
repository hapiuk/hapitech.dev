# utils/assets.py — load the Asset Register sent by tools/assets/push.mjs. The projects' own register.json files are the
# master; this is a copy for the dashboard. Which projects an asset is assigned to is set here and is never overwritten.
import datetime as dt
import json
import os
import re

from flask import current_app

from models import db
from models.projects import ASSET_STATUSES, Asset, Project

STORE = re.compile(r"^[0-9a-f]{32}\.[a-z0-9]{1,6}$")
PROJECTS = [
    dict(slug="kindred", name="Kindred", status="testing", url="https://hapitech.dev/kindred/", colour="#d95926", sort=1,
         summary="A digital companion of your own pet, for Android.", tag="Android app", picture="static/media/work/kindred.webp"),
    dict(slug="verminfront", name="VerminFront", status="building", url="https://verminfront.online/", colour="#199e70", sort=2,
         summary="A browser flying game with rat pilots.", tag="Browser game", picture="static/media/work/verminfront.webp"),
    dict(slug="farmsense", name="FarmSense", status="live", url="https://hapitech.dev/farmsense", colour="#4f8fe0", sort=3,
         summary="Tracks gold, XP and auction prices in World of Warcraft Forever. Free.", tag="Game addon and app", picture="static/media/work/farmsense-app.webp"),
    dict(slug="reviews", name="HapiTech Reviews", status="live", url="https://hapitech.report/", colour="#c98500", sort=4,
         summary="Honest reviews of local businesses, collected in one place.", tag="Reviews website", picture="static/media/work/reviews.webp"),
]


def folder():
    return os.path.join(current_app.instance_path, "assets")


def ensure_projects():
    """Create the projects once. Later edits made in the dashboard are kept."""
    new = [p for p in PROJECTS if not Project.query.filter_by(slug=p["slug"]).first()]
    db.session.add_all(Project(**p, on_site=True) for p in new)
    for p in PROJECTS:                                  # projects made before the website could show them
        row = Project.query.filter_by(slug=p["slug"]).first()
        if row and row.id and row.picture is None:
            row.picture, row.tag, row.on_site = p["picture"], p["tag"], True
    db.session.commit()
    return len(new)


def load(manifest):
    """{added, updated, retired}. All or nothing."""
    if manifest.get("version") != 1 or not manifest.get("assets"):
        raise ValueError("This isn't an asset list from tools/assets/push.mjs.")
    homes = {p.slug: p for p in Project.query.filter(Project.slug.in_(manifest["projects"]))}
    missing = set(manifest["projects"]) - set(homes)
    if missing:
        raise ValueError(f"No such project in the dashboard: {', '.join(sorted(missing))}. Run: flask deploy")
    now, others = dt.datetime.utcnow(), Project.query.all()
    have = {a.ref: a for a in Asset.query.filter(Asset.home_id.in_([p.id for p in homes.values()]))}
    count, known = {"added": 0, "updated": 0, "retired": 0}, dict(ASSET_STATUSES)
    for n, x in enumerate(manifest["assets"]):
        home = homes[x["project"]]
        ref = (x["id"] if x["id"].startswith(x["project"] + ":") else f"{x['project']}:{x['id']}")[:220]
        row = have.pop(ref, None)
        count["updated" if row else "added"] += 1
        if row is None:
            row = Asset(ref=ref, home_id=home.id, projects=[home])
            row.projects += [p for p in others if p.slug in (x.get("usedIn") or []) and p is not home]     # after this, set in the dashboard
        files = []
        for f in x.get("files") or []:
            store = f.get("store")
            files.append({k: f.get(k) for k in ("label", "path", "kind", "mime", "size")}
                         | {"store": store if store and STORE.match(store) else None})
        row.name, row.category = (x.get("name") or ref)[:160], (x.get("category") or "other")[:60]
        row.group, row.priority = (x.get("group") or "")[:160] or None, str(x.get("priority") or "")[:4] or None
        row.status = x["status"] if x.get("status") in known else "needed"
        row.summary = x.get("summary") or x.get("description")
        row.tags_json, row.notes_json = json.dumps(x.get("tags") or []), json.dumps(x.get("notes") or [])
        row.prompts_json, row.files_json = json.dumps(x.get("prompts") or []), json.dumps(files)
        images = [i for i, f in enumerate(files) if f["kind"] == "image" and f["store"]]
        row.thumb = x.get("thumb") if x.get("thumb") in images else images[0] if images else None
        row.sort, row.retired_at = n, None
        row.search = " ".join([row.name, row.category, row.group or "", row.summary or "", *map(str, x.get("tags") or []),
                               *(f["path"] or "" for f in files)]).lower()
        db.session.add(row)
    for gone in have.values():
        if gone.retired_at is None:
            gone.retired_at, count["retired"] = now, count["retired"] + 1
    for p in homes.values():
        p.assets_synced_at = now
    db.session.commit()
    return count
