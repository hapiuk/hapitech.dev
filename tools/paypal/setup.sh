#!/usr/bin/env bash
# Put the PayPal keys on the server: tools/paypal/setup.sh          (sandbox, pretend money)
#                                    tools/paypal/setup.sh live     (real money)
# Asks for the keys on the server itself. They are never saved on this computer or shown on screen.
set -euo pipefail
mode="${1:-sandbox}"
case "$mode" in sandbox|live) ;; *) echo "Use: setup.sh   or   setup.sh live"; exit 1;; esac
code=$(base64 -w0 "$(dirname "$0")/setup.py")
echo "First, your server password (for sudo). Nothing shows while you type it."
exec ssh -t "${HAPITECH_HOST:-hapitech-server}" "sudo python3 -c \"import base64;exec(base64.b64decode('$code'))\" $mode"
