# Phase M2 实施记录（GPU 用户态闭环、Hang 恢复与外接 DP）

依据 [`plan_macos.md`](../plan_macos.md) Phase M2 执行，日期 2026-12-24。
真机验收步骤见 [`phase-m2-gate3-runbook.md`](phase-m2-gate3-runbook.md)。

## 1. 版本锁定与参考来源（`repos-m2.env`）

`repos.env` 末尾自动 `source repos-m2.env`：

| 用途 | 仓库 | 锁定提交 |
| --- | --- | --- |
| GPU 用户态补丁/构建参考 | [`mzakamin-hub/iceland-gpu-userland`](https://github.com/mzakamin-hub/iceland-gpu-userland) | `eec4c5de50fc` |
| 内核侧特性移植参考（只取方法与 BSD/MIT 事实） | [`mzakamin-hub/UniXNU-iceland`](https://github.com/mzakamin-hub/UniXNU-iceland) | `a059578f5718` |

`iceland-gpu-userland` 的全部补丁与 `pins/inputs.json` 原样留档在
`patches/m2/gpu-userland/vendor/`；实际应用的三份补丁在 `patches/m2/gpu-userland/`：

- `adrenoprobed-macos-gate.patch` / `adrenometal-turnip-smoke-macos-service.patch`（原样应用）。
- `adrenometal-mac-gpu-profile.patch`：原仓库 `mac-gpu-profile` 补丁基于 AdrenoMetal `73d582f`，
  本工作区 P0 锁定为 `a28c12ee2ab`，因此按同一语义 rebase：新增 `agx-mac-profile=1` /
  `agx-mac-fetch=0`、`supportsFamily:` 仅 Common1–3/Mac2、`featureProfile=10001`、禁用
  function pointers/DynamicLibraries/SIMD-group/tile/image-block 等；基线已把
  `iosurfaceReadOnlyTextureAlignmentBytes` 固定为 16，rebase 保留该修复。
- 其余参考补丁（`ci-mps`、`gpu-prime`、function lookup、universal library、
  recovered-object-restart、Mesa bo-finish/Mesa macOS service 等）在当前 Dec 2026 UniXNU /
  AdrenoMetal 锁定中**已上游合入或行为等价**，不做重复覆盖。

## 2. GPU 用户态构建链

新增 [`scripts/build-gpu-userland.sh`](../scripts/build-gpu-userland.sh)：

- `--route native`（默认）：UniXNU/NativeMetal 纯原生路线，调用
  `scripts/build-native-metal-plugin.py --target macos27`（零 metal2vulkan/Turnip）。
- `--route turnip`：复现 `iceland-gpu-userland` 路线，先应用 `patches/m2/gpu-userland`
  三份补丁，拉取 pinned Mesa（`85fda3b3` + UniXNU 记录的 39 个补丁；仍适用的
  `mesa-iceland-*` 追加到记录）与 pinned metal2vulkan，再跑
  `build-turnip-darwin.py --target macos27` 与
  `build-adreno-metal-plugin.py --target macos27 --no-replay`。
- 产物固定为 4 KiB 页 ad-hoc 签名的 `NativeAdrenoMetal.bundle`；`--addon OUT`
  通过 `make-gpu-addon.py --prefix GPUBundles --no-daemon` 打成 boot add-on。
- `--check` 校验 UniXNU/NativeMetal pin 与 AdrenoMetal 补丁状态，并输出宿主工具缺口。

**当前宿主状态**：`./scripts/build-gpu-userland.sh --check` 实测 pin 与补丁通过，但宿主
缺少 `rustup/cargo (1.98.0 + rust-src)` 与 Mesa 编译器静态库存量（`mesa_src_pin` /
`mesa_arm64e_compiler_archives`）。因此本机尚未产出 `NativeAdrenoMetal.bundle`；装上
依赖后直接运行脚本即可（首次会编译 Mesa 编译器归档）。未向仓库提交任何二进制。

## 3. 内核侧 GPU Hang 恢复与调度

### 3.1 单任务 hang 跳过恢复链路

当前 UniXNU 的 `NativeAdrenoSubmit::recover()` 已具备“只跳过挂死任务”语义：重启后
释放 guilty job（不重放），对其后任务按原 fence 号重放，VM 仅计数挂起不整进程毒化。
缺的一环是板级驱动未注册 `NativeAdrenoRestart`，导致 `NativeAdrenoPublish` 的 500 ms
hangcheck 只能计数无法恢复。M2 补齐：

[`patches/m2/iceland-gpu-hang-recovery-fboost.patch`](../patches/m2/iceland-gpu-hang-recovery-fboost.patch)
（`checkouts/UniXNU-iceland/package/adreno840/IcelandGpuPower.cpp`）：

- 实现 `icelandGpuRestart()`：按参考顺序 `CP_SQE_CNTL=3` → `RBBM_GBIF_HALT`/`GBIF_HALT`
  client+arbiter drain → `RBBM_SW_RESET_CMD=1/0`（≥110 µs）→ `mode7()` 重新写
  hw_init 寄存器表/CP protect/中断掩码 → `NativeAdrenoRing::restart(completed)` →
  新建 `NativeAdrenoCpInit` 以 unfenced 方式重放 CP_ME_INIT 并 `idle` →
  `CP_SET_SECURE_MODE` unfenced → GMEM protect → HWCG 重新打开 → 清状态并重新
  `programMask()` 武装完成中断。GMU 与 SMMU 不复位，因此各客户端地址空间保留。
- `run10()` 在 `native_adreno_publish()` 成功后调用
  `native_adreno_set_restart(icelandGpuRestart, nullptr)`；恢复计数/失败状态写入 IOLog
  （`iceland-gpu: hang restart #N ...`），`NativeAdrenoPublish` 的 `native_adreno_recovery[]`
  继续统计 hang/restart/replay/guilty。
- 兼容性：热重启只使用已有 A8XX 寄存器事实；`mode7` 在 GX 仍上电（GMU 保留）时重写
  全部非上下文/CP protect 表；若 GX/GMU 不在位则返回 `kIOReturnNotReady` 交回上层计数。

### 3.2 Fence-deadline boost

- [`patches/m2/unixnu-gpu-fence-deadline-hook.patch`](../patches/m2/unixnu-gpu-fence-deadline-hook.patch)
  （`NativeAdrenoSubmit.cpp`）：新增 weak-import 钩子 `iceland_gpu_fence_deadline_notify(remaining_us)`，
  在 `wait()` 驱动提交等待路径上以等待超时为触发；设备归档提供强定义，`check-undef.py`
  实测 0 missing weak/strong。
- `IcelandGpuPower.cpp` DCVS 线程：3 ms before deadline / 50 ms 窗口内将 GPU floor
  抬到“当前时钟 2×”层级（`gpuDcvsLevelFor(2*cur, top)`，仍受热/LPM `top` 上限约束），
  打印前 32 次 boost 日志；boot-arg `iceland-gpu-fboost` 默认 1（`=0` 关闭），系统休眠
  park 时清零；`iceland_gpu_sleep()` 进入时复位 boost 计时。

## 4. 外接 DisplayPort 补齐

基线核查：`package/dp/IcelandDp.c` 在 M2 之前已包含 **DPA1/DPA2/DPA3**（CTA-861 音频
EDID 解析、DP 控制器 audio SDP/ACR/level 序列、ADSP `DISPLAY_PORT_RX_0` 图谱开关、
macOS DisplayPort 音频设备 `iceland_dpa_dev_*`），以及 `icedpa=0x40` 设备路径，因此
48 kHz 2ch 16-bit LPCM 音频输出在基线即具备，本阶段仅扩展 HBR3 ACR 表（索引 3 =
`0x80004130`）。

### 4.1 HBR3 与宽屏（>2560）DP-out

[`patches/m2/iceland-dp-hbr3-wide.patch`](../patches/m2/iceland-dp-hbr3-wide.patch)
（`package/dp/IcelandDp.c` + `package/IcelandDpuDirect.cpp`）：

- `IcelandDp.c`：
  - 速率表扩为 4（RBR/HBR/HBR2/HBR3 8.1 Gbit/s，`rate_bw=0x1e`、`rate_vco=0`、
    `rate_px=1350000`、`sr_val[3]` HBR3 serdes 表）；swing/pre-emphasis 按 `ri>=2`
    选 `hbr3_hbr2` 表；`icedp_hbr3` 默认开（`=0` 退回 HBR2 顶）。
  - `s3_up()` 读取 DPCD 001 >= 0x1e 才启用 HBR3；首次训练前用 `iceland_rpmh_arc("mmcx.lvl", 256)`
    申请 MMCX nominal（本仓实现会 clamp 到 ≥320，满足 OPP 要求）；HBR3 训练失败按
    “HBR3→同 lane 数 HBR2，且本插不再重试 HBR3” 回退。
  - MSA NVID 在 HBR3 下 ×3；`s3_stream()` 对 `w > 2560` 置 `dp->s3_wide`，pixel RCG
    使用 `pclk/2`、INTF_0 `DATABUS_WIDEN` (0x10)，MSA/TU 使用完整模式时钟。
  - `dp_rate_word()` 支持 `hbr3`/`8100`/`3` 并按 `rates` 上限收敛；
    `lk_publish()` 发布 `wide_bus`；`mwhy()` 对宽模式要求偶数宽、`pclk/2<=675 MHz`、
    单半区 ≤32 MiB。
- `IcelandDpuDirect.cpp`：
  - `icedpo_4k` 默认开（`=0` 退回单 LM 2560）；`iceland_dpout_max_width()` 返回 5120。
  - `dpoStart()` 宽模式使用 LM 对（`lm1/lm2`）+ DMA 对（`pipe/pipe2`）+ `MERGE_3D`
    （`BLEND_3D_H_ROW_INT`, mode 3），每个 SSPP 写半宽 `hsize`、右半 `SRC_XY.x=hw`
    与全行 stride；LM 右半置 op_mode bit31；CTL_1 写 `MERGE_3D_ACTIVE(0x0e4)`、双 pipe、
    双 LM、`MERGE_3D_FLUSH(0x100)`，INTF_0 PINGPONG mux 取左 LM；`dpoFlip()` 双 pipe
    同步 `SRC0_ADDR` 与 flush；`dpoBusy()` 检查双 mixer/双 pipe/MERGE_3D 占用。

### 4.2 非供电扩展坞 VBUS（DPX item 4）

[`patches/m2/iceland-vbus-otgfast.patch`](../patches/m2/iceland-vbus-otgfast.patch)
（`package/usb/IcelandDwc3.cpp` + `package/power/IcelandBatteryProbe.cpp`）：

- Dwc3 导出 `iceland_usb_sink_contract()`：仅当 UCSI 新鲜连接状态且 `power_dir=0`
  （我方 sink）且 `power_op_mode>=2`（存在 PD/Type-C 电流合同，扩展坞带充电器）时为真。
- Battery `bmCheckOtg()` 新增 `icebatt_otgfast`（默认 1，`=0` 恢复仅等待 SOCCP 0x50：
  - 上述 sink+contract 情形保持 VBUS 禁止/等待；
  - 无合同（opmode≤1 的非供电扩展坞）或 UCSI 尚未给出合同状态时，允许在电源/温度安全
    窗口内直接拉起 OTG boost（`0x3b` 1000 mA → `0x13=1`），不再被 `0x50` 阻塞。
  - 日志 `[battery] otgfast: ...` 与既有 `release`/`attach retry` 状态机保持兼容。

## 5. 静态门禁与编译验证（2026-12-24 本地实测）

| 项目 | 状态 | 证据 |
| --- | --- | --- |
| M2 source patches | ✅ | `./scripts/apply-m2-fixes.sh` 幂等；全部 7 份补丁对 base 文件 `git apply --check` CLEAN |
| `./scripts/build-opensource.sh` | ✅ 退出码 0 | XNU 4K 内核链接成功（`kernel/kernel.macho` sha256 `126053cd...`）；M2 改动参与编译与链接 |
| `check-pac.py` | ✅ | 8 fixtures / 2659 slots / 211 discriminators；7 binaries / 254 objects，0 untyped PAC |
| `check-undef.py` | ✅ | 15 archives，0 missing strong / 0 missing weak（含 `iceland_gpu_fence_deadline_notify`） |
| `check-publishable.sh --all` | ✅ | 89 files checked，无二进制/闭源/个人标识 |
| `build-gpu-userland.sh --check` | ⚠️ 宿主缺依赖 | pin/补丁/AdrenoMetal 检查通过；宿主缺 rustup 1.98.0 + Mesa compiler archives，未产出 bundle |

## 6. 当前限制与下一步（Gate 3 前）

1. 在项目机安装 `rustup` 1.98.0 + `rust-src`、`glslang`、`bison`、`flex 2.6.4`，执行：
   - NativeMetal 主路线：`./scripts/build-gpu-userland.sh`
   - Turnip 对照路线（Mesa 编译较久）：`./scripts/build-gpu-userland.sh --route turnip`
   - 打包：`./scripts/build-gpu-userland.sh --addon build/gpu-addon.img`
2. 以真实固件重建完整内核（M1 输入齐备后 `./scripts/build-full.sh`），在 `kernel_args`
   中加入 `gpu-metal=1`、`iceland-gpu-dcvs=1`、`agx-mac-profile=1`、`ci-mps=0`、
   `icedp=191`、`icedp_s3=1`、`icedp_out=3`、`icedpa=0x79`、`icedpo_4k=1`、`icedp_hbr3=1`
   （`agx-mac-fetch=0` 仅用于 A/B 对照）。
3. 按 [`phase-m2-gate3-runbook.md`](phase-m2-gate3-runbook.md) 执行 Gate 3：120/144Hz
   UBWC 桌面与 Safari/Flutter/截屏无花屏；制造 GPU 超时验证 500 ms hangcheck → warm
   reset → 仅跳过挂死任务且桌面恢复；USB-C 外接 DP（含 >2560 宽/ HBR3 若 sink 支持）
   画面与 48 kHz LPCM 音频输出；非供电扩展坞 VBUS 自动上电。


## 7. 验收后修复（对应 `docs/phase-m2-acceptance.md`）

- **P0 #1 `setup-workspace.sh` 全新环境必挂**：Openssl 依赖路径修正为
  `Silicon/Silicium/OpensslPkg/Library/OpensslLib/openssl`；UniXNU 子模块初始化补入
  `drivers/AdrenoMetal`、`drivers/Adreno740`，与 `.gitmodules` 和 `apply-m1-fixes.sh` 对齐。
- **P0 #2 `build-gpu-userland.sh` Native 路线 Catch-22**：`--check` 才调用
  `--check-env` 并区分“必需手动安装的 rustup/cargo”与“首次构建自动生成的 Mesa 源/编译器归档”
  （后者不影响 `--check` 通过）；正式 `--route native` 只预检 cargo/rustup/SDK 后直接进入
  `build-native-metal-plugin.py`，由 `ensure_mesa_compiler_archives()` 自动拉取/编译 Mesa。
  模拟 `CHECK_ONLY=0` 实测可越过 Mesa 缺失并触发自动准备（不再提前 `exit 1`）。
- **P0 #3 Fence-deadline boost 幽灵提频/覆盖/计数**：改为 16 槽 per-waiter 截止表
  （`GpuFenceWaitSlot`）：`notify(fence, remaining_us)` 占槽，`NativeAdrenoSubmit::wait` 的
  RAII guard 在所有退出路径 `cancel(fence)` 清槽；DCVS 只在存在活动槽且
  `[deadline-3ms, deadline+50ms]` 内、并且 `gSubmit.outstanding() > 0` 时提升 floor；
  计数仅在进入 boost 窗口边沿（`fenceBoostWindow` false→true）递增，日志配额不会被同一窗口刷满；
  多个短/长等待各自独立，不再互相覆盖。
- **P1 #4 DPU journal/校验**：`kDpoJournal` 112→192；宽模式合并路径新增
  `lm1 >= 4 && m3d < 6` 校验，越界在写寄存器前拒绝。
- **P1 #5 VBUS 日志标志 & Turnip 共享树污染**：
  - `otgfast` 日志条件改为 `fastSource && !partnerDfp && !otg_boost_on &&
    (otg_notif_mask & 8u)==0`，设置 `|=8u`；拔线重置分支清 `&=~8u`。
  - `build-gpu-userland.sh` 的 Turnip 额外 Mesa 补丁改为 EXIT/INT/TERM trap 临时注入并恢复：
    反向撤销临时补丁、删除临时复制的 `patches/mesa/mesa-iceland-*.patch`、还原
    `adreno-compiler-inputs.json` 备份；`prepare_mesa` 改为先用
    `mesa_patch_identity.validate_recorded_patches()` 校验，幂等跳过已应用的 39 个记录补丁。
    实测 Turnip 模拟运行后记录文件 SHA 与 Mesa 树统计均与运行前一致、临时补丁文件数为 0。
- **P2 #6 指针一致性 & 手册**：`icelandGpuRestart()` 统一使用传入 `ring` 参数执行
  CP init/idle/submitUnfenced；Gate 3 手册明确 `agx-mac-profile=1` / `ci-mps=0` /
  `agx-mac-fetch=0` 仅属 `--route turnip`，`--route native` 不消费。

复验（2026-12-24）：

- `./scripts/apply-m2-fixes.sh` 幂等通过；7 份补丁对 base 文件 `git apply --check` 全 CLEAN。
- `./scripts/build-opensource.sh` 退出码 0（kernel sha256 `126053cd...`）；`check-pac` 通过；
  `check-undef`：15 archives，0 missing strong / 0 missing weak。
- `./scripts/build-gpu-userland.sh --check` 仅报告 rustup/cargo 缺失（Mesa 缺项标注为自动生成）。
- Turnip 模拟运行 trap 恢复验证通过：`record_same=YES`、`mesa diff` 统计前后一致、临时补丁 0。


## 8. 复验后修复（对应 `docs/phase-m2-acceptance.md` #7）

- **P1 #7 `gGpuFenceWaitSlots` 释放竞态**：`iceland_gpu_fence_deadline_cancel()` 与
  `iceland_gpu_sleep()` 的槽位回收均改为 `2 -> 1 -> 0` 三态释放：先 CAS `2 -> 1` 独占槽位，
  在持有 `state==1` 期间清零 `fence/at/until`，最后 `release` 写回 `0`；并发 `notify()` 的
  `CAS(0 -> 1)` 在字段清零完成前无法复用该槽，避免新写入被清零覆盖导致槽位泄漏。
- 已同步更新 `patches/m2/iceland-gpu-hang-recovery-fboost.patch` 与
  `checkouts/UniXNU-iceland/package/adreno840/IcelandGpuPower.cpp`；`apply-m2-fixes.sh`、
  `build-opensource.sh`、`check-pac.py`、`check-undef.py`、`check-publishable.sh --all` 全绿。
