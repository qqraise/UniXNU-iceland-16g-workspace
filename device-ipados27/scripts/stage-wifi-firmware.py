#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Stage the OPD2513 WCN7860 (Peach) Wi-Fi BDF and regulatory database for the boot add-on.

Usage: stage-wifi-firmware.py <output-dir> (called from build-boot-runtime.py firmware_tools).

Reads the machine-local OPD2513 firmware (never committed):
  inputs/wifi-fw/peach/bdwlan.elf (override with ICELAND_WIFI_FW_DIR)
  inputs/wifi-fw/peach/regdb.bin
Produces:
  <out>/wifi/peach/bdwlan.elf   WCN7860 board data (board.bin)
  <out>/wifi/peach/regdb.bin    WCN7860 regulatory database
  <out>/report.json             firmware_prefix=firmware/wifi, directory=wifi
The NGPUADD2 add-on installs firmware/wifi/ under /private/var/ngpu/firmware/wifi,
where IcelandWifiRuntime.cpp loads peach/bdwlan.elf (board.bin) and peach/regdb.bin
through sheng_fw_open/read/close. amss20.bin, phy_ucode20.elf, aux_ucode20.elf and
qdss_trace_config_v2.cfg are read directly from the stock modem partition
(modemraw:image/peach/...), so only the two files missing from that partition are
staged here.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

BOARD_NAME = "bdwlan.elf"
REGDB_NAME = "regdb.bin"
KNOWN_SHA256 = {
    BOARD_NAME: "b51db68389a12012d87d00b7173346683a089981c2cd436d46bb005e7ed37b74",
    REGDB_NAME: "5d115d782d89689bd79f9992aafd60ef8f7b079c5f6d59dc24131962debcfe14",
}
MIN_BYTES = {BOARD_NAME: 32 * 1024, REGDB_NAME: 4 * 1024}
MAX_BYTES = {BOARD_NAME: 2 * 1024 * 1024, REGDB_NAME: 512 * 1024}


def fail(message):
    raise SystemExit("stage-wifi-firmware: " + message)


def find_workspace_root():
    for parent in Path(__file__).resolve().parents:
        if (parent / "repos.env").is_file() or (parent / "inputs" / "wifi-fw").is_dir():
            return parent
    raise SystemExit("cannot locate workspace root (looking for repos.env / inputs/wifi-fw)")


def main():
    if len(sys.argv) != 2:
        fail("usage: stage-wifi-firmware.py <output-dir>")
    out = Path(sys.argv[1]).resolve()
    ws_root = find_workspace_root()
    env_dir = os.environ.get("ICELAND_WIFI_FW_DIR")
    candidates = []
    if env_dir:
        base = Path(env_dir).expanduser()
        candidates += [base, base / "peach"]
    candidates += [ws_root / "inputs" / "wifi-fw" / "peach", ws_root / "inputs" / "wifi-fw"]
    folder = next((c for c in candidates if (c / BOARD_NAME).is_file() and (c / REGDB_NAME).is_file()), None)
    if folder is None:
        fail("missing %s / %s; copy them from the tablet's /vendor/firmware_mnt/image/peach/ into %s "
             "(machine-local, never commit)" % (BOARD_NAME, REGDB_NAME, candidates[0]))

    staged = out / "wifi" / "peach"
    staged.mkdir(parents=True, exist_ok=True)
    files = []
    for name in (BOARD_NAME, REGDB_NAME):
        source = folder / name
        data = source.read_bytes()
        if not MIN_BYTES[name] <= len(data) <= MAX_BYTES[name]:
            fail("%s is %d bytes (expected %d..%d)" % (source, len(data), MIN_BYTES[name], MAX_BYTES[name]))
        if not any(data):
            fail("%s is all zero" % source)
        if name == BOARD_NAME and data[:4] != b"\x7fELF":
            fail("%s is not a 32-bit ELF board image" % source)
        digest = hashlib.sha256(data).hexdigest()
        expected = KNOWN_SHA256.get(name)
        if expected and digest != expected:
            print("stage-wifi-firmware: note: %s sha256 %s differs from the stock OPD2513 build %s"
                  % (name, digest[:16], expected[:16]))
        (staged / name).write_bytes(data)
        files.append({"name": name, "bytes": len(data), "sha256": digest})

    report = {
        "component": "wifi-firmware",
        "source": str(folder),
        "firmware_prefix": "firmware/wifi",
        "directory": "wifi",
        "files": files,
    }
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print("stage-wifi-firmware: staged %s (%d bytes) and %s (%d bytes)" %
          (BOARD_NAME, len((staged / BOARD_NAME).read_bytes()),
           REGDB_NAME, len((staged / REGDB_NAME).read_bytes())))


if __name__ == "__main__":
    main()
