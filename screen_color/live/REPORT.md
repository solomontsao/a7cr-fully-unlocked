# Round7 V2-B — A7CR CP live 引擎（16 档 tint 阶梯 / BOOT_PROFILE_RAW=7 / 新 UXC）报告

> task-73 · `v2b-builder` · 2026-12-23 · **只写 `work/screencolor-port/round7/v2b/`**
> **全离线**：未连相机、未写设备、未改 delivery、未改 `round7/live` / `round7/v2` / `round7/cp-only` 原件。
> 起点：`round7/live/`（P3a 源码/测试/anchors）+ `round7/v2/`（V2-A 的构建/校验/证据流程）。
> 依据：任务 task-73 / R7-W 的 V2-B 16 档 tint 表（lead 提供）。

---

## 0. TL;DR

| 项 | 结果 |
|---|---|
| **Studio 2.11 `cpapp-menu.bin`** | **`5822a911677a986d492ebcba2780d0c4859680e3bd45aeb37a39b8e8cd31e69b`**（18,085,024 B；**792 B / 157 段**） |
| **2.01 golden `cpapp-menu.bin`** | **`2ffa7bd2aac069c72d5985b419f0a5b47d256559f0ea699b94c2ef04d79d2a95`**（792 B / 157 段） |
| **UXC EN** `string_english_func_j.uxc` | **`c810ec672b5a16ce68c9936cdde48073ed140aad23b5675a97559512a75062fd`**（**158,964 B**；stock 158,100） |
| **UXC ZH** `string_simplifiedchinese_func_j.uxc` | **`611a4b73dfe5fbe173c37cbe2ddcc1eb2e8f46c408d02c8e65969de628069925`**（**139,180 B**；stock 138,300） |
| live_code neutral / demo | `2ee6ef3c5fd5f284090cc13a41dba5d2e32b347c59825a31a59dca10074400bf` / `788f833dce6c89b838c1b2c6c4a1eed96cba3d8e5ad04f388ad8a9966f7de600`（1044 B） |
| **`BOOT_PROFILE_RAW`** | **7**（原 8；`BOOT_TEMP_RAW` 仍 4）→ state=0 解出 `temp_idx 4 / color_idx 7 / display 8 / dirty 0` = 原厂直通 |
| **默认 display** | **8 = 原厂直通**（absolute `{}`，gain 128/128/128、gamma 0、through=1） |
| appFw | **不变**：studio `262977cd…` / golden `205b1297…`（本轮只改 CP + 2 个 UXC） |
| 测试 | **64/64 OK**（anchors 11 + live_engine 22 + tables 17 + round7_contract 14） |
| 候选校验 | `verify_candidate.py --rebuild`：**44 checks / 0 failed** ×2 variant ×2 次 |
| 全表不变量 | 3 boot × 7×16 = **336/336**：through=1、无 MAT2、identity、gain∈[32,240]；`compute_active_config(boot,4,15)==boot` 3/3；`compute_active_config(boot,4,7)==encode_boot_config(None)` 3/3 |
| 真机 | **未执行**（离线产物；runbook 见 `../RUNBOOK.md`，AP 侧待 task-74） |

---

## 1. 改动清单（相对 `round7/live`）

### 1.1 `a7cr_live_cp.py`

| 位置 | 改动 |
|---|---|
| `BOOT_PROFILE_RAW` | **8 → 7**（`BOOT_TEMP_RAW` 保持 4）。`BK4_DEFAULTS` / `bk4_wanted()` 随之 = (TEMP 4, PROFILE 7) |
| `COLOR_PROFILES` | 16 行全部换成 V2-B tint 阶梯（见 §2）；display 0 = `BOOT_DEFAULT`，display 8 = absolute `{}`（**原厂直通**），1–7 偏绿（`tint_gm` −3.5…−0.5），9–15 偏品（+0.5…+3.5） |
| 名字（zh/en） | 逐档 `偏绿 G+3.5` / `Tint Green G+3.5` … `偏品 M+3.5` / `Tint Magenta M+3.5`；8 = `原厂直通` / `Stock Neutral`；0 = `固件预设` / `Firmware Preset` |
| UXC 文案 | `0x02008777` 去掉「伽马/gamma」；`0x02008778`「模式0为原厂」→「**模式8为原厂**」（EN profile 0→8）；`0x02008790` 改为 tint 阶梯描述；其余 20 条菜单文案不动 |
| 注释/docstring | 改为 V2-B 语义；机器码注释里的 `#8` → `#7` |
| 机器码 | **只有 2 个立即数**变：`compute_active` 的 `eor r1,r1,#(15^7=8)`（live_code 偏移 `0x14`）与 IPC handler 的 `eor r3,r3,#7`（偏移 `0x9a`）。hook/cave/结构/state 位置不变（cave 字节仍 = 89 B 改动，仅由 boot cfg/flags 同值不变） |

`a7cr_sc_common.py`、`a7cr_live_cp.py` 的 hook/cave/state 地址、`TEMP_STEPS`、`encode_lookup_tables`/`compute_active_config` 算法均**未改**。
`display = 15 − color_idx` 公式、`compute_va`、IPC handler 逻辑未改（只是 XOR 常数跟着 `BOOT_PROFILE_RAW` 变）。

### 1.2 UXC 文案（3 条变更；EN/ZH 同步）

| ID | ZH（V2-B） | EN（V2-B） |
|---|---|---|
| `0x02008777` | 实时调节后背LCD的色温与色调（固件内置）。 | Adjust rear LCD color temperature and tint. |
| `0x02008778` | 屏幕朗读保持关闭。用“色温”和“色彩模式”调节LCD；标准色温加模式8为原厂。 | Screen Reader stays Off. Standard color temp with profile 8 is stock. |
| `0x02008790` | 0固件预设 / 8原厂直通 / 1-7偏绿：G+3.5、G+3、G+2.5、G+2、G+1.5、G+1、G+0.5 / 9-15偏品：M+0.5、M+1、M+1.5、M+2、M+2.5、M+3、M+3.5 | 0 Preset / 8 Stock / 1-7 Green: G+3.5, G+3, G+2.5, G+2, G+1.5, G+1, G+0.5 / 9-15 Magenta: M+0.5, M+1, M+1.5, M+2, M+2.5, M+3, M+3.5 |

其余 20 条（`0x02008776/79..8A/8F`）仍沿用 round7 P3a 文案。UXC 仍用 `relabel_uxc`「追加 + 改索因」方式 → 可 `invert_uxc` 精确还原 stock。
EN/ZH 变长：EN 158,100→**158,964**（+864 B）；ZH 138,300→**139,180**（+880 B）。

### 1.3 `build_candidate.py` / `verify_candidate.py` / `anchors.json` / tests

- `build_candidate.py`：manifest `round7_policy` 改为 V2-B（`boot_profile_raw: 7`、`default_display: 8`、`profile8`、`tint_ladder`）；
  `output` 加 `previous_v2a_candidate_sha256`；`superseded` 加 V2-A cpapp/UXC sha 表；`uxc.files[].previous_candidate_sha256`
  改为 V2-A UXC sha；`_profile_table_checks` 增 `gamma_poly_q10`；`candidate_state_boot` 断言改 `(4,7,8,0)` 并加
  `candidate_state_zero_display_8_stock`；`UXC_PREVIOUS_SHA` 改 V2-A UXC；新增 `UXC_ROUND2_SHA` 历史值。
- `verify_candidate.py`：**44 checks**（原 41）；去掉 V2-A 的 profile 15 强红 / profile 12 暖红 / display 7 BOOT_DEFAULT
  断言，换成 V2-B 的 tint 阶梯（display 0 BOOT_DEFAULT / display 8 absolute {} / 1–7 绿 / 9–15 品 / 精确 neutral gain 表 /
  gamma 0 / raw=15−display）；state 改 `(4,7,8,0)`；UXC 新 sha 常数 + 禁 saturation/gamma 文案。
- `anchors.json`：`layout.live_code.sha256_neutral/sha256_demo` 新值；`round7_policy` 改为 V2-B。
- `tests/`：`_helpers.py` 新 candidate/UXC shas + V2-A 旧值常量；`test_live_engine.py` state/IPC/gain 期望；
  `test_tables.py` / `test_round7_contract.py` 按 V2-B 重写；`test_anchors.py` 原样通过（由 anchors 新值驱动）。
- `evidence/` 全部重生成；`README/CANDIDATES/REPORT`（本目录）重写。

---

## 2. V2-B 16 档表（display → cfg → neutral boot 实得 gain）

`tint_gm` 负 = 偏绿 G，正 = 偏品 M；每档 0.5。`_preset_with(boot, {'tint_gm': …})` 以 boot 预设为底（相对），
display 8 与 display 0 是绝对行。下表的 gain 是 **neutral boot**（128/128/128、无 gamma）下的实得值（`profile_rows` 可复算）：

| display | 中文 / EN | cfg | gain (R,G,B) |
|---:|---|---|---|
| 0 | 固件预设 / Firmware Preset | `BOOT_DEFAULT` | (128,128,128)（= boot） |
| 1 | 偏绿 G+3.5 / Tint Green G+3.5 | `{"tint_gm": -3.5}` | (122,128,123) |
| 2 | 偏绿 G+3 / Tint Green G+3 | `{"tint_gm": -3.0}` | (123,128,123) |
| 3 | 偏绿 G+2.5 / Tint Green G+2.5 | `{"tint_gm": -2.5}` | (123,128,124) |
| 4 | 偏绿 G+2 / Tint Green G+2 | `{"tint_gm": -2.0}` | (124,128,125) |
| 5 | 偏绿 G+1.5 / Tint Green G+1.5 | `{"tint_gm": -1.5}` | (125,128,126) |
| 6 | 偏绿 G+1 / Tint Green G+1 | `{"tint_gm": -1.0}` | (126,128,126) |
| 7 | 偏绿 G+0.5 / Tint Green G+0.5 | `{"tint_gm": -0.5}` | (127,128,127) |
| **8** | **原厂直通 / Stock Neutral** | **`{}` absolute** | **(128,128,128)（无 gamma）** |
| 9 | 偏品 M+0.5 / Tint Magenta M+0.5 | `{"tint_gm": 0.5}` | (128,127,128) |
| 10 | 偏品 M+1 / Tint Magenta M+1 | `{"tint_gm": 1.0}` | (128,126,128) |
| 11 | 偏品 M+1.5 / Tint Magenta M+1.5 | `{"tint_gm": 1.5}` | (128,125,128) |
| 12 | 偏品 M+2 / Tint Magenta M+2 | `{"tint_gm": 2.0}` | (128,124,128) |
| 13 | 偏品 M+2.5 / Tint Magenta M+2.5 | `{"tint_gm": 2.5}` | (128,124,127) |
| 14 | 偏品 M+3 / Tint Magenta M+3 | `{"tint_gm": 3.0}` | (128,123,127) |
| 15 | 偏品 M+3.5 / Tint Magenta M+3.5 | `{"tint_gm": 3.5}` | (128,122,127) |

- 所有 16 行：identity matrix、through=1、无 `FLAG_MAT2`、saturation/hue 不存在、**无 gamma/contrast 行**。
- 相对行继承 boot 预设的 gamma poly（neutral boot → 全 0；非 neutral boot → 保留 boot 的 gamma）。`gain_en` 只在
  gain ≠ (128,128,128) 时置位（如 demo boot 的 display 11 量化回 128/128/128 → gain_en=False；属量化，不是 bug）。
- 8-bit gain 量化使相邻档偶有重复分量（如 2 与 3 的 R 都是 123；12 与 13 的 G 都是 124）；**cfg** 是严格 0.5 阶梯。
- `test_tint_ladder_direction_relative_to_boot_for_all_boots_and_temps`：对所有 boot × temp，1–7 的 G 占比 > 0 档，
  9–15 的 G 占比 < 0 档（相对 boot）；neutral boot 的精确 16 行见上表。
- **假设（0 档）**：用户 V2-B 表未指定 display 0 的语义；本构建**沿用原「固件预设 / BOOT_DEFAULT」**（相对定义：
  display 0 永远等于 cave 里安装的 boot 预设 cfg）。若机主想要 0 也变成别的语义（例如 0=原厂直通），需要再改表。

---

## 3. 新 sha 台账

| 文件 | sha256 |
|---|---|
| `out/studio211/cpapp-menu.bin` | **`5822a911677a986d492ebcba2780d0c4859680e3bd45aeb37a39b8e8cd31e69b`** |
| `out/golden201/cpapp-menu.bin` | **`2ffa7bd2aac069c72d5985b419f0a5b47d256559f0ea699b94c2ef04d79d2a95`** |
| `out/studio211/candidate-manifest.json` | 见 `out/studio211/candidate-manifest.json`（sha 写入 SHA256SUMS） |
| `out/studio211/uxc/string_english_func_j.uxc` | `c810ec672b5a16ce68c9936cdde48073ed140aad23b5675a97559512a75062fd`（158,964 B） |
| `out/studio211/uxc/string_simplifiedchinese_func_j.uxc` | `611a4b73dfe5fbe173c37cbe2ddcc1eb2e8f46c408d02c8e65969de628069925`（139,180 B） |
| `a7cr_live_cp.py` | 见 `SHA256SUMS` |
| `anchors.json` | 见 `SHA256SUMS` |
| live_code neutral / demo | `2ee6ef3c…400bf` / `788f833d…de600` |
| 旧（V2-A，已废） | studio `319411a9…` / golden `f269fec7…`；UXC `42e73a39…` / `62942a0f…` |
| 旧（round7 P3a，已废） | studio `66f3cf78…` / golden `dd11eb30…` |

---

## 4. diff 几何（相对 Studio stock `7ae3e710…`）

| 区域 | offset | 长度 | changed bytes |
|---|---:|---:|---:|
| 7 hook 字 | 0xBC5EA / 0x4515A8 / 0x4516E2 / 0xAD975A / 0xAD9808 / 0xAD9E60 / 0xADA6FA | 各 4 | **25** |
| cave | 0xB273E0 | 176 | 89 |
| live_code | 0xB274E0 | 1044 | 678 |
| live_state | 0x4800 | 64 | 0（stock-zero，未写） |
| **合计** | | | **792 B / 157 段** |

- **V2-B vs V2-A**：仅 live_code 差 **76 B**（2 B 机器码 BOOT_PROFILE_RAW 常数 + 74 B lookup 表）；cave/hook/state 相同。
- **V2-B vs round2 state-reloc**：live_code 差 136 B（2 B 机器码 + 134 B 表）；0x238 之前除这 2 B 外逐字节相同。
- `patch_cp_live(cand, enabled=False) == stock`（revert 逐字节）✓；`inspect_cp_live`：flags 0xA1（through=1、无 MAT2）、
  gain 128,128,128、gamma 0、matrix identity、state `temp_idx 4 / color_idx 7 / display 8 / dirty 0`。

---

## 5. 测试与证据

| 套件 | 结果 | 证据 |
|---|---|---|
| `run_tests.py` | **64/64 OK**（anchors 11 + live_engine 22 + tables 17 + contract 14） | `evidence/test-results.txt` |
| `verify_candidate.py --dir out/studio211 --rebuild` | **44 checks / 0 failed** ×2 | `evidence/verify-studio211-run{1,2}.txt` |
| `verify_candidate.py --dir out/golden201 --rebuild` | **44 checks / 0 failed** ×2 | `evidence/verify-golden201-run{1,2}.txt` |
| `build_candidate.py --variant both` | 重算 sha 与上面的值一致 | `evidence/build-output.txt` |
| `evidence/build_evidence.py` | 336 config、state0、tint ladder、vs V2-A / round2 | `evidence/round7-facts.json`, `full-table-7x16.json`, `build-evidence-output.txt` |
| 原件完整性 | `round7/live`、`round7/v2`、`round7/cp-only` 各自 `shasum -c` 仍全 OK | 见顶层 REPORT |

**新增/更新的断言**（V2-B）：`BOOT_PROFILE_RAW==7`；零 state → `(temp 4, color_idx 7, display 8, Stock Neutral)`；
`compute_active_config(boot,4,15)==boot`；`compute_active_config(boot,4,7)==encode_boot_config(None)`；
display 0 `BOOT_DEFAULT`、display 8 absolute `{}`；1–7 / 9–15 cfg 精确 tint 阶梯；neutral gain 表精确；全 16 行 gamma 0/无 MAT2/identity/through=1；
对全部 boot × temp：1–7 G 占比 > 0 档、9–15 G 占比 < 0 档；UXC 新 sha/size/文案（含 mode 8 stock、无 gamma/saturation 词）；
`revert==stock` 等。

**边界**：以上全部**离线**（未上真机）。未做：真机检查、照片、AP stage2 rebuild（task-74）、独立 verifier 复核。

---

## 6. 复现

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/live"
/usr/local/bin/python3 build_candidate.py --variant both
/usr/local/bin/python3 run_tests.py
/usr/local/bin/python3 verify_candidate.py --dir out/studio211 --rebuild
/usr/local/bin/python3 verify_candidate.py --dir out/golden201 --rebuild
/usr/local/bin/python3 evidence/build_evidence.py
```
