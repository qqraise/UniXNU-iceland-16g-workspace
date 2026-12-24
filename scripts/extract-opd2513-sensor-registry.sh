#!/usr/bin/env bash
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Extract OPD2513 Android sensor configuration + persist registry + soc0 attributes
# into inputs/sensors/registry.pack (SSCPACK1, machine-local, never committed).
#
#   ./scripts/extract-opd2513-sensor-registry.sh                 # via adb (root if needed)
#   ./scripts/extract-opd2513-sensor-registry.sh --from-dir DIR  # pre-pulled odm/, vendor/, mnt/, sys/
#   ./scripts/extract-opd2513-sensor-registry.sh --tar FILE [--soc0 FILE]
set -euo pipefail
WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="${ICELAND_SENSOR_REGISTRY_PACK:-$WS_ROOT/inputs/sensors/registry.pack}"
TAR=""
DIR=""
SOC0=""
while [ $# -gt 0 ]; do
  case "$1" in
    --out) OUT="$2"; shift 2 ;;
    --tar) TAR="$2"; shift 2 ;;
    --from-dir) DIR="$2"; shift 2 ;;
    --soc0) SOC0="$2"; shift 2 ;;
    -h|--help) grep '^#' "$0" | head -10; exit 0 ;;
    *) echo "extract-opd2513-sensor-registry: unknown argument $1" >&2; exit 2 ;;
  esac
done

if [ -n "$TAR" ] || [ -n "$DIR" ]; then
  args=()
  [ -n "$TAR" ] && args+=(--tar "$TAR")
  [ -n "$DIR" ] && args+=(--root "$DIR")
  [ -n "$SOC0" ] && args+=(--soc0 "$SOC0")
  python3 "$WS_ROOT/scripts/pack-sensor-registry.py" "${args[@]}" --out "$OUT"
  exit 0
fi

ADB="${ADB:-adb}"
TMP="$WS_ROOT/build/sensor-registry-extract"
rm -rf "$TMP"; mkdir -p "$TMP"
if ! "$ADB" get-state >/dev/null 2>&1; then
  echo "extract-opd2513-sensor-registry: no adb device (use --from-dir or --tar with pre-pulled files)" >&2
  exit 1
fi

PATHS="odm/etc/sensors/config odm/etc/sensor/config vendor/etc/sensors/config vendor/etc/sensors/sns_reg_config mnt/vendor/persist/sensors/registry"
tar_cmd="tar -C / -cf - $PATHS 2>/dev/null"
# Try root ADB shell first, then user-readable paths.
for variant in "su 0" "su -c" ""; do
  rm -f "$TMP/platform.tar"
  if [ "$variant" = "su -c" ]; then
    "$ADB" exec-out su -c "$tar_cmd" > "$TMP/platform.tar" 2>/dev/null || true
  elif [ -n "$variant" ]; then
    "$ADB" exec-out $variant "$tar_cmd" > "$TMP/platform.tar" 2>/dev/null || true
  else
    "$ADB" exec-out sh -c "$tar_cmd" > "$TMP/platform.tar" 2>/dev/null || true
  fi
  if [ -s "$TMP/platform.tar" ] && python3 - "$TMP/platform.tar" <<'PY'
import sys, tarfile
try:
    with tarfile.open(sys.argv[1]) as t:
        sys.exit(0 if any(m.isfile() for m in t.getmembers()) else 1)
except Exception:
    sys.exit(1)
PY
  then break; fi
done

# soc0 attributes are usually world-readable; collect the safe whitelist only.
: > "$TMP/soc0.txt"
for n in soc_id revision machine family platform_subtype platform_subtype_id platform_version hw_platform; do
  v="$("$ADB" shell "cat /sys/devices/soc0/$n 2>/dev/null" 2>/dev/null | tr -d '\r\n' || true)"
  if [ -n "$v" ]; then printf '%s=%s\n' "$n" "$v" >> "$TMP/soc0.txt"; fi
done

if [ ! -s "$TMP/platform.tar" ]; then
  echo "extract-opd2513-sensor-registry: adb tar failed (device needs root or paths unreadable)." >&2
  echo "  Pull manually as root into build/sensor-registry-extract/root/ preserving odm/, vendor/, mnt/, sys/" >&2
  echo "  then rerun: $0 --from-dir build/sensor-registry-extract/root --soc0 <soc0.txt>" >&2
  exit 1
fi

args=(--tar "$TMP/platform.tar")
[ -s "$TMP/soc0.txt" ] && args+=(--soc0 "$TMP/soc0.txt")
python3 "$WS_ROOT/scripts/pack-sensor-registry.py" "${args[@]}" --out "$OUT"
