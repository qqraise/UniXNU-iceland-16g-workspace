#!/usr/bin/env python3
"""Build the arm64e iPadOS 27 IcelandSourceStorage archive and its authenticated policy handoff.

Produces build/iceland-source-storage/libIcelandSourceStorage.a (IOBlockStorageDevice +
IcelandUfs + NativeRamBlock + IcelandSourceStorage) and build/iceland-source-storage/root-policies.bin
(VROOTB01 bundle of the signed policy headers). The board defconfig force-loads the archive
through CONFIG_XNU_EXTRA_LD_ARCHIVES; the policy bundle is referenced by [payload] root_policies.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import struct
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def globalize_macho_symbol(obj_path: Path, sym_name: str):
    """Set N_EXT on a Mach-O 64-bit relocatable object symbol and update LC_DYSYMTAB + relocs if present."""
    data = bytearray(obj_path.read_bytes())
    magic, _, _, _, ncmds, _, _, _ = struct.unpack_from('<8I', data, 0)
    assert magic == 0xfeedfacf, f'Not 64-bit Mach-O: {obj_path}'
    off = 32
    symtab_off = dysymtab_off = None
    sections = []
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from('<II', data, off)
        if cmd == 0x19:  # LC_SEGMENT_64
            nsects = struct.unpack_from('<I', data, off + 64)[0]
            sect_off = off + 72
            for _ in range(nsects):
                reloff, nreloc = struct.unpack_from('<II', data, sect_off + 56)
                sections.append((reloff, nreloc))
                sect_off += 80
        elif cmd == 0x02:  # LC_SYMTAB
            symtab_off = off
        elif cmd == 0x0b:  # LC_DYSYMTAB
            dysymtab_off = off
        off += cmdsize
    assert symtab_off is not None, f'No LC_SYMTAB in {obj_path}'
    symoff, nsyms, stroff, strsize = struct.unpack_from('<4I', data, symtab_off + 8)
    target_idx = None
    for i in range(nsyms):
        n_strx, n_type, n_sect, n_desc, n_value = struct.unpack_from('<IBBHQ', data, symoff + i * 16)
        end = data.find(b'\0', stroff + n_strx, stroff + strsize)
        name = data[stroff + n_strx:end].decode('ascii', 'replace')
        if name == sym_name:
            target_idx = i
            data[symoff + i * 16 + 4] = n_type | 0x01  # N_EXT
            break
    if target_idx is None:
        raise SystemExit(f'Symbol {sym_name} not found in {obj_path}')
    if dysymtab_off is not None:
        ilocalsym, nlocalsym, iextdefsym, nextdefsym = struct.unpack_from('<4I', data, dysymtab_off + 8)
        if ilocalsym <= target_idx < ilocalsym + nlocalsym and iextdefsym == ilocalsym + nlocalsym:
            swap_idx = ilocalsym + nlocalsym - 1
            if target_idx != swap_idx:
                a_off = symoff + target_idx * 16
                b_off = symoff + swap_idx * 16
                tmp = bytes(data[a_off:a_off + 16])
                data[a_off:a_off + 16] = data[b_off:b_off + 16]
                data[b_off:b_off + 16] = tmp
                for reloff, nreloc in sections:
                    for r in range(nreloc):
                        ro = reloff + r * 8
                        _, info = struct.unpack_from('<II', data, ro)
                        if (info >> 27) & 1:  # r_extern
                            snum = info & 0xffffff
                            if snum == target_idx:
                                struct.pack_into('<I', data, ro + 4, (info & ~0xffffff) | swap_idx)
                            elif snum == swap_idx:
                                struct.pack_into('<I', data, ro + 4, (info & ~0xffffff) | target_idx)
            struct.pack_into('<4I', data, dysymtab_off + 8, ilocalsym, nlocalsym - 1, iextdefsym - 1, nextdefsym + 1)
    obj_path.write_bytes(data)


def helper(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tree', type=Path, default=Path.cwd())
    parser.add_argument('--device', type=Path, default=Path(os.environ.get('UNIXNU_DEVICE', str(ROOT))))
    parser.add_argument('--policy-dir', type=Path,
                        help='Directory containing OS/ and SystemOS/ signed policies and verification.json')
    parser.add_argument('--check-inputs', action='store_true', help='Validate policy and source inputs without compiling')
    args = parser.parse_args()

    tree = args.tree.resolve()
    device = args.device.resolve()
    env_device = Path(os.environ['UNIXNU_DEVICE']).resolve() if os.environ.get('UNIXNU_DEVICE') else None
    storage = (tree / 'refer/IOStorageFamily').resolve()
    unixnu = (device.parent / 'UniXNU').resolve()
    unixnu_scripts = tree / 'scripts'
    if not (unixnu_scripts / 'build-sheng-source-drivers.py').is_file():
        unixnu_scripts = unixnu / 'scripts'

    build = helper('source_compile', unixnu_scripts / 'build-sheng-source-drivers.py')
    target = helper('source_target', unixnu_scripts / 'kernel_target.py')

    # The OS profile names the root images ([root]); kernel.py passes them in the environment.
    build_id = os.environ.get('UNIXNU_IPSW_BUILD')
    if not build_id:
        parser.error('UNIXNU_IPSW_BUILD is not set; run through unixnu build kernel')
    if os.environ.get('UNIXNU_XNU_ARCH', 'arm64e') != 'arm64e':
        parser.error('This adapter requires an arm64e iPadOS profile')
    if int(os.environ.get('UNIXNU_IOS_VERSION', '0').split('.')[0]) < 26:
        parser.error('This adapter requires iPadOS 26 or later')

    # Policy resolution: staged verified-root tree first, then the signed headers shipped in the
    # assembled tree / device repository (scripts/policies copied from the device repository).
    policies = args.policy_dir or tree / f'build/verified-root-{build_id}'
    if not args.policy_dir and not policies.is_dir():
        os_profile_env = os.environ.get('UNIXNU_OS_PROFILE')
        os_profile = Path(os_profile_env).parent.name if os_profile_env else None
        candidates = []
        if os_profile:
            for base in (tree, device, env_device):
                if base is not None:
                    cand = base / 'scripts/policies' / os_profile
                    if cand not in candidates and (cand / 'OS/trusted-key.bin').is_file():
                        candidates.append(cand)
        if candidates:
            policies = candidates[0]
        else:
            shipped = sorted(tree.glob(f'scripts/policies/*{build_id}'))
            if not shipped:
                shipped = sorted(p for p in tree.glob(f'scripts/policies/*{build_id}*')
                                 if (p / 'OS/trusted-key.bin').is_file())
            if len(shipped) != 1:
                parser.error(f'no policy directory for {build_id}: pass --policy-dir or ship scripts/policies/*{build_id}')
            policies = shipped[0]
    policies = policies.resolve()

    # With the tables in userdata only the 544-byte signed header goes into the boot image;
    # NativeUfs reads "<window>.vroot" from the root image and vr_open checks it against the header.
    tables_in_userdata = os.environ.get('XNU_SOURCE_STORAGE_TABLES', '') == 'userdata'
    # The App window (the application cryptex) has a policy when its policy directory ships one;
    # the iPadOS 27 fixture ships OS and SystemOS only.
    default_policies = 'OS,SystemOS,App' if (policies / 'App').is_dir() else 'OS,SystemOS'
    selected = [name.strip() for name in
                (os.environ.get('UNIXNU_SOURCE_STORAGE_POLICIES') or os.environ.get('XNU_SOURCE_STORAGE_POLICIES', default_policies)).split(',')
                if name.strip() in ('OS', 'SystemOS', 'App')]
    if not selected:
        parser.error('UNIXNU_SOURCE_STORAGE_POLICIES names no policy')
    manifest_paths = [policies / name / 'manifest.bin' for name in selected]
    key = (policies / f'{selected[0]}/trusted-key.bin').read_bytes()
    if len(key) != 395 or any(key != (policies / f'{name}/trusted-key.bin').read_bytes() for name in selected):
        parser.error('All selected policies must share the same complete explicit owner anchor')
    manifests = []
    expected = {}
    for name, prefix in (('OS', 'UNIXNU_ROOT_OS'), ('SystemOS', 'UNIXNU_ROOT_SYSTEMOS'), ('App', 'UNIXNU_ROOT_APP')):
        digest, identity = os.environ.get(prefix + '_SHA256'), os.environ.get(prefix + '_UUID')
        if name in selected and not (digest and identity):
            parser.error(f'the OS profile has no [root] {name.lower()}_image_sha256 and {name.lower()}_volume_uuid')
        expected[name] = (digest, identity and identity.upper())
    for path in manifest_paths:
        verification = json.loads(path.with_name('verification.json').read_text())
        digest, identity = expected[path.parent.name]
        if (not verification['real_c_signature_and_block_verification'] or
                verification['image_sha256'] != digest or verification['volume_uuid'] != identity or
                verification['trusted_key_sha256'] != hashlib.sha256(key).hexdigest()):
            parser.error(f'{path.parent.name}: require complete verification of the actual {build_id} image')
        header = path.with_name('manifest.header.bin')
        if tables_in_userdata and header.is_file():
            data = header.read_bytes()
            if len(data) != 544 or data[56:88].hex() != digest:
                parser.error(f'{header}: policy header does not describe the selected image')
            manifests.append(data)
        else:
            data = path.read_bytes()
            if len(data) < 544 or data[56:88].hex() != digest:
                parser.error(f'{path}: manifest does not describe the selected image')
            manifests.append(data[:544] if tables_in_userdata else data)
    cursor = 32 + 16 * len(manifests)
    table = bytearray()
    for data in manifests:
        table += struct.pack('<QQ', cursor, len(data))
        cursor += len(data)
    bundle = struct.pack('<8sQQQ', b'VROOTB01', 1, len(manifests), cursor) + table + b''.join(manifests)

    out = tree / 'build/iceland-source-storage'
    out.mkdir(parents=True, exist_ok=True)
    (out / 'root-policies.bin').write_bytes(bundle)

    # Prepare IOStorageFamily public headers + Linux TargetConditionals.h
    headers_inc = out / 'headers/include'
    storage_hdrs = headers_inc / 'IOKit/storage'
    storage_hdrs.mkdir(parents=True, exist_ok=True)
    for h in sorted(storage.glob('*.h')):
        shutil.copyfile(h, storage_hdrs / h.name)
    tc_src = tree / '.cache/fakeroot/usr/include/TargetConditionals.h'
    if not tc_src.is_file():
        tc_src = unixnu_scripts / 'linux/TargetConditionals.h'
    shutil.copyfile(tc_src, headers_inc / 'TargetConditionals.h')

    # iPadOS builds use the iOS TARGET_OS_OSX=0 IOBlockStorageDevice ABI. Do not force
    # the macOS-only doLockUnlockMedia/reportLockability/reportPollRequirements/doDiscard
    # virtual slots into the vtable; they would shift every later slot against 24A446.
    stale_osx = out / 'macos-target.h'
    stale_osx.unlink(missing_ok=True)

    # Patch IOBlockStorageDevice.cpp to register late as "UniXNUBlockStorageDevice" under Apple's IOBlockStorageDevice
    base_cpp = out / 'IOBlockStorageDevice.cpp'
    original = (storage / 'IOBlockStorageDevice.cpp').read_text()
    macro = 'OSDefineMetaClassAndAbstractStructors(IOBlockStorageDevice,IOService)'
    if original.count(macro) != 1:
        raise SystemExit('IOBlockStorageDevice.cpp registration macro mismatch')
    base_cpp.write_text(original.replace(macro, '''
#include <TargetConditionals.h>
#if TARGET_OS_OSX
#error "iPadOS IOStorageFamily ABI requires TARGET_OS_OSX=0"
#endif
extern "C" const OSMetaClass *native_source_storage_parent(void);
extern "C" const uint32_t iceland_expected_ioblockstoragedevice_size = sizeof(IOBlockStorageDevice);
OSDefineMetaClassWithInit(IOBlockStorageDevice, IOService, )
IOBlockStorageDevice::MetaClass::MetaClass()
    : OSMetaClass("UniXNUBlockStorageDevice", native_source_storage_parent(), sizeof(IOBlockStorageDevice)) {}
OSDefineAbstractStructors(IOBlockStorageDevice, IOService)
OSDefineOperatorMethods(IOBlockStorageDevice)
'''))

    obj = tree / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837'
    cpp_rec = json.loads((obj / 'iokit/DEVELOPMENT/IOPlatformExpert.cpo.json').read_text().strip().rstrip(','))

    pkg = device / 'package'
    ramblock_cpp = tree / 'drivers/RamBlock/NativeRamBlock.cpp'
    if not ramblock_cpp.is_file():
        ramblock_cpp = unixnu / 'drivers/RamBlock/NativeRamBlock.cpp'

    includes = [
        '-I', str(headers_inc),
        '-I', str(pkg),
        '-I', str(ramblock_cpp.parent),
        '-I', str(tree / '.cache/xnu-work/osfmk'),
    ]
    flags = ['-Wno-missing-designated-field-initializers', '-Wno-unused-but-set-global']
    for env_key, def_name in (
        ('UNIXNU_ROOT_OS_UUID', 'ICELAND_OS_VOLUME_UUID'),
        ('UNIXNU_ROOT_OS_SHA256', 'ICELAND_OS_IMAGE_SHA256'),
        ('UNIXNU_ROOT_SYSTEMOS_UUID', 'ICELAND_SYSTEMOS_VOLUME_UUID'),
        ('UNIXNU_ROOT_SYSTEMOS_SHA256', 'ICELAND_SYSTEMOS_IMAGE_SHA256'),
    ):
        val = os.environ.get(env_key)
        if val:
            flags.append(f'-D{def_name}="{val}"')

    sources = [
        (base_cpp, True, True),                        # (path, is_late, allow_warnings)
        (pkg / 'IcelandUfs.cpp', True, False),
        (ramblock_cpp, True, False),
        (pkg / 'IcelandSourceStorage.cpp', False, False),
    ]

    if args.check_inputs:
        missing = [str(source) for source in sources if not source.is_file()]
        if missing:
            parser.error('source inputs missing: ' + ', '.join(missing))
        print(f'IcelandSourceStorage inputs - {len(manifests)} policies - {len(sources)} sources - PASS')
        return

    objcopy = shutil.which('llvm-objcopy') or '/opt/unixnu-linux/llvm/bin/llvm-objcopy'
    objects = []
    for src, is_late, allow_warn in sources:
        out_o = out / (src.stem + '.o')
        cmd = build.compile_command(cpp_rec, src, out_o, includes, flags)
        if allow_warn:
            cmd.append('-Wno-error')
        res = subprocess.run(cmd, cwd=cpp_rec['directory'], text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        (out / (src.stem + '.log')).write_text(res.stdout)
        if res.returncode != 0:
            raise SystemExit(f'Compile failed for {src.name}:\n{res.stdout[-6000:]}')
        target.check_object(out_o.read_bytes(), src.name)
        if is_late:
            late_o = out_o.with_suffix('.late.o')
            subprocess.run([
                objcopy,
                '--remove-section=__DATA,__mod_init_func',
                str(out_o), str(late_o),
            ], check=True)
            globalize_macho_symbol(late_o, f'__GLOBAL__sub_I_{src.name}')
            out_o = late_o
        objects.append(out_o)

    archive = out / 'libIcelandSourceStorage.a'
    archive.unlink(missing_ok=True)
    subprocess.run(['xcrun', 'ar', 'rcs', str(archive), *map(str, objects)], check=True)

    # Copy to the standard XNU_NATIVE_UFS archive path consumed by
    # build-xnu-4k-baseline.sh (mirrors the macOS track wiring model).
    sheng_out = tree / 'build/sheng-ufs/libShengUfs.a'
    sheng_out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(archive, sheng_out)
    print(f'SUCCESS IcelandSourceStorage: {archive} ({archive.stat().st_size} B) -> {sheng_out} + root-policies.bin ({len(bundle)} B)')


if __name__ == '__main__':
    main()