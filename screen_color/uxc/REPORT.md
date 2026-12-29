# V4-B — `_f` UXC 候选（合体版 3 行/选项文案：ZH 原文 + EN 补全）

> **task-109 (V4-B)** · 2026-12-29 · 纯离线（未碰相机、未写其它目录）· 只写 `work/screencolor-port/round7/v4/uxc/`
> 产物：`candidates/uxc_f_en.uxc`、`candidates/uxc_f_zh.uxc`、`labels.json`、`stage2_hints.json`、`build_uxc_f.py`、`audit_uxc_f.py`、`ext2_hints.py`、`audit_stage2_hints.py`、`run_tests.py`、`REPORT.md`、`README.md`、`evidence/`、`SHA256SUMS`
> 复算：`build_uxc_f.py --check` → **CHECK OK**；`audit_uxc_f.py` → **67 PASS / 0 FAIL**；`ext2_hints.py --check` → **CHECK OK**；`audit_stage2_hints.py` → **30 PASS / 0 FAIL**；`run_tests.py` → **4/4 PASS**；`shasum -a 256 -c SHA256SUMS` → 全 OK。

---

## 0. TL;DR

| 语言 | 候选文件 | 大小 | sha256 | 相对 stock | diff 窗口 |
|---|---|---:|---|---|---|
| **EN** | `candidates/uxc_f_en.uxc` | **146,472 B** | `818879236d9388a51640ac121fc4a88320f42ea9c949a7e7772306486215e2f7` | 145,660 B + **812 B** | **3**：edit@44(4) + edit@100(58) + append@145,660(812) |
| **ZH** | `candidates/uxc_f_zh.uxc` | **126,640 B** | `37e982c881ae0550776750c57ee7073846c404bb2af6b9f30f1321233c175cb4` | 125,912 B + **728 B** | **3**：edit@44(4) + edit@100(58) + append@125,912(728) |

- **新增 31 条 = 30 必需 + 1 备用**：`0x021C600E` 关/Off、`0x021C600F` 开/On；`0x021C602A..2F` 3 行标题/描述；`0x021C6030..36` 色温 7 档；`0x021C6037..45` 色调 15 档；备用 `0x021C6046` 原厂直通/Stock Neutral（未被引用）。
- **只填空槽、只在尾部追加**：31 个 index 槽位由 `0xFFFF` 改为新 record 指针（共 62 B）；stock 结尾 145,660 / 125,912 B 处追加 31 条记录（EN 812 B / ZH 728 B）。其余 **3768 个槽位**（2701 非空 + 1067 空）不变；非空条目 2701 → **2732**；count 仍 3799、group 227、data_base `0x1DC0`。
- **ZH 30/30 逐字 = A7C2 combo 原文**（UTF-8 字节 + 整条 record 字节逐字节相同）；其中 28 条屏幕校色记录组成 **692 B 连续块**，与 combo 尾部 SC 块 `byte-identical`（sha256 `248ac86b936f1ef4a90145a2ad076b443e37255d60001de93d65a7fbbfd99a56`）。备用 0x46 不在 combo（用 lead 文案）。
- **EN 31/31 = lead 给定文案，0 处改动/优化**（逐字符核对；全部纯 ASCII）。
- **不抄 combo 其它 24 条**：24 条「other」中仅 `0x021C600E/0F`（关/开）被本任务明确列为必需并复用；其余 22 条（`0x021C6001..0D`、`0x021C6010..18`）在 EN/ZH 候选均保持空槽。
- **ext2**：EN inode **83666**（143→144 data blocks；i_blocks **288→290**）；ZH inode **83657**（123→124；i_blocks **248→250**）；各 +1 data block / +2 sectors，单间接元数据块不变。**func_j 不写**（保持 stock：EN 83866 `9609ba79…`、ZH 83647 `35f7f7ed…`）。详见 `stage2_hints.json` 与 §8。

---

## 1. 输入、基线与资源结构

工作区根 `WS=/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev`（下称 WS）。

| 角色 | 文件（相对 WS） | 大小 | sha256 |
|---|---|---:|---|
| A7CR stock `_f` EN | `deliveries/A7CR-全分区明文镜像-20261217/extracted/cnflasha15/root/share/app/string_english_f.uxc` | 145,660 | `1474d39e6190b2c1117fc38ada8516ce47794e41f4f9d123e61a03cc422852cd` |
| A7CR stock `_f` ZH | 同目录 `string_simplifiedchinese_f.uxc` | 125,912 | `64530df894a14221e37ec8bb5917c2241801b492a703a976a16144789621e482` |
| A7C2 combo ZH `_f` | `work/screencolor-port/round7/a7c2-combo-menu/_work/a7c2/string_simplifiedchinese_f.uxc` | 127,572 | `73a667778628b277317789aacf0d151ba442f0546dfd51948f217273cd27e1b8` |
| A7C2 combo EN `_f` | 同目录 `string_english_f.uxc` | 145,660 | `1474d39e…`（**= stock EN，逐字节相同**） |
| nflasha15 dump | `work/live/out/parts/nflasha15.bin` | 807,403,520 | `f421588de46a26ee212a745ce94a86fd418aea63c871fbb23a8b7ed423a9701f` |

**资源格式（实测）**：`uxc\x07\x00\x00\x00\x00` 魔数；`kind=8`，`group=227`（`_f`），`count=3799`，descriptor `0xED8ED7`；index 表在 `0x10..0x1DAD`（7598 B，3799×u16 指针，`0xFFFF`=空），`0x1DAE..0x1DBF` 填充 `0000`，`data_base=0x1DC0`（7616）。记录位于 `data_base + ptr*4`，格式 `[u32 LE 0x1E000000 | rid&0xFFFFFF][UTF-8 文本][NUL]`，按 `data_base` 4 字节对齐；`rid = 0x021C6000 + index`。stock 记录自 `data_base` 连续排到 EOF（最后一条 index 3798，EN 结束 145,660 / ZH 结束 125,912，均 4 对齐），所以尾部追加正好接在最后一条记录之后。

- A7CR `_f` EN/ZH 与 A7C2 stock `_f` 相同；A7C2 combo **只改了中文 `_f`**：+52 条（28 屏幕校色 `0x021C602A..45` + 24 其它 `0x021C6001..18`），0 条改字、0 条删除；EN `_f` 完全未改（英文缺文案）。本任务补 EN。
- 31 个目标槽位（`0x021C600E/0F`、`0x021C602A..46`）在 A7CR stock EN/ZH 全部为 `0xFFFF`；combo ZH 中 30 条必需已填、`0x021C6046` 仍空（combo 最大只到 0x45）。
- 输入哈希/结构/交叉检查见 `evidence/inputs.json`；构建器 `build_uxc_f.py` 在加载时断言上述 4 个输入文件的 sha256/大小，任一不符即拒建。

---

## 2. 31 条标签全表

来源说明：**ZH = A7C2 combo `_f` 原文**（30 条必需，逐字节核对）；`0x021C6046` 的 ZH/EN 与全部 EN 均为 **lead 指定（task-109）**。`index`、pointer、record offset/sha、`a7c2` 映射与 `usage` 见 `labels.json`。

| ID | role | 必需 | EN | ZH | 来源/核对 |
|---|---|---:|---|---|---|
| 0x021C600E | switch_off（0x7d1 选项 关） | 是 | Off | 关 | ZH=combo（亦在 combo "other" 24 条内，复用） |
| 0x021C600F | switch_on（0x7d1 选项 开） | 是 | On | 开 | ZH=combo（同上） |
| 0x021C602A | row1_title（0x7d1 标题） | 是 | Screen Color Calibration | 屏幕校色 | ZH=combo |
| 0x021C602B | row1_desc（0x7d1 描述/选项描述） | 是 | Enable real-time rear LCD color temperature and tint adjustment. Off restores stock pass-through. | 开启后实时调整后背LCD色温与色调。关闭时恢复原厂直通。 | ZH=combo |
| 0x021C602C | row2_title（0x7d2 标题） | 是 | Screen Color Temp | 屏幕色温 | ZH=combo |
| 0x021C602D | row2_desc（0x7d2 描述/选项描述） | 是 | Adjust rear LCD color temperature along the warm-cool axis (Warm A4..A1 / Standard / Cool B1..B2). | 沿冷暖轴实时调节后背LCD色温（暖 A4..A1 / 标准 / 冷 B1..B2）。 | ZH=combo |
| 0x021C602E | row3_title（0x7d3 标题） | 是 | Screen Tint | 屏幕色调 | ZH=combo |
| 0x021C602F | row3_desc（0x7d3 描述/选项描述） | 是 | Adjust rear LCD tint along the green-magenta axis (Green G+6..G+0.5 / Standard / Magenta M+0.5..M+6). | 沿绿品轴实时调节后背LCD色调（偏绿 G+6..G+0.5 / 标准 / 偏品 M+0.5..M+6）。 | ZH=combo |
| 0x021C6030 | temp_option_0（暖 +4 / A4） | 是 | Warm +4 (A4) | 暖 +4 (A4) | EN=lead；ZH=combo |
| 0x021C6031 | temp_option_1（暖 +3 / A3） | 是 | Warm +3 (A3) | 暖 +3 (A3) | 同上 |
| 0x021C6032 | temp_option_2（暖 +2 / A2） | 是 | Warm +2 (A2) | 暖 +2 (A2) | 同上 |
| 0x021C6033 | temp_option_3（暖 +1 / A1） | 是 | Warm +1 (A1) | 暖 +1 (A1) | 同上 |
| 0x021C6034 | temp_option_4（标准 0） | 是 | Standard (0) | 标准 (0) | 同上 |
| 0x021C6035 | temp_option_5（冷 -1 / B1） | 是 | Cool -1 (B1) | 冷 -1 (B1) | 同上 |
| 0x021C6036 | temp_option_6（冷 -2 / B2） | 是 | Cool -2 (B2) | 冷 -2 (B2) | 同上 |
| 0x021C6037 | tint_option_0（偏绿 G+6） | 是 | Green G+6 | 偏绿 G+6 | EN=lead；ZH=combo |
| 0x021C6038 | tint_option_1（偏绿 G+5） | 是 | Green G+5 | 偏绿 G+5 | 同上 |
| 0x021C6039 | tint_option_2（偏绿 G+4） | 是 | Green G+4 | 偏绿 G+4 | 同上 |
| 0x021C603A | tint_option_3（偏绿 G+3） | 是 | Green G+3 | 偏绿 G+3 | 同上 |
| 0x021C603B | tint_option_4（偏绿 G+2） | 是 | Green G+2 | 偏绿 G+2 | 同上 |
| 0x021C603C | tint_option_5（偏绿 G+1） | 是 | Green G+1 | 偏绿 G+1 | 同上 |
| 0x021C603D | tint_option_6（偏绿 G+0.5） | 是 | Green G+0.5 | 偏绿 G+0.5 | 同上 |
| 0x021C603E | tint_option_7（标准 0） | 是 | Standard (0) | 标准 (0) | 同上 |
| 0x021C603F | tint_option_8（偏品 M+0.5） | 是 | Magenta M+0.5 | 偏品 M+0.5 | 同上 |
| 0x021C6040 | tint_option_9（偏品 M+1） | 是 | Magenta M+1 | 偏品 M+1 | 同上 |
| 0x021C6041 | tint_option_10（偏品 M+2） | 是 | Magenta M+2 | 偏品 M+2 | 同上 |
| 0x021C6042 | tint_option_11（偏品 M+3） | 是 | Magenta M+3 | 偏品 M+3 | 同上 |
| 0x021C6043 | tint_option_12（偏品 M+4） | 是 | Magenta M+4 | 偏品 M+4 | 同上 |
| 0x021C6044 | tint_option_13（偏品 M+5） | 是 | Magenta M+5 | 偏品 M+5 | 同上 |
| 0x021C6045 | tint_option_14（偏品 M+6） | 是 | Magenta M+6 | 偏品 M+6 | 同上 |
| 0x021C6046 | spare_stock_neutral（备用） | **否** | Stock Neutral | 原厂直通 | **lead 指定；不在 combo**（combo index 70 仍 `0xFFFF`） |

**A7C2 绑定（`labels.json.a7c2`）**：`0x643` 屏幕校色 = 选项 `0x1589→0 关` / `0x158A→1 开`；`0x644` 屏幕色温 = `0x158B..0x1591→0..6`（对应 `0x30..36`）；`0x645` 屏幕色调 = `0x1592..0x15A0→0..14`（对应 `0x37..45`，即 G+6..G+0.5 / 标准 / M+0.5..M+6）；选项描述复用行描述 `0x2B/0x2D/0x2F`。与 `a7c2-combo-menu/a7c2-menu/REPORT.md` §2.3/§2.4 一致。

**值映射提醒（V4 侧）**：
- `0x7d1` 在 A7CR 的原生值是 **0=On / 1=Off**（与 A7C2 的 option value 0=关/1=开相反）。V4 `menu-edits` 计划把 **关(0x0E) 配 value 1、开(0x0F) 配 value 0**；标签 ID 本身不携带 value，最终以 `v4/menu-edits` 为准。
- `0x7d3` 15 档：A7C2 option value `i`（0..14）；V4 计划 option row `i` 使用标签 `0x37+i`、value `14-i`，经 V3 CP `display=15-raw` 得显示 **1+i**（i=0→display 1 G+6 … i=7→display 8 标准 … i=14→display 15 M+6）。`labels.json.usage` 记录了此映射，最终以 `v4/menu-edits` / `v4/appfw` 为准。
- 备用 `0x46` 默认不被任何行/选项引用；仅当改用「16 档选项」方案时，可作为第 16 项（value 15 → display 0 = 原厂直通，与 V3 `COLOR_PROFILES[0]` 的 `原厂直通`/`Stock Neutral` 一致）。

---

## 3. 构建方法（通用 UXC-v7 空槽写入 + 尾部追加）

`build_uxc_f.py` 从 stock 出发，按 **升序 ID**（`0E, 0F, 2A..45, 46`）处理 31 条：

1. 严格解码 stock（魔数/kind/group/count/descriptor/data_base/对齐/每条 record magic + UTF-8 + NUL；得到 2701 条非空、`0xFFFF` 空槽集合）。
2. 对每个目标 `rid`：`index = rid - 0x021C6000`；断言 index 槽当前指针 == `0xFFFF`（**旧槽必须为空，绝不覆盖**）；断言 `(len(target)-data_base) % 4 == 0`（stock 尾已 4 对齐）；`ptr = (len(target)-data_base)//4`（断言 `< 0xFFFF`）；把 `ptr` 写回 index 槽（2 B）；在 EOF 追加 `[u32 LE 0x1E000000|rid&0xFFFFFF] + UTF-8 + NUL`，并按 `data_base` 对齐补 0（与上游 `relabel_uxc` 的 `pad = -(len-base)%4` 同规则；0x1DC0 4 对齐，故与按绝对长度对齐等价）。
3. 全量断言：资源头不变；解码后 31 条文本 == 期望；stock 2701 条文本/指针/offset/len 全不变；非空数 = 2701+31；**pre-EOF 字节除 62 B 目标 index 外逐字节相同**（尾部只追加、不插入/不挪动既有记录）；diff 几何必须恰为 `edit@44(4)+edit@100(58)+append@EOF`。
4. 输出候选 + `labels.json` + `evidence/inputs.json` + `evidence/build.json`（逐条 record offset/len/sha/hex、窗口 hex/sha、检查列表）。`--check` 在内存重建并逐字节/逐 JSON 对比 on-disk 产物（不写盘）。

写入位置解释（stock 对齐、记录紧邻）：EN 从 145,660 开始，末尾 0x46 记录到 146,472；ZH 从 125,912 开始，到 126,640。31 条记录长度（含对齐）：EN 812 B；ZH = 0E/0F 16 B + 28 条 SC 692 B + 0x46 20 B = 728 B。`labels.json.candidates.*.records` 给出每条 pointer/offset/len/sha256。

---

## 4. 变更几何（窗口 / 增长字节）

| 指标 | EN | ZH |
|---|---:|---:|
| stock 大小 / sha | 145,660 / `1474d39e…` | 125,912 / `64530df8…` |
| 候选大小 / sha | **146,472** / `81887923…` | **126,640** / `37e982c8…` |
| 增长 | **+812 B** | **+728 B** |
| 窗口数（install = rollback） | **3** | **3** |
| 窗口 1 | edit @ 44 (`0x2c`) len 4 = index `0x0E/0x0F` | edit @ 44 len 4（同左） |
| 窗口 2 | edit @ 100 (`0x64`) len 58 = index `0x2A..0x46`（29 条） | edit @ 100 len 58（同） |
| 窗口 3 | append @ 145,660 (`0x238fc`) len 812 | append @ 125,912 (`0x1ebd8`) len 728 |
| before_bytes / after_bytes / changed_bytes | 62 / 874 / 62 | 62 / 790 / 62 |
| appended_bytes / truncated_bytes | 812 / 0 | 728 / 0 |
| zero-change 窗口（仅 2 个 edit，before=after） | 2 | 2 |
| stage2 请求大小（128+16*3+62+after_bytes） | **1,112 B** | **1,028 B** |

- index 槽位偏移计算：`16 + 2*index`；`0x0E→44`、`0x0F→46`（连续 4 B）；`0x2A→100` … `0x46→156`（连续 58 B）。累计改动 index 字节 62 B。
- 记录追加位置即 stock EOF（= stock 最后一条记录末尾）：EN `145,660`，ZH `125,912`；31 条记录顺序为 `0E, 0F, 2A..45, 46`，中间无空洞。
- 逐窗口 before/after hex、sha 见 `evidence/build.json` 与 `labels.json.candidates.*.windows`；独立审计复算结果见 `evidence/audit.json`（C11–C14）。

---

## 5. 验证结果

| 验证 | 结果 | 证据 |
|---|---|---|
| `build_uxc_f.py --check`（fresh rebuild == on-disk candidates/labels/evidence） | **CHECK OK**（build 内部 15/15） | `evidence/check.txt`、`evidence/build.json` |
| `audit_uxc_f.py`（独立重建/解码/diff/ZH/EN/labels/hints/负例） | **67 PASS / 0 FAIL / 0 SKIP** | `evidence/audit.json`、`evidence/audit-output.txt` |
| `ext2_hints.py --check`（ext2 独立解析 vs on-disk hints） | **CHECK OK** | `evidence/ext2_inodes.json`、`evidence/ext2_hints-check.txt` |
| `audit_stage2_hints.py`（独立 ext2 重算 + 负例） | **30 PASS / 0 FAIL** | `evidence/ext2_audit.json`、`evidence/ext2_audit-output.txt` |
| `run_tests.py` | **4/4 PASS** | `evidence/run_tests.txt` |
| `shasum -a 256 -c SHA256SUMS` | **全部 OK**（覆盖 23 个文件） | `evidence/sha256sums_check.txt` |

**审计覆盖（67 checks）**：
- **I1–I12 输入/基线**：4 个输入 sha/大小；stock EN/ZH 结构、2701 非空、末尾记录到 EOF、pad `0000`、31 槽全空；combo ZH 52 新标签 = 28 SC + 24 other、旧 2701 文本不变、30 必需存在、0x46 不存在、22 条 other 存在。
- **C1–C14 候选**：EN/ZH 候选 sha/大小钉死；**候选 == 独立重建**（不 import builder）；头/资源字段不变；非空 2701→2732；空槽 1067；新 ID 集恰为 31；2701 旧条目文本 + pointer/offset/len 全不变；22 条 excluded 保持空；index 表除 31 条外不变；pre-EOF 除 62 B 外全同；diff 几何恰 3 窗；31 条追加记录从 EOF 起顺序/base 对齐。
- **Z1–Z4 ZH→combo**：30/30 文本 + **完整 record 字节**相同；28 条 SC 连续块（692 B）与 combo SC 块逐字节相同；0E/0F record 相同；0x46 不在 combo、文本 = lead。
- **E1–E4 EN→lead**：31/31 与 lead 文本完全一致（0 差异）；无首尾/双空格；纯 ASCII；无 CJK。
- **V1–V2**：独立 `verify_candidate` 对 EN/ZH 候选 0 violation。
- **N1–N7 负例**：尾字节翻转 / 旧条目改字 / 加入 excluded combo 标签 / 改 ZH 字符（同字节长）/ 清空非目标 index / 截断候选 —— 6/6 全部被独立验证器检出。
- **L1–L9 `labels.json`**：schema/count、ID 顺序与 by_id、required 标志、EN/ZH 文本与候选/规范/combo 一致、来源、记录元数据（31×2 的 pointer/offset/len/sha）、候选摘要/stats/windows/records、combo 段（52/28/24/22/2 复用）、verification 段与独立重算一致。
- **S1–S3 `stage2_hints.json` 交叉**：inode、数据块、i_blocks、候选 sha/大小、窗口/请求字节、func_j 引用。

**“其余条目 byte-identical”口径**：解码后 2701 条非空条目全部文本相同（且 pointer/offset/len 相同，即记录区 7,616..EOF 的既有字节完全未动）；1067 个空槽仍为 `0xFFFF`；候选与 stock 的全部差异只有 62 B index + 尾部追加；不存在删除/重排/复用旧记录。

**ext2 侧负例（audit_stage2_hints）**：改 i_blocks_after / 改 ZH new_block_bytes / 改 group 42 空闲块 / 改 func_j inode —— 4/4 被检出。

---

## 6. ZH 与 A7C2 combo 逐字节核对

- A7C2 combo ZH `_f`（`73a66777…`）相对 A7CR stock ZH（`64530df8…`）新增 **52** 条（28 SC `0x021C602A..45` + 24 other `0x021C6001..18`），**0 条改字**；combo 尾部从 125,912 到 127,572（+1,660 B），其中 28 条 SC 连续块位于 `126,880..127,572`（692 B，sha `248ac86b…`）。
- 本候选 ZH：30 条必需全部 **逐条 record 字节相同**（record = 4 B magic + UTF-8 + NUL + 对齐 pad；见 `evidence/zh_combo_compare.json` 的 `combo_record_hex`/`candidate_record_hex`/`record_bytes_equal`）。
  - `0x021C602A..45` 28 条 SC 块在候选 `125,928..126,620`，与 combo 的 692 B 块 **逐字节相同**（`candidate_sha256 = combo_sha256 = 248ac86b936f1ef4a90145a2ad076b443e37255d60001de93d65a7fbbfd99a56`）。
  - `0x021C600E/0F` 的 8 B + 8 B record 与 combo 中同 ID record 相同。
  - `0x021C6046` 不在 combo（combo index 70 为 `0xFFFF`）；其 ZH `原厂直通` 与 EN `Stock Neutral` 来自 lead（task-109），只在 `labels.json`/候选作为备用存在，未被引用。
- **combo 其它 24 条的处理**：24 条 other = `0x021C6001..18`。其中 `0x021C600E`（关）与 `0x021C600F`（开）正是 task-109 点名必需的 0x7d1 选项标题 → **复用其原文**（ZH 逐字同 combo；EN 用 lead 的 `Off`/`On`）。其余 **22 条**（`001..00D`、`010..018`：HDR 合成、副厂矫正、防抖指示框、景深合成等）**没有加入** EN/ZH 候选（两候选 index 槽仍 `0xFFFF`）。`labels.json.combo.other_excluded_ids` 列出 22 个 ID；`evidence/zh_combo_compare.json` 记录 combo 新 ID 全貌。
- A7C2 combo EN `_f` 与 stock EN 逐字节相同（英文从未填过）；本任务补齐 EN 31 条（见 §7），因此 V4 英文 UI 不再缺这 3 行/选项文案。

---

## 7. EN 文案核对（是否与 lead 给定一致 / 是否优化）

**结论：31/31 与 lead 给定文案逐字符一致，0 处差异，未做任何优化或改写。** `evidence/en_spec_compare.json` 逐条给出 spec/candidate/equal；`audit_uxc_f.py` 的 E1–E4 独立核对 31/31。

复核说明（为什么保持给定文案）：
- 三个行标题 `Screen Color Calibration` / `Screen Color Temp` / `Screen Tint` 对应 A7C2 中文 `屏幕校色/屏幕色温/屏幕色调`；比 V3 `func_j` 的 `LCD ...` 更贴近「屏幕」语义，且 V4 不装 `func_j`（`func_j` 保持 stock），不存在同屏新旧英文冲突。
- 选项文案与 A7C2/已有 V3 术语一致：`Warm +4 (A4)`、`Standard (0)`、`Cool -1 (B1)`、`Green G+6`、`Magenta M+0.5` 等；`Stock Neutral` 与 V3 `COLOR_PROFILES[0]` 的英文名一致（`原厂直通`）。
- `Off`/`On` 与既有 On/Off 术语一致；2B 的 “Off restores stock pass-through.” 与 ZH “关闭时恢复原厂直通。” 对应；2D/2F 轴/档位顺序与 ZH 一致（Warm A4..A1 / Standard / Cool B1..B2；Green G+6..G+0.5 / Standard / Magenta M+0.5..M+6）。
- 备选（未采纳）：`Screen Color Temperature`（更长，行宽更紧）、`LCD` 前缀（偏离 A7C2 中文的「屏幕」与 lead 文案）、`Stock Pass-Through`（`0x46` 与 V3 `Stock Neutral` 一致更好）。保持 lead 原文可让 `menu-edits`/`appfw`/`verify` 以同一文本做精确断言，也避免无必要 rewrite。
- 全部 31 条 EN 纯 ASCII、无首尾/双空格、无空串（E2–E4）；未出现中文。最长 EN 为 2F（101 B）、2D（98 B）、2B（97 B）—— 实际菜单换行/截断**未真机验证**（风险 R1）。
- ZH 侧同样无改写：30 必需 = combo 原文（含 `LCD`、全角括号、`..`、空格等，例如 `偏绿 G+6` 含 ASCII 空格）；0x46 `原厂直通` 4 字。

---

## 8. ext2 hints（给 V4 stage2；详见 `stage2_hints.json` / `evidence/ext2_inodes.json`）

**Dump / 文件系统**：`work/live/out/parts/nflasha15.bin`，807,403,520 B，sha256 `f421588d…`；ext2 魔数 `0xEF53`，块大小 **1,024 B**，inode **256 B**，92 组，187,680 inodes，752,024 blocks，free **59,908 blocks / 186,512 inodes**；`feature_incompat=0x2`（无 extents、无 journal），`feature_ro_compat=0x3`。`/share/app` 目录项确认：`string_english_f.uxc`→**83666**、`string_simplifiedchinese_f.uxc`→**83657**（`string_*_func_j.uxc`→83866/83647，勿混）。

| 项 | EN `_f`（uxc_en） | ZH `_f`（uxc_zh） |
|---|---|---|
| inode | **83666** | **83657** |
| inode 位置 | group 41 / index 25 / inode table block 335,875 / raw offset 343,942,400 | group 41 / index 16 / table block 335,875 / 343,940,096 |
| runtime / partition path | `/usr/share/app/string_english_f.uxc` / `/share/app/string_english_f.uxc` | `/usr/share/app/string_simplifiedchinese_f.uxc` / `/share/app/string_simplifiedchinese_f.uxc` |
| 文件模式 / flags | regular 100644；flags 0（间接块映射） | 同左 |
| stock size / sha | 145,660 / `1474d39e…` | 125,912 / `64530df8…` |
| direct blocks | 345,680..345,691（12） | 344,856..344,867（12） |
| 单间接元数据块 | 345,692 | 344,868 |
| 间接数据块（非零指针） | 131 个：345,693..345,823 | 111 个：344,869..344,979 |
| **data blocks 现状** | **143** | **123** |
| 间接元数据块数 | 1 | 1 |
| **i_blocks 现状（512 B 扇区）** | **288** = 2×(143+1) | **248** = 2×(123+1) |
| 最后数据块已用 / 剩余 | 345,823：252 B 已用 / **772 B 空** | 344,979：984 B 已用 / **40 B 空** |
| 候选大小 / sha | **146,472** / `81887923…` | **126,640** / `37e982c8…` |
| 追加字节 | 812 B | 728 B |
| 追加填充 | 772 B 填满 345,823 + **40 B 入新块** | 40 B 填满 344,979 + **688 B 入新块** |
| **data blocks 候选后** | **144**（+1） | **124**（+1） |
| 元数据块候选后 | 1（不变；单间接已有空指针槽） | 1（不变） |
| **i_blocks 候选后** | **290**（+2 sectors） | **250**（+2 sectors） |
| 新块占用的间接指针槽 | 单间接块 345,692 的槽 **131**（0-based；现有 131 个非零） | 344,868 的槽 **111**（现有 111 个非零） |
| `ext2_needs_new_block` | **true**（+1 block） | **true**（+1 block） |
| `st_blocks` 期望（after） | 290 | 250 |

**空闲空间与分配位置**：
- 总 free = 59,908 blocks（= 组 33..41 的 free 之和），free inodes = 186,512。
- **inode 组 41**：free blocks **6,144**，free inodes 1,811；组 41 首个空闲数据块 = **336,385**（336,385..342,528 共 6,144）。
- **`_f` 数据块实际位于组 42**（345,680..345,823 / 344,856..344,979 均属 group 42），而 **组 42 free blocks = 0**（已满）。因此新数据块由 ext2 分配器从其它有空闲的组（33..41）取得；**具体块号不可预测，stage2 不应断言，只需断言 `i_blocks`/`st_blocks`（288→290 / 248→250）与读回 sha**。分配器在 `/usr` rw 窗口内运行，rw 期间断电/拔线有 ext2 无 journal 风险（沿 V3 stage2 既有风险）。
- 元数据块（单间接）已在位，不新增；新数据块只写入单间接块的下一个空闲指针槽（EN 131 / ZH 111）；两文件 data blocks after（144/124）远低于单间接上限（12+256=268），不会触发双重间接。
- `do_not_write.func_j_*`：EN inode 83866 / 158,100 B / `9609ba79…` / 155 data blocks / i_blocks 312；ZH inode 83647 / 138,300 B / `35f7f7ed…` / 136 data blocks / i_blocks 274。**V4 只写 appFw + `_f` EN/ZH；`func_j` 必须保持 stock**（V3/rprime 的 stage2 写的是 func_j，不要混用其 driver/pins）。

**stage2 re-pin 口径（V4-E/task-112 注意）**：
- 目标键可保留 `uxc_en`/`uxc_zh`，但必须映射到 **`_f`** 路径（上表）；候选文件复制为 `candidates/uxc_f_en.uxc` / `candidates/uxc_f_zh.uxc`（或明确映射）。
- 直接可用的 V3 `stage2_abi.py` TARGETS 字段（已放在 `stage2_hints.json.targets.<key>` 顶层）：`inode`、`stock_size`、`stock_sha256`、`candidate_size`、`candidate_sha256`、`ext2_data_blocks`、`ext2_data_blocks_after`、`ext2_needs_new_block`、`i_blocks_sectors`、`i_blocks_sectors_expected_after`，以及 `target_id`/`runtime_path`/`partition_path`。
- 窗口：每文件 `install = 3`（edit@44 len 4、edit@100 len 58、append@EOF len 812/728）；`rollback = 3`；`zero-change = 2`（仅 index edits，before=after，flags=1 且 changed_bytes=0）。`before_bytes=62`，`after_bytes=874 / 790`；请求大小 1,112 B / 1,028 B（=128+16×3+62+874/790）。
- 仅 **Studio 2.11**（本 dump）；`golden201` 不适用/不支持。安装前 before-sha 必须命中 `1474d39e…` / `64530df8…`，否则拒写。

---

## 9. V4 集成注意（给 `menu-edits` / `appfw` / `stage2` / `RUNBOOK`）

1. **行/选项标签**（`menu-edits` 主方案）：`0x7d1` title=`0x021C602A`、desc=`0x021C602B`、2 选项 title=`0x021C600E`(关)/`0x021C600F`(开)、desc=`0x021C602B`；`0x7d2` title=`2C`、desc=`2D`、7 选项 title=`30..36`、desc=`2D`；`0x7d3` title=`2E`、desc=`2F`、15 选项 title=`37..45`、desc=`2F`；备用 `0x46` 不引用。行/选项最终偏移/值以 `v4/menu-edits` 产物为准；`labels.json` 提供 `a7c2` 与 `usage` 交叉参考。
2. **A7CR 值语义**：`0x7d1` 关→value 1、开→value 0（见 §2 提醒）；`0x7d3` option row i → value `14-i` → display `1+i`；`0x7d2` value 0..6 不变。V4 集成时请从 appFw 候选独立解码复核这些映射（task-114 会验）。
3. **UXC 安装**：V4 只装 `_f` EN/ZH 两个文件（appFw 不包含 UXC）；**不装 func_j**（保持 stock）——因此 V3 的 23 条 func_j 文案不会存在，Screen Reader 残留页（若 R′ 仍保留组标题/描述）显示 stock 文案；这是 V4 与 R′/V3 的差异，RUNBOOK 需写明。**EN 和 ZH 两个 `_f` 都要装**，否则另一语言下这 3 行/选项缺字。
4. **驱动**：不要复用 `round7/v3/stage2` 或 `round7/rprime/stage2` 的 driver/pins（它们 pin func_j、159k/139k 大小与旧 inode）；V4 stage2 必须 re-pin 到 `_f`（inode 83666/83657、146,472/126,640 B、i_blocks 290/250、3 窗/请求 1112/1028 B）。
5. **回滚**：rollback 反向 3 窗（append 变 truncate；edit 反向）→ 回到 stock `_f`（145,660/125,912 B，sha `1474d39e…`/`64530df8…`），i_blocks 回落 288/248（期望；需真机 verify）。

---

## 10. 风险、局限与诚实边界

| # | 风险/局限 | 说明 / 缓解 |
|---|---|---|
| R1 | **EN 为人工译文，未真机验证 UI 适配** | A7C2 combo 自身没补 EN；本任务按 lead 文案补齐。长描述（2B 97 B / 2D 98 B / 2F 101 B，另有 24/17/11 B 标题）在菜单里的换行/截断/滚动行为未验证；需真机拍照核对（V4 RUNBOOK §4）。ZH 同样未验证换行（与 combo 一致）。 |
| R2 | **`_f` 与 func_j 的安装差异** | V3/rprime stage2 写 func_j；V4 必须改写 `_f` 且不写 func_j。若误用旧 driver 或只装一个语言：菜单文案缺失/错乱或旧文案残留。stage2 re-pin + before/after sha 可防。 |
| R3 | **ext2 增长 +1 块，分配位置不定** | 两文件各需 1 个新数据块；其数据所在组 42 已满（free=0），新块由分配器从组 33..41 取（组 41 有 6,144 free；总 59,908）。块号不可预测，`i_blocks`/`st_blocks` 才可断言；rw 窗口内断电/拔线有 ext2 无 journal 风险（沿 V3 既有）。 |
| R4 | **0x021C600E/0F 与 combo 其它功能共享** | combo 的 `关/开` 也被其「副厂矫正」等 other 功能使用；A7CR 上我们只加这 2 条、不加其它 22 条，作为 0x7d1 的 关/开 使用。未来若移植其它 combo 功能可复用（文本一致）。 |
| R5 | **备用 0x021C6046 未被引用** | 若改 16 档方案，需 menu-edits 引用 0x46 并验证 value 15 → display 0（原厂直通）；默认 15 档方案不使用。`labels.json` 已标注 `required:false`。 |
| R6 | **A7C2 combo 本身未真机验证** | 合体版自述 `physical_tested:false`；本候选与标签纯离线构建、未上机；V4 整机仍需真机 1 发验证。 |
| R7 | **stock 前提** | 候选基于 Studio 2.11 dump 的 `_f`（与 A7C2 stock 同 hash）；若相机 `_f` 不是 `1474d39e…`/`64530df8…`，before-sha 会拒写（正确行为，勿绕过）。本候选未对 2.01 golden 验证（V4 仅 Studio 2.11）。 |
| R8 | **其它 22 条 combo 文案未加入** | V4 3 行/选项不需要；若后续要 HDR/副厂矫正/防抖/景深合成等 combo 功能，需另行补 `_f`（或明确不移植）。 |
| R9 | **标签 ID / 值映射由 menu-edits 决定** | 本目录只提供标签文本与记录；行/选项绑定、0x7d1 0/1 语义、0x7d3 14−i 映射、ui_type 等由 `v4/menu-edits` 定稿并由 `v4/appfw`/`v4/verify` 复核；`labels.json.usage` 是提示，不是最终绑定。 |
| R10 | **未改 horizontal/vertical；未动 shared group-5** | 本任务只加 `_f` 新 ID；不动其它 UXC（func_j、horizontal、vertical 等），不做 S-A/voice-lock/菜单搬家（由 V4 其它子任务负责）。 |

---

## 11. 复算与产物索引

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v4/uxc"

/usr/local/bin/python3 -B build_uxc_f.py --check         # CHECK OK (5 artifacts == rebuild); 15/15 build checks
/usr/local/bin/python3 -B audit_uxc_f.py                 # writes evidence/audit*, 67 PASS / 0 FAIL
/usr/local/bin/python3 -B ext2_hints.py --check          # CHECK OK (hints/evidence == recompute)
/usr/local/bin/python3 -B audit_stage2_hints.py          # writes evidence/ext2_audit*, 30 PASS / 0 FAIL
/usr/local/bin/python3 -B run_tests.py                   # 4/4 PASS; writes evidence/run_tests.txt
shasum -a 256 -c SHA256SUMS                              # all OK; log in evidence/sha256sums_check.txt
```

| 产物 | 内容 |
|---|---|
| `candidates/uxc_f_en.uxc` | EN 候选，146,472 B，`81887923…` |
| `candidates/uxc_f_zh.uxc` | ZH 候选，126,640 B，`37e982c8…` |
| `labels.json` | 31 条全字段 + `by_id` + combo 段 + 候选摘要/窗口 + verification（EN 31/31、ZH 30/30、22 excluded、SC block sha） |
| `stage2_hints.json` | `ext2` 事实 + `targets.{uxc_en,uxc_zh}`（V3 同名键 + 详细 block map/windows/request）+ `do_not_write.func_j_*` + notes |
| `build_uxc_f.py` | 构建器（`--check`）；输出 candidates/labels/evidence(输入/构建) |
| `audit_uxc_f.py` | 独立审计器（`--no-write`）；67 checks + 6 负例；写 audit/compare evidence |
| `ext2_hints.py` | 独立 ext2 解析/ext2 hints 生成器（`--check`）；写 stage2_hints + ext2_inodes evidence |
| `audit_stage2_hints.py` | 独立 ext2 审计器（`--no-write`）；30 checks + 4 负例 |
| `run_tests.py` | 4 步离线测试编排；写 `evidence/run_tests.txt` |
| `README.md` / `REPORT.md` | 本目录说明 / 本报告 |
| `SHA256SUMS` | 覆盖本目录除自身及 `evidence/sha256sums_check.txt` 外全部文件 |
| `evidence/inputs.json` | 输入 hash/大小、交叉检查（combo EN == stock EN 等） |
| `evidence/build.json` | 构建明细：每条 record hex/offset/len/sha、窗口 hex/sha、15 条检查、combo 30 条 record 对比 |
| `evidence/check.txt` | `build_uxc_f.py --check` 输出 |
| `evidence/audit.json` / `audit-output.txt` | 67 条检查明细/输出 |
| `evidence/zh_combo_compare.json` | 30 条 ZH 文本/record 字节/hex/相等布尔 + SC 块对比 + excluded 22 |
| `evidence/en_spec_compare.json` | 31 条 EN spec/candidate/equal/utf8_len |
| `evidence/ext2_inodes.json` | superblock、组描述符、`/share/app` 目录项、inode raw hex、block 列表、重建校验、投影、func_j 参考 |
| `evidence/ext2_hints-check.txt` | `ext2_hints.py --check` 输出 |
| `evidence/ext2_audit.json` / `ext2_audit-output.txt` | 30 条 ext2 检查明细/输出 |
| `evidence/run_tests.txt` | 4/4 测试汇总 |
| `evidence/sha256sums_check.txt` | `shasum -a 256 -c SHA256SUMS` 输出（**不**被 SHA256SUMS 覆盖，避免自引用） |

---

## 12. 自检清单

- [x] 只写 `work/screencolor-port/round7/v4/uxc/`；其它目录只读；未碰相机、未写设备、未用 sudo。
- [x] 只加 30 必需 + 1 备用；目标槽在 stock 全为 `0xFFFF`；不覆盖任何旧条目。
- [x] ZH 30/30 逐字/逐 record = A7C2 combo 原文；SC 28 条 692 B 连续块与 combo 完全相同；0x46 不在 combo（lead 文案）。
- [x] EN 31/31 = lead 给定文案（0 改动/优化，已报告）；纯 ASCII、无异常空白。
- [x] 不抄 combo 其它 24 条：仅复用必需的 0E/0F（关/开）；其余 22 条保持空槽。
- [x] 其余 3768 槽位（2701 非空 + 1067 空）byte-identical：index 62 B + 尾部追加是唯一差异；distinct 3 窗。
- [x] 解码验证、独立重建、独立审计、负例、labels/hints 交叉核对全部 PASS；SHA256SUMS 全 OK。
- [x] `stage2_hints.json` 含 inode/数据块/i_blocks 现状 + 候选后预估 + 窗口/请求字节；明确 `func_j` 不写。
- [x] 明确未上机；UI 适配/长文案、ext2 分配位置、A7C2 combo 未真机等风险已列。
