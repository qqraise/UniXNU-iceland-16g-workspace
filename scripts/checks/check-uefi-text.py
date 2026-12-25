#!/usr/bin/env python3
"""Phase M1 static UEFI text / memory-layout gates (plan_macos.md 优化 2 / 优化 6).

Checks, in order:
  1. UTF-8 BOM in icelandPkg / KaanapaliPkg text sources (BaseTools parses the
     first [Defines] token with the BOM glued on and dies with KeyError:
     'BASE_NAME'). Default: strip in place; --check-only: fail instead.
  2. MemoryMapLib.c DXE_Heap is the 16GB OPD2513 baseline (0xB00F0000,
     0x131A0000) and overlaps no other descriptor (DBI_Dump / FD_Reserved /
     UEFI_FD_Reserved in particular).
  3. board.toml wires Resources/Patches/iceland-assert-no-halt.patch into
     [firmware] patches and declares the bootimg v4 embedded-UNXNFAT1 transport.
  4. The bootimg device tree (--dtb, unixnu.local.toml [build] dtb, or board
     [bootimg] dtb) exists, is a valid DTB and describes 16GB of DRAM (the high
     window must reach 0xBF0600000; a 12GB unit's FDT cannot). Missing DTB is a
     warning unless --require-dtb is given.

--dtb FILE validates one explicit DTB and skips the other checks (used by
check-inputs.sh for the FdtBlob).
"""
import argparse
import re
import struct
import subprocess
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    sys.exit('check-uefi-text: Python >= 3.11 required (tomllib); run with /opt/homebrew/bin/python3')

WS_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(WS_ROOT / 'scripts/checks'))
from tracks import track_preset  # noqa: E402

_PRESET = track_preset('macos')
UEFI = _PRESET['uefi']
ICELAND = _PRESET['device']
UNIXNU = _PRESET['unixnu']
OUT = _PRESET['out']
MEMMAP = UEFI / 'Platforms/OnePlus/icelandPkg/Library/MemoryMapLib/MemoryMapLib.c'
ASSERT_PATCH = 'Resources/Patches/iceland-assert-no-halt.patch'
TEXT_SUFFIXES = {'.dsc', '.fdf', '.dec', '.inf', '.inc', '.c', '.h', '.py', '.txt', '.S', '.toml'}
BOM = b'\xef\xbb\xbf'
# iceland.dts: clean 16GB high window 0x886000000..0xBF0600000 (13.50 GiB).
HIGH_WINDOW_END_16GB = 0xBF0600000
DXE_HEAP_16GB = (0xB00F0000, 0x131A0000)

failures = []
warnings = []


def fail(msg):
    failures.append(msg)
    print(f'  [FAIL] {msg}')


def warn(msg):
    warnings.append(msg)
    print(f'  [WARN] {msg}')


def ok(msg):
    print(f'  [OK]   {msg}')


def strip_bom(check_only):
    print('==> 1. icelandPkg / KaanapaliPkg UTF-8 BOM')
    roots = [UEFI / 'Platforms/OnePlus/icelandPkg', UEFI / 'Silicon/Qualcomm/KaanapaliPkg']
    found = 0
    for root in roots:
        if not root.is_dir():
            warn(f'{root} missing')
            continue
        for path in sorted(root.rglob('*')):
            if not path.is_file() or path.suffix not in TEXT_SUFFIXES or 'Build' in path.parts:
                continue
            raw = path.read_bytes()
            if raw.startswith(BOM):
                found += 1
                rel = path.relative_to(UEFI)
                if check_only:
                    fail(f'UTF-8 BOM: {rel}')
                else:
                    path.write_bytes(raw[len(BOM):])
                    ok(f'stripped UTF-8 BOM: {rel}')
    if not found:
        ok('no UTF-8 BOM in platform text sources')


def check_memmap():
    print('==> 2. MemoryMapLib DXE_Heap (16GB OPD2513)')
    if not MEMMAP.is_file():
        fail(f'{MEMMAP} missing; run ./scripts/setup-workspace.sh')
        return
    text = MEMMAP.read_text()
    entries = [(m.group(1), int(m.group(2), 16), int(m.group(3), 16))
               for m in re.finditer(r'\{\s*"(\w+)"\s*,\s*(0x[0-9A-Fa-f]+)\s*,\s*(0x[0-9A-Fa-f]+)\s*,', text)]
    heap = next((e for e in entries if e[0] == 'DXE_Heap'), None)
    if heap is None:
        fail('DXE_Heap descriptor not found in MemoryMapLib.c')
        return
    if (heap[1], heap[2]) != DXE_HEAP_16GB:
        fail(f'DXE_Heap is {heap[1]:#x}/{heap[2]:#x}, expected 16GB baseline '
             f'{DXE_HEAP_16GB[0]:#x}/{DXE_HEAP_16GB[1]:#x}; run scripts/apply-uefi-16gb-memmap.sh')
        return
    ok(f'DXE_Heap 16GB baseline ({heap[1]:#x}, {heap[2]:#x})')
    h_start, h_end = heap[1], heap[1] + heap[2]
    for name, base, size in entries:
        if name == 'DXE_Heap' or size == 0:
            continue
        if base < h_end and h_start < base + size:
            fail(f'DXE_Heap overlaps {name} ({base:#x}..{base + size:#x})')
    if not failures:
        ok('DXE_Heap overlaps no other descriptor (DBI_Dump / FD_Reserved / UEFI_FD_Reserved clear)')


def check_board():
    print('==> 3. board.toml firmware patches + bootimg transport')
    board = tomllib.loads((ICELAND / 'board.toml').read_text())
    patches = board.get('firmware', {}).get('patches', [])
    if ASSERT_PATCH not in patches:
        fail(f'[firmware] patches does not wire {ASSERT_PATCH}; run scripts/apply-m1-fixes.sh')
    elif not (UEFI / ASSERT_PATCH).is_file():
        fail(f'{UEFI / ASSERT_PATCH} missing')
    else:
        ok('iceland-assert-no-halt.patch wired into the firmware step')
    packages = board.get('firmware', {}).get('packages', [])
    if '{uefi}/Binaries/iceland' not in packages:
        fail('[firmware] packages lacks {uefi}/Binaries/iceland (QcomPkg.dsc.inc / Extra.fdf.inc cannot resolve)')
    else:
        ok('Binaries/iceland package path declared')
    image = board.get('bootimg', {}).get('image', {})
    wanted = {'header_version': 4, 'embed_ramdisk_in_kernel': True, 'ramdisk_compression': 'uefi-chunks'}
    for key, value in wanted.items():
        if image.get(key) != value:
            fail(f'[bootimg.image] {key} = {image.get(key)!r}, expected {value!r}; run scripts/apply-m1-fixes.sh')
            return
    ok('bootimg v4 embedded UNXNFAT1 transport declared')
    return board


def dtb_memory_ends(dtb_path):
    """High-DRAM region ends from a compiled DTB (dtc)."""
    dts = subprocess.run(['dtc', '-I', 'dtb', '-O', 'dts', str(dtb_path)],
                         capture_output=True, text=True, check=True).stdout
    ends = []
    total = 0
    for node in re.finditer(r'\bmemory(?:@[0-9a-f]+)?\s*\{(.*?)\}', dts, re.S):
        body = node.group(1)
        if 'device_type = "memory"' not in body:
            continue
        reg = re.search(r'reg = <(.*?)>;', body, re.S)
        if not reg:
            continue
        cells = [int(x, 16) for x in re.findall(r'0x[0-9a-fA-F]+', reg.group(1))]
        for i in range(0, len(cells) - 3, 4):
            base = (cells[i] << 32) | cells[i + 1]
            size = (cells[i + 2] << 32) | cells[i + 3]
            total += size
            if base >= 0x800000000:
                ends.append(base + size)
    return ends, total


def validate_dtb(dtb_path, label, strict=True):
    problem = lambda msg: fail(msg) if strict else warn(msg)
    if not dtb_path.is_file():
        problem(f'{label}: {dtb_path} missing')
        return False
    raw = dtb_path.read_bytes()
    if raw[:4] != b'\xd0\x0d\xfe\xed':
        problem(f'{label}: {dtb_path} is not a compiled DTB (magic {raw[:4]!r})')
        return False
    totalsize = struct.unpack_from('>I', raw, 4)[0]
    if totalsize != len(raw):
        problem(f'{label}: DTB totalsize {totalsize} != file size {len(raw)}')
        return False
    try:
        ends, total = dtb_memory_ends(dtb_path)
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        problem(f'{label}: dtc cannot decompile {dtb_path}: {exc}')
        return False
    if not ends or max(ends) < HIGH_WINDOW_END_16GB:
        problem(f'{label}: high DRAM window ends at {max(ends) if ends else 0:#x}, '
                f'16GB OPD2513 requires >= {HIGH_WINDOW_END_16GB:#x} (12GB FDT rejected)')
        return False
    if total < 13 * 1024**3:
        problem(f'{label}: total DRAM {total / 1024**3:.2f} GiB < 13 GiB (12GB FDT rejected)')
        return False
    ok(f'{label}: 16GB FDT (high window to {max(ends):#x}, {total / 1024**3:.2f} GiB total)')
    return True


def check_bootimg_dtb(board, explicit, require):
    print('==> 4. bootimg device tree (stock 16GB FDT)')
    dtb = None
    if explicit:
        dtb = Path(explicit).expanduser()
    else:
        local = UNIXNU / 'unixnu.local.toml'
        if local.is_file():
            cfg = tomllib.loads(local.read_text()).get('build', {})
            if cfg.get('dtb'):
                dtb = (UNIXNU / cfg['dtb']).resolve()
        if dtb is None and board:
            configured = board.get('bootimg', {}).get('dtb')
            if configured:
                out = OUT
                dtb = (out / 'tree' / configured).resolve()
    if dtb is None:
        msg = ('no bootimg dtb configured; extract the stock 16GB FDT with '
               'scripts/extract-opd2513-uefi-inputs.sh and set unixnu.local.toml [build] dtb')
        fail(msg) if require else warn(msg)
        return
    if not dtb.is_file():
        msg = f'bootimg dtb {dtb} missing; run scripts/extract-opd2513-uefi-inputs.sh'
        fail(msg) if require else warn(msg)
        return
    # Hard fail only with --require-dtb (build-full.sh / CI). The default
    # offline/apply-m1-fixes mode warns so a 12GB FdtBlob does not block staged
    # extraction; check-inputs.sh remains the hard gate.
    validate_dtb(dtb, 'bootimg dtb', strict=require)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--track', choices=('macos', 'ipados'), default='macos',
                        help='build track whose checkouts are checked (default: macos)')
    parser.add_argument('--check-only', action='store_true', help='fail on BOM instead of stripping it')
    parser.add_argument('--require-dtb', action='store_true', help='a missing/invalid bootimg DTB fails the gate')
    parser.add_argument('--dtb', metavar='FILE', help='validate this DTB only (16GB memory check)')
    args = parser.parse_args()

    global UEFI, ICELAND, UNIXNU, OUT, MEMMAP
    preset = track_preset(args.track)
    UEFI, ICELAND, UNIXNU, OUT = (preset['uefi'], preset['device'], preset['unixnu'], preset['out'])
    MEMMAP = UEFI / 'Platforms/OnePlus/icelandPkg/Library/MemoryMapLib/MemoryMapLib.c'

    if args.dtb:
        validate_dtb(Path(args.dtb).expanduser(), 'dtb', strict=True)
    else:
        strip_bom(args.check_only)
        check_memmap()
        board = check_board()
        check_bootimg_dtb(board, args.dtb, args.require_dtb)

    print(f'\ncheck-uefi-text: {len(failures)} failure(s), {len(warnings)} warning(s)')
    sys.exit(1 if failures else 0)


if __name__ == '__main__':
    main()
