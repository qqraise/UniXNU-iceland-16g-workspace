# Phase M0 验收记录与待修改项清单

- **验收对象**：[`plan_macos.md`](../plan_macos.md) Phase M0（上游底座升级、质量止血与静态门禁）
- **验收日期**：2026-12-24
- **验收结论**：**有条件通过**（核心补丁、上游锁定、静态门禁与 Gate 1 纯开源全量编译均已实测通过；检出 **1 项必修阻断缺陷** + **2 项建议收口项** + **1 项后续阶段备忘**）

---

## 一、已通过项摘要（复测证据）

- **上游版本锁定**：`UniXNU@6a8a3639b16b`、`Ath12kWifi@aa9a1b024ffb`、`NativeMetal@7b8620cbd28a`、`UniXNU-sheng@7ef60815836d`、`GopFramebuffer@53f49cd506aa` 均已正确检出。
- **四层 XNU 补丁**：`185/185` 补丁 0 冲突应用，`porting-record.py check` 通过（13 areas）。
- **质量修复生效**：
  - `GuangYiDing/UniXNU#1` 已合入 `xnu-work/osfmk/vm/vm_shared_region_pager.c`。
  - `GuangYiDing/RamBlock#1` 独立单测 `Test/protocol.cpp` 编译运行 `PASS`，且 `"Protocol Characteristics"` 已编入 `kernel.macho`。
- **静态门禁与 Gate 1 端到端**：
  - `./scripts/apply-m0-fixes.sh` 二次重跑完全幂等。
  - `./scripts/build-opensource.sh` 端到端执行退出码 `0`（耗时 1m5s）：
    - `check-publishable.sh --all`：`OK`
    - `check-pac.py`：8 份 ABI JSON、2659 vtable slots、211 SipHash 判别子、7 产物 254 对象，**0 untyped PAC**
    - `check-undef.py`：15 静态库、91650 内核符号、**0 missing strong / 0 missing weak**（`undef-allowlist.txt` 为空）
    - 产出 6 个 EFI、128 个 `arm64e` `Ath12kWifi` `.o`、12 个内核归档及 native-only `kernel.macho`（`sha256: 06283f45cafdf28d31d84371e07955330adacd929e668d0b53aa2b8744f80afb`）。

---

## 二、待修改项清单

### [P0 · 必修阻断] `scripts/setup-workspace.sh` 子模块锁定必挂 & `tree` 顺序颠倒

- **位置**：[`scripts/setup-workspace.sh`](../scripts/setup-workspace.sh) 第 45–51 行、第 86–88 行、第 108–113 行
- **问题描述**：
  1. `checkout_pin()` 第 48 行使用 `if [ ! -d "$dir/.git" ]; then` 判断仓库是否存在，但第 86 行调用其锁定 git 子模块 `checkouts/UniXNU-sheng/drivers/Ath12kWifi`。子模块目录下的 `.git` 是**普通文件**（`-rw-r--r--`，内容为 `gitdir: ...`）而非目录，导致运行 `./scripts/setup-workspace.sh` 时必然报错退出。
  2. 第 108–113 行先执行 `./unixnu tree` 后执行 `scripts/apply-m0-fixes.sh`，导致刚初始化完成的 `out/.../tree` 中仍是未打 M0 补丁的旧源码/补丁副本（直到后续运行 `build-opensource.sh` 才会被刷新）。
- **修改要求**：
  - [ ] 将 `checkout_pin()` 第 48 行改为 `if [ ! -d "$dir/.git" ] && [ ! -f "$dir/.git" ]; then`（与 `scripts/build-ath12k-tuna.sh` 第 26 行保持一致）。
  - [ ] 调整执行顺序：先执行 `"$WS_ROOT/scripts/apply-m0-fixes.sh"`，再执行 `./unixnu tree`（或确认 `apply-m0-fixes.sh` 完成后重新同步 `tree`）。
- **复测方法**：在当前工作区直接运行 `./scripts/setup-workspace.sh`，确认退出码 `0` 且 `tree/` 内包含 `RamBlock#1` 与 `UniXNU#1` 修复。

---

### [P1 · 建议修复] `scripts/check-inputs.sh` 对全零占位触控固件误报 `[OK]`

- **位置**：[`scripts/check-inputs.sh`](../scripts/check-inputs.sh) 第 40–47 行
- **问题描述**：
  - 当前 `inputs/touch-fw/FW_NT36536_HUAXING.img` 为 **4096 字节全 `0x00` 占位文件**，但 `check-inputs.sh` 仅检查文件存在即输出 `[OK]`。
  - 进入 Phase M1 真机打包时存在误把占位触控固件编入 `libNativeLegacyDisplay.late.a` 的风险。
- **修改要求**：
  - [ ] 在 `check-inputs.sh` 中对 `FW_NT36536_HUAXING.img` 增加真实性校验：至少校验文件大小大于占位阈值（真实 `NT36536` 固件通常 ≥ 64 KiB）且内容非全零（或支持配置已知真实 SHA-256 校验），命中占位文件时输出 `[PLACEHOLDER]` / `[MISMATCH]` 并计入 `miss`。
- **复测方法**：保留当前 4096B 全零文件运行 `./scripts/check-inputs.sh`，确认触控固件项被拦截并计入 `missing/mismatch`。

---

### [P2 · 轻微收口] 新增脚本权限与 `check-undef.py` 注释一致性

- **位置**：
  - [`scripts/apply-m0-fixes.sh`](../scripts/apply-m0-fixes.sh)
  - [`scripts/check-pac.py`](../scripts/check-pac.py)
  - [`scripts/check-undef.py`](../scripts/check-undef.py)（第 15 行 docstring）
  - [`scripts/check-publishable.sh`](../scripts/check-publishable.sh)
- **问题描述**：
  1. 上述 4 个新增脚本文件权限为 `0711`（`-rwx--x--x`），与仓库其余脚本的 `0755` 不一致。
  2. `scripts/check-undef.py` 顶部 docstring 写明 `Exit 1 on any missing strong symbol or duplicate strong definition.`，但实际实现因 `corecrypto` / `RamBlock` 归档存在预期重叠，对 duplicate 仅输出 `INFO` 不退出 1，且对 missing weak 也会退出 1，文档与代码行为不一致。
- **修改要求**：
  - [ ] 统一执行 `chmod 755 scripts/apply-m0-fixes.sh scripts/check-pac.py scripts/check-undef.py scripts/check-publishable.sh`。
  - [ ] 更新 `scripts/check-undef.py` 顶部 docstring，准确说明：缺失 strong 或 weak 符号时退出 `1`，归档间重复符号仅作为 `INFO` 提示（预期重叠）。

---

### [备忘 · 供 Phase M1/M5 留意] `arm64_platform_idle_*_hook` 弱钩子占位副作用

- **位置**：[`patches/m0/upstream-pin-weak-hooks.patch`](../patches/m0/upstream-pin-weak-hooks.patch)
- **说明**：
  - 为满足 `ld-classic` 不允许未解析 `weak_import` 的约束，该补丁定义了 `arm64_platform_idle_enter_hook = nullptr` 与 `arm64_platform_idle_resume_hook = nullptr`。
  - 当前默认 `armcpu-psci-idle=0` 下完全安全；但后续若开启 `armcpu-psci-idle=1`，`ArmCpu.cpp:747` 会因 `&arm64_platform_idle_enter_hook` 非空而误判 XNU 支持该钩子并置 `gPsciIdleInstalled = true`。
- **处理建议**：
  - [ ] 在 `patches/m0/upstream-pin-weak-hooks.patch`（或 `docs/phase-m0-notes.md`）中补充该限制说明；未来引入真实 XNU 平台休眠钩子补丁时同步移除该占位定义。

---

## 三、修改完成后的最终复验命令

全部待修改项完成后，依次运行以下命令均通过即可正式关闭 Phase M0 并提交：

```sh
./scripts/setup-workspace.sh
./scripts/build-opensource.sh
./scripts/check-publishable.sh --all
./scripts/check-inputs.sh || true   # 确认占位触控固件不再误报 [OK]
```
