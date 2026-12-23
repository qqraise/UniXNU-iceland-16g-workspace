# Phase M3 Gate 4 真机验收手册

目标：验证 `plan_macos.md` Gate 4——Wi-Fi 7 稳定高速联网、与 iPhone/Mac 双向 AirDrop
传文件成功、Apple Account 登录与基础 iCloud 同步通过、系统设置改密与授权正常。
所有镜像先 `fastboot boot` 内存启动，不写 GPT/UFS；分区备份与回退严格沿用
[`phase-m1-gate2-runbook.md`](phase-m1-gate2-runbook.md)。

## 1. 前置产物

1. 真实闭源输入齐备并通过 `./scripts/check-inputs.sh`（GPU/触控固件、16GB FDT/DXE、
   `unique_chip_id`、`unixnu.local.toml` 的 IPSW/dtb），M1 的 Data seed 流程可用。
2. 应用 M3 修复并做静态门禁：

   ```sh
   ./scripts/apply-m3-fixes.sh
   ./scripts/board-identity.sh --status      # 应为 placeholders；首次构建会自动生成 local/identity
   ```

3. 首次安装（生成新 Data seed）时，seed 会自动安装首启 SecureToken 修复；完整构建
   以真实输入重建内核/boot.img：

   ```sh
   ./scripts/build-full.sh --init-data      # 首次安装
   # 或已有 Data seed 时：
   ./scripts/build-full.sh
   ```

   确认 `kernel/kernel.macho` 为当前构建、`check-pac.py` / `check-undef.py` 全绿，
   且构建结束后 `checkouts/UniXNU-iceland/board.toml` 的 `[adt.root.string]` 已恢复为
   `<local-serial>/<local-mlb>/<local-rom>` 占位符。

## 2. 关键 boot args

### 2.1 `board.toml` 已内置（随镜像自动生效）

- `awdl=1` 发布 `awdl0` 并让 `wifip2pd` 发现 AWDL 能力。
- `vmm-hide=...`（22 个进程，249 字节）使账号/AirDrop/push/Weather 守护进程隐藏虚机标记；
  AMFI 继续读取 `vmm-present=1`。可用 `vmm-hide=0` 重启作对照（Apple Account/AirDrop 应失败）。
- `icewifi_recover=1`（默认）在 2 分钟内 3 次 RX 停滞时执行 radio power-cycle 恢复；
  `=0` 可关闭作对照。
- `acm=3`（现有 MinimalAppleACM）；**不要**添加 `sep=3`（见 notes §4）。

### 2.2 需由运行参数 / `unixnu.local.toml` 传入的子系统开关

`board.toml` 未默认开启 Wi-Fi / en0 / 蓝牙驱动，Gate 4 镜像需通过
`unixnu.local.toml` 的 `[build] kernel_args`（或 `unixnu build --kernel-arg`）补入：

- `ethernet=1`：`ShengEthernet.cpp` 创建 `en0` 与 `awdl0` 控制器（缺失时 en0/awdl0 都不存在）。
- `wifi=3`：启动 PCIe0 + WCN7860 + Ath12kWifi 并挂载 `en0` 数据面与 `awdl0`
  （`wifi=2` 仅电台/扫描诊断，不挂 en0、不启动 awdl0；`wifi=4` 等同完整路径可按需自检）。
- `bt=2`：启动 WCN7860 蓝牙（`IcelandBluetoothProbe.cpp` 读取的实际参数名是 `bt=`，
  不是 `bluetooth=`）；AirDrop 邻居发现/广播需要蓝牙开启。
- 对照开关（可选）：`wifi-hw-csum=0` 关闭 RX/TX 硬件校验和；`icewifi_recover=0` 关闭恢复；
  `vmm-hide=0` 关闭虚机隐藏。

示例 `checkouts/UniXNU/unixnu.local.toml`：

```toml
[build]
kernel_args = ["ethernet=1", "wifi=3", "bt=2"]
```

## 3. 验收步骤

### 3.1 Wi-Fi 7 联网与吞吐

1. 进入桌面，系统设置 → 无线局域网连接 6 GHz / 5 GHz / 2.4 GHz 网络；确认菜单显示
   连接、获取 IP、Safari 可访问网页。
2. 终端 `ifconfig en0`、`networksetup -getairportnetwork en0`、`ping` 网关/公网；
   观察日志：`iceland-wifi: MISSION MODE UP`、`Phase 3 attaching en0 data plane`、
   `iceland_wifi: link ... freq ... rssi ... tx ...`，无持续 `wifi: rx stall` 或
   `wmi command ... timeout`。
3. 吞吐测试（iPerf3 或大文件下载）：确认 RX 批处理统计（`wifi-net: rx batches ...`）
   与硬件校验和生效；对比 `wifi-hw-csum=0`。确认 70× 快速扫描下菜单扫描明显快于基线。
4. 若模拟 AP 消失/固件卡死：确认 15 s RX 停滞日志后自动断开，重连失败累计 3 次时出现
   `iceland-wifi: recovery #1 -> radio power cycle (off)` → `(on)`，随后自动重新关联。
   `icewifi_recover=0` 时只断开不 power-cycle。

### 3.2 AirDrop（awdl0）双向传输

1. 日志确认：`wifi-awdl: started awdl0 mac=...`、`wifip2pd opened awdl0's request channel`
   （或 `awdl0 is there`）；`ifconfig awdl0` 存在且带 `AWDL` 标志。
2. 手机/Mac 与平板均在「所有人」可见（Contacts Only 需 Apple 证书，本机不具备）；
   Finder → AirDrop 应能看到对端，`log stream --predicate 'process == "wifip2pd" OR process == "sharingd" OR process == "rapportd"'`
   观察 `AWDL on`、`a peer is reachable, ... dBm -> 0`。
3. 双向各传至少一个文件（平板→iPhone/Mac，反向），首次传输按对端提示确认 6 位码。
4. 失败排查：`vmm-hide` 缺失时 `wifip2pd` 报 “because virtual machine does not support
   Wi-Fi”；蓝牙未开启时 AirDrop 窗口无法激活 AWDL，确认已传 `bt=2` 且蓝牙正常。

### 3.3 Apple Account / iCloud

1. 确认序列号/MLB/ROM 来自本机 `local/identity`（构建时注入），非仓库占位符或他人值：
   `ioreg -l | grep -E 'serial-number|mlb-serial-number|IOPlatformUUID'`（只在本机查看，
   不要把真实值贴到日志/工单）。
2. 系统设置 → Apple Account 登录（密码 + 验证码）；观察日志中 `vmm-hide` 相关
   `native_vmm_hide_hits` / `adid`、`akd`、`identityservicesd` 不因虚机退出。
3. 基础 iCloud 同步：通讯录/备忘录/钥匙串（任选 1–2 项）与 App Store 可访问。
4. 对照：`vmm-hide=0` 启动应表现为登录/验证失败（用于确认过滤链路）。

### 3.4 系统设置改密与授权弹窗

1. 确认新 Data seed 已装首启 helper：`ls -l /private/var/iceland/firstinit.sh`
   与 `/Library/LaunchDaemons/com.iceland.firstinit.plist` 存在；该 helper 每次开机幂等
   扫描（无一次性 marker），首次启动后可执行
   `sudo launchctl kickstart -k system/com.iceland.firstinit` 立即重跑，并用
   `dscl . -read /Users/unixnu AuthenticationAuthority | grep DisabledTags` 确认标签已写入；
   `/var/log/iceland-firstinit.log` 无持续失败。
2. 已有 seed 未包含脚本时，手动执行一次：
   ```sh
   sudo dscl . -append /Users/unixnu AuthenticationAuthority ";DisabledTags;SecureToken"
   ```
3. 系统设置 → 用户与群组修改 `unixnu` 密码，应成功且不再出现
   `AKS Code: 0xe00002c7` / `ODErrorCredentialsOperationFailed`；`passwd` 验证一致。
4. 触发管理员授权弹窗（系统设置解锁、安装/删除应用、`sudo` GUI 提示），确认
   MinimalAppleACM 授权成功；错误密码被拒。
5. 回归：重启后仍可登录新密码；`acm=3` 下无 `AKS 0xe00002c7` 相关日志。

### 3.5 回归

- `hw.memsize` 仍约 13.5 GiB；`diskutil list` Data 仍 `(internal, physical)`；
  Wi-Fi/BT/触控/背光/GPU/休眠唤醒无回归；PSCI 重启回 Android `_b` 正常。
- `./scripts/check-m3-config.py` 与 `./scripts/check-publishable.sh --all` 仍通过。

## 4. 失败时需采集的证据

- 内核日志（UFS early-panic / serial / `log show --last 10m`）中
  `iceland-wifi:`、`wifi-awdl:`、`wifi-net:`、`ath12k`、`wmi command`、`vmm-hide`、
  `recovery #` 相关行。
- `ifconfig en0 awdl0`、`ioreg -l -w0 | grep -E 'awdl|IO80211|IOInterfaceName'`、
  `sysctl kern.hv_vmm_present`（各进程视角见日志）。
- `log show --predicate 'process IN {"wifip2pd","sharingd","rapportd","airportd","adid","akd","identityservicesd","appleaccountd"}'`
  最近 10 分钟（注意打码序列号/账号）。
- `sudo /usr/local/bin/uke-sep-tool status`（若日后启用 `sep=3`；默认未启用）。
