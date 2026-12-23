#!/usr/bin/env bash
# Restore the 16GB+512GB (OPD2513) DXE_Heap memory descriptor in KMUIPRO/uefi-iceland.
#
# KMUIPRO/uefi-iceland was adjusted for the 12GB+256GB variant (DXE_Heap at 0x8C0000000).
# Platforms/OnePlus/infinitiPkg keeps the original 16GB baseline: 0xB00F0000, size 0x131A0000.
# All other descriptors in the two MemoryMapLib.c files are identical.
set -euo pipefail

WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MEMMAP="$WS_ROOT/checkouts/uefi-iceland/Platforms/OnePlus/icelandPkg/Library/MemoryMapLib/MemoryMapLib.c"

if [ ! -f "$MEMMAP" ]; then
  echo "ERROR: $MEMMAP missing; run ./scripts/setup-workspace.sh first" >&2
  exit 1
fi

python3 - "$MEMMAP" <<'PY'
import sys
from pathlib import Path

path = Path(sys.argv[1])
raw = path.read_bytes()
old = (b'  {"DXE_Heap",           0x8C0000000, 0x10000000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN}, '
       b'// iceland 12GB: was 16GB-only 0xB00F0000; UEFI heap reclaims 256 MiB of the 9 GiB high window (sheng 12GiB approach)')
new = (b'  {"DXE_Heap",           0xB00F0000, 0x131A0000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv,   WRITE_BACK_XN}, '
       b'// 16GB+512GB OPD2513 baseline (matches Platforms/OnePlus/infinitiPkg)')

if new in raw:
    print('==> Fix 16GB UEFI active: MemoryMapLib.c already uses DXE_Heap 0xB00F0000/0x131A0000')
elif old in raw:
    path.write_bytes(raw.replace(old, new, 1))
    print('==> Fix 16GB UEFI applied: DXE_Heap 0x8C0000000 -> 0xB00F0000 (size 0x131A0000)')
else:
    # Handle CRLF-containing line as well.
    old_crlf = old.replace(b'\n', b'\r\n')
    if old_crlf in raw:
        path.write_bytes(raw.replace(old_crlf, new, 1))
        print('==> Fix 16GB UEFI applied: DXE_Heap 0x8C0000000 -> 0xB00F0000 (size 0x131A0000)')
    else:
        raise SystemExit('ERROR: unrecognized DXE_Heap line in MemoryMapLib.c')
PY
