#!/usr/bin/env bash
# Phase M0 source fixes (idempotent).
#
#   1. GopFramebuffer gitlink pin (NativeLatchSchedule.h).
#   2. UEFI 16GB (OPD2513) DXE_Heap memory map.
#   3. SM8850P SoC patch series: keep only platform-power.patch; upstream
#      arm64-aff2-mpidr-and-16cpus.patch already owns osfmk/arm64/start.s
#      CPU numbering, so native-smp-secondary.patch conflicts and must go.
#   4. GuangYiDing/UniXNU#1: propagate VM_FAULT_INTERRUPTED/BUSY/MEMORY_ERROR
#      from shared_region_pager_peek() (4K kernel Go SIGURG crash fix).
#   5. GuangYiDing/RamBlock#1: publish UFS/Internal Protocol Characteristics
#      so the internal Data volume is not classified as an external disk.
set -euo pipefail

WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../repos.env
source "$WS_ROOT/repos.env"

UNIXNU_DIR="$WS_ROOT/checkouts/UniXNU"
RAMBLOCK_DIR="$UNIXNU_DIR/drivers/RamBlock"
SM8850_DIR="$WS_ROOT/checkouts/UniXNU-sm8850-common"

echo "==> M0 fix: GopFramebuffer pin + UEFI 16GB memory map"
"$WS_ROOT/scripts/apply-gopframebuffer-pin.sh"
"$WS_ROOT/scripts/apply-uefi-16gb-memmap.sh"

echo "==> M0 fix: trim SM8850P series to platform-power.patch (avoid start.s conflict)"
python3 - "$SM8850_DIR" <<'PY'
import sys
from pathlib import Path

root = Path(sys.argv[1])
for rel in ("patches/xnu-12377/series", "patches/xnu/series"):
    path = root / rel
    if not path.is_file():
        raise SystemExit(f"ERROR: missing SoC patch series: {path}")
    lines = path.read_text().splitlines()
    kept = []
    dropped = False
    for line in lines:
        stripped = line.strip()
        if stripped == "native-smp-secondary.patch":
            dropped = True
            kept.append("# M0: native-smp-secondary.patch removed - upstream arm64-aff2-mpidr-and-16cpus.patch owns osfmk/arm64/start.s")
            continue
        kept.append(line)
    text = "\n".join(kept) + "\n"
    active = [l.strip() for l in kept if l.strip() and not l.strip().startswith("#")]
    if active != ["platform-power.patch"]:
        raise SystemExit(f"ERROR: {rel} active patches must be exactly platform-power.patch, got {active}")
    if path.read_text() != text:
        path.write_text(text)
        state = "removed" if dropped else "already absent"
        print(f"    {rel}: native-smp-secondary.patch {state}; only platform-power.patch remains")
    else:
        print(f"    {rel}: already M0-trimmed (platform-power.patch only)")
PY

echo "==> M0 fix: rebase iceland device patches on upstream XNU (185-patch series)"
ICELAND_PATCH_DIR="$WS_ROOT/checkouts/UniXNU-iceland/patches/xnu-12377"
for src in "$WS_ROOT"/patches/m0/iceland-patches/*.patch; do
  [ -f "$src" ] || continue
  dest="$ICELAND_PATCH_DIR/$(basename "$src")"
  if [ ! -f "$dest" ]; then
    echo "ERROR: device patch missing: $dest" >&2
    exit 1
  fi
  if cmp -s "$src" "$dest"; then
    echo "    $(basename "$src"): already rebased"
  else
    cp "$src" "$dest"
    echo "    $(basename "$src"): copied rebased patch into device checkout"
  fi
done

echo "==> M0 fix: drop device patch duplicated by upstream native-wifi-association-event.patch"
python3 - "$ICELAND_PATCH_DIR/series" <<'PY'
import sys
from pathlib import Path

path = Path(sys.argv[1])
lines = path.read_text().splitlines()
kept = []
removed = False
for line in lines:
    if line.strip() == "iceland-wifi-association-event.patch":
        removed = True
        kept.append("# M0: iceland-wifi-association-event.patch removed - upstream native-wifi-association-event.patch is identical")
        continue
    kept.append(line)
if removed or any("iceland-wifi-association-event.patch removed" in l for l in kept):
    path.write_text("\n".join(kept) + "\n")
    print("    device series: iceland-wifi-association-event.patch deduplicated")
else:
    print("    device series: already deduplicated")
active = [l.strip() for l in kept if l.strip() and not l.strip().startswith("#")]
if any("wifi-association" in name for name in active):
    raise SystemExit("ERROR: iceland-wifi-association-event.patch still active")
PY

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

echo "==> M0 fix: GuangYiDing/UniXNU#1 (4K shared_region_pager_peek fault propagation)"
apply_workspace_patch \
  "$WS_ROOT/patches/m0/unixnu-1-shared-region-vm-fault.patch" \
  "$UNIXNU_DIR" \
  "UniXNU#1"

echo "==> M0 fix: GuangYiDing/RamBlock#1 (UFS/Internal Protocol Characteristics)"
if [ ! -d "$RAMBLOCK_DIR/.git" ] && [ ! -f "$RAMBLOCK_DIR/.git" ]; then
  echo "ERROR: RamBlock submodule missing at $RAMBLOCK_DIR; run ./scripts/setup-workspace.sh first" >&2
  exit 1
fi
apply_workspace_patch \
  "$WS_ROOT/patches/m0/ramblock-1-protocol-characteristics.patch" \
  "$RAMBLOCK_DIR" \
  "RamBlock#1"

echo "==> M0 fix: Ath12kWifi@aa9a1b nw_wifi_events ABI (new rx_packet_ex field)"
# Phase M3 extends gEvents with on_rx_packet_ex (RX checksum offload / AWDL patch), so the
# reverse-check of the M0 hunk no longer matches on an M3-patched tree. Treat it as applied
# when the M3 marker is present and the runtime event table already has the M0 nullptr.
if grep -q 'on_rx_packet_ex' "$WS_ROOT/checkouts/UniXNU-iceland/package/wifi/IcelandWifiNet.cpp" 2>/dev/null && \
   grep -q 'onScanDone, nullptr, nullptr, nullptr, nullptr, nullptr, nullptr, nullptr' \
     "$WS_ROOT/checkouts/UniXNU-iceland/package/wifi/IcelandWifiRuntime.cpp" 2>/dev/null; then
  echo "    Ath12kWifi-events: already applied (M3 supersedes the gEvents hunk)"
else
  apply_workspace_patch \
    "$WS_ROOT/patches/m0/ath12k-aa9a1b-wifi-events.patch" \
    "$WS_ROOT/checkouts/UniXNU-iceland" \
    "Ath12kWifi-events"
fi

echo "==> M0 fix: Adreno840 C sources keep -mkernel (typed arm64e PAC function pointers)"
apply_workspace_patch \
  "$WS_ROOT/patches/m0/adreno840-c-mkernel-pac.patch" \
  "$WS_ROOT/checkouts/UniXNU-iceland" \
  "Adreno840-PAC"

echo "==> M0 fix: Adreno840 optional GPU firmware mode for pure open-source gate"
apply_workspace_patch \
  "$WS_ROOT/patches/m0/adreno840-optional-open-source-fw.patch" \
  "$WS_ROOT/checkouts/UniXNU-iceland" \
  "Adreno840-open-source-fw"

echo "==> M0 fix: upstream pin weak-hook compatibility (ArmCpu / Adreno / AppleKeyStoreState)"
apply_workspace_patch \
  "$WS_ROOT/patches/m0/upstream-pin-weak-hooks.patch" \
  "$WS_ROOT/checkouts/UniXNU-iceland" \
  "upstream-weak-hooks"

# Sanity: confirm both fixes are present in the working trees.
grep -q 'VM_FAULT_INTERRUPTED' "$UNIXNU_DIR/patches/xnu-12377/native-4k-shared-region-slide.patch"
grep -q 'ramBlockPublishProtocol' "$RAMBLOCK_DIR/NativeRamBlock.cpp"
echo "==> M0 source fixes active"
