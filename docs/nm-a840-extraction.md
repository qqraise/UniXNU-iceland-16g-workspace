# NativeMetal PR #97 A840 delta 抽取报告（相对基线 `7b8620c`）

> 抽取时间：2026-12-26。数据源：`git clone https://github.com/UniXNU/NativeMetal.git` + `fetch pull/97/head`（`b748690`）与 `pull/106/head`（`0f2855a`），全部结论基于本地 git 对象实测，非 API 摘要。
> 产物位置：`patches/nm-a840/`（本文档 §3–§4）。

## 1. 对先前调研材料的三处修正（实测）

| # | 先前说法 | 实测结果 |
|---|---|---|
| 1 | "所有 `feat(a830)` 系列 PR 都以 `7b8620c` 为基线" | **对 #97 不成立**。`git merge-base 7b8620c pr97` = `e6fc480`（PR #70 合并点），落后 `7b8620c` **61 个提交**；#97 不是 `7b8620c` 的后代，这正是它 Draft + `mergeable=false` 的根因。#106 确为 `7b8620c` 直接后代（`mergeable=true`）。 |
| 2 | "#97 的 Mesa pin 是 `8f28923772f1`(mesa-iceland-nm)，与 #106 的 `6faf5977` 二选一" | **#97 的 `manifests/mesa_pin.json` 仍是基线 `85fda3b36405…`（tree `b72ff1eb`），未改 pin**。`8f28923772f1` 只出现在 `patches/0003`/`0005` 的头注释（"Pinned Mesa commit … mesa-iceland-nm"）和 `cpp/air-to-nir/tools/{precompile_corpus,run_air_tests}.py` 的 `/tmp/mesa-host-8f28923772f1` 路径里。即 #97 路线 = **基线 pin + 3 个本地 ir3 补丁**；#106 路线 = **换 pin 到 `6faf5977`**。两者不是"两个 pin 二选一"，而是"补丁 vs 换 pin"两条集成策略。 |
| 3 | "#97 规模 106 文件 +20452/-1728" | 那是 GitHub 相对 merge-base(`e6fc480`) 的数字。相对 `7b8620c` 的树间 diff 是 **187 文件 +25669/-69564**——#97 分支对 `NativeAdrenoMetalV2.mm`（17k 行 diff）、`ir3_pipeline.cpp`（12.6k）、`native-metal-v2-ffi/lib.rs`（8.5k）等做了结构性重写，直接套用到 `7b8620c` 会大面积冲突。 |

其余关键论断均获证实：#97 含完整 A840 定义；A840 参数与 `PLAN.md` §6 一致（chip `0x44050a31`、GMEM 18 MiB=`18874368`、UBWC 6、3 slices/6 CCU、tile max `16416×16384`、`NM_ICELAND_BUILD_TAG` 注入于 `tools/a830-build-config:46`、`NM_V2_MOCK_DEVICE=a840`、`transport.rs::iceland_a840()`）。

## 2. A840 内容分布（实测）

`git grep -l -iE "adreno_?840|0x44050a31|iceland" pr97` → **51 个文件**；`git grep` 对 pr106 → **0 个文件**（证实 #106 纯 A830）。

51 文件中：**19 个为 `7b8620c` 不存在的新文件**（可整文件抽取），**32 个为共享文件**（需 hunk 级整合）。

A840 内容的来源提交（`e6fc480..pr97` 共 28 个提交）：
- `442f54e "a830: import the verified Gen8 userland snapshot"`（86 文件 +16026/-1156）——一次性导入 A840 常量、`chip.rs`、`cpp/pm4-a8xx/`、`cpp/pm4-a830/`、`patches/000{3,4,5}`；
- `c4d2d47`（iceland nm-a840-up12 userland perf batch）、`2189a0d`（owned UBWC 提到 A840 parity）、`52a41d3`/`b348be4`（Gen8 UBWC/LRZ/FastSync）、`d84ec6a`（Gen8 Apple1/2/3 family）、`bbea6e6`（MotionMark 1.3.1 1565.36，胜过 Turnip）。

`chip.rs` 自述验证状态（第 9–10 行）：*"A840's A8XX emitter output passed its first device run (M4-lite on Arch / drm-msm: fence, A2D…)"* —— 与先前材料"仅 M4-lite / host-mock 验证"一致；真机（OPD2513/iPadOS 27）验证仍缺。

## 3. 产物清单（`patches/nm-a840/`）

### 3.1 干净补丁（`git apply --check` 对 `7b8620c` 全部通过）

| 文件 | 内容 | 规模 |
|---|---|---|
| `0001-a840-core-new-files.patch` | A840 核心新文件：`rust/backend-xnu-adreno/src/chip.rs`（含 `ADRENO840_PROFILE`、`a840_device_info_stub()`）、`patches/000{3,4,5}`（iceland ir3 补丁）、`tools/a830-build-config`、`cpp/air-to-nir/include/air_to_nir/compiler_revision.h`、`A830.md` | 794 行 |
| `0002-a8xx-pm4-infra.patch` | A8XX PM4 发射器全套：`cpp/pm4-a8xx/`（emitter/descriptors/gmem/ib_writer/sysmem_3d + 6 个路由/性能测试）+ `cpp/pm4-a830/` | 6388 行（20 文件，326 KB 源） |
| `0003-schema-a830-a840-selfcontained.patch` | **schema 补全成品**（取代 §3.2 原两份 schema 草稿，草稿文件已删除）：`resource_contract.h`（A830+A840 常量块 + 4 个加性枚举 D24S8=255/X24S8=262/BGR10_XR=554,555）+ `resource.rs`（`ADRENO840_CHIP_ID`、`is_supported_adreno_chip` 扩展、新增 `is_gen8_adreno_chip`、A830/A840 全常量块、4 个加性枚举变体）+ `schema/rust/Cargo.toml`（声明 `a830 = []` feature） | 175 行（3 文件，+112/-1） |

**0003 的"基线自足"取舍**（用户选定）：相对 `7b8620c` 只加 A830/A840 常量与 `is_gen8`，**保留**基线 ASTC/Etc2 casing（`NM_FMT_ASTC_4X4_*`/`Etc2Rgb8A1`）与 `NO_CPU_MAP`——pr97 对这两处是破坏性重命名/删除，需全树协同改动，不在本补丁内。pr97 的 SPDX BSD→MIT 变更同样未采纳（文件保持 BSD-2-Clause-Patent；新常量来源注释中保留 "Elden A830 delta 79eaf1d, MIT" 出处标注，合入前需法务复核）。

**0003 验证记录**（均实测通过）：`git apply --check`+apply 对干净 `7b8620c` 工作树通过；`cargo check --offline -p native-metal-schema`（无 feature 与 `--features a830` 两形态）均 `Finished` 无警告；`clang -fsyntax-only -Wall -Wextra` 头文件 + 8 条 `_Static_assert`（新常量/枚举值）通过；`chip.rs` 的 35 个 `ADRENO830_*/ADRENO840_*` import 符号与补全后 `resource.rs` 的 37 个定义 **parity 全通过**（多出的 2 个为 `*_PAGE_BYTES`，chip.rs 未 import，无害）。

### 3.1b pr106 基线补丁（裁决 #3 的执行产物，2026-12-26 收口）

`0003` 面向基线 `7b8620c`；裁决 #3 要求移植进 #106（`0f2855a`）的 `NmGpuProfile` profile-table 形态。以下两份补丁**面向 `0f2855a`**，在 `wt-int`（分支 `integrate-a840`，基于 `0f2855a`）编辑后 `git diff` 生成：

| 文件 | 内容 | 规模 |
|---|---|---|
| `0004-schema-a840-pr106-port.patch` | schema 移植进 pr106 profile-table 形态：`resource.rs` 加 `ADRENO840_CHIP_ID`、A840 全套硬件常量（GMEM 18 MiB@`0x0400_0000`/usable `0x00fcc000`、UBWC 6、3 slices/6 CCU、tile align 96×32、tile max 16416×16384、VA start/size 均 `0x1_0000_0000`、`HIGHEST_BANK_BIT=16`、`MACROTILE_MODE=1`、`REG_SIZE_VEC4=128`）、`is_gen8_adreno_chip()`、`ADRENO840_PROFILE`（保守占位：`min_access_length`/`lrz_*`/`vsc_min_bo_bytes`/scanout 四元组填 0，`feature_flags: 0`，`support_flags: PROFILE_KNOWN` 仅识别）、`gpu_profile_for_chip` A840 臂、PixelFormat 4 个加性变体（255/262/554/555）；另补齐 `0001 chip.rs` `use` 清单依赖的 5 个 pr106 缺失符号（`ADRENO830_CHIP_ID_KGSL` 别名镜像 C shim 同值 `0x4405_0001`、`ADRENO830_VA_START/SIZE_DEFAULT`、`ADRENO830_NUM_CCU/SLICES`）。`resource_contract.h` 加 `NM_ADRENO830_CHIP_ID_KGSL` shim + A840 全套 `NM_ADRENO840_*` 宏 + 4 个 NM_FMT 枚举条目 | 187 行（2 文件，**+116/-0 纯加性**） |
| `0005-backend-lib-iceland-reject-test.patch` | backend `lib.rs` 收口：新增 `iceland_a840_is_recognized_but_rejected_until_gate31` 契约测试（镜像 pr106 既有 A830 拒绝测试 `xnu_backend_resolves_gpu_profile_and_rejects_a830_until_phase2`）：识别契约（profile 入表、18 MiB/UBWC6/`PROFILE_KNOWN`）+ 拒绝契约（`chip_id_override=0x44050a31` 经 `MockXnuTransport::default()` → `new()` 必须 `UnimplementedChip{chip_id, gpu_gen: 8}`）。**不取** pr97 的 gen8 UBWC 门控与 A830 mode-5 策略（裁决排除项） | 47 行（1 文件，+37/-0） |

**0004+0005 验证记录**（均实测通过，`wt-pr106` 纯净树上执行）：两补丁按序 `git apply` 干净套用；`cargo test --offline -p backend-xnu-adreno` **25/25 全绿**（24 原有 + 1 新增，含 A830 拒绝测试镜像对照）；`cargo test --offline -p native-metal-schema -p metal-plan` **51+5 全绿**（PixelFormat 新变体对 `nm_v2_map_mtl_pixel_format` 无回归——映射以 `_ => None` 收尾且无 554/555 臂，pr106 ffi XR10 测试 `552..=555 → 0` 语义保持）；C 头 `clang -fsyntax-only` + 10 条 `_Static_assert` 全绿；`0001 chip.rs` 的 43 符号 `use` 清单与移植后 `resource.rs` **parity 全通过**。

**transport.rs 零改动确认**：pr106 的 `chip_id_override` + `gpu_profile_for_chip_or_default` 机制在 A840 profile 入表后自动处理识别与拒绝路径（mock 的 `GET_DEVICE_INFO` 从 profile 合成 18 MiB/UBWC6 等硬件事实；`MockXnuTransport::default()` 的 `params_flags` 已是 `HOST_IMPORT|OWNED_COHERENT`，正是 pr97 `iceland_a840()` 的 flags 组合）。pr97 的 `device_info_override` 整结构覆盖与 A830-direct 重构（`TransportChannel::Direct`、`direct_call`、删 `call_tunnel_raw`，104 行）不采纳。

**VA 缺口记录（Gate 3.1 待办）**：pr106 mock 的 `GET_DEVICE_INFO` 硬编码 `va_start: ADRENO740_VA_START`（`0x1_0000_0000`）——与 A840 `VA_START_DEFAULT` 巧合同值，离线拒绝测试不受影响；但 `va_size` 取 `ADRENO740_VA_SIZE`（`0xFFFF_0000_0000`）≠ A840 的 `0x1_0000_0000`，真机轮 A840 可执行化时需在 mock 补 `va_size_override` 并确认内核 GetDeviceInfo 返回正确 VA 事实。

### 3.1c cabi.h 识别常量补丁（`0006`，cabi.h 草稿收口，2026-12-26）

**草稿不可直接套用的原因**：`draft-hunks/cpp__air-to-nir__…__air_to_nir_cabi.h.patch` 面向 pr97 旧结构（merge-base `e6fc480`），其 diff 充满破坏性回退——CABI v6→v5、删 `NM_AIR_MAX_UBO_DIV_SPECS`/`global_addr_buffer_mask`/`idiv_ubo` 运行时 UBO 特化——与 pr106 现行 v6 冲突，直接套用即回退已验证特性。

**收口方式**：从 pr97 提取纯加性 A840 内容，手工移植进 pr106 的 `NmAirChipProfile` 表形态，产出 `0006-air-cabi-a840-recognize-only.patch`（2 文件，+5/-0 纯加性）：

| 文件 | 内容 |
|---|---|
| `air_to_nir_cabi.h` | 仅加识别常量 `NM_AIR_CHIP_ADRENO_840 UINT32_C(0x44050a31)`。**不加 kA840 profile 臂**：硬件策略值离线不可验证，且 A840 本就走"仅识别"（裁决 #4）；`nm_air_chip_profile_for_chip` 对未知 chip 返回 NULL，恰好免费获得"识别但拒绝"行为 |
| `test_air_a830_ir3.cpp` | 在既有 offline 测试函数 `test_profiles_pvtmem_and_cache_keys_offline()`（stub 模式下始终运行）追加 A840 拒绝契约检查，镜像 schema/backend 侧 `0004`/`0005` 的做法 |

**函数声明整体推迟到 Gate 3.1**：pr97 的 `nm_air_compiler_chip_id()`/`nm_air_a840_imm_preamble_enabled()` 是跨文件机制（`air_cache.cpp:566` 缓存 tag、objc `.mm:17207` 引用），pr106 完全没有这套机制；只加头文件声明会留悬空符号。imm_preamble 的 boot-word/env 门控实现（cabi.cpp:380）连同机制本体待真机轮随 `0005`（Mesa 重锚）一起落地。

**0006 验证记录**（均实测通过，纯净 `0f2855a` 临时工作树上执行）：`git apply --check` + `git apply` 干净套用；stub 模式 `cabi.cpp`/`air_cache.cpp` 编译（`-Wall -Wextra -Werror`）绿；offline 套件链接运行 `[PASS] offline_profiles_pvtmem_and_cache_keys`、`failures=0`（含新增 A840 拒绝检查；链接期 harness stub 仅提供 `compile_air_entry_to_ir3` 返回 `BACKEND_UNAVAILABLE`，**不属交付物**）；头文件 6 条 `_Static_assert`（740/750/830/840 ID + CABI v6 不变 + `UBO_DIV_SPECS` 不变）全绿。

### 3.1d ffi iceland 识别契约测试（`0007`，ffi `lib.rs` 草稿收口，2026-12-26）

**草稿不可直接套用的原因**：`draft-hunks/rust__native-metal-v2-ffi__src__lib.rs.patch`（19 hunk，3053 行）是 `7b8620c→pr97` 的跨基线重写（blob 核验：基 `662199a`=`7b8620c`，新 `b1dfe9a`=`pr97`），其中 A840 加性内容全部埋在 pr97 执行路径机制里——`MockXnuTransport::iceland_a840()`、`for_mock_device()`、`xnu_batch_flags_for_chip()`、`border_table_bo`、`Pm4Route`、empty-batch elision、LRZ scratch——pr106 均无这些机制。更关键的反证：草稿 hunk 6 把 `device_create` 的 cfg 从 `any(target_os="macos", target_os="ios")` 收窄为仅 `macos`，**直接移除 iOS 目标支持**，与 ipados27 正面冲突，必须弃用。

**收口方式**：pr106 的识别路径已经 profile 驱动——`nm_v2_gpu_profile_for_chip`（lib.rs:2002）经 `gpu_profile_for_chip` 查表，`device_create`（lib.rs:1897）经 `XnuAdrenoBackend::new` 对未就绪 chip 返回 `NM_V2_ERR_BACKEND`。`0004` 入表后 A840 在 FFI 层自动被识别，无需新机制。故 ffi 收口仅加一条识别契约测试 `0007-ffi-iceland-a840-recognition-test.patch`（1 文件，+32/-0 纯加性），镜像 pr106 既有 `ffi_gpu_profile_lookup_covers_a740_a750_a830_and_gates_execution` 的写法，断言 A840：`NM_V2_OK`、`gpu_gen=A8xx`、GMEM 18 MiB@`0x0400_0000`/usable `0x00FC_C000`、UBWC 6、6 CCU/3 slices、`support_flags==PROFILE_KNOWN`、`!is_execution_ready()`、`!supports_xnu_submit()`、`!supports_pm4_emit()`。pr97 的 `nm0b_iceland_a840_*` mock 测试**不移植**（依赖 pr97 执行路径机制）。

**0007 验证记录**（均实测通过，`0f2855a`+`0004`+`0005` 叠加树上执行）：`git apply --check`+`git apply` 干净套用；`cargo test --offline -p native-metal-v2-ffi` 43/43 绿（含新增 `ffi_iceland_a840_is_recognized_but_not_execution_ready_until_gate31`）；`cargo test --offline -p backend-xnu-adreno iceland` 的 `0005` 拒绝契约测试同栈通过。至此 A840 识别链 schema(`0004`)→backend(`0005`)→ffi(`0007`) 三层离线闭环。

### 3.1e objc `.mm` 离线阶段无加性补丁（objc 草稿收口，2026-12-26）

**收口结论：离线阶段 objc 不出补丁**，与 cabi.h/ffi 同因，但更彻底——objc 侧连"识别契约测试"都没有干净的离线锚点。理由三条：

1. **草稿是 `7b8620c→pr97` 跨基线重写**（blob 核验：基 `a2e0ced`=`7b8620c`，新 `5861ab2`=`pr97`），66 hunk/3642 行，objc 文件 48637（基线）→39504（pr97）约 9k 行收缩，结构性重写整体弃用（裁决 #2）。
2. **A840 加性内容全是执行路径门控**：`NM_V2_A840_FEATURE_ENV` 特性开关族（D24S8/ASTC/ETC2/XR10/UBWC_DEPTH/UBWC_TEX/SHARED_UBWC/MSAA8/YUV/WORKINGSET/BORDER/RT_POLICY_CACHE/FB_SKIP_FIRST）、gen8 纹理布局（`A8XX_TEX_MEMOBJ`/`A8XX_TEX_SAMP`）、border-colour 表 BO、NOCACHE/volatile purge 门控——全部挂在 pr97 独有的 `nm_chip_is_gen8`（定义于 `cpp/pm4-a8xx/…/descriptors_a8xx.h:29`，pr106 objc 不引用）与 pm4-a8xx emitter 上，pr106 无这些机制，属 Gate 3.1 执行路径工作。
3. **识别行为已免费**：pr106 objc 的 chip→能力路径是 profile 驱动（`.mm:1135` `nm_v2_gpu_profile` → `nm_gpu_profile_for_chip_or_default`），与 ffi 同一条查表路径。`0004` 入表后，objc 拿到 A840 chip 时自动解析出 `gpu_gen=A8xx`、`PROFILE_KNOWN` profile，无需新代码。

**为何也不加 objc 识别契约测试**：objc 运行时测试（`tools/run_objc_tests.py`，host-mock 可离线跑）只暴露 `nm_v2_host_test_*` getter，其中**没有**直接观测 gpu_gen/profile 解析的入口；A840 profile（`PROFILE_KNOWN`，无 `AIR_IR3`）经 `nm_v2_air_compile_flags` 只会走默认回退（与未知 chip 同路径），能断言的仅是弱负向行为，价值不足以立补丁。objc 侧真正的 A840 契约（feature 开关生效、gen8 纹理布局、border 表）须等 Gate 3.1 执行路径落地后再写。

### 3.2 草稿 hunk（`draft-hunks/`，关键词 `840|iceland` 选取，**结构上可 apply，语义上需手工补齐**）

原两份 schema 草稿已由 `0003` 补全取代（2026-12-26）。其余 5 份全部收口（transport、backend `lib.rs`、`air_to_nir_cabi.h`、ffi `lib.rs`、objc `.mm`），见 §3.2 表与 §3.1c/§3.1d/§3.1e：

| 文件 | 保留 hunk | 行数 | 已知缺口 |
|---|---|---|---|
| `rust__backend-xnu-adreno__src__transport.rs.patch` | 1/17 | 38 | **已裁决弃用**（2026-12-26 收口）：pr106 `chip_id_override`+profile 查找机制自动覆盖 A840 路径，transport.rs 零改动；pr97 的 `device_info_override` 整结构与 A830-direct 重构不采纳。保留仅作溯源 |
| `rust__backend-xnu-adreno__src__lib.rs.patch` | 3/56 | 292 | **已由 `0005` 取代**（2026-12-26 收口）：A840 收口仅需拒绝契约测试（`0005`），gen8 UBWC 门控与 A830 mode-5 策略明确不取。保留仅作溯源 |
| `rust__native-metal-v2-ffi__src__lib.rs.patch` | 19/179 | 3053 | **已由 `0007` 取代**（2026-12-26 收口，见 §3.1d）：草稿是 `7b8620c→pr97` 跨基线重写，A840 加性内容全埋在 pr97 执行路径机制（`iceland_a840()` mock、`xnu_batch_flags_for_chip`、border_table、Pm4Route、empty-batch elision）中，且 hunk 6 移除 iOS 目标支持（与 ipados27 冲突）。pr106 识别已 profile 驱动，`0004` 入表后 FFI 自动识别；收口仅加识别契约测试。保留仅作溯源 |
| `objc__NativeAdrenoMetalV2__NativeAdrenoMetalV2.mm.patch` | 66/749 | 3642 | **裁决：离线阶段无加性补丁**（2026-12-26 收口，见 §3.1e）：草稿是 `7b8620c→pr97` 跨基线重写（~9k 行收缩），A840 加性内容全是执行路径门控（`NM_A840_*` 特性开关族、gen8 纹理布局、border 表、NOCACHE/purge），挂在 pr97 独有的 `nm_chip_is_gen8`+pm4-a8xx emitter 上，pr106 无这些机制；识别行为经 profile 表（`0004`）已免费，且 objc 无干净离线契约锚点。全部执行路径内容推迟到 Gate 3.1。保留仅作溯源 |
| `cpp__air-to-nir__include__air_to_nir__air_to_nir_cabi.h.patch` | 2/12 | 30 | **已由 `0006` 取代**（2026-12-26 收口，见 §3.1c）：草稿面向 pr97 旧结构、含破坏性回退（CABI v6→v5、删 `UBO_DIV_SPECS` 等），不可直接套用；`0006` 为 pr106 表形态加性移植（仅识别常量 + 拒绝契约测试）。保留仅作溯源 |

## 4. 建议套用顺序（相对 `7b8620c`）

1. **先合 #106**（`mergeable=true`，58 文件 +7430/-707）：`NmGpuProfile` 解耦 + `a8xx_*.xml.h` + Gen8 IR3。这是 A840 常量的宿主表。**Mesa pin 维持基线 `85fda3b`，不换 `6faf5977`**（裁决 #1，2026-12-26 深度核验收口，见 §5）：PR97 内嵌的 Mesa 补丁 000{3,4,5} 中仅 `0005` 有真实增量且需机械重锚（`ir3_compiler.h` 锚点 `lower_draw_id` → `shared_push_consts` 后），`0003`/`0004` 对 `85fda3b` 为 no-op/零增量，弃用。
2. **再套 `0004` + `0005` + `0001`**（**已完成收口，2026-12-26**）：
   - `0004`（schema 移植进 pr106 profile-table，裁决 #3 执行产物）+ `0005`（backend 拒绝契约测试）已在纯净 `0f2855a` 树上验证套用并全绿（§3.1b），两者纯加性、互不冲突。
   - `0001`（chip.rs 等核心新文件）：其 `use` 清单 43 符号全部由 `0004` 提供（parity 已验证），但 chip.rs 在 #97 中的接线（`mod chip;`）位于被舍弃的 lib.rs 重构内——**套 `0001` 时 chip.rs 暂不接线**（未接线的 `mod` 文件不编译，无风险）；待真机轮 A8XX emitter 启用时再决定接线形态。
   - **`0003` 不再需要**（基线形态补丁，仅当不走 #106 路线时使用；裁决 #3 选择了 #106 路线）。
3. **PM4 后端二选一**：`0002`（#97 的 `pm4-a8xx`+`pm4-a830` 独立目录路线）vs #104 的 `cpp/pm4-a740/*_a830.*` 同目录路线。**不要同时合**。既然目标是 A840 且 #97 已有 `a8xx_gen2` 分型与 iceland 开关族，建议以 `0002` 为蓝本（apply check 对 pr106 已通过，与 #106 无冲突）。
4. **剩余 draft-hunks 全部收口**（transport/`lib.rs`/`air_to_nir_cabi.h`/ffi `lib.rs`/objc `.mm` 五份，见 §3.2 与 §3.1c/§3.1d/§3.1e）。收口方式统一：**从 pr97 提取纯加性 A840 内容，手工移植到 pr106 形态，pr97 的结构性重写整体弃用**（裁决 #2）。产物为 `0006`（cabi.h 识别常量）、`0007`（ffi 识别契约测试）；**objc `.mm` 离线阶段无补丁**（§3.1e：A840 内容全为执行路径门控，识别经 profile 表免费，无干净离线契约锚点）。objc 的 `NM_A840_*` 特性开关族、gen8 纹理布局、border 表、`imm_preamble`（`.mm:17207`）、NOCACHE/purge 门控**整体推迟到 Gate 3.1**，届时随 pm4-a8xx emitter（`0002`）接线后再补，每块跑对应 `a8xx_*_test`（#97 自带 6 个路由/性能测试，已含在 `0002`）。
5. **构建链接入**：`scripts/build-gpu-userland.sh` 增加 `--target ipados27`（服务名 `IOAcceleratorES`，`PLAN.md` §6.3），用 `tools/a830-build-config` 的 `-DNM_ICELAND_BUILD_TAG` 生成缓存键 `+iceland-<tag>`。

## 5. 决策点（四项已于 2026-12-26 裁决；余一项持续阻塞）

**已裁决（用户 2026-12-26）：**

1. **Mesa 集成策略 → 维持基线 `85fda3b` + `patches/000{3,4,5}`**。理由：`85fda3b` 的 `freedreno_devices.py` 已含 SM8850 条目（`:1306-1325`/`:1396-1415`），沿用可避免升级 `6faf5977` 给现有 Route B（Turnip `85fda3b` 120Hz）引入回归风险，且 Route A / Route B 共享同一 Mesa pin 基线。
   - **派生关系核验（2026-12-26 深度收口，证据链全闭合）**：ir3 补丁 000{3,4,5} 头注释指向 mesa-iceland-nm `8f28923772f1`（0003/0005），0004 指向 `1b7dfc3d56f4`。三者均**不派生自**基线 pin `85fda3b`：`8f289237` 所在 fork 仓库本地与公开镜像均不可得（GitLab 被 Anubis 拦截、GitHub 镜像 404、chromium mirror fetch 失败），但其定义性特征——`0003` 头注释自证"nir_intrinsic_load_global_ir3 no longer exists"——而 `85fda3b` 中该 intrinsic 仍被 `ir3_a6xx.c:501`/`ir3_compiler_nir.c:2915`/`ir3_nir_analyze_ubo_ranges.c:24` 消费，足以证明分叉；`1b7dfc3d` 则由 `checkouts/iceland-gpu-userland/patches/mesa-c1-tu-cs-failed-stream-pr206.patch` 头注（"85fda3b3 与 1b7dfc3d 之间上游新增的机制被回移"）证明是 `85fda3b` **之后**的上游提交。全部核验基于 `checkouts/UniXNU/.cache/mesa-work`（HEAD 即 `85fda3b`）树实测：
     - **`0003` → 弃用，不套**（语义 no-op）。文本可干净套用（`git apply --check` 通过），但给 `ir3` `instr_cost` 加的 `case nir_intrinsic_load_global:` 在 `85fda3b` 无任何效果：(a) 主路径上 plain `load_global` 不出现——Turnip driver 把描述符/inline-uniform 载入转成 `load_global_ir3`（`tu_shader.cc:1138`/`1676-1677`），UBO 载入在 preamble 阶段仍是 `load_ubo`（`ir3_nir_lower_ubo_loads` 在管线 2262 行、`ir3_nir_opt_preamble` 在 2244 行，降级发生在 preamble 之后）；(b) plain `load_global` 不在 generic `nir_opt_preamble.c` 可动列表（`:195-256` 只有 `load_ubo`:200/`load_global_ir3`:252/`load_global_bounded`:248），即使出现也不可提升。其意图（uniform load 提升进 preamble）在 `85fda3b` **已由现有机制覆盖**：`load_ubo` 可动 + `instr_cost` 8 → 提升；inline uniforms 为 `load_global_ir3` 可动（ACCESS_CAN_REORDER）→ 提升。该补丁只在 fork 树（`load_global_ir3` 已被上游移除、载入回落为 plain `load_global`）才有意义，且需配套 fork 对 generic 可动列表的同源改动才生效。
     - **`0004` → 弃用，不套**（零增量）。面向 `1b7dfc3d` 新基线（`u_memstream_get` API、`with_gfx_compute` 在行 1085），三处目标在 `85fda3b` 均已存在等价实现：meson `with_gfx_compute` 已含 `with_tools.contains('freedreno')`（行 987）；`cache_ops_aarch64.c` 已有 `__APPLE__` CTR_EL0 SIGILL 守卫；`ir3_shader.c` roundtrip 已用可工作的 `open_memstream`/`fmemopen` 形态（`create_roundtrip_variant`，`:343-385`，写流 `open_memstream` + 读流 `fmemopen`，`u_memstream_get` 是其后的包装 API）。套用失败（`meson.build:1085`/`ir3_shader.c:422`/`cache_ops_aarch64.c:29` 均不匹配）与"已覆盖"结论互证。
     - **`0005` → 机械重基后可用**（部分可移植）。`ir3_preamble.c` hunk 对 `85fda3b` 干净套用（给 `ir3_imm_const_to_preamble` 加 `options.imm_consts_via_preamble` 门控，方向与 UniXNU `4b41aac01a` 一致：gen≥8 走 preamble 上传 immediates）；但 `ir3_compiler.h` hunk 锚点 `lower_draw_id` 在 `85fda3b` 不存在（套用失败），需把 `bool imm_consts_via_preamble;` 声明重锚到 `85fda3b` 的 `ir3_compiler_options`（`shared_push_consts` 之后、`dual_color_blend_by_location`/`uche_trap_base` 之前）。仅套 preamble hunk 会引用未声明字段 → 编译错误，故两 hunk 必须一起重锚。A830/A840 在 `85fda3b` 继承 `a7xx_gen3` 的 `load_shader_consts_via_preamble=True`（`0xffff44050000`/KGSL `0x44050001` 条目），preamble 常量路径本身已通，`0005` 只补 immediates 的 opt-in 开关——离线可备好，实际启用属 Gate 3.1 真机轮事项。
     - **结论**：维持 pin `85fda3b` 不变（裁决 #1 主体不变），但 `patches/000{3,4,5}` 的采纳范围收窄为：**`0005`（重锚后）仅此一份有真实增量**；`0003`/`0004` 对 `85fda3b` 为 no-op/零增量，弃用。判据从"可否文本套用"升级为"语义有效性"：套用干净 ≠ 有效。
2. **#97 结构性重写 → 不整体采纳**。-69564 行的 mm/ffi/ir3 跨基线重写（merge-base `e6fc480` 落后 61 提交）维护成本与隐性回归风险过高；继续沿用**从 `7b8620c` 出发逐层打补丁**的增量策略：`0001` + `0002` + `0003` + 剩余 5 份 draft-hunks 收口（优先 `transport.rs`、`backend lib.rs`）。
3. **#106 vs `0003` schema 冲突 → 移植进 profile-table 形态**。**已执行（2026-12-26 收口）**：产出 `0004`（schema 移植，+116 纯加性）+ `0005`（拒绝契约测试），在纯净 `0f2855a` 树上套用验证全绿（§3.1b）；transport.rs 零改动。A840 profile 采用 `support_flags: PROFILE_KNOWN` 仅识别（见第 4 条）。长期看 profile-table 比散落 chip-id 判断易维护；双 ID 问题（`0x44050000` vs `0x44050001`）以 `_KGSL` 别名 shim 暂悬，按内核 GetDeviceInfo 实际回答最终裁决。
4. **A840 support_flags → `PROFILE_KNOWN` 仅识别**（用户裁决 2026-12-26）：连 `AIR_IR3` 也不给——A840 的 ir3 路径在 `85fda3b`+补丁上同样未验证。iceland 测试收口为拒绝契约测试（期望 `UnimplementedChip`）；`XNU_SUBMIT`/`PM4_EMIT` 留待 Gate 3.1 真机轮启用。

**持续阻塞（非决策）：** 所有 Route A 产物验证仍被 **Gate 3.1（A840 KMD/GMU 真机上电）** 与 `unixnu` 分区创建阻塞，本补丁集为离线预研产物（与 `PLAN.md` §6.3"推迟至真机轮"一致）。

## 6. 复现方式

```sh
git clone https://github.com/UniXNU/NativeMetal.git repo && cd repo
git fetch origin pull/97/head:pr97 pull/106/head:pr106
git diff 7b8620c..pr97 -- rust/backend-xnu-adreno/src/chip.rs patches tools/a830-build-config \
  cpp/air-to-nir/include/air_to_nir/compiler_revision.h A830.md          # → 0001
git diff 7b8620c..pr97 -- cpp/pm4-a8xx cpp/pm4-a830                      # → 0002
git grep -l -iE "adreno_?840|0x44050a31|iceland" pr97                    # → 51 文件清单
```

`0003` 不是单条 `git diff` 产物，而是**手工基线自足补全**（用户选定形态），生成方式：

```sh
# 1. 在 7b8620c 工作树中编辑三个文件（锚点唯一性断言）：
#    resource.rs: ADRENO840_CHIP_ID + is_supported 扩展 + is_gen8 + A830/A840 常量块 + 4 枚举变体
#    resource_contract.h: 先 git apply draft-hunks/schema__include...（常量块），再插 4 枚举条目
#    schema/rust/Cargo.toml: 追加 [features] a830 = []
# 2. git diff > 0003-schema-a830-a840-selfcontained.patch
# 3. 验证（全部通过）：
git apply --check 0003-...patch                        # 干净 7b8620c 工作树
cargo check --offline -p native-metal-schema           # 无 feature / --features a830 两形态
clang -fsyntax-only -Wall -Wextra -I schema/include    # 头文件 + 8 条 _Static_assert
# chip.rs 35 个 import 符号 vs resource.rs 37 个定义 parity 校验
```

内容来源：常量块逐字取自 pr97（`git diff 7b8620c..pr97 -- schema/`，hunk 2 常量 + hunk 3 枚举区中**仅加性**的 4 行）；未取自 pr97 的部分：SPDX BSD→MIT、ASTC/Etc2 重命名、`NO_CPU_MAP` 删除（破坏性，需全树协同，见 §3.1 取舍说明）。

`0004`/`0005`（pr106 基线，裁决 #3 执行产物）生成与验证方式：

```sh
# 1. 基于 0f2855a 建集成分支工作树：
git worktree add ../wt-int -b integrate-a840 0f2855a
# 2. 手工移植编辑（wt-int 内）：
#    schema/rust/src/resource.rs: ADRENO840_CHIP_ID + A840 常量块 + is_gen8_adreno_chip
#      + ADRENO840_PROFILE(PROFILE_KNOWN) + gpu_profile_for_chip A840 臂
#      + 4 枚举变体 + 5 个 A830 补充符号(KGSL 别名/VA/NUM)
#    schema/include/native_metal/resource_contract.h: KGSL shim + A840 宏 + 4 NM_FMT 条目
#    rust/backend-xnu-adreno/src/lib.rs: iceland_a840 拒绝契约测试(镜像 A830 测试)
# 3. git diff -- schema/ > 0004-...patch ; git diff -- rust/backend-xnu-adreno/src/lib.rs > 0005-...patch
# 4. 验证（全部通过，wt-pr106 纯净树上执行）：
git apply 0004-...patch && git apply 0005-...patch        # 按序干净套用
cargo test --offline -p backend-xnu-adreno                # 25/25（24 原有+1 新增）
cargo test --offline -p native-metal-schema -p metal-plan # 51+5 全绿
clang -fsyntax-only -I schema/include + 10 条 _Static_assert
# 0001 chip.rs 43 符号 use 清单 vs resource.rs parity 校验
```

`0006`（cabi.h 识别常量，cabi.h 草稿收口）生成与验证方式：

```sh
# 1. 在纯净 0f2855a 工作树中手工加性编辑（草稿不可直套，见 §3.1c）：
#    cpp/air-to-nir/include/air_to_nir/air_to_nir_cabi.h: NM_AIR_CHIP_ADRENO_840 常量（无 profile 臂）
#    cpp/air-to-nir/tests/test_air_a830_ir3.cpp: offline 测试函数追加 A840 拒绝契约检查
# 2. git diff > 0006-air-cabi-a840-recognize-only.patch
# 3. 验证（全部通过，纯净 0f2855a 临时工作树上执行）：
git apply --check 0006-...patch && git apply 0006-...patch   # 干净套用
# stub 模式编译 cabi.cpp/air_cache.cpp（-Wall -Wextra -Werror）
# offline 套件链接运行（harness stub 仅提供 compile_air_entry_to_ir3，非交付物）：failures=0
clang -fsyntax-only + 6 条 _Static_assert（4 chip ID + CABI v6 + UBO_DIV_SPECS 不变）
```

`0007`（ffi iceland 识别契约测试，ffi `lib.rs` 草稿收口）生成与验证方式：

```sh
# 1. 在 0f2855a+0004+0005 叠加树上手工加性编辑（草稿不可直套，见 §3.1d）：
#    rust/native-metal-v2-ffi/src/lib.rs: 测试模块追加 ffi_iceland_a840_is_recognized_but_not_execution_ready_until_gate31
#      （镜像既有 ffi_gpu_profile_lookup_covers_a740_a750_a830_and_gates_execution）
# 2. git diff -- rust/native-metal-v2-ffi/src/lib.rs > 0007-ffi-iceland-a840-recognition-test.patch
# 3. 验证（全部通过，0f2855a+0004+0005 临时工作树上执行）：
git apply 0004 && git apply 0005 && git apply --check 0007 && git apply 0007   # 按序干净套用
cargo test --offline -p native-metal-v2-ffi        # 43/43（42 原有+1 新增 iceland）
cargo test --offline -p backend-xnu-adreno iceland # 0005 拒绝契约同栈通过
```

Mesa 派生关系核验的复现方式（裁决 #1，深度收口）：

```sh
MW=checkouts/UniXNU/.cache/mesa-work            # HEAD 即 pin 85fda3b（depth-1）
MC=<临时目录>/mesa-check                        # 从 pr97(b748690) 抽出的 0003/0004/0005
# 1. 文本套用检查：0003 CLEAN；0004/0005 FAIL（锚点/行号不匹配）
git -C "$MW" apply --check "$MC"/000{3,4,5}-*.patch
# 2. 0003 语义 no-op 证据链：
grep -Fn 'nir_intrinsic_load_global' "$MW/src/compiler/nir/nir_opt_preamble.c"   # 无 plain load_global（:200 load_ubo/:252 load_global_ir3/:248 bounded）
grep -rn 'nir_load_global_ir3(' "$MW/src/"                                      # tu_shader.cc:1138/1677 driver 转 ir3 载入
grep -n 'ir3_nir_opt_preamble\|ir3_nir_lower_ubo_loads' "$MW/src/freedreno/ir3/ir3_nir.c"  # 2244 preamble < 2262 ubo 降级
sed -n '1243,1360p' "$MW/src/freedreno/common/freedreno_devices.py"             # A830 继承 a7xx_gen3 → load_shader_consts_via_preamble=True
# 3. 0004 零增量证据：meson with_gfx_compute(:987 已含 freedreno)、ir3_shader.c roundtrip(:343-385 open_memstream/fmemopen)、cache_ops_aarch64.c __APPLE__ 守卫
# 4. 0005 重锚点：85fda3b 的 ir3_compiler_options 以 lower_base_vertex/shared_push_consts/dual_color_blend_by_location/uche_trap_base 收尾（无 lower_draw_id）
```