# utils/review_collect.py — when each client's Google and Facebook reviews were last collected. There is no automatic feed
# (we don't have Google's API): Aaron opens the page, clicks the "collect reviews" bookmark, and sends them here.
import datetime as dt

from models import db
from models.core import Account, SystemState
from models.reviews import Review

STALE_DAYS = 30
LABELS = {"google": "Google", "facebook": "Facebook"}


def _key(account, source):
    return f"reviews:{account.id}:{source}"


def mark(account, source):
    """Remember that a collection was imported today, even if it held nothing new. Doesn't commit."""
    row = db.session.get(SystemState, _key(account, source)) or SystemState(key=_key(account, source))
    row.value = dt.date.today().isoformat()
    db.session.add(row)
    if source == "google":
        from utils.review_count import clear
        clear(account)


def pages(only=None):
    """[{account, source, label, url, last, days, stale}] for every client page that reviews can be collected from."""
    added = {(a, s): when for a, s, when in db.session.query(Review.account_id, Review.source, db.func.max(Review.created_at))
             .group_by(Review.account_id, Review.source)}
    from utils.review_count import is_new
    out = []
    for a in [only] if only else Account.query.filter(Account.kind == "client", Account.status != "archived").order_by(Account.name):
        fb = (a.facebook_url or "").rstrip("/")
        for source, url in (("google", a.google_maps_url or a.google_reviews_url),
                            ("facebook", fb and (fb if fb.endswith("/reviews") else fb + "/reviews"))):
            if not url:
                continue
            row, when = db.session.get(SystemState, _key(a, source)), added.get((a.id, source))
            last = dt.date.fromisoformat(row.value) if row and row.value else when.date() if when else None
            new = source == "google" and is_new(a)
            days = (dt.date.today() - last).days if last else None
            out.append({"account": a, "source": source, "label": LABELS[source], "url": url, "last": last, "days": days, "new": new,
                        "stale": new or days is None or days >= STALE_DAYS})
    return out
