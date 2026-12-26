#!/usr/bin/env python3
"""Build arm64e iPadOS 27.0.1 (24A446) NativeLegacyDisplay + AppleKeyStoreState archive on Linux.

Phase 1 (minimal bootable loop): produces build/native-legacy-display/libNativeLegacyDisplay.late.a
and build-report.json consumed by build-xnu-4k-baseline.sh when CONFIG_XNU_NATIVE_LEGACY_DISPLAY=1.

Phase 3 (display bring-up): the same archive also carries IcelandDpuDirect.o (DPU direct-out
engine, boot-arg dpu-direct=1), IcelandBacklight.late.o (dual KTZ8869 backlight, boot-arg
backlight=1) and dp/IcelandDp.o (DisplayPort link driver, boot-args icedp*), all inert until
their hardware path runs. The backlight probe call site lives in build-iceland-touch-24A446.py's
generated iceland_power_probe dispatcher (IcelandPlatformPower.cpp is not compiled here).

Backend source: tree/drivers/GopFramebuffer/NativeLegacyDisplay.cpp compiled in place, as-is —
no power-word patching (the upstream pin already carries the 24A446 request word
{1,0,0,1,1,{}} at announcePoweredByFirmware; the macOS-only {0,1,0,1,1,{}} variant is not applied).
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
    """Set N_EXT on a Mach-O 64-bit relocatable object symbol and update LC_DYSYMTAB + relocs."""
    data = bytearray(obj_path.read_bytes())
    magic, _, _, _, ncmds, _, _, _ = struct.unpack_from('<8I', data, 0)
    require(magic == 0xfeedfacf, f'Not 64-bit Mach-O: {obj_path}')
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


def discriminator(name: str) -> int:
    """clang ptrauth_string_discriminator: SipHash-2-4 with Apple fixed key, mod 0xffff + 1."""
    mask = (1 << 64) - 1
    rotl = lambda x, b: ((x << b) | (x >> (64 - b))) & mask  # noqa: E731
    key = bytes([0xb5, 0xd4, 0xc9, 0xeb, 0x79, 0x10, 0x4a, 0x79, 0x6f, 0xec, 0x8b, 0x1b, 0x42, 0x87, 0x81, 0xd4])
    k0, k1 = struct.unpack('<2Q', key)
    v = [0x736f6d6570736575 ^ k0, 0x646f72616e646f6d ^ k1, 0x6c7967656e657261 ^ k0, 0x7465646279746573 ^ k1]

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


def object_vtable(data: bytes, found, name: str, count: int):
    va = next(v for n, v, _ in found if n == name)
    entries = {}
    for segment in macho(data)['segments']:
        for sec in segment['sections']:
            if sec['va'] <= va < sec['va'] + sec['size']:
                ro, rc = struct.unpack_from('<2I', data, sec['command_offset'] + 56)
                for i in range(rc):
                    offset, bits = struct.unpack_from('<2I', data, ro + i * 8)
                    if (bits >> 27) & 1 and ((bits >> 25) & 3) == 3 and (bits >> 28) == 11:
                        entries[sec['va'] + offset] = (found[bits & 0xffffff][0],
                                                       struct.unpack_from('<Q', data, sec['fileoff'] + offset)[0])
    return [entries.get(va + 16 + i * 8) for i in range(count)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tree', type=Path, default=Path.cwd())
    parser.add_argument('--device', type=Path, default=Path(os.environ.get('UNIXNU_DEVICE', str(DEVICE_DEFAULT))))
    args = parser.parse_args()

    tree = args.tree.resolve()
    device = args.device.resolve()
    pkg = device / 'package'
    out = tree / 'build/native-legacy-display'
    out.mkdir(parents=True, exist_ok=True)

    objcopy = shutil.which('llvm-objcopy')
    if not objcopy:
        for cand in ('/opt/homebrew/opt/llvm/bin/llvm-objcopy',
                     '/opt/homebrew/opt/llvm@18/bin/llvm-objcopy'):
            if Path(cand).is_file():
                objcopy = cand
                break
    if not objcopy:
        try:
            prefix = subprocess.check_output(['brew', '--prefix', 'llvm'], text=True).strip()
            if Path(f'{prefix}/bin/llvm-objcopy').is_file():
                objcopy = f'{prefix}/bin/llvm-objcopy'
        except (OSError, subprocess.CalledProcessError):
            pass
    if not objcopy:
        raise SystemExit('FATAL: llvm-objcopy not found (PATH, /opt/homebrew/opt/llvm, brew --prefix)')
    recipe_path = tree / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/iokit/DEVELOPMENT/IOPlatformExpert.cpo.json'
    c_recipe_path = tree / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/osfmk/DEVELOPMENT/startup.o.json'
    bsd_recipe_path = tree / 'build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837/bsd/DEVELOPMENT/kern_exec.o.json'
    rec = json.loads(recipe_path.read_text().strip().rstrip(','))
    c_rec = json.loads(c_recipe_path.read_text().strip().rstrip(','))
    bsd_rec = json.loads(bsd_recipe_path.read_text().strip().rstrip(','))

    # Extract compiler, target triple, and sysroot directly from the XNU kernel recipe (works on Linux!)
    clang_bin = rec['arguments'][0]
    sdk = ''
    triple = ''
    asm_base = [clang_bin]
    for idx, tok in enumerate(rec['arguments']):
        if tok in ('-target', '-isysroot', '-arch') and idx + 1 < len(rec['arguments']):
            asm_base += [tok, rec['arguments'][idx + 1]]
            if tok == '-isysroot':
                sdk = rec['arguments'][idx + 1]
            elif tok == '-target':
                triple = rec['arguments'][idx + 1]
        elif tok.startswith('--target='):
            asm_base.append(tok)
            triple = tok.split('=', 1)[1]

    def compile_c(src: Path, dst: Path, extra=()):
        cmd, argv, i = [], c_rec['arguments'], 0
        while i < len(argv):
            val = argv[i]
            if val == c_rec['file']:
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
        cmd += ['-Oz', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter',
                '-Wno-missing-designated-field-initializers', '-Wno-unused-but-set-global',
                '-I', str(tree / '.cache/xnu-work/osfmk'), *extra]
        run(cmd, cwd=c_rec['directory'])

    def compile_bsd_c(src: Path, dst: Path):
        cmd, argv, i = [], bsd_rec['arguments'], 0
        while i < len(argv):
            val = argv[i]
            if val == bsd_rec['file']:
                cmd.append(str(src))
            elif val == '-o':
                cmd += ['-o', str(dst)]
                i += 1
            elif val in ('-MF', '-MT', '-MQ', '-MJ'):
                i += 1
            elif val in ('-MD', '-MMD', '-MP'):
                pass
            elif val == '-Xclang' and i + 1 < len(argv) and argv[i + 1].startswith('-W'):
                i += 1
            elif not val.startswith('-W'):
                cmd.append(val)
            i += 1
        cmd += ['-mgeneral-regs-only', '-Oz', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter']
        run(cmd, cwd=bsd_rec['directory'])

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
        cmd += ['-Oz', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter', '-Wno-unnecessary-virtual-specifier',
                '-Wno-c99-designator', '-Wno-reorder-init-list', '-Wno-deprecated-enum-enum-conversion',
                '-Wno-missing-designated-field-initializers', '-Wno-unused-but-set-global',
                '-I', str(tree / '.cache/xnu-work/osfmk'), *extra]
        run(cmd, cwd=rec['directory'])

    def assemble(src_s: Path, dst_o: Path):
        run([*asm_base, '-c', str(src_s), '-o', str(dst_o)])

    # 1. Generate OriginalLegacyFramebufferABI.h for iPadOS 27.0.1 (24A446)
    abi_path = pkg / 'legacy-display-24A446.json'
    abi = json.loads(abi_path.read_text())
    BASE = abi.get('base_slots', 168)
    slide = int(abi['collection_slide'], 16)
    slots = [(int(t, 16), int(d, 16)) for t, d in abi['slots']]
    D, R, N = abi['display'], abi['request'], abi.get('notify', {})
    # Prototypes of the original slots the owned backend overrides or calls; every other slot is an opaque dispatch target.
    PROTOTYPES = {
        'isMainDisplay': 'bool isMainDisplay()', 'getDotPitch': 'IOReturn getDotPitch(uint32_t *)',
        'supportedFrameInfo': 'IOReturn supportedFrameInfo(uint32_t,uint32_t *,char *,uint32_t *)=0',
        'getDisplayDimensions': 'void getDisplayDimensions(uint32_t *,uint32_t *)', 'startHardware': 'bool startHardware()',
        'kickSwapQueue': 'void kickSwapQueue()', 'completeCurrentSwap': 'void completeCurrentSwap()',
        'validateSwap': 'bool validateSwap(const OriginalLegacySwapRequest *)',
        'getRefreshAttributes': 'bool getRefreshAttributes(uint64_t *,bool)',
        'collectCompletionReports': 'IOReturn collectCompletionReports(uint32_t,void *,uint32_t *,uint32_t)=0',
        'applyStateRequest': 'int applyStateRequest(OriginalLegacyStateRequest *,bool)',
        # Slot 366: swap_wait_gated calls it (this only, result logged) after a swap waited 5 s, then cancels its own queue (slot 367).
        'cancelSwapsAfterTimeout': 'bool cancelSwapsAfterTimeout()',
        # Slot 316 initializes optional family state and returns void; x0 is not an IOSurface result.
        'create_default_fb_surface': 'void create_default_fb_surface()',
        # Slot 367 (macOS 26C5035r) / 263 (iPadOS 24A446): IOMobileFramebuffer::protection_bits() (div 0x3ede)
        # feeds IOMobileFramebufferGetProtectionOptions (selector 82); returning 0 prevents protected IOSurfaces.
        'protectionBits': 'uint64_t protectionBits()'}
    PROTOTYPES = abi.get('prototypes', PROTOTYPES)
    by_slot = {slot: name for name, slot in abi['methods'].items()}
    PURE_TARGET = int(abi['pure_target'], 16) if 'pure_target' in abi else slots[214][0]
    pure = {i for i, (t, _) in enumerate(slots) if t == PURE_TARGET}

    renames = []
    for base, (name, suffix) in abi['names'].items():
        mangled = f'_ZN25IOMobileFramebufferLegacy{len(name)}{name}{suffix}'
        slot = abi['methods'].get(base) or int(base[len('opaque'):])
        require(discriminator(mangled) == slots[slot][1], f'Reviewed name {name} has the diversity of slot {slot}')
        renames.append(f'#define {base} {name}\n')

    leaves = ' '.join(f'LEAF({i})' for i in abi['leaves'])
    # The macOS family's swap request and notification fields (gen-board-abi.py); the iPadOS header has none of them.
    MACOS_CONSTANTS = ''
    PROTECTION_DEFINE = '#define NATIVE_LEGACY_PROTECTION_BITS 1\n' if 'protectionBits' in abi['methods'] else ''
    header = f'''// SPDX-License-Identifier: BSD-2-Clause-Patent
// Opaque ABI storage for the original iPadOS 27 (24A446) class, generated from {abi_path.name}. Each original slot is declared
// under a name whose pointer-authentication discriminator is the original slot's diversity (the names below), so original
// callers authenticate the owned subclass's entries. Only qualified base prototypes may be called from source.
#pragma once
#include <IOKit/IOService.h>
#include <libkern/libkern.h>
extern "C" OSObject *native_legacy_default_surface_create(OSObject *,uint32_t,uint32_t);
struct OriginalLegacySwapRequest;
struct OriginalLegacyStateRequest {{uint32_t skipRequested,requested,skipPowered,powered;uint8_t changed;uint8_t pad[11];}};
static constexpr unsigned kLegacyVsyncClients={D['vsync_clients']};
static constexpr unsigned kRequestRect0={R['rect0']},kRequestRect1={R['rect1']},kRequestMasks={R['masks']},kRequestOptions={R['options']},kRequestDims={R['dims']},kRequestSurfaces={R['surfaces']},kRequestNext={R['next']};
#define NATIVE_LEGACY_LEAVES(LEAF) {leaves}
#define NATIVE_LEGACY_DEFAULT_SURFACE 1
#define NATIVE_LEGACY_CANCEL_SWAPS 1
{PROTECTION_DEFINE}{MACOS_CONSTANTS}static constexpr unsigned kLegacyDefaultSurface={D['default_surface']};
{''.join(renames)}class IOMobileFramebufferLegacy : public IOService {{
 OSDeclareAbstractStructors(IOMobileFramebufferLegacy)
 unsigned char originalPrivate[{abi['instance_size']}-sizeof(IOService)];
public:
 bool installDefaultSurface(uint32_t width,uint32_t height) {{
  auto self=reinterpret_cast<unsigned char *>(this);
  OSObject *root=nullptr,*surface=nullptr;
  memcpy(&surface,self+kLegacyDefaultSurface,sizeof(surface));
  if(surface)return true;
  memcpy(&root,self+{D['surface_root']},sizeof(root));
  if(!root)return false;
  surface=native_legacy_default_surface_create(root,width,height);
  if(!surface)return false;
  // Transfer the factory reference to the family; its stop path releases this field.
  memcpy(self+kLegacyDefaultSurface,&surface,sizeof(surface));
  return true;
 }}
 void installBootDimensions(uint32_t width,uint32_t height) {{
  memcpy(reinterpret_cast<unsigned char *>(this)+{D['width']},&width,4);memcpy(reinterpret_cast<unsigned char *>(this)+{D['height']},&height,4);
 }}
 const OriginalLegacySwapRequest *pendingSwapRequest() const {{
  const OriginalLegacySwapRequest *request=nullptr;
  memcpy(&request,reinterpret_cast<const unsigned char *>(this)+{D['head']},sizeof(request));return request;
 }}
 const OriginalLegacySwapRequest *queuedAfter(const OriginalLegacySwapRequest *request) const {{
  if(!request)return nullptr;
  const OriginalLegacySwapRequest *next=nullptr;
  memcpy(&next,reinterpret_cast<const unsigned char *>(request)+kRequestNext,sizeof(next));return next;
 }}
 // Tail queue: head {D['head']}, tail pointer {D['tail']}, each request's next {R['next']} and previous-link {R['prev']}; the head moves
 // to the current-swap slot {D['current']} for the original completion body.
 bool activateOnlyPendingSwap(const OriginalLegacySwapRequest *request) {{
  auto self=reinterpret_cast<unsigned char *>(this);
  auto bytes=reinterpret_cast<const unsigned char *>(request);
  const void *current=nullptr,*head=nullptr,*tail=nullptr,*next=nullptr,*previous=nullptr;
  memcpy(&current,self+{D['current']},8);memcpy(&head,self+{D['head']},8);memcpy(&tail,self+{D['tail']},8);
  if(!request || current || head!=request)return false;
  memcpy(&next,bytes+{R['next']},8);memcpy(&previous,bytes+{R['prev']},8);
  if(previous!=self+{D['head']})return false;
  if(next) {{
   const void *link=self+{D['head']};
   memcpy(const_cast<unsigned char *>(reinterpret_cast<const unsigned char *>(next))+{R['prev']},&link,8);
  }} else if(tail!=bytes+{R['next']})return false;
  memcpy(self+{D['current']},&request,8);
  if(next) {{memcpy(self+{D['head']},&next,8);}}
  else {{const void *empty=nullptr,*emptyTail=self+{D['head']};memcpy(self+{D['head']},&empty,8);memcpy(self+{D['tail']},&emptyTail,8);}}
  return true;
 }}
 void free() override;
 bool init(OSDictionary *properties=nullptr) override;
 IOReturn setProperties(OSObject *) override;
 void systemWillShutdown(IOOptionBits) override;
 IOService *probe(IOService *,SInt32 *) override;
 bool start(IOService *) override;
 void stop(IOService *) override;
 IOWorkLoop *getWorkLoop() const override;
 IOReturn newUserClient(task_t,void *,UInt32,IOUserClient **) override;
 IOReturn setPowerState(unsigned long,IOService *) override;
 '''
    for i in range(BASE, len(slots)):
        if i in by_slot:
            header += f' virtual {PROTOTYPES[by_slot[i]]};\n'
        elif i in pure:
            header += f' virtual __attribute__((noreturn)) void opaque{i}()=0;\n'
        else:
            header += f' virtual __attribute__((deprecated("Unclassified ABI: never call from source"))) void opaque{i}();\n'
    header += f'}};\nstatic_assert(sizeof(IOMobileFramebufferLegacy)=={abi["instance_size"]},"Actual original instance extent");\n'
    (out / 'OriginalLegacyFramebufferABI.h').write_text(header)

    # 2. Compile NativeLegacyDisplay.cpp (upstream GopFramebuffer pin, in place, as-is) and verify
    #    all vtable slots + arm64e PAC diversities, then emit the original bindings and late object.
    gop_dir = tree / 'drivers/GopFramebuffer'
    disp_src = gop_dir / 'NativeLegacyDisplay.cpp'
    disp_obj = out / 'NativeLegacyDisplay.o'
    compile_cpp(disp_src, disp_obj, ('-I', str(out), '-I', str(gop_dir)))

    raw = disp_obj.read_bytes()
    syms = object_symbols(raw)
    compiled = object_vtable(raw, syms, '__ZTV19NativeLegacyDisplay', len(slots) + 1)
    require(all(compiled[:len(slots)]) and not compiled[len(slots)], f'Exact {len(slots)}-entry NativeLegacyDisplay vtable')
    compiled = compiled[:len(slots)]
    for i, (name, word) in enumerate(compiled):
        require((word >> 63) and ((word >> 48) & 1) and ((word >> 49) & 3) == 0 and ((word >> 32) & 0xffff) == slots[i][1],
                f'Slot {i} ({name}) diversity mismatch (expected {slots[i][1]:#x})')

    family_text = range(*(int(x, 16) for x in abi['family_text'])) if 'family_text' in abi else range(0xfffffe000a27c000, 0xfffffe000a29a000)
    bindings = {name: int(va, 16) + slide for name, va in abi['bindings'].items()}
    owned, native = [], []
    for i, (name, _) in enumerate(compiled):
        if name.startswith(('__ZN19NativeLegacyDisplay', '__ZNK19NativeLegacyDisplay')):
            owned.append(i)
        elif '25IOMobileFramebufferLegacy' in name:
            require(i not in pure, f'Unresolved pure slot {i}')
            require(bindings.get(name, slots[i][0] + slide) == slots[i][0] + slide, f'Address conflict for {name}')
            bindings[name] = slots[i][0] + slide
        else:
            require(i < BASE and slots[i][0] not in family_text, f'Slot {i} ({name}) unexpected')
            native.append(i)
    require(pure <= set(owned), 'All pure virtual slots implemented')
    undefined = {n for n, _, k in syms if k == 1 and 'IOMobileFramebufferLegacy' in n}
    require(undefined <= set(bindings), f'Unbound Legacy imports: {sorted(undefined - set(bindings))}')

    DATA = {'__ZN25IOMobileFramebufferLegacy10gMetaClassE', '__ZTV25IOMobileFramebufferLegacy'}
    asm_text, asm_addrs = '.text\n.p2align 2\n', ''
    for name, va in sorted(bindings.items()):
        if name in DATA:
            asm_addrs += f'.globl {name}\n.set {name}, {va:#x}\n'
        else:
            asm_addrs += f'.globl {name}.original\n.set {name}.original, {va:#x}\n'
            asm_text += f'.globl {name}\n{name}:\n bti c\n b {name}.original\n'
    (out / 'original-bindings.S').write_text(asm_text)
    (out / 'original-addresses.S').write_text(asm_addrs)
    assemble(out / 'original-bindings.S', out / 'original-bindings.o')
    assemble(out / 'original-addresses.S', out / 'original-addresses.o')

    disp_late = out / 'NativeLegacyDisplay.late.o'
    make_late(objcopy, disp_obj, disp_late, 'NativeLegacyDisplay.cpp')

    # 3. Compile NativeGOPPresenter.cpp
    gop_obj = out / 'NativeGOPPresenter.o'
    gop_late = out / 'NativeGOPPresenter.late.o'
    compile_cpp(gop_dir / 'NativeGOPPresenter.cpp', gop_obj, ('-I', str(gop_dir)))
    make_late(objcopy, gop_obj, gop_late, 'NativeGOPPresenter.cpp')

    # 4. Compile IcelandLegacyDisplayProbe.cpp and LegacyDisplaySupport27.cpp
    probe_src = pkg / 'IcelandLegacyDisplayProbe.cpp'
    compile_cpp(probe_src, out / 'IcelandLegacyDisplayProbe.o')

    support_src = out / 'LegacyDisplaySupport27.cpp'
    support_text = '''// SPDX-License-Identifier: BSD-2-Clause-Patent
#include <IOKit/IOLib.h>
#include <IOKit/IOMemoryDescriptor.h>
#include <libkern/c++/OSDictionary.h>
#include <libkern/c++/OSNumber.h>
#include <stdarg.h>
#include <string.h>
extern "C" IOMemoryDescriptor *native_legacy_surface_descriptor(OSObject *);
extern "C" OSObject *native_legacy_surface_create(OSObject *,void *,OSDictionary *);
extern "C" IOReturn native_legacy_surface_allocate(OSObject *);
extern "C" uint64_t native_legacy_surface_width(OSObject *),native_legacy_surface_height(OSObject *);
extern "C" uint64_t native_legacy_surface_stride(OSObject *);
extern "C" uint32_t native_legacy_surface_format(OSObject *),native_legacy_surface_planes(OSObject *);
extern "C" OSObject *native_legacy_default_surface_create(OSObject *root,uint32_t width,uint32_t height) {
    if(!root || !width || !height || width>16384 || height>16384)return nullptr;
    const uint64_t stride=(uint64_t(width)*4+127)&~uint64_t(127);
    const uint64_t bytes=(stride*height+4095)&~uint64_t(4095);
    OSDictionary *properties=OSDictionary::withCapacity(6);
    if(!properties)return nullptr;
    const char *keys[]={"IOSurfaceWidth","IOSurfaceHeight","IOSurfaceBytesPerRow",
                        "IOSurfaceBytesPerElement","IOSurfacePixelFormat","IOSurfaceAllocSize"};
    const uint64_t values[]={width,height,stride,4,0x42475241,bytes};
    bool valid=true;
    for(unsigned i=0;i<6 && valid;++i) {
        OSNumber *number=OSNumber::withNumber(values[i],64);
        valid=number && properties->setObject(keys[i],number);
        if(number)number->release();
    }
    OSObject *surface=valid?native_legacy_surface_create(root,nullptr,properties):nullptr;
    properties->release();
    if(!surface){printf("iceland-fb: default surface factory failed\\n");return nullptr;}
    IOReturn status=native_legacy_surface_allocate(surface);
    IOMemoryDescriptor *memory=native_legacy_surface_descriptor(surface);
    valid=status==kIOReturnSuccess && memory && memory->getLength()>=bytes &&
          native_legacy_surface_width(surface)==width && native_legacy_surface_height(surface)==height &&
          native_legacy_surface_stride(surface)==stride && native_legacy_surface_format(surface)==0x42475241 &&
          native_legacy_surface_planes(surface)==0;
    printf("iceland-fb: default surface %p status 0x%x valid %u %ux%u stride %llu bytes %llu\\n",
           surface,status,valid,width,height,(unsigned long long)stride,(unsigned long long)bytes);
    if(!valid){surface->release();return nullptr;}
    return surface;
}
extern "C" uint64_t native_legacy_surface_allocation(OSObject *surface) {
    IOMemoryDescriptor *memory=native_legacy_surface_descriptor(surface);return memory?memory->getLength():0;
}
extern "C" {char boot_progress_ext[8][48];}
extern "C" int boot_progress_prepare_scanout(void) {return 1;}
extern "C" void boot_progress_cancel_scanout(void) {}
extern "C" void boot_progress_stage(const char *) {}
extern "C" int boot_progress_pulse_anchor(uintptr_t,uint64_t,unsigned,unsigned,unsigned) {return 0;}
/* Non-weak DPU/peripheral fallback stubs (Mach-O XnuPrelink rejects weak-def chained imports).
 * Remove each iceland_*_probe stub as its real driver archive is added. */
extern "C" uint32_t native_ufs_dpu_map(unsigned,const uint64_t *,unsigned) {return 0;}
extern "C" volatile uint32_t native_ufs_dpu_state = 0;
/* Phase M0 upstream-pin compatibility (newer ArmCpu/Adreno740 weak imports; XNU sheng
 * idle/scheduler patches are not selected on iceland, so expose inert defaults).
 * The two arm64_platform_idle_*_hook slots are ArmCpu callback-registration points
 * (ArmCpu.cpp:730/747 gate registration behind armcpu-psci-idle boot args, default 0,
 * and vanilla cpu.c has no call sites) — inert nullptr defaults.
 * sleep_hook is NOT stubbed: Phase 4's iceland-platform-sleep.patch (in the patch series)
 * strong-defines arm64_platform_sleep_hook in osfmk/arm64/cpu.c, which is in the same
 * kernel link — keeping the stub would collide as a duplicate strong symbol. */
extern "C" volatile uint32_t native_external_display_active = 0;
extern "C" volatile uint32_t sheng_system_sleeping = 0;
extern "C" bool sheng_sched_has_active_gpu_render(void) {return false;}
extern "C" void sheng_sched_note_gpu_client_thread(void) {}
extern "C" void *arm64_platform_idle_enter_hook = nullptr;
extern "C" void *arm64_platform_idle_resume_hook = nullptr;
struct NativeUfsStoreRun { uint64_t rel; uint32_t blocks; void *dst; };
extern "C" int native_ufs_store_read(uint64_t, uint32_t, void *);
extern "C" int native_ufs_store_readv(const NativeUfsStoreRun *runs, uint32_t count) {
    for (uint32_t i = 0; i < count; ++i)
        if (!native_ufs_store_read(runs[i].rel, runs[i].blocks, runs[i].dst)) return 0;
    return 1;
}
/* Inert stubs for probe call sites whose real drivers are not in the Phase 1 archive set.
 * native_legacy_panel_off is NOT stubbed: NativeLegacyDisplay.cpp strong-defines it.
 * iceland_power_log is NOT stubbed: Phase 4's power/IcelandPlatformPower.cpp:210
 * strong-defines it (compiled by build_power.py), so the probe's reference resolves
 * against the real def at kernel link.
 * The compiled probe object references these as unmangled C symbols (nm IcelandLegacyDisplayProbe.o),
 * so every stub MUST be extern "C" — plain C++ definitions mangle to __Z... and the final
 * kernel link fails with undefined _<name> (run 8/9 kernel.log undefined-symbol block). */
/* iceland_adreno840_irq_diag / iceland_adreno840_probe are NOT stubbed: with
 * CONFIG_XNU_NATIVE_ADRENO=y (Phase 3 步骤 1) libAdreno740.a is -force_load'd and
 * IcelandGpuPower.o strong-defines both (nm: T _iceland_adreno840_irq_diag,
 * T _iceland_adreno840_probe); keeping the Phase 1 stubs would collide as duplicate
 * strong symbols at kernel link. The macOS display script likewise does not stub them. */
/* native_keystore_probe is NOT stubbed: KeyStoreProbe.cpp defines it (C++ linkage). */
extern "C" void minimal_appleacm_probe(void) {}
extern "C" void sheng_software_aes_probe(void) {}
extern "C" void sheng_ethernet_probe(void) {}
/* native_soft_gpu_probe stays stubbed: NativeSoftGpu.cpp (the soft-gpu=1 stub driver)
 * is compiled by the macOS display script but by no ipados27 archive; the probe's
 * extern "C" ref (IcelandLegacyDisplayProbe.cpp:558/:795) needs this strong def. */
extern "C" void native_soft_gpu_probe(void) {}
/* iceland_hid_probe / iceland_touch_probe remain in the touch archive
 * (build-iceland-touch-24A446.py's libIcelandTouchHid.a: IcelandHidProbe.cpp:223 /
 * IcelandTouchProbe.cpp:547). iceland_power_probe is NOT stubbed: Phase 4's
 * power/IcelandPlatformPower.cpp:223 strong-defines it (the Phase-3 minimal dispatcher
 * in the touch archive is retired). The five Phase-4 subsystem probes are NOT stubbed
 * either — their real strong defs are in this archive's force-loaded objects:
 * iceland_usb_probe (usb/IcelandUsbProbe.cpp:61), iceland_audio_probe
 * (audio/IcelandAudioProbe.cpp:1411), iceland_wifi_probe (wifi/IcelandWifiRuntime.cpp:633),
 * iceland_bluetooth_probe (bluetooth/IcelandBluetoothProbe.cpp:1388), iceland_video_probe
 * (video/IcelandVideoProbe.cpp:1015). Keeping stubs would collide as duplicate strong
 * symbols under -force_load. */
/* Phase 4 audio (NativeIOA2Audio route, PLAN 7.2): ShengAudioService.cpp (macOS-track
 * IOKit audio service) is excluded from the ipados27 archive set, but IcelandAudioProbe.cpp
 * references four of its symbols natively (externs :33-38; uses: native_audio_service[7]
 * read/write :558/:560/:1360, static-init call :1121, service-start call :1124). Inert
 * strong stubs keep the probe linkable; its macOS-HAL publish step (:1118-1127) stays
 * inert (service state stays 0). native_audio_clock is declaration-only in the probe (no
 * relocation emitted) but is defined here for symmetry with ShengAudioService.cpp:25.
 * The static-init stub carries the same asm alias the probe declares at :35, so the call
 * at :1121 resolves to __GLOBAL__sub_I_ShengAudioService.cpp. */
extern "C" volatile int32_t native_audio_service[8] = {0};
extern "C" volatile uint64_t native_audio_clock[4] = {0};
extern "C" void sheng_audio_service_start(void) {}
extern "C" void native_audio_service_static_init(void) __asm__("__GLOBAL__sub_I_ShengAudioService.cpp");
extern "C" void native_audio_service_static_init(void) {}
extern "C" void iceland_camera_init(void) {}
/* Camera deferred in this port (no ipados27 camera builder): inert stub keeps the power
 * probe linkable — IcelandPlatformPower.cpp:18 weak_imports iceland_camera_quiesce
 * (:79/:90), and weak_import does NOT auto-resolve on a static arm64e link. */
extern "C" void iceland_camera_quiesce(void) {}
/* wcd939x DP audio codec bridge — IcelandDp.c:288-291 non-weak externs (refs: rd :807,
 * wr :815/:820, close :832, open :846). NOT stubbed: Phase 4's power/IcelandSuperVooc.cpp
 * strong-defines all four (:1948/:1964/:1976/:1988, GPIO 44/45 open-drain I2C), compiled
 * by build_power.py into this archive's force-loaded object set. */
/* dp weak_import USB hooks (IcelandDp.c:285-286, guarded refs :943-948): NOT stubbed —
 * Phase 4's usb/IcelandDwc3.cpp:1335/1339 strong-defines both (compiled by build_usb.py
 * into this archive's force-loaded object set), so the `&sym` guards resolve against the
 * real defs at kernel link. weak_import does NOT auto-resolve on a static arm64e link —
 * the strong defs are what satisfies the guards. */
/* The Phase 1 stubs iceland_backlight_display_power / iceland_dp_init are REMOVED: the real
 * drivers are now in this archive (IcelandBacklight.cpp:656 extern "C" / IcelandDp.c:4219 C
 * strong defs), so the probe's weak_import refs (IcelandLegacyDisplayProbe.cpp:21/:28) and
 * their `&sym` guards (:168/:924) resolve against them at kernel link. weak_import does NOT
 * auto-resolve on a static arm64e link — a strong def is what satisfies the guards. */

/* The Phase 1 fence/watch/trace inert stubs (native_adreno_surface_fence,
 * native_adreno_both_rings_fences, native_adreno_fences, native_adreno_fences_detail,
 * native_adreno_ring_done_lockfree, native_adreno_register_display_wake,
 * native_adreno_arm_display_watch, native_adreno_disarm_display_watch,
 * native_adreno_scanout_released, native_gpu_trace_enabled, native_gpu_trace_record) are
 * REMOVED: the real Adreno 840 archive (libAdreno740.a — NativeAdrenoSubmit.o /
 * NativeAdrenoPublish.o) is force-loaded into the same kernel link
 * (CONFIG_XNU_NATIVE_ADRENO=y) and strong-defines all 11; keeping the stubs caused 11
 * duplicate-symbol link errors (phase3-build3). The display code's weak_import refs
 * (NativeLegacyDisplay.cpp :307-311, NativeGpuTrace.h :36-37) resolve against them, and the
 * NativeAdrenoSurfaceFenceInfo layouts match exactly (NativeLegacyDisplay.cpp :298-306 ==
 * NativeAdrenoSubmit.h :22-30). weak_import does NOT auto-resolve on a static arm64e link —
 * the archive's strong defs are what satisfies the `&sym` guards. */
/* UBWC companion hooks: ready=false skips the companion path (:1001); matches=true keeps a
 * wired direct slot treated fresh (:966-967 stale = &sym && !sym(...) -> false); retain=false
 * is unreachable behind ready=false. */
extern "C" bool native_dpu_ubwc_ready(void) { return false; }
extern "C" void native_dpu_set_scanout_slot(unsigned slot, uint64_t physical) { (void)slot; (void)physical; }
extern "C" bool native_dpu_retain_ubwc_companion(uint64_t anchor_pa, IOMemoryDescriptor **out_comp,
    uint32_t *out_total_bytes, uint32_t *out_pixel_offset, uint32_t *out_pixel_pitch, uint32_t *out_flag_pitch) {
    (void)anchor_pa; (void)out_comp; (void)out_total_bytes; (void)out_pixel_offset;
    (void)out_pixel_pitch; (void)out_flag_pitch;
    return false;
}
extern "C" bool native_dpu_ubwc_companion_matches(uint64_t anchor_pa, const IOMemoryDescriptor *comp_desc, bool cur_active) {
    (void)anchor_pa; (void)comp_desc; (void)cur_active;
    return true;
}
/* GPU trace hooks (native_gpu_trace_enabled / native_gpu_trace_record) are REMOVED with the
 * fence stubs above: NativeAdrenoPublish.o in libAdreno740.a strong-defines both, so the
 * weak_import refs (NativeGpuTrace.h :36-37, consumed at NativeLegacyDisplay.cpp :498/:596)
 * resolve against the real archive. */
/* AppleKeyStoreState predicates: -1 = mode unavailable -> callers fall through to the
 * non-macOS default false (NativeKeyStoreEvents.cpp:157-176), matching the file's own
 * weak-default pattern (:52-80 return -1). call_detail is a no-op observer (:1235). */
extern "C" int native_aks_per_user_not_found(void) { return -1; }
extern "C" int native_aks_soft_screen_lock(void) { return -1; }
extern "C" void native_aks_call_detail(uint32_t selector, uint32_t scalar_in_count, uint64_t scalar_in0, int32_t result) {
    (void)selector; (void)scalar_in_count; (void)scalar_in0; (void)result;
}
/* sheng display hooks: vblank_register=-1 mirrors ShengDisplayStandby.cpp:1068-1075 (no standby
 * state) — caller :1597-1605 tears down cleanly and gopHwVblank stays false, so the whole HW
 * vblank path (arm :755/:936/:951/:1539, last_abs :737, hwVblankTick) is never armed; the stubs
 * remain for link. last_abs=0 -> hwVblankTick falls back to mach_absolute_time() (:737-738).
 * standby notify/wait_awake are no-ops (:1756, :1934, :1955). gpu_note_display_wait no-op (:1197). */
extern "C" int sheng_dpu_vblank_register(void (*cb)(void *), void *ctx) { (void)cb; (void)ctx; return -1; }
extern "C" void sheng_dpu_vblank_arm(bool enable) { (void)enable; }
extern "C" uint64_t sheng_dpu_vblank_last_abs(void) { return 0; }
extern "C" void sheng_display_standby_notify(bool off) { (void)off; }
extern "C" void sheng_display_standby_wait_awake(void) {}
extern "C" void sheng_gpu_note_display_wait(void) {}
/* 24A446 original request layout — values injected below from the ABI JSON "request" block.
 * The probe's native_legacy_swap_validation_observed (:588) reads this array directly (no ios17
 * fallback), so the 24A446 constants must be present. extern "C" const at namespace scope keeps
 * external linkage (verified: S symbol, not local). */
extern "C" const unsigned native_legacy_request_layout[6] = __LEGACY_REQUEST_LAYOUT__;
/* libIcelandSourceStorage.a weak_import ref (NativeRamBlock.cpp:28, from payload-addon-release.patch
 * which is not in the Phase-1 series). Call site :442 is triple-gated (boot-payload-release=1 +
 * &sym + bytes<=INT32_MAX); boot arg unset -> false is safe and conservative (keeps the Data seed
 * pages), mirroring UniXNU-sheng/package/LegacyDisplaySupport27.c:29. Resolves at final kernel
 * link (cross-archive). */
extern "C" bool ml_static_mfree_prepare(uintptr_t vaddr, size_t size) { (void)vaddr; (void)size; return false; }

/* Phase 1 inert stubs: weak-import hooks whose real definitions live in repos not
 * in any Phase 1 archive (sheng BootLog/SourceStorage). A static link FAILS on
 * weak-undefined refs with no definition; strong defs resolve them and satisfy
 * `if (&sym)` guards. Signatures mirror the weak_import declarations in
 * bsd_init.c / kern_exec.c / kern_exit.c / debug.c. sheng_boot_watchdog_policy
 * is now strong-defined by BootWatchdogPolicy.o in this archive. */
extern "C" void opd2513_log_putc(char c);
static void support_opd_puts(const char *s) {
    if (!s) return;
    while (*s) opd2513_log_putc(*s++);
}
extern "C" void boot_log_checkpoint(const char *stage) {
    char line[160];
    snprintf(line, sizeof(line), "[boot-cp] %s\\n", stage ? stage : "(null)");
    support_opd_puts(line);
}
extern "C" void boot_log_startup_result(const char *stage, int result) {
    char line[192];
    snprintf(line, sizeof(line), "[boot-res] %s=%d\\n", stage ? stage : "(null)", result);
    support_opd_puts(line);
}
extern "C" void boot_log_process_exit(int pid, const char *name, int status, unsigned space,
                                      uint64_t code, const char *description, unsigned csflags) {
    struct sheng_exc_record {
        char name[20];
        uint32_t pid, type, esr, frames;
        uint64_t pc, lr, far, ret[12];
    };
    extern struct sheng_exc_record sheng_exc_ring[4] __attribute__((weak_import));
    extern volatile uint32_t sheng_exc_count __attribute__((weak_import));
    static volatile uint32_t exit_logged = 0;
    const char *nm = name ? name : "?";
    if (!strcmp(nm, "fskitd") && status == 0x100 && space == 0) return;
    const bool key_proc =
        !strcmp(nm, "backboardd") || !strcmp(nm, "SpringBoard") || !strcmp(nm, "launchd") ||
        !strcmp(nm, "WindowServer") || !strcmp(nm, "lsd") || !strcmp(nm, "containermanagerd") ||
        !strcmp(nm, "iconservicesagent") || !strcmp(nm, "PosterBoard") || !strcmp(nm, "runningboardd") ||
        !strcmp(nm, "UserEventAgent") || !strcmp(nm, "watchdogd") || !strcmp(nm, "mobileactivationd") ||
        !strcmp(nm, "securityd") || !strcmp(nm, "trustd") || !strcmp(nm, "amfid");
    if (!key_proc && (!status || status == 9 || status == 15) && space != 3) return;
    uint32_t n = __atomic_fetch_add(&exit_logged, 1u, __ATOMIC_RELAXED);
    if (!key_proc && n >= 120u) return;
    if (key_proc && n >= 300u) return;
    char line[320];
    snprintf(line, sizeof(line), "[exit] %s[%d] st=0x%x r=%u/0x%llx cs=0x%x %s\\n",
             nm, pid, status, space, (unsigned long long)code, csflags,
             description ? description : "");
    support_opd_puts(line);
    if (key_proc && ((status & 0x7f) || space == 2u) && &sheng_exc_ring && &sheng_exc_count) {
        const uint32_t cnt = sheng_exc_count;
        for (uint32_t k = 0; k < 4u; ++k) {
            const struct sheng_exc_record &rec = sheng_exc_ring[(cnt - 1u - k) & 3u];
            if (rec.pid == (uint32_t)pid && rec.pc) {
                snprintf(line, sizeof(line),
                         "[exc] %s[%u] type=0x%x esr=0x%x pc=0x%llx lr=0x%llx far=0x%llx bt=[0x%llx,0x%llx,0x%llx,0x%llx]\\n",
                         rec.name, rec.pid, rec.type, rec.esr,
                         (unsigned long long)rec.pc, (unsigned long long)rec.lr, (unsigned long long)rec.far,
                         (unsigned long long)(rec.frames > 0u ? rec.ret[0] : 0ULL),
                         (unsigned long long)(rec.frames > 1u ? rec.ret[1] : 0ULL),
                         (unsigned long long)(rec.frames > 2u ? rec.ret[2] : 0ULL),
                         (unsigned long long)(rec.frames > 3u ? rec.ret[3] : 0ULL));
                support_opd_puts(line);
                break;
            }
        }
    }
}
extern "C" void boot_log_panic_record(const char *, va_list *, unsigned long) {}
extern "C" volatile uint32_t boot_log_rounds = 0;
extern "C" void native_source_storage_start(void) {}
'''
    # Inject the 24A446 request-layout constants into the plain-string support file.
    support_text = support_text.replace('__LEGACY_REQUEST_LAYOUT__',
        '{%d, %d, %d, %d, %d, %d}' % (R['rect0'], R['rect1'], R['masks'], R['options'], R['dims'], R['surfaces']))
    support_src.write_text(support_text)
    compile_cpp(support_src, out / 'LegacyDisplaySupport27.o')

    # 4b. Compile BootWatchdogPolicy.c (PE_builtin_boot_args + launchd disabled.plist policy)
    watchdog_src = pkg / 'BootWatchdogPolicy.c'
    compile_bsd_c(watchdog_src, out / 'BootWatchdogPolicy.o')

    # 5. Compile AppleKeyStoreState (NativeKeyStoreEvents + KeyStoreProbe)
    aks_src = tree / 'drivers/AppleKeyStoreState/NativeKeyStoreEvents.cpp'
    aks_obj = out / 'NativeKeyStoreEvents.o'
    aks_late = out / 'NativeKeyStoreEvents.late.o'
    compile_cpp(aks_src, aks_obj)
    make_late(objcopy, aks_obj, aks_late, 'NativeKeyStoreEvents.cpp')
    compile_cpp(pkg / 'KeyStoreProbe.cpp', out / 'KeyStoreProbe.o')

    # 6. Phase 3 display-stack drivers (boot-arg gated, inert until their hardware path runs):
    #    IcelandDpuDirect.cpp (dpu-direct=1 + panel match), and the DisplayPort link driver
    #    dp/IcelandDp.c via build_dp.py (icedp*). The dual KTZ8869 backlight moved to
    #    Phase 4's build_power.py (same make_late globalization of its static-init symbol,
    #    IcelandBacklight.cpp:56); LidClamshell.h stays checked here (build_power include).
    dpu_src = pkg / 'IcelandDpuDirect.cpp'
    compile_cpp(dpu_src, out / 'IcelandDpuDirect.o', ('-Oz', '-I', str(pkg)))

    # Phase 4: the inline IcelandBacklight.cpp compile is RETIRED — build_power.py compiles
    # it with the same make_late globalization (IcelandBacklight.cpp:56 static-init rename);
    # compiling it here as well would duplicate __GLOBAL__sub_I_IcelandBacklight.cpp.
    sheng_pkg = device.parent / 'UniXNU-sheng' / 'package'
    require((sheng_pkg / 'LidClamshell.h').is_file(), f'Missing sheng header: {sheng_pkg / "LidClamshell.h"}')

    sys.path.insert(0, str(pkg / 'dp'))
    from build_dp import build_dp_objects
    dp_objs = build_dp_objects(tree=tree, pkg=pkg, out=out, require=require, run=run)

    # Phase 4 (PLAN §七): full subsystem builders, in the macOS archive script's order
    # (usb 6d -> audio 6e -> wifi 6f -> bluetooth -> power 6h -> video 6k). Sensors/ACM/
    # camera are deferred (no ipados27 builders; iceland_camera_init stub stays inert).
    sys.path.insert(0, str(pkg / 'usb'))
    from build_usb import build_usb_objects
    usb_objs = build_usb_objects(
        pkg=pkg, out=out, slide=slide, abi_sha=abi['kernelcache_sha256'],
        pure_target=PURE_TARGET, objcopy=objcopy,
        compile_cpp=compile_cpp, assemble=assemble, make_late=make_late,
        object_symbols=object_symbols, object_vtable=object_vtable, discriminator=discriminator,
        require=require,
    )

    sys.path.insert(0, str(pkg / 'audio'))
    from build_audio import build_audio_objects
    audio_objs = build_audio_objects(
        tree=tree, pkg=pkg, out=out, objcopy=objcopy,
        compile_c=compile_c, compile_cpp=compile_cpp, make_late=make_late, require=require, run=run,
    )

    sys.path.insert(0, str(pkg / 'wifi'))
    from build_wifi import build_wifi_objects
    wifi_objs = build_wifi_objects(pkg=pkg, out=out, compile_c=compile_c, compile_cpp=compile_cpp)

    sys.path.insert(0, str(pkg / 'bluetooth'))
    from build_bluetooth import build_bluetooth_objects
    bt_objs = build_bluetooth_objects(
        tree=tree, pkg=pkg, out=out, compile_cpp=compile_cpp, require=require, run=run,
    )

    sys.path.insert(0, str(pkg / 'power'))
    from build_power import build_power_objects
    power_objs = build_power_objects(
        tree=tree, pkg=pkg, out=out, objcopy=objcopy,
        compile_c=compile_c, compile_cpp=compile_cpp, make_late=make_late, require=require, run=run,
    )

    sys.path.insert(0, str(pkg / 'video'))
    from build_video import build_video_objects
    video_objs = build_video_objects(
        tree=tree, pkg=pkg, out=out, objcopy=objcopy,
        compile_c=compile_c, compile_cpp=compile_cpp, make_late=make_late, require=require,
    )

    # 7. Archive into libNativeLegacyDisplay.late.a + emit build-report.json
    archive = out / 'libNativeLegacyDisplay.late.a'
    archive.unlink(missing_ok=True)
    archive_objs = [
        disp_late, out / 'original-bindings.o', out / 'original-addresses.o',
        out / 'IcelandLegacyDisplayProbe.o', out / 'LegacyDisplaySupport27.o',
        out / 'BootWatchdogPolicy.o', gop_late,
        out / 'KeyStoreProbe.o', aks_late,
        out / 'IcelandDpuDirect.o',
        *usb_objs, *audio_objs, *wifi_objs, *bt_objs, *power_objs, *video_objs, *dp_objs,
    ]
    run(['xcrun', 'ar', 'rcs', str(archive), *map(str, archive_objs)])

    sources = [
        disp_src, gop_dir / 'NativeLegacyRequest.h', gop_dir / 'NativeGOPPresenter.cpp',
        gop_dir / 'NativeGOPWire.h', gop_dir / 'NativeHalfCodes.h', gop_dir / 'NativeLatchSchedule.h',
        gop_dir / 'NativeScanReturn.h', gop_dir / 'NativeSnapshotPin.h', gop_dir / 'NativeTimedPresent.h',
        gop_dir / 'NativeGpuTrace.h', gop_dir / 'NativeDpuBackend.h',
        probe_src, watchdog_src, abi_path, pkg / 'KeyStoreProbe.cpp', aks_src,
        dpu_src, pkg / 'power/IcelandBacklight.cpp', sheng_pkg / 'LidClamshell.h',
        pkg / 'dp/build_dp.py', pkg / 'dp/IcelandDp.c',
        pkg / 'dp/iceland_dp_link.h', pkg / 'dp/iceland_dp_modes.h',
        pkg / 'usb/build_usb.py', pkg / 'usb-xdci-24A446.json', pkg / 'usb-xhci-24A446.json',
        pkg / 'audio/build_audio.py', pkg / 'wifi/build_wifi.py',
        pkg / 'bluetooth/build_bluetooth.py', pkg / 'power/build_power.py',
        pkg / 'video/build_video.py',
    ]

    def rel(p: Path) -> str:
        try:
            return str(p.relative_to(tree))
        except ValueError:
            return str(p)

    (out / 'build-report.json').write_text(json.dumps(dict(
        source_sha256={rel(p): sha(p) for p in sources},
        generated_abi_sha256=sha(out / 'OriginalLegacyFramebufferABI.h'),
        kernelcache_sha256=abi['kernelcache_sha256'],
        compiled_object_sha256=sha(disp_obj),
        late_object_sha256=sha(disp_late),
        archive_sha256=sha(archive),
        bindings={n: hex(v) for n, v in bindings.items()},
        virtual_entries=len(slots),
        owned_entries=owned,
        inherited_native_entries=native,
        original_bindings='fixed-collection-addresses',
        original_instructions_modified=False,
    ), indent=2) + '\n')
    print(f'SUCCESS NativeLegacyDisplay+AKS (24A446): {len(owned)} owned, {len(native)} native, '
          f'{len(bindings)} Legacy bindings -> {archive} ({archive.stat().st_size} B)')


if __name__ == '__main__':
    main()