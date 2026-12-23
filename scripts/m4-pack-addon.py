#!/usr/bin/env python3
"""Pack a built userland component into an NGPUADD2 boot add-on (Phase M4).

usage: m4-pack-addon.py <build-work-dir> <userland-manifest.json> <out.bin>

Uses the manifest's install paths (relative to /private/var/ngpu) and mode
bits, pulling file contents from the work directory the component built into.
"""
import json
import struct
import sys
import zlib
from pathlib import Path


def pad(data):
    return data + bytes(-len(data) % 8)


def collect(build, manifest):
    entries = []
    for product in manifest["products"]:
        root = build / product["path"]
        for item in product["files"]:
            install = item["install"]
            if root.is_dir():
                inner = install.split(product["install"].rstrip("/") + "/", 1)[1]
                src = root / inner
            else:
                src = root
            entries.append((install, int(item.get("mode", "0644"), 8), src.read_bytes()))
    return entries


def main():
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    build, manifest_path, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    manifest = json.loads(manifest_path.read_text())
    entries = collect(build, manifest)
    body = b""
    for name, mode, data in entries:
        raw = name.encode() + b"\x00"
        if len(raw) > 160:
            raise SystemExit("addon path longer than 160 bytes: " + name)
        packed = zlib.compress(data, 9)
        body += struct.pack("<IIQQ", len(raw), mode, len(data), len(packed))
        body += pad(raw) + pad(packed)
    blob = b"NGPUADD2" + struct.pack("<IIQ", len(entries), 0, 24 + len(body)) + body
    out.write_bytes(blob)
    print("m4-pack-addon: %s (%d files)" % (out, len(entries)))


if __name__ == "__main__":
    main()
