# utils/buyers.py — how a store customer proves an order is theirs: a 6-digit code sent to the email they ordered with.
# They have no account and no password. The proof lives in their session, apart from the dashboard login, and opens only the store's
# own order pages. Codes work like the login codes: single use, 10 minutes, five tries, limited per email and per visitor.
import datetime as dt
import hashlib
import hmac
import secrets

from flask import current_app, session
from flask_login import current_user

from models import db
from models.core import LoginAttempt
from models.store import StoreOrder, Supporter
from utils.security import LOGIN_WINDOW, ip_key, record_login

CODE_TTL, STAY = dt.timedelta(minutes=10), dt.timedelta(hours=24)
JUST_BOUGHT = dt.timedelta(hours=2)
SENDS, TRIES, PER_VISITOR = 5, 5, 20


class CodeError(Exception):
    """Message is safe to show."""


def clean(email):
    return (email or "").strip().lower()[:240]


def admin():
    return bool(current_user and current_user.is_authenticated and current_user.is_admin)


def email():
    """The email this visitor has proved is theirs, or None."""
    b = session.get("buyer")
    if b and b.get("until", "") > dt.datetime.utcnow().isoformat():
        return b["e"]
    return clean(current_user.email) if current_user and current_user.is_authenticated else None


def orders(address):
    return StoreOrder.query.filter(db.func.lower(StoreOrder.email) == clean(address), StoreOrder.status != "unpaid").order_by(StoreOrder.id.desc()).all()


def supporting(address):
    return Supporter.query.filter(db.func.lower(Supporter.email) == clean(address), Supporter.status != "pending").order_by(Supporter.id.desc()).all()


def bought_here(o):
    """This browser made the order, so its receipt opens without a code for the next couple of hours."""
    now = dt.datetime.utcnow()
    session["bought"] = {**{k: v for k, v in session.get("bought", {}).items() if v > now.isoformat()}, str(o.id): (now + JUST_BOUGHT).isoformat()}


def may_open(o):
    return admin() or session.get("bought", {}).get(str(o.id), "") > dt.datetime.utcnow().isoformat() or email() == clean(o.email)


def _count(kind, address=None):
    q = LoginAttempt.query.filter(LoginAttempt.kind == kind, LoginAttempt.created_at >= dt.datetime.utcnow() - LOGIN_WINDOW)
    return q.filter(LoginAttempt.email == address if address else LoginAttempt.ip == ip_key()).count()


def _hash(address, code):
    return hmac.new(current_app.config["SECRET_KEY"].encode(), f"store:{address}:{code}".encode(), hashlib.sha256).hexdigest()


def send_code(address):
    """Email a code if the address has orders. The answer never says whether it does. Returns the code only in local test mode."""
    address = clean(address)
    if _count("store-send", address) >= SENDS or _count("store-send") >= PER_VISITOR:
        raise CodeError("Too many codes asked for. Please wait 15 minutes and try again.")
    record_login(address, True, "store-send")
    code = f"{secrets.randbelow(1_000_000):06d}"
    known = bool(orders(address) or supporting(address))
    session["buyer_code"] = {"e": address, "h": _hash(address, code) if known else "", "exp": (dt.datetime.utcnow() + CODE_TTL).isoformat()}
    if not known:
        return None
    from utils import email_html
    try:
        email_html.send(address, f"Your HapiTech order code: {code}", heading="Your order code", lines=["Type this code on the page to open your orders. It works for 10 minutes."], code=code,
                        after=["Didn't ask for it? You can ignore this email. Nobody can open your orders without the code."])
    except Exception as exc:
        print(f"[STORE code] {type(exc).__name__}")
        raise CodeError("We couldn't send the email just now. Please try again shortly.")
    return code if current_app.config.get("MAIL_MODE") == "log" else None


def check_code(code):
    c = session.get("buyer_code")
    if not c or c["exp"] < dt.datetime.utcnow().isoformat():
        session.pop("buyer_code", None)
        raise CodeError("That code has expired. Ask for a new one.")
    if _count("store-fail", c["e"]) >= TRIES or _count("store-fail") >= PER_VISITOR:
        raise CodeError("Too many wrong codes. Please wait 15 minutes and try again.")
    digits = "".join(ch for ch in code or "" if ch.isdigit())
    if not c["h"] or not hmac.compare_digest(c["h"], _hash(c["e"], digits)):
        record_login(c["e"], True, "store-fail")          # "True" keeps it out of the dashboard login's own limit
        raise CodeError("That code isn't right. Check the email and try again.")
    session.pop("buyer_code", None)
    session["buyer"] = {"e": c["e"], "until": (dt.datetime.utcnow() + STAY).isoformat()}


def leave():
    for k in ("buyer", "buyer_code", "bought"):
        session.pop(k, None)
