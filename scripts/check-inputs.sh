#!/usr/bin/env bash
set -euo pipefail

WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PATH="/opt/homebrew/bin:$PATH"
GPU_DIR="${ICELAND_GPU_FW_DIR:-$WS_ROOT/inputs/gpu-fw}"
TOUCH_FW="$WS_ROOT/inputs/touch-fw/FW_NT36536_HUAXING.img"
VIDEO_DIR="${ICELAND_VIDEO_FW_DIR:-$WS_ROOT/inputs/video-fw}"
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
check_sha "$GPU_DIR/gen80200_gmu.bin" "259c6a9f3b59333da4d99a966dc313853b571989b35022464ceb38e9aaef4e8c" "gen80200_gmu.bin"
check_sha "$GPU_DIR/gen80200_sqe.fw"  "1f1c7bae8050a9910902ec42b3d741ff3a68bc21114dea966a502ade2a9b606d" "gen80200_sqe.fw"
check_sha "$GPU_DIR/gen80200_aqe.fw"  "ed7916ca84e663d63fa94b0d40cc8c222e362e6cff860c539a8cca30d3721b68" "gen80200_aqe.fw"
check_sha "$GPU_DIR/gen80200_zap.mbn" "752d1e45a472b648a7cf20945dbb75b2ea38ed249b2f40f5e5c3f4adf06cbb7e" "gen80200_zap.mbn"

echo ""
echo "=== 2. Touch Firmware (odm:/firmware/tp/25926/) ==="
TOUCH_MIN_BYTES="${ICELAND_TOUCH_FW_MIN_BYTES:-65536}"
TOUCH_EXPECTED_SHA="${ICELAND_TOUCH_FW_SHA256:-}"
if [ ! -f "$TOUCH_FW" ]; then
  echo "  [MISSING] FW_NT36536_HUAXING.img -> $TOUCH_FW"
  miss=$((miss + 1))
else
  touch_size="$(stat -f%z "$TOUCH_FW")"
  if [ "$touch_size" -lt "$TOUCH_MIN_BYTES" ]; then
    echo "  [PLACEHOLDER] FW_NT36536_HUAXING.img is only $touch_size bytes (expected real NT36536 firmware >= $TOUCH_MIN_BYTES bytes)"
    miss=$((miss + 1))
  else
    touch_nonzero="$(LC_ALL=C tr -d '\000' < "$TOUCH_FW" | wc -c | tr -d ' ')"
    if [ "$touch_nonzero" -eq 0 ]; then
      echo "  [PLACEHOLDER] FW_NT36536_HUAXING.img is all 0x00 bytes ($touch_size bytes)"
      miss=$((miss + 1))
    elif [ -n "$TOUCH_EXPECTED_SHA" ]; then
      touch_actual="$(shasum -a 256 "$TOUCH_FW" | awk '{print $1}')"
      if [ "$touch_actual" = "$TOUCH_EXPECTED_SHA" ]; then
        echo "  [OK]      FW_NT36536_HUAXING.img ($touch_size bytes, SHA-256 verified)"
        ok=$((ok + 1))
      else
        echo "  [MISMATCH] FW_NT36536_HUAXING.img"
        echo "             got : $touch_actual"
        echo "             want: $TOUCH_EXPECTED_SHA"
        miss=$((miss + 1))
      fi
    else
      echo "  [OK]      FW_NT36536_HUAXING.img ($touch_size bytes, non-zero and >= $TOUCH_MIN_BYTES bytes; set ICELAND_TOUCH_FW_SHA256 to pin exact SHA-256)"
      ok=$((ok + 1))
    fi
  fi
fi

echo ""
echo "=== 2b. Iris VPU 4.0 Firmware (vendor:/firmware/vpu40_2v.mbn) ==="
VIDEO_FW="$VIDEO_DIR/vpu40_2v.mbn"
if [ ! -f "$VIDEO_FW" ]; then
  echo "  [MISSING] vpu40_2v.mbn -> $VIDEO_FW (needed by icevideo=1 / VideoToolbox)"
  miss=$((miss + 1))
else
  video_size="$(stat -f%z "$VIDEO_FW")"
  video_magic="$(head -c 6 "$VIDEO_FW" | od -An -tx1 | tr -d ' \n')"
  if [ "$video_size" -lt 65536 ] || [ "$video_size" -gt 8388608 ] || [ "$video_magic" != "7f454c460101" ]; then
    echo "  [INVALID] vpu40_2v.mbn size=$video_size magic=$video_magic (expect 32-bit ELF 64KiB..8MiB)"
    miss=$((miss + 1))
  elif [ -n "${ICELAND_VIDEO_FW_SHA256:-}" ] && \
       [ "$(shasum -a 256 "$VIDEO_FW" | awk '{print $1}')" != "$ICELAND_VIDEO_FW_SHA256" ]; then
    echo "  [MISMATCH] vpu40_2v.mbn SHA-256 differs from ICELAND_VIDEO_FW_SHA256"
    miss=$((miss + 1))
  else
    video_sha="$(shasum -a 256 "$VIDEO_FW" | awk '{print $1}')"
    echo "  [OK]      vpu40_2v.mbn ($video_size bytes, sha256 ${video_sha:0:16}...)"
    ok=$((ok + 1))
  fi
fi

echo ""
echo "=== 2c. OPD2513 Sensor Registry Pack (SSCPACK1) ==="
SENSOR_PACK="${ICELAND_SENSOR_REGISTRY_PACK:-$WS_ROOT/inputs/sensors/registry.pack}"
if [ ! -f "$SENSOR_PACK" ]; then
  echo "  [MISSING] $SENSOR_PACK (run ./scripts/extract-opd2513-sensor-registry.sh from an adb-rooted OPD2513)"
  miss=$((miss + 1))
elif sensor_info="$(python3 "$WS_ROOT/scripts/checks/check-sscpack1.py" "$SENSOR_PACK" 2>&1)"; then
  echo "  [OK]      registry.pack ($sensor_info, machine-local)"
  ok=$((ok + 1))
else
  echo "  [INVALID] $SENSOR_PACK: $sensor_info"
  miss=$((miss + 1))
fi

echo ""
echo "=== 2d. WCN7860 Wi-Fi Board/Regulatory Firmware (vendor/firmware_mnt/image/peach) ==="
WIFI_DIR="${ICELAND_WIFI_FW_DIR:-$WS_ROOT/inputs/wifi-fw}"
if [ -f "$WIFI_DIR/peach/bdwlan.elf" ] || [ -f "$WIFI_DIR/peach/regdb.bin" ]; then
  WIFI_PEACH="$WIFI_DIR/peach"
else
  WIFI_PEACH="$WIFI_DIR"
fi
check_sha "$WIFI_PEACH/bdwlan.elf" "b51db68389a12012d87d00b7173346683a089981c2cd436d46bb005e7ed37b74" "peach/bdwlan.elf"
check_sha "$WIFI_PEACH/regdb.bin" "5d115d782d89689bd79f9992aafd60ef8f7b079c5f6d59dc24131962debcfe14" "peach/regdb.bin"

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
  if grep -q '"DXE_Heap".*0xB00F0000.*0x131A0000' "$MEMMAP"; then
    echo "  [OK]      MemoryMapLib.c uses 16GB DXE_Heap (0xB00F0000, 0x131A0000)"
  elif grep -q "iceland 12GB: was 16GB-only" "$MEMMAP"; then
    echo "  [WARN]    MemoryMapLib.c still uses KMUIPRO 12GB DXE_Heap (0x8C0000000). See docs/uefi-16gb-notes.md!"
  else
    echo "  [WARN]    MemoryMapLib.c DXE_Heap is not the expected 16GB layout (0xB00F0000, 0x131A0000)"
  fi
else
  echo "  [MISSING] $MEMMAP (run ./scripts/setup-workspace.sh first)"
fi

echo ""
echo "=== 5. UEFI FdtBlob 16GB DTB Check (rejects the KMUIPRO 12GB capture) ==="
FDTBLOB="$WS_ROOT/checkouts/uefi-iceland/Platforms/OnePlus/icelandPkg/FdtBlob/oneplus-iceland.dtb"
if [ ! -f "$FDTBLOB" ]; then
  echo "  [MISSING] $FDTBLOB (run ./scripts/setup-workspace.sh first)"
  miss=$((miss + 1))
elif python3 "$WS_ROOT/scripts/checks/check-uefi-text.py" --dtb "$FDTBLOB"; then
  ok=$((ok + 1))
else
  echo "  [12GB/INVALID] Replace it with your own 16GB OPD2513 FDT:"
  echo "               ./scripts/extract-opd2513-uefi-inputs.sh --adb   (or --fdt/--vendor-boot)"
  miss=$((miss + 1))
fi

echo ""
echo "Summary: $ok ready, $miss missing/mismatch"
exit $((miss > 0 ? 1 : 0))
