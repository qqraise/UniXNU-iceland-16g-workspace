#!/usr/bin/env bash
# Fetch live kernel/driver ring (/klog), status (/status), and compact syslog (/syslog)
# directly from a running iPadOS 27 OPD2513 device running unixnu-logd (TCP :8099).
# Usage: scripts/pull-ipados-log.sh <ipad-ip> [tag]
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "usage: $0 <ipad-ip> [tag]" >&2
  exit 1
fi

IP="$1"
TAG="${2:-live}"
WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT_DIR="$WS_ROOT/inputs/gate-evidence-ipados27"
STAMP="$(date +%Y%m%d-%H%M%S)"
BASE="$OUT_DIR/live-${STAMP}-${TAG}"
mkdir -p "$OUT_DIR"

echo "==> GET http://${IP}:8099/status"
curl -fsS --max-time 8 "http://${IP}:8099/status" | tee "${BASE}-status.txt"

echo "==> GET http://${IP}:8099/klog -> ${BASE}-klog.txt"
curl -fsS --max-time 15 "http://${IP}:8099/klog" -o "${BASE}-klog.txt"
echo "    saved $(wc -c < "${BASE}-klog.txt" | tr -d ' ') bytes, $(wc -l < "${BASE}-klog.txt" | tr -d ' ') lines"

echo "==> GET http://${IP}:8099/syslog?last=5m -> ${BASE}-syslog.txt"
if curl -fsS --max-time 20 "http://${IP}:8099/syslog?last=5m" -o "${BASE}-syslog.txt"; then
  echo "    saved $(wc -c < "${BASE}-syslog.txt" | tr -d ' ') bytes"
else
  echo "    (syslog unavailable on this build)"
fi

echo "==> Summary (privacy-safe):"
grep -iE "wifi|en0|ath12k|NativeIOA2|audio|button|NativeHid|usb|icedpu|\[exit\]|PANIC|crash" "${BASE}-klog.txt" \
  | grep -vE "ssid=|bssid=|powerlogHelperd|ioctl type 103|status t=" \
  | tail -n 60 || true
