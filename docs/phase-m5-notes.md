# Phase M5 实施记录（ErhaiStatus、QSH 传感器/ALS、自动旋屏、充电上限与续航打磨）

依据 [`plan_macos.md`](../plan_macos.md) Phase M5 与 [`phase-m5-acceptance.md`](phase-m5-acceptance.md) 修复要求执行，日期 2026-12-24。
真机验收步骤见 [`phase-m5-gate6-runbook.md`](phase-m5-gate6-runbook.md)。

## 1. 版本锁定与参考来源（`repos-m5.env`）

`repos.env` 末尾自动加载 [`repos-m5.env`](../repos-m5.env)：

| 用途 | 来源 | 使用方式 |
| --- | --- | --- |
| 状态栏与快捷面板 | [`yzddmr6/ErhaiStatus`](https://github.com/yzddmr6/ErhaiStatus) 固定源码提交 `07e3f6b65348` | 上游没有包含 M5 所需档位/开关语义的发布包，因此由 `setup-workspace.sh` 克隆到 `checkouts/ErhaiStatus`，`scripts/build-m5-userland.sh` 用上游 `build.py` 源码构建并 `--pagesize 4096` ad-hoc 签名；零二进制入库，也支持 `ICELAND_ERHAISTATUS_APP` 本地已构建包 |
| QSH 传感器协议 | [`UniXNU/QcomQshSensors`](https://github.com/UniXNU/QcomQshSensors) `88f29fdc68df` + pinned `UniXNU-sheng@7ef6081` | `QcomQrtr.c`/`ShengQrtr.c`/`ShengAls.c`/`ShengTftp.c`/`ShengAlsHidService.cpp` 基线；OPD2513 专用的 `package/sensors/IcelandFastRpc.cpp` 与 `IcelandSensorsVfs.h` 替换 SM8550 `ShengFastRpc.cpp`；`IcelandOrientation.c` 只实现加速度计客户端与整数方向状态机 |
| ALS 防抖 | [`juniorWee/y700-gen5-macos`](https://github.com/juniorWee/y700-gen5-macos) `3aedc8ae7b2a` | `BaldurLight.cpp` / `BaldurLightLogic.h` 的 `Calm`/`Teller` 阈值（默认 40%，亮变 1500 ms、暗变 3000 ms、同值 2000 ms 重报），在 `ShengAlsHidService.cpp` 整数实现 |
| 自动旋屏守护 | [`yzddmr6/onepluspad-2pro-macos`](https://github.com/yzddmr6/onepluspad-2pro-macos) `f28ed30f854d` | `sm8750-rotated.m` 的 MonitorPanel `MPDisplay -setOrientation:` + `CGDisplayRotation` 回读方式，精简为 `tools/iceland-rotated/`，对接 `IcelandTelemetry`、触控旋转钩子与充电上限偏好同步 |
| ABI fixture | pinned `UniXNU-sheng` 的 `scripts/hid-event-service-26C5035r.json` | 由 `apply-m5-fixes.sh` 复制到 `package/`，`check-pac.py` 校验 `IOHIDEventService` 326 槽 vtable 多样性 |

## 2. ErhaiStatus profile、`IcelandTelemetry` 与 `IcelandBootMailbox`

- 新增 `package/power/IcelandTelemetry.cpp`（`make_late` 注册，`iceland_power_probe()` 末尾调用
  `iceland_telemetry_probe()`）：
  - `IcelandTelemetry` IOService 每 500 ms 发布：
    `cpu0/1-{current,max,limit}-mhz`（`domain 0 = 6x Oryon M`，`domain 1 = 2x Oryon P`）、
    `cpu-temp-deci-c`（两簇最热）、`cpu-speed-limit-pct`、`gpu-{current,max,limit}-mhz`、
    `gpu-temp-deci-c`、`skin-temp-mc`（电池温度 deci-C ×100，mC）、`charge-limit-percent`、
    `orientation-edge`（`top/left/bottom/right/none`）、`orientation-seq`、`touch-rotation`。
  - `setProperties` 校验调用者 root 或 console 用户（`IOUserClient::clientHasPrivilege`
    `kIOClientPrivilegeAdministrator` / `"console"`），支持 `charge-limit-request`（0 关闭，
    55..100 有效，100 等价关闭）与 `touch-rotation`（0/90/180/270）；更新后发
    `kIOMessageServicePropertyChange`。`charge-limit-request` 写 `IcelandBatteryProbe`
    的全局上限，`touch-rotation` 调 `iceland_touch_set_rotation()`。
  - `IcelandBootMailbox` 发布 `have-android=true`、`have-linux=false`；`request-next=android`
    写 `pending-next=android`，`request-next=none` 清除。本板 PSCI `SYSTEM_RESET` 本来就回
    Android Slot B，因此由 loginwindow 重启即完成一键切换；`systemWillShutdown` 记录
    `[bootmailbox] restart pending=android`。
- `IcelandBatteryProbe.cpp` 补充标准 Apple 充电遥测，供 ErhaiStatus 与其他监控工具读取：
  - `AdapterDetails` 增加 `Description`（`SuperVOOC` / `USB-C`），匹配 profile `fast_charge: "VOOC"`；
  - `PowerTelemetryData` 发布 `SystemVoltageIn`/`SystemCurrentIn`/`SystemPowerIn`（mW）、
    `BatteryPower`、`SystemLoad`；SuperVOOC 激活时采用 CSO 的 `vbus_mv` 与 `ibus_ma + slave_ibus_ma`。
- 新增 [`configs/erhaistatus-iceland.json5`](../configs/erhaistatus-iceland.json5)：
  CPU 各簇频率/上限/温度、GPU/机身温度、亮度、VOOC 快充、自动旋屏开关
  （`org.iceland.rotated/Locked` 反向）与 Android Slot B 重启按钮。
  - 80% 充电开关使用 `preference-toggle`：域 `org.iceland.power`、键 `ChargeLimit80`、
    Darwin 通知 `org.iceland.power.prefs`，避免单档 `iokit-level` 在弹出层显示成 `100%`。
  - `platform.directory` 指向实际落盘的 `/Library/Application Support/iceland-macos`
    （安装 `VERSION`、`NOTICE`、`cdhashes.txt`），不提供无效的 `upgrade` 链接。

## 3. 80% 充电上限

- `IcelandBatteryProbe.cpp`：
  - `gChargeLimitPct`（0 关闭，55..100 有效；boot-arg `charge-limit=<55..100>`）；
  - `gChargeLimitDirty` 在 `iceland_battery_set_charge_limit()` 变化时置位，`batteryWorker`
    立即执行 `bmCheckLimit()` + `bmRefresh()` + live 发布，并纳入 `busy` 判断，外接电源
    15 s 轮询期间也能即时下发/撤销 `OPLUS_CHG_EN`；
  - `chargeLimitValid()` / `iceland_battery_get_charge_limit()` /
    `iceland_battery_set_charge_limit()`（100 归一为 0）；
  - `bmLimitHeld()`：SOC ≥ 上限或 `chg_stopped` 时保持到回落到上限 −2%（2% 滞回），在
    `bmCheckLimit()` 中先于正常充电使能判断，满足时发 `chg_en_due=2`（关闭充电）并直接返回；
  - `BatterySnapshot.hold_charge` 透传 `bmLimitHeld()`，`AppleSmartBattery` 的
    `BaldurHoldCharge` 在 79% 滞回区间仍为 true；
  - `iceland_battmgr_prepare_sleep_fastcharge()` 先检查 `bmChargeLimitPct()` 与
    `gLiveChargeHeld`/SOC；停充状态下发 `kOemPropChgEn = 0u` 并直接返回，不恢复 9V/5A 快充。
- `IcelandSuperVooc.cpp`：`computeTargetCurrLevel()` 在 `soc >= limit` 时降到 10（1.0A taper），
  `superVoocAllowed()` 以 `charge-limit` 为退出原因，避免电荷泵继续把电池推过上限。
- 默认关闭；开关由 ErhaiStatus 写入 `org.iceland.power/ChargeLimit80`，`iceland-rotated`
  同步为 `IcelandTelemetry` 的 `charge-limit-request`（开=80，关=0）；关旋屏时同步仍运行。
  也可用 `charge-limit=80` 启动参数开启，`iceland-rotated` 启动时会把内核当前值回填到偏好。

## 4. QSH ALS、OPD2513 FastRPC、方向传感器与触控旋转

- **编译接线**：`package/sensors/build_sensors.py` 由
  `build-iceland-legacy-display.py` 在 power 之后构建，产出 `QcomQrtr.c`、`ShengQrtr.c`、
  `ShengAls.c`、`ShengTftp.c`、`IcelandOrientation.c`、`IcelandFastRpc.cpp`、
  `ShengAlsHidService.cpp`（`IOHIDEventService` ABI 绑定）与 `als-hid-bindings/addresses.o`。
- **OPD2513 FastRPC（P0）**：
  - 新增 `package/sensors/IcelandFastRpc.cpp`：按本机 DTB 的 `qcom,fastrpc` 使用
    `compute-cb@1` (`pd-type=1`: SID/mask `0x1003/0x80`、`0x1043/0x20`) 与
    `compute-cb@3` (`pd-type=3` sensors PD: `0x1005/0x80`、`0x1045/0x20`)；只映射
    `IcelandSmmuBypass.h` 的 bypass bank，不写 Apps SMMU 全局 `0x070`/`0x074`（TLBIALLNSNH）。
  - low DMA/heap 迁到 OPD2513 已验证干净 RAM `0xac020000`/`0xac030000`（复用
    `0xac000000:0x00100000` 预留区），`iceland-wifi-dma-normal-nc.patch` 在两处
    `PMAP_MAP_BD_WCOMB` / `VM_WIMG_WCOMB` 分支把 `0xac000000..0xac100000` 纳入
    Normal-NC（`CACHE_ATTRINDX_WRITECOMB`），避免 Device-GRE `dc zva` 对齐异常。
  - `board.toml` 不再保留 SM8550 的旧 FastRPC DMA 窗口；`ShengFastRpc.cpp` 保持上游原始。
- **本机传感器配置（零原厂数据入公仓）**：
  - 新增 `scripts/extract-opd2513-sensor-registry.sh`（adb root 或 `--from-dir`/`--tar`）、
    `scripts/pack-sensor-registry.py`（打包 `/odm/etc/sensors/config`、
    `/vendor/etc/sensors/config`、`/mnt/vendor/persist/sensors/registry` 与白名单
    `/sys/devices/soc0/*` 为 `SSCPACK1`）与 `scripts/stage-sensor-registry.py`；
    产物只写 `inputs/sensors/registry.pack`（gitignored），`check-inputs.sh` 的新 2c 段用
    `scripts/checks/check-sscpack1.py` 校验头部/表项/校验和。
  - 启动后 `IcelandFastRpc.cpp` 从 `/private/var/ngpu/firmware/sensors/registry.pack`
    加载本机传感器 JSON/registry；`IcelandSensorsVfs.h` 提供 pack-first VFS 查询，不再
    内嵌或编译任何 SM8550 `ShengSensorsRegistryData.h`。
- **QSH/QRTR**：`ShengQrtr.c` 支持最多 4 个 service hook（`sheng_qrtr_service_dispatch`），
  保留 `sheng_als_attach`，新增 `iceland_orientation_attach()`；`als=2` 依赖 `adsp=2`
  （`IcelandAudioProbe.cpp` 在 ADSP 启动前调用 `sheng_qrtr_start()`），同时注册 sensor PD
  域、TFTP 与 FastRPC。
- **ALS 防抖与背光线程安全**：
  - `ShengAlsHidService.cpp` 在 `flushPending()` 前加入 `AlsCalm`/`AlsTeller`：默认
    `als-calm=40`（0 关闭、上限 90），亮变 1500 ms / 暗变 3000 ms / 同值 2000 ms 才更新；
    HID 厂商字符串修正为 `OnePlus`。
  - `IcelandBacklight::applyAls()` 由 ADSP 线程调用时只写请求原子量并通过
    `IOWorkLoop::runAction(&IcelandBacklight::alsKick, self)` 调度定时器；
    `publishParams(goal)` 移入工作循环上下文的 `reqFired()`，避免跨线程改属性表/定时器。
  - 仅当 `!(&sheng_als_hid_active && sheng_als_hid_active())` 时才调用
    `sheng_als_notify_manual()`，`corebrightnessd` 自动调光不再被记为手动覆盖。
- **方向传感器与休眠**：`IcelandOrientation.c` 增加 `asleep` 状态，休眠期间忽略样本，
  唤醒时 `sno_init(&gOri.sno)` 重置防抖状态；`IcelandSleep.cpp` 通过 weak import 在睡眠/唤醒
  链调用 `iceland_orientation_sleep(true/false)`。
- **触控/笔旋转**：
  - `iceland_touch_set_rotation()` 只写 `gPendingRotationDeg`；`touchWorker` 仅在
    `prevCount == 0 && !pen.inRange && !asleep`（所有手指/笔抬起且未休眠）时提交生效角度；
  - `publishFingers()` 在 `native_touch_seq` seqlock 临界区内同时发布
    `native_touch_rotated` 与 X/Y；`NativeHidInput::touchSend()` 在同一次 seqlock 校验中读取；
  - `penFrame()` 按生效旋转角同步旋转笔倾斜向量 `(tx, ty)` 与笔坐标，四向一致。

## 5. `iceland-rotated` 自动旋屏守护、4 KiB 签名与 Owner TrustCache

- 新增 [`tools/iceland-rotated/`](../tools/iceland-rotated)：
  - `iceland-rotated.m`：读取 `IcelandTelemetry` 的 `orientation-seq`/`orientation-edge`，
    250 ms 轮询；默认 `iceland-rotate=3`（0 关闭旋转、1 仅观察、2 旋转、3 旋转+触控），
    `iceland-rotate-map` 默认 `0,90,180,270`，`settle=600ms`、`interval=1000ms`，失败退避
    1s 递增到 60s；通过私有 MonitorPanel 旋转并用公开 `CGDisplayRotation` 回读；成功后写
    `touch-rotation`。同时监听 `org.iceland.rotated.prefs` 与 `org.iceland.power.prefs`，
    把 `ChargeLimit80` 同步到 `IcelandTelemetry` 的 `charge-limit-request`（80/0），
    即使 `iceland-rotate=0` 也持续运行该同步。
  - `org.iceland.rotated.plist` 为 LoginWindow/Aqua 全局 LaunchAgent；
    `build.sh [--check]` 默认输出到工作区根 `build/iceland-rotated/`，使用
    `codesign --force --sign - --pagesize 4096` 签名。
- **源码构建与 TrustCache 集成（P0）**：
  - `scripts/build-m5-userland.sh` 验证 `checkouts/ErhaiStatus@07e3f6b65348` 固定提交，
    以上游 `build.py` 编译；签名器 shim 将 `rcodesign` 映射为
    `codesign --pagesize 4096`；`scripts/checks/check-m5-macho.py` 解析 Mach-O
    `LC_CODE_SIGNATURE`/CodeDirectory，强制页指数 12（4096 字节）、ad-hoc 签名与
    40-hex CDHash 一致，并导出 `build/m5-userland/m5-userland-manifest.json` 与
    `cdhashes.txt`（缓存指纹相同则复用，`--force` 重建）。
  - `scripts/stage-m5-userland.py` 作为 `[payload.runtime].firmware_tools` 工具，把
    `ErhaiStatus.app`、`iceland-rotated`、plist、profile 与 `VERSION`/`NOTICE`/
    `cdhashes.txt` 放到 add-on 的 `firmware/ux/`；`build-boot-runtime.py:addon_hashes()`
    自动把两个 4 KiB 签名的 CDHash 追加进 `owner-trust.bundle`（`kernel.macho.trustcache`），
    解决 `amfi-only-platform-code = 1` 下 AMFI SIGKILL。
  - `scripts/m5-ux-tree.py` 统一生成安装树，`scripts/stage-m5-ux.sh` 的 `--check`
    从任意工作目录可用（绝对 `PROFILE_SRC`），`--stage DIR` 源码构建并落盘，
    `--install [DIR]` 可安装 `build/m5-ux` 或设备 `/private/var/ngpu/firmware/ux`。

## 6. 脚本与门禁接线

- 重新生成 `patches/m5/`：`iceland-board-m5.patch`、`iceland-m5-kernel.patch`、
  `iceland-sheng-m5.patch`、`iceland-shenghid-m5.patch`（不再包含 ShengFastRpc 修改，
  补齐 `IcelandFastRpc.cpp`、`IcelandSensorsVfs.h`、M5 staging 工具与 `IcelandSleep`）。
- `scripts/apply-m5-fixes.sh` 幂等应用补丁、复制 fixture、同步 assembled tree 的
  `iceland-wifi-dma-normal-nc.patch` 与 M5 staging 脚本并运行门禁。
- `scripts/checks/check-m5-config.py`（可执行）覆盖：board DMA 与工具、遥测/BootMailbox、
  限充即时响应/滞回/休眠守卫、ALS 线程安全与手动通知条件、OPD2513 SID/低 DMA/无全局 TLBI、
  SSCPACK1 流程、方向休眠重置、触控/笔旋转锁存/tilt/seqlock、源码构建/4 KiB 签名/
  TrustCache 接线、profile preference-toggle 与 daemon 同步、文档完整 boot args 与禁用旧流程。
- `scripts/check-inputs.sh` 新增 2c 段校验本机 `SSCPACK1` registry pack；`setup-workspace.sh`、
  `build-opensource.sh`、`build-full.sh` 均接入 M5 补丁与门禁。

## 7. 验证结果（离线）

| 项目 | 状态 | 证据 |
| --- | --- | --- |
| `apply-m0..m5-fixes.sh` | ✅ 通过 | 全部幂等退出 0（含 M5 新补丁与 assembled tree 同步） |
| `check-m5-config.py` | ✅ 通过 | `M5 gate: PASS (463 checks)` |
| `stage-m5-ux.sh --check`（`/tmp` 下） | ✅ 通过 | 任意工作目录执行通过 |
| `build-m5-userland.sh` | ✅ 通过 | `ErhaiStatus.app @ 07e3f6b65348` + `iceland-rotated` 均 `pageSize=4096` ad-hoc 签名；CDHash `367d849f2dcc87b9b92704801be254e7fef4f75c`、`eb679499fbff8cea666284fee1857901e5d4e1da` 写入 manifest 并纳入 TrustCache 追加验证 |
| `build-opensource.sh` | ✅ 退出码 0 | 内核 `kernel.macho` sha256 `56a7e7aeb9300c2ad7c6fb38358d1fb4a2f8189bd936e54b0d7dd842364ac537`，含 `IcelandTelemetry`/`iceland_orientation_sleep`/`IcelandFastRpc.o`（归档内无 `ShengFastRpc.o`）等 M5 符号 |
| `check-pac.py` | ✅ 通过 | 9 fixtures / 2985 vtable slots / 211 re-hashed discriminators；7 binaries / 265 Mach-O objects / 0 untyped PAC |
| `check-undef.py` | ✅ 通过 | 15 archives / 92176 kernel symbols，0 missing strong / 0 missing weak |
| `check-publishable.sh --all` | ✅ 通过 | 148 files checked，无二进制/原厂传感器配置/个人标识入库 |
| `board-identity.sh --status` | ✅ 通过 | `placeholders` |
| 传感器 pack 流程自测 | ✅ 通过 | 临时 `SSCPACK1` 打包、`check-sscpack1.py` 校验与 `stage-sensor-registry.py` staging 通过 |

Gate 6 真机启动时需同时提供完整 boot args：board 内置 `als=2`，其余本机参数至少包含
`adsp=2`（`als=2` 依赖它由 `IcelandAudioProbe` 拉起 `sheng_qrtr_start`）、
`battery=2`、`backlight=1`、`offline-hid-input=1`、`touch=4`、`touch-hid=1`、
`ethernet=1`、`wifi=3`、`bt=2`、`gpu-metal=1`（详见 runbook）。

（最终构建哈希、PAC/undef 数字与检查数量以本次复验输出为准。）

## 8. 当前限制与 Gate 6 前剩余项

1. Gate 6 全部真机项（ErhaiStatus 实机 UI、自动旋屏、触控/笔旋转、ALS 自动亮度、80% 充电
   停充/滞回与休眠守卫、SuperVOOC 温控、睡眠唤醒 Wi-Fi/BT/触控/背光、4+ 小时稳定性、
   Android Slot B 一键回退）必须在平板按 [`phase-m5-gate6-runbook.md`](phase-m5-gate6-runbook.md) 验收。
2. `inputs/sensors/registry.pack` 必须在本次真机提取（`./scripts/extract-opd2513-sensor-registry.sh`），
   原厂传感器配置与校准数据仅留本机 `inputs/`，不得提交。
3. 真机需确认 Owner TrustCache 生效后 `/Applications/ErhaiStatus.app` 与
   `/usr/local/libexec/iceland-rotated` 正常启动；若启动失败先比对
   `/Library/Application Support/iceland-macos/cdhashes.txt` 与本次 `build/boot.json`。
