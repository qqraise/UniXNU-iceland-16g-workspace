# Phase M1 验收记录与待修复项清单

> **后续状态更新（2026-12-26）**：本文件记录的是 2026-12-24 的离线预审（当时真机闭源输入尚未提取）。此后 P0 #1–#3、P1 #4–#5、P2 #6 均已处理，真实闭源输入齐备（`./scripts/check-inputs.sh` 9/9 OK），真机 Gate 2 已通过；最终验收结果见 [`phase-m1-notes.md`](phase-m1-notes.md) §5 与 [`plan_macos.md`](../plan_macos.md) Phase M1。

- **验收对象**：[`plan_macos.md`](../plan_macos.md) Phase M1（UEFI 16GB 闭环与真机无损冷启基线）及 Phase M0 遗留项关闭复核
- **验收日期**：2026-12-24
- **验收结论**：**未通过**（Phase M0 全部遗留项已关闭，M1 预链接内核与静态门禁基础扎实；但实测检出 **3 项必修 P0 阻断缺陷** + **2 项 P1 建议修复** + **1 项 P2 轻微收口**，3 项 P0 均会在真机输入就绪后首次提取/构建时必挂，需在进入真机 Gate 2 前修复）

---

## 一、已通过项摘要（复测证据）

- **Phase M0 遗留项全闭环**：
  - `scripts/setup-workspace.sh` 已修子模块 `.git` 判断（支持文件/目录）及 `apply-m0-fixes.sh` → `./unixnu tree` 执行顺序。
  - `scripts/check-inputs.sh` 已能将 4096B 全零 `FW_NT36536_HUAXING.img` 拦截为 `[PLACEHOLDER]`。
  - `apply-m0-fixes.sh`、`check-pac.py`、`check-undef.py`、`check-publishable.sh` 权限已统一为 `0755`，`check-undef.py` docstring 已同步。
- **Apple kernelcache 预链接**：`kernel/kernel.macho` 实测为 `137 MiB` `Mach-O 64-bit arm64e`（`MH_FILESET`，`sha256: 5dbfebb6ddb516ea...`），`kernelcache_sha256 = d1003b51...` 匹配，排除 `AppleCredentialManager` 生效；预链接后 `check-pac.py`（2659 slots / 0 untyped PAC）与 `check-undef.py`（0 missing strong / 0 missing weak）仍全部通过。
- **BOM 剥离与 16GB 内存/FDT 门禁**：`scripts/checks/check-uefi-text.py` 成功清理 `icelandPkg` 7 个文件 UTF-8 BOM、校验 16GB `DXE_Heap`（`0xb00f0000`, `0x131a0000`）零重叠，并拒绝了 `KMUIPRO` 12GB `FdtBlob`。
- **`iceland-assert-no-halt.patch` 真实 feed 兼容性**：对 `checkouts/UniXNU/out/feeds/mu_basecore-8f10084c` 执行 `git apply --check` 返回 `OK`。
- **零二进制门禁与文档**：`./scripts/check-publishable.sh --all` 返回 `OK (54 files checked)`；`docs/phase-m1-gate2-runbook.md` 备份、刷专用分区、`fastboot boot`、禁切 `slot-a` 与回退指引清晰完整。

---

## 二、待修复项清单

### [P0 · 必修阻断 #1] `KMUIPRO/uefi-iceland` 不含 gitlink，`./unixnu build firmware` 必挂

- **位置**：
  - [`patches/m1/iceland-board-m1-boot-firmware.patch`](../patches/m1/iceland-board-m1-boot-firmware.patch)（目标：`checkouts/UniXNU-iceland/board.toml` `[firmware]`）
  - [`scripts/setup-workspace.sh`](../scripts/setup-workspace.sh) / [`scripts/apply-m1-fixes.sh`](../scripts/apply-m1-fixes.sh)
- **实测问题**：
  1. `git -C checkouts/uefi-iceland ls-tree -r HEAD | grep '^160000'` 为空：`KMUIPRO/uefi-iceland` 仅带 `.gitmodules` 文本文件，不含任何 gitlink。
  2. `checkouts/UniXNU/scripts/unixnu/firmware.py:63-66` 会按 `board.toml` 的 `[firmware] submodules` 执行 `git -C uefi submodule update --init --depth 1 -- Common/Mu ...`，实测直接报错退出：
     `error: pathspec 'Common/Mu' did not match any file(s) known to git`（`rc=1`）。
  3. 同时 `Common/Mu`（`mu_plus`）、`Common/Mu_OEM_Sample`、`Silicium-ACPI`、`Silicon/Silicium/OpensslPkg/Library/OpensslLib/openssl` 4 个依赖目录目前未检出到 `checkouts/uefi-iceland/`，EDK2 编译将缺包失败。
- **修复要求**：
  - [ ] 在 `patches/m1/iceland-board-m1-boot-firmware.patch` 中将 `[firmware] submodules` 改为 `[]`（参考 `KMUIPRO/UniXNU-iceland@5efb6fda`）。
  - [ ] 在 `repos-upstream.env`（或 `repos.env`）锁定 4 个 Mu-Silicium 依赖提交（参考 `KMUIPRO/UniXNU-iceland@1e07b621`：`mu_plus@c0eb8624`、`mu_oem_sample@0e903796`、`Silicium-ACPI@2d465ad7`、`openssl@67b5686b`），并在 `setup-workspace.sh` / `apply-m1-fixes.sh` 中幂等克隆/检出到 `checkouts/uefi-iceland/` 对应路径。
- **复测方法**：确认 `board.toml` 中 `[firmware] submodules = []`，且 4 个依赖目录已在 `checkouts/uefi-iceland/` 就位、不污染 `checkouts/uefi-iceland` 跟踪状态。

---

### [P0 · 必修阻断 #2] `scripts/extract-opd2513-uefi-inputs.sh` 自我拷贝必挂（`--adb` / `--vendor-boot`）

- **位置**：[`scripts/extract-opd2513-uefi-inputs.sh`](../scripts/extract-opd2513-uefi-inputs.sh) 第 122、149、161 行
- **实测问题**：
  - `--vendor-boot`（第 122 行）与 `--adb`（第 149 行）都将 `FDT_CANDIDATE` 指向 `"$INPUTS/uefi-inputs/oneplus-iceland-16gb.dtb"`；
  - 第 161 行随后无条件执行 `cp "$FDT_CANDIDATE" "$INPUTS/uefi-inputs/oneplus-iceland-16gb.dtb"`；
  - macOS `cp` 对自身拷贝返回 `rc=1`（`... are identical (not copied).`），在 `set -euo pipefail` 下脚本直接中断，导致 `unixnu.local.toml [build] dtb` 未更新、GPU/触控固件未拉取、`apply-m1-fixes.sh` 与 `check-inputs.sh` 未执行。
- **修复要求**：
  - [ ] 第 161 行改为同一文件保护后再拷贝：
    ```sh
    if ! [ "$FDT_CANDIDATE" -ef "$INPUTS/uefi-inputs/oneplus-iceland-16gb.dtb" ]; then
      cp "$FDT_CANDIDATE" "$INPUTS/uefi-inputs/oneplus-iceland-16gb.dtb"
    fi
    ```
- **复测方法**：用测试 16GB DTB 覆盖 `--fdt "$PWD/inputs/uefi-inputs/oneplus-iceland-16gb.dtb"` 路径（模拟源与目标同一文件），确认不再因 `cp` 退出 1。

---

### [P0 · 必修阻断 #3] `scripts/build-full.sh --init-data` 分步调用被 `UniXNU` 强制拒绝

- **位置**：[`scripts/build-full.sh`](../scripts/build-full.sh) 第 78–115 行
- **实测问题**：
  - `checkouts/UniXNU/scripts/unixnu/runtime.py:82-83` 明确要求：
    `if init and not kernel_build: raise Error('--init-data needs a kernel build to bind its new Data volume UUID')`
  - 当前 `build-full.sh` 第 79 行单独执行 `./unixnu build kernel --jobs "$JOBS"`，第 113 行再单独执行 `./unixnu build payload --init-data`，运行 `./scripts/build-full.sh --init-data` 时必然在 `payload` 步骤报错，且新 Data 卷 UUID 无法回绑进内核。
- **修复要求**：
  - [ ] 将 `STEPS` 中的 `unixnu build` 阶段合并为单次 `./unixnu build "${build_steps[@]}" --jobs "$JOBS" "${payload_args[@]}"` 调用（确保 `--init-data` 与 `kernel`、`payload` 同一次执行）；若用户仅指定 `STEPS="payload"` 搭配 `--init-data`，提前明确报错提示需包含 `kernel`。
  - [ ] 核对执行顺序：`ipsw fetch` → 合并 `unixnu build`（含 `kernel` / `package` / `firmware` / `payload` / `userdata`）→ `bootimg` → 静态门禁。
- **复测方法**：检查构造的命令参数确认 `--init-data` 必带 `kernel` 与 `payload`，并验证无 `--init-data` 时 `STEPS="payload bootimg"` 仍支持断点续跑。

---

### [P1 · 建议修复 #4] `scripts/apply-m1-fixes.sh` 探测错误的 `Mu_Basecore` 路径 & 分步提取误拦

- **位置**：[`scripts/apply-m1-fixes.sh`](../scripts/apply-m1-fixes.sh) 第 55–68、85 行
- **问题描述**：
  1. 第 55 行探测的是 `EDK2_DIR="$UEFI_DIR/Mu_Basecore"`（并不存在），但 `unixnu build firmware` 实际使用 `checkouts/UniXNU/out/feeds/mu_basecore-*`（当前为 `mu_basecore-8f10084c`）。
  2. 用户若先单独运行 `./scripts/extract-opd2513-uefi-inputs.sh --dxe-dir <dir>`（尚未替换 12GB `FdtBlob`），脚本末尾调用 `apply-m1-fixes.sh` → `check-uefi-text.py` 会因 12GB DTB 直接退出 `1`，中断收尾的 `check-inputs.sh` 汇总。
- **修复要求**：
  - [ ] 将 `EDK2_DIR` 探测改为优先查找 `checkouts/UniXNU/out/feeds/mu_basecore-*`（再回退 `$UEFI_DIR/Mu_Basecore`），立即验证 `iceland-assert-no-halt.patch` 对真实 `Mu_Basecore` feed 可无冲突应用。
  - [ ] 在 `check-uefi-text.py` 默认模式（不带 `--require-dtb`）或 `apply-m1-fixes.sh` 中，将仍为 KMUIPRO 12GB `FdtBlob` 降级为 `[WARN]`（或增加 `--allow-12gb-dtb-warn`），把硬阻断保留在 `check-inputs.sh` 与 `build-full.sh`（`check-uefi-text.py --require-dtb`），避免阻塞分步提取与离线 `apply-m1-fixes.sh` 重跑。

---

### [P1 · 建议修复 #5] `build-full.sh` 缺 `Ath12kWifi` 自检 & `vendor_boot` 多 DTB 拼接兼容

- **位置**：
  - [`scripts/build-full.sh`](../scripts/build-full.sh) 第 28 行附近
  - [`scripts/extract-opd2513-uefi-inputs.sh`](../scripts/extract-opd2513-uefi-inputs.sh) 第 121–141 行
- **问题描述**：
  1. `build-full.sh` 导出 `ICELAND_ATH12K_OBJS_DIR`，但未检查 `.ath12k-commit` 与 `.o` 文件是否存在；在全新环境执行 `setup-workspace.sh` → `extract` → `build-full.sh` 时若未手动先跑 `build-ath12k-tuna.sh`，会在 `archive-11` 阶段失败。
  2. `extract-opd2513-uefi-inputs.sh` 从 `vendor_boot` 解包时整块写出 `dtb_size` 字节；高通/一加原厂 `vendor_boot` 的 DTB 段常含多份顺序拼接的 FDT，会导致 `check-uefi-text.py` 因 `totalsize != len(raw)` 误拒合法 `vendor_boot_b.img`。
- **修复要求**：
  - [ ] 在 `build-full.sh` 的 `kernel` 步骤前复用 `build-opensource.sh` 的 `Ath12kWifi` `.ath12k-commit` 检查，缺失或版本不匹配时自动执行 `scripts/build-ath12k-tuna.sh`。
  - [ ] 在 `extract-opd2513-uefi-inputs.sh` 的 `vendor_boot` 解包逻辑中，按 FDT magic（`0xd00dfeed`）与 `totalsize` 遍历拆分拼接的 DTB，仅输出通过 16GB 校验（或匹配 `iceland`/最高内存节点）的单个独立 FDT。

---

### [P2 · 轻微收口 #6] 文档文件权限统一

- **位置**：[`docs/phase-m0-notes.md`](phase-m0-notes.md)
- **修复要求**：
  - [ ] 执行 `chmod 644 docs/phase-m0-notes.md`（当前为 `0600`，其余 `docs/*.md` 均为 `0644`）。

---

## 三、修复完成后的离线复验命令（无需真机）

全部 P0/P1/P2 修复完成后，依次执行以下命令确认全部通过，再进入真机闭源提取与 Gate 2 验收：

```sh
./scripts/apply-m1-fixes.sh                                   # 应退出 0，真实验证 out/feeds/mu_basecore-* 与 4 个 Mu 依赖
/opt/homebrew/bin/python3 scripts/checks/check-uefi-text.py --check-only  # 仅在 --require-dtb 时对 12GB FDT 报错
./scripts/check-inputs.sh || true                             # 确认 7 项闭源缺口准确拦截
./scripts/build-opensource.sh                                 # 回归验证 M0 Gate 1 不退化
./scripts/check-publishable.sh --all                          # 零二进制/敏感信息门禁全绿
```
