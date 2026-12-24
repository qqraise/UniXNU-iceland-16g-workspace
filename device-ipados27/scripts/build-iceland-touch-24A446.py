#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Build build/iceland-touch-hid/libIcelandTouchHid.a for OnePlus Pad 3 Pro (iceland)
on iPadOS 27.0.1 (24A446, arm64e).

Pure-kernel board driver archive combining the iceland touch/HID/buttons stack:
  - ShengHidInput (NativeHidInput): ioIOHIDDevice digitizer subclass, bound by
    vtable SLOT POSITION against the 24A446 kernelcache fixture (hid-device-24A446.json).
  - QcomGeniSpi (GeniSpi.c): GENI SPI transport.
  - iceland package probes: IcelandHidProbe.cpp, IcelandTouchProbe.cpp,
    IcelandNvtProtocol.c (NT36536 HUAXING), IcelandButtonsProbe.cpp (pmk8850).
  - Minimal iceland_power_probe dispatcher (calls iceland_buttons_probe only).
  - NT36536 firmware embedded at fw_raw[0x50:] into __DATA,__firmware.

Wired through board-ipados27.toml [kernel.embedded_components] ShengHidInput and
[kernel] archives; force-loaded via CONFIG_XNU_EXTRA_LD_ARCHIVES.

Invocation (harness): python3 <device>/scripts/build-iceland-touch-24A446.py
with cwd=<tree> and UNIXNU_DEVICE=<device dir>. No extra arguments.

Compile strategy: replay the XNU kernel C++/C recipe records (IOPlatformExpert.cpo.json /
startup.o.json) so objects match the kernel's target/triple/includes exactly, plus staged
public IOHIDFamily headers and PAC-verified HID bindings. Mirrors fuxi's
build-fuxi-touch-hid-27.py (bind_hid_abi_multi, compile_from_record, strip_mod_init).
"""
import hashlib
import json
import os
import shutil
import struct
import subprocess
from pathlib import Path

DEVICE_DEFAULT = Path(__file__).resolve().parents[1]

# The 24A446 IOHIDDevice vtable's pure-virtual target constant. The fixture carries no
# pure_target key, so the constant is used directly (pure slot 180 = 0xfffffe000b5a7f7c).
PURE_TARGET = 0xfffffe000b5a7f7c


def require(cond, msg):
    if not cond:
        raise SystemExit(f'FATAL: {msg}')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(cmd, **kw):
    """Run a command, capturing output; raise with captured output on failure."""
    cmd = [str(c) for c in cmd]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, timeout=1800, **kw)
    require(proc.returncode == 0,
            f'command failed ({proc.returncode}): {cmd[0]}\n{proc.stdout[-8000:]}')
    return proc.stdout


def discriminator(name):
    """clang ptrauth_string_discriminator: SipHash-2-4 with the fixed key, mod 0xffff, +1."""
    mask = (1 << 64) - 1
    rotl = lambda x, b: ((x << b) | (x >> (64 - b))) & mask  # noqa: E731
    key = bytes([0xb5, 0xd4, 0xc9, 0xeb, 0x79, 0x10, 0x4a, 0x79,
                 0x6f, 0xec, 0x8b, 0x1b, 0x42, 0x87, 0x81, 0xd4])
    k0, k1 = struct.unpack('<2Q', key)
    v = [0x736f6d6570736575 ^ k0, 0x646f72616e646f6d ^ k1,
         0x6c7967656e657261 ^ k0, 0x7465646279746573 ^ k1]

    def rounds(n):
        for _ in range(n):
            v[0] = (v[0] + v[1]) & mask; v[1] = rotl(v[1], 13) ^ v[0]; v[0] = rotl(v[0], 32)
            v[2] = (v[2] + v[3]) & mask; v[3] = rotl(v[3], 16) ^ v[2]
            v[0] = (v[0] + v[3]) & mask; v[3] = rotl(v[3], 21) ^ v[0]
            v[2] = (v[2] + v[1]) & mask; v[1] = rotl(v[1], 17) ^ v[2]; v[2] = rotl(v[2], 32)

    data = name.encode()
    full = len(data) & ~7
    for i in range(0, full, 8):
        m = struct.unpack_from('<Q', data, i)[0]
        v[3] ^= m; rounds(2); v[0] ^= m
    b = len(data) << 56 & mask
    for i, c in enumerate(data[full:]):
        b |= c << (8 * i)
    v[3] ^= b; rounds(2); v[0] ^= b; v[2] ^= 0xff; rounds(4)
    return (v[0] ^ v[1] ^ v[2] ^ v[3]) % 0xffff + 1


def macho(data):
    """Load commands, segments and sections of an arm64e relocatable object."""
    magic, cpu, _, _, count = struct.unpack_from('<5I', data)
    require(magic == 0xfeedfacf and cpu == 0x100000c, 'arm64e Mach-O object')
    commands, segments, offset = [], [], 32
    for _ in range(count):
        command, size = struct.unpack_from('<2I', data, offset)
        commands.append((command, offset, size))
        if command == 0x19:  # LC_SEGMENT_64
            nsects = struct.unpack_from('<I', data, offset + 64)[0]
            sections = []
            for i in range(nsects):
                at = offset + 72 + 80 * i
                va, length, fileoff = struct.unpack_from('<QQI', data, at + 32)
                sections.append({'name': data[at:at + 16].rstrip(b'\0').decode(),
                                 'va': va, 'size': length, 'fileoff': fileoff,
                                 'command_offset': at})
            segments.append({'sections': sections})
        offset += size
    return {'commands': commands, 'segments': segments}


def object_symbols(data):
    """[(name, value, type)] from the Mach-O symtab."""
    commands = macho(data)['commands']
    st = next(p for c, p, _ in commands if c == 2)  # LC_SYMTAB
    sy, count, strings, _ = struct.unpack_from('<4I', data, st + 8)
    found = []
    for i in range(count):
        ix, kind, _, _, va = struct.unpack_from('<IBBHQ', data, sy + i * 16)
        found.append((data[strings + ix:data.index(b'\0', strings + ix)].decode(), va, kind))
    return found


def object_vtable(data, found, name, count):
    """[(symbol, signed word)] of the first count entries of vtable name.

    Reads authenticated-pointer RELOCATIONS (not raw section bytes) so the result is
    correct for relocatable .o files. Mirrors fuxi's object_vtable.
    """
    va = next(v for n, v, _ in found if n == name)
    entries = {}
    for segment in macho(data)['segments']:
        for sec in segment['sections']:
            if sec['va'] <= va < sec['va'] + sec['size']:
                ro, rc = struct.unpack_from('<2I', data, sec['command_offset'] + 56)
                for i in range(rc):
                    offset, bits = struct.unpack_from('<2I', data, ro + i * 8)
                    # R_ARM64_AUTH_ABS64-ish: type bits >>25 &3 == 3, >>28 == 11, p-reloc bit >>27.
                    if bits >> 27 & 1 and bits >> 25 & 3 == 3 and bits >> 28 == 11:
                        entries[sec['va'] + offset] = (
                            found[bits & 0xffffff][0],
                            struct.unpack_from('<Q', data, sec['fileoff'] + offset)[0],
                        )
    return [entries.get(va + 16 + i * 8) for i in range(count)]


def compile_from_record(rec, src, dst, tree, ios_sdk, extra=(), is_cpp=True, werror=True):
    """Replay an XNU kernel compile recipe for src -> dst.

    Substitutes the recipe's source/-o, drops dependency-gen and warning flags, then
    appends the board archive warning set. Runs with cwd=rec['directory'] and the
    SDKROOT / CCC_OVERRIDE_OPTIONS environment the kernel build uses.
    """
    cmd, args, i = [], rec['arguments'], 0
    while i < len(args):
        value = args[i]
        if value == rec['file']:
            cmd.append(str(src))
        elif value == '-o':
            cmd += ['-o', str(dst)]
            i += 1
        elif value in ('-MF', '-MT', '-MQ', '-MJ'):
            i += 1
        elif value in ('-MD', '-MMD', '-MP'):
            pass
        elif value == '-Xclang' and i + 1 < len(args) and args[i + 1].startswith('-W'):
            i += 1
        elif not value.startswith('-W'):
            cmd.append(value)
        i += 1
    cmd += ['-Oz', '-Wall', '-Wextra']
    if werror:
        cmd.append('-Werror')
    cmd += ['-Wno-unused-parameter', '-Wno-unnecessary-virtual-specifier']
    if is_cpp:
        cmd += ['-Wno-c99-designator', '-Wno-reorder-init-list',
                '-Wno-deprecated-enum-enum-conversion',
                '-Wno-missing-designated-field-initializers', '-Wno-unused-but-set-global']
    cmd += ['-I', str(Path(tree) / '.cache/xnu-work/osfmk'), *[str(x) for x in extra]]
    env = dict(os.environ)
    env['SDKROOT'] = str(ios_sdk)
    env['CCC_OVERRIDE_OPTIONS'] = '# +-Wno-unknown-warning-option'
    run(cmd, cwd=rec['directory'], env=env)


def strip_mod_init(objcopy, src_obj, dst_obj, stem_file):
    """Remove __DATA,__mod_init_func and globalize the static initializer (single objcopy)."""
    run([objcopy, '--remove-section=__DATA,__mod_init_func',
         f'--globalize-symbol=__GLOBAL__sub_I_{stem_file}', src_obj, dst_obj])


def bind_hid_abi(obj_path, expected_vt, abi, out, triple, ios_sdk,
                 base_token='11IOHIDDevice',
                 data_syms=None, stem_prefix='iceland-hid'):
    """Verify + emit PAC vtable-slot bindings for one IOHIDDevice subclass object.

    Ports fuxi's bind_hid_abi_multi for a single (obj, vtable) pair. Returns
    (bindings, slots, [bindings.o, addresses.o]).
    """
    data_syms = data_syms or {'__ZN11IOHIDDevice10gMetaClassE', '__ZTV11IOHIDDevice'}
    slide = int(abi['collection_slide'], 16)
    slots = [(int(t, 16), int(d, 16)) for t, d in abi['slots']]
    pure = {i for i, (t, _) in enumerate(slots) if t == PURE_TARGET}
    require(pure, f'no pure slots derived (PURE_TARGET={PURE_TARGET:#x})')
    bindings = {n: int(v, 16) + slide for n, v in abi['bindings'].items()}
    by_diversity = {}
    for i, (_, d) in enumerate(slots):
        by_diversity.setdefault(d, []).append(i)

    raw = obj_path.read_bytes()
    found = object_symbols(raw)
    vtables = [n for n, _, k in found if n.startswith('__ZTV') and k != 1 and '9MetaClassE' not in n]
    require(expected_vt in vtables, f'expected {expected_vt} in {obj_path.name}, found {vtables}')

    # Map base-class method symbols to their slot positions across the vtable.
    slot_of = {}
    for i, entry in enumerate(object_vtable(raw, found, expected_vt, len(slots))):
        if entry and base_token in entry[0]:
            require(slot_of.setdefault(entry[0], i) == i, f'{entry[0]}: consistent slot across vtables')

    # Emit bindings for any undefined base IOHIDDevice symbol the object references.
    for name in sorted({n for n, _, k in found if k == 1 and base_token in n} - set(bindings)):
        if name in slot_of:
            slot = slot_of[name]
        else:
            matches = by_diversity.get(discriminator(name[1:]), [])
            require(len(matches) == 1,
                    f'{name}: one original {base_token} slot with its discriminator')
            slot = matches[0]
        require(slot not in pure, f'{name}: not an abstract original slot')
        bindings[name] = slots[slot][0] + slide

    # Verify every vtable slot is PAC-signed with the fixture's original diversity.
    entries = object_vtable(raw, found, expected_vt, len(slots))
    require(all(entries), f'{expected_vt}: at least {len(slots)} {base_token} entries')
    for i, (name, word) in enumerate(entries):
        require(word >> 63 and (word >> 48) & 1 and ((word >> 49) & 3) == 0
                and ((word >> 32) & 0xffff) == slots[i][1],
                f'{expected_vt} slot {i} ({name}) signed with original diversity {slots[i][1]:#x}')
        if base_token in name:
            require(bindings.get(name) == slots[i][0] + slide,
                    f'{expected_vt} slot {i} ({name}) matches original entry')

    # Emit the binding thunks (bti c; b original) and the absolute data addresses.
    asm_text, asm_addresses = '.text\n.p2align 2\n', ''
    for name, va in sorted(bindings.items()):
        if name in data_syms:
            asm_addresses += f'.globl {name}\n.set {name}, {va:#x}\n'
        else:
            asm_addresses += f'.globl {name}.original\n.set {name}.original, {va:#x}\n'
            asm_text += f'.globl {name}\n{name}:\n bti c\n b {name}.original\n'
    (out / f'{stem_prefix}-bindings.S').write_text(asm_text)
    (out / f'{stem_prefix}-addresses.S').write_text(asm_addresses)
    objs = []
    for suffix in ('bindings', 'addresses'):
        stem = f'{stem_prefix}-{suffix}'
        run(['xcrun', 'clang', '-target', triple, '-isysroot', ios_sdk,
             '-c', out / (stem + '.S'), '-o', out / (stem + '.o')])
        objs.append(out / (stem + '.o'))
    return bindings, slots, objs


def resolve_objcopy():
    """Locate llvm-objcopy (Homebrew LLVM); /opt/unixnu-linux fallback is broken on macOS."""
    found = shutil.which('llvm-objcopy')
    if found:
        return found
    for cand in ('/opt/homebrew/opt/llvm/bin/llvm-objcopy',
                 '/opt/homebrew/opt/llvm@18/bin/llvm-objcopy'):
        if Path(cand).is_file():
            return cand
    try:
        prefix = run(['brew', '--prefix', 'llvm']).strip()
        cand = f'{prefix}/bin/llvm-objcopy'
        if Path(cand).is_file():
            return cand
    except SystemExit:
        pass
    raise SystemExit('FATAL: llvm-objcopy not found (checked PATH, /opt/homebrew/opt/llvm)')


def main():
    tree = Path.cwd().resolve()
    device = Path(os.environ.get('UNIXNU_DEVICE') or DEVICE_DEFAULT).resolve()
    require(tree.is_dir(), f'build tree not found: {tree}')
    require(device.is_dir(), f'device dir not found: {device}')

    pkg = device / 'package'
    abi_path = pkg / 'hid-device-24A446.json'
    require(abi_path.is_file(), f'HID ABI fixture not found: {abi_path}')

    # Resolve backend sources. tree/drivers/ does NOT stage ShengHidInput/QcomGeniSpi,
    # so pull from the workspace checkouts-ipados27/ siblings of the device checkout.
    iceland_root = device if (device / 'package' / 'touch').is_dir() else \
        device.parent / 'UniXNU-iceland'
    touch_dir = iceland_root / 'package' / 'touch'
    power_dir = iceland_root / 'package' / 'power'
    sheng_hid = device.parent / 'UniXNU-sheng' / 'drivers' / 'ShengHidInput' / 'NativeHidInput.cpp'
    geni_spi_dir = device.parent / 'UniXNU' / 'drivers' / 'QcomGeniSpi'
    require(sheng_hid.is_file(), f'NativeHidInput.cpp not found: {sheng_hid}')
    require((geni_spi_dir / 'GeniSpi.c').is_file(), f'GeniSpi.c not found: {geni_spi_dir}')
    require((geni_spi_dir / 'GeniSpi.h').is_file(), f'GeniSpi.h not found: {geni_spi_dir}')
    for src in ('IcelandHidProbe.cpp', 'IcelandTouchProbe.cpp', 'IcelandNvtProtocol.c',
                'IcelandNvtProtocol.h', 'IcelandTouchBoard.h', 'IcelandTouchNoise.h'):
        require((touch_dir / src).is_file(), f'touch source missing: {touch_dir / src}')
    require((power_dir / 'IcelandButtonsProbe.cpp').is_file(),
            f'buttons source missing: {power_dir / "IcelandButtonsProbe.cpp"}')

    # Firmware: workspace-root inputs/touch-fw (outside Git). Placeholder until the real
    # image is pulled from device odm:/firmware/tp/25926/.
    firmware_path = (device.parent.parent / 'inputs' / 'touch-fw' / 'FW_NT36536_HUAXING.img').resolve()
    require(firmware_path.is_file(), f'firmware image not found: {firmware_path}')
    fw_raw = firmware_path.read_bytes()
    require(len(fw_raw) > 0x50 + 0x250,
            f'firmware too small: {len(fw_raw)} bytes (need > {0x50 + 0x250:#x})')

    # Recipe records: replay the XNU kernel compile flags so archive objects match the
    # kernel's target/triple/includes exactly.
    OBJ = tree / 'build' / 'xnu' / 'ios-obj' / 'DEVELOPMENT_ARM64_BCM2837'
    cxx_rec = json.loads((OBJ / 'iokit/DEVELOPMENT/IOPlatformExpert.cpo.json')
                         .read_text().strip().rstrip(','))
    c_rec = json.loads((OBJ / 'osfmk/DEVELOPMENT/startup.o.json')
                       .read_text().strip().rstrip(','))

    triple = ''
    for idx, tok in enumerate(cxx_rec['arguments']):
        if tok.startswith('--target='):
            triple = tok.split('=', 1)[1]
            break
        if tok == '-target' and idx + 1 < len(cxx_rec['arguments']):
            triple = cxx_rec['arguments'][idx + 1]
            break
    require(triple.startswith('arm64e') and 'ios27' in triple,
            f'expected arm64e/iOS-27 triple, got {triple!r}')

    # SDKs: macOS SDK provides TargetConditionals.h + Kernel.framework headers;
    # iPhoneOS SDK is the compile SDKROOT (matches the kernel recipe).
    macos_sdk = os.environ.get('ICELAND_MACOS_SDK')
    if macos_sdk:
        macos_sdk = Path(macos_sdk)
    else:
        try:
            macos_sdk = Path(run(['xcrun', '--sdk', 'macosx', '--show-sdk-path']).strip())
        except SystemExit:
            macos_sdk = Path('/Applications/Xcode.app/Contents/Developer/Platforms/'
                             'MacOSX.platform/Developer/SDKs/MacOSX.sdk')
    ios_sdk = os.environ.get('ICELAND_IOS_SDK')
    if ios_sdk:
        ios_sdk = Path(ios_sdk)
    else:
        try:
            ios_sdk = Path(run(['xcrun', '--sdk', 'iphoneos', '--show-sdk-path']).strip())
        except SystemExit:
            ios_sdk = Path('/Applications/Xcode.app/Contents/Developer/Platforms/'
                           'iPhoneOS.platform/Developer/SDKs/iPhoneOS.sdk')
    require(macos_sdk.is_dir(), f'macOS SDK not found: {macos_sdk}')
    require(ios_sdk.is_dir(), f'iOS SDK not found: {ios_sdk}')
    sdk_kernel = macos_sdk / 'System/Library/Frameworks/Kernel.framework/Versions/A/Headers'

    objcopy = resolve_objcopy()

    out = tree / 'build' / 'iceland-touch-hid'
    out.mkdir(parents=True, exist_ok=True)
    include = out / 'headers' / 'include'

    # 1. Stage public IOHIDFamily headers + TargetConditionals + IOHIDEventTypes.h.
    #    tree/refer/IOHIDFamily is a symlink to the IOHIDFamily feed.
    if include.exists():
        shutil.rmtree(include)
    hid_refer = (tree / 'refer' / 'IOHIDFamily').resolve()
    require(hid_refer.is_dir(), f'IOHIDFamily feed not found: {tree / "refer/IOHIDFamily"}')
    for src_dir, rel in (
        (hid_refer / 'IOHIDFamily', 'IOKit/hid'),
        (hid_refer / 'IOHIDSystem/IOKit/hidsystem', 'IOKit/hidsystem'),
    ):
        dst_dir = include / rel
        dst_dir.mkdir(parents=True, exist_ok=True)
        for h in sorted(src_dir.glob('*.h')):
            shutil.copyfile(h, dst_dir / h.name)
    # TargetConditionals.h MUST come from the macOS SDK (the recipe's usr/include is iOS).
    shutil.copyfile(macos_sdk / 'usr/include/TargetConditionals.h', include / 'TargetConditionals.h')
    (include / 'IOKit/hid/IOHIDEventTypes.h').write_text(
        '#ifndef _IOKIT_HID_IOHIDEVENTTYPES_H\n'
        '#define _IOKIT_HID_IOHIDEVENTTYPES_H\n'
        '#include <stdint.h>\n'
        'typedef uint32_t IOHIDEventType;\n'
        'typedef uint32_t IOHIDEventField;\n'
        'typedef uint32_t IOHIDEventOptionBits;\n'
        'typedef uint8_t IOHIDEventPhaseBits;\n'
        'typedef uint32_t IOHIDEventTimestampType;\n'
        'typedef uint32_t IOHIDBiometricEventType;\n'
        'typedef uint32_t IOHIDDigitizerTransducerType;\n'
        'typedef uint32_t IOHIDUnicodeEncodingType;\n'
        'typedef uint32_t IOHIDGenericGestureType;\n'
        'typedef uint32_t IOHIDMotionType;\n'
        'typedef uint32_t IOHIDMotionPath;\n'
        'typedef uint32_t IOHIDPowerType;\n'
        'typedef uint32_t IOHIDPowerSubType;\n'
        'typedef uint32_t IOHIDProximityDetectionMask;\n'
        'typedef double IOHIDDouble;\n'
        'typedef double IOHIDFloat;\n'
        'enum {\n'
        '    kIOHIDEventTypeNULL = 0,\n'
        '    kIOHIDEventTypeAmbientLightSensor = 12,\n'
        '};\n'
        'enum {\n'
        '    kIOHIDEventOptionNone = 0,\n'
        '    kIOHIDEventOptionContinuousTime = (1u << 23),\n'
        '};\n'
        '#endif\n')

    # 2. NativeHidInput.cpp (source-API path; OriginalHidDeviceABI.h does not exist).
    #    Compiled in place with -DNATIVE_HID_SOURCE_API=1 (no kEdge rewrite; iceland edge
    #    tuning deferred). Verified rc=0 against the recovered recipe.
    nhi_obj = out / 'NativeHidInput.o'
    compile_from_record(cxx_rec, sheng_hid, nhi_obj, tree, ios_sdk, is_cpp=True, werror=True,
                        extra=['-DNATIVE_HID_SOURCE_API=1', '-Wno-deprecated-declarations',
                               '-I', include, '-idirafter', sdk_kernel])

    # 3. PAC-verified HID bindings against the 24A446 fixture.
    abi = json.loads(abi_path.read_text())
    bindings, slots, bind_objs = bind_hid_abi(
        nhi_obj, '__ZTV14NativeHidInput', abi, out, triple, ios_sdk,
        base_token='11IOHIDDevice',
        data_syms={'__ZN11IOHIDDevice10gMetaClassE', '__ZTV11IOHIDDevice'},
        stem_prefix='iceland-hid')

    # 4. Late object: strip mod_init + globalize the static initializer so the
    #    force-loaded archive's NativeHidInput constructor runs via native_hid_static_init
    #    (IcelandHidProbe.cpp:22 asm alias -> __GLOBAL__sub_I_NativeHidInput.cpp).
    nhi_late = out / 'NativeHidInput.late.o'
    strip_mod_init(objcopy, nhi_obj, nhi_late, 'NativeHidInput.cpp')

    # 5. iceland package probes. Untested sources compile with warnings visible but
    #    non-fatal (werror=False), mirroring fuxi's -Wno-error precedent for external
    #    driver sources (build-fuxi-touch-hid-27.py:474,635); real errors still fail.
    probe_inc = ['-Wno-deprecated-declarations', '-I', touch_dir, '-I', geni_spi_dir]
    hid_probe_obj = out / 'IcelandHidProbe.o'
    compile_from_record(cxx_rec, touch_dir / 'IcelandHidProbe.cpp', hid_probe_obj, tree, ios_sdk,
                        extra=probe_inc, is_cpp=True, werror=False)

    touch_probe_obj = out / 'IcelandTouchProbe.o'
    compile_from_record(cxx_rec, touch_dir / 'IcelandTouchProbe.cpp', touch_probe_obj, tree, ios_sdk,
                        extra=probe_inc, is_cpp=True, werror=False)

    buttons_obj = out / 'IcelandButtonsProbe.o'
    compile_from_record(cxx_rec, power_dir / 'IcelandButtonsProbe.cpp', buttons_obj, tree, ios_sdk,
                        extra=probe_inc, is_cpp=True, werror=False)

    nvt_obj = out / 'IcelandNvtProtocol.o'
    compile_from_record(c_rec, touch_dir / 'IcelandNvtProtocol.c', nvt_obj, tree, ios_sdk,
                        extra=['-I', touch_dir], is_cpp=False, werror=False)

    geni_obj = out / 'GeniSpi.o'
    compile_from_record(c_rec, geni_spi_dir / 'GeniSpi.c', geni_obj, tree, ios_sdk,
                        extra=['-I', geni_spi_dir], is_cpp=False, werror=False)

    # 6. Minimal iceland_power_probe dispatcher + weak_import power-hook stubs (strong
    #    extern "C"). Matches the real chain IcelandLegacyDisplayProbe -> iceland_power_probe
    #    -> iceland_buttons_probe. Phase 3: the backlight probe call is relocated here as
    #    well — macOS IcelandPlatformPower.cpp:238 calls iceland_backlight_probe() inside
    #    iceland_power_probe (declared :30), and IcelandPlatformPower.cpp is NOT compiled in
    #    the iceland archives (its strong iceland_power_probe would collide with this
    #    dispatcher), so this dispatcher is the faithful call site. The strong definition
    #    lives in the display archive's IcelandBacklight.late.o (both archives -force_load);
    #    the probe early-returns unless boot-arg backlight=1 (IcelandBacklight.cpp:673-676),
    #    so it is inert without the arg. IcelandCpuFreqProbe.cpp / IcelandSleep.cpp are NOT
    #    compiled in the minimal iceland archives, yet IcelandTouchProbe.cpp:21/:451
    #    weak-imports iceland_input_boost and IcelandButtonsProbe.cpp:35-37/:408-412
    #    weak-import the three iceland_sleep_* hooks. weak_import does NOT auto-resolve to
    #    null on this static arm64e link: the $auth_ptr$ia$ stubs force the linker to demand
    #    a real definition (kernel.log: "Undefined symbols ... _iceland_input_boost /
    #    _iceland_sleep_*"). Inert strong stubs keep the &sym / truthy guards passing while
    #    making the calls no-ops (no CPU boost on touch, dark-charge disabled) — same pattern
    #    as the display script weak_import stub block.
    dispatcher_src = out / 'iceland_power_dispatcher.cpp'
    dispatcher_src.write_text(
        '#include <stdint.h>\n'
        'extern "C" {\n'
        'void iceland_buttons_probe(void);\n'
        'void iceland_backlight_probe(void);\n'
        'void iceland_power_probe(void) { iceland_buttons_probe(); iceland_backlight_probe(); }\n'
        'void iceland_input_boost(uint32_t ms) { (void)ms; }\n'
        'bool iceland_sleep_is_dark_charge(void) { return false; }\n'
        'bool iceland_sleep_try_enter_dark_charge(void) { return false; }\n'
        'void iceland_sleep_exit_dark_charge(const char *reason) { (void)reason; }\n'
        '}\n')
    dispatcher_obj = out / 'iceland_power_dispatcher.o'
    compile_from_record(cxx_rec, dispatcher_src, dispatcher_obj, tree, ios_sdk,
                        extra=[], is_cpp=True, werror=True)

    # 7. Firmware embed: fw_raw[0x50:] into __DATA,__firmware as _iceland_touch_fw /
    #    _iceland_touch_fw_size (matching build_touch.py's offset logic).
    fw_payload = fw_raw[0x50:]
    fw_payload_path = out / 'iceland_touch_fw_payload.bin'
    fw_payload_path.write_bytes(fw_payload)
    fw_obj_src = out / 'iceland_touch_fw.S'
    fw_obj_src.write_text(
        f'\t.section __DATA,__firmware\n'
        f'\t.p2align 3\n'
        f'\t.globl _iceland_touch_fw\n'
        f'_iceland_touch_fw:\n'
        f'\t.incbin "{fw_payload_path}"\n'
        f'\t.p2align 2\n'
        f'\t.globl _iceland_touch_fw_size\n'
        f'_iceland_touch_fw_size:\n'
        f'\t.long {len(fw_payload)}\n')
    fw_obj = out / 'iceland_touch_fw.o'
    run(['xcrun', 'clang', '-target', triple, '-isysroot', ios_sdk,
         '-c', fw_obj_src, '-o', fw_obj])

    # 8. Archive (xcrun ar rcs; fuxi pattern).
    archive = out / 'libIcelandTouchHid.a'
    archive.unlink(missing_ok=True)
    objects = [
        nhi_late, *bind_objs,
        hid_probe_obj, touch_probe_obj, nvt_obj, geni_obj, buttons_obj,
        dispatcher_obj, fw_obj,
    ]
    run(['xcrun', 'ar', 'rcs', archive, *objects])

    (out / 'build-report.json').write_text(json.dumps({
        'kernelcache_sha256': abi['kernelcache_sha256'],
        'vtable': abi['vtable'],
        'slots': len(slots),
        'bindings': {n: hex(v) for n, v in sorted(bindings.items())},
        'archive': str(archive),
        'archive_sha256': sha(archive),
        'firmware': str(firmware_path),
        'firmware_sha256': sha(firmware_path),
        'firmware_payload_bytes': len(fw_payload),
        'abi_fixture': str(abi_path),
        'triple': triple,
        'slide': hex(int(abi['collection_slide'], 16)),
        'sources': {
            'NativeHidInput.cpp': str(sheng_hid),
            'IcelandHidProbe.cpp': str(touch_dir / 'IcelandHidProbe.cpp'),
            'IcelandTouchProbe.cpp': str(touch_dir / 'IcelandTouchProbe.cpp'),
            'IcelandNvtProtocol.c': str(touch_dir / 'IcelandNvtProtocol.c'),
            'GeniSpi.c': str(geni_spi_dir / 'GeniSpi.c'),
            'IcelandButtonsProbe.cpp': str(power_dir / 'IcelandButtonsProbe.cpp'),
        },
    }, indent=2) + '\n')
    print(f'Built iceland touch/HID/buttons archive on iPadOS 27.0.1 24A446: '
          f'{len(bindings)} IOHIDDevice bindings, {len(objects)} objects')
    print(f'  archive: {archive}')
    print(f'  sha256:  {sha(archive)}')


if __name__ == '__main__':
    main()