#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Stage the native Ath12kWifi wpa_supplicant and its LaunchDaemon for iPadOS 27.

Builds wpa_supplicant 2.12 with the pinned UniXNU-sheng Ath12kWifi `-Dsheng` backend
for iPadOS 27 (arm64e, 4 KiB page codesign by default to match iceland's 4K XNU kernel).
The daemon joins the merged `/System/Library/xpc/launchd.plist` cache and runs from
`/usr/libexec/unixnu-wpa_supplicant` (bind-mounted from `/private/var/ngpu/wifi-bin` by
`sheng-wifi-launchd-cache.patch`), connecting to `org.unixnu.wifi.control`.

Deliberately omits `firmware_prefix` from `report.json` because WCN7860 firmware
(`peach/bdwlan.elf` and `peach/regdb.bin`) is staged separately by
`scripts/stage-wifi-firmware.py` under `firmware_tools`.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys


def fail(message):
    raise SystemExit("build-wifi-userspace: " + message)


def find_ath12k_component():
    for parent in Path(__file__).resolve().parents:
        for rel in ("UniXNU-sheng/drivers/Ath12kWifi", "checkouts-ipados27/UniXNU-sheng/drivers/Ath12kWifi"):
            cand = parent / rel
            if (cand / "tools/build-supplicant.py").is_file():
                return cand
    fail("cannot locate UniXNU-sheng/drivers/Ath12kWifi/tools/build-supplicant.py")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("target", choices=("ios27", "macos27"))
    parser.add_argument("--page-size", choices=("4096", "16384"),
                        default=os.environ.get("UNIXNU_PAGE_SIZE", "4096"))
    args = parser.parse_args()
    if args.target != "ios27":
        fail("this overlay only ships the iPadOS 27 (ios27) Wi-Fi supplicant runtime")

    component = find_ath12k_component()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").unlink(missing_ok=True)

    env = dict(os.environ, PATH="/opt/homebrew/bin:" + os.environ.get("PATH", ""))
    subprocess.run([
        sys.executable, str(component / "tools/build-supplicant.py"), "--target", "ios",
    ], check=True, env=env)

    for name in ("bin", "etc/wifi", "daemons"):
        (out / name).mkdir(parents=True, exist_ok=True)

    src_bin = component / "out/wpa-ios/bin/wpa_supplicant"
    if not src_bin.is_file():
        fail("built wpa_supplicant missing: " + str(src_bin))
    binary = out / "bin/unixnu-wpa_supplicant"
    shutil.copy2(src_bin, binary)
    binary.chmod(0o755)

    entitlements = out / "entitlements.plist"
    # iOS/iPadOS places a daemon without this entitlement in a container.
    entitlements.write_bytes(plistlib.dumps(
        {"com.apple.private.security.no-container": True}, fmt=plistlib.FMT_XML))

    subprocess.run([
        "codesign", "--force", "--sign", "-", "--pagesize", args.page_size,
        "--identifier", "org.unixnu.wifi.supplicant",
        "--entitlements", str(entitlements), str(binary),
    ], check=True)
    subprocess.run(["codesign", "--verify", "--strict", str(binary)], check=True)
    detail = subprocess.run(["codesign", "--display", "--verbose=4", str(binary)],
                            check=True, capture_output=True, text=True).stderr
    match = re.search(r"^CDHash=([0-9a-f]{40})$", detail, re.M)
    if not match:
        fail("signed supplicant has no CDHash")

    conf = out / "etc/wifi/wpa_supplicant.conf"
    conf.write_text("# Networks arrive from the native Wi-Fi control channel.\nap_scan=1\n")
    conf.chmod(0o644)

    job = {
        "Label": "org.unixnu.wifi.supplicant",
        "ProgramArguments": [
            "/usr/libexec/unixnu-wpa_supplicant",
            "-Dsheng",
            "-ien0",
            "-c/private/var/ngpu/etc/wifi/wpa_supplicant.conf",
            "-q",
            "-s",
        ],
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 3,
        "UserName": "root",
        "Umask": 0o77,
        "ProcessType": "Interactive",
    }
    plist_path = out / "daemons/org.unixnu.wifi.supplicant.plist"
    plist_path.write_bytes(plistlib.dumps(job, fmt=plistlib.FMT_XML))
    plist_path.chmod(0o644)

    # Also build & sign /usr/libexec/unixnu-logd (read-only HTTP :8099 live log server)
    # so logs can be pulled directly from live iPadOS without rebooting to Android.
    logd_src = Path(__file__).resolve().parent / "unixnu_logd.c"
    if not logd_src.is_file():
        fail(f"missing live log daemon source: {logd_src}")
    sdk = subprocess.check_output(["xcrun", "--sdk", "iphoneos", "--show-sdk-path"], text=True, env=env).strip()
    logd_bin = out / "bin/unixnu-logd"
    subprocess.run([
        "xcrun", "--sdk", "iphoneos", "clang",
        "-target", "arm64e-apple-ios27.0", "-isysroot", sdk,
        "-O2", "-Wall", "-Werror",
        str(logd_src), "-o", str(logd_bin),
    ], check=True, env=env)
    logd_bin.chmod(0o755)
    subprocess.run([
        "codesign", "--force", "--sign", "-", "--pagesize", args.page_size,
        "--identifier", "org.unixnu.logd",
        "--entitlements", str(entitlements), str(logd_bin),
    ], check=True)
    subprocess.run(["codesign", "--verify", "--strict", str(logd_bin)], check=True)
    logd_detail = subprocess.run(["codesign", "--display", "--verbose=4", str(logd_bin)],
                                 check=True, capture_output=True, text=True).stderr
    logd_match = re.search(r"^CDHash=([0-9a-f]{40})$", logd_detail, re.M)
    if not logd_match:
        fail("signed unixnu-logd has no CDHash")
    logd_job = {
        "Label": "org.unixnu.logd",
        "ProgramArguments": ["/usr/libexec/unixnu-logd"],
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 3,
        "UserName": "root",
        "ProcessType": "Background",
    }
    logd_plist = out / "daemons/org.unixnu.logd.plist"
    logd_plist.write_bytes(plistlib.dumps(logd_job, fmt=plistlib.FMT_XML))
    logd_plist.chmod(0o644)

    files = [path for name in ("bin", "etc/wifi", "daemons")
             for path in sorted((out / name).rglob("*")) if path.is_file()]
    report = {
        "built": True,
        "target": args.target,
        "page_size": int(args.page_size),
        "cdhash": match[1],
        "logd_cdhash": logd_match[1],
        "hardware_verified": False,
        "daemons_prefix": "daemons",
        "files": {str(path.relative_to(out)): hashlib.sha256(path.read_bytes()).hexdigest()
                  for path in files},
        "supplicant": json.loads((component / "out/wpa-ios/report.json").read_text()),
    }
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"build-wifi-userspace: staged {out}; pagesize={args.page_size}; CDHash {match[1]}; logd {logd_match[1]}")


if __name__ == "__main__":
    main()
