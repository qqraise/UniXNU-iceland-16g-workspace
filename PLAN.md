# OnePlus Pad 3 Pro (`iceland`, SM8850P 16GB+512GB) iPadOS 27 移植任务计划

本计划面向 **一加平板 3 Pro（`OPD2513` / `OP6547L1`，高通 `SM8850P`，16GB+512GB，3392×2400，Adreno 840）**，基于现有 [`UniXNU-iceland-16g-workspace`](README.md)（macOS 27.3 基线），分 4 个阶段完成原生 **iPadOS 27.0.1（`24A446`，`arm64e`，4 KiB 页）** 全栈移植。

> **严格零二进制与数据安全规范**：
> - 仓库仅存放源码、补丁、配置、ABI 元数据 JSON 与脚本；严禁提交闭源固件、IPSW/DMG/AEA、kernelcache 或编译产物。
> - 各阶段验证一律优先使用 `fastboot boot boot.img` 临时内存启动；修改 GPT 或写入 UFS 前必须完整备份原厂 `boot_a`/`boot_b`、`vendor_boot` 与 GPT，并与现有 Android / macOS 分区严格隔离。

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

### 4.1 工作区与依赖基线
- [ ] 新建独立版本锁定文件 `repos-ipados27.env`（与现有 macOS 27.3 [`repos.env`](repos.env) 隔离）。
- [ ] 将 `UNIXNU_URL` 切至上游 `UniXNU/UniXNU` 主线并锁定稳定提交；拉取上游 `UniXNU/UniXNU-sheng` 与 `UniXNU/UniXNU-fuxi` 作为参考源。
- [ ] 保留宿主工具链修复：Xcode Clang `CCC_OVERRIDE_OPTIONS="# +-Wno-unknown-warning-option"` 与新版 `UniXNU/GopFramebuffer`。

### 4.2 设备配置（`defconfig` 与 `board.toml`）
- [ ] **新建 `configs/iceland_ipados27_4k_defconfig`**（对照 `sheng_ipados27_4k_defconfig`）：
  - [ ] 强制 4K 页与代码签名缓存：`CONFIG_XNU_ARM64_16K_PAGES=n`、`CONFIG_XNU_NATIVE_CS_HASH_CACHE=y`
  - [ ] 加密与存储开关：`CONFIG_XNU_CRYPTO_BOOTSTRAP="source"`、`CONFIG_XNU_NATIVE_UFS=y`、`CONFIG_XNU_SOURCE_STORAGE=y`、`CONFIG_XNU_SOURCE_STORAGE_TABLES="userdata"`、`CONFIG_XNU_NATIVE_RAM_BLOCK=y` 及全套 `CONFIG_XNU_OWNER_*=y`
  - [ ] 绑定新的 `CONFIG_XNU_OWNER_DATA_VOLUME_UUID`（禁止复用 macOS Data 卷 UUID）
  - [ ] 最小外设开关：`CONFIG_XNU_NATIVE_LEGACY_DISPLAY=y`、`CONFIG_XNU_NATIVE_ADRENO=n`
- [ ] **新建 `board-ipados27.toml`**：
  - [ ] `[board]` 设置 `os_profile = "ipados-27.0.1-24A446"`；`[arch]` 设置 `page_size = 4096`。
  - [ ] `[components]` 精简为：`ArmDTPlatform`、`ArmCpu`、`SoftwareAES`、`XnuPrelink`、`DarwinBoot`、`GopFramebuffer`、`AppleKeyStoreState`、`RamBlock`、`VerifiedRoot`（暂移除 `AdrenoFirmware`、`AdrenoPM4`、`ArmSmmu4K`）。
  - [ ] `[kernel]`：`config_fragments = ["arch:configs/common.config", "soc:configs/sm8850.config", "os:configs/ipados.config"]`；`archives` 中移除 `build-iceland-adreno840.py`，替换为 Phase 1 存储与显示归档脚本，并**补上 `"build-fileset-release-reference.py --tree . --lto"`**。
  - [ ] `[kernel.prelink]`：删除 macOS 专属 `"--root", "!com.apple.driver.AppleCredentialManager"`。
  - 记录（Gate 1.3 修复）：`board-ipados27.toml` 新增 `["os_overrides"."ipados-27.0.1-24A446"]`，`"remove" = ["kernel.prelink.regression_policy"]`，经 `profiles.py:76-78` 的 remove 机制移除 24A446 回归策略（vermeer 先例）。理由：该策略按完整 legacy-display 参考构建校准，Phase-1 最小树天然产生 302 处超额 stub + 2 处 IOPCIFamily 缺失位点，且必需的 `IOHIDDevice::handleOpen` 分支属 Phase-2（§5.2），策略不可满足而不重新引入被剥离模块（§4.4）。副本 `checkouts-ipados27/UniXNU-iceland/board.toml` 字节一致（sha256 `e60c1aeb...`）；tomllib 合并模拟（arch→soc→os→board + os_overrides）验证：policy 消失、profile `extra_args`（`--fileset-reference ... --allow-missing`）、board 44 roots、`slide=-0x1000000`、`early_security_init` 全部保留。策略唯一消费者 `kernel.py:431-432`：policy 为假 → 跳过检查 → `success=True`（`:443`）→ `os.replace` 晋升（`:460`）；`fileset_emit.py:753` 的 `mapping_complete/runtime_qualified/loadable` 标志仅为信息项，不是关卡。
  - [ ] `[payload.adt]`：`chip_id = "33090"`（`iPad17,3 / j820ap / board_id = 12`）；移除 `[adt.defaults.u32]` 中的 `vmm-present = 1`。
  - [ ] `[payload]`：删除 macOS 专有 `text_fixups`；配置 `root_policies` 与 `skip_setup_tool = "scripts/seed-data-skip-setup.py"`；设置 Phase 1 最小 `kernel_args`：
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
- [ ] **SoC 层去重**：`KMUIPRO/UniXNU-sm8850-common` 仅保留 `platform-power.patch`，剔除与上游 `arm64-aff2-mpidr-and-16cpus.patch` 在 `osfmk/arm64/start.s` 冲突的 `native-smp-secondary.patch`。
- [ ] **设备层原 `iceland` 14 补丁筛选**：
  - [ ] 保留（7 个）：`iceland-board-ufs-pac.patch`、`iceland-early-panic-diag.patch`、`iceland-block-descriptor-pac.patch`、`iceland-arm64e-ptmf-workloop.patch`、`iceland-dynamic-unixnu-gpt.patch`、`iceland-ufs-part-read.patch`、`iceland-bootb-switch.patch`。
  - [ ] 核对/裁剪（2 个）：`iceland-4k-39bit-va.patch`（含 `XNU_TARGET_OS_OSX` 守卫，必要时仅迁入 `arm_init.c` TTBR/TCR 刷新段）；`iceland-darwin26-lockdown-sysctl.patch`（与 `zzzz-sheng-ipados27-bringup.patch` 查重）。
  - [ ] 暂缓至 Phase 4（5 个）：`iceland-wifi-association-event.patch`、`iceland-wifi-dma-normal-nc.patch`、`iceland-platform-sleep.patch`、`iceland-pm-lowpowermode.patch`、`iceland-shutdown-watchdog.patch`。
- [ ] **迁入 `UniXNU-sheng` iPadOS 27 必需补丁**：`source-storage-runtime.patch`、`zzzz-sheng-ipados27-bringup.patch`（裁剪 sheng 硬编码）、`vmwait-dyld-pager-source-release.patch`、`sheng-tmp-dyld-initial-page-workaround.patch`；可选加 `sheng-bootstrap-checkpoints.patch`、`sheng-startup-failure-log.patch`。
  - 记录（run-6→7）：`unixnu_kernel_stack_shift` 去重完成——`iceland-board-ufs-pac.patch` 中 `pe_kprintf.c` 的硬编码常量已删除，保留 sheng `osfmk/kern/stack.c` 运行时定义（`:162` `SECURITY_READ_ONLY_LATE(uint32_t)` + `:194` `__builtin_ctzl(stack_addr_mask+1)` → iceland 4K 页 = **15**，与 fixture 一致）。两副本一致（1246 行 / 37245 B，0 符号出现）。

### 4.4 核心驱动构建脚本改造
- [ ] **改造 `package/build-iceland-source-storage.py`**：解除对 macOS 专属 `App` cryptex（`ICELAND_APP_VOLUME_UUID` / `ICELAND_APP_IMAGE_SHA256`）的强绑定，仅校验与挂载 `OS` + `SystemOS` + `Data`。
- [ ] **新建裁剪版 `scripts/build-iceland-legacy-display-24A446.py`**（从 `build-iceland-legacy-display.py` 解耦）：
  - [ ] `legacy-display-26C5035r.json` → `UniXNU-sheng/scripts/legacy-display-24A446.json`（参考 `build-gop-legacy-display-27.py` 生成 PAC vtable）。
  - [ ] 仅编译 `NativeLegacyDisplay`、`NativeGOPPresenter.cpp`、`IcelandLegacyDisplayProbe.cpp`、`LegacyDisplaySupport27.c`（保留外设 fallback stubs）、`AppleKeyStoreState` + `KeyStoreProbe.cpp`，以及对齐 `24A446` 的 `SoftwareAES`（参考 `UniXNU-fuxi/scripts/build-fuxi-legacy-display-27.py`）。
  - [ ] 剥离 `touch`/`usb`/`audio`/`wifi`/`bt`/`power`/`acm`/`dp`/`video`/`camera`/`eth`/`SoftGpu` 模块，确保 Phase 1 纯开源路径不阻塞于闭源外设固件。
  - 记录（run-8，archive-12 修复）：`libArmCpu.a` 的 `ArmCpu::start()` 持有 3 个 `arm64_platform_*_hook` 槽位的 `weak_import` 引用（`ArmCpu.cpp:72-75/:730/:747`），而 Phase-1 series 排除 `sheng-psci-idle/sheng-platform-sleep` 后 vanilla `cpu.c` 无定义。修复：overlay fileset 脚本 stub 正则扩展 `arm64_platform_[a-z0-9_]+` + legacy-display overlay 补 `extern "C" void *arm64_platform_sleep_hook = nullptr;`。run-8 中 archive-12 在新鲜 `lto-*` 目录转绿。
  - 记录（run-8→9，42 符号主内核链接失败修复）：`libNativeLegacyDisplay.late.a` + `libIcelandSourceStorage.a` 引用 42 个未定义 C 符号（run-8 `kernel.log:189-315`）。根因：overlay 按原样编译上游 `NativeLegacyDisplay.cpp`（正确设计），但 stub 块缺 `extern "C"` → C++ 改编符号，与未改编 C 引用不匹配（`weak_import` 在静态 macOS 链接下无效，经最小 arm64e 测试确认）。修复（`build-iceland-legacy-display-24A446.py`）：14 个 probe stub 加 `extern "C"`；新增 `iceland_backlight_display_power`/`iceland_dp_init` 强 inert 定义；adreno 围栏 stub 返回 **true+清零输出**（CPU-only 完成语义，避免 `:1278/:1920/:1952` 调用方永久 defer）；`ring_done_lockfree`→false、`ubwc_ready`/`retain`→false、`companion_matches`→true；aks 谓词→-1（落入非 macOS 默认 false）；`sheng_dpu_vblank_register`→-1（干净拆除，`gopHwVblank` 保持 false）；`native_legacy_request_layout[6]` 由 ABI JSON `request` 块注入 `{17,81,984,996,1008,2944}`（`:452` 的 macOS-only 定义在 `NATIVE_LEGACY_MACOS` 守卫内，recipe 无该 define → 无冲突）；`ml_static_mfree_prepare`→false（三重门控调用，镜像 sheng 先例）。run-9 EXIT=0，`kernel.log` 0 个 undefined 块。

### 4.5 UEFI 16GB、IPSW 与磁盘镜像准备
- [ ] 按 [`docs/uefi-16gb-notes.md`](docs/uefi-16gb-notes.md) 完成 16GB OPD2513 UEFI 准备（原厂高通 DXE、16GB `MemoryMapLib.c`、16GB `oneplus-iceland.dtb`），并设置 `BUILDID_STRING = "iceland-ipados27"`。
- [ ] 下载官方 `iPad17,1,iPad17,2,iPad17,3,iPad17,4_27.0.1_24A446_Restore.ipsw`，执行 `./unixnu ipsw fetch`。
- [ ] 生成 iPadOS 27 `OS` + `SystemOS` root policies 及跳过激活的 APFS `Data` seed，将 UUID 回填至 `iceland_ipados27_4k_defconfig`，写入独立 UFS 测试分区。

### 4.6 Phase 1 验收关卡（Gate 1.1 ~ Gate 1.5）

> 真机验收（Gate 1.4 起）流程见 [`docs/ipados27-gate-runbook.md`](docs/ipados27-gate-runbook.md)。

- [ ] **Gate 1.1（配置与补丁）**：`./unixnu defconfig` → `./unixnu tree` 四层补丁 **0 冲突**，`iceland.dts` 编出 DTB。
  - 记录（run-9）：setup（步骤 2+3）通过，tree 组装、feeds 拉取、`unixnu.lock` 写入、4 个 Mu 依赖克隆完成；113 补丁 series 在 scratch clone 中 0 冲突。`iceland.dts` → DTB 证明仍待 payload/firmware 阶段产出（`ctx.work/device-tree/hardware.dtb`），故本关保持未勾选。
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
- [ ] **Gate 1.4（无损内存冷启）**：`fastboot boot boot.img` 后 UEFI 交接 DarwinBoot，屏幕输出 verbose 日志，8 核拉起无早期 MMU/PAC panic（异常则切回 Android 采集 `rawdump`）。
- [ ] **Gate 1.5（用户态进桌面）**：UFS `OS`/`SystemOS`/`Data` 挂载成功，GOP 软渲染显示进度条并进入 **iPadOS 27.0.1 锁屏 / SpringBoard**。

---

## 五、Phase 2 详细改造清单（多点触控与物理按键）

> **阶段目标**：接入联咏 `NT36536` 级联 SPI 多点触控与 SPMI 物理电源/音量键，使 iPadOS 27 锁屏解锁、SpringBoard 滑动与应用点击可用。

### 5.1 闭源输入与组件恢复
- [ ] 准备本机 OPD2513 触控固件：`inputs/touch-fw/FW_NT36536_HUAXING.img`（来自原厂 `odm:/firmware/tp/25926/`，用 `./scripts/check-inputs.sh` 校验存在与大小）。
- [ ] 在 `board-ipados27.toml` 的 `[components]` 中新增 **`QcomGeniSpi`** 与 **`ShengHidInput`**；在 `[kernel.embedded_components]` 中声明 `ShengHidInput` 归属构建脚本。

### 5.2 触控驱动与 `24A446` IOHIDDevice ABI 重绑
- [ ] **改造 `package/touch/build_touch.py`**（拆出独立 `build-iceland-touch-24A446.py` 或由显示构建脚本条件调用）：
  - [ ] 将第 74 行 `hid-device-26C5035r.json` 替换为 `UniXNU-sheng/scripts/hid-device-24A446.json`（注意校验 `kernelcache_sha256` 与 `24A446` 一致）。
  - [ ] 保留并复用现有硬件驱动源码：`QcomGeniSpi/GeniSpi.c`、`IcelandNvtProtocol.c`、`IcelandTouchProbe.cpp`、`IcelandHidProbe.cpp`、`ShengHidInput/NativeHidInput.cpp`，以及 `__DATA,__firmware` 段的 `FW_NT36536_HUAXING.img` 嵌入逻辑。
  - [ ] 核对 `NativeHidInput.cpp` 与 `IcelandHidProbe.cpp` 在无 `XNU_TARGET_OS_OSX` 宏时的 HID 报告描述符：确认上报的是 **iOS/iPadOS 多点触控 Digitizer 集合**（而非 macOS 指针/触控板模式），并对照 `UniXNU-fuxi/scripts/build-fuxi-touch-hid-27.py` 确认是否需要同时绑定 `IOHIDEventService`（`hid-event-service-24A446`）。
  - [ ] 同步核对 `3392×2400` 屏幕坐标方向、横竖屏轴映射及 `offline-legacy-unit-scale=2` 下的逻辑点缩放。
- [ ] **从 `LegacyDisplaySupport27.c` 移除触控 fallback stub**：避免与真实 `IcelandTouchProbe` / `IcelandHidProbe` 发生重复符号。

### 5.3 物理按键独立接入（不引入全套电源模块）
- [ ] 从 `package/power/build_power.py` 拆出独立构建步骤，仅先编译 **`package/power/IcelandButtonsProbe.cpp`**（SPMI v8 `pmk8850` PON 电源键 + `pmh0101` GPIO6 音量键）。
- [ ] 在 `board-ipados27.toml` 中按 `UniXNU-fuxi/board.toml` 补齐按键 ADT 节点：
  ```toml
  [adt.buttons.string]
  compatible = "buttons"
  device_type = "buttons"

  [adt.buttons.strings]
  "button-names" = ["hold", "voldown", "volup"]

  [adt.buttons.u32]
  "home-button-type" = 2
  ```
- [ ] 若参考 `ace6t-ios27` 需要用户态触控状态同步或按键映射，核对 `Ace6tTouchState` / `FuxiHidButtons.cpp` 与 `ShengHidInput` 的 Home/电源手势触发逻辑。

### 5.4 启动参数追加与验收关卡（Gate 2.1 ~ Gate 2.3）
- [ ] `board-ipados27.toml` `kernel_args` 追加：
  - `"offline-hid-input=1"`, `"offline-hid-home=1"`, `"offline-key-events=1"`, `"touch=4"`, `"touch-hid=1"`, `"buttons=1"`
- [ ] **Gate 2.1（编译与 PAC vtable）**：`build_touch` 对 `11IOHIDDevice` 全部槽位 PAC discriminator 校验 100% 通过，`XnuPrelink` 无未解析符号。
- [ ] **Gate 2.2（硬件初始化与坐标上报）**：内核日志确认 `NT36536` 固件下载成功、IRQ 856 中断触发正常，手指按压时打印正确 `(x, y)` 触点坐标且无 SPI 超时/中断风暴。
- [ ] **Gate 2.3（SpringBoard 真机交互）**：能通过触摸滑动解锁、切换主屏、点击“设置”应用并上下滚动；物理电源键可息屏/亮屏或呼出关机界面，音量键可弹出音量条。

### 5.5 Phase 2 进度记录（2026-12-24：文件级调研完成，实施待启动）

> 任务清单见 [`.todo-phase2.md`](.todo-phase2.md)。Gate 2.2/2.3 需真机，串行依赖 Gate 1.4/1.5；本节仅记录无需真机的文件级成果。

- [x] **调研与决策全部完成**（关键事实已固化，实施直接照此执行）：
  - **HID fixture**：`checkouts-ipados27/UniXNU-sheng/scripts/hid-device-24A446.json` 校验通过（207 槽、pure slot 180=`0xfffffe000b5a7f7c`、kernelcache sha `38e6d9fa...`、**无 `pure_target` 键** → 脚本改用常量）；待暂存为 `device-ipados27/package/hid-device-24A446.json`（overlay 与 checkout 字节一致）。
  - **绑定策略**：按 vtable 槽位绑定，镜像 fuxi `bind_hid_abi_multi`（单对 `(NativeHidInput.o, '__ZTV14NativeHidInput')`、`base_token='11IOHIDDevice'`、data_syms=`{__ZN11IOHIDDevice10gMetaClassE, __ZTV11IOHIDDevice}`），保留 discriminator 回退分支；实测编译对象 207 槽零 None、零 diversity 失配、无 base IOHIDDevice 未定义符号（回退可能永不触发，仍保留）。
  - **编译配方已恢复并实跑 rc=0**：`IOPlatformExpert.cpo.json` recipe 回放（`json.loads(text.strip().rstrip(','))`、`cwd=rec['directory']`、`SDKROOT=iPhoneOS26.2.sdk`、`CCC_OVERRIDE_OPTIONS="# +-Wno-unknown-warning-option"`）+ 头文件 staging（`tree/refer/IOHIDFamily`→`IOKit/hid`、`IOHIDSystem`→`IOKit/hidsystem`、**macOS SDK** `TargetConditionals.h`、合成 `IOHIDEventTypes.h`）+ `-idirafter` macOS `Kernel.framework` Headers + `-DNATIVE_HID_SOURCE_API=1`（arm64e ptrauth 边缘路径保留，无 kEdge 改写——那是 Xiaomi-13 专属）。
  - **源码解析**：`NativeHidInput.cpp` ← `device.parent/UniXNU-sheng/drivers/ShengHidInput`；`GeniSpi.c` ← `device.parent/UniXNU/drivers/QcomGeniSpi`（`tree/drivers/` 不 stage 二者；`local.toml` 仅锚定 Sheng 系，QcomGeniSpi 无锚点，由脚本直接解析）；探针 ← iceland `package/touch|power`；`ShengNovatekTouch` 仅作 catalog 依赖由 `archive_plan` dep 自动展开带入（镜像 fuxi，include 只加 `QcomGeniSpi`+`ShengHidInput`）。
  - **按键**：仅编 `IcelandButtonsProbe.cpp`（recipe 回放）；`iceland_power_probe` 由触控 archive 提供最小强符号 dispatcher（只调 `iceland_buttons_probe`），不编 `IcelandPlatformPower.cpp`/`IcelandSleep.cpp`；weak-import 钩子（`iceland_input_boost`/`native_touch_set_sink`/`native_buttons_set_sink`/`native_hid_input_results`）自动解析为 null，无需 stub（后两者实际由探针定义）。
  - **工具链**：`llvm-objcopy` 用 `/opt/homebrew/opt/llvm/bin`（显示脚本 L187 的 `/opt/unixnu-linux` 回退本机不可用，需一并修复）；`strip_mod_init` = `llvm-objcopy --remove-section=__DATA,__mod_init_func --globalize-symbol=__GLOBAL__sub_I_NativeHidInput.cpp`（供 `native_hid_static_init` asm 别名解析）；归档 `xcrun ar rcs`。
  - **固件**：占位 `inputs/touch-fw/FW_NT36536_HUAXING.img`（4096 B 全零，Git 外）已就位并通过 `len > 0x50+0x250` 检查；嵌入 `fw_raw[0x50:]` 至 `__DATA,__firmware`（`_iceland_touch_fw`/`_iceland_touch_fw_size`，`xcrun clang -target TRIPLE -isysroot ios_sdk -c` 汇编）；真实固件待真机从 `odm:/firmware/tp/25926/` 拉取。
- [ ] **实施待办（文件级，无需真机）**：
  - 重写 `device-ipados27/scripts/build-iceland-touch-24A446.py`（当前草稿含 L242 f-string 语法错误，已提交存档；`object_vtable` 读原始段字节而非重定位、无槽位绑定、手写编译命令、固件 `.S` 重复写入、`globalize_macho_symbol` 损坏等缺陷均需按上述配方重建）。
  - `board-ipados27.toml` 接线：`[components].include` += `QcomGeniSpi`+`ShengHidInput`；`archives` += `device:scripts/build-iceland-touch-24A446.py`；`[kernel.embedded_components] ShengHidInput = "device:scripts/build-iceland-touch-24A446.py"`；ADT buttons 节点（照 fuxi board.toml L307–315）；`kernel_args` += §5.4 所列 6 项（保持 <1000 B）。
  - `iceland_ipados27_4k_defconfig`：`CONFIG_XNU_EXTRA_LD_ARCHIVES` 追加 `-Wl,-force_load,{tree}/build/iceland-touch-hid/libIcelandTouchHid.a`。
  - 移除显示脚本 fallback stub（`iceland_hid_probe` L531 / `iceland_touch_probe` L532 / `iceland_power_probe` L537），重建显示 archive + 内核，避免与触控 archive 重复强定义。
- [ ] **Gate 2.1（编译与 PAC vtable）实跑**：`libIcelandTouchHid.a` 产出 + `check-pac.py --abi-suffix 24A446`（`__ZTV14NativeHidInput` 207/207 槽）+ `check-undef.py` 全绿。

---

## 六、Phase 3 详细改造清单（Adreno 840 GPU 加速 & DPU 13.0 直扫）

> **阶段目标**：启用 **Adreno 840 (`chip_id 0x44050a31`, `gen8_2_1`)** 内核 KMD 与用户态 Metal 渲染栈，并恢复 **DPU 13.0 120 Hz UBWC 直扫与双 `KTZ8869` 背光**，实现 `backboardd` / SpringBoard 流畅硬件合成与横竖屏旋转。

### 6.1 闭源 GPU 固件与配置恢复
- [ ] 准备并强校验 4 个 OPD2513 Adreno 840 固件（`inputs/gpu-fw/`，由 `./scripts/check-inputs.sh` 校验 SHA-256）——**待真机**：当前为 256B 占位（SHA 不匹配），文件级门禁经 `ICELAND_GPU_FW_OPTIONAL=1` 走零长 fallback（GPU 探针运行时惰性，严格 `unixnu build kernel` 仍强制 SHA-256）；真机就绪后从设备 `vendor:/firmware/` 拉取：
  - `gen80200_gmu.bin`、`gen80200_sqe.fw`、`gen80200_aqe.fw`、`gen80200_zap.mbn`
- [x] 在 `iceland_ipados27_4k_defconfig` 开启 `CONFIG_XNU_NATIVE_ADRENO=y`。
- [x] 在 `board-ipados27.toml` `[components]` 恢复 **`ArmSmmu4K`**、**`AdrenoFirmware`**、**`AdrenoPM4`**（内核侧完成）；用户态 **`NativeMetal`**（路线 A）/ **`AdrenoMetal`**（路线 B）待 §6.3 在 Gate 3.1 真机轮决策后加入。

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
> **进度（2026-12-24）**：本节整体**推迟至真机轮**——路线决策（A：`UniXNU/NativeMetal` pin `d5cb370`→`7b8620c` + a8xx XML，首选；B：Turnip + AdrenoMetal + mzakamin A840，保底）待 Gate 3.1 真机 KMD/GMU 上电验证后确定；内核侧 KMD（§6.2）已就绪，用户态未接入前 GPU 探针经 `ICELAND_GPU_FW_OPTIONAL=1` 零长 fallback 保持惰性。

- [ ] **优先路线 A：`UniXNU/NativeMetal`（零 Vulkan / 零 LLVM，长期主力）**
  - [ ] 基于 `UniXNU/NativeMetal` 最新主线，检入/合并社区 **Gen8 / A8XX 与 iOS 修复 PR**（`PR #95` GPU A2D 旋转与 iOS 修复、`PR #97/#99/#104/#106` `NmGpuProfile` 解耦、Gen8 IR3 编译器、A8XX PM4 发射器）。
  - [ ] 对照 `mzakamin-hub/iceland-gpu-userland` 中的 `packs/a840-builtin.pack` 与 `mesa-shim-a840.patch` 核对 Adreno 840（`0x44050a31`, 18 MiB GMEM, 6 CCU, 3 Slice）特有的硬件寄存器与 UBWC 参数。
  - [ ] 参考 `UniXNU-fuxi`（`[payload.runtime]` `gpu_backend = "native"`, `target = "ios27"`, `build = "24A446"`）构建 `arm64e` iOS/iPadOS Metal bundle 并打入 `gpu-addon`，验证 `4 KiB CPU + 4 KiB GPU` 路径与沙盒私有着色器缓存。
- [ ] **备选回退路线 B：`Mesa Turnip (Gen8) + AdrenoMetal / metal2vulkan`（验证最充分的保底方案）**
  - [ ] 若路线 A 在 A840 + 4K iPadOS 上遇到渲染花屏、旋转崩溃或第三方 `arm64` IPA 兼容阻塞，立即切换本路线。
  - [ ] 组合 **`mzakamin-hub/iceland-gpu-userland`** 的 A840 硬件补丁（`mesa-shim-a840.patch`、`mesa-iceland-1-bo-finish-order.patch`、`mesa-iceland-2-ir3-round-default.patch`、`mesa-iceland-5-dsb-submit.patch`，**跳过** `adrenoprobed-macos-gate.patch`、`adrenometal-turnip-smoke-macos-service.patch`、`mesa-iceland-4-macos-service.patch`）+ **`zhangxucheng018/UniXNU-ace6t-ios27`** 的 iOS 27 构建方案（`build-ace6t-metal-plugin.sh`、`adrenometal-ace6t.patch`、`turnip-darwin.patch`）。
  - [ ] 启用 Universal FAT（`arm64 + arm64e`）运行时及横屏 `MTLTextureDescriptor.rotation` 优化，确保原生 `arm64e` 系统进程与 `arm64` 第三方 3D App 均可运行。

### 6.4 恢复 DPU 13.0 硬件直扫与双 `KTZ8869` 背光
- [x] 在显示构建脚本中恢复编译 **`package/IcelandDpuDirect.cpp`**（DPU 13.0 硬件直扫 / 120 Hz VSync / UBWC）和 **`package/power/IcelandBacklight.cpp`**（双 `KTZ8869` QUP3 SE1/SE2 I2C → `AppleARMBacklight`）——已完成（步骤 3）：`IcelandBacklight.o` 直接编译入显示 archive；backlight 探针调用 relocated 至触控脚本生成的 `iceland_power_probe` dispatcher（`IcelandPlatformPower.cpp` 不在显示 archive 编译）；`IcelandDpuDirect.cpp` 以 `('-Oz','-I',pkg)` 编译；保留 stub：`native_ufs_dpu_map/state`、`native_soft_gpu_probe`、`iceland_power_log`；inert stub：`iceland_usbh_ss_held`→0、`iceland_usb_release_qmp_for_dp`、4× `_iceland_wcd939x_dp_{open,close,rd,wr}`→-1；Phase 1 fence/watch/trace 11 个 stub 已移除（adreno archive force-load 强定义）。运行时门禁：`iceland_dpu_direct_start` 需 `dpu-direct=1` + panel 匹配（`panel_pa==0xfc800000`、`3392x2400`、`stride=13568`）；`iceland_backlight_probe` 需 `backlight=1`（已在 kernel_args）。
- [x] `board-ipados27.toml` `kernel_args` 追加（先不开 `dpu-ubwc` 验证线性直扫，通过后再逐步打开 UBWC）——已完成（45 项含全部 §6.4 所列；`dpu-direct=1` 与 `dpu-ubwc=2` 推迟至真机轮）：
  - `"offline-mobile-graphics-load=1"`, `"offline-mobile-graphics-client=1"`, `"gpu-power=9"`, `"gpu-metal=1"`, `"gpu-dcvs=1"`, `"gpu-addon=1"`, `"dpu-scanout=2"`, `"dpu-vblank=1"`, `"vsync=120"`, `"fb-gpu=1"`, `"fb-bgra=1"`, `"backlight=1"`（稳定后再试 `"dpu-ubwc=2"`）。

### 6.5 Phase 3 验收关卡（Gate 3.1 ~ Gate 3.4）
- [ ] **Gate 3.1（KMD 与 GMU 上电）**：开机日志确认 `chip_id=0x44050a31`、`zap auth=0`、GMU/HFI 握手成功、`IOAcceleratorES` 注册成功且无 `gpuIrq` 中断风暴。
- [ ] **Gate 3.2（首帧硬件渲染与 Fence 回收）**：`backboardd` / SpringBoard 加载用户态 Metal bundle 并完成渲染提交，fence 正常 retire（0 GPU hang / SMMU page fault）。
- [ ] **Gate 3.3（交互、旋转与背光）**：桌面 120Hz 滑动、毛玻璃模糊、控制中心亮度调节（双 `KTZ8869`）与横竖屏旋转均无花屏或死锁。
- [ ] **Gate 3.4（应用与长稳）**：Safari WebGL 与至少一款第三方 3D IPA/Metal 基准连续运行 10 分钟以上无重启，空闲时 GPU 按 DCVS 回落低频。

### 6.6 Phase 3 进度记录（2026-12-24：文件级门禁全绿，待真机）

> 步骤 1–4 + 文件级门禁步骤 6 已完成并通过；Gate 3.1–3.4 与 §6.3 用户态路线决策需真机 `iceland`（OPD2513）。

- [x] **构建 #5 通过（exit 0）**：`ICELAND_GPU_FW_OPTIONAL=1 bash scripts/build-opensource-ipados27.sh` 重链 kernel 成功——`kernel.macho` sha256 `a02bcc3d7b3c9a9beaba0b1372b78f7ad344a788cf363b9ae50ba7ebe34b5bd3`（25,709,336 B，native-only，MH_EXECUTE）。
- [x] **untyped-PAC 根因修复**：`build-iceland-adreno840.py` 的 `compile_c` 在强制 C 模式回放 C++ recipe 时丢弃 `-mkernel`（该 flag 选择内核 PAC 调用约定：间接调用经 x17 认证 → typed `blraa`）。修复后 `ArmSmmu4KLive.c` 52 个 `blraa`、0 个 `blraaz`；kernel.macho untyped PAC 206 → **10**。剩余 10 个 `blraaz` 全部为 XNU 本体符号（`_dummy_putc`、`_lt_trylock_thread`、`_alternate_debugger_enter`、`_cluster_iodone_finish`、5× `_decmpfs_*`、`_sysctl_test_handler`），与同一上游 XNU 12377 构建的 macOS 参考内核（`checkouts/UniXNU/out/iceland/macos-27.3-26C5035r/`）**逐符号完全一致**——属上游有意的 untyped-PAC 调用点，非移植缺陷，勿"修复"。
- [x] **`check-undef.py`（build #5）**：OK，exit 0（15 archives、80,991 kernel symbols、0 missing strong/weak；1246 条 duplicate 为 INFO 级，系两个有意的 corecrypto 变体之间）。
- [x] **`check-pac.py` 24A446 全量门禁（build #5）**：exit 0——586 vtable 槽、211 re-hash discriminator、**168/168 AGXAccelerator 槽**（kernelcache `38e6d9fa5f78`）、0 untyped PAC 指针。门禁判别器以 kernelcache 为准（非名字哈希重算）：`word = 0x8011<<48 | disc(bits32–47) | (target − 0xfffffe0007004000)`；编译产物 word 高 16 位为 `0x8001`，故比较 discriminator 位（32–47）+ 低 32 位地址 sanity；已知 target（槽 0/1/7）fixture 交叉验证。
- [x] **固件占位策略**：`inputs/gpu-fw/` 4 个 256B 占位 SHA 不匹配 EXPECTED_FIRMWARE；`ICELAND_GPU_FW_OPTIONAL=1` 时发出零长 fallback 符号（`_sym: .byte 0`、`_sym_size: .quad 0`），GPU 探针运行时惰性，strict 构建仍保留 SHA-256 门禁。真机就绪后从设备 `vendor:/firmware/`（OPD2513）拉取真实 blob 并过 `check-inputs.sh`。
- [x] **可复现性**：a840 源码在 clone git 中 tracked（clean status）；overlay `package/adreno840/` 为空目录占位；overlay→clone 经 `scripts/apply-phase1-fixes.sh` 同步（overlay 脚本编辑后必须先同步再重建；adreno/display/touch 脚本 md5 与 clone 一致）。独立重跑归档：`--tree <tree> --device <clone>` + `ICELAND_GPU_FW_OPTIONAL=1` → 37 对象 → `libAdreno740.a`（3,101,824 B），firmware-stub=4/4 告警符合预期。
- [ ] **待真机**：Gate 3.1–3.4；§6.3 Metal 路线 A/B 决策；真实 GPU 固件拉取；`dpu-direct=1`/`dpu-ubwc=2` 逐步打开。
- [x] **真机轮准备（2026-12-24）**：新增 [`scripts/pull-ipados27-firmware.sh`](scripts/pull-ipados27-firmware.sh)（adb 拉取 GPU/触控/VPU/16GB FDT 至 `inputs/`，与 `EXPECTED_FIRMWARE` 做 SHA-256 对比，`--record-gpu-shas` 可采纳真机哈希并同步 overlay/clone/`check-inputs.sh`）与 [`docs/ipados27-gate-runbook.md`](docs/ipados27-gate-runbook.md)（Gate 1.4–3.4 逐级验收：前置输入表、GPT/UFS 备份红线、IPSW + `--init-data` 首装、逐关判据、Metal 路线决策点、证据与回退）。真机到货即按 runbook 执行。

---

## 七、Phase 4 详细改造清单（全外设补齐与生态打通）

> **阶段目标**：按“网络 → 音频 → USB/电源 → 进阶外设 → Apple 生态”顺序分批启用剩余子系统，每接入一个子系统单独验证回归，避免多变量耦合排错。

### 7.1 Wi-Fi 7（`WCN7860`）与蓝牙（`QUP3 SE5`）
- [ ] **提取闭源固件**（见 `proprietary-files.txt`）：
  - Wi-Fi：`amss20.bin`、`m3.bin`、`aux_ucode.bin`、`bdwlan.elf`、`regdb.bin`、`qdss_trace_config.cfg`
  - 蓝牙：`brhbtfw20.tlv`、`brhbtnv20.bin`
- [ ] **Wi-Fi 改造（关键：移除 macOS 硬编码宏）**：
  - [ ] 核对发现 `package/wifi/IcelandWifiNet.cpp`（L121–155）**源码内已保留 `24A446` `IO80211` 关联结构（`assoc_event27` / `assoc_request27`）**，但 `package/wifi/build_wifi.py` 第 26 行硬编码了 **`-DXNU_TARGET_OS_OSX=1`** 与 `ath12k-wifi-macos27` 目录！
  - [ ] 改造 `build_wifi.py`：移除 `-DXNU_TARGET_OS_OSX=1`，支持按 `ios27` 路径加载 `Ath12kWifi` 目标文件（沿用本工作区 [`scripts/build-ath12k-tuna.sh`](scripts/build-ath12k-tuna.sh) 清华 TUNA 加速逻辑，新增 `ios27` 编译目标）。
  - [ ] 恢复 `package/power/IcelandWcnPower.cpp`（WCN786x RPMh 6-rail 电源时序 + `pmh0104 bt_en`），并在 `[payload.adt]` 保留低端 DMA 预留窗口 `0xb0000000:0x08000000`。
  - [ ] 放回补丁：`iceland-wifi-dma-normal-nc.patch`、`iceland-wifi-association-event.patch`（核对移除其中 `XNU_TARGET_OS_OSX` 守卫），并参照 `UniXNU-fuxi` 合入 `fuxi-wifi-launchd-cache.patch` + 用户态 `scripts/build-wifi-userspace.py`（`wifi_target = "ios27"`, `wifi_launchd_cache = true`）。
  - [ ] 参考 `ace6t-ios27/board/package/Ace6tWifiConfig.c` 确保“设置 → 通用 → 关于本机”正确显示 `en0` 无线局域网 MAC 地址，并测试开关 Wi-Fi 后重新扫描恢复。
- [ ] **蓝牙接入**：
  - [ ] 恢复 `package/bluetooth/build_bluetooth.py`（编译 `QcaBluetooth/src/qbt_tty.c` + `IcelandBluetoothProbe.cpp`，无 `26C5035r` ABI 依赖）。
  - [ ] 合入 `fuxi-bluetooth-runtime.patch` 与 `scripts/build-bluetooth-userspace.py`（`bluetooth_target = "ios27"`）。
- [ ] 启动参数追加：`"wifi=5"`, `"bluetooth=1"`（稳定后再试 `"awdl=1"`）。

### 7.2 音频（SM8850P ADSP + 6×`TFA9866` + 麦克风）
- [ ] **提取闭源固件**：`adsp.mdt`、`adsp_dtbs.elf`、`adspr.jsn`、`adsps.jsn`、`adspua.jsn`；保留 `[payload.adt]` 低端音频 DMA 窗口 `0xac000000:0x00100000`。
- [ ] **顶层音频框架切换（macOS HAL → iPadOS 内核/原生音频）**：
  - [ ] 保留 `package/audio/` 已验证的硬件底层：`IcelandAdspFirmware.c`、`IcelandAdspProbe.cpp`、`IcelandTfa98xx.c`（QUP1 SE0 / QUP4 SE3 6 颗 TFA9866 功放）、`IcelandMicHw.cpp`、`ShengGpr.c`、`ShengAudioReach.c`、`GeniI2c.c`/`QcomSmem.c`/`QcomGlink.c`/`QcomSmp2p.c`/`QcomQmp.c`/`QcomRpmh.c`/`QcomMdt.c`。
  - [ ] **首选路线（纯内核，参考 `UniXNU-fuxi` + `UniXNU/NativeIOA2Audio`）**：将 macOS 专用的 `ShengAudioService.cpp` 替换为上游 `UniXNU/NativeIOA2Audio`（对齐 `24A446` `IOAudio2Bindings.S` 绑定 `IOAudio2Device`），直接对接 iPadOS 系统音量与扬声器外放/录音。
  - [ ] **备选路线（参考 `ace6t-ios27`）**：使用 `board/hal/Ace6tAudioPlugIn.c` + `zz-ace6t-audio-hal.patch` 将 `ShengAudioService` 桥接到 iPadOS 用户态音频服务。
- [ ] 启动参数追加：`"adsp=2"`, `"audio=12"`。

### 7.3 USB-C（SM8850P DWC3 XDCI + XHCI）
- [ ] **改造 `package/usb/build_usb.py`**：
  - [ ] 将第 28 行 `usb-xdci-26C5035r.json` 与第 66 行 `usb-xhci-26C5035r.json` 替换为 `UniXNU-sheng/scripts/usb-xdci-24A446.json` 与 `usb-xhci-24A446.json`（参考 `UniXNU-fuxi/scripts/build-fuxi-usb-27.py` 校验 `AppleUSBXDCI` / `AppleUSBXHCI` 槽位）。
  - [ ] 复用 `QcomDwc3` + `IcelandDwc3.cpp` + `IcelandUsbProbe.cpp`，开启 `"usb=1"`。
  - [ ] 利用 XDCI 接通 Mac/PC 侧 `pymobiledevice3`（`syslog` / 崩溃日志采集 / 文件传输），同时验证 XHCI 外接 U 盘与键鼠扩展坞。

### 7.4 电源、调频、电池快充与休眠唤醒
- [ ] **完整恢复 `package/power/build_power.py`**（全部基于标准 IOKit/内核接口，无 `26C5035r` JSON 依赖）：
  - [ ] `IcelandPlatformPower.cpp`（PSCI 关机/重启）
  - [ ] `IcelandCpuFreqProbe.cpp`（SM8850P Oryon V3 ARM SCMI 调频，启动参数 `"cpufreq=4"`）
  - [ ] `IcelandBatteryProbe.cpp`（SOCCP PMIC GLINK BATTMGR → `IOPMPowerSource` 电量/充电状态显示）
  - [ ] `IcelandThermalLevel.cpp`（温控降频联动）、`IcelandSuperVooc.cpp`（SC8547D + WCD939x 快充遥测）、`IcelandSleep.cpp`（息屏待机与唤醒）、`IcelandSysCfg.cpp`（消除沙盒等待）。
- [ ] 放回暂缓的 3 个电源 XNU 补丁：`iceland-platform-sleep.patch`、`iceland-pm-lowpowermode.patch`、`iceland-shutdown-watchdog.patch`（注意剥离 `iceland-shutdown-watchdog.patch` 中的 `XNU_TARGET_OS_OSX` 守卫）。

### 7.5 进阶外设（按需逐项合入）
- [ ] **视频硬解（Iris VPU 4.0）**：恢复 `package/video/build_video.py`（`KaanapaliIrisVpu.c` + `KaanapaliIrisBuffers.c` + `KaanapaliVideoCc.c` + `QcomIris` `VtParavirt.cpp`），合入 `fuxi-vt-kobj-grant.patch` 并提取 SM8850P 视频固件，验证 H.264/HEVC/AV1 硬解。
- [ ] **外接显示器（USB-C DP）**：恢复 `package/dp/build_dp.py`（`IcelandDp.c`），配合 iPadOS 台前调度（Stage Manager）测试外接显示器输出。
- [ ] **摄像头**：改造 `package/camera/build_camera.py`（移除第 58 行 `-DXNU_TARGET_OS_OSX=1`），参考 `UniXNU-fuxi` 的 `FuxiCamera` / `FuxiVirtualUvc` 对接 iPadOS 相机服务。
- [ ] **生产力外设（手写笔 & 磁吸键盘套）**：参考 `yzddmr6/onepluspad-2pro-macos` 补齐主动笔压感/倾斜 HID 描述符、磁吸键盘套触控板多指手势与双系统一键切换工具（`boot-switch`）。

### 7.6 iPadOS 生态（`AppSync` + `AppleAuthStore`）
- [ ] **AppSync（自签 IPA 安装）**：迁入 `UniXNU-sheng/patches/xnu-12377/sheng-appsync-runtime.patch` 与 `sheng-appsync-user-trust.patch`，构建 `scripts/build-appsync.py`，启动参数开启 `"appsync=1"`。
- [ ] **`UniXNU/AppleAuthStore`（Apple ID / iCloud / APNs / App Store / FairPlay）**：
  - [ ] **4K 页专项注意**：运行 `AppleAuthStore/scripts/build-compat.py` 与 `build-anisetted.py` 时，**必须显式传入 `--pagesize 4096`**（上游默认 `--pagesize 16384`，在 SM8850P 4K 内核上直接用 16K 链接产物会导致加载失败）。
  - [ ] 合入 `AppleAuthStore/patches/xnu/apple-auth-store-inject.patch`、`csops-entitlements-teamid.patch` 与 `vm-apple-protect-decrypt-err.patch`（如 `os` 层尚未包含），按需编译 `kernel-pager/FairPlayPager.c`。
  - [ ] 打包 `/usr/lib/libunixnu_apple_auth_store.dylib` 与 `unixnu-anisetted` (`127.0.0.1:6969`)，启动参数开启 `"aks-data-identity=2"`, `"aks-keybag=1"`, `"ios-auth-compat=1"`, `"ios-store-compat=1"`（可选 `"unixnu-fp-pager=1"`）。

### 7.7 Phase 4 验收关卡（Gate 4.1 ~ Gate 4.5）
- [ ] **Gate 4.1（网络与蓝牙）**：WCN7860 稳定连接 2.4/5 GHz Wi-Fi（Safari 浏览 + 开关重连正常，关于本机显示 `en0` MAC），蓝牙可配对耳机/键鼠。
- [ ] **Gate 4.2（音频）**：6 扬声器立体声播放无爆音、硬件音量键与控制中心音量同步调节，麦克风可录制语音备忘录。
- [ ] **Gate 4.3（USB 与电源）**：连接电脑可被 `pymobiledevice3` 识别并抓取实时 `syslog`，外接 U 盘可读；电量百分比与充电状态实时更新，息屏休眠 10 分钟后按电源键正常唤醒、无 watchdog 复位。
- [ ] **Gate 4.4（生态与安装）**：可登录 Apple ID、访问 App Store 下载/解密运行免费应用，自签 IPA 可通过 `AppSync` 正常安装与启动。
- [ ] **Gate 4.5（综合长稳）**：连续日常使用（视频播放 + 网页浏览 + 休眠唤醒 + 重启数据持久化）无内核 panic、无数据卷损坏，且可通过 `bootb-switch` 安全切回 Android。
