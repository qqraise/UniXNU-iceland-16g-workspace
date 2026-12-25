#!/usr/bin/env bash
# Shared OPD2513 hardware boot fixes (idempotent), applied to both the macOS
# (checkouts/) and iPadOS (checkouts-ipados27/) build tracks:
#   1. BootShim -> UniXNURamDiskDxe 24-byte payload mailbox (0xC68FF000) + dc cvac
#   2. OpdWdtProbe driver (XBL Gunyah watchdog -> 900E) + early SEC disable/log
#   3. ICELAND_VENDOR_HW=0 pure open-source UEFI RAM-boot stack + 16GB High-DDR map
#
# Usage: bash scripts/apply-shared-boot-fixes.sh <checkouts_dir>
set -euo pipefail

WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CHECKOUTS="${1:-}"
if [ -z "$CHECKOUTS" ]; then
  echo "ERROR: usage: $0 <checkouts_dir>" >&2
  exit 1
fi
UEFI_DIR="$CHECKOUTS/uefi-iceland"
UNIXNU_DIR="$CHECKOUTS/UniXNU"

apply_patch() {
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
  git -C "$repo_dir" apply --check "$patch_file" || true
  exit 1
}

echo "==> Shared OPD2513 boot fixes for $CHECKOUTS"
apply_patch "$WS_ROOT/patches/shared/uefi-bootshim-payload-mailbox.patch" \
  "$UEFI_DIR" "uefi-bootshim-payload-mailbox"
apply_patch "$WS_ROOT/patches/shared/unixnu-bootimg-payload-mailbox.patch" \
  "$UNIXNU_DIR" "unixnu-bootimg-payload-mailbox"
apply_patch "$WS_ROOT/patches/shared/unixnu-adt-aapl-phandle.patch" \
  "$UNIXNU_DIR" "unixnu-adt-aapl-phandle"
apply_patch "$WS_ROOT/patches/shared/uefi-iceland-gunyah-wdt-probe.patch" \
  "$UEFI_DIR" "uefi-iceland-gunyah-wdt-probe"
apply_patch "$WS_ROOT/patches/shared/uefi-iceland-opensource-ramboot.patch" \
  "$UEFI_DIR" "uefi-iceland-opensource-ramboot"

# Early Gunyah WDT disable & log in SiliciumPkg Sec.c (line-ending-neutral so it
# applies cleanly on both macOS and iPadOS tracks even though Sec.c is untracked).
python3 - "$UEFI_DIR/Silicon/Silicium/SiliciumPkg/Sec/Sec.c" <<'PY'
import sys
from pathlib import Path

path = Path(sys.argv[1])
if not path.is_file():
    sys.exit(f'ERROR: {path} missing')
raw = path.read_bytes()
eol = '\r\n' if b'\r\n' in raw else '\n'
sec = raw.decode('utf-8').replace('\r\n', '\n')
if 'OPD2513_GUNYAH_WDT_DISABLE' in sec:
    print('    Sec.c early Gunyah WDT disable: already present')
    sys.exit(0)

helper = """#ifdef OPD2513_GUNYAH_WDT_DISABLE
STATIC
UINT64
OpdSecSmc2 (
  IN  UINT64  Fid,
  IN  UINT64  Arg1,
  IN  UINT64  Arg2,
  OUT UINT64  *Ret2 OPTIONAL
  )
{
  register UINT64  X0 __asm__ ("x0") = Fid;
  register UINT64  X1 __asm__ ("x1") = Arg1;
  register UINT64  X2 __asm__ ("x2") = Arg2;
  register UINT64  X3 __asm__ ("x3") = 0;

  __asm__ volatile (
    "smc #0"
    : "+r" (X0), "+r" (X1), "+r" (X2), "+r" (X3)
    :
    : "memory", "x4", "x5", "x6", "x7", "x8", "x9", "x10", "x11",
      "x12", "x13", "x14", "x15", "x16", "x17"
    );
  if (Ret2 != NULL) {
    *Ret2 = X2;
  }
  return X0;
}
#endif

STATIC
VOID
SecMain (VOID)"""

anchor_fn = 'STATIC\nVOID\nSecMain (VOID)'
anchor_body = 'SecMain (VOID)\n{\n  EFI_STATUS Status;\n\n  // Do Platform Specific Initialization\n  PlatformInitialize ();'
anchor_log = '  // Print Firmware Version\n  PrintFirmwareVersion ();'
for name, anchor in [('SecMain decl', anchor_fn), ('SecMain body', anchor_body), ('PrintFirmwareVersion', anchor_log)]:
    if anchor not in sec:
        sys.exit(f'ERROR: {path}: {name} anchor not found')

sec = sec.replace(anchor_fn, helper, 1)
sec = sec.replace(
    anchor_body,
    'SecMain (VOID)\n{\n  EFI_STATUS Status;\n'
    '#ifdef OPD2513_GUNYAH_WDT_DISABLE\n'
    '  UINT64     WdtStatus;\n'
    '  UINT64     WdtSince = 0;\n'
    '  UINT64     WdtDisable;\n'
    '  UINT64     WdtPing;\n\n'
    '  // Disable the XBL-armed Gunyah watchdog before anything else so it cannot\n'
    '  // bite into Qualcomm 900E while UEFI initializes.\n'
    '  WdtStatus  = OpdSecSmc2 (0x86000006ULL, 0, 0, &WdtSince);\n'
    '  WdtDisable = OpdSecSmc2 (0x86000005ULL, 2ULL, 0, NULL);\n'
    '  WdtPing    = OpdSecSmc2 (0x86000007ULL, 0, 0, NULL);\n'
    '#endif\n\n'
    '  // Do Platform Specific Initialization\n  PlatformInitialize ();',
    1,
)
sec = sec.replace(
    anchor_log,
    '  // Print Firmware Version\n  PrintFirmwareVersion ();\n'
    '#ifdef OPD2513_GUNYAH_WDT_DISABLE\n'
    '  DEBUG ((EFI_D_WARN, "SEC: OPD2513 GUNYAH_WDT status=0x%lx since=0x%lx disable=0x%lx ping=0x%lx\\n",\n'
    '          WdtStatus, WdtSince, WdtDisable, WdtPing));\n'
    '#endif',
    1,
)
path.write_bytes(sec.replace('\n', eol).encode('utf-8'))
print('    Sec.c early Gunyah WDT disable: added')
PY
