#!/usr/bin/env bash
# Phase M1: extract the machine-local proprietary UEFI inputs from YOUR OWN
# OnePlus Pad 3 Pro (OPD2513, 16GB+512GB). Nothing here is committed to Git:
# every output lands under inputs/ or the gitignored checkouts/ tree.
#
# Sources (use whichever you have):
#   --dxe-dir DIR       A pre-extracted Binaries/iceland tree (QcomPkg/... and
#                       MdeModulePkg/... with .inf wrappers), e.g. produced by
#                       UEFIExtract + the Mu-Silicium import scripts on your own
#                       stock xbl_config/uefi dump. Validated against DXE.inc /
#                       APRIORI.inc before installation.
#   --xbl FILE          Raw stock xbl.elf / xbl_config partition dump. With
#   --uefi FILE         UEFIExtract on PATH (or $UEFI_EXTRACT) the firmware
#                       volumes are unpacked into inputs/uefi-extract/ for the
#                       import step; the GUID->INF mapping itself needs the
#                       Mu-Silicium import tooling, then rerun with --dxe-dir.
#   --fdt FILE          Stock 16GB FDT (adb root: /sys/firmware/fdt).
#   --vendor-boot FILE  Stock vendor_boot_b.img; the DTB is unpacked from it.
#   --adb               Live extraction over adb (requires root): pulls the FDT
#                       and, unless --skip-firmware, the Adreno 840 / NT36536 /
#                       Iris VPU 4.0 firmware into inputs/.
#
# After installation the script re-asserts the 16GB DXE_Heap, strips icelandPkg
# BOMs, points unixnu.local.toml [build] dtb at the installed FdtBlob and runs
# check-inputs.sh. See docs/phase-m1-gate2-runbook.md for the boot procedure.
set -euo pipefail

WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PATH="/opt/homebrew/bin:$PATH"
UEFI_DIR="$WS_ROOT/checkouts/uefi-iceland"
UEFI_BIN="$UEFI_DIR/Binaries/iceland"
FDTBLOB="$UEFI_DIR/Platforms/OnePlus/icelandPkg/FdtBlob/oneplus-iceland.dtb"
INPUTS="$WS_ROOT/inputs"
LOCAL_TOML="$WS_ROOT/checkouts/UniXNU/unixnu.local.toml"

DXE_DIR="" XBL="" UEFI_DUMP="" FDT="" VENDOR_BOOT="" USE_ADB=0 SKIP_FW=0 SERIAL=""
while [ $# -gt 0 ]; do
  case "$1" in
    --dxe-dir) DXE_DIR="$2"; shift 2 ;;
    --xbl) XBL="$2"; shift 2 ;;
    --uefi) UEFI_DUMP="$2"; shift 2 ;;
    --fdt) FDT="$2"; shift 2 ;;
    --vendor-boot) VENDOR_BOOT="$2"; shift 2 ;;
    --adb) USE_ADB=1; shift ;;
    --skip-firmware) SKIP_FW=1; shift ;;
    --serial) SERIAL="$2"; shift 2 ;;
    -h|--help) grep '^#' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "ERROR: unknown option $1" >&2; exit 1 ;;
  esac
done

ADB=(adb)
[ -n "$SERIAL" ] && ADB=(adb -s "$SERIAL")
mkdir -p "$INPUTS/uefi-inputs" "$INPUTS/uefi-extract"

# ---------------------------------------------------------------- DXE tree ---
install_dxe_tree() {
  local src="$1"
  echo "==> Validating extracted DXE tree against icelandPkg DXE.inc / APRIORI.inc"
  python3 - "$src" "$UEFI_DIR" <<'PY'
import re, sys
from pathlib import Path
src, uefi = Path(sys.argv[1]), Path(sys.argv[2])
needed = set()
for inc in ('DXE.inc', 'APRIORI.inc'):
    text = (uefi / 'Platforms/OnePlus/icelandPkg/Include' / inc).read_text()
    for line in text.splitlines():
        line = line.strip()
        if line.startswith('#') or line.startswith('!'):
            continue
        m = re.match(r'(?:INF|FILE\s+\w+)\s+(Binaries/iceland/\S+)', line)
        if m and m.group(1).endswith('.inf'):
            needed.add(m.group(1)[len('Binaries/iceland/'):])
missing = sorted(p for p in needed if not (src / p).is_file())
if missing:
    print(f'ERROR: {len(missing)} referenced INF(s) missing from {src}:', file=sys.stderr)
    for p in missing[:20]:
        print(f'  {p}', file=sys.stderr)
    raise SystemExit(1)
for extra in ('QcomPkg/QcomPkg.dsc.inc', 'QcomPkg/Extra.fdf.inc'):
    if not (src / extra).is_file():
        print(f'ERROR: {extra} missing (needed by KaanapaliPkg.dsc.inc / iceland.fdf)', file=sys.stderr)
        raise SystemExit(1)
print(f'  [OK] all {len(needed)} referenced driver INFs + QcomPkg includes present')
PY
  if [ -d "$UEFI_BIN" ] && [ -n "$(ls -A "$UEFI_BIN" 2>/dev/null)" ]; then
    echo "    Existing Binaries/iceland kept as inputs/uefi-inputs/binaries-previous"
    rm -rf "$INPUTS/uefi-inputs/binaries-previous"
    mv "$UEFI_BIN" "$INPUTS/uefi-inputs/binaries-previous"
  fi
  mkdir -p "$UEFI_BIN"
  cp -R "$src/." "$UEFI_BIN/"
  echo "==> Installed Qualcomm DXE tree: $UEFI_BIN ($(find "$UEFI_BIN" -name '*.inf' | wc -l | tr -d ' ') INFs)"
}

if [ -n "$DXE_DIR" ]; then
  [ -d "$DXE_DIR" ] || { echo "ERROR: --dxe-dir $DXE_DIR is not a directory" >&2; exit 1; }
  install_dxe_tree "$DXE_DIR"
fi

for dump in "$XBL" "$UEFI_DUMP"; do
  [ -n "$dump" ] || continue
  [ -f "$dump" ] || { echo "ERROR: dump $dump not found" >&2; exit 1; }
  EXTRACT="${UEFI_EXTRACT:-$(command -v UEFIExtract || command -v uefiextract || true)}"
  if [ -z "$EXTRACT" ]; then
    echo "ERROR: UEFIExtract not found (brew install uefiextract or set UEFI_EXTRACT)." >&2
    echo "       Cannot unpack $dump; extract the DXE tree elsewhere and use --dxe-dir." >&2
    exit 1
  fi
  name="$(basename "$dump")"
  out="$INPUTS/uefi-extract/$name"
  echo "==> UEFIExtract: $dump -> $out"
  mkdir -p "$out"
  "$EXTRACT" "$dump" -o "$out" -e all || { echo "ERROR: UEFIExtract failed on $dump" >&2; exit 1; }
  echo "    Firmware volumes unpacked. Map the DXE drivers to QcomPkg/Drivers/*"
  echo "    with the Mu-Silicium import scripts, then rerun with --dxe-dir DIR."
done

# -------------------------------------------------------------------- FDT ----
FDT_CANDIDATE=""
if [ -n "$FDT" ]; then
  FDT_CANDIDATE="$FDT"
elif [ -n "$VENDOR_BOOT" ]; then
  echo "==> Unpacking DTB from stock vendor_boot: $VENDOR_BOOT"
  FDT_CANDIDATE="$INPUTS/uefi-inputs/oneplus-iceland-16gb.dtb"
  python3 - "$VENDOR_BOOT" "$FDT_CANDIDATE" "$WS_ROOT/scripts/checks/check-uefi-text.py" <<'PY'
import struct, subprocess, sys, tempfile
from pathlib import Path
data = Path(sys.argv[1]).read_bytes()
out_path = Path(sys.argv[2])
checker = sys.argv[3]
if data[:8] != b'VNDRBOOT':
    raise SystemExit('ERROR: not a vendor_boot image (VNDRBOOT magic missing)')
version, page = struct.unpack_from('<2I', data, 8)
if version != 4 or page != 4096:
    raise SystemExit(f'ERROR: vendor_boot v{version} page {page}; expected v4 / 4096 (OPD2513)')
ramdisk_size = struct.unpack_from('<I', data, 24)[0]
dtb_size = struct.unpack_from('<I', data, 2100)[0]
align = lambda v: -(-v // page) * page
start = align(page + ramdisk_size)
segment = data[start:start + dtb_size]
if not segment:
    raise SystemExit(f'ERROR: vendor_boot DTB segment empty at offset {start:#x}')

# Stock OPD2513 vendor_boot concatenates several FDTs (base + board/overlay).
# Split them on the FDT magic and each blob's big-endian totalsize.
MAGIC = b'\xd0\x0d\xfe\xed'
blobs = []
pos = 0
while pos < len(segment):
    at = segment.find(MAGIC, pos)
    if at < 0 or at + 8 > len(segment):
        break
    total = struct.unpack_from('>I', segment, at + 4)[0]
    if total < 40 or at + total > len(segment):
        pos = at + 4
        continue
    blobs.append((at, segment[at:at + total]))
    pos = at + total
if not blobs:
    raise SystemExit(f'ERROR: no valid FDT found in vendor_boot DTB segment at {start:#x} ({dtb_size} bytes)')
print(f'  found {len(blobs)} concatenated FDT(s) in {dtb_size} bytes @ {start:#x}')

chosen = None
with tempfile.TemporaryDirectory() as td:
    for i, (at, blob) in enumerate(blobs):
        candidate = Path(td) / f'candidate-{i}.dtb'
        candidate.write_bytes(blob)
        r = subprocess.run([sys.executable, checker, '--dtb', str(candidate)],
                           capture_output=True, text=True)
        if r.returncode == 0:
            chosen = blob
            print(f'  selected FDT #{i} @ +{at:#x} ({len(blob)} bytes): passes 16GB layout check')
            break
        detail = (r.stdout + r.stderr).strip().splitlines()
        print(f'  FDT #{i} @ +{at:#x} ({len(blob)} bytes) rejected: '
              f'{detail[-1] if detail else "no detail"}')
if chosen is None:
    # No blob passed the hard 16GB gate; keep the preferred candidate for the
    # final hard validation below (iceland board FDT, else the largest DRAM/FDT).
    iceland = [blob for _, blob in blobs if b'iceland' in blob]
    chosen = iceland[0] if iceland else max((blob for _, blob in blobs), key=len)
    print('  [WARN] no FDT passed the 16GB check; selecting best candidate for final validation')
out_path.write_bytes(chosen)
PY
elif [ "$USE_ADB" = 1 ]; then
  echo "==> adb: pulling live FDT (/sys/firmware/fdt, requires root)"
  "${ADB[@]}" root >/dev/null 2>&1 || true
  sleep 2
  "${ADB[@]}" wait-for-device
  FDT_CANDIDATE="$INPUTS/uefi-inputs/oneplus-iceland-16gb.dtb"
  "${ADB[@]}" pull /sys/firmware/fdt "$FDT_CANDIDATE"
fi

if [ -n "$FDT_CANDIDATE" ]; then
  echo "==> Validating 16GB memory layout of the extracted FDT"
  python3 "$WS_ROOT/scripts/checks/check-uefi-text.py" --dtb "$FDT_CANDIDATE"
  if [ -f "$FDTBLOB" ] && ! cmp -s "$FDT_CANDIDATE" "$FDTBLOB"; then
    cp "$FDTBLOB" "$INPUTS/uefi-inputs/oneplus-iceland.dtb.previous"
    echo "    Previous FdtBlob backed up to inputs/uefi-inputs/oneplus-iceland.dtb.previous"
  fi
  if ! [ "$FDT_CANDIDATE" -ef "$FDTBLOB" ]; then
    cp "$FDT_CANDIDATE" "$FDTBLOB"
  fi
  if ! [ "$FDT_CANDIDATE" -ef "$INPUTS/uefi-inputs/oneplus-iceland-16gb.dtb" ]; then
    cp "$FDT_CANDIDATE" "$INPUTS/uefi-inputs/oneplus-iceland-16gb.dtb"
  fi
  echo "==> Installed 16GB FDT: $FDTBLOB"
  # Point the local build config at the installed FdtBlob (machine-local file).
  python3 - "$LOCAL_TOML" <<'PY'
import sys
from pathlib import Path
p = Path(sys.argv[1])
text = p.read_text() if p.is_file() else '[build]\n'
line = 'dtb = "../uefi-iceland/Platforms/OnePlus/icelandPkg/FdtBlob/oneplus-iceland.dtb"'
if 'dtb =' in text:
    import re
    text = re.sub(r'^\s*dtb\s*=.*$', line, text, count=1, flags=re.M)
else:
    text = text.replace('[build]\n', '[build]\n' + line + '\n', 1)
p.write_text(text)
print(f'==> unixnu.local.toml [build] dtb -> {line}')
PY
fi

# ------------------------------------------------- live firmware over adb ----
if [ "$USE_ADB" = 1 ] && [ "$SKIP_FW" = 0 ]; then
  echo "==> adb: pulling Adreno 840 + NT36536 + Iris VPU 4.0 firmware into inputs/"
  "${ADB[@]}" root >/dev/null 2>&1 || true
  sleep 2
  "${ADB[@]}" wait-for-device
  mkdir -p "$INPUTS/gpu-fw" "$INPUTS/touch-fw" "$INPUTS/video-fw"
  for f in gen80200_gmu.bin gen80200_sqe.fw gen80200_aqe.fw gen80200_zap.mbn; do
    "${ADB[@]}" pull "/vendor/firmware/$f" "$INPUTS/gpu-fw/$f" || echo "  [WARN] pull $f failed"
  done
  for path in /odm/firmware/tp/25926/FW_NT36536_HUAXING.img /vendor/firmware/FW_NT36536_HUAXING.img; do
    if "${ADB[@]}" shell "[ -f $path ]" >/dev/null 2>&1; then
      "${ADB[@]}" pull "$path" "$INPUTS/touch-fw/FW_NT36536_HUAXING.img" && break
    fi
  done
  if "${ADB[@]}" shell "[ -f /vendor/firmware/vpu40_2v.mbn ]" >/dev/null 2>&1; then
    "${ADB[@]}" pull /vendor/firmware/vpu40_2v.mbn "$INPUTS/video-fw/vpu40_2v.mbn"
  else
    echo "  [WARN] pull vpu40_2v.mbn failed: copy /vendor/firmware/vpu40_2v.mbn to inputs/video-fw/"
  fi
fi

# ------------------------------------------------------------- finalize ------
echo "==> Re-asserting M1 UEFI fixes (16GB DXE_Heap, BOM, assert-no-halt wiring)"
"$WS_ROOT/scripts/apply-m1-fixes.sh"

echo ""
echo "==> Remaining input status:"
"$WS_ROOT/scripts/check-inputs.sh" || true
echo ""
echo "Next: ./scripts/build-full.sh   (see docs/phase-m1-gate2-runbook.md before fastboot boot)"
