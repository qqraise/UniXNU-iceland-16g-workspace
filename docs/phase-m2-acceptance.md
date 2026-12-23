# Phase M2 验收记录与待修复项清单

- **验收对象**：[`plan_macos.md`](../plan_macos.md) Phase M2（GPU 用户态双路线构建链、GPU Hang 恢复与 fence-deadline boost、外接 DP HBR3/宽屏/音频与非供电扩展坞 VBUS）
- **验收日期**：2026-12-24（复验更新）
- **验收结论**：**有条件通过**（原 6 项 P0/P1/P2 待修复项已全部验证关闭，`./scripts/build-opensource.sh` 全量回归与门禁全绿；复验在新引入的 `gGpuFenceWaitSlots` 并发释放路径检出 **1 项 P1 锁自由竞态 `#7`**，留待后续修复）

---

## 一、已验证通过的部分

- **版本锁定与补丁可应用性**：[`repos-m2.env`](../repos-m2.env) 锁定 `iceland-gpu-userland@eec4c5de` 与 `mzakamin-hub/UniXNU-iceland@a059578f`；`./scripts/apply-m2-fixes.sh` 实测幂等通过，7 份补丁（3 份 `AdrenoMetal` + 1 份 `Adreno740` + 3 份 `UniXNU-iceland`）全部干净应用。
- **GPU 热重启底层链路**：确认 `build-iceland-adreno840.py` 编译 `package/adreno840/NativeAdrenoRing.cpp`，其 `NativeAdrenoRing::restart(completed)` 会调用 `program()` 重编 `CP_RB_BASE`/`CP_RB_RPTR_ADDR`/`CP_RB_CNTL` 与指针，与 `icelandGpuRestart()` 的 SQE/GBIF halt → `RBBM_SW_RESET_CMD` → `mode7()` → `CP_ME_INIT` 顺序匹配。
- **DP 音频基线与 HBR3 ACR**：确认基线 `package/dp/IcelandDp.c` 已具备 DPA1/DPA2/DPA3（48 kHz 2ch 16-bit LPCM），本阶段已补齐索引 3 的 HBR3 ACR 表（`0x80004130`）与 `mmcx.lvl` 投票、HBR3→HBR2 回退、`s3_wide` 像素时钟半频及 `DATABUS_WIDEN`。
- **静态门禁与发布合规**：`./scripts/check-publishable.sh --all` 返回 `OK (91 files checked)`；`check-pac.py`（2659 slots / 0 untyped PAC）与 `check-undef.py`（0 missing strong / 0 missing weak）通过。

---

## 二、待修复项清单

### [P0 · 必修阻断 #1] `scripts/setup-workspace.sh` 两处全新环境必挂缺陷

- **位置**：[`scripts/setup-workspace.sh`](../scripts/setup-workspace.sh) 第 118–119 行、第 134–140 行、第 155 行
- **实测问题**：
  1. **OpenSSL 检出路径写错**：第 118 行写为 `ensure_uefi_dep "Silicon/Silicium/OpensslPkg/OpensslLib/openssl"`，漏掉了 `/Library/`（正确路径为 `Silicon/Silicium/OpensslPkg/Library/OpensslLib/openssl`，与 `.gitmodules` 和 `apply-m1-fixes.sh:93` 一致），导致 `setup-workspace.sh` 把 openssl 克隆到错误目录。
  2. **缺少 M2 必需子模块初始化**：第 155 行调用 `"$WS_ROOT/scripts/apply-m2-fixes.sh"`（要求 `drivers/AdrenoMetal` 和 `drivers/Adreno740` 存在），但第 134–140 行的 `git submodule update --init` **未包含 `drivers/AdrenoMetal` 与 `drivers/Adreno740`**。在全新工作区执行 `./scripts/setup-workspace.sh` 将必挂于第 155 行并报错 `ERROR: AdrenoMetal submodule missing; run ./scripts/setup-workspace.sh`。
- **修复要求**：
  - [x] 第 118 行路径修正为 `Silicon/Silicium/OpensslPkg/Library/OpensslLib/openssl`。（复验通过）
  - [x] 第 134–140 行的 `UniXNU` 子模块列表补入 `drivers/AdrenoMetal` 与 `drivers/Adreno740`。（复验通过）
- **复测方法**：确认 `setup-workspace.sh` 检出的 openssl 路径与 `apply-m1-fixes.sh` 一致，且 `setup-workspace.sh` 在已清理上述两个子模块后仍能跑通退出 `0`。

---

### [P0 · 必修阻断 #2] `scripts/build-gpu-userland.sh` Native 路线存在 Catch-22 死锁

- **位置**：[`scripts/build-gpu-userland.sh`](../scripts/build-gpu-userland.sh) 第 215–231 行
- **实测问题**：
  - `--route native` 分支在第 216 行**无条件**先执行 `build-native-metal-plugin.py --check-env`，若返回非 0 则第 221 行直接 `exit 1`。
  - 但查 `checkouts/UniXNU/scripts/build-native-metal-plugin.py:700-880` 可知：`--check-env` 会强制检查预编译的 `mesa_src_pin`（`.cache/mesa-work`）和 14 个 `mesa_arm64e_compiler_archives`（首次运行必然缺失）；而真正自动拉取并编译这些 Mesa 编译器归档的 `ensure_mesa_compiler_archives()` 只有在第 229 行（**不带 `--check-env`** 的正式构建）中才会执行。
  - 结果：即使宿主机已经装好 `rustup 1.98.0 + rust-src`，执行 `./scripts/build-gpu-userland.sh` 也会在第 221 行**永久卡死**，永远无法到达第 229 行完成首次构建。
- **修复要求**：
  - [x] 仅在 `CHECK_ONLY=1` 时调用 `--check-env` 并打印宿主缺口报告（并在输出中区分“必须手动安装的宿主工具如 `rustup/cargo`”与“首次构建自动生成的 Mesa 静态库”）。（复验通过）
  - [x] 在 `CHECK_ONLY=0`（正式构建）时，只校验必需宿主机工具（`cargo`/`rustup`/Xcode SDK），然后直接执行第 229 行 `build-native-metal-plugin.py --target macos27 --source drivers/NativeMetal --pagesize "$PAGESIZE" --no-seed-cache`，让其自行完成 `ensure_mesa_compiler_archives()` 与内置 `check_env()`。（复验通过）
- **复测方法**：模拟 `CHECK_ONLY=0` 路径确认不会因为缺少 `.cache/mesa-work` 或 `mesa_arm64e_compiler_archives` 在进入 `build-native-metal-plugin.py` 之前提前 `exit 1`。

---

### [P0 · 必修逻辑缺陷 #3] Fence-Deadline Boost 永不取消 + 截止时间覆盖竞态

- **位置**：
  - [`patches/m2/unixnu-gpu-fence-deadline-hook.patch`](../patches/m2/unixnu-gpu-fence-deadline-hook.patch)（`NativeAdrenoSubmit.cpp`）
  - [`patches/m2/iceland-gpu-hang-recovery-fboost.patch`](../patches/m2/iceland-gpu-hang-recovery-fboost.patch)（`IcelandGpuPower.cpp` 第 1117–1139、1721–1738 行）
- **审计发现**：
  1. **空闲 GPU 幽灵提频（永不取消）**：`NativeAdrenoSubmit::wait()` 入口以 `timeout_us`（macOS Metal/WindowServer 常传 `500 ms`–`1000 ms`）调用 `iceland_gpu_fence_deadline_notify(timeout_us)`，但在 fence 于 1–2 ms 内正常完成后**从未取消** `gGpuFenceBoostAt`/`gGpuFenceBoostUntil`。约 1 秒后 GPU 已完全空闲时，`gpuDcvsThread` 会误判到达 deadline 并把空闲 GPU 强行拉至 2× 频率持续 50 ms，造成无谓功耗与时钟抖动。
  2. **晚截止时间覆盖早截止时间**：`iceland_gpu_fence_deadline_notify()` 无条件覆盖 `gGpuFenceBoostAt = at`，若先前有一个 8 ms 紧急截止等待、随后另一个线程发起 1000 ms 等待，紧急 boost 会被冲掉。
  3. **计数失真**：`gGpuFenceBoostCount` 在 50 ms 窗口内每个 DCVS 轮询周期都会自增，而非按一次 boost 事件计数。
- **修复要求**：
  - [x] 在 `NativeAdrenoSubmit::wait()` 完成/退出时通知取消（或由 `iceland_gpu_fence_deadline_notify` 维护待等计数 / 传入 `fence` 并在 `gpuDcvsThread` 触发前校验仍有未完成 GPU 任务 `gSubmit.outstanding() > 0`），确保已完成的 fence 绝不在空闲期触发幽灵 boost。（复验通过：已接入 RAII `IcelandFenceBoostWait` + `iceland_gpu_fence_deadline_cancel` + `gSubmit.outstanding() == 0` 保护；槽位释放竞态单列为下节 `#7`）
  - [x] 更新 `gGpuFenceBoostAt` 时仅在当前无有效窗口或新 `at` 更早时才提前覆盖（避免长超时冲掉短超时）。（复验通过：已改为 16 槽位独立存储，互不覆盖）
  - [x] 仅在进入新 boost 窗口的边沿递增 `gGpuFenceBoostCount`（避免同一 50 ms 窗口刷爆前 32 条日志配额）。（复验通过：已引入 `fenceBoostWindow` 边沿标志）

---

### [P1 · 高风险 #4] `IcelandDpuDirect.cpp` `kDpoJournal = 112` 在 `>2560` 双 LM 合并模式下无余量易溢出

- **位置**：[`patches/m2/iceland-dp-hbr3-wide.patch`](../patches/m2/iceland-dp-hbr3-wide.patch)（`package/IcelandDpuDirect.cpp` 第 959、1053、1189–1315 行）
- **审计发现**：
  - 实算 `o->merged == true`（`nh = 2`）时 `dpoStart()` 中的 `dpoWrite()` 写入项数：
    - 双半区循环：`2 × (32 必写 + 最多 10 个 stage 清理) = 64 ~ 84` 条；
    - `MERGE_3D`：`1` 条；
    - `INTF_0` 时序引擎：`21` 条；
    - `CTL_1` 通道配置：`6` 条；
    - 合计 **92 ~ 112 条**，最坏情况刚好撞到 `kDpoJournal = 112` 天花板（0 余量）。一旦任何后续修改或状态再多 1 条寄存器写入，`dpoWrite()` 就会打印 `journal full` 并**静默丢弃 `wr()`**（丢掉末尾 `CTL_1` 激活写会导致宽屏黑屏或 `dpoUndo()` 还原不全）。
  - 另外第 1194 行 `o->m3d = 2u + (o->lm1 - 4u) / 2u;` 在 `o->lm1 < 4u` 时会无符号下溢，建议补充范围校验。
- **修复要求**：
  - [x] 将 `kDpoJournal` 从 `112u` 扩大至 `192u`（或 `256u`）。（复验通过：已扩至 `192u`）
  - [x] 在 `dpoStart()` 合并路径校验 `o->lm1 >= 4u && o->m3d < 6u`，避免寄存器基址越界。（复验通过）

---

### [P1 · 功能与工程缺陷 #5] `otg_notif_mask` 掩码误用 & `prepare_turnip_extras` 污染共享工作树

- **位置**：
  - [`patches/m2/iceland-vbus-otgfast.patch`](../patches/m2/iceland-vbus-otgfast.patch)（`package/power/IcelandBatteryProbe.cpp` 第 474–477 行）
  - [`scripts/build-gpu-userland.sh`](../scripts/build-gpu-userland.sh) 第 159–174 行
- **审计发现**：
  1. **VBUS 日志条件与掩码 bug**：`IcelandBatteryProbe.cpp:474-476` 写为 `if (fastSource && !b->otg_boost_on && b->otg_notif_mask == 0u) { ... b->otg_notif_mask = 8u; }`。但插线时 SOCCP 通常先发 `0x53` 置位 `otg_notif_mask |= 4u`，导致 `== 0u` 为假、`[battery] otgfast:` 日志（Gate 3 §3.5 验收判据）永不打印；且未过滤 `!partnerDfp`，也未在拔线分支清除 bit3。
  2. **Turnip 路线弄脏共享 `UniXNU`**：`prepare_turnip_extras()` 会直接修改 `checkouts/UniXNU/scripts/data/adreno-compiler-inputs.json` 并复制补丁到 `checkouts/UniXNU/patches/mesa/`，导致 `checkouts/UniXNU` 长期脏树，后续切换回 `--route native` 时会破坏 `mesa_patch_identity` 一致性。
- **修复要求**：
  - [x] `IcelandBatteryProbe.cpp` 改为 `if (fastSource && !partnerDfp && !b->otg_boost_on && (b->otg_notif_mask & 8u) == 0u) { ... b->otg_notif_mask |= 8u; }`，并在拔线重置分支增加 `b->otg_notif_mask &= ~8u;`。（复验通过）
  - [x] `prepare_turnip_extras()` 仅在 Turnip 构建期间临时注入并在退出时（`trap`）恢复 `adreno-compiler-inputs.json` 与临时复制的 `patches/mesa/mesa-iceland-*.patch`，或使用独立的临时工作目录隔离。（复验通过：已加入 `cleanup_turnip_extras` + `trap ... EXIT`）

---

### [P2 · 轻微收口 #6] `icelandGpuRestart` 指针一致性 & Gate 3 手册双路线 boot-arg 区分

- **位置**：
  - [`patches/m2/iceland-gpu-hang-recovery-fboost.patch`](../patches/m2/iceland-gpu-hang-recovery-fboost.patch)（`IcelandGpuPower.cpp` 第 1670–1686 行）
  - [`docs/phase-m2-gate3-runbook.md`](phase-m2-gate3-runbook.md) 第 2 节
- **修改要求**：
  - [x] `icelandGpuRestart(void *, NativeAdrenoRing *ring, uint32_t completed)` 中将 `cpInit.run(&gRingIo, &gRing, ...)`、`gRing.idle(...)`、`gRing.submitUnfenced(...)` 统一改为使用传入参数 `ring`。（复验通过）
  - [x] 在 `docs/phase-m2-gate3-runbook.md` 中明确标注：`agx-mac-profile=1` / `agx-mac-fetch=0` / `ci-mps=0` 属于 `--route turnip`（`AdrenoMetal`）路线参数，`--route native`（`UniXNU/NativeMetal`）不消费该组 boot-arg，避免真机排查混淆。（复验通过）

---

### [P1 · 复验新检出 #7] `gGpuFenceWaitSlots` 并发释放竞态（先释放回 `0` 后清零字段）

- **位置**：[`patches/m2/iceland-gpu-hang-recovery-fboost.patch`](../patches/m2/iceland-gpu-hang-recovery-fboost.patch)（`package/adreno840/IcelandGpuPower.cpp` 中 `iceland_gpu_fence_deadline_cancel()` 与 `iceland_gpu_sleep()`）
- **审计发现**：
  - 两处释放槽位时都先用 `CAS(state: 2 -> 0)` 将槽位标为“空闲”，**之后**才清零 `fence` / `at` / `until`：
    ```cpp
    if (__atomic_compare_exchange_n(&gGpuFenceWaitSlots[i].state, &expect, 0u, false,
                                    __ATOMIC_ACQ_REL, __ATOMIC_RELAXED)) {
        gGpuFenceWaitSlots[i].fence = 0;   // <-- 竞态窗口：已被其他线程重新占用！
        gGpuFenceWaitSlots[i].at = 0;
        gGpuFenceWaitSlots[i].until = 0;
    }
    ```
  - **触发后果**：当线程 A 刚把 `state` 置 `0`、尚未清零字段时，并发线程 B 的 `iceland_gpu_fence_deadline_notify()` 可立刻 `CAS(0 -> 1)` 抢占该槽位、写入新的 `fence/at/until` 并发布 `state = 2`；随后线程 A 执行清零语句覆写掉线程 B 的新槽位，导致线程 B 后续 `cancel(newFence)` 无法匹配并造成**槽位永久泄漏**（直至休眠清表）。
- **修复要求**：
  - [ ] 将 `iceland_gpu_fence_deadline_cancel()` 与 `iceland_gpu_sleep()` 均改为 `2 -> 1 -> 0` 三态释放（持有 `state == 1` 期间清零字段，最后再释放回 `0`）：
    ```cpp
    uint32_t expect = 2u;
    if (__atomic_compare_exchange_n(&gGpuFenceWaitSlots[i].state, &expect, 1u, false,
                                    __ATOMIC_ACQ_REL, __ATOMIC_RELAXED)) {
        gGpuFenceWaitSlots[i].fence = 0;
        gGpuFenceWaitSlots[i].at = 0;
        gGpuFenceWaitSlots[i].until = 0;
        __atomic_store_n(&gGpuFenceWaitSlots[i].state, 0u, __ATOMIC_RELEASE);
        return; // iceland_gpu_sleep() 中不 return，继续清空其余槽位
    }
    ```
- **复测方法**：同步更新补丁与 `checkouts/UniXNU-iceland/package/adreno840/IcelandGpuPower.cpp` 后重跑 `./scripts/apply-m2-fixes.sh` 与 `./scripts/build-opensource.sh`，确认 0 冲突、编译与 `check-pac.py`/`check-undef.py` 全绿。

---

## 三、修复完成后的离线复验命令

全部待修复项完成后，依次执行以下命令确认全部通过：

```sh
./scripts/setup-workspace.sh                  # 验证 openssl 正确路径 + AdrenoMetal/Adreno740 子模块 + M2 补丁全绿
./scripts/apply-m2-fixes.sh                   # 验证 7 份 M2 补丁幂等通过
./scripts/build-opensource.sh                 # 验证 M0/M2 合并后 Gate 1 + check-pac + check-undef 全绿
./scripts/build-gpu-userland.sh --check || true   # 仅报错缺失宿主机工具（如 cargo/rustup），非 --check 不被 --check-env 死锁
./scripts/check-publishable.sh --all          # 零二进制/敏感信息/许可证门禁全绿
```
