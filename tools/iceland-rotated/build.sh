#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WS_ROOT="$(cd "$ROOT/../.." && pwd)"
SRC="$ROOT/iceland-rotated.m"
if [ "${1:-}" = "--check" ]; then
  xcrun clang -arch arm64 -mmacosx-version-min=14.0 -fobjc-arc -fblocks -fsyntax-only -Wall -Wextra -Werror "$SRC"
  echo "iceland-rotated --check: syntax OK"
  exit 0
fi
OUT="${1:-$WS_ROOT/build/iceland-rotated}"
mkdir -p "$OUT"
xcrun clang -arch arm64 -mmacosx-version-min=14.0 -fobjc-arc -fblocks -O2 -Wall -Wextra -Werror \
  "$SRC" -o "$OUT/iceland-rotated" \
  -framework Foundation -framework CoreFoundation -framework CoreGraphics -framework IOKit \
  -framework ApplicationServices -lobjc
# Sign ad-hoc with the 4 KiB page size used by the 4K XNU kernel.
codesign --force --sign - --pagesize 4096 --identifier org.iceland.rotated "$OUT/iceland-rotated" >/dev/null
codesign --verify --strict "$OUT/iceland-rotated"
cp "$ROOT/org.iceland.rotated.plist" "$OUT/org.iceland.rotated.plist"
chmod 755 "$OUT/iceland-rotated"
echo "built $OUT/iceland-rotated"
