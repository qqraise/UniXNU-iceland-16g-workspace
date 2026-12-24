#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Pack OPD2513 sensor config/registry files into a local SSCPACK1 blob.

Sources are the tablet's own /odm/etc/sensors/config, /vendor/etc/sensors/config,
/mnt/vendor/persist/sensors/registry and allowed /sys/devices/soc0 attributes.
The output contains unit calibration/identity-ish data and MUST stay under the
gitignored inputs/ (or build/); never commit it.
"""
import argparse
import hashlib
import os
import struct
import sys
import tarfile
from pathlib import Path, PurePosixPath

MAX_PACK = 4 << 20
SOC0_NAMES = {
    "soc_id", "revision", "machine", "family",
    "platform_subtype", "platform_subtype_id", "platform_version", "hw_platform",
}
ALLOWED_PREFIXES = (
    "/vendor/etc/sensors/",
    "/odm/etc/sensors/",
    "/odm/etc/sensor/",
    "/mnt/vendor/persist/sensors/",
)


def fail(message):
    raise SystemExit("pack-sensor-registry: " + message)


def allowed(path):
    if any(path.startswith(prefix) for prefix in ALLOWED_PREFIXES):
        return True
    if path.startswith("/sys/devices/soc0/"):
        return PurePosixPath(path).name in SOC0_NAMES
    return False


def clean_member(name):
    name = name.replace("\\", "/")
    path = PurePosixPath("/" + name.lstrip("./"))
    if ".." in path.parts or any(ord(c) < 32 or ord(c) == 127 for c in str(path)):
        fail(f"unsafe member name {name!r}")
    return str(path)


def add_file(files, path, data):
    if not allowed(path):
        return
    files[path] = data


def add_tar(files, tar_path):
    with tarfile.open(tar_path) as tar:
        for member in tar.getmembers():
            if not member.isfile():
                continue
            path = clean_member(member.name)
            if not allowed(path):
                continue
            stream = tar.extractfile(member)
            if stream is not None:
                add_file(files, path, stream.read())


def add_root(files, root):
    root = root.resolve()
    if not root.is_dir():
        fail(f"not a directory: {root}")
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            fail(f"symlink refused in local sensor input: {path}")
        if not path.is_file():
            continue
        target = "/" + path.relative_to(root).as_posix()
        if not allowed(target):
            continue
        add_file(files, target, path.read_bytes())


def add_soc0(files, path):
    for number, raw in enumerate(path.read_text().splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        name, sep, value = line.partition("=")
        if not sep or name not in SOC0_NAMES:
            fail(f"{path}:{number}: only whitelisted soc0 name=value allowed")
        add_file(files, "/sys/devices/soc0/" + name, (value.strip() + "\n").encode())


def pack(files):
    directories = {"/"}
    for path in files:
        parent = PurePosixPath(path).parent
        while str(parent) != "/":
            directories.add(str(parent))
            parent = parent.parent
    if directories & set(files):
        fail("file and directory share a path")
    names = sorted(directories | set(files), key=lambda s: s.encode())
    if len(names) > 8192:
        fail(f"too many entries: {len(names)}")
    offsets = {}
    area = b""
    for name in names:
        encoded = name.encode()
        if len(encoded) >= 256:
            fail(f"path too long: {name}")
        offsets[name] = len(area)
        area += encoded + b"\0"
    if len(area) > 0x100000:
        fail("name area exceeds 1 MiB")
    at = 32 + 24 * len(names) + len(area)
    table = b""
    bodies = []
    for name in names:
        if name in directories:
            table += struct.pack("<QQII", 0, 0, offsets[name], 1)
        else:
            body = files[name]
            table += struct.pack("<QQII", at, len(body), offsets[name], 0)
            bodies.append(body)
            at += len(body)
    if at > MAX_PACK:
        fail(f"pack is {at} bytes, exceeds 4 MiB kernel limit")
    head = table + area
    header = b"SSCPACK1" + struct.pack("<IIQII", len(names), len(area), at,
                                        sum(head) & 0xffffffff, 0)
    return header + head + b"".join(bodies)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tar", type=Path, help="tar of device paths (odm/, vendor/, mnt/, sys/)")
    parser.add_argument("--root", type=Path, help="directory containing odm/, vendor/, mnt/, sys/")
    parser.add_argument("--soc0", type=Path, help="name=value lines of /sys/devices/soc0")
    parser.add_argument("--out", type=Path, default=Path("inputs/sensors/registry.pack"))
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args()
    if not args.tar and not args.root:
        fail("give --tar or --root")
    files = {}
    if args.tar:
        add_tar(files, args.tar)
    if args.root:
        add_root(files, args.root)
    if args.soc0:
        add_soc0(files, args.soc0)
    if not files:
        fail("no allowed sensor/config files found")
    if not any(p.startswith("/vendor/etc/sensors/") or p.startswith("/odm/etc/sensor") for p in files):
        fail("missing sensor config files under vendor/odm")
    if not any(p.startswith("/mnt/vendor/persist/sensors/") for p in files):
        print("pack-sensor-registry: warning: no persist sensor registry files", file=sys.stderr)
    if "/sys/devices/soc0/soc_id" not in files:
        print("pack-sensor-registry: warning: no /sys/devices/soc0/soc_id", file=sys.stderr)
    blob = pack(files)
    if args.out.is_symlink():
        fail("refuse to write through symlink output")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(blob)
    os.chmod(args.out, 0o600)
    digest = hashlib.sha256(blob).hexdigest()
    print(f"pack-sensor-registry: {len(files)} files, {len(blob)} bytes, sha256 {digest[:16]} -> {args.out}")
    if args.list:
        for name in sorted(files):
            print(f"  {len(files[name]):9d} {name}")


if __name__ == "__main__":
    main()
