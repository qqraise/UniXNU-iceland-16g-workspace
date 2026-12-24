# Phase 1 iPadOS 27 (`24A446`) 独立验证报告

- **验证日期**：2026-12-24
- **目标机型与系统**：OnePlus Pad 3 Pro（`OPD2513` / `OP6547L1`，16GB+512GB，SM8850P）→ `ipados-27.0.1-24A446`（`arm64e`，4 KiB 页）
- **参照计划**：[`PLAN.md`](../PLAN.md) §4（Gate 1.1 ~ Gate 1.5）
- **宿主机环境**：Apple Silicon Mac，Xcode 26.3（`17C529`），Homebrew 工具链（`cmake` / `ninja` / `dtc` / `lld-link` / `mcopy` / `python3`）
- **总体结论**：**宿主机纯开源构建链（Gate 1.1 ~ 1.3）可以跑通，但深入代码审计发现 2 个会在真机冷启阶段直接导致失败/崩溃的严重隐患、2 处配置残留，且 16GB UEFI 与完整 IPSW 输入尚未补齐。当前产物不适合直接上机测 Gate 1.4 / 1.5，需先修复 §2 阻塞项。**

---

## 一、已现场复测通过的部分（Verified PASS）

### 1.1 Gate 1.1：配置、补丁与 DTS
- **`unixnu status`**：4 层配置全部命中（`arm64e` / `sm8850` / `ipados-27.0.1-24A446` / `iceland`），共 113 个补丁 0 冲突；`device-ipados27/board-ipados27.toml` 与 `checkouts-ipados27/UniXNU-iceland/board.toml`、`device-ipados27/configs/iceland_ipados27_4k_defconfig` 与 `checkouts-ipados27/UniXNU-iceland/configs/iceland_ipados27_4k_defconfig` 字节一致。
  - 注：`unixnu status` 提示 `not reproducible: 1 local source(s) are not pinned by unixnu.lock`（`sm8850` 本地源为 dirty，因去重了 `native-smp-secondary.patch`）。
- **DTS 编译**：使用 `dtc -i checkouts-ipados27/UniXNU-sm8850-common/dts -i checkouts-ipados27/UniXNU-iceland/dts -I dts -O dtb` 编译 `checkouts-ipados27/UniXNU-iceland/dts/iceland.dts` **成功生成 `4.7K` DTB**（仅 1 条无害 warning：`sm8850.dtsi:46.11-115.7: /soc@0: node has a unit name, but no reg or ranges property`）。

### 1.2 Gate 1.2：纯开源构建产物
以下产物均现场存在且 SHA-256 与 [`PLAN.md`](../PLAN.md) 记录一致：

| 产物 | 大小 | SHA-256 |
| :--- | :--- | :--- |
| `package/Build/Out/AARCH64-DEBUG/*.efi`（6 个：`HelloPayload.efi`、`SampleDriver.efi`、`UniXNU.efi`、`UniXNUDxe.efi`、`UniXNURamDiskDxe.efi`、`XnuTest.efi`） | 9.0K ~ 106K | — |
| `tree/build/iceland-source-storage/libIcelandSourceStorage.a` | 967K | `a47e78953753f4ae45234dbff6be67f97d15b813c421e1a150febd4e481bc84a` |
| `tree/build/native-legacy-display/libNativeLegacyDisplay.late.a` | 1.9M | `2569e33ebb09b6c57ca3a8a3f026fa14bbc5943e875734d565dd9725b64fd599` |
| `tree/build/xnu/fileset-reference/mach.release.bcm2837.unstripped.noctf` | 15M | `529f3a3289eac01db988d8eda064c4e6984c2a79dd4f27bc5b7ab9160803964a` |
| `tree/build/iceland-source-storage/root-policies.bin` | 1.1K | — |

### 1.3 Gate 1.3：Prelink / PAC / Undef 工具校验
- **`kernel/kernel.macho`**：实测 `98,025,472 B`（93M），`Mach-O 64-bit arm64e`，`filetype=12`（`MH_FILESET`），SHA-256 为 `5f47c53fb58af3f5c30df8639996f0a78e1c94b84dda8ea588d1b8e35f7b740a`。
- **现场重跑 [`scripts/check-pac.py`](../scripts/check-pac.py)**（传入 `--abi-suffix 24A446 --device device-ipados27 --unixnu checkouts-ipados27/UniXNU --profile checkouts-ipados27/UniXNU/profiles/os/ipados-27.0.1-24A446/profile.toml --out "$OUT" --ioaccel-virtual-entries 168`）：
  - `ABI fixtures: 3 files, 379 vtable slots, 211 re-hashed discriminators, kernelcache 38e6d9fa5f78 OK`
  - `Compiled vtables: 379 slots verified against 24A446 ABI fixtures OK`
  - `Compiled objects: 6 binaries, 17 Mach-O objects, 0 untyped PAC pointers OK`
  - 返回 `PAC_RC=0`（注：Phase 1 最小树中 `software-aes` / `net-ether` / `hid-device` / `hid-event-service` / `usb-xdci/xhci` / `adreno740` 按 INFO 跳过）。
- **现场重跑 [`scripts/check-undef.py`](../scripts/check-undef.py)**：
  - `13 archives, 79229 kernel symbols, 7201 export aliases, 31570 provided symbols, 0 missing strong, 0 missing weak, 1245 duplicate notes`
  - `undef-check: OK`（日志 `undef-run-24a446.log` 亦记录 `UNDEF_EXIT=0`）。

---

## 二、审计发现的真实问题（真机启动前必改）

### 2.1 【严重 / 必改】`IOBlockStorageDevice` 误开 `TARGET_OS_OSX=1`，iPadOS 27 下 vtable 错位
- **位置**：
  - [`device-ipados27/package/build-iceland-source-storage.py`](../device-ipados27/package/build-iceland-source-storage.py#L201-L208)（生成 `macos-target.h`）
  - [`device-ipados27/package/build-iceland-source-storage.py`](../device-ipados27/package/build-iceland-source-storage.py#L234)（传入 `-include macos-target.h`）
- **问题**：脚本仍沿用 macOS 逻辑，强制 `#define TARGET_OS_OSX 1` 去编译 `IOBlockStorageDevice.cpp`、`IcelandUfs.cpp` 和 `NativeRamBlock.cpp`。
- **实证**：
  - 核查 `tree/refer/IOStorageFamily/IOBlockStorageDevice.h`（L230 / L293 / L324 / L412），`TARGET_OS_OSX=1` 会额外编入 **4 个 macOS 专属虚函数**：`doLockUnlockMedia`、`reportLockability`、`reportPollRequirements`、`doDiscard`。
  - 当前 `IOBlockStorageDevice.o` 中的 `_iceland_expected_ioblockstoragedevice_size` 为 `0x600`。这会导致子类 `UniXNUBlockStorageDevice` 与 iPadOS 27 (`24A446`) 原厂 `IOStorageFamily` 的 vtable 槽位整体错位；真机启动时轻则在 [`device-ipados27/package/IcelandSourceStorage.cpp`](../device-ipados27/package/IcelandSourceStorage.cpp#L561-L565) 因 `classSize` 不匹配拒挂 UFS，重则触发 PAC / vtable 崩溃。
  - 对照上游 `checkouts-ipados27/UniXNU/scripts/build-sheng-source-drivers.py`，其编译 iPadOS `IOStorageFamily` 时并无 `TARGET_OS_OSX=1`。
- **建议修复**：去掉 `macos-target.h` / `TARGET_OS_OSX=1`（确保按 iOS/iPadOS `TARGET_OS_OSX=0` 编译），并对照 `24A446` `kernelcache.decompressed` 校验 `IOBlockStorageDevice` 的实际 `classSize` 与 vtable 布局。

### 2.2 【严重 / 需追查】`os_overrides` 移除回归策略掩盖了 40 个原厂 kext 共 324 处核心符号被 stub
- **位置**：[`device-ipados27/board-ipados27.toml`](../device-ipados27/board-ipados27.toml#L277-L278) 与 `out/.../kernel/kernel.json`
- **问题**：[`PLAN.md`](../PLAN.md) 与 `board-ipados27.toml` 注释将 302 处超额 stub 归因为“Phase 1 剥离了 touch/usb/audio/wifi 等板级驱动”，**该归因有误**。
- **实证**：
  - `kernel/kernel.json` 显示：`stubbed kexts=40, unique stubbed targets=90, total stubbed sites=324, missing sites=4`（`mapping_complete=False`、`runtime_qualified=False`、`loadable=False`、`allow_missing=True`）。
  - 被 stub 到 `_unixnu_fileset_unmapped` 的是 **90 个 XNU 内核 KPI 函数、324 处调用点**，分布在 `com.apple.filesystems.apfs`（14 处）、`com.apple.driver.AppleMobileFileIntegrity`（7 处）、`com.apple.security.sandbox`（6 处）、`com.apple.driver.AppleARMPlatform`（23 处）、`IOMobileGraphicsFamily` 等 **40 个 Apple 原厂 kext** 中。
  - 最高频的未映射内核地址：
    - `0xfffffff00b3df420`：被 **31** 个 kext 调用
    - `0xfffffff00b49fe20`：被 **26** 个 kext 调用
    - `0xfffffff00b412984`：被 **14** 个 kext 调用
    - `0xfffffff00b4a6a20`：被 **14** 个 kext 调用
    - `0xfffffff00b4a6ae8`：被 **13** 个 kext 调用
  - `kernel/kernel.map.json` 显示 `functions_original=21792`、`functions_native=51391`、`functions_matched=16646`，且存在 **`154` 个 `double-bind` 冲突**。
  - **根因线索**：`mach.release.bcm2837.unstripped.json` 记录 `fileset-reference` 以 `XNU_ARM64_16K_PAGES=0`（4K 页）构建，而原厂 `24A446` kernelcache 为 16K 页，可能导致 `reference-order` 匹配失准。带着 `apfs` / `AMFI` / `sandbox` 的核心调用指向 `_unixnu_fileset_unmapped` 上机大概率在早期挂载或沙盒初始化阶段直接 panic。
- **建议修复**：排查 4K `iceland` 在 `emit_prelink.py` 下的 `fileset-reference` 匹配问题（对照 `sheng_ipados27_4k_defconfig` 检查 `fileset-reference` 构建参数），先把核心 kext stub 数量压回到与 `prelink-regression.json` 接近的基线，再单独评估放宽仅属于 `IOHIDDevice::handleOpen` 的规则。

### 2.3 【中危 / 必改】`board-ipados27.toml` 残留 macOS 专属 `Cryptex1,AppTrustCache`
- **位置**：[`device-ipados27/board-ipados27.toml`](../device-ipados27/board-ipados27.toml#L250)
- **问题**：`trust_components = ["StaticTrustCache", "Cryptex1,SystemTrustCache", "Cryptex1,AppTrustCache"]` 多了 macOS 专属的 `Cryptex1,AppTrustCache`；上游 `profiles/os/ipados-27.0.1-24A446/profile.toml` 仅包含前两项，到 payload 打包阶段会报错。
- **建议修复**：改为 `trust_components = ["StaticTrustCache", "Cryptex1,SystemTrustCache"]`。

### 2.4 【低中危 / 清理】`SoftwareAES` 静默回退到旧版 iPadOS 17 地址
- **位置**：[`device-ipados27/board-ipados27.toml`](../device-ipados27/board-ipados27.toml#L48-L49)
- **实证**：`build-software-aes-bindings.py` 因缺少 `build/image4-ignition/aes-interface-audit.json` 静默回退至 `scripts/data/native-aes-original-bindings.S`，其中硬编码了旧版 iPadOS 17 地址（如 `0xfffffff006ae52d0`）。目前未引发崩溃仅因为 `sheng_software_aes_probe` 被 stub 为空，且 `nm` 证实 `libSoftwareAES.a` 未被链接进 `mach.development.bcm2837.unstripped.noctf`。
- **建议修复**：Phase 1 先从 `archives` 移除 `component:SoftwareAES` 与 `build-software-aes-bindings.py`，避免后续误启用。

---

## 三、距离 Gate 1.4 / 1.5 真机冷启的剩余缺口

1. **16GB UEFI 尚未落盘到 `checkouts-ipados27/uefi-iceland/`**：
   - `Platforms/OnePlus/icelandPkg/Library/MemoryMapLib/MemoryMapLib.c:22` 仍是 KMUIPRO 默认 **12GB** `DXE_Heap`（`0x8C0000000`），尚未应用 16GB 内存表补丁（见 [`docs/uefi-16gb-notes.md`](uefi-16gb-notes.md)）。
   - `checkouts-ipados27/uefi-iceland/Binaries/iceland/QcomPkg/Drivers` 缺失，尚未放入本机 OPD2513 原厂高通闭源 DXE；`inputs/uefi-inputs/` 与 `inputs/uefi-extract/` 目前为空。
2. **IPSW 与 Data Seed 仅完成 `kernelcache`**：
   - `checkouts-ipados27/UniXNU/out/ipsw/24A446/` 目前仅有 `kernelcache.decompressed`（`76M`），尚缺完整 IPSW 的 `DeviceTree`、`StaticTrustCache`、`Cryptex1,SystemTrustCache` 及根镜像。
   - [`device-ipados27/configs/iceland_ipados27_4k_defconfig`](../device-ipados27/configs/iceland_ipados27_4k_defconfig#L24) 中的 `CONFIG_XNU_OWNER_DATA_VOLUME_UUID`（`"ABB0858F-388E-435C-BEF9-D6BF20E7B64E"`）仍为占位值，需在生成 iPadOS 27 Data seed 后回填。
3. **零二进制与仓库卫生小清理**：
   - `device-ipados27/scripts/__pycache__/` 存在 2 个 `.pyc` 文件（`build-iceland-legacy-display-24A446.cpython-314.pyc`、`build-fileset-release-reference.cpython-314.pyc`）。
   - 工作区根目录留有临时日志 `prelink-run-1.log`、`prelink-run-2.log`、`pac-run-24a446.log`、`pac-run-macos-default.log`、`undef-run-24a446.log`，建议清理以免误入提交。

---

## 四、Gate 1.4 前的优先修复清单

- [ ] **P0**：修复 `device-ipados27/package/build-iceland-source-storage.py`，移除 `macos-target.h` / `TARGET_OS_OSX=1`，并核对 `24A446` `IOBlockStorageDevice` `classSize` 与 vtable。
- [ ] **P0**：排查 `emit_prelink.py` 下 40 个 kext / 324 处 `_unixnu_fileset_unmapped` stub 及 154 个 `double-bind` 冲突（对照 `sheng_ipados27_4k_defconfig`），恢复核心 KPI 映射并重新评估 `os_overrides`。
- [ ] **P1**：在 `device-ipados27/board-ipados27.toml` 中移除 `trust_components` 里的 `"Cryptex1,AppTrustCache"`。
- [ ] **P1**：在 `device-ipados27/board-ipados27.toml` 的 `archives` 中移除 Phase 1 未启用的 `component:SoftwareAES` 与 `build-software-aes-bindings.py`。
- [ ] **P2**：清理 `device-ipados27/scripts/__pycache__/*.pyc` 与根目录临时 `*.log`；补齐 16GB UEFI DXE/`MemoryMapLib.c`、完整 `24A446` IPSW 组件及真实 Data Seed UUID 后再推进 Gate 1.4。

---

## 五、修复与复验记录（2026-12-24）

> 本轮按 §4 清单在独立 `checkouts-ipados27/` 与 `device-ipados27/` 中完成修复并重新构建/复测；以下记录以最终产物为准。

### 5.1 已修复项

1. **P0 `IOBlockStorageDevice` TARGET_OS_OSX 错位（已修复）**
   - 修改 `device-ipados27/package/build-iceland-source-storage.py`：删除 `macos-target.h` 生成与 `-include`，并清理旧 `macos-target.h`；在改写后的 `IOBlockStorageDevice.cpp` 顶部加入 `#if TARGET_OS_OSX #error ...` 编译期防线，确保使用 iPadOS 的 `TARGET_OS_OSX=0` ABI。
   - 同步更新 `device-ipados27/package/IcelandSourceStorage.cpp` 注释；重新生成 `libIcelandSourceStorage.a`（986,408 B，sha256 `ef1bb740...`）。
   - **核对结果**：`IOBlockStorageDevice.late.o` 的 `__TEXT,__const` 中 `_iceland_expected_ioblockstoragedevice_size` 实值为 **`0x90`**（原报告中的 `0x600` 是该符号在该节内的偏移地址，不是值）；iOS/iPadOS 参考对象 `IOBlockStorageDevice` 实例大小同为 `0x90`。`__ZTV20IOBlockStorageDevice` 的方法槽 relocation 为 **190 个**（旧 macOS 条件多出的 4 个 slot 已消失），与公开 iOS 参考的 190 槽布局一致；原 `doLockUnlockMedia`/`reportLockability`/`reportPollRequirements`/`doDiscard` 符号不再出现。
2. **P0 324 处 stub / 40 kext 映射回归（已修复，根因更正）**
   - **根因不是 16 KiB 页**：`fileset-reference` 的构建记录与命令行均为 `XNU_ARM64_16K_PAGES=0`（4 KiB）且 `--lto`；真正原因是 `anchor_reference_order` 用 10% / 2 条指令的严格长度门限匹配原厂与参考内核；新版 arm64e clang 在 PAC 调用序列中多生成寄存器搬运（如 `mov x9,x16; mov x17,x9`），导致大量 IOKit 构造/工厂函数因相差 6 条指令未被命名传递。另有少量短 getter（重复 4 指令形状）、`OSNumber`/`OSSymbol` 工厂及 2 个 IOInterrupt 键被保守规则漏配。
   - 修复：`patches/ipados27/xnuprelink-24a446-prelink-mapping.patch` 放宽 `anchor_reference_order` 长度门限为 `max(8, 20%)`，并在 `kits/XnuPrelink/fixtures/fileset-24A446-symbols.json` 补充 9 个 reviewed function 与 2 个 reviewed data 身份（含 `withString`/`withCStringNoCopy`、`OSNumber::withDouble`、`kern_stack_snapshot_with_reason`、`gIOInterruptControllersKey`/`gIOInterruptSpecifiersKey` 等），每个均带原函数 SHA-256 与源码/消费者证据。
   - 新增 `scripts/apply-phase1-fixes.sh`（幂等）并接入 `scripts/setup-workspace-ipados27.sh` 与 `scripts/build-opensource-ipados27.sh`。
   - **结果**（对比原报告）：stub 从 40 kext / 90 target / 324 sites 降至 **10 kext / 20 target / 20 sites**；missing 从 3 kext / 4 sites 降至 **2 kext / 2 sites**；`double-bind` 从 154 降至 **152**；`functions_matched` 16646 → **17418**，`kext_targets_named` 2725 → **2860**。剩余 20 stub / 2 missing 全部在 24A446 基线允许范围内（基线 bounds 为 23 target / 27 sites、2 missing sites）。
   - 重新启用回归策略：主策略保持原 bounds，仅在设备副本 `device-ipados27/prelink-regression-ipados27.json` 中按报告要求移除仅属于 Phase-2 的 `__ZN11IOHIDDevice10handleOpenEP9IOServicejPv` 必需分支要求（Phase 1 最小树不链接 IOHIDDevice）；`board-ipados27.toml` 不再使用 `os_overrides` 删除 `kernel.prelink.regression_policy`。
3. **P1 配置残留（已修复）**
   - `trust_components` 改为 `["StaticTrustCache", "Cryptex1,SystemTrustCache"]`（移除 `Cryptex1,AppTrustCache`）。
   - 从 `[components] include` 与 `[kernel] archives` 移除 `SoftwareAES` / `component:SoftwareAES` / `build-software-aes-bindings.py`（一并移除 include 以避免 `archive_plan` 将其判为缺失必需组件）；`libSoftwareAES.a` 不再构建/链接。
4. **P2 卫生（已清理）**
   - 删除 `device-ipados27/scripts/__pycache__/` 与根目录临时日志 `prelink-run-*.log`、`pac-run-*.log`、`undef-run-*.log`。
   - 16GB UEFI 原厂 DXE/`MemoryMapLib.c`、完整 24A446 IPSW 组件与真实 Data Seed UUID 仍缺机器/IPSW 输入，保留为 Gate 1.4 前待办；`configs/iceland_ipados27_4k_defconfig` 的 `CONFIG_XNU_OWNER_DATA_VOLUME_UUID` 仍为占位值。

### 5.2 最终复测结果

| 检查项 | 结果 |
| :--- | :--- |
| XnuPrelink 单测（`test_fileset_match.py` / `test_emit_prelink.py` / `test_fileset_shape.py`） | ✅ 31 tests OK |
| `./unixnu status`（4 层配置） | ✅ 7 类组件 + 113 补丁全部解析；仅提示 `sm8850` 本地源 dirty（原有） |
| `iceland.dts` dtc 编译 | ✅ 生成 `4,792 B` DTB（仅 1 条无害 warning） |
| `./unixnu build kernel --jobs 10` + `prelink` | ✅ 退出码 0；`kernel.macho` 98,025,472 B，sha256 `00105783c55cc17f10da51d4369c1ce263e3dd3c48a3b7cd0709170ad88022ba`；回归策略通过 |
| `./unixnu build package` | ✅ 生成 6 个 EFI 产物，退出码 0 |
| `scripts/check-pac.py --abi-suffix 24A446 ... --ioaccel-virtual-entries 168` | ✅ `PAC_RC=0`；3 fixtures / 379 vtable slots / 211 re-hashed discriminators；6 binaries / 17 Mach-O objects / 0 untyped PAC |
| `scripts/check-undef.py --out "$OUT" --tree "$OUT/tree"` | ✅ `UNDEF_RC=0`；13 archives / 79,221 kernel symbols / 0 missing strong / 0 missing weak |
| `scripts/check-publishable.sh --all` | ✅ 151 files checked, all OK |

> 说明：`kernel/kernel.json` 仍按 `--allow-missing` 记录 `mapping_complete=false` / `runtime_qualified=false` / `loadable=false`，剩余 20 stub / 2 missing 为已知基线；真机 Gate 1.4/1.5 仍需补齐 §5.1 第 4 项的硬件输入后单独验收。
