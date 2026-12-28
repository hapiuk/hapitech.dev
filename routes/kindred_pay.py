# routes/kindred_pay.py — Kindred's payments go through HapiTech, so there is one PayPal app, one webhook and one test/live switch.
# Kindred's server (never a browser) calls these with the shared KINDRED_DASHBOARD_KEY. Kindred still owns its orders and checks
# every amount itself. An order made here carries Kindred's own order id, and only those can be captured or refunded here.
import hmac
import os
import re
import secrets
import threading

from flask import Blueprint, abort, jsonify, request, url_for

from utils import paypal
from utils.links import public_url

kindred_pay_bp = Blueprint("kindred_pay", __name__, url_prefix="/api/v1/kindred/pay")
ORDER = re.compile(r"[0-9a-f]{16}")
REF = re.compile(r"[A-Za-z0-9_-]{5,64}")
MOST = 20000                       # £200: far above any Kindred price, so a mistake can't charge someone thousands


def _allowed():
    key = (os.getenv("KINDRED_DASHBOARD_KEY") or "").strip()
    given = request.headers.get("Authorization", "")
    return len(key) >= 32 and hmac.compare_digest(given.encode(), b"Bearer " + key.encode())


@kindred_pay_bp.before_request
def guard():
    if not _allowed():
        abort(404)


@kindred_pay_bp.route("/config")
def config():
    return jsonify({"clientId": os.environ["PAYPAL_CLIENT_ID"].strip() if paypal.ready() else None, "mode": paypal.mode(),
                    "support": public_url(url_for("store.support")) if paypal.ready() else None})


def _ref(name, rule):
    value = (request.get_json(silent=True) or {}).get(name)
    if not isinstance(value, str) or not rule.fullmatch(value):
        abort(400)
    return value


def _ours(custom_id):
    if not ORDER.fullmatch(str(custom_id or "")):
        abort(404)


@kindred_pay_bp.route("/<action>", methods=["POST"])
def act(action):
    if action not in ("create", "capture", "refund") or not isinstance(request.get_json(silent=True), dict):
        abort(404)
    if not paypal.ready():
        return jsonify({"error": "PayPal is off."}), 503
    try:
        if action == "create":
            oid, pence = _ref("id", ORDER), request.json.get("pence")
            if type(pence) is not int or not 0 < pence <= MOST:
                abort(400)
            res = paypal.call("POST", "/v2/checkout/orders", {"intent": "CAPTURE", "purchase_units": [{
                "reference_id": oid, "custom_id": oid, "description": str(request.json.get("description") or "Kindred")[:120],
                "amount": {"currency_code": "GBP", "value": f"{pence // 100}.{pence % 100:02d}"}}]}, request_id=f"kindred-{oid}-{secrets.token_hex(6)}")
            return jsonify({"order": res["id"]})
        if action == "capture":
            order = _ref("order", REF)
            _ours(paypal.call("GET", "/v2/checkout/orders/" + order)["purchase_units"][0].get("custom_id"))
            return jsonify(paypal.capture(order))
        cap = _ref("capture", REF)
        _ours(paypal.call("GET", "/v2/payments/captures/" + cap).get("custom_id"))
        return jsonify({"status": paypal.call("POST", f"/v2/payments/captures/{cap}/refund", request_id="kindred-refund-" + cap).get("status", "")})
    except paypal.PayPalError as exc:
        return jsonify({"error": str(exc)}), 502
    except (KeyError, IndexError, TypeError):
        return jsonify({"error": "PayPal sent something unexpected."}), 502


def webhook(event):
    """PayPal says a Kindred buyer approved. Kindred takes the payment, in case they closed the page before it could.
    Told in the background: Kindred calls back here to capture, and must not wait for this request to end."""
    res = event.get("resource") or {}
    if event.get("event_type") != "CHECKOUT.ORDER.APPROVED":
        return "ignored"
    unit = (res.get("purchase_units") or [{}])[0]
    from utils import kindred
    if not ORDER.fullmatch(str(unit.get("custom_id") or "")) or not REF.fullmatch(str(res.get("id") or "")) or not kindred.ready():
        return "ignored"

    def tell():
        try:
            kindred._call("orders/approved", {"id": unit["custom_id"], "paypalOrderId": res["id"]})
        except kindred.KindredError as exc:
            print(f"[KINDRED] approved payment not finished: {exc}")
    threading.Thread(target=tell, daemon=True).start()
    return "passed to Kindred"
