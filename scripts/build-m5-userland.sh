#!/usr/bin/env bash
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Phase M5 userland builder: ErhaiStatus.app from pinned source + iceland-rotated.
#
#   ./scripts/build-m5-userland.sh --check     # verify pins, sources and tool syntax
#   ./scripts/build-m5-userland.sh             # build + 4 KiB ad-hoc sign (cached)
#   ./scripts/build-m5-userland.sh --force     # ignore cached manifest and rebuild
#
# ErhaiStatus is built from checkouts/ErhaiStatus@07e3f6b65348 (the pinned
# upstream commit has no GitHub release asset). Both products are ad-hoc signed with
# --pagesize 4096, verified against the Mach-O CodeDirectory, and recorded in
# build/m5-userland/m5-userland-manifest.json with their 40-hex CDHashes.
# Zero binaries are stored in Git; outputs stay under gitignored build/.
set -euo pipefail
WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../repos.env
source "$WS_ROOT/repos.env"
export PATH="/opt/homebrew/opt/llvm/bin:/opt/homebrew/bin:$PATH"

PY="${PYTHON:-/opt/homebrew/bin/python3}"
[ -x "$PY" ] || PY="$(command -v python3)"
ERHAI_DIR="$WS_ROOT/checkouts/ErhaiStatus"
BUILD_ROOT="$WS_ROOT/build/m5-userland"
ERHAI_OUT="$BUILD_ROOT/erhai"
ROT_OUT="$BUILD_ROOT/iceland-rotated"
MANIFEST="$BUILD_ROOT/m5-userland-manifest.json"

CHECK_ONLY=0
FORCE=0
while [ "$#" -gt 0 ]; do
  case "$1" in
    --check) CHECK_ONLY=1; shift ;;
    --force) FORCE=1; shift ;;
    -h|--help) sed -n '1,19p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "build-m5-userland: unknown option: $1" >&2; exit 2 ;;
  esac
done

ensure_checkout() {
  if [ ! -d "$ERHAI_DIR/.git" ]; then
    if [ "$CHECK_ONLY" = 1 ]; then
      echo "ERROR: $ERHAI_DIR missing; run ./scripts/setup-workspace.sh first" >&2
      exit 1
    fi
    rm -rf "$ERHAI_DIR"
    mkdir -p "$ERHAI_DIR"
    git -C "$ERHAI_DIR" init -q
    git -C "$ERHAI_DIR" remote add origin "$ERHAISTATUS_URL"
  fi
  local cur
  cur="$(git -C "$ERHAI_DIR" rev-parse HEAD 2>/dev/null || true)"
  if [ "$cur" != "$ERHAISTATUS_COMMIT" ]; then
    if [ "$CHECK_ONLY" = 1 ]; then
      echo "ERROR: ErhaiStatus is at ${cur:-unknown}, want pinned $ERHAISTATUS_COMMIT" >&2
      exit 1
    fi
    git -C "$ERHAI_DIR" remote set-url origin "$ERHAISTATUS_URL"
    if ! git -C "$ERHAI_DIR" cat-file -e "$ERHAISTATUS_COMMIT^{commit}" 2>/dev/null; then
      git -C "$ERHAI_DIR" -c protocol.version=2 fetch -q --depth 1 origin "$ERHAISTATUS_COMMIT" || \
        git -C "$ERHAI_DIR" fetch -q origin "$ERHAISTATUS_COMMIT"
    fi
    git -C "$ERHAI_DIR" checkout -q --force --detach "$ERHAISTATUS_COMMIT"
  fi
}

check_sources() {
  if [ -n "${ICELAND_ERHAISTATUS_APP:-}" ]; then
    local app="$ICELAND_ERHAISTATUS_APP"
    [ -d "$app/ErhaiStatus.app" ] && app="$app/ErhaiStatus.app"
    [ -d "$app" ] || { echo "ERROR: ICELAND_ERHAISTATUS_APP has no ErhaiStatus.app: $ICELAND_ERHAISTATUS_APP" >&2; exit 1; }
    [ -x "$app/Contents/MacOS/ErhaiStatus" ] || { echo "ERROR: local app missing Contents/MacOS/ErhaiStatus" >&2; exit 1; }
  else
    ensure_checkout
    local f
    for f in build.py src/Profile.m src/Controls.m src/StatusPopoverView.m \
             resources/AppIcon.icns resources/en.lproj resources/zh-Hans.lproj; do
      [ -e "$ERHAI_DIR/$f" ] || { echo "ERROR: pinned ErhaiStatus missing $f" >&2; exit 1; }
    done
    grep -q 'preference-toggle' "$ERHAI_DIR/docs/PROFILE.md" || {
      echo "ERROR: pinned ErhaiStatus PROFILE.md lacks preference-toggle" >&2; exit 1; }
    grep -q 'iokit-level' "$ERHAI_DIR/src/Profile.m" || {
      echo "ERROR: pinned ErhaiStatus does not match 07e3f6b65348 (iokit-level missing)" >&2; exit 1; }
    grep -q 'ErhaiLevelControl' "$ERHAI_DIR/src/Controls.m" || {
      echo "ERROR: pinned ErhaiStatus does not match 07e3f6b65348 (ErhaiLevelControl missing)" >&2; exit 1; }
    grep -q "'--config-file', '/dev/null'" "$ERHAI_DIR/build.py" || {
      echo "ERROR: pinned ErhaiStatus build.py changed signing interface" >&2; exit 1; }
  fi
  [ -f "$WS_ROOT/tools/iceland-rotated/iceland-rotated.m" ] || { echo "ERROR: missing iceland-rotated.m" >&2; exit 1; }
  "$WS_ROOT/tools/iceland-rotated/build.sh" --check
}

fingerprint() {
  "$PY" - "$WS_ROOT" "$ERHAISTATUS_COMMIT" <<'PY'
import hashlib, os, pathlib, sys
ws = pathlib.Path(sys.argv[1])
commit = sys.argv[2]
h = hashlib.sha256(("erhaistatus=" + commit + "\n").encode())
root = ws / "checkouts/ErhaiStatus"
files = []
for p in sorted(root.rglob("*")):
    if not p.is_file() or p.is_symlink() or ".git" in p.parts:
        continue
    files.append((str(p.relative_to(ws)), p))
for rel in ("tools/iceland-rotated/iceland-rotated.m", "tools/iceland-rotated/build.sh",
            "scripts/build-m5-userland.sh"):
    p = ws / rel
    if p.is_file():
        files.append((rel, p))
local_app = os.environ.get("ICELAND_ERHAISTATUS_APP", "")
if local_app:
    h.update(("local_app=" + local_app + "\n").encode())
    p = pathlib.Path(local_app)
    if p.is_dir() and (p / "ErhaiStatus.app").is_dir():
        p = p / "ErhaiStatus.app"
    if p.is_dir():
        for q in sorted(p.rglob("*")):
            if q.is_file() and not q.is_symlink():
                files.append((str(q.relative_to(p)), q))
for rel, p in sorted(files):
    h.update(rel.encode() + b"\0" + p.read_bytes() + b"\0")
print(h.hexdigest())
PY
}

check_sources
if [ "$CHECK_ONLY" = 1 ]; then
  echo "PASS: ErhaiStatus @ ${ERHAISTATUS_COMMIT:0:12}, iceland-rotated, build.py verified"
  exit 0
fi

FP="$(fingerprint)"
if [ "$FORCE" = 0 ] && [ -f "$MANIFEST" ] && [ -x "$ERHAI_OUT/ErhaiStatus.app/Contents/MacOS/ErhaiStatus" ] && \
   [ -x "$ROT_OUT/iceland-rotated" ]; then
  if "$PY" - "$MANIFEST" "$FP" <<'PY'
import json, sys
try:
    data = json.load(open(sys.argv[1]))
    sys.exit(0 if data.get("fingerprint") == sys.argv[2] and data.get("pagesize") == 4096 else 1)
except Exception:
    sys.exit(1)
PY
  then
    echo "reusing verified M5 userland in $BUILD_ROOT (fingerprint ${FP:0:12})"
    echo "  manifest: $MANIFEST"
    exit 0
  fi
fi

echo "==> Building ErhaiStatus.app @ ${ERHAISTATUS_COMMIT:0:12}"
rm -rf "$BUILD_ROOT"
mkdir -p "$ERHAI_OUT" "$ROT_OUT" "$BUILD_ROOT/shims"

if [ -n "${ICELAND_ERHAISTATUS_APP:-}" ]; then
  SRC_APP="$ICELAND_ERHAISTATUS_APP"
  if [ -d "$SRC_APP/ErhaiStatus.app" ]; then SRC_APP="$SRC_APP/ErhaiStatus.app"; fi
  [ -d "$SRC_APP" ] || { echo "ERROR: ICELAND_ERHAISTATUS_APP has no ErhaiStatus.app: $ICELAND_ERHAISTATUS_APP" >&2; exit 1; }
  cp -R "$SRC_APP" "$ERHAI_OUT/ErhaiStatus.app"
else
  if ! xcrun --sdk macosx --show-sdk-path >/dev/null 2>&1; then
    echo "ERROR: macOS SDK not found via xcrun" >&2
    exit 1
  fi
  SDK_PATH="$(xcrun --sdk macosx --show-sdk-path)"
  cat > "$BUILD_ROOT/shims/rcodesign" <<'SHIM'
#!/usr/bin/env bash
# Local rcodesign shim for ErhaiStatus/build.py: ad-hoc codesign with 4 KiB pages.
set -euo pipefail
[ "${1:-}" = "sign" ] || { echo "rcodesign shim: only 'sign' supported" >&2; exit 2; }
shift
ENTITLEMENTS=""
TARGET=""
while [ "$#" -gt 0 ]; do
  case "$1" in
    --config-file) shift 2 ;;
    --entitlements-xml-file) ENTITLEMENTS="${2:-}"; shift 2 ;;
    --*) echo "rcodesign shim: unsupported option $1" >&2; exit 2 ;;
    *) TARGET="$1"; shift ;;
  esac
done
[ -n "$TARGET" ] || { echo "rcodesign shim: missing target" >&2; exit 2; }
ARGS=(--force --sign - --pagesize 4096 --identifier org.erhai.status)
[ -n "$ENTITLEMENTS" ] && ARGS+=(--entitlements "$ENTITLEMENTS")
exec /usr/bin/codesign "${ARGS[@]}" "$TARGET"
SHIM
  chmod +x "$BUILD_ROOT/shims/rcodesign"
  (
    cd "$ERHAI_DIR"
    SDK="$SDK_PATH" CC=/usr/bin/clang LD=/usr/bin/ld \
      SIGNER="$BUILD_ROOT/shims/rcodesign" ARCHS=arm64 \
      "$PY" "$ERHAI_DIR/build.py" "$ERHAI_OUT"
  )
fi

echo "==> Building iceland-rotated"
"$WS_ROOT/tools/iceland-rotated/build.sh" "$ROT_OUT"

echo "==> Verifying 4 KiB signatures and CDHashes"
codesign --verify --strict "$ERHAI_OUT/ErhaiStatus.app"
"$PY" "$WS_ROOT/scripts/checks/check-m5-macho.py" --json --require-identifier org.erhai.status \
  "$ERHAI_OUT/ErhaiStatus.app" > "$BUILD_ROOT/verify-erhai.json"
"$PY" "$WS_ROOT/scripts/checks/check-m5-macho.py" --json --require-identifier org.iceland.rotated \
  "$ROT_OUT/iceland-rotated" > "$BUILD_ROOT/verify-rotated.json"

"$PY" - "$BUILD_ROOT" "$MANIFEST" "$FP" "$ERHAISTATUS_COMMIT" <<'PY'
import json, pathlib, sys
root = pathlib.Path(sys.argv[1])
manifest_path = pathlib.Path(sys.argv[2])
fingerprint = sys.argv[3]
commit = sys.argv[4]
products = [
    {"name": "ErhaiStatus.app", "kind": "app", "path": "erhai/ErhaiStatus.app",
     "files": json.loads((root / "verify-erhai.json").read_text())["files"]},
    {"name": "iceland-rotated", "kind": "tool", "path": "iceland-rotated/iceland-rotated",
     "files": json.loads((root / "verify-rotated.json").read_text())["files"]},
]
cdhashes = sorted({f["cdhash"] for product in products for f in product["files"]})
if len(cdhashes) != 2 or any(len(h) != 40 for h in cdhashes):
    raise SystemExit("expected 2 signed 40-hex CDHashes, got %r" % (cdhashes,))
for product in products:
    for file in product["files"]:
        file.pop("root", None)
manifest = {
    "phase": "M5",
    "pagesize": 4096,
    "fingerprint": fingerprint,
    "erhaistatus": {"commit": commit, "source": "checkouts/ErhaiStatus"},
    "products": products,
    "cdhashes": cdhashes,
}
manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")
(root / "cdhashes.txt").write_text("\n".join(cdhashes) + "\n")
print("CDHashes:")
for h in cdhashes:
    print("  " + h)
PY

echo "M5 userland build complete:"
echo "  App     : $ERHAI_OUT/ErhaiStatus.app"
echo "  Agent   : $ROT_OUT/iceland-rotated"
echo "  Manifest: $MANIFEST"
