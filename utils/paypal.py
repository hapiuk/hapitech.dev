# utils/paypal.py — PayPal Orders v2 for HapiTech's own invoices (standard library only). See docs/PAYMENTS.md.
# Settings: PAYPAL_CLIENT_ID, PAYPAL_SECRET, PAYPAL_MODE (sandbox | live), PAYPAL_WEBHOOK_ID. With no ID/secret there is
# simply no PayPal button. Secrets are never logged, stored or sent to a browser.
import base64
import json
import os
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import quote

HOSTS = {"sandbox": "https://api-m.sandbox.paypal.com", "live": "https://api-m.paypal.com"}
_token = {}
_lock = threading.Lock()


class PayPalError(Exception):
    """Message is safe to show a customer; .issue is PayPal's own code (e.g. ORDER_ALREADY_CAPTURED)."""
    def __init__(self, message, issue=""):
        super().__init__(message)
        self.issue = issue


def _env(name):
    return (os.getenv(name) or "").strip()


def mode():
    m = _env("PAYPAL_MODE").lower() or "sandbox"
    return m if m in HOSTS else "sandbox"


def ready():
    return bool(_env("PAYPAL_CLIENT_ID") and _env("PAYPAL_SECRET"))


def webhook_ready():
    return ready() and bool(_env("PAYPAL_WEBHOOK_ID"))


def _http(method, path, headers, raw):
    req = urllib.request.Request(HOSTS[mode()] + path, data=raw, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as res:
            return json.loads(res.read() or b"{}")
    except urllib.error.HTTPError as exc:
        issue = "ERROR"
        try:
            info = json.loads(exc.read())
            issue = (info.get("details") or [{}])[0].get("issue") or info.get("name") or "ERROR"
        except (ValueError, OSError, AttributeError, IndexError, TypeError):
            pass
        print(f"[PAYPAL] {method} {path.split('/')[2] if path.count('/') > 1 else path} failed: {exc.code} {issue}")
        raise PayPalError("PayPal refused that request. Please try again.", issue)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        print(f"[PAYPAL] unreachable ({type(exc).__name__})")
        raise PayPalError("PayPal isn't answering right now. Please try again in a minute.", "UNREACHABLE")


def _access():
    key = (mode(), _env("PAYPAL_CLIENT_ID"))
    with _lock:
        tok, until = _token.get(key, (None, 0))
        if not tok or time.time() > until:
            basic = base64.b64encode(f"{key[1]}:{_env('PAYPAL_SECRET')}".encode()).decode()
            d = _http("POST", "/v1/oauth2/token", {"Authorization": "Basic " + basic, "Accept": "application/json",
                                                   "Content-Type": "application/x-www-form-urlencoded"},
                      b"grant_type=client_credentials")
            tok = d["access_token"]
            _token[key] = (tok, time.time() + int(d.get("expires_in", 300)) - 60)
        return tok


def call(method, path, body=None, request_id=None):
    headers = {"Authorization": "Bearer " + _access(), "Accept": "application/json", "Content-Type": "application/json"}
    if request_id:
        headers["PayPal-Request-Id"] = request_id       # PayPal ignores a repeat of the same request
    return _http(method, path, headers, json.dumps(body or {}).encode() if method != "GET" else None)


def to_pence(value):
    """'19.99' -> 1999, without going through floating point."""
    whole, _, frac = str(value).partition(".")
    return int(whole) * 100 + int((frac + "00")[:2])


def create_order(pence, custom_id, description, return_url, cancel_url, request_id):
    """-> (PayPal order id, address to send the customer to)."""
    res = call("POST", "/v2/checkout/orders", {
        "intent": "CAPTURE",
        "purchase_units": [{"custom_id": custom_id, "description": description[:120],
                            "amount": {"currency_code": "GBP", "value": f"{pence // 100}.{pence % 100:02d}"}}],
        "payment_source": {"paypal": {"experience_context": {
            "brand_name": "HapiTech", "shipping_preference": "NO_SHIPPING", "user_action": "PAY_NOW",
            "return_url": return_url, "cancel_url": cancel_url}}}}, request_id=request_id)
    link = next((l["href"] for l in res.get("links", []) if l.get("rel") in ("payer-action", "approve")), None)
    if not res.get("id") or not link:
        raise PayPalError("PayPal couldn't start the payment. Please try again.")
    return res["id"], link


def _capture_info(res):
    try:
        cap = res["purchase_units"][0]["payments"]["captures"][0]
        return {"id": cap["id"], "status": cap["status"], "currency": cap["amount"]["currency_code"],
                "pence": to_pence(cap["amount"]["value"])}
    except (KeyError, IndexError, ValueError, TypeError):
        raise PayPalError("PayPal hasn't confirmed the payment yet.", "NO_CAPTURE")


def capture(order_id):
    path = "/v2/checkout/orders/" + quote(order_id, safe="")
    try:
        return _capture_info(call("POST", path + "/capture", request_id="ht-capture-" + order_id))
    except PayPalError as exc:
        if exc.issue != "ORDER_ALREADY_CAPTURED":
            raise
        return _capture_info(call("GET", path))


def refund(capture_id, pence, request_id):
    """Give back part or all of a payment. The same request_id never refunds twice. Returns PayPal's refund ID."""
    res = call("POST", "/v2/payments/captures/" + quote(capture_id, safe="") + "/refund",
               {"amount": {"currency_code": "GBP", "value": f"{pence // 100}.{pence % 100:02d}"}}, request_id=request_id)
    if res.get("status") not in ("COMPLETED", "PENDING"):
        raise PayPalError("PayPal didn't complete the refund.", res.get("status") or "")
    return res.get("id")


def webhook_genuine(headers, event):
    """Ask PayPal whether it really sent this webhook."""
    res = call("POST", "/v1/notifications/verify-webhook-signature", {
        "auth_algo": headers.get("PAYPAL-AUTH-ALGO", ""), "cert_url": headers.get("PAYPAL-CERT-URL", ""),
        "transmission_id": headers.get("PAYPAL-TRANSMISSION-ID", ""), "transmission_sig": headers.get("PAYPAL-TRANSMISSION-SIG", ""),
        "transmission_time": headers.get("PAYPAL-TRANSMISSION-TIME", ""), "webhook_id": _env("PAYPAL_WEBHOOK_ID"),
        "webhook_event": event})
    return res.get("verification_status") == "SUCCESS"
