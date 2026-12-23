#!/usr/bin/env bash
# Phase M4 camera userland builder (plan_macos.md).
#
# Builds the CoreMediaIO camera extension + host app + probe for OPD2513 from
# the pinned mzakamin-hub/iceland-gpu-userland source (MIT/BSD-2-Clause-Patent):
#   userland/camera-cmio/ -> IcelandCameraHost.app (contains
#   org.iceland.camera.extension.systemextension), iceland-camera-probe.
#
# The kernel side is package/camera/IcelandCamera.cpp + IcelandCameraHw.c
# (icecam=5, IOKit service "IcelandCamera", selectors 0..4, RAW10 frame ring),
# with PLL reset + anti-banding exposure compiled in.
#
# Output stays under build/camera-userland/ and the pinned reference checkout
# under checkouts/ (both gitignored).
#
# Usage:
#   ./scripts/build-camera-userland.sh --check            # verify pin + sources
#   ./scripts/build-camera-userland.sh                    # build + ad-hoc sign
#   ./scripts/build-camera-userland.sh --addon OUT.bin    # also pack NGPUADD2
#   ./scripts/build-camera-userland.sh --merge-runtime DIR # merge into main addon + owner trust
set -euo pipefail

WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../repos.env
source "$WS_ROOT/repos.env"

export PATH="/opt/homebrew/opt/llvm/bin:/opt/homebrew/bin:$PATH"

PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  if [ -x /opt/homebrew/bin/python3 ]; then PY=/opt/homebrew/bin/python3; else PY=python3; fi
fi

CHECK_ONLY=0
ADDON=""
MERGE_RUNTIME=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --check) CHECK_ONLY=1; shift ;;
    --addon) ADDON="$2"; shift 2 ;;
    --addon=*) ADDON="${1#*=}"; shift ;;
    --merge-runtime) MERGE_RUNTIME="$2"; shift 2 ;;
    --merge-runtime=*) MERGE_RUNTIME="${1#*=}"; shift ;;
    -h|--help) sed -n '1,22p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "ERROR: unknown option: $1" >&2; exit 1 ;;
  esac
done

REF_DIR="$WS_ROOT/checkouts/iceland-gpu-userland"
REF_URL="${ICELAND_GPU_USERLAND_URL:?repos-m2.env must pin iceland-gpu-userland}"
REF_COMMIT="${ICELAND_GPU_USERLAND_COMMIT:?repos-m2.env must pin iceland-gpu-userland commit}"
CAM_SRC="userland/camera-cmio"

echo "==> [1/4] Verifying M4 camera userland pin ($REF_COMMIT)"
if [ ! -d "$WS_ROOT/checkouts" ]; then
  echo "ERROR: checkouts/ missing; run ./scripts/setup-workspace.sh first" >&2
  exit 1
fi
if [ ! -d "$REF_DIR/.git" ]; then
  rm -rf "$REF_DIR"
  mkdir -p "$REF_DIR"
  git -C "$REF_DIR" init -q
  git -C "$REF_DIR" remote add origin "$REF_URL"
  git -C "$REF_DIR" -c protocol.version=2 fetch -q --depth 1 origin "$REF_COMMIT"
  git -C "$REF_DIR" checkout -q FETCH_HEAD
fi
if [ "$(git -C "$REF_DIR" rev-parse HEAD 2>/dev/null || true)" != "$REF_COMMIT" ]; then
  git -C "$REF_DIR" remote set-url origin "$REF_URL"
  if ! git -C "$REF_DIR" cat-file -e "$REF_COMMIT^{commit}" 2>/dev/null; then
    git -C "$REF_DIR" -c protocol.version=2 fetch -q --depth 1 origin "$REF_COMMIT"
  fi
  git -C "$REF_DIR" checkout -q --force --detach "$REF_COMMIT"
fi
for f in \
  "$CAM_SRC/build.sh" \
  "$CAM_SRC/install.json" \
  "$CAM_SRC/iceland-camera-kernel.h" \
  "$CAM_SRC/iceland-camera-stream.h" \
  "$CAM_SRC/main.m" \
  "$CAM_SRC/host/main.m" \
  "$CAM_SRC/probe/iceland-camera-probe.c" \
  "scripts/package-userland.py" \
  "scripts/capture-signature.sh"; do
  if [ ! -f "$REF_DIR/$f" ]; then
    echo "ERROR: pinned iceland-gpu-userland missing $f" >&2
    exit 1
  fi
done

grep -q 'ICELAND_CAMERA_KERNEL_SERVICE "IcelandCamera"' \
  "$REF_DIR/$CAM_SRC/iceland-camera-kernel.h"
grep -q 'kSelStart, kSelStop, kSelWait, kSelInfo, kSelNote' \
  "$WS_ROOT/checkouts/UniXNU-iceland/package/camera/IcelandCamera.cpp"
grep -q 'icecam_pllreset' "$WS_ROOT/checkouts/UniXNU-iceland/package/camera/IcelandCameraStream.h"
grep -q 'icecam_band' "$WS_ROOT/checkouts/UniXNU-iceland/package/camera/IcelandCameraStream.h"
if [ "$CHECK_ONLY" = 1 ]; then
  echo "PASS: camera-cmio pin/sources and kernel protocol verified"
  exit 0
fi

echo "==> [2/4] Compiling camera-cmio (arm64e macOS)"
if ! xcrun --sdk macosx --show-sdk-path >/dev/null 2>&1; then
  echo "ERROR: macOS SDK not found via xcrun" >&2
  exit 1
fi
SDK_PATH="$(xcrun --sdk macosx --show-sdk-path)"
SDK_VERSION="$(xcrun --sdk macosx --show-sdk-version 2>/dev/null || echo unknown)"
TARGET="${ICELAND_CAMERA_TARGET:-arm64e-apple-macos26.0}"
BUILD_ROOT="$WS_ROOT/build/camera-userland"
BUILD_DIR="$BUILD_ROOT/work"
ART_DIR="$BUILD_ROOT/camera-cmio"
rm -rf "$BUILD_DIR" "$ART_DIR"
mkdir -p "$BUILD_DIR" "$ART_DIR"
(
  cd "$REF_DIR"
  SDK_PATH="$SDK_PATH" TARGET="$TARGET" BUILD_DIR="$BUILD_DIR" bash "$CAM_SRC/build.sh"
  SDK_PATH="$SDK_PATH" XCODE_APP="${XCODE_APP:-Xcode}" SDK_VERSION="$SDK_VERSION" \
    "$PY" scripts/package-userland.py "$REF_DIR/$CAM_SRC" "$BUILD_DIR" "$ART_DIR"
)

echo "==> [3/4] Verifying artifacts"
for f in \
  "$BUILD_DIR/IcelandCameraHost.app/Contents/MacOS/IcelandCameraHost" \
  "$BUILD_DIR/IcelandCameraHost.app/Contents/Library/SystemExtensions/org.iceland.camera.extension.systemextension/Contents/MacOS/IcelandCamera" \
  "$BUILD_DIR/iceland-camera-probe"; do
  [ -f "$f" ] || { echo "ERROR: missing built binary $f" >&2; exit 1; }
  codesign --verify --strict "$f"
done
echo "    App     : $BUILD_DIR/IcelandCameraHost.app"
echo "    Probe   : $BUILD_DIR/iceland-camera-probe"
echo "    Manifest: $ART_DIR/userland-manifest.json"

echo "==> [4/4] Packing / finalizing"
if [ -n "$ADDON" ]; then
  ADDON_ABS="$ADDON"
  case "$ADDON_ABS" in /*) ;; *) ADDON_ABS="$WS_ROOT/$ADDON_ABS" ;; esac
  mkdir -p "$(dirname "$ADDON_ABS")"
  "$PY" "$WS_ROOT/scripts/m4-pack-addon.py" "$BUILD_DIR" "$ART_DIR/userland-manifest.json" "$ADDON_ABS"
else
  echo "    Skipping add-on packing (pass --addon OUT.bin to pack)"
fi
if [ -n "$MERGE_RUNTIME" ]; then
  RT_DIR="$MERGE_RUNTIME"
  case "$RT_DIR" in /*) ;; *) RT_DIR="$WS_ROOT/$RT_DIR" ;; esac
  "$PY" "$WS_ROOT/scripts/merge-camera-runtime.py" "$RT_DIR" "$BUILD_DIR" "$ART_DIR/userland-manifest.json"
fi

echo ""
echo "M4 camera userland build complete ($TARGET)."
echo "  Host app: $BUILD_DIR/IcelandCameraHost.app"
