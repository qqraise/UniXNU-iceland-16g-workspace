# Phase M0 实施记录（上游底座升级 + 质量止血 + 静态门禁）

依据 [`plan_macos.md`](../plan_macos.md) Phase M0 执行，日期基线 2026-12-23。

## 1. 版本锁定（`repos-upstream.env`）

`repos.env` 末尾自动 `source repos-upstream.env`，所有构建脚本无需改动即可使用新锁定：

| 组件 | 仓库 | 锁定提交 |
| --- | --- | --- |
| 主构建系统 | [`UniXNU/UniXNU`](https://github.com/UniXNU/UniXNU) | `6a8a3639b16b2bae452034e3701b03d8d9a4b111` |
| Wi-Fi 驱动 | [`UniXNU/Ath12kWifi`](https://github.com/UniXNU/Ath12kWifi) | `aa9a1b024ffb5ca782fda6a4f43c23e32f5383af` |
| GPU 用户态 | [`UniXNU/NativeMetal`](https://github.com/UniXNU/NativeMetal) | `7b8620cbd28a257d87d67d1ce3298dd4ad7f8911` |
| 共享外设/脚本 | [`UniXNU/UniXNU-sheng`](https://github.com/UniXNU/UniXNU-sheng) | `7ef60815836d540da312697b89712956094d2a77` |

上游 `UniXNU@6a8a3639` 的 gitlink 已自带 `GopFramebuffer@53f49cd`、
`RamBlock@847e720`、`NativeMetal@7b8620c`、`ArmCpu@13a27d4` 等绑定；
`scripts/setup-workspace.sh` 现在会强制检出 UniXNU / UniXNU-sheng 锁定提交，
把 `Ath12kWifi` 固定到 M0 提交，并初始化 `NativeMetal` 与 `QcomIris`（含 pinned Linux 源）。

## 2. 四层 XNU 补丁冲突解决（185/185，0 冲突）

- **SoC 层**（`UniXNU-sm8850-common/patches/xnu-12377/series`）：删除
  `native-smp-secondary.patch`，仅保留 `platform-power.patch`；上游
  `arm64-aff2-mpidr-and-16cpus.patch` 已接管 `osfmk/arm64/start.s` 的 CPU 编号逻辑。
- **设备层去重**：`iceland-wifi-association-event.patch` 与上游
  `native-wifi-association-event.patch` 完全相同，从设备 series 中移除。
- **设备层 rebase**：
  - `iceland-4k-39bit-va.patch`：适配上游在 `pmap_bootstrap()` 新增的
    `bcm2837_16k_kernel_pt_attr` 16K 分支上下文，保留 4K/macOS 47-bit TTBR0 语义。
  - `iceland-arm64e-ptmf-workloop.patch`：适配上游
    `arm64e-workloop-active-eventsource.patch` 在 `IOWorkLoop::eventSourcePerformsWork()`
    新增的 IOInterruptEventSource / AppleUSBRequestCompleter 分支。
- 其余 11 个设备补丁原样应用；归档 patch 与 rebase 后补丁保存在
  `patches/m0/iceland-patches/`，由 `scripts/apply-m0-fixes.sh` 幂等写入 checkouts。

最终 4 层补丁共 **185 个**，`git apply` 全部通过（0 冲突），见
`checkouts/UniXNU/out/iceland/macos-27.3-26C5035r/iceland_macos/xnu-patches.list`。

## 3. 必合质量修复

| 修复 | 落点 | 说明 |
| --- | --- | --- |
| `GuangYiDing/UniXNU#1` | `patches/m0/unixnu-1-shared-region-vm-fault.patch` | `shared_region_pager_peek()` 补齐本地 fault_info、`VM_FAULT_INTERRUPTED`/`BUSY`/`MEMORY_ERROR` 传播，修复 4K 内核 Go 程序 `SIGURG` 偶发闪退 |
| `GuangYiDing/RamBlock#1` | `patches/m0/ramblock-1-protocol-characteristics.patch` | 新增 `StorageProtocol.h`，为 UFS 后端大容量 packed Data 盘发布 `Protocol Characteristics = {UFS, Internal}`，避免被 Disk Arbitration 判为外置盘 |

## 4. 上游升级兼容修复（M0 发现）

| 修复 | 文件 | 说明 |
| --- | --- | --- |
| Ath12kWifi ABI | `patches/m0/ath12k-aa9a1b-wifi-events.patch` | 新版 `nw_wifi_events` 新增 `rx_packet_ex`，补全两个初始化器；WifiScan 通道上限由 32→64/读取 128，扫描请求网络名缓冲区偏移从 `0x600` 调整到 `0x900`（与 sheng 7ef6081 一致） |
| arm64e 目标 | `scripts/build-ath12k-tuna.sh` | 独立构建脚本导出 `UNIXNU_XNU_ARCH=arm64e`、`UNIXNU_IOS_VERSION=27.0`，确保 128 个 Ath12kWifi 对象进入 arm64e 归档（旧脚本默认 arm64 会导致内核链接缺符号） |
| Adreno840 C 对象 PAC | `patches/m0/adreno840-c-mkernel-pac.patch` | `build-iceland-adreno840.py` 的 C 编译不再丢弃 `-mkernel`，消除 `paciza/blraaz/braaz` 未类型化函数指针（门禁扫描 0 命中） |
| Adreno840 开源门禁模式 | `patches/m0/adreno840-optional-open-source-fw.patch` | `ICELAND_GPU_FW_OPTIONAL=1`（仅 `build-opensource.sh` 使用）在闭源 GPU 固件缺失或 SHA 不匹配时生成零长度 fallback 符号并打印警告；严格 `unixnu build kernel` 仍保持 SHA-256 强校验 |
| 上游 pin 弱导入 | `patches/m0/upstream-pin-weak-hooks.patch` | 新版 ArmCpu/AppleKeyStoreState/Adreno 引入的弱导入符号（`arm64_platform_idle_*_hook`、`native_legacy_panel_off`、`native_external_display_active`、`sheng_system_sleeping`、`sheng_sched_*`、`native_aks_per_user_not_found`、`native_aks_soft_screen_lock`、`native_aks_call_detail`）提供默认实现；`native_ufs_store_readv` 顺序回退封装到 `native_ufs_store_read` |

## 5. 静态门禁（已接入 `build-opensource.sh`）

- `scripts/check-publishable.sh`：检查 staged 或 `--all` 模式下的闭源固件/二进制魔数、
  Apple IPSW/DMG/AEA、私钥/Token、设备序列号/ECID/unique_chip_id、GPL 代码标记；
  构建开始时执行 `--all`。
- `scripts/check-pac.py`：校验 8 份 26C5035r ABI fixture 的 kernelcache SHA（`d1003b51...`）、
  2659 个 vtable slot diversity 范围、legacy-display 211 个方法名的 SipHash 判别子重新计算；
  编译存在时校验 `NativeLegacyDisplay`、`NativeAES`、`ShengEthernet`/`ShengWifiInterface`、
  `IOHIDDevice`、`QcomDwc3Xdci`/`QcomDwc3Xhci` 等 vtable 全部 slot 的 PAC diversity，
  并扫描归档/对象中的未类型化 PAC 指针（`braaz/blraaz` 与 diversity=0 认证数据指针）。
- `scripts/check-undef.py`：扫描 `tree/build/**/*.a` 的强/弱未解析符号，对照 XNU 对象
  （`.o`/`.cpo`）、已链接内核、全部构建归档与 XNU `config/*.exports` 导出别名
  （如 `_IOMallocData:_IOMallocData_external`）；缺失强/弱符号均失败，
  allowlist 见 `scripts/checks/undef-allowlist.txt`。

`scripts/build-opensource.sh` 现在在 UEFI 包与内核归档全部成功后运行 PAC / undef 门禁；
`scripts/setup-workspace.sh` 与 `scripts/build-ath12k-tuna.sh` 自动应用全部 M0 修复。

## 6. 当前验证结果（2026-12-24 本地实测）

| 项目 | 状态 | 证据 |
| --- | --- | --- |
| 四层 XNU 补丁应用 | ✅ 0 冲突 | 185/185 补丁通过 `unixnu build kernel` 预处理；`xnu-patches.list` 185 行 |
| UEFI 包（`unixnu build package`） | ✅ | `UniXNU.efi` / `UniXNUDxe.efi` / `UniXNURamDiskDxe.efi` 等 6 个 EFI 生成 |
| `Ath12kWifi` | ✅ 128 `.o` | arm64e 目标，`out/iceland/ath12k-wifi-macos27` |
| XNU 4K 内核编译 | ✅ | 编译记录与全部 XNU `.o`/`.cpo` 生成（91650 符号含导出别名） |
| 开源静态库 archive-01..12 | ✅ | corecrypto、ArmDTPlatform、ArmCpu、SoftwareAES、libpthread、RamBlock、AppleKeyStoreState、IcelandSourceStorage、NativeLegacyDisplay（含 touch/USB/audio/WiFi/BT/power/ACM/DP/video/camera）、Adreno840 |
| `check-publishable.sh --all` | ✅ | 44 files checked |
| `check-pac.py` | ✅ | ABI fixtures 8 / 2659 slots / 211 判别子；7 binaries / 254 objects，编译态 vtable 2659 slots 全匹配，0 untyped PAC |
| `check-undef.py` | ✅ | 15 archives，0 missing strong / 0 missing weak（含 XNU 导出别名与弱钩子默认实现） |
| 完整内核链接 | ✅ | `unixnu build kernel --skip-prelink` 链接成功并产出 native-only `kernel/kernel.macho`（sha256 `06283f45cafdf28d...`；pure open-source 模式，未做 M1 Apple kernelcache prelink） |
| **Gate 1 纯开源全量编译** | ✅ **通过** | `./scripts/build-opensource.sh` 退出码 0，publishable / pac / undef 门禁全绿，0 补丁冲突、0 未解析核心符号 |
| 真实闭源固件输入 | ⚠️ 待 M1 前补齐 | `inputs/gpu-fw/` 4 个文件仍为 256B `@` 占位文件、`inputs/touch-fw/FW_NT36536_HUAXING.img` 为 4096B 占位文件；当前 Gate 1 使用零长度 GPU firmware fallback 与占位 touch firmware 完成纯开源编译，**产物不可用于真机启动**，M1 前必须按 `check-inputs.sh` 校验替换 |

### 下一步（Phase M1）

1. 从自己的 OPD2513 备份/提取真实 `gen80200_{gmu.bin,sqe.fw,aqe.fw,zap.mbn}` 与
   `FW_NT36536_HUAXING.img` 放入 `inputs/`，运行 `./scripts/check-inputs.sh` 确认 SHA/大小。
2. 补齐 UEFI 高通 DXE 闭源输入（见 `docs/uefi-16gb-notes.md`），执行 `unixnu ipsw fetch`、
   `unixnu build kernel`（含 Apple kernelcache prelink）与 `boot.img` 打包。
3. 备份原厂分区后执行 `fastboot boot boot.img`，按 Gate 2 验收 13.5 GiB 内存、内置盘属性、Go 压测与回退 Android Slot B。

## 7. 已知限制备忘（供 Phase M1 / M5 留意）

- `patches/m0/upstream-pin-weak-hooks.patch` 为满足 `ld-classic` 不允许未解析
  `weak_import` 的约束，在设备归档中定义了两个占位空指针：
  `arm64_platform_idle_enter_hook = nullptr` 与 `arm64_platform_idle_resume_hook = nullptr`。
- 当前默认 `armcpu-psci-idle=0` 下完全安全；但后续若开启 `armcpu-psci-idle=1`，
  `ArmCpu.cpp:747` 会因 `&arm64_platform_idle_enter_hook` 符号非空而误判 XNU 支持该钩子，
  可能置 `gPsciIdleInstalled = true`，而当前 iceland 未选入 `sheng-psci-idle.patch`，
  钩子不会被 XNU 实际调用。
- **未来引入真实 XNU 平台休眠/PSCI idle 钩子补丁（如 `sheng-psci-idle.patch`）时，
  必须同步移除这两个占位定义**，改由 XNU 导出真实钩子变量；在此之前不要开启
  `armcpu-psci-idle=1` boot-arg。
- 同类占位还包括 `native_legacy_panel_off` / `native_external_display_active` /
  `sheng_system_sleeping`（默认 0）与 `sheng_sched_has_active_gpu_render()`（默认 false），
  它们同样在引入真实 sheng 显示/休眠/调度补丁后应替换为真实实现。

## 8. 验收后修复（对应 `docs/phase-m0-acceptance.md`）

- **P0**：`scripts/setup-workspace.sh` 的 `checkout_pin()` 兼容子模块 `.git` 文件
  （`[ ! -d "$dir/.git" ] && [ ! -f "$dir/.git" ]`）；`apply-m0-fixes.sh` 调整到
  `./unixnu tree` 之前执行。已实测 `./scripts/setup-workspace.sh` 退出码 0，
  且 `tree/drivers/RamBlock/NativeRamBlock.cpp` 与 `xnu-work/osfmk/vm/vm_shared_region_pager.c`
  均包含 M0 修复。
- **P1**：`scripts/check-inputs.sh` 对 `FW_NT36536_HUAXING.img` 增加大小（默认 ≥ 65536 字节，
  可配置 `ICELAND_TOUCH_FW_MIN_BYTES`）与全零检测（可配置 `ICELAND_TOUCH_FW_SHA256`
  精确校验）；当前 4096B 全零占位文件会被标记 `[PLACEHOLDER]` 并计入 `miss`。
- **P2**：`scripts/apply-m0-fixes.sh`、`check-pac.py`、`check-undef.py`、
  `check-publishable.sh` 权限统一为 `0755`；`check-undef.py` 顶部 docstring 已按实际行为修正
  （missing strong/weak 退出 1，duplicate 仅 INFO）。
- **备忘**：已在第 7 节记录 `arm64_platform_idle_*_hook` 等占位弱钩子的限制与后续移除时机。
