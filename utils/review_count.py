# utils/review_count.py — twice a day, ask Google how many reviews each client has. If that differs from the number seen at
# the last scan, flag the client and email Aaron once. It never fetches the reviews: Aaron scans those in his own browser.
# Setting: GOOGLE_PLACES_KEY (Places API (New), Google Maps Platform). Without it nothing runs. Google doesn't allow its
# numbers to be stored, so only the yes/no flag is kept.
import datetime as dt
import json
import os
import re
import urllib.error
import urllib.request
from urllib.parse import unquote_plus

from models import db
from models.core import Account, SystemState

EVERY = dt.timedelta(hours=12)
LAST, ERROR = "review_count:last", "review_count:error"


class CountError(Exception):
    pass


def ready():
    return bool((os.getenv("GOOGLE_PLACES_KEY") or "").strip())


def place(url):
    """(name, cid, lat, lng) from a Google Maps address, or None. The cid is Google's own number for the business."""
    name = re.search(r"/maps/place/([^/@]+)", url or "")
    ids = re.search(r"!1s0x[0-9a-f]+:0x([0-9a-f]+)", url or "")
    at = re.search(r"!3d(-?[\d.]+)!4d(-?[\d.]+)", url or "") or re.search(r"/@(-?[\d.]+),(-?[\d.]+)", url or "")
    if not (name and ids and at):
        return None
    return unquote_plus(name.group(1)), int(ids.group(1), 16), float(at.group(1)), float(at.group(2))


def _search(name, lat, lng):
    body = {"textQuery": name, "pageSize": 10, "locationBias": {"circle": {"center": {"latitude": lat, "longitude": lng}, "radius": 5000.0}}}
    req = urllib.request.Request("https://places.googleapis.com/v1/places:searchText", data=json.dumps(body).encode(), method="POST", headers={
        "Content-Type": "application/json", "X-Goog-Api-Key": os.environ["GOOGLE_PLACES_KEY"].strip(),
        "X-Goog-FieldMask": "places.googleMapsUri,places.userRatingCount"})
    try:
        with urllib.request.urlopen(req, timeout=15) as res:
            return json.loads(res.read()).get("places") or []
    except urllib.error.HTTPError as exc:
        raise CountError(f"Google refused the check ({exc.code}). Look at the key and billing in Google Cloud.")
    except (urllib.error.URLError, OSError, ValueError):
        raise CountError("Google couldn't be reached.")


def count(url):
    """Google's current number of reviews for exactly this business, or None if it can't be matched for certain."""
    p = place(url)
    if not p:
        return None
    for row in _search(p[0], p[2], p[3]):
        if re.search(rf"[?&]cid={p[1]}(?:&|$)", row.get("googleMapsUri") or ""):
            return int(row.get("userRatingCount") or 0)
    return None


def _set(key, value):
    row = db.session.get(SystemState, key) or SystemState(key=key)
    row.value = value
    db.session.add(row)


def _flag(account):
    return f"reviews:new:{account.id}"


def is_new(account):
    row = db.session.get(SystemState, _flag(account))
    return bool(row and row.value)


def clear(account):
    if is_new(account):
        _set(_flag(account), "")


def status():
    """(when it last ran, problem or None)"""
    last, err = db.session.get(SystemState, LAST), db.session.get(SystemState, ERROR)
    return (dt.datetime.fromisoformat(last.value) if last and last.value else None), (err.value or None) if err else None


def run(force=False):
    """Check every client that's due. Returns the names newly flagged."""
    now = dt.datetime.utcnow()
    if not ready() or (not force and status()[0] and now - status()[0] < EVERY):
        return []
    _set(LAST, now.isoformat())                              # set first: a failure waits for the next turn, it doesn't retry every 5 minutes
    db.session.commit()
    found, problems = [], []
    for a in Account.query.filter(Account.kind == "client", Account.status != "archived", Account.google_maps_url.isnot(None)):
        if not a.google_maps_url or a.google_count is None:
            continue                                         # nothing to compare with until the first scan
        try:
            n = count(a.google_maps_url)
        except CountError as exc:
            problems.append(str(exc))
            break
        if n is None:
            problems.append(f"Google didn't return {a.name}. Check its Google Maps address.")
        elif n == a.google_count:
            clear(a)
        elif not is_new(a):
            _set(_flag(a), "1")
            found.append(a)
    _set(ERROR, " ".join(problems)[:300])
    db.session.commit()
    if found:
        _tell_aaron(found)
    return [a.name for a in found]


def _tell_aaron(accounts):
    try:
        from flask import url_for

        from routes.reviews_public import ADMIN_EMAIL
        from utils import email_html
        from utils.links import public_url
        names = " and ".join(a.name for a in accounts)
        email_html.send(ADMIN_EMAIL, f"Google reviews changed: {names}", heading="Time to scan reviews",
                        lines=[f"The number of Google reviews has changed for {names}."],
                        button={"label": "Scan reviews", "url": public_url(url_for("admin.client", slug=accounts[0].slug, tab="reviews"))})
    except Exception as exc:
        print(f"[REVIEW COUNT notify] {exc}")
