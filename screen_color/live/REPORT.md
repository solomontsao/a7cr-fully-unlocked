# Round7 V3 — A7CR CP live 引擎（V3 16 档 tint 表）报告

> task-87 · R7-V3A · `v3-live-builder` · 2026-12-24 · **只写 `work/screencolor-port/round7/v3/live/`**
> **全离线**：未连相机、未写设备、未改 delivery；未改 `round7/v2b`、`round7/v3/cp-driver`、`round7/v3/stage2`。
> 起点：`round7/v2b/live/` 的源码副本（`v3/live/` 由 lead 复制），按机主 2026-12-24 的 **V3 16 档表**重签。
> 依据：task-87 / R7-V3A。

---

## 0. TL;DR

| 项 | 结果 |
|---|---|
| **Studio 2.11 `cpapp-menu.bin`** | **`7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7`**（18,085,024 B；**792 B / 157 段**） |
| **2.01 golden `cpapp-menu.bin`** | **`d5c6cd4983b197dfca0acde83839089dca1c6a21984a09441bebfb8029d91a5a`**（792 B / 157 段） |
| **UXC EN** `string_english_func_j.uxc` | **`fdee59ba797f764c75d4a98ef8113a12cc9a349bd2e6301c8ecbac883a82626d`**（**158,972 B**；stock 158,100） |
| **UXC ZH** `string_simplifiedchinese_func_j.uxc` | **`39b844764f3feef2ad96f7d81e8283ba0ddf2b894551686e632bf981e663429f`**（**139,172 B**；stock 138,300） |
| `out/studio211/candidate-manifest.json` | `ab8a9417100d4ae2493585238793d5c507a7e3567eaadb2ec94c14d687e7a229` |
| `out/golden201/candidate-manifest.json` | `63d3ebe7cc3f3ec7d8363b7156e669cd459b898dcf0da6e9bd56ca5affc38565` |
| live_code neutral / demo | `f7b7d7e5be69a1bf6a7321e369020d1dab946901cfeb4569cecb00554a70b7ef` / `49dcf691bc0f82ff14afa31a12287daf3d6a6e7831aacc2ce8d230d96106d864`（1044 B） |
| **`BOOT_PROFILE_RAW`** | **7（未改）**（`BOOT_TEMP_RAW` 4）→ state=0 → `color_idx 7` → **display 8 = 固件默认（BOOT_DEFAULT）** |
| **默认 display** | **8 = 固件默认**（= cave 里安装的 boot 预设；默认 boot 为 neutral → 即原厂观感） |
| **0 档** | **原厂直通**：absolute `{}`（gain 128/128/128、gamma 0、through=1） |
| appFw | **不变**：studio `262977cd…` / golden `205b1297…`（本轮只改 CP + 2 个 UXC） |
| 测试 | **65/65 OK**（anchors 11 + live_engine 22 + tables 17 + round7_contract 15） |
| 候选校验 | `verify_candidate.py --rebuild`：**47 checks / 0 failed** ×2 variant ×2 次（不带 `--rebuild`：43 checks） |
| 全表不变量 | 3 boot × 7×16 = **336/336**：through=1、无 MAT2、identity、gain∈[32,240]；`compute_active_config(boot,4,7)==boot` 3/3；`compute_active_config(boot,4,15)==encode_boot_config(None)` 3/3 |
| **V3 vs V2-B** | **仅 16 B 不同**，全在 16 档 lookup 表的 10 个 tint 行（d1–d5、d11–d15）；machine code / cave / hook / state **0 差异**；UXC 2 条文案改（23 条重追加），EN +8 B / ZH −8 B |
| 真机 | **未执行**（离线产物；V3 真机 runbook/stage2/cp-driver 见 `../../v3/RUNBOOK.md`、`v3/cp-driver/`、`v3/stage2/`） |

---

## 1. 改动清单（相对 `v2b/live`）

### 1.1 `a7cr_live_cp.py`

| 位置 | 改动 |
|---|---|
| `COLOR_PROFILES` | 16 行全部换成 **V3 表**（见 §2）：**display 0 = absolute `{}` 原厂直通**；1–7 = G+6..G+0.5（`tint_gm` −6..−0.5）；**display 8 = `BOOT_DEFAULT` 固件默认**；9–15 = M+0.5..M+6（`tint_gm` +0.5..+6） |
| 名字（zh/en） | 0 = `原厂直通` / `Stock Neutral`；8 = `固件默认` / `Firmware Default`；1–7 = `偏绿 G+6` … `偏绿 G+0.5` / `Tint Green G+6` … `Tint Green G+0.5`；9–15 = `偏品 M+0.5` … `偏品 M+6` / `Tint Magenta M+0.5` … `Tint Magenta M+6` |
| `BOOT_PROFILE_RAW` | **保持 7**（未改；`BOOT_TEMP_RAW = 4` 未改）→ `display = 15 − color_idx` → 7 → **display 8 = 固件默认** |
| UXC 文案 | **2 条相对 V2-B 改**：`0x02008778`「模式8为原厂」→「**模式0为原厂直通**」（EN profile 0 is stock）；`0x02008790` → V3 阶梯描述（0 原厂直通 / 8 固件默认 / 1-7 偏绿 G+6..G+0.5 / 9-15 偏品 M+0.5..M+6）。`0x02008777` 及其余 20 条沿用 V2-B（检查无旧映射残留：`G+3.5` / `M+3.5` / `固件预设` / `Firmware Preset` 均不在 labels 中） |
| 注释/docstring | V2-B → V3；`display 0 = stock`、`display 8 = firmware default`、`BOOT_PROFILE_RAW=7` 语义 |
| 机器码 | **0 B 变化**（boot cfg 仍 neutral、`BOOT_PROFILE_RAW` 仍 7）。hook / cave / 结构 / state 地址 / `TEMP_STEPS` / `compute_active_config` 算法全部未改；只有 `encode_lookup_tables` 的 16 档 profile 表随表变 |

`a7cr_sc_common.py` 未改（round5 配置层/数学层原样）。

### 1.2 UXC 文案（相对 V2-B：2 条内容变；23 条全部重追加）

| ID | ZH（V3） | EN（V3） |
|---|---|---|
| `0x02008778` | 屏幕朗读保持关闭。用“色温”和“色彩模式”调节LCD；标准色温加**模式0为原厂直通**。 | Screen Reader stays Off. Standard color temp with **profile 0** is stock. |
| `0x02008790` | 0原厂直通 / 8固件默认 / 1-7偏绿：G+6、G+5、G+4、G+3、G+2、G+1、G+0.5 / 9-15偏品：M+0.5、M+1、M+2、M+3、M+4、M+5、M+6 | 0 Stock Neutral / 8 Firmware Default / 1-7 Green: G+6, G+5, G+4, G+3, G+2, G+1, G+0.5 / 9-15 Magenta: M+0.5, M+1, M+2, M+3, M+4, M+5, M+6 |

`relabel_uxc` 仍「追加 + 改索引」→ `invert_uxc` 精确还原 stock。
EN 158,100→**158,972**（+872 B）；ZH 138,300→**139,172**（+872 B）。两份 UXC 的改动几何相同：
**2 个前缀编辑窗（共 46 B：offset 3836 ×42 + offset 3886 ×4）+ 1 个 tail append（872 B @ 158,100 EN / @ 138,300 ZH）**。

### 1.3 `build_candidate.py` / `verify_candidate.py` / `anchors.json` / tests

- `build_candidate.py`：manifest `round7_policy` 改 V3（`variant: V3`、`default_display: 8`、`profile0` = `{}`、`profile8` = `BOOT_DEFAULT`、`tint_ladder` V3 描述）；
  `output.previous_v2b_candidate_sha256` + `superseded.v2b_cpapp_sha256` / `v2b_uxc_sha256`；`previous_candidate_sha256`（UXC）改为 V2-B sha；
  V2-A UXC sha 保留为历史 `UXC_V2A_SHA`；新 check：`candidate_differs_from_previous_v2b`、`uxc_new_sha_differs_from_previous_v2b`、
  `candidate_state_zero_display_8_firmware_default`。manifest checks **28 → 30**。`round7_policy.table` 明确 V3。`generator.script` = `round7/v3/live/build_candidate.py`。
- `verify_candidate.py`：**47 checks**（带 `--rebuild`；原 44）——新增 `round7 policy is V3...`、`candidate differs from previous V2-B candidate`、
  `state display 8 label is Firmware Default / 固件默认`；16 档断言改 V3（0 原厂直通 / 8 BOOT_DEFAULT / 1–7 G+6..G+0.5 / 9–15 M+0.5..M+6 / 新 neutral gain 表）；
  UXC sha 常数改 V3。`--rebuild` 重跑 `build_candidate` 两次均同 sha。
- `anchors.json`：`layout.live_code.sha256_neutral/sha256_demo` 新值；`round7_policy` 改 V3（其余 anchor 值未动）。
- `tests/`：`_helpers.py` 新 candidate/UXC shas + V2-B 旧值常量；`test_live_engine.py` 的 state/IPC/gain 期望按 V3（display 0 = stock，display 8 = DEMO boot）；`test_tables.py` / `test_round7_contract.py` 按 V3 重写；`test_anchors.py` 未改（由 anchors 新值驱动，仍 11/11）。
- `evidence/` 全部重生成（§5）；`README.md` / `CANDIDATES.md` / 本文件重写。

---

## 2. V3 16 档表（display → cfg → neutral boot 实得 gain / Δ）

`tint_gm` 负 = 偏绿 G，正 = 偏品 M。1–7 / 9–15 以 **boot 预设**为底（相对）；**display 0 = absolute `{}`**、
**display 8 = `BOOT_DEFAULT`** 是绝对行。下表为 **neutral boot（默认 config：gain 128/128/128、gamma 0、temp 标准）** 下
temp 4 的实得值（`profile_rows` / `evidence/v3-prediction-table.json` 可复算）：

- `ΔR/ΔG/ΔB` = 该通道 gain 相对 128 的偏差（`gain/128−1`）；
- `R/G ×d8`、`B/G ×d8` = 相对 display 8 的色度比；`Y ×d8` = Rec.709 luma 比（同 `measure_plate.py`：0.2126R+0.7152G+0.0722B）。

| display | 中文 / EN | cfg | gain (R,G,B) | ΔR/ΔG/ΔB | R/G ×d8 | B/G ×d8 | Y ×d8 |
|---:|---|---|---|---:|---:|---:|---:|
| **0** | **原厂直通 / Stock Neutral** | `{}` absolute | (128,128,128) | +0.0% / +0.0% / +0.0% | 1.0000 | 1.0000 | 1.0000 |
| 1 | 偏绿 G+6 / Tint Green G+6 | `{"tint_gm": -6.0}` | (117,128,119) | −8.6% / +0.0% / −7.0% | **0.9141** | **0.9297** | 0.9767 |
| 2 | 偏绿 G+5 / Tint Green G+5 | `{"tint_gm": -5.0}` | (119,128,120) | −7.0% / +0.0% / −6.2% | 0.9297 | 0.9375 | 0.9805 |
| 3 | 偏绿 G+4 / Tint Green G+4 | `{"tint_gm": -4.0}` | (121,128,122) | −5.5% / +0.0% / −4.7% | 0.9453 | 0.9531 | 0.9850 |
| 4 | 偏绿 G+3 / Tint Green G+3 | `{"tint_gm": -3.0}` | (123,128,123) | −3.9% / +0.0% / −3.9% | 0.9609 | 0.9609 | 0.9889 |
| 5 | 偏绿 G+2 / Tint Green G+2 | `{"tint_gm": -2.0}` | (124,128,125) | −3.1% / +0.0% / −2.3% | 0.9688 | 0.9766 | 0.9917 |
| 6 | 偏绿 G+1 / Tint Green G+1 | `{"tint_gm": -1.0}` | (126,128,126) | −1.6% / +0.0% / −1.6% | 0.9844 | 0.9844 | 0.9955 |
| 7 | 偏绿 G+0.5 / Tint Green G+0.5 | `{"tint_gm": -0.5}` | (127,128,127) | −0.8% / +0.0% / −0.8% | 0.9922 | 0.9922 | 0.9978 |
| **8** | **固件默认 / Firmware Default** | `BOOT_DEFAULT` | (128,128,128) | +0.0% / +0.0% / +0.0% | 1.0000 | 1.0000 | 1.0000 |
| 9 | 偏品 M+0.5 / Tint Magenta M+0.5 | `{"tint_gm": 0.5}` | (128,127,128) | +0.0% / −0.8% / +0.0% | 1.0079 | 1.0079 | 0.9944 |
| 10 | 偏品 M+1 / Tint Magenta M+1 | `{"tint_gm": 1.0}` | (128,126,128) | +0.0% / −1.6% / +0.0% | 1.0159 | 1.0159 | 0.9888 |
| 11 | 偏品 M+2 / Tint Magenta M+2 | `{"tint_gm": 2.0}` | (128,124,128) | +0.0% / −3.1% / +0.0% | 1.0323 | 1.0323 | 0.9777 |
| 12 | 偏品 M+3 / Tint Magenta M+3 | `{"tint_gm": 3.0}` | (128,123,127) | +0.0% / −3.9% / −0.8% | 1.0407 | 1.0325 | 0.9715 |
| 13 | 偏品 M+4 / Tint Magenta M+4 | `{"tint_gm": 4.0}` | (128,121,127) | +0.0% / −5.5% / −0.8% | 1.0579 | 1.0496 | 0.9603 |
| 14 | 偏品 M+5 / Tint Magenta M+5 | `{"tint_gm": 5.0}` | (128,119,127) | +0.0% / −7.0% / −0.8% | 1.0756 | 1.0672 | 0.9491 |
| 15 | 偏品 M+6 / Tint Magenta M+6 | `{"tint_gm": 6.0}` | (128,118,127) | +0.0% / −7.8% / −0.8% | **1.0847** | **1.0763** | 0.9436 |

**读表要点**：

1. **display 0 与 display 8 在默认 neutral boot 下数值完全相同**（都是 128/128/128、through=1、gamma 0）。
   这是 V3 的定义使然：0 是 absolute stock、8 是 BOOT_DEFAULT；默认 boot 恰是 neutral → 两者同观感。
   **语义差别只在非 neutral boot 时可见**（display 8 跟随 boot 预设；display 0 永远 stock neutral）。
   因此不能用「0 与 8 相同」判「表没生效」；判据看 1–7 / 9–15 与 0/8 的差异。
2. **单调严格**：green 端 R/B 随档位下降（d1 R 117 → d7 127），G 保持 128；magenta 端 G 下降（d9 127 → d15 118），
   R 保持 128（B 在 d12 起小幅降到 127）。R/G ×d8：**0.9141 → 0.9922 < 1.0000 < 1.0079 → 1.0847**；B/G 同向（0.9297 → 1.0763）。
3. **幅度比 V2-B 大近一倍**：V2-B 最大 d15 R/G 1.049；V3 最大 d15 **1.0847**（G −7.8%）、d1 **0.9141**（R −8.6%、B −7.0%）。
   照片量化判读时应按上表（如 d1 ≤0.93、d15 ≥1.06 视为幅度符合）。
4. **无 8-bit 量化重复**：V3 的 16 行在 neutral boot 下两两不同（仅 0 与 8 因上述语义/默认 boot 相同）；d9→d15 的 G 每档都严格下降。
5. 全 336 行（3 boot × 7 temp × 16 profile）：gain 都在 **32..240**（无 clamp；`gains_in_range: 336/336`）、identity、through=1、无 MAT2。
   `tint_gm ±6` 在 `WB_LIMIT=10` 内（`a7cr_sc_common` 未改）。
6. 目标屏幕预测（相对 d8）：d1 R/G ×0.914、B/G ×0.930、Y ×0.977；d4 ×0.961/×0.961/×0.989；d7 ×0.992；
   d9 ×1.008；d12 ×1.041/×1.033/×0.972；d15 ×1.085/×1.076/×0.944（亮度只作参考，判读用 R/G、B/G）。

---

## 3. 新 sha 台账

| 文件 | sha256 |
|---|---|
| `out/studio211/cpapp-menu.bin` | **`7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7`** |
| `out/golden201/cpapp-menu.bin` | **`d5c6cd4983b197dfca0acde83839089dca1c6a21984a09441bebfb8029d91a5a`** |
| `out/studio211/candidate-manifest.json` | `ab8a9417100d4ae2493585238793d5c507a7e3567eaadb2ec94c14d687e7a229`（50,455 B） |
| `out/golden201/candidate-manifest.json` | `63d3ebe7cc3f3ec7d8363b7156e669cd459b898dcf0da6e9bd56ca5affc38565`（50,446 B） |
| `out/studio211/uxc/string_english_func_j.uxc` | `fdee59ba797f764c75d4a98ef8113a12cc9a349bd2e6301c8ecbac883a82626d`（158,972 B） |
| `out/studio211/uxc/string_simplifiedchinese_func_j.uxc` | `39b844764f3feef2ad96f7d81e8283ba0ddf2b894551686e632bf981e663429f`（139,172 B） |
| `out/golden201/uxc/*.uxc` | 同 EN/ZH 两个 sha（两镜像 stock UXC 字节相同） |
| live_code neutral / demo | `f7b7d7e5…70b7ef` / `49dcf691…06d864`（1044 B，两 variant 同） |
| `a7cr_live_cp.py` / `build_candidate.py` / `verify_candidate.py` | 见 `SHA256SUMS` |
| 旧（V2-B，已废） | studio `5822a911…` / golden `2ffa7bd2…`；UXC `c810ec67…` / `611a4b73…` |

---

## 4. diff 几何 / 窗口

相对各自 stock（Studio `7ae3e710…` / golden `21606032…`）：

| 区域 | offset | 长度 | changed bytes |
|---|---:|---:|---:|
| 7 hook 字 | 0xBC5EA / 0x4515A8 / 0x4516E2 / 0xAD975A / 0xAD9808 / 0xAD9E60 / 0xADA6FA | 各 4 | **25**（3+4+4+4+3+4+3） |
| cave | 0xB273E0 | 176 | 89 |
| live_code | 0xB274E0 | 1044 | 678 |
| live_state | 0x4800 | 64 | 0（stock-zero，未写） |
| **合计** | | | **792 B / 157 段** |

- **窗口**：`v3/cp-driver/candidate_index.json`（`live_cp_v3`，已由 v3-driver-builder 重钉）给出 **10 request windows / 1241 B**
  （7×4 hook + 176 cave + 1020+17 live_code），与 V2-B 相同（V3 只改 profile 表字节，不越界）。`diff_span_count = 157`、`changed_bytes = 792`。
- **V3 vs V2-B**（`evidence/round7-facts.json` → `vs_v2b`）：**16 B 不同**，全部在 live_code 的 16 档 lookup 表（`profile_table_diff_bytes: 16`，
  `machine_code_diff_before_profile_table: 0`）；cave/hook/state 字节完全相同；仅 d1–d5、d11–d15 的 gain 字节变（见 §2）；
  由于默认 boot 是 neutral，d0 / d8 两行的字节**恰好相同**（都是 0xA1 + 128/128/128 + gamma 0），语义由 manifest 的 `profile_table` / `round7_policy` 记录。
- **UXC vs V2-B**：EN 158,964→158,972（+8 B）、ZH 139,180→139,172（−8 B）；仅 0x02008778 / 0x02008790 文案变；23 条全部重追加。
- `patch_cp_live(cand, enabled=False) == stock`（revert 逐字节）✓；`inspect_cp_live`：flags 0xA1（through=1、无 MAT2）、gain 128/128/128、gamma 0、
  identity、state `temp_idx 4 / color_idx 7 / display 8 / 固件默认 / dirty 0`。

---

## 5. 测试与证据

| 套件 | 结果 | 证据 |
|---|---|---|
| `run_tests.py` | **65/65 OK**（anchors 11 + live_engine 22 + tables 17 + contract 15） | `evidence/test-results.txt` |
| `verify_candidate.py --dir out/studio211 --rebuild` | **47 checks / 0 failed** ×2 | `evidence/verify-studio211-run{1,2}.txt` |
| `verify_candidate.py --dir out/golden201 --rebuild` | **47 checks / 0 failed** ×2 | `evidence/verify-golden201-run{1,2}.txt` |
| `build_candidate.py --variant both` | 重算 sha 与 §3 一致 | `evidence/build-output.txt` |
| `evidence/build_evidence.py` | 336 config / 3 boot / state0 / 七×十六全表 / 预测表 / vs V2-B | `evidence/round7-facts.json`, `evidence/full-table-7x16.json`, `evidence/v3-prediction-table.json`, `evidence/build-evidence-output.txt` |
| legacy 扫描 | 5 个旧 gain-order token 0 命中；0 sat/hue key；V2-B/V2-A 旧文案不在 labels | `evidence/grep-legacy.txt` |
| appFw 未变 | studio `262977cd…` / golden `205b1297…`（仅记录，未重建） | `evidence/appfw-unchanged.txt` |

**V3 新增/更新的断言**：`COLOR_PROFILES[0] == {}` 且 absolute；`COLOR_PROFILES[8] == 'BOOT_DEFAULT'`；`BOOT_PROFILE_RAW == 7`；
zero state → `(temp 4, color_idx 7, display 8, Firmware Default / 固件默认)`；`compute_active_config(boot,4,7) == boot`；
`compute_active_config(boot,4,15) == encode_boot_config(None)`；neutral gain 表精确（§2）；全 16 行 gamma 0 / 无 MAT2 / identity / through=1；
全 boot × temp 下 1–7 的 G 占比 > display 8、9–15 < display 8；UXC 新 sha/size/文案（mode 0 stock；无 3.5 / 旧「固件预设」词）；
`revert == stock`；manifest 记录 V2-B 已废 sha 等。

**边界**：以上全部**离线**（未上真机、无照片、无 AP stage2/cp-driver 执行；这些由 v3-driver-builder / v3-docs-writer 的交付承接）。
未做：真机写入/冷启/verify/回滚、屏幕测量、独立 verifier 复核。

---

## 6. 复现

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/live"
/usr/local/bin/python3 build_candidate.py --variant both
/usr/local/bin/python3 run_tests.py
/usr/local/bin/python3 verify_candidate.py --dir out/studio211 --rebuild
/usr/local/bin/python3 verify_candidate.py --dir out/golden201 --rebuild
/usr/local/bin/python3 evidence/build_evidence.py
shasum -a 256 -c SHA256SUMS
```

需要 Python ≥ 3.9；Unicorn 测试需要 unicorn + capstone（本机用 `/usr/local/bin/python3` 或 `python3` 均可）。
