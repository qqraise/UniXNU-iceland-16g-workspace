#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Stage Phase M5 UX userland into the boot add-on (firmware/ux/).

Called by build-boot-runtime.py via [payload.runtime].firmware_tools. It runs
scripts/build-m5-userland.sh (source build of ErhaiStatus @ pinned commit plus
iceland-rotated, both 4 KiB ad-hoc signed), verifies their 40-hex CDHashes,
and copies the install tree under out/firmware/ux. build-boot-runtime.py then
merges firmware/ into the Data add-on and addon_hashes() automatically appends
both CDHashes to owner-trust.bundle / kernel.macho.trustcache.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

CDHASH_RE = re.compile(r"^[0-9a-f]{40}$")


def find_workspace_root():
    for parent in Path(__file__).resolve().parents:
        if (parent / "repos-m5.env").is_file() and (parent / "scripts/build-m5-userland.sh").is_file():
            return parent
    raise SystemExit("stage-m5-userland: cannot locate workspace root")


def main():
    if len(sys.argv) != 2:
        raise SystemExit("usage: stage-m5-userland.py <output-dir>")
    out = Path(sys.argv[1]).resolve()
    ws = find_workspace_root()
    subprocess.run(["bash", str(ws / "scripts/build-m5-userland.sh")], check=True)
    manifest_path = ws / "build/m5-userland/m5-userland-manifest.json"
    manifest = json.loads(manifest_path.read_text())
    cdhashes = manifest.get("cdhashes", [])
    if len(cdhashes) < 2 or any(not CDHASH_RE.fullmatch(h) for h in cdhashes):
        raise SystemExit("stage-m5-userland: expected >=2 40-hex CDHashes, got %r" % (cdhashes,))
    tree = out / "firmware/ux"
    subprocess.run([sys.executable, str(ws / "scripts/m5-ux-tree.py"),
                    "--dest", str(tree)], check=True)
    report = {
        "component": "m5-userland",
        "firmware_prefix": "firmware",
        "directory": "firmware",
        "install_prefix": "/private/var/ngpu/firmware/ux",
        "erhaistatus_commit": manifest["erhaistatus"]["commit"],
        "pagesize": 4096,
        "cdhashes": cdhashes,
        "products": [
            {"name": p["name"], "path": p["path"],
             "cdhashes": [f["cdhash"] for f in p["files"]]}
            for p in manifest["products"]
        ],
    }
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print("stage-m5-userland: staged firmware/ux with %d 4 KiB-signed CDHashes for owner trust"
          % len(cdhashes))


if __name__ == "__main__":
    main()
