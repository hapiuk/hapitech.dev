# routes/testing_ground.py: hapitech.dev/testing-ground, a public range for trying game assets.
# The page source is tools/testing-ground. The download isn't in git: put the zip and release.json in
# <instance>/testing-ground/ and the button turns on; set "ready": false in release.json to grey it out again.
import datetime as dt
import json
import os

from flask import Blueprint, abort, current_app, jsonify, render_template, request, send_file

testing_ground_bp = Blueprint("testing_ground", __name__, url_prefix="/testing-ground")
NOTES_PER_HOUR = 8


def _folder():
    return os.path.join(current_app.instance_path, "testing-ground")


def release():
    """{file, version, size_mb} when the asset is ready to download, otherwise None."""
    try:
        with open(os.path.join(_folder(), "release.json"), encoding="utf-8") as f:
            r = json.load(f)
        name = os.path.basename(r["file"])
        if r.get("ready") is not True:
            return None
        return {"file": name, "version": str(r["version"]), "size_mb": max(1, round(os.path.getsize(os.path.join(_folder(), name)) / 1e6))}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


@testing_ground_bp.route("", strict_slashes=False)
def page():
    from utils.own_visits import count
    count("hapitech", "/testing-ground")
    folder = os.path.join(current_app.static_folder, "testing-ground")
    v = int(max((os.path.getmtime(os.path.join(folder, f)) for f in os.listdir(folder)), default=0))      # new files, new address
    return render_template("testing_ground.html", v=v, release=release())


@testing_ground_bp.route("/download")
def download():
    r = release()
    if not r:
        abort(404)
    return send_file(os.path.join(_folder(), r["file"]), mimetype="application/zip", as_attachment=True, download_name=r["file"], max_age=0)


@testing_ground_bp.route("/comment", methods=["POST"])
def comment():
    """A tester's comment: becomes a task in the dashboard and an email to Aaron."""
    data = request.get_json(silent=True)
    data = data if isinstance(data, dict) else {}
    name, body = (" ".join(str(data.get("name") or "").split())[:80], str(data.get("message") or "").strip()[:4000])
    if not body:
        return jsonify({"ok": False, "message": "Write a comment first."}), 400
    if data.get("website"):                                      # hidden field: only bots fill it in
        return jsonify({"ok": True})
    from utils.spam import looks_like_spam
    if looks_like_spam(name, "", body):
        return jsonify({"ok": False, "message": "That looked like spam. Take out any links or code and try again."}), 400
    from models import db
    from models.core import LoginAttempt
    from models.tasks import Task, TaskNote
    from utils.security import ip_key, record_login
    since = dt.datetime.utcnow() - dt.timedelta(hours=1)
    if LoginAttempt.query.filter(LoginAttempt.kind == "comment", LoginAttempt.ip == ip_key(), LoginAttempt.created_at >= since).count() >= NOTES_PER_HOUR:
        return jsonify({"ok": False, "message": "That's a lot of comments at once. Try again in an hour."}), 429
    r = release()
    who, about = name or "Someone", f"pistol {r['version']}" if r else "pistol"
    t = Task(title=f"Testing ground: {who} on the {about}"[:200], url="/testing-ground", is_check=False)
    t.notes.append(TaskNote(author_kind="client", body=f"{who}: {body}"))
    db.session.add(t)
    db.session.commit()
    record_login("", True, "comment")
    from utils.task_mail import tell_aaron_tester
    tell_aaron_tester(t, who, body)
    return jsonify({"ok": True})
