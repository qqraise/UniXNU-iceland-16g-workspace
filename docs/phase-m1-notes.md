# Phase M1 实施记录（UEFI 16GB 闭环与真机无损冷启基线）

依据 [`plan_macos.md`](../plan_macos.md) Phase M1 执行，日期 2026-12-24。
真机验收流程见 [`phase-m1-gate2-runbook.md`](phase-m1-gate2-runbook.md)。

## 1. 本次完成（离线可做的全部工作）

| 项目 | 状态 | 证据 |
| --- | --- | --- |
| **内核 Apple kernelcache 预链接** | ✅ | `./unixnu build prelink` 退出码 0；`kernel/kernel.macho` 137 MiB `MH_FILESET`（sha256 `5dbfebb6ddb516ea...`），kernelcache `d1003b51...` 与 OS profile pin 一致，`--page-size 4096`，ACM 根排除生效 |
| `scripts/extract-opd2513-uefi-inputs.sh` | ✅ | DXE 树按 DXE.inc/APRIORI.inc 全量 INF 校验后安装；`--xbl/--uefi` 走 UEFIExtract 解包 staging；FDT 支持 `--fdt`/`--vendor-boot`（v4 解包）/`--adb`；可顺带拉取 GPU/触控固件；自动写 `unixnu.local.toml [build] dtb` |
| `scripts/apply-m1-fixes.sh` + `patches/m1/` | ✅ | board.toml：`[firmware] patches` 接入 `iceland-assert-no-halt.patch`、`packages` 补 `{uefi}/Binaries/iceland`、`[bootimg.image]` v4 内嵌 UNXNFAT1、`panic_screen=false`；幂等应用并同步 tree 脚本副本 |
| `scripts/checks/check-uefi-text.py` | ✅ | BOM 自动剥离（实测 icelandPkg **7 个文件带 BOM**，含 MemoryMapLib.c/.inf、iceland.dec）；DXE_Heap 16GB 基线 + 与 DBI_Dump/FD_Reserved/UEFI_FD_Reserved 零重叠；bootimg dtb 16GB 内存节点校验 |
| `check-inputs.sh` 第 5 节 | ✅ | FdtBlob 16GB 门禁：KMUIPRO 12GB 抓取（高端止于 `0xB00000000`）被拒绝；iceland.dts 16GB 布局（高端 `0xBF0600000`）通过 |
| `scripts/build-full.sh` | ✅ | 严格输入门禁 → ipsw fetch → kernel(预链接) → package → firmware → payload(`--init-data` 独立 Data UUID) → bootimg → PAC/undef 门禁；`ICELAND_GPU_FW_OPTIONAL=0`；可选 `STEPS="userdata"` |
| `check-publishable.sh` 误报修复 | ✅ | shell 变量引用（`SERIAL="$2"`）不再误判为个人序列号；`--all` 50 files OK |
| Gate 2 手册 | ✅ | 备份（boot_a/b、vendor_boot、GPT 头）→ 专用 unixnu 分区刷根镜像 → `fastboot boot` → 验收清单 → 回退 |

## 2. M1 新发现与处置

1. **KMUIPRO FdtBlob 是 12GB 机型抓取**（`FdtBlob/Source.txt` 自述 OPD2513 12GB+256GB，
   2026-12-12），且 bootargs 内含该设备 `oplusboot.serialno`。16GB 实机必须替换
   （extract 脚本 + 门禁双保险）；提取件含个人标识，仅留 `inputs/`/`checkouts/`。
2. **`[firmware].packages` 缺 `{uefi}/Binaries/iceland`**：`KaanapaliPkg.dsc.inc`
   `!include QcomPkg/QcomPkg.dsc.inc` 与 `iceland.fdf` 的 `QcomPkg/Extra.fdf.inc`、
   APRIORI 的 `QcomPkg/Drivers/IortDtDxe` 都经该包路径解析。已补入 M1 board 补丁。
3. **`panic_screen` 与 iceland 内核布局冲突**：上游 entry-probe 假设入口分支后有空闲
   cave 填充；iceland macOS 构建 `__start`（`LowResetVectorEnd`，`0xfffffff00bcc0490`）
   之后紧跟低异常向量代码，4 个 cave 全部被占用（`Padding at 0xfffffff00bcc0508 is not
   empty`）。按 plan「必要时默认关闭」处置：`panic_screen=false`，panic 可见性由
   `iceland-early-panic-diag.patch`（`opd2513_ufs_early_panic` UFS rawdump，实机验证过
   的 iceland 路径）承担。重新启用需先在内核链接布局中预留入口填充。
4. **`check-panic-entry-coverage.py` 宿主 fixture 落后于 26C5035r**：
   `panic_trap_to_debugger` 新增第 8 参 `panic_initiator`、`panic_with_data` 新增
   `debugger_options_mask` 参数。已修复为从目标 XNU 源码提取真实原型
   （`patches/m1/unixnu-panic-coverage-8arg-funnel.patch`），供未来重新启用 panic_screen 使用。
5. **Mu_Basecore 尚未初始化**：assert-no-halt 补丁对 edk2 的 `git apply --check`
   推迟到 firmware 步骤子模块初始化后执行（apply-m1-fixes 已做存在性与内容 sanity）。

## 3. 当前输入缺口（Gate 2 前必须补齐，全部来自用户本机）

`./scripts/check-inputs.sh` 现状：

- `inputs/gpu-fw/` 4 个文件仍为 256 B 占位（M0 遗留）→ `--adb` 拉取真实固件；
- `inputs/touch-fw/FW_NT36536_HUAXING.img` 4096 B 全零占位 → 同上；
- `Binaries/iceland/QcomPkg/Drivers` 缺失 → 从本机 xbl_config/uefi 提取导入；
- FdtBlob 为 12GB 抓取 → 替换为本机 16GB FDT；
- `unique_chip_id` 未填（`adb shell getprop ro.boot.chipecid`）；
- Data 种子未生成（首次 `--init-data` 需 root/免密 sudo）。

**注意**：当前预链接内核基于 M0 零长度 GPU 固件 fallback 归档，**不可用于真机**；
补齐真实固件后 `build-full.sh` 会以严格 SHA 校验重建归档并重新预链接。

## 4. 下一步

1. 用户连接 OPD2513（adb root）执行 extract 脚本补齐闭源输入；
2. `./scripts/build-full.sh --init-data`（+ 首次 `STEPS="userdata"`）产出完整 boot.img；
3. 按 runbook 备份 → 刷专用分区 → `fastboot boot` → Gate 2 四项验收
   （13.5 GiB 内存 / 内置盘属性 / Go 压测 / PSCI 回 Android `_b`）。
