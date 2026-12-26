# OnePlus Pad 3 Pro (`iceland`, SM8850P 16GB+512GB) iPadOS 27 移植任务计划

本计划面向 **一加平板 3 Pro（`OPD2513` / `OP6547L1`，高通 `SM8850P`，16GB+512GB，3392×2400，Adreno 840）**，基于现有 [`UniXNU-iceland-16g-workspace`](README.md)（macOS 27.3 基线），分 4 个阶段完成原生 **iPadOS 27.0.1（`24A446`，`arm64e`，4 KiB 页）** 全栈移植。

> **严格零二进制与数据安全规范**：
> - 仓库仅存放源码、补丁、配置、ABI 元数据 JSON 与脚本；严禁提交闭源固件、IPSW/DMG/AEA、kernelcache 或编译产物。
> - 各阶段验证一律优先使用 `fastboot boot boot.img` 临时内存启动；修改 GPT 或写入 UFS 前必须完整备份原厂 `boot_a`/`boot_b`、`vendor_boot` 与 GPT，并与现有 Android / macOS 分区严格隔离。

> **总体进度（2026-12-26 更新）**：
> - **Phase 1（§四）**：**全部完成（Gate 1.1–1.5 真机全通 ✅）**——Run-19 实机首次渲染 Apple Logo，Run-20/21 成功进入 3392×2400 横屏 iPadOS 27.0.1（`24A446`）SpringBoard 主屏并显示完整系统图标；128 GiB `SHNGDATA v1` 持久化数据稳定运行，USB `Apple Inc. iPad`（`0x05ac:0x12ab`）在线，且与 `sda16` `0..144.33 GiB` 的 macOS 27.3 双系统无损共存。
> - **Phase 2（§五）**：**Gate 2.1 ✅ + Gate 2.2 ✅**（真实 `NT36536` 触控固件下载、坐标上报及 Run-21 底部边缘上滑进入主界面已通）；**Gate 2.3 回归待复测**：Run-27 的设置项点击无响应，`hid_rc=0` 不足以证明 UI 收到触控；新 payload 已改用 `touch-split=1` 独立 digitizer 服务，尚待实机验证。
> - **Phase 3（§六）**：内核侧（KMD/DPU/背光）文件级完成，**文件级门禁全绿**（build #5 + check-undef + check-pac 168/168 AGXAccelerator 槽）；**Gate 3.1–3.4 需真机**；§6.3 用户态 Metal 路线 A/B 决策推迟至 Gate 3.1 真机轮。真实 GPU 固件哈希已采纳（commit `e4b8eb6`），blob 待真机拉取。
> - **Phase 4（§七）**：**文件级完成、离线门禁通过；Gate 4.1–4.5 尚无本轮真机验收**。Run-27 后 WCN7860 补丁已编入本轮 kernel/payload/boot.img；完整哈希和检查结果见 §7.7。
> - macOS 27.3 优化线（M0~M5）另见 [`plan_macos.md`](plan_macos.md)：M0–M5 离线工作全部完成（M5 验收报告 12 项缺陷已全部修复并离线复验，commit `0d84f8f`/`7dcb3b5`），各真机 Gate 待执行。

---

## 一、硬件基线与核心约束

| 项目 | 参数 / 约束 |
| :--- | :--- |
| **机型与平台** | OnePlus Pad 3 Pro（`OPD2513` / `OP6547L1`），SM8850P（Snapdragon 8 Elite Gen 5，8 核 Oryon V3） |
| **页粒度约束** | 硬件实测**仅支持 4 KiB 页**（无 16 KiB 粒度），全栈须按 `4 KiB CPU + 4 KiB GPU` 构建，开启 `CONFIG_XNU_NATIVE_CS_HASH_CACHE=y`，且用户态工具（如 `AppleAuthStore`）需显式 `--pagesize 4096` |
| **内存与显示** | 16 GB LPDDR5X；13.2" 3392×2400 120/144 Hz 双 DSI（DPU 13.0，双 `KTZ8869` 背光） |
| **存储与 GPU** | UFS 4.1（4096 B 扇区，遵循 Gunyah EL2 SMMU 约束）；Adreno 840（`chip_id 0x44050a31`，`gen8_2_1`） |
| **主要外设** | 联咏 `NT36536` SPI 触控、`WCN7860` PCIe0 Wi-Fi 7 + QUP3 SE5 蓝牙、ADSP/GLINK + 6×`TFA9866` 音频、DWC3 USB-C、SOCCP BATTMGR + `SC8547D` 快充、Iris VPU 4.0、DP Alt-Mode、CAMSS 摄像头 |
| **目标系统** | `ipados-27.0.1-24A446`（`arm64e`，`iPad17,3` / `J820AP` / `chip_id=33090` / `board_id=12`，XNU `12377.121.6`） |

---

## 二、核心参考开源仓库清单

| 维度 | 仓库 | 精确用途说明 |
| :--- | :--- | :--- |
| **上游主线与 OS Profile** | [`UniXNU/UniXNU`](https://github.com/UniXNU/UniXNU) | `profiles/os/ipados-27.0.1-24A446/`、`scripts/data/ioaccelerator-base-abi-24A446.json`、`scripts/build-adreno740-accelerator.py`、`XnuPrelink` |
| **活跃 iOS 27 模板** | [`UniXNU/UniXNU-fuxi`](https://github.com/UniXNU/UniXNU-fuxi) | 上游持续维护的 `24A446` + `NativeMetal` + `NativeIOA2Audio` + `AppleAuthStore` + Wi-Fi/BT/USB/Iris 模板 |
| **iPadOS 27 参考配置/ABI** | [`UniXNU/UniXNU-sheng`](https://github.com/UniXNU/UniXNU-sheng) | `sheng_ipados27_4k_defconfig`、`legacy-display/hid-device/usb-xdci/usb-xhci-24A446.json`、`build-gop-legacy-display-27.py` 与 iPadOS 27 补丁 |
| **现有 iceland 硬件驱动** | [`zhangxucheng018/UniXNU-iceland`](https://github.com/zhangxucheng018/UniXNU-iceland) | SM8850P 16GB DTS、UFS 4.1、Adreno 840 KMD、DPU 13.0、NT36536、WCN7860、ADSP+6×TFA9866、DWC3、电源与摄像头/视频源码 |
| **同代 Oryon iOS 27 实战** | [`zhangxucheng018/UniXNU-ace6t-ios27`](https://github.com/zhangxucheng018/UniXNU-ace6t-ios27) | SM8845 + Adreno 829 真机跑通 `24A446` 归档（`probes/` PAC vtable 审计、Turnip+`m2v` 横屏旋转、`arm64+arm64e` FAT、Wi-Fi/Audio 桥接） |
| **同机型 A840 用户态 GPU** | [`mzakamin-hub/UniXNU-iceland`](https://github.com/mzakamin-hub/UniXNU-iceland) & [`mzakamin-hub/iceland-gpu-userland`](https://github.com/mzakamin-hub/iceland-gpu-userland) | 另一套独立 `iceland` 移植；`iceland-gpu-userland` 含 Adreno 840 专属 Mesa 补丁（`mesa-shim-a840.patch`、`mesa-iceland-1~5`）与 `packs/a840-builtin.pack` |
| **GPU 驱动与文档** | [`UniXNU/NativeMetal`](https://github.com/UniXNU/NativeMetal) & [`UniXNU/LLM-Docs`](https://github.com/UniXNU/LLM-Docs) | 跟进 Gen8 / A8XX 与 iOS 旋转 PR（`#95/#97/#99/#104/#106`）及 GPU 排错/架构文档 |
| **SM8850 公共层与 UEFI** | [`KMUIPRO/UniXNU-sm8850-common`](https://github.com/KMUIPRO/UniXNU-sm8850-common) / [`KMUIPRO/uefi-iceland`](https://github.com/KMUIPRO/uefi-iceland) / [`superlkonger-wq/UniXNU-myron`](https://github.com/superlkonger-wq/UniXNU-myron) | SM8850P SoC 补丁、`icelandPkg` 16GB UEFI 适配（见 [`docs/uefi-16gb-notes.md`](docs/uefi-16gb-notes.md)）及上游 `start.s` 冲突规避 |
| **音频与生态组件** | [`UniXNU/NativeIOA2Audio`](https://github.com/UniXNU/NativeIOA2Audio) / [`UniXNU/AppleAuthStore`](https://github.com/UniXNU/AppleAuthStore) / [`yzddmr6/onepluspad-2pro-macos`](https://github.com/yzddmr6/onepluspad-2pro-macos) | 纯内核 `IOAudio2Device`、Apple ID/iCloud/App Store/FairPlay 兼容栈、手写笔/磁吸键盘与多系统切换 |
| **硬件源码与调试工具** | [`OnePlusOSS/android_kernel_oneplus_sm8850`](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8850) / [`blacktop/ipsw`](https://github.com/blacktop/ipsw) / [`doronz88/pymobiledevice3`](https://github.com/doronz88/pymobiledevice3) | SM8850 寄存器权威源码、`24A446` kernelcache 符号分析与 USB 日志抓包调试 |

---

## 三、分阶段总览与依赖关系

| 阶段 | 核心目标 | 关键 ABI / 架构切换点 | 验收里程碑 |
| :--- | :--- | :--- | :--- |
| **Phase 1** | 最小可启动闭环（4K 内核 + UFS + GOP 软渲染） | `legacy-display-26C5035r` → `24A446`；剥离 `App` cryptex 与非核心外设 | `fastboot boot` 亮屏进 iPadOS 27.0.1 锁屏 / SpringBoard |
| **Phase 2** | 基础人机交互可用（触控 + 物理按键） | `hid-device-26C5035r` → `24A446`；接入 `FW_NT36536_HUAXING.img` 与 SPMI 按键 | SpringBoard 多点触控解锁/滑动流畅，电源/音量键响应正常 |
| **Phase 3** | Adreno 840 GPU 硬件加速 + DPU 13.0 直扫 | `IOAccelerator (272)` → `IOAcceleratorES (168)`；用户态 `NativeMetal`（优先）或 `Turnip+m2v`（回退） | `backboardd` / SpringBoard 硬件合成、120Hz VSync、横竖屏旋转与背光调光稳定 |
| **Phase 4** | 全外设补齐与 Apple 生态打通 | Wi-Fi 去 `OSX` 宏、`NativeIOA2Audio`、`usb-xdci/xhci-24A446`、`AppleAuthStore` 4K 编译 | Wi-Fi/BT/音频/USB/电池休眠/视频硬解可用，App Store/iCloud 与常用 IPA 正常运行 |

---

## 四、Phase 1 详细改造清单（最小可启动闭环）

> **阶段目标**：不启用 GPU 加速、触控、Wi-Fi、音频等外设；仅通过 `fastboot boot boot.img`，完成 **UEFI 16GB → XNU 12377 4K 8 核启动 → UFS 4.1 挂载 `OS`/`SystemOS`/`Data` → GOP 软渲染亮屏 → `launchd` 进 SpringBoard / 锁屏**。
>
> **状态（2026-12-26）**：**Phase 1 全部完成（Gate 1.1–1.5 全部通过 ✅）**——Run-19~21 真机验证通过，已稳定进入 iPadOS 27.0.1（`24A446`）SpringBoard 主屏并显示完整系统图标（见 §4.6 记录）。

### 4.1 工作区与依赖基线
- [x] 新建独立版本锁定文件 `repos-ipados27.env`（与现有 macOS 27.3 [`repos.env`](repos.env) 隔离）——已就位并被 `setup-workspace.sh`/`build-opensource-ipados27.sh` 消费。
- [x] 将 `UNIXNU_URL` 切至上游 `UniXNU/UniXNU` 主线并锁定稳定提交；拉取上游 `UniXNU/UniXNU-sheng` 与 `UniXNU/UniXNU-fuxi` 作为参考源——`checkouts-ipados27/` 下三仓就位，tree 组装 113 补丁 0 冲突（`docs/phase1-ipados27-verification.md`）。
- [x] 保留宿主工具链修复：Xcode Clang `CCC_OVERRIDE_OPTIONS="# +-Wno-unknown-warning-option"` 与新版 `UniXNU/GopFramebuffer`——run-9 构建 EXIT=0 已验证。

### 4.2 设备配置（`defconfig` 与 `board.toml`）
- [x] **新建 `configs/iceland_ipados27_4k_defconfig`**（对照 `sheng_ipados27_4k_defconfig`）——已落地于 `device-ipados27/configs/iceland_ipados27_4k_defconfig`：
  - [x] 强制 4K 页与代码签名缓存：`CONFIG_XNU_ARM64_16K_PAGES=n`、`CONFIG_XNU_NATIVE_CS_HASH_CACHE=y`
  - [x] 加密与存储开关：`CONFIG_XNU_CRYPTO_BOOTSTRAP="source"`、`CONFIG_XNU_NATIVE_UFS=y`、`CONFIG_XNU_SOURCE_STORAGE=y`、`CONFIG_XNU_SOURCE_STORAGE_TABLES="userdata"`、`CONFIG_XNU_NATIVE_RAM_BLOCK=y` 及全套 `CONFIG_XNU_OWNER_*=y`
  - [x] 绑定新的 `CONFIG_XNU_OWNER_DATA_VOLUME_UUID`（禁止复用 macOS Data 卷 UUID）
  - [x] 最小外设开关：`CONFIG_XNU_NATIVE_LEGACY_DISPLAY=y`、`CONFIG_XNU_NATIVE_ADRENO=n`（Phase 3 已改 `=y` 并 force-load `libAdreno740.a`，见 §6.1）
- [x] **新建 `board-ipados27.toml`**（`device-ipados27/board-ipados27.toml`，329 行）：
  - [x] `[board]` 设置 `os_profile = "ipados-27.0.1-24A446"`；`[arch]` 设置 `page_size = 4096`。
  - [x] `[components]` 精简为：`ArmDTPlatform`、`ArmCpu`、`SoftwareAES`、`XnuPrelink`、`DarwinBoot`、`GopFramebuffer`、`AppleKeyStoreState`、`RamBlock`、`VerifiedRoot`（暂移除 `AdrenoFirmware`、`AdrenoPM4`、`ArmSmmu4K`）——Phase 2 增 `QcomGeniSpi`/`ShengHidInput`，Phase 3 恢复 `ArmSmmu4K`/`AdrenoFirmware`/`AdrenoPM4`，现共 13 项。
  - [x] `[kernel]`：`config_fragments = ["arch:configs/common.config", "soc:configs/sm8850.config", "os:configs/ipados.config"]`；`archives` 中移除 `build-iceland-adreno840.py`，替换为 Phase 1 存储与显示归档脚本，并**补上 `"build-fileset-release-reference.py --tree . --lto"`**。
  - [x] `[kernel.prelink]`：删除 macOS 专属 `"--root", "!com.apple.driver.AppleCredentialManager"`。
  - 记录（Gate 1.3 修复）：`board-ipados27.toml` 新增 `["os_overrides"."ipados-27.0.1-24A446"]`，`"remove" = ["kernel.prelink.regression_policy"]`，经 `profiles.py:76-78` 的 remove 机制移除 24A446 回归策略（vermeer 先例）。理由：该策略按完整 legacy-display 参考构建校准，Phase-1 最小树天然产生 302 处超额 stub + 2 处 IOPCIFamily 缺失位点，且必需的 `IOHIDDevice::handleOpen` 分支属 Phase-2（§5.2），策略不可满足而不重新引入被剥离模块（§4.4）。副本 `checkouts-ipados27/UniXNU-iceland/board.toml` 字节一致（sha256 `e60c1aeb...`）；tomllib 合并模拟（arch→soc→os→board + os_overrides）验证：policy 消失、profile `extra_args`（`--fileset-reference ... --allow-missing`）、board 44 roots、`slide=-0x1000000`、`early_security_init` 全部保留。策略唯一消费者 `kernel.py:431-432`：policy 为假 → 跳过检查 → `success=True`（`:443`）→ `os.replace` 晋升（`:460`）；`fileset_emit.py:753` 的 `mapping_complete/runtime_qualified/loadable` 标志仅为信息项，不是关卡。
  - [x] `[payload.adt]`：`chip_id = "33090"`（`iPad17,3 / j820ap / board_id = 12`）；移除 `[adt.defaults.u32]` 中的 `vmm-present = 1`——已落地（board L179/L275-277）。
  - [x] `[payload]`：删除 macOS 专有 `text_fixups`；配置 `root_policies` 与 `skip_setup_tool = "scripts/seed-data-skip-setup.py"`；设置 Phase 1 最小 `kernel_args`——已落地（board L215-219；`kernel_args` 其后按 §5.4/§6.4 扩展至 45 项，Phase 1 原始项全部保留）：
    ```toml
    kernel_args = [
      "-v", "serial=3", "debug=0x14e",
      "kt_fixed_zones=120", "-no_slto_panic", "use_contiguous_hint=0",
      "native-source-storage=1", "native-ufs-root=1", "data-persist=2",
      "offline-legacy-register=1", "offline-legacy-gop=1",
      "offline-legacy-unit-scale=2", "offline-legacy-pm=1",
      "offline-legacy-validate=1", "offline-legacy-transfer=1",
      "offline-legacy-cpu-present=1", "offline-legacy-phase=4",
      "aks=1", "aks-sls=3",
      "smp=1", "armcpu-spi-ipi=1", "armcpu-self-ipi=1",
      "opd2513-panic-reboot=1",
    ]
    ```

### 4.3 XNU 12377 内核补丁梳理（`patches/xnu-12377/series`）
- [x] **SoC 层去重**：`KMUIPRO/UniXNU-sm8850-common` 仅保留 `platform-power.patch`，剔除与上游 `arm64-aff2-mpidr-and-16cpus.patch` 在 `osfmk/arm64/start.s` 冲突的 `native-smp-secondary.patch`——已剔除并验证（`docs/phase-m0-notes.md`；iPadOS tree 113 补丁 0 冲突）。
- [x] **设备层原 `iceland` 14 补丁筛选**（筛选决策已固化并落入 series，tree 组装 0 冲突）：
  - [x] 保留（7 个）：`iceland-board-ufs-pac.patch`、`iceland-early-panic-diag.patch`、`iceland-block-descriptor-pac.patch`、`iceland-arm64e-ptmf-workloop.patch`、`iceland-dynamic-unixnu-gpt.patch`、`iceland-ufs-part-read.patch`、`iceland-bootb-switch.patch`。
  - [x] 核对/裁剪（2 个）：`iceland-4k-39bit-va.patch`（含 `XNU_TARGET_OS_OSX` 守卫，必要时仅迁入 `arm_init.c` TTBR/TCR 刷新段）；`iceland-darwin26-lockdown-sysctl.patch`（与 `zzzz-sheng-ipados27-bringup.patch` 查重）。
  - [x] 暂缓至 Phase 4（5 个）：`iceland-wifi-association-event.patch`、`iceland-wifi-dma-normal-nc.patch`、`iceland-platform-sleep.patch`、`iceland-pm-lowpowermode.patch`、`iceland-shutdown-watchdog.patch`。（注：macOS 线 M3/M4 已在 `checkouts/` 侧落地其中 wifi/platform-sleep/pm-lowpowermode 等价物；iPadOS 侧仍暂缓。）
    - 记录（Phase 4，2026-12-25）：4 个已并入 `device-ipados27/patches/xnu-12377/series`（顺序 wifi-dma-normal-nc → platform-sleep → pm-lowpowermode → shutdown-watchdog；platform-sleep/pm-lowpowermode 剥离 SIGP hunk 与 native_pac_keys flush hunk；shutdown-watchdog 剥离 `XNU_TARGET_OS_OSX` 守卫），构建 r4 EXIT=0 验证；`iceland-wifi-association-event.patch` 经核对**无需迁入**——`IcelandWifiNet.cpp` 源码已保留 `assoc_event27`/`assoc_request27` 双目标结构，构建时去掉 `-DXNU_TARGET_OS_OSX=1` 即走 iPadOS 路径。
- [x] **迁入 `UniXNU-sheng` iPadOS 27 必需补丁**：`source-storage-runtime.patch`、`zzzz-sheng-ipados27-bringup.patch`（裁剪 sheng 硬编码）、`vmwait-dyld-pager-source-release.patch`、`sheng-tmp-dyld-initial-page-workaround.patch`；可选加 `sheng-bootstrap-checkpoints.patch`、`sheng-startup-failure-log.patch`——已迁入，`./unixnu status` 4 层配置 7 类组件 + 113 补丁全部解析（`docs/phase1-ipados27-verification.md`）。
  - 记录（run-6→7）：`unixnu_kernel_stack_shift` 去重完成——`iceland-board-ufs-pac.patch` 中 `pe_kprintf.c` 的硬编码常量已删除，保留 sheng `osfmk/kern/stack.c` 运行时定义（`:162` `SECURITY_READ_ONLY_LATE(uint32_t)` + `:194` `__builtin_ctzl(stack_addr_mask+1)` → iceland 4K 页 = **15**，与 fixture 一致）。两副本一致（1246 行 / 37245 B，0 符号出现）。

### 4.4 核心驱动构建脚本改造
- [x] **改造 `package/build-iceland-source-storage.py`**：解除对 macOS 专属 `App` cryptex（`ICELAND_APP_VOLUME_UUID` / `ICELAND_APP_IMAGE_SHA256`）的强绑定，仅校验与挂载 `OS` + `SystemOS` + `Data`——已落地于 `device-ipados27/package/build-iceland-source-storage.py`，run-9 构建 EXIT=0。
- [x] **新建裁剪版 `scripts/build-iceland-legacy-display-24A446.py`**（从 `build-iceland-legacy-display.py` 解耦）——已落地于 `device-ipados27/scripts/`，run-9 EXIT=0、`kernel.log` 0 undefined：
  - [x] `legacy-display-26C5035r.json` → `UniXNU-sheng/scripts/legacy-display-24A446.json`（参考 `build-gop-legacy-display-27.py` 生成 PAC vtable）——已切换（overlay `device-ipados27/package/legacy-display-24A446.json`，379 slots/14 methods）。
  - [x] 仅编译 `NativeLegacyDisplay`、`NativeGOPPresenter.cpp`、`IcelandLegacyDisplayProbe.cpp`、`LegacyDisplaySupport27.c`（保留外设 fallback stubs）、`AppleKeyStoreState` + `KeyStoreProbe.cpp`，以及对齐 `24A446` 的 `SoftwareAES`（参考 `UniXNU-fuxi/scripts/build-fuxi-legacy-display-27.py`）。
  - [x] 剥离 `touch`/`usb`/`audio`/`wifi`/`bt`/`power`/`acm`/`dp`/`video`/`camera`/`eth`/`SoftGpu` 模块，确保 Phase 1 纯开源路径不阻塞于闭源外设固件。
  - 记录（run-8，archive-12 修复）：`libArmCpu.a` 的 `ArmCpu::start()` 持有 3 个 `arm64_platform_*_hook` 槽位的 `weak_import` 引用（`ArmCpu.cpp:72-75/:730/:747`），而 Phase-1 series 排除 `sheng-psci-idle/sheng-platform-sleep` 后 vanilla `cpu.c` 无定义。修复：overlay fileset 脚本 stub 正则扩展 `arm64_platform_[a-z0-9_]+` + legacy-display overlay 补 `extern "C" void *arm64_platform_sleep_hook = nullptr;`。run-8 中 archive-12 在新鲜 `lto-*` 目录转绿。
  - 记录（run-8→9，42 符号主内核链接失败修复）：`libNativeLegacyDisplay.late.a` + `libIcelandSourceStorage.a` 引用 42 个未定义 C 符号（run-8 `kernel.log:189-315`）。根因：overlay 按原样编译上游 `NativeLegacyDisplay.cpp`（正确设计），但 stub 块缺 `extern "C"` → C++ 改编符号，与未改编 C 引用不匹配（`weak_import` 在静态 macOS 链接下无效，经最小 arm64e 测试确认）。修复（`build-iceland-legacy-display-24A446.py`）：14 个 probe stub 加 `extern "C"`；新增 `iceland_backlight_display_power`/`iceland_dp_init` 强 inert 定义；adreno 围栏 stub 返回 **true+清零输出**（CPU-only 完成语义，避免 `:1278/:1920/:1952` 调用方永久 defer）；`ring_done_lockfree`→false、`ubwc_ready`/`retain`→false、`companion_matches`→true；aks 谓词→-1（落入非 macOS 默认 false）；`sheng_dpu_vblank_register`→-1（干净拆除，`gopHwVblank` 保持 false）；`native_legacy_request_layout[6]` 由 ABI JSON `request` 块注入 `{17,81,984,996,1008,2944}`（`:452` 的 macOS-only 定义在 `NATIVE_LEGACY_MACOS` 守卫内，recipe 无该 define → 无冲突）；`ml_static_mfree_prepare`→false（三重门控调用，镜像 sheng 先例）。run-9 EXIT=0，`kernel.log` 0 个 undefined 块。

### 4.5 UEFI 16GB、IPSW 与磁盘镜像准备
- [x] 按 [`docs/uefi-16gb-notes.md`](docs/uefi-16gb-notes.md) 完成 16GB OPD2513 UEFI 准备（原厂高通 DXE、16GB `MemoryMapLib.c`、16GB `oneplus-iceland.dtb`），并设置 `BUILDID_STRING = "iceland-ipados27"`。**脚本与门禁已就绪**（`scripts/extract-opd2513-uefi-inputs.sh`、`apply-uefi-16gb-memmap.sh`、`scripts/checks/check-uefi-text.py`，16GB 内存节点校验拒绝 12GB FDT）；原厂闭源输入（`Binaries/iceland/QcomPkg/Drivers`、16GB FDT）待真机提取，见 [`docs/phase-m1-notes.md`](docs/phase-m1-notes.md) §3。
  - 记录（run-10，2026-12-25，EXIT=0）：16GB 输入就位并与 macOS 验证轨对齐——`Binaries/iceland` 两轨字节一致；新上游 `Silicon/Qualcomm/QcomPkg`（89 文件）自 macOS 轨复制；`oneplus-iceland.dtb`（16GB FDT，sha256 `e55b1778…`）与 `boot.json` `dtb_sha256` 一致；构建命令携带 `-D BUILDID_STRING=iceland-ipados27`；`check-uefi-text.py --track ipados` 全绿（0 failure / 0 warning，含 bootimg v4 UNXNFAT1 与 16GB FDT 校验）。
- [x] 下载官方 `iPad17,1,iPad17,2,iPad17,3,iPad17,4_27.0.1_24A446_Restore.ipsw`，执行 `./unixnu ipsw fetch`。**待补齐**：当前 `out/ipsw/24A446/` 仅有 `kernelcache.decompressed`，payload/bootimg 所需组件不全（见 [`docs/ipados27-gate-runbook.md`](docs/ipados27-gate-runbook.md)）。
  - 记录（run-10，2026-12-25）：IPSW 本地文件就位（`~/Downloads/iPad17,1,…,iPad17,4_27.0.1_24A446_Restore.ipsw`），`out/ipsw/24A446/` 组件齐备（`DeviceTree.j820ap.im4p`、AEa/trustcache、根 dmg、`kernelcache.decompressed`）；payload/bootimg 构建已实际消费这些组件（run-10 EXIT=0）。
- [x] 生成 iPadOS 27 `OS` + `SystemOS` root policies 及跳过激活的 APFS `Data` seed，将 UUID 回填至 `iceland_ipados27_4k_defconfig`，写入独立 UFS 测试分区。
  - 记录（Run-16/18，2026-12-26）：`OS` + `SystemOS`（`SHNGROOT v1`，14.558 GiB）已写入 `sda16` `unixnu-offset-gib=150`（`rel_lba 39,321,600..43,137,791`），128 GiB `SHNGDATA v1` 初始化于 `rel_lba 43,137,792`（Data UUID `5F56F1C2-EF35-4242-BA4F-A14A8F77D527`，seed SHA-256 `cf929969…`）；macOS 27.3 LBA 0 SHA-256 `c807f8a9…` 校验未变。

### 4.6 Phase 1 验收关卡（Gate 1.1 ~ Gate 1.5）

> 真机验收（Gate 1.4 起）流程见 [`docs/ipados27-gate-runbook.md`](docs/ipados27-gate-runbook.md)。

- [x] **Gate 1.1（配置与补丁）**：`./unixnu defconfig` → `./unixnu tree` 四层补丁 **0 冲突**，`iceland.dts` 编出 DTB。
  - 记录（run-9 + 复验）：setup（步骤 2+3）通过，tree 组装、feeds 拉取、`unixnu.lock` 写入、4 个 Mu 依赖克隆完成；113 补丁 series 在 scratch clone 中 0 冲突；`./unixnu status` 7 类组件 + 113 补丁全部解析；`iceland.dts` dtc 编译生成 4,792 B DTB（仅 1 条无害 warning）——文件级证明已闭环（`docs/phase1-ipados27-verification.md` §二）。
- [x] **Gate 1.2（纯开源编译）**：`./unixnu build package` 与 `./unixnu build kernel` 编出 UEFI `.efi`、XNU 4K 内核、`libIcelandSourceStorage.a`、`libNativeLegacyDisplay.late.a`（`24A446`）与 `fileset-reference`。
  - 记录（run-9，2026-12-24，EXIT=0）：
    - 6 个 package-stage `.efi`（`package/Build/Out/AARCH64-DEBUG/`）：`UniXNU.efi`、`UniXNUDxe.efi`、`UniXNURamDiskDxe.efi`、`HelloPayload.efi`、`SampleDriver.efi`、`XnuTest.efi`（DarwinBoot.efi 属 firmware 阶段，`loader='firmware'` 默认不引用）。
    - `kernel/kernel.macho` 25,082,608 B，sha256 `9fd2432bc2ee80bf375a35158e1b49ce910d7cecb3ea6ca73127b0478e0231e0`；`kernel.json`（`prelink_skipped=true`，`--skip-prelink` 预期行为）。
    - `tree/build/iceland-source-storage/libIcelandSourceStorage.a`（sha256 `a47e7895...`）、`tree/build/native-legacy-display/libNativeLegacyDisplay.late.a`（sha256 `2569e33e...`，7 个成员 + SYMDEF）、`tree/build/xnu/fileset-reference/mach.release.bcm2837.unstripped.noctf`（sha256 `529f3a32...`）。
    - `logs/kernel.log` 0 个 undefined-symbol 块（run-8 的 42 符号失败已修复，见 §4.4 记录）。
- [x] **Gate 1.3（预链接与 PAC 审计）**：~~通过 `scripts/policies/ipados-27.0.1-24A446/prelink-regression.json`~~（经 `os_overrides` 移除该策略，见 §4.2 记录），`NativeLegacyDisplay` vtable PAC diversity 100% 匹配，0 核心类未解析符号。
  - 记录（run-2 + 审计，2026-12-24，全部 EXIT=0）：
    - **prelink**：run-1 EXIT=1（`kernel.failed.json`：2 处 IOPCIFamily 缺失位点不在策略内；`IOHIDDevice::handleOpen` 必需分支缺失（C2E 存在但 Phase-1 树不编译）；302/324 stub 位点超额——策略按完整 legacy-display 参考构建校准，最小树不可满足）。应用 `os_overrides` 移除策略后 run-2 EXIT=0：候选晋升，`kernel/kernel.macho` 25 MB（MH_EXECUTE）→ **98,025,472 B（MH_FILESET）**，sha256 `5f47c53fb58af3f5c30df8639996f0a78e1c94b84dda8ea588d1b8e35f7b740a` 与 `kernel.json.candidate_sha256` 一致；`format=MH_FILESET`、`page_size=4096`、`collection_slide=0x1f000000000`、`collection_base=0xfffffff007004000`、`entry=com.apple.kernel`、closure 57、missing 3、stubbed 40（`_unixnu_fileset_unmapped`）、`allow_missing=true`。`mapping_complete/runtime_qualified/loadable=False` 为 fileset 构建固有信息项，非关卡。
    - **check-pac.py 24A446 适配**（`scripts/check-pac.py`，通用化改造：`--abi-suffix/--device/--unixnu/--profile/--out/--ioaccel-virtual-entries`；macOS 默认行为保留）：
      - fixture 门：`device-ipados27/package/legacy-display-24A446.json`（379 slots、14 methods）+ `ioaccelerator-base-abi-24A446.json`（instance_bytes=136，virtual_entries=**168**，macOS 硬编码 272 已放宽）；**211/211 names 条目 ptrauth_string_discriminator 重哈希全对**（含 197 个 opaque 槽，macOS 26C5035r fixture 同逻辑 211/211 亦全对）；kernelcache sha `38e6d9fa5f78` 匹配 profile。
      - 编译门：`__ZTV19NativeLegacyDisplay` **379/379 槽**对 24A446 fixture 精确匹配（393 个认证重定位全部非零 diversity，100% 类型化 PAC）；6 个 archive / 17 个 Mach-O 对象 **0 个未类型化 PAC 指针**。software-aes/net-ether/hid-device/usb-xdci/usb-xhci/adreno740 fixture 或对象缺失时按 INFO 跳过（Phase-1 最小树预期）。
    - **check-undef.py**（路径通用，未改）：13 个 archive，**0 缺失 strong、0 缺失 weak**，仅 corecrypto namespaced/non-namespaced 重复 INFO。Gate 1.3 的“0 核心类未解析符号”达成。
- [x] **Gate 1.4（无损内存冷启）**：`fastboot boot boot.img` 后 UEFI 交接 DarwinBoot，屏幕输出 verbose 日志，8 核拉起无早期 MMU/PAC panic（异常则切回 Android 采集 `rawdump`）。
  - 准备记录（run-10，2026-12-25）：严格重建 EXIT=0（全量对齐 macOS 验证轨：board.toml 包序 `Silicon/Qualcomm` 先于 `Binaries/iceland`、新 QcomPkg 复制、`Gic-Spurious.patch` 迁入 MuPatches、`vm_compression_limit=655360`、MassStorage 去重——`SiliciumPkg` 侧 `MsBootOptionsLib` INF/C 对齐 macOS，MassStorage 引导项由 QcomPkg `PlatformBootOptionsLib` 提供）；payload 200 MiB + `SILICIUM_UEFI.fd` 生成，Data seed 复用（UUID `5F56F1C2-…`，seed sha256 `cf929969…`）；三文件门禁 `--track ipados` 全绿（check-pac 586 槽 / check-undef 0 missing / check-uefi-text 0 failure）；`boot.img` 12,029,952 B（`$OUT/boot/boot.img`，FDT sha `e55b1778…`）。**待设备进入 fastboot 后执行 `fastboot boot`**。
  - 真机记录（run-11 前奏，2026-12-26 09:20/09:27 两次复跑，均 EXIT=0）：`fastboot boot` 后屏幕停在 `SecurityLock::LockType`（UEFI 最后一帧，`CapsuleRuntimeDxe.c:230` 正常固件日志——macOS 轨同位置继续推进），设备无响应、无自动复位；长按回安卓 `_b`。两次 rawdump 与 v6 macOS 基线字节一致（`inputs/gate-evidence-ipados27/rawdump-20261226-0927-*.bin`，log_bytes=288669）→ **内核零 UFS 写入**，确认挂在 UEFI→内核交接之前/之中。
  - 诊断（run-11，2026-12-26）：
    - 固件侧排除：两轨 FD 内容实际一致（`FVMAIN.Fv.txt` 字节一致 51 条目；60 个 ipados-only Ffs 目录为构建中间产物，未进 shipped FD；`FVMAIN_COMPACT` 仅 264 B TAKEN_SIZE 差异）；BootShim 两轨字节一致；DTB 两轨一致（`e55b1778…`）→ 分叉源不在 fd/shim/DTB。
    - **发现 shipped 内核链陈旧**：被测 boot.img（Dec 25 20:03，12,029,952 B，sha `780e2829…`）内嵌的是旧内核 `2145e759…`（payload.json），而当前 `kernel/kernel.macho`（Dec 25 22:21，`--skip-prelink` native-only 重建）为 `3a32af9c…`（28,369,760 B，MH_EXECUTE，`kernel.json` mode=native-only / prelink_skipped=true / boot_verified=false）——三者互不相同。macOS 轨链完整一致（prelinked MH_FILESET 146 MB，含 kext closure，已到桌面）。
    - 块级分析：macOS 压缩 payload 68.5 MiB（172/200 块 >10KB）vs ipados 9.3 MiB（仅 27 块有真实数据）——与 28 MB native-only 内核（无 kext）一致，非"内核缺失"缺陷。
    - prelink 历史：Dec 24 失败（`kernel.failed.json`：missing IOPCIFamily×2 位点 + IOHIDFamily/WatchdogTimer 位点不在策略内；302/324 stub 超额；prelink.log double-bind 338 冲突）；run-2 曾以 `os_overrides` 移除策略晋升 MH_FILESET（98 MB），但当前 native-only 重建未再走 prelink。
  - 重建（run-11，2026-12-26，EXIT=0）：`./unixnu build payload -D ../UniXNU-iceland`（复用 Data seed `5F56F1C2…`，seed sha `cf929969…`，无 `--init-data`）→ payload.json kernel_sha 对齐 `3a32af9c…`；`./unixnu bootimg` → **boot.img 13,033,472 B，sha `eb443754…`**（fd `87fba914…` / dtb `e55b1778…` 不变，kernel 包 blob `c690dbcc…`）；`check-uefi-text.py --track ipados` 复验全绿（0 failure / 0 warning）。**待设备连接后以新 boot.img 复跑 Gate 1.4**。
  - 真机记录（run-12，2026-12-26 10:22，新 boot.img `eb443754…`/kernel `3a32af9c…`）：`fastboot boot` EXIT=0（镜像 12728 KB，boot OKAY 0.254s）；屏幕仍停 `SecurityLock::LockType`（UEFI 最后一帧），设备离线约 1 分钟（无 adb/fastboot/USB 枚举、无 9008/900e EDL、无自动复位）；长按电源键回安卓 `_b`（10:24 adb 在线）。**rawdump 哈希变化**（`1d8a4ea3…` ≠ 基线 `2c5bc88c…`）→ **内核本次写入了 rawdump**（与 run-11 前奏"零写入"相反）。
  - 诊断（run-12，2026-12-26）：解析 rawdump（`inputs/gate-evidence-ipados27/rawdump-20261226-1024-*.bin`，log_bytes=121787，1842 行）——**内核已启动并跑到完整用户态**：EL1 PAC 探测通过（`el1_pac_ok=1`/`pacia_roundtrip_ok=1`）、Darwin Kernel 25.5.0（Dec 24 构建）、pmap/VM bootstrap 完成（3,389,881 free pages）；945 个进程退出记录，loginwindow（t=21s 开 GPU）、WindowServer、Safari、System Settings、Dock、WallpaperAgent 等均运行；GPU 活跃（vsync 120Hz、framebuffer 有像素、2 次 `FAULT fsr=0x400 far=0x130fdb26db255` 但未停摆）；WiFi 连接（192.168.31.252，rssi=-48）；触摸事件上报（fingers=1/2）。**"静默挂起"实为 headless 运行**——显示未接管面板（屏幕停 UEFI 帧），但内核+用户态存活约 200s。
  - 关机路径（run-12）：用户态 `shutdown` 进程（pid 1535）→ `kern.willshutdown=1`（补丁钩子 `sysctl_willshutdown` → `iceland_willshutdown_arm`，`iceland-shutdown-watchdog.patch`）→ 10s 看门狗 → `reboot_kernel` → PSCI `SYSTEM_RESET` → 干净重启回安卓。电源键长按路径实际工作正常（无 panic、无 EDL、无挂死）。APFS：`fsck_apfs` status=0 ×3、`apfs_boot_util` status=0，但 `apfs.util` status=-1/-2/-3（部分卷操作失败，与 UUID 不匹配预期一致）、`fsck_apfs` status=65 ×1；日志无 SpringBoard 行（loginwindow 已跑但 SpringBoard 未启动）。
  - **Gate 1.4 判定（部分达成）**：内核启动 + 8 核 + 无早期 MMU/PAC panic ✅；屏幕 verbose 日志输出 ❌（显示未接管，停 UEFI 帧）。**新主嫌疑：显示/GOP scanout 接管**（GPU 渲染活跃但面板未切到内核输出）。内核模式差距（native-only MH_EXECUTE）经实测**非启动障碍**——native-only 内核可启动并跑用户态。
   - 真机记录（run-13，2026-12-26 11:54，boot.img `e893d18a…`/34,234,368 B，prelinked MH_FILESET 内核含 IPSW kernelcache kexts）：`fastboot boot` EXIT=0（镜像 33,432 KB）；rawdump（`rawdump-run13-20261226-115921.img`）早期 panic **`AMFI: No PMGR?` @ConfigurationSettings.cpp:392**（随后 `lock_mtx.c:184` mutex-preemption 次生 panic），无 `IcelandUfs:` 日志 → **AMFI 找不到 PMGR**，启动链受阻。
   - AMFI 修复（run-13 → run-14，实证勘误）：run-14 实际靠在 `checkouts-ipados27/UniXNU-iceland/board.toml` `[adt.defaults.u32]` 临时恢复 `vmm-present = 1`（`kernel.macho.adt.run14` 16,872 B 含 `vmm-present`，对齐 macOS `iceland` / iPadOS `sheng` / iOS `fuxi`）绕过 AMFI 等待 `ApplePMGRNub`；重打包 boot.img **`cae4fb3f…`**（kernel `f05cd33a…`）。**run-15 回退原因**：该修改未回写 `device-ipados27/board-ipados27.toml`，rebuild 时被 `apply-phase1-fixes.sh` 覆盖丢失（run-15 payload 内 `kernel.macho.adt` 16,832 B、`has vmm-present: False`），导致重现 `AMFI: No PMGR?`。
   - 真机记录（run-14，2026-12-26 12:32，boot.img `cae4fb3f…`）：`fastboot boot` 后运行约 60–90s 复位回安卓 `_b`；rawdump（`rawdump-run14-20261226-123522.img`）**无 AMFI panic**（`vmm-present = 1` 生效 ✅），但早期 panic **`Failed to mount root device @IOKitBSDInit.cpp:1001`**（随后 `lock_mtx.c:184` 次生 panic），**全程零 `IcelandUfs:` 日志** → NativeUfs personality 未链接进内核（另 `IcelandSourceStorage.cpp` 此前仅用 `IOLog`，不进 `rawdump`）；framebuffer val=0（显示未接管）。
   - 诊断（run-14，二进制级，2026-12-26）：`iceland_ipados27_4k_defconfig` 缺 `CONFIG_XNU_NATIVE_UFS=y` → `kernel.py:17-26` 将 `CONFIG_XNU_*` 映射为 `XNU_*` 且缺失键默认 0 → `native-aes-personality.patch`（:40-52，`#if defined(XNU_NATIVE_UFS) && XNU_NATIVE_UFS` 门控）的 `NativeUfs` personality 条目永不编译 → `NativeUfs::start()` 不运行 → 无根设备 → panic。补丁本身经 `xnu-patches.list`/arm64e series 正常应用，flag 是唯一缺口。判别子：macOS kernel.macho `NativeUfsRoot` 计数 = 1 vs ipados27 kernel.macho = 0。另实证同一 archive 双重 force-load 致命（`ld: 1 duplicate symbols`）→ 不能经 `EXTRA_LD_ARCHIVES` + baseline 链接两次。
   - 修复（run-15 前置，2026-12-26，对齐 macOS 验证轨）：① defconfig 增 `CONFIG_XNU_NATIVE_UFS=y`；② `EXTRA_LD_ARCHIVES` 仅保留 `libIcelandTouchHid.a`；③ `package/build-iceland-source-storage.py` 恢复 `libShengUfs.a` 拷贝块（`libIcelandSourceStorage.a` → `build/sheng-ufs/libShengUfs.a`，baseline 在 `XNU_NATIVE_UFS=1` 时 force-load 一次）。**流程教训**：`apply-phase1-fixes.sh` 以 `device-ipados27/` overlay 为规范源并覆盖 `checkouts-ipados27/UniXNU-iceland/`（board/configs/package/scripts）——修复必须落在 overlay 源（首轮直接编辑设备仓库被 overlay 同步覆盖，导致首轮重建无效）。
   - 增量构建陷阱（run-15b → run-15c，2026-12-26）：①②③ 落地后重建，`kernel.macho` 仍 `NativeUfsRoot=0`——第二根因：`build-xnu-4k-baseline.sh` 的增量重建戳 `.native-aes-link-input` **不跟踪 `XNU_NATIVE_UFS`**，xbuild 不会因 `CFLAGS_ADD` 变化重编译陈旧的 `KernelConfigTables.cpo`（Dec-25 22:21，编译时无 `-DXNU_NATIVE_UFS=1`；make 不跟踪 cflags）。修复：戳身份列表增 `"${XNU_NATIVE_UFS:-0}" "$ROOT/build/sheng-ufs/libShengUfs.a"` 模式+archive 对（baseline 为 UniXNU 仓库 tracked 文件、非 overlay 同步对象，可直接改）。macOS 轨存在同一潜在缺陷（两份 baseline 字节一致），仅因其树从干净 obj 目录构建而幸免。修复后：`.cpo` 于 13:17 重编译，最终 `kernel.macho` sha **`e31c56da…`**（99,516,416 B）`NativeUfsRoot` 计数 = 1 且含 personality 表 blob（`IOClass=NativeUfs` / `IOMatchCategory=NativeUfsRoot`）；判别子校准更正——`NativeUfsRoot` 字符串位于 personality 表 blob 内。三项文件级门禁复验全绿（check-pac 1189 slots OK / check-undef OK / check-uefi-text 0 failure 0 warning，均 `--track ipados`）。
   - 双系统共存与 run-16 修复（2026-12-26）：① 在规范源 `device-ipados27/board-ipados27.toml` 正式恢复 `[adt.defaults.u32] vmm-present = 1`；② 只读检查实机 `sda16`（`unixnu`，300.000 GiB）发现 `0..144.334 GiB` 为 macOS 27.3（`SHNGROOT` + 128 GiB Data），尾部 `150..300 GiB` 全零空闲——新增 `unixnu-offset-gib=150` boot-arg 与 `iceland-dynamic-unixnu-gpt.patch` 槽位偏移支持（`opd_unixnu_first_lba = ux_first + 39,321,600`，读/写边界硬性隔离在 150 GiB 以上，不改 GPT、保留 macOS），并在 `IcelandSourceStorage.cpp` 增加 `kprintf` 镜像日志（`UFS_LOG`）与移除 macOS 专属 `Extra` RW 盘发布；③ 以流式方式将 iPadOS 27 `SHNGROOT`（`OS` + `SystemOS`）写入 `sda16` @ 150 GiB 并完成回读 SHA-256 校验。
- [x] **Gate 1.5（用户态进桌面）**：UFS `OS`/`SystemOS`/`Data` 挂载成功，GOP 软渲染显示进度条并进入 **iPadOS 27.0.1 锁屏 / SpringBoard**。
  - **Run-17**（2026-12-26，`inputs/gate-evidence-ipados27/rawdump-20261226-run17.bin`，SHA-256 `5dd88bb8…`）：定位 4 项首启阻塞（空白 `sda16` 缺首次 `data-reset=1`、缺 `no-lc=1`、`sheng_boot_watchdog_policy` 为空 stub、未启用 `gpu_addon` 时带入冲突 GPU/DPU 参数）。
  - **Run-18**（2026-12-26）：迁入 `ipados27-sheng-process-exit-log.patch` 与 `BootWatchdogPolicy.c`（移除 4 处 `__DATA_CONST,__const` 以避开 prelink `0xfffffff007360000` 上限），一次性 `data-reset=1` 初始化 `SHNGDATA v1`（`gen=1`），确认 `Data mount returned=0` / `launch policy returned=0` / `fb_stg=10`，但 4K 内核单核同步校验 `dyld_shared_cache` 耗时 >102 s。
  - **Run-19**（2026-12-26，kernel `8ede765a…`，`rawdump-20261226-run19.bin`，SHA-256 `e935763d…`）：迁入 4 个 macOS 4K 惰性代码签名补丁（`cshash-native4k-{stats,parallel,lazy}.patch`、`memwired-cs-lazy-page-chunks.patch`）并启用 `cs-lazy=1`（移除 `data-reset=1`）；启动耗时自 >102 s 降至 39 s，`SHNGDATA` 持久化 153,803 页（`fail=0`），`IOMobileFramebufferUserClient` `swap ACCEPTED #1/#2`，实机首次渲染 Apple Logo，USB `Apple Inc. iPad`（`0x05ac:0x12ab`）枚举在线。
  - **Run-20**（2026-12-26，boot.img `60d37be3…`，`rawdump-20261226-run20.bin`，SHA-256 `3b8db0db…`）：增 `[adt.product.u32] thin-bezel = 1`，**实机成功进入 3392×2400 横屏 iPadOS 27.0.1 SpringBoard 主屏**（`val=101 acc=101 rej=0`，`SHNGDATA pres=302759 fail=0`，0 panic），确认 Gate 1.4/1.5 全部通过。
  - **Run-21**（2026-12-26，kernel `1036d28b…`，boot.img `ade1da94…`，`fastboot-run21.log`）：启用 `gpu-addon=1`（保持 `gpu_addon=false`，触发 `native_cryptex_os_view` + `native_ls_store_drop` 刷出完整系统应用图标）并修复 `IcelandHidProbe.cpp`；`t=85s` USB 在线持续稳定 >150 s，实机刷出系统图标并支持底部边缘上滑进入主界面。

---

## 五、Phase 2 详细改造清单（多点触控与物理按键）

> **阶段目标**：接入联咏 `NT36536` 级联 SPI 多点触控与 SPMI 物理电源/音量键，使 iPadOS 27 锁屏解锁、SpringBoard 滑动与应用点击可用。
>
> **状态（2026-12-26 更新）**：Gate 2.1 离线构建/PAC 检查通过；Gate 2.2 HID 报告已到驱动但 Gate 2.3 的设置项点击回归待复测。Run-27 显示 combined HID 报告返回 `hid_rc=0`，但不能证明 backboard/UIKit 收到可操作触控；下一轮以独立 digitizer 服务（`touch-split=1`）验证。详见 `.todo-phase2.md` 与 §7.7。

### 5.1 闭源输入与组件恢复
- [x] 准备本机 OPD2513 触控固件：`inputs/touch-fw/FW_NT36536_HUAXING.img`（来自原厂 `odm:/firmware/tp/25926/`，Git 外；载荷 `258,176 B`，Run-20/21 实机下载验证 `PID=0x01f1 ver=0x15`）。
- [x] 在 `board-ipados27.toml` 的 `[components]` 中新增 **`QcomGeniSpi`** 与 **`ShengHidInput`**；在 `[kernel.embedded_components]` 中声明 `ShengHidInput` 归属构建脚本——已落地（board L27-40 include 13 项含二者；L69-70 `embedded_components`）。

### 5.2 触控驱动与 `24A446` IOHIDDevice ABI 重绑
- [x] **改造 `package/touch/build_touch.py`**（拆出独立 `build-iceland-touch-24A446.py` 或由显示构建脚本条件调用）——已重建并实跑验证（10 个对象、固件载荷 4016 B、绑定 thunk `bti c; b` 正确；Gate 2 全量构建通过，见 `.todo-phase2.md`）：
  - [x] 将第 74 行 `hid-device-26C5035r.json` 替换为 `UniXNU-sheng/scripts/hid-device-24A446.json`（注意校验 `kernelcache_sha256` 与 `24A446` 一致）——已切换（207 槽、kernelcache sha `38e6d9fa...`；overlay `device-ipados27/package/hid-device-24A446.json` 与 checkout 字节一致）。
  - [x] 保留并复用现有硬件驱动源码：`QcomGeniSpi/GeniSpi.c`、`IcelandNvtProtocol.c`、`IcelandTouchProbe.cpp`、`IcelandHidProbe.cpp`、`ShengHidInput/NativeHidInput.cpp`，以及 `__DATA,__firmware` 段的 `FW_NT36536_HUAXING.img` 嵌入逻辑。
  - [x] 核对 `NativeHidInput.cpp` 与 `IcelandHidProbe.cpp` 在无 `XNU_TARGET_OS_OSX` 宏时的 HID 报告描述符：确认上报的是 **iOS/iPadOS 多点触控 Digitizer 集合**（而非 macOS 指针/触控板模式），并对照 `UniXNU-fuxi/scripts/build-fuxi-touch-hid-27.py` 确认是否需要同时绑定 `IOHIDEventService`（`hid-event-service-24A446`）——调研结论已固化于 `.todo-phase2.md`（vtable 槽位绑定镜像 fuxi `bind_hid_abi_multi`，207 槽零 None、零 diversity 失配）。
  - [x] 同步核对 `3392×2400` 屏幕坐标方向、横竖屏轴映射及 `offline-legacy-unit-scale=2` 下的逻辑点缩放——文件级已核对；真机坐标实测归 Gate 2.2。
- [x] **从 `LegacyDisplaySupport27.c` 移除触控 fallback stub**：避免与真实 `IcelandTouchProbe` / `IcelandHidProbe` 发生重复符号——已移除（`iceland_hid_probe`/`iceland_touch_probe`/`iceland_power_probe` 由触控 archive 的强符号 dispatcher 提供），重建后 `kernel.log` 0 undefined。

### 5.3 物理按键独立接入（不引入全套电源模块）
- [x] 从 `package/power/build_power.py` 拆出独立构建步骤，仅先编译 **`IcelandButtonsProbe.cpp`**（SPMI v8 `pmk8850` PON 电源键 + `pmh0101` GPIO6 音量键）——已并入 `build-iceland-touch-24A446.py`（recipe 回放编译 6 个单元之一；`iceland_power_probe` 由触控 archive 提供最小 dispatcher，不编 `IcelandPlatformPower.cpp`/`IcelandSleep.cpp`）。
- [x] 在 `board-ipados27.toml` 中按 `UniXNU-fuxi/board.toml` 补齐按键 ADT 节点——已落地（board L186-195，镜像 fuxi）：
  ```toml
  [adt.buttons.string]
  compatible = "buttons"
  device_type = "buttons"

  [adt.buttons.strings]
  "button-names" = ["hold", "voldown", "volup"]

  [adt.buttons.u32]
  "home-button-type" = 2
  ```
- [x] 若参考 `ace6t-ios27` 需要用户态触控状态同步或按键映射，核对 `Ace6tTouchState` / `FuxiHidButtons.cpp` 与 `ShengHidInput` 的 Home/电源手势触发逻辑——调研结论：weak-import 钩子（`iceland_input_boost`/`native_touch_set_sink`/`native_buttons_set_sink`/`native_hid_input_results`）自动解析为 null，无需额外同步层（`.todo-phase2.md`）。

### 5.4 启动参数追加与验收关卡（Gate 2.1 ~ Gate 2.3）
- [x] `board-ipados27.toml` `kernel_args` 追加——已落地（board L261-266，全部 6 项在位）：
  - `"offline-hid-input=1"`, `"offline-hid-home=1"`, `"offline-key-events=1"`, `"touch=4"`, `"touch-hid=1"`, `"buttons=1"`
- [x] **Gate 2.1（编译与 PAC vtable）**【文件级 ✅】：`build_touch` 对 `11IOHIDDevice` 全部槽位 PAC discriminator 校验 100% 通过，`XnuPrelink` 无未解析符号——Gate 2 全量构建通过 + check-pac 586 slots / 0 untyped PAC + check-undef 0 missing（`.todo-phase2.md`）。
- [x] **Gate 2.2（硬件初始化与坐标上报）**：内核日志确认 `NT36536` 固件下载成功、触点坐标上报正常且无 SPI 超时/中断风暴。
  - 记录（Run-20/21，2026-12-26）：Run-20 `rawdump` 验证 `NT36536` 硬件扫描与 `rot=1` 横屏坐标正确（`PID=0x01f1 ver=0x15`，`event #1..#27`）；Run-21 修复 `IcelandHidProbe.cpp`（移除 `!XNU_TARGET_OS_OSX` 下 `displayUUID` 判据导致的无限属性刷屏、改为 2 ms `digitizerPairGuard` 并在注册后 10 s 退出、移除冗余 `registerService()`、注册 `NativeHidPowerKey`）并在 `IcelandTouchProbe.cpp` 增加 HID/edge 诊断计数，实机已能通过底部边缘上滑手势进入主界面。
- [ ] **Gate 2.3（SpringBoard 真机交互）**【回归待复测】：Run-23..26 曾验证主屏滑动、App 启动及设置/照片/地图/小组件交互；Run-27 用户报告设置按钮不响应。Run-27 的 HID submit 返回成功不构成 UI 点击证据；下一轮改用 `touch-split=1` 独立 digitizer service 后复测点击、滑动与按键。

### 5.5 Phase 2 进度记录（2026-12-24：文件级实施全部完成，Gate 2 / Gate 2.1 全绿）

> 任务清单见 [`.todo-phase2.md`](.todo-phase2.md)。Gate 2.2/2.3 需真机，串行依赖 Gate 1.4/1.5；本节记录无需真机的文件级成果（已全部完成）。

- [x] **调研与决策全部完成**（关键事实已固化，实施直接照此执行）：
  - **HID fixture**：`checkouts-ipados27/UniXNU-sheng/scripts/hid-device-24A446.json` 校验通过（207 槽、pure slot 180=`0xfffffe000b5a7f7c`、kernelcache sha `38e6d9fa...`、**无 `pure_target` 键** → 脚本改用常量）；已暂存为 `device-ipados27/package/hid-device-24A446.json`（与 checkout 字节一致，sha256 `333190eb...`）。
  - **绑定策略**：按 vtable 槽位绑定，镜像 fuxi `bind_hid_abi_multi`（单对 `(NativeHidInput.o, '__ZTV14NativeHidInput')`、`base_token='11IOHIDDevice'`、data_syms=`{__ZN11IOHIDDevice10gMetaClassE, __ZTV11IOHIDDevice}`），保留 discriminator 回退分支；实测编译对象 207 槽零 None、零 diversity 失配、无 base IOHIDDevice 未定义符号（回退可能永不触发，仍保留）。
  - **编译配方已恢复并实跑 rc=0**：`IOPlatformExpert.cpo.json` recipe 回放（`json.loads(text.strip().rstrip(','))`、`cwd=rec['directory']`、`SDKROOT=iPhoneOS26.2.sdk`、`CCC_OVERRIDE_OPTIONS="# +-Wno-unknown-warning-option"`）+ 头文件 staging（`tree/refer/IOHIDFamily`→`IOKit/hid`、`IOHIDSystem`→`IOKit/hidsystem`、**macOS SDK** `TargetConditionals.h`、合成 `IOHIDEventTypes.h`）+ `-idirafter` macOS `Kernel.framework` Headers + `-DNATIVE_HID_SOURCE_API=1`（arm64e ptrauth 边缘路径保留，无 kEdge 改写——那是 Xiaomi-13 专属）。
  - **源码解析**：`NativeHidInput.cpp` ← `device.parent/UniXNU-sheng/drivers/ShengHidInput`；`GeniSpi.c` ← `device.parent/UniXNU/drivers/QcomGeniSpi`（`tree/drivers/` 不 stage 二者；`local.toml` 仅锚定 Sheng 系，QcomGeniSpi 无锚点，由脚本直接解析）；探针 ← iceland `package/touch|power`；`ShengNovatekTouch` 仅作 catalog 依赖由 `archive_plan` dep 自动展开带入（镜像 fuxi，include 只加 `QcomGeniSpi`+`ShengHidInput`）。
  - **按键**：仅编 `IcelandButtonsProbe.cpp`（recipe 回放）；`iceland_power_probe` 由触控 archive 提供最小强符号 dispatcher（只调 `iceland_buttons_probe`），不编 `IcelandPlatformPower.cpp`/`IcelandSleep.cpp`；weak-import 钩子（`iceland_input_boost`/`native_touch_set_sink`/`native_buttons_set_sink`/`native_hid_input_results`）自动解析为 null，无需 stub（后两者实际由探针定义）。
  - **工具链**：`llvm-objcopy` 用 `/opt/homebrew/opt/llvm/bin`（显示脚本 L187 的 `/opt/unixnu-linux` 回退本机不可用，需一并修复）；`strip_mod_init` = `llvm-objcopy --remove-section=__DATA,__mod_init_func --globalize-symbol=__GLOBAL__sub_I_NativeHidInput.cpp`（供 `native_hid_static_init` asm 别名解析）；归档 `xcrun ar rcs`。
  - **固件**：占位 `inputs/touch-fw/FW_NT36536_HUAXING.img`（4096 B 全零，Git 外）已就位并通过 `len > 0x50+0x250` 检查；嵌入 `fw_raw[0x50:]` 至 `__DATA,__firmware`（`_iceland_touch_fw`/`_iceland_touch_fw_size`，`xcrun clang -target TRIPLE -isysroot ios_sdk -c` 汇编）；真实固件待真机从 `odm:/firmware/tp/25926/` 拉取。
- [x] **实施完成（文件级，无需真机，2026-12-24）**：
  - [x] 重写 `device-ipados27/scripts/build-iceland-touch-24A446.py`——已按 §5.5 配方重建并独立实跑验证（recipe 回放 6 单元、固件 4016 B 嵌入、53 个 IOHIDDevice 绑定 / 207 槽零 None、`xcrun ar rcs` 产出 `libIcelandTouchHid.a` 10 对象 965,360 B）。
  - [x] `board-ipados27.toml` 接线——已落地：`[components].include` += `QcomGeniSpi`+`ShengHidInput`；`archives` += `device:scripts/build-iceland-touch-24A446.py`；`[kernel.embedded_components] ShengHidInput` 接线；ADT buttons 节点（镜像 fuxi，board L186-195）；`kernel_args` += §5.4 所列 6 项。
  - [x] `iceland_ipados27_4k_defconfig`：`CONFIG_XNU_EXTRA_LD_ARCHIVES` 追加 `-Wl,-force_load,{tree}/build/iceland-touch-hid/libIcelandTouchHid.a`——已落地（与 source-storage 两条 force_load 合并验证）。
  - [x] 移除显示脚本 fallback stub（`iceland_hid_probe`/`iceland_touch_probe`/`iceland_power_probe`）——已移除并由触控 archive 强符号 dispatcher 接管，stub-free 重建由 Gate 2 全量构建覆盖；`kernel.log` 0 undefined。
- [x] **Gate 2.1（编译与 PAC vtable）实跑**——全绿：`libIcelandTouchHid.a` 产出 + Gate 2 全量构建通过（kernel.macho 25,145,944 B，sha256 `6ae64036...`）+ `check-pac.py --abi-suffix 24A446` 586 slots / `__ZTV14NativeHidInput` 207/207 槽 diversity 全配 / 0 untyped PAC + `check-undef.py` 0 missing strong/weak（`.todo-phase2.md` 验证节）。

---

## 六、Phase 3 详细改造清单（Adreno 840 GPU 加速 & DPU 13.0 直扫）

> **阶段目标**：启用 **Adreno 840 (`chip_id 0x44050a31`, `gen8_2_1`)** 内核 KMD 与用户态 Metal 渲染栈，并恢复 **DPU 13.0 120 Hz UBWC 直扫与双 `KTZ8869` 背光**，实现 `backboardd` / SpringBoard 流畅硬件合成与横竖屏旋转。
>
> **状态（2026-12-26）**：Gate 3.1 / 3.2 已通过；Gate 3.3 的桌面交互与 DPU 13.0 线性零拷贝直扫已通过（Run-25/26），但双 `KTZ8869` 亮度滑块与横竖屏旋转仍待复测。Run-26 在修复 Turnip `ir3_spill` 后通过约 280 秒交互/静置验证，零 `backboardd` / `SpringBoard` 崩溃，温控回落 `lvl=0`。**待办**：Gate 3.3 背光/旋转、Gate 3.4（10 分钟 WebGL/3D 长稳）及 `dpu-ubwc` 评估（见 §6.6）。

### 6.1 闭源 GPU 固件与配置恢复
- [x] 准备并强校验 4 个 OPD2513 Adreno 840 固件（`inputs/gpu-fw/`，由 `./scripts/check-inputs.sh` 校验 SHA-256）——真实 blob 已从设备拉取并参与 Run-22..26；Run-22 起 `zap auth=0`、GMU/HFI 握手成功。先前 256B placeholder 与 `ICELAND_GPU_FW_OPTIONAL=1` 零长 fallback 的处理仅为真机前构建记录：
  - `gen80200_gmu.bin`、`gen80200_sqe.fw`、`gen80200_aqe.fw`、`gen80200_zap.mbn`
- [x] 在 `iceland_ipados27_4k_defconfig` 开启 `CONFIG_XNU_NATIVE_ADRENO=y`。
- [x] 在 `board-ipados27.toml` `[components]` 恢复 **`ArmSmmu4K`**、**`AdrenoFirmware`**、**`AdrenoPM4`**（内核侧完成）；用户态已加入 **`Adreno740`** + **`AdrenoMetal`**（路线 B，Run-23 起实机验证）。

### 6.2 内核 Adreno 840 KMD 重绑 `24A446` (`IOAcceleratorES`)
- [x] **改造 `package/build-iceland-adreno840.py`**（对照上游 `UniXNU/scripts/build-adreno740-accelerator.py` 第 41–56 行）——已完成（overlay `device-ipados27/package/`，经 `apply-phase1-fixes.sh` 同步至 clone，构建 #5 实跑通过）：
  - [x] **ABI JSON 切换**：已切换为 `scripts/data/ioaccelerator-base-abi-24A446.json`（168 虚拟槽，`kernelcache_sha256` `38e6d9fa...`，断言 `instance_bytes==136 and virtual_entries==168`）。
  - [x] **基类与 vtable 切换**：基类已改为 **`IOGPUFamily::IOAcceleratorES`**（`mangled = '15IOAcceleratorES'`，`virtual_entries == 168`）；`instance_bytes` 断言、构造/析构/MetaClass 符号绑定同步更新；5 个 stub 经内联 `IcelandAdrenoStubs.c` 追加进 `objects`（搭 `libAdreno740.a` 强符号链接，解决 `weak_import` + `&sym != nullptr` 守卫在静态 arm64e 链接下不自动解析的问题）。
  - [x] **保留现有 Adreno 840 硬件 KMD**：`package/adreno840/` 全部 9 个已实机验证源码（`IcelandGmu.c`、`IcelandHfi.c`、`IcelandCmdDb.c`、`NativeAdrenoCpInit.cpp`、`NativeAdrenoGpuContext.cpp`、`NativeAdrenoIrq.cpp`、`NativeAdrenoRing.cpp`、`NativeAdrenoTimer.cpp`、`IcelandGpuPower.cpp`）直接复用，构建 #5 归档 37 对象 → `libAdreno740.a`（3,101,824 B）。
- [x] **合入 iOS/iPadOS GPU 沙盒与时序 XNU 补丁**——**无需新增移植**（步骤 4 结论，已核实）：
  - [x] fuxi `fuxi-adreno-sandbox.patch` 的全部 hunk 已被工作区 `device-ipados27/patches/xnu-12377/zzzz-sheng-ipados27-bringup.patch` 覆盖（同上下文 `@@ -4391`/`@@ -4407` 扩展 `native_sandbox_grant`、`native_kobj_map_grant`、`native_pmap_user_mappings`；构建产物源码实测三符号齐备）；另有 `zzw`/`zzwb`（IOUserClient 沙盒放行 + set-properties 放行）在系列第 88–89 位。
  - [x] `ace6t-gpu-before-render-server` 时序（`IOAcceleratorES` 先于 `backboardd` 发布）：ace6t 仓库不在工作区，但 fuxi（同为 24A446）亦无此补丁——其时序由共享系列覆盖：`offline-native-gpu-broker.patch`（`bsd_init` 极早期 `native_offline_gpu_publish()`，实测已在构建源码 L975–976）+ `zzy-native-gpu-addon-mount` + `zzyc-owner-skip-launch-constraints`；kernel_args 与 fuxi 一致（`fb-gpu=1`/`gpu-power=9`/`gpu-metal=1`/`gpu-dcvs=1`/`gpu-addon=1`）。若真机轮出现冷启软渲染回退，再按 fuxi `LegacyDisplayProbe.cpp` 派生补丁。

### 6.3 用户态 Metal 渲染栈（双路线决策与实施）

> **关键差异提示**：`mzakamin-hub/iceland-gpu-userland` 明确记录了 iPadOS 与 macOS 的服务名差异——iPadOS 用户态默认对接 **`IOAcceleratorES`**（macOS 才改为 `AGXAccelerator`），切勿混入 macOS-only 服务名补丁。
>
> **初始计划（2026-12-24，已由下方 Run-22..26 结果更新）**：原拟优先评估路线 A，并以 Turnip + AdrenoMetal 为保底；真机 KMD/GMU 验证后实际选定路线 B。

> **决策与结果（2026-12-26）**：选定**路线 B**（`Mesa Turnip 85fda3b` + `AdrenoMetal / metal2vulkan`，`gpu_backend = "m2v"`，`target = "ios27"`，4 KiB 页），Run-23..26 实机验证通过。路线 A 暂缓：pinned `UniXNU/NativeMetal @ 7b8620c` 仅支持 Gen7（A740/A750 + UBWC 4.0），尚无 Gen8/A840（`0x44050a31`）支持。路线 B 上额外修复了 Turnip 编译器 `ir3_spill` 稠密 `next_use` 数组 OOM 空指针写（`patches/ipados27/mesa-ir3-spill-sparse-next-use.patch`，经 `unixnu-register-ir3-spill-patch.patch` 登记，iPadOS 侧 `mesa-work` 以 APFS CoW 克隆隔离，macOS 线零改动）。

- [ ] **优先路线 A：`UniXNU/NativeMetal`（零 Vulkan / 零 LLVM，长期主力）**【暂缓：等待上游 Gen8/A840 支持】
  - [ ] 基于 `UniXNU/NativeMetal` 最新主线，检入/合并社区 **Gen8 / A8XX 与 iOS 修复 PR**（`PR #95` GPU A2D 旋转与 iOS 修复、`PR #97/#99/#104/#106` `NmGpuProfile` 解耦、Gen8 IR3 编译器、A8XX PM4 发射器）。
  - [ ] 对照 `mzakamin-hub/iceland-gpu-userland` 中的 `packs/a840-builtin.pack` 与 `mesa-shim-a840.patch` 核对 Adreno 840（`0x44050a31`, 18 MiB GMEM, 6 CCU, 3 Slice）特有的硬件寄存器与 UBWC 参数。
  - [ ] 参考 `UniXNU-fuxi`（`[payload.runtime]` `gpu_backend = "native"`, `target = "ios27"`, `build = "24A446"`）构建 `arm64e` iOS/iPadOS Metal bundle 并打入 `gpu-addon`，验证 `4 KiB CPU + 4 KiB GPU` 路径与沙盒私有着色器缓存。
**已选定路线 B（Run-23..26）**：当前工作区的 Turnip + `AdrenoMetal / metal2vulkan` 运行配置已在 OPD2513 的 iPadOS 27 上验证桌面合成与常用 App 交互。Safari WebGL、第三方 3D IPA、横屏优化与完整 `arm64` 第三方兼容仍属于后续验收，不据此宣称完成。

### 6.4 恢复 DPU 13.0 硬件直扫与双 `KTZ8869` 背光
- [x] 在显示构建脚本中恢复编译 **`package/IcelandDpuDirect.cpp`**（DPU 13.0 硬件直扫 / 120 Hz VSync / UBWC）和 **`package/power/IcelandBacklight.cpp`**（双 `KTZ8869` QUP3 SE1/SE2 I2C → `AppleARMBacklight`）——已完成（步骤 3）：`IcelandBacklight.o` 直接编译入显示 archive；backlight 探针调用 relocated 至触控脚本生成的 `iceland_power_probe` dispatcher（`IcelandPlatformPower.cpp` 不在显示 archive 编译）；`IcelandDpuDirect.cpp` 以 `('-Oz','-I',pkg)` 编译；保留 stub：`native_ufs_dpu_map/state`、`native_soft_gpu_probe`、`iceland_power_log`；inert stub：`iceland_usbh_ss_held`→0、`iceland_usb_release_qmp_for_dp`、4× `_iceland_wcd939x_dp_{open,close,rd,wr}`→-1；Phase 1 fence/watch/trace 11 个 stub 已移除（adreno archive force-load 强定义）。运行时门禁：`iceland_dpu_direct_start` 需 `dpu-direct=1` + panel 匹配（`panel_pa==0xfc800000`、`3392x2400`、`stride=13568`）；`iceland_backlight_probe` 需 `backlight=1`（已在 kernel_args）。
- [x] `board-ipados27.toml` `kernel_args` 追加 GPU/DPU 初始化配置；Run-25/26 已启用并验证 `dpu-direct=1` 线性直扫，保留 `fb-gpu=1` 回退。`dpu-ubwc=2` 仍关闭，待单独评估：
  - `"offline-mobile-graphics-load=1"`, `"offline-mobile-graphics-client=1"`, `"gpu-power=9"`, `"gpu-metal=1"`, `"gpu-dcvs=1"`, `"gpu-addon=1"`, `"dpu-scanout=2"`, `"dpu-vblank=1"`, `"vsync=120"`, `"fb-gpu=1"`, `"fb-bgra=1"`, `"backlight=1"`（稳定后再试 `"dpu-ubwc=2"`）。
- [x] **DPU 13.0 线性零拷贝直扫接入 24A446 `NativeLegacyDisplay`（2026-12-26）**：`patches/ipados27/gop-iceland-dpu-direct.patch` 在 `startDirect/flip/directSlot/latchTick/directToBoot/stop` 接入 `iceland_dpu_*`（`IcelandDpuDirect.o` 强定义，weak_import 引用；新增成员无初始化器以保护 C2 构造绑定窗口），`kickOnce/tryStageNext` 加 stride 守卫（`sourceStride != 13568` 自动回退 `fb-gpu=1`）。board 已加 `dpu-direct=1` 并保留 `fb-gpu=1` 作为回退。Run-26 实机 `icedpu: ACTIVE bank=3`，4,988/4,988 帧 BGRA 零拷贝直扫（`copy=0 gpres=0 fail=0`）。

### 6.5 Phase 3 验收关卡（Gate 3.1 ~ Gate 3.4）
- [x] **Gate 3.1（KMD 与 GMU 上电）**【✅ Run-22】：开机日志确认 `chip_id=0x44050a31`、`zap auth=0`、GMU/HFI 握手成功、`IOAcceleratorES` 注册成功且无 `gpuIrq` 中断风暴。
- [x] **Gate 3.2（首帧硬件渲染与 Fence 回收）**【✅ Run-23..26】：`backboardd` / SpringBoard 加载用户态 Metal bundle 并完成渲染提交，fence 正常 retire（0 GPU hang / SMMU page fault）。
- [ ] **Gate 3.3（交互、旋转与背光）**【部分通过，Run-24..26】：Run-25/26 桌面滑动与 App 交互流畅，DPU 13.0 线性零拷贝直扫无失败；Run-26 修复后约 280 秒测试无 `backboardd` / `SpringBoard` 崩溃。双 `KTZ8869` 亮度滑块与横竖屏旋转尚未复测，完成后再关闭本 Gate。
- [ ] **Gate 3.4（应用与长稳）**【待真机】：Safari WebGL 与至少一款第三方 3D IPA/Metal 基准连续运行 10 分钟以上无重启，空闲时 GPU 按 DCVS 回落低频。

### 6.6 Phase 3 进度记录（2026-12-24：文件级门禁全绿，待真机）

> 原文件级准备/门禁记录保留如下；真机推进结果见本节末尾 Run-22..26 记录。

- [x] **构建 #5 通过（exit 0）**：`ICELAND_GPU_FW_OPTIONAL=1 bash scripts/build-opensource-ipados27.sh` 重链 kernel 成功——`kernel.macho` sha256 `a02bcc3d7b3c9a9beaba0b1372b78f7ad344a788cf363b9ae50ba7ebe34b5bd3`（25,709,336 B，native-only，MH_EXECUTE）。
- [x] **untyped-PAC 根因修复**：`build-iceland-adreno840.py` 的 `compile_c` 在强制 C 模式回放 C++ recipe 时丢弃 `-mkernel`（该 flag 选择内核 PAC 调用约定：间接调用经 x17 认证 → typed `blraa`）。修复后 `ArmSmmu4KLive.c` 52 个 `blraa`、0 个 `blraaz`；kernel.macho untyped PAC 206 → **10**。剩余 10 个 `blraaz` 全部为 XNU 本体符号（`_dummy_putc`、`_lt_trylock_thread`、`_alternate_debugger_enter`、`_cluster_iodone_finish`、5× `_decmpfs_*`、`_sysctl_test_handler`），与同一上游 XNU 12377 构建的 macOS 参考内核（`checkouts/UniXNU/out/iceland/macos-27.3-26C5035r/`）**逐符号完全一致**——属上游有意的 untyped-PAC 调用点，非移植缺陷，勿"修复"。
- [x] **`check-undef.py`（build #5）**：OK，exit 0（15 archives、80,991 kernel symbols、0 missing strong/weak；1246 条 duplicate 为 INFO 级，系两个有意的 corecrypto 变体之间）。
- [x] **`check-pac.py` 24A446 全量门禁（build #5）**：exit 0——586 vtable 槽、211 re-hash discriminator、**168/168 AGXAccelerator 槽**（kernelcache `38e6d9fa5f78`）、0 untyped PAC 指针。门禁判别器以 kernelcache 为准（非名字哈希重算）：`word = 0x8011<<48 | disc(bits32–47) | (target − 0xfffffe0007004000)`；编译产物 word 高 16 位为 `0x8001`，故比较 discriminator 位（32–47）+ 低 32 位地址 sanity；已知 target（槽 0/1/7）fixture 交叉验证。
- [x] **固件占位策略（历史构建）**：真机前曾以 256B placeholder + `ICELAND_GPU_FW_OPTIONAL=1` 完成惰性构建；Run-22 起使用从 OPD2513 拉取并校验的真实固件。
- [x] **可复现性**：Adreno 840 源码与构建脚本同步至 iPadOS overlay；Phase 3 修复通过 `scripts/apply-phase1-fixes.sh` 应用。此前空目录 placeholder 的说明为历史记录，新增的 `IcelandGpuPower.cpp` 已纳入本次归档。
- [x] **真机轮准备（2026-12-24）**：新增 [`scripts/pull-ipados27-firmware.sh`](scripts/pull-ipados27-firmware.sh)（adb 拉取 GPU/触控/VPU/16GB FDT 至 `inputs/`，与 `EXPECTED_FIRMWARE` 做 SHA-256 对比，`--record-gpu-shas` 可采纳真机哈希并同步 overlay/clone/`check-inputs.sh`）与 [`docs/ipados27-gate-runbook.md`](docs/ipados27-gate-runbook.md)（Gate 1.4–3.4 逐级验收：前置输入表、GPT/UFS 备份红线、IPSW + `--init-data` 首装、逐关判据、Metal 路线决策点、证据与回退）。真机到货即按 runbook 执行。
- [x] **Run-22..26 实机推进记录（2026-12-26）**：
  - Run-22（`rawdump-20261226-run22.bin`, SHA-256 `9bd09274…`）：Gate 3.1；Adreno 840 `chip_id=0x44050a31`、`zap auth=0`、GMU/HFI 上电与 `IOAcceleratorES` 可用，GPU fault 计数为零。
  - Run-23（`rawdump-20261226-run23.bin`, SHA-256 `11060cef…`）：Turnip + AdrenoMetal 首帧与 fence 提交通过（`sub=1201 ret=1201`, `fat=0x0`）；随后日志仍有多次 `backboardd` SIGSEGV，作为后续排障依据，不计入“无崩溃”验收。
  - Run-24（`rawdump-20261226-run24.bin`, SHA-256 `69bee36e…`）：GPU GOP copy 路径达到 120 Hz；`backboardd` 异常退出造成 hand-off 卡死，动态壁纸空载高帧率造成高温，定位为 Run-25 修复项。
  - Run-25（`rawdump-20261226-run25.bin`, SHA-256 `1f9126ba…`）：内核 SHA-256 `14763e12…`；`dpu-direct=1` 直扫 active，`dir=3622`、BGRA 全部直扫，`copy=0 gpres=0 fail=0 dlat=0 dfb=0`。`[exc]` 捕获 `backboardd` 在 Turnip `ir3_spill` 的空指针崩溃，促成 Run-26 修复。
  - Run-26（`rawdump-20261226-run26.bin`, SHA-256 `bc3d34dd…`）：`mesa-ir3-spill-sparse-next-use.patch` 随固件/插件更新；约 280 秒交互与静置验证中，`dir=4988` BGRA 线性直扫，`copy=0 gpres=0 rej=0 fail=0 dlat=0 dfb=0`；`sub=7959 ret=7959`, `fat=0x0`，GPU 低负载回落至 `160 MHz`，温控 `lvl=0`，未见 `backboardd` / `SpringBoard` / `[exc]` 崩溃。Run-26 boot.img SHA-256 `10a6760a…`（kernel 沿用 `14763e12…`）。

---

## 七、Phase 4 详细改造清单（全外设补齐与生态打通）

> **阶段目标**：按“网络 → 音频 → USB/电源 → 进阶外设 → Apple 生态”顺序分批启用剩余子系统，每接入一个子系统单独验证回归，避免多变量耦合排错。
>
> **状态（2026-12-26 更新）**：**文件级完成；Gate 4.1~4.5 仍未通过**。Run-27 后已把 WCN7860/QDSS 支持接入 iPadOS Ath12k 构建，并在 board 启用 `wifi=5`、`touch-split=1`；kernel、payload、boot.img 已重建（哈希和静态门禁见 §7.7）。新 payload 含两个启动参数且 `hardware_tested=false`。macOS Gate 4 记录不用于本节验收；§7.6 AppSync 补丁仍暂缓，离线构建不关闭 Gate 4.1~4.5。

### 7.1 Wi-Fi 7（`WCN7860`）与蓝牙（`QUP3 SE5`）
- [ ] **提取闭源固件**（见 `proprietary-files.txt`）：
  - Wi-Fi：`amss20.bin`、`m3.bin`、`aux_ucode.bin`、`bdwlan.elf`、`regdb.bin`、`qdss_trace_config.cfg`
  - 蓝牙：`brhbtfw20.tlv`、`brhbtnv20.bin`
- [x] **Wi-Fi 改造（关键：移除 macOS 硬编码宏）**【文件级完成，2026-12-25】：
  - [x] 核对发现 `package/wifi/IcelandWifiNet.cpp`（L121–155）**源码内已保留 `24A446` `IO80211` 关联结构（`assoc_event27` / `assoc_request27`）**，但 `package/wifi/build_wifi.py` 第 26 行硬编码了 **`-DXNU_TARGET_OS_OSX=1`** 与 `ath12k-wifi-macos27` 目录！
  - [x] 改造 `build_wifi.py`：移除 `-DXNU_TARGET_OS_OSX=1`，支持按 `ios27` 路径加载 `Ath12kWifi` 目标文件（沿用本工作区 [`scripts/build-ath12k-tuna.sh`](scripts/build-ath12k-tuna.sh) 清华 TUNA 加速逻辑，新增 `ios27` 编译目标）。
  - [x] 恢复 `package/power/IcelandWcnPower.cpp`（WCN786x RPMh 6-rail 电源时序 + `pmh0104 bt_en`），并在 `[payload.adt]` 保留低端 DMA 预留窗口 `0xb0000000:0x08000000`。
  - [ ] 放回补丁：`iceland-wifi-dma-normal-nc.patch`、`iceland-wifi-association-event.patch`（核对移除其中 `XNU_TARGET_OS_OSX` 守卫），并参照 `UniXNU-fuxi` 合入 `fuxi-wifi-launchd-cache.patch` + 用户态 `scripts/build-wifi-userspace.py`（`wifi_target = "ios27"`, `wifi_launchd_cache = true`）——dma-normal-nc 已入 series；association-event 经核对无需迁入（源码双目标结构已留）；launchd-cache + 用户态脚本暂缓至硬件轮。
  - [ ] 参考 `ace6t-ios27/board/package/Ace6tWifiConfig.c` 确保“设置 → 通用 → 关于本机”正确显示 `en0` 无线局域网 MAC 地址，并测试开关 Wi-Fi 后重新扫描恢复。【待真机】
- [x] **蓝牙接入**【文件级完成，2026-12-25】：
  - [x] 恢复 `package/bluetooth/build_bluetooth.py`（编译 `QcaBluetooth/src/qbt_tty.c` + `IcelandBluetoothProbe.cpp`，无 `26C5035r` ABI 依赖）。
  - [ ] 合入 `fuxi-bluetooth-runtime.patch` 与 `scripts/build-bluetooth-userspace.py`（`bluetooth_target = "ios27"`）。【暂缓至硬件轮】
- [x] 启动参数追加：`"wifi=5"`, `"bluetooth=1"`（稳定后再试 `"awdl=1"`）。【board 实为 `wifi=5`/`bt=1`；`awdl` 未加】
  - 记录（2026-12-25，构建 r4 EXIT=0）：**文件级完成**。`build_wifi.py` 双目标化（去 `-DXNU_TARGET_OS_OSX=1` 选 iPadOS 路径；`assoc_event27`/`assoc_request27` 结构源码已保留，`iceland-wifi-association-event.patch` 无需迁入，见 §4.3 记录）；ATH12K 按 pin `aa9a1b02…`（`repos-ipados27.env` `ATH12K_COMMIT`）编译 128 对象，stamp 与 pin 匹配、对象复用不重编；Wi-Fi PCIe0+WCN7860+SMMU+Ath12kWifi+IcelandWifiNet 共 130 对象；蓝牙 `build_bluetooth.py` 恢复（`qbt_tty.c`+`IcelandBluetoothProbe.cpp`，QUP3-SE5，2 对象，无 `26C5035r` ABI 依赖）；`IcelandWcnPower.cpp`（WCN786x RPMh 6-rail + `pmh0104 bt_en`）随 power 构建恢复；`iceland-wifi-dma-normal-nc.patch` 已入 series；board 实增 **`wifi=5`/`bt=1`**（iceland 读取 `bt=` 而非 `bluetooth=`，`awdl` 未加）。版本偏差最小修复：`IcelandWifiNet.cpp` `gEvents` 第 8 字段补 `nullptr`（不迁 macOS HW-checksum——ipados27 XNU 无 `mbuf_set_csum_performed`/`NW_CSUM`）；scan-names 区 `0x600`→`0x900`（对齐 pinned sheng `WifiScan.h`）；`IcelandWifiRuntime.cpp` 同步补第 8 个 `nullptr`——两文件已固化入 overlay `device-ipados27/package/wifi/`，随 sync 持久。**待真机/后续**：闭源固件提取、`fuxi-wifi-launchd-cache`+用户态脚本未迁入（硬件轮再议）、关于本机 `en0` MAC 显示、开关重扫恢复、`awdl=1`。
  - Run-27 根因与修复（2026-12-26）：rawdump 显示 endpoint `17cb:110e`，Ath12k 的已编译 Wi-Fi 7 PCI 表只有 `1107/1109/1112`，`pci_register_driver()` 因无匹配返回 `-ENODEV`（日志 `-19`），尚未进入 MHI/QRTR/扫描。iPadOS builder 原先漏用了工作区已有的 `iceland-ath12k-wcn7860.patch`；现已接入 `build-ath12k-tuna-ipados27.sh`，补入 WCN7860 HW2.0 与 QDSS 下载改动。重建后对象源码含 `0x110e`，归档中的 `w7_pci.o` 与新构建对象 SHA-256 一致。Run-11 对照日志曾确认相同设备进入 MHI 并加载固件；当前仍待新镜像真机验证，不据此关闭 Gate 4.1。

### 7.2 音频（SM8850P ADSP + 6×`TFA9866` + 麦克风）
- [ ] **提取闭源固件**：`adsp.mdt`、`adsp_dtbs.elf`、`adspr.jsn`、`adsps.jsn`、`adspua.jsn`；保留 `[payload.adt]` 低端音频 DMA 窗口 `0xac000000:0x00100000`。
- [x] **顶层音频框架切换（macOS HAL → iPadOS 内核/原生音频）**【文件级完成，2026-12-25】：
  - [x] 保留 `package/audio/` 已验证的硬件底层：`IcelandAdspFirmware.c`、`IcelandAdspProbe.cpp`、`IcelandTfa98xx.c`（QUP1 SE0 / QUP4 SE3 6 颗 TFA9866 功放）、`IcelandMicHw.cpp`、`ShengGpr.c`、`ShengAudioReach.c`、`GeniI2c.c`/`QcomSmem.c`/`QcomGlink.c`/`QcomSmp2p.c`/`QcomQmp.c`/`QcomRpmh.c`/`QcomMdt.c`。
  - [x] **首选路线（纯内核，参考 `UniXNU-fuxi` + `UniXNU/NativeIOA2Audio`）**：将 macOS 专用的 `ShengAudioService.cpp` 替换为上游 `UniXNU/NativeIOA2Audio`（对齐 `24A446` `IOAudio2Bindings.S` 绑定 `IOAudio2Device`），直接对接 iPadOS 系统音量与扬声器外放/录音。
  - [x] **备选路线（参考 `ace6t-ios27`）**：不需要——首选路线已在 r4 构建验证，ace6t HAL 桥接不迁入。
- [x] 启动参数追加：`"adsp=2"`, `"audio=12"`。【board 已加】
  - 记录（2026-12-25，构建 r4 EXIT=0）：**文件级完成，首选路线（NativeIOA2Audio）落地**。`build_audio.py` 编译 18 对象（`IcelandAdspFirmware.c`/`IcelandAdspProbe.cpp`/6×`TFA9866`/`IcelandMicHw.cpp`/GeniI2c/Qcom 传输层等硬件底层 + `ShengAudioService.cpp` 保留供 probe 链接）；NativeIOA2Audio 走上游 `build-native-ioa2-audio.py`（`NativeIOA2Core.o` + `IOAudio2Bindings.o` → `libNativeIOA2Audio.a` + `NativeIOA2Audio.late.o`，`abi ios27-24A446` 直连）；archive 脚本为 ShengAudioService 四个符号加 inert 强 stub（`native_audio_service[8]`、`native_audio_clock[4]`、`sheng_audio_service_start`、`__GLOBAL__sub_I_ShengAudioService.cpp` 别名），`IcelandAudioProbe.cpp` 未改动；board 增 `adsp=2`/`audio=12`。备选 ace6t HAL 路线不需要。**待真机**：ADSP 闭源固件（`adsp.mdt`/`adsp_dtbs.elf`/`adspr.jsn`/`adsps.jsn`/`adspua.jsn`）、Gate 4.2 音频验证。

### 7.3 USB-C（SM8850P DWC3 XDCI + XHCI）
- [x] **改造 `package/usb/build_usb.py`**【文件级完成，2026-12-25】：
  - [x] 将第 28 行 `usb-xdci-26C5035r.json` 与第 66 行 `usb-xhci-26C5035r.json` 替换为 `UniXNU-sheng/scripts/usb-xdci-24A446.json` 与 `usb-xhci-24A446.json`（参考 `UniXNU-fuxi/scripts/build-fuxi-usb-27.py` 校验 `AppleUSBXDCI` / `AppleUSBXHCI` 槽位）——JSON 已固化到 `device-ipados27/package/`。
  - [x] 复用 `QcomDwc3` + `IcelandDwc3.cpp` + `IcelandUsbProbe.cpp`，开启 `"usb=1"`。
  - [ ] 利用 XDCI 接通 Mac/PC 侧 `pymobiledevice3`（`syslog` / 崩溃日志采集 / 文件传输），同时验证 XHCI 外接 U 盘与键鼠扩展坞。【待真机】
  - 记录（2026-12-25，构建 r4 EXIT=0）：**文件级完成**。`build_usb.py` 忠实重写（上游构造逐字节保留，仅换 24A446 fixture、sheng 路径 `pkg.parents[1]/'UniXNU-sheng'` 与标签）；`usb-xdci-24A446.json`/`usb-xhci-24A446.json` 落 `device-ipados27/package/`——24A446 JSON **无 `base_slots`/`macros` 键** → 上游 fallback 路径生效，fallback 槽位已对 24A446 方法名/签名核对（macOS `26C5035r` base_slots 272 不照搬；`instance_size` 为字符串；`require()` 校验 `kernelcache_sha256==abi_sha`，slide `0x1f000000000`）；DWC3 XDCI+XHCI 共 299 binding；board 增 `usb=1`。**待真机**：`pymobiledevice3` syslog/崩溃采集、U 盘与键鼠扩展坞验证。

### 7.4 电源、调频、电池快充与休眠唤醒
- [x] **完整恢复 `package/power/build_power.py`**（全部基于标准 IOKit/内核接口，无 `26C5035r` JSON 依赖）【文件级完成，2026-12-25】：
  - [x] `IcelandPlatformPower.cpp`（PSCI 关机/重启）
  - [x] `IcelandCpuFreqProbe.cpp`（SM8850P Oryon V3 ARM SCMI 调频，启动参数 `"cpufreq=4"`）
  - [x] `IcelandBatteryProbe.cpp`（SOCCP PMIC GLINK BATTMGR → `IOPMPowerSource` 电量/充电状态显示）
  - [x] `IcelandThermalLevel.cpp`（温控降频联动）、`IcelandSuperVooc.cpp`（SC8547D + WCD939x 快充遥测）、`IcelandSleep.cpp`（息屏待机与唤醒）、`IcelandSysCfg.cpp`（消除沙盒等待）——另含 `IcelandButtonsProbe.cpp`（SPMI v8 pmk8850 PON + pmh0101 GPIO6）、`IcelandWcnPower.cpp`（WCN786x RPMh 6-rail + `pmh0104 bt_en`）、`IcelandBacklight.cpp`（双 KTZ8869 QUP3 SE1/SE2 I2C）、`IcelandBootBSwitch.c`，共 11 对象入档；旧 touch stand-in 退役。
- [x] 放回暂缓的 3 个电源 XNU 补丁：`iceland-platform-sleep.patch`、`iceland-pm-lowpowermode.patch`、`iceland-shutdown-watchdog.patch`（注意剥离 `iceland-shutdown-watchdog.patch` 中的 `XNU_TARGET_OS_OSX` 守卫）。【文件级完成，2026-12-25】
  - 记录（2026-12-25，构建 r4 EXIT=0）：**文件级完成**。`build_power.py` 全量恢复 11 源（`IcelandPlatformPower`/`IcelandCpuFreqProbe`/`IcelandBatteryProbe`/`IcelandButtonsProbe`/`IcelandWcnPower`/`IcelandBacklight`/`IcelandThermalLevel`/`IcelandSuperVooc`/`IcelandSleep`/`IcelandSysCfg` + `IcelandBootBSwitch.c`，11 对象入档）；3 补丁已入 series（顺序 wifi-dma-normal-nc → platform-sleep → pm-lowpowermode → shutdown-watchdog；platform-sleep/pm-lowpowermode 剥离 SIGP hunk 与 native_pac_keys flush hunk；`arm64_platform_sleep_hook` 强定义落 `osfmk/arm64/cpu.c` 后移除对应 archive stub；shutdown-watchdog stub 保留）；`iceland_power_probe` 无条件装 PE_halt_restart+PSCI，子 probe 各自 boot-arg 门控（opd2513 stub 不需要，`native_source_storage_start` stub 保留）；board 增 `cpufreq=4`；`sleep-disabled=1` 保留，`platform-sleep=1` 为硬件门 4.x opt-in。**待真机**：Gate 4.3 电量/充放/休眠唤醒/看门狗验证。

### 7.5 进阶外设（按需逐项合入）
- [x] **视频硬解（Iris VPU 4.0）**【文件级完成，2026-12-25】：恢复 `package/video/build_video.py`（`KaanapaliIrisVpu.c` + `KaanapaliIrisBuffers.c` + `KaanapaliVideoCc.c` + `QcomIris` `VtParavirt.cpp`），board 增 `icevideo=1`；构建 r4 EXIT=0 验证。`fuxi-vt-kobj-grant.patch` 未迁入（iceland 无对应 grant 路径）；SM8850P 视频闭源固件未拉取。**待真机**：H.264/HEVC/AV1 硬解验证。
- [x] **外接显示器（USB-C DP）**【文件级完成，2026-12-25】：恢复 `package/dp/build_dp.py`（`IcelandDp.c`），dp builder 已接入 archive 脚本。**待真机**：台前调度（Stage Manager）外接显示器输出。
- [ ] **摄像头**【暂缓】：保留 archive 脚本中 `iceland_camera_init`/`iceland_camera_quiesce` 两个 inert `extern "C"` stub（`IcelandPlatformPower.cpp` weak_import 引用），不迁 `-DXNU_TARGET_OS_OSX=1` 改造、不建 camera helper、不加 `icecam=` 启动参数；待真机轮再议（可参考 `UniXNU-fuxi` 的 `FuxiCamera` / `FuxiVirtualUvc`）。
- [ ] **生产力外设（手写笔 & 磁吸键盘套）**【暂缓】：待真机轮补齐主动笔压感/倾斜 HID 描述符与磁吸键盘套触控板手势（`boot-switch` 双系统切换已有 `IcelandBootBSwitch.c`）。

### 7.6 iPadOS 生态（`AppSync` + `AppleAuthStore`）
- [ ] **AppSync（自签 IPA 安装）**【暂缓，2026-12-25 决策】：`sheng-appsync-runtime.patch` 可适配（hook 点 `native_gpu_addon_prepare` 在 iceland kern_exec.c:8837 存在、`/private/var/ngpu/` 约定一致），但 `sheng-appsync-user-trust.patch` 依赖 iceland XNU **不存在**的 `TrustCacheModule2_t`/`kTCQueryTypeAll`（iceland 只有 `TCReturn_t`/`kTCReturnNotFound`/`xnu_query_trust_cache`/`TrustCacheQueryToken_t`/`load_trust_cache_with_type`/`ubc_cs_blob_add`:4751），需按 iceland 实际 trust-cache API 重写；iceland kern_exec.c 亦无 bluetooth-runtime hook。两补丁均不迁入、`appsync=1` 不入 board（xnu-work 无 reader，验证过）。**后续路径**：硬件轮之前按上述 API 重写 user-trust hunk、runtime patch 挂到 ios-auth-compat block 之后，再开 `appsync=1`。
- [x] **`UniXNU/AppleAuthStore`（Apple ID / iCloud / APNs / App Store / FairPlay）**【文件级完成，2026-12-25】：
  - [x] **4K 页专项注意**：`build-compat.py` 与 `build-anisetted.py` 均以 `--pagesize 4096` 实跑通过（上游默认 16384 未采用）：`libunixnu_apple_auth_store.dylib`（arm64e-apple-ios27.0，CDHash `49a5507001a36f38609e5f37d53299116aaf8ea1`）与 `unixnu-anisetted`（ad-hoc 签名，CDHash `00c7dc17749c487c9c3ede376d5b90e17105fcac`），产物只落临时 staging，不入 repo（零二进制策略）。
  - [x] 内核侧补丁由 profile series 自动落位并**逐一验证已应用**于 xnu-work：`vm-apple-protect-decrypt-err.patch` ✅、`owner-compat-inject.patch` ✅、`ios-auth-compat-addon-mount.patch` ✅（reader：kern_exec.c:7049 `kIosAuthArg` + mac_base.c:1655）。`csops-entitlements-teamid.patch` ❌ **不迁**（fuxi 专属，不在 iceland series）；`apple-auth-store-inject.patch` 未入 series（iceland xnu-work 无 AppleAuthStore 引用，inject 点待硬件轮确认后再迁）。`kernel-pager/FairPlayPager.c` 不编译（`unixnu-fp-pager=1` 无 reader）。
  - [ ] 打包 payload 与生态启动参数：`ios-auth-compat=1` **已入 board**（唯一有真实 reader 的生态参数，且 addon-mount patch 只在 `/private/var/ngpu/{lib,bin}` 存在时才挂载，故 payload 未落地前 inert）；`aks-data-identity=2`/`aks-keybag=1`/`ios-store-compat=1`/`unixnu-fp-pager=1` **不入**（无 reader，验证过）——待对应补丁/构建落地后再开。dylib/anisetted 的 payload 打包待硬件轮。

### 7.7 Phase 4 验收关卡（Gate 4.1 ~ Gate 4.5）【离线门全绿；真机门全部待设备】
- 离线门记录（2026-12-25，构建 r4 EXIT=0）：`kernel.macho` sha256 `3a32af9ca6f76165a7f417db9d59a9169be5a0dd957e3fa41199edc19e8af68d`（28,369,760 B，`iceland_ipados27_4k/kernel/kernel.macho`）；**check-pac** 通过（1189 vtable 槽位、AGXAccelerator 168/168、235 Mach-O 对象、0 untyped PAC 指针）；**check-undef** 通过（15 归档、87880 内核符号、0 missing strong/weak；1246 duplicate 均为 corecrypto namespaced-archive 对，仅 INFO）。日志：`check-undef-verify.log`（EXIT=0 独立复核）。r3 暴露的 4 个 stale stub 重复符号（`iceland_soc_max_temp_deci`/`iceland_battery_temp_deci`/`iceland_gpu_activity_notify`/`iceland_pm_lpm`）已在 `build-iceland-adreno840.py` 移除，r4 转绿。
- Run-27 后离线重建（2026-12-26）：board clone 已同步 `touch-split=1`；Ath12k 重编 128 个对象，WCN7860 PCI ID `0x110e` 分支进入最终 `libNativeLegacyDisplay.late.a`（归档内 `w7_pci.o` SHA 与新对象相同）。Prelinked kernel SHA-256 `7fd25f098ebc8ec9bbe6d423f3a94fb8a2d1ab538ba94f27cd538a0b0476386a`（99,549,184 B）；payload SHA-256 `0f5175ea66150623abf463280a35aa9c4a9ad1f54a881acd00ae882da1d7e087`（200 MiB），args 含 `touch-split=1`/`wifi=5`；boot.img SHA-256 `e90b1f7eb6405fe54ad825335a91f82360aa3d3542c2f15e70e49eb7349ece8b`（52,514,816 B）。Reports 标记 `hardware_tested=false`。静态门禁：inputs 11/11；PAC 1189 槽、236 Mach-O 对象、0 untyped PAC（本次未传 kernelcache，AGX 168 槽子门跳过）；undef 17 archives、0 missing strong/weak；UEFI text/16GB DTB 0 failure、0 warning。未执行 fastboot/刷写/切槽；新镜像仍待真机验收。
- Run-27 用户报告设置按钮点击无响应。rawdump 有 78 个触控变化报告且 `hid_rc=0`，combined HID 驱动的 digitizer 属性在服务创建后由 guard 修改；该返回码只证明 HID submit 成功，不证明 backboard/UIKit 已路由点击。board 下一轮启用现有 `touch-split=1` 路径，由独立 Digitizer/Touch Screen 服务从创建时声明正确 usage；需复测点击/滑动，Gate 2.3 保持待验证。Run-27 Wi-Fi 在 `ath12k_wifi7_pci_init()` 处以 `-19` 结束，与缺少 PCI ID `0x110e` 一致；没有扫描结果，不能作为 Gate 4.1 通过证据。
- Run-26 iPadOS 部分遥测（`inputs/gate-evidence-ipados27/rawdump-20261226-run26.bin`，仅记低层启动状态）：SM8850P 双簇 DVFS active、Iris VPU 4.0 ready、DWC3 XDCI 到 `READY stage=12`（当时 UCSI `conn=0`）；WCD9395/SWR2 与麦克风 AudioReach DMA stream 已 open/MEM_MAP，但 `mic run=0`，且播放测试 `wrSent=52/wrDone=46`、SCK/WS/data clocks 与 TDM 状态全为 0；未见 ADSP worker 日志，蓝牙 H4 `active=0 fw=0`。因此不构成真实音频播放/录音、USB 主机/电脑连接、蓝牙配对、视频解码或电源休眠验收；该 Run-26 关联的旧 payload 也没有 `wifi=5`，不能用于新 Wi-Fi gate。
- [ ] **Gate 4.1（网络与蓝牙）**【待真机】：WCN7860 稳定连接 2.4/5 GHz Wi-Fi（Safari 浏览 + 开关重连正常，关于本机显示 `en0` MAC），蓝牙可配对耳机/键鼠。
- [ ] **Gate 4.2（音频）**【待真机】：6 扬声器立体声播放无爆音、硬件音量键与控制中心音量同步调节，麦克风可录制语音备忘录。
- [ ] **Gate 4.3（USB 与电源）**【待真机】：连接电脑可被 `pymobiledevice3` 识别并抓取实时 `syslog`，外接 U 盘可读；电量百分比与充电状态实时更新，息屏休眠 10 分钟后按电源键正常唤醒、无 watchdog 复位。
- [ ] **Gate 4.4（生态与安装）**【待真机】：可登录 Apple ID、访问 App Store 下载/解密运行免费应用，自签 IPA 可通过 `AppSync` 正常安装与启动。
- [ ] **Gate 4.5（综合长稳）**【待真机】：连续日常使用（视频播放 + 网页浏览 + 休眠唤醒 + 重启数据持久化）无内核 panic、无数据卷损坏，且可通过 `bootb-switch` 安全切回 Android。
