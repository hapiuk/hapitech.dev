# routes/admin/addon.py — the browser add-on that runs the review scripts (sources in tools/addon + tools/*_reviews_export.js).
# Firefox only installs add-ons signed by Mozilla. Aaron signs it once (docs/GOOGLE_AND_SOCIAL.md), uploads it here, and from
# then on "Install add-on" installs it in one click.
import io
import json
import os
import zipfile

from flask import Response, abort, current_app, flash, redirect, render_template, request, send_file, url_for

from . import admin_bp

VERSION = "1.0.0"                                         # raise it when anything in the add-on changes, then sign it again
ADDON_ID = "{5f0c3f5e-6f0e-4b0e-9a52-7d1c4c1b8e21}"
NAME = "hapitech-reviews"


def _signed_path():
    return os.path.join(current_app.instance_path, "addon", NAME + ".xpi")


def signed_version():
    try:
        with zipfile.ZipFile(_signed_path()) as z:
            return json.loads(z.read("manifest.json"))["version"]
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return None


@admin_bp.app_context_processor
def _addon():
    return {"addon_version": VERSION}


def manifest(base):
    host = base.split("://")[1].split(":")[0]
    pages = ["https://www.google.com/*", "https://www.google.co.uk/*", "https://maps.google.com/*", "https://maps.google.co.uk/*", "https://*.facebook.com/*"]
    return {"manifest_version": 3, "name": "HapiTech Reviews", "version": VERSION, "description": "Collects a client's Google and Facebook reviews for the HapiTech dashboard.",
            "icons": {"96": "icon.png"}, "action": {"default_title": "Collect reviews from this page", "default_icon": "icon.png"},
            "permissions": ["scripting", "storage", "activeTab"], "host_permissions": pages,
            "background": {"service_worker": "bg.js", "scripts": ["bg.js"]},
            "content_scripts": [{"matches": [f"{base.split('://')[0]}://{host}/admin*"], "js": ["dash.js"], "run_at": "document_start"}],
            "browser_specific_settings": {"gecko": {"id": ADDON_ID, "strict_min_version": "140.0", "data_collection_permissions": {"required": ["websiteContent"]}}}}


@admin_bp.route("/addon", methods=["GET", "POST"])
def addon():
    if request.method == "POST":
        raw = request.files["file"].read(5_000_001) if request.files.get("file") else b""
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                m, names = json.loads(z.read("manifest.json")), set(z.namelist())
            mine = m["browser_specific_settings"]["gecko"]["id"] == ADDON_ID and len(raw) <= 5_000_000
            error = None if mine and "META-INF/mozilla.rsa" in names else "That isn't the signed HapiTech add-on. Choose the .xpi file Mozilla gave you."
        except (zipfile.BadZipFile, KeyError, ValueError, TypeError):
            error = "That isn't an add-on file."
        if error:
            flash(error, "err")
        else:
            os.makedirs(os.path.dirname(_signed_path()), exist_ok=True)
            with open(_signed_path(), "wb") as f:
                f.write(raw)
            flash("Saved. Install add-on now works in one click.", "ok")
        return redirect(url_for("admin.addon"))
    from .reviews import scan_context
    return render_template("admin/addon.html", signed=signed_version(), scan=scan_context())


@admin_bp.route("/addon/" + NAME + ".zip")
def addon_zip():
    base, src, buf = request.url_root.rstrip("/"), os.path.join(current_app.root_path, "tools"), io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest(base), indent=2))
        for f in ("bg.js", "dash.js", "reviews-tab.js", "icon.png"):
            z.write(os.path.join(src, "addon", f), f)
        for key in ("google", "facebook"):
            with open(os.path.join(src, f"{key}_reviews_export.js"), encoding="utf-8") as fh:
                z.writestr(key + ".js", f"window.__HT_BASE = {json.dumps(base)};\n" + fh.read())
    return Response(buf.getvalue(), mimetype="application/zip", headers={"Content-Disposition": f'attachment; filename="{NAME}-{VERSION}.zip"'})


@admin_bp.route("/addon/" + NAME + ".xpi")
def addon_xpi():
    if not signed_version():
        abort(404)
    return send_file(_signed_path(), mimetype="application/x-xpinstall", max_age=0)
