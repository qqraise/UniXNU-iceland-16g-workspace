#!/usr/bin/env bash
# Pull the real device firmware blobs for the iPadOS 27.0.1 (24A446) `iceland`
# port from a connected OnePlus Pad 3 Pro (OPD2513) into inputs/ (machine-local,
# never committed), then verify them against the build gates.
#
#   ./scripts/pull-ipados27-firmware.sh --adb [--serial SERIAL] [--skip-fdt]
#                                       [--record-gpu-shas]
#
# Pulls:
#   /vendor/firmware/gen80200_{gmu.bin,sqe.fw,aqe.fw,zap.mbn}   -> inputs/gpu-fw/
#   /odm/firmware/tp/25926/FW_NT36536_HUAXING.img
#     (fallback /vendor/firmware/FW_NT36536_HUAXING.img)        -> inputs/touch-fw/
#   /vendor/firmware/vpu40_2v.mbn                               -> inputs/video-fw/
#   /sys/firmware/fdt (root)                                    -> inputs/uefi-inputs/
#     and, when the 16GB window check passes, installed into
#     checkouts-ipados27/uefi-iceland/.../FdtBlob/oneplus-iceland.dtb
#
# The GPU blobs are SHA-256 gated by EXPECTED_FIRMWARE in
# device-ipados27/package/build-iceland-adreno840.py (synced into the clone by
# scripts/apply-phase1-fixes.sh). If the device ships blobs whose hashes differ
# from the recorded ones, re-run with --record-gpu-shas to adopt the device's
# real hashes (updates the overlay, the clone copy and scripts/check-inputs.sh;
# commit the change afterwards).
set -euo pipefail

WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PATH="/opt/homebrew/bin:$PATH"

INPUTS="$WS_ROOT/inputs"
ADRENO_OVERLAY="$WS_ROOT/device-ipados27/package/build-iceland-adreno840.py"
ADRENO_CLONE="$WS_ROOT/checkouts-ipados27/UniXNU-iceland/package/build-iceland-adreno840.py"
CHECK_INPUTS="$WS_ROOT/scripts/check-inputs.sh"
UEFI_FDTBLOB="$WS_ROOT/checkouts-ipados27/uefi-iceland/Platforms/OnePlus/icelandPkg/FdtBlob/oneplus-iceland.dtb"

USE_ADB=0 SERIAL="" SKIP_FDT=0 RECORD=0
while [ $# -gt 0 ]; do
  case "$1" in
    --adb) USE_ADB=1; shift ;;
    --serial) SERIAL="$2"; shift 2 ;;
    --skip-fdt) SKIP_FDT=1; shift ;;
    --record-gpu-shas) RECORD=1; shift ;;
    -h|--help) grep '^#' "$0" | tail -n +2 | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "ERROR: unknown option $1" >&2; exit 1 ;;
  esac
done

if [ "$USE_ADB" -ne 1 ]; then
  echo "ERROR: pass --adb (connect the OPD2513 with USB debugging enabled)." >&2
  echo "       Usage: $0 --adb [--serial SERIAL] [--skip-fdt] [--record-gpu-shas]" >&2
  exit 1
fi

ADB=(adb)
[ -n "$SERIAL" ] && ADB=(adb -s "$SERIAL")
if ! "${ADB[@]}" get-state >/dev/null 2>&1; then
  echo "ERROR: no adb device found (check 'adb devices')." >&2
  exit 1
fi

# Touch (/odm) and the live FDT (/sys/firmware/fdt) need root; GPU blobs do not.
if ! "${ADB[@]}" shell 'id -u' 2>/dev/null | tr -d '\r' | grep -qx 0; then
  echo "==> Requesting adb root (needed for /odm firmware and /sys/firmware/fdt)..."
  "${ADB[@]}" root >/dev/null 2>&1 || true
  sleep 2
  "${ADB[@]}" wait-for-device
fi

mkdir -p "$INPUTS/gpu-fw" "$INPUTS/touch-fw" "$INPUTS/video-fw" "$INPUTS/uefi-inputs"

miss=0

# ----------------------- Adreno 840 GPU blobs -----------------------
echo "==> Pulling Adreno 840 firmware from /vendor/firmware/ into inputs/gpu-fw/"
for f in gen80200_gmu.bin gen80200_sqe.fw gen80200_aqe.fw gen80200_zap.mbn; do
  if "${ADB[@]}" pull "/vendor/firmware/$f" "$INPUTS/gpu-fw/$f" >/dev/null 2>&1; then
    echo "  [OK] $f"
  else
    echo "  [WARN] pull /vendor/firmware/$f failed"
    miss=$((miss + 1))
  fi
done

# ----------------------- NT36536 touch firmware -----------------------
echo "==> Pulling NT36536 touch firmware (odm first, vendor fallback)"
touch_ok=0
for path in /odm/firmware/tp/25926/FW_NT36536_HUAXING.img /vendor/firmware/FW_NT36536_HUAXING.img; do
  if "${ADB[@]}" pull "$path" "$INPUTS/touch-fw/FW_NT36536_HUAXING.img" >/dev/null 2>&1; then
    echo "  [OK] $path"
    touch_ok=1
    break
  fi
done
if [ "$touch_ok" -ne 1 ]; then
  echo "  [WARN] touch firmware not found under /odm or /vendor"
  miss=$((miss + 1))
fi

# ----------------------- Iris VPU 4.0 firmware -----------------------
if "${ADB[@]}" shell '[ -f /vendor/firmware/vpu40_2v.mbn ]' >/dev/null 2>&1; then
  if "${ADB[@]}" pull /vendor/firmware/vpu40_2v.mbn "$INPUTS/video-fw/vpu40_2v.mbn" >/dev/null 2>&1; then
    echo "  [OK] /vendor/firmware/vpu40_2v.mbn"
  else
    echo "  [WARN] pull vpu40_2v.mbn failed"
    miss=$((miss + 1))
  fi
else
  echo "  [WARN] /vendor/firmware/vpu40_2v.mbn not present on device (needed later by icevideo=1)"
fi

# ----------------------- Live 16GB FDT -----------------------
if [ "$SKIP_FDT" -ne 1 ]; then
  FDT_LOCAL="$INPUTS/uefi-inputs/oneplus-iceland-16gb.dtb"
  if "${ADB[@]}" shell '[ -r /sys/firmware/fdt ]' >/dev/null 2>&1 \
     && "${ADB[@]}" pull /sys/firmware/fdt "$FDT_LOCAL" >/dev/null 2>&1; then
    echo "  [OK] live FDT -> $FDT_LOCAL"
    if [ -f "$WS_ROOT/scripts/checks/check-uefi-text.py" ]; then
      if python3 "$WS_ROOT/scripts/checks/check-uefi-text.py" --dtb "$FDT_LOCAL"; then
        if [ -f "$UEFI_FDTBLOB" ] && ! cmp -s "$FDT_LOCAL" "$UEFI_FDTBLOB"; then
          cp "$UEFI_FDTBLOB" "$UEFI_FDTBLOB.previous"
          echo "    Previous FdtBlob backed up to $UEFI_FDTBLOB.previous"
        fi
        cp "$FDT_LOCAL" "$UEFI_FDTBLOB"
        echo "==> Installed 16GB FDT: $UEFI_FDTBLOB"
      else
        echo "  [WARN] FDT failed the 16GB high-memory window check; kept in inputs/ only."
        echo "         Do NOT install it over the clone FdtBlob (a 12GB capture breaks 16GB boot)."
      fi
    fi
  else
    echo "  [WARN] could not pull /sys/firmware/fdt (needs adb root); skipping FDT"
  fi
fi

# ----------------------- SHA-256 gate vs EXPECTED_FIRMWARE -----------------------
echo "==> Comparing GPU blobs against EXPECTED_FIRMWARE (build-iceland-adreno840.py)"
mismatch_report="$(python3 - "$ADRENO_OVERLAY" "$INPUTS/gpu-fw" <<'PY'
import hashlib, re, sys
from pathlib import Path

src = Path(sys.argv[1]).read_text()
fw_dir = Path(sys.argv[2])
m = re.search(r'EXPECTED_FIRMWARE = \{(.*?)\}', src, re.S)
if not m:
    print('ERROR: EXPECTED_FIRMWARE block not found in ' + str(sys.argv[1]))
    raise SystemExit(2)
entries = re.findall(r"'(\w+)':\s*\('([^']+)',\s*'([0-9a-f]{64})'\)", m.group(1))
bad = []
for _sym, fname, want in entries:
    path = fw_dir / fname
    if not path.is_file():
        bad.append((fname, None, want))
        continue
    got = hashlib.sha256(path.read_bytes()).hexdigest()
    if got != want:
        bad.append((fname, got, want))
for fname, got, want in bad:
    if got is None:
        print(f'  [MISSING] {fname}')
    else:
        print(f'  [MISMATCH] {fname}\n             got : {got}\n             want: {want}')
print(f'MISMATCH_COUNT={len(bad)}')
PY
)"
echo "$mismatch_report"
mismatch_count="$(printf '%s\n' "$mismatch_report" | sed -n 's/^MISMATCH_COUNT=//p')"
mismatch_count="${mismatch_count:-1}"

if [ "$mismatch_count" -gt 0 ] && [ "$RECORD" -eq 1 ]; then
  echo "==> --record-gpu-shas: adopting device hashes into overlay + clone + check-inputs.sh"
  python3 - "$ADRENO_OVERLAY" "$ADRENO_CLONE" "$INPUTS/gpu-fw" <<'PY'
import hashlib, re, sys
from pathlib import Path

overlay, clone, fw_dir = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
text = overlay.read_text()

def record(match):
    sym, fname, _old = match.group(1), match.group(2), match.group(3)
    path = fw_dir / fname
    if not path.is_file():
        return match.group(0)
    new = hashlib.sha256(path.read_bytes()).hexdigest()
    return f"'{sym}': ('{fname}', '{new}')"

new_text, n = re.subn(
    r"'(\w+)':\s*\('([^']+)',\s*'([0-9a-f]{64})'\)", record, text)
if n == 0:
    print('ERROR: no EXPECTED_FIRMWARE entries rewritten')
    raise SystemExit(2)
overlay.write_text(new_text)
print(f'  [OK] {overlay} ({n} entries)')
if clone.is_file():
    clone.write_text(new_text)
    print(f'  [OK] {clone} (synced copy)')
PY
  # check-inputs.sh hardcodes the same hashes on the gen80200 lines; rewrite those.
  python3 - "$CHECK_INPUTS" "$INPUTS/gpu-fw" <<'PY'
import hashlib, re, sys
from pathlib import Path

ci, fw_dir = Path(sys.argv[1]), Path(sys.argv[2])
lines = ci.read_text().splitlines(keepends=True)
changed = 0
for i, line in enumerate(lines):
    m = re.search(r'(gen80200_[a-z]+\.(?:bin|fw|mbn))".*?([0-9a-f]{64})', line)
    if not m:
        continue
    fname, old = m.group(1), m.group(2)
    path = fw_dir / fname
    if not path.is_file():
        continue
    new = hashlib.sha256(path.read_bytes()).hexdigest()
    if new != old:
        lines[i] = line[:m.start(2)] + new + line[m.end(2):]
        changed += 1
ci.write_text(''.join(lines))
print(f'  [OK] {ci} ({changed} hashes rewritten)')
PY
  echo "    NOTE: commit these changes; the strict build gate now expects the recorded hashes."
  mismatch_count=0
fi

# ----------------------- Local sanity checks (mirror check-inputs.sh) -----------------------
touch_fw="$INPUTS/touch-fw/FW_NT36536_HUAXING.img"
if [ -f "$touch_fw" ]; then
  size="$(stat -f%z "$touch_fw")"
  nonzero="$(LC_ALL=C tr -d '\000' < "$touch_fw" | wc -c | tr -d ' ')"
  if [ "$size" -lt 65536 ] || [ "$nonzero" -eq 0 ]; then
    echo "  [WARN] touch firmware is a placeholder ($size bytes, nonzero=$nonzero); expect >= 65536 real bytes"
    miss=$((miss + 1))
  else
    echo "  [OK]   touch firmware ($size bytes)"
  fi
fi

echo ""
echo "Summary: GPU/touch/VPU/FDT pulled; $miss pull problem(s), $mismatch_count SHA mismatch(es)."
echo "Next steps:"
echo "  1. ./scripts/check-inputs.sh          # full input inventory gate"
echo "  2. Rebuild WITHOUT ICELAND_GPU_FW_OPTIONAL=1 once blobs are real:"
echo "     bash scripts/build-opensource-ipados27.sh"
if [ "$mismatch_count" -gt 0 ]; then
  echo "  3. SHA mismatch: re-pull or adopt with --record-gpu-shas (then commit)."
  exit 1
fi
[ "$miss" -eq 0 ] || exit 1
exit 0
