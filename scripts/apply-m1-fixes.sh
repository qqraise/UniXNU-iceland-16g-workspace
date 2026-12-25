#!/usr/bin/env bash
# Phase M1 source fixes (idempotent).
#
#   1. board.toml: wire Resources/Patches/iceland-assert-no-halt.patch into the
#      firmware step ([firmware] patches) and add the OPD2513 bootimg v4
#      embedded-UNXNFAT1 transport ([bootimg.image]).
#   2. Re-assert the 16GB (OPD2513) DXE_Heap memory map.
#   3. Strip UTF-8 BOM from icelandPkg / KaanapaliPkg text sources (BaseTools
#      KeyError: 'BASE_NAME' pitfall) and run the static UEFI text/layout gates.
#
# The proprietary inputs (Qualcomm DXE tree, 16GB FDT, GPU/touch firmware) are
# machine-local and come from scripts/extract-opd2513-uefi-inputs.sh, never Git.
set -euo pipefail

WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../repos.env
source "$WS_ROOT/repos.env"
export PATH="/opt/homebrew/opt/lld/bin:/opt/homebrew/opt/llvm/bin:/opt/homebrew/bin:$PATH"
ICELAND_DIR="$WS_ROOT/checkouts/UniXNU-iceland"
UEFI_DIR="$WS_ROOT/checkouts/uefi-iceland"

# uefi-iceland has .gitmodules text but no gitlink entries; check out the four
# pinned Mu-Silicium dependencies explicitly and keep them out of its git status.
ensure_uefi_dep() {
  local rel="$1" url="$2" commit="$3"
  local uefi="$WS_ROOT/checkouts/uefi-iceland"
  local dest="$uefi/$rel"
  if [ ! -d "$uefi/.git" ] && [ ! -f "$uefi/.git" ]; then
    echo "ERROR: uefi-iceland checkout missing at $uefi" >&2
    exit 1
  fi
  if [ ! -e "$dest/.git" ]; then
    echo "==> Cloning uefi-iceland/$rel @ ${commit:0:12}..."
    rm -rf "$dest"
    mkdir -p "$(dirname "$dest")"
    git init -q "$dest"
    git -C "$dest" remote add origin "$url"
    if ! git -C "$dest" fetch -q --depth 1 origin "$commit"; then
      echo "ERROR: cannot fetch $url commit $commit for uefi-iceland/$rel" >&2
      exit 1
    fi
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

apply_workspace_patch() {
  local patch_file="$1" repo_dir="$2" label="$3"
  if git -C "$repo_dir" apply --reverse --check "$patch_file" >/dev/null 2>&1; then
    echo "    $label: already applied"
    return 0
  fi
  if git -C "$repo_dir" apply --check "$patch_file" >/dev/null 2>&1; then
    git -C "$repo_dir" apply "$patch_file"
    echo "    $label: applied"
    return 0
  fi
  echo "ERROR: $label patch does not apply cleanly to $repo_dir" >&2
  echo "       patch: $patch_file" >&2
  git -C "$repo_dir" apply --check "$patch_file" || true
  exit 1
}

echo "==> M1 fix: board.toml assert-no-halt wiring + bootimg v4 embedded payload transport"
apply_workspace_patch \
  "$WS_ROOT/patches/m1/iceland-board-m1-boot-firmware.patch" \
  "$ICELAND_DIR" \
  "board-m1-boot-firmware"

echo "==> M1 fix: shared OPD2513 boot transport + watchdog fixes"
bash "$WS_ROOT/scripts/apply-shared-boot-fixes.sh" "$WS_ROOT/checkouts"

echo "==> M1 fix: Mu-Silicium firmware dependencies at pinned commits"
ensure_uefi_dep "Common/Mu" "$MU_PLUS_URL" "$MU_PLUS_COMMIT"
ensure_uefi_dep "Common/Mu_OEM_Sample" "$MU_OEM_SAMPLE_URL" "$MU_OEM_SAMPLE_COMMIT"
ensure_uefi_dep "Silicium-ACPI" "$SILICIUM_ACPI_URL" "$SILICIUM_ACPI_COMMIT"
ensure_uefi_dep "Silicon/Silicium/OpensslPkg/Library/OpensslLib/openssl" \
  "$UEFI_OPENSSL_URL" "$UEFI_OPENSSL_COMMIT"
echo "    Mu deps ready: mu_plus, mu_oem_sample, Silicium-ACPI, openssl"

echo "==> M1 fix: iceland-assert-no-halt.patch sanity"
ASSERT_PATCH="$UEFI_DIR/Resources/Patches/iceland-assert-no-halt.patch"
if [ ! -f "$ASSERT_PATCH" ]; then
  echo "ERROR: $ASSERT_PATCH missing (KMUIPRO round 32-36 fix)" >&2
  exit 1
fi
grep -q 'CpuDeadLoop' "$ASSERT_PATCH" || {
  echo "ERROR: assert-no-halt patch does not remove the dead-loop exit" >&2
  exit 1
}
# The firmware step uses the Mu_Basecore feed under out/feeds (mu_basecore-*);
# prove the patch still applies to it. Fall back to a local $UEFI_DIR/Mu_Basecore.
EDK2_DIR=""
for candidate in "$WS_ROOT"/checkouts/UniXNU/out/feeds/mu_basecore-*; do
  if [ -d "$candidate/.git" ] || [ -f "$candidate/.git" ]; then
    EDK2_DIR="$candidate"
    break
  fi
done
if [ -z "$EDK2_DIR" ] && { [ -d "$UEFI_DIR/Mu_Basecore/.git" ] || [ -f "$UEFI_DIR/Mu_Basecore/.git" ]; }; then
  EDK2_DIR="$UEFI_DIR/Mu_Basecore"
fi
if [ -n "$EDK2_DIR" ]; then
  label="$(basename "$EDK2_DIR")"
  if git -C "$EDK2_DIR" apply --reverse --check "$ASSERT_PATCH" >/dev/null 2>&1; then
    echo "    $label: assert-no-halt currently applied (firmware step will revert after build)"
  elif git -C "$EDK2_DIR" apply --check "$ASSERT_PATCH" >/dev/null 2>&1; then
    echo "    $label: assert-no-halt applies cleanly"
  else
    echo "ERROR: assert-no-halt patch does not apply to $label (upstream drift?)" >&2
    git -C "$EDK2_DIR" apply --check "$ASSERT_PATCH" || true
    exit 1
  fi
else
  echo "    Mu_Basecore not initialized yet; the firmware step checks it after feed fetch"
fi

echo "==> M1 fix: panic-entry-coverage host fixture tracks the 8-arg panic funnel (26C5035r)"
apply_workspace_patch \
  "$WS_ROOT/patches/m1/unixnu-panic-coverage-8arg-funnel.patch" \
  "$WS_ROOT/checkouts/UniXNU" \
  "panic-coverage-8arg"
# The assembled tree keeps a copy of scripts/; refresh it so the gate can run
# without a full `unixnu tree` reassembly.
TREE_SCRIPTS="$WS_ROOT/checkouts/UniXNU/out/iceland/macos-27.3-26C5035r/iceland_macos/tree/scripts"
if [ -f "$TREE_SCRIPTS/check-panic-entry-coverage.py" ]; then
  cp "$WS_ROOT/checkouts/UniXNU/scripts/check-panic-entry-coverage.py" "$TREE_SCRIPTS/check-panic-entry-coverage.py"
fi

echo "==> M1 fix: UTF-8 BOM strip + UEFI text/layout gates"
python3 "$WS_ROOT/scripts/checks/check-uefi-text.py"

echo "==> M1 source fixes active"
