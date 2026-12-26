# iPadOS 27.0.1（24A446）真机验收手册（Gate 1.4 ~ Gate 3.4）

目标：真实 `iceland`（OnePlus Pad 3 Pro / OPD2513，SM8850P，16GB）到货后，立即完成固件提取，
并按 Gate 1.4 → 3.4 逐级验收。全程 `fastboot boot` **临时内存启动**，不覆盖原厂分区，
可一键回退 Android。

> 红线：
> - 修改 GPT 或写入 UFS 前必须完成 `boot_a`/`boot_b`、`vendor_boot`、`xbl`/`xbl_config`、`uefi`
>   与完整 GPT 表的备份；所有镜像只通过 `fastboot boot` 验证。
> - 只写专用 `unixnu` 分区（sda20，LBA 45801216..124444415，300 GiB）；**绝不**写 Android 的
>   system/userdata。
> - 闭源固件、备份、序列号、`unique_chip_id` 一律留在 Git 之外（`inputs/` 已忽略）。
> - Data UUID：本移植当前使用 **`5F56F1C2-EF35-4242-BA4F-A14A8F77D527`**（已取代旧占位 `ABB0858F-...`，
>   见 `device-ipados27/configs/iceland_ipados27_4k_defconfig`）；**不得**复用 macOS 工作区的
>   `0D5A03BA-...` 或 sheng 的 `2A5E9027-...`。首装用 `--init-data` 生成独立 Data seed。
> - 槽位策略沿用 macOS 实验室：先 `fastboot getvar current-slot` 记录，**不切到 unbootable 槽**。

---

## 0. 前置输入（真机轮开始前必须齐备）

| 输入 | 来源 | 校验 |
| --- | --- | --- |
| Adreno 840 固件 `gen80200_{gmu.bin,sqe.fw,aqe.fw,zap.mbn}` | 设备 `/vendor/firmware/`，经拉取脚本 | `check-inputs.sh` §1 + `EXPECTED_FIRMWARE` SHA-256 |
| NT36536 触控固件 `FW_NT36536_HUAXING.img` | `/odm/firmware/tp/25926/`（回退 `/vendor/firmware/`） | ≥ 64 KiB 且非全零 |
| Iris VPU `vpu40_2v.mbn` | `/vendor/firmware/` | 32-bit ELF，64 KiB..8 MiB（`icevideo=1` 需要） |
| 16GB 原厂 FDT | `/sys/firmware/fdt`（root） | `check-uefi-text.py` 高端内存窗（12GB 捕获会被拒绝） |
| sensor `registry.pack`（可选） | `extract-opd2513-sensor-registry.sh` | `check-sscpack1.py` |
| `unique_chip_id` 平台种子 | `adb shell getprop ro.boot.chipecid` | 写入 `unixnu.local.toml`，**严禁提交** |
| iPadOS 27.0.1 IPSW（24A446） | `profiles/os/ipados-27.0.1-24A446/profile.toml` `[ipsw].url` 或本地文件 | `./unixnu ipsw` |
| 高通闭源 DXE 树（firmware 步骤需要） | `xbl`/`uefi` 分区经 UEFIExtract + 导入脚本 | `DXE.inc`/`APRIORI.inc` 全量校验（同 macOS runbook §0） |

一键提取（连接平板并 `adb root` 后）：

```sh
adb wait-for-device && adb root
./scripts/pull-ipados27-firmware.sh --adb     # GPU/触控/VPU/FDT + SHA 对比
# 可选：./scripts/extract-opd2513-sensor-registry.sh
./scripts/check-inputs.sh                     # 期望全 [OK]（UEFI/DXE 条目见下注）
```

说明：

- `pull-ipados27-firmware.sh` 会把 GPU blob 与 `device-ipados27/package/build-iceland-adreno840.py`
  的 `EXPECTED_FIRMWARE` 对比。若设备固件版本不同导致 SHA 不符，用 `--record-gpu-shas`
  采纳真机哈希（同步更新 overlay、clone 副本与 `check-inputs.sh`，随后提交）。
  真实 blob 就位后，strict 构建**不再需要** `ICELAND_GPU_FW_OPTIONAL=1`。
- `check-inputs.sh` 的 UEFI/DXE/DTB 条目指向 macOS 工作区 `checkouts/uefi-iceland`；
  iPadOS 路径使用 `checkouts-ipados27/uefi-iceland`。firmware 步骤（FD 卷：UniXNU +
  DarwinBoot + payload 文件系统）需要 Qualcomm 闭源 DXE 树，来源与 macOS runbook §0 相同。
- `unique_chip_id` 写入 `checkouts-ipados27/UniXNU/unixnu.local.toml`：

  ```toml
  [build]
  unique_chip_id = "<adb shell getprop ro.boot.chipecid 的十六进制值>"
  ```

  该文件严禁提交（`scripts/check-publishable.sh` 会扫描 serial/ecid/unique_chip_id 类键）。

## 1. 设备侧准备与备份（红线流程）

```sh
adb reboot bootloader
fastboot getvar current-slot          # 记录当前槽；不要切槽
fastboot getvar max-download-size     # 768 MiB 上限（boot.img 约 256 MiB 以内）
```

备份（存 `inputs/` 之外的外部磁盘，不入库）：`boot_a`、`boot_b`、`vendor_boot`、`xbl`、
`xbl_config`、`uefi`，以及完整 GPT 表（`fastboot fetch gpt` 或 recovery 内 `dd`）。

确认专用 `unixnu` 分区存在（`by-name.txt` / `fastboot getvar partition-size:unixnu`，
LBA 45801216..124444415）。**若不存在：停止**——创建它需要原厂 porting 记录中的无损
F2FS 收缩流程，不属于本手册范围。

## 2. IPSW、Data seed 与严格重建（Gate 1.4 前置）

1. **IPSW 组件齐备**：当前 `out/ipsw/24A446/` 只有 `kernelcache.decompressed`。payload/bootimg
   还需要 DeviceTree、StaticTrustCache、Cryptex1、SystemTrustCache 与根镜像。运行
   `./unixnu ipsw`（在 `checkouts-ipados27/UniXNU/` 下，URL 来自 profile `[ipsw].url`，
   或 `--ipsw <本地文件>`）补齐组件。
2. **严格重建**（真实固件就位后，不带 `ICELAND_GPU_FW_OPTIONAL`）：

   ```sh
   bash scripts/build-opensource-ipados27.sh        # defconfig + package + kernel（strict SHA 门禁）
   ```

   构建后**手动**重跑文件级门禁（驱动不自动跑），必须指定 `--track ipados`，
   否则脚本会默认检查 macOS 27.3 树并给出假绿：

   ```sh
   python3 scripts/check-pac.py --track ipados
   python3 scripts/check-undef.py --track ipados
   python3 scripts/checks/check-uefi-text.py --track ipados
   ```
3. **首装 Data seed**：`--init-data` 必须与 kernel + payload 绑定在**同一次** `unixnu build`
   调用中（runtime 拒绝 payload-only `--init-data`），且需要 root：

   ```sh
   cd checkouts-ipados27/UniXNU
   OUT=out/iceland/ipados-27.0.1-24A446/iceland_ipados27_4k
   sudo ./unixnu build kernel package firmware payload --init-data \
        --jobs 10 --skip-prelink -D ../UniXNU-iceland
   ./unixnu bootimg --dtb <16GB FDT 路径> -o "$OUT/boot/boot.img"
   ```

   复装（非首装）时去掉 `--init-data`，沿用既有 Data seed / `--data-ramdisk`。

## 3. Gate 1.4（无损内存冷启）

```sh
fastboot boot "$OUT/boot/boot.img"
```

验收要点：

- [x] UEFI 交接 DarwinBoot，屏幕输出 verbose 日志（`-v serial=3 debug=0x14e` 已在 kernel_args）。
- [x] 8 核拉起，无早期 MMU/PAC panic。
- [x] 失败时设备应经 PSCI `SYSTEM_RESET`（`0x84000009`）自动回 Android；900E 则长按电源强制
      重启回 fastboot。异常现场切回 Android 采集 `rawdump` 后再分析。

> **run-12 经验（2026-12-26）**：屏幕停在 UEFI 最后一帧（`SecurityLock::LockType`）**不等于内核挂起**。
> 新 boot.img（kernel `3a32af9c…`）实测：内核 headless 启动并跑到完整用户态约 200s（loginwindow/
> WindowServer/Safari/WiFi/触摸均活跃），但显示未接管面板。判定内核状态以 **rawdump 哈希**为准：
> 与基线字节一致 = 内核零写入（挂在交接前）；哈希变化 = 内核已写入（解析日志定位）。采集命令见 §11。
> 长按电源键触发的是**干净关机路径**（用户态 `shutdown` → `kern.willshutdown=1` → 10s 看门狗 →
> `reboot_kernel` → PSCI `SYSTEM_RESET`），非硬断电——电源键路径正常。

> **run-13/14/15 经验（2026-12-26）**：prelinked MH_FILESET 内核（含 IPSW kernelcache kexts）首遇
> `AMFI: No PMGR?`（@ConfigurationSettings.cpp:392）——实际修复为在 `[adt.defaults.u32]` 设置
> **`vmm-present = 1`**（对齐 macOS `iceland` / iPadOS `sheng` / iOS `fuxi`；`pmgr=2` 仅作无
> `XNU_SHENG_PMGR` 时的惰性兼容参数）。run-15 回退正是因为 run-14 只改了设备仓库副本、被
> `apply-phase1-fixes.sh` 覆盖丢失。AMFI 修复后（run-14，boot.img `cae4fb3f…`）下一障碍为
> `Failed to mount root device`（@IOKitBSDInit.cpp:1001）且全程零 `IcelandUfs:` 日志——根因是
> defconfig 缺 `CONFIG_XNU_NATIVE_UFS=y` 致 `NativeUfs` personality 不编译（且 `IcelandSourceStorage.cpp`
> 此前仅用 `IOLog`，不进 `rawdump`；判别子：macOS kernel.macho `NativeUfsRoot`=1 vs ipados27=0）。
> 修复：加 flag + 存储归档拷贝为 `build/sheng-ufs/libShengUfs.a` 由 baseline 单次 force-load
> （**禁止双重 force-load**，`ld: 1 duplicate symbols` 实证致命），并补齐 `.native-aes-link-input`
> 戳对 `XNU_NATIVE_UFS` 的跟踪。双系统共存：iPadOS 27 `SHNGROOT` + 128 GiB Data 存放于 `sda16`
> 尾部空闲区（`unixnu-offset-gib=150`，即 150..300 GiB），保留 `0..144.33 GiB` 的 macOS 27.3。
> 修复必须落在 `device-ipados27/` overlay 源（`apply-phase1-fixes.sh` 会覆盖设备仓库副本）。
> 详见 PLAN.md §4.6 run-13~16 记录。

> **run-17~21 实机经验（2026-12-26）**：
> - 空白 `sda16` 首次启动需带一次 `data-reset=1` 初始化 `SHNGDATA v1`（128 GiB），完成后**立即移除**，
>   后续重启复用持久化 Data（Run-19~21 零丢失）。
> - `BootWatchdogPolicy.c` 禁止向 `__DATA_CONST,__const` 放入大数组（受 prelink `0xfffffff007360000`
>   上限约束，否则与 retained kext 重叠）。
> - 4 KiB 内核**必须**开启 `cs-lazy=1`（4 个 `cshash-native4k-*` / `memwired-cs-lazy` 补丁），否则单核
>   同步校验 `dyld_shared_cache` 会停滞 >102 s；开启后降至 39 s。
> - `thin-bezel = 1` + `gpu-addon=1`（保持 `gpu_addon = false`）用于恢复 3392×2400 主屏比例与触发
>   `native_cryptex_os_view` / `native_ls_store_drop` 刷出完整系统图标。
> - Android 会在重启或后台期间清零 `/dev/block/sda11`（`rawdump`），**切回 Android 后务必第一时间
>   采集归档**（Run-18 二进制即因未及时归档被清零）。
> - 详见 PLAN.md §4.6 run-17~21 记录。

## 4. Gate 1.5（用户态进桌面）

- [x] UFS `OS`/`SystemOS`/`Data` 挂载成功（`native-source-storage=1`、`native-ufs-root=1`、
      `data-persist=2`、`unixnu-offset-gib=150` 生效；Data UUID 为 `5F56F1C2-EF35-4242-BA4F-A14A8F77D527`）。
- [x] GOP 软渲染（`offline-legacy-gop=1`）进入 **iPadOS 27.0.1 SpringBoard 主屏**并刷出系统图标
      （Run-19 首帧 Apple Logo，Run-20 进主屏，Run-21 `gpu-addon=1` 刷出完整系统图标）。

> Gate 1.4/1.5 是 Gate 2.2/2.3 与 Gate 3.x 的串行前置；未过不进下一阶段。

## 5. Gate 2.2（硬件初始化与坐标上报）

内核日志逐项确认：

- [x] `NT36536` 固件下载成功（真实固件 `258,176 B` 嵌入 `__DATA,__firmware`，Run-20/21 日志确认 `PID=0x01f1 ver=0x15`）。
- [x] 手指按压打印正确 `(x, y)` 横屏触点坐标（`rot=1`，Run-20 `event #1..#27` 验证；Run-21 修复 `IcelandHidProbe.cpp` 的 `displayUUID` 刷屏问题后底部上滑可进入主界面）。
- [x] 无 SPI 超时、无中断风暴（QcomGeniSpi 轮询稳定）。

## 6. Gate 2.3（SpringBoard 真机交互）

- [ ] 触摸滑动解锁、切换主屏、点击“设置”并上下滚动：Run-23..26 曾验证通过，但 Run-27 设置项点击无响应，故回归未通过。下一轮使用 `touch-split=1` 独立 digitizer 服务复测；HID submit 成功本身不算 UI 点击证据。
- [ ] 物理电源键可息屏/亮屏或呼出关机界面；音量键弹出音量条（ADT buttons 节点 +
      `buttons=1`/`offline-key-events=1`）。

## 7. Gate 3.1（KMD 与 GMU 上电）——Metal 路线决策点

开机日志逐项确认：

- [x] `chip_id=0x44050a31`（Adreno 840 / a8xx），Run-22。
- [x] `zap auth=0`（zap 认证通过），Run-22。
- [x] GMU/HFI 握手成功（`IcelandGmu`/`IcelandHfi` 上电序列无错），Run-22..26。
- [x] `IOAcceleratorES` 注册成功（168 虚拟槽基类，见 ABI fixture `ioaccelerator-base-abi-24A446.json`），Run-22..26。
- [x] 无 GPU fault/中断风暴（Run-22..26 `fat=0x0`）。

**路线决策（Run-23..26）**：选定 Turnip + AdrenoMetal / `metal2vulkan`（`gpu_backend = "m2v"`、`target = "ios27"`、4 KiB 页）。当前 pinned `UniXNU/NativeMetal @ 7b8620c` 仅支持 Gen7，暂不支持 A840/Gen8。

## 8. Gate 3.2（首帧硬件渲染与 Fence 回收）

- [x] `backboardd` / SpringBoard 加载用户态 Metal bundle 并完成渲染提交（Run-23..26）。
- [x] fence 正常 retire：Run-26 `sub=7959 ret=7959`, `fat=0x0`，无 SMMU fault。

## 9. Gate 3.3（交互、旋转与背光）

- [x] 桌面滑动与 App 交互流畅（Run-25/26），DPU 13.0 `dpu-direct=1` 线性零拷贝直扫稳定；Run-26 `dir=4988`、`copy=0 gpres=0 fail=0`。
- [ ] 控制中心亮度调节生效（双 `KTZ8869`，`backlight=1` + `IcelandBacklight.o`）——待实机复测。
- [ ] 横竖屏旋转（DPU 13.0，`dpu-scanout=2`/`dpu-vblank=1`）无花屏或死锁——待实机复测。
- [ ] `dpu-ubwc=2` 独立评估；当前保持关闭，避免与已验证的线性直扫混测。

> **Run-22..26 实机经验（2026-12-26）**：Run-25 修复 GOP `0x4148` hand-off 释放并加入 `wallpaper-freeze=1`；`dpu-direct=1` 使用 stride guard，不兼容时可退回 `fb-gpu=1`；Run-25 `[exc]` 定位 Turnip `ir3_spill` 空指针写，Run-26 以稀疏 `next_use` 补丁修复，并通过 APFS CoW 隔离 iPadOS `mesa-work`，避免改动 macOS checkout。

## 10. Gate 3.4（应用与长稳）

- [ ] Safari WebGL 与至少一款第三方 3D IPA / Metal 基准连续运行 **10 分钟以上**无重启。
- [ ] 空闲时 GPU 按 DCVS 回落低频（`gpu-dcvs=1`、`gpu-power=9`）。

## 11. 证据与回退

- 每关的日志/截图存入 `inputs/gate-evidence-ipados27/`（不提交），并在 PLAN.md 对应
  checkbox 下追加记录（沿用 §4.6/§5.4/§6.5 的"记录（run-N，日期，EXIT=0）"格式）。
- 回退：任何一关失败 → `fastboot` 重启回 Android `_b`/当前槽（内存启动不触碰分区，
  天然可回退）；若已写专用 `unixnu` 分区，Android 侧不受影响，无需还原 GPT。
- 失败现场采集顺序：屏幕日志 → `rawdump`（切回 Android 后）→ kernel_args 逐项二分
  （先关 `dpu-*`/`gpu-*` 新参数定位）。
- `rawdump` 采集（GPT[11]，LBA 49736..51783，2048×4096 B）：
  ```sh
  adb exec-out "su -c 'dd if=/dev/block/sda bs=4096 skip=49736 count=2048'" \
    > inputs/gate-evidence-ipados27/rawdump-$(date +%Y%m%d-%H%M)-*.bin
  ```
  头部 magic `OPD2513LOG01`，LOG body 自 offset 4096，长度 = header u32@40（`log_bytes`）。
