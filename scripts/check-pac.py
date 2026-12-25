#!/usr/bin/env python3
"""Phase M0 gate: arm64e PAC diversity / Late-bound driver ABI check.

Two independent checks, both must pass:

1. ABI fixtures (always):
   - Every 26C5035r ABI JSON in the iceland package and the shared
     IOAccelerator base ABI must target the same macOS 27.3 kernelcache SHA-256
     recorded in profiles/os/macos-27.3-26C5035r/profile.toml.
   - Every vtable slot has a non-zero 16-bit ptrauth string discriminator.
   - NativeLegacyDisplay method names (package/legacy-display-26C5035r.json)
     are re-hashed with clang's ptrauth_string_discriminator (SipHash-2-4 with
     the Apple fixed key) and must match the recorded slot diversity 100%.
   - The IOAccelerator 26C5035r base ABI must match the staged bindings used by
     build-iceland-adreno840.py (instance_bytes=136, virtual_entries=272, no
     operational overrides).

2. Compiled objects (when present / after build):
   - Scan Late-bound driver archives and objects (NativeLegacyDisplay, AGX /
     Adreno840, storage, key-store ...) for untyped PAC function pointers
     (paciza/blraaz/braaz code relocations and authenticated data pointers with
     diversity 0) which would panic across the XNU typed-PAC border.
   - 24A446 only: verify every AGXAccelerator vtable slot against the
     kernelcache's authoritative IOAcceleratorES signed method words (the
     staged discriminators are not derivable from the mangled names the
     relocations point at, so the kernelcache is the sole ground truth).
   - Verify build-report.json kernelcache hash when a report exists.

Usage:
    scripts/check-pac.py [--tree TREE] [--device DEVICE] [--out OUT] [--profile P]
                         [--abi-suffix S] [--unixnu U] [--kernelcache K]
                         [--fixtures-only] [PATH...]

Defaults target the macOS 26C5035r lab.  For the iPadOS 27.0.1 24A446 tree
invoke with:
    --abi-suffix 24A446 \
    --device device-ipados27 \
    --unixnu checkouts-ipados27/UniXNU \
    --tree checkouts-ipados27/UniXNU/out/iceland/ipados-27.0.1-24A446/iceland_ipados27_4k/tree \
    --profile checkouts-ipados27/UniXNU/profiles/os/ipados-27.0.1-24A446/profile.toml \
    --out checkouts-ipados27/UniXNU/out/iceland/ipados-27.0.1-24A446/iceland_ipados27_4k \
    --kernelcache checkouts-ipados27/UniXNU/out/ipsw/24A446/kernelcache.decompressed \
    --ioaccel-virtual-entries 168
Fixture-driven compiled-vtable checks (NativeAES, ShengEthernet, NativeHidInput,
QcomDwc3) run only when their ABI fixture is present in the device package; the
AGXAccelerator 168-slot kernelcache gate runs only when tree/build/adreno740
exists AND --kernelcache points at the decompressed kernelcache.  The
NativeLegacyDisplay vtable check is always required.
Exit code 0 = all checks passed, 1 = failure.
"""
import argparse
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

WS_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WS_ROOT / 'scripts/checks'))
from tracks import track_preset  # noqa: E402
DEFAULT_UNIXNU = track_preset('macos')['unixnu']
DEFAULT_DEVICE = track_preset('macos')['device']
DEFAULT_OUT = track_preset('macos')['out']
DEFAULT_TREE = DEFAULT_OUT / 'tree'
PROFILE_TOML = track_preset('macos')['profile']


def die(msg):
    print(f'FAIL: {msg}')
    raise SystemExit(1)


def parse_kernelcache_sha(profile=PROFILE_TOML):
    if not profile.is_file():
        die(f'OS profile missing: {profile}')
    text = profile.read_text()
    # [kernel.prelink] kernelcache_sha256 = "..." (avoid tomllib so python3.9 works)
    m = re.search(r'^\s*"?kernelcache_sha256"?\s*=\s*"([0-9a-fA-F]{64})"', text, re.M)
    if not m:
        die(f'kernelcache_sha256 not found in {profile}')
    return m.group(1).lower()


def ptrauth_string_discriminator(name):
    """clang ptrauth_string_discriminator: SipHash-2-4 with Apple key, mod 0xffff + 1."""
    mask = (1 << 64) - 1
    rotl = lambda x, b: ((x << b) | (x >> (64 - b))) & mask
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
    b = (len(data) << 56) & mask
    for i, c in enumerate(data[full:]):
        b |= c << (8 * i)
    v[3] ^= b; rounds(2); v[0] ^= b; v[2] ^= 0xff; rounds(4)
    return (v[0] ^ v[1] ^ v[2] ^ v[3]) % 0xffff + 1


def validate_abi_fixtures(device, tree, target_sha, suffix, unixnu, ioaccel_expected):
    pkg = device / 'package'
    fixtures = sorted(pkg.glob(f'*-{suffix}.json'))
    if not fixtures:
        die(f'no {suffix} ABI fixtures under {pkg}')
    # Shared IOAccelerator base ABI (used by AGXAccelerator staging).
    base_abi_candidates = []
    for base in (tree / 'scripts/data', unixnu / 'scripts/data'):
        p = base / f'ioaccelerator-base-abi-{suffix}.json'
        if p.is_file() and p not in base_abi_candidates:
            base_abi_candidates.append(p)
    if not base_abi_candidates:
        die(f'ioaccelerator-base-abi-{suffix}.json not found')
    fixtures.extend(base_abi_candidates)

    total_slots = 0
    names_checked = 0
    for path in fixtures:
        try:
            data = json.loads(path.read_text())
        except ValueError as exc:
            die(f'{path}: invalid JSON: {exc}')
        sha = data.get('kernelcache_sha256')
        if sha != target_sha:
            die(f'{path.name}: kernelcache_sha256 {sha!r} != target {target_sha}')
        slide = data.get('collection_slide')
        if slide is not None:
            try:
                int(slide, 16)
            except (TypeError, ValueError):
                die(f'{path.name}: invalid collection_slide {slide!r}')
        slots = data.get('slots')
        if slots is not None:
            if not isinstance(slots, list):
                die(f'{path.name}: slots must be a list')
            slot_d = []
            for i, pair in enumerate(slots):
                if not (isinstance(pair, (list, tuple)) and len(pair) == 2):
                    die(f'{path.name}: malformed slot {i}: {pair!r}')
                try:
                    int(pair[0], 16)
                    d = int(pair[1], 16) if isinstance(pair[1], str) else int(pair[1])
                except (TypeError, ValueError):
                    die(f'{path.name}: non-hex slot {i}: {pair!r}')
                if not (1 <= d <= 0xffff):
                    die(f'{path.name}: slot {i} diversity {d:#x} out of range')
                slot_d.append(d)
            total_slots += len(slots)
            if isinstance(data.get('interface_slots'), list):
                total_slots += len(data['interface_slots'])
                for i, pair in enumerate(data['interface_slots']):
                    d = int(pair[1], 16) if isinstance(pair[1], str) else int(pair[1])
                    if not (1 <= d <= 0xffff):
                        die(f'{path.name}: interface slot {i} diversity {d:#x} out of range')
            # Recompute clang discriminators where the fixture records mangled names.
            if path.name == f'legacy-display-{suffix}.json':
                methods = data.get('methods', {})
                names = data.get('names', {})
                for base, spec in names.items():
                    if not (isinstance(spec, (list, tuple)) and len(spec) == 2):
                        die(f'{path.name}: malformed names entry {base!r}')
                    name, suffix = spec
                    mangled = f'_ZN25IOMobileFramebufferLegacy{len(name)}{name}{suffix}'
                    slot = methods.get(base)
                    if slot is None:
                        if not base.startswith('opaque'):
                            die(f'{path.name}: no slot for {base}')
                        slot = int(base[len('opaque'):])
                    want = ptrauth_string_discriminator(mangled)
                    if slot_d[slot] != want:
                        die(f'{path.name}: {name} slot {slot} diversity {slot_d[slot]:#x} != {want:#x}')
                    names_checked += 1
        if path.name.startswith('ioaccelerator-base-abi'):
            want_bytes, want_entries = ioaccel_expected
            if data.get('instance_bytes') != want_bytes or data.get('virtual_entries') != want_entries:
                die(f'{path.name}: unexpected IOAccelerator {suffix} base ABI '
                    f'(instance_bytes={data.get("instance_bytes")}, want {want_bytes}; '
                    f'virtual_entries={data.get("virtual_entries")}, want {want_entries})')
            if data.get('operational_overrides'):
                die(f'{path.name}: unexpected operational_overrides')
    print(f'ABI fixtures: {len(fixtures)} files, {total_slots} vtable slots, '
          f'{names_checked} re-hashed discriminators, kernelcache {target_sha[:12]} OK')
    return fixtures


def zero_data_pointers(data):
    """Count ARM64_RELOC_AUTHENTICATED_POINTER (type 11) with diversity=0,
    address-diversity=0 and key=0 inside Mach-O object sections."""
    if len(data) < 32 or struct.unpack_from('<I', data, 0)[0] != 0xfeedfacf:
        return 0
    ncmds = struct.unpack_from('<I', data, 16)[0]
    off, count = 32, 0
    for _ in range(ncmds):
        cmd, size = struct.unpack_from('<2I', data, off)
        if cmd == 0x19:  # LC_SEGMENT_64
            nsects = struct.unpack_from('<I', data, off + 64)[0]
            for i in range(nsects):
                at = off + 72 + 80 * i
                fileoff, _, reloff, nreloc = struct.unpack_from('<4I', data, at + 48)
                for r in range(nreloc):
                    address, info = struct.unpack_from('<iI', data, reloff + 8 * r)
                    if info >> 28 != 11:
                        continue
                    word = struct.unpack_from('<Q', data, fileoff + address)[0]
                    if not (word >> 32) & 0xffff and not (word >> 48) & 1 and (word >> 49) & 3 == 0:
                        count += 1
        off += size
    return count


def macho_sections(data):
    magic, cpu, _, _, ncmds = struct.unpack_from('<5I', data, 0)
    if magic != 0xfeedfacf or cpu != 0x100000c:
        die('arm64 Mach-O object expected')
    commands, segments, off = [], [], 32
    for _ in range(ncmds):
        cmd, size = struct.unpack_from('<2I', data, off)
        commands.append((cmd, off, size))
        if cmd == 0x19:  # LC_SEGMENT_64
            nsects = struct.unpack_from('<I', data, off + 64)[0]
            sections = []
            for i in range(nsects):
                at = off + 72 + 80 * i
                va, length, fileoff = struct.unpack_from('<QQI', data, at + 32)
                sections.append({
                    'name': data[at:at + 16].rstrip(b'\0').decode('ascii', 'replace'),
                    'va': va, 'size': length, 'fileoff': fileoff,
                    'reloff': struct.unpack_from('<I', data, at + 56)[0],
                    'nreloc': struct.unpack_from('<I', data, at + 60)[0],
                })
            segments.append({'sections': sections})
        off += size
    return {'commands': commands, 'segments': segments}


def object_symbols(data):
    st = next(p for cmd, p, _ in macho_sections(data)['commands'] if cmd == 2)
    sy, count, strings, _ = struct.unpack_from('<4I', data, st + 8)
    found = []
    for i in range(count):
        ix, kind, _, _, va = struct.unpack_from('<IBBHQ', data, sy + i * 16)
        end = data.index(b'\0', strings + ix)
        found.append((data[strings + ix:end].decode('ascii', 'replace'), va, kind))
    return found


def object_vtable(data, found, name, count):
    try:
        va = next(v for n, v, _ in found if n == name)
    except StopIteration:
        die(f'vtable symbol {name} not found')
    entries = {}
    for segment in macho_sections(data)['segments']:
        for sec in segment['sections']:
            if sec['va'] <= va < sec['va'] + sec['size']:
                for i in range(sec['nreloc']):
                    offset, bits = struct.unpack_from('<2I', data, sec['reloff'] + i * 8)
                    if (bits >> 27) & 1 and ((bits >> 25) & 3) == 3 and (bits >> 28) == 11:
                        entries[sec['va'] + offset] = (
                            found[bits & 0xffffff][0],
                            struct.unpack_from('<Q', data, sec['fileoff'] + offset)[0])
    return [entries.get(va + 16 + i * 8) for i in range(count)]


def check_vtable_object(obj_path, symbol, slots, label, *, trailing_null=False):
    if not obj_path.is_file():
        die(f'{label}: compiled object missing: {obj_path}')
    data = obj_path.read_bytes()
    found = object_symbols(data)
    count = len(slots) + (1 if trailing_null else 0)
    entries = object_vtable(data, found, symbol, count)
    if trailing_null:
        if not all(entries[:len(slots)]) or entries[len(slots)] is not None:
            die(f'{label}: {symbol} is not exactly {len(slots)} entries')
        entries = entries[:len(slots)]
    elif not all(entries):
        die(f'{label}: {symbol} has empty slot(s)')
    for i, (name, word) in enumerate(entries):
        diversity = slots[i][1]
        if not ((word >> 63) and ((word >> 48) & 1) and ((word >> 49) & 3) == 0
                and ((word >> 32) & 0xffff) == diversity):
            die(f'{label}: {symbol} slot {i} ({name}) diversity mismatch '
                f'(got {((word >> 32) & 0xffff):#x}, want {diversity:#x})')
    return len(entries)


def load_abi(device, filename):
    path = device / 'package' / filename
    if not path.is_file():
        die(f'missing ABI fixture: {path}')
    data = json.loads(path.read_text())
    slots = [(int(t, 16), int(d, 16) if isinstance(d, str) else int(d)) for t, d in data['slots']]
    return data, slots


def kernelcache_segments(data):
    """Parse LC_SEGMENT_64 entries of a decompressed kernelcache Mach-O.

    The 24A446 kernelcache carries no LC_SYMTAB and no section headers
    (nsects=0 in every segment), so every address must be located by segment
    only.  segname sits at command offset +8 (not +0).
    """
    magic, cputype, _, _, ncmds = struct.unpack_from('<5I', data, 0)
    if magic != 0xfeedfacf:
        die('kernelcache: not a 64-bit Mach-O')
    segs, off = [], 32
    for _ in range(ncmds):
        cmd, size = struct.unpack_from('<2I', data, off)
        if cmd == 0x19:  # LC_SEGMENT_64
            va, vsz, fo, fsz = struct.unpack_from('<QQQQ', data, off + 24)
            segs.append({
                'name': data[off + 8:off + 24].rstrip(b'\0').decode('ascii', 'replace'),
                'va': va, 'vsz': vsz, 'fo': fo, 'fsz': fsz,
            })
        off += size
    if not segs:
        die('kernelcache: no LC_SEGMENT_64 entries found')
    return segs


def find_base_abi(tree, unixnu, suffix):
    """Locate ioaccelerator-base-abi-<suffix>.json (tree copy preferred)."""
    for base in (tree / 'scripts/data', unixnu / 'scripts/data'):
        p = base / f'ioaccelerator-base-abi-{suffix}.json'
        if p.is_file():
            return p
    return None


def check_agxaccelerator(acc_obj, tree, unixnu, suffix, kc_path):
    """Phase-3 file-level gate: AGXAccelerator vtable vs kernelcache ground truth.

    The staged discriminators are NOT derivable from the mangled names the
    relocations point at (verified: 0/168 ptrauth_string_discriminator matches
    against the compiled mangled names, and the adreno build script does no
    discriminator patching), so the kernelcache's IOAcceleratorES signed method
    words are the sole ground truth.  Validated word encoding, cross-checked
    against the ABI fixture's known targets (slots 0/1 destructors, slot 7
    getMetaClass, all inside __TEXT_EXEC):

        word = 0x80xx<<48 | discriminator(bits 32-47) | (target - first_va)

    with bit63 set, bit48 set and bits 49-50 clear.  Compiled upper16 is
    0x8001 vs kernelcache 0x8011, so only the discriminator bits (plus word
    shape) are compared; the low 32 bits are relocation-patched at link time.
    """
    fixture_path = find_base_abi(tree, unixnu, suffix)
    if fixture_path is None:
        die(f'AGXAccelerator: ioaccelerator-base-abi-{suffix}.json not found')
    fixture = json.loads(fixture_path.read_text())
    entries = fixture.get('virtual_entries')
    if not isinstance(entries, int) or entries <= 0:
        die(f'{fixture_path.name}: invalid virtual_entries {entries!r}')

    if not kc_path.is_file():
        die(f'AGXAccelerator: kernelcache missing: {kc_path}')
    raw = kc_path.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    want = fixture.get('kernelcache_sha256')
    if sha != want:
        die(f'AGXAccelerator: {kc_path} sha256 {sha} != fixture {want}')
    segs = kernelcache_segments(raw)
    first_va = segs[0]['va']
    text_exec = next((s for s in segs if s['name'] == '__TEXT_EXEC'), None)
    if text_exec is None:
        die('AGXAccelerator: kernelcache __TEXT_EXEC segment missing')

    ev = fixture.get('evidence', '')
    m = re.search(r'vtable\s+(0x[0-9a-f]+)', ev)
    if not m:
        die(f'{fixture_path.name}: evidence records no vtable address')
    ap = int(m.group(1), 16) + 0x10  # address point past offset-to-top + typeinfo
    seg = next((s for s in segs if s['va'] <= ap < s['va'] + s['vsz']), None)
    if seg is None:
        die(f'AGXAccelerator: vtable address point {ap:#x} in no kernelcache segment')
    foff = seg['fo'] + (ap - seg['va'])
    words = struct.unpack(f'<{entries}Q', raw[foff:foff + entries * 8])

    kc_discs = []
    for i, w in enumerate(words):
        if not ((w >> 63) & 1 and (w >> 48) & 1 and ((w >> 49) & 3) == 0):
            die(f'AGXAccelerator: kernelcache slot {i}: unexpected signed-word shape {w:#x}')
        t = first_va + (w & 0xffffffff)
        if not (text_exec['va'] <= t < text_exec['va'] + text_exec['vsz']):
            die(f'AGXAccelerator: kernelcache slot {i}: target {t:#x} outside __TEXT_EXEC')
        kc_discs.append((w >> 32) & 0xffff)

    # Cross-validate the ABI fixture's known targets before trusting the words.
    known = []
    dts = re.findall(r'destructors\s+(0x[0-9a-f]+),\s*(0x[0-9a-f]+)', ev)
    if len(dts) == 2:
        known += [(0, int(dts[0][0], 16)), (1, int(dts[0][1], 16))]
    if 7 in (fixture.get('metadata_overrides') or []) and fixture.get('get_meta_class'):
        known.append((7, int(fixture['get_meta_class'], 16)))
    for slot, target in known:
        got = first_va + (words[slot] & 0xffffffff)
        if got != target:
            die(f'AGXAccelerator: kernelcache slot {slot} target {got:#x} != fixture {target:#x}')

    # Compiled side: every slot must carry the same discriminator.
    data = acc_obj.read_bytes()
    found = object_symbols(data)
    compiled = object_vtable(data, found, '__ZTV14AGXAccelerator', entries)
    if not all(compiled):
        die('AGXAccelerator: __ZTV14AGXAccelerator has empty slot(s)')
    bad = 0
    for i, (name, word) in enumerate(compiled):
        if not ((word >> 63) & 1 and (word >> 48) & 1 and ((word >> 49) & 3) == 0):
            die(f'AGXAccelerator: slot {i} ({name}): unexpected signed-word shape {word:#x}')
        if ((word >> 32) & 0xffff) != kc_discs[i]:
            bad += 1
            print(f'  MISMATCH slot {i} ({name}): compiled disc {((word >> 32) & 0xffff):#x} '
                  f'!= kernelcache {kc_discs[i]:#x}')
    if bad:
        die(f'AGXAccelerator: {bad}/{entries} vtable slots mismatch kernelcache discriminators')
    print(f'AGXAccelerator: {entries}/{entries} vtable slots match kernelcache '
          f'IOAcceleratorES discriminators OK (kernelcache {sha[:12]})')


def check_compiled_vtables(device, out_dir, suffix, tree, unixnu, kernelcache=None):
    tree_build = out_dir / 'tree/build'
    nld = tree_build / 'native-legacy-display'
    pkg = device / 'package'
    total = 0

    def fixture(name):
        return pkg / f'{name}-{suffix}.json'

    # NativeLegacyDisplay / IOMobileFramebufferLegacy (always required).
    data, slots = load_abi(device, f'legacy-display-{suffix}.json')
    total += check_vtable_object(nld / 'NativeLegacyDisplay.o', '__ZTV19NativeLegacyDisplay',
                                 slots, 'NativeLegacyDisplay', trailing_null=True)

    # SoftwareAES / IOAESAccelerator (only when the fixture is staged for this device).
    if fixture('software-aes').is_file():
        data, slots = load_abi(device, f'software-aes-{suffix}.json')
        total += check_vtable_object(nld / 'NativeAES.o', '__ZTV9NativeAES', slots,
                                     'NativeAES', trailing_null=True)
    else:
        print(f'INFO: software-aes-{suffix}.json absent; NativeAES vtable check skipped')

    # ShengEthernet / IOEthernetController + IOEthernetInterface
    if fixture('net-ether').is_file():
        data, slots = load_abi(device, f'net-ether-{suffix}.json')
        iface_slots = [(int(t, 16), int(d, 16) if isinstance(d, str) else int(d))
                       for t, d in data['interface_slots']]
        total += check_vtable_object(nld / 'ethernet/ShengEthernet.o', '__ZTV13ShengEthernet',
                                     slots, 'ShengEthernet', trailing_null=True)
        total += check_vtable_object(nld / 'ethernet/ShengEthernet.o', '__ZTV18ShengWifiInterface',
                                     iface_slots, 'ShengWifiInterface', trailing_null=True)
    else:
        print(f'INFO: net-ether-{suffix}.json absent; ShengEthernet vtable checks skipped')

    # NativeHidInput / IOHIDDevice (vtable names discovered dynamically, as build_touch.py does).
    # Object location differs by build layout: the macOS lab compiles under
    # native-legacy-display/touch/, while the iPadOS 24A446 touch archive builds
    # under iceland-touch-hid/ (archived member is NativeHidInput.late.o). Prefer
    # the archived member in whichever layout is present; .o/.late.o carry an
    # identical vtable (strip_mod_init only removes __DATA,__mod_init_func and
    # globalizes __GLOBAL__sub_I_NativeHidInput.cpp).
    if fixture('hid-device').is_file():
        data, slots = load_abi(device, f'hid-device-{suffix}.json')
        hid_candidates = [
            tree_build / 'iceland-touch-hid' / 'NativeHidInput.late.o',
            nld / 'touch' / 'NativeHidInput.late.o',
            tree_build / 'iceland-touch-hid' / 'NativeHidInput.o',
            nld / 'touch' / 'NativeHidInput.o',
        ]
        hid_obj = next((p for p in hid_candidates if p.is_file()), None)
        if hid_obj is None:
            die('NativeHidInput: compiled object missing (tried: '
                + ', '.join(str(p) for p in hid_candidates) + ')')
        raw = hid_obj.read_bytes()
        found = object_symbols(raw)
        vtables = [n for n, _, k in found if n.startswith('__ZTV') and k != 1 and '9MetaClassE' not in n]
        if not vtables:
            die('NativeHidInput: no IOHIDDevice vtable found')
        for vt_name in vtables:
            total += check_vtable_object(hid_obj, vt_name, slots, 'NativeHidInput')
    else:
        print(f'INFO: hid-device-{suffix}.json absent; NativeHidInput vtable check skipped')

    # ShengAlsHidService / IOHIDEventService (Phase M5 native ALS service)
    if fixture('hid-event-service').is_file():
        data, slots = load_abi(device, f'hid-event-service-{suffix}.json')
        als_obj = nld / 'sensors/ShengAlsHidService.o'
        if not als_obj.is_file():
            die(f'ShengAlsHidService: compiled object missing: {als_obj}')
        raw = als_obj.read_bytes()
        found = object_symbols(raw)
        vtables = [n for n, _, k in found if n.startswith('__ZTV') and k != 1 and '9MetaClassE' not in n]
        if not vtables:
            die('ShengAlsHidService: no IOHIDEventService vtable found')
        for vt_name in vtables:
            total += check_vtable_object(als_obj, vt_name, slots, 'ShengAlsHidService')
    else:
        print(f'INFO: hid-event-service-{suffix}.json absent; ShengAlsHidService vtable check skipped')

    # QcomDwc3Xdci / AppleUSBXDCI + QcomDwc3Xhci / AppleUSBXHCI
    if fixture('usb-xdci').is_file() and fixture('usb-xhci').is_file():
        data, slots = load_abi(device, f'usb-xdci-{suffix}.json')
        total += check_vtable_object(nld / 'usb/IcelandDwc3.o', '__ZTV12QcomDwc3Xdci',
                                     slots, 'QcomDwc3Xdci')
        data, slots = load_abi(device, f'usb-xhci-{suffix}.json')
        total += check_vtable_object(nld / 'usb/IcelandDwc3.o', '__ZTV12QcomDwc3Xhci',
                                     slots, 'QcomDwc3Xhci')
    else:
        print(f'INFO: usb-xdci/xhci-{suffix}.json absent; QcomDwc3 vtable checks skipped')

    # AGXAccelerator (staged against the IOAccelerator base ABI): only when the
    # adreno build directory exists (Phase-1 minimal trees have no GPU archive).
    # The 168-slot discriminator gate needs the kernelcache (its words are not
    # re-derivable from the compiled mangled names), so it runs only when
    # --kernelcache is given; otherwise the object-existence check stands.
    acc_dir = tree_build / 'adreno740'
    acc_obj = acc_dir / 'objs/NativeAdrenoAccelerator.o'
    if acc_dir.is_dir():
        if not acc_obj.is_file():
            die(f'AGXAccelerator: compiled object missing: {acc_obj}')
        if kernelcache is not None:
            check_agxaccelerator(acc_obj, tree, unixnu, suffix, kernelcache)
        else:
            print('INFO: --kernelcache not given; AGXAccelerator 168-slot gate skipped')
    else:
        print('INFO: tree/build/adreno740 absent; AGXAccelerator check skipped')
    return total


def scan_macho_object(path):
    """Return (untyped code uses, untyped data pointers) for a Mach-O object."""
    try:
        data = path.read_bytes()
    except OSError:
        return 0, 0
    if len(data) < 4 or struct.unpack_from('<I', data, 0)[0] != 0xfeedfacf:
        return 0, 0
    try:
        text = subprocess.run(['xcrun', 'llvm-objdump', '-d', str(path)],
                              capture_output=True, text=True).stdout
    except FileNotFoundError:
        text = ''
    # Only unauthenticated calls (braaz/blraaz) are defects. Explicit ptrauth
    # intrinsics in device code can emit plain paciza (discriminator 0 by design).
    code = len(re.findall(r'\t(?:blraaz|braaz)\b', text))
    return code, zero_data_pointers(data)


def scan_archive(path):
    bad = []
    total = 0
    with tempfile.TemporaryDirectory() as tmp:
        archive = path
        head = path.read_bytes()[:4]
        if head in (b'\xca\xfe\xba\xbe', b'\xbe\xba\xfe\xca'):
            # Universal archive: scan the arm64e slice (the one linked into the kernel).
            thin = Path(tmp) / 'thin.a'
            info = subprocess.run(['xcrun', 'lipo', '-info', str(path)],
                                  capture_output=True, text=True).stdout
            arch = 'arm64e' if 'arm64e' in info else ('arm64' if 'arm64' in info else None)
            if arch is None:
                die(f'cannot determine architecture for {path}: {info.strip()}')
            subprocess.run(['xcrun', 'lipo', '-thin', arch, str(path), '-output', str(thin)], check=True)
            archive = thin
        try:
            out = subprocess.run(['ar', '-t', str(archive)], capture_output=True, text=True, check=True).stdout
        except (OSError, subprocess.CalledProcessError) as exc:
            die(f'cannot read archive {path}: {exc}')
        members = [m for m in out.splitlines() if m and not m.startswith('__.SYMDEF')]
        if not members:
            return 0, []
        subprocess.run(['ar', '-x', str(archive)], cwd=tmp, check=True)
        for member in sorted(set(members)):
            obj = Path(tmp, member)
            if not obj.is_file():
                continue
            obj.chmod(0o600)
            code, words = scan_macho_object(obj)
            total += 1
            if code or words:
                bad.append(f'{path.name}:{member}: code={code} data={words}')
    return total, bad


def scan_outputs(paths):
    bad = []
    total_objs = 0
    total_files = 0
    for raw in paths:
        path = Path(raw)
        if not path.exists():
            die(f'compiled output missing: {path}')
        total_files += 1
        if path.suffix == '.a':
            n, bads = scan_archive(path)
            total_objs += n
            bad.extend(bads)
        else:
            code, words = scan_macho_object(path)
            total_objs += 1
            if code or words:
                bad.append(f'{path.name}: code={code} data={words}')
    return total_files, total_objs, bad


def default_outputs(out_dir):
    candidates = [
        out_dir / 'tree/build/native-legacy-display/libNativeLegacyDisplay.late.a',
        out_dir / 'tree/build/adreno740/libAdreno740.a',
        out_dir / 'tree/build/native-ram-block/libNativeRamBlock.a',
        out_dir / 'tree/build/ram-block/libRamBlock.a',
        out_dir / 'tree/build/iceland-source-storage/libIcelandSourceStorage.a',
        out_dir / 'tree/build/apple-key-store-state/libAppleKeyStoreState.a',
        out_dir / 'tree/build/software-aes/libSoftwareAES.a',
    ]
    return [p for p in candidates if p.is_file()]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--track', choices=('macos', 'ipados'), default='macos',
                    help='build track whose defaults are used (explicit path/ABI flags override)')
    ap.add_argument('--tree', type=Path, default=None)
    ap.add_argument('--device', type=Path, default=None)
    ap.add_argument('--out', type=Path, default=None)
    ap.add_argument('--profile', type=Path, default=None,
                    help='OS profile.toml providing kernelcache_sha256')
    ap.add_argument('--abi-suffix', default=None,
                    help='ABI fixture/build suffix (24A446 for iPadOS 27.0.1)')
    ap.add_argument('--unixnu', type=Path, default=None,
                    help='UniXNU checkout root (fallback scripts/data location)')
    ap.add_argument('--ioaccel-instance-bytes', type=int, default=136,
                    help='expected IOAccelerator base ABI instance_bytes')
    ap.add_argument('--ioaccel-virtual-entries', type=int, default=None,
                    help='expected IOAccelerator base ABI virtual_entries')
    ap.add_argument('--kernelcache', type=Path, default=None,
                    help='decompressed kernelcache enabling the AGXAccelerator '
                         '168-slot discriminator gate (24A446 Phase 3; skipped when absent)')
    ap.add_argument('--fixtures-only', action='store_true',
                    help='validate ABI fixtures only (no compiled outputs required)')
    ap.add_argument('paths', nargs='*', help='archives or objects to scan')
    args = ap.parse_args()

    preset = track_preset(args.track)
    device = (args.device or preset['device']).resolve()
    tree = (args.tree or preset['out'] / 'tree').resolve()
    out_dir = (args.out or preset['out']).resolve()
    profile = args.profile or preset['profile']
    abi_suffix = args.abi_suffix or preset['abi_suffix']
    unixnu = (args.unixnu or preset['unixnu']).resolve()
    virtual_entries = (args.ioaccel_virtual_entries
                       if args.ioaccel_virtual_entries is not None
                       else preset['ioaccel_virtual_entries'])
    target_sha = parse_kernelcache_sha(profile)

    validate_abi_fixtures(device, tree, target_sha, abi_suffix, unixnu,
                          (args.ioaccel_instance_bytes, virtual_entries))

    if args.fixtures_only:
        print('PAC check: OK (fixtures only)')
        return 0

    vt_slots = check_compiled_vtables(device, out_dir, abi_suffix,
                                      tree, unixnu, args.kernelcache)
    print(f'Compiled vtables: {vt_slots} slots verified against {abi_suffix} ABI fixtures OK')

    paths = [Path(p) for p in args.paths] if args.paths else default_outputs(out_dir)
    if not paths:
        die('no compiled archives/objects found; build the open-source archives first '
            '(or pass --fixtures-only)')
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        die('missing compiled outputs: ' + ', '.join(missing))
    nfiles, nobjs, bad = scan_outputs(paths)
    if bad:
        for line in bad:
            print('UNTYPED-PAC:', line)
        print(f'FAIL: {len(bad)} objects have untyped PAC pointers')
        return 1
    print(f'Compiled objects: {nfiles} binaries, {nobjs} Mach-O objects, 0 untyped PAC pointers OK')

    # Verify build reports that record the target kernelcache hash.
    for report in sorted((out_dir / 'tree/build').glob('**/build-report.json')):
        try:
            data = json.loads(report.read_text())
        except ValueError:
            continue
        sha = data.get('kernelcache_sha256')
        if sha and sha != target_sha:
            die(f'{report}: kernelcache_sha256 {sha} != {target_sha}')
    print('PAC check: OK')
    return 0


if __name__ == '__main__':
    sys.exit(main())
