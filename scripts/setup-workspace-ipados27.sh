#!/usr/bin/env bash
#
# setup-workspace-ipados27.sh — Phase 1 workspace for iPadOS 27.0.1 (24A446)
# on OnePlus Pad 3 Pro (iceland, SM8850P, 16 GB).
#
# This is a SEPARATE workspace from the macOS/16384-port workspace:
#   - clones live in checkouts-ipados27/ (gitignored)
#   - the device overlay lives in device-ipados27/ (tracked, sources only)
#   - checkouts/ (macOS workspace, dirty with M0/M1 work) is NEVER touched.
#
# Usage:
#   bash scripts/setup-workspace-ipados27.sh          # clone + pin + overlay + Gate-1 smoke
#   bash scripts/setup-workspace-ipados27.sh --no-gate1   # skip the defconfig smoke test
#
# Zero-binary policy: no firmware, no IPSW, no build artifacts. The script only
# clones public sources at pinned commits and copies text files.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# Host toolchain PATH (same convention as setup-workspace.sh / build-opensource.sh).
# Required so `python3` resolves to Homebrew (>=3.11, has tomllib) instead of
# /usr/bin/python3 (3.9, no tomllib -> unixnu CLI import fails).
export PATH="/opt/homebrew/opt/lld/bin:/opt/homebrew/opt/llvm/bin:/opt/homebrew/bin:$PATH"

# shellcheck disable=SC1091
source repos-ipados27.env

if ! python3 -c 'import tomllib' >/dev/null 2>&1; then
  echo "ERROR: python3 ($(command -v python3), $(python3 --version 2>&1)) lacks tomllib — need Python >= 3.11 (brew install python)" >&2
  exit 1
fi

CHECKOUTS="$ROOT/checkouts-ipados27"
OVERLAY="$ROOT/device-ipados27"
RUN_PY="${RUN_PY:-python3}"

mkdir -p "$CHECKOUTS"

log() { printf '[setup-ipados27] %s\n' "$*"; }

# ---------------------------------------------------------------------------
# 1. Clone / pin the build chain
# ---------------------------------------------------------------------------
clone_or_update() {
  local name="$1" url="$2" ref="$3"
  local dir="$CHECKOUTS/$name"
  if [ -d "$dir/.git" ]; then
    log "$name: fetch $ref"
    git -C "$dir" fetch --quiet origin
    git -C "$dir" checkout --quiet "$ref"
  else
    log "$name: clone $url @ $ref"
    git clone --quiet "$url" "$dir"
    git -C "$dir" checkout --quiet "$ref"
  fi
  local head
  head="$(git -C "$dir" rev-parse HEAD)"
  if [ "$head" != "$ref" ]; then
    log "ERROR: $name HEAD=$head != pinned $ref"
    exit 1
  fi
}

# Build chain (PLAN §4.1). Reference-only repos are cloned too but never built.
clone_or_update UniXNU               "$UNIXNU_URL"           "$UNIXNU_COMMIT"
clone_or_update UniXNU-sheng         "$SHENG_URL"            "$SHENG_COMMIT"
clone_or_update UniXNU-iceland       "$ICELAND_URL"          "$ICELAND_COMMIT"
clone_or_update UniXNU-sm8850-common "$SM8850_COMMON_URL"    "$SM8850_COMMON_COMMIT"
clone_or_update uefi-iceland         "$UEFI_ICELAND_URL"     "$UEFI_ICELAND_COMMIT"

# Reference-only (PLAN §4.1 names sheng + fuxi; ace6t/mzakamin optional, skipped)
clone_or_update UniXNU-fuxi          "$FUXI_URL"             "$FUXI_COMMIT"

# ---------------------------------------------------------------------------
# 1b. Mu-Silicium firmware dependencies for the uefi-iceland checkout.
#     uefi-iceland carries .gitmodules text but no gitlink entries; check out
#     the four pinned dependencies explicitly and keep them untracked via
#     .git/info/exclude (mirror scripts/setup-workspace.sh). Paths match
#     board-ipados27.toml [firmware].submodules. Needed by `unixnu build
#     firmware` (Gate 2 UEFI firmware / boot.img assembly).
# ---------------------------------------------------------------------------
UEFI="$CHECKOUTS/uefi-iceland"
ensure_uefi_dep() {
  local rel="$1" url="$2" commit="$3"
  local dest="$UEFI/$rel"
  if [ ! -e "$dest/.git" ]; then
    log "uefi dep: clone $rel @ ${commit:0:12}"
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
      log "uefi dep: pin $rel to ${commit:0:12}"
      git -C "$dest" remote set-url origin "$url"
      if ! git -C "$dest" cat-file -e "$commit^{commit}" 2>/dev/null; then
        git -C "$dest" fetch -q --depth 1 origin "$commit" || git -C "$dest" fetch -q origin
      fi
      git -C "$dest" cat-file -e "$commit^{commit}" 2>/dev/null || {
        log "ERROR: commit $commit not found in $url"
        exit 1
      }
      git -C "$dest" checkout -q --force --detach "$commit"
    fi
  fi
  local exclude="$UEFI/.git/info/exclude"
  if [ -f "$exclude" ] && ! grep -qxF "/$rel/" "$exclude" 2>/dev/null; then
    printf '/%s/\n' "$rel" >> "$exclude"
  fi
}

log "Checking out pinned Mu-Silicium firmware dependencies..."
ensure_uefi_dep "Common/Mu" "$MU_PLUS_URL" "$MU_PLUS_COMMIT"
ensure_uefi_dep "Common/Mu_OEM_Sample" "$MU_OEM_SAMPLE_URL" "$MU_OEM_SAMPLE_COMMIT"
ensure_uefi_dep "Silicium-ACPI" "$SILICIUM_ACPI_URL" "$SILICIUM_ACPI_COMMIT"
ensure_uefi_dep "Silicon/Silicium/OpensslPkg/Library/OpensslLib/openssl" \
  "$UEFI_OPENSSL_URL" "$UEFI_OPENSSL_COMMIT"

# ---------------------------------------------------------------------------
# 2. Phase-1 submodule set (PLAN §4.2): minimal bootable loop only
# ---------------------------------------------------------------------------
UNX="$CHECKOUTS/UniXNU"
for sub in \
  drivers/ArmCpu \
  drivers/ArmDTPlatform \
  drivers/DarwinBoot \
  drivers/SoftwareAES \
  drivers/AppleKeyStoreState \
  drivers/GopFramebuffer \
  drivers/RamBlock \
  kits/XnuPrelink \
  kits/VerifiedRoot
do
  log "submodule init: $sub"
  git -C "$UNX" submodule update --init --quiet "$sub"
done

# ---------------------------------------------------------------------------
# 3. GopFramebuffer pin (host compat: NativeLatchSchedule.h present at 53f49cd)
#    Mirror scripts/apply-gopframebuffer-pin.sh: checkout the pin AND stage the
#    gitlink, because `unixnu tree` reverts clean submodules to the superproject
#    index gitlink.
# ---------------------------------------------------------------------------
GOP="$UNX/drivers/GopFramebuffer"
if [ -d "$GOP/.git" ] || [ -f "$GOP/.git" ]; then
  git -C "$GOP" fetch --quiet origin
  git -C "$GOP" checkout --quiet "$GOP_FRAMEBUFFER_COMMIT"
  git -C "$UNX" add drivers/GopFramebuffer
  log "GopFramebuffer pinned to $GOP_FRAMEBUFFER_COMMIT (gitlink staged)"
fi
if [ ! -f "$GOP/NativeLatchSchedule.h" ]; then
  log "ERROR: NativeLatchSchedule.h missing in GopFramebuffer — pin not applied"
  exit 1
fi

# ---------------------------------------------------------------------------
# 4. sm8850-common series dedup: drop native-smp-secondary.patch
#    (conflicts with upstream arm64-aff2-mpidr-and-16cpus.patch; M0 decision).
#    Apply to BOTH series files in the fresh clone (mirror apply-m0-fixes.sh).
# ---------------------------------------------------------------------------
SMC="$CHECKOUTS/UniXNU-sm8850-common"
python3 - "$SMC" <<'PY'
import sys, pathlib
root = pathlib.Path(sys.argv[1])
changed = 0
for series in (root / "patches/xnu/series", root / "patches/xnu-12377/series"):
    if not series.exists():
        continue
    text = series.read_text()
    lines = [ln for ln in text.splitlines() if ln.strip()]
    active = [ln.strip() for ln in lines if ln.strip() and not ln.strip().startswith("#")]
    if "native-smp-secondary.patch" in active:
        new = text.replace("native-smp-secondary.patch",
                           "# native-smp-secondary.patch: dropped (superseded by upstream arm64-aff2-mpidr-and-16cpus.patch)")
        series.write_text(new)
        changed += 1
print(f"[setup-ipados27] sm8850 series dedup: {changed} series file(s) updated")
# verify active list
for series in (root / "patches/xnu/series", root / "patches/xnu-12377/series"):
    if series.exists():
        active = [ln.strip() for ln in series.read_text().splitlines()
                  if ln.strip() and not ln.strip().startswith("#")]
        assert active == ["platform-power.patch"], f"{series}: active={active}"
print("[setup-ipados27] sm8850 active patch list verified: ['platform-power.patch']")
PY

# ---------------------------------------------------------------------------
# 5. Device overlay: board-ipados27.toml + patches + configs + package + scripts
#    Copy into the fresh iceland clone (PLAN §4.3 mapping).
# ---------------------------------------------------------------------------
ICE="$CHECKOUTS/UniXNU-iceland"
if [ ! -f "$OVERLAY/board-ipados27.toml" ]; then
  log "ERROR: $OVERLAY/board-ipados27.toml missing (write it before running setup)"
  exit 1
fi

# board.toml replacement + device-local Phase-1 prelink regression policy
cp "$OVERLAY/board-ipados27.toml" "$ICE/board.toml"
cp "$OVERLAY/prelink-regression-ipados27.json" "$ICE/prelink-regression-ipados27.json"

# patches/xnu-12377: replace wholesale (checkout's macOS dir is stale for this port)
rm -rf "$ICE/patches/xnu-12377"
cp -R "$OVERLAY/patches/xnu-12377" "$ICE/patches/xnu-12377"

# configs/, package/, scripts/: merge (cp -R preserves existing runpy forwarders)
cp -R "$OVERLAY/configs/." "$ICE/configs/"
cp -R "$OVERLAY/package/." "$ICE/package/"
cp -R "$OVERLAY/scripts/." "$ICE/scripts/"

log "overlay copied into $ICE"

# ---------------------------------------------------------------------------
# 5b. Apply tracked Phase-1 fixes (XnuPrelink reference-order tolerance +
#     reviewed 24A446 import identities) after the overlay copy.
# ---------------------------------------------------------------------------
bash "$ROOT/scripts/apply-phase1-fixes.sh"

# ---------------------------------------------------------------------------
# 6. Policy fixtures: merge sheng's ipados-27.0.1-24A446 policies into the
#    iceland clone's scripts/policies/ (tree.py::assemble copies scripts/
#    per-file root -> soc -> device, so tree-first resolution picks these up).
#    Fresh sheng clone carries them as git objects — plain cp from the clone.
# ---------------------------------------------------------------------------
SRC_POL="$CHECKOUTS/UniXNU-sheng/scripts/policies/ipados-27.0.1-24A446"
DST_POL="$ICE/scripts/policies/ipados-27.0.1-24A446"
if [ -d "$SRC_POL" ]; then
  mkdir -p "$DST_POL"
  cp -R "$SRC_POL/." "$DST_POL/"
  log "policy fixtures merged from sheng clone into $DST_POL"
else
  log "WARN: sheng policy dir $SRC_POL not found — root_policies will fall back to device"
fi

# ---------------------------------------------------------------------------
# 7. Gate 1 smoke: defconfig resolves, then fetch + tree assemble
# ---------------------------------------------------------------------------
if [ "${1:-}" != "--no-gate1" ]; then
  log "Gate 1a: defconfig iceland_ipados27_4k_defconfig"
  ( cd "$UNX" && "$RUN_PY" ./unixnu defconfig iceland_ipados27_4k_defconfig -D "$ICE" )
  log "Gate 1b: fetch + tree assemble"
  ( cd "$UNX" && "$RUN_PY" ./unixnu fetch -D "$ICE" )
  ( cd "$UNX" && "$RUN_PY" ./unixnu tree  -D "$ICE" )
  log "Gate 1 passed"
else
  log "--no-gate1: skipping defconfig/fetch/tree smoke test"
fi

log "setup complete. Next: build-opensource.sh (Phase 1 kernel) once sources are verified."
