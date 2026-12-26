#!/usr/bin/env python3
"""Phase M0 prelink gate: unresolved symbol scan for open-source static libs.

Scans the given archives (default: every *.a under
tree/build/*/*.a) and checks their external undefined symbols against:

  * definitions in the patched XNU objects (tree/build/xnu/ios-obj/** .o/.cpo)
  * definitions in the linked kernel image, when present
  * definitions in all build archives
  * an explicit allowlist (scripts/checks/undef-allowlist.txt)

Both strong and weak undefined symbols must be defined by the patched kernel,
the build archives, or the allowlist: the XNU kext link (ld-classic) refuses
unresolved weak imports as well.  Pseudo symbols ending in .ptrauth are ignored
(clang pointer-auth fixups), and common compiler runtime helpers are allowed
internally.

Duplicate strong definitions across build archives are reported as INFO only
(expected overlaps, e.g. the namespaced and non-namespaced corecrypto archives).

Exit 1 when any strong or weak undefined symbol is missing, or when an archive
cannot be read.
"""
import argparse
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

WS_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WS_ROOT / 'scripts/checks'))
from tracks import track_preset  # noqa: E402

ALLOWLIST = WS_ROOT / 'scripts/checks/undef-allowlist.txt'
COMPILER_HELPERS = {'___chkstk_darwin', '___dso_handle', '__chkstk_darwin'}


def run_nm(args):
    p = subprocess.run(['xcrun', 'nm'] + args, text=True, capture_output=True)
    return p.stdout


def parse_defined(text):
    """Parse `nm -g --defined-only` output into symbol -> set(member)."""
    result = defaultdict(set)
    member = ''
    for line in text.splitlines():
        if not line:
            continue
        if line.endswith(':'):
            member = line.rstrip(':')
            continue
        if line.startswith((' ', '\t')):
            continue
        parts = line.split()
        if len(parts) >= 2:
            name = parts[-1].split('(')[0]
            if name == 'a.out':
                continue
            result[name].add(member)
    return result


def parse_undefined(text):
    """Parse `nm -m -u` output into two dicts: strong, weak (symbol -> set(member))."""
    strong = defaultdict(set)
    weak = defaultdict(set)
    member = ''
    for line in text.splitlines():
        if not line:
            continue
        if line.endswith(':'):
            member = line.rstrip(':')
            continue
        if '(undefined)' not in line:
            continue
        parts = line.split()
        if not parts:
            continue
        name = parts[-1]
        if not name or name.endswith('.ptrauth'):
            continue
        target = weak if 'weak' in line else strong
        target[name].add(member or '?')
    return strong, weak


def is_fat(path):
    try:
        with open(path, 'rb') as f:
            return f.read(4) in (b'\xca\xfe\xba\xbe', b'\xbe\xba\xfe\xca')
    except OSError:
        return False


def nm_arch_args(path):
    return ['-arch', 'arm64e'] if is_fat(path) else []


def load_allowlist(path):
    if not path.is_file():
        return set()
    out = set()
    for line in path.read_text().splitlines():
        line = line.split('#', 1)[0].strip()
        if line:
            out.add(line)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--track', choices=('macos', 'ipados'), default='macos',
                    help='build track whose defaults are used (explicit --out/--tree/--unixnu override)')
    ap.add_argument('--out', type=Path, default=None)
    ap.add_argument('--tree', type=Path, default=None)
    ap.add_argument('--unixnu', type=Path, default=None)
    ap.add_argument('--allowlist', type=Path, default=ALLOWLIST)
    ap.add_argument('archives', nargs='*', help='archives to check (default: all build/*/*.a)')
    args = ap.parse_args()

    preset = track_preset(args.track)
    out_dir = (args.out or preset['out']).resolve()
    tree = (args.tree or preset['out'] / 'tree').resolve()
    unixnu = (args.unixnu or preset['unixnu']).resolve()
    tree_build = tree / 'build'
    allow = load_allowlist(args.allowlist) | COMPILER_HELPERS

    # GPU userland build trees (Mesa/NativeMetal) also contain .a files, but they are
    # macOS dylib inputs and must not be validated against the XNU kernel symbol table.
    def is_kernel_archive(path):
        try:
            rel = path.relative_to(tree_build)
        except ValueError:
            return False
        top = rel.parts[0] if rel.parts else ''
        return not (top.startswith('mesa-') or top.startswith('native-metal-') or top.startswith('adreno-metal-'))
    if args.archives:
        checked = [Path(p).resolve() for p in args.archives]
    else:
        checked = sorted(p.resolve() for p in tree_build.glob('*/*.a') if is_kernel_archive(p))
        # Also include nested static libs (e.g. touch/usb sub-archives if any).
        for p in sorted(tree_build.glob('*/*/*.a')):
            if is_kernel_archive(p) and p.resolve() not in checked:
                checked.append(p.resolve())
    if not checked:
        print(f'FAIL: no static archives found under {tree_build}', file=sys.stderr)
        return 1
    missing_files = [str(p) for p in checked if not p.is_file()]
    if missing_files:
        print('FAIL: missing archives: ' + ', '.join(missing_files), file=sys.stderr)
        return 1

    # All build archives provide symbols for each other (default check set).
    all_archives = sorted(p.resolve() for p in tree_build.glob('**/*.a') if is_kernel_archive(p))
    provided = defaultdict(set)
    defined_by_archive = {}
    for arch in all_archives:
        text = run_nm(['-g', '--defined-only', *nm_arch_args(arch), str(arch)])
        defs = parse_defined(text)
        defined_by_archive[arch] = defs
        for sym, members in defs.items():
            provided[sym].add(str(arch.name))

    # Kernel objects and linked kernel.
    kernel_objs = []
    ios_obj = tree_build / 'xnu/ios-obj'
    if ios_obj.is_dir():
        kernel_objs = [p for p in ios_obj.rglob('*')
                       if p.is_file() and p.suffix in ('.o', '.cpo')]
    kernel_images = []
    for candidate in (
        tree_build / 'xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/mach.development.bcm2837.unstripped.noctf',
        tree_build / 'xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/mach.development.bcm2837.unstripped',
        tree_build / 'xnu/kernel.macho',
    ):
        if candidate.is_file():
            kernel_images.append(candidate)
    kernel_symbol_count = 0
    if kernel_objs:
        # nm accepts many files at once; keep batches under ARG_MAX.
        for i in range(0, len(kernel_objs), 400):
            batch = kernel_objs[i:i + 400]
            text = run_nm(['-g', '--defined-only'] + [str(p) for p in batch])
            defs = parse_defined(text)
            kernel_symbol_count += len(defs)
            for sym in defs:
                provided[sym].add('xnu-objects')
    for image in kernel_images:
        text = run_nm(['-g', '--defined-only', str(image)])
        defs = parse_defined(text)
        kernel_symbol_count += len(defs)
        for sym in defs:
            provided[sym].add(image.name)

    # XNU export alias lists map public symbols to their _external/_from_kext
    # implementation names at kernel link time (e.g. _IOMallocData:
    # _IOMallocData_external). Treat both sides as provided.
    export_dirs = [
        tree / '.cache/xnu-work/config',
        tree / 'config',
        unixnu / 'config',
    ]
    export_alias_count = 0
    for conf_dir in export_dirs:
        if not (conf_dir / 'BSDKernel.exports').is_file():
            continue
        for exp in sorted(conf_dir.glob('*.exports')):
            if '.x86_64' in exp.name:
                continue
            for line in exp.read_text(errors='ignore').splitlines():
                line = line.split('#', 1)[0].strip()
                if not line:
                    continue
                left, _, right = line.partition(':')
                pub = left.strip()
                impl = right.strip()
                if pub:
                    provided[pub].add(f'xnu-export:{exp.name}')
                    export_alias_count += 1
                if impl:
                    provided[impl].add(f'xnu-export:{exp.name}')
        break

    missing = {}
    weak_missing = {}
    duplicate_fail = []
    for arch in checked:
        text = run_nm(['-m', '-u', *nm_arch_args(arch), str(arch)])
        strong, weak = parse_undefined(text)
        for sym, users in sorted(strong.items()):
            if sym in allow:
                continue
            if sym not in provided:
                missing.setdefault(sym, set()).update(users)
        for sym, users in weak.items():
            if sym in allow:
                continue
            if sym not in provided:
                # The XNU kext link (ld-classic) also refuses unresolved
                # weak imports, so treat them as missing unless allowlisted.
                weak_missing.setdefault(sym, set()).update(users)
        # Duplicate strong definitions among checked archives.
        for sym, members in sorted(defined_by_archive.get(arch, {}).items()):
            owners = provided.get(sym, set())
            if len(owners) > 1 and arch.name in owners:
                # Only report when at least two checked archives define it.
                other_checked = [a for a in checked if sym in defined_by_archive.get(a, {})]
                if len(other_checked) > 1:
                    duplicate_fail.append((sym, sorted(a.name for a in other_checked)))

    for sym in sorted(missing):
        users = sorted({Path(u.split('(')[0].split(':')[0]).name for u in missing[sym]})
        print(f'MISSING {sym}  used by {", ".join(users)[:180]}')
    for sym in sorted(weak_missing):
        users = sorted({Path(u.split('(')[0].split(':')[0]).name for u in weak_missing[sym]})
        print(f'MISSING-WEAK {sym}  used by {", ".join(users)[:180]}')
    duplicate_count = len(set((s, tuple(o)) for s, o in duplicate_fail))
    for sym, owners in sorted(set((s, tuple(o)) for s, o in duplicate_fail))[:10]:
        print(f'INFO duplicate {sym}  defined by {", ".join(owners)}')
    print(f'undef-check: {len(checked)} archives, {kernel_symbol_count} kernel symbols, '
          f'{export_alias_count} export aliases, {len(provided)} provided symbols, '
          f'{len(missing)} missing strong, {len(weak_missing)} missing weak, '
          f'{duplicate_count} duplicate notes')
    if missing or weak_missing:
        return 1
    print('undef-check: OK')
    return 0


if __name__ == '__main__':
    sys.exit(main())
