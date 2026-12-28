#!/usr/bin/env bash
# Add "updates are free, support is optional" to Kindred's payment step on the live site: tools/paypal/kindred-support.sh
set -euo pipefail
code=$(base64 -w0 "$(cd "$(dirname "$0")" && pwd)/kindred_support.py")
echo "Now your server password (for sudo). Nothing shows while you type it."
exec ssh -t "${HAPITECH_HOST:-hapitech-server}" "sudo python3 -c \"import base64;exec(base64.b64decode('$code'))\""
