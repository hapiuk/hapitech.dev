# Runs on the server through switch-on.sh. Never prints a key.
import hashlib, json, os, re, secrets, shutil, subprocess, sys, time, urllib.error, urllib.request

HAPI, KIN = "/etc/hapitech/hapitech.env", "/etc/kindred/kindred.env"
STORE = "/opt/hapitech/apps/hapi/hapitech/routes/kindred_pay.py"
LIVE = "/opt/kindred/website/server.py"
KNOWN = "c597d0b1dd5aafb3627c7628b5fdf9de74ac1f19086a1a16d1fd2840e72f66a5"      # the Kindred version this was built for
NAME = "KINDRED_DASHBOARD_KEY"


def read(path):
    with open(path) as f:
        return f.read()


def write(path, text):                          # same file, so its owner and permissions stay as they are
    with open(path, "r+") as f:
        f.write(text); f.truncate()


def get(text, name):
    m = re.search(r"^\s*(?:export\s+)?%s=(.*)$" % name, text, re.M)
    return m.group(1).strip().strip("\"'") if m else ""


def put(text, name, value):
    keep = [l for l in text.splitlines() if not re.match(r"\s*(export\s+)?%s\s*=" % name, l)]
    return "\n".join(keep + [f"{name}={value}"]) + "\n"


def run(*args):
    return subprocess.run(args, capture_output=True, text=True).returncode == 0


def fetch(url, key):
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + key})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def check(url, key, tries=8):
    for _ in range(tries):
        try:
            return fetch(url, key)
        except (urllib.error.URLError, OSError, ValueError):
            time.sleep(1.5)
    return None


def main(new, want):
    code = open(new, "rb").read()
    if hashlib.sha256(code).hexdigest() != want:
        sys.exit("The Kindred file didn't copy properly. Nothing was changed. Run this again.")
    if not os.path.exists(STORE):
        sys.exit("The new HapiTech version isn't on the server yet. Nothing was changed.")
    hapi, kin = read(HAPI), read(KIN)
    missing = [n for n in ("PAYPAL_CLIENT_ID", "PAYPAL_SECRET", "PAYPAL_WEBHOOK_ID", "PAYPAL_MODE") if not get(hapi, n)]
    if missing:
        sys.exit("PayPal isn't set up on the server yet. Run tools/paypal/setup.sh first. Nothing was changed.")
    now = hashlib.sha256(open(LIVE, "rb").read()).hexdigest()
    if now not in (KNOWN, want):
        sys.exit("Kindred's live file isn't the version this was made for. Nothing was changed. Tell Claude.")
    key = next((k for k in (get(hapi, NAME), get(kin, NAME)) if len(k) >= 32), "") or secrets.token_hex(32)
    write(HAPI, put(hapi, NAME, key))
    write(KIN, put(kin, NAME, key))
    old = None
    if now != want:
        old = "/opt/kindred/server.py.before-" + time.strftime("%Y%m%d-%H%M%S")
        shutil.copy2(LIVE, old)
        write_bytes(LIVE, code)
    print("Restarting HapiTech and Kindred...")
    ok = run("systemctl", "restart", "hapitech")
    ok2 = run("systemctl", "restart", "kindred")
    time.sleep(2)
    if not ok2 or not run("systemctl", "is-active", "--quiet", "kindred") or check("https://hapitech.dev/kindred/api/dashboard/orders", key) is None:
        if old:
            write_bytes(LIVE, open(old, "rb").read())
            run("systemctl", "restart", "kindred")
        sys.exit("Kindred didn't come back properly, so I put its old version back. Tell Claude.")
    pay = check("https://hapitech.dev/api/v1/kindred/pay/config", key)
    if not ok or not pay or not pay.get("clientId"):
        sys.exit("Kindred is fine, but HapiTech isn't answering about PayPal. Tell Claude.")
    print(f"Done. PayPal is in {pay['mode']} mode for the store, invoices and Kindred.")
    if pay["mode"] != "live":
        print("Only you can pay in test mode. Kindred customers can still order, and pay once you switch to live.")


def write_bytes(path, data):
    with open(path, "r+b") as f:
        f.write(data); f.truncate()


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
