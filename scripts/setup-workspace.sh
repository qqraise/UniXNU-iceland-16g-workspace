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

checkout_pin() {
  local dir="$1" url="$2" commit="$3" label="$4"
  if [ ! -d "$dir/.git" ] && [ ! -f "$dir/.git" ]; then
    echo "ERROR: $label checkout missing at $dir" >&2
    exit 1
  fi
  git -C "$dir" remote set-url origin "$url"
  local cur
  cur="$(git -C "$dir" rev-parse HEAD 2>/dev/null || true)"
  if [ "$cur" != "$commit" ]; then
    echo "==> Pinning $label to ${commit:0:12}..."
    if ! git -C "$dir" cat-file -e "$commit^{commit}" 2>/dev/null; then
      git -C "$dir" fetch --depth 1 origin "$commit" >/dev/null 2>&1 || \
        git -C "$dir" fetch origin '+refs/heads/*:refs/remotes/origin/*' >/dev/null 2>&1
    fi
    git -C "$dir" cat-file -e "$commit^{commit}" 2>/dev/null || {
      echo "ERROR: $label commit $commit not found in $url" >&2
      exit 1
    }
    git -C "$dir" checkout --force --detach "$commit"
  fi
  echo "==> $label pinned at $(git -C "$dir" rev-parse --short HEAD)"
}

# uefi-iceland carries .gitmodules text but no gitlink entries; check out the
# four pinned Mu-Silicium dependencies explicitly and keep them untracked.
ensure_uefi_dep() {
  local rel="$1" url="$2" commit="$3"
  local uefi="$WS_ROOT/checkouts/uefi-iceland"
  local dest="$uefi/$rel"
  if [ ! -e "$dest/.git" ]; then
    echo "==> Cloning uefi-iceland/$rel @ ${commit:0:12}..."
    rm -rf "$dest"
    mkdir -p "$(dirname "$dest")"
    git init -q "$dest"
    git -C "$dest" remote add origin "$url"
    git -C "$dest" fetch -q --depth 1 origin "$commit"
    git -C "$dest" checkout -q FETCH_HEAD
  else
    local cur
    cur="$(git -C "$dest" rev-parse HEAD 2>/dev/null || true)"
    if [ "$cur" != "$commit" ]; then
      echo "==> Pinning uefi-iceland/$rel to ${commit:0:12}..."
      git -C "$dest" remote set-url origin "$url"
      if ! git -C "$dest" cat-file -e "$commit^{commit}" 2>/dev/null; then
        git -C "$dest" fetch -q --depth 1 origin "$commit" || git -C "$dest" fetch -q origin
      fi
      git -C "$dest" cat-file -e "$commit^{commit}" 2>/dev/null || {
        echo "ERROR: commit $commit not found in $url" >&2
        exit 1
      }
      git -C "$dest" checkout -q --force --detach "$commit"
    fi
  fi
  local exclude="$uefi/.git/info/exclude"
  if [ -f "$exclude" ] && ! grep -qxF "/$rel/" "$exclude" 2>/dev/null; then
    printf '/%s/\n' "$rel" >> "$exclude"
  fi
}

# Phase M0: UniXNU now tracks the upstream UniXNU/UniXNU main line.
clone_or_keep "UniXNU" "$UNIXNU_URL" "$UNIXNU_COMMIT"
checkout_pin "$WS_ROOT/checkouts/UniXNU" "$UNIXNU_URL" "$UNIXNU_COMMIT" "UniXNU"
clone_or_keep "UniXNU-iceland" "$ICELAND_URL" "$ICELAND_COMMIT"
clone_or_keep "UniXNU-sheng" "$SHENG_URL" "$SHENG_COMMIT"
checkout_pin "$WS_ROOT/checkouts/UniXNU-sheng" "$SHENG_URL" "$SHENG_COMMIT" "UniXNU-sheng"
clone_or_keep "UniXNU-sm8850-common" "$SM8850_COMMON_URL" "$SM8850_COMMON_COMMIT"
clone_or_keep "uefi-iceland" "$UEFI_ICELAND_URL" "$UEFI_ICELAND_COMMIT"
# Phase M2/M4 camera userland reference: pin locally so apply-m4-fixes.sh and
# build-camera-userland.sh --check stay fully offline and idempotent.
clone_or_keep "iceland-gpu-userland" "$ICELAND_GPU_USERLAND_URL" "$ICELAND_GPU_USERLAND_COMMIT"
checkout_pin "$WS_ROOT/checkouts/iceland-gpu-userland" \
  "$ICELAND_GPU_USERLAND_URL" "$ICELAND_GPU_USERLAND_COMMIT" "iceland-gpu-userland"
# Phase M5 ErhaiStatus source pin (no release binary is stored in Git).
clone_or_keep "ErhaiStatus" "$ERHAISTATUS_URL" "$ERHAISTATUS_COMMIT"
checkout_pin "$WS_ROOT/checkouts/ErhaiStatus" \
  "$ERHAISTATUS_URL" "$ERHAISTATUS_COMMIT" "ErhaiStatus"

echo "==> Checking out pinned Mu-Silicium firmware dependencies..."
ensure_uefi_dep "Common/Mu" "$MU_PLUS_URL" "$MU_PLUS_COMMIT"
ensure_uefi_dep "Common/Mu_OEM_Sample" "$MU_OEM_SAMPLE_URL" "$MU_OEM_SAMPLE_COMMIT"
ensure_uefi_dep "Silicium-ACPI" "$SILICIUM_ACPI_URL" "$SILICIUM_ACPI_COMMIT"
ensure_uefi_dep "Silicon/Silicium/OpensslPkg/Library/OpensslLib/openssl" \
  "$UEFI_OPENSSL_URL" "$UEFI_OPENSSL_COMMIT"

echo "==> Initializing required UniXNU-sheng submodules..."
git -C "$WS_ROOT/checkouts/UniXNU-sheng" submodule update --init --depth 1 \
  drivers/Ath12kWifi drivers/QcaBluetooth drivers/QcomDwc3 \
  drivers/QcomIris drivers/ShengHidInput drivers/ShengNovatekTouch drivers/ShengUfs

echo "==> Fetching pinned QcomIris Linux sources..."
python3 "$WS_ROOT/checkouts/UniXNU-sheng/drivers/QcomIris/tools/fetch-sources.py"

echo "==> Pinning Ath12kWifi to Phase M0 upstream commit..."
checkout_pin "$WS_ROOT/checkouts/UniXNU-sheng/drivers/Ath12kWifi" \
  "$ATH12K_URL" "$ATH12K_COMMIT" "Ath12kWifi"

echo "==> Initializing required UniXNU submodules..."
git -C "$WS_ROOT/checkouts/UniXNU" submodule sync --recursive >/dev/null
git -C "$WS_ROOT/checkouts/UniXNU" submodule update --init --depth 1 \
  drivers/ArmCpu drivers/ArmDTPlatform drivers/DarwinBoot drivers/SoftwareAES \
  drivers/AppleKeyStoreState drivers/GopFramebuffer drivers/RamBlock \
  drivers/NativeMetal drivers/AdrenoMetal drivers/Adreno740 \
  drivers/QcomGeniSpi kits/AdrenoFirmware kits/AdrenoPM4 kits/ArmSmmu4K \
  kits/XnuPrelink kits/VerifiedRoot

cd "$WS_ROOT/checkouts/UniXNU"

echo "==> Applying iceland_macos_defconfig..."
./unixnu defconfig iceland_macos_defconfig -D ../UniXNU-iceland

echo "==> Fetching upstream Apple/EDK2 sources..."
./unixnu fetch

echo "==> Checking porting record..."
python3 scripts/porting-record.py check --device ../UniXNU-iceland

echo "==> Applying workspace source fixes (before tree assembly)..."
"$WS_ROOT/scripts/apply-m0-fixes.sh"
"$WS_ROOT/scripts/apply-m2-fixes.sh"
"$WS_ROOT/scripts/apply-m3-fixes.sh"
"$WS_ROOT/scripts/apply-m4-fixes.sh"
"$WS_ROOT/scripts/apply-m5-fixes.sh"

echo "==> Assembling build tree..."
./unixnu tree

echo "==> Workspace setup complete!"
echo "Next steps:"
echo "  1) Compile Ath12kWifi (TUNA mirror): ./scripts/build-ath12k-tuna.sh"
echo "  2) Verify open-source build        : ./scripts/build-opensource.sh"
echo "  3) Check proprietary inputs        : ./scripts/check-inputs.sh"
