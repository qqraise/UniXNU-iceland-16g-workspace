# Phase M3 实施记录（Wi-Fi 7 / AirDrop、Apple Account 与系统认证）

依据 [`plan_macos.md`](../plan_macos.md) Phase M3 执行，日期 2026-12-24。
真机验收步骤见 [`phase-m3-gate4-runbook.md`](phase-m3-gate4-runbook.md)。

## 1. 版本锁定与参考来源（`repos-m3.env`）

`repos.env` 末尾自动 `source repos-m3.env`：

| 用途 | 仓库 / 提交 | 使用方式 |
| --- | --- | --- |
| Apple Account / AirDrop / 蓝牙共存参考 | [`juniorWee/y700-gen5-macos`](https://github.com/juniorWee/y700-gen5-macos) `3aedc8ae7b2a` | `vmm-hide` 进程清单、随机序列号/MLB 注入、AirDrop 实机结论（仅取方法与配置事实） |
| AKS 改密 / `MinimalAppleSEP` 参考 | [`TongHuaQWQ/macOS-ForUke`](https://github.com/TongHuaQWQ/macOS-ForUke) `3cbf9850b6a5` | `dscl` 禁用自动 SecureToken（`AKS 0xe00002c7`）；`sep=3` 评估结论 |
| Wi-Fi 驱动 | `UniXNU/Ath12kWifi@aa9a1b024ffb`（M0 已锁定） | 软件 AWDL 协议/桥、70× 快速扫描、HE/EHT、block-ack/TWT、RX 批处理 |
| AWDL 中间件 | `UniXNU-sheng@7ef60815836d`（M0 已锁定） | `package/WifiAwdl.cpp`、`WifiAwdlCore.h`、`WifiAwdlIoucRing.h`、`LINK` 头文件（BSD-2-Clause-Patent）与 `ShengEthernet.cpp` awdl0 支持 |
| WMI hang / RX / 调度参考 | `mzakamin-hub/UniXNU-iceland@a059578f5718`（M2 已锁定） | 参考其 watchdog 语义；其恢复逻辑在未公开的定制 Ath12kWifi 对象内，无法直接拷贝 |

## 2. 无线增强（AWDL / AirDrop、快速扫描、RX 批处理与恢复）

### 2.1 软件 AWDL (`awdl0`)

- [`patches/m3/iceland-shengethernet-awdl.patch`](../patches/m3/iceland-shengethernet-awdl.patch)
  将 `checkouts/UniXNU-iceland/package/ShengEthernet.cpp` 升级为 pinned
  `UniXNU-sheng@7ef6081` 的完整实现（保留 OPD2513 的 `iceland_wifi_menu_uc_opened`
  与 `iceland_power_log` 钩子）：开机参数 `awdl=1` 时在 `IOResources` 上发布第二个
  `IOEthernetController`，接口 `awdl0` 带 `IO80211P2PInterface` /
  `IO80211VirtualInterfaceRole=AirLink` 与 `IFEF_AWDL` 等 eflags；en0 的
  `APPLE80211_CAP_AWDL` 位（bit 32）与 `VIRTUAL_IF_CREATE` 支持让 `wifip2pd`
  发现预挂载的 `awdl0`，并实现 Apple80211 用户客户端共享内存事件环（`IOUC event pipe`）。
- [`patches/m3/iceland-wifi-awdl-build.patch`](../patches/m3/iceland-wifi-awdl-build.patch)
  让 `build_wifi.py` 直接编译 pinned sheng 仓的 `package/WifiAwdl.cpp`（不复制源码），
  并把 `WifiAwdl.o` 链入 `libNativeLegacyDisplay.late.a`；
  [`iceland-wifi-awdl-legacy-build.patch`](../patches/m3/iceland-wifi-awdl-legacy-build.patch)
  为 `ShengEthernet.cpp` 增加 sheng 头文件搜索路径（`WifiAwdlIoucRing.h`）。
- [`patches/m3/iceland-wifi-awdl-runtime.patch`](../patches/m3/iceland-wifi-awdl-runtime.patch)：
  无线电进入 mission mode（`stage>=4`）后调用 `sheng_wifi_awdl_start(st.mac)`；
  对 `sheng_bt_set_awdl_coex` 提供 weak 默认实现（有蓝牙实现时自动覆盖），
  供 AWDL 信道 6 与蓝牙共存使用。
- [`patches/m3/iceland-wifi-awdl-net.patch`](../patches/m3/iceland-wifi-awdl-net.patch)：
  `IcelandWifiNet.cpp` 在 kPower 开/关路径同步 `sheng_wifi_awdl_radio_power()`，
  确保用户在菜单关闭 Wi-Fi 时 `awdl0` 一并停用。

### 2.2 快速扫描、RX 批处理、校验卸载与恢复

- **70× 快速扫描**：Ath12kWifi `aa9a1b0` 的 `tools/patches/ath12k-fast-scan-no-11d.patch`
  已在构建时应用（取消每次扫描的 11D stall、缩短 active/passive dwell、保留被动 802.11d
  国家学习）。M3 未新增重复补丁。
- **HE/EHT + block-ack + TWT**：pinned Ath12kWifi 采用主线 `cfg80211`/`mac80211`
  （含 `he.c`/`eht.c`/`agg-rx.c`）与 ath12k `ampdu_action`/TWT WMI 命令，不再需要
  mzakamin 在下游 station shim 中补的 TWT/BA 开关；`check-m3-config.py` 对上述路径做静态校验。
- **RX 批处理与校验卸载**：[`patches/m3/iceland-wifi-awdl-net.patch`](../patches/m3/iceland-wifi-awdl-net.patch)
  在既有 RX 批处理（`flush_rx`，每批 64 → 128 帧、预分配列表 16 → 64）基础上接入
  `NW_CSUM_RX_VALID` → `mbuf_set_csum_performed()`（IPv4/IPv6 TCP/UDP）以及 TX
  `nw_wifi_tx_packet_ex()` 硬件校验和请求（TCP/UDP v4/v6）与 `wakeNeeded` 唤醒。
  `ShengEthernet.cpp` 的 `getChecksumSupport()` 提供对应能力声明（`wifi-hw-csum=0`
  可关闭对照）。
- **WMI / 固件 stall 恢复（板级 watchdog）**：`IcelandWifiRuntime.cpp` 在原有 15 s
  RX 停滞断开逻辑上增加分级恢复（boot-arg `icewifi_recover=1` 默认开，`=0` 关闭）：
  2 分钟内累计 3 次 RX 停滞 → `nw_wifi_power(0)` + `sheng_wifi_awdl_radio_power(0)`
  停空调制解调器，300 ms 后 `nw_wifi_power(1)` 重新拉起，日志
  `iceland-wifi: recovery #N -> radio power cycle (off/on)`。这是 mzakamin WMI-hang
  恢复（其逻辑位于未公开的定制驱动对象内部）在本工作区开源 ABI 下的等价兜底。

## 3. Apple Account 适配（`vmm-hide` + 本机随机身份）

- **保留 `/defaults/vmm-present=1`，叠加 `vmm-hide`**：上游 macOS 26C5035r profile
  已包含 `macos-vmm-present-proc-filter.patch`（`PE_parse_boot_arg_str("vmm-hide")` +
  `proc_best_name` 匹配），AMFI / watchdogd / WindowServer 仍读取设备树虚机标记（避免
  等待 ApplePMGR/SEP），仅列名进程的 `kern.hv_vmm_present` 返回 0。`board.toml`
  `kernel_args` 新增 22 个进程、249 字节（≤255 上限）的 `vmm-hide` 列表：
  `adid,fairplayd,fairplaydeviceidentityd,akd,corebrightnessd,apsd,identityservicesd,imagent,AirPlayXPCHelper,AirPlayUIAgent,sharingd,rapportd,ControlCenter,wifip2pd,Weather,WeatherWidget,bluetoothd,BlueTool,AppleIDSettings,accountsd,appleaccountd,cdpd`。
- **ADT 身份占位符 + 本地注入**：`board.toml` 新增 `[adt.root.string]`：
  `model-number = "MRW03"`、`regulatory-model-number = "A3401"`、`region-info = "LL/A"`
  与两个非个人占位符 `serial-number = "<local-serial>"`、
  `mlb-serial-number = "<local-mlb>"`。`[adt.root.string]` 不再输出 ASCII `rom`
  （macOS Account/IDS/FairPlay 不读取该字段，6 字节 `4D1EDE05-38C7-4A6A-9CC6-4BCCA8B38C14:ROM`
  属于 NVRAM 变量，属性名超过 ADT 31 字节上限，需后续通过 CHRP NVRAM bank 注入）。
  [`scripts/board-identity.sh`](../scripts/board-identity.sh) 首次构建时用 `secrets`
  生成 `local/identity`（`0600`，已加入 `.gitignore`）：
  - 序列号 10 位 `OP` + 8 位 Base32 大写字母数字；
  - MLB 17 位 `OP` + 15 位 Base32 大写字母数字；
  - 第 3 字段 ROM 12 位大写十六进制（6 字节）仅保留在 `local/identity`，供后续
    CHRP NVRAM bank/启动后 `nvram` 写入使用，不进入 ADT 根节点。
  构建脚本（`build-opensource.sh` / `build-full.sh`）通过 `iceland_board_identity_begin`
  在构建期间注入 `serial-number`/`mlb-serial-number` 到 `board.toml`，EXIT/INT/TERM trap
  自动恢复占位符；任何真实值都不入库（`check-publishable.sh` 的 `local/` 前缀封禁与
  `check-m3-config.py` 双重校验）。

## 4. 改密修复（AKS 0xe00002c7）与 `MinimalAppleSEP` 评估

- [`patches/m3/unixnu-firstinit-securetoken.patch`](../patches/m3/unixnu-firstinit-securetoken.patch)
  修改 `scripts/make-macos-data-seed.py`（同步到已组装 tree）并扩展上游
  `tests/macos/test_seed_account.py`：
  - `add_user()` 写入的初始管理员记录在 `AuthenticationAuthority` 中直接携带
    `;DisabledTags;SecureToken`，使 OpenDirectory 直接更新 ShadowHash，不再尝试创建
    不受支持的 SecureToken/LocalPolicy AKS verifier；
  - 所有新 Data seed 安装 LaunchDaemon `com.iceland.firstinit`
    (`/Library/LaunchDaemons/com.iceland.firstinit.plist`, `RunAtLoad=true`,
    `LaunchOnlyOnce=true`) 与脚本 `/private/var/iceland/firstinit.sh`：**每次开机**幂等
    扫描 `/var/db/dslocal/nodes/Default/users/*.plist` 中全部 `uid>=501` 本地用户，
    仅对缺少 `DisabledTags;SecureToken` 的用户执行
    `dscl . -append /Users/<name> AuthenticationAuthority ';DisabledTags;SecureToken'`
    （已带标签时仅一次 `dscl` 读取，开销 <50 ms）；无一次性完成标记，因此 opendirectoryd
    未就绪导致失败会在下次开机自愈，同时也覆盖用户后续在系统设置中新建的本地账号。
  - 离线单元测试覆盖 `sh -n` 脚本语法、plist 字段、脚本无 `MARK` 跳过逻辑以及
    `add_user` 写入的 `authentication_authority` 标签。
  - 已有 Data seed 无需重建：按 Gate 4 手册在平板上对新用户各执行一次同一 `dscl` 命令即可。
- **`MinimalAppleSEP`（`sep=3`）评估结论**：参考 `macOS-ForUke` 实测，`sep=3` 需要
  `MinimalAppleSEP` 驱动 + `uke-sep-tool`/LaunchDaemon 在改密后 ~45 ms 内同步
  `SALTED-SHA512-PBKDF2` 校验器；缺少同步守护进程会触发 Fail-Closed，导致所有 GUI
  密码校验被拒绝，且其不含 FairPlay/BAA 证书，不能用于完整 Apple ID/iCloud 认证。
  本工作区基线 `MinimalAppleACM`（`acm=3`）已提供图形授权与改密所需的 fail-closed
  状态机，M3 默认保持 `sep` 关闭，仅保留上述评估结论供后续按需选配。

## 5. 脚本接线与静态门禁

- 新增 `scripts/apply-m3-fixes.sh`（幂等应用 7 份补丁、同步 tree seed 脚本并运行
  `scripts/checks/check-m3-config.py` 源码阶段校验），已接入 `setup-workspace.sh`、
  `build-opensource.sh`、`build-full.sh`。
- `scripts/checks/check-m3-config.py` 校验：XNU `vmm-hide` 补丁接线与匹配函数、
  `board.toml` 的 `awdl=1`/`icewifi_recover=1`/`vmm-hide`（长度/名单/重复项）、
  AMFI `vmm-present=1`、身份占位符与禁止 ASCII root `rom`、seed 每次开机幂等
  SecureToken 脚本与单测、AWDL 构建接线、en0 `IOBuiltin`/`IOPrimaryInterface` 与 10 进程
  sandbox 授权、`wifi-hw-csum`/链速/用户电源检查、AWDL 仅随 en0 启动与 PCIe quiesce。
  Ath12kWifi 源码级文件（`include/nw_abi.h`、`tools/patches/ath12k-fast-scan-no-11d.patch`、
  `tools/sources.txt`、`src/nw_mainline.c`）始终强校验；生成的 `out/ath12k-src/*` 与
  `out/mac80211/*` 仅在 `out/` 已存在或传入 `--require-ath12k-out` 时校验，避免干净克隆
  在 `build-ath12k-tuna.sh` 前死锁。`build-opensource.sh` 与 `build-full.sh` 在
  `build-ath12k-tuna.sh` 完成后追加 `check-m3-config.py --require-ath12k-out`。

## 6. 验证结果（本地静态/纯开源构建）

| 项目 | 状态 | 证据 |
| --- | --- | --- |
| `./scripts/apply-m3-fixes.sh` | ✅ 幂等 | 7 份补丁 `git apply` CLEAN，二次运行全部 `already applied` |
| `check-m3-config.py` | ✅ | `M3 gate: PASS`（22 names / 249 of 255 bytes） |
| `board-identity.sh` | ✅ | `--ensure` 生成 0600 `local/identity`；`--apply/--restore` 往返恢复占位符 |
| `test_seed_account.py` | ✅ 6/6 | 新增 `test_first_init_securetoken_helper`（`sh -n`、plist `RunAtLoad`/`LaunchOnlyOnce`、无 `MARK`、`dscl` 标签）与初始用户 `authentication_authority` 标签断言 |
| `check-publishable.sh --all` | ✅ | 107 files checked；临时 `git add -f local/identity` 被 `local/` 前缀拦截（退出码 1） |
| `./scripts/build-opensource.sh` | ✅ 退出码 0 | XNU 4K 内核链接成功（`kernel.macho` sha256 `ac935903...`）；`WifiAwdl.o` 编入 `libNativeLegacyDisplay.late.a`；`ShengEthernet` vtable 检查通过；构建流程内置 `check-m3-config.py --require-ath12k-out --allow-injected-identity` 通过；`check-pac.py`（7 binaries / 255 objects，0 untyped PAC）与 `check-undef.py`（15 archives，0 missing strong / 0 missing weak）全绿；内核 strings 含 `wifi-awdl: started awdl0`、`IO80211P2PInterface`、`IOPrimaryInterface`、`awdl start (wifi=%u)`、`wifi-hw-csum`、`iceland-wifi: recovery #%u -> radio power cycle`、`vmm-hide` |
| 身份注入回归 | ✅ | `build-opensource.sh` 注入后构建，退出时 EXIT trap 已恢复 `<local-serial>/<local-mlb>` 占位符（无 `rom` 根属性） |

## 7. 当前限制与 Gate 4 前剩余项

1. Gate 4 需真机（真实 GPU/触控固件、16GB FDT/DXE、Data seed、`unique_chip_id`）
   `fastboot boot boot.img` 验收，按 [`phase-m3-gate4-runbook.md`](phase-m3-gate4-runbook.md)
   核对 `awdl0`、`wifip2pd/sharingd/rapportd` 日志、双向 AirDrop、Apple Account 登录、
   系统设置改密与授权弹窗。
2. 无线 `WMI hang` 采用板级 radio power-cycle 兜底（`icewifi_recover=1`）；若真机出现
   固件 assert 无法通过断电重拉恢复，需基于 `mzakamin-hub` 定制对象继续补齐
   `ath12k_core_reset` 级恢复。
3. AirDrop `Contacts Only` 需要 Apple 证书（本机不具备），验收使用「所有人」；
   首次传输可能要求对端确认 6 位码。
4. `MinimalAppleSEP` 未启用（见 §4）；如后续需要 `sep=3`，须一并实现改密同步守护进程。


## 8. 验收后修复（对应 `docs/phase-m3-acceptance.md`）

### P0 #1 干净克隆 `Ath12kWifi/out/` 死锁
- `scripts/checks/check-m3-config.py` 拆分源码级与生成级校验：始终强校验
  `include/nw_abi.h`、`tools/patches/ath12k-fast-scan-no-11d.patch`、`tools/sources.txt`、
  `src/nw_mainline.c`；`out/ath12k-src/*` 与 `out/mac80211/*` 仅在 `out/` 存在或传入
  `--require-ath12k-out` 时严格校验；源码阶段缺失 `out/` 输出 `[SKIP]` 并 PASS。
  新增 `--allow-injected-identity` 供构建期（身份已注入时）复用校验。
- `scripts/build-opensource.sh` 与 `scripts/build-full.sh` 在 `build-ath12k-tuna.sh`
  完成后追加 `check-m3-config.py --require-ath12k-out --allow-injected-identity`。
- 模拟移走 `Ath12kWifi/out` 验证：源码阶段 `rc=0`（含 `[SKIP]`），`--require-ath12k-out`
  `rc=1`（明确报缺 `out/`），`apply-m0/m2/m3` 整链 `rc=0`；恢复 `out/` 后后置校验 PASS。

### P0 #2 `ShengEthernet.cpp` en0 属性与沙盒授权回退
- `patches/m3/iceland-shengethernet-awdl.patch` 更新：`!isAwdl` 的 `en0` 在
  `attachToDataLinkLayer`（unit 0）和 `start()` 均恢复
  `IOBuiltin=kOSBooleanTrue` 与 `IOPrimaryInterface=kOSBooleanTrue`；`awdl0` 保持不设
  `IOPrimaryInterface`。
- `NativeSandboxGrantProcess` 合并为 10 进程并集：
  `airportd,sharingd,wifivelocityd,wifip2pd,rapportd,WiFiAgent,networksetup,configd,ControlCenter,locationd`。
- `check-m3-config.py` 增加上述属性（含 `IOPrimaryInterface` 至少两处设置）与完整授权串的回归断言。

### P0 #3 `firstinit.sh` 无条件写 `$MARK` 导致修复永久失效
- `patches/m3/unixnu-firstinit-securetoken.patch` 移除 `FIRSTINIT_MARKER` 与一次性跳过逻辑；
  保留 `RunAtLoad=true` + `LaunchOnlyOnce=true`，每次开机幂等扫描全部 `uid>=501`
  本地用户（已带标签时仅一次 `dscl` 读取），失败 `exit 1` 下次开机自愈，并覆盖后续
  在系统设置中新建的本地账号。
- `tests/macos/test_seed_account.py` 新增离线单测：`sh -n` 语法、脚本含 `dscl . -append`
  与 `;DisabledTags;SecureToken` 且无 `MARK`、plist 的 Label/ProgramArguments/
  `RunAtLoad`/`LaunchOnlyOnce`、`add_user` 写入的 `authentication_authority` 标签。

### P1 #4 `wifi-hw-csum` 解析与链速上报
- `IcelandWifiNet.cpp` 在 `sheng_wifi_net_start()` 解析 `wifi-hw-csum` 并写入 `gHwCsum`；
  在 `on_link_update()` 与 `trafficLog()` 中调用 `sheng_ethernet_wifi_speed()`；
  `check-m3-config.py` 增加 `wifi-hw-csum` / `sheng_ethernet_wifi_speed` 断言。

### P1 #5 发布门禁封禁 `local/`
- `scripts/check-publishable.sh` 的 `FORBIDDEN_PREFIXES` 增加 `local/` 与
  `checkouts-ipados27/`；实测 `git add -f local/identity` 后 `--all` 报
  `BLOCK: local/identity` 并退出 1（随后 `git reset` 恢复索引）。

### P1 #6 移除无效 ADT ASCII `rom`
- 采用方案 A（与 `juniorWee/y700-gen5-macos` 对齐）：`board.toml` `[adt.root.string]`
  仅保留 `serial-number` / `mlb-serial-number` / `model-number` /
  `regulatory-model-number` / `region-info`，移除 `rom = "<local-rom>"`。
- `scripts/board-identity.sh` 仍生成 3 字段 `local/identity`（第 3 字段 12 hex = 6 字节
  ROM），但只注入 serial/MLB；ROM 留存供后续 CHRP NVRAM bank
  (`4D1EDE05-38C7-4A6A-9CC6-4BCCA8B38C14:ROM`) 使用。
- `check-m3-config.py` 校验 `[adt.root.string]` 不含 `rom`，并更新 notes/runbook。

### P2 #7 AWDL 启动范围与 `icewifi_recover` 电源边界
- `sheng_wifi_awdl_start(st.mac)` 移入 `if (mode >= 3u)` 块内（仅 `wifi>=3` 挂载 en0
  时启动 `awdl0`），日志修正为 `iceland-wifi: awdl start (wifi=%u)`。
- `IcelandWifiNet.cpp` 导出 `iceland_wifi_net_power_on()`；`IcelandWifiRuntime.cpp`
  恢复触发与 300 ms 后上电均检查用户 Wi-Fi 电源状态（用户已关闭时保持 off 并记录日志）。
- `iceland_wifi_pcie_quiesce()` 在 `wifiPcieQuiesceInternal()` 之前调用
  `sheng_wifi_awdl_sleep_quiesce()` 与 `sheng_wifi_awdl_radio_power(0)`。

### P2 #8 Runbook boot-arg 说明对齐
- `docs/phase-m3-gate4-runbook.md` §2 拆分为「`board.toml` 已内置」（`awdl=1`、
  `vmm-hide=...`、`icewifi_recover=1`、`acm=3`）与「需由运行参数/`unixnu.local.toml`
  传入」（`ethernet=1`、`wifi=3`、`bt=2`；注明蓝牙实际参数为 `bt=` 而非 `bluetooth=`），
  并给出 `unixnu.local.toml` 示例；§3.2/§3.4 同步修正。

### 复验结果（2026-12-24）
- `./scripts/apply-m0-fixes.sh && ./scripts/apply-m2-fixes.sh && ./scripts/apply-m3-fixes.sh`：退出码 0，M3 门禁 PASS（`out/` 缺失场景同样 PASS）。
- `./scripts/build-opensource.sh`：退出码 0；内核 sha256 `ac935903d3da...`；[2b/5] 后置 `--require-ath12k-out` PASS；PAC/undef 全绿。
- `/opt/homebrew/bin/python3 scripts/checks/check-m3-config.py --require-ath12k-out`：M3 gate PASS。
- `./scripts/board-identity.sh --status`：`placeholders`。
- `./scripts/check-publishable.sh --all`：`OK (107 files checked)`；强制暂存 `local/identity` 被拦截。
- `py_compile` + `unittest discover -s checkouts/UniXNU/tests/macos -p 'test_seed_account.py' -v`：6/6 OK。
