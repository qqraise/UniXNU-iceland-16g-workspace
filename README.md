# UniXNU-iceland 16GB+512GB Build Workspace

一加平板 3 Pro（**OnePlus Pad 3 Pro, `OPD2513` / `OP6547L1`, 16GB+512GB, SM8850P**）原生运行 **macOS 27.3 (`26C5035r`, `arm64e`)** 的可复现构建工作区与修复脚本集。

> **严格零二进制规范**：本仓库**仅包含构建脚本、版本锁定清单、配置与文档**。不包含任何闭源固件、Apple IPSW/DMG/AEA、编译中间产物（`.o`/`.a`/`.efi`/`.macho`）或克隆源码。

---

## 关联仓库清单（已锁定实测可用提交）

由于原作者 `zhangxucheng018` 的私有 `UniXNU-sm8850-common` 与 `uefi-iceland` 未公开，本工作区整合了上游及社区重建仓库（精确提交见 [`repos.env`](repos.env)）：

| 组件 | 仓库 | 说明 |
| --- | --- | --- |
| 主构建系统 | [`zhangxucheng018/UniXNU`](https://github.com/zhangxucheng018/UniXNU) | UniXNU 构建驱动与 `macos-27.3-26C5035r` OS Profile |
| 设备仓（16GB+512GB） | [`zhangxucheng018/UniXNU-iceland`](https://github.com/zhangxucheng018/UniXNU-iceland) | OPD2513 16GB+512GB 设备树、14 个 XNU 补丁与板级驱动 |
| 共享高通外设驱动 | [`zhangxucheng018/UniXNU-sheng`](https://github.com/zhangxucheng018/UniXNU-sheng) | 触控/音频/蓝牙/Wi-Fi (`Ath12kWifi`) 共享源码 |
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
