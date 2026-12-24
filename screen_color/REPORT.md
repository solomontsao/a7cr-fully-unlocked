# round7/v3 — V3 16 档 tint 阶梯（0 原厂直通 / 8 固件默认 / G+6..G+0.5 / M+0.5..M+6）构建与验收报告

> 2026-12-24 · task-89（R7-V3C）· `v3-docs-writer` 汇总（上游：task-87 `v3-live-builder`、task-88 `v3-driver-builder`）
> **发布快照（task-92）**：本副本已按 **2026-12-24 最终状态**同步 —— 真机 write/verify PASS、菜单拍照跳过、验收完成、未回滚。
> 范围：本文件与 `README.md` / `RUNBOOK.md` / `EXPECTED-TABLE.md` / `ACCEPTANCE.md` 是 `v3/` 根下文档；
> **未改** `v2b`、`v3/live`、`v3/cp-driver`、`v3/stage2` 的实现文件；**未改** `round7/*` 其它目录 / delivery。
> **最终状态（2026-12-24）**：V3 真机运行完成 —— CP V3 write → 冷启 → verify **PASS**；AP V3 install → 冷启 → verify **PASS**；
> **菜单拍照测试按机主指示跳过**（无照片、无量化；**不声称菜单测试 PASS**）；**验收完成**（机主宣布）；**设备记录时 = V3 candidate、未回滚**（`rollback=null`）。
> 起点：机主 2026-12-24 的 V3 16 档映射；旧 V2-B（`round7/v2b`）已上机跑过并回滚，现作为历史保留、**不再使用**。
> 写入前相机状态 = **AP + CP 均 stock**（证据见 §5.2）；真机时间线 / 证据见 `ACCEPTANCE.md` 与 `out`（`cp-driver/out/v3-cponly-run1`、`stage2/out/v3-ap-install-1`）。
> **包内路径注**：本文件是 `v3/REPORT.md` 的发布快照副本；文中 `v3/…` 路径在包内对应 `screen_color/…`；包内 `SHA256SUMS` 已按包布局重建（见 `README.md` §5）。


> **状态更新（2026-12-24）**：V3 真机运行完成（CP+AP write/verify PASS）；**菜单拍照测试按要求跳过**；**验收完成**（机主宣布）。
> 设备当前为 **V3 candidate、未回滚**。本文件运行前部分的「尚未上真机」等表述为当时快照；最新状态见 `ACCEPTANCE.md`。

---

## 0. TL;DR

| 项 | 结果 |
|---|---|
| **V3 Studio 2.11 `cpapp-menu.bin`** | **`7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7`**（18,085,024 B；**792 B / 157 段**） |
| **V3 2.01 golden `cpapp-menu.bin`** | **`d5c6cd4983b197dfca0acde83839089dca1c6a21984a09441bebfb8029d91a5a`**（792 B / 157 段） |
| **UXC EN** `string_english_func_j.uxc` | **`fdee59ba797f764c75d4a98ef8113a12cc9a349bd2e6301c8ecbac883a82626d`**（**158,972 B**；stock 158,100；V2-B 158,964） |
| **UXC ZH** `string_simplifiedchinese_func_j.uxc` | **`39b844764f3feef2ad96f7d81e8283ba0ddf2b894551686e632bf981e663429f`**（**139,172 B**；stock 138,300；V2-B 139,180） |
| candidate-manifest | studio **`ab8a9417100d4ae2493585238793d5c507a7e3567eaadb2ec94c14d687e7a229`** / golden **`63d3ebe7cc3f3ec7d8363b7156e669cd459b898dcf0da6e9bd56ca5affc38565`** |
| **`BOOT_PROFILE_RAW` / `BOOT_TEMP_RAW`** | **7 / 4（均未改）** → state=0 → `color_idx 7` → **display 8 = 固件默认（BOOT_DEFAULT）** |
| **默认（state=0）** | temp 4 标准 + **display 8 固件默认**（boot 预设 neutral → gain 128/128/128、gamma 0、through=1 = 原厂观感）；**d0 = 原厂直通**（absolute `{}`，neutral boot 下与 d8 数值相同） |
| live_code neutral / demo | `f7b7d7e5be69a1bf6a7321e369020d1dab946901cfeb4569cecb00554a70b7ef` / `49dcf691bc0f82ff14afa31a12287daf3d6a6e7831aacc2ce8d230d96106d864`（1044 B） |
| appFw | **未变**：studio `262977cd…` / golden `205b1297…`（本轮只改 CP + 2 个 UXC） |
| **V3 vs V2-B** | cpapp **仅 16 B / 15 段**不同（全在 16 档 lookup 表 d1–d5、d11–d15）；机器码 / cave / hook / state 0 差；UXC 2 条文案改（23 条重追加，EN +8 B / ZH −8 B）；**0/8 语义互换，默认仍 8** |
| **CP 写驱动** `v3/cp-driver/cp_only_driver.py` | **`5bcaff101e47c9d85ec24fe6d7135d05520a625ad69cf48bf8ad8d4daa0d7818`**；候选名 **`live_cp_v3`** |
| **AP 写驱动** `v3/stage2/stage2_driver.py` | **`3251ede39dd63997b6397d2f0574e3fe2b3883aca67da07b5c9bb1e39f4a6f9f`**；`stage2_abi.py` `a85acee3…`；`stage2_manifest.json` `974ffdd1…` |
| **CP 窗口** | **10 request windows / 1241 B**（7×4 hook + 176 cave + 1020+17 live_code）；**157 diff runs / 792 B**；`live_state` 不动 |
| **AP 窗口** | appFw **14 窗 / 255 B**；UXC EN **3 窗（46 B 编辑 + 872 B append）→ 158,972 B**；UXC ZH **3 窗 → 139,172 B**；requests 862 + 1,140 + 1,140 = 3,142 B |
| **测试** | live **65/65 OK**；`verify_candidate --rebuild` **47/47 ×2 variant ×2**（不带 rebuild 43）；manifest checks 30/30；CP driver selftest **113/113** + unittest 42/42 + mock-session 41/41；stage2 check 48/48 + selftest 96/96 + `tests/run_tests.py` 10/10 步 + roundtrip 70/70 |
| 真机 | **CP write → 冷启 → verify PASS（02:33–02:36 UTC；readback `7e6b3763…`）→ AP install → 冷启 → verify PASS（02:37–02:49 UTC；三件 = candidate）；菜单拍照测试按机主指示跳过（无照片）；验收完成；设备 = V3 candidate、未回滚（`rollback=null`）**；见 `ACCEPTANCE.md` 与 `out` |

---

## 1. 做了什么（V3 相对 V2-B）

### 1.1 V3 16 档映射（与 V2-B 逐档对照）

V3 = 机主 2026-12-24 的映射（`display` = 菜单显示数字；内部 `raw = 15 − display`）：

| d | V2-B cfg / gain | V3 名称（zh / en） | V3 cfg | V3 gain (R,G,B) | 变？ |
|---:|---|---|---|---|---|
| 0 | `BOOT_DEFAULT` (128,128,128) 固件预设 | **原厂直通 / Stock Neutral** | absolute `{}` | (128,128,128) | **语义换位**（neutral 下像素同） |
| 1 | tint −3.5 (122,128,123) | 偏绿 G+6 / Tint Green G+6 | `tint_gm: -6.0` | (117,128,119) | **变** |
| 2 | tint −3.0 (123,128,123) | 偏绿 G+5 / Tint Green G+5 | `tint_gm: -5.0` | (119,128,120) | **变** |
| 3 | tint −2.5 (123,128,124) | 偏绿 G+4 / Tint Green G+4 | `tint_gm: -4.0` | (121,128,122) | **变** |
| 4 | tint −2.0 (124,128,125) | 偏绿 G+3 / Tint Green G+3 | `tint_gm: -3.0` | (123,128,123) | **变** |
| 5 | tint −1.5 (125,128,126) | 偏绿 G+2 / Tint Green G+2 | `tint_gm: -2.0` | (124,128,125) | **变** |
| 6 | tint −1.0 (126,128,126) | 偏绿 G+1 / Tint Green G+1 | `tint_gm: -1.0` | (126,128,126) | 同 |
| 7 | tint −0.5 (127,128,127) | 偏绿 G+0.5 / Tint Green G+0.5 | `tint_gm: -0.5` | (127,128,127) | 同 |
| 8 | `{}` absolute (128,128,128) 原厂直通 | **固件默认 / Firmware Default** | `BOOT_DEFAULT` | (128,128,128) | **语义换位**（neutral 下像素同） |
| 9 | tint +0.5 (128,127,128) | 偏品 M+0.5 / Tint Magenta M+0.5 | `tint_gm: +0.5` | (128,127,128) | 同 |
| 10 | tint +1.0 (128,126,128) | 偏品 M+1 / Tint Magenta M+1 | `tint_gm: +1.0` | (128,126,128) | 同 |
| 11 | tint +1.5 (128,125,128) | 偏品 M+2 / Tint Magenta M+2 | `tint_gm: +2.0` | (128,124,128) | **变** |
| 12 | tint +2.0 (128,124,128) | 偏品 M+3 / Tint Magenta M+3 | `tint_gm: +3.0` | (128,123,127) | **变** |
| 13 | tint +2.5 (128,124,127) | 偏品 M+4 / Tint Magenta M+4 | `tint_gm: +4.0` | (128,121,127) | **变** |
| 14 | tint +3.0 (128,123,127) | 偏品 M+5 / Tint Magenta M+5 | `tint_gm: +5.0` | (128,119,127) | **变** |
| 15 | tint +3.5 (128,122,127) | 偏品 M+6 / Tint Magenta M+6 | `tint_gm: +6.0` | (128,118,127) | **变** |

- **12 行 cfg 变**（0,1,2,3,4,5,8,11,12,13,14,15）；**4 行完全相同**（6,7,9,10）。
- 但**磁盘差只有 16 B / 15 段**（见 §3.2）：只有 10 行的 gain 字节不同（d1–d5、d11–d15）；
  d0/d8 两行字节在 V2-B 与 V3 都是 `0xA1 + 128/128/128 + gamma 0`（neutral boot），d6/d7/d9/d10 也未变。
- 全 16 行：**tint-only**、identity matrix、through=1、无 `FLAG_MAT2`、无 gamma/contrast/saturation/hue 行、gamma poly `(0,0,0)`；
  `gain_en` 仅 d0/d8 为 False。`tint_gm ±6` 在 `WB_LIMIT=10` 内；336/336 配置 gain ∈ [32,240]（无 clamp）。
- 预测与 threshold 见 `EXPECTED-TABLE.md`；机器可读：`v3/live/evidence/v3-prediction-table.json`（+ 7×16 全表 `full-table-7x16.json`）。

### 1.2 改动清单

#### `v3/live/`（task-87，上游 `v2b/live` 副本）

| 文件 | 改动 |
|---|---|
| `a7cr_live_cp.py` | `COLOR_PROFILES` 16 行换 V3 + 名称（0 原厂直通/Stock Neutral，8 固件默认/Firmware Default，1–7 偏绿 G+6..G+0.5，9–15 偏品 M+0.5..M+6）；**`BOOT_PROFILE_RAW` 保持 7**；UXC 文案改 2 条（`0x02008778` 模式0为原厂直通；`0x02008790` V3 阶梯）；docstring/注释 V3。**机器码 0 B 变化**（boot cfg 仍 neutral；hook/cave/state/temp 算法/`compute_active_config` 未改） |
| `a7cr_sc_common.py` | **未改**（`0921e9b0…`） |
| `build_candidate.py` | `round7_policy` 改 V3（`profile0`=`{}`、`profile8`=`BOOT_DEFAULT`、`tint_ladder` V3）；`previous_v2b_candidate_sha256` + `superseded`（V2-B）；新 check `candidate_differs_from_previous_v2b`、`candidate_state_zero_display_8_firmware_default`；manifest checks **28 → 30** |
| `verify_candidate.py` | **47 checks**（–rebuild；原 44）：V3 16 档/guard/state/UXC 断言；新增 policy/differs-from-V2-B/Firmware Default 文案检查 |
| `anchors.json` | `live_code` neutral/demo sha 改 `f7b7d7e5…` / `49dcf691…`；`round7_policy` 改 V3；其它 anchor 未动 |
| `tests/*` | `_helpers` 新 candidate/UXC sha、V2-B 旧值常量；`test_live_engine/test_tables/test_round7_contract` 按 V3 重写；`test_anchors` 未改（11/11）。共 **65/65**（原 64） |
| `evidence/*` | 重生成：`build-output`、`test-results`、`verify-*-run{1,2}`、`round7-facts.json`（schema `/2`）、`full-table-7x16.json`、**`v3-prediction-table.json`**、`build-evidence-output`、`grep-legacy`、`appfw-unchanged` |
| `README.md` / `CANDIDATES.md` / `REPORT.md` | 按 V3 重写 |

#### `v3/cp-driver/`（task-88，重 pin）

- 候选名 `live_cp_v2b` → **`live_cp_v3`**；candidate sha → `7e6b3763…`；manifest sha → `ab8a9417…`；diff 157/792；windows 重算仍 **10 / 1241 B**（7×4 + 176 + 1020 + 17）。
- driver sha **`5bcaff10…`**；`candidate_index.json` `ac6e8027…`；`candidates/live_cp_v3/windows.json` `572c7dcf…`；`build_cp_only.py` `039feaf8…`。
- 断言/文字/证据/README/REPORT 改 V3；旧 `candidates/live_cp_v2b/` 已删除；`selftest 113/113`、unittest 42/42、mock-session 41/41、`check` PASS。

#### `v3/stage2/`（task-88，重 pin）

- appFw **不变**（候选 `262977cd…`）；UXC 换 V3：EN `fdee59ba…` 158,972 B、ZH `39b84476…` 139,172 B。
- windows：appFw 14/255（与 v2b 逐字节同）；UXC EN **3 窗（0xEFC 42 B + 0xF2E 4 B 编辑；+872 B append @158,100；after_bytes 918）**；UXC ZH 同形（@138,300；918）。ext2：UXC EN 需 1 新块（155→156，i_blocks 312→314）；ZH 不需（136 块，274 不变）；appFw 不变。
- `stage2_driver.py` **`3251ede3…`**；`stage2_abi.py` `a85acee3…`；`stage2_manifest.json` `974ffdd1…`；`derive_stage2.py` `712a0f36…`；`tools/verify_roundtrip.py` `066b6ea0…`。
- worker/ABI **未改**：`a7apwrite.so` `8ee1254f…`、`a7remountprobe.so` `92b5a6c4…`；`A7S2R001`/`A7S2M001` 未变。
- requests：install / rollback 均 appFw 862 + UXC EN **1,140** + UXC ZH **1,140** = **3,142 B**；zero-change 1,366 B。
- tests：`run_tests.py` **10/10 步**（selftest 96/96、check 48/48、host_test 50/50、worker host-shim 183/183、probe 34/34、driver mock 92/92、ELF 57/57、roundtrip 70/70、SHA256SUMS OK）。

#### 根文档（task-89，本文件所在）

- 写 `v3/{README,REPORT,RUNBOOK,EXPECTED-TABLE}.md`（+ `OUT-INDEX.md`）。**未改** `v2b` 与上述实现文件。
- `v3/SHA256SUMS` 已由 lead 重建（162 条，`shasum -a 256 -c` 全 OK；覆盖除 `out/` 外全部文件，含 `verify/`）。子目录的 `live/SHA256SUMS`、`cp-driver/SHA256SUMS`、`stage2/SHA256SUMS` 由各自 builder 生成并自洽。

### 1.3 语义 / 假设（显式）

1. **默认 = display 8 = 固件默认**：`BOOT_PROFILE_RAW=7` 未改 → state 零 → `color_idx 7` → `display = 15−7 = 8`。
   本候选 boot 预设 = neutral（`DEFAULT_CONFIG={'in_camera_menu': True}`）→ 默认观感 = 原厂 stock 中性。
2. **d0 = 原厂直通**：absolute `{}` → `encode_boot_config(normalize({}))` = neutral。
   本候选 neutral boot 下 **d0 ≡ d8**（都 128/128/128、gamma 0、flags 0xA1）。两者语义不同（d0 不套 boot 预设；d8 套 boot 预设），
   但**本构建数值相同**。若未来改 boot 预设（非 neutral），d8 跟随 boot、d0 仍 neutral（例见 `EXPECTED-TABLE.md` §6）。
   → **不能**用「0 与 8 一样」判「表没生效」；判据看 1–7 / 9–15 相对 0/8 的差。
3. **色温 7 档不变**：`TEMP_STEPS` +10..−5（A4..B2），`BOOT_TEMP_RAW=4` 标准；`BK4_DEFAULTS=(TEMP=4, PROFILE=7)` 未改。
4. **不写 state**：候选文件里 `0x4800..0x4840` 保持 stock-zero；运行期 state 由 CP 启动清零 + AP helper 的 stored 0x7d2/0x7d3 值决定。
5. **stored setting 残留**：V2-B 最后一次真机菜单测试记录为 d15（raw 0，无复位记录）→ 装 V3 AP 后冷启，AP helper 会重发 stored 值 →
   CP 按 V3 解释 = **display 15 = 偏品 M+6**（整屏偏品，属预期，不是故障）。`RUNBOOK.md` §3.7 要求**先把 色彩模式 设 8、色温 标准**。
6. 其余（gain 序 RGB、Matrix2 停用、through=1、状态地址、IPC tag、0x7d1 voice lock 始终关）沿用 round4/5/7 已定结论，未改。

---

## 2. 新 sha 台账

### 2.1 live（`v3/live/`）

| 文件 | sha256 |
|---|---|
| `out/studio211/cpapp-menu.bin` | **`7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7`**（18,085,024 B） |
| `out/golden201/cpapp-menu.bin` | **`d5c6cd4983b197dfca0acde83839089dca1c6a21984a09441bebfb8029d91a5a`**（18,085,024 B） |
| `out/studio211/candidate-manifest.json` | `ab8a9417100d4ae2493585238793d5c507a7e3567eaadb2ec94c14d687e7a229`（50,455 B） |
| `out/golden201/candidate-manifest.json` | `63d3ebe7cc3f3ec7d8363b7156e669cd459b898dcf0da6e9bd56ca5affc38565`（50,446 B） |
| `out/*/uxc/string_english_func_j.uxc` | `fdee59ba797f764c75d4a98ef8113a12cc9a349bd2e6301c8ecbac883a82626d`（158,972 B） |
| `out/*/uxc/string_simplifiedchinese_func_j.uxc` | `39b844764f3feef2ad96f7d81e8283ba0ddf2b894551686e632bf981e663429f`（139,172 B） |
| `a7cr_live_cp.py` | `513cf6b2c9cd475fb37eafc181e21663fe9cad87337a2a79b48631c61ea2d9c7` |
| `a7cr_sc_common.py`（未改） | `0921e9b0ec3cf04c4dd7fe87f6b3c2f5076b210c10431340fc32a3e5eebf44dd` |
| `build_candidate.py` / `verify_candidate.py` | 见 `v3/live/SHA256SUMS`（36 条） |
| `anchors.json` | 见 `v3/live/SHA256SUMS` |
| `evidence/v3-prediction-table.json` | 见 `v3/live/SHA256SUMS` |
| live_code neutral / demo（1044 B） | `f7b7d7e5be69a1bf6a7321e369020d1dab946901cfeb4569cecb00554a70b7ef` / `49dcf691bc0f82ff14afa31a12287daf3d6a6e7831aacc2ce8d230d96106d864` |

`v3/live/SHA256SUMS`：36 条，`shasum -a 256 -c` 全 OK（2026-12-24 09:50 生成）。

### 2.2 driver / stage2（`v3/cp-driver/`、`v3/stage2/`）

| 文件 | sha256 |
|---|---|
| `v3/cp-driver/cp_only_driver.py` | **`5bcaff101e47c9d85ec24fe6d7135d05520a625ad69cf48bf8ad8d4daa0d7818`**（167,146 B） |
| `v3/cp-driver/build_cp_only.py` | `039feaf8715e71349ab1186c4d6a47ada3a93d499d632a4650366053da8a5295` |
| `v3/cp-driver/candidate_index.json` | `ac6e8027124ce5fea0510ae3a55df85495e1668c59bec1603533e755656bc509` |
| `v3/cp-driver/candidates/live_cp_v3/windows.json` | `572c7dcfe780433f09bc1885c1c7a4b275a9a6918ffb8dd3340a2f6aa6548385` |
| `v3/cp-driver/REPORT.md` / `README.md` | 见 `v3/cp-driver/SHA256SUMS` |
| **`v3/stage2/stage2_driver.py`** | **`3251ede39dd63997b6397d2f0574e3fe2b3883aca67da07b5c9bb1e39f4a6f9f`**（125,448 B） |
| `v3/stage2/stage2_abi.py` | `a85acee3044c167950ad72fd1fb5fb034904b90ae2366e8178ea53772c8cac97`（35,346 B） |
| `v3/stage2/stage2_manifest.json` | `974ffdd173481f4623ca082b07bffe5f2aa80322d86f9ee21c60f2b69aa76191`（`generated_utc=2026-12-24T01:52:00+00:00`） |
| `v3/stage2/derive_stage2.py` | `712a0f365230a60f390cdd1038126a3c3909cd421f428d06e1b3522569747728` |
| `v3/stage2/tools/verify_roundtrip.py` | `066b6ea02906e7d85a9f5ecc55b1b9ebe86033806bd3c332c6400e2972efef0a` |
| `v3/stage2/a7apwrite.so`（未改） | `8ee1254f59cd547d90589deb39d9ad9ccfc9df7be9bd6e1c84f8ccc1546b6415`（17,056 B） |
| `v3/stage2/a7remountprobe.so`（未改） | `92b5a6c4089bbe74cec2748a7a2a096fc6a413d242ac3246fe3e8d0bcf1fd63d`（9,560 B） |
| `v3/stage2/candidates/uxc_en.uxc` / `uxc_zh.uxc` | `fdee59ba…` / `39b84476…`（158,972 / 139,172 B） |
| `v3/stage2/stock/uxc_en.bin` / `uxc_zh.bin` | `9609ba79…` / `35f7f7ed…`（158,100 / 138,300 B） |

- `v3/cp-driver/SHA256SUMS`：20 条（`0f4e007b…`）；`v3/stage2/SHA256SUMS`：66 条（`d17b900f…`）；两者 `shasum -a 256 -c` 全 OK（由 task-88 生成）。
- 子目录文档 / 清单：cp-driver `REPORT.md` `0999d038…`、`README.md` `9969a6a4…`、`SHA256SUMS` `0f4e007b…`（20 条）；stage2 `REPORT.md` `895b1259…`、`README.md` `02b5890e…`、`RUNBOOK-STAGE2.md` `e16fe26e…`、`SHA256SUMS` `d17b900f…`（66 条）。
- manifest 自洽：`stage2_manifest.driver.sha256 = 3251ede3…`、`abi_sha256 = a85acee3…`。

### 2.3 已废 / 不要混用

| 产物 | Studio | golden | 说明 |
|---|---|---|---|
| **V2-B**（`round7/v2b`，`live_cp_v2b`） | `5822a911…` | `2ffa7bd2…` | 16 档 0.5 tint 阶梯；8=原厂直通；已上机并回滚；**已废** |
| V2-B UXC EN / ZH | `c810ec67…` / `611a4b73…` | 同左 | 158,964 / 139,180 B；**已废** |
| V2-B CP driver / stage2 driver | `fec1ff20…` / `9b058bc1…` | — | 只 pin V2-B；**不要用** |
| V2-A（`round7/v2`） | `319411a9…` | `f269fec7…` | 16 档 contrast/gamma 表；`BOOT_PROFILE_RAW=8`；**已废** |
| V2-A UXC | `42e73a39…` / `62942a0f…` | 同左 | 已废 |
| round7 P3a v2 | `66f3cf78…` | `dd11eb30…` | 旧 16 档；已废 |
| round7 P3a 初版 | `ecc968bf…` | `657062c4…` | 旧表符号反转；已废 |
| round2 state-reloc | `468a0b57…` | `222c78c9…` | 旧 gain 序 / 旧表；已废 |
| 旧 base / head | `76463424…` / `03ca086c…` | `7b8394be…` / `0821a643…` | legacy 布局；已废 |

**`round7/stage2-remount/`、`round7/v2b/` 的 driver / UXC / cpapp 全部不要用于本轮**（各自 pin 旧 sha）。
完整已废台账（含 round1 head、round2 live-ap UXC 等）：`v3/live/CANDIDATES.md`。

---

## 3. diff 几何

### 3.1 V3 相对各自 stock（Studio `7ae3e710…` / golden `21606032…`）

| 区域 | offset | 长度 | changed bytes |
|---|---:|---:|---:|
| 7 hook 字 | `0xBC5EA` / `0x4515A8` / `0x4516E2` / `0xAD975A` / `0xAD9808` / `0xAD9E60` / `0xADA6FA` | 各 4 | **25**（4+3+3+4+4+4+3） |
| cave | `0xB273E0` | 176 | 89 |
| live_code | `0xB274E0` | 1044 | 678 |
| live_state | `0x4800` | 64 | 0（stock-zero，未写） |
| **合计** | | | **792 B / 157 段** |

- **与 V2-B 相同**（同几何）；windows 仍 **10 / 1241 B**：`0xBC5EA`(4)、`0x4515A8`(4)、`0x4516E2`(4)、`0xAD975A`(4)、
  `0xAD9808`(4)、`0xAD9E60`(4)、`0xADA6FA`(4)、`0xB273E0`(176)、`0xB274E0`(1020)、`0xB278E3`(17)；
  request = 128 + 10×16 + 2×1241 = **2,770 B**。
- `patch_cp_live(cand, enabled=False) == stock`（revert 逐字节）✓；`inspect_cp_live`：flags `0xA1`、gain 128/128/128、gamma 0、
  identity、through=1、无 MAT2；state `temp_idx 4 / color_idx 7 / display 8 / 固件默认 / dirty 0`。

### 3.2 V3 vs V2-B（cpapp：16 B / 15 段；UXC：2 条文案）

- **cpapp 字节差 = 16 B / 15 段**，全部在 16 档 lookup 表（`0xB27750..0xB278D9`、live_code 内）；
  **机器码 / cave / hook / state 0 差异**；boot cfg 仍 neutral；`live_code` 只因此 16 B 换 sha（`2ee6ef3c…`→`f7b7d7e5…`）。
  10 个 tint 行的 gain 字节变：**d1–d5、d11–d15**；d0/d6/d7/d8/d9/d10 行字节相同（d0/d8 是语义换位，字节本就相同）。
- **UXC 改 2 条**：`0x02008778`（mode 8 原厂 → **模式0为原厂直通**；EN `profile 0 is stock`）、
  `0x02008790`（V3 阶梯：0原厂直通 / 8固件默认 / G+6..G+0.5 / M+0.5..M+6）；其余 21 条文案不变（但 23 条全部重追加）。
  - 几何：2 个前缀编辑窗 **46 B**（offset 3836 ×42 + offset 3886 ×4）+ 1 个 append **872 B**（EN @158,100 / ZH @138,300）。
  - 大小：EN 158,100 → **158,972 B**（+872；V2-B 158,964，+8）；ZH 138,300 → **139,172 B**（+872；V2-B 139,180，−8）。
  - `invert_uxc` 精确还原 stock；`relabel_uxc` 仍「追加 + 改索引」。
- 旧 V2-B 的 16 档表 / UXC / manifest / driver 全部作废（见 §2.3）。

---

## 4. 测试与证据（全部离线）

| 套件 | 结果 | 证据 |
|---|---|---|
| `v3/live/run_tests.py` | **65/65 OK**（anchors 11 + live_engine 22 + tables 17 + contract 15） | `v3/live/evidence/test-results.txt` |
| `verify_candidate --dir out/studio211 --rebuild` | **47 checks / 0 failed** ×2（不带 rebuild 43） | `v3/live/evidence/verify-studio211-run{1,2}.txt` |
| `verify_candidate --dir out/golden201 --rebuild` | **47 checks / 0 failed** ×2 | `v3/live/evidence/verify-golden201-run{1,2}.txt` |
| manifest checks | **30/30 true** | `v3/live/out/studio211/candidate-manifest.json` → `checks` |
| `build_candidate.py --variant both` | 重算 sha 与 §2.1 一致 | `v3/live/evidence/build-output.txt` |
| `evidence/build_evidence.py` | 3 boot × 7 temp × 16 = 336 config；全 through=1 / 无 MAT2 / identity / gain∈[32,240]；state0 / 预测表 / vs V2-B | `round7-facts.json`, `full-table-7x16.json`, `v3-prediction-table.json` |
| `v3/cp-driver/cp_only_driver.py selftest` | **113/113 PASS** | `v3/cp-driver/evidence/selftest.txt` |
| `v3/cp-driver/run_tests.py` | unittest **42/42** + mock-session **41/41** → **RESULT: PASS** | `v3/cp-driver/evidence/run-tests.txt` |
| `cp_only_driver.py check`（candidate / name / windows） | 全 PASS：`windows=10 bytes=1241 diff_runs=157 diff_bytes=792` | `v3/cp-driver/evidence/check-*.txt` |
| `v3/stage2/tests/run_tests.py` | **10/10 步 PASS** | `v3/stage2/evidence/run_tests.txt` |
| `v3/stage2` 其它 | selftest 96/96、check 48/48、host_test 50/50、worker host-shim 183/183、probe 34/34、driver mock 92/92、ELF 57/57、roundtrip 70/70 | `v3/stage2/evidence/*` |
| `v3/*/SHA256SUMS` | `live` 36、`cp-driver` 20、`stage2` 66 条：`shasum -a 256 -c` 全 OK | 各目录 `SHA256SUMS` |
| 全量 `v3/SHA256SUMS` | **已重建：162 条，`shasum -c` 全 OK**（覆盖除 `out/` 外全部文件，含 `verify/`）| 见 §5.4 |

**V3 新增/更新的断言（摘要）**：
- `COLOR_PROFILES[0] == {}` 且 absolute；`COLOR_PROFILES[8] == 'BOOT_DEFAULT'`；`BOOT_PROFILE_RAW == 7`；
- zero state → `(temp 4, color_idx 7, display 8, Firmware Default / 固件默认)`；
- `compute_active_config(boot, 4, 7) == encode_boot_config(boot)`（3/3，d8=BOOT_DEFAULT）；
  `compute_active_config(boot, 4, 15) == encode_boot_config(None)`（3/3，d0=absolute neutral）；
- neutral boot 16 行精确 gain 表（§1.1）；全 336 行 through=1 / 无 MAT2 / identity / gain∈[32,240]；
- 全 boot × temp：1–7 的 G 占比 > d8、9–15 < d8；`tint_gm` 精确 −6…+6；
- UXC 新 sha/size/文案（mode 0 stock；无「G+3.5」「M+3.5」「固件预设」「Firmware Preset」旧映射词）；
- `revert == stock`；`candidate_differs_from_previous_v2b`；manifest 记录 V2-B 已废 sha；
- stage2：UXC size 158,972/139,172；EN `after_bytes=918`、`i_blocks 314`（+2）；ZH `i_blocks 274`；`apply/rollback/zero/reverse` 往返 70/70。

**真机（2026-12-24 最终状态）**：CP V3 write → 冷启 → verify PASS；AP V3 install → 冷启 → verify PASS；**菜单拍照测试按机主指示跳过**（无照片、无 `measure_plate` 实测）；**回滚未执行**（`rollback=null`，机主自行执行）。独立验收已完成（`verify/`，`v3-verifier`，206 checks）。

---

## 5. 风险 / 边界（如实）

### 5.1 V3 已上机（最终状态：CP + AP write/verify PASS；菜单拍照跳过；未回滚）
- 2026-12-24 真机运行：**CP V3 write**（02:33:13–02:33:42 UTC，10 窗 / 1241 B，after `7e6b3763…`）→ WBI drop → 冷启 #1 → **CP verify PASS**（02:36:08–02:36:32 UTC，readback `7e6b3763…`）→ **AP V3 install**（02:37:50–02:39:02 UTC；appFw `262977cd…` + UXC `fdee59ba…` / `39b84476…`）→ WBI drop → 冷启 #2 → **AP verify PASS**（02:48:52–02:49:46 UTC；三件 = candidate）。
- 证据：`cp-driver/out/v3-cponly-run1/`（`cponly-write.json`、`cponly-verify.json`、`cponly-result.json`：`verdict=PASS`、`final_state=candidate`、`rollback=null`）；`stage2/out/v3-ap-install-1/`（`s2-write.json`、`s2-verify.json`、`s2-result.json`：`PASS/candidate`、`rollback=null`）；`ACCEPTANCE.md`（时间线）。
- **未做**：菜单拍照测试（机主指示跳过 → 无照片、无 `measure_plate` 量化、无逐档肉眼结论；**不声称菜单测试 PASS**；tint 阶梯幅度未做真机量化）；**回滚未执行**（`rollback=null`；步骤见 `RUNBOOK.md` §3.9–3.14，机主自行执行）；EVF / HDMI / 录制未验证；无仪器测色。

### 5.2 写入前相机状态 = CP + AP 均 stock（本轮 RUNBOOK 起点；写入后 = V3 candidate）
> **最终状态（2026-12-24）**：写入后设备 = **V3 candidate、未回滚**（CP `7e6b3763…`、appFw `262977cd…`、UXC `fdee59ba…` / `39b84476…`；`cponly-result.json` = `PASS / final_state=candidate / rollback=null`；`s2-result.json` = `PASS / final_state=candidate / rollback=null`）。下文是**写入前的起点**（stock），保留作历史。
- **CP**：`v2b/cp-driver/out/v2b-cponly-run1/cponly-result.json` = `verdict=ROLLED_BACK / final_state=stock / verified_state=stock`
  （`cponly-rollback-verify.json` readback `7ae3e710…`）。
- **AP**：`v2b/stage2/out/v2b-ap-install-1/s2-rollback-verify.json` = PASS（`expected_state=stock`，三件 `equal_expected=true`：
  appFw `10eee311…`、UXC EN `9609ba79…`、UXC ZH `35f7f7ed…`；27 窗/226,492,416 B）；`s2-rollback-wbi-drop.json` PASS
  （`before_mode 2 → after_mode 0`）；`AP-ROLLBACK-INCIDENT.md` 记录 09:22–09:35 恢复过程。
- ⚠️ **该 v2b AP out 的 `s2-result.json` 聚合仍为 `FAIL / rollback:worker_result_not_ok`**：这是 09:23 wbi-drop 超时 + 09:25 重跑 rollback
  被 `BEFORE_SHA` 拒（0 写入）留下的**账面假象**，**不是实际状态**（见 `AP-ROLLBACK-INCIDENT.md` 与 `s2-rollback-verify.json`）。
  **不要**据此重跑 v2b rollback；本轮用新 out（`v3/...`），不从 v2b out 继续。
- 若你不能确认 AP+CP stock → **停手，回 lead**（`RUNBOOK.md` 开头）。

### 5.3 其它
- **d0 ≡ d8（neutral boot）**：别把「0 与 8 一样」当失败；判读看 1–7/9–15。
- （构建时风险提示，**最终菜单测试已跳过、未实测**）**stored setting 残留**：V2-B 菜单测试最后停在 d15（raw 0，无复位记录）→ 装 V3 AP 后冷启，AP helper 重发 stored → 预期 **V3 display 15 = M+6**（整屏偏品）；`RUNBOOK.md` §3.7 先把 `色彩模式` 设 8、`色温` 标准；**菜单数字 8 = 内部 raw 7**（`display = 15 − raw`）。
- **数值幅度**：V3 d1/d15 与 V2-B 相比大近一倍；原计划实测有 ±1–2% 拍照噪声，d7/d9 只有 ~0.8% → 两端为主判据。**V3 未做菜单测量，以上为离线预测口径**。
- **UXC 大小变了**（+872 B）→ stage2 重算；不要拿 v2b 的 stage2 driver / UXC 混用。
- `measure_plate.py` 的 docstring 已改 V3（测量代码未变）→ 判读用 `EXPECTED-TABLE.md` / `RUNBOOK.md` §4。
- 旧 `v2b/out/v2b-menu-test-1/` 照片是**滑块页**（不是主菜单大灰板），且脚本硬编码 V2-B 映射 → **不要直接用于 V3**（`RUNBOOK.md` §4 注）。

### 5.4 文档级遗留 — 已由 lead 处置
1. **`v3/SHA256SUMS`**：已重建为 162 条（`shasum -a 256 -c` 全 OK；覆盖除 `out/` 外全部文件，含 `verify/`）。
2. **`v3/measure_plate.py`**：docstring 已改 V3（测量代码未变）。
3. **独立验收**：已完成 — `verify/VERIFY-REPORT.md`（`PASS_WITH_REQUIRED_FIXES` → 文档同步后复算 206/206）。
4. `v3/live/REPORT.md` §4 写「V3 只改 profile 表字节，不越界」；`v3/cp-driver/REPORT.md` 一致。本报告复核了
   `shasum`（§2）、`candidate_manifest.changed_bytes_total=792`、`candidate_index.window_count=10 / window_bytes=1241`、`--rebuild` 日志（47/47）、
   `round7-facts.json` 的 `vs_v2b.diff_bytes=16` 与 `length` 断言——均一致。

---

## 6. 复现（完整绝对路径）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/live"
/usr/local/bin/python3 build_candidate.py --variant both
/usr/local/bin/python3 run_tests.py
/usr/local/bin/python3 verify_candidate.py --dir out/studio211 --rebuild
/usr/local/bin/python3 verify_candidate.py --dir out/golden201 --rebuild
/usr/local/bin/python3 evidence/build_evidence.py
shasum -a 256 -c SHA256SUMS

cd "../cp-driver"
/usr/local/bin/python3 build_cp_only.py
/usr/local/bin/python3 cp_only_driver.py selftest
/usr/local/bin/python3 cp_only_driver.py check \
    --candidate "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/live/out/studio211/cpapp-menu.bin"
/usr/local/bin/python3 run_tests.py
shasum -a 256 -c SHA256SUMS

cd "../stage2"
/usr/local/bin/python3 stage2_driver.py check
/usr/local/bin/python3 stage2_driver.py selftest
/usr/local/bin/python3 tests/run_tests.py
shasum -a 256 -c SHA256SUMS
```

> ⚠️ `build_candidate.py` / `build_cp_only.py` / `derive_stage2.py` 会重写 out / manifest / windows / evidence；
> 若重跑，必须成套重跑并重生成对应 `SHA256SUMS`。**不要只改一半**。`v3/live/evidence/build_evidence.py` 会重写 `round7-facts.json` 等。
> 本报告台账 = 2026-12-24 定稿值。

---

## 7. 文件索引（`round7/v3/`）

```
round7/v3/
├── README.md                ← 索引 + V3 vs V2-B 一页 + sha 速查（本 task）
├── REPORT.md                ← 本文件（本 task）
├── RUNBOOK.md               ← 真机执行（本 task）
├── EXPECTED-TABLE.md        ← 16 档预测表（本 task）
├── OUT-INDEX.md             ← 真机 out / 照片 / 状态证据索引（本 task）
├── measure_plate.py         ← 大灰板测量（docstring 已改 V3）
├── SHA256SUMS               ← 162 条（已重建；排除 out/；含 verify）
├── live/                    ← V3 live（REPORT / CANDIDATES / out / evidence / tests / SHA256SUMS）
├── cp-driver/               ← V3 CP write driver（REPORT / candidate_index / candidates/live_cp_v3 / evidence / SHA256SUMS）
└── stage2/                  ← V3 AP write driver（REPORT / RUNBOOK-STAGE2 / manifest / windows / evidence / SHA256SUMS）
```

> **包内差异**：本包未收 `OUT-INDEX.md`（已被 `README.md` + `ACCEPTANCE.md` 取代）、未收子目录 `SHA256SUMS`、未收 `stage2/build` / `golden201` / `verify/evidence`；
> 包内顶层 `SHA256SUMS` 为按包布局重建的 **157 条**（覆盖除自身外全部文件），包内目录见 `README.md` §4–§5。

真机 out 目录（2026-12-24 已产生）：
`v3/cp-driver/out/v3-cponly-run1/`（9 文件；write/verify PASS；`rollback=null`）、`v3/stage2/out/v3-ap-install-1/`（16 文件；install/verify PASS；`rollback=null`）；`v3/out/v3-menu-test-1/` 只有 `README.md`（菜单测试按机主指示跳过，**无照片**）。

---

## 8. 给 lead 的要点

1. **新 sha**：studio **`7e6b3763…e9e7`**；golden **`d5c6cd49…1a5a`**；UXC EN **`fdee59ba…626d`**（158,972 B）/ ZH **`39b84476…429f`**（139,172 B）；
   manifest `ab8a9417…` / `63d3ebe7…`；CP driver `5bcaff10…`；stage2 driver `3251ede3…`；stage2 manifest `974ffdd1…`。
2. **语义**：0 原厂直通 `{}` / 8 固件默认 `BOOT_DEFAULT`；默认仍 8（`BOOT_PROFILE_RAW=7`）；1–7 G+6..G+0.5、9–15 M+0.5..M+6；
   **neutral boot 下 d0≡d8**（都是中性；别误判）。
3. **V3 vs V2-B**：cpapp 16 B / 15 段（全 lookup 表 d1–d5、d11–d15）；UXC 2 条文案；其他同；旧 V2-B 全废。
4. **起点（写入前）**：AP+CP stock（CP ROLLED_BACK；AP rbv PASS；旧 v2b `s2-result.json` FAIL 是事故账面残留）；`RUNBOOK.md` 从 CP V3 write 开始。**最终**：V3 candidate、未回滚。
5. **状态（最终）**：① 真机 CP write → 冷启 → verify PASS、AP install → 冷启 → verify PASS（2026-12-24；`ACCEPTANCE.md`）；菜单拍照测试按机主指示跳过（无照片）；验收完成；设备 = V3 candidate、未回滚；② 独立验收已完成（`verify/VERIFY-REPORT.md`，206/206）；③ 包内 `SHA256SUMS` 已按包布局重建（见 `README.md` §5）；④ `measure_plate.py` docstring 已改 V3。
