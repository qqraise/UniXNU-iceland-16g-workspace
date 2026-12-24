# Phase M5 Gate 6 真机验收手册

目标：验证 `plan_macos.md` Gate 6——ErhaiStatus 状态栏/快捷开关、80% 充电上限、
QSH ALS 防抖与环境光自动亮度、加速度计自动旋屏、触控/手写笔旋转、睡眠唤醒恢复、
SuperVOOC 温控与连续 4+ 小时稳定使用，以及一键重启回 Android Slot B。

> 全程先用 `fastboot boot boot.img` 内存启动，不刷写 GPT/UFS。分区备份、临时启动与
> 回退流程沿用 [`phase-m1-gate2-runbook.md`](phase-m1-gate2-runbook.md)。
> 所有闭源/个人测试输入只放 `inputs/`、`build/`、`local/`，不入 Git。

## 1. 前置产物与 staging

1. 真实闭源输入齐备（GPU/触控固件、16GB FDT/DXE、`unique_chip_id`、IPSW、视频固件）：

   ```sh
   ./scripts/check-inputs.sh
   ```

2. 从已 root 的 OPD2513 提取本机传感器配置与 registry，打包为机器本地 `SSCPACK1`
   （只写 `inputs/sensors/registry.pack`，永不入库）：

   ```sh
   ./scripts/extract-opd2513-sensor-registry.sh
   # 或预先拉取目录后：
   ./scripts/extract-opd2513-sensor-registry.sh --from-dir build/sensor-registry-extract/root --soc0 build/sensor-registry-extract/soc0.txt
   ./scripts/check-inputs.sh   # 2c 段应显示 [OK] registry.pack (... SSCPACK1, machine-local)
   ```

3. 确认 M5 源码补丁与静态门禁：

   ```sh
   ./scripts/apply-m5-fixes.sh
   python3 scripts/checks/check-m5-config.py
   python3 scripts/check-pac.py
   ```

4. 构建含 M5 的 boot.img（`./scripts/build-opensource.sh` 或完整 `./scripts/build-full.sh`）：

   ```sh
   ./scripts/build-full.sh
   ```

   构建期间 `stage-m5-userland.py`（`[payload.runtime].firmware_tools`）会自动执行
   `scripts/build-m5-userland.sh`：从 pinned `yzddmr6/ErhaiStatus@07e3f6b65348` 源码
   编译 `ErhaiStatus.app` 与 `iceland-rotated`，统一用 `--pagesize 4096` ad-hoc 签名，
   通过 `scripts/checks/check-m5-macho.py` 验证，并落到 boot add-on 的
   `/private/var/ngpu/firmware/ux/`。`build-boot-runtime.py:addon_hashes()` 会把两个
   40-hex CDHash 追加进 `owner-trust.bundle`（`kernel.macho.trustcache`），因此真机无需
   Gatekeeper 绕过或逐次人工信任；确认构建日志末尾有 `M5 gate: PASS`、`PAC check: OK`、
   `undef-check: OK`。

   主机侧单独构建/复验可用：

   ```sh
   ./scripts/build-m5-userland.sh --check
   ./scripts/build-m5-userland.sh
   ./scripts/build-m5-userland.sh --force
   ```

   输出在 `build/m5-userland/`：`m5-userland-manifest.json` 与 `cdhashes.txt` 列出全部
   可执行文件的 40-hex CDHash；`ErhaiStatus.app` 的 Info.plist 记录固定提交。

5. 如只做离线检查，可在宿主暂存同一棵安装树（不提交二进制）：

   ```sh
   ./scripts/stage-m5-ux.sh --stage build/m5-ux
   ```

   期望 `build/m5-ux` 包含：
   `usr/local/libexec/iceland-rotated`、`Library/LaunchAgents/org.iceland.rotated.plist`、
   `Library/Application Support/ErhaiStatus/profile.json5`、
   `Library/Application Support/iceland-macos/{VERSION,NOTICE,cdhashes.txt}`、
   `Applications/ErhaiStatus.app`。

6. 临时启动 macOS 后，以管理员终端从 TrustCache 对应的 add-on 安装树（或宿主复制的
   `build/m5-ux`）安装到系统：

   ```sh
   sudo ./scripts/stage-m5-ux.sh --install /private/var/ngpu/firmware/ux
   # 或：sudo ./scripts/stage-m5-ux.sh --install build/m5-ux
   ```

   安装前后可用 `scripts/checks/check-m5-macho.py` 复核
   `/Applications/ErhaiStatus.app` 与 `/usr/local/libexec/iceland-rotated` 均为
   `pageSize=4096`。确认 `/usr/local/libexec/iceland-rotated --probe` 可运行，
   `launchctl print gui/$(stat -f %u /dev/console)/org.iceland.rotated` 已加载；
   若 AMFI 仍终止应用，先核对安装的 CDHash 与本次 boot add-on 的
   `owner-trust.bundle`/`/Library/Application Support/iceland-macos/cdhashes.txt` 一致。

### 1.1 可选 UX 组件（本 Gate 不强制）

`baldur-osk`、`OPDTouchControl`/`opd-display-*`、`disbar` 为独立用户态组件，M5 默认不打包、
不修改 boot args；如需试用，单独按其发布说明签名安装，出现输入法/覆盖层问题时先卸载再复测
本 runbook 的内核与 ErhaiStatus 项。

## 2. 完整 boot args 与调试点

- `board.toml` 已内置：`als=2`（QSH 链路、ALS 闭环 + 方向传感器）、
  `awdl=1`/`vmm-hide=...`/`icewifi_recover=1`/`icecam=5`/`icevideo=1`/`icepen=1`/
  `native-ufs-wb=1`/`iceufs_reset=1`/`iceufs_trim=1`/`iceufs_q31=1`。
- Gate 6 真机本机 `unixnu.local.toml` / 运行参数必须同时提供完整集合：
  `adsp=2`（`als=2` 依赖它由 `IcelandAudioProbe` 在 ADSP 启动前拉起 `sheng_qrtr_start`）、
  `battery=2`、`backlight=1`、`offline-hid-input=1`、`touch=4`、`touch-hid=1`、
  `ethernet=1`、`wifi=3`、`bt=2`、`gpu-metal=1`（其余 M1–M4 参数见对应 runbook）。
- M5 可选参数：
  - `als=0|1|2`（默认 `als=2`）、`als-calm=<0..90>`（默认 40，0 为每个值都上报）、
    `iceorient=0|1`（默认 1，关闭方向传感器客户端）、
    `iceland-orient-axes=<a±x±y±z>`（默认 `a+y+x+z`，按实机四向校准）。
  - `charge-limit=<0|55..100>`、`icetelemetry=0|1`（默认 1）。
  - `iceland-rotate=0|1|2|3`（默认 3；0 仅关闭旋转，充电上限偏好同步仍运行）、
    `iceland-rotate-map=T,L,B,R`（默认 0,90,180,270）、
    `iceland-rotate-settle=MS`（默认 600）、`iceland-rotate-interval=MS`（默认 1000）。
  - 可临时传 `als=1` 观察原始光照/方向日志但不驱动背光/HID 闭环。

## 3. 启动与传感器注册表检查

```sh
log show --last 5m --predicate 'eventMessage CONTAINS "iceland-" OR eventMessage CONTAINS "sheng" OR eventMessage CONTAINS "opd-ufs"'
```

应看到（时序允许，`als=2` 下 1–5 s 内）：

- `iceland-adsp: starting ...`、`iceland-adsp: GLINK initialized!`
- `iceland-orient: sensor service 400 node=... port=...`、
  `iceland-orient: accel configured 25Hz suid=...`
- `iceland-hid: NativeHidInput(combined) started=1`、
  `iceland-hid: ShengAlsHidService started=1`
- `[telemetry] IcelandTelemetry=1 IcelandBootMailbox=1`
- `[backlight] KTZ8869 published as AppleARMBacklight ...`
- FastRPC 使用本机 pack 完成 `sensorspd` 注册（无 `AppsSMMU` TLBI 写入、无
  0xd0020000/0xd0030000 Device-GRE 对齐异常）；如失败确认 `registry.pack` 已由
  SSCPACK1 流程进入 `/private/var/ngpu/firmware/sensors/registry.pack`。
- 设备方向变化时：`iceland-orient: state=... edge=... seq=...`
- 旋转时：`iceland-rotated: edge up: ...` / `rotate ... -> ... degrees`
  / `touch rotation -> ... degrees`
- 睡眠/唤醒：`[backlight] system sleep -> panel dark`、
  `[backlight] wake restore after ...`、`iceland-touch: wake-event #...`。

## 4. 遥测与 ErhaiStatus 验收

1. IOKit 属性核对：

   ```sh
   ioreg -c IcelandTelemetry -r -l
   ioreg -c IcelandBootMailbox -r -l
   ioreg -c AppleSmartBattery -r -l | grep -A12 -E 'PowerTelemetryData|AdapterDetails'
   ```

   期望：
   - `cpu0-*`/`cpu1-*` 五个频率属性均有值且随负载变化；`cpu-temp-deci-c`、
     `gpu-temp-deci-c`、`skin-temp-mc` 非零合理；`cpu-speed-limit-pct`、`gpu-limit-mhz`
     在温控/低电量时下降；`charge-limit-percent`、`touch-rotation`、`orientation-edge`、
     `orientation-seq` 存在。
   - `IcelandBootMailbox`：`have-android=true`、`have-linux=false`，无残留 `pending-next`。
   - `AppleSmartBattery`：`PowerTelemetryData` 含 `SystemVoltageIn`/`SystemCurrentIn`/
     `SystemPowerIn`/`BatteryPower`/`SystemLoad`；接原装充电器时 `AdapterDetails`
     含 `Description=SuperVOOC`（`VOOC` 快充标识出现）。

2. 打开 ErhaiStatus：
   - 菜单栏显示 CPU/内存/实时网速/充电功率；展开面板显示 2P/6M 簇频率/占用、
     CPU/GPU/机身温度、GPU Adreno 840 频率与上限、亮度、电池健康/循环/温度、
     SuperVOOC 输入功率与快充徽标；版本区显示平台 `Phase M5` 与提交信息。
   - 若有值显示 `--`，检查对应 `IcelandTelemetry` 属性是否更新（500 ms 周期）；
     0 或负值按 ErhaiStatus 约定显示未设置。

## 5. 80% 充电上限验收

1. 在 ErhaiStatus 面板打开「Charge Limit 80%」（`preference-toggle`）：
   - 该开关写 `defaults read org.iceland.power ChargeLimit80` = 1 并发出
     `org.iceland.power.prefs`；`iceland-rotated` 同步写入 `charge-limit-request=80`；
   - 面板应显示正常的 80% 开关，而非单档 `100%` 误导行；
   - `ioreg -c IcelandTelemetry -r -l | grep charge-limit-percent` 应快速（无需等 15 s）
     变为 `80`；
   - `ioreg -c AppleSmartBattery -r -l | grep -E 'ChargeLimit|BaldurHoldCharge'` 对应
     `ChargeLimit=80`；SOC ≥80 时 `BaldurHoldCharge=true`，在 79% 的 2% 滞回区间仍保持 true；
   - 充电到 80% 后停止（`IsCharging` 转 false 或电流降到 taper，SuperVOOC 退出/降流），
     电池从 80% 掉到 78% 以下才重新允许充电。
2. 关闭开关：`charge-limit-percent=0`、`ChargeLimit=0`、`BaldurHoldCharge=false`，恢复充满。
3. **休眠快充守卫**：保持 80% 已达停充，插电锁屏/合盖进入 sleep 1 分钟再唤醒；休眠期间
   不得重新打开充电或切到 9V/5A，日志应出现
   `sleep fast-charge suppressed by charge-limit=80%`，唤醒后仍保持停充。
4. 对照：使用 boot-arg `charge-limit=80` 启动（或 `charge-limit=60`）验证启动参数生效，
   且 `iceland-rotated` 启动时把偏好回填为对应开状态；输入非法值（如 20/101）应被拒绝
   （`IORegistryEntrySetCFProperties` 返回错误或保持原值）。
5. 回归 M4 SuperVOOC：67W 充电时温度/电流 taper 正常，未触发 `unsafe` 硬关断误报；
   温度回到安全区间且未达上限时恢复充电。

## 6. 自动亮度与 ALS 防抖

1. 设置 → 显示器：出现「自动调节亮度」开关（`ShengAlsHidService` 发布
   `IOHIDEventService`，`Built-In=true`，`USB Manufacturer=OnePlus`，
   `kUSBContainerID` 与内建显示一致）。
2. 手遮/手电筒照射传感器：
   - 日志 `iceland-orient`/ALS HID 统计递增但 WindowServer 不应持续每帧重绘：
     观察 10 s，亮度只在光强持续变化 1.5 s（变亮）/3 s（变暗）后平滑过渡；
     小幅抖动（<40%）不触发淡入淡出。
   - `als-calm=0` 重启可看到每个光照值都上报（对照，用于确认防抖生效）。
3. 手动拖动亮度滑块后 5 分钟内 ALS 不应把亮度拉回（`sheng_als_notify_manual` 覆盖暂停）；
   开启 `ShengAlsHidService` 时 `corebrightnessd` 自动调光不应被误记为手动覆盖。
   系统睡眠/显示关闭后 ALS 样本被抑制（`als-hid`/`sheng_als` 计数），唤醒显示后恢复；
   连续调节亮度无 IOWorkLoop 竞态/崩溃。
4. `als=1` 对照：只观察日志，不自动改变背光；`als=0` 无 sensor 400/ALS 服务。

## 7. 自动旋屏与触控/手写笔旋转

1. 打开 ErhaiStatus「自动旋转」（`Locked=false`）：
   - 将平板依次转到上/左/下/右四个边朝上并保持 ≥0.6 s；
     `ioreg -c IcelandTelemetry -r -l | grep -E 'orientation-edge|orientation-seq'`
     的 `orientation-seq` 递增，`orientation-edge` 对应 `top/left/bottom/right`；
   - `CGDisplayRotation`（系统设置 → 显示器旋转值）与 `touch-rotation` 同步改变，
     `iceland-rotated` 日志记录 `rotate 0 -> 90 degrees ...` 与 `touch rotation -> 90 degrees`。
   - 在四个方向分别：拖动图标、双指缩放、Notes 书写、控制中心滑出位置、笔尖/倾斜/双键
     轨迹与手指一致；**拖拽或笔书写中途转动平板**：按住期间坐标不得跳点，所有手指与笔
     抬起后下一次触摸/笔才采用新方向（日志 `rotation request` 后跟 `rotation applied`）。
   - 锁定开关打开后转动平板：`orientation-seq` 仍更新但显示与触控保持锁定；关闭后恢复。
2. 命令行自检：

   ```sh
   /usr/local/libexec/iceland-rotated --probe
   /usr/local/libexec/iceland-rotated --set 90 --touch
   /usr/local/libexec/iceland-rotated --set 0 --touch
   ```

   `--probe` 应列出内建显示、MonitorPanel backend、当前 edge/seq 与 Locked 状态；
   `--set` 成功时 3 s 内回读角度一致并同步 `touch-rotation`。
3. 若方向名称与实际物理方向不符（例如转到左边却显示 right），不改配置/重启：
   在 boot-arg 添加 `iceland-orient-axes=a+x-y+z` 一类映射（可用不同符号/轴序试验），
   确认四向后写入本机 `unixnu.local.toml kernel_args`。
4. 若 MonitorPanel 不匹配（系统更新后）：

   ```sh
   log show --last 2m --predicate 'subsystem == "org.iceland.rotated"'
   /usr/local/libexec/iceland-rotated --probe
   ```

   backend 日志会说明缺失的类/方法类型；按 `docs/phase-m5-notes.md` 记录并更新 daemon。

## 8. 一键重启回 Android（Slot B）

1. `ioreg -c IcelandBootMailbox -r -l` 确认 `have-android=true`、`have-linux=false`；
   ErhaiStatus 面板底部显示 Android 按钮与 Next Boot/Cancel 逻辑。
2. 在 ErhaiStatus 点击 Android（Slot B）：
   - ErhaiStatus 写 `request-next=android` 并让 loginwindow 正常重启；
     日志应出现 `[bootmailbox] restart pending=android (PSCI reset returns Android Slot B)`；
   - 平板应稳定重启进入原厂 Android `_b` 槽位（不是 fastboot/900E）。
3. 从 Android 重新 `fastboot boot boot.img`（或原厂重启恢复）回到 macOS，确认 Data/Extra
   数据、ErhaiStatus profile、agent 与锁定偏好保留；重复一次确认 100% 可回切。
4. 对照取消逻辑：可通过 ErhaiStatus 面板或临时写
   `IORegistryEntrySetCFProperties(IcelandBootMailbox, {"request-next":"none"})`
   确认 `pending-next` 被清除；直接点击 Android 时 `pending-next=android` 在重启前有效。
   若出现 900E/卡 fastboot，按 `phase-m1-gate2-runbook.md` 抢救并保存 UFS 日志。

## 9. 睡眠唤醒、背光、无线与温控

1. 合盖/电源键睡眠 1–2 分钟再唤醒：
   - 背光恢复（`[backlight] wake restore ...`），无黑屏/闪烁；合盖时面板熄灭；
   - 触控/笔恢复（`iceland-touch: wake-event` 后手指与笔坐标正常）；
   - 方向传感器恢复：唤醒后防抖时间戳已重置，首帧噪声不会立即触发旋转；转动平板仍自动旋转；
   - Wi-Fi 自动重连（`ping 1.1.1.1`、Safari 打开网页），Bluetooth 键盘/耳机重连。
2. 反复睡眠/唤醒 10 次，日志中无 `iceland-touch` 恢复失败、无 `IcelandFastRpc`
   DMA/SMMU 错误、无 `iceland-adsp` GLINK 崩溃。
3. 低电量模式/温控：接原装充电器高负载充电 10 分钟，`cpu-speed-limit-pct`、GPU 上限下降，
   `SuperVOOC` 电流按温度 taper，`cpu-temp`/`gpu-temp` 不过热，机身无烫手/异常掉电。

## 10. 连续使用 4+ 小时稳定性

- 拔电或插电连续进行：办公（Pages/Notes/终端）、Safari 多标签与 4K 视频、蓝牙外设、
  相机、触控/手写笔、自动旋屏、睡眠唤醒至少各若干轮，累计 ≥4 小时。
- 验收判据：无 kernel panic/死锁/卡死；WindowServer 无持续淡入淡出掉帧；
  `log show --predicate 'eventMessage CONTAINS "panic"'` 无新增；`pmset -g log` 无异常睡眠断言；
  电量曲线合理；ErhaiStatus 读数持续更新；Android Slot B 一键切换保持 100% 可靠。

## 11. 失败时采集的证据

- 内核/驱动：`log show --last 10m --predicate 'eventMessage CONTAINS "iceland-" OR eventMessage CONTAINS "sheng" OR eventMessage CONTAINS "sheng_als" OR eventMessage CONTAINS "sheng_als_hid" OR eventMessage CONTAINS "opd-ufs"'`
- IOKit：`ioreg -c IcelandTelemetry -r -l > /tmp/telemetry.txt`、
  `ioreg -c IcelandBootMailbox -r -l`、`ioreg -c AppleSmartBattery -r -l`、
  `ioreg -c IOHIDDevice -r -l`（ALS/触控/笔）
- 旋屏/触控：`log show --predicate 'subsystem == "org.iceland.rotated"'`、
  `/usr/local/libexec/iceland-rotated --probe`、`ioreg -l | grep -E 'orientation|touch-rotation'`
- 电源：`pmset -g log`、`system_profiler SPPowerDataType`、`powermetrics --samplers cpu_power -i 1000`
- Android 回退失败：UFS rawdump/early-panic 日志与当前分区表（只读 `fastboot getvar` / `sgdisk -p`）。
