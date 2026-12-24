#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Assemble the Phase M5 UX install tree from verified userland artifacts.

Layout (shared by scripts/stage-m5-ux.sh and stage-m5-userland.py):
  Applications/ErhaiStatus.app
  usr/local/libexec/iceland-rotated
  Library/LaunchAgents/org.iceland.rotated.plist
  Library/Application Support/ErhaiStatus/profile.json5
  Library/Application Support/iceland-macos/{VERSION,NOTICE,cdhashes.txt}
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

CDHASH_RE = re.compile(r"^[0-9a-f]{40}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")


def fail(message):
    raise SystemExit("m5-ux-tree: " + message)


def find_workspace_root():
    for parent in Path(__file__).resolve().parents:
        if (parent / "repos-m5.env").is_file() and (parent / "configs/erhaistatus-iceland.json5").is_file():
            return parent
    raise SystemExit("m5-ux-tree: cannot locate workspace root")


def main():
    ws = find_workspace_root()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build-root", type=Path, default=ws / "build/m5-userland")
    parser.add_argument("--dest", type=Path, required=True)
    args = parser.parse_args()
    build_root = args.build_root.resolve()
    dest = args.dest.resolve()
    manifest_path = build_root / "m5-userland-manifest.json"
    if not manifest_path.is_file():
        fail(f"missing manifest {manifest_path}; run scripts/build-m5-userland.sh first")
    manifest = json.loads(manifest_path.read_text())
    if manifest.get("pagesize") != 4096:
        fail("manifest is not a 4 KiB M5 userland manifest")
    commit = manifest.get("erhaistatus", {}).get("commit", "")
    if not COMMIT_RE.fullmatch(commit):
        fail("manifest ErhaiStatus commit is not a full 40-hex SHA")
    products = {p["name"]: p for p in manifest.get("products", [])}
    for name in ("ErhaiStatus.app", "iceland-rotated"):
        if name not in products:
            fail(f"manifest missing product {name}")
    app_src = build_root / products["ErhaiStatus.app"]["path"]
    rot_src = build_root / products["iceland-rotated"]["path"]
    if not app_src.is_dir() or not rot_src.is_file():
        fail("build artifacts are missing; run scripts/build-m5-userland.sh --force")
    recorded = sorted({f["cdhash"] for p in products.values() for f in p["files"]})
    if len(recorded) != 2 or any(not CDHASH_RE.fullmatch(h) for h in recorded):
        fail(f"manifest expected 2 40-hex CDHashes, got {recorded!r}")

    helper = ws / "scripts/checks/check-m5-macho.py"
    proc = subprocess.run([sys.executable, str(helper), "--json",
                           "--require-identifier", "org.erhai.status",
                           "--require-identifier", "org.iceland.rotated",
                           str(app_src), str(rot_src)],
                          check=True, capture_output=True, text=True)
    fresh = json.loads(proc.stdout)
    fresh_hashes = sorted({f["cdhash"] for f in fresh["files"]})
    if fresh_hashes != recorded:
        fail(f"artifact CDHashes {fresh_hashes} differ from manifest {recorded}; rebuild with --force")

    # Build the install tree.
    if dest.exists():
        shutil.rmtree(dest)
    (dest / "Applications").mkdir(parents=True)
    (dest / "usr/local/libexec").mkdir(parents=True)
    (dest / "Library/LaunchAgents").mkdir(parents=True)
    (dest / "Library/Application Support/ErhaiStatus").mkdir(parents=True)
    (dest / "Library/Application Support/iceland-macos").mkdir(parents=True)

    shutil.copytree(app_src, dest / "Applications/ErhaiStatus.app", symlinks=False)
    shutil.copy2(rot_src, dest / "usr/local/libexec/iceland-rotated")
    (dest / "usr/local/libexec/iceland-rotated").chmod(0o755)
    shutil.copy2(ws / "tools/iceland-rotated/org.iceland.rotated.plist",
                 dest / "Library/LaunchAgents/org.iceland.rotated.plist")
    (dest / "Library/LaunchAgents/org.iceland.rotated.plist").chmod(0o644)
    shutil.copy2(ws / "configs/erhaistatus-iceland.json5",
                 dest / "Library/Application Support/ErhaiStatus/profile.json5")
    (dest / "Library/Application Support/ErhaiStatus/profile.json5").chmod(0o644)

    platform_dir = dest / "Library/Application Support/iceland-macos"
    (platform_dir / "VERSION").write_text(f"Phase M5\ncommit={commit}\n")
    (platform_dir / "NOTICE").write_text(
        "ErhaiStatus is Copyright (c) 2026 yzddmr6 and contributors, BSD-2-Clause-Patent.\n"
        f"Built from pinned source https://github.com/yzddmr6/ErhaiStatus @ {commit}\n"
        "This device profile and iceland-rotated agent are part of the UniXNU-iceland Phase M5 workspace.\n"
        "ErhaiStatus.app and iceland-rotated are ad-hoc signed with 4 KiB pages and must be listed in\n"
        "the owner trust cache (stage-m5-userland.py feeds their CDHashes through the boot add-on).\n")
    (platform_dir / "cdhashes.txt").write_text("\n".join(recorded) + "\n")
    print(f"m5-ux-tree: staged {dest} (ErhaiStatus @ {commit[:12]}, {len(recorded)} CDHashes)")


if __name__ == "__main__":
    main()
