# Runs on the server through setup.sh. Checks the keys with PayPal, saves them, restarts HapiTech.
import base64, getpass, json, os, re, subprocess, sys, urllib.error, urllib.parse, urllib.request

ENV = "/etc/hapitech/hapitech.env"
STORE = "/opt/hapitech/apps/hapi/hapitech/utils/store.py"
HOOK = "https://hapitech.dev/api/v1/paypal/webhook"
NEED = {"CHECKOUT.ORDER.APPROVED", "PAYMENT.CAPTURE.COMPLETED", "PAYMENT.CAPTURE.REFUNDED"}


def call(host, path, auth, data=None):
    req = urllib.request.Request(host + path, data=data, headers={"Authorization": auth, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def ask(label, hidden=False):
    while True:
        v = (getpass.getpass if hidden else input)(label).strip()
        if re.fullmatch(r"[A-Za-z0-9_-]{20,200}", v):
            return v
        print("That doesn't look right. Copy it again with PayPal's copy button.")


def save(text, values):
    keep = [l for l in text.splitlines() if not re.match(r"\s*(export\s+)?(%s)\s*=" % "|".join(values), l)]
    return "\n".join(keep + [f"{k}={v}" for k, v in values.items()]) + "\n"


def main(mode):
    host = "https://api-m.paypal.com" if mode == "live" else "https://api-m.sandbox.paypal.com"
    store = os.path.exists(STORE)
    if mode == "live" and not store:
        sys.exit("The store isn't on the server yet, so don't go live. Nothing was changed.")
    print(f"\nPayPal {mode} keys. In PayPal, open Apps & Credentials, {mode.capitalize()}, then your HapiTech app.\n")
    cid = ask("Paste the Client ID, then Enter: ")
    secret = ask("Paste the Secret, then Enter (nothing will show): ", hidden=True)
    try:
        tok = call(host, "/v1/oauth2/token", "Basic " + base64.b64encode(f"{cid}:{secret}".encode()).decode(), b"grant_type=client_credentials")["access_token"]
        hooks = call(host, "/v1/notifications/webhooks", "Bearer " + tok).get("webhooks", [])
    except urllib.error.HTTPError as e:
        sys.exit(f"PayPal refused those keys ({e.code}). Check they're from the {mode} app. Nothing was changed.")
    except (urllib.error.URLError, OSError):
        sys.exit("Couldn't reach PayPal. Nothing was changed. Try again in a minute.")
    print("PayPal accepted the keys.")
    hook = next((h for h in hooks if h.get("url", "").rstrip("/") == HOOK), None)
    if not hook:
        sys.exit(f"But this app has no webhook to {HOOK}\nAdd it in the app, then run this again. Nothing was changed.")
    got = {e.get("name") for e in hook.get("event_types", [])}
    if "*" not in got and NEED - got:
        sys.exit("But the webhook is missing: " + ", ".join(sorted(NEED - got)) + "\nTick them in the app, then run this again. Nothing was changed.")
    more = {"BILLING.SUBSCRIPTION.ACTIVATED", "BILLING.SUBSCRIPTION.CANCELLED", "BILLING.SUBSCRIPTION.SUSPENDED", "BILLING.SUBSCRIPTION.EXPIRED", "PAYMENT.SALE.COMPLETED", "PAYMENT.SALE.REFUNDED"}
    if "*" not in got and more - got:
        print("Optional: tick these too, so monthly support updates at once instead of once a day: " + ", ".join(sorted(more - got)))
    print("Found your webhook, with the right events.")
    with open(ENV, "r+") as f:                 # same file, so its owner and permissions stay as they are
        new = save(f.read(), {"PAYPAL_CLIENT_ID": cid, "PAYPAL_SECRET": secret, "PAYPAL_WEBHOOK_ID": hook["id"], "PAYPAL_MODE": mode})
        f.seek(0); f.write(new); f.truncate()
    print("Saved.")
    if not store:
        print("Not switched on yet: the store has to go live first. After that, run tools/paypal/switch-on.sh")
        return
    subprocess.run(["systemctl", "restart", "hapitech"], check=True)
    print("HapiTech restarted. " + ("The store and Kindred now take real payments." if mode == "live" else "Test mode: only you can pay. Try buying something."))


if __name__ == "__main__":
    try:
        main(sys.argv[1])
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nStopped. Nothing was changed.")
