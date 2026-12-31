#!/bin/sh
# Reproducible local verification for the independent cloud repository.
#
# Prerequisites (or use a clean clone + fresh installs):
#   - apps/api/.venv with apps/api/requirements.txt and pytest
#   - apps/web/node_modules from npm ci
#   - host cc, python3, Docker + touareg-qnx-build:local and QNX_TARGET for --build
#
# Usage:
#   sh tools/verify.sh          # source/build-artifact gates, no network
#   sh tools/verify.sh --build  # also recompile the QNX agent and J9 collector
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

PY=${CLOUD_VERIFY_PYTHON:-"$ROOT/apps/api/.venv/bin/python"}
if [ ! -x "$PY" ]; then
    echo "ERROR: Python test environment missing: $PY" >&2
    echo "Create it with: python3 -m venv apps/api/.venv && apps/api/.venv/bin/python -m pip install -r apps/api/requirements.txt pytest" >&2
    exit 2
fi
if [ ! -d "$ROOT/apps/web/node_modules" ]; then
    echo "ERROR: apps/web/node_modules missing; run npm ci in apps/web" >&2
    exit 2
fi

echo "=== API tests ==="
(cd apps/api && "$PY" -m pytest -q tests)

echo "=== Signer service tests ==="
(cd apps/signer && "$PY" -m pytest -q tests)

echo "=== PWA tests + build ==="
(cd apps/web && npm test && npm run build)

echo "=== Installer, provisioning and helper tests ==="
"$PY" -m pytest -q \
    edge/installer/tests \
    tools/tests/test_cloudagent_install.py \
    tools/tests/test_cloudsense_install.py \
    tools/tests/test_ota_release.py \
    tools/tests/test_ota_agent_e2e.py \
    tools/cloud-check/test_check.py

echo "=== Updater host test ==="
cc -std=c99 -Wall -Wextra -Werror -I. tools/tests/test_updater.c -o /tmp/touareg_cloud_test_updater
/tmp/touareg_cloud_test_updater

echo "=== Independence and QNX/J9 gates ==="
python3 tools/check_independence.py
python3 tools/check_qnx_sh.py
python3 tools/check_qnx_abi.py
python3 tools/check_j9_jar.py --pkg cloudtouareg.sense \
    edge/packages/VW_CTS/Update/CloudTouaregSense.jar

if [ "${1:-}" = "--build" ]; then
    echo "=== Rebuild collector (J9) ==="
    JDK8=${JDK8:-$(/usr/libexec/java_home -v 1.8 2>/dev/null || true)}
    if [ -z "$JDK8" ]; then
        echo "ERROR: JDK 8 not found; set JDK8" >&2
        exit 2
    fi
    JDK8="$JDK8" edge/cloudsense/build.sh
    cp edge/cloudsense/out/CloudTouaregSense.jar \
       edge/packages/VW_CTS/Update/CloudTouaregSense.jar
    echo "=== Rebuild agent (QNX) ==="
    python3 edge/cloudagent/build.py
    python3 tools/check_qnx_abi.py
    python3 tools/check_j9_jar.py --pkg cloudtouareg.sense \
        edge/packages/VW_CTS/Update/CloudTouaregSense.jar
fi

echo "VERIFY PASSED"
