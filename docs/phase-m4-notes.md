# Phase M4 实施记录（相机、视频硬解、手写笔与 UFS 4.1 高阶特性）

依据 [`plan_macos.md`](../plan_macos.md) Phase M4 执行，日期 2026-12-24。
真机验收步骤见 [`phase-m4-gate5-runbook.md`](phase-m4-gate5-runbook.md)。

## 1. 版本锁定与参考来源（`repos-m4.env`）

`repos.env` 末尾自动加载 `repos-m4.env`；M4 复用 M2/M3 已锁定参考仓：

| 用途 | 来源 | 使用方式 |
| --- | --- | --- |
| 相机 CoreMediaIO 用户态 | `mzakamin-hub/iceland-gpu-userland@eec4c5de`（M2 已锁定） | `userland/camera-cmio/` 源码由 `scripts/build-camera-userland.sh` 按需检出到 `checkouts/iceland-gpu-userland` 并在本地签名打包，不入库 |
| 相机内核驱动 | 本仓库 `package/camera/` | `icecam=5` IOKit 服务 `IcelandCamera`，含 `icecam_pllreset` PLL 复位与 `icecam_band` 50/60 Hz 防闪烁曝光 |
| 视频硬解 | 本仓库 `package/video/` + `UniXNU-sheng@7ef6081` QcomIris | `KaanapaliIrisVpu.c`/`KaanapaliIrisBuffers.c`/`KaanapaliVideoCc.c` + `VtHost`/`VtParavirt`；VtHost 已含 `SoftDeviceSessions`/`HardDeviceSessions` 多路预算与 `releaseSurface`/`giveSurfacesBack` 防泄漏 |
| 主动手写笔 | `mzakamin-hub/UniXNU-iceland@a059578f`（M2 已锁定） | 参考其 `hakios_iceland_touch.c` S18-PEN 笔块格式与 `IcelandHidReports.h` Pen 描述符（BSD-2-Clause-Patent），在本仓库 `package/touch/` 独立实现 |
| UFS 4.1 高阶 | `mzakamin-hub/UniXNU-iceland@a059578f` | 参考 `hakios_iceland_ufs.c` 的 WriteBooster 查询序列、UNMAP 参数列表、host reset 与 q31 语义，在本仓库 XNU OPD2513 UFS 路径实现 |

`inputs/video-fw/vpu40_2v.mbn`（从本机 `vendor:/firmware/` 提取，闭源、不入库）由
`scripts/check-inputs.sh` 检查（32-bit ELF、64 KiB..8 MiB，可用 `ICELAND_VIDEO_FW_SHA256` 锁定 SHA-256）。

## 2. 相机：CoreMediaIO 用户态接入 `IcelandCamera`

- 内核侧（既有基线，M4 门禁固化）：`icecam=5` 发布 IOService `IcelandCamera`，user client
  选择子 0..4（start/stop/wait/info/note）与 RAW10 帧环；`IcelandCameraStream.h` 的
  `cam_pll_on()` 在 `icecam_pllreset=1` 时先保持/释放 PLL 复位，`cam_band_snap()` / `cam_ae2()`
  按 `icecam_band=50|60` 对齐曝光半周期。
- 新增 `scripts/build-camera-userland.sh`（`--check` / 默认构建 / `--addon OUT.bin` / `--merge-runtime DIR`）：
  - 检出/固定 `mzakamin-hub/iceland-gpu-userland@eec4c5de` 到 `checkouts/iceland-gpu-userland`；
  - 以 `arm64e-apple-macos26.0`（可用 `ICELAND_CAMERA_TARGET` 覆盖）编译
    `IcelandCameraHost.app`（内含 `org.iceland.camera.extension.systemextension`）与
    `iceland-camera-probe`；
  - 复用参考 `scripts/package-userland.py` 做 4 KiB 页 ad-hoc 签名并记录 CDHash；
  - 输出到 `build/camera-userland/`；`--addon` 通过 `scripts/m4-pack-addon.py` 打成独立
    NGPUADD2 仅用于自检；**真机不要用它替换主 `gpu_addon`**。
  - 自动主线：`board.toml [payload.runtime].firmware_tools` 调用
    `scripts/stage-camera-userland.py`，把签名文件并入主 add-on 的
    `/private/var/ngpu/firmware/bin/`，`build-boot-runtime.py:addon_hashes()` 自动将 3 个
    CDHash 追加进 `owner-trust.bundle`（满足 `amfi-only-platform-code = 1`）。
  - 手工合并已有 runtime：`--merge-runtime DIR` 调用 `scripts/merge-camera-runtime.py`，
    输出 `gpu-addon.merged.bin` 与 `owner-trust.merged.bundle` 供
    `unixnu build payload --gpu-addon ... --owner-trust-cache ...` 使用。
- 仅为公共 macOS SDK 编译，无私有框架依赖；主机已验证编译与签名通过。

## 3. 视频硬解：Iris VPU 4.0 + VideoToolbox

- 内核既有实现参与构建：`KaanapaliIrisVpu.c`（VPU 4.0 preset/power/boot/off 序列）、
  `KaanapaliIrisBuffers.c`、`KaanapaliVideoCc.c`、QcomIris `IrisCore/Hfi/Iova/Mmu/Session/System`
  与 `VtHost.cpp`/`VtParavirt.cpp`；`IcelandVideoProbe.cpp` 以 `icevideo=1`（默认开）初始化
  PAS 9、PAS_INIT/PAS_MEM_SETUP/PAS_AUTH_AND_RESET、MP video regions 与 `AppleVideoToolboxParavirtualizationDriver`。
- 多路会话与防泄漏（已存在并纳入 M4 静态门禁）：`sessionLimits()` 区分 4K/10-bit 会话软/硬上限
  （2/3）与轻量 8-bit 会话（5/6），`releaseSurface()`/`giveSurfacesBack()`/`SurfaceRelease`
  归还 guest IOSurface 引用；`IrisSession.c` 覆盖 H.264/HEVC（8/10-bit）/VP9/AV1 解码。
- 固件路径与打包：`IcelandVideoProbe.cpp` 优先读取
  `/private/var/ngpu/firmware/vpu40_2v.mbn`，回退 `/private/var/firmware/vpu40_2v.mbn`。
  `board.toml [payload.runtime] firmware_tools = ["scripts/stage-video-firmware.py"]` 把
  `inputs/video-fw/vpu40_2v.mbn` 放入 add-on 的 `firmware/` 前缀（落到 `/private/var/ngpu/firmware/`）。
- `board.toml` 默认 `icevideo=1`；`scripts/check-inputs.sh` 新增 `2b. Iris VPU 4.0` 固件检查。

## 4. 主动手写笔（NT36536 S18-PEN）

- `IcelandNvtProtocol.h/.c`：报告读取长度 65 → 80 字节，增加 `NVT_PEN_OFF=66`、`NVT_PEN_LEN=14`，
  保留原 60 字节手指解析。
- `IcelandTouchProbe.cpp`：
  - `icepen=1`（默认开，`=0` 关闭）、`icepen_palm=1`、`icepen_flip`、`icepen_csum=1`；
  - 解析笔块：格式 0x01/0xf0/0xff、校验和（连续 16 块无好校验则关闭）、压感 0..16384、
    倾斜 ±60°、悬停距离、双键、电量；
  - 笔块 x 走 33920 长边、y 走 24000 短边（与手指块轴序相反），通过 `rawToHid(py, px, …)`
    映射到 0..32767 横屏 HID 帧；`pen` 状态用 seqlock 发布 `native_pen_*`；
  - 防误触：笔尖落下及抬起后 300 ms 内抑制手指帧（`penPalmActive`）；500 ms 无笔块自动
    抬起（`penStaleUs`），睡眠时释放笔状态。
- `IcelandHidProbe.cpp`：组合触摸完成后，按 `icepen` 启动独立 `NativeHidPen` 设备并打印
  `iceland-hid: NativeHidPen(stylus) started=1`。
- `ShengHidInput/NativeHidInput.cpp`（补丁 `iceland-shenghid-pen.patch`）：新增
  Digitizer/Pen (0x0D/0x02) 9 字节报告描述符、`penOnly` 设备模式、`native_pen_set_sink` 通知、
  `penSend()` 组装 flags/X/Y/压感/tilt 报告并 `handleReport`；`native_hid_pen_allocate()` 导出。

## 5. UFS 4.1：WriteBooster、TRIM、host reset 与 31-tag 队列

- 新增 XNU 补丁 `patches/m4/iceland-ufs-advanced.patch`（设备系列末尾，作用于
  `pexpert/arm/pe_kprintf.c` 的 OPD2513 UFS 引擎）；`apply-m4-fixes.sh` 同步到设备树并刷新已组装 tree。
- **WriteBooster**（`native-ufs-wb=1` 默认开）：QUERY READ DESCRIPTOR (IDN 0) 校验
  `dExtendedUFSFeaturesSupport` bit 8、shared 模式、preserve-user-space、units；读取
  life/avail/current 属性与 flag 0x0E/0x0F/0x10；按 Linux 顺序 SET FLAG（enable → flush during
  hibernate → flush），逐项回读并重读 current size>0 后置 `opd_ufs_wb_enabled=1`；打印
  `opd-ufs: wb: enabled=1 ...` / 不支持原因。只做运行时 flag，不写描述符/不分配缓冲。
- **TRIM**（`iceufs_trim=1` 默认开）：`IcelandUfs.cpp` 重写 `doUnmap()`，把可写窗口（Extra
  盘）的 DKIOCUNMAP 转发到 `opd_ufs_unixnu_trim()`；同时 `start()` 按 `iceufs_trim`
  发布 `kIOStorageFeaturesKey = { kIOStorageFeatureUnmap = true,
  kIOStorageFeatureForceUnitAccess = true }`，使 `IOMediaBSDClient` 置位
  `DK_FEATURE_UNMAP`，APFS 才会实际下发 `DKIOCUNMAP`。`opd_ufs_unixnu_trim()` 在 Data
  写窗口内发送 SCSI UNMAP (CDB 0x42, 24 字节单描述符参数列表, 每命令 ≤8192 块)，并对
  lba/count 做双重边界校验；只读窗口返回 `kIOReturnUnsupported`；首次成功打印
  `opd-ufs: trim: SCSI UNMAP active`。
- **host reset + requeue**（`iceufs_reset=1` 默认开）：分级恢复，先 UTRLDBR/UTRLCLR 清门铃 +
  退出 hibern8 + `TUR` 无损恢复（`opd-ufs: host recovery #N ok`）；仅当控制器卡死才升级到
  `HCE=0→1` + `DME_LINKSTARTUP`（UICCMD 0x16，等 `IS.UCCS` 与 `HCS.DP==1`，最多 3 次重试，
  绝不留下断链）+ UTRL 重建 + `TUR` 清 Unit Attention，计数 `opd_ufs_reset_total` 并重发
  该次块 I/O；`iceufs_reset=0` 关闭仅保留原 hibern8 唤醒路径。
- **31-tag 并发队列**（`iceufs_q31=1` 默认开）：`IcelandSourceStorage.cpp` 在 `NativeUfs::start`
  申请 4 MiB 32-bit 物理连续 DMA arena（低于 4 GiB），先对 Normal-WB 别名做完整
  `dc cvac`/`dc civac` 清洗，再在 UFS 硬件锁保护且无 in-flight DMA 时调用
  `opd_ufs_set_dma_arena()`；失败时自动回退 128 KiB 旧 arena（顺序路径）。
  `IcelandUfsWindow` 单次 I/O 上限提升到 256 扇区（1 MiB，使 `dd bs=1m` 真正触发并发）；
  `opd_ufs_unixnu_read/write` 按每波最多 868 扇区分波调用 `opd_ufs_batch_locked()`，每波
  拆成最多 31 个 tag（每 tag ≤28 块、≤112 KiB），UPIU 填唯一 Task Tag `upiu[3]=i` 并校验
  返回 Task Tag `ucd[512+3]`，整批范围先校验落在 Data 写窗口内，一次写 `UTRLDBR` 掩码并
  等待全部完成；读失败回退顺序路径，保证与旧快照/日志路径兼容。

## 6. 脚本接线与静态门禁

- 新增 `scripts/apply-m4-fixes.sh`（幂等应用 5 份补丁 + 同步 XNU 新补丁 + 刷新 tree +
  运行相机 `--check` 与 M4 门禁），接入 `setup-workspace.sh`、`build-opensource.sh`、`build-full.sh`。
- 新增 `scripts/checks/check-m4-config.py`（102 项）：board boot args/firmware_tools、
  相机内核协议与 PLL/防闪修复、视频固件路径与 staging、QcomIris 多路预算/SurfaceRelease/编码器能力、
  80 字节笔报告与 HID Pen 接线、UFS 四特性与系列/API/调用链。
- M3 `apply-m3-fixes.sh` 的 board.toml 应用改为标记检测，兼容 M4 在其后追加
  kernel_args 后的反向检查（幂等）。
- `scripts/check-inputs.sh` 增加 Iris VPU 4.0 固件检查（`inputs/video-fw/vpu40_2v.mbn`）。

## 7. 验证结果（本地静态/纯开源构建）

| 项目 | 状态 | 证据 |
| --- | --- | --- |
| `./scripts/apply-m0-fixes.sh … apply-m4-fixes.sh` | ✅ 幂等 | 5 份 M4 补丁 `already applied`；系列/ tree 刷新正常 |
| `check-m4-config.py` | ✅ | `M4 gate: PASS (102 checks)`；`/usr/bin/python3` 自动切换 Homebrew Python 通过 |
| `check-m3-config.py --require-ath12k-out` | ✅ | M3 gate PASS（M3 回归无破坏） |
| `./scripts/build-opensource.sh` | ✅ 退出码 0 | 内核 `kernel.macho` sha256 `e8ebb241d5da...`；XNU 含 `iceland-ufs-advanced.patch` 并编译通过；PAC/undef 全绿 |
| 内核字符串抽检 | ✅ | 命中 `opd-ufs: wb: enabled=1`、`opd-ufs: trim: SCSI UNMAP active`、`opd-ufs: host recovery`、`opd-ufs: host reset #%u ok (DME_LINKSTARTUP, requeue)`、`IOStorageFeatures`/`Unmap`/`Force Unit Access`、`iceufs_q31`、`native-ufs-wb`、`icepen`/`icepen_palm`、`NativeHidPen(stylus)`、`Iceland Stylus`、`/private/var/ngpu/firmware/vpu40_2v.mbn` |
| `./scripts/build-camera-userland.sh --addon build/camera-addon.img` | ✅ 退出码 0 | `build/camera-userland/` 产出签名 `IcelandCameraHost.app`（含系统扩展）与 `iceland-camera-probe`；manifest 记录 3 个 CDHash；addon 7 files |
| `./scripts/build-camera-userland.sh --merge-runtime <runtime>` | ✅ | 手工合并路径验证成功：主 addon 保留并合并 7 文件，`owner-trust.merged.bundle` 追加 3 个 CDHash |
| `stage-camera-userland.py` / `stage-video-firmware.py`（tree/scripts 路径） | ✅ | 自动定位工作区根；相机 3 CDHash 写入 report，视频固件缺失时给出正确本机路径提示 |
| `./scripts/check-publishable.sh --all` | ✅ | 120+ files checked（闭源固件/`inputs/`/`build/` 均不入库） |
| `./scripts/board-identity.sh --status` | ✅ | `placeholders` |

## 8. 当前限制与 Gate 5 前剩余项

1. 所有 M4 功能仍需真机 `fastboot boot boot.img` 验收（真实 GPU/触控固件、16GB FDT/DXE、
   `unique_chip_id`、`inputs/video-fw/vpu40_2v.mbn`），按 [`phase-m4-gate5-runbook.md`](phase-m4-gate5-runbook.md) 执行。
2. 相机 Extension 需在平板上执行 `/private/var/ngpu/firmware/bin/IcelandCameraHost.app/Contents/MacOS/IcelandCameraHost` 并在系统设置批准系统扩展（或 `systemextensionsctl`）；主机仅验证了编译、签名、addon 合并与 TrustCache 追加。
3. QcomIris 钉在 sheng 的 `d037ff9`，已包含多路预算与 SurfaceRelease 修复；上游 main 的
   encoder/heap-table 改动未引入（M4 仅解码验收，编码未启用）。
4. UFS 31-tag 队列依赖 4 MiB 32-bit 连续 DMA 分配；若该分配失败会自动回退到 128 KiB 顺序路径
   （Gate 5 日志需确认 `IcelandUfs: 4 MiB 32-bit DMA arena ready`）。大 I/O 已分波处理
   （每波 ≤868 扇区），不再因 >868 扇区退化为单 tag。
5. TRIM 仅转发可写 UFS 窗口（Extra 持久盘）；Data 的 RamBlock overlay 由 APFS trim 触发需要
   进一步接入 `NativeRamBlock` 的 unmap 映射（冻结页/overlay 页转换），作为后续优化项。
6. 手写笔 `icepen_scan` 扩展主机命令未迁移（OPD2513 固件默认已报笔块；若真机无笔块再评估）。
