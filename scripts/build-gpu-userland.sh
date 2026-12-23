#!/usr/bin/env bash
# Phase M2 GPU userland builder (plan_macos.md).
#
# Builds NativeAdrenoMetal.bundle for macOS 27.3 (26C5035r, arm64e) from the
# pinned UniXNU source tree, with two routes:
#
#   --route native  (default) pure UniXNU/NativeMetal mainline
#                   (scripts/build-native-metal-plugin.py, zero m2v/Turnip)
#   --route turnip  AdrenoMetal + metal2vulkan + Turnip route
#                   (mzakamin-hub/iceland-gpu-userland patch set rebased onto
#                   the Phase M0 pins; scripts/build-turnip-darwin.py +
#                   scripts/build-adreno-metal-plugin.py --no-replay)
#
# Both routes embed the 4 KiB-page ad-hoc signature expected by the boot
# add-on; the output is machine-local under checkouts/UniXNU/build/ and is
# never committed.
#
# Host prerequisites (not installed by this script):
#   rustup with toolchain 1.98.0 + rust-src (cargo/rustc)
#   glslang (glslangValidator), bison >= 3.7, flex 2.6.4 (not 2.6.5..2.6.16)
#   python3 >= 3.11 with tomllib, meson/ninja (installed in .cache/mesa-venv)
#
# Usage:
#   ./scripts/build-gpu-userland.sh --check          # verify pins + host env
#   ./scripts/build-gpu-userland.sh                  # build native route
#   ./scripts/build-gpu-userland.sh --route turnip   # build Turnip route
#   ./scripts/build-gpu-userland.sh --addon OUT.img  # also pack the boot add-on
set -euo pipefail

WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../repos.env
source "$WS_ROOT/repos.env"

export PATH="/opt/homebrew/opt/lld/bin:/opt/homebrew/opt/llvm/bin:/opt/homebrew/opt/bison/bin:/opt/homebrew/bin:$PATH"
export CCC_OVERRIDE_OPTIONS="# +-Wno-unknown-warning-option"

PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  if [ -x /opt/homebrew/bin/python3 ]; then PY=/opt/homebrew/bin/python3; else PY=python3; fi
fi
if ! "$PY" -c 'import tomllib' >/dev/null 2>&1; then
  echo "ERROR: $PY is older than Python 3.11 (tomllib required). Set PYTHON=/opt/homebrew/bin/python3." >&2
  exit 1
fi

ROUTE="native"
CHECK_ONLY=0
ADDON=""
PAGESIZE="${UNIXNU_PAGE_SIZE:-4096}"
while [ "$#" -gt 0 ]; do
  case "$1" in
    --route) ROUTE="$2"; shift 2 ;;
    --route=*) ROUTE="${1#*=}"; shift ;;
    --check) CHECK_ONLY=1; shift ;;
    --addon) ADDON="$2"; shift 2 ;;
    --addon=*) ADDON="${1#*=}"; shift ;;
    --pagesize) PAGESIZE="$2"; shift 2 ;;
    -h|--help) sed -n '1,35p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "ERROR: unknown option: $1" >&2; exit 1 ;;
  esac
done
case "$ROUTE" in native|turnip) ;; *) echo "ERROR: --route must be native or turnip" >&2; exit 1 ;; esac

UNIXNU_DIR="$WS_ROOT/checkouts/UniXNU"
if [ ! -d "$UNIXNU_DIR/.git" ] && [ ! -f "$UNIXNU_DIR/.git" ]; then
  echo "ERROR: UniXNU checkout missing at $UNIXNU_DIR; run ./scripts/setup-workspace.sh" >&2
  exit 1
fi

echo "==> [1/5] Verifying Phase M0/M2 source pins"
cur="$(git -C "$UNIXNU_DIR" rev-parse HEAD)"
if [ "$cur" != "$UNIXNU_COMMIT" ]; then
  echo "ERROR: UniXNU HEAD $cur != pinned $UNIXNU_COMMIT" >&2
  exit 1
fi
for sub in drivers/NativeMetal drivers/AdrenoMetal; do
  [ -d "$UNIXNU_DIR/$sub" ] || { echo "ERROR: missing submodule $sub; run ./scripts/setup-workspace.sh" >&2; exit 1; }
done
if [ -d "$UNIXNU_DIR/drivers/NativeMetal" ]; then
  nm_rev="$(git -C "$UNIXNU_DIR/drivers/NativeMetal" rev-parse HEAD 2>/dev/null || true)"
  if [ "$nm_rev" != "$NATIVE_METAL_COMMIT" ]; then
    echo "    WARN: NativeMetal HEAD ${nm_rev:0:12} != pinned ${NATIVE_METAL_COMMIT:0:12} (run setup-workspace.sh to pin)"
  else
    echo "    NativeMetal pinned at ${NATIVE_METAL_COMMIT:0:12}"
  fi
fi

echo "==> [2/5] Applying M2 source fixes (idempotent)"
"$WS_ROOT/scripts/apply-m2-fixes.sh" --userland-only

cd "$UNIXNU_DIR"
OUT_ROOT="$UNIXNU_DIR/build"

ensure_git_pin() {
  local dir="$1" url="$2" commit="$3" label="$4"
  if [ -d "$dir/.git" ] && [ "$(git -C "$dir" rev-parse HEAD 2>/dev/null || true)" = "$commit" ]; then
    echo "    $label: already at ${commit:0:12}"
    return 0
  fi
  rm -rf "$dir"
  mkdir -p "$dir"
  git -C "$dir" init -q
  git -C "$dir" remote add origin "$url"
  echo "    $label: fetching ${commit:0:12} from $url"
  git -C "$dir" -c protocol.version=2 fetch -q --depth 1 origin "$commit"
  git -C "$dir" checkout -q FETCH_HEAD
  if [ "$(git -C "$dir" rev-parse HEAD)" != "$commit" ]; then
    echo "ERROR: $label did not check out $commit" >&2
    exit 1
  fi
}

prepare_mesa() {
  local src="$UNIXNU_DIR/.cache/mesa-work"
  "$PY" - "$UNIXNU_DIR" "$src" <<'PY'
import json, subprocess, sys
from pathlib import Path
root = Path(sys.argv[1]); src = Path(sys.argv[2])
pins = json.loads((root / 'scripts/data/adreno-compiler-inputs.json').read_text())
mesa = pins['mesa']; commit = mesa['commit']
if not (src / '.git').exists():
    src.mkdir(parents=True, exist_ok=True)
    subprocess.run(['git', '-C', str(src), 'init', '-q'], check=True)
    subprocess.run(['git', '-C', str(src), 'remote', 'add', 'origin', mesa.get('mirror') or mesa['repository']], check=True)
    subprocess.run(['git', '-C', str(src), '-c', 'protocol.version=2', 'fetch', '-q', '--depth', '1', 'origin', commit], check=True)
    subprocess.run(['git', '-C', str(src), 'checkout', '-q', 'FETCH_HEAD'], check=True)
cur = subprocess.check_output(['git', '-C', str(src), 'rev-parse', 'HEAD'], text=True).strip()
if cur != commit:
    raise SystemExit(f'Mesa source HEAD {cur} != pinned {commit}')
sys.path.insert(0, str(root / 'scripts'))
from mesa_patch_identity import validate_recorded_patches
try:
    validate_recorded_patches(root, src, pins)
    print(f'    Mesa pinned at {commit[:12]} with {len(pins["patches"])} recorded patches (already applied)')
    raise SystemExit(0)
except SystemExit as exc:
    if exc.code in (0, None):
        raise
# Not in the recorded state: only apply from a clean pinned tree; refuse ambiguous dirty trees.
changed = subprocess.check_output(['git', '-C', str(src), 'status', '--porcelain'], text=True).strip()
if changed:
    raise SystemExit('Mesa worktree is dirty and does not match the recorded patches; clean '
                     f'{src} (git reset --hard HEAD && git clean -fd) and rerun')
for rel in pins['patches']:
    subprocess.run(['git', '-C', str(src), 'apply', str(root / rel)], check=True)
validate_recorded_patches(root, src, pins)
print(f'    Mesa pinned at {commit[:12]} with {len(pins["patches"])} recorded patches')
PY
}

# Turnip-route extra Mesa patches are injected only for the duration of the
# build: the record file, copied patch files and applied Mesa worktree edits
# are restored on exit so `--route native` never sees a dirty shared checkout.
M2_TURNIP_SRC="$UNIXNU_DIR/.cache/mesa-work"
M2_TURNIP_RECORD="$UNIXNU_DIR/scripts/data/adreno-compiler-inputs.json"
M2_TURNIP_BACKUP=""
M2_TURNIP_APPLIED=()
M2_TURNIP_COPIED=()

cleanup_turnip_extras() {
  local src="$M2_TURNIP_SRC" pdir="$WS_ROOT/$ICELAND_GPU_USERLAND_PATCHES_DIR/vendor" i f
  if [ "${#M2_TURNIP_APPLIED[@]}" -gt 0 ] && [ -d "$src/.git" ]; then
    for ((i=${#M2_TURNIP_APPLIED[@]}-1; i>=0; i--)); do
      git -C "$src" apply --reverse "$pdir/${M2_TURNIP_APPLIED[$i]}" >/dev/null 2>&1 || \
        echo "    WARN: could not revert temporary Mesa patch ${M2_TURNIP_APPLIED[$i]}" >&2
    done
  fi
  if [ "${#M2_TURNIP_COPIED[@]}" -gt 0 ]; then
    for f in "${M2_TURNIP_COPIED[@]}"; do rm -f "$f"; done
  fi
  if [ -n "$M2_TURNIP_BACKUP" ] && [ -f "$M2_TURNIP_BACKUP" ]; then
    cp "$M2_TURNIP_BACKUP" "$M2_TURNIP_RECORD"
    rm -f "$M2_TURNIP_BACKUP"
  fi
  M2_TURNIP_APPLIED=()
  M2_TURNIP_COPIED=()
  M2_TURNIP_BACKUP=""
}
trap 'cleanup_turnip_extras' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

prepare_turnip_extras() {
  # Extra Mesa fixes from iceland-gpu-userland that are not part of the
  # UniXNU record (bo-finish-order and several darwin backend fixes are already
  # upstream in the M0 pin).  Each is applied only if it still applies cleanly
  # to the recorded tree; otherwise it is already upstream and skipped.
  local src="$M2_TURNIP_SRC"
  local pdir="$WS_ROOT/$ICELAND_GPU_USERLAND_PATCHES_DIR/vendor"
  local record_add=()
  for p in \
    mesa-iceland-1-bo-finish-order.patch \
    mesa-iceland-2-ir3-round-default.patch \
    mesa-iceland-4-macos-service.patch \
    mesa-iceland-5-dsb-submit.patch; do
    [ -f "$pdir/$p" ] || continue
    if git -C "$src" apply --reverse --check "$pdir/$p" >/dev/null 2>&1; then
      record_add+=("$p")
    elif git -C "$src" apply --check "$pdir/$p" >/dev/null 2>&1; then
      git -C "$src" apply "$pdir/$p"
      M2_TURNIP_APPLIED+=("$p")
      record_add+=("$p")
    else
      echo "    Mesa patch $p does not apply to the M0 pin (fix already upstream?) - skipped"
    fi
  done
  if [ "${#record_add[@]}" -eq 0 ]; then return 0; fi
  mkdir -p "$UNIXNU_DIR/.cache"
  M2_TURNIP_BACKUP="$(mktemp "$UNIXNU_DIR/.cache/adreno-compiler-inputs.m2.XXXXXX")"
  cp "$M2_TURNIP_RECORD" "$M2_TURNIP_BACKUP"
  for p in "${record_add[@]}"; do
    dest="$UNIXNU_DIR/patches/mesa/$p"
    if [ ! -e "$dest" ]; then
      cp "$pdir/$p" "$dest"
      M2_TURNIP_COPIED+=("$dest")
    fi
  done
  # Record the newly applied patches so build-turnip-darwin.py's identity guard
  # accepts the working tree (restored by cleanup_turnip_extras on exit).
  "$PY" - "$UNIXNU_DIR" "${record_add[@]}" <<'PY'
import json, sys
from pathlib import Path
root = Path(sys.argv[1])
record_path = root / 'scripts/data/adreno-compiler-inputs.json'
record = json.loads(record_path.read_text())
for name in sys.argv[2:]:
    rel = 'patches/mesa/' + name
    if rel not in record['patches']:
        record['patches'].append(rel)
record_path.write_text(json.dumps(record, indent=2) + '\n')
PY
}

prepare_translator() {
  local pins="$UNIXNU_DIR/scripts/data/gpu-metal-vulkan-inputs.json"
  local url commit
  url="$("$PY" -c 'import json,sys;print(json.load(open(sys.argv[1]))["translator"]["repository"])' "$pins")"
  commit="$("$PY" -c 'import json,sys;print(json.load(open(sys.argv[1]))["translator"]["commit"])' "$pins")"
  ensure_git_pin "$UNIXNU_DIR/.cache/gpu-reference/metal2vulkan" "$url" "$commit" "metal2vulkan"
}

if [ "$ROUTE" = "turnip" ]; then
  echo "==> [3/5] Preparing Turnip route inputs"
  for tool in glslangValidator; do
    if ! command -v "$tool" >/dev/null 2>&1; then
      echo "ERROR: missing $tool (brew install glslang bison)." >&2
      exit 1
    fi
  done
  if ! command -v cargo >/dev/null 2>&1 || ! command -v rustup >/dev/null 2>&1; then
    echo "ERROR: rustup/cargo missing (need toolchain 1.98.0 + rust-src for -Z build-std)." >&2
    echo "       curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal --component rust-src --default-toolchain 1.98.0" >&2
    exit 1
  fi
  if [ "$CHECK_ONLY" = 0 ]; then
    prepare_mesa
    prepare_turnip_extras
    prepare_translator
  fi
else
  echo "==> [3/5] Native route selected (UniXNU/NativeMetal, no Turnip/m2v)"
fi

echo "==> [4/5] Checking host build environment"
if [ "$ROUTE" = "native" ]; then
  if [ "$CHECK_ONLY" = 1 ]; then
    set +e
    ENV_OUT="$("$PY" "$UNIXNU_DIR/scripts/build-native-metal-plugin.py" --target macos27 --source drivers/NativeMetal --check-env 2>&1)"
    ENV_RC=$?
    set -e
    echo "$ENV_OUT" | head -60
    echo "    Required (install manually): cargo/rustc via rustup toolchain 1.98.0 + rust-src."
    echo "    Auto-generated on first non-check build (not required for --check): .cache/mesa-work and mesa_arm64e_compiler_archives."
    # Required host tools must be installed manually; Mesa source/compiler
    # archives are absent on a fresh host and are generated automatically by
    # build-native-metal-plugin.py's ensure_mesa_compiler_archives() on the
    # first non-check build, so they are not a check failure.
    if ! printf '%s' "$ENV_OUT" | "$PY" -c 'import json,sys; d=json.load(sys.stdin); ch=d.get("checks",{}); sys.exit(0 if all(ch.get(k,{}).get("ok") for k in ("cargo","rustc_toolchain")) else 1)'; then
      echo "ERROR: NativeMetal required host tools missing (rustup/cargo, toolchain 1.98.0 + rust-src)." >&2
      echo "       Install rustup, then: rustup toolchain install 1.98.0 --profile minimal --component rust-src" >&2
      exit 1
    fi
    if [ "$ENV_RC" -ne 0 ]; then
      echo "    Note: Mesa source/compiler archives are not built yet; they are generated automatically on first non-check build."
    fi
    echo "PASS: native route pins and required host tools present (dry check; Mesa archives auto-built on first build)"
    exit 0
  fi
  # Full build path: only verify manually-installed host tools here; let
  # build-native-metal-plugin.py prepare Mesa archives and run its own
  # internal check_env() (it must not be gated on pre-existing Mesa archives).
  for tool in cargo rustup; do
    if ! command -v "$tool" >/dev/null 2>&1; then
      echo "ERROR: missing required host tool: $tool (need rustup 1.98.0 + rust-src)." >&2
      echo "       Install rustup, then: rustup toolchain install 1.98.0 --profile minimal --component rust-src" >&2
      exit 1
    fi
  done
  if ! xcrun --sdk macosx --show-sdk-path >/dev/null 2>&1; then
    echo "ERROR: macOS SDK not found via xcrun." >&2
    exit 1
  fi
  echo "    Host tools present; Mesa compiler archives will be prepared by build-native-metal-plugin.py on first build."
  "$PY" "$UNIXNU_DIR/scripts/build-native-metal-plugin.py" --target macos27 \
    --source drivers/NativeMetal --pagesize "$PAGESIZE" --no-seed-cache
  BUNDLE_DIR="$OUT_ROOT/native-metal-plugin-macos27"
else
  if ! command -v cargo >/dev/null 2>&1; then
    echo "ERROR: rustup/cargo missing for Turnip route." >&2; exit 1
  fi
  if [ "$CHECK_ONLY" = 1 ]; then
    "$PY" -m compileall -q "$UNIXNU_DIR/scripts/build-turnip-darwin.py" "$UNIXNU_DIR/scripts/build-adreno-metal-plugin.py" "$UNIXNU_DIR/scripts/build-adreno-metal-bridge.py"
    echo "PASS: turnip route pins/patches checked (dry check)"
    exit 0
  fi
  "$PY" scripts/build-turnip-darwin.py --target macos27
  "$PY" scripts/build-adreno-metal-plugin.py --target macos27 --no-replay --pagesize "$PAGESIZE"
  BUNDLE_DIR="$OUT_ROOT/adreno-metal-plugin-macos27"
fi

echo "==> [5/5] Artifact"
BUNDLE="$BUNDLE_DIR/NativeAdrenoMetal.bundle"
if [ ! -d "$BUNDLE" ]; then
  echo "ERROR: expected bundle missing at $BUNDLE" >&2
  exit 1
fi
echo "    Bundle: $BUNDLE"
if [ -x /usr/bin/codesign ]; then
  codesign --verify --strict "$BUNDLE"
  codesign --display --verbose=2 "$BUNDLE" 2>&1 | grep -E 'Identifier|Page size|CDHash' || true
fi

if [ -n "$ADDON" ]; then
  echo "==> Packing GPU boot add-on -> $ADDON"
  ADRENO_PLUGIN_DIR="$BUNDLE_DIR" "$PY" scripts/make-gpu-addon.py --prefix GPUBundles --no-daemon "$ADDON"
  echo "    Add-on: $ADDON (never commit; pass to boot payload tooling on the project machine)"
fi

echo ""
echo "M2 GPU userland build complete ($ROUTE route)."
echo "  Bundle : $BUNDLE"
echo "  Notes  : docs/phase-m2-notes.md (Gate 3 uses agx-mac-profile=1 / ci-mps=0 / gpu-metal=1)"
