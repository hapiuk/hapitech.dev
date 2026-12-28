#!/bin/sh
# Run the tests in eight parts side by side: tests/run.sh
cd "$(dirname "$0")/.." && export FLASK_DEBUG=1
ids=$(.venv/bin/python -m pytest --collect-only -q | grep '::') || exit 1
for n in 0 1 2 3 4 5 6 7; do (echo "$ids" | awk "NR%8==$n" | tr '\n' '\0' | xargs -0 .venv/bin/python -m pytest -q -p no:cacheprovider > "/tmp/ht-part-$$-$n" 2>&1 || touch "/tmp/ht-part-$$-bad") & done
wait
tail -n 25 /tmp/ht-part-$$-[0-7]
[ ! -e "/tmp/ht-part-$$-bad" ]; r=$?; rm -f /tmp/ht-part-$$-*; exit $r
