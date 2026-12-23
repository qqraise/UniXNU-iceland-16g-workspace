#!/usr/bin/env python3
"""Phase M4 static configuration gate (plan_macos.md).

Checks camera CoreMediaIO wiring, Iris VPU 4.0 VideoToolbox firmware staging
and QcomIris multi-session/SurfaceRelease fixes, NT36536 stylus driver + HID
Pen device, and UFS 4.1 WriteBooster/TRIM/host-reset/31-tag queue.
"""
import argparse
import os
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # macOS /usr/bin/python3 can be 3.9; re-exec Homebrew Python if present.
    for _py in ('/opt/homebrew/bin/python3', '/opt/homebrew/opt/python@3.14/bin/python3', '/usr/local/bin/python3'):
        if os.path.isfile(_py) and os.path.realpath(_py) != os.path.realpath(sys.executable):
            os.execv(_py, [_py, __file__] + sys.argv[1:])
    sys.exit('check-m4-config: Python >= 3.11 required (tomllib); run with /opt/homebrew/bin/python3')

WS = Path(__file__).resolve().parents[2]
ICELAND = WS / "checkouts/UniXNU-iceland"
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


def main():
    global CHECKS
    ap = argparse.ArgumentParser()
    ap.add_argument("--allow-injected-identity", action="store_true")
    ap.parse_args()

    board_raw = text(ICELAND / "board.toml")
    try:
        board = tomllib.loads(board_raw)
    except Exception as exc:
        ERRORS.append("board.toml parse failed: %s" % exc)
        board = {}

    args = board.get("payload", {}).get("kernel_args", [])
    joined = " ".join(args)
    for required in ("icecam=5", "icevideo=1", "icepen=1", "native-ufs-wb=1",
                     "iceufs_reset=1", "iceufs_trim=1", "iceufs_q31=1"):
        need(required in args, "board.toml kernel_args missing %s" % required)
    need(len(args) == len(set(args)), "board.toml kernel_args has duplicates")
    need(len(joined) <= 1000, "board.toml kernel_args too long (%d bytes)" % len(joined))
    need("awdl=1" in args and "vmm-hide=" in joined,
         "board.toml lost M3 awdl/vmm-hide args")
    runtime = board.get("payload", {}).get("runtime", {})
    need("scripts/stage-video-firmware.py" in runtime.get("firmware_tools", []) and
         "scripts/stage-camera-userland.py" in runtime.get("firmware_tools", []),
         "board.toml firmware_tools missing video/camera staging")

    # Camera
    cam_hw = text(ICELAND / "package/camera/IcelandCameraHw.c")
    cam_cpp = text(ICELAND / "package/camera/IcelandCamera.cpp")
    cam_stream = text(ICELAND / "package/camera/IcelandCameraStream.h")
    cam_svc = text(ICELAND / "package/camera/IcelandCameraSvc.h")
    need('setName("IcelandCamera")' in cam_cpp, "IcelandCamera.cpp service name")
    need("kSelStart, kSelStop, kSelWait, kSelInfo, kSelNote" in cam_cpp,
         "IcelandCamera.cpp selectors 0..4")
    need("IcelandCameraUserClient" in cam_cpp, "IcelandCamera.cpp user client class")
    need("icecam_pllreset" in cam_stream and "cam_pll_on" in cam_stream,
         "camera PLL reset fix missing")
    need("icecam_band" in cam_stream and "cam_band_snap" in cam_stream,
         "camera anti-banding exposure fix missing")
    need("iceland_camera_publish" in cam_svc, "camera service publish missing")
    need("icecam_survey" in cam_hw and "icecam_thread" in cam_hw,
         "camera hardware bring-up source missing")
    cam_script = text(WS / "scripts/build-camera-userland.sh")
    for token in ("iceland-gpu-userland", "camera-cmio", "ICELAND_CAMERA_KERNEL_SERVICE",
                  "icecam_pllreset", "icecam_band", "m4-pack-addon.py"):
        need(token in cam_script, "build-camera-userland.sh missing %s" % token)
    need((WS / "scripts/m4-pack-addon.py").is_file(), "missing scripts/m4-pack-addon.py")
    need((WS / "scripts/merge-camera-runtime.py").is_file(), "missing scripts/merge-camera-runtime.py")
    stage_cam = text(ICELAND / "scripts/stage-camera-userland.py")
    need("firmware_prefix" in stage_cam and "cdhashes" in stage_cam and "trust" in stage_cam,
         "stage-camera-userland.py must stage into main addon for owner trust")
    merge = text(WS / "scripts/merge-camera-runtime.py")
    need("trust-append-module.py" in merge and "NGPUADD2" in merge,
         "merge-camera-runtime.py must merge NGPUADD2 + owner trust CDHashes")
    setup = text(WS / "scripts/setup-workspace.sh")
    need("checkouts/iceland-gpu-userland" in setup and "ICELAND_GPU_USERLAND_COMMIT" in setup,
         "setup-workspace.sh must pin iceland-gpu-userland for offline apply-m4")

    # Video
    vprobe = text(ICELAND / "package/video/IcelandVideoProbe.cpp")
    vbuild = text(ICELAND / "package/video/build_video.py")
    vhost = text(WS / "checkouts/UniXNU-sheng/drivers/QcomIris/kernel/VtHost.cpp")
    iris_sess = text(WS / "checkouts/UniXNU-sheng/drivers/QcomIris/src/IrisSession.c")
    need("/private/var/ngpu/firmware/vpu40_2v.mbn" in vprobe,
         "IcelandVideoProbe.cpp missing staged video firmware path")
    need("/private/var/firmware/vpu40_2v.mbn" in vprobe,
         "IcelandVideoProbe.cpp missing legacy firmware fallback")
    need("icevideo" in vprobe and "vt_paravirt_attach" in vprobe,
         "IcelandVideoProbe.cpp VideoToolbox gate missing")
    need("KaanapaliIrisVpu.c" in vbuild and "VtHost.cpp" in vbuild and "VtParavirt.cpp" in vbuild,
         "build_video.py missing VPU 4.0 / VtHost / VtParavirt")
    for token in ("SoftDeviceSessions", "HardDeviceSessions", "sessionLimits(",
                  "SurfaceRelease", "releaseSurface(", "giveSurfacesBack("):
        need(token in vhost, "QcomIris VtHost missing %s" % token)
    for codec in ("QcomIrisCodecVp9", "QcomIrisCodecAv1", "HFI_CODEC_DECODE_HEVC"):
        need(codec in iris_sess, "QcomIris IrisSession missing %s" % codec)
    stage = text(ICELAND / "scripts/stage-video-firmware.py")
    need("find_workspace_root" in stage and "parents[3]" not in stage,
         "stage-video-firmware.py must locate workspace root dynamically")
    check_inputs = text(WS / "scripts/check-inputs.sh")
    for token in ("inputs/video-fw", "vpu40_2v.mbn", "ICELAND_VIDEO_FW_DIR"):
        need(token in check_inputs, "check-inputs.sh missing video firmware check (%s)" % token)
    full = text(WS / "scripts/build-full.sh")
    need("export ICELAND_VIDEO_FW_DIR" in full, "build-full.sh must export ICELAND_VIDEO_FW_DIR")
    extract = text(WS / "scripts/extract-opd2513-uefi-inputs.sh")
    need("vpu40_2v.mbn" in extract, "extract-opd2513-uefi-inputs.sh must pull video firmware over adb")

    # Stylus
    nvt_h = text(ICELAND / "package/touch/IcelandNvtProtocol.h")
    nvt_c = text(ICELAND / "package/touch/IcelandNvtProtocol.c")
    touch = text(ICELAND / "package/touch/IcelandTouchProbe.cpp")
    hidprobe = text(ICELAND / "package/touch/IcelandHidProbe.cpp")
    sheng_hid = text(WS / "checkouts/UniXNU-sheng/drivers/ShengHidInput/NativeHidInput.cpp")
    need("NVT_PEN_OFF" in nvt_h and "NVT_PEN_LEN" in nvt_h and "80 bytes" in nvt_h,
         "IcelandNvtProtocol.h missing 80-byte pen report layout")
    need("NVT_COORD_BUF_LEN" in nvt_c, "IcelandNvtProtocol.c missing report length")
    for token in ("native_pen_seq", "penFrame(", "penPalmActive(", "icepen",
                  "icepen_palm", "penRelease(", "NVT_PEN_OFF", "kPenPressureMax",
                  "pen.tipAtUs != 0"):
        need(token in touch, "IcelandTouchProbe.cpp missing pen token %s" % token)
    need("native_hid_pen_allocate" in hidprobe and "NativeHidPen" in hidprobe,
         "IcelandHidProbe.cpp missing stylus device start")
    for token in ("penDescriptor", "penOnly", "penSend(", "native_hid_pen_allocate",
                  "native_pen_set_sink", "0x09, 0x02"):
        need(token in sheng_hid, "ShengHidInput NativeHidInput.cpp missing %s" % token)

    # UFS
    ufs_patch = text(ICELAND / "patches/xnu-12377/iceland-ufs-advanced.patch")
    series = text(ICELAND / "patches/xnu-12377/series")
    need("iceland-ufs-advanced.patch" in [l.strip() for l in series.splitlines()],
         "device XNU series missing iceland-ufs-advanced.patch")
    for token in ("opd_ufs_configure_wb_locked", "native-ufs-wb", "0x0eU", "0x10U", "0x0fU",
                  "opd_ufs_unixnu_trim", "iceufs_trim", "0x42",
                  "opd_ufs_host_reset_locked", "iceufs_reset", "opd_ufs_uic_cmd_locked",
                  "DME_LINKSTARTUP", "0x16U", "OPD_IS_UCCS", "UTRLCLR",
                  "OPD_Q31_TAGS", "opd_ufs_batch_locked", "iceufs_q31", "OPD_Q31_DATA_OFF",
                  "upiu[3] = (uint8_t)i", "ucd[512 + 3] != (uint8_t)i",
                  "opd_rd(OPD_REG_UTRLDBR) != 0"):
        need(token in ufs_patch, "iceland-ufs-advanced.patch missing %s" % token)
    need("OPD_Q31_TAGS          31U" in ufs_patch, "UFS queue must be 31 tags")
    need("opd_poll9_set_seen" not in ufs_patch, "unused static must be removed from UFS patch")
    api = text(ICELAND / "package/IcelandUfsApi.h")
    for token in ("opd_ufs_set_dma_arena", "opd_ufs_unixnu_trim",
                  "opd_ufs_reset_count", "opd_ufs_wb_enabled"):
        need(token in api, "IcelandUfsApi.h missing %s" % token)
    ufs_cpp = text(ICELAND / "package/IcelandUfs.cpp")
    need("doUnmap(" in ufs_cpp and "opd_ufs_unixnu_trim(" in ufs_cpp,
         "IcelandUfs.cpp missing doUnmap->UFS trim forwarding")
    for token in ("kIOStorageFeaturesKey", "kIOStorageFeatureUnmap",
                  "kIOStorageFeatureForceUnitAccess", "kMaxChunkSectors = 256"):
        need(token in ufs_cpp, "IcelandUfs.cpp missing %s" % token)
    src_store = text(ICELAND / "package/IcelandSourceStorage.cpp")
    need("opd_ufs_set_dma_arena(" in src_store and "4u * 1024u * 1024u" in src_store,
         "IcelandSourceStorage.cpp missing 4 MiB DMA arena setup")
    need("dc cvac" in src_store and "dc civac" in src_store,
         "IcelandSourceStorage.cpp missing D-cache clean/invalidate before DMA alias")

    if ERRORS:
        print("M4 gate: FAIL (%d checks)" % CHECKS)
        for e in ERRORS:
            print("  [FAIL]", e)
        sys.exit(1)
    print("M4 gate: PASS (%d checks)" % CHECKS)


if __name__ == "__main__":
    main()
