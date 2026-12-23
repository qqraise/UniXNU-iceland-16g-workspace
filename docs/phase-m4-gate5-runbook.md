# Phase M4 Gate 5 真机验收手册

目标：验证 `plan_macos.md` Gate 5——QuickTime/Photo Booth 相机预览与录像、4K H.264/HEVC 硬解
低 CPU 占用、NT36536 手写笔压感/倾斜/侧键与防误触、UFS WriteBooster/TRIM/31-tag/host-reset。
所有镜像先 `fastboot boot` 内存启动，不写 GPT/UFS；分区备份与回退沿用
[`phase-m1-gate2-runbook.md`](phase-m1-gate2-runbook.md)。

## 1. 前置产物

1. 真实闭源输入齐备（GPU/触控固件、16GB FDT/DXE、`unique_chip_id`、IPSW）；M4 新增
   `inputs/video-fw/vpu40_2v.mbn`（从本机 `vendor:/firmware/` 提取，闭源，不入库）：

   ```sh
   mkdir -p inputs/video-fw
   adb pull /vendor/firmware/vpu40_2v.mbn inputs/video-fw/vpu40_2v.mbn
   ./scripts/check-inputs.sh    # 确认 2b. vpu40_2v.mbn [OK]（ELF，64 KiB..8 MiB）
   ```

   可选锁定 SHA-256：`export ICELAND_VIDEO_FW_SHA256=<本机值>`。

2. 相机用户态扩展与 Owner Trust：

   **推荐（自动并入主 add-on，无需手工传 `--gpu-addon`）**：`board.toml [payload.runtime].firmware_tools`
   已包含 `scripts/stage-video-firmware.py` 与 `scripts/stage-camera-userland.py`。
   `build-full.sh` 的 payload 步骤会自动把相机签名文件与视频固件并入**同一个**主
   NGPUADD2 add-on，且 `build-boot-runtime.py:addon_hashes()` 自动把 3 个相机
   CDHash 加入 `owner-trust.bundle`（满足 `amfi-only-platform-code = 1`）；相机安装到
   `/private/var/ngpu/firmware/bin/`。`stage-camera-userland.py` 使用离线 pinned
   `checkouts/iceland-gpu-userland`，不发起网络请求。

   **手工合并已有 runtime add-on / owner trust**（例如外部已生成 `--gpu-addon` 与
   `--owner-trust-cache` 时，切勿用 `camera-addon.img` 直接替换主 add-on）：

   ```sh
   ./scripts/apply-m4-fixes.sh
   ./scripts/build-camera-userland.sh --addon build/camera-addon.img --merge-runtime <OUT/runtime>
   # 生成 <OUT/runtime>/gpu-addon.merged.bin 与 owner-trust.merged.bundle
   # 再把它传给 unixnu build payload --gpu-addon ... --owner-trust-cache ...
   ```

   `merge-camera-runtime.py` 使用 `addon-add-dir.py` 等价逻辑合并 NGPUADD2，再用
   `trust-append-module.py` 追加 `userland-manifest.json` 中的 3 个 CDHash。
   仅做独立验证时可用 `./scripts/build-camera-userland.sh --addon build/camera-addon.img`（7 files）。

3. 以真实输入重建内核与 boot.img：

   ```sh
   ./scripts/build-full.sh
   ```

   确认 `kernel/kernel.macho` 为当前构建、`check-pac.py`/`check-undef.py` 全绿、M4 gate PASS。

## 2. 关键 boot args

### 2.1 `board.toml` 已内置

- `icecam=5`：发布 `IcelandCamera` IOKit 服务（CAM3 默认 4 缓冲、rearm 150 ms）。
- `icevideo=1`：Iris VPU 4.0 + VideoToolbox Paravirt 初始化。
- `icepen=1`：NT36536 主动笔（`icepen_palm=1` 防误触、`icepen_csum=1` 校验和）。
- `native-ufs-wb=1`、`iceufs_reset=1`、`iceufs_trim=1`、`iceufs_q31=1`：UFS 高阶默认开。
- 回归：`awdl=1`、`vmm-hide=...`、`icewifi_recover=1`、`acm=3` 保留。

### 2.2 仍需由运行参数 / `unixnu.local.toml` 传入

`offline-hid-input=1`、`touch=4`、`touch-hid=1`（或 `touch-split=1 touch-hid=1`）、
`ethernet=1`、`wifi=3`、`bt=2`、`gpu-metal=1` 等（见 M1–M3 runbook 与既有 `unixnu.local.toml`）。

对照开关：`icecam=0`、`icevideo=0`、`icepen=0`、`icepen_palm=0`、`native-ufs-wb=0`、
`iceufs_trim=0`、`iceufs_reset=0`、`iceufs_q31=0`。

## 3. 验收步骤

### 3.1 相机（CoreMediaIO 扩展）

1. 在平板运行 `/private/var/ngpu/firmware/bin/IcelandCameraHost.app/Contents/MacOS/IcelandCameraHost`，
   按提示在「系统设置 → 隐私与安全性」批准系统扩展；再运行一次直到
   `finished ... completed`。
2. 运行 `/private/var/ngpu/firmware/bin/iceland-camera-probe` 与 `system_profiler SPCameraDataType`，确认出现
   `Front Camera`，816x612 32BGRA @30fps。
3. 打开 QuickTime Player「新建影片录制」/ Photo Booth，确认实时预览正常无花屏/绿屏/卡死；
   录制 10 s 并回放；再用浏览器 WebRTC 页面确认可摄取流。
4. 日志确认（`log show --last 5m --predicate 'eventMessage CONTAINS "icecam:"'` 或 UFS 日志）：
   `icecam: svc: IcelandCamera published: ...`、
   `icecam: svc: session 1: start (front SC820CS, 1632x1224 RAW10)`、
   `icecam: svc: anti-banding ... pll reset 1`、
   `icecam: svc: note ... cmio start / cmio stream start / cmio frames served`。
5. 对照：`icecam=0` 时无 `IcelandCamera` 服务，probe 报告服务缺失；扩展可用
   `ICELAND_CAMERA_PATTERN=1` 回退 pattern 模式自检。

### 3.2 视频硬解（Iris VPU 4.0 + VideoToolbox）

1. 日志确认：
   `[video] fw /private/var/ngpu/firmware/vpu40_2v.mbn loaded (... PAS 9)`、
   `[video] Iris VPU 4.0 ready (uc=..., spi=..., vtpv=0)`。
2. Safari/QuickTime 播放 4K H.264、4K HEVC 8-bit/10-bit 测试片，对比
   `sudo powermetrics --samplers cpu_power -i 1000` 或活动监视器 CPU 占用（硬解应明显更低，
   帧率 >=30fps 无花屏）。
3. 多路会话：同时打开 3–4 个视频，确认无 VideoToolbox 内存耗尽或会话互踢；日志无持续
   `vt: stage ... failed`，`vt_host_sessions/frames_out` 递增；关闭全部播放器后功率回落，
   再打开可恢复。
4. 对照：`icevideo=0` 走软件解码；4K 播放期间无 `[video] vpu_boot FAIL/TIMEOUT` 或 PAS_AUTH 错误。

### 3.3 主动手写笔（NT36536 S18-PEN）

1. 日志确认 `iceland-touch: READY scanning ...`、`iceland-hid: NativeHidPen(stylus) started=1`；
   `ioreg -c IOHIDDevice -r -l` 可见 `Iceland Stylus`，PrimaryUsagePage=0x0d / PrimaryUsage=0x02。
2. 笔靠近屏幕：`iceland-touch: pen: hover ...`；接触：`pen: down ... pressure=... tilt=...`；
   移动：`pen: move`；抬起：`pen: out of range`。
3. 在「备忘录」/绘图 App 验证压感（0..16384）、倾斜（±60°）、侧键与第二侧键、笔尖方向与手指一致。
4. 防误触：手掌同时放屏上、仅笔尖操作，不应出现手指点击/滑动；笔抬起 300 ms 后恢复手指。
   对照：`icepen_palm=0` 时手掌按手指上报；`icepen=0` 时只留手指触控。
5. 若从未出现 pen 日志：采集固件下载是否成功、`raw[66..79]` 数据与 `icepen` 实际 boot 参数。

### 3.4 UFS 4.1（WriteBooster / TRIM / 31-tag / host reset）

1. 启动日志确认：
   - `IcelandUfs: 4 MiB 32-bit DMA arena ready`（分配后已做 `dc cvac`/`dc civac` 清洗，
     切换前检查无 in-flight DMA；若 fallback 则 q31 走 128 KiB 顺序路径，记录限制）。
   - `opd-ufs: wb: enabled=1 flags ... (native-ufs-wb=1)`；或 `supported 0 ...` 说明设备不支持/未共享；
     `native-ufs-wb=0` 时输出 `disabled`。
   - `IcelandUfs: published persistent RW Extra disk`；可写窗口发布
     `IOStorageFeatures = { Unmap = true, Force Unit Access = true }`，使
     `DKIOCGETFEATURES` 置位 `DK_FEATURE_UNMAP`，APFS 才会下发 `DKIOCUNMAP`。
   - 首次 UNMAP 后出现 `opd-ufs: trim: SCSI UNMAP active (iceufs_trim=1)`。
2. 读写性能：对可写 Extra 盘做 `dd if=/dev/zero of=/Volumes/<Extra>/test bs=1m count=2048`、
   `dd of=/dev/null` 或 `fio`；窗口单次 I/O 上限 1 MiB（256 扇区）会拆成约 10 个唯一
   Task Tag（0..9）并发提交，对比 `iceufs_q31=0`、`native-ufs-wb=0` 吞吐/延迟，并校验 sha256 无错误。
3. TRIM：对可写 UFS 窗口（Extra 盘）触发 DKIOCUNMAP/`diskutil` trim，确认 `opd-ufs: trim:` 生效；
   `iceufs_trim=0` 时不发送 CDB 0x42（UNMAP）。
4. host reset：命令出错时先做无损恢复（UTRLCLR 清门铃 + 退出 hibern8 + TUR），日志
   `opd-ufs: host recovery #N ok (doorbell clear + TUR, no HCE reset)`；仅当控制器真正卡死才
   升级到 `HCE=0→1` + `DME_LINKSTARTUP`（UICCMD 0x16，等 UCCS/HCS.DP）+ UTRL 重建 +
   TUR，日志 `opd-ufs: host reset #N ok (DME_LINKSTARTUP, requeue)`；随后挂载/写入/重启数据零损坏。
   `iceufs_reset=0` 时不执行 host reset。
5. 断电/重启一致性：多次 PSCI 重启返回 Android `_b` 再进 macOS，Data 与 Extra 盘挂载正常、
   文件校验和不变。
6. 回归：`hw.memsize` 约 13.5 GiB、`diskutil list` Data 为 `(internal, physical)`、Go 并发压测无崩溃。

## 4. 失败时采集的证据

- 相机：host/probe 标准输出、`log show` 中 `icecam:`/`CMIO`/`org.iceland.camera`、
  `systemextensionsctl list`。
- 视频：`[video]`、`vt:`、`vt_host_*`、QcomIris/DWC 日志。
- 手写笔：`iceland-touch: pen:`、`iceland-hid: NativeHidPen`、`ioreg -c IOHIDDevice -r -l`。
- UFS：`opd-ufs:`（wb/host reset/trim）、`IcelandUfs:`、`diskutil list`、`df -h`、UFS early-panic 日志。
