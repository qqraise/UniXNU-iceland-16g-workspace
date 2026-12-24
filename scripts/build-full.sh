#!/usr/bin/env bash
# Phase M1 full-image build (plan_macos.md): strict proprietary inputs ->
# kernel + Apple kernelcache prelink -> package -> firmware (16GB UEFI) ->
# payload (local Data seed UUID) -> boot.img, then the static gates.
#
# Prerequisites (all machine-local, never committed):
#   * inputs/gpu-fw + inputs/touch-fw real firmware   (check-inputs.sh)
#   * Binaries/iceland Qualcomm DXE tree              (extract-opd2513-uefi-inputs.sh)
#   * 16GB FdtBlob + unixnu.local.toml [build] dtb    (extract-opd2513-uefi-inputs.sh)
#   * unixnu.local.toml [build] unique_chip_id        (adb shell getprop ro.boot.chipecid)
#   * IPSW path in unixnu.local.toml [build] ipsw
#
# Usage:
#   ./scripts/build-full.sh                 # all steps; reuses an existing Data seed
#   ./scripts/build-full.sh --init-data     # FIRST installation: create a new local
#                                           # Data seed (needs root or passwordless sudo)
#   STEPS="payload bootimg" ./scripts/build-full.sh   # resume a subset of steps
#   STEPS="userdata" ./scripts/build-full.sh          # build the raw unixnu-partition
#                                           # root image (large; flash it yourself per
#                                           # docs/phase-m1-gate2-runbook.md)
set -euo pipefail

WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../repos.env
source "$WS_ROOT/repos.env"

export PATH="/opt/homebrew/opt/lld/bin:/opt/homebrew/opt/llvm/bin:/opt/homebrew/bin:$PATH"
export CCC_OVERRIDE_OPTIONS="# +-Wno-unknown-warning-option"
export ICELAND_MACOS_SDK="${ICELAND_MACOS_SDK:-$(xcrun --sdk macosx --show-sdk-path)}"
export ICELAND_ATH12K_OBJS_DIR="$WS_ROOT/checkouts/UniXNU/out/iceland/ath12k-wifi-macos27"
export ICELAND_GPU_FW_DIR="${ICELAND_GPU_FW_DIR:-$WS_ROOT/inputs/gpu-fw}"
export ICELAND_VIDEO_FW_DIR="${ICELAND_VIDEO_FW_DIR:-$WS_ROOT/inputs/video-fw}"
# M1 builds for real hardware: the Adreno840 archive must embed the real,
# SHA-256-verified GPU firmware (no zero-length open-source fallback).
export ICELAND_GPU_FW_OPTIONAL=0

JOBS="${JOBS:-8}"
OUT="$WS_ROOT/checkouts/UniXNU/out/iceland/macos-27.3-26C5035r/iceland_macos"
FDTBLOB="$WS_ROOT/checkouts/uefi-iceland/Platforms/OnePlus/icelandPkg/FdtBlob/oneplus-iceland.dtb"
INIT_DATA=0
for arg in "$@"; do
  case "$arg" in
    --init-data) INIT_DATA=1 ;;
    *) echo "ERROR: unknown option $arg" >&2; exit 1 ;;
  esac
done
STEPS="${STEPS:-kernel package firmware payload bootimg}"
has_step() { case " $STEPS " in *" $1 "*) return 0 ;; *) return 1 ;; esac; }

# One `unixnu build` invocation: --init-data must be bound in the same run as
# kernel + payload (runtime.py rejects a payload-only --init-data).
BUILD_STEPS=()
for step in kernel package firmware payload userdata; do
  if has_step "$step"; then BUILD_STEPS+=("$step"); fi
done
if [ "$INIT_DATA" = 1 ]; then
  if ! has_step kernel || ! has_step payload; then
    echo "ERROR: --init-data needs kernel and payload in the same run (STEPS must include both)." >&2
    echo "       Example: ./scripts/build-full.sh --init-data   (default STEPS)" >&2
    exit 1
  fi
fi

cd "$WS_ROOT/checkouts/UniXNU"

echo "==> [gate] Publishable workspace + M0/M1 source fixes"
"$WS_ROOT/scripts/check-publishable.sh" --all
"$WS_ROOT/scripts/apply-m0-fixes.sh"
if ! "$WS_ROOT/scripts/apply-m1-fixes.sh"; then
  echo "ERROR: M1 source gates failed. If the bootimg dtb is still the KMUIPRO 12GB capture," >&2
  echo "       extract your own 16GB inputs: ./scripts/extract-opd2513-uefi-inputs.sh --adb" >&2
  echo "       (see docs/phase-m1-gate2-runbook.md)." >&2
  exit 1
fi
"$WS_ROOT/scripts/apply-m2-fixes.sh"
"$WS_ROOT/scripts/apply-m3-fixes.sh"
"$WS_ROOT/scripts/apply-m4-fixes.sh"
"$WS_ROOT/scripts/apply-m5-fixes.sh"

# Phase M3: inject per-device random serial/MLB/ROM from local/identity for this build
# (restored to placeholders by the EXIT trap in board-identity.sh).
# shellcheck source=board-identity.sh
source "$WS_ROOT/scripts/board-identity.sh"
iceland_board_identity_begin

echo "==> [gate] Strict proprietary input check (real firmware, DXE tree, 16GB FDT)"
if ! "$WS_ROOT/scripts/check-inputs.sh"; then
  echo "ERROR: M1 needs the real machine-local inputs; run ./scripts/extract-opd2513-uefi-inputs.sh" >&2
  echo "       and place the real GPU/touch firmware under inputs/ (see docs/phase-m1-notes.md)." >&2
  exit 1
fi
python3 "$WS_ROOT/scripts/checks/check-uefi-text.py" --require-dtb

if [ "${#BUILD_STEPS[@]}" -gt 0 ]; then
  echo "==> [ipsw] Ensuring 26C5035r members are extracted (local IPSW, idempotent)"
  ./unixnu ipsw fetch
fi

if has_step kernel; then
  echo "==> [kernel] Ensuring Ath12kWifi objects exist for pinned commit ${ATH12K_COMMIT:0:12}"
  stamp="$ICELAND_ATH12K_OBJS_DIR/.ath12k-commit"
  if [ ! -d "$ICELAND_ATH12K_OBJS_DIR" ] || \
     [ -z "$(find "$ICELAND_ATH12K_OBJS_DIR" -maxdepth 1 -name '*.o' 2>/dev/null)" ] || \
     [ ! -f "$stamp" ] || [ "$(cat "$stamp" 2>/dev/null || true)" != "$ATH12K_COMMIT" ]; then
    "$WS_ROOT/scripts/build-ath12k-tuna.sh"
  else
    echo "    Reusing existing Ath12kWifi objects in $ICELAND_ATH12K_OBJS_DIR"
  fi
  echo "==> [kernel] Post-Ath12kWifi M3 gate (block-ack/TWT/HE/EHT generated sources)"
  python3 "$WS_ROOT/scripts/checks/check-m3-config.py" --require-ath12k-out --allow-injected-identity
fi

PAYLOAD_ARGS=()
if has_step payload; then
  seed="$OUT/runtime/data.dbr"
  if [ "$INIT_DATA" = 1 ]; then
    if [ "$(id -u)" != 0 ] && ! sudo -n true 2>/dev/null; then
      echo "ERROR: --init-data creates the first-install Data seed as root." >&2
      echo "       Run with passwordless sudo available, or create the seed manually:" >&2
      echo "       sudo python3 $OUT/tree/scripts/make-macos-data-seed.py <OS.dmg> $seed --gib 128 --skip-setup" >&2
      exit 1
    fi
    PAYLOAD_ARGS+=(--init-data)
  elif [ ! -f "$seed" ]; then
    echo "ERROR: no preserved Data seed at $seed." >&2
    echo "       First installation: ./scripts/build-full.sh --init-data (root/sudo needed)." >&2
    echo "       Existing installation: pass its seed via unixnu.local.toml [build] data_ramdisk." >&2
    exit 1
  fi
  if ! grep -q '^unique_chip_id' unixnu.local.toml 2>/dev/null && [ -z "${UNIXNU_UNIQUE_CHIP_ID:-}" ]; then
    echo "ERROR: the platform seed is missing. Read it from your own OPD2513:" >&2
    echo "       adb shell getprop ro.boot.chipecid" >&2
    echo "       then set unixnu.local.toml [build] unique_chip_id = \"<hex>\" (never commit it)." >&2
    exit 1
  fi
fi

if [ "${#BUILD_STEPS[@]}" -gt 0 ]; then
  echo "==> [build] unixnu build ${BUILD_STEPS[*]} (strict GPU firmware, single invocation)"
  if [ "${#PAYLOAD_ARGS[@]}" -gt 0 ]; then
    ./unixnu build "${BUILD_STEPS[@]}" --jobs "$JOBS" "${PAYLOAD_ARGS[@]}"
  else
    ./unixnu build "${BUILD_STEPS[@]}" --jobs "$JOBS"
  fi
  echo "    Completed: ${BUILD_STEPS[*]}"
  if has_step userdata; then
    echo "    Flash command is in $OUT/userdata/userdata-root.json; NEVER flash Android userdata."
  fi
fi

if has_step bootimg; then
  echo "==> [bootimg] BootShim + 16GB UEFI FD + stock FDT + embedded payload"
  ./unixnu bootimg --dtb "$FDTBLOB"
fi

echo "==> [gate] PAC / Late-bound driver ABI + unresolved symbols"
python3 "$WS_ROOT/scripts/check-pac.py"
python3 "$WS_ROOT/scripts/check-undef.py"

if has_step payload && [ -f "$OUT/kernel/kernel.macho" ]; then
  if grep -q '^panic_screen = true' "$WS_ROOT/checkouts/UniXNU-iceland/board.toml"; then
    echo "==> [gate] panic_screen renderer fits the kernel cave (entry-probe coverage)"
    python3 "$OUT/tree/scripts/check-panic-entry-coverage.py" --kernel "$OUT/kernel/kernel.macho" \
      --output "$OUT/build/panic-entry-coverage"
  else
    echo "==> [gate] panic_screen disabled: iceland low-vector layout occupies the entry caves;"
    echo "           panic visibility via iceland-early-panic-diag.patch UFS rawdump log"
    grep -q 'iceland-early-panic-diag.patch' "$WS_ROOT/checkouts/UniXNU-iceland/patches/xnu-12377/series" || {
      echo "ERROR: panic_screen is off but iceland-early-panic-diag.patch is not in the device series" >&2
      exit 1
    }
  fi
fi

echo ""
echo "==> M1 build summary:"
echo "  Prelinked kernel : $OUT/kernel/kernel.macho"
echo "  UEFI firmware    : $WS_ROOT/checkouts/uefi-iceland/Build/icelandPkg/DEBUG_CLANGPDB/FV/SILICIUM_UEFI.fd"
echo "  Payload          : $OUT/payload/payload.img"
echo "  Boot image       : $OUT/boot/boot.img  (fastboot boot ONLY; never flash over stock)"
echo "  Reports          : $OUT/boot/boot.json, $OUT/payload/payload.json, $OUT/runtime/inputs.json"
echo ""
echo "Before booting: docs/phase-m1-gate2-runbook.md (partition backups, fastboot boot, Gate 2 checks)."
