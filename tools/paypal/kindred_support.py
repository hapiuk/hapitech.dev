# Runs on the server through kindred-support.sh. Adds the optional-support line to Kindred's order page.
# It changes three sentences in the live files and nothing else, so no unreleased Kindred work goes out with it.
import os, shutil, subprocess, sys, time
import urllib.request

SITE = "/opt/kindred/website/"
CHANGES = [('server.py', "return dict(clientId=self.paypal.client_id, mode=self.paypal.mode, currency='GBP') if self.can_pay(address) else None", "return dict(clientId=self.paypal.client_id, mode=self.paypal.mode, currency='GBP', support=self.paypal.config().get('support')) if self.can_pay(address) else None"), ('site/flows.js', "price ? ` · ${price}` : ''), note, buttons,", "price ? ` · ${price}` : ''), note, buttons,\n    member?.paypal?.support ? el('p', { class: 'kf-quiet' }, 'All updates are free. If you’d like to help with our server costs and future updates, you can ', el('a', { href: member.paypal.support, target: '_blank', rel: 'noopener', text: 'support us for £4.99 a month' }), '. It’s optional.') : '',"), ('site/index.html', 'No subscriptions or in-app purchases.', 'All updates are free, and there are no in-app purchases.')]


def run(*args):
    return subprocess.run(args, capture_output=True).returncode == 0


def write(path, text):                          # same file, so its owner and permissions stay as they are
    with open(path, "r+", encoding="utf-8") as f:
        f.write(text); f.truncate()


def up():
    for _ in range(10):
        try:
            with urllib.request.urlopen("https://hapitech.dev/kindred/flows.js", timeout=10) as r:
                return b"kf-quiet" in r.read()
        except OSError:
            time.sleep(1.5)
    return False


todo = {}
for name, old, new in CHANGES:
    text = open(SITE + name, encoding="utf-8").read()
    if new in text:
        continue
    if text.count(old) != 1:
        sys.exit(f"Kindred's {name} isn't the version this was made for. Nothing was changed. Tell Claude.")
    todo[name] = (text, text.replace(old, new))
if not todo:
    sys.exit("Already done. Nothing to change.")
keep = "/opt/kindred/before-support-" + time.strftime("%Y%m%d-%H%M%S")
os.mkdir(keep, 0o700)
for name, (_, new) in todo.items():
    shutil.copy2(SITE + name, os.path.join(keep, os.path.basename(name)))
    write(SITE + name, new)
if run("systemctl", "restart", "kindred") and up() and run("systemctl", "is-active", "--quiet", "kindred"):
    print("Done. Kindred's payment step now says updates are free and links to the optional support.")
else:
    for name, (old, _) in todo.items():
        write(SITE + name, old)
    run("systemctl", "restart", "kindred")
    sys.exit("Kindred didn't come back properly, so I put the old files back. Tell Claude.")
