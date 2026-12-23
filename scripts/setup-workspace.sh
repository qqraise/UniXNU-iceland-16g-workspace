#!/usr/bin/env bash
set -euo pipefail

WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../repos.env
source "$WS_ROOT/repos.env"

export PATH="/opt/homebrew/opt/lld/bin:/opt/homebrew/opt/llvm/bin:/opt/homebrew/bin:$PATH"

echo "==> Checking required host tools..."
missing=()
for t in git python3 clang cmake ninja unifdef dtc lld-link mcopy; do
  if ! command -v "$t" >/dev/null 2>&1; then
    missing+=("$t")
  fi
done
if [ "${#missing[@]}" -gt 0 ]; then
  echo "ERROR: Missing required tools: ${missing[*]}"
  echo "Hint (macOS Homebrew): brew install python llvm lld cmake ninja dtc mtools"
  exit 1
fi

PY_VER="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
echo "    Python: $PY_VER ($(command -v python3))"
echo "    Xcode : $(xcodebuild -version | tr '\n' ' ')"

mkdir -p "$WS_ROOT/checkouts" "$WS_ROOT/inputs/gpu-fw" "$WS_ROOT/inputs/touch-fw"

clone_or_keep() {
  local name="$1" url="$2" commit="$3"
  local dest="$WS_ROOT/checkouts/$name"
  if [ ! -d "$dest/.git" ]; then
    echo "==> Cloning $name..."
    git clone --depth 1 "$url" "$dest"
  else
    echo "==> Keeping existing $name ($(git -C "$dest" rev-parse --short HEAD))"
  fi
  local cur
  cur="$(git -C "$dest" rev-parse HEAD)"
  if [ "$cur" != "$commit" ]; then
    echo "    Note: $name is at $cur (verified pin: $commit)"
  fi
}

clone_or_keep "UniXNU" "$UNIXNU_URL" "$UNIXNU_COMMIT"
clone_or_keep "UniXNU-iceland" "$ICELAND_URL" "$ICELAND_COMMIT"
clone_or_keep "UniXNU-sheng" "$SHENG_URL" "$SHENG_COMMIT"
clone_or_keep "UniXNU-sm8850-common" "$SM8850_COMMON_URL" "$SM8850_COMMON_COMMIT"
clone_or_keep "uefi-iceland" "$UEFI_ICELAND_URL" "$UEFI_ICELAND_COMMIT"

echo "==> Initializing required UniXNU-sheng submodules..."
git -C "$WS_ROOT/checkouts/UniXNU-sheng" submodule update --init --depth 1 \
  drivers/Ath12kWifi drivers/QcaBluetooth drivers/QcomDwc3 \
  drivers/ShengHidInput drivers/ShengNovatekTouch drivers/ShengUfs

echo "==> Initializing required UniXNU submodules..."
git -C "$WS_ROOT/checkouts/UniXNU" submodule update --init --depth 1 \
  drivers/ArmCpu drivers/ArmDTPlatform drivers/DarwinBoot drivers/SoftwareAES \
  drivers/AppleKeyStoreState drivers/GopFramebuffer drivers/RamBlock \
  drivers/QcomGeniSpi kits/AdrenoFirmware kits/AdrenoPM4 kits/ArmSmmu4K \
  kits/XnuPrelink kits/VerifiedRoot

cd "$WS_ROOT/checkouts/UniXNU"

echo "==> Applying iceland_macos_defconfig..."
./unixnu defconfig iceland_macos_defconfig -D ../UniXNU-iceland

echo "==> Fetching upstream Apple/EDK2 sources..."
./unixnu fetch

echo "==> Checking porting record..."
python3 scripts/porting-record.py check --device ../UniXNU-iceland

echo "==> Assembling build tree..."
./unixnu tree

echo "==> Applying Fix #2: updating GopFramebuffer to $GOP_FRAMEBUFFER_COMMIT (NativeLatchSchedule.h)..."
git -C "$WS_ROOT/checkouts/UniXNU/drivers/GopFramebuffer" fetch origin "$GOP_FRAMEBUFFER_COMMIT" --depth 1 || \
  git -C "$WS_ROOT/checkouts/UniXNU/drivers/GopFramebuffer" fetch origin main --depth 1
git -C "$WS_ROOT/checkouts/UniXNU/drivers/GopFramebuffer" checkout "$GOP_FRAMEBUFFER_COMMIT"

echo "==> Workspace setup complete!"
echo "Next steps:"
echo "  1) Compile Ath12kWifi (TUNA mirror): ./scripts/build-ath12k-tuna.sh"
echo "  2) Verify open-source build        : ./scripts/build-opensource.sh"
echo "  3) Check proprietary inputs        : ./scripts/check-inputs.sh"
