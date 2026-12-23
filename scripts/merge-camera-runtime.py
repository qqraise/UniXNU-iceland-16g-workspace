#!/usr/bin/env python3
"""Merge camera userland files + CDHashes into an existing runtime addon/trust bundle.

usage: merge-camera-runtime.py <runtime-dir> <camera-work-dir> <manifest.json>

Reads <runtime-dir>/generated.json (or --gpu-addon/--owner-trust-cache files
there), merges the camera NGPUADD2 produced from the signed manifest into the
main addon, and appends the 3 camera CDHashes with trust-append-module.py.
Outputs <runtime-dir>/gpu-addon.merged.bin and
<runtime-dir>/owner-trust.merged.bundle and prints their paths.
"""
import json
import struct
import subprocess
import sys
import zlib
from pathlib import Path


def pad(data):
    return data + bytes(-len(data) % 8)


def read_addon(path):
    data = Path(path).read_bytes()
    assert data[:8] == b"NGPUADD2", "not an addon: %s" % path
    count = struct.unpack_from("<I", data, 8)[0]
    at, files = 24, []
    for _ in range(count):
        nlen, mode, size, packed = struct.unpack_from("<IIQQ", data, at)
        at += 24
        name = data[at:at + nlen - 1].decode()
        at += (nlen + 7) & ~7
        body = zlib.decompress(data[at:at + packed])
        assert len(body) == size, "entry size mismatch: %s" % name
        at += (packed + 7) & ~7
        files.append((name, mode, body))
    return files


def write_addon(path, files):
    body = b""
    for name, mode, data in files:
        raw = name.encode() + b"\0"
        packed = zlib.compress(data, 9)
        body += struct.pack("<IIQQ", len(raw), mode, len(data), len(packed)) + pad(raw) + pad(packed)
    Path(path).write_bytes(b"NGPUADD2" + struct.pack("<IIQ", len(files), 0, 24 + len(body)) + body)


def main():
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    runtime, work, manifest_path = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    ws = Path(__file__).resolve().parents[1]
    generated = runtime / "generated.json"
    info = json.loads(generated.read_text()) if generated.is_file() else {}
    base_addon = info.get("gpu_addon") or (runtime / "gpu-addon.bin")
    base_trust = info.get("trust_cache") or (runtime / "owner-trust.bundle")
    for label, path in (("main addon", base_addon), ("owner trust", base_trust)):
        if not Path(path).is_file():
            raise SystemExit("merge-camera-runtime: missing %s: %s" % (label, path))

    manifest = json.loads(manifest_path.read_text())
    entries = []
    for product in manifest["products"]:
        root = work / product["path"]
        for item in product["files"]:
            rel = item["install"]
            if root.is_dir():
                inner = rel.split(product["install"].rstrip("/") + "/", 1)[1]
                src = root / inner
            else:
                src = root
            entries.append((rel, int(item.get("mode", "0644"), 8), src.read_bytes()))
    hashes = [item["cdhash"] for product in manifest["products"] for item in product["files"]
              if item.get("cdhash")]
    if len(hashes) < 3 or any(len(h) != 40 for h in hashes):
        raise SystemExit("merge-camera-runtime: expected 3 signed CDHashes, got %r" % hashes)

    files = read_addon(base_addon)
    names = {name for name, _, _ in files}
    added = 0
    for name, mode, body in entries:
        files = [f for f in files if f[0] != name]
        files.append((name, mode, body))
        if name not in names:
            added += 1
    out_addon = runtime / "gpu-addon.merged.bin"
    write_addon(out_addon, files)

    out_trust = runtime / "owner-trust.merged.bundle"
    subprocess.run([sys.executable, str(ws / "checkouts/UniXNU/scripts/trust-append-module.py"),
                    str(base_trust), str(out_trust)] + sorted(set(hashes)), check=True)
    (runtime / "camera-merged.json").write_text(json.dumps({
        "gpu_addon": str(out_addon), "trust_cache": str(out_trust),
        "camera_files": len(entries), "camera_cdhashes": sorted(set(hashes)),
    }, indent=2) + "\n")
    print("merge-camera-runtime: %s (%d files, +%d camera), %s" % (out_addon, len(files), added, out_trust))


if __name__ == "__main__":
    main()
