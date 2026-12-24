#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Validate a local OPD2513 SSCPACK1 sensor-registry blob's header (Phase M5)."""
import struct
import sys
from pathlib import Path

MAX_PACK = 4 << 20


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: check-sscpack1.py <registry.pack>")
    path = Path(sys.argv[1])
    if path.is_symlink() or not path.is_file():
        raise SystemExit(f"not a regular file: {path}")
    data = path.read_bytes()
    if len(data) < 32 or len(data) > MAX_PACK or data[:8] != b"SSCPACK1":
        raise SystemExit("not a <=4MiB SSCPACK1 pack")
    count, names, total, table_sum, reserved = struct.unpack_from("<IIQII", data, 8)
    if total != len(data) or names > 0x100000 or count > 8192 or count == 0 or reserved != 0:
        raise SystemExit(f"corrupt SSCPACK1 header entries={count} names={names} total={total} len={len(data)}")
    table_end = 32 + 24 * count
    if table_end + names > len(data):
        raise SystemExit("SSCPACK1 header/table area exceeds pack")
    for i in range(count):
        off, size, name_off, is_dir = struct.unpack_from("<QQII", data, 32 + 24 * i)
        if name_off >= names:
            raise SystemExit(f"entry {i}: invalid name offset {name_off}")
        if is_dir:
            if off != 0 or size != 0:
                raise SystemExit(f"entry {i}: directory carries data")
        else:
            if off < table_end + names or size > len(data) or off + size > len(data):
                raise SystemExit(f"entry {i}: data range {off}+{size} outside pack")
    if sum(data[32:table_end + names]) & 0xffffffff != table_sum:
        raise SystemExit("SSCPACK1 header checksum mismatch")
    print(f"entries={count} names={names} bytes={len(data)}")


if __name__ == "__main__":
    main()
