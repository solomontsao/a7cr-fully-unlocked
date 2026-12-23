# round7/v2b — V2-B 16 档 tint 阶梯（原厂直通 → 8，默认 → 8）构建报告

> 2026-12-23 · task-73（R7-W）· `v2b-builder` · **只写 `work/screencolor-port/round7/v2b/`**
> **全离线**：未连相机、未写设备、未改 delivery、未改 `round7/live` / `round7/v2` / `round7/cp-only` 原件。
> 依据：task-73 的 V2-B 表（lead 提供）；构建流程沿用 `round7/v2/`（V2-A）的 live → verify → evidence → cp-driver 流水线。
> **POSTSCRIPT (lead, 2026-12-23 23:05)**：stage2/AP 已交付（`v2b/stage2/`，driver `9b058bc1…`，UXC EN 46+864@158,100→158,964；ZH 46+880@138,300→139,180）；`RUNBOOK.md` 已并入 AP 命令、统一 out=`v2b/stage2/out/v2b-ap-install-1`、回滚顺序为 G4-redo 实测过的「AP rollback → 冷启 #3 → AP rbv → CP rollback → 冷启 #4 → CP rbv」。下文「待 task-74」均已落实。
>
> 状态：**离线产物全部就绪、测试全过；V2-B 尚未上真机**。真机执行顺序见 `RUNBOOK.md`（含 AP stage2：`v2b/stage2/`）。

---

## 0. TL;DR

| 项 | 结果 |
|---|---|
| **V2-B Studio 2.11 `cpapp-menu.bin`** | **`5822a911677a986d492ebcba2780d0c4859680e3bd45aeb37a39b8e8cd31e69b`**（18,085,024 B；**792 B / 157 段**） |
| **V2-B 2.01 golden `cpapp-menu.bin`** | **`2ffa7bd2aac069c72d5985b419f0a5b47d256559f0ea699b94c2ef04d79d2a95`**（792 B / 157 段） |
| **UXC EN** | **`c810ec672b5a16ce68c9936cdde48073ed140aad23b5675a97559512a75062fd`**（**158,964 B**；stock 158,100） |
| **UXC ZH** | **`611a4b73dfe5fbe173c37cbe2ddcc1eb2e8f46c408d02c8e65969de628069925`**（**139,180 B**；stock 138,300） |
| **`BOOT_PROFILE_RAW`** | **7**（原 8；`BOOT_TEMP_RAW` 仍 4）→ state=0 → `color_idx 7` → **display 8 = 原厂直通** |
| **默认（state=0）** | temp 4 标准 + **display 8 原厂直通**（absolute `{}`：gain 128/128/128、gamma 0、through=1） |
| live_code neutral / demo | `2ee6ef3c5fd5f284090cc13a41dba5d2e32b347c59825a31a59dca10074400bf` / `788f833dce6c89b838c1b2c6c4a1eed96cba3d8e5ad04f388ad8a9966f7de600`（1044 B） |
| appFw | **未变**：studio `262977cd…` / golden `205b1297…`（本轮只改 CP + 2 个 UXC） |
| **CP 写驱动** `v2b/cp-driver/cp_only_driver.py` | sha **`fec1ff2078f5d0f801aec61d4049d6cee8b45528180bbe76349fef97b39fbaa1`**；候选名 **`live_cp_v2b`** |
| **CP 窗口** | **10 request windows / 1241 B**（7×4 hook + 176 cave + 1020+17 live_code）；**157 diff runs / 792 B**；`live_state` 不动 |
| **测试** | live **64/64 OK**；`verify_candidate --rebuild` **44/44 ×2 variants ×2**；driver selftest **113/113**；offline **42/42**；mock-session **41/41**；`check` PASS；`shasum -c` 全 OK |
| 真机 | **未执行**；`RUNBOOK.md` 给出 CP 部分完整绝对路径命令 + 判读表 + 停手条件；AP 步骤见 `v2b/stage2/RUNBOOK-STAGE2.md` |

---

## 1. 做了什么

### 1.1 `v2b/live/` — `round7/live` 副本 + V2-B 表重建

`rsync round7/live/ → round7/v2b/live/`（原件未动），然后：

| 文件 | 改动 |
|---|---|
| `a7cr_live_cp.py` | **`COLOR_PROFILES` 16 行全部换成 V2-B tint 阶梯**（含 zh/en 名）；**`BOOT_PROFILE_RAW = 8 → 7`**；`BK4_DEFAULTS`/`bk4_wanted()` 随之为 PROFILE=7；UXC 文案 3 条改；docstring/注释同步。hook/cave/state 地址、`TEMP_STEPS`、`compute_active_config` 算法、`display=15−color_idx` 公式、IPC handler 逻辑均**未改** |
| `build_candidate.py` | manifest 的 `round7_policy` 改 V2-B（`boot_profile_raw:7`、`default_display:8`、`profile8`、`tint_ladder`）；`output.previous_v2a_candidate_sha256`；`superseded` 加 V2-A cpapp/UXC；UXC 的 `previous_*` 改 V2-A；`candidate_state_boot` 期望 `(4,7,8,0)` + 新 check `candidate_state_zero_display_8_stock`；`_profile_table_checks` 增 `gamma_poly_q10`；`generator.script` 路径改 v2b |
| `verify_candidate.py` | **44 checks**（原 41）：V2-B 阶梯断言（display 0 BOOT_DEFAULT / display 8 absolute {} / 1–7 绿 / 9–15 品 / neutral 精确 gain 表 / gamma 0 / raw=15−display）；state 改 `(4,7,8,0)`；UXC 新 sha 常数 + 禁 saturation/gamma 文案 |
| `anchors.json` | `layout.live_code.sha256_neutral/sha256_demo` 新值；`round7_policy` 改 V2-B（`boot_profile_raw` 7 / `default_display` 8） |
| `tests/_helpers.py` | 新 candidate sha（studio/golden）、新 UXC sha+size；加 V2-A 旧值常量（superseded） |
| `tests/test_live_engine.py` | state/IPC/gain 期望：`color_idx 7`、`display 8`；`_state(4,8,…)`→`(4,7,…)`；display 0 = BOOT_DEFAULT 的 through 元测试；display 8 中性 pass-through 断言 |
| `tests/test_tables.py` | V2-B 表/阶梯测试重写（`test_v2b_tint_ladder_profile_table`、`test_tint_ladder_monotonic_and_relative_on_boot`、`test_compute_active_clamps_and_display_mapping` 等） |
| `tests/test_round7_contract.py` | V2-B 契约重写（`TintLadderTable`、全表 7×16、默认 state display 8、UXC 文案、artifact shas 44 checks） |
| `tests/test_anchors.py` | 未改（由 anchors 新值驱动）；11/11 通过 |
| `evidence/*` | 全部重生成（见 §4）：`build-output`、`test-results`、`verify-*-run1/2`、`round7-facts.json`、`full-table-7x16.json`、`build-evidence-output`、`grep-legacy`、`appfw-unchanged` |
| `README.md` / `CANDIDATES.md` / `REPORT.md`（live） | 按 V2-B 重写 |

**机器码变化**：只 2 个立即数（`BOOT_PROFILE_RAW` 8→7）：
- live_code 偏移 `0x14`：`compute_active` 的 `eor r1, r1, #(15^7=8)`（原 `#7`）
- live_code 偏移 `0x9a`：IPC handler 的 `eor r3, r3, #7`（原 `#8`）
其余机器码（hook/cave/state）字节相同。cave 仍 89 B 改动 = boot cfg/flags 同值 + veneer 重定位结果不变。

**新 UXC 文案**（EN/ZH 同步，其余 20 条沿用 round7 P3a 文案）：

| ID | ZH | EN |
|---|---|---|
| `0x02008777` | 实时调节后背LCD的色温与色调（固件内置）。 | Adjust rear LCD color temperature and tint. |
| `0x02008778` | 屏幕朗读保持关闭。用“色温”和“色彩模式”调节LCD；标准色温加**模式8**为原厂。 | Screen Reader stays Off. Standard color temp with **profile 8** is stock. |
| `0x02008790` | 0固件预设 / 8原厂直通 / 1-7偏绿：G+3.5、G+3、G+2.5、G+2、G+1.5、G+1、G+0.5 / 9-15偏品：M+0.5、M+1、M+1.5、M+2、M+2.5、M+3、M+3.5 | 0 Preset / 8 Stock / 1-7 Green: G+3.5, G+3, G+2.5, G+2, G+1.5, G+1, G+0.5 / 9-15 Magenta: M+0.5, M+1, M+1.5, M+2, M+2.5, M+3, M+3.5 |

→ UXC 变长：EN 158,100→**158,964**（+864 B）；ZH 138,300→**139,180**（+880 B）。可 `invert_uxc` 精确还原 stock。

### 1.2 V2-B 表（display → cfg → neutral boot 实得 gain）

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

- 全 16 行：identity matrix、through=1、无 `FLAG_MAT2`、**无 gamma/contrast/saturation/hue 行**。
- 相对行继承 boot 预设的 gamma poly；neutral boot 时全 0。`gain_en` 只在 gain != 128/128/128 时置位
  （如 demo boot 的 display 11 量化回 128/128/128 → gain_en False，属 8-bit 量化）。
- 8-bit 量化使相邻档偶有相同分量（2 与 3 的 R 都是 123；12 与 13 的 G 都是 124）；**cfg 是严格 0.5 阶梯**。
- 对全部 boot × temp：1–7 的 G 占比 > display 0（boot），9–15 的 G 占比 < display 0（有测试）。
- 预测屏幕比值（相对 d8，见 `RUNBOOK.md` §4）：d1 R/G 0.953、d4 0.969、d7 0.992、d9 1.008、d12 1.032、d15 1.049
  （B/G 同向；d15 的 B/G 1.041）。**幅度小**——需照片量化。

### 1.3 **假设**（显式）

1. **display 0 的语义**：任务表写「固件预设（用户未指定 0 的语义 → 按原『固件预设』BOOT_DEFAULT 保留，需在报告写明假设）」。
   → 本构建 **display 0 = BOOT_DEFAULT**（相对定义：等于 cave 里安装的 boot 预设 cfg）。**默认 boot cfg 是 neutral
   （`DEFAULT_CONFIG={'in_camera_menu': True}`）**，所以本构建下 **d0 与 d8（原厂直通）等价**；这不是 bug，是假设的结果。
   若机主希望 0 另有语义（例如 0 也做原厂直通）→ 需要重签表再 rebuild。
2. **默认 = display 8**：`BOOT_PROFILE_RAW=7`，state 零 → `color_idx 7` → `display 15−7=8`。
   但 **AP helper 冷启后会发送 stored `0x7d3` 值（tag `0xB_`）**覆盖 state → 若 stored 不是 8，默认就不是 8 → RUNBOOK 已写：
   **先把 `色彩模式` 设 8，之后冷启保持 8**。
3. 其余（gain 序 RGB、Matrix2 停用、through=1、TEMP_STEPS、state 位置）沿用 round4/round5/round7 已定结论，未改。

### 1.4 `v2b/cp-driver/` — `round7/v2/cp-driver` 副本，re-pin 到 V2-B

复制 V2-A 的 `v2/cp-driver/`（它本身是 `round7/cp-only/` 的副本 + 路径适配），换成 V2-B 的 pinned 值：

| 位置 | V2-A | V2-B |
|---|---|---|
| 候选 sha | `319411a9…` | **`5822a911…`** |
| 候选名 | `live_cp_v2a` | **`live_cp_v2b`** |
| diff 计数 | 160 / 829 | **157 / 792** |
| windows | 10 / 1241 | **10 / 1241**（重算得出，非假定） |
| live_code sha | `58ce3e60…` | **`2ee6ef3c…`** |
| 候选索引 round | `round7-R7Q-v2a` | `round7-R7W-v2b` |
| 路径 | `round7/v2/...` | `round7/v2b/...`（`LIVE_DIR=HERE.parent/live`、`WS=parents[4]`、`G1_DIR=parents[2]/round3/g1`） |
| state 期望 | temp4 / display 7 | **temp4 / color_idx 7 / display 8 / dirty 0** |
| manifest checks 数 | 26 | **28** |
| `cave/live_code` 改动 | 89 / 715 | **89 / 678** |

- policy 结构不变：`allowed` = 7 hook 字 + 176 B cave + 1044 B live_code（9 区）；`live_state` 0x4800..0x4840 **不在 allowed**
  （候选里必须 stock-zero）；G1 门禁（10 窗 ≤32、单窗 ≤1024、总 1241 ≤4096；request 2,770 B；flags=0；before/after sha、
  逐窗 readback、整文件 after sha、失败自动回滚、冷启 readback）沿用。
- 新生成：`candidate_index.json`、`candidates/live_cp_v2b/windows.json`、`evidence/{diff-spans,windows-summary,revert-proof,dependency-shas}.json`
  + `evidence/{selftest,check-candidate,check-candidate-name,check-windows,run-tests}.txt`（旧 `candidates/live_cp_v2a/` 已删）。
- `build_cp_only.py` / `README.md` / `tests/*` / `run_tests.py` 同步改 V2-B 文字与数字。

### 1.5 `measure_plate.py` + `RUNBOOK.md`

- 复制 `v2/measure_plate.py` → `v2b/measure_plate.py`，docstring/判读改 V2-B（基线 d8）。
- `RUNBOOK.md`：CP V2-B write → 冷启 → verify → **（AP 已就绪）** → 菜单（`色彩模式 8` + `色温 标准 0` → 中性；测 1/4/7/9/12/15）
  → 回中性 → 回滚。§3.7 明写「**若 stored setting 不是 8（历史测试残留），先把色彩模式设 8，之后冷启保持**」；
  §3.4/3.6/3.9 已为 stage2 实际命令，并明确**不能用 `round7/stage2-remount/`**（它 pin 的是 V2-A UXC）。

---

## 2. 新 sha 台账

### 2.1 live（`v2b/live/`）

| 文件 | sha256 |
|---|---|
| `out/studio211/cpapp-menu.bin` | **`5822a911677a986d492ebcba2780d0c4859680e3bd45aeb37a39b8e8cd31e69b`** |
| `out/golden201/cpapp-menu.bin` | **`2ffa7bd2aac069c72d5985b419f0a5b47d256559f0ea699b94c2ef04d79d2a95`** |
| `out/studio211/candidate-manifest.json` | `7ab99ab0b27186aeca0075db28687c87295bb6d505b4d0cdb33e4266fb2f6c3c` |
| `out/golden201/candidate-manifest.json` | `5c5a3a408a8e46d11bfc14b818130fd16c107b390ffc7a27b7b22ba54abd1583` |
| `out/*/uxc/string_english_func_j.uxc` | `c810ec672b5a16ce68c9936cdde48073ed140aad23b5675a97559512a75062fd`（158,964 B） |
| `out/*/uxc/string_simplifiedchinese_func_j.uxc` | `611a4b73dfe5fbe173c37cbe2ddcc1eb2e8f46c408d02c8e65969de628069925`（139,180 B） |
| `a7cr_live_cp.py` | `f55973d7ea4936591cc214a2089756648f7105e588bd91ab064ca11402c64032` |
| `a7cr_sc_common.py`（未改） | `0921e9b0ec3cf04c4dd7fe87f6b3c2f5076b210c10431340fc32a3e5eebf44dd` |
| `build_candidate.py` | `2dca4425a95d30b73744cec946b4e2eff7fdc05bf72fb6527f90aca7718d3d83` |
| `verify_candidate.py` | `8c512b290aab16e6fef70404d2fc190c877e8aa8913240dae19aea0ec450714e` |
| `anchors.json` | `42a7b73e033bd5d7945a5fc524cc8ff2fcae1fdb335e31c2b4d9e2ed4be5074a` |
| `tests/_helpers.py` | `ddfa08f5d2fb13a25d371887fd37a39399f9f4df1c422f7161c4d2df2ffac78d` |
| `tests/test_tables.py` | `cd68f52dbe041b270ea3a57e4ba5483a797d1d04e2ec1cb7a59aa0234bfdc0c5` |
| `tests/test_round7_contract.py` | `703cefaf85d0293092d2980cee8158286722724c631769304e304fb4c1ed2f75` |
| `tests/test_live_engine.py` | `8e5a002b1e1a699a3da62fd5e32acd366e21dc5a80f4901e90a998054bca5e04` |
| `tests/test_anchors.py` | `d1bc2c26334b901caffeb6bd29816c80d6259bd9a24597ec71c791dd97a5c582` |
| `evidence/build_evidence.py` | `73f0f15bd7bf7f0955a14a5c0730059f31b4618c7fc65e58a11d7b11336b6a67` |
| live_code neutral / demo | `2ee6ef3c…400bf` / `788f833d…de600` |

### 2.2 CP 驱动（`v2b/cp-driver/`）

| 文件 | sha256 |
|---|---|
| `cp_only_driver.py` | **`fec1ff2078f5d0f801aec61d4049d6cee8b45528180bbe76349fef97b39fbaa1`** |
| `build_cp_only.py` | `5e70a19e20486bcebd776151efdc794227e29d99bb65b8b6130df3b5e0b9b48e` |
| `candidate_index.json` | `29c63945cec8140ecda7c33804e9a8f7fc3030009186fc33149f0c14a8134306` |
| `candidates/live_cp_v2b/windows.json` | `4f8f99338de685b794a876e7aed19c780cc9d3b303d4feb1f2b8b955f48870ed` |
| `tests/test_cponly_driver_offline.py` | `5c164af48936344183f0a579ab000c2e78c5318dc8350f47dd7ef864a01209ce` |
| `tests/test_cponly_driver_mock_session.py` | `b6934b4f3a8a589a5cff76741b60ce7eab5687fa1760950e995bd013984d88a5` |
| `run_tests.py` | `4cb7b208b91462b12a49802c7df1e40c2c925042642ea1878c1c419d7bdeff18` |
| `build/host_runner` | `a75f63fb7f646f2cf1912d2b55308740d9260cb8202722d15ad9c9263eba3c19`（同 cp-only，未改） |
| `README.md` | `64ea83a5731ede0108280078a60f9b5865ab0d5806ca3d38256dc79650f99128` |
| `measure_plate.py`（v2b 根） | `2ce29ef9f75a20586687f7f49145b3519fed6d623eace1b53ec6184f86225704` |

完整列表见 `v2b/SHA256SUMS`（顶层，覆盖 v2b 全部文件）与 `v2b/live/SHA256SUMS`、`v2b/cp-driver/SHA256SUMS`。

### 2.3 已废 / 不要混用

| 产物 | Studio | golden | 说明 |
|---|---|---|---|
| **V2-A**（round7/v2） | `319411a9…` | `f269fec7…` | 16 档 contrast/gamma 表；`BOOT_PROFILE_RAW=8` |
| V2-A UXC EN / ZH | `42e73a39…` / `62942a0f…` | 同左 | 旧文案（mode 0 stock） |
| round7 P3a v2 | `66f3cf78…` | `dd11eb30…` | 旧 16 档 |
| round7 P3a 初版 | `ecc968bf…` | `657062c4…` | 旧表符号反转 |
| round2 state-reloc | `468a0b57…` | `222c78c9…` | 旧 gain 序 / 旧表 |
| 旧 base / head | `76463424…` / `03ca086c…` | `7b8394be…` / `0821a643…` | legacy 布局 |

**`round7/stage2-remount/` 的 AP windows 也 pin 在 V2-A UXC 上**（install after = `42e73a39…`/`62942a0f…`）→ **不可用于 V2-B**；
AP 由 `v2b/stage2/` 重建（已交付）（appFw 不变 `262977cd…`，UXC 换 V2-B 新 sha/size）。

---

## 3. diff 几何（相对 Studio stock `7ae3e710…`）

| 区域 | offset | 长度 | changed bytes |
|---|---:|---:|---:|
| 7 hook 字 | 0xBC5EA / 0x4515A8 / 0x4516E2 / 0xAD975A / 0xAD9808 / 0xAD9E60 / 0xADA6FA | 各 4 | **25** |
| cave | 0xB273E0 | 176 | 89 |
| live_code | 0xB274E0 | 1044 | 678 |
| live_state | 0x4800 | 64 | 0（stock-zero） |
| **合计** | | | **792 B / 157 段** |

- **V2-B vs V2-A**：仅 live_code 差 **76 B**（2 B 机器码 + 74 B lookup 表）；cave/hook/state 相同。
- **V2-B vs round2 state-reloc**：live_code 差 136 B（2 B 机器码 + 134 B 表）；0x238 之前除这 2 B 逐字节相同。
- `patch_cp_live(cand, enabled=False) == stock`（revert 逐字节）✓。
- `inspect_cp_live`：flags `0xA1`、gain `128,128,128`、gamma `0,0,0`、matrix identity、through=1、无 MAT2、
  state `temp_idx 4 / color_idx 7 / display 8 / dirty 0`。

---

## 4. 测试与证据（全部离线）

| 套件 | 结果 | 证据 |
|---|---|---|
| `v2b/live/run_tests.py` | **64/64 OK**（anchors 11 + live_engine 22 + tables 17 + contract 14） | `v2b/live/evidence/test-results.txt` |
| `verify_candidate --dir out/studio211 --rebuild` | **44 checks / 0 failed** ×2 | `v2b/live/evidence/verify-studio211-run{1,2}.txt` |
| `verify_candidate --dir out/golden201 --rebuild` | **44 checks / 0 failed** ×2 | `v2b/live/evidence/verify-golden201-run{1,2}.txt` |
| `v2b/cp-driver/cp_only_driver.py selftest` | **113/113 PASS** | `v2b/cp-driver/evidence/selftest.txt` |
| `v2b/cp-driver/run_tests.py` | unittest **42/42** + mock-session **41/41** → **RESULT: PASS** | `v2b/cp-driver/evidence/run-tests.txt` |
| `cp_only_driver.py check --candidate/-name/--windows` | 全 **PASS**（`windows=10 bytes=1241 diff_runs=157 diff_bytes=792`） | `v2b/cp-driver/evidence/check-*.txt` |
| `v2b/SHA256SUMS` / `live/SHA256SUMS` / `cp-driver/SHA256SUMS` | `shasum -a 256 -c` **全 OK** | 见 §6 复现 |
| 原件完整性 | `round7/live` 35/35、`round7/v2` 59/59、`round7/cp-only` 25/25 的 `shasum -c` 在开工前/后均 OK | 本次运行（未改原件） |
| 新版校验覆盖 | V2-B prefix/policy/manifest/revert==stock/state-zero/allowed 越界拒/before sha 不符/after sha 错/flags=1/mode=0/越界 candidate 拒 | selftest + offline + mock |

**新增/更新的 V2-B 断言**（摘要）：
- `BOOT_PROFILE_RAW == 7`、`BOOT_TEMP_RAW == 4`；
- `decode_live_state(bytes(0x40))` → `temp_idx 4 / color_idx 7 / display 8 / Stock Neutral / dirty 0`；
- `compute_active_config(boot,4,7) == encode_boot_config(None)`（3 boot）；
- `compute_active_config(boot,4,15) == encode_boot_config(boot)`（3 boot）；
- display 0 `BOOT_DEFAULT`、display 8 absolute `{}`；1–7 / 9–15 的 `tint_gm` 精确 `-3.5…-0.5` / `+0.5…+3.5`；
- neutral boot 16 行精确 gain 表、gamma 0、无 MAT2、identity、through=1；
- 对全部 boot × temp：1–7 G 占比 > display 0，9–15 G 占比 < display 0；
- UXC 新 sha/size（158,964 / 139,180）、文案（mode 8 stock、tint 阶梯、无 gamma/saturation 词、无「模式0为原厂」）；
- `verify_candidate`：44 checks（含 `profile display → raw = 15 − display` 等）。

**边界**：以上**全部非真机**。未做：真机检查、照片、AP stage2 rebuild（已交付：`v2b/stage2/`）、独立 verifier 复核（本报告不冒充）。

---

## 5. 风险 / 待决

1. **V2-B 幅度很小**：16 档全部 tint-only，每档 0.5；最大 d15 只有 R/G ×1.049（4.7%）。若全靠在机上目视
   「有没有明显变色」，很容易误判「没生效」→ RUNBOOK §4 要求**照片量化相对 d8 的 R/G、B/G**。若照片测出方向/顺序对，
   即使幅度只到预测的 60–80% 也判 PASS（量化噪声 ±1–2%）。
2. **stored setting 残留**：AP helper 冷启发 stored `0x7d3` 值覆盖 CP state。若历史残留不是 8（G4-redo 曾选过 15/0），
   冷启后就不是 display 8 → RUNBOOK §3.7 已写「**先把 色彩模式 设 8，之后冷启保持**」。
3. **AP（已交付）**：`v2b/stage2/`（appFw 不变 + V2-B 新 UXC 窗口/变长，driver `9b058bc1…`）。
   **旧 `stage2-remount` 不能用于 V2-B**（pin 的是 V2-A UXC）。（已无此限制；AP 已就绪。）
4. **UXC 变长**（EN +864 B / ZH +880 B，与 V2-A 的 158,980/139,188 不同）→ stage2 的 ext2 变长写入窗/分配要按新 size 重算。
5. **display 0 的假设**：见 §1.3。若机主不认可「0=固件预设」，需重签表 rebuild（代价低：改表 + rebuild）。
6. **`BOOT_PROFILE_RAW=7` 改变了 state 编码语义**：老的 state 残值（上一轮留下的）会解码成别的 display；本轮
   `state` 在文件里仍置零（候选必须 stock-zero），运行期 state 由 CP 启动清零/AP stored 值决定。G3 已证 0x10C800 可写。
7. 未做：独立验证（round7/verify 由其他 agent 做）；V2-B 照片；整表 336 config 之外的演示 boot 复核。

---

## 6. 复现（完整路径）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/live"
/usr/local/bin/python3 build_candidate.py --variant both
/usr/local/bin/python3 run_tests.py
/usr/local/bin/python3 verify_candidate.py --dir out/studio211 --rebuild
/usr/local/bin/python3 verify_candidate.py --dir out/golden201 --rebuild
/usr/local/bin/python3 evidence/build_evidence.py

cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/cp-driver"
/usr/local/bin/python3 build_cp_only.py
/usr/local/bin/python3 cp_only_driver.py selftest
/usr/local/bin/python3 cp_only_driver.py check \
    --candidate "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/live/out/studio211/cpapp-menu.bin"
/usr/local/bin/python3 run_tests.py

cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b"
shasum -a 256 -c SHA256SUMS
```

> `build_cp_only.py` 的 `_meta.generated_utc` 每次会变 → `candidate_index.json` / evidence 的时间戳/sha 会变；
> 本报告台账是最终一次 build 的值。**不要 rebuild 后只更新一半**：重跑 build 后要重跑 SHA256SUMS 生成。

---

## 7. 文件索引

```
round7/v2b/
├── REPORT.md                  ← 本文件
├── RUNBOOK.md                 ← 真机执行（CP 就绪；AP 待 `v2b/stage2/`（已交付））/ 判读表 / 停手
├── measure_plate.py           ← 主菜单大灰板测量（基线 d8）
├── SHA256SUMS                 ← 顶层：覆盖 v2b 全部文件
├── live/                      ← round7/live 副本 + V2-B 重建（源码/tests/anchors/out/evidence/SHA256SUMS）
└── cp-driver/                 ← V2-A cp-driver 副本，re-pin 到 V2-B（candidate_index / candidates/live_cp_v2b / tests / evidence / SHA256SUMS）
```

真机 out 目录（跑 RUNBOOK 时才会出现）：
`v2b/cp-driver/out/v2b-cponly-run1/`、`v2b/stage2/out/v2b-ap-install-1/`、`v2b/out/v2b-menu-test-1/photo/`。

---

## 8. 给 lead 的要点

1. **新 sha**：studio **`5822a911677a986d492ebcba2780d0c4859680e3bd45aeb37a39b8e8cd31e69b`**；golden `2ffa7bd2…`；
   UXC EN `c810ec67…`（158,964 B）/ ZH `611a4b73…`（139,180 B）；driver **`fec1ff20…`**；
   windows 10 / 1241（diff 157 / 792）。
2. **语义**：state=0 → display 8 原厂直通；display 0 假设保留为「固件预设 BOOT_DEFAULT」（默认 neutral boot 下 d0 == d8）；
   1–7 偏绿 G+3.5→G+0.5、9–15 偏品 M+0.5→M+3.5。
3. **下一步**：`v2b/stage2/`（已交付） 重建 AP stage2（appFw 不变 + V2-B UXC 新 sha/size）→ 菜单测试按 RUNBOOK §4：
   `色彩模式 8` 基线 → 1/4/7/9/12/15 → 8b；**先确认 stored=8**；判读用相对 d8 的 R/G、B/G（幅度小，量化为主）。
