# Phase M1 Gate 2 真机验收手册（OPD2513 16GB+512GB）

目标：`fastboot boot boot.img` **临时内存启动**进入 macOS 27.3 桌面，全程不覆盖原厂分区，
可一键回退 Android（活跃槽位 `_b`；`slot-a` 为 `unbootable: yes`，**禁止切到 a 槽**）。

> 红线（plan_macos.md）：修改 GPT 或写入 UFS 前必须完成 `boot_a`/`boot_b`、`vendor_boot`、
> GPT 完整备份；所有镜像只通过 `fastboot boot` 验证；闭源固件/备份/序列号一律留在 Git 之外。

---

## 0. 前置输入（构建前必须齐备）

| 输入 | 来源 | 校验 |
| --- | --- | --- |
| Adreno 840 固件 `gen80200_{gmu.bin,sqe.fw,aqe.fw,zap.mbn}` | 本机 `/vendor/firmware/` | `check-inputs.sh` SHA-256 |
| NT36536 触控固件 `FW_NT36536_HUAXING.img` | 本机 `/odm/firmware/tp/25926/` | 大小 ≥ 64 KiB 且非全零 |
| 高通闭源 DXE 树（`QcomPkg` 等） | 本机 `xbl_config`/`uefi` 分区经 UEFIExtract + Mu-Silicium 导入脚本 | `extract-opd2513-uefi-inputs.sh --dxe-dir` 按 DXE.inc 全量校验 |
| 16GB 原厂 FDT | 本机 `/sys/firmware/fdt`（root）或 `vendor_boot_b` | 高端内存窗必须到 `0xBF0600000`（12GB FDT 会被拒绝） |
| 平台种子 `unique_chip_id` | `adb shell getprop ro.boot.chipecid` | 填入 `unixnu.local.toml`，**严禁提交** |
| macOS 27.3 IPSW（26C5035r） | 本地 `~/Downloads/UniversalMac_27.3_26C5035r_Restore.ipsw` | `unixnu ipsw info` |

一键提取（连接平板并开启 adb root 后）：

```sh
./scripts/extract-opd2513-uefi-inputs.sh --adb            # FDT + GPU/触控固件
./scripts/extract-opd2513-uefi-inputs.sh --dxe-dir <导入脚本输出目录>
# 或从备份镜像：--xbl xbl_config.img --uefi uefi.img --vendor-boot vendor_boot_b.img
```

注意：提取的 FDT 含本机 `oplusboot.serialno` 等个人标识，只能保留在 `inputs/` 与
`checkouts/`（均已 gitignore），提交前 `check-publishable.sh` 会再拦一道。

## 1. 完整构建

```sh
./scripts/build-full.sh --init-data     # 首次：生成本机独立 Data 卷 UUID（需 sudo）
# 之后复用种子：./scripts/build-full.sh
# 根文件系统镜像（首次安装需要）：STEPS="userdata" ./scripts/build-full.sh
```

产物：`checkouts/UniXNU/out/iceland/macos-27.3-26C5035r/iceland_macos/`
- `kernel/kernel.macho`（预链接 MH_FILESET，约 137 MiB）
- `payload/payload.img`（ICELANDESP FAT，含 kernel/ADT/trustcache/Data 种子）
- `boot/boot.img`（BootShim + 16GB UEFI FD + 16GB FDT + 内嵌 UNXNFAT1 payload）
- `userdata/userdata-root.img`（OS/SystemOS 根镜像，仅刷入专用 unixnu 分区）

## 2. 原厂备份（写入 UFS 前强制）

平板进 Android（槽位 `_b`），adb root 后在**主机**执行：

```sh
mkdir -p inputs/stock-backup && cd inputs/stock-backup
for p in boot_a boot_b vendor_boot_a vendor_boot_b dtbo_a dtbo_b vbmeta_a vbmeta_b; do
  adb shell "su -c 'dd if=/dev/block/by-name/$p'" > $p.img || echo "WARN: $p 拉取失败"
done
adb shell "su -c 'dd if=/dev/block/sda bs=4096 count=34'" > gpt-head.img
adb shell "su -c 'cat /proc/partitions'" > partitions.txt
adb shell "su -c 'ls -l /dev/block/by-name'" > by-name.txt
shasum -a 256 *.img > SHA256SUMS
```

校验：`boot_b.img`/`vendor_boot_b.img` 非空且 SHA 记录在案；`by-name.txt` 中确认
**专用 unixnu 分区**存在（300 GiB，LBA 45801216..124444415，见 board.toml `[userdata]`）。
若该分区尚不存在，停止——创建它需要原厂 porting 记录中的无损 F2FS 收缩流程，不属于 M1 自动化范围。

## 3. 刷入根镜像（仅专用分区，首次安装）

```sh
adb reboot bootloader
fastboot getvar current-slot        # 必须是 b
fastboot getvar max-download-size   # 768 MiB
# 只刷专用 unixnu 分区；绝不能刷 Android 的 userdata：
fastboot flash unixnu out/iceland/macos-27.3-26C5035r/iceland_macos/userdata/userdata-root.img
```

（分区名以 `by-name.txt` 为准；若 fastboot 不识别 `unixnu`，用 `fastboot flash:raw` 或
按 GPT 分区名调整。此步只写专用分区，Android 系统/数据不受影响。）

## 4. 临时启动（不刷 boot 分区）

```sh
fastboot boot out/iceland/macos-27.3-26C5035r/iceland_macos/boot/boot.img
```

观察串口/屏幕：DarwinBoot 绿色 → XNU 启动。失败时设备应经 PSCI `SYSTEM_RESET`
（`0x84000009`）自动回到 Android `_b`；若出现 900E，长按电源强制重启后回 fastboot 重试，
并检查 `OPD2513_ENABLE_GUNYAH_WDT=0` 是否保持。

## 5. Gate 2 验收清单

进入桌面后逐项记录（截图/日志存入 `inputs/gate2-evidence/`，不提交）：

- [ ] macOS 27.3（26C5035r）桌面可达，触控/背光正常；
- [ ] `sysctl hw.memsize` ≈ **13.5 GiB**（14495514624 字节量级，16GB 机型扣除固件保留）；
- [ ] `diskutil list` + `diskutil info <Data 盘>`：`/System/Volumes/Data` 为
      **(internal, physical)**（RamBlock#1 修复生效，非 external）；
- [ ] Go 并发压测无偶发闪退（UniXNU#1 修复生效）：
      `go test -race -count=20 std` 子集或 `hugo`/`gh` 高并发任务 ≥ 30 分钟，0 SIGURG 崩溃；
- [ ] 重启（Apple 菜单或 `sudo reboot`）经 PSCI 稳定返回 Android `_b`，无 900E；
- [ ] 再次 `fastboot boot` 可重复进桌面（Data 持久化：上次创建的账户/文件仍在）。

## 6. 回退

- 任何阶段长按电源重启即回 Android `_b`（`fastboot boot` 不落盘）；
- 需要恢复备份分区时：`fastboot flash boot_b inputs/stock-backup/boot_b.img`（仅在确认损坏时）；
- 专用 unixnu 分区可随时 `fastboot erase unixnu` 清除，不影响 Android。

## 7. 已知限制（M1 阶段）

- `panic_screen` 已按 plan 允许关闭：iceland 内核 `__start` 后紧跟低异常向量，
  上游 entry-probe cave 无空闲填充；panic 可见性走 `iceland-early-panic-diag.patch`
  的 UFS rawdump 日志（`opd2513_ufs_early_panic`）。
- GPU 用户态 `NativeAdrenoMetal.bundle` 由 payload runtime 从 `UniXNU/NativeMetal`
  源码构建（M2 再做 hang 恢复/双路线对照）；M0 的零长度 GPU 固件 fallback 在
  `build-full.sh` 中已禁用（`ICELAND_GPU_FW_OPTIONAL=0`），缺真实固件直接失败。
- `armcpu-psci-idle=1` 仍禁止开启（见 phase-m0-notes.md 第 7 节占位弱钩子限制）。
