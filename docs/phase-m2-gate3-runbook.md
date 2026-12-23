# Phase M2 Gate 3 真机验收手册

目标：验证 `plan_macos.md` Gate 3——120/144Hz UBWC 6.0 桌面流畅、Safari/Flutter/截屏无花屏、
GPU 异常自动恢复不拖死桌面、USB-C 外接显示器双屏 + 音频可用。所有镜像先 `fastboot boot`
内存启动，不写 GPT/UFS；分区备份与回退严格沿用
[`phase-m1-gate2-runbook.md`](phase-m1-gate2-runbook.md)。

## 1. 前置产物

1. 真实闭源输入齐备并通过 `./scripts/check-inputs.sh`（GPU 固件、触控固件、16GB FDT/DXE、
   `unique_chip_id`）。
2. 构建 GPU 用户态插件（本机未产出，需先装 rustup 1.98.0+rust-src、glslang、bison、flex 2.6.4）：

   ```sh
   ./scripts/apply-m2-fixes.sh
   ./scripts/build-gpu-userland.sh                         # NativeMetal 主路线
   # 可选对照路线（Mesa 编译约数十分钟）:
   # ./scripts/build-gpu-userland.sh --route turnip
   ./scripts/build-gpu-userland.sh --addon build/gpu-addon.img
   ```

   产物 `NativeAdrenoMetal.bundle` 为 4 KiB 页 ad-hoc 签名；`gpu-addon.img` 只落 `build/`，
   不提交 Git。把 addon 按 M1 流程随 boot payload 提供（`gpu-addon=1`）。
3. 以真实输入重建内核与 boot.img：

   ```sh
   ./scripts/build-full.sh
   ```

   确认输出日志中 `kernel/kernel.macho` 为当前构建，`check-pac.py` / `check-undef.py` 全绿。

## 2. 推荐 boot args（内核 `kernel_args` / 调试行）

GPU / 桌面（两条用户态路线通用参数）：

- `gpu-metal=1`（自动启用 `iceland-gpu` mode 11 + 发布 AGXAccelerator）
- `iceland-gpu-dcvs=1`
- `iceland-gpu-fboost=1`（默认 1；`=0` 关闭 fence-deadline boost 作对照）

仅 `--route turnip`（AdrenoMetal / metal2vulkan / Turnip）路线消费的插件侧参数：

- `agx-mac-profile=1`
- `ci-mps=0`
- 可选对照：`agx-mac-fetch=0`（关闭 framebuffer fetch，配合 `CA_DISABLE_GENERIC_SHADERS`）

> 注意：`--route native`（纯 UniXNU/NativeMetal）不消费上述
> `agx-mac-*` / `ci-mps=0` 参数，按原生主线行为运行；真机排查时请先确认当前安装的
> `NativeAdrenoMetal.bundle` 实际来自哪条路线。

外接 DP / 音频 / 扩展坞：

- `icedp=191`（`icedp=0xbf`：PAN/CLK/PHY/SBU/AUX/EDID 等步骤）
- `icedp_s3=1`
- `icedp_out=3`（按需改为 1 自动显示；3 = 自检图案 + 第二显示器直扫）
- `icedpa=0x79`（DPA3 设备 + 引擎 + SDP；DP 48 kHz 2ch 16-bit LPCM）
- `icedp_hbr3=1`（默认 1；`=0` 强制最高 HBR2 作对照）
- `icedpo_4k=1`（默认 1；`=0` 单 mixer 最大 2560 宽作对照）
- `icebatt_otgfast=1`（默认 1；`=0` 恢复仅等 SOCCP 0x50）

## 3. 验收步骤

### 3.1 桌面与渲染（120/144Hz / UBWC 6.0）

1. 正常进桌面，观察 30 s 窗口拖动、Mission Control、Dock/通知中心动画无花屏/闪烁/黑块。
2. Safari 打开视频/图形密集网页，滚动与全屏切换；截屏（`Cmd+Shift+3`）确认颜色/方向。
3. 运行 Flutter 示例或等效 GPU 应用，确认渲染帧率与无崩溃。
4. 读日志：`iceland-gpu: SM8850P DCVS ...`、无持续 `iceland-gpu: ... FAULT` 风暴；
   如出现 `fence-deadline boost #N` 说明 boost 路径在工作且未抖动。

### 3.2 GPU timeout 自动恢复

1. 在桌面/Flutter 负载中制造单应用 GPU 异常（异常 shader/超长 compute 或 SMMU fault
   测试用例）；目标仅单个提交挂死。
2. 预期时序：≤500 ms hangcheck 检出 → `NativeAdrenoPublish` 记录
   `[adreno recovery] hang #N ...` → 调用 `icelandGpuRestart()` →
   `iceland-gpu: hang restart #N ok: warm reset + CP init, ring at fence X` →
   `[adreno recovery] hang #N end st=0 ... replay=... guilty=1`。
3. 验收：桌面/WindowServer 恢复继续渲染（不需重启）；挂死应用被报错/重启；其他应用无崩溃。
4. 失败特征：`hang restart #N FAILED` 或 hangcheck 只增长 `hangs` 不增长 `restarts`，
   记录 `native_adreno_recovery[]`、`native_adreno_recover_log` 与 UFS early-panic 日志。

### 3.3 USB-C 外接 DP（画面 + HBR3/宽屏）

1. 连接支持 DP Alt Mode 的显示器/扩展坞；检查日志：
   - `s3 rate: HBR3 offered ... MMCX nominal ... voted` → `s3 train: PASSED at 8100 Mbit/s`
     （若 sink 仅 HBR2，则 `s3: start ... icedp_hbr3: HBR3 tables on` 后按 5400 训练通过）。
   - `s3 dpu: link published UP ... wide bus 0/1`。
2. 外接屏出现正确分辨率桌面（`icedp_out=1` 时双屏镜像/扩展由 NativeLegacyDisplay 管理）；
   若使用 3840×2160 等 >2560 模式，确认日志有 `icedpo: start ... MERGE_3D_2 ... wide`
   且画面无撕裂/错位；`icedpo_4k=0` 时该模式应被拒绝（对照）。
3. HBR3 回退验证：换用仅 HBR2 显示或临时 `icedp_hbr3=0`，应稳定在 HBR2；强行在 HBR3
   线材异常时日志出现 `s3 train: HBR3 failed ... HBR2 ... next` 且画面恢复。

### 3.4 DP 48 kHz LPCM 音频

1. 连接带扬声器/HDMI 音频的显示器/扩展坞；系统声音输出出现 “<显示器 EDID 名或 DisplayPort>”。
2. 播放 48 kHz 音频，确认显示器出声、无爆音/断续；日志应出现
   `dpa caps ... LPCM 2 ch 48 kHz 16 bit OFFERED`、`dpa sdp ... acr`、
   `dpa engine: ON ...`、`dpa dev: plug ... macOS's DisplayPort audio device asked`。
3. 拔线/切换模式时日志 `dpa: off`、`dpd_down` 正常无卡死，系统自动回扬声器。

### 3.5 非供电扩展坞 VBUS

1. 接入**不带充电器**的 USB-C 扩展坞/带 DP 的 dock；日志出现
   `[battery] otgfast: no sink contract: VBUS may rise without waiting for SOCCP 0x50`，
   或 SOCCP 0x50 后 boost 正常；扩展坞稳定进入 DP Alt Mode，外接屏点亮。
2. 接入带充电器的扩展坞：日志应显示 sink contract 判定，VBUS 不反灌，正常受电充电。
3. `icebatt_otgfast=0` 对照：非供电扩展坞若仍不进入 DP Alt Mode 即复现原缺陷。

### 3.6 回归

- `hw.memsize` 仍约 13.5 GiB；`diskutil list` Data 仍 `(internal, physical)`；
  Wi-Fi/BT/触控/背光/休眠唤醒无回归；PSCI 重启回 Android `_b` 正常。

## 4. 失败时需采集的证据

- `iceland-gpu:` / `[adreno recovery]` / `icedpo:` / `s3 ` / `dpa` / `iceusb` / `[battery] otgfast`
  完整日志（UFS early-panic / serial / kernel log）。
- `native_adreno_recovery[]`、`native_adreno_recover_log`、`native_adreno_fence_wait[]`、
  `native_adreno_unstick[]`、`native_adreno_stall*`。
- 插件/守护进程内 `gpu-build.json`（含 Mac GPU profile 是否生效的 `native-metal: Mac GPU
  profile` 日志）。
