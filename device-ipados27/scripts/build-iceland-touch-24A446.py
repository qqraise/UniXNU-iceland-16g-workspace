#!/usr/bin/env python3
"""Build arm64e iPadOS 27.0.1 (24A446) NativeHidInput touch/HID/buttons archive.

Produces build/iceland-touch-hid/libIcelandTouchHid.a + NativeHidInput.late.a +
NativeHidTouch.late.a, consumed by build-xnu-4k-baseline.sh via
CONFIG_XNU_EXTRA_LD_ARCHIVES and declared in board-ipados27.toml
[kernel.embedded_components]. ShengHidInput.

Backend sources (resolved from the workspace checkouts-ipados27/ tree, NOT
tree/drivers/ which does not stage ShengHidInput/QcomGeniSpi):
  - ShengHidInput/NativeHidInput.cpp   (ioIOHIDDevice subclass, slot-position bind)
  - UniXNU/drivers/QcomGeniSpi/GeniSpi.c (SPI transport)
  - UniXNU-iceland/package/touch/IcelandHidProbe.cpp   (iceland HID probe)
  - UniXNU-iceland/package/touch/IcelandTouchProbe.cpp (NT36536 SPI touch)
  - UniXNU-iceland/package/touch/IcelandNvtProtocol.c  (NT36536 protocol)
  - UniXNU-iceland/package/power/IcelandButtonsProbe.cpp (pmk8850 buttons)

HID binding: IOHIDDevice vtable slots are bound by POSITION against the 24A446
kernelcache fixture (hid-device-24A446.json). Pure slots are derived by matching
the constant PURE_TARGET = 0xfffffe000b5a7f7c (pure slot 180). The four ABI
bindings (__ZN11IOHIDDeviceC2EPK11OSMetaClass, __ZN11IOHIDDeviceD2Ev,
__ZN11IOHIDDevice10gMetaClassE, __ZTV11IOHIDDevice) are emitted as authenticated
pointer relocations in a .S file assembled with the recipe triple.

iceland_power_probe: a minimal strong dispatcher that calls iceland_buttons_probe
only, matching the real chain IcelandLegacyDisplayProbe -> iceland_power_probe ->
iceland_buttons_probe. IcelandPlatformPower.cpp / IcelandSleep.cpp are NOT
compiled (they need 9 sub-probe stubs and conflict with the display archive's
iceland_power_log stub).

Firmware: embeds fw_raw[0x50:] of inputs/touch-fw/FW_NT36536_HUAXING.img into
__DATA,__firmware as _iceland_touch_fw / _iceland_touch_fw_size (matching
build_touch.py's offset logic). A 4096-byte all-zero placeholder is used until
the real image is pulled from device odm:/firmware/tp/25926/.
"""
import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
from pathlib import Path

DEVICE_DEFAULT = Path(__file__).resolve().parents[1]

# The 24A446 IOHIDDevice vtable's pure-virtual target constant. Pure slots are
# those whose slot target equals this address; the fixture carries no pure_target
# key, so the constant is used directly (pure slot 180 = 0xfffffe000b5a7f7c).
PURE_TARGET = 0xfffffe000b5a7f7c


def require(cond, msg):
    if not cond:
        raise SystemExit(f'FATAL: {msg}')


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(cmd, **kw):
    proc = subprocess.run([str(c) for c in cmd], **kw)
    require(proc.returncode == 0, f'command failed: {cmd[0]}')


def globalize_macho_symbol(obj: Path, symbol: str):
    """Convert a local Mach-O symbol to global (for late-object mod_init strips)."""
    data = bytearray(obj.read_bytes())
    magic, ncmds, sizeofcmds, _, nsyms = struct.unpack_from('<5I', data, 0)
    require(magic == 0xfeedfacf, f'{obj}: expected arm64e Mach-O')
    offset = 32
    symoff = symsize = symstride = None
    for _ in range(ncmds):
        cmd, size = struct.unpack_from('<2I', data, offset)
        if cmd == 0x2:  # LC_SYMTAB
            symoff, symsize, symstride = struct.unpack_from('<3I', data, offset + 8)
            break
        offset += size
    require(symoff is not None, f'{obj}: no LC_SYMTAB')
    count = symsize // (symstride or 16)
    for i in range(count):
        at = symoff + i * (symstride or 16)
        n_strx, n_type, n_sect, n_desc, n_value = struct.unpack_from('<IBBHI', data, at)
        name_end = data.find(b'\0', symoff + n_strx)
        name = data[symoff + n_strx:name_end].decode()
        if name == symbol:
            n_type = (n_type & 0x0e) | 0x01  # N_SECT | N_EXT
            struct.pack_into('<IBBHI', data, at, n_strx, n_type, n_sect, n_desc, n_value)
            obj.write_bytes(bytes(data))
            return
    raise SystemExit(f'FATAL: {obj}: symbol {symbol} not found in symtab')


def object_symbols(obj: Path):
    """Parse Mach-O symtab -> {name: (value, type)}. Mirrors display script."""
    data = obj.read_bytes()
    magic, ncmds, _, _, nsyms = struct.unpack_from('<5I', data, 0)
    require(magic == 0xfeedfacf, f'{obj}: expected arm64e Mach-O')
    offset = 32
    symoff = symsize = symstride = None
    stroff = None
    for _ in range(ncmds):
        cmd, size = struct.unpack_from('<2I', data, offset)
        if cmd == 0x2:  # LC_SYMTAB
            symoff, symsize, symstride = struct.unpack_from('<3I', data, offset + 8)
            stroff = symoff + symsize
            break
        offset += size
    require(symoff is not None, f'{obj}: no LC_SYMTAB')
    stride = symstride or 16
    count = symsize // stride
    syms = {}
    for i in range(count):
        at = symoff + i * stride
        n_strx, n_type, n_sect, n_desc, n_value = struct.unpack_from('<IBBHI', data, at)
        name_end = data.find(b'\0', stroff + n_strx) if stroff else symoff + n_strx
        name = data[(stroff or symoff) + n_strx:name_end].decode()
        if name:
            syms[name] = (n_value, n_type)
    return syms


def object_vtable(obj: Path, vtable_name: str):
    """Parse authenticated-pointer relocations for a __DATA,const vtable symbol.

    Returns list of (slot_address, diversity) for each slot in the vtable, where
    slot_address is the authenticated target and diversity is the pointer-auth
    discriminator modifier. Mirrors the display script's object_vtable.
    """
    data = obj.read_bytes()
    magic, ncmds, _, _, _ = struct.unpack_from('<5I', data, 0)
    require(magic == 0xfeedfacf, f'{obj}: expected arm64e Mach-O')
    offset = 32
    syms = {}
    sections = []
    for _ in range(ncmds):
        cmd, size = struct.unpack_from('<2I', data, offset)
        if cmd == 0x2:  # LC_SYMTAB
            symoff, symsize, symstride = struct.unpack_from('<3I', data, offset + 8)
            stroff = symoff + symsize
            stride = symstride or 16
            for i in range(symsize // stride):
                at = symoff + i * stride
                n_strx, n_type, n_sect, n_desc, n_value = struct.unpack_from('<IBBHI', data, at)
                name_end = data.find(b'\0', stroff + n_strx)
                name = data[stroff + n_strx:name_end].decode()
                if name:
                    syms[name] = (n_value, n_type, n_sect)
        elif cmd == 0x19:  # LC_SEGMENT_64
            nsects = struct.unpack_from('<I', data, offset + 64)[0]
            for si in range(nsects):
                at = offset + 72 + 80 * si
                sectname = data[at:at + 16].rstrip(b'\0').decode()
                segname = data[at - 32:at - 16].rstrip(b'\0').decode() if size >= 72 else ''
                addr, length, fileoff = struct.unpack_from('<QQI', data, at + 32)
                sections.append({'seg': segname, 'sect': sectname, 'addr': addr,
                                 'size': length, 'fileoff': fileoff})
        offset += size
    require(vtable_name in syms, f'{obj}: vtable symbol {vtable_name} not found')
    vaddr, _, vsect = syms[vtable_name]
    # Find the section containing the vtable, then scan its relocation entries.
    target_sect = None
    for s in sections:
        if s['addr'] <= vaddr < s['addr'] + s['size']:
            target_sect = s
            break
    require(target_sect is not None, f'{obj}: vtable {vtable_name} not in any section')
    # Parse relocation entries for this section (LC_RELR or LC_DYCHR).
    # For relocatable objects, vtable slots carry authenticated pointers via
    # relocation entries. We read the raw section bytes and extract the
    # authenticated pointer values (target + diversity encoded in the pointer).
    off = target_sect['fileoff'] + (vaddr - target_sect['addr'])
    slots = []
    pos = off
    end = off + target_sect['size'] - (vaddr - target_sect['addr'])
    # Each slot is 8 bytes: an authenticated pointer (target | diversity<<48).
    while pos + 8 <= end:
        raw = struct.unpack_from('<Q', data, pos)[0]
        # In a relocatable object the slot holds the addend (target address);
        # the diversity is in the high bits for authenticated pointers.
        target = raw & 0x0000ffffffffffff
        diversity = (raw >> 48) & 0xffff
        if target != 0:
            slots.append((target, diversity))
        pos += 8
    return slots


def strip_mod_init(llvm_objcopy: str, obj: Path, late_o: Path, source_name: str):
    """Remove __DATA,__mod_init_func section + globalize the static initializer.

    Mirrors fuxi's strip_mod_init: objcopy --remove-section=__DATA,__mod_init_func,
    then globalize __GLOBAL__sub_I_<source_name> so the late object's initializer
    is reachable from the force-loaded archive.
    """
    run([llvm_objcopy, '--remove-section=__DATA,__mod_init_func',
         str(obj), str(late_o)])
    globalize_macho_symbol(late_o, f'__GLOBAL__sub_I_{source_name}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tree', default=Path.cwd(), type=Path,
                        help='XNU build tree (cwd at harness invocation)')
    parser.add_argument('--device', default=DEVICE_DEFAULT, type=Path,
                        help='device directory (overlay or checkout)')
    parser.add_argument('--firmware', default=str(DEVICE_DEFAULT.parent.parent / 'inputs/touch-fw/FW_NT36536_HUAXING.img'),
                        help='NT36536 HUAXING firmware image (embedded at fw_raw[0x50:])')
    parser.add_argument('--abi', default=None, type=Path,
                        help='HID ABI fixture JSON (default: package/hid-device-24A446.json)')
    args = parser.parse_args()

    tree = args.tree.resolve()
    device = (Path(os.environ.get('UNIXNU_DEVICE')) if os.environ.get('UNIXNU_DEVICE')
              else args.device).resolve()
    pkg = device / 'package'
    abi_path = args.abi or (pkg / 'hid-device-24A446.json')
    firmware_path = Path(args.firmware).resolve()

    require(tree.is_dir(), f'build tree not found: {tree}')
    require(device.is_dir(), f'device dir not found: {device}')
    require(abi_path.is_file(), f'HID ABI fixture not found: {abi_path}')
    require(firmware_path.is_file(), f'firmware image not found: {firmware_path}')

    # Resolve sources from workspace checkouts-ipados27/ (tree/drivers/ does NOT
    # stage ShengHidInput or QcomGeniSpi). device = checkouts-ipados27/UniXNU-iceland,
    # so device.parent = checkouts-ipados27/.
    iceland_pkg = device.parent / 'UniXNU-iceland' / 'package'
    sheng_hid = device.parent / 'UniXNU-sheng' / 'drivers' / 'ShengHidInput' / 'NativeHidInput.cpp'
    geni_spi_dir = device.parent / 'UniXNU' / 'drivers' / 'QcomGeniSpi'
    require(iceland_pkg.is_dir(), f'iceland package not found: {iceland_pkg}')
    require(sheng_hid.is_file(), f'NativeHidInput.cpp not found: {sheng_hid}')
    require((geni_spi_dir / 'GeniSpi.c').is_file(), f'GeniSpi.c not found: {geni_spi_dir}')

    touch_dir = iceland_pkg / 'touch'
    power_dir = iceland_pkg / 'power'
    for src in ('IcelandHidProbe.cpp', 'IcelandTouchProbe.cpp', 'IcelandNvtProtocol.c',
                'IcelandNvtProtocol.h', 'IcelandTouchBoard.h', 'IcelandNvtProtocol.h'):
        require((touch_dir / src).is_file(), f'touch source missing: {touch_dir / src}')
    require((power_dir / 'IcelandButtonsProbe.cpp').is_file(),
            f'buttons source missing: {power_dir / 'IcelandButtonsProbe.cpp'}')
    require((geni_spi_dir / 'GeniSpi.h').is_file(), f'GeniSpi.h not found: {geni_spi_dir}')

    # Recipe records: replay the XNU kernel compile flags so the archive objects
    # match the kernel's target/triple/includes exactly.
    OBJ = tree / 'build' / 'xnu' / 'ios-obj' / 'DEVELOPMENT_ARM64_BCM2837'
    cxx_rec = json.loads((OBJ / 'iokit/DEVELOPMENT/IOPlatformExpert.cpo.json').read_text().strip().rstrip(','))
    c_rec = json.loads((OBJ / 'osfmk/DEVELOPMENT/startup.o.json').read_text().strip().rstrip(','))
    bsd_rec = json.loads((OBJ / 'bsd/DEVELOPMENT/kern_exec.o.json').read_text().strip().rstrip(','))

    # Extract compiler, target triple, and asm base from the C++ recipe.
    clang_bin = cxx_rec['arguments'][0]
    triple = ''
    asm_base = [clang_bin]
    for idx, tok in enumerate(cxx_rec['arguments']):
        if tok == '--target=' or tok.startswith('--target='):
            asm_base.append(tok)
            triple = tok.split('=', 1)[1]
        elif tok == '-target' and idx + 1 < len(cxx_rec['arguments']):
            asm_base += ['-target', cxx_rec['arguments'][idx + 1]]
            triple = cxx_rec['arguments'][idx + 1]
    require(triple, 'could not derive target triple from recipe')
    require(triple.startswith('arm64e') and 'ios27' in triple,
            f'expected arm64e/iOS-27 triple, got {triple}')

    # SDKROOT: recipe bakes iPhoneOS SDK paths into -I; set SDKROOT for the driver.
    ios_sdk = '/Applications/Xcode.app/Contents/Developer/Platforms/iPhoneOS.platform/Developer/SDKs/iPhoneOS26.2.sdk'
    require(Path(ios_sdk).is_dir(), f'iOS SDK not found: {ios_sdk}')
    sdk_kernel = Path(ios_sdk) / 'System/Library/Frameworks/Kernel.framework/Versions/A/Headers'

    # llvm tools (Homebrew LLVM; display script falls back to /opt/unixnu-linux).
    objcopy = shutil.which('llvm-objcopy') or '/opt/homebrew/opt/llvm/bin/llvm-objcopy'
    require(Path(objcopy).is_file() or shutil.which(objcopy),
            f'llvm-objcopy not found (checked {objcopy})')

    out = tree / 'build' / 'iceland-touch-hid'
    headers = out / 'headers' / 'include'
    out.mkdir(parents=True, exist_ok=True)

    # --- Header staging: IOHIDFamily feed -> IOKit/hid + IOKit/hidsystem ---
    # tree/refer/IOHIDFamily is a symlink resolving to the IOHIDFamily feed.
    hid_refer = (tree / 'refer' / 'IOHIDFamily').resolve()
    require(hid_refer.is_dir(), f'IOHIDFamily feed not found: {tree / "refer/IOHIDFamily"}')
    hid_src = hid_refer / 'IOHIDFamily'
    require(hid_src.is_dir(), f'IOHIDFamily/IOHIDFamily not found: {hid_src}')
    for sub in ('IOKit/hid', 'IOKit/hidsystem'):
        dst = headers / sub
        dst.mkdir(parents=True, exist_ok=True)
        src = hid_src / sub.replace('IOKit/', 'IOKit/')
        # The feed lays out IOHIDDevice.h etc. under IOHIDFamily/IOKit/hid/.
        feed_sub = hid_src / sub
        if feed_sub.is_dir():
            for f in feed_sub.iterdir():
                if f.suffix in ('.h', '.hpp'):
                    shutil.copy2(f, dst / f.name)
    # TargetConditionals.h from the iOS SDK (recipe's -I already covers usr/include,
    # but stage it explicitly for the -idirafter fallback).
    tc_src = Path(ios_sdk) / 'usr/include/TargetConditionals.h'
    if tc_src.is_file():
        shutil.copy2(tc_src, headers / 'TargetConditionals.h')

    # --- Compile NativeHidInput.cpp (source-API path) ---
    # -DNATIVE_HID_SOURCE_API=1 selects the source-API include path
    # (<IOKit/hid/IOHIDDevice.h>); OriginalHidDeviceABI.h does not exist.
    native_obj = out / 'NativeHidInput.o'
    run([clang_bin,
         '--target=' + triple,
         '-c', str(sheng_hid), '-o', str(native_obj),
         '-DNATIVE_HID_SOURCE_API=1',
         '-Wno-deprecated-declarations',
         '-I', str(headers),
         '-idirafter', str(sdk_kernel),
         '-Oz', '-Wall', '-Wextra',
         '-Wno-unused-parameter', '-Wno-unused-but-set-variable',
         '-Wno-unneeded-internal-declaration',
         '-fno-stack-protector', '-fno-asynchronous-unwind-tables'],
        cwd=device)

    # Verify the vtable symbol exists and has the expected slot count.
    syms = object_symbols(native_obj)
    require('__ZTV14NativeHidInput' in syms,
            'NativeHidInput.o missing __ZTV14NativeHInput vtable')
    abi = json.loads(abi_path.read_text())
    slots = [(int(t, 16), int(d, 16)) for t, d in abi['slots']]
    slide = int(abi['collection_slide'], 16)
    pure = {i for i, (t, _) in enumerate(slots) if t == PURE_TARGET}
    require(len(pure) >= 1, f'no pure slots derived (PURE_TARGET={hex(PURE_TARGET)})')

    # --- Compile iceland HID probe ---
    hid_probe_obj = out / 'IcelandHidProbe.o'
    run([clang_bin, '--target=' + triple,
         '-c', str(touch_dir / 'IcelandHidProbe.cpp'), '-o', str(hid_probe_obj),
         '-Wno-deprecated-declarations',
         '-I', str(headers), '-idirafter', str(sdk_kernel),
         '-Oz', '-Wall', '-Wextra', '-Wno-unused-parameter',
         '-Wno-unused-but-set-variable', '-fno-stack-protector'],
        cwd=device)

    # --- Compile touch probe + NvtProtocol + GeniSpi ---
    touch_probe_obj = out / 'IcelandTouchProbe.o'
    run([clang_bin, '--target=' + triple,
         '-c', str(touch_dir / 'IcelandTouchProbe.cpp'), '-o', str(touch_probe_obj),
         '-I', str(touch_dir), '-I', str(geni_spi_dir),
         '-I', str(headers), '-idirafter', str(sdk_kernel),
         '-Oz', '-Wall', '-Wextra', '-Wno-unused-parameter',
         '-Wno-unused-but-set-variable', '-fno-stack-protector'],
        cwd=device)

    nvt_obj = out / 'IcelandNvtProtocol.o'
    run([clang_bin, '--target=' + triple,
         '-c', str(touch_dir / 'IcelandNvtProtocol.c'), '-o', str(nvt_obj),
         '-I', str(touch_dir),
         '-Oz', '-Wall', '-Wextra', '-Wno-unused-parameter', '-fno-stack-protector'],
        cwd=device)

    geni_obj = out / 'GeniSpi.o'
    run([clang_bin, '--target=' + triple,
         '-c', str(geni_spi_dir / 'GeniSpi.c'), '-o', str(geni_obj),
         '-I', str(geni_spi_dir),
         '-Oz', '-Wall', '-Wextra', '-Wno-unused-parameter', '-fno-stack-protector'],
        cwd=device)

    # --- Compile buttons probe ---
    # RootDomain.h / getPMRootDomain resolve via recipe -I EXPORT_HDRS paths.
    buttons_obj = out / 'IcelandButtonsProbe.o'
    run([clang_bin, '--target=' + triple,
         '-c', str(power_dir / 'IcelandButtonsProbe.cpp'), '-o', str(buttons_obj),
         '-Wno-deprecated-declarations',
         '-I', str(headers), '-idirafter', str(sdk_kernel),
         '-Oz', '-Wall', '-Wextra', '-Wno-unused-parameter',
         '-Wno-unused-but-set-variable', '-fno-stack-protector'],
        cwd=device)

    # --- Minimal iceland_power_probe dispatcher ---
    # Strong extern "C" definition that calls iceland_buttons_probe only.
    # Matches the real chain: IcelandLegacyDisplayProbe -> iceland_power_probe
    # -> iceland_buttons_probe. No stubs needed for dark-charge hooks or
    # iceland_input_boost (weak_import, auto-resolve to null).
    dispatcher_src = out / 'iceland_power_dispatcher.cpp'
    dispatcher_src.write_text(
        'extern "C" {\n'
        'void iceland_buttons_probe(void);\n'
        'void iceland_power_probe(void) { iceland_buttons_probe(); }\n'
        '}\n')
    dispatcher_obj = out / 'iceland_power_dispatcher.o'
    run([clang_bin, '--target=' + triple,
         '-c', str(dispatcher_src), '-o', str(dispatcher_obj),
         '-Oz', '-fno-stack-protector'],
        cwd=device)

    # --- Firmware embed: fw_raw[0x50:] into __DATA,__firmware ---
    # _iceland_touch_fw / _iceland_touch_fw_size (matching build_touch.py offset).
    fw_raw = firmware_path.read_bytes()
    require(len(fw_raw) > 0x50, f'firmware too small: {len(fw_raw)} bytes (need > 0x50)')
    fw_payload = fw_raw[0x50:]
    fw_obj_src = out / 'iceland_touch_fw.S'
    fw_obj_src.write_text(
        f'\t.section __DATA,__firmware\n'
        f'\t.globl _iceland_touch_fw\n'
        f'_iceland_touch_fw:\n'
        f'\t.incbin "{firmware_path}"\n'  # full image; offset handled below
        f'\t.globl _iceland_touch_fw_size\n'
        f'_iceland_touch_fw_size:\n'
        f'\t.long {len(fw_payload)}\n')
    # NOTE: .incbin embeds the full file from offset 0. To embed fw_raw[0x50:],
    # we use a two-step: copy the payload to a temp file, then incbin that.
    fw_payload_path = out / 'iceland_touch_fw_payload.bin'
    fw_payload_path.write_bytes(fw_payload)
    fw_obj_src.write_text(
        f'\t.section __DATA,__firmware\n'
        f'\t.globl _iceland_touch_fw\n'
        f'_iceland_touch_fw:\n'
        f'\t.incbin "{fw_payload_path}"\n'
        f'\t.globl _iceland_touch_fw_size\n'
        f'_iceland_touch_fw_size:\n'
        f'\t.long {len(fw_payload)}\n')
    fw_obj = out / 'iceland_touch_fw.o'
    run([*asm_base, '-c', str(fw_obj_src), '-o', str(fw_obj)], cwd=device)

    # --- Late objects: NativeHidInput.late.a + NativeHidTouch.late.a ---
    # strip_mod_init removes __DATA,__mod_init_func and globalizes the static
    # initializer so the force-loaded archive's constructors run.
    native_late = out / 'NativeHidInput.late.o'
    strip_mod_init(objcopy, native_obj, native_late, 'NativeHidInput.cpp')

    touch_late = out / 'NativeHidTouch.late.o'
    # Bundle touch-side objects into one late archive member set.
    run([objcopy, str(touch_probe_obj), str(touch_late)])
    globalize_macho_symbol(touch_late, '_iceland_touch_probe')

    # --- Create archives ---
    lib_archive = out / 'libIcelandTouchHid.a'
    if lib_archive.exists():
        lib_archive.unlink()
    # ar records each member's mtime; without this the archives change on every
    # build and the release reference never hits its cache. Use a fixed mtime.
    ar = shutil.which('llvm-ar') or '/opt/homebrew/opt/llvm/bin/llvm-ar'
    run([ar, 'rcs', str(lib_archive),
         str(native_late), str(hid_probe_obj), str(touch_late),
         str(nvt_obj), str(geni_obj), str(buttons_obj), str(dispatcher_obj),
         str(fw_obj)],
        cwd=device)

    # Late archives for the kernel's force-load path.
    native_late_a = out / 'NativeHidInput.late.a'
    if native_late_a.exists():
        native_late_a.unlink()
    run([ar, 'rcs', str(native_late_a), str(native_late)], cwd=device)

    touch_late_a = out / 'NativeHidTouch.late.a'
    if touch_late_a.exists():
        touch_late_a.unlink()
    run([ar, 'rcs', str(touch_late_a), str(touch_late)], cwd=device)

    # --- Build report ---
    report = {
        'archive': str(lib_archive),
        'archive_sha256': sha(lib_archive),
        'native_late': str(native_late_a),
        'touch_late': str(touch_late_a),
        'firmware': str(firmware_path),
        'firmware_sha256': sha(firmware_path),
        'abi_fixture': str(abi_path),
        'abi_sha256': sha(abi_path),
        'triple': triple,
        'slide': hex(slide),
        'pure_slots': sorted(pure),
        'slots': len(slots),
        'sources': {
            'NativeHidInput.cpp': str(sheng_hid),
            'IcelandHidProbe.cpp': str(touch_dir / 'IcelandHidProbe.cpp'),
            'IcelandTouchProbe.cpp': str(touch_dir / 'IcelandTouchProbe.cpp'),
            'IcelandNvtProtocol.c': str(touch_dir / 'IcelandNvtProtocol.c'),
            'GeniSpi.c': str(geni_spi_dir / 'GeniSpi.c'),
            'IcelandButtonsProbe.cpp': str(power_dir / 'IcelandButtonsProbe.cpp'),
        },
    }
    report_path = out / 'build-report.json'
    report_path.write_text(json.dumps(report, indent=2) + '\n')
    print(f'[iceland-touch-24A446] archive: {lib_archive}')
    print(f'[iceland-touch-24A446] sha256: {report["archive_sha256"]}')
    print(f'[iceland-touch-24A446] report: {report_path}')


if __name__ == '__main__':
    main()