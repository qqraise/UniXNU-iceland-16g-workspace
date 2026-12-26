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
> - Data UUID：本移植使用占位 `ABB0858F-388E-435C-BEF9-D6BF20E7B64E`
>   （`device-ipados27/configs/iceland_ipados27_4k_defconfig` L24）；**不得**复用 macOS 工作区的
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

- [ ] UEFI 交接 DarwinBoot，屏幕输出 verbose 日志（`-v serial=3 debug=0x14e` 已在 kernel_args）。
- [ ] 8 核拉起，无早期 MMU/PAC panic。
- [ ] 失败时设备应经 PSCI `SYSTEM_RESET`（`0x84000009`）自动回 Android；900E 则长按电源强制
      重启回 fastboot。异常现场切回 Android 采集 `rawdump` 后再分析。

> **run-12 经验（2026-12-26）**：屏幕停在 UEFI 最后一帧（`SecurityLock::LockType`）**不等于内核挂起**。
> 新 boot.img（kernel `3a32af9c…`）实测：内核 headless 启动并跑到完整用户态约 200s（loginwindow/
> WindowServer/Safari/WiFi/触摸均活跃），但显示未接管面板。判定内核状态以 **rawdump 哈希**为准：
> 与基线字节一致 = 内核零写入（挂在交接前）；哈希变化 = 内核已写入（解析日志定位）。采集命令见 §11。
> 长按电源键触发的是**干净关机路径**（用户态 `shutdown` → `kern.willshutdown=1` → 10s 看门狗 →
> `reboot_kernel` → PSCI `SYSTEM_RESET`），非硬断电——电源键路径正常。

> **run-13/14 经验（2026-12-26）**：prelinked MH_FILESET 内核（含 IPSW kernelcache kexts）首遇
> `AMFI: No PMGR?`（@ConfigurationSettings.cpp:392）——payload root 契约需 `kernel_args pmgr=2`
> （board ADT 保持真实 iPad17,3 身份，无 `vmm-present`；`pmgr_symbol=""`）。AMFI 修复后（run-14，
> boot.img `cae4fb3f…`）下一障碍为 `Failed to mount root device`（@IOKitBSDInit.cpp:1001）且全程零
> `IcelandUfs:` 日志——根因是 defconfig 缺 `CONFIG_XNU_NATIVE_UFS=y` 致 `NativeUfs` personality
> 不编译（判别子：macOS kernel.macho `NativeUfsRoot`=1 vs ipados27=0）。修复：加 flag + 存储归档
> 拷贝为 `build/sheng-ufs/libShengUfs.a` 由 baseline 单次 force-load（**禁止双重 force-load**，
> `ld: 1 duplicate symbols` 实证致命）。修复必须落在 `device-ipados27/` overlay 源（`apply-phase1-fixes.sh`
> 会覆盖设备仓库副本）。详见 PLAN.md §4.6 run-13/14 记录。

## 4. Gate 1.5（用户态进桌面）

- [ ] UFS `OS`/`SystemOS`/`Data` 挂载成功（`native-source-storage=1`、`native-ufs-root=1`、
      `data-persist=2` 生效；Data UUID 为占位值 `ABB0858F-...`，首装 seed 由 `--init-data` 生成）。
- [ ] GOP 软渲染（`offline-legacy-gop=1`）显示进度条并进入 **iPadOS 27.0.1 锁屏 / SpringBoard**。

> Gate 1.4/1.5 是 Gate 2.2/2.3 与 Gate 3.x 的串行前置；未过不进下一阶段。

## 5. Gate 2.2（硬件初始化与坐标上报）

内核日志逐项确认：

- [ ] `NT36536` 固件下载成功（真实固件嵌入 `__DATA,__firmware`，`fw_raw[0x50:]`）。
- [ ] IRQ 856 中断触发正常；手指按压打印正确 `(x, y)` 触点坐标。
- [ ] 无 SPI 超时、无中断风暴（QcomGeniSpi 轮询/中断计数稳定）。

## 6. Gate 2.3（SpringBoard 真机交互）

- [ ] 触摸滑动解锁、切换主屏、点击"设置"并上下滚动。
- [ ] 物理电源键可息屏/亮屏或呼出关机界面；音量键弹出音量条（ADT buttons 节点 +
      `buttons=1`/`offline-key-events=1`）。

## 7. Gate 3.1（KMD 与 GMU 上电）——Metal 路线决策点

开机日志逐项确认：

- [ ] `chip_id=0x44050a31`（Adreno 840 / a8xx）。
- [ ] `zap auth=0`（zap 认证通过）。
- [ ] GMU/HFI 握手成功（`IcelandGmu`/`IcelandHfi` 上电序列无错）。
- [ ] `IOAcceleratorES` 注册成功（168 虚拟槽基类，见 ABI fixture `ioaccelerator-base-abi-24A446.json`）。
- [ ] 无 `gpuIrq` 中断风暴。

**决策（PLAN §6.3）**：Gate 3.1 通过后立即定用户态路线——
路线 A（首选）：`UniXNU/NativeMetal` pin `d5cb370`→`7b8620c` + a8xx XML；
路线 B（保底）：Turnip + AdrenoMetal + mzakamin A840（参考 `repos-m2.env` pins）。
决策前 GPU 探针经零长 fallback 保持惰性（`ICELAND_GPU_FW_OPTIONAL=1` 构建）；决策后按路线接入。

## 8. Gate 3.2（首帧硬件渲染与 Fence 回收）

- [ ] `backboardd` / SpringBoard 加载用户态 Metal bundle 并完成渲染提交。
- [ ] fence 正常 retire：**0 GPU hang / 0 SMMU page fault**（`ArmSmmu4K` 4K 页表无 fault 日志）。

## 9. Gate 3.3（交互、旋转与背光）

- [ ] 桌面 120Hz 滑动（`vsync=120`）无花屏；毛玻璃模糊正常。
- [ ] 控制中心亮度调节生效（双 `KTZ8869`，`backlight=1` + `IcelandBacklight.o`）。
- [ ] 横竖屏旋转（DPU 13.0，`dpu-scanout=2`/`dpu-vblank=1`）无花屏或死锁。
- [ ] 此关通过后逐步打开 `dpu-direct=1`、`dpu-ubwc=2`（board toml `kernel_args` 或
      `--kernel-arg` 追加，逐项重编重测，不一次全开）。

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
