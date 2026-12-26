# OnePlus Pad 3 Pro（`iceland` / `OPD2513` 16GB+512GB）macOS 27.3 优化方案与推进计划

本计划面向 **一加平板 3 Pro（`OPD2513` / `OP6547L1`，高通 `SM8850P` / Snapdragon 8 Elite Gen 5，16GB+512GB，3392×2400，Adreno 840）**，基于现有 [`UniXNU-iceland-16g-workspace`](README.md)（macOS 27.3 `26C5035r`，`arm64e`），通过系统化整合截至 **2026-12-23** 的开源社区成熟成果，**最小化自研与重复排坑工作量**，并将系统质量从“可编译/可开机”全面提升至“**稳定、流畅、可日常使用的主力平板 macOS**”。

> **严格零二进制、安全与合规红线**：
> - **零二进制入库**：本仓库仅保存脚本、配置、补丁、ABI JSON、设备配置与文档；严禁提交闭源固件（`.bin`/`.fw`/`.mbn`/`.img`）、原厂 UEFI DXE、Apple IPSW/DMG/AEA、个人序列号/凭据或编译产物。
> - **无损验证优先**：所有新内核与 UEFI 镜像一律先通过 `fastboot boot boot.img` 临时内存启动验证；修改 GPT 或写入 UFS 前必须完成 `boot_a`/`boot_b`、`vendor_boot`、GPT 完整备份，保留原厂 Android（`_b` 槽位）一键回退能力。
> - **许可证隔离**：对 GPL 开源项目（如主线 Linux、`iceland-linux`、Qualcomm 下游内核）仅提取硬件事实（寄存器偏移、时钟/电源序列、引脚定义），不直接拷贝 GPL 代码进入 BSD/APSL 源码树；复用 BSD/MIT/MPL 代码时严格保留原始许可证与 `NOTICE` 归属。

---

## 一、当前工作区基线与核心差距诊断

### 1.1 已有基线（已验证可用）
- **硬件主底盘**：`zhangxucheng018/UniXNU-iceland@ed9dc17c` 已提供 16GB OPD2513 DTS、14 个 XNU 12377 补丁、UFS 4.1、DPU 13.0 UBWC 6.0 / 144Hz DFPS、Adreno 840 KMD、6×`TFA9866` 音频、`NT36536` 触控、`WCN7860` Wi-Fi/BT、SCMI 调频、SuperVOOC 67W 与 `MinimalAppleACM`。
- **工作区构建能力**：已完成纯开源内核、143/143 补丁、UEFI 引导组件、`Ath12kWifi`（TUNA 镜像）编译验证，并已备齐本地 `inputs/gpu-fw/` 与 `inputs/touch-fw/FW_NT36536_HUAXING.img`，内置 [apply-uefi-16gb-memmap.sh](scripts/apply-uefi-16gb-memmap.sh) 与 [apply-gopframebuffer-pin.sh](scripts/apply-gopframebuffer-pin.sh)。

### 1.2 核心差距与重复造轮子风险
| 维度 | 当前短板 | 开源社区现成解法 |
| :--- | :--- | :--- |
| **上游底座滞后** | [repos.env](repos.env) 锁定在 `zhangxucheng018/UniXNU`（2026-11-16），落后上游 1 个多月 | 迁回 `UniXNU/UniXNU` 主线，直接获得去 UBSan/DEVELOPMENT 性能提升、>8GB 内存压缩器优化、KeyStore keybag、`smbfs`、关 Spotlight、`Ath12kWifi` AWDL 等 |
| **4K 内核与磁盘隐蔽 Bug** | 4K 内核运行 Go 程序易因 `SIGURG` 触发偶发闪退；UFS Data 盘在 macOS 中被误判为外置硬盘 | 直接合入 `GuangYiDing/UniXNU#1` 与 `GuangYiDing/RamBlock#1`（共十几行精准修复） |
| **UEFI 16GB 端到端未收口** | `KMUIPRO/uefi-iceland` 仍缺本机 DXE 与 16GB FDT，且存在上游 `Mu_Basecore` assert / BOM / `panic_screen` 坑 | 整合 `KMUIPRO/uefi-iceland` round 34–36 排坑 + 本仓 16GB `DXE_Heap` 脚本 + 本机 16GB DXE/FDT 提取脚本 |
| **GPU / 相机 / 视频用户态缺失** | 本地尚无自动化 `NativeAdrenoMetal.bundle`、`camera-cmio` 扩展与 VideoToolbox 用户态构建链路 | 直接复用 `mzakamin-hub/iceland-gpu-userland` CI/补丁集 + `juniorWee/y700-gen5-macos` VideoToolbox 方案 |
| **硬件功能短板** | 缺少 NT36536 主动手写笔、USB-C DP 音频、UFS WriteBooster/TRIM、GPU 单任务 hang 恢复、AirDrop、自动旋屏 | 从 `mzakamin-hub/UniXNU-iceland`、`UniXNU/Ath12kWifi`、`UniXNU/QcomQshSensors` 按模块移植 |
| **Apple 生态与账号阻塞** | [board.toml](checkouts/UniXNU-iceland/board.toml) 仍开启 `vmm-present = 1`，导致 Apple Account 登录与部分系统服务受限；修改登录密码可能触发 `AKS 0xe00002c7` | 借鉴 `juniorWee/y700-gen5-macos`（`vmm-hide` + 独立随机序列号）与 `TongHuaQWQ/macOS-ForUke`（`MinimalAppleSEP` + `dscl` 解法） |
| **平板 UX 与防翻车门禁不足** | 缺统一状态监控/快捷回切面板、脱键盘虚拟键盘与构建前 PAC/未定义符号自动检查 | 接入 `yzddmr6/ErhaiStatus`、`GuangYiDing` 平板工具套件、`MiaM1ku` `baldur-osk`、`juniorWee` 静态预检脚本 |

---

## 二、可利用开源项目全景映射（参考基准：2026-12-23）

| 层级 | 开源仓库 | 参考提交 / PR | 直接复用的核心模块 | 省工量 | 质量收益 |
| :--- | :--- | :--- | :--- | :---: | :---: |
| **L1 同机型主底盘** | [`zhangxucheng018/UniXNU-iceland`](https://github.com/zhangxucheng018/UniXNU-iceland) | `ed9dc17c` | OPD2513 16GB DTS、DPU 13.0 UBWC 6.0 / 144Hz DFPS、Adreno 840 KMD、UFS/音频/触控/SuperVOOC 67W | ★★★★★ | 实机验证基线 |
| **L1 同机型互补** | [`mzakamin-hub/UniXNU-iceland`](https://github.com/mzakamin-hub/UniXNU-iceland) | `a059578f5718` (`install 7.16r5e`) | `icepen` 主动手写笔、DP 48kHz 音频、扩展坞 VBUS、UFS 31-tag+WriteBooster+TRIM、GPU hang 单任务恢复、WCN7860 TWT/BA-256/WMI 恢复 | ★★★★★ | 补齐关键硬件短板与稳定性 |
| **L1 同机型用户态** | [`mzakamin-hub/iceland-gpu-userland`](https://github.com/mzakamin-hub/iceland-gpu-userland) | `eec4c5de50fc` | A840 `NativeMetal`/Turnip macOS 补丁集（`agx-mac-profile=1`/`ci-mps=0`/Mesa 补丁）、4K codesign 流水线、`userland/camera-cmio/` 双摄系统扩展 | ★★★★★ | 免自研 GPU/相机用户态 |
| **L1 同机型 UEFI** | [`KMUIPRO/uefi-iceland`](https://github.com/KMUIPRO/uefi-iceland) & [`KMUIPRO/UniXNU-iceland`](https://github.com/KMUIPRO/UniXNU-iceland) | `8af58653` / `541e8929` | `icelandPkg`、`iceland-assert-no-halt.patch`、APRIORI 排坑（去 `TzDxe`/`ScmDxeCompat`/`MailboxDxe`、前置 `SmemDxe`）、UTF-8 BOM 与 `dtb` CI 经验 | ★★★★☆ | 显著缩短 UEFI 排错周期 |
| **L1 前沿追踪** | [`zus12873/UniXNU-clustered-16k4k-pmap`](https://github.com/zus12873/UniXNU-clustered-16k4k-pmap) | `dbcd207e`（持续跟进） | 专为 SM8850P (`iceland`) 研发的 16K-on-4K Clustered PMAP | ★★★☆☆ | 长期提升 16K 生态兼容性 |
| **L1 硬件真值** | [`map220v/sm8850-mainline`](https://github.com/map220v/sm8850-mainline) & [`mzakamin-hub/iceland-linux`](https://github.com/mzakamin-hub/iceland-linux) | 最新 `main` | SM8850P / `iceland` 纯净设备树、时钟/引脚/面板/音频/传感器寄存器真值（仅取事实，不拷贝 GPL 代码） | ★★★★☆ | 省去大量逆向与试错时间 |
| **L2 上游主线** | [`UniXNU/UniXNU`](https://github.com/UniXNU/UniXNU) | `6a8a3639b16b` (PR `#355`–`#421`) | 去 DEVELOPMENT/UBSan 提速、`>8GiB` 内存压缩器、`smbfs`、关 Spotlight、`AppleKeyStoreState` keybag、`/Library/Apple` 物化、swap-in I/O 提速、`__NATIVE_RODATA` 保护 | ★★★★★ | 系统性能与稳定性全面升级 |
| **L2 上游 GPU** | [`UniXNU/NativeMetal`](https://github.com/UniXNU/NativeMetal) | `7b8620cbd28a` + Gen8 PRs | 并行 shader 编译（`#96`）、RW buffer 一致性 & A2D 旋转（`#95`）、跟进 Gen8/A8xx 解耦（`#97/#99/#104/#106`） | ★★★★☆ | 降低卡顿、花屏与维护成本 |
| **L2 上游无线** | [`UniXNU/Ath12kWifi`](https://github.com/UniXNU/Ath12kWifi) | `aa9a1b024ffb` (PR `#18/#20/#21/#23/#26`) | WCN7850/7860 **AWDL/AirDrop** 硬件通路、70× 快速扫描、MHI M3 休眠队列、WPA3-SAE | ★★★★★ | 现成 AirDrop 与休眠重连 |
| **L2 上游传感器/视频** | [`UniXNU/QcomQshSensors`](https://github.com/UniXNU/QcomQshSensors) & [`UniXNU/QcomIris`](https://github.com/UniXNU/QcomIris) | 最新 `main` | 纯内核 ADSP QSH 传感器 HID（加速度计/陀螺仪/光感/接近）；Iris VideoToolbox 多路预算与 `SurfaceRelease` 防泄漏 | ★★★★☆ | 省去传感器与视频宿主重写 |
| **L3 同 SoC 借鉴** | [`juniorWee/y700-gen5-macos`](https://github.com/juniorWee/y700-gen5-macos) | `3aedc8ae7b2a` | Apple Account（`vmm-hide`+独立序列号）、Iris VPU 4.0 全栈硬解（H.264/HEVC/VP9/AV1）、WCN7860 AirDrop、ALS 防抖、80% 充电限制、`check-pac.py`/`check-undef.py`/`check-uefi-text.py`/`to-fastboot.sh` | ★★★★★ | 攻克生态难点 + 自动化门禁 |
| **L3 同 SoC+同触控** | [`MiaM1ku/Y700-5th-Gen-macOS`](https://github.com/MiaM1ku/Y700-5th-Gen-macOS) | `0a96f5121ab3` | `tools/baldur-osk/`（Liquid Glass 虚拟键盘）、ADSP 6 轴 IMU 四向自动旋屏、`check-board-contract.py` | ★★★★☆ | 解决无键盘平板输入痛点 |
| **L4 必合质量补丁** | [`GuangYiDing/UniXNU#1`](https://github.com/GuangYiDing/UniXNU/pull/1) & [`GuangYiDing/RamBlock#1`](https://github.com/GuangYiDing/RamBlock/pull/1) | PR `#1` | 修 4K 内核 `shared_region_pager_peek` 导致 Go 程序闪退；修内置 UFS 盘被识别为外置盘 | ★★★★★ | 必合关键稳定性修复 |
| **L4 同厂平板 UX** | [`GuangYiDing/OPPO-Pad-Mini-macOS-Release`](https://github.com/GuangYiDing/OPPO-Pad-Mini-macOS-Release) | `2cae5f8ce161` | `tools/tablet/`：`OPDTouchControl`、`OPDUnlock`、`OPDInputMethod`、`OPDPenBridge`、`opd-display-rotate/scale`、`opd-colorspace` | ★★★★☆ | 同系 OPPO/一加平板交互打磨 |
| **L4 一加生态 UX** | [`yzddmr6/ErhaiStatus`](https://github.com/yzddmr6/ErhaiStatus) & [`yzddmr6/onepluspad-2pro-macos`](https://github.com/yzddmr6/onepluspad-2pro-macos) | `07e3f6b65348` / `f28ed30f854d` | `ErhaiStatus` 菜单栏监控 + JSON5 设备扩展（含快捷开关与重启回 Android）；一加键盘盖/触控板手势、VideoToolbox 硬编、防变砖安装指引 | ★★★★★ | 免写状态栏 App，极速提升观感 |
| **L4 系统细节完善** | [`TongHuaQWQ/macOS-ForUke`](https://github.com/TongHuaQWQ/macOS-ForUke) & [`stuible/disbar`](https://github.com/stuible/disbar) | 最新 `main` | `MinimalAppleSEP`（`sep=3`）与 `AKS 0xe00002c7` 改密解法、`uke-rotationsync.m`；隐藏 macOS 27.3 顶部蓝色保护覆盖指示条 | ★★★☆☆ | 补齐认证与视觉细节 |

---

## 三、六大核心优化方案

### 优化 1：上游底座升级与 4K/存储质量止血（投入最小，收益最大）
1. **迁回 `UniXNU/UniXNU` 主线**：
   - 将 [repos.env](repos.env) 中的 `UNIXNU_URL` 从 `zhangxucheng018/UniXNU`（2026-11-16）切换并锁定至 `UniXNU/UniXNU` 最新稳定提交（参考 `6a8a3639b16b`），同步更新 `GopFramebuffer`、`AppleKeyStoreState`、`ArmDTPlatform`、`DarwinBoot`、`XnuPrelink`、`Ath12kWifi`、`NativeMetal` 子模块。
   - **冲突预判与规避**：上游已合入 `arm64-aff2-mpidr-and-16cpus.patch`，迁移时需在 `UniXNU-sm8850-common/patches/xnu-12377/series` 中评估剔除会与 `osfmk/arm64/start.s` 冲突的 `native-smp-secondary.patch`（仅保留 `platform-power.patch`），并核对设备层 14 个补丁是否与上游重叠。
   - 迁移完成后，可移除针对旧提交的临时补丁 [apply-gopframebuffer-pin.sh](scripts/apply-gopframebuffer-pin.sh)（或改为版本自动判断）。
2. **强制合入 2 项 4K/UFS 质量修复**：
   - **Go 程序偶发闪退修复**（`GuangYiDing/UniXNU#1`）：在 `native-4k-shared-region-slide.patch` 的 `shared_region_pager_peek()` 中补齐 `VM_FAULT_INTERRUPTED`、`VM_FAULT_BUSY`、`VM_FAULT_MEMORY_ERROR` 传播，避免 4K 页下 Go 运行时 ~10ms `SIGURG` 异步信号打断缺页导致崩溃。
   - **内置磁盘属性修复**（`GuangYiDing/RamBlock#1`）：为 UFS 后端 `NativeRamBlock` 补齐 IOKit `Protocol Characteristics`（`Physical Interconnect` / `Internal`），避免 `/System/Volumes/Data` 被 Disk Arbitration 判为 `(external, physical)` 影响系统设置和第三方安装包校验。
3. **内核性能与内存策略调优**：
   - 直接启用上游 `PR #366`（去 `DEVELOPMENT`/`UBSan` 调试开销、`>8 GiB` 内存压缩器扩容、修 `locationd` 死锁）、`PR #403`（`native-ufs-root=1` swap-in TIER0 提速）、`PR #418`（默认禁用 Spotlight 减少后台发热与 I/O）、`PR #420`（预链接 `smbfs`）。

### 优化 2：UEFI 16GB 端到端闭环与构建自动化
1. **整合 `KMUIPRO/uefi-iceland` 实测排坑**：
   - 保留 `KMUIPRO/uefi-iceland@8af58653` 的 round 34–36 修复（移除 `TzDxe`/`ScmDxeCompat`/`MailboxDxe`，前置 `SmemDxe`/`DALSYSDxe`/`HWIODxe`，应用 `MuPatches/iceland-assert-no-halt.patch` 防止 Assert 死循环）。
   - 固化 CI/本地构建避坑项：编译前自动清理 `icelandPkg` 的 UTF-8 BOM（防 BaseTools `KeyError BASE_NAME`）；核对 `[bootimg]` 中 `dtb` 引用路径；控制 `panic_screen` 体积不超过 kernel cave 上限（`0xa30`），必要时默认关闭或精简。
2. **完善 16GB OPD2513 专属适配**：
   - 保持 [apply-uefi-16gb-memmap.sh](scripts/apply-uefi-16gb-memmap.sh) 自动将 `DXE_Heap` 恢复为 16GB 基线（`0xB00F0000`, `0x131A0000`）。
   - 新增辅助提取脚本 `scripts/extract-opd2513-uefi-inputs.sh`：从用户本机导出的 `xbl.elf`/`uefi` 和 `/sys/firmware/fdt`（或 `vendor_boot_b`）自动化提取高通 DXE 到 `checkouts/uefi-iceland/Binaries/iceland/`，并替换 16GB 实机 `oneplus-iceland.dtb`，同时在 [check-inputs.sh](scripts/check-inputs.sh) 中增加 16GB DTB 内存节点校验（防止误用 12GB DTB）。

### 优化 3：GPU 用户态双路线容错、相机扩展与视频硬解闭环
1. **GPU 用户态构建与稳定性增强**：
   - **主路线（纯 `NativeMetal`）**：跟进 `UniXNU/NativeMetal` 最新主线（`PR #95/#96` 并行编译、RW buffer 一致性、GPU A2D 旋屏）及 Gen8/A8xx PR（`#97/#99/#104/#106`），从 `mzakamin-hub/UniXNU-iceland` 移植 **GPU 单任务卡死跳过恢复** 与 **fence-deadline boost**，彻底避免单个应用 shader 异常拖死整机 `WindowServer`。
   - **备选/对照路线（`Turnip + AdrenoMetal`）**：直接复用 `mzakamin-hub/iceland-gpu-userland` 的构建定义、4K `codesign` 规则及经过实机验证的补丁（`agx-mac-profile=1`、`ci-mps=0` 避免 `iconservicesagent` 崩溃、Mesa `bo-finish-order`/`ir3-round-default`/`dsb-submit`），作为验证渲染回归（Core Image、Flutter、网页加速、截屏）的可靠对照与快速回退选项。
2. **双摄 CoreMediaIO 用户态直通**：
   - 现有 `checkouts/UniXNU-iceland/package/camera/` 仅停留在内核 `implemented` 阶段。直接复用 `mzakamin-hub/iceland-gpu-userland/userland/camera-cmio/` 对接 `IcelandCamera` 内核流（并吸收 `mzakamin-hub` 的传感器 PLL 复位与工频防闪烁曝光修复），使 QuickTime / Photo Booth / 浏览器直接可用。
3. **Iris VPU 4.0 全栈硬件视频解码**：
   - 结合 `checkouts/UniXNU-iceland/package/video/`（`KaanapaliIrisVpu.c`）、`UniXNU/QcomIris`（`VtHost.cpp` 多路会话预算与 `SurfaceRelease` 泄漏修复）与 `juniorWee/y700-gen5-macos` 的 VideoToolbox 集成方案，打通 H.264 / HEVC（8/10-bit）乃至 VP9 / AV1 硬件解码（Safari / QuickTime / Chrome 159+ 硬解）。

### 优化 4：同机型外设短板精准补齐
| 外设 | 来源仓库 | 具体优化内容 |
| :--- | :--- | :--- |
| **存储（UFS 4.1）** | `mzakamin-hub/UniXNU-iceland` | 引入 31-tag 并发队列 + flush barrier、**WriteBooster**、APFS Data 卷 **TRIM** 与 UFS host reset 重排，大幅改善大文件写入与长期使用掉速；*（`TongHuaQWQ` 的 UFSHCI MCQ 仅在确认 SM8850P Gunyah EL2 放行后再实验，默认保持 Gunyah 安全的 UTRD 路径）* |
| **主动手写笔** | `mzakamin-hub/UniXNU-iceland` + `GuangYiDing` (`OPDPenBridge`) | 移植 `NT36536` 手写笔协议（压感、倾斜、侧键，`icepen` 开关控制）发布为原生 HID Pen，并补充触控防误触与笔尖映射 |
| **USB-C DisplayPort 外接** | `mzakamin-hub/UniXNU-iceland` | 移植 **DP/HDMI 48kHz 双声道 LPCM 音频输出**、HBR3/宽屏（>2560）支持、双通道 DP + USB 3.0 共存、非供电扩展坞 VBUS 即时供电修复与拔出清理 |
| **Wi-Fi 7 与 AirDrop** | `UniXNU/Ath12kWifi` + `mzakamin-hub/UniXNU-iceland` + `juniorWee/y700-gen5-macos` | 升级 `Ath12kWifi` 至 `aa9a1b0` 启用 **WCN7860 AWDL / AirDrop**、70× 极速扫描与 MHI M3 休眠队列；吸收 `mzakamin-hub` 的 802.11ax/be TWT、BA-256、RX 批处理与 WMI hang 自动恢复 |
| **传感器与自动旋屏** | `UniXNU/QcomQshSensors` + `MiaM1ku` + `juniorWee` | 通过 ADSP QSH 栈暴露加速度计/陀螺仪与环境光传感器（ALS）；引入 `juniorWee` 的 **ALS 防抖阈值**（避免微小光强抖动触发背光渐变导致动画掉帧）与四向自动旋屏 |

### 优化 5：Apple 账号、系统认证与电源精细化调优
1. **打通 Apple Account / iCloud / App Store**：
   - 参考 `juniorWee/y700-gen5-macos` 实测结论：移除 [board.toml](checkouts/UniXNU-iceland/board.toml) `[adt.defaults.u32]` 中的 `vmm-present = 1`，采用 `vmm-hide` 策略，并编写本地脚本为每台设备生成**独立随机的设备序列号 / MLB / ROM**（严禁硬编码或提交入库）。
2. **完善密码修改与本地授权体验**：
   - 在现有 `MinimalAppleACM`（`acm=3`）基础上，提供 `AKS Code: 0xe00002c7` 改密失败的初始化处理（`dscl . -append /Users/<user> AuthenticationAuthority ";DisabledTags;SecureToken"`）；中长期按 `TongHuaQWQ/macOS-ForUke` 方案评估接入 `MinimalAppleSEP`（`sep=3` + 密码自动同步守护进程）。
3. **续航、温控与充电保护**：
   - 在现有 SCMI 调频、休眠唤醒与 SuperVOOC 67W 基础上，引入 `juniorWee/y700-gen5-macos` 的 **80% 充电上限开关**（保护长期插电使用电池健康）与可选内存频率按需调节；保持 `SuperVOOC` 电荷泵安全阈值保护与低电量模式联动。

### 优化 6：平板级生产力 UX 与防翻车工程化门禁
1. **极低成本获得高质量平板交互**：
   - **状态栏与多系统切换**：直接使用 [`yzddmr6/ErhaiStatus`](https://github.com/yzddmr6/ErhaiStatus)，在工作区新增 `configs/erhaistatus-iceland.json5` 设备配置，一行不写 Swift/ObjC 即可拥有 CPU 各簇频率、内存、网速、SuperVOOC 充电功率、自动旋屏开关、80% 充电限制、保持唤醒及**一键重启回 Android（Slot B）**。
   - **触控与虚拟键盘**：评估引入 `GuangYiDing/OPPO-Pad-Mini-macOS-Release/tools/tablet/` 中的 `OPDTouchControl`、`opd-display-rotate`/`scale`、`opd-colorspace` 与 `MiaM1ku/Y700-5th-Gen-macOS/tools/baldur-osk/`（Liquid Glass 虚拟键盘），解决脱离键盘套时的打字与手势体验。
   - **视觉净屏**：在安装后指引中推荐 [`stuible/disbar`](https://github.com/stuible/disbar)（或 `Overhush`）隐藏 macOS 27.3 顶部蓝色“系统与 App 保护覆盖”常驻指示条。
2. **构建前自动化安全门禁（防止刷出坏包/白浪费实机调试时间）**：
   - 借鉴 `juniorWee/y700-gen5-macos/tools/` 与 `MiaM1ku/Y700-5th-Gen-macOS/tools/`，在工作区 `scripts/checks/` 下建立 4 项静态预检并接入 `build-opensource.sh` / 完整打包脚本：
     1. `check-pac.py`：校验所有 Late-bound 驱动（`NativeLegacyDisplay`/`AGXAccelerator`/`IOHIDDevice`/`DWC3`/`Ethernet`）的 `arm64e` PAC diversity vtable 与目标 `26C5035r` kernelcache 100% 匹配。
     2. `check-undef.py`：预链接前扫描静态库未解析符号，拦截核心符号缺失。
     3. `check-uefi-text.py`：校验 UEFI 镜像文本段/内存布局与 16GB `DXE_Heap` 契约，避免与 `DBI_Dump`/`FD_Reserved` 冲突。
     4. `check-publishable.sh`（借鉴 `mzakamin-hub`）：Git 提交前自动拦截任何闭源固件、Apple 二进制、个人序列号与 GPL 误入。

---

## 四、分阶段推进计划与验收门禁（Phase M0 ~ M5）

| 阶段 | 周期估算 | 核心目标 | 关键验收门禁 |
| :--- | :---: | :--- | :--- |
| **Phase M0** | 1–2 天 | 上游底座升级 + 4K/磁盘关键质量补丁 + 静态门禁 | **Gate 1**：上游 `UniXNU` 补丁 0 冲突、纯开源全量编译通过、门禁脚本全绿 |
| **Phase M1** | 2–3 天 | UEFI 16GB 完整闭环 + 真机无损冷启进桌面 | **Gate 2**：`fastboot boot` 亮屏进 macOS 27.3 桌面，13.5 GiB 内存、内置盘识别正确、Go 程序压测 0 闪退 |
| **Phase M2** | 3–5 天 | GPU 用户态闭环 + Hang 恢复 + 外接 DP 音视频 | **Gate 3**：WindowServer 120/144Hz 稳定渲染、模拟 GPU timeout 自动恢复、外接 DP 画面与音频正常 |
| **Phase M3** | 3–4 天 | WCN7860 Wi-Fi 7 / AirDrop + Apple Account + 认证 | **Gate 4**：AirDrop 双向传文件成功、Apple Account 登录成功、系统设置改密与授权弹窗正常 |
| **Phase M4** | 4–5 天 | 相机 CoreMediaIO + Iris VPU 硬解 + 手写笔 + UFS 提速 | **Gate 5**：QuickTime 相机预览/录像、4K H.264/HEVC 硬解、NT36536 压感笔可用、TRIM/WriteBooster 生效 |
| **Phase M5** | 3–5 天 | 平板级 UX 收官（ErhaiStatus/虚拟键盘/旋屏）+ 续航打磨 | **Gate 6**：日常连续使用 4+ 小时无崩溃、休眠唤醒 Wi-Fi 自动重连、一键无损切回 Android |

---

### Phase M0：上游底座升级与关键质量止血（优先立刻执行）
- [x] **升级上游锁定**：新增 [`repos-upstream.env`](repos-upstream.env)（由 `repos.env` 自动加载），将 `UniXNU` 迁回 `UniXNU/UniXNU@6a8a3639b16b`、`Ath12kWifi` 升至 `aa9a1b024ffb`、`NativeMetal` 对齐 `7b8620cbd28a`（另锁 `UniXNU-sheng@7ef6081` 匹配新 ABI）。
- [x] **解决补丁冲突**：核对并移除 `UniXNU-sm8850-common` 的 `native-smp-secondary.patch`（与上游 `arm64-aff2-mpidr-and-16cpus.patch` 冲突，仅保留 `platform-power.patch`）；设备层移除重复 `iceland-wifi-association-event.patch` 并 rebase 2 个设备补丁；4 层 185 个补丁全部 `git apply` 0 冲突（见 [`docs/phase-m0-notes.md`](docs/phase-m0-notes.md)）。
- [x] **合入 2 个必合补丁**：
  - [x] 合入 `GuangYiDing/UniXNU#1`（`shared_region_pager_peek` 传播 `VM_FAULT_INTERRUPTED/BUSY`）。
  - [x] 合入 `GuangYiDing/RamBlock#1`（补充 `Protocol Characteristics` 识别内置磁盘）。
- [x] **接入基础预检**：在 `scripts/` 下落地 `check-pac.py`、`check-undef.py` 与 `check-publishable.sh`，接入 `scripts/build-opensource.sh`，并应用 Ath12kWifi/Adreno840/上游弱导入兼容修复（`scripts/apply-m0-fixes.sh`）。
- [x] **Gate 1 验收**：纯开源全量编译（UEFI 组件 + XNU 4K 内核 + `Ath12kWifi` + 全部开源静态库）通过，0 补丁冲突、0 未解析核心符号。*（`./scripts/build-opensource.sh` 退出码 0；pure open-source 模式下闭源 GPU 固件缺失时使用零长度 fallback，native-only 内核未 prelink；真机启动前需按 `check-inputs.sh` 补齐真实 GPU/触控固件，详见 [`docs/phase-m0-notes.md`](docs/phase-m0-notes.md)）*

### Phase M1：UEFI 16GB 闭环与真机无损冷启基线
- [x] **补齐 16GB UEFI 闭源输入（已在本机提取并通过 `check-inputs.sh` 9/9 门禁）**：已落地 `scripts/extract-opd2513-uefi-inputs.sh`（DXE 树按 DXE.inc 全量校验安装、UEFIExtract 解包、FDT 从 `--fdt`/`--vendor-boot`/`--adb` 提取并做 16GB 内存节点校验、GPU/触控固件拉取）；`apply-uefi-16gb-memmap.sh` 生效，`iceland-assert-no-halt.patch` 已接入 board.toml `[firmware] patches`（KMUIPRO 仓库位于 `Resources/Patches/`），并补齐 `{uefi}/Binaries/iceland` 包路径。本机已提取的真实闭源输入（GPU/触控/视频固件、DXE 树、16GB FDT、`unique_chip_id`）与验收证据见 [`docs/phase-m1-notes.md`](docs/phase-m1-notes.md) §5。
- [x] **固化构建避坑**：`scripts/checks/check-uefi-text.py` 自动剥离 icelandPkg UTF-8 BOM（实测 7 个文件带 BOM）、校验 DXE_Heap 16GB 契约与 DBI_Dump/FD_Reserved 零重叠、校验 bootimg dtb 16GB 内存节点（拒绝 12GB FDT）；`panic_screen` 因 iceland 低异常向量占用入口 cave 按 plan 允许默认关闭（改走 `iceland-early-panic-diag` UFS 日志），并修复 26C5035r 8 参 panic funnel 的覆盖检查 fixture。
- [x] **拉取 IPSW 与构建完整镜像**：本地 IPSW（macOS 27.3 `26C5035r`）、16GB FDT、Qualcomm DXE 树、真实 GPU/触控/视频/蓝牙固件、传感器 registry 与 `unique_chip_id` 均已就位（`./scripts/check-inputs.sh` 9/9 OK）；`./scripts/build-full.sh` 完成内核预链接（`kernel.macho` sha256 `22abb92e...`）、payload 与 `boot.img`（当前镜像 sha256 `9e801508...`）。期间修复内核栈对齐硬编码（`iceland-stack-align.patch`，AMFI GOT 槽 `unixnu_kernel_stack_shift` 按 4 KiB 页下 `roundup_pow2(kernel_stack_size + ptoa(3))` 动态计算为 16）并接入 macOS 27.3 蓝牙用户态（补丁版 `bluetoothd`/`BlueTool`/`QcaBTType0.dylib`）。
- [x] **Gate 2 验收**（2026-12-26 真机通过，证据归档 `inputs/gate2-evidence/`，记录见 [`docs/phase-m1-notes.md`](docs/phase-m1-notes.md) §5）：
  - 备份原厂分区后仅通过 `fastboot boot boot.img` 无损启动，正常进入 macOS 27.3 桌面，自动登录、触摸、背光与蓝牙键盘可用；
  - `sysctl hw.memsize = 14,313,046,016` 字节（约 13.33 GiB；13.5 GiB 高 DDR 窗口扣除板级 DMA 保留 128 MiB 等后为 XNU 可见值）；
  - `diskutil info /System/Volumes/Data`：Data 卷 `disk5s1` 所在物理盘为 `(internal, physical)`，`Internal=true`、`Protocol=UFS`、`Removable=false`、`Writable=true`；
  - Go 并发压测两次 3 分钟高强度运行 0 崩溃（6.1e9 次循环、1.22e9 次 cgo/shared-cache 调用、954 个子进程、累计分配约 1.95 TB，`rc=0`）；严格 ≥30 分钟长稳可作为后续稳定性复测补充；
  - 苹果菜单重启经 PSCI 稳定返回 Android Slot B（无 900E；willshutdown watchdog 10 s 后 `PE_halt_restart type=1`）；跨 3 次启动验证 Data 持久化（同 token 追加 3 段记录）；关机阶段 AMFI stack-shift panic 已修复且最后一次启动 rawdump 无 panic。

### Phase M2：GPU 用户态双路线、Hang 恢复与外接 DP 完善
- [x] **GPU 用户态产物构建**：本机已具备 `rustup/cargo 1.98.0 + rust-src`、`glslang`、`bison`、`flex 2.6.4`、Mesa 源码 pin（`85fda3b3`）与编译器归档生成能力；`./scripts/build-gpu-userland.sh --check` 与 `--route turnip --check` 均通过。运行时已实际产出并启动 `NativeAdrenoMetal.bundle`（`Contents/MacOS/NativeAdrenoMetal` + `libvulkan_freedreno.dylib` + `gpu-build.json`，4 KiB 页 ad-hoc 签名纳入 Owner TrustCache），由 `agx-mac-profile=1` / `ci-mps=0` 的 Turnip/m2v 路线在真机桌面验证。详见 [`docs/phase-m2-notes.md`](docs/phase-m2-notes.md) §2、§9。
- [x] **GPU 容错与调度**：已移植并离线通过编译门禁（真机验证见 Gate 3）：`IcelandGpuPower.cpp` 实现 warm-reset `icelandGpuRestart()` 并注册 `native_adreno_set_restart`，接入 `NativeAdrenoPublish` 500 ms hangcheck → `NativeAdrenoSubmit::recover`（upstream 已有仅跳过 guilty job、其余任务按原 fence 重放语义）；`NativeAdrenoSubmit::wait` 增加 `iceland_gpu_fence_deadline_notify` 弱钩子，DCVS 在 deadline 前 3 ms 将 GPU floor 翻倍（50 ms 窗口，受热/LPM 上限约束，`iceland-gpu-fboost=1` 默认开）。
- [x] **外接 DP 补齐**：基线已含 DPA1/2/3（CTA-861 EDID、SDP/ACR/level、ADSP 图谱与 macOS DisplayPort 音频设备，48 kHz 2ch 16-bit LPCM）；本阶段补齐 HBR3（8100 速率/serdes/ACR×3/MMCX nominal/失败回退 HBR2）、宽屏 >2560（`icedpo_4k` 默认开：LM+DMA 对 + `MERGE_3D` + `DATABUS_WIDEN`，`pclk/2`）与非供电扩展坞 VBUS `icebatt_otgfast`（仅 UCSI sink+contract 保持 veto），见 [`docs/phase-m2-notes.md`](docs/phase-m2-notes.md) 与 [`docs/phase-m2-gate3-runbook.md`](docs/phase-m2-gate3-runbook.md)。
- [ ] **Gate 3 验收**（2026-12-26 部分通过，证据与限制见 [`docs/phase-m2-notes.md`](docs/phase-m2-notes.md) §9）：
  - [x] 120Hz 桌面流畅、窗口拖动/WebGL（Safari `Gate3-WebGL.html`）无花屏：`vsync=120` + GOP GPU presenter 路径，`[fb] vsync=(hz=120 +600/5s drop=0)`；
  - [x] GPU 异常恢复不拖死桌面：`gpu-hang-test` 故意死循环 compute 后进程退出 0，桌面继续响应并可正常重启（rawdump 在测试时刻出现 GPU 计数重置后继续渲染；`[adreno recovery]`/`hang restart` IOLog 尚未写入 rawdump，待补直证）；
  - [ ] 120/144Hz **UBWC 6.0 零拷贝直扫**（`dpu-direct=1` + `dpu-ubwc-ws=1`）当前与 macOS GUI 会话不兼容：启动卡 40%，`gui/501` 未建立、WindowServer 未打开 GPU（`opens=2 opener=kernel_task`）；已通过 v2/v3 A/B 隔离为直扫路径自身问题，待修；
  - [ ] USB-C 外接 DP 双屏 / HBR3 与宽屏 / DP 48 kHz LPCM 音频 / 非供电扩展坞 VBUS：本机暂无 DP Alt Mode 显示器/扩展坞硬件，未实测；工作镜像暂未启用 `icedp_*` 参数；
  - [x] 回归：触控/背光/蓝牙键盘/Data 持久化/苹果菜单 PSCI 重启回 Android `_b` 正常。

### Phase M3：Wi-Fi 7 / AirDrop、Apple 账号与系统安全认证
- [x] **无线增强**：基于 pinned `Ath12kWifi@aa9a1b0`（70× 快速扫描补丁、主线 cfg80211/mac80211 的 HE/EHT、block-ack/TWT 路径）与 `UniXNU-sheng@7ef6081` 的 `WifiAwdl.cpp` + `ShengEthernet.cpp` awdl0 支持，开机参数 `awdl=1` 发布 `awdl0`（`IO80211P2PInterface` / `AirLink` / `IFEF_AWDL` / IOUC 共享事件环）；RX 批处理上限 64→128 帧并接入 RX/TX 硬件校验和卸载（`NW_CSUM_*` → `nw_wifi_tx_packet_ex`）；`IcelandWifiRuntime.cpp` 新增 `icewifi_recover` 板级恢复（2 分钟内 3 次 RX 停滞 → `nw_wifi_power` radio power-cycle，等价 mzakamin WMI-hang 兜底）。见 [`docs/phase-m3-notes.md`](docs/phase-m3-notes.md) §2。
- [x] **Apple Account 适配**：`board.toml` 保留 `/defaults/vmm-present=1`（AMFI 免等待 ApplePMGR/SEP）并新增 22 进程、249 字节（≤255）的 `vmm-hide=...` boot-arg（上游 `macos-vmm-present-proc-filter.patch` 已接线）；`[adt.root.string]` 新增 `serial-number`/`mlb-serial-number` 随机身份占位符与 `model-number`/`regulatory-model-number`/`region-info`，由 [`scripts/board-identity.sh`](scripts/board-identity.sh) 从 gitignored `local/identity` 在构建期注入并自动恢复占位符；随机 6 字节 ROM 仅保留在 `local/identity`（待后续 CHRP NVRAM bank 注入，不再输出无效 ASCII `/rom`）。
- [x] **认证与改密修复**：`scripts/make-macos-data-seed.py` 为初始管理员记录写入 `;DisabledTags;SecureToken` 并安装每次开机幂等扫描的 LaunchDaemon（`/private/var/iceland/firstinit.sh`，对所有 `uid>=501` 本地用户执行 `dscl . -append ... AuthenticationAuthority ';DisabledTags;SecureToken'`，解决 `AKS 0xe00002c7`）；按 `macOS-ForUke` 结论评估 `MinimalAppleSEP`（`sep=3` 需配套改密同步守护且缺 FairPlay/BAA 证书），默认保持 `acm=3`、`sep` 关闭。
- [ ] **Gate 4 验收**（真机待执行）：Wi-Fi 7 稳定高速联网、与 iPhone/Mac 双向 AirDrop 传文件成功、Apple Account 登录与基础 iCloud 同步通过、系统设置密码修改与授权正常。按 [`docs/phase-m3-gate4-runbook.md`](docs/phase-m3-gate4-runbook.md) 验证。

### Phase M4：相机、视频硬解、手写笔与 UFS 高阶特性
- [x] **相机端到端**：新增 `scripts/build-camera-userland.sh` 从 pinned `iceland-gpu-userland` 构建并签名 `IcelandCameraHost.app`（CoreMediaIO 扩展）+ probe，可打 NGPUADD2；内核 `IcelandCamera` 服务（`icecam=5` 选择子 0..4）及 PLL 复位 / 防闪烁曝光修复接线（详见 [`docs/phase-m4-notes.md`](docs/phase-m4-notes.md) §2）。
- [x] **视频硬解闭环**：`KaanapaliIrisVpu.c` + QcomIris `VtHost`/`VtParavirt` 编译；`VtHost` 多路预算与 `SurfaceRelease` 防泄漏纳入 M4 门禁；新增 `scripts/stage-video-firmware.py` 将本机 `inputs/video-fw/vpu40_2v.mbn` 放入 boot add-on（`/private/var/ngpu/firmware/`），`check-inputs.sh` 新增固件校验。
- [x] **主动手写笔**：`IcelandNvtProtocol` 扩展 80 字节报告，`IcelandTouchProbe` 解析 NT36536 笔块（`icepen`/`icepen_palm` 压感/倾斜/双键/防误触），ShengHidInput 新增 Digitizer/Pen HID 设备（`Iceland Stylus`）。
- [x] **UFS 性能优化**：新增 `patches/m4/iceland-ufs-advanced.patch` 实现 WriteBooster、SCSI UNMAP TRIM（`IcelandUfsWindow::doUnmap`）、host reset 重发与 31-tag 批量队列（4 MiB 32-bit DMA arena，回退旧 128 KiB 顺序路径）。
- [ ] **Gate 5 验收**：Photo Booth/QuickTime 双摄取流正常、Safari 4K 视频硬解低 CPU 占用、手写笔压感书写流畅、UFS 顺序与随机读写显著提速且断电/重启数据零损坏。（按 [`docs/phase-m4-gate5-runbook.md`](docs/phase-m4-gate5-runbook.md) 真机执行）

### Phase M5：平板级 UX 收官、续航调优与长期演进
- [x] **状态栏与多系统切换**：已新增 [`configs/erhaistatus-iceland.json5`](configs/erhaistatus-iceland.json5)、[`scripts/stage-m5-ux.sh`](scripts/stage-m5-ux.sh) 与 [`repos-m5.env`](repos-m5.env)（`ErhaiStatus@07e3f6b65348` 源码构建，4 KiB 签名并纳入 Owner TrustCache），由 `IcelandTelemetry` 发布 CPU 簇频率/温度、GPU、SuperVOOC/`PowerTelemetryData`、自动旋屏与 80% 充电开关，`IcelandBootMailbox` 提供 Android Slot B 一键重启；默认 boot-arg `als=2`。见 [`docs/phase-m5-notes.md`](docs/phase-m5-notes.md) §2–§3。
- [x] **触控、虚拟键盘与自动旋屏**：已接入 pinned `QcomQshSensors`/`UniXNU-sheng` QSH ALS、`IcelandOrientation` 加速度计方向客户端、`juniorWee` 风格 `als-calm` 防抖（默认 40%，1500/3000 ms）与 [`tools/iceland-rotated/`](tools/iceland-rotated) 自动旋屏/触控旋转；`baldur-osk`/`OPDTouchControl`/`disbar` 作为可选 UX 组件在 runbook 记录评估，不默认打包。
- [ ] **电源与休眠打磨**：内核侧已实现 80% 充电上限（55..100 有效、2% 滞回、SuperVOOC taper/退出）、ALS 显示/手动通知与休眠唤醒恢复钩子；真机停充/休眠唤醒 Wi-Fi/BT/触控/背光与 67W 温控曲线待 Gate 6 验证。
- [ ] **长期追踪项**：持续跟进 [`zus12873/UniXNU-clustered-16k4k-pmap`](https://github.com/zus12873/UniXNU-clustered-16k4k-pmap) 与 `UniXNU/NativeMetal` Gen8 主线合入进度，逐步降低板级维护分叉。
- [ ] **Gate 6 验收**：离线连续主力使用 4+ 小时（办公/浏览/视频/蓝牙外设/休眠唤醒）无 Panic、无驱动死锁，双系统切换 100% 可靠；按 [`docs/phase-m5-gate6-runbook.md`](docs/phase-m5-gate6-runbook.md) 执行。

---

## 五、关键风险与规避策略

| 风险项 | 触发原因 | 规避与兜底措施 |
| :--- | :--- | :--- |
| **迁回 `UniXNU/UniXNU` 主线引发补丁或 ABI 漂移** | 上游 12 月改动较大（`start.s`、`__NATIVE_RODATA`、`XnuPrelink`） | 先在独立分支/独立 `repos-upstream.env` 试编，借助 `check-pac.py` 与 `check-undef.py` 在真机启动前 100% 拦截不匹配 |
| **误用 12GB UEFI 内存表导致 16GB 实机卡死或踩内存** | `KMUIPRO/uefi-iceland` 默认按 12GB 机型配置 `DXE_Heap` 与 `oneplus-iceland.dtb` | 每次构建强制执行 [apply-uefi-16gb-memmap.sh](scripts/apply-uefi-16gb-memmap.sh)，并在 [check-inputs.sh](scripts/check-inputs.sh) 增加 16GB DTB 校验 |
| **OnePlus XBL 900E 崩溃** | Gunyah WDT 或不当异常向量触发高通 900E | 严格保留 `OPD2513_ENABLE_GUNYAH_WDT=0` 与 PSCI `SYSTEM_RESET`（`0x84000009`）自动回退 Android `_b` |
| **Gunyah EL2 陷入异常（SMMU / UFS MCQ）** | SM8850P EL2 禁止直写 `apps-smmu@15000000` 全局寄存器 | 所有新增驱动（UFS/DP/Wi-Fi/Video/Camera）复用 `IcelandSmmuBypass.h` 约束，高阶队列（如 MCQ）默认置于 boot-arg 开关后灰度验证 |
| **GPU 路线分叉维护负担** | `NativeMetal` Gen8 尚在快速演进，同时存在 `Turnip+AdrenoMetal` 路线 | 保持 KMD（`AGXAccelerator`）接口稳定，用户态通过 boot add-on 隔离，实现 `NativeMetal` 与 `Turnip` 零风险热切换对照 |
| **提交闭源/敏感文件污染仓库** | 闭源 DXE、GPU/触控固件、Apple IPSW/序列号误提交 | 强制启用 `check-publishable.sh` 与现有 `.gitignore` 规则，所有本地闭源与个人标识严格限定在 `inputs/` 与未跟踪目录 |
