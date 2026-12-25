#!/usr/bin/env python3
# SPDX-License-Identifier: BSD-2-Clause-Patent
"""Phase M5 static configuration gate (plan_macos.md + phase-m5-acceptance.md).

Validates board wiring, telemetry/boot mailbox, charge-limit and sleep guard,
ALS/orientation/touch rotation fixes, OPD2513 FastRPC + SSCPACK1 registry
pipeline, source-built ErhaiStatus + 4 KiB signatures + Owner TrustCache
integration, profile/daemon preference sync, staging scripts and docs.
"""
import argparse
import json
import os
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # macOS /usr/bin/python3 can be 3.9; re-exec Homebrew Python if present.
    for _py in ('/opt/homebrew/bin/python3', '/opt/homebrew/opt/python@3.14/bin/python3', '/usr/local/bin/python3'):
        if os.path.isfile(_py) and os.path.realpath(_py) != os.path.realpath(sys.executable):
            os.execv(_py, [_py, __file__] + sys.argv[1:])
    sys.exit('check-m5-config: Python >= 3.11 required (tomllib); run with /opt/homebrew/bin/python3')

WS = Path(__file__).resolve().parents[2]
ICELAND = WS / "checkouts/UniXNU-iceland"
SHENG = WS / "checkouts/UniXNU-sheng"
ERRORS = []
CHECKS = 0


def need(cond, msg):
    global CHECKS
    CHECKS += 1
    if not cond:
        ERRORS.append(msg)


def text(path):
    if not path.is_file():
        ERRORS.append("missing file: %s" % path)
        return ""
    return path.read_text(errors="replace")


def has_all(src, tokens, label):
    for token in tokens:
        need(token in src, "%s missing %s" % (label, token))


def has_none(src, tokens, label):
    for token in tokens:
        need(token not in src, "%s must not contain %s" % (label, token))


def block(src, start, end):
    i = src.find(start)
    if i < 0:
        return ""
    j = src.find(end, i + len(start))
    return src[i:] if j < 0 else src[i:j]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--allow-injected-identity", action="store_true")
    ap.parse_args()

    # ---- Board / boot args / DMA reservations ----
    board_raw = text(ICELAND / "board.toml")
    try:
        board = tomllib.loads(board_raw)
    except Exception as exc:
        ERRORS.append("board.toml parse failed: %s" % exc)
        board = {}
    args = board.get("payload", {}).get("kernel_args", [])
    joined = " ".join(args)
    need("als=2" in args, "board.toml kernel_args missing als=2")
    need(len(args) == len(set(args)), "board.toml kernel_args has duplicates")
    need(len(joined) <= 1000, "board.toml kernel_args too long (%d bytes)" % len(joined))
    for required in ("awdl=1", "icecam=5", "icevideo=1", "icepen=1", "native-ufs-wb=1",
                     "iceufs_reset=1", "iceufs_trim=1", "iceufs_q31=1"):
        need(required in args, "board.toml lost %s" % required)
    reserved = board.get("payload", {}).get("adt", {}).get("owned_memory_outside_reserved", [])
    need("0xac000000:0x00100000" in reserved and "0xb0000000:0x08000000" in reserved,
         "board.toml lost audio/Wi-Fi DMA reservations")
    need(not any("0xd000" in r for r in reserved),
         "board.toml must not reserve SM8550 0xd0000000 FastRPC window")
    need("IcelandFastRpc" in board_raw and "0xd0000000" not in board_raw,
         "board.toml must describe OPD2513 FastRPC low DMA, not Sheng 0xd0000000")
    fw_tools = board.get("payload", {}).get("runtime", {}).get("firmware_tools", [])
    for tool in ("scripts/stage-video-firmware.py", "scripts/stage-camera-userland.py",
                 "scripts/stage-sensor-registry.py", "scripts/stage-m5-userland.py",
                 "scripts/stage-bluetooth-firmware.py"):
        need(tool in fw_tools, "board.toml runtime.firmware_tools missing %s" % tool)

    # ---- Telemetry + boot mailbox ----
    tel = text(ICELAND / "package/power/IcelandTelemetry.cpp")
    has_all(tel, [
        "IcelandTelemetry", "IcelandBootMailbox", "IcelandTelemetry.cpp",
        "cpu0-current-mhz", "cpu1-max-mhz",
        "cpu0-limit-mhz", "cpu1-limit-mhz", "cpu-temp-deci-c", "cpu-speed-limit-pct",
        "gpu-current-mhz", "gpu-max-mhz", "gpu-limit-mhz", "gpu-temp-deci-c",
        "skin-temp-mc", "charge-limit-percent", "orientation-seq", "orientation-edge",
        "charge-limit-request", "touch-rotation", "callerPrivilege",
        "kIOClientPrivilegeAdministrator", "messageClients(kIOMessageServicePropertyChange",
        "iceland_battery_set_charge_limit", "iceland_touch_set_rotation",
        "have-android", "have-linux", "request-next", "pending-next",
        "iceland_telemetry_probe",
    ], "IcelandTelemetry.cpp")
    need("strcasecmp(name, \"android\")" in tel, "IcelandBootMailbox must accept request-next=android")
    need("kCallerConsole" in tel and '"console"' in tel,
         "IcelandTelemetry must allow console user writes")

    # ---- Battery / charge limit / sleep fast-charge guard ----
    batt = text(ICELAND / "package/power/IcelandBatteryProbe.cpp")
    has_all(batt, [
        "gChargeLimitPct", "gChargeLimitDirty", "gLiveChargeHeld", "hold_charge",
        "chargeLimitValid", "bmLimitHeld", "bmCheckLimit", "bmRefresh",
        "charge-limit", "ChargeLimit", "BaldurHoldCharge",
        "iceland_battery_set_charge_limit", "iceland_battery_get_charge_limit",
        "kIOPMPSAdapterDetailsDescriptionKey", "SuperVOOC", "PowerTelemetryData",
        "SystemPowerIn", "BatteryPower", "SystemLoad",
    ], "IcelandBatteryProbe.cpp")
    need('setFlag("BaldurHoldCharge", s.hold_charge != 0)' in batt,
         "BaldurHoldCharge must use snapshot bmLimitHeld hysteresis")
    need("__atomic_exchange_n(&gChargeLimitDirty, 0u, __ATOMIC_ACQ_REL)" in batt and
         "bmCheckLimit(&c->bm);" in batt and "bmRefresh(&c->bm, 0);" in batt,
         "charge-limit dirty flag must trigger immediate bmCheckLimit+bmRefresh")
    setter = block(batt, "extern \"C\" void iceland_battery_set_charge_limit", "extern \"C\" void iceland_battery_probe")
    has_all(setter, ["__atomic_store_n(&gChargeLimitDirty, 1u, __ATOMIC_RELEASE)"],
            "iceland_battery_set_charge_limit")
    sleep_fc = block(batt, "extern \"C\" void iceland_battmgr_prepare_sleep_fastcharge", "extern \"C\" uint32_t iceland_battery_get_charge_limit")
    has_all(sleep_fc, ["const uint32_t limitPct = bmChargeLimitPct();", "limitHeld",
                       "iceland_battmgr_oem_set_sync(kOemPropChgEn, 0u, &rcStop);"],
            "iceland_battmgr_prepare_sleep_fastcharge")
    need(sleep_fc.find("if (limitHeld)") != -1 and
         sleep_fc.find("if (limitHeld)") < sleep_fc.find("kOemPropChgEn, 1u"),
         "sleep fast-charge must check limitHeld before enabling OPLUS_CHG_EN=1")
    svooc = text(ICELAND / "package/power/IcelandSuperVooc.cpp")
    has_all(svooc, ["iceland_battery_get_charge_limit", "charge-limit"], "IcelandSuperVooc.cpp")
    cpu = text(ICELAND / "package/power/IcelandCpuFreqProbe.cpp")
    has_all(cpu, ["gCpuLiveLimitMHz", "iceland_cpu_limit_mhz"], "IcelandCpuFreqProbe.cpp")
    gpu = text(ICELAND / "package/adreno840/IcelandGpuPower.cpp")
    has_all(gpu, ["gGpuLiveLimitMHz", "iceland_gpu_limit_mhz"], "IcelandGpuPower.cpp")
    thermal = text(ICELAND / "package/power/IcelandThermalLevel.cpp")
    has_all(thermal, ["iceland_thermal_speed_limit_pct"], "IcelandThermalLevel.cpp")
    bpower = text(ICELAND / "package/power/build_power.py")
    has_all(bpower, ["IcelandTelemetry.cpp", "tel_late", "IcelandTelemetry.late.o"], "build_power.py")
    plat = text(ICELAND / "package/power/IcelandPlatformPower.cpp")
    has_all(plat, ["iceland_telemetry_probe();"], "IcelandPlatformPower.cpp")

    # ---- ALS backlight thread safety + manual notify ----
    bl = text(ICELAND / "package/power/IcelandBacklight.cpp")
    has_all(bl, ["sheng_backlight_set_als", "sheng_als_now_ms", "applyAls", "alsKick",
                 "sheng_als_notify_manual", "sheng_als_notify_display",
                 "sheng_als_hid_active", "loop->runAction(&IcelandBacklight::alsKick, self)",
                 "const bool alsHidOwned = &sheng_als_hid_active && sheng_als_hid_active();"],
            "IcelandBacklight.cpp")
    apply_als = block(bl, "static void applyAls(int32_t nits_16_16)", "private:")
    need(apply_als != "", "IcelandBacklight applyAls block missing")
    has_none(apply_als, ["publishParams", "setTimeoutUS"], "IcelandBacklight::applyAls")
    req_fired = block(bl, "static void reqFired(OSObject *owner", "static void powerFired")
    has_all(req_fired, ["self->publishParams(goal);", "self->beginFade(goal"],
            "IcelandBacklight::reqFired")
    need("!alsHidOwned" in bl, "sheng_als_notify_manual must be suppressed while ALS HID owns brightness")

    # ---- QSH ALS debounce / HID service ----
    als_hid = text(SHENG / "package/ShengAlsHidService.cpp")
    has_all(als_hid, ["als-calm", "AlsCalm", "AlsTeller", "gCalm.step", "gTeller.due",
                      "1500u", "3000u", "2000u", "100u", "native_als_hid_stats",
                      'manufacturerStr = OSString::withCString("OnePlus");'],
            "ShengAlsHidService.cpp")
    has_none(als_hid, ['withCString("Xiaomi")'], "ShengAlsHidService.cpp")
    als_c = text(SHENG / "package/ShengAls.c")
    has_all(als_c, ["sheng_als_hid_active", "sheng_backlight_set_als"], "ShengAls.c")
    qrtr = text(SHENG / "package/ShengQrtr.c")
    has_all(qrtr, ["sheng_als_attach", "iceland_orientation_attach",
                   "SHENG_QRTR_MAX_SERVICE_HOOKS", "sheng_qrtr_service_dispatch",
                   "sheng_tftp_attach", "sheng_fastrpc_start"], "ShengQrtr.c")
    adsp = text(ICELAND / "package/audio/IcelandAdspProbe.cpp")
    has_all(adsp, ["sheng_qrtr_start", "iceland_adsp_start"], "IcelandAdspProbe.cpp")
    hidprobe = text(ICELAND / "package/touch/IcelandHidProbe.cpp")
    has_all(hidprobe, ["sheng_als_hid_static_init", "sheng_als_hid_allocate",
                       'metaCast("IOHIDEventService")', "alsMode", "sheng_als_hid_allocate()"],
            "IcelandHidProbe.cpp")

    # ---- OPD2513 FastRPC + SSCPACK1 sensor registry (P0-1) ----
    fast = text(ICELAND / "package/sensors/IcelandFastRpc.cpp")
    has_all(fast, ["IcelandSmmuBypass.h", "IcelandSensorsVfs.h", "SSCPACK1",
                   "0xac020000ull", "0xac030000ull",
                   "{ 0x1003u, 0x80u }", "{ 0x1043u, 0x20u }",
                   "{ 0x1005u, 0x80u }", "{ 0x1045u, 0x20u }",
                   "/private/var/ngpu/firmware/sensors/registry.pack",
                   "compute-cb@1", "compute-cb@3"],
            "IcelandFastRpc.cpp")
    has_none(fast, ["ShengSensorsRegistryData", "ShengSensorsRegistryData.h",
                    "0xd0020000", "0xd0030000", "AppsSmmuLock",
                    "0x070u", "0x074u", "TLBIALLNSNH"],
             "IcelandFastRpc.cpp")
    vfs_h = text(ICELAND / "package/sensors/IcelandSensorsVfs.h")
    has_all(vfs_h, ["ShengSensorsVfs", "SSCPACK1", "/sys/devices/soc0/",
                    "mnt/vendor/persist/sensors/registry"],
            "IcelandSensorsVfs.h")
    sensors_build = text(ICELAND / "package/sensors/build_sensors.py")
    has_all(sensors_build, ["QcomQrtr.c", "ShengQrtr.c", "ShengAls.c", "ShengTftp.c",
                            "IcelandOrientation.c", "IcelandFastRpc.cpp",
                            "ShengAlsHidService.cpp", "hid-event-service-26C5035r.json",
                            "als-hid-bindings.S", "IOHIDEventService"],
            "build_sensors.py")
    has_none(sensors_build, ["ShengFastRpc.cpp"], "build_sensors.py")
    legacy = text(ICELAND / "package/build-iceland-legacy-display.py")
    has_all(legacy, ["build_sensors_objects", "sensor_objs", "*sensor_objs"],
            "build-iceland-legacy-display.py")
    pmap = text(ICELAND / "patches/xnu-12377/iceland-wifi-dma-normal-nc.patch")
    need(pmap.count("0xac000000ULL") >= 2 and pmap.count("0xac100000ULL") >= 2,
         "iceland-wifi-dma-normal-nc.patch must allow 0xac000000..0xac100000 in both WCOMB branches")
    has_none(pmap, ["0xd0000000", "0xd0070000"], "iceland-wifi-dma-normal-nc.patch")
    packer = text(WS / "scripts/pack-sensor-registry.py")
    has_all(packer, ["SSCPACK1", "/vendor/etc/sensors/", "/odm/etc/sensors/",
                     "/mnt/vendor/persist/sensors/", "/sys/devices/soc0/"],
            "scripts/pack-sensor-registry.py")
    extract = text(WS / "scripts/extract-opd2513-sensor-registry.sh")
    has_all(extract, ["--from-dir", "--tar", "--soc0", "pack-sensor-registry.py",
                      "mnt/vendor/persist/sensors/registry"],
            "scripts/extract-opd2513-sensor-registry.sh")
    stage_sensor = text(WS / "scripts/stage-sensor-registry.py")
    has_all(stage_sensor, ["SSCPACK1", "firmware/sensors/registry.pack", "report.json"],
            "scripts/stage-sensor-registry.py")
    check_inputs = text(WS / "scripts/check-inputs.sh")
    has_all(check_inputs, ["2c. OPD2513 Sensor Registry Pack (SSCPACK1)",
                           "check-sscpack1.py"], "scripts/check-inputs.sh")
    need((WS / "scripts/checks/check-sscpack1.py").is_file(), "missing check-sscpack1.py")

    # ---- Orientation sleep reset + touch/pen rotation (P1-5, P1-8) ----
    ori_c = text(ICELAND / "package/sensors/IcelandOrientation.c")
    has_all(ori_c, ["ORIENT_CLIENT_PORT 0x4002u", '"accel"', "ORIENT_HZ_25_BITS",
                    "sno_update", "edge_of_state", "accel_ios_fixed",
                    "iceland_orientation_edge", "iceland_orientation_seq",
                    "iceland_orientation_attach", "iceland-orient-axes",
                    "iceland_orientation_edge_name", "uint8_t asleep",
                    "void iceland_orientation_sleep(bool asleep)",
                    "sno_init(&gOri.sno);",
                    "if (__atomic_load_n(&gOri.asleep, __ATOMIC_ACQUIRE)) return;"],
            "IcelandOrientation.c")
    sleep_c = text(ICELAND / "package/power/IcelandSleep.cpp")
    has_all(sleep_c, ["iceland_orientation_sleep(bool asleep)",
                      "if (iceland_orientation_sleep) iceland_orientation_sleep(true);",
                      "if (iceland_orientation_sleep) iceland_orientation_sleep(false);"],
            "IcelandSleep.cpp")
    touch = text(ICELAND / "package/touch/IcelandTouchProbe.cpp")
    has_all(touch, ["gPendingRotationDeg", "native_touch_rotated", "native_touch_rotation_deg",
                    "iceland_touch_set_rotation", "rotateCoordinates", "const int32_t dispRot =",
                    "case 90:", "case 180:", "case 270:",
                    "rotateCoordinates(rx, ry, kPenHidMax, kPenHidMax, dispRot)",
                    "pending != effective", "prevCount == 0u && !pen.inRange",
                    "gTouchAsleep, __ATOMIC_ACQUIRE) == 0u"],
            "IcelandTouchProbe.cpp")
    rot_setter = block(touch, "extern \"C\" void iceland_touch_set_rotation",
                       "static void (*gTouchSinkFn)")
    need(rot_setter != "" and "gPendingRotationDeg" in rot_setter and
         "gTouchRotationDeg" not in rot_setter and "native_touch_rotated" not in rot_setter,
         "iceland_touch_set_rotation must only latch gPendingRotationDeg")
    pub_fingers = block(touch, "void publishFingers", "void publishPen")
    need("__atomic_store_n(&native_touch_rotated" in pub_fingers,
         "publishFingers must write native_touch_rotated inside seqlock")
    pen_block = block(touch, "void penFrame", "bool penPalmActive")
    has_all(pen_block, ["const int32_t dispRot =",
                        "case 90:  { const int32_t nx = -ty, ny = tx;",
                        "rotateCoordinates(rx, ry, kPenHidMax, kPenHidMax, dispRot)"],
            "penFrame tilt/coords rotation")
    native_hid = text(SHENG / "drivers/ShengHidInput/NativeHidInput.cpp")
    has_all(native_hid, ["native_touch_rotated", "maxX=rotated?20320u:30480u",
                         "maxY=rotated?30480u:20320u", "transformCoordinate(xs[i],maxX)"],
            "NativeHidInput.cpp")
    r_at = native_hid.find("const uint32_t rotated=")
    chk_at = native_hid.find("if(native_touch_seq!=before)")
    need(r_at >= 0 and chk_at > r_at,
         "NativeHidInput must read native_touch_rotated before final seqlock check")

    # ---- Fixture ----
    fixture = text(ICELAND / "package/hid-event-service-26C5035r.json")
    try:
        fx = json.loads(fixture)
        need(fx.get("kernelcache_sha256") == "d1003b5143ffd88439b4d45b6017f587171cfe6855660bed05370a2ea5db9fe9",
             "hid-event-service fixture kernelcache SHA mismatch")
        need(len(fx.get("slots", [])) > 100 and "17IOHIDEventService" in fixture and
             "__ZTV17IOHIDEventService" in fixture, "hid-event-service fixture incomplete")
    except Exception as exc:
        need(False, "hid-event-service fixture invalid JSON: %s" % exc)

    # ---- Pins / setup ----
    repos = text(WS / "repos-m5.env")
    has_all(repos, ["ERHAISTATUS_URL", "ERHAISTATUS_COMMIT", "ERHAISTATUS_COMMIT:-07e3f6b6534802da805cb388b4a336e1a9494b5a",
                    "QSH_SENSORS_COMMIT", "QSH_ALS_REF_COMMIT", "ROTATE_REF_COMMIT"],
            "repos-m5.env")
    has_none(repos, ["ERHAISTATUS_RELEASE_URL", "ERHAISTATUS_VERSION", "ErhaiStatus-1.1.0",
                     "releases/download"], "repos-m5.env")
    need("repos-m5.env" in text(WS / "repos.env"), "repos.env must source repos-m5.env")
    setup = text(WS / "scripts/setup-workspace.sh")
    has_all(setup, ["checkouts/ErhaiStatus", "ERHAISTATUS_URL", "ERHAISTATUS_COMMIT",
                    "apply-m5-fixes.sh"], "scripts/setup-workspace.sh")

    # ---- Profile / daemon / staging ----
    profile = text(WS / "configs/erhaistatus-iceland.json5")
    has_all(profile, ["schema: 1", "IcelandTelemetry", "cpu{i}-current-mhz",
                      "cpu{i}-max-mhz", "cpu{i}-limit-mhz", "gpu-max-mhz", "skin-temp-mc",
                      "fast_charge: \"VOOC\"", "auto-rotate", "org.iceland.rotated",
                      "Locked", "invert: true", "notify: \"org.iceland.rotated.prefs\"",
                      "charge-limit", "Charge Limit 80%", "preference-toggle",
                      'domain: "org.iceland.power"', 'key: "ChargeLimit80"',
                      'notify: "org.iceland.power.prefs"',
                      'github: "UniXNU/UniXNU"',
                      'directory: "/Library/Application Support/iceland-macos"',
                      "IcelandBootMailbox", "request-next", "pending-next",
                      "have-android", "cancel_value: \"none\""],
            "configs/erhaistatus-iceland.json5")
    has_none(profile, ["iokit-level", "levels: [80]", "upgrade:",
                       'directory: "/Library/Application Support/ErhaiStatus"'],
             "configs/erhaistatus-iceland.json5")
    daemon = text(WS / "tools/iceland-rotated/iceland-rotated.m")
    has_all(daemon, ["MonitorPanel", "MPDisplayMgr", "displayWithID:", "canChangeOrientation",
                     "setOrientation:", "CGDisplayRotation", "orientation-edge",
                     "orientation-seq", "touch-rotation", "org.iceland.rotated",
                     "Locked", "PREFS_NOTIFICATION", "iceland-rotate-settle",
                     "iceland-rotate-interval", "iceland-rotate-map", "iceland-rotate",
                     'CHARGE_DOMAIN "org.iceland.power"', 'CHARGE_KEY "ChargeLimit80"',
                     'CHARGE_NOTIFY "org.iceland.power.prefs"', 'CHARGE_PROPERTY "charge-limit-request"',
                     "CHARGE_LEVEL_PCT 80", "syncChargeLimit", "pushChargeLimit",
                     "notify_register_dispatch(CHARGE_NOTIFY"],
            "iceland-rotated.m")
    need('if (!gLevel) { note("iceland-rotate=0: not running"); return 0; }' not in daemon,
         "iceland-rotated must keep running for charge-limit sync when rotation is off")
    need(daemon.count("syncChargeLimit();") >= 3,
         "iceland-rotated must sync charge-limit at startup, telemetry change and preference notify")
    rotated_build = text(WS / "tools/iceland-rotated/build.sh")
    has_all(rotated_build, ["--check", "iceland-rotated.m", "-fobjc-arc",
                            "org.iceland.rotated.plist", "codesign", "--pagesize 4096",
                            'OUT="${1:-$WS_ROOT/build/iceland-rotated}"'],
            "tools/iceland-rotated/build.sh")
    has_none(rotated_build, ["$ROOT/build", "|| true"], "tools/iceland-rotated/build.sh")
    need(not (WS / "tools/iceland-rotated/build").exists(),
         "tools/iceland-rotated/build must not contain stale binaries; output goes to build/")
    plist = text(WS / "tools/iceland-rotated/org.iceland.rotated.plist")
    has_all(plist, ["org.iceland.rotated", "/usr/local/libexec/iceland-rotated",
                    "LoginWindow", "Aqua", "SuccessfulExit"], "iceland-rotated plist")

    userland_build = text(WS / "scripts/build-m5-userland.sh")
    has_all(userland_build, ["--check", "--force", "ErhaiStatus", "build.py",
                             "ERHAISTATUS_COMMIT", "--pagesize 4096",
                             "check-m5-macho.py", "m5-userland-manifest.json",
                             "cdhashes", "org.erhai.status", "org.iceland.rotated"],
            "scripts/build-m5-userland.sh")
    has_none(userland_build, ["ERHAISTATUS_RELEASE_URL", "ErhaiStatus-1.1.0",
                              "releases/download", "curl "], "scripts/build-m5-userland.sh")
    macho = text(WS / "scripts/checks/check-m5-macho.py")
    has_all(macho, ["pageSize", "PAGE_SHIFT = 12", "codesign", "CDHash",
                    "LC_CODE_SIGNATURE"], "scripts/checks/check-m5-macho.py")
    stage_fw = text(WS / "scripts/stage-m5-userland.py")
    has_all(stage_fw, ["build-m5-userland.sh", "m5-ux-tree.py", "firmware/ux",
                       "report.json", "cdhashes", "install_prefix",
                       "/private/var/ngpu/firmware/ux"], "scripts/stage-m5-userland.py")
    tree_py = text(WS / "scripts/m5-ux-tree.py")
    has_all(tree_py, ["ErhaiStatus.app", "iceland-rotated", "iceland-macos",
                      "VERSION", "NOTICE", "cdhashes.txt", "profile.json5",
                      "check-m5-macho.py"], "scripts/m5-ux-tree.py")
    stage = text(WS / "scripts/stage-m5-ux.sh")
    has_all(stage, ["PROFILE_SRC", "--check", "--stage", "--install",
                    "build-m5-userland.sh", "m5-ux-tree.py", "check-m5-macho.py",
                    "/Library/Application Support/iceland-macos", "cdhashes.txt",
                    "Applications/ErhaiStatus.app", "check-m5-profile"],
            "scripts/stage-m5-ux.sh")
    has_none(stage, ["ERHAISTATUS_RELEASE_URL", "--download", "ErhaiStatus-1.1.0",
                     "ERHAISTATUS_VERSION"], "scripts/stage-m5-ux.sh")
    need('"$PY" - "$PROFILE_SRC"' in stage and
         'Path("configs/erhaistatus-iceland.json5")' not in stage,
         "stage-m5-ux.sh must pass absolute PROFILE_SRC so --check works from any cwd")
    apply = text(WS / "scripts/apply-m5-fixes.sh")
    has_all(apply, ["patches/m5/iceland-board-m5.patch",
                    "patches/m5/iceland-m5-kernel.patch",
                    "patches/m5/iceland-sheng-m5.patch",
                    "patches/m5/iceland-shenghid-m5.patch",
                    "hid-event-service-26C5035r.json",
                    "iceland-wifi-dma-normal-nc.patch",
                    "stage-sensor-registry.py", "stage-m5-userland.py",
                    "check-m5-config.py"], "scripts/apply-m5-fixes.sh")

    # ---- Patches / executable bits / build wiring ----
    for patch in ("iceland-board-m5.patch", "iceland-m5-kernel.patch",
                  "iceland-sheng-m5.patch", "iceland-shenghid-m5.patch"):
        need((WS / "patches/m5" / patch).is_file(), "missing patches/m5/%s" % patch)
    kernel_patch = text(WS / "patches/m5/iceland-m5-kernel.patch")
    has_all(kernel_patch, ["IcelandFastRpc.cpp", "IcelandSensorsVfs.h",
                           "IcelandSleep.cpp", "iceland-wifi-dma-normal-nc.patch",
                           "0xac020000ull", "0xac030000ull",
                           "scripts/stage-sensor-registry.py",
                           "scripts/stage-m5-userland.py",
                           "gChargeLimitDirty", "gPendingRotationDeg",
                           "iceland_orientation_sleep"],
            "patches/m5/iceland-m5-kernel.patch")
    has_none(kernel_patch, ["ShengSensorsRegistryData.h", "0xd0020000ull"],
             "patches/m5/iceland-m5-kernel.patch")
    board_patch = text(WS / "patches/m5/iceland-board-m5.patch")
    has_none(board_patch, ["0xd0000000"], "patches/m5/iceland-board-m5.patch")
    sheng_patch = text(WS / "patches/m5/iceland-sheng-m5.patch")
    has_all(sheng_patch, ["OnePlus", "ShengAlsHidService.cpp", "ShengQrtr.c"],
            "patches/m5/iceland-sheng-m5.patch")
    has_none(sheng_patch, ["ShengFastRpc.cpp", '+        manufacturerStr = OSString::withCString("Xiaomi")'],
             "patches/m5/iceland-sheng-m5.patch")
    for rel in ("scripts/apply-m5-fixes.sh", "scripts/stage-m5-ux.sh",
                "scripts/build-m5-userland.sh", "scripts/stage-m5-userland.py",
                "scripts/stage-sensor-registry.py", "scripts/pack-sensor-registry.py",
                "scripts/extract-opd2513-sensor-registry.sh", "scripts/m5-ux-tree.py",
                "scripts/checks/check-m5-config.py", "scripts/checks/check-m5-macho.py",
                "scripts/checks/check-sscpack1.py",
                "tools/iceland-rotated/build.sh", "tools/iceland-rotated/install.sh"):
        p = WS / rel
        need(p.is_file() and os.access(p, os.X_OK), "%s must exist and be executable" % rel)
    build_open = text(WS / "scripts/build-opensource.sh")
    need("apply-m5-fixes.sh" in build_open and "check-m5-config.py" in build_open,
         "build-opensource.sh must apply M5 fixes and run the M5 gate")
    need("apply-m5-fixes.sh" in text(WS / "scripts/build-full.sh"),
         "build-full.sh must apply M5 fixes")
    need("apply-m5-fixes.sh" in setup, "setup-workspace.sh must apply M5 fixes")

    # ---- Docs ----
    docs = text(WS / "docs/phase-m5-notes.md")
    runbook = text(WS / "docs/phase-m5-gate6-runbook.md")
    has_all(docs, ["Phase M5", "IcelandTelemetry", "IcelandBootMailbox", "als=2",
                   "adsp=2", "battery=2", "backlight=1", "offline-hid-input=1",
                   "touch=4", "touch-hid=1", "charge-limit", "iceland-rotated",
                   "ErhaiStatus", "07e3f6b65348", "--pagesize 4096", "TrustCache",
                   "SSCPACK1", "IcelandFastRpc", "Gate 6"],
            "docs/phase-m5-notes.md")
    has_none(docs, ["ErhaiStatus-1.1.0", "v1.1.0", "ERHAISTATUS_VERSION", "--download",
                    "0xd0000000"], "docs/phase-m5-notes.md")
    has_all(runbook, ["Gate 6", "ErhaiStatus", "charge", "80%", "rotate", "Android",
                      "Slot B", "sleep", "Wi-Fi", "07e3f6b65348",
                      "build-m5-userland.sh", "--pagesize 4096", "TrustCache",
                      "als=2", "adsp=2", "battery=2", "backlight=1",
                      "offline-hid-input=1", "touch=4", "touch-hid=1",
                      "/private/var/ngpu/firmware/ux", "SSCPACK1"],
            "docs/phase-m5-gate6-runbook.md")
    has_none(runbook, ["ErhaiStatus-1.1.0", "v1.1.0", "--download", "releases/download"],
             "docs/phase-m5-gate6-runbook.md")

    if ERRORS:
        print("M5 gate: FAIL (%d checks)" % CHECKS)
        for e in ERRORS:
            print("  [FAIL]", e)
        sys.exit(1)
    print("M5 gate: PASS (%d checks)" % CHECKS)


if __name__ == "__main__":
    main()
