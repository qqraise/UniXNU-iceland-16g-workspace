#!/usr/bin/env bash
# Phase M3 source fixes (idempotent).
#
#   1. board.toml: awdl=1, Apple Account vmm-hide daemon list, per-device identity
#      placeholders in [adt.root.string], icewifi_recover=1.
#   2. ShengEthernet.cpp: upstream UniXNU-sheng awdl0 controller + AWDL event pipe
#      support, keeping the OPD2513 menu-user-client hook/log.
#   3. IcelandWifiNet.cpp / IcelandWifiRuntime.cpp / build scripts: compile WifiAwdl.cpp
#      from the pinned sheng package, start awdl0 when the radio is up, forward radio
#      power, enable WCN7860 RX/TX checksum offload, and add the board-level
#      icewifi_recover watchdog (radio power cycle after repeated RX stalls).
#   4. UniXNU scripts/make-macos-data-seed.py: install the one-shot first-boot helper
#      that appends ;DisabledTags;SecureToken with dscl (AKS 0xe00002c7 fix) and tag
#      the initial administrator record.
#
# Proprietary firmware, personal serial/MLB/ROM values and local identities stay in
# inputs/ and local/ (gitignored) and are never committed.
set -euo pipefail

WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../repos.env
source "$WS_ROOT/repos.env"

UNIXNU_DIR="$WS_ROOT/checkouts/UniXNU"
ICELAND_DIR="$WS_ROOT/checkouts/UniXNU-iceland"
TREE="$UNIXNU_DIR/out/iceland/macos-27.3-26C5035r/iceland_macos/tree"

apply_patch() {
  local patch_file="$1" repo_dir="$2" label="$3"
  if [ ! -f "$patch_file" ]; then
    echo "ERROR: missing patch $patch_file" >&2
    exit 1
  fi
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

echo "==> M3 fix: board.toml (awdl=1, vmm-hide, identity placeholders, icewifi_recover)"
# Phase M4 appends further kernel_args after icewifi_recover=1, so the reverse
# hunk check of the M3-only patch no longer matches once M4 is applied; detect
# the M3 markers directly (idempotent for both clean and M4-patched trees).
if grep -q '"awdl=1"' "$ICELAND_DIR/board.toml" && \
   grep -q '"vmm-hide=' "$ICELAND_DIR/board.toml" && \
   grep -q '"icewifi_recover=1"' "$ICELAND_DIR/board.toml"; then
  echo "    board-m3-account-awdl: already applied"
else
  apply_patch "$WS_ROOT/patches/m3/iceland-board-m3-account-awdl.patch" "$ICELAND_DIR" "board-m3-account-awdl"
fi

echo "==> M3 fix: awdl0 WCN7860 software AWDL (ShengEthernet + WifiAwdl + WifiNet/Runtime build)"
if [ ! -f "$WS_ROOT/checkouts/UniXNU-sheng/package/WifiAwdl.cpp" ]; then
  echo "ERROR: pinned UniXNU-sheng checkout missing package/WifiAwdl.cpp; run ./scripts/setup-workspace.sh" >&2
  exit 1
fi
apply_patch "$WS_ROOT/patches/m3/iceland-shengethernet-awdl.patch" "$ICELAND_DIR" "ShengEthernet:awdl0"
apply_patch "$WS_ROOT/patches/m3/iceland-wifi-awdl-net.patch" "$ICELAND_DIR" "IcelandWifiNet:awdl-csum"
apply_patch "$WS_ROOT/patches/m3/iceland-wifi-awdl-runtime.patch" "$ICELAND_DIR" "IcelandWifiRuntime:awdl-recover"
apply_patch "$WS_ROOT/patches/m3/iceland-wifi-awdl-build.patch" "$ICELAND_DIR" "build_wifi:WifiAwdl"
apply_patch "$WS_ROOT/patches/m3/iceland-wifi-awdl-legacy-build.patch" "$ICELAND_DIR" "legacy-build:awdl-include"

echo "==> M3 fix: first-init SecureToken / AKS 0xe00002c7 helper (make-macos-data-seed.py)"
apply_patch "$WS_ROOT/patches/m3/unixnu-firstinit-securetoken.patch" "$UNIXNU_DIR" "make-macos-data-seed:firstinit"
if [ -f "$TREE/scripts/make-macos-data-seed.py" ]; then
  if ! cmp -s "$UNIXNU_DIR/scripts/make-macos-data-seed.py" "$TREE/scripts/make-macos-data-seed.py"; then
    cp "$UNIXNU_DIR/scripts/make-macos-data-seed.py" "$TREE/scripts/make-macos-data-seed.py"
    echo "    assembled tree make-macos-data-seed.py refreshed"
  else
    echo "    assembled tree make-macos-data-seed.py: already up to date"
  fi
fi

echo "==> M3 fix: WCN7860 Wi-Fi hardware definition + QDSS download + add-on firmware staging"
ATH_DIR="$WS_ROOT/checkouts/UniXNU-sheng/drivers/Ath12kWifi"
apply_patch "$WS_ROOT/patches/m3/iceland-ath12k-wcn7860.patch" "$ATH_DIR" "ath12k:WCN7860+QDSS"
apply_patch "$WS_ROOT/patches/m3/iceland-wifi-firmware-stage.patch" "$ICELAND_DIR" "stage-wifi-firmware"
apply_patch "$WS_ROOT/patches/m3/iceland-wifi-supplicant.patch" "$ICELAND_DIR" "build-wifi-userspace"

echo "==> M3 static gate: vmm-hide / ADT identity / first-init / AWDL + Ath12kWifi features"
M3_PY="/opt/homebrew/bin/python3"
[ -x "$M3_PY" ] || M3_PY=python3
"$M3_PY" "$WS_ROOT/scripts/checks/check-m3-config.py"

echo "==> M3 source fixes active"
