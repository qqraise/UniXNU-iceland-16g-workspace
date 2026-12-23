# `uefi-iceland` 16GB+512GB 适配说明

由于原作者未公开私有的 `uefi-iceland` 仓库，本工作区引用了社区重建版 [`KMUIPRO/uefi-iceland`](https://github.com/KMUIPRO/uefi-iceland)。该仓库默认面向 **12GB+256GB** 版本做了调整，在用于 **16GB+512GB（`OPD2513`）** 之前，需要处理以下 3 处事项：

## 1. 补齐原厂高通闭源 DXE（`Binaries/iceland/`）

`Platforms/OnePlus/icelandPkg/Include/DXE.inc` 引用了 `Binaries/iceland/QcomPkg/Drivers/*.inf`。
受零二进制规范限制，社区仓库不包含这些高通闭源驱动，需要从你自己的 OPD2513 原厂 `xbl.elf` / `uefi` 分区中提取（如使用 `UEFIExtract` + Mu-Silicium 提取脚本）并放入：

```text
checkouts/uefi-iceland/Binaries/iceland/
```

## 2. 核对 `MemoryMapLib.c` 中的 `DXE_Heap`（12GB vs 16GB）

查看 `checkouts/uefi-iceland/Platforms/OnePlus/icelandPkg/Library/MemoryMapLib/MemoryMapLib.c` 第 22 行：

```c
{"DXE_Heap", 0x8C0000000, 0x10000000, AddMem, SYS_MEM, SYS_MEM_CAP, Conv, WRITE_BACK_XN},
// iceland 12GB: was 16GB-only 0xB00F0000; UEFI heap reclaims 256 MiB of the 9 GiB high window (sheng 12GiB approach)
```

- 在 16GB+512GB 机型上，`zhangxucheng018/UniXNU-iceland/dts/iceland.dts` 的高位干净内存窗口为 `0x886000000..0xBF0600000`（macOS 可用 `13.50 GiB`）。
- 编译 16GB UEFI 前，请结合自己 16GB 实机的 `/proc/iomem` 与 FDT 核对 `DXE_Heap` 是否恢复为 16GB 基线地址（`0xB00F0000`，注意不要与 `DBI_Dump` / `FD_Reserved` 重叠）。

## 3. 替换 `FdtBlob/oneplus-iceland.dtb`

`Platforms/OnePlus/icelandPkg/FdtBlob/oneplus-iceland.dtb` 是 `KMUIPRO` 从 12GB+256GB 实机抓取的 `/sys/firmware/fdt`。
在 16GB+512GB 机型上，建议从你自己的平板（Root 下读取 `/sys/firmware/fdt` 或解包原厂 `vendor_boot_b`）提取 16GB 对应的 DTB 进行替换。
