#!/usr/bin/env bash
# Switch on PayPal for the store, invoices and Kindred together, after the new version is live: tools/paypal/switch-on.sh
# Updates Kindred's server file, gives both sides one shared key, restarts both and checks they can talk.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"; host="${HAPITECH_HOST:-hapitech-server}"
new="${KINDRED_SERVER:-$here/../../../kindred-dash/website/server.py}"
sum=$(sha256sum "$new" | cut -d' ' -f1)
ssh "$host" 'umask 077; mkdir -p ~/kindred-pay; cat > ~/kindred-pay/server.py' < "$new"
code=$(base64 -w0 "$here/switch_on.py")
echo "Now your server password (for sudo). Nothing shows while you type it."
exec ssh -t "$host" "sudo python3 -c \"import base64;exec(base64.b64decode('$code'))\" \$HOME/kindred-pay/server.py $sum"
