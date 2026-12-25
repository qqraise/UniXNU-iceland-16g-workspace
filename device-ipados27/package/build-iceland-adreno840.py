#!/usr/bin/env python3
"""Build pure UniXNU Adreno 840 (SM8850P) kernel GPU driver archive for OPD2513 iPadOS 27.0.1 (24A446, arm64e).

Produces build/adreno740/libAdreno740.a consumed by build-xnu-4k-baseline.sh when CONFIG_XNU_NATIVE_ADRENO=y.
Uses ONLY clean upstream UniXNU kits (ArmSmmu4K, AdrenoFirmware, AdrenoPM4), drivers/Adreno740 core,
staged AGXAccelerator bound against IOGraphicsFamily IOAcceleratorES (24A446), A8XX register overrides,
and verified OPD2513 gen80200 firmware blobs.
"""
import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

DEVICE_DEFAULT = Path(__file__).resolve().parents[1]

EXPECTED_FIRMWARE = {
    'iceland_gmu_firmware': ('gen80200_gmu.bin', '259c6a9f3b59333da4d99a966dc313853b571989b35022464ceb38e9aaef4e8c'),
    'iceland_sqe_firmware': ('gen80200_sqe.fw', '1f1c7bae8050a9910902ec42b3d741ff3a68bc21114dea966a502ade2a9b606d'),
    'iceland_aqe_firmware': ('gen80200_aqe.fw', 'ed7916ca84e663d63fa94b0d40cc8c222e362e6cff860c539a8cca30d3721b68'),
    'iceland_zap_firmware': ('gen80200_zap.mbn', '752d1e45a472b648a7cf20945dbb75b2ea38ed249b2f40f5e5c3f4adf06cbb7e'),
}


def require(cond, msg):
    if not cond:
        raise SystemExit(f'FATAL: {msg}')


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(cmd, **kw):
    res = subprocess.run([str(x) for x in cmd], text=True,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **kw)
    if res.returncode != 0:
        raise SystemExit(f'Command failed ({res.returncode}): {cmd}\n{res.stdout[-5000:]}')
    return res.stdout


def globalize_macho_symbol(obj_path: Path, sym_name: str):
    data = bytearray(obj_path.read_bytes())
    magic, _, _, _, ncmds, _, _, _ = struct.unpack_from('<8I', data, 0)
    require(magic == 0xfeedfacf, f'Not 64-bit Mach-O: {obj_path}')
    off = 32
    symtab_off = dysymtab_off = None
    sections = []
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from('<II', data, off)
        if cmd == 0x19:
            nsects = struct.unpack_from('<I', data, off + 64)[0]
            sect_off = off + 72
            for _ in range(nsects):
                reloff, nreloc = struct.unpack_from('<II', data, sect_off + 56)
                sections.append((reloff, nreloc))
                sect_off += 80
        elif cmd == 0x02:
            symtab_off = off
        elif cmd == 0x0b:
            dysymtab_off = off
        off += cmdsize
    require(symtab_off is not None, f'No LC_SYMTAB in {obj_path}')
    symoff, nsyms, stroff, strsize = struct.unpack_from('<4I', data, symtab_off + 8)
    target_idx = None
    for i in range(nsyms):
        n_strx, n_type, _, _, _ = struct.unpack_from('<IBBHQ', data, symoff + i * 16)
        end = data.find(b'\0', stroff + n_strx, stroff + strsize)
        name = data[stroff + n_strx:end].decode('ascii', 'replace')
        if name == sym_name:
            target_idx = i
            data[symoff + i * 16 + 4] = n_type | 0x01
            break
    require(target_idx is not None, f'Symbol {sym_name} not found in {obj_path}')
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
                        if (info >> 27) & 1:
                            snum = info & 0xffffff
                            if snum == target_idx:
                                struct.pack_into('<I', data, ro + 4, (info & ~0xffffff) | swap_idx)
                            elif snum == swap_idx:
                                struct.pack_into('<I', data, ro + 4, (info & ~0xffffff) | target_idx)
            struct.pack_into('<4I', data, dysymtab_off + 8, ilocalsym, nlocalsym - 1, iextdefsym - 1, nextdefsym + 1)
    obj_path.write_bytes(data)


def make_late(objcopy: str, src_o: Path, late_o: Path, src_filename: str):
    run([objcopy, '--remove-section=__DATA,__mod_init_func', str(src_o), str(late_o)])
    globalize_macho_symbol(late_o, f'__GLOBAL__sub_I_{src_filename}')


def macho(data: bytes):
    magic, cpu, _, _, count = struct.unpack_from('<5I', data)
    require(magic == 0xfeedfacf and cpu == 0x100000c, 'arm64 Mach-O object expected')
    commands, segments, offset = [], [], 32
    for _ in range(count):
        command, size = struct.unpack_from('<2I', data, offset)
        commands.append((command, offset, size))
        if command == 0x19:
            nsects = struct.unpack_from('<I', data, offset + 64)[0]
            sections = []
            for i in range(nsects):
                at = offset + 72 + 80 * i
                va, length, fileoff = struct.unpack_from('<QQI', data, at + 32)
                sections.append({'name': data[at:at + 16].rstrip(b'\0').decode(),
                                 'va': va, 'size': length, 'fileoff': fileoff, 'command_offset': at})
            segments.append({'sections': sections})
        offset += size
    return {'commands': commands, 'segments': segments}


def object_symbols(data: bytes):
    st = next(p for c, p, _ in macho(data)['commands'] if c == 2)
    sy, count, strings, _ = struct.unpack_from('<4I', data, st + 8)
    found = []
    for i in range(count):
        ix, kind, _, _, va = struct.unpack_from('<IBBHQ', data, sy + i * 16)
        found.append((data[strings + ix:data.index(b'\0', strings + ix)].decode(), va, kind))
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tree', type=Path, default=Path.cwd())
    parser.add_argument('--device', type=Path, default=Path(os.environ.get('UNIXNU_DEVICE', str(DEVICE_DEFAULT))))
    args = parser.parse_args()

    tree = args.tree.resolve()
    device = args.device.resolve()
    unixnu = (device.parent / 'UniXNU').resolve()
    a840_dir = device / 'package/adreno840'

    def locate(rel: str) -> Path:
        p = tree / rel
        return p if p.exists() else (unixnu / rel)

    adreno_dir = locate('drivers/Adreno740')
    metal_dir = locate('drivers/AdrenoMetal')
    smmu_dir = locate('kits/ArmSmmu4K')
    fw_kit_dir = locate('kits/AdrenoFirmware')
    pm4_dir = locate('kits/AdrenoPM4')
    default_fw_dir = device.parents[1] / 'inputs/gpu-fw'
    fw_dir = Path(os.environ.get('ICELAND_GPU_FW_DIR', str(default_fw_dir)))

    out = tree / 'build/adreno740'
    objs_dir = out / 'objs'
    objs_dir.mkdir(parents=True, exist_ok=True)

    objcopy = shutil.which('llvm-objcopy')
    if not objcopy:
        # /opt/unixnu-linux fallback is broken on macOS; prefer Homebrew LLVM.
        for cand in ('/opt/homebrew/opt/llvm/bin/llvm-objcopy',
                     '/opt/homebrew/opt/llvm@18/bin/llvm-objcopy'):
            if Path(cand).is_file():
                objcopy = cand
                break
    if not objcopy:
        try:
            prefix = run(['brew', '--prefix', 'llvm']).strip()
            cand = f'{prefix}/bin/llvm-objcopy'
            if Path(cand).is_file():
                objcopy = cand
        except SystemExit:
            pass
    require(objcopy, 'llvm-objcopy not found (checked PATH, /opt/homebrew/opt/llvm)')
    recipe_path = tree / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/iokit/DEVELOPMENT/IOPlatformExpert.cpo.json'
    rec = json.loads(recipe_path.read_text().strip().rstrip(','))

    clang_bin = rec['arguments'][0]
    asm_base = [clang_bin]
    for idx, tok in enumerate(rec['arguments']):
        if tok in ('-target', '-isysroot', '-arch') and idx + 1 < len(rec['arguments']):
            asm_base += [tok, rec['arguments'][idx + 1]]
        elif tok.startswith('--target='):
            asm_base.append(tok)

    common_includes = (
        '-I', str(a840_dir),
        '-I', str(adreno_dir),
        '-I', str(smmu_dir),
        '-I', str(fw_kit_dir),
        '-I', str(pm4_dir),
        '-I', str(metal_dir),
        '-I', str(tree / '.cache/xnu-work/osfmk'),
    )

    def compile_cpp(src: Path, dst: Path, extra=()):
        cmd, argv, i = [], rec['arguments'], 0
        while i < len(argv):
            val = argv[i]
            if val == rec['file']:
                cmd.append(str(src))
            elif val == '-o':
                cmd += ['-o', str(dst)]
                i += 1
            elif val in ('-MF', '-MT', '-MQ', '-MJ'):
                i += 1
            elif val in ('-MD', '-MMD', '-MP'):
                pass
            elif val == '-Xclang' and argv[i + 1].startswith('-W'):
                i += 1
            elif not val.startswith('-W'):
                cmd.append(val)
            i += 1
        cmd += ['-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter', '-Wno-unnecessary-virtual-specifier',
                '-Wno-c99-designator', '-Wno-reorder-init-list', '-Wno-deprecated-enum-enum-conversion',
                '-Wno-missing-designated-field-initializers', '-Wno-unused-but-set-global', '-Wno-overloaded-virtual',
                *common_includes, *extra]
        run(cmd, cwd=rec['directory'])

    def compile_c(src: Path, dst: Path, extra=()):
        cmd, argv, i = [], rec['arguments'], 0
        while i < len(argv):
            val = argv[i]
            if val == rec['file']:
                cmd += ['-x', 'c', str(src)]
            elif val == '-o':
                cmd += ['-o', str(dst)]
                i += 1
            elif val in ('-MF', '-MT', '-MQ', '-MJ', '-x'):
                i += 1
            elif val == '-mllvm' and i + 1 < len(argv) and 'global-dtor' in argv[i + 1]:
                i += 1
            # -mkernel is deliberately NOT dropped here: it selects the kernel PAC
            # calling convention (indirect calls authenticate via x17 -> typed
            # blraa). Dropping it makes clang fall back to the user-space convention
            # (blraaz, discriminator 0), which the PAC gate rejects and would
            # mis-authenticate in-kernel indirect calls at runtime.
            elif val in ('-xc++', '--driver-mode=g++', '-MD', '-MMD', '-MP', '-fno-rtti', '-fno-exceptions',
                         '-fapple-kext', '-fno-use-cxa-atexit', '-fsized-deallocation',
                         '-fc++-static-destructors=none') or val.startswith('-std=') or val.startswith('-stdlib='):
                pass
            elif val == '-Xclang' and (argv[i + 1].startswith('-W') or 'c++' in argv[i + 1]):
                i += 1
            elif val.startswith('-fsanitize'):
                # iPadOS 27 kernel recipes carry KASAN/UBSAN instrumentation
                # (-fsanitize=..., -fsanitize-minimal-runtime, -fsanitize-ignorelist=...).
                # Apple clang rejects -fsanitize-minimal-runtime in forced C mode, and -Werror
                # promotes that warning to an error. The macOS baseline recipes carried no
                # sanitize flags, so dropping them here reproduces the baseline's effective
                # command line for these standalone archive objects.
                if val == '-fsanitize-ignorelist':
                    i += 1
            elif not val.startswith('-W'):
                cmd.append(val)
            i += 1
        cmd += ['-std=gnu11', '-ffreestanding', '-fno-builtin', '-Wall', '-Wextra', '-Werror',
                '-Wno-unused-parameter', '-Wno-unused-command-line-argument', *common_includes, *extra]
        run(cmd, cwd=rec['directory'])

    def assemble(src_s: Path, dst_o: Path):
        run([*asm_base, '-c', str(src_s), '-o', str(dst_o)])

    objects = []

    # 1. Embed verified OPD2513 gen80200 GPU firmware blobs.
    # ICELAND_GPU_FW_OPTIONAL=1 (used only by the pure open-source M0 gate)
    # substitutes zero-size fallback symbols when proprietary firmware is
    # absent or mismatched; the GPU probe then stays inert. Strict builds keep
    # the SHA-256 gate and refuse bad blobs.
    fw_optional = os.environ.get('ICELAND_GPU_FW_OPTIONAL') == '1'
    fw_missing = []
    fw_asm = ['\t.section __DATA,__const\n']
    for sym, (fname, expected_sha) in EXPECTED_FIRMWARE.items():
        fpath = fw_dir / fname
        reason = None
        if not fpath.is_file():
            reason = f'Missing GPU firmware: {fpath}'
        else:
            actual = sha(fpath)
            if actual != expected_sha:
                reason = f'SHA-256 mismatch for {fname}: got {actual}, want {expected_sha}'
        if reason is not None:
            if not fw_optional:
                raise SystemExit(f'FATAL: {reason}')
            fw_missing.append(reason)
            fw_asm.append(
                f'\t.p2align 4\n'
                f'\t.globl _{sym}\n'
                f'_{sym}:\n'
                f'\t.byte 0\n'
                f'\t.p2align 3\n'
                f'\t.globl _{sym}_size\n'
                f'_{sym}_size:\n'
                f'\t.quad 0\n'
            )
            continue
        size = fpath.stat().st_size
        fw_asm.append(
            f'\t.p2align 4\n'
            f'\t.globl _{sym}\n'
            f'_{sym}:\n'
            f'\t.incbin "{fpath}"\n'
            f'\t.p2align 3\n'
            f'\t.globl _{sym}_size\n'
            f'_{sym}_size:\n'
            f'\t.quad {size}\n'
        )
    if fw_missing:
        print(f'WARNING: GPU firmware not embedded ({len(fw_missing)}/4 missing or mismatched; '
              f'open-source gate mode, GPU probe inert): ' + '; '.join(fw_missing), file=sys.stderr)
    fw_s = objs_dir / 'iceland_gpu_firmware.S'
    fw_o = objs_dir / 'iceland_gpu_firmware.o'
    fw_s.write_text(''.join(fw_asm))
    assemble(fw_s, fw_o)
    objects.append(fw_o)

    # 2. Compile upstream UniXNU C kits (ArmSmmu4K, AdrenoFirmware, AdrenoPM4)
    c_sources = [
        smmu_dir / 'ArmSmmu4K.c',
        smmu_dir / 'ArmSmmu4KAudit.c',
        smmu_dir / 'ArmSmmu4KContext.c',
        smmu_dir / 'ArmSmmu4KLive.c',
        smmu_dir / 'ArmSmmu4KMmio.c',
        smmu_dir / 'ArmSmmu4KProgram.c',
        smmu_dir / 'ArmSmmu4KStreams.c',
        smmu_dir / 'ArmSmmu4KTableMemory.c',
        fw_kit_dir / 'AdrenoFirmware.c',
        fw_kit_dir / 'AdrenoHfi.c',
        pm4_dir / 'AdrenoPM4.c',
        a840_dir / 'IcelandCmdDb.c',
        a840_dir / 'IcelandGmu.c',
        a840_dir / 'IcelandHfi.c',
    ]
    for src in c_sources:
        dst = objs_dir / (src.stem + '.o')
        compile_c(src, dst)
        objects.append(dst)

    # 3. Compile upstream UniXNU Adreno740 runtime + A8XX overrides + IcelandGpuPower
    cpp_sources = [
        adreno_dir / 'NativeAdrenoCpu.cpp',
        adreno_dir / 'NativeAdrenoGmuContext.cpp',
        adreno_dir / 'NativeAdrenoGmuMemory.cpp',
        adreno_dir / 'NativeAdrenoMemory.cpp',
        adreno_dir / 'NativeAdrenoPool.cpp',
        adreno_dir / 'NativeAdrenoSmmuContext.cpp',
        adreno_dir / 'NativeAdrenoSmmuMemory.cpp',
        adreno_dir / 'NativeAdrenoVm.cpp',
        adreno_dir / 'NativeAdrenoSubmit.cpp',
        adreno_dir / 'NativeAdrenoPreempt.cpp',
        adreno_dir / 'NativeAdrenoUserClient.cpp',
        adreno_dir / 'NativeAdrenoPublish.cpp',
        a840_dir / 'NativeAdrenoGpuContext.cpp',
        a840_dir / 'NativeAdrenoCpInit.cpp',
        a840_dir / 'NativeAdrenoIrq.cpp',
        a840_dir / 'NativeAdrenoTimer.cpp',
        a840_dir / 'NativeAdrenoRing.cpp',
        a840_dir / 'IcelandGpuPower.cpp',
    ]
    # 3a. IcelandGpuPower.cpp carries a `return 0` fallback definition of
    # native_pmap_user_mappings for kernels that lack the hook. The 24A446 XNU tree
    # DOES provide the real hook (zzzz-sheng-ipados27-bringup.patch adds it to
    # osfmk/arm/pmap/pmap.c), so the fallback would collide as a duplicate strong
    # definition at kernel link (phase3-build3). Strip it from a build-time copy; the
    # real consumer (NativeAdrenoMemory.cpp:627, weak_import + null guard at :654)
    # then binds the XNU implementation instead of the inert fallback.
    pmap_fallback = 'unsigned int native_pmap_user_mappings(uint32_t, void **, uint64_t *, char *) { return 0; }'
    gp_src = a840_dir / 'IcelandGpuPower.cpp'
    gp_text = gp_src.read_text()
    require(pmap_fallback in gp_text,
            'IcelandGpuPower.cpp: native_pmap_user_mappings fallback line not found (upstream source changed?)')
    gp_patched = objs_dir / 'IcelandGpuPower.cpp'
    gp_patched.write_text(gp_text.replace(pmap_fallback,
        '/* native_pmap_user_mappings: real provider is XNU osfmk/arm/pmap/pmap.c '
        '(zzzz-sheng bringup patch); fallback stripped to avoid a duplicate strong definition. */', 1))

    for src in cpp_sources:
        dst = objs_dir / (src.stem + '.o')
        extra = ('-include', str(a840_dir / 'NativeAdrenoGpuContext.h')) if src.name == 'NativeAdrenoPublish.cpp' else ()
        compile_cpp(gp_patched if src.name == 'IcelandGpuPower.cpp' else src, dst, extra)
        objects.append(dst)

    # 3b. Non-weak fallback stubs for hooks whose real providers are not in this
    # archive set. IcelandGpuPower.cpp / NativeAdrenoPublish.cpp guard these with
    # weak_import + &sym!=nullptr, but the static arm64e kernel link resolves
    # $auth_ptr$ia$ imports only against definitions present at link time, so each
    # needs a strong definition. Every stub reproduces the consumer's own
    # absent-provider fallback (or the sheng KERN_NOT_SUPPORTED precedent), so the
    # GPU power/thermal logic behaves exactly as if the provider were missing.
    # Remove each stub as its real provider is compiled into the kernel.
    # Phase 4 (phase4-r3): the four power/thermal stubs (iceland_soc_max_temp_deci,
    # iceland_battery_temp_deci, iceland_gpu_activity_notify, iceland_pm_lpm) are
    # REMOVED — the real providers power/IcelandBatteryProbe.cpp (:1741),
    # power/IcelandCpuFreqProbe.cpp (:669/:741) and power/IcelandThermalLevel.cpp
    # (:46) are now compiled by the ipados27 display archive into
    # libNativeLegacyDisplay.late.a (force-loaded into the same kernel link), so
    # the weak_import + &sym guards in IcelandGpuPower.cpp (:915-918, uses
    # :1065-1106) resolve against them; keeping the stubs caused 4 duplicate-symbol
    # link errors (phase4-r3). weak_import does NOT auto-resolve on a static
    # arm64e link — the strong defs are what satisfies the guards.
    stub_src = objs_dir / 'IcelandAdrenoStubs.c'
    stub_src.write_text('''/* SPDX-License-Identifier: BSD-2-Clause-Patent */
#include <stdint.h>

/* power/thermal telemetry stubs REMOVED (phase4-r3 duplicate symbols): the real
 * providers power/IcelandBatteryProbe.cpp, power/IcelandCpuFreqProbe.cpp and
 * power/IcelandThermalLevel.cpp are compiled by the ipados27 display archive
 * (libNativeLegacyDisplay.late.a, force-loaded into the same kernel link); the
 * weak_import + &sym guards in IcelandGpuPower.cpp resolve against them. */

/* Real provider: XNU patch gpupool-device-pager-close (macOS only; the ipados27
 * patch series does not carry it). KERN_NOT_SUPPORTED (46) keeps the pool view
 * untracked in NativeAdrenoPublish.cpp, matching the sheng
 * LegacyDisplaySupport27.c precedent. */
int iokit_physical_descriptor_close_notify(void *md, void (*handler)(void *), void *ctx) {
    (void)md; (void)handler; (void)ctx;
    return 46; /* KERN_NOT_SUPPORTED */
}
''')
    stub_obj = objs_dir / 'IcelandAdrenoStubs.o'
    compile_c(stub_src, stub_obj)
    objects.append(stub_obj)

    # 4. Build staged AGXAccelerator against iPadOS 27.0.1 (24A446) IOGraphicsFamily IOAcceleratorES ABI
    plan_path = tree / 'scripts/data/ioaccelerator-base-abi-24A446.json'
    require(plan_path.is_file(), f'Missing IOAccelerator ABI plan: {plan_path}')
    plan = json.loads(plan_path.read_text())
    require(not plan['operational_overrides'] and plan['instance_bytes'] == 136 and plan['virtual_entries'] == 168,
            'Unexpected iPadOS 27.0.1 IOAcceleratorES base ABI')
    acc_src = adreno_dir / 'NativeAdrenoAccelerator.cpp'
    acc_obj = objs_dir / 'NativeAdrenoAccelerator.o'
    acc_late = objs_dir / 'NativeAdrenoAccelerator.late.o'
    compile_cpp(acc_src, acc_obj)
    raw = acc_obj.read_bytes()
    syms = object_symbols(raw)
    mangled = '15IOAcceleratorES'
    bindings = {
        f'__ZN{mangled}C2EPK11OSMetaClass': int(plan['protected_compatible_constructor_aliases'][0], 16),
        f'__ZN{mangled}D2Ev': int(plan['nondeleting_destructor'], 16),
        f'__ZN{mangled}10gMetaClassE': int(plan['metaclass'], 16),
    }
    undefined = {n for n, _, k in syms if k == 1 and mangled in n}
    extra = undefined - set(bindings)
    require(not extra and (undefined & set(bindings)), f'Unexpected IOAccelerator imports: {sorted(extra)}')
    slide = int(plan['collection_slide'], 16)
    text, addrs = '.text\n.p2align 2\n', ''
    for name, addr in sorted(bindings.items()):
        if name not in undefined:
            continue
        if name.endswith('gMetaClassE'):
            addrs += f'.globl {name}\n.set {name}, {addr + slide:#x}\n'
        else:
            addrs += f'.globl {name}.original\n.set {name}.original, {addr + slide:#x}\n'
            text += f'.globl {name}\n{name}:\n bti c\n b {name}.original\n'
    (objs_dir / 'acc-bindings.S').write_text(text)
    (objs_dir / 'acc-addresses.S').write_text(addrs)
    assemble(objs_dir / 'acc-bindings.S', objs_dir / 'acc-bindings.o')
    assemble(objs_dir / 'acc-addresses.S', objs_dir / 'acc-addresses.o')
    make_late(objcopy, acc_obj, acc_late, 'NativeAdrenoAccelerator.cpp')
    objects += [acc_late, objs_dir / 'acc-bindings.o', objs_dir / 'acc-addresses.o']

    # 5. Archive into build/adreno740/libAdreno740.a
    archive = out / 'libAdreno740.a'
    archive.unlink(missing_ok=True)
    run(['xcrun', 'ar', 'rcs', str(archive), *map(str, objects)])
    print(f'SUCCESS Adreno840 (OPD2513 pure UniXNU): {len(objects)} objects -> {archive} ({archive.stat().st_size} B)' + (f' [firmware-stub={len(fw_missing)}/4]' if fw_missing else ''))


if __name__ == '__main__':
    main()
