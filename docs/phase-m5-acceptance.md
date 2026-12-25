# Phase M5 验收报告与待修复项

验收范围：对照 [`plan_macos.md`](../plan_macos.md) Phase M5 与 [`docs/phase-m5-notes.md`](phase-m5-notes.md)、[`docs/phase-m5-gate6-runbook.md`](phase-m5-gate6-runbook.md)，独立审查 `IcelandTelemetry` / `IcelandBootMailbox` 与 `configs/erhaistatus-iceland.json5`、`yzddmr6/ErhaiStatus@07e3f6b65348` 协议兼容性、80% 电池限充与 `PowerTelemetryData` / SuperVOOC 联动、QSH ALS / `als-calm` / `ShengAlsHidService` / `ShengFastRpc` / `ShengQrtr` 传感器栈、`IcelandOrientation` 加速度计与触控/手写笔旋转、`tools/iceland-rotated/`、`scripts/stage-m5-ux.sh`、`scripts/apply-m5-fixes.sh`、`scripts/checks/check-m5-config.py` 及当前内核构建产物。

**验收结论：不通过（发现 3 项真机必定失败/内核 Panic 的 P0 缺陷 + 5 项 P1 + 4 项 P2，须全部修复并复验后再进入 Gate 6 真机实测）**

> **修复状态（2026-12-25 复验）：✅ 全部 12 项（P0×3 / P1×5 / P2×4）已修复并通过第三节全部 6 项离线复验。**
> 复验证据：
> 1. `apply-m0/m2/m3/m4/m5-fixes.sh` 幂等全部退出 0，`apply-m5` 静态门禁 `M5 gate: PASS (463 checks)`；
> 2. `./scripts/checks/check-m5-config.py` 直接执行通过（463 项，含 P2-12 新增门禁：SM8850P FastRPC SID、禁止 `0x070` 全局 TLBI、Normal-NC pmap 放行、休眠限充守卫、`gPendingRotationDeg`/`gChargeLimitDirty`、TrustCache/CDHash 集成、非工作区根调用 `stage-m5-ux.sh`）；
> 3. `(cd /tmp && …/scripts/stage-m5-ux.sh --check)` 通过（`$PROFILE_SRC` 绝对路径，16 个 profile 标记）；
> 4. `scripts/build-m5-userland.sh --force` 从 pinned `ErhaiStatus@07e3f6b65348` 源码重建并 4 KiB ad-hoc 签名成功，CDHash 清单 `367d849f…`/`eb679499…`（`build/m5-userland/m5-userland-manifest.json`），经 `scripts/stage-m5-userland.py`（`[payload.runtime].firmware_tools`）写入 `owner-trust.bundle`；内核 `kernel.macho` sha256 `56a7e7aeb9300c2ad7c6fb38358d1fb4a2f8189bd936e54b0d7dd842364ac537`（28,651,704 B）含 94 个 M5 符号且 0 个 `ShengFastRpc` 符号；
> 5. `scripts/check-pac.py`（2,985 vtable slots / 0 untyped PAC）与 `scripts/check-undef.py`（92,172 symbols / 0 missing）全绿；
> 6. `check-publishable.sh --all`（156 files）与 `board-identity.sh --status`（`placeholders`）全绿。
> Gate 6 真机实测另行执行（见 `docs/phase-m5-gate6-runbook.md`）。

---

## 一、已实测通过的交付项

| 检查项 | 实测结果 | 证据 |
| --- | --- | --- |
| `apply-m0..m5-fixes.sh` 幂等性与 `board.toml` 补丁兼容 | ✅ 通过 | `apply-m0..m5-fixes.sh` 全部幂等通过；`board.toml` 经 `M1->M3->M4->M5`、`M3->M4->M5`、`M1->M3->M5` 全部顺序 dry-run 均无冲突 |
| 纯开源内核构建与二进制门禁 | ✅ 通过 | `kernel.macho`（`sha256: 5e51a222fc1899761d92e5e1d223f5db550daf42755646a5e8f61bf75943f66d`，27 MiB）已包含 `IcelandTelemetry` / `IcelandBootMailbox` / `ShengAlsHidService` / `iceland-orient` / `sheng-fastrpc` / `als-calm` / `BaldurHoldCharge` / `PowerTelemetryData` / `iceland-touch: rotation` 符号；`scripts/check-pac.py`（9 fixtures / 2,985 vtable slots / 211 re-hashed discriminators / 7 binaries / 265 Mach-O objects / 0 untyped PAC）与 `scripts/check-undef.py`（15 archives / 92,172 kernel symbols / 0 missing strong / 0 missing weak）全绿 |
| `board.toml` 启动参数长度与语法 | ✅ 通过 | `kernel_args` 共 24 项，拼接总长 606/1023 字节（`DARWIN_BOOT_ARGS.CommandLine[1024]`），`als=2` 已合入 |
| `ErhaiStatus` schema / 属性名对齐 | ✅ 通过 | 逐项核对上游 `yzddmr6/ErhaiStatus@07e3f6b65348`（`src/Profile.m`、`src/SystemMetrics.m`、`src/Controls.m`、`src/BootSwitch.m`、`src/Registry.m`）：`IcelandTelemetry` 全部读数属性、`IcelandBootMailbox` 的 `have-android` / `request-next` / `pending-next`、`AppleARMBacklight` 亮度属性、`ShengEthernet` / `QcomDwc3Nub` 网卡分类及 `ErhaiRegInt` 对 32-bit 有符号 `BatteryPower` 的符号扩展均匹配 |
| ALS 直驱与 `CoreBrightness` 防冲突 | ✅ 通过 | `ShengAls.c:239-243` 通过 `hid_owned = (&sheng_als_hid_active && sheng_als_hid_active())` 避免在 `ShengAlsHidService` 接管后与 `CoreBrightness` 双重争抢背光 |
| `scripts/checks/check-m5-config.py`（现有检查项） | ✅ 通过 | `/usr/bin/python3 scripts/checks/check-m5-config.py` 242 项通过（但存在静态检查盲区，见 P2-4） |
| 发布门禁与身份占位符 | ✅ 通过 | `./scripts/check-publishable.sh --all` 通过（138 files checked）；`./scripts/board-identity.sh --status` 为 `placeholders` |

---

## 二、待修复项（按优先级）

### P0 — 真机必定失败、内核 Panic 或核心功能不可达（必须修复）

#### 1. `ShengFastRpc.cpp` 直接复用小米 `sheng` (SM8550) 的低端 DMA、Apps SMMU Stream ID、全局 TLBI 与传感器注册表，导致 OPD2513 (SM8850P) 触发 Alignment Fault Panic 或 QSH 传感器栈失效
- **涉及位置**：
  - `patches/m5/iceland-sheng-m5.patch:1-24`、`patches/m5/iceland-board-m5.patch:12-18`
  - `checkouts/UniXNU-sheng/package/ShengFastRpc.cpp:19, 40, 47-48, 150, 263-282`
  - `checkouts/UniXNU-sheng/package/ShengSensorsRegistryData.h:1-45`
  - `checkouts/UniXNU-iceland/patches/xnu-12377/iceland-wifi-dma-normal-nc.patch:9, 18`
  - `checkouts/uefi-iceland/Platforms/OnePlus/icelandPkg/Library/MemoryMapLib/MemoryMapLib.c:34`
  - 对照实机提取 DTB：`checkouts/uefi-iceland/Platforms/OnePlus/icelandPkg/FdtBlob/oneplus-iceland.dtb`（`qcom,fastrpc` `compute-cb@1..@6`）
- **根因（经实测/反编译 DTB 核实的 4 项硬件移植缺陷）**：
  1. **ARM64 Alignment Fault 内核 Panic（`0xd0020000`/`0xd0030000` 退化为 Device-GRE 内存）**：
     - XNU `osfmk/arm/pmap/pmap.c:6030-6042` 中 `VM_WIMG_WCOMB` 对 `!is_dram_addr(pa)` 的地址一律降级为 `CACHE_ATTRINDX_POSTED_COMBINED_REORDERED`（ARM64 **Device-GRE**）。`iceland-wifi-dma-normal-nc.patch` 仅将 `0xb0000000..0xb8000000` 放行为 Normal Non-Cacheable（`CACHE_ATTRINDX_WRITECOMB`），**未包含 `0xd0000000..0xd0070000`**。
     - `board.toml` 通过 `owned_memory_outside_reserved` 排除了 `0xd0000000:0x00070000`，故 `is_dram_addr(0xd0020000)` 为假；随后 `ShengFastRpc.cpp:277,282` 以 `kIOMapWriteCombineCache` 映射并直接执行 `memset(d.va, 0, bytes)`（以及 `QcomFastrpcListener` 对 `heap.va` 的 `memcpy`/非对齐读写）。在 ARM64 Device-GRE 内存上执行 `dc zva` 或非对齐访存将立即触发同步 Alignment Fault 内核 Panic（对照 `IcelandAudioProbe.cpp:1080` 为避开 `dc zva` 专门手写 8 字节 `volatile uint64_t` 清零）。
     - 此外，OPD2513 实机 `MemoryMapLib.c:34` 将 `0xC7800000..0xD7800000` 划为 `Kernel`（`Reserv`），并非 `ShengFastRpc.cpp:44` 注释所称的小米 `sheng` UEFI conventional gap `0xCCF80000..0xD4D00000`；`iceland` 已验证的低 4 GiB 干净 RAM 窗口为 `0xa6400000..0xc3dcffff`（`0xac000000:0x00100000` 仅用前 128 KiB）。
  2. **SM8850P FastRPC `compute-cb` Stream ID 与 SM8550 (`sheng`) 不一致**：
     - `ShengFastRpc.cpp:40` 硬编码 SM8550 SID `kFrpcStreams[] = { 0x1003u, 0x1083u, 0x1063u }`。
     - 实测反编译 OPD2513 实机 DTB（`oneplus-iceland.dtb` `qcom,fastrpc`）：
       - `compute-cb@1`（`pd-type = <0x01>`）：`iommus = <0x6a 0x1003 0x80 0x6a 0x1043 0x20>`（SID 为 `0x1003, 0x1083, 0x1043, 0x1063`，原数组缺少 `0x1043`）；
       - `compute-cb@3`（`pd-type = <0x03>`，**sensors PD**）：`iommus = <0x6a 0x1005 0x80 0x6a 0x1045 0x20>`（SID 为 `0x1005, 0x1085, 0x1045, 0x1065`）。
     - 若 sensors PD 使用 `compute-cb@3`（或 `compute-cb@1` 落到 `0x1043`），ADSP 访问 FastRPC DMA 页必触发 Apps SMMU context fault，导致 `sensorspd` 失败或 ADSP SSR。
  3. **写 Apps SMMU 全局寄存器 `0x070` (`TLBIALLNSNH`) 违反 SM8850P Gunyah EL2 规则**：
     - `ShengFastRpc.cpp:263-267` 直接写 `wr32(gFrpc.smmu.va, 0x070u, 0u)` 并轮询 `0x074u`；而 `UniXNU-iceland` 全部已验证的 SM8850P 驱动（`IcelandAudioProbe.cpp:997-1042`、`IcelandSmmuBypass.h`、`IcelandCameraStream.h`、`IcelandVideoProbe.cpp`）均禁止写 Apps SMMU 全局寄存器，避免 Gunyah EL2 trap/SError。
  4. **内嵌小米 Pad 6S Pro (`sheng`) 传感器注册表 (`ShengSensorsRegistryData.h`)**：
     - `ShengFastRpc.cpp:19,150` 直接编译并向 OPD2513 ADSP 提供小米 HyperOS `OS3.0.305.0.WNXMIXM` 的 50 个传感器 JSON（均标注 `"soc_id": ["519", "536"]`，即 SM8550），其 SoC ID、ALS/加速度计型号、I2C/I3C 总线号、GPIO 与校准参数均与 OPD2513 (SM8850P) 不匹配，会导致 ADSP `sensor_pd` 无法匹配或配置错误传感器。
- **修复要求**：
  - [ ] 将 FastRPC low-DMA 窗口迁至 OPD2513 已验证的干净低 4 GiB RAM 区间（例如复用 `0xac000000:0x00100000` 预留区内空闲的 `0xac020000`/`0xac030000`，或另划干净区间），并在 `iceland-wifi-dma-normal-nc.patch`（`pmap_map_bd_with_options` 与 `wimg_to_pte` 的 `VM_WIMG_WCOMB` 分支）中将该物理范围纳入 `CACHE_ATTRINDX_WRITECOMB`（Normal-NC），同步更新 `board.toml` 的 `owned_memory_outside_reserved`。
  - [ ] 针对 SM8850P 创建独立的 `IcelandFastRpc.cpp`（或明确面向 `iceland` 的适配补丁）：按 `oneplus-iceland.dtb` 映射正确的 FastRPC `compute-cb` Stream ID（覆盖 `pd-type=1` 与 `pd-type=3` 所需的全量 SID / masked SMR），并移除对 Apps SMMU 全局 `0x070`/`0x074` (`TLBIALLNSNH`) 的写操作。
  - [ ] 严禁向 OPD2513 ADSP 投喂小米 `sheng` 的 `ShengSensorsRegistryData.h`；比照 M4 视频固件模式，提供本机从 OPD2513 原机 `/odm/etc/sensors/config`、`/vendor/etc/sensors/config`、`/mnt/vendor/persist/sensors/registry` 提取/打包传感器注册表的离线流程（如 `SSCPACK1` 或本机 staging，零原厂专有配置入公仓），供 `IcelandFastRpc` / `ShengTftp` 加载。

#### 2. `ErhaiStatus` `v1.1.0` Release 不存在（HTTP 404），且用户态二进制（`ErhaiStatus.app` 与 `iceland-rotated`）未写入 Owner TrustCache，在 `amfi-only-platform-code = 1` 下启动即被 AMFI `SIGKILL`
- **涉及位置**：
  - `scripts/stage-m5-ux.sh:34, 83-105, 134-169`
  - `tools/iceland-rotated/build.sh:17-24`
  - `docs/phase-m5-notes.md:12, 121`、`docs/phase-m5-gate6-runbook.md:40-44`
  - 对照：`checkouts/UniXNU/profiles/os/macos-27.3-26C5035r/profile.toml:108`、`checkouts/UniXNU-iceland/scripts/stage-camera-userland.py`
- **根因**：
  1. **`ErhaiStatus-1.1.0.zip` 下载必 404，且 `v1.0.1` 不支持 `iokit-level`**：
     - 实测 `gh api repos/yzddmr6/ErhaiStatus/releases`：上游仅存在 `v1.0.0` 与 `v1.0.1`，**`v1.1.0` 返回 HTTP 404**。
     - 实测比对 `v1.0.1...07e3f6b65348`：`07e3f6b65348` 领先 `v1.0.1` 两个 commit（`1b1407c729` *"Device profiles: a control with levels that a driver keeps"* 与 `07e3f6b653`）；`v1.0.1` 的 `docs/PROFILE.md:102` 明确写明仅支持 `preference-toggle`，**不支持 `kind: "iokit-level"`**。因此当前无法从 Release 下载可用包，必须从固定源码 commit `07e3f6b65348` 构建 `ErhaiStatus.app`。
  2. **AMFI 拒绝未进 TrustCache 的 ad-hoc 二进制 + 缺少 `--pagesize 4096`**：
     - `profile.toml:108` 启用了 `"amfi-only-platform-code" = 1`。
     - 实测 `codesign -dvvv tools/iceland-rotated/build/iceland-rotated`：`flags=0x2(adhoc)` 且未指定 `--pagesize 4096`；`ErhaiStatus/build.py:110` 同样采用 `rcodesign sign` 进行 ad-hoc 签名。
     - `scripts/stage-m5-ux.sh --install` 直接将二者拷入 `/Applications/` 与 `/usr/local/libexec/`，未将其 CDHash 纳入 `board.toml` `[payload.runtime].firmware_tools` / `owner-trust.bundle`（`kernel.macho.trustcache`），真机启动即被 AMFI `SIGKILL`。
- **修复要求**：
  - [ ] 修改 `scripts/stage-m5-ux.sh`（或新增 `scripts/build-m5-userland.sh`）：支持从 pinned `yzddmr6/ErhaiStatus@07e3f6b65348`（经 `setup-workspace.sh` 克隆至 `checkouts/ErhaiStatus`，或支持本地已构建包）使用 `build.py` 编译并产出 `ErhaiStatus.app`，不再依赖不存在的 `v1.1.0` Release URL。
  - [ ] 在 `tools/iceland-rotated/build.sh` 与 `ErhaiStatus` 签名流程中统一使用 4 KiB 页对齐签名（`codesign --force --sign - --pagesize 4096` / `rcodesign` 对应参数，与 4 KiB XNU 内核一致），并导出所有可执行文件的 40-hex CDHash 清单。
  - [ ] 比照 M4 `scripts/stage-camera-userland.py`，提供将 `ErhaiStatus.app` 与 `iceland-rotated` 的 CDHash 写入 `owner-trust.bundle` / `kernel.macho.trustcache` 的打包/集成路径（通过 `[payload.runtime].firmware_tools` 或统一的 runtime trustcache 追加步骤），并在 `docs/phase-m5-gate6-runbook.md` 更新对应步骤。

#### 3. 休眠快充交接 `iceland_battmgr_prepare_sleep_fastcharge()` 无视 80% 限充，休眠插电时强制恢复充电至 100%
- **涉及位置**：
  - `checkouts/UniXNU-iceland/package/power/IcelandSleep.cpp:225`
  - `checkouts/UniXNU-iceland/package/power/IcelandBatteryProbe.cpp:1834-1853`
- **根因**：
  - 平板进入 `s2idle` 休眠时，`IcelandSleep.cpp:225` 调用 `iceland_battmgr_prepare_sleep_fastcharge()`；该函数仅校验 `vbusMv / otg / tempC / vbatMv`，完全未检查 `bmChargeLimitPct()` / `soc >= lim`，直接下发 `OPLUS_CHG_EN = 1`、`FCC = 5A/3A`、`PDO = 9000 mV`。
  - 结果：当用户开启 80% 限充且电量已达 80% 停充后锁屏/合盖休眠，系统一进入休眠就强行重新打开 PMIC 充电并切入 9V 快充，直接充到 100%。
- **修复要求**：
  - [ ] 在 `iceland_battmgr_prepare_sleep_fastcharge()` 中检查 `const uint32_t lim = bmChargeLimitPct();`：若 `lim > 0u && soc >= (int32_t)lim`（或迟滞停充仍有效），发送 `kOemPropChgEn = 0u`（确保休眠保持停充）并直接返回，禁止恢复充电与 9V/5A 快充请求。

---

### P1 — 线程安全、交互逻辑或脚本缺陷（建议在 Gate 6 前修复）

#### 4. `IcelandBacklight::applyAls()` 在 ADSP 线程直接操作 `reqTimer` 并调用 `publishParams()`，存在 IOKit 线程安全风险；`corebrightnessd` 写亮度被误记为手动覆盖
- **涉及位置**：
  - `checkouts/UniXNU-iceland/package/power/IcelandBacklight.cpp:344-354, 631`（`patches/m5/iceland-m5-kernel.patch`）
- **根因**：
  - `sheng_backlight_set_als()` 由 `ShengAls.c:242` 在 ADSP QRTR 回调线程中调用，进入 `IcelandBacklight::applyAls()` 后未通过 `loop->runAction(...)` 切回 `IOWorkLoop` 即直接调用 `self->reqTimer->setTimeoutUS(1)` 和 `self->publishParams(goal)`，存在与 `setProperties()` / `fadeStep()` / `wakeFired()` 并发修改 `IODisplayParameters` 与定时器状态的风险。
  - 当 `ShengAlsHidService` 正常启用时，`corebrightnessd` 自动调光调用 `setProperties("brightness-nits")` 也会触发第 631 行 `sheng_als_notify_manual()`，导致 `native_als_stats[13]`（manual overrides）被自动调光自身持续刷高。
- **修复要求**：
  - [ ] 将 `applyAls()` 中的 `publishParams(goal)` 移入 `reqFired()`（`IOWorkLoop` 上下文）中执行，并通过 `loop->runAction()` 或安全调度触发 `reqTimer`，避免从外部线程直接改写属性表与定时器。
  - [ ] 仅在非 `CoreBrightness` 自动接管（`!(&sheng_als_hid_active && sheng_als_hid_active())`）或确认用户手动调节时触发 `sheng_als_notify_manual()`。

#### 5. 屏幕旋转时触控与手写笔存在三项缺陷：手写笔倾斜角未旋转、`native_touch_rotated` 位于 seqlock 之外、拖拽中途旋转立即跳点
- **涉及位置**：
  - `checkouts/UniXNU-iceland/package/touch/IcelandTouchProbe.cpp:38-45, 198-224, 333-348`（`patches/m5/iceland-m5-kernel.patch`）
  - `checkouts/UniXNU-sheng/drivers/ShengHidInput/NativeHidInput.cpp:277-286`（`patches/m5/iceland-shenghid-m5.patch`）
- **根因**：
  1. **手写笔倾斜角 `(tx, ty)` 未旋转**：`penFrame()` 第 333-339 行仅旋转 `(hx, hy)`，未按 `gTouchRotationDeg`（0°/90°/180°/270°）同步旋转 `tx, ty`，与 `docs/phase-m5-gate6-runbook.md:107` 要求“笔尖/倾斜/双键轨迹与手指一致”不符。
  2. **`native_touch_rotated` 不在 seqlock 保护内**：`publishFingers()` 写入 `native_touch_xs/ys` 与 `NativeHidInput::touchSend()` 读取 `native_touch_rotated` 之间若发生旋转切换，会出现横屏坐标按竖屏 `maxX=20320, maxY=30480` 缩放（或反向）的错位帧。
  3. **拖拽中途旋转立即跳点**：`iceland_touch_set_rotation()` 立即更新 `gTouchRotationDeg` 与 `native_touch_rotated`，不等待当前手指/笔抬起，违背 `docs/phase-m5-gate6-runbook.md:104`“拖拽中途转动平板不应在按住期间跳点，抬起后下一次触摸采用新方向”的验收要求。
- **修复要求**：
  - [ ] 在 `penFrame()` 中按当前生效的旋转角同步旋转倾斜向量 `(tx, ty)`（如 90°: `(nx, ny) = (-ty, tx)`，180°: `(-tx, -ty)`，270°: `(ty, -tx)`，按实机方向校准并记录于测试断言）。
  - [ ] 将 `iceland_touch_set_rotation()` 改为写入 `gPendingRotationDeg`；`touchWorker` 仅在所有手指与笔均抬起（`cnt == 0 && prevCount == 0 && !pen.inRange`）时提交为生效旋转角，并将该帧对应的 `rotated` 标志与坐标一起放入 `native_touch_seq` seqlock 内，由 `NativeHidInput::touchSend()` 在同一次 seqlock 校验内读取。

#### 6. `IcelandBatteryProbe.cpp` 限充切换响应延迟长达 15 秒，且 `BaldurHoldCharge` 未反映 2% 迟滞区间
- **涉及位置**：
  - `checkouts/UniXNU-iceland/package/power/IcelandBatteryProbe.cpp:515-521, 1244-1248, 1749-1752, 1859-1866`
- **根因**：
  - `iceland_battery_set_charge_limit(pct)` 只修改原子变量 `gChargeLimitPct`，未通知 `batteryWorker` 立刻刷新；外接电源时 `pollMs = 15000ULL`，用户在 ErhaiStatus 切换限充开关后最长需等待 15 秒才向 SOCCP 下发 `OPLUS_CHG_EN` 并更新 `AppleSmartBattery`。
  - 第 1247 行 `setFlag("BaldurHoldCharge", lim > 0u && pct >= lim);` 未考虑 `bmLimitHeld()` 的 2% 迟滞（79% 时 `chg_stopped` 仍为 1 但 `BaldurHoldCharge` 已错误翻为 `false`）。
- **修复要求**：
  - [ ] 增加 `volatile uint32_t gChargeLimitDirty` 标志，`iceland_battery_set_charge_limit()` 变更时置 1；`batteryWorker` 检测到后立刻调用 `bmCheckLimit(&c->bm)` + `bmRefresh(&c->bm, 0)` 并把该标志加入 `busy` 判定。
  - [ ] 在 `BatterySnapshot` 中透传 `bmLimitHeld(b, bmChargeLimitPct())`，用于准确发布 `BaldurHoldCharge`。

#### 7. `scripts/stage-m5-ux.sh` 非工作区根目录运行 `--check` 必败，且 `ErhaiStatus` `iokit-level` 单档位显示语义误导（显示为 `100%`）
- **涉及位置**：
  - `scripts/stage-m5-ux.sh:68`
  - `configs/erhaistatus-iceland.json5:45-54`
  - 对照上游 `yzddmr6/ErhaiStatus@07e3f6b65348` `src/StatusPopoverView.m:1102-1129`
- **根因**：
  1. `scripts/stage-m5-ux.sh:68` 写死相对路径 `pathlib.Path("configs/erhaistatus-iceland.json5")` 而非 `$PROFILE_SRC`。实测 `(cd /tmp && /Users/.../scripts/stage-m5-ux.sh --check)` 报错 `FileNotFoundError: 'configs/erhaistatus-iceland.json5'`（退出码 1）。
  2. 上游 `ErhaiLevelRow`（`StatusPopoverView.m:1103`）按 `100 * level / levels.lastObject` 格式化档位标签。`configs/erhaistatus-iceland.json5` 配置单档 `levels: [80]` 时，开启后弹出行会显示 `80% 限充 100%` 与单按钮 `100%`（因为 `100 * 80 / 80 = 100%`），在界面上极易被误解为“限充到 100%”。
- **修复要求**：
  - [ ] 在 `scripts/stage-m5-ux.sh:68` 中将 `$PROFILE_SRC` 作为参数或环境变量传给 Python（或先 `cd "$WS_ROOT"`），确保任意工作目录下执行 `--check` / `--stage` 均正常。
  - [ ] 核查并优化 `charge-limit` 控件在 ErhaiStatus 面板上的呈现方式（例如改用 `preference-toggle` + `iceland-rotated`/轻代理同步写入 `charge-limit-request`，或在 `configs/erhaistatus-iceland.json5` / `docs/phase-m5-notes.md` 明确档位设计与显示行为，避免把 80% 档显示成 `100%`）。

#### 8. `iceland_orientation_sleep()` 为空实现且未挂接休眠/唤醒链，唤醒后可能因陈旧防抖时间戳误触发旋转
- **涉及位置**：
  - `checkouts/UniXNU-iceland/package/sensors/IcelandOrientation.c:328-332`
  - `checkouts/UniXNU-iceland/package/power/IcelandSleep.cpp:58-65, 220-262`
- **根因**：
  - `iceland_orientation_sleep()` 注释声称“reset the state machine on resume only”，但函数体仅 `(void)asleep;` 且全仓无任何调用点。休眠唤醒后 `gOri.sno.since_ms` 仍保留休眠前时间戳，唤醒瞬间 `now_ms - since_ms >= 250 ms` 立即满足，可能导致首帧加速度噪声直接切方向。
- **修复要求**：
  - [ ] 在 `iceland_orientation_sleep(bool asleep)` 中实现唤醒时（`!asleep`）重置 `sno_init(&gOri.sno)`（并考虑休眠期抑制 `orient_process_sensor`），并在 `IcelandSleep.cpp` 的休眠/唤醒回调中通过 `weak_import` 调用 `iceland_orientation_sleep(true/false)`。

---

### P2 — 规范、构建一致性与文档待收口项

#### 9. `scripts/checks/check-m5-config.py` 缺少可执行权限（`0644`）
- **涉及位置**：`scripts/checks/check-m5-config.py`（当前 `-rw-r--r--`，对照 `check-m3-config.py` / `check-m4-config.py` 为 `-rwxr-xr-x`）。
- **修复要求**：
  - [ ] 执行 `chmod +x scripts/checks/check-m5-config.py`。

#### 10. `ShengAlsHidService.cpp` 厂商字符串硬编码为 `"Xiaomi"`，且 `configs/erhaistatus-iceland.json5` `platform.directory` / `upgrade` 指向未落盘或未推送路径
- **涉及位置**：
  - `checkouts/UniXNU-sheng/package/ShengAlsHidService.cpp:161`（`manufacturerStr = OSString::withCString("Xiaomi")`）
  - `configs/erhaistatus-iceland.json5:8-11`（`directory: "/Library/Application Support/iceland-macos"`、`upgrade` 指向 `mzakamin-hub/UniXNU-iceland` 尚不存在的 `docs/phase-m5-gate6-runbook.md`）
- **修复要求**：
  - [ ] 在 `patches/m5/iceland-sheng-m5.patch` 中将 `ShengAlsHidService.cpp:161` 的 `manufacturerStr` 修正为 `"OnePlus"` 或 `"Qualcomm"`。
  - [ ] 在 `scripts/stage-m5-ux.sh` 中补齐 `/Library/Application Support/iceland-macos/{VERSION,NOTICE}` 安装（或移除无效 `upgrade` 链接以免点击后 404）。

#### 11. M5 文档存在与代码/上游不一致的描述，且 `tools/iceland-rotated/build/` 产物路径与根 `build/` 不统一
- **涉及位置**：
  - `docs/phase-m5-notes.md:12, 73, 121, 163`
  - `docs/phase-m5-gate6-runbook.md:40-44, 104, 107`
  - `tools/iceland-rotated/build.sh:10`（默认在 `tools/iceland-rotated/build/` 下留有未清理的 Mach-O 二进制；虽被 `.gitignore` 规则 `build/` 忽略，但与 M4 统一使用工作区根 `build/` 的约定不一致）
- **修复要求**：
  - [ ] 更新 `docs/phase-m5-notes.md` 与 `docs/phase-m5-gate6-runbook.md`：移除不存在的 `ErhaiStatus v1.1.0` 下载指引，改为源码构建 + TrustCache 打包流程；明确列出 Gate 6 完整 boot-args（包括 `als=2` 依赖 `adsp=2` 由 `IcelandAudioProbe` 拉起 `sheng_qrtr_start`，以及 `battery=2`、`backlight=1`、`offline-hid-input=1` 等）。
  - [ ] 将 `tools/iceland-rotated/build.sh` 默认输出目录调整至工作区根 `build/iceland-rotated/`（或清理 `tools/iceland-rotated/build/`）。

#### 12. `scripts/checks/check-m5-config.py` 静态门禁存在检查盲区
- **涉及位置**：`scripts/checks/check-m5-config.py:139-185`
- **根因**：当前脚本反向断言了小米 `sheng` 的 `0xd0020000ull`/`0xd0030000ull`，且未校验 SM8850P FastRPC SID、禁止 `0x070` 全局 TLBI、Normal-NC `pmap.c` 放行、休眠限充守卫、TrustCache 集成及非工作区根目录调用 `stage-m5-ux.sh`。
- **修复要求**：
  - [ ] 完成上述 P0/P1 修复后，同步更新 `scripts/checks/check-m5-config.py`，将上述全部约束固化为自动化回归门禁。

---

## 三、修复后复验清单

完成上述修复后，依次执行以下离线验证并全部通过后再进入 Gate 6 真机验收：

1. `./scripts/apply-m0-fixes.sh && ./scripts/apply-m2-fixes.sh && ./scripts/apply-m3-fixes.sh && ./scripts/apply-m4-fixes.sh && ./scripts/apply-m5-fixes.sh`（全部幂等退出 0）
2. `./scripts/checks/check-m5-config.py`（可直接执行且全部通过）
3. `(cd /tmp && /Users/bytedance/orca/projects/Home/UniXNU-iceland-16g-workspace/scripts/stage-m5-ux.sh --check)`（任意目录执行均通过）
4. 重新构建 M5 用户态（`ErhaiStatus.app` @ `07e3f6b65348` + `iceland-rotated`）与内核 `kernel.macho`，确认全部用户态 Mach-O 为 4 KiB 页对齐签名并已纳入 Owner TrustCache CDHash 清单
5. `PATH="/opt/homebrew/opt/lld/bin:/opt/homebrew/opt/llvm/bin:/opt/homebrew/bin:$PATH" /opt/homebrew/bin/python3 scripts/check-pac.py` 与 `scripts/check-undef.py` 全绿
6. `./scripts/check-publishable.sh --all` 与 `./scripts/board-identity.sh --status` 全绿（零二进制/原厂传感器配置/私密标识入库）
