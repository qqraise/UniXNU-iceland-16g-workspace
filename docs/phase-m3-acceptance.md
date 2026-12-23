# Phase M3 验收报告与待修复项

验收范围：对照 [`plan_macos.md`](../plan_macos.md) Phase M3 与 [`docs/phase-m3-notes.md`](phase-m3-notes.md)、[`docs/phase-m3-gate4-runbook.md`](phase-m3-gate4-runbook.md)，独立审查所有补丁、脚本、静态门禁、纯开源构建产物及回归检查。

**验收结论：有条件不通过（需修复 3 项 P0 + 3 项 P1 后复验，再进入 Gate 4 真机实测）**

---

## 一、已实测通过的交付项

| 检查项 | 实测结果 | 证据 |
| --- | --- | --- |
| `scripts/apply-m3-fixes.sh` 幂等性 | ✅ 通过 | 7 份 `patches/m3/*.patch` 均显示 `already applied`；`iceland-board-m3-account-awdl.patch` 与 M1 `iceland-board-m1-boot-firmware.patch` 经双向顺序 dry-run 均无冲突；`apply-m0-fixes.sh` 正确兼容 M3 扩展后的 `on_rx_packet_ex` |
| XNU `vmm-hide` 过滤补丁 | ✅ 通过 | 上游 `profiles/os/macos-27.3-26C5035r/patches/xnu-12377/macos-vmm-present-proc-filter.patch` 已接入 `xnu/series`，使用 256 字节缓冲与 32 字节 `proc_best_name(req->p)`（长名如 `fairplaydeviceidentityd` 23B、`identityservicesd` 17B 均不会因 16B `p_comm` 截断） |
| `board.toml` 启动参数长度与语法 | ✅ 通过 | `vmm-hide` 22 个进程、249/255 字节；`/defaults/vmm-present=1` 保留给 AMFI；完整 `kernel_args` 拼接总长 513/1000 字节，全部满足 `payload.py:check_args` 正则 |
| 纯开源内核构建与二进制门禁 | ✅ 通过 | `kernel.macho`（`sha256: 7988986571e2a729...`）已包含 `WifiAwdl.o` 与更新后的 `ShengEthernet.o` / `IcelandWifiNet.o` / `IcelandWifiRuntime.o`；`strings` 命中 `wifi-awdl: started awdl0`、`IO80211P2PInterface`、`vmm-hide`、`icewifi_recover`；`check-pac.py`（8 fixtures / 2659 vtable slots / 7 binaries / 255 objects / 0 untyped PAC）与 `check-undef.py`（15 archives / 0 missing strong / 0 missing weak）全绿 |
| `make-macos-data-seed.py` 单元测试 | ✅ 通过 | `python3 -m py_compile` 与 `checkouts/UniXNU/tests/macos/test_seed_account.py`（5/5）通过 |
| 身份占位符恢复与发布门禁 | ✅ 通过 | `scripts/board-identity.sh --status` 为 `placeholders`；`scripts/check-publishable.sh --all` 通过（106 files checked） |
| `MinimalAppleSEP`（`sep=3`）评估 | ✅ 通过 | 结论合理，默认保持关闭、`acm=3` 基线不变 |

---

## 二、待修复项（按优先级）

### P0 — 阻塞干净克隆构建或导致真机核心功能回归（必须修复）

#### 1. 干净克隆构建链死锁：`apply-m3-fixes.sh` 在 `build-ath12k-tuna.sh` 运行前强依赖未生成的 `Ath12kWifi/out/`
- **涉及位置**：
  - `scripts/setup-workspace.sh:153-156`
  - `scripts/build-opensource.sh:27-44`
  - `scripts/build-full.sh:72-97`
  - `scripts/apply-m3-fixes.sh:74-77`
  - `scripts/checks/check-m3-config.py:185-198`
- **根因**：
  - `git -C checkouts/UniXNU-sheng/drivers/Ath12kWifi status --ignored -s` 证实 `out/` 是未入库的构建产物目录（`!! out/`），仅在执行 `./scripts/build-ath12k-tuna.sh` 后才会生成。
  - 但 `check-m3-config.py:187-190` 无条件检查 `Ath12kWifi/out/ath12k-src/{mac.c,wmi.c}` 与 `Ath12kWifi/out/mac80211/{he.c,eht.c}`，不存在即 `FAIL`。
  - `setup-workspace.sh`（第 156 行）、`build-opensource.sh`（第 28 行 vs 第 44 行）与 `build-full.sh`（第 72 行 vs 第 97 行）全部在 `build-ath12k-tuna.sh` **之前** 调用 `apply-m3-fixes.sh`，导致任意干净克隆执行 `setup-workspace.sh`、`build-opensource.sh` 或 `build-full.sh` 都会直接报错退出，永远无法走到编译 Ath12kWifi 的步骤。
- **修复要求**：
  - [ ] 调整 `scripts/checks/check-m3-config.py`：默认（源码阶段）始终强校验 `Ath12kWifi` 仓库内受版本控制的文件（如 `include/nw_abi.h`、`tools/patches/ath12k-fast-scan-no-11d.patch` 等）；对 `out/ath12k-src/*` 和 `out/mac80211/*` 增加 `--require-ath12k-out` 开关——当 `out/` 尚未生成且未传该开关时仅输出提示/跳过，当 `out/` 已存在或传入 `--require-ath12k-out` 时严格校验。
  - [ ] 在 `scripts/build-opensource.sh` 与 `scripts/build-full.sh` 的 `build-ath12k-tuna.sh` 完成之后追加一次 `check-m3-config.py --require-ath12k-out` 校验。

#### 2. `ShengEthernet.cpp` M3 补丁回退了 OPD2513 已有 `en0` 关键属性与 5 个 Wi-Fi UI/系统守护进程沙盒授权
- **涉及位置**：
  - `patches/m3/iceland-shengethernet-awdl.patch:513-532, 650-660`
  - `checkouts/UniXNU-iceland/package/ShengEthernet.cpp:513-532, 651-661`
- **根因**：
  - 补丁直接覆盖为 `UniXNU-sheng@7ef6081` 版本时，静默删除了两处 OPD2513 macOS 27.3 原有关键逻辑：
    1. **删除了 `en0`（`!isAwdl`）接口上的 `IOBuiltin` 与 `IOPrimaryInterface` 属性**（原 `ShengEthernet.cpp` 在 `controllerDidOpen` 与 `ShengEthernet::start` 均对 `en0` 设置了 `IOBuiltin=true`、`IOPrimaryInterface=true`）。缺少这两个属性不仅影响系统设置将 `en0` 识别为内置主网卡，更会直接破坏 Apple Account / App Store / FairPlay 对内置 `en0` MAC 地址的校验逻辑（经典 `en0` built-in 要求）。
    2. **将 `NativeSandboxGrantProcess` 从 9 个进程缩减为 5 个**：原值为 `"airportd,sharingd,wifivelocityd,wifip2pd,WiFiAgent,networksetup,configd,ControlCenter,locationd"`，M3 覆盖为 `"airportd,sharingd,wifivelocityd,wifip2pd,rapportd"`，丢失了 `WiFiAgent`、`networksetup`、`configd`、`ControlCenter`、`locationd`。由于 XNU `zzw-native-adreno-sandbox-grant.patch`（`native_sandbox_grant`）按精确进程名放行 `ShengWifiUserClient`，缺失上述 5 个进程将导致控制中心 Wi-Fi 菜单、`WiFiAgent`、`networksetup` 与定位服务打开 `ShengWifiUserClient` 时被沙盒以 `kIOReturnNotPermitted` 拒绝。
- **修复要求**：
  - [ ] 更新 `patches/m3/iceland-shengethernet-awdl.patch`：对 `!isAwdl`（`en0`）恢复 `IOBuiltin=kOSBooleanTrue` 与 `IOPrimaryInterface=kOSBooleanTrue`（`awdl0` 保持不设置 `IOPrimaryInterface`）。
  - [ ] 将 `interface->setProperty("NativeSandboxGrantProcess", ...)` 合并为并集：`"airportd,sharingd,wifivelocityd,wifip2pd,rapportd,WiFiAgent,networksetup,configd,ControlCenter,locationd"`。
  - [ ] 在 `scripts/checks/check-m3-config.py` 中增加回归断言，防止后续同步再次丢失 `IOPrimaryInterface` 或上述进程名。

#### 3. `firstinit.sh` 在 `opendirectoryd` 未就绪或尚无 `uid>=501` 用户时仍无条件写入 `$MARK`，导致 AKS 改密修复永久失效
- **涉及位置**：
  - `patches/m3/unixnu-firstinit-securetoken.patch:49-85`
  - `checkouts/UniXNU/scripts/make-macos-data-seed.py:243-297`
  - `docs/phase-m3-notes.md:83-89`
- **根因**：
  1. **失败后仍写完成标记**：若首次启动时 `opendirectoryd` 在 `10 × 2s = 20s` 重试窗口内尚未就绪，`pending` 为 `1` 退出循环后仍会执行 `/usr/bin/touch "$MARK"`，之后每次开机因 `[ -e "$MARK" ] && exit 0` 直接跳过，AKS `0xe00002c7` 修复永久失效且不会重试。
  2. **无用户时提前完成 + 文档承诺不符**：若 Data seed 未传 `--user`（走 Setup Assistant 新建首个账号），或用户后续在系统设置中新建额外本地管理员，首次开机早期运行 `firstinit.sh` 时目录中尚无新用户的 `uid>=501` plist，`pending` 保持 `0` 并立刻写入 `$MARK`；此后因 `$MARK` 已存在且 plist 含 `LaunchOnlyOnce: true`，**永远不会**再处理后续新建账号（与 `docs/phase-m3-notes.md:88` “同时覆盖用户后续在系统设置中新建的本地账号”矛盾）。
- **修复要求**：
  - [ ] 修复 `firstinit.sh` 逻辑（二选一，推荐方案 A）：
    - **方案 A（推荐）**：取消一次性 `$MARK` 跳过逻辑，保留 `RunAtLoad=true` + `LaunchOnlyOnce=true`，每次开机幂等扫描 `/var/db/dslocal/nodes/Default/users/*.plist` 中全部 `uid>=501` 用户，仅对缺少 `DisabledTags;SecureToken` 的用户执行 `dscl . -append`（已带标签时开销 <50 ms），真正覆盖后续新建用户且任何一次启动失败都会在下次启动自愈。
    - **方案 B**：若坚持单次标记，则仅当 `seen_users > 0 && pending == 0` 时才 `touch "$MARK"`，失败时返回非 0 退出码不写标记，并同步修正 `docs/phase-m3-notes.md` 中关于“覆盖后续新建账号”的描述。
  - [ ] 为 `add_first_init_securetoken()` 增加离线单元测试（验证脚本语法 `sh -n`、plist 字段与 `add_user` 写入的 `authentication_authority`）。

---

### P1 — 功能/安全缺陷（建议在 Gate 4 前修复）

#### 4. `IcelandWifiNet.cpp` 未解析 `wifi-hw-csum` boot-arg，导致 `wifi-hw-csum=0` 对照开关无效（另缺链速上报）
- **涉及位置**：
  - `patches/m3/iceland-wifi-awdl-net.patch:15-16, 26-54, 83-94`
  - `checkouts/UniXNU-iceland/package/wifi/IcelandWifiNet.cpp:179, 460-461, 555-563, 1277`
  - 对照上游：`checkouts/UniXNU-sheng/package/WifiNet.cpp:1311, 314, 1242`
- **根因**：
  - `ShengEthernet.cpp:568-570` 解析了 `PE_parse_boot_argn("wifi-hw-csum", ...)`，且 `docs/phase-m3-gate4-runbook.md` 指导通过 `wifi-hw-csum=0` 关闭 RX/TX 硬件校验和作吞吐与排障对照。
  - 但 `iceland-wifi-awdl-net.patch` 遗漏了 `sheng_wifi_net_start()` 中对 `wifi-hw-csum` 的解析（上游 `WifiNet.cpp:1311`），`gHwCsum` 永远为 `true`。传入 `wifi-hw-csum=0` 后，`apply_rx_csum()` 仍会对每个 RX 包调用 `mbuf_set_csum_performed(...)` 跳过 XNU 软件校验和检查，使该排障开关失效。
  - 另：`ShengEthernet.cpp` 新增了 `sheng_ethernet_wifi_speed()`，但 `IcelandWifiNet.cpp` 的 `on_link_update()` / `trafficLog()` 未调用它，Wi-Fi 7 >1 Gbps 链路在 macOS 接口层仍固定显示 1 Gbps。
- **修复要求**：
  - [ ] 在 `patches/m3/iceland-wifi-awdl-net.patch` 的 `sheng_wifi_net_start()` 中补齐 `{ uint32_t hwCsum = 1; PE_parse_boot_argn("wifi-hw-csum", &hwCsum, sizeof hwCsum); gHwCsum = hwCsum != 0; }`。
  - [ ] 建议同步在 `on_link_update()` 与 `trafficLog()` 中调用 `sheng_ethernet_wifi_speed()`（与上游 `WifiNet.cpp` 一致）。

#### 5. `check-publishable.sh` 未封禁 `local/` 目录，强行 `git add -f local/identity` 可绕过发布门禁
- **涉及位置**：
  - `scripts/check-publishable.sh:46-47, 81, 90-137`
  - `scripts/board-identity.sh:30`
- **根因**：
  - `local/` 虽然在 `.gitignore` 中，但 `check-publishable.sh` 的 `FORBIDDEN_PREFIXES` 仅包含 `('checkouts/', 'inputs/', 'out/', 'build/', '.cache/')`，缺少 `'local/'`；同时 `local/identity` 无扩展名（`ext == ''`），不会进入 `TEXT_EXT` 的 `SECRET_PATTERNS` 扫描（且其格式为空格分隔而非 `key = "..."`）。
  - 一旦误执行 `git add -f local/identity`，`check-publishable.sh`（pre-commit 与 `--all`）均会放行包含本机真实序列号/MLB/ROM 的文件。
- **修复要求**：
  - [ ] 在 `scripts/check-publishable.sh` 的 `FORBIDDEN_PREFIXES` 中加入 `'local/'`（建议一并加入 `'checkouts-ipados27/'` 以与 `.gitignore` 保持一致）。

#### 6. `[adt.root.string] rom = "<local-rom>"` 编码与位置不符合 Apple/macOS 规范
- **涉及位置**：
  - `patches/m3/iceland-board-m3-account-awdl.patch:15`
  - `scripts/board-identity.sh:66-76`
  - `checkouts/UniXNU/scripts/unixnu/devicetree.py:16, 258-274`
- **根因**：
  - `board.toml` 将 `rom = "<local-rom>"` 放在 `[adt.root.string]`，会被 `devicetree.py:265` 序列化为 ADT 根节点下 13 字节带 `\0` 的 ASCII 十六进制字符串 `/rom`。
  - macOS 的 Apple Account / IDS / FairPlay 并不会读取 ADT 根节点的 13 字节 ASCII 字符串 `/rom`：
    - 参考 `juniorWee/y700-gen5-macos`（`src/UniXNU-baldur/board.toml:127-132`），`[adt.root.string]` 仅放 `serial-number`、`mlb-serial-number`、`model-number`、`region-info`、`regulatory-model-number`，**不放** `rom`；
    - 传统的 6 字节二进制 ROM（`4D1EDE05-38C7-4A6A-9CC6-4BCCA8B38C14:ROM`）属于 NVRAM 变量（且该键名长达 40 字节，超过 ADT 属性名 31 字节上限 `devicetree.py:16`，无法直接写成 ADT 属性，只能通过 `nvram-proxy-data` CHRP NVRAM bank 或启动后 `nvram` 写入）。
  - 当前 `[adt.root.string] rom` 属于无效字段（甚至可能被期望 6 字节 `OSData` 的读取方误解析）。
- **修复要求**：
  - [ ] 明确选择并统一实现：
    - **方案 A（推荐，与 `juniorWee/y700-gen5-macos` 对齐）**：从 `[adt.root.string]` 移除无效的 ASCII `rom` 字段，仅保留已验证的 `serial-number` / `mlb-serial-number` / `model-number` / `regulatory-model-number` / `region-info`，并在文档说明如 Gate 4 实测 IDS/iMessage 需要 6 字节 `4D1EDE05-...:ROM`，再通过 CHRP NVRAM bank（`devicetree.py:empty_nvram_proxy`）注入 6 字节二进制 ROM。
    - **方案 B**：直接在 `devicetree.py` 的 `empty_nvram_proxy()`（或构建期 NVRAM 变量写入）中将 `local/identity` 的 6 字节二进制 ROM 写入 `4D1EDE05-38C7-4A6A-9CC6-4BCCA8B38C14:ROM`，同时移除 `[adt.root.string] rom`。
  - [ ] 同步更新 `scripts/board-identity.sh`、`scripts/checks/check-m3-config.py` 与 `docs/phase-m3-notes.md`。

---

### P2 — 健壮性与文档一致性（低风险，建议一并清理）

#### 7. `IcelandWifiRuntime.cpp` AWDL 启动范围与 `icewifi_recover` 电源状态边界问题
- **涉及位置**：
  - `patches/m3/iceland-wifi-awdl-runtime.patch:31-35, 58-76`
  - `checkouts/UniXNU-iceland/package/wifi/IcelandWifiRuntime.cpp:490-500, 577-596, 667-669`
- **根因**：
  1. `sheng_wifi_awdl_start(st.mac)` 位于 `if (mode >= 3u)` 块之外，在 `wifi=2`（仅扫描诊断、不挂载 `en0`）模式下也会启动 `awdl0`；且日志 `iceland-wifi: awdl start (awdl=%u)` 误传入了 `wifi=` 的 `mode` 变量而非 `awdl=` 值。
  2. `icewifi_recover` 触发 `nw_wifi_power(0)` 后设置 `recoverOffAtMs = now + 300ULL`，300 ms 后无条件调用 `nw_wifi_power(1)` 与 `sheng_wifi_awdl_radio_power(1)`，未检查用户是否已通过菜单关闭 Wi-Fi（`IcelandWifiNet` 的 `gPower`），可能导致软件状态与射频状态脱节。
  3. `iceland_wifi_pcie_quiesce()`（关机/重启路径）未在 quiesce PCIe 前调用 `sheng_wifi_awdl_radio_power(0)` / `sheng_wifi_awdl_sleep_quiesce()`。
- **修复要求**：
  - [ ] 将 `sheng_wifi_awdl_start(st.mac)` 移入 `if (mode >= 3u)` 内，修正日志文案为 `wifi=%u`。
  - [ ] 导出 Wi-Fi 用户电源状态检查（或仅在 `gPower` 为开时执行 recovery 上电），并在 `iceland_wifi_pcie_quiesce()` 中先停用 AWDL。

#### 8. `docs/phase-m3-gate4-runbook.md` boot-arg 说明与 `board.toml` 实际内置列表不一致
- **涉及位置**：
  - `docs/phase-m3-gate4-runbook.md:33-46, 68`
  - `checkouts/UniXNU-iceland/board.toml:148-171`
- **根因**：
  - Runbook §2 标题称“关键 boot args（`board.toml` 已内置）”并将 `wifi=3` 列入其中，§3.2 又提到确认 `bluetooth=1`；但 `board.toml` 实际 `kernel_args` 并未包含 `wifi=3`、`ethernet=1` 或 `bluetooth=1`（`ShengEthernet.cpp:796` 与 `IcelandWifiRuntime.cpp:674` 在未显式传入 `ethernet=1` / `wifi>=3` 时直接返回）。
- **修复要求**：
  - [ ] 在 `docs/phase-m3-gate4-runbook.md` §2 明确区分 `board.toml` 已内置参数（`awdl=1`、`vmm-hide=...`、`icewifi_recover=1`、`acm=3`）与需由运行参数/`unixnu.local.toml` 传入的子系统开关（`ethernet=1`、`wifi=3`、`bluetooth=1` / 对应蓝牙参数），若 `board.toml` 打算默认启用则一并补齐。

---

## 三、修复完成后的复验清单

完成上述修复后，请依次执行以下命令复验：

```sh
# 1. 模拟 Ath12kWifi/out 缺失场景验证干净克隆不死锁（临时移走或在新目录验证）
./scripts/apply-m0-fixes.sh && ./scripts/apply-m2-fixes.sh && ./scripts/apply-m3-fixes.sh

# 2. 完整纯开源构建 + Ath12k out 后置校验 + PAC / undef 门禁
./scripts/build-opensource.sh
/opt/homebrew/bin/python3 scripts/checks/check-m3-config.py --require-ath12k-out

# 3. 验证身份占位符恢复与发布门禁（含 local/ 拦截）
./scripts/board-identity.sh --status
./scripts/check-publishable.sh --all

# 4. 验证 Data seed 脚本语法与上游账号单测
/opt/homebrew/bin/python3 -m py_compile checkouts/UniXNU/scripts/make-macos-data-seed.py
/opt/homebrew/bin/python3 -m unittest discover -s checkouts/UniXNU/tests/macos -p 'test_seed_account.py' -v
```
