#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Verify Phase M5 Mach-O artifacts are ad-hoc signed with 4 KiB code pages.

Usage: check-m5-macho.py [--json] FILE_OR_DIR [...]
For directories, every Mach-O executable inside is checked (e.g. an .app bundle).
Fails unless each signature verifies strictly, its CodeDirectory pageSize is
2^12 (4096), its CDHash is 40 hex digits, and the computed CDHash matches
codesign's reported CDHash.
"""
import argparse
import hashlib
import json
import re
import struct
import subprocess
import sys
from pathlib import Path

MH_MAGICS = {
    b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe",
    b"\xfe\xed\xfa\xcf", b"\xfe\xed\xfa\xce",
}
LC_CODE_SIGNATURE = 0x1D
CSMAGIC_EMBEDDED_SIGNATURE = 0xFADE0CC0
CSMAGIC_CODEDIRECTORY = 0xFADE0C02
PAGE_SHIFT = 12
PAGE_SIZE = 1 << PAGE_SHIFT


def fail(message):
    raise SystemExit("check-m5-macho: " + message)


def find_macho(path):
    if path.is_symlink():
        return []
    if path.is_file():
        try:
            head = path.read_bytes()[:4]
        except OSError:
            return []
        return [path] if head in MH_MAGICS else []
    found = []
    for child in sorted(path.rglob("*")):
        if child.is_file() and not child.is_symlink():
            try:
                head = child.read_bytes()[:4]
            except OSError:
                continue
            if head in MH_MAGICS:
                found.append(child)
    return found


def parse_header_and_codesig(path):
    data = path.read_bytes()
    if len(data) < 32:
        fail(f"{path}: truncated Mach-O")
    magic = data[:4]
    if magic == b"\xcf\xfa\xed\xfe":
        endian = "<"
    elif magic == b"\xfe\xed\xfa\xcf":
        endian = ">"
    else:
        fail(f"{path}: only 64-bit Mach-O supported")
    cputype, cpusubtype, filetype, ncmds, sizeofcmds, flags, _ = struct.unpack_from(endian + "IIIIIII", data, 4)
    at = 32
    cs_off = cs_size = None
    for _ in range(ncmds):
        if at + 8 > len(data):
            fail(f"{path}: truncated load commands")
        cmd, cmdsize = struct.unpack_from(endian + "II", data, at)
        if cmdsize < 8 or at + cmdsize > len(data):
            fail(f"{path}: invalid load command {cmd:#x}")
        if cmd == LC_CODE_SIGNATURE:
            if cmdsize < 16:
                fail(f"{path}: short LC_CODE_SIGNATURE")
            cs_off, cs_size = struct.unpack_from(endian + "II", data, at + 8)
        at += cmdsize
    if cs_off is None or cs_size is None:
        fail(f"{path}: missing LC_CODE_SIGNATURE")
    if cs_off + cs_size > len(data) or cs_size < 12:
        fail(f"{path}: invalid code signature range {cs_off}+{cs_size}")
    sig = data[cs_off:cs_off + cs_size]
    magic, length, count = struct.unpack_from(">III", sig, 0)
    if magic != CSMAGIC_EMBEDDED_SIGNATURE or length > len(sig) or count == 0:
        fail(f"{path}: invalid embedded SuperBlob header")
    if 12 + count * 8 > len(sig):
        fail(f"{path}: truncated SuperBlob index")
    cd = None
    for i in range(count):
        slot_type, slot_off = struct.unpack_from(">II", sig, 12 + i * 8)
        if slot_type == 0:
            if slot_off + 44 > len(sig):
                fail(f"{path}: truncated CodeDirectory")
            cd_len = struct.unpack_from(">I", sig, slot_off + 4)[0]
            if slot_off + cd_len > len(sig) or cd_len < 44:
                fail(f"{path}: invalid CodeDirectory length")
            cd = sig[slot_off:slot_off + cd_len]
            break
    if cd is None:
        fail(f"{path}: no CodeDirectory slot")
    # Explicit parse avoids format surprises across Python versions.
    cd_magic, cd_length, version, cd_flags = struct.unpack_from(">IIII", cd, 0)
    hash_off, ident_off, n_special, n_code, code_limit = struct.unpack_from(">IIIII", cd, 16)
    hash_size, hash_type, platform, page_shift = struct.unpack_from(">BBBB", cd, 36)
    if cd_magic != CSMAGIC_CODEDIRECTORY:
        fail(f"{path}: bad CodeDirectory magic {cd_magic:#x}")
    if page_shift != PAGE_SHIFT:
        fail(f"{path}: CodeDirectory pageSize exponent {page_shift} (need 12 = 4096 bytes)")
    hashers = {1: hashlib.sha1, 2: hashlib.sha256, 3: hashlib.sha384, 4: hashlib.sha512}
    hasher = hashers.get(hash_type)
    if not hasher:
        fail(f"{path}: unsupported CodeDirectory hash type {hash_type}")
    cdhash = hasher(cd).hexdigest()[:40]
    return {
        "path": str(path),
        "page_size": 1 << page_shift,
        "hash_type": hash_type,
        "flags": cd_flags,
        "version": version,
        "code_limit": code_limit,
        "computed_cdhash": cdhash,
        "cputype": cputype,
        "filetype": filetype,
    }


def inspect(path):
    detail = subprocess.run(["codesign", "--display", "--verbose=4", str(path)],
                            capture_output=True, text=True)
    if detail.returncode != 0:
        fail(f"{path}: codesign --display failed: {detail.stderr.strip()}")
    text = detail.stderr
    verify = subprocess.run(["codesign", "--verify", "--strict", str(path)],
                            capture_output=True, text=True)
    if verify.returncode != 0:
        fail(f"{path}: codesign --verify --strict failed: {verify.stderr.strip()}")
    cdhash = None
    ident = None
    signature = None
    for line in text.splitlines():
        if line.startswith("CDHash="):
            cdhash = line.split("=", 1)[1].strip()
        elif line.startswith("Identifier="):
            ident = line.split("=", 1)[1].strip()
        elif line.startswith("Signature="):
            signature = line.split("=", 1)[1].strip()
    if not cdhash or not re.fullmatch(r"[0-9a-f]{40}", cdhash):
        fail(f"{path}: codesign did not report a 40-hex CDHash")
    if signature != "adhoc":
        fail(f"{path}: expected ad-hoc signature, got {signature!r}")
    parsed = parse_header_and_codesig(path)
    if parsed["computed_cdhash"] != cdhash:
        fail(f"{path}: computed CDHash {parsed['computed_cdhash']} != codesign CDHash {cdhash}")
    entry = {
        "path": str(path),
        "identifier": ident,
        "signature": signature,
        "cdhash": cdhash,
        "page_size": parsed["page_size"],
        "hash_type": parsed["hash_type"],
        "flags": parsed["flags"],
    }
    return entry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--require-identifier", action="append", default=[])
    parser.add_argument("paths", nargs="+")
    args = parser.parse_args()
    files = []
    roots = []
    for raw in args.paths:
        path = Path(raw)
        if not path.exists():
            fail(f"missing path: {raw}")
        roots.append(path)
        machos = find_macho(path)
        if not machos:
            fail(f"no Mach-O files under {raw}")
        files.extend(machos)
    # Verify bundle-level signature too when a directory (app) was provided.
    for root in roots:
        if root.is_dir():
            verify = subprocess.run(["codesign", "--verify", "--strict", str(root)],
                                    capture_output=True, text=True)
            if verify.returncode != 0:
                fail(f"{root}: codesign --verify --strict failed: {verify.stderr.strip()}")
    results = []
    seen = set()
    for path in files:
        resolved = path.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        entry = inspect(path)
        root = next((r for r in roots if path == r or r in path.parents), None)
        if root is not None and root.is_dir():
            entry["relative_path"] = str(path.relative_to(root))
            entry["root"] = str(root)
        else:
            entry["relative_path"] = path.name
            entry["root"] = str(path.parent) if path.is_absolute() else "."
        results.append(entry)
    have_ids = {e.get("identifier") for e in results}
    for want in args.require_identifier:
        if want not in have_ids:
            fail(f"required identifier {want!r} missing (have {sorted(x for x in have_ids if x)})")
    if args.json:
        print(json.dumps({"pagesize": PAGE_SIZE, "files": results}, indent=2))
    else:
        for e in results:
            print(f"OK {e['path']}: {e['identifier']} pageSize={e['page_size']} cdhash={e['cdhash']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
