#!/usr/bin/env bash
set -euo pipefail

WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
GPU_DIR="${ICELAND_GPU_FW_DIR:-$WS_ROOT/inputs/gpu-fw}"
TOUCH_FW="$WS_ROOT/inputs/touch-fw/FW_NT36536_HUAXING.img"
UEFI_BIN="$WS_ROOT/checkouts/uefi-iceland/Binaries/iceland"
MEMMAP="$WS_ROOT/checkouts/uefi-iceland/Platforms/OnePlus/icelandPkg/Library/MemoryMapLib/MemoryMapLib.c"

ok=0
miss=0

check_sha() {
  local file="$1" expected="$2" label="$3"
  if [ ! -f "$file" ]; then
    echo "  [MISSING] $label -> $file"
    miss=$((miss + 1))
    return
  fi
  local actual
  actual="$(shasum -a 256 "$file" | awk '{print $1}')"
  if [ "$actual" = "$expected" ]; then
    echo "  [OK]      $label (SHA-256 verified)"
    ok=$((ok + 1))
  else
    echo "  [MISMATCH] $label"
    echo "             got : $actual"
    echo "             want: $expected"
    miss=$((miss + 1))
  fi
}

echo "=== 1. Adreno 840 GPU Firmware (vendor:/firmware/) ==="
check_sha "$GPU_DIR/gen80200_gmu.bin" "7e2f9381dbae6ba3eda632e51e07377a90a9549e2e164a033255ab4ecd431ba8" "gen80200_gmu.bin"
check_sha "$GPU_DIR/gen80200_sqe.fw"  "1f1c7bae8050a9910902ec42b3d741ff3a68bc21114dea966a502ade2a9b606d" "gen80200_sqe.fw"
check_sha "$GPU_DIR/gen80200_aqe.fw"  "ed7916ca84e663d63fa94b0d40cc8c222e362e6cff860c539a8cca30d3721b68" "gen80200_aqe.fw"
check_sha "$GPU_DIR/gen80200_zap.mbn" "36ed0f27e04909bc961286041ae918fbf9f81e7d88381b6b87a1a3ccf12cb862" "gen80200_zap.mbn"

echo ""
echo "=== 2. Touch Firmware (odm:/firmware/tp/25926/) ==="
if [ -f "$TOUCH_FW" ]; then
  echo "  [OK]      FW_NT36536_HUAXING.img ($(stat -f%z "$TOUCH_FW") bytes)"
  ok=$((ok + 1))
else
  echo "  [MISSING] FW_NT36536_HUAXING.img -> $TOUCH_FW"
  miss=$((miss + 1))
fi

echo ""
echo "=== 3. UEFI Qualcomm Proprietary DXEs (from stock xbl/uefi) ==="
if [ -d "$UEFI_BIN/QcomPkg/Drivers" ]; then
  cnt="$(find "$UEFI_BIN/QcomPkg/Drivers" -name '*.inf' | wc -l | tr -d ' ')"
  echo "  [OK]      Binaries/iceland/QcomPkg/Drivers ($cnt .inf files)"
  ok=$((ok + 1))
else
  echo "  [MISSING] $UEFI_BIN/QcomPkg/Drivers (required by uefi-iceland/Platforms/OnePlus/icelandPkg/Include/DXE.inc)"
  miss=$((miss + 1))
fi

echo ""
echo "=== 4. UEFI 16GB MemoryMap Check ==="
if [ -f "$MEMMAP" ]; then
  if grep -q "iceland 12GB: was 16GB-only" "$MEMMAP"; then
    echo "  [WARN]    MemoryMapLib.c still uses KMUIPRO 12GB DXE_Heap (0x8C0000000). See docs/uefi-16gb-notes.md!"
  else
    echo "  [OK]      MemoryMapLib.c customized from 12GB default"
  fi
else
  echo "  [MISSING] $MEMMAP (run ./scripts/setup-workspace.sh first)"
fi

echo ""
echo "Summary: $ok ready, $miss missing/mismatch"
exit $((miss > 0 ? 1 : 0))
