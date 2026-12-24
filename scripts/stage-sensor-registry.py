#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Stage the machine-local OPD2513 SSCPACK1 sensor registry into the boot add-on (Phase M5).

Called by build-boot-runtime.py via [payload.runtime].firmware_tools <output-dir>.
Reads inputs/sensors/registry.pack (or ICELAND_SENSOR_REGISTRY_PACK), validates the
SSCPACK1 header, and stages it as firmware/sensors/registry.pack. Never commits the pack.
"""
import hashlib
import json
import os
import struct
import sys
from pathlib import Path

MAX_PACK = 4 << 20


def fail(message):
    raise SystemExit("stage-sensor-registry: " + message)


def find_workspace_root():
    for parent in Path(__file__).resolve().parents:
        if (parent / "repos-m5.env").is_file() or (parent / "inputs" / "sensors").is_dir():
            return parent
    raise SystemExit("stage-sensor-registry: cannot locate workspace root")


def main():
    if len(sys.argv) != 2:
        fail("usage: stage-sensor-registry.py <output-dir>")
    out = Path(sys.argv[1]).resolve()
    ws = find_workspace_root()
    env_path = os.environ.get("ICELAND_SENSOR_REGISTRY_PACK")
    candidates = [Path(env_path).expanduser()] if env_path else [
        ws / "inputs" / "sensors" / "registry.pack",
        ws / "local" / "sensors" / "registry.pack",
    ]
    source = next((p for p in candidates if p.is_file()), None)
    if source is None:
        fail("missing sensor registry pack; run ./scripts/extract-opd2513-sensor-registry.sh "
             "from an adb-rooted OPD2513 (machine-local, never commit), expected %s" % candidates[0])
    data = source.read_bytes()
    if len(data) < 32 or len(data) > MAX_PACK or data[:8] != b"SSCPACK1":
        fail(f"{source} is not a valid <=4MiB SSCPACK1 pack")
    count, names, total, total_ok, reserved = struct.unpack_from("<IIQII", data, 8)
    if (total != len(data) or names > 0x100000 or count == 0 or count > 8192 or reserved != 0 or
            32 + count * 24 + names > len(data)):
        fail(f"{source}: corrupt SSCPACK1 header (entries={count} names={names} total={total} len={len(data)})")
    digest = hashlib.sha256(data).hexdigest()
    dest = out / "firmware" / "sensors"
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "registry.pack").write_bytes(data)
    os.chmod(dest / "registry.pack", 0o600)
    report = {
        "component": "sensor-registry",
        "source": str(source),
        "firmware_prefix": "firmware",
        "directory": "firmware",
        "install_path": "/private/var/ngpu/firmware/sensors/registry.pack",
        "entries": count,
        "files": [{"name": "sensors/registry.pack", "bytes": len(data), "sha256": digest}],
    }
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print("stage-sensor-registry: staged sensors/registry.pack (%d bytes, sha256 %s)" %
          (len(data), digest[:16]))


if __name__ == "__main__":
    main()
