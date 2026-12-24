#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WS_ROOT="$(cd "$ROOT/../.." && pwd)"
S="${1:-$WS_ROOT/build/iceland-rotated}"
JOB="/Library/LaunchAgents/org.iceland.rotated.plist"
[ "$(id -u)" = 0 ] || { echo "install.sh: run as root" >&2; exit 1; }
[ -x "$S/iceland-rotated" ] || { echo "install.sh: missing $S/iceland-rotated (run tools/iceland-rotated/build.sh)" >&2; exit 1; }
install -d -o root -g wheel -m 755 /usr/local/libexec
install -o root -g wheel -m 755 "$S/iceland-rotated" /usr/local/libexec/iceland-rotated
install -o root -g wheel -m 644 "$S/org.iceland.rotated.plist" "$JOB"
U=$(stat -f %u /dev/console 2>/dev/null || echo 0)
if [ "$U" != 0 ]; then
  launchctl bootout "gui/$U/org.iceland.rotated" 2>/dev/null || true
  launchctl bootstrap "gui/$U" "$JOB" 2>/dev/null || echo "install.sh: launchctl bootstrap failed; agent loads at next login" >&2
fi
echo "installed /usr/local/libexec/iceland-rotated"
