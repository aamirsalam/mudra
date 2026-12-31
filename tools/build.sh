#!/usr/bin/env bash
# Prepares public/ for one environment. Usage: tools/build.sh test|prod <version>
# Demo data goes into the TEST build only; a PROD build that contains any stops here, before anything is deployed.
set -euo pipefail
TARGET=${1:?test or prod}; VERSION=${2:?version}
cd "$(dirname "$0")/.."
case "$TARGET" in test|prod) ;; *) echo "Unknown target: $TARGET" >&2; exit 1;; esac

cp "env/$TARGET.js" public/config.js
sed -i "s/__BUILD__/$VERSION/g" public/sw.js public/index.html public/app.js

LIVE=mudra-academy   # her Firebase project
if grep -q "projectId: '$LIVE'" public/config.js; then IS_LIVE=1; else IS_LIVE=0; fi
if [ "$TARGET" = prod ] || [ "$IS_LIVE" = 1 ]; then
  if [ "$TARGET" != prod ]; then echo "STOP: the test build points at the live project" >&2; exit 1; fi
  if [ -e public/demo-data.js ] || grep -rIl MUDRA_DEMO_DATA public >&2; then echo "STOP: demo data found in the PROD build" >&2; exit 1; fi
  echo "PROD build: no demo data"
else
  cp demo/demo-data.js public/demo-data.js
  echo "TEST build: demo data included"
fi
