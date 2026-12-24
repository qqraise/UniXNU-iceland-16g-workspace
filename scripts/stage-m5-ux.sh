#!/usr/bin/env bash
# SPDX-License-Identifier: BSD-2-Clause-Patent
# Phase M5 UX staging: iceland-rotated LaunchAgent + ErhaiStatus profile and app.
#
#   ./scripts/stage-m5-ux.sh --check
#   ./scripts/stage-m5-ux.sh --stage [DIR]       # default DIR=build/m5-ux
#   sudo ./scripts/stage-m5-ux.sh --install [DIR]  # default DIR=build/m5-ux
#
# Zero-binary policy: ErhaiStatus.app is never stored in Git. It is built from
# pinned source yzddmr6/ErhaiStatus@07e3f6b65348 by scripts/build-m5-userland.sh
# (or supplied via ICELAND_ERHAISTATUS_APP), ad-hoc signed with 4 KiB pages, and
# staged for the same install tree that stage-m5-userland.py places under
# firmware/ux/ so build-boot-runtime.py writes both CDHashes into the Owner
# TrustCache. On device, --install may point at /private/var/ngpu/firmware/ux.
set -euo pipefail
WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=../repos.env
source "$WS_ROOT/repos.env"
PROFILE_SRC="$WS_ROOT/configs/erhaistatus-iceland.json5"
PY="${PYTHON:-python3}"

MODE="--check"
OUT="$WS_ROOT/build/m5-ux"
if [ "$#" -gt 0 ]; then
  MODE="$1"
  shift
fi
if [ "$#" -gt 0 ]; then
  OUT="$1"
  shift
fi
if [ "$#" -gt 0 ]; then
  echo "stage-m5-ux: unexpected argument: $1" >&2
  exit 2
fi
case "$OUT" in /*) ;; *) OUT="$WS_ROOT/$OUT" ;; esac

stage_tree() {
  local dest="$1"
  "$WS_ROOT/scripts/m5-ux-tree.py" --dest "$dest"
}

case "$MODE" in
  --check)
    "$WS_ROOT/scripts/build-m5-userland.sh" --check
    [ -f "$PROFILE_SRC" ] || { echo "missing device profile $PROFILE_SRC" >&2; exit 1; }
    [ -f "$WS_ROOT/tools/iceland-rotated/org.iceland.rotated.plist" ] || { echo "missing LaunchAgent plist" >&2; exit 1; }
    "$PY" - "$PROFILE_SRC" <<'PY'
import pathlib, sys
p = pathlib.Path(sys.argv[1]).read_text()
need = ["schema: 1", "IcelandTelemetry", "IcelandBootMailbox", "request-next", "pending-next",
        "have-android", "charge-limit", "preference-toggle",
        'domain: "org.iceland.power"', 'key: "ChargeLimit80"',
        'notify: "org.iceland.power.prefs"',
        'directory: "/Library/Application Support/iceland-macos"',
        'github: "UniXNU/UniXNU"',
        "org.iceland.rotated", "orientation-edge", "orientation-seq"]
missing = [x for x in need if x not in p]
if missing:
    sys.exit("profile missing: " + ", ".join(missing))
forbidden = ["iokit-level", "levels: [80]", "upgrade:"]
for x in forbidden:
    if x in p:
        sys.exit("profile has forbidden marker: " + x)
print("check-m5-profile: OK (%d profile markers)" % len(need))
PY
    echo "stage-m5-ux --check: OK"
    ;;
  --stage)
    "$WS_ROOT/scripts/build-m5-userland.sh"
    stage_tree "$OUT"
    echo "staged Phase M5 UX in $OUT"
    ;;
  --install)
    [ "$(id -u)" = 0 ] || { echo "stage-m5-ux.sh --install: run as root" >&2; exit 1; }
    for f in \
      "$OUT/usr/local/libexec/iceland-rotated" \
      "$OUT/Library/LaunchAgents/org.iceland.rotated.plist" \
      "$OUT/Library/Application Support/ErhaiStatus/profile.json5" \
      "$OUT/Library/Application Support/iceland-macos/VERSION" \
      "$OUT/Library/Application Support/iceland-macos/NOTICE" \
      "$OUT/Library/Application Support/iceland-macos/cdhashes.txt" \
      "$OUT/Applications/ErhaiStatus.app/Contents/MacOS/ErhaiStatus"; do
      [ -f "$f" ] || { echo "missing staged file: $f (run --stage first, or use /private/var/ngpu/firmware/ux)" >&2; exit 1; }
    done
    if command -v python3 >/dev/null 2>&1; then
      python3 "$WS_ROOT/scripts/checks/check-m5-macho.py" \
        --require-identifier org.erhai.status --require-identifier org.iceland.rotated \
        "$OUT/Applications/ErhaiStatus.app" "$OUT/usr/local/libexec/iceland-rotated"
    fi
    install -d -o root -g wheel -m 755 /usr/local/libexec /Library/LaunchAgents \
      "/Library/Application Support/ErhaiStatus" "/Library/Application Support/iceland-macos"
    install -o root -g wheel -m 755 "$OUT/usr/local/libexec/iceland-rotated" /usr/local/libexec/iceland-rotated
    install -o root -g wheel -m 644 "$OUT/Library/LaunchAgents/org.iceland.rotated.plist" /Library/LaunchAgents/org.iceland.rotated.plist
    install -o root -g wheel -m 644 "$OUT/Library/Application Support/ErhaiStatus/profile.json5" "/Library/Application Support/ErhaiStatus/profile.json5"
    for f in VERSION NOTICE cdhashes.txt; do
      install -o root -g wheel -m 644 "$OUT/Library/Application Support/iceland-macos/$f" "/Library/Application Support/iceland-macos/$f"
    done
    rm -rf /Applications/ErhaiStatus.app
    cp -R "$OUT/Applications/ErhaiStatus.app" /Applications/ErhaiStatus.app
    chown -R root:wheel /Applications/ErhaiStatus.app
    U=$(stat -f %u /dev/console 2>/dev/null || echo 0)
    if [ "$U" != 0 ]; then
      launchctl bootout "gui/$U/org.iceland.rotated" 2>/dev/null || true
      launchctl bootstrap "gui/$U" /Library/LaunchAgents/org.iceland.rotated.plist 2>/dev/null || true
    fi
    echo "installed iceland-rotated + ErhaiStatus profile/app (4 KiB signed, Owner TrustCache required):"
    sed 's/^/  cdhash /' "$OUT/Library/Application Support/iceland-macos/cdhashes.txt"
    ;;
  *)
    echo "usage: $0 --check | --stage [DIR] | --install [DIR]" >&2
    exit 2
    ;;
esac
