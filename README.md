# UniXNU-iceland 16GB+512GB Build Workspace

一加平板 3 Pro（**OnePlus Pad 3 Pro, `OPD2513` / `OP6547L1`, 16GB+512GB, SM8850P**）原生运行 **macOS 27.3 (`26C5035r`, `arm64e`)** 的可复现构建工作区与修复脚本集。

> **严格零二进制规范**：本仓库**仅包含构建脚本、版本锁定清单、配置与文档**。不包含任何闭源固件、Apple IPSW/DMG/AEA、编译中间产物（`.o`/`.a`/`.efi`/`.macho`）或克隆源码。

---

## 关联仓库清单（已锁定实测可用提交）

由于原作者 `zhangxucheng018` 的私有 `UniXNU-sm8850-common` 与 `uefi-iceland` 未公开，本工作区整合了上游及社区重建仓库（精确提交见 [`repos.env`](repos.env)）：

| 组件 | 仓库 | 说明 |
| --- | --- | --- |
| 主构建系统 | [`UniXNU/UniXNU`](https://github.com/UniXNU/UniXNU) | **Phase M0 上游主线** `6a8a3639b16b`（[`repos-upstream.env`](repos-upstream.env)），含去 DEVELOPMENT/UBSan、>8GiB 压缩器、smbfs 等；`UniXNU-iceland` 设备树与 14 个补丁保持 `ed9dc17c` |
| 设备仓（16GB+512GB） | [`zhangxucheng018/UniXNU-iceland`](https://github.com/zhangxucheng018/UniXNU-iceland) | OPD2513 16GB+512GB 设备树、14 个 XNU 补丁与板级驱动 |
| 共享高通外设驱动 | [`UniXNU/UniXNU-sheng`](https://github.com/UniXNU/UniXNU-sheng) | 触控/音频/蓝牙/Wi-Fi 共享源码与 `build-ath12k-wifi.py`（M0 锁定 `7ef6081`） |
| Wi-Fi 驱动 | [`UniXNU/Ath12kWifi`](https://github.com/UniXNU/Ath12kWifi) | M0 锁定 `aa9a1b024ffb`（WCN7860 AWDL/AirDrop、70× 扫描、MHI M3 休眠，128 arm64e 对象） |
| GPU 用户态 | [`UniXNU/NativeMetal`](https://github.com/UniXNU/NativeMetal) | M0 对齐 `7b8620cbd28a`（并行 shader 编译、RW buffer 一致性、A2D 旋转） |
| SM8850P SoC 公共仓 | [`KMUIPRO/UniXNU-sm8850-common`](https://github.com/KMUIPRO/UniXNU-sm8850-common) | 社区重建 SM8850P Feed（含 `sm8850.dtsi` 与 2 个 SoC 补丁） |
| UEFI 固件仓 | [`KMUIPRO/uefi-iceland`](https://github.com/KMUIPRO/uefi-iceland) | 社区重建 Mu-Silicium `icelandPkg`（16GB 需按 [`docs/uefi-16gb-notes.md`](docs/uefi-16gb-notes.md) 调整） |

---

## 已实测通过的纯开源编译结果

实测宿主机：**Apple Silicon Mac, macOS 15.7.3, Xcode 26.3 (`iPhoneOS26.2.sdk` / `MacOSX.sdk`), Homebrew Python 3.14.2**。

| 验证环节 | 状态 | 结果 |
| --- | --- | --- |
| `defconfig` / `status` / `porting-record` | ✅ 通过 | 4 层配置全部命中，13 项 porting 校验通过 |
| `./unixnu fetch` & `./unixnu tree` | ✅ 通过 | 上游 XNU / corecrypto / libpthread / Mu_Basecore 组装完成 |
| **4 层共 143 个 XNU 补丁** | ✅ **143/143 全通过** | `git apply` 0 冲突 |
| 设备树 `iceland.dts` (`dtc`) | ✅ 通过 | 直接编译生成 DTB |
| UEFI 引导组件 (`./unixnu build package`) | ✅ 通过（22s） | 生成 `UniXNU.efi`、`UniXNUDxe.efi`、`UniXNURamDiskDxe.efi` 等 6 个 EFI |
| XNU 12377 内核源码 + 10 个开源静态库 | ✅ 通过 | 编译完内核全部目标文件、`corecrypto`、`ArmDTPlatform`、`ArmCpu`、`SoftwareAES`、`libpthread`、`RamBlock`、`AppleKeyStoreState`、**`libIcelandSourceStorage.a`（UFS 4.1）** |
| Wi-Fi 7 驱动 (`Ath12kWifi`) | ✅ 通过（39s） | 通过清华 TUNA 镜像 + FreeBSD 锁定提交编出全部 **125 个 `.o`** |
| 显示 / DPU / 以太网 / KeyStore 驱动 | ✅ 开源部分全过 | 编出 22 个 `.o`，精确停在闭源触控固件 `FW_NT36536_HUAXING.img` 检查点 |

---

## 本工作区已内置的 3 处实测修复

1. **Xcode 26.3 Clang 选项兼容**：`UniXNU/scripts/build-arm-driver.py` 使用了 Xcode 26.6+ 的 `-Wno-unnecessary-virtual-specifier`，脚本已自动注入 `CCC_OVERRIDE_OPTIONS="# +-Wno-unknown-warning-option"`。
2. **`GopFramebuffer` 缺 `NativeLatchSchedule.h`**：`zhangxucheng018/UniXNU` 锁定的 `GopFramebuffer` 旧提交缺该头文件，脚本自动将其切至上游 `UniXNU/GopFramebuffer` 的 `53f49cd`。
3. **`Ath12kWifi` 国内加速与 FreeBSD 锁版本**：`scripts/build-ath12k-tuna.sh` 通过 Git `insteadOf` 自动将 `git.kernel.org` 重定向到清华 TUNA `linux-stable.git` 镜像，并将 `deps/freebsd` 锁定至 `95719d8a895bf8170851e9844d9b4092b1d2b6fe`。

## Phase M0：上游升级、质量止血与静态门禁

详见 [`docs/phase-m0-notes.md`](docs/phase-m0-notes.md)：

- **上游锁定**：[`repos-upstream.env`](repos-upstream.env) 锁定 `UniXNU@6a8a3639`、`Ath12kWifi@aa9a1b02`、`NativeMetal@7b8620cb`、`UniXNU-sheng@7ef6081`；`setup-workspace.sh` 强制检出。
- **补丁 0 冲突**：SoC 层仅保留 `platform-power.patch`；设备层移除与上游重复的 `iceland-wifi-association-event.patch`，rebase `iceland-4k-39bit-va.patch`、`iceland-arm64e-ptmf-workloop.patch`；四层共 **185/185** 补丁通过。
- **质量修复**：已合入 `GuangYiDing/UniXNU#1`（4K `shared_region_pager_peek` fault 传播）与 `GuangYiDing/RamBlock#1`（UFS/Internal `Protocol Characteristics`）；附带 Ath12kWifi 新 ABI、arm64e 目标、Adreno C `-mkernel` PAC、上游弱导入钩子兼容修复；全部由 `scripts/apply-m0-fixes.sh` 幂等应用。
- **预检门禁**：`scripts/check-pac.py`、`scripts/check-undef.py`、`scripts/check-publishable.sh` 已接入 `scripts/build-opensource.sh`，Gate 1 纯开源全量编译已通过（退出码 0，0 补丁冲突、0 未解析核心符号，产出 native-only 内核）。
- **固件输入提示**：当前工作区 `inputs/gpu-fw/` 与 `inputs/touch-fw/` 为 256B/4096B 占位文件；`build-opensource.sh` 的 pure open-source 门禁模式会在 GPU 固件缺失/不匹配时生成零长度 fallback 并告警（严格 `unixnu build kernel` 仍强制 SHA-256 校验），因此其产物**不可用于真机启动**。进入 Phase M1 前需从本机 OPD2513 补齐真实固件并通过 `check-inputs.sh`。

---

## 快速开始（macOS）

### 1. 安装依赖工具
```sh
brew install python llvm lld cmake ninja dtc mtools
```
（需提前安装 Xcode 及 Command Line Tools。）

### 2. 初始化工作区与拉取源码
```sh
./scripts/setup-workspace.sh
```

### 3. 编译 `Ath12kWifi` 与全部纯开源部分
```sh
./scripts/build-ath12k-tuna.sh
./scripts/build-opensource.sh
```

### 4. 补齐原厂闭源输入并继续完整编译
从你自己的 **OPD2513（16GB+512GB）** 平板提取闭源固件放入 `inputs/`（详情见 `checkouts/UniXNU-iceland/proprietary-files.txt`），并运行自检：
```sh
./scripts/check-inputs.sh
```
必需闭源输入：
- **GPU 固件**（`inputs/gpu-fw/`，强校验 SHA-256）：`gen80200_{gmu.bin,sqe.fw,aqe.fw,zap.mbn}`（来自原厂 `vendor:/firmware/`）
- **触控固件**（`inputs/touch-fw/`）：`FW_NT36536_HUAXING.img`（来自原厂 `odm:/firmware/tp/25926/`）
- **UEFI 高通 DXE & 16GB 适配**：见 [`docs/uefi-16gb-notes.md`](docs/uefi-16gb-notes.md)
- **Apple macOS 27.3 (`26C5035r`) IPSW**：在 `checkouts/UniXNU` 中配置 `unixnu.local.toml` 后执行 `./unixnu ipsw fetch`

---

## 风险提示

本项目涉及解锁 Bootloader、修改 UFS GPT 分区表以及刷写实验性 UEFI/XNU 引导镜像，存在清空全机数据甚至变砖（高通 `900E`/`9008`）的风险。操作前务必完整备份原厂分区（尤其是 `boot_a`/`boot_b`、`vendor_boot` 与 GPT），并优先使用 `fastboot boot` 临时内存启动测试。


## Phase M2：GPU 用户态、Hang 恢复与外接 DP

详见 [`docs/phase-m2-notes.md`](docs/phase-m2-notes.md) 与 [`docs/phase-m2-gate3-runbook.md`](docs/phase-m2-gate3-runbook.md)：

- **GPU 用户态构建**：新增 [`repos-m2.env`](repos-m2.env) 锁定 `mzakamin-hub/iceland-gpu-userland@eec4c5de`，[`scripts/build-gpu-userland.sh`](scripts/build-gpu-userland.sh) 支持 `--route native`（UniXNU/NativeMetal 主路线）与 `--route turnip`（Mesa/metal2vulkan/AdrenoMetal，4 KiB 页签名，可选 `--addon` 打包）；`patches/m2/gpu-userland/` 含 rebase 到 AdrenoMetal `a28c12e` 的 `agx-mac-profile=1`/`agx-mac-fetch=0` 补丁。当前宿主缺 rustup 1.98.0 与 Mesa 编译器静态库，bundle 待项目机产出。
- **GPU 恢复/调度**：`scripts/apply-m2-fixes.sh` 幂等应用内核补丁：`IcelandGpuPower.cpp` 注册 `icelandGpuRestart()` 到 `NativeAdrenoPublish` hangcheck（warm reset + CP re-init，仅跳过挂死任务并重放后续任务），`NativeAdrenoSubmit::wait` 接入 fence-deadline boost（`iceland-gpu-fboost=1`）。
- **外接 DP**：补齐 HBR3（`icedp_hbr3=1`）、>2560 宽模式（`icedpo_4k=1`，LM/DMA 对 + MERGE_3D + wide bus）与非供电扩展坞 VBUS（`icebatt_otgfast=1`）；DP 48 kHz LPCM 音频（DPA1/2/3）基线已具备。
- **验证**：`./scripts/build-opensource.sh` 退出码 0（M2 改动参与编译/链接），`check-pac.py` / `check-undef.py` / `check-publishable.sh --all`（89 files）全绿；Gate 3 真机验收待 GPU 用户态 bundle 与真实固件 boot.img。

---

## Phase M3：Wi-Fi 7 / AirDrop、Apple Account 与系统安全认证

详见 [`docs/phase-m3-notes.md`](docs/phase-m3-notes.md) 与 [`docs/phase-m3-gate4-runbook.md`](docs/phase-m3-gate4-runbook.md)：

- **无线增强**：[`repos-m3.env`](repos-m3.env) 锁定 Apple Account/AirDrop/AKS 参考来源；[`scripts/apply-m3-fixes.sh`](scripts/apply-m3-fixes.sh) 幂等应用 [`patches/m3/`](patches/m3) 7 份补丁：`ShengEthernet.cpp` 升级为 pinned sheng 的 awdl0 实现（`IO80211P2PInterface`/`AirLink`/`IFEF_AWDL`/IOUC 事件环），`build_wifi.py` 编译 pinned sheng 的 `WifiAwdl.cpp`，`IcelandWifiNet.cpp` 接入 AWDL 电源同步、128 帧 RX 批处理与 RX/TX 硬件校验和卸载，`IcelandWifiRuntime.cpp` 启动 `awdl0` 并新增 `icewifi_recover` 板级 stall 恢复（radio power-cycle）。Ath12kWifi `aa9a1b0` 已含 70× 快速扫描与 HE/EHT/block-ack/TWT 路径。
- **Apple Account 与身份**：`board.toml` 保留 `vmm-present=1` 并新增 22 个进程（249 字节）的 `vmm-hide=...` boot-arg；`[adt.root.string]` 保留非个人占位符，[`scripts/board-identity.sh`](scripts/board-identity.sh) 首次构建生成 0600 `local/identity`（随机序列号/MLB/6 字节 ROM），构建期注入 serial/MLB 并退出自动恢复（ROM 仅留存待后续 CHRP NVRAM bank）；`check-publishable.sh`（新增 `local/` 前缀封禁）与 `check-m3-config.py` 防止真实身份入库。
- **改密修复**：[`patches/m3/unixnu-firstinit-securetoken.patch`](patches/m3/unixnu-firstinit-securetoken.patch) 让 Data seed 的初始管理员直接带 `;DisabledTags;SecureToken`，并安装每次开机幂等扫描的 LaunchDaemon 对所有本地管理员执行 `dscl . -append`（解决 `AKS 0xe00002c7`，覆盖后续新建账号且失败下次开机自愈）；`MinimalAppleSEP`（`sep=3`）已评估但不默认启用。
- **验证**：`scripts/checks/check-m3-config.py` 源码阶段与 `--require-ath12k-out` 后置门禁均 PASS；`./scripts/apply-m3-fixes.sh` 幂等；`./scripts/build-opensource.sh` 全量纯开源编译与 PAC/undef/publishable 门禁通过；`test_seed_account.py` 6/6 通过（详见 `docs/phase-m3-notes.md` §6/§8）。Gate 4 真机验收按 runbook 执行。

---

## Phase M4：相机、视频硬解、手写笔与 UFS 4.1 高阶特性

详见 [`docs/phase-m4-notes.md`](docs/phase-m4-notes.md) 与 [`docs/phase-m4-gate5-runbook.md`](docs/phase-m4-gate5-runbook.md)：

- **相机端到端**：[`scripts/build-camera-userland.sh`](scripts/build-camera-userland.sh) 从 pinned `iceland-gpu-userland@eec4c5de` 构建并 ad-hoc 签名的 `IcelandCameraHost.app`（内置 `org.iceland.camera.extension` CoreMediaIO 系统扩展）与 `iceland-camera-probe`，可打成 NGPUADD2；`board.toml` `firmware_tools` 通过 `scripts/stage-camera-userland.py` 自动并入主 boot add-on 的 `/private/var/ngpu/firmware/bin/` 并把 3 个 CDHash 加入 owner trust，`--merge-runtime` 支持手工合并已有 runtime addon/trust；内核 `IcelandCamera.cpp` 服务（`icecam=5`，选择子 0..4）与 `IcelandCameraStream.h` 的 `icecam_pllreset`/`icecam_band` 防闪烁曝光修复已接线。
- **视频硬解**：`icevideo=1` 下 `KaanapaliIrisVpu.c` + QcomIris `VtHost`/`VtParavirt` 已编译；`VtHost` 的多路会话预算（`Soft/HardDeviceSessions`、`sessionLimits`）与 `SurfaceRelease`/`giveSurfacesBack` 防泄漏纳入门禁；`board.toml [payload.runtime].firmware_tools` 通过 `scripts/stage-video-firmware.py` 将本机 `inputs/video-fw/vpu40_2v.mbn`（闭源，不入库）落到 `/private/var/ngpu/firmware/`，`check-inputs.sh` 新增固件校验。
- **主动手写笔**：`IcelandNvtProtocol` 读取 80 字节报告并解析 NT36536 笔块（压感/倾斜/双键/悬停，`icepen=1`，`icepen_palm=1` 300 ms 防误触）；`ShengHidInput/NativeHidInput.cpp` 新增 Digitizer/Pen (0x0D/0x02) 9 字节 HID 设备（`Iceland Stylus`）。
- **UFS 4.1 高阶**：新增 XNU 补丁 `patches/m4/iceland-ufs-advanced.patch` 实现 `native-ufs-wb=1` WriteBooster 查询/SET FLAG、`iceufs_trim=1` SCSI UNMAP（`IcelandUfsWindow::doUnmap` 转发并发布 `IOStorageFeatures/Unmap`）、`iceufs_reset=1` 分级恢复（UTRLCLR/TUR → HCE+DME_LINKSTARTUP）、`iceufs_q31=1` 31-tag 批量队列（唯一 Task Tag 0..30、868 扇区分波、4 MiB 32-bit DMA arena + D-cache 清洗，失败回退 128 KiB 顺序路径）。
- **验证**：`./scripts/apply-m4-fixes.sh` 幂等，`check-m4-config.py` PASS（102 项，系统 `/usr/bin/python3` 兼容），`./scripts/build-opensource.sh` 退出码 0（内核 sha256 `e8ebb241...`，PAC/undef 全绿），`./scripts/build-camera-userland.sh --addon/--merge-runtime` 产出签名应用与合并后的 addon/owner trust，`check-publishable.sh --all` 通过。Gate 5 真机验收按 runbook 执行。

---

## Phase M5：ErhaiStatus、QSH 传感器/ALS、自动旋屏与续航打磨

详见 [`docs/phase-m5-notes.md`](docs/phase-m5-notes.md) 与 [`docs/phase-m5-gate6-runbook.md`](docs/phase-m5-gate6-runbook.md)：

- **ErhaiStatus 与遥测**：新增 [`configs/erhaistatus-iceland.json5`](configs/erhaistatus-iceland.json5)、[`scripts/stage-m5-ux.sh`](scripts/stage-m5-ux.sh) 与 pinned [`repos-m5.env`](repos-m5.env)（`ErhaiStatus@07e3f6b65348` 源码构建，4 KiB 签名并纳入 Owner TrustCache）；`IcelandTelemetry` 发布 CPU 簇频率/上限/温度、GPU 频率/上限/温度、机身温度、SuperVOOC 功率与 `PowerTelemetryData`/`AdapterDetails Description`，`IcelandBootMailbox` 提供 `have-android`/`request-next`/`pending-next` 一键重启回 Android Slot B。
- **80% 充电上限**：`IcelandBatteryProbe` 新增 `gChargeLimitPct`（0 关闭，55..100 有效，boot-arg `charge-limit=`）、2% 滞回保持与 `ChargeLimit`/`BaldurHoldCharge` 属性；`IcelandSuperVooc` 在上限处 taper/退出电荷泵；ErhaiStatus `iokit-level` 开关写 `charge-limit-request`/`charge-limit-percent`。
- **QSH 传感器/ALS 与方向**：`build_sensors.py` 编入 QcomQrtr/ShengQrtr/ShengAls/ShengTftp/ShengFastRpc/ShengAlsHidService（26C5035r ABI fixture）与 `IcelandOrientation.c`；`als=2` 默认开启，ALS HID 增加 juniorWee 风格 `als-calm` 防抖（默认 40%，1500/3000 ms）；ADSP 启动前调用 `sheng_qrtr_start`，`IcelandHidProbe` 启动 `ShengAlsHidService`，`IcelandBacklight` 联动 ALS 显示/手动通知；`IcelandOrientation` 以独立 QRTR port 0x4002 请求 25 Hz 加速度计并运行 250 ms 保持整数方向状态机。
- **自动旋屏与触控旋转**：新增 [`tools/iceland-rotated/`](tools/iceland-rotated)（MonitorPanel `MPDisplay -setOrientation:` + `CGDisplayRotation` 回读、`iceland-rotate=0..3` 默认 3、锁定读取 `org.iceland.rotated/Locked`）；`IcelandTouchProbe` 增加 90/180/270 手指与笔坐标旋转，`ShengHidInput/NativeHidInput.cpp` 在竖屏时交换 HID X/Y 量程（30480/20320 ↔ 20320/30480）。
- **验证**：`apply-m5-fixes.sh` 幂等应用 4 份补丁并复制 ABI fixture；`check-m5-config.py`、`check-pac.py`（含 326 槽 `IOHIDEventService` vtable）、`check-undef.py`、`build-opensource.sh` 与 `check-publishable.sh --all` 全绿；Gate 6 真机验收（ErhaiStatus/自动旋屏/ALS/80% 充电/休眠/4h 稳定性/Android 回切）按 runbook 执行。

---

## iPadOS 27.0.1（`24A446`）移植（并行线，严格零二进制）

完整计划见 [`PLAN.md`](PLAN.md)，宿主机验证报告见 [`docs/phase1-ipados27-verification.md`](docs/phase1-ipados27-verification.md)：

- **工作区隔离**：iPadOS 工作在 `checkouts-ipados27/` 与 `device-ipados27/`（board/defconfig/patches/package/scripts overlay），不触碰 macOS `checkouts/`；入口 `./scripts/setup-workspace-ipados27.sh` 与 `./scripts/build-opensource-ipados27.sh`。
- **Phase 1（Gate 1.1–1.3 宿主机通过）**：`arm64e` + 4 KiB 页、113 补丁 0 冲突；archives 01–12 零 undefined-symbol 块；预链接内核 98,025,472 B MH_FILESET（sha `5f47c53f...`）；`check-pac.py`（24A446 适配）/`check-undef.py` 全绿。Gate 1.4/1.5（fastboot 冷启 / 用户态桌面）需真机。
- **Phase 2（多点触控 + 物理按键，Gate 2/2.1 宿主机通过）**：调研与决策固化（PLAN.md §5.5、[`.todo-phase2.md`](.todo-phase2.md)）；`build-iceland-touch-24A446.py` 重写并独立实跑（10 对象、固件载荷 4016 B、`__ZTV14NativeHidInput` 207 槽绑定）；Gate 2 全量构建通过（kernel.macho 25,145,944 B，sha `6ae64036...`，0 undefined；四个 inert power-hook 强 stub 解决 `weak_import` 不自动解析）；Gate 2.1 全绿（check-pac 586 槽 + 0 untyped PAC、check-undef 0 missing）。真机关卡 2.2/2.3 依赖 1.4/1.5。
- **Phase 3（Adreno 840 KMD + DPU 直扫/背光，文件级门禁全绿）**：步骤 1–4 完成——`CONFIG_XNU_NATIVE_ADRENO=y`、board components/archives/kernel_args 接线、adreno 脚本重绑 `IOAcceleratorES`（168 槽 ABI、5 强 stub、`-mkernel` PAC 修复）、显示/触控脚本 DpuDirect+背光接线、XNU 沙盒/时序补丁核实无需移植（zzzz 覆盖 fuxi hunk）。构建 #5 通过（kernel.macho sha `a02bcc3d...`，untyped PAC 206→10 且余 10 与 macOS 参考内核逐符号一致=上游有意）；check-undef exit 0、check-pac 168/168 AGXAccelerator 槽 exit 0。GPU 固件为 256B 占位（`ICELAND_GPU_FW_OPTIONAL=1` 零长 fallback，探针惰性）；Gate 3.1–3.4 与 §6.3 Metal 路线 A/B 决策待真机（PLAN.md §6.6）。真机轮准备已就绪：[`scripts/pull-ipados27-firmware.sh`](scripts/pull-ipados27-firmware.sh)（固件拉取 + SHA 门禁）与 [`docs/ipados27-gate-runbook.md`](docs/ipados27-gate-runbook.md)（Gate 1.4–3.4 验收手册）。
- **固件与 ABI 数据**：一律 Git 外（`inputs/`、`*.img` 已 ignore）；触控固件当前为 4096 B 全零占位，真实 `FW_NT36536_HUAXING.img` 待真机就绪后从设备 `odm:/firmware/tp/25926/` 拉取。
