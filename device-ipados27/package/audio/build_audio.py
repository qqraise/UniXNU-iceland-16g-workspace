# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Build helper for OnePlus Pad 3 Pro (OPD2513) SM8850P Audio + ADSP + 6x TFA98xx.

iPadOS 27 (24A446) adaptation of the ed9dc17 upstream helper:
  - ShengAudioService.cpp (macOS-track IOKit audio service) is REPLACED by the
    NativeIOA2Audio route (PLAN 7.2 首选路线): build-native-ioa2-audio.py with
    abi ios27-24A446 (NOT fuxi's v57ap variant). The script compiles
    NativeIOA2Core.o + IOAudio2Bindings.o into libNativeIOA2Audio.a and emits
    NativeIOA2Audio.late.o; all three objects join the kernel archive. The
    archive script provides inert strong stubs for the four ShengAudioService
    symbols the probe references natively (native_audio_service[8] /
    native_audio_clock[4] / sheng_audio_service_start /
    __GLOBAL__sub_I_ShengAudioService.cpp), so the probe stays linkable while
    its macOS-HAL publish step (IcelandAudioProbe.cpp:1118-1127) is inert.
  - Hardware low-level sources are kept unchanged, with the upstream's exact
    C/C++ split: GeniI2c/QcomSmem/QcomGlink/QcomSmp2p/QcomQmp/QcomRpmh/
    FatVolume/QcomMdt/ShengGpr/ShengAudioReach/IcelandTfa98xx compile as C
    (plain objects, NO make_late — upstream does not late-ify them);
    IcelandAdspFirmware.c keeps its BSD kern_exec.o.json recipe;
    IcelandAdspProbe/IcelandMicHw/IcelandAudioProbe compile as C++ (plain
    objects, no meta classes — verified 0 OSDefineMetaClass hits).
  - UniXNU-sheng package path resolves against the ipados27 workspace layout
    (checkouts-ipados27/UniXNU-sheng/package via pkg.parents[1]).
"""
import json
import os
import subprocess
from pathlib import Path


def build_audio_objects(
    *,
    tree: Path,
    pkg: Path,
    out: Path,
    objcopy: str,
    compile_c,
    compile_cpp,
    make_late,
    require,
    run,
):
    audio_dir = pkg / 'audio'
    audio_out = out / 'audio'
    audio_out.mkdir(parents=True, exist_ok=True)
    sheng_pkg = pkg.parents[1] / 'UniXNU-sheng' / 'package'
    require((sheng_pkg / 'GeniI2c.c').is_file(), f'Missing {sheng_pkg / "GeniI2c.c"}')
    ioa2_root = pkg.parents[1] / 'UniXNU' / 'drivers' / 'NativeIOA2Audio'

    inc_flags = ('-I', str(audio_dir), '-I', str(sheng_pkg), '-I', str(ioa2_root / 'include'))
    c_sources = [
        (sheng_pkg / 'GeniI2c.c', 'GeniI2c.o'),
        (sheng_pkg / 'QcomSmem.c', 'QcomSmem.o'),
        (sheng_pkg / 'QcomGlink.c', 'QcomGlink.o'),
        (sheng_pkg / 'QcomSmp2p.c', 'QcomSmp2p.o'),
        (sheng_pkg / 'QcomQmp.c', 'QcomQmp.o'),
        (sheng_pkg / 'QcomRpmh.c', 'QcomRpmh.o'),
        (sheng_pkg / 'FatVolume.c', 'FatVolume.o'),
        (sheng_pkg / 'QcomMdt.c', 'QcomMdt.o'),
        (sheng_pkg / 'ShengGpr.c', 'ShengGpr.o'),
        (sheng_pkg / 'ShengAudioReach.c', 'ShengAudioReach.o'),
        (audio_dir / 'IcelandTfa98xx.c', 'IcelandTfa98xx.o'),
    ]
    objects = []
    for src, obj in c_sources:
        obj_path = audio_out / obj
        compile_c(src, obj_path, inc_flags)
        objects.append(obj_path)

    # IcelandAdspFirmware.c uses BSD VFS (vnode_open/vn_rdwr) -> compile with
    # XNU's BSD recipe (upstream-identical argv rewrite).
    fw_src = audio_dir / 'IcelandAdspFirmware.c'
    require(fw_src.is_file(), f'Missing {fw_src}')
    fw_o = audio_out / 'IcelandAdspFirmware.o'
    bsd_recipe = tree / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/bsd/DEVELOPMENT/kern_exec.o.json'
    require(bsd_recipe.is_file(), f'Missing BSD recipe: {bsd_recipe}')
    bsd_rec = json.loads(bsd_recipe.read_text().strip().rstrip(','))
    cmd, argv, i = [], bsd_rec['arguments'], 0
    while i < len(argv):
        val = argv[i]
        if val == bsd_rec['file']:
            cmd.append(str(fw_src))
        elif val == '-o':
            cmd += ['-o', str(fw_o)]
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
    cmd += ['-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter', '-Wno-sign-compare',
            '-Wno-unused-but-set-global', *inc_flags]
    run(cmd, cwd=bsd_rec['directory'])
    objects.append(fw_o)

    # NativeIOA2Audio route (PLAN 7.2 首选路线): upstream build script with the
    # plain ios27-24A446 ABI. Explicit env so the target arch/version are pinned
    # regardless of the caller's environment (the script requires ARCH=arm64e).
    # Recipe: IOPlatformExpert.cpo.json from the assembled tree.
    ioa2_script = pkg.parents[1] / 'UniXNU' / 'scripts' / 'build-native-ioa2-audio.py'
    require(ioa2_script.is_file(), f'Missing {ioa2_script}')
    ioa2_out = audio_out / 'native-ioa2-audio'
    recipe = tree / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/iokit/DEVELOPMENT/IOPlatformExpert.cpo.json'
    require(recipe.is_file(), f'Missing IOPlatformExpert compile recipe: {recipe}')
    ioa2_env = dict(os.environ)
    ioa2_env['UNIXNU_XNU_ARCH'] = 'arm64e'
    ioa2_env['UNIXNU_IOS_VERSION'] = '27.0'
    subprocess.run(['python3', str(ioa2_script),
                    '--source', str(ioa2_root),
                    '--out', str(ioa2_out),
                    '--recipe', str(recipe),
                    '--abi', 'ios27-24A446'],
                   env=ioa2_env, check=True)
    for name in ('NativeIOA2Core.o', 'IOAudio2Bindings.o', 'NativeIOA2Audio.late.o'):
        require((ioa2_out / name).is_file(), f'Missing ioa2 output {name}')
        objects.append(ioa2_out / name)

    cpp_sources = [
        (audio_dir / 'IcelandAdspProbe.cpp', 'IcelandAdspProbe.o'),
        (audio_dir / 'IcelandMicHw.cpp', 'IcelandMicHw.o'),
        (audio_dir / 'IcelandAudioProbe.cpp', 'IcelandAudioProbe.o'),
    ]
    for src, obj in cpp_sources:
        obj_path = audio_out / obj
        compile_cpp(src, obj_path, inc_flags)
        objects.append(obj_path)

    print(f'SUCCESS IcelandAudio+ADSP+6xTFA98xx+NativeIOA2Audio (24A446): {len(objects)} objects')
    return objects