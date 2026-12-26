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

### 3.2 草稿 hunk（`draft-hunks/`，关键词 `840|iceland` 选取，**结构上可 apply，语义上需手工补齐**）

原两份 schema 草稿已由 `0003` 补全取代（2026-12-26）。其余 5 份仍为草稿：

| 文件 | 保留 hunk | 行数 | 已知缺口 |
|---|---|---|---|
| `rust__backend-xnu-adreno__src__transport.rs.patch` | 1/17 | 38 | **缺** `device_info_override` 字段声明（结构体 hunk 无关键词未被保留）及 `call_tunnel` 内的 override 使用点；依赖 `chip.rs::a840_device_info_stub` |
| `rust__backend-xnu-adreno__src__lib.rs.patch` | 3/56 | 292 | A840 Query flags 注释 + gen8 判定散落各处，需人工核对 |
| `rust__native-metal-v2-ffi__src__lib.rs.patch` | 19/179 | 3053 | iceland NMF3 border 表、empty-batch elision、LRZ scratch 4 MiB 等；与 A830 重构深度交织 |
| `objc__NativeAdrenoMetalV2__NativeAdrenoMetalV2.mm.patch` | 66/749 | 3642 | `NM_A840_*` 特性开关族（D24S8/ASTC/ETC2/XR10/UBWC_DEPTH/UBWC_TEX/SHARED_UBWC/RT_POLICY_CACHE）、`NOCACHE`/`nm-disk-cache=0`、volatile purge 门控 |
| `cpp__air-to-nir__…__air_to_nir_cabi.h.patch` | 2/12 | 30 | Gen8 IR3 编译入口（与 #106 同区域，注意先后） |

## 4. 建议套用顺序（相对 `7b8620c`）

1. **先合 #106**（`mergeable=true`，58 文件 +7430/-707）：`NmGpuProfile` 解耦 + Mesa `6faf5977` pin + `a8xx_*.xml.h` + Gen8 IR3。这是 A840 常量的宿主表。
2. **再套 `0001` + `0003`**（核心新文件 + schema 补全）：`chip.rs` 从 `native_metal_schema` import 35 个 `ADRENO830_*/ADRENO840_*` 符号，全部由 `0003` 提供（parity 已验证）。**注意与 #106 的冲突**：#106 把 `is_supported_adreno_chip` 重写为 `NmGpuProfile` 表版且 `ADRENO830_CHIP_ID=0x4405_0001`（无 `_KGSL` 变体），`0003` 改的是基线 chip-id 匹配版且定义 `0x4405_0000`+`_KGSL 0x4405_0001` 双 ID——**两者对同一函数/常量给出不同定义，无法叠加**。若 #106 先行，`0003` 的 `resource.rs` hunk 需手工重排为 profile-table 形态（见 §5 第 3 条）。
3. **PM4 后端二选一**：`0002`（#97 的 `pm4-a8xx`+`pm4-a830` 独立目录路线）vs #104 的 `cpp/pm4-a740/*_a830.*` 同目录路线。**不要同时合**。既然目标是 A840 且 #97 已有 `a8xx_gen2` 分型与 iceland 开关族，建议以 `0002` 为蓝本。
4. **手工补齐 draft-hunks**：按 §3.2 缺口表逐文件补全（transport 的字段声明、ffi/objc 的交织区），每补一块跑对应的 `a8xx_*_test`（#97 自带 6 个路由/性能测试，已含在 `0002`）。
5. **构建链接入**：`scripts/build-gpu-userland.sh` 增加 `--target ipados27`（服务名 `IOAcceleratorES`，`PLAN.md` §6.3），用 `tools/a830-build-config` 的 `-DNM_ICELAND_BUILD_TAG` 生成缓存键 `+iceland-<tag>`。

## 5. 决策点（三项已于 2026-12-26 裁决；余一项持续阻塞）

**已裁决（用户 2026-12-26）：**

1. **Mesa 集成策略 → 维持基线 `85fda3b` + `patches/000{3,4,5}`**。理由：`85fda3b` 的 `freedreno_devices.py` 已含 SM8850 条目（`:1306-1325`/`:1396-1415`），沿用可避免升级 `6faf5977` 给现有 Route B（Turnip `85fda3b` 120Hz）引入回归风险，且 Route A / Route B 共享同一 Mesa pin 基线。**遗留验证项**：ir3 补丁 000{3,4,5} 头注释指向 mesa-iceland-nm `8f28923772f1`，合入前需确认其与 `85fda3b` 的派生关系（补丁是否直接适用于 `85fda3b` 树）。
2. **#97 结构性重写 → 不整体采纳**。-69564 行的 mm/ffi/ir3 跨基线重写（merge-base `e6fc480` 落后 61 提交）维护成本与隐性回归风险过高；继续沿用**从 `7b8620c` 出发逐层打补丁**的增量策略：`0001` + `0002` + `0003` + 剩余 5 份 draft-hunks 收口（优先 `transport.rs`、`backend lib.rs`）。
3. **#106 vs `0003` schema 冲突 → 移植进 profile-table 形态**。将 `0003` 的 A840 常量、4 个加性枚举与 `is_gen8_adreno_chip` 移植进 #106 的 `NmGpuProfile` 表结构；长期看 profile-table 比散落 chip-id 判断易维护，同时保留 `0003` 针对 A830/A840 的 feature gate 与语义区分（A830 execution-ready 与否按表内 profile 语义裁决，双 ID 问题按内核 GetDeviceInfo 实际回答裁决）。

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