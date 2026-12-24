#!/usr/bin/env bash
# Phase 1 Gate 2 build for the iPadOS 27.0.1 (24A446) `iceland` port:
#   1. merged .config regeneration (overlay defconfig -> cached .config)
#   2. UEFI package (EDK II: UniXNU.efi, UniXNUDxe.efi, DarwinBoot.efi, ...)
#   3. XNU 12377 4 KiB kernel (patch series + open-source archives, --skip-prelink)
# Mirrors scripts/build-opensource.sh (macOS 27.3 lab) minus its macOS-only env
# (ICELAND_MACOS_SDK / ATH12K / GPU firmware); those return with Phase 3.
set -euo pipefail

WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

export PATH="/opt/homebrew/opt/lld/bin:/opt/homebrew/opt/llvm/bin:/opt/homebrew/bin:$PATH"
"$WS_ROOT/scripts/apply-phase1-fixes.sh"
# Xcode 26.3 clang compatibility (same override as the macOS lab).
export CCC_OVERRIDE_OPTIONS="# +-Wno-unknown-warning-option"
# Phase 3 file-level gate: the real OPD2513 GPU blobs (vendor:/firmware/) are not
# staged yet, so the Adreno archive's strict SHA-256 gate would block the whole
# kernel link. Set ICELAND_GPU_FW_OPTIONAL=1 in the environment to embed zero-size
# firmware fallbacks (GPU probe stays inert at runtime). Strict gate stays the
# default; tighten this once real blobs land in inputs/gpu-fw/.
if [ -n "${ICELAND_GPU_FW_OPTIONAL:-}" ]; then
  export ICELAND_GPU_FW_OPTIONAL
fi

JOBS="${JOBS:-10}"
DEVICE="$WS_ROOT/checkouts-ipados27/UniXNU-iceland"
OUT="$WS_ROOT/checkouts-ipados27/UniXNU/out/iceland/ipados-27.0.1-24A446/iceland_ipados27_4k"

cd "$WS_ROOT/checkouts-ipados27/UniXNU"

echo "==> [1/3] Regenerating merged .config from the synced defconfig..."
# `unixnu build` reuses the cached .config; regenerate so overlay defconfig edits
# (e.g. CONFIG_XNU_EXTRA_LD_ARCHIVES) take effect on every run.
./unixnu defconfig iceland_ipados27_4k_defconfig -D "$DEVICE"

echo "==> [2/3] Building UEFI package (UniXNU.efi / DarwinBoot.efi)..."
./unixnu build package -D "$DEVICE"

echo "==> [3/3] Building XNU 12377 kernel (4 KiB pmap, patches + open-source archives, --skip-prelink)..."
set +e
./unixnu build kernel --jobs "$JOBS" --skip-prelink -D "$DEVICE"
kernel_rc=$?
set -e

if [ "$kernel_rc" -ne 0 ]; then
  echo "ERROR: XNU kernel build failed (rc=$kernel_rc)." >&2
  echo "       See logs in $OUT/logs (latest: $(ls -t "$OUT/logs" 2>/dev/null | head -1))" >&2
  exit "$kernel_rc"
fi

echo "==> Gate 2 artifacts:"
ls -la "$OUT/package/Build/Out/AARCH64-DEBUG/" 2>/dev/null | head -12
ls -la "$OUT/kernel/" 2>/dev/null
echo "==> Done."
