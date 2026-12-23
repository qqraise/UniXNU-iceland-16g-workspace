#!/usr/bin/env bash
# Phase M3: per-device random board identity (serial / MLB; 6-byte ROM reserved) for Apple Account.
#
# board.toml keeps non-personal placeholders (<local-serial>, <local-mlb>). The first build
# (or `./scripts/board-identity.sh --ensure`) generates local/identity once with 0600
# permissions and keeps it out of Git: "SERIAL MLB ROM" (ROM = 12 hex digits / 6 bytes,
# reserved for a future CHRP NVRAM bank; macOS does not read an ASCII ADT /rom property).
# `iceland_board_identity_begin` injects serial/MLB into
# checkouts/UniXNU-iceland/board.toml for the duration of a build and restores the
# placeholders on exit (trap).
#
# Usage:
#   ./scripts/board-identity.sh --ensure      # create local/identity if missing
#   ./scripts/board-identity.sh --apply       # inject values into board.toml
#   ./scripts/board-identity.sh --restore     # restore placeholders
#   ./scripts/board-identity.sh --status      # report whether placeholders are present
#
# Sourced use (build scripts):
#   source "$WS_ROOT/scripts/board-identity.sh"
#   iceland_board_identity_begin

_board_identity_ws() {
  if [ -n "${WS_ROOT:-}" ] && [ -d "$WS_ROOT/checkouts" ]; then
    printf '%s\n' "$WS_ROOT"
  else
    (cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
  fi
}

BI_WS="$(_board_identity_ws)"
BI_BOARD="${ICELAND_BOARD_TOML:-$BI_WS/checkouts/UniXNU-iceland/board.toml}"
BI_IDENTITY="${ICELAND_IDENTITY_FILE:-$BI_WS/local/identity}"
BI_PH_SERIAL='<local-serial>'
BI_PH_MLB='<local-mlb>'

iceland_board_identity_ensure() {
  if [ ! -s "$BI_IDENTITY" ]; then
    mkdir -p "$(dirname "$BI_IDENTITY")"
    (
      umask 077
      python3 -I - "$BI_IDENTITY.tmp" <<'PY'
import secrets, sys
alphabet = "0123456789ABCDEFGHJKLMNPQRSTUVWXYZ"
s = "OP" + "".join(secrets.choice(alphabet) for _ in range(8))
m = "OP" + "".join(secrets.choice(alphabet) for _ in range(15))
r = secrets.token_hex(6).upper()
with open(sys.argv[1], "w") as f:
    f.write(f"{s} {m} {r}\n")
PY
    )
    mv "$BI_IDENTITY.tmp" "$BI_IDENTITY"
    chmod 600 "$BI_IDENTITY"
  fi
  if ! read -r BI_SERIAL BI_MLB BI_ROM _ < "$BI_IDENTITY"; then
    echo "ERROR: cannot read device identity from $BI_IDENTITY" >&2
    return 1
  fi
  if [[ ! "$BI_SERIAL" =~ ^[A-Z0-9]{10,12}$ ]] || \
     [[ ! "$BI_MLB" =~ ^[A-Z0-9]{17}$ ]] || \
     [[ ! "$BI_ROM" =~ ^[0-9A-F]{12}$ ]]; then
    echo "ERROR: malformed identity in $BI_IDENTITY (expected SERIAL MLB ROM)" >&2
    return 1
  fi
}

iceland_board_identity_set() {
  local serial="$1" mlb="$2"
  [ -f "$BI_BOARD" ] || { echo "ERROR: $BI_BOARD missing" >&2; return 1; }
  python3 - "$BI_BOARD" "$serial" "$mlb" <<'PY'
import re, sys
from pathlib import Path
path = Path(sys.argv[1])
serial, mlb = sys.argv[2:4]
text = path.read_text()
for key, value in (("serial-number", serial), ("mlb-serial-number", mlb)):
    pattern = rf'(?m)^{re.escape(key)}\s*=\s*"[^"\n]*"$'
    text, count = re.subn(pattern, f'{key} = "{value}"', text, count=1)
    if count != 1:
        raise SystemExit(f'ERROR: {path}: expected exactly one {key} in [adt.root.string]')
path.write_text(text)
PY
}

iceland_board_identity_restore() {
  [ -f "$BI_BOARD" ] || return 0
  iceland_board_identity_set "$BI_PH_SERIAL" "$BI_PH_MLB"
}

iceland_board_identity_begin() {
  iceland_board_identity_ensure || return 1
  iceland_board_identity_set "$BI_SERIAL" "$BI_MLB" || return 1
  echo "==> Board identity injected from ${BI_IDENTITY#$BI_WS/} (placeholders restored on exit)"
  trap 'iceland_board_identity_restore' EXIT
  trap 'iceland_board_identity_restore; exit 130' INT TERM
}

iceland_board_identity_status() {
  if grep -qx "serial-number = \"$BI_PH_SERIAL\"" "$BI_BOARD" 2>/dev/null; then
    echo "placeholders"
  else
    echo "injected"
  fi
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  set -euo pipefail
  case "${1:-}" in
    --ensure)
      iceland_board_identity_ensure
      echo "local device identity ready: ${BI_IDENTITY#$BI_WS/} (values not printed)" ;;
    --apply)
      iceland_board_identity_ensure
      iceland_board_identity_set "$BI_SERIAL" "$BI_MLB"
      echo "injected local serial/MLB into ${BI_BOARD#$BI_WS/} (6-byte ROM kept in local/identity)" ;;
    --restore)
      iceland_board_identity_restore
      echo "restored placeholders in ${BI_BOARD#$BI_WS/}" ;;
    --status)
      echo "$(iceland_board_identity_status): ${BI_BOARD#$BI_WS/}" ;;
    *)
      echo "usage: $0 [--ensure|--apply|--restore|--status]" >&2
      exit 2 ;;
  esac
fi
