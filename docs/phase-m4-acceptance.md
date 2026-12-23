# Phase M4 验收报告与待修复项

验收范围：对照 [`plan_macos.md`](../plan_macos.md) Phase M4 与 [`docs/phase-m4-notes.md`](phase-m4-notes.md)、[`docs/phase-m4-gate5-runbook.md`](phase-m4-gate5-runbook.md)，独立审查相机 CoreMediaIO 用户态、Iris VPU 4.0 视频固件打包与 QcomIris 接线、NT36536 主动手写笔、UFS 4.1 高阶特性补丁、静态门禁、纯开源构建产物及回归检查。

**验收结论：不通过（发现 5 项实机必定失败/功能不可达的 P0 缺陷 + 3 项 P1 + 1 项 P2，须全部修复并复验后再进入 Gate 5 真机实测）**

---

## 一、已实测通过的交付项

| 检查项 | 实测结果 | 证据 |
| --- | --- | --- |
| `apply-m0..m4-fixes.sh` 幂等性与补丁兼容 | ✅ 通过 | M0/M2/M3/M4 全部补丁幂等通过；M1/M3/M4 三份 `board.toml` 补丁经 `M3->M4`、`M1->M3->M4`、`M3->M4->M1` 全部顺序 dry-run 均无冲突 |
| 纯开源内核构建与二进制门禁 | ✅ 通过 | `kernel.macho`（`sha256: b28c287cab1d0edc...`）已包含 UFS/手写笔/视频固件路径改动；`check-pac.py`（8 fixtures / 2659 vtable slots / 7 binaries / 255 objects / 0 untyped PAC）与 `check-undef.py`（15 archives / 0 missing strong / 0 missing weak）全绿 |
| `board.toml` 启动参数长度与语法 | ✅ 通过 | `kernel_args` 共 23 项、拼接总长 600/1000 字节，全部符合 `payload.py:check_args` 正则 |
| 相机用户态编译与 ad-hoc 签名 | ✅ 通过 | `build/camera-userland/` 已产出 4 KiB ad-hoc 签名的 `IcelandCameraHost.app`（含 `org.iceland.camera.extension.systemextension`，其 `extension.entitlements` 已含 `com.apple.security.temporary-exception.iokit-user-client-class = IcelandCameraUserClient`）与 `iceland-camera-probe`；`build/camera-addon.img` 为合法 `NGPUADD2`（7 文件，zlib 校验通过） |
| 手写笔 HID 描述符与工作循环初始化 | ✅ 通过 | `penDescriptor` 9 字节 Digitizer/Pen (`0x0D`/`0x02`) 描述符字节对齐正确；`NativeHidInput::start()` 在 `if (penOnly)` 之前已创建 `inputLoop`；`IcelandTouchProbe.cpp:542` 使用 `uint8_t raw[NVT_COORD_BUF_LEN]`（80 字节） |
| QcomIris 多路预算与 `SurfaceRelease` | ✅ 通过 | pinned `QcomIris` 的 `VtHost.cpp` 与 `IrisSession.c` 均包含多路会话上限、`SurfaceRelease` 回收及 H.264/HEVC/VP9/AV1 路径 |
| 发布门禁与身份占位符 | ✅ 通过 | `scripts/check-publishable.sh --all` 通过（120 files checked）；`scripts/board-identity.sh --status` 为 `placeholders` |

---

## 二、待修复项（按优先级）

### P0 — 真机必定失败、数据损坏风险或核心特性完全不可达（必须修复）

#### 1. UFS `opd_ufs_host_reset_locked()` 写 `HCE=0→1` 后未发 `DME_LINKSTARTUP`，必然失败且永久打断 UniPro 链路
- **涉及位置**：
  - `patches/m4/iceland-ufs-advanced.patch:1010-1052`（`opd_ufs_host_reset_locked`）
  - `checkouts/UniXNU-iceland/patches/xnu-12377/iceland-board-ufs-pac.patch:731-738`（`opd_ufs_ensure_ready_locked`）
- **根因**：
  - 按 UFSHCI（JESD223 §7.1.1）规范，写 `HCE=0` 再写 `HCE=1` 会复位整个 UniPro 链路；`HCE` 变 1 且 `HCS.UCRDY` 变 1 后，**`HCS.DP`（Device Present）必定为 0**，直到主机显式下发 `DME_LINKSTARTUP`（`UICCMD = 0x16`）并成功后链路才重新建立。
  - 当前 `opd_ufs_host_reset_locked()` 在 `HCE=1` + `HCS.UCRDY=1` 后**未发送 `DME_LINKSTARTUP`**，直接调用 `opd_ufs_ensure_ready_locked()`；而 `opd_ufs_ensure_ready_locked()` 开头即判断 `if (!(hce & 1U) || !(hcs & OPD_HCS_DP) || (mcq & 1U)) return false;`。
  - 结果：一旦任意 UFS 命令出错触发 `opd_ufs_host_reset_locked()`，该函数不仅 **100% 失败**（`host reset #1 failed (re-init)`），还会把原本仅单次超时的 UniPro 链路彻底打死，导致后续全部 UFS 读写永久失败直至硬重启（对照参考 `mzakamin-hub/UniXNU-iceland` `hakios_iceland_ufs.c`，`HCE=0→1` 后明确执行 `DME_LINKSTARTUP`、power mode 恢复、request list、`NOP OUT`、`fDeviceInit` 与 unit-attention `TUR`）。
- **修复要求**：
  - [ ] 在 `opd_ufs_host_reset_locked()` 中实现分级恢复：先清 `UTRLCLR` + 退出 hibern8 + `TUR` 尝试无损恢复；仅在控制器确实卡死升级到 `HCE=0→1` 时，按 UFSHCI 规范下发 `DME_LINKSTARTUP`（`UICCMD = 0x16`，等待 `IS.UCCS` 与 `HCS.DP==1`，允许至少 1 次重试），随后重配 `UTRLBA/UTRLRSR`、发送 `NOP OUT`（或确认设备就绪）及 `TUR` 清除 Unit Attention。
  - [ ] 若尚未完成完整 UniPro/UFS 4.1 链路重建验证（如 PHY/power-mode 依赖），不要在未执行 `DME_LINKSTARTUP` 的情况下盲目写 `HCE=0` 破坏链路。

#### 2. UFS 31-tag 并发队列存在三重致命缺陷：UPIU 漏填 Task Tag、写路径被 `opd_write_lba_allowed` 截断、`IcelandUfsWindow` 每次 I/O 切死在 ≤28 扇区
- **涉及位置**：
  - `patches/m4/iceland-ufs-advanced.patch:1224-1279`（`opd_ufs_batch_locked`）
  - `checkouts/UniXNU-iceland/patches/xnu-12377/iceland-board-ufs-pac.patch:611-615`（`opd_write_lba_allowed`）
  - `checkouts/UniXNU-iceland/package/IcelandUfs.cpp:17, 199-227`（`kMaxChunkSectors = 28`）
- **根因**：
  1. **并发 UPIU 未设置 Task Tag（`upiu[3]` 全为 0）**：JESD220 Command UPIU 头中 `upiu[2]` 为 LUN、`upiu[3]` 为 **Task Tag**。`opd_ufs_batch_locked()` 将 `upiu[32]` 清零后只填了 `upiu[0]`、`upiu[1]`、`upiu[12..15]` 与 CDB，**所有 `i = 0..nchunks-1` 个并发槽位均使用 `Task Tag = 0`**！在多 tag 同时写入 `UTRLDBR` 掩码时，重复 Task Tag 违反 JESD220 §10.5.3，真机 UFS 4.1 控制器/颗粒会直接以 Overlapped Command / Invalid Task Tag 拒绝或挂死。
  2. **多 tag 并发写 100% 是死代码**：`opd_ufs_batch_locked()` 第 1228 行检查 `if (write && !opd_write_lba_allowed(abs_lba, sectors)) return -1;`；但 `opd_write_lba_allowed(lba, cnt)` 第 613 行硬性规定 `if (cnt == 0 || cnt > OPD_MAX_XFER_SECS) return false;`（`OPD_MAX_XFER_SECS = 28`）。因此凡 `sectors > 28` 的写请求都在第 1228 行直接返回 `-1` 回退顺序单 tag；而 `sectors <= 28` 时 `nchunks = (sectors + 27) / 28 = 1`，同样只有 1 个 tag。**任何写请求都永远不会触发多 tag 并发**。
  3. **`IcelandUfsWindow::doAsyncReadWrite()` 将单次 I/O 切死在 ≤28 扇区（112 KiB）**：`IcelandUfs.cpp:17, 200-203` 强制 `if (secs > kMaxChunkSectors) secs = kMaxChunkSectors;`（`kMaxChunkSectors = 28`），因此来自 Extra/OS/SystemOS/App 窗口的**所有读与写**传给 `opd_ufs_unixnu_read/write` 时都满足 `secs <= 28`，永远只能算出 `nchunks == 1`，31-tag 队列对 `IcelandUfsWindow` **完全不可达**（Gate 5 的 `dd bs=1m` 压测实际测到的全是单 tag！）。
- **修复要求**：
  - [ ] 在 `opd_ufs_batch_locked()` 中为每个并发槽位设置唯一 Task Tag：`upiu[2] = 0x00;`（LUN 0）、`upiu[3] = (uint8_t)i;`（Task Tag `0..30`），并在响应校验时验证返回 Task Tag 匹配。
  - [ ] 修复写路径的批量范围检查：对整批 `(abs_lba, sectors)` 校验是否完全落在 Data 写窗口 `[opd_unixnu_data_min_lba, OPD_UNIXNU_LAST_LBA]` 内且 `sectors <= OPD_Q31_TAGS * OPD_MAX_XFER_SECS`（每个子块仍逐块调用 `opd_write_lba_allowed(lba, cnt)`）。
  - [ ] 在 `opd_ufs_unixnu_read/write` 中按每波最多 `OPD_Q31_TAGS * OPD_MAX_XFER_SECS`（868 扇区）循环分波调用 `opd_ufs_batch_locked()`，避免 >868 扇区的大 I/O 回退成单 tag。
  - [ ] 扩大 `IcelandUfsWindow` 的单次传输块上限与 `bounce_` 缓冲（如 1 MiB / 256 扇区或按需分块至多 868 扇区），使 Extra 盘 `dd bs=1m` 等大块读写真正触发多 tag 并发。

#### 3. UFS 4 MiB DMA Arena 存在 ARM64 Cache 别名未清洗风险（Normal-WB DRAM 映射为 Device-nGnRnE）
- **涉及位置**：
  - `patches/m4/iceland-m4-ufs.patch:82-98`（`IcelandSourceStorage.cpp`）
  - `patches/m4/iceland-ufs-advanced.patch:980-995`（`opd_ufs_set_dma_arena`）
- **根因**：
  - `IcelandSourceStorage.cpp` 使用 `IOBufferMemoryDescriptor::inTaskWithPhysicalMask(..., kIODirectionInOut | kIOMemoryPhysicallyContiguous, ...)` 申请 4 MiB 普通 DRAM，未传 `kIOMapInhibitCache`，也未对该物理区间执行 D-cache clean & invalidate。
  - 该 4 MiB 内存刚由内核归零/复用，存在脏的 Normal Write-Back 缓存行；随后 `opd_ufs_set_dma_arena()` 直接用 `ml_io_map(phys, size)` 建立非缓存（Device-nGnRnE）别名供 UFS 控制器直接 DMA 读写 UTRL/UCD/数据槽。
  - 在 ARM64 上，Normal-WB 脏缓存行随时可能被逐出并覆盖正在由 UFS 硬件读写的新 UTRD/UCD/DMA 数据，引发极难排查的随机文件系统损坏或 UFS 超时。
- **修复要求**：
  - [ ] 分配 4 MiB DMA arena 后，在调用 `opd_ufs_set_dma_arena()` 之前对其虚拟/物理地址范围执行完整的 D-cache clean & invalidate（如 `flush_dcache(phys, arenaBytes, TRUE)` 或使用 `kIOMapInhibitCache` 映射），确保无任何 Normal-WB 脏缓存行残留；同时确保 `opd_ufs_set_dma_arena()` 仅在 UFS 硬件锁保护下且无 in-flight DMA 时切换基址。

#### 4. `IcelandUfsWindow` 未声明 `kIOStorageFeaturesKey` / `kIOStorageFeatureUnmap`，导致 APFS 永远不会调用 `doUnmap()`
- **涉及位置**：
  - `patches/m4/iceland-m4-ufs.patch:26-66`
  - `checkouts/UniXNU-iceland/package/IcelandUfs.cpp:114-160, 241-271`
  - 对照 `IOStorageFamily`：`IOMediaBSDClient.cpp:2234-2275`、`IOStorage.cpp:172-182`、`IOUserBlockStorageDevice_kext.cpp:693-695`
- **根因**：
  - 在 macOS `IOStorageFamily` 中，仅重写 `IOBlockStorageDevice::doUnmap()` 不会使上层启用 TRIM：`IOMediaBSDClient` 处理 `DKIOCGETFEATURES` 时检查属性表 `kIOStorageFeaturesKey`（`"IOStorageFeatures"`）下的 `kIOStorageFeatureUnmap`（`"Unmap"` = `kOSBooleanTrue`），只有该标志为真才会置位 `DK_FEATURE_UNMAP`，APFS 据此决定是否发送 `DKIOCUNMAP`。
  - `IcelandUfsWindow::start()` 未发布 `kIOStorageFeaturesKey`，导致 `DK_FEATURE_UNMAP` 恒为 0，APFS 永远不会调用 `doUnmap()`。
- **修复要求**：
  - [ ] 在 `IcelandUfsWindow::start()` 中，当 `spec_.writable` 为真（且 `iceufs_trim != 0`）时，创建并设置 `kIOStorageFeaturesKey` 字典，写入 `kIOStorageFeatureUnmap = kOSBooleanTrue`（以及 `kIOStorageFeatureForceUnitAccess = kOSBooleanTrue`），使 `IOMedia` / APFS 正确识别 `DK_FEATURE_UNMAP`。
  - [ ] 在 `scripts/checks/check-m4-config.py` 中增加 `kIOStorageFeaturesKey` / `kIOStorageFeatureUnmap` 回归检查。

#### 5. 相机 Add-on 未合入主 Runtime Add-on 且未写入 Owner Trust Cache CDHash，实机会被 AMFI `SIGKILL` 且与 GPU/视频固件 Add-on 冲突
- **涉及位置**：
  - `scripts/build-camera-userland.sh:127-134`
  - `scripts/m4-pack-addon.py:1-55`
  - `docs/phase-m4-gate5-runbook.md:20-31`
  - 对照：`checkouts/UniXNU/profiles/os/macos-27.3-26C5035r/profile.toml:108`（`amfi-only-platform-code = 1`）、`checkouts/UniXNU/scripts/build-boot-runtime.py:766-807`
- **根因**：
  1. **AMFI 拒绝运行**：`macos-27.3-26C5035r` 启用了 `amfi-only-platform-code = 1`，所有 ad-hoc 签名的用户态 Mach-O（`IcelandCameraHost`、`IcelandCamera` system extension、`iceland-camera-probe` 共 3 个 CDHash）必须写入 `kernel.macho.trustcache` 才能执行；但 `build-camera-userland.sh --addon` 仅打包了独立 `NGPUADD2`，并未将这 3 个 CDHash 合入 owner trust cache。
  2. **单 Add-on 槽位冲突**：`unixnu build payload` 仅携带一个 `kernel.macho.gpuaddon`。若直接把 `build/camera-addon.img` 传给 `--gpu-addon`，会覆盖掉 `NativeAdrenoMetal.bundle`、`vpu40_2v.mbn`、`libunixnu_airdrop_compat.dylib` 等所有运行时组件。
- **修复要求**：
  - [ ] 提供统一的 Add-on 合并与 TrustCache 追加流程（推荐：在 `scripts/build-camera-userland.sh` 增加 `--merge-runtime <runtime-dir>` 或在 `scripts/build-full.sh` payload 前自动/按开关调用 `addon-add-dir.py --addon` 将相机文件合入主 `gpu_addon`，并调用 `trust-append-module.py` 将 `userland-manifest.json` 中的 3 个 CDHash 追加进 `owner-trust.bundle`）。
  - [ ] 在 `docs/phase-m4-gate5-runbook.md` 中更新为实际可执行的合并与签名信任步骤，避免误导用户直接用 `camera-addon.img` 替换主 `gpu_addon`。

---

### P1 — 构建链与脚本健壮性缺陷（建议在 Gate 5 前修复）

#### 6. `scripts/checks/check-m4-config.py` 缺少 Python 3.11+ 自动切换，用系统 `/usr/bin/python3` 直接崩溃
- **涉及位置**：
  - `scripts/checks/check-m4-config.py:10`
  - 对照 `scripts/checks/check-m3-config.py:25-30`
- **根因**：
  - 实测 `/usr/bin/python3 scripts/checks/check-m4-config.py` 直接抛出 `ModuleNotFoundError: No module named 'tomllib'`（退出码 1），未像 `check-m3-config.py` 一样在缺少 `tomllib` 时自动 `os.execv('/opt/homebrew/bin/python3', ...)`。
- **修复要求**：
  - [ ] 在 `scripts/checks/check-m4-config.py` 顶部加入与 `check-m3-config.py` 相同的 Homebrew Python `os.execv` 回退逻辑。

#### 7. `stage-video-firmware.py` 硬编码 `parents[3]` 路径脆弱，且 `build-full.sh` / `extract-opd2513-uefi-inputs.sh` 未联动视频固件
- **涉及位置**：
  - `patches/m4/iceland-m4-video-firmware.patch:70`（`ws_root = Path(__file__).resolve().parents[3]`）
  - `scripts/apply-m4-fixes.sh:66-70`
  - `scripts/build-full.sh`、`scripts/extract-opd2513-uefi-inputs.sh`
- **根因**：
  - `apply-m4-fixes.sh` 将 `stage-video-firmware.py` 复制到 `tree/scripts/stage-video-firmware.py`，在该路径下 `parents[3]` 是 `.../macos-27.3-26C5035r` 而非工作区根目录（仅因 `build-boot-runtime.py` 恰好从 `request['device']` 调用才侥幸命中）。
  - 同时 `build-full.sh` 未导出 `ICELAND_VIDEO_FW_DIR`，而 `check-inputs.sh` 已把 `inputs/video-fw/vpu40_2v.mbn` 设为强门禁，但 `extract-opd2513-uefi-inputs.sh` 尚未提供拉取该固件的联动支持。
- **修复要求**：
  - [ ] 修改 `stage-video-firmware.py`：向上遍历 `Path(__file__).resolve().parents` 定位包含 `inputs/video-fw` 或 `repos-m4.env` 的工作区根目录，不再硬编码 `parents[3]`。
  - [ ] 在 `scripts/build-full.sh` 中导出 `ICELAND_VIDEO_FW_DIR="${ICELAND_VIDEO_FW_DIR:-$WS_ROOT/inputs/video-fw}"`（并在 `extract-opd2513-uefi-inputs.sh` 补齐可选拉取/提示）。

#### 8. `apply-m4-fixes.sh` 触发在线 `git fetch` 破坏离线幂等性
- **涉及位置**：
  - `scripts/apply-m4-fixes.sh:73-75`
  - `scripts/build-camera-userland.sh:50-63`
  - `scripts/setup-workspace.sh`
- **根因**：
  - `setup-workspace.sh` 未检出 `checkouts/iceland-gpu-userland`，导致 `apply-m4-fixes.sh` 调用 `build-camera-userland.sh --check` 时在补丁应用阶段隐式发起 GitHub `git fetch`，离线环境会直接失败。
- **修复要求**：
  - [ ] 在 `scripts/setup-workspace.sh` 中统一检出并锁定 `checkouts/iceland-gpu-userland`（使用 `repos-m2.env` 的 `ICELAND_GPU_USERLAND_URL` / `ICELAND_GPU_USERLAND_COMMIT`），确保 `apply-m4-fixes.sh` 与 `build-camera-userland.sh --check` 完全离线幂等。

---

### P2 — 交互细节与文档瑕疵（低风险，建议一并清理）

#### 9. 手写笔 `penPalmActive()` 抬离感应区即失效 + 零星文档/代码清理
- **涉及位置**：
  - `patches/m4/iceland-m4-pen.patch:320-322`（`penPalmActive`）
  - `docs/phase-m4-notes.md:72`（拼写错误 `iceland奘-shenghid-pen.patch`）
  - `patches/m4/iceland-ufs-advanced.patch:294`（未使用静态变量 `opd_poll9_set_seen`）
- **根因**：
  - `penPalmActive()` 要求 `pen.inRange` 为真；当笔抬离屏幕离开悬停高度后 `penRelease()` 立即将 `pen.inRange` 清为 `false`，使 300 ms 抬笔防误触宽限期立即失效（与 `docs/phase-m4-notes.md` “抬起后 300 ms 内抑制手指帧”不符）。
- **修复要求**：
  - [ ] 将 `penPalmActive()` 改为 `cfg.on && cfg.palm && (pen.inRange || (pen.tipAtUs != 0 && (nowUs - pen.tipAtUs) < kPenPalmUs))`（睡眠时清零 `pen.tipAtUs`）。
  - [ ] 修正 `docs/phase-m4-notes.md:72` 中的补丁名拼写，并移除 `iceland-ufs-advanced.patch` 中未使用的 `opd_poll9_set_seen`。

---

## 三、修复完成后的复验清单

完成上述修复后，请依次执行以下命令复验：

```sh
# 1. 全量补丁幂等与系统 python3 兼容性验证
./scripts/apply-m0-fixes.sh && ./scripts/apply-m2-fixes.sh && ./scripts/apply-m3-fixes.sh && ./scripts/apply-m4-fixes.sh
/usr/bin/python3 scripts/checks/check-m4-config.py

# 2. 纯开源全量构建 + PAC / undef 门禁
./scripts/build-opensource.sh
/opt/homebrew/bin/python3 scripts/check-pac.py
/opt/homebrew/bin/python3 scripts/check-undef.py

# 3. 相机 userland 编译、签名与 add-on/TrustCache 合并工具干跑验证
./scripts/build-camera-userland.sh --addon build/camera-addon.img

# 4. 验证内核字符串包含新修复特征（DME_LINKSTARTUP / IOStorageFeatures / Unmap 等）与发布门禁
./scripts/board-identity.sh --status
./scripts/check-publishable.sh --all
```
