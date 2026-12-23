# round7/v2b — V2-B 交叉验收报告（task-75 / R7-Y）

> 2026-12-23 · `v2b-verifier` · **只写 `work/screencolor-port/round7/v2b/verify/`** · **未连相机 / 未做任何设备 IO**
> 复核对象：`round7/v2b/{REPORT.md,RUNBOOK.md}`、`v2b/live/`、`v2b/cp-driver/`、`v2b/stage2/{REPORT.md,RUNBOOK-STAGE2.md,stage2_driver.py,...}`、`round7/{PROFILE-TABLE.md,DECISIONS.md}`。
> 自产：`recompute.py`（95 断言）、`stage2_recompute.py`（111 断言）、`doc_checks.py`（50 断言）、`negative_probes.py`（6 探针）+ `evidence/`。
> 复核方式：**自己从原始字节/源码重算**；不改被审目录（重跑类验证在 `/tmp/r7v2bverify.WjyqrA/ws` 的影子副本里做，见 §1.2）。

---

## 0. 结论

**离线技术验收：PASS；发布门禁：HOLD（4 项必改，全部是文档合并 + 顶层 SHA 重建，不需要改候选字节）。**

| # | 验收项 | 结论 | 关键数字（自算） |
|---:|---|---|---|
| 1 | 新 tint 阶梯表 | **PASS**（1 条量化注释） | 16 行 cfg 严格 0.5 阶梯；neutral boot 实得 gain 逐档=REPORT 表；d8 = 0xA1 / 128,128,128 / gamma 0 / identity / through=1；R/G 主轴单调非降（tie d2=d3、d12=d13）；**B/G 与 G 占比在 d12→d13 有 8-bit 量化回落**（非阻断，见 OBS-1） |
| 2 | 默认 / state 语义 | **PASS** | `BOOT_PROFILE_RAW=7`、`BOOT_TEMP_RAW=4`；`decode_live_state(0)` → temp 4 / color_idx 7 / **display 8 / Stock Neutral**；`compute_active_config(boot,4,7)==boot`；`(boot,4,8)` → (127,128,127) flags 0xA9（非 boot）；旧不变量 `(boot,4,8)==boot` 已不在源码/测试 |
| 3 | 候选 sha / diff / revert / 机器码 | **PASS** | studio `5822a911…`、golden `2ffa7bd2…`；**157 runs / 792 B** = hooks 25 + cave 89 + live_code 678；只 7 hook+cave+live_code 内；state 64×0 未动；`revert==stock` 逐字节；V2-A→V2-B 仅 live_code 76 B = 2 机器码字节 + 74 表字节；两条 `eor` 立即数 7↔8 由 capstone 复核 |
| 4 | UXC | **PASS** | EN `c810ec67…` 158,964 B / ZH `611a4b73…` 139,180 B；独立 UXC-v7 解码（count 3932）：23 个标签全对；0x02008790 新阶梯 / 0x02008778 “模式 8=原厂” / 无旧「0原厂/7固件预设」/ 无 saturation·gamma；inverse == stock 逐字节 |
| 5 | CP driver | **PASS** | `fec1ff20…` pin `5822a911…`；selftest **113/113**、run_tests **42/42 + 41/41**、check ×3 全 PASS；windows **10 / 1241 B** 一致、request 2770 B；6 个独立负例探针（越界候选、state 烘焙、越界窗、改 after、改 sha）全 exit 2 |
| 6 | stage2 / AP | **PASS** | driver `9b058bc1…`；appFw **14 窗/255 B 且 6 个 window JSON 与 stage2-remount 逐字节相同**；UXC EN **3 窗（46+864 @158,100 → 158,964）**、ZH **3 窗（46+880 @138,300 → 139,180）**；request **862 / 1132 / 1148**；自写 applier 18/18 重放；roundtrip 70/70、check 48/48、selftest 96/96、tests 10/10 |
| 7 | RUNBOOK 完整性 / 合并 | **FAIL（必改）** | `v2b/RUNBOOK.md` **仍 16 处 task-74**、无 AP 绝对路径命令、**从未引用** `stage2/RUNBOOK-STAGE2.md`；AP out 路径与 stage2 RUNBOOK 不一致；回滚顺序两份 RUNBOOK 互相矛盾（见 §8 / MF-1..3） |
| 8 | 跨一致性 / 顶层 SHA | **部分（必改 MF-4）** | 候选/UXC sha 在 live manifest / anchors / cp-index / stage2 abi+manifest+windows 全对得上；**顶层 `v2b/SHA256SUMS` 59 条、0 条 stage2 → 缺 77 个 stage2 文件**（+self）；须 lead 重建 |
| 9 | 风险 | **已记录** | tint 最大 d15 R/G ×1.049（Y×0.966）；d1 R/G 0.953；d7/d9 仅 ±0.8%（近噪声）；0 档=d0==d8 假设；d8 仅色温标准时中性；`--force`/`--no-readback` 仍在 driver 里（RUNBOOK 禁用）；详见 §10 |

### 必改项（lead 完成后即可照 RUNBOOK 上机）

| ID | 级别 | 必改内容 | 位置 / 证据 |
|---|---|---|---|
| **MF-1** | **BLOCKING** | `v2b/RUNBOOK.md` 合并 stage2：清掉全部 16 处「待 task-74」；§3.4/3.6/3.9/3.12 换成 `v2b/stage2/stage2_driver.py` 的完整绝对路径命令；§0 流程、§2 预检（加入 stage2 `check`/`selftest`/`run_tests`/`shasum`）、§7 收尾同步；加「AP 部分细则见 `stage2/RUNBOOK-STAGE2.md`」指针；`v2b/REPORT.md` 也仍有 11 处 task-74 待清 + 文件索引缺 stage2 | `RUNBOOK.md` L8,13,18,19,23,35,96,147,149,160,162,168,210,212,247,324；`REPORT.md` L6,25,131,133,191,238,249,250,251,290,309；无 `RUNBOOK-STAGE2` 引用（doc_checks FAIL） |
| **MF-2** | **BLOCKING** | AP `out` 目录统一：`v2b/RUNBOOK.md` 写 `.../round7/v2b/out/v2b-ap-install-1`，`stage2/RUNBOOK-STAGE2.md` 全部命令用 `.../round7/v2b/stage2/out/v2b-ap-install-1`。建议统一成后者（stage2 的 4 条命令已写死它） | v2b L150/162/212/247/353 vs stage2 L25/36/100/140/174/206/289/299（doc_checks FAIL） |
| **MF-3** | **BLOCKING** | 回滚顺序矛盾：`stage2/RUNBOOK-STAGE2.md` §0 第 7–9 行写「冷启动 #3 → AP rbv → 再回滚 CP → 冷启 → CP rbv」，但同一文件 §8 注（L221）与 `v2b/RUNBOOK.md` §0 第 10–12 行写「AP rollback → CP rollback → **共用一次**冷启动 #3 → 两边 rbv」。以**共用一次冷启**为准，改 §0 行 7–9/§8 的“接着…”表述 | stage2 L41–43 vs L218–221；v2b L40–42, L210–252 |
| **MF-4** | **BLOCKING（完整性）** | 顶层 `v2b/SHA256SUMS` 是 task-73 时生成的旧清单：59 条、**0 条 stage2**；实际缺 77 个 stage2 文件（+ 它自己）。在 MF-1..3 文档修改完成后重建顶层 SHA（覆盖 stage2；建议连同 `verify/`），并重跑 `shasum -a 256 -c`；stage2 文档若改，需先重生成 `stage2/SHA256SUMS`（当前 66 条 OK） | `doc_checks`: missing 78 = stage2 77 + SHA256SUMS；`stage2/REPORT.md` §7.5 已自述「顶层不含本目录，需 lead 重生成」 |

**非阻断但建议一并改（文档措辞 / 运行注意）：**

- **OBS-1（措辞）**：验收要求称「gain 单调」——**cfg/`tint_gm` 严格单调、R/G 主轴单调非降成立；但精确 8-bit gain 不是逐通道/逐占比严格单调**：d12=(128,124,128)→d13=(128,124,127) 使 **B/G 1.0323→1.0242**（d14 又回到 1.0325）、**G/(R+G+B) 0.32632→0.32718（+0.09pp）**；G 绝值 d12=d13 并列。原因仅为 8-bit 量化。RUNBOOK 的采样档 d1/4/7/8/9/12/15 的 R/G 与 B/G 排序仍完全单调。建议把 REPORT §1.2 / RUNBOOK §4 的“单调”限定为「R/G 主轴（tint_gm 0.5 阶梯）」，并把 B/G 的 d13 回落加一句备注。
- **OBS-2（风险）**：采样里 **d7（0.992）与 d9（1.008）离 d8 仅 ~0.8%**，与照片噪声同量级；d1↔d4、d4↔d7 等相邻采样档约 1.6–2.4%。判读建议以 d1/d4 vs d12/d15 为主，d7/d9 只作辅助（RUNBOOK §4 的 d1 ≤0.97、d15 ≥1.03 门限合理）。
- **OBS-3（语义）**：d8 只在 **色温 = 标准 (temp_raw 4)** 时中性；temp 0..6 会再叠温轴（d8 @temp0 = (128,118,104)、@temp6 = (116,121,128)）。这是 `compute_active_config` 的设计（温轴对全部档乘系数），RUNBOOK §3.7 已要求「色温 标准 0」。可加一句显式备注。
- **OBS-4（假设）**：**display 0 = BOOT_DEFAULT** 按任务表保留；neutral boot（本构建 `DEFAULT_CONFIG={'in_camera_menu': True}`）下 **d0 与 d8 完全等价**（均 0xA1 128/128/128/gamma0）。非 neutral boot 时 d0==boot≠d8。该假设需机主签字（REPORT §1.3 已写；本轮不改表）。
- **OBS-5（运行）**：`--force` / `--no-readback` 仍存在于 driver（`--force` 可绕过 out 目录新鲜性/重复 rollback 前置保护；`--no-readback` 跳过同会话读回）；RUNBOOK 已明令禁用，**两 runbook 的 bash 块中未出现**（doc_checks 通过）。另 stage2 的 `evidence/` 文件内嵌绝对路径，**不要在影子目录重跑后拿其 evidence 去对原 SHA**（见 §7.4）。
- **OBS-6（文档）**：`stage2/RUNBOOK-STAGE2.md` 的步骤号/标题写「冷启动 #2/#3」，与 v2b 的编号一致；合并时注意保持「#1 CP verify 后、#2 AP install 后、#3 两边回滚后」。
- **OBS-7（旧事实）**：本轮 **未上真机**；V2-B 无照片/无真机证据。上一轮 G4-redo（P3a 候选 `66f3cf78…`）只证明「菜单/色温/gain 15 生效、tint 方向一致但弱、gamma 类不明显」；V2-B 全表走已验的 gain 路径，但**幅度（±0.5–3.5 tint）比 G4-redo 的 tint 档更小**，必须靠照片量化判断（见 §10）。

---

## 1. 复核边界 / 方法

### 1.1 未改被审目录

- 复核开始/结束：`cd round7/v2b && shasum -a 256 -c SHA256SUMS` → **rc=0（59/59 OK）**；`live/SHA256SUMS`（35）、`cp-driver/SHA256SUMS`（19）、`stage2/SHA256SUMS`（66）也全 OK。
- 只写 `round7/v2b/verify/`；没有连相机、没有 USB、没有 root、没有 `/dev/*`、没有写 `round7/v2b` 之外任何**工作区**文件。
- 诚实披露：第一次 `import stage2_abi` 曾在 `stage2/__pycache__/` 生成 1 个 `.pyc`（22:55）；已删（之后 `stage2_recompute.py` 设 `sys.dont_write_bytecode=True`，复核结束 `stage2/` 无新增文件）。`live/__pycache__`（22:40 已有）未变。

### 1.2 重跑在影子副本里做

会写 evidence 的测试（`stage2/tests/run_tests.py`、`cp-driver/run_tests.py` 的 mock、`verify_roundtrip.py`）都在
`/tmp/r7v2bverify.WjyqrA/ws/work/screencolor-port/round7/v2b/` 的副本里运行（`cp -Rc`；workspace 其它目录 symlink 回真实 `ws`）。这样既能真跑，又不会改写被审 `SHA256SUMS`。

- `live/run_tests.py`：**64/64 OK**（影子）；`verify_candidate.py --rebuild` ×2 变体 ×2 次：**44 checks / 0 failed**（影子）。
- `cp-driver/run_tests.py`：**unittest 42/42 + mock 41/41 → RESULT: PASS**（影子，耗时 2m15s）；`selftest` 113/113（真实目录只读跑）。
- `stage2`: `check` 48/48、`selftest` 96/96、`verify_roundtrip.py` 70/70（影子）；`tests/run_tests.py` 影子里 **9/10**，唯一 FAIL 是 `SHA256SUMS -c` —— **原因只是 evidence 内嵌了 `/private/tmp/...` 影子绝对路径**（见 §7.4）。
- 所有上述数字与原始 `evidence/*` 一致（逐项核对过）。

### 1.3 命令 / 产物

| 文件 | 作用 | 断言数 |
|---|---|---:|
| `recompute.py` → `recompute.json` | 表/默认/候选/UXC/立即数 独立重算 | **95/95 PASS** |
| `stage2_recompute.py` → `stage2_recompute.json` | 18 window docs 解析 + 自写 applier 重放 + request 大小 + 跨 pin | **111/111 PASS** |
| `doc_checks.py` → `doc_checks.json` | RUNBOOK 完整性 / 跨一致性 / SHA 覆盖 | 44/50（5 项 doc 必改 + 1 项 sums 缺 stage2） |
| `negative_probes.py` → `evidence/cp-negative-probes.txt` | CP driver 越界拒 6 探针 | **6/6 PASS** |

---

## 2. 验收项 1：新 tint 阶梯表（自算）

### 2.1 cfg 阶梯（`COLOR_PROFILES`，16 行）

| display | cfg | 名称 ZH / EN |
|---:|---|---|
| 0 | `BOOT_DEFAULT` | 固件预设 / Firmware Preset |
| 1 | `tint_gm: -3.5` | 偏绿 G+3.5 |
| 2 | `-3.0` | 偏绿 G+3 |
| 3 | `-2.5` | 偏绿 G+2.5 |
| 4 | `-2.0` | 偏绿 G+2 |
| 5 | `-1.5` | 偏绿 G+1.5 |
| 6 | `-1.0` | 偏绿 G+1 |
| 7 | `-0.5` | 偏绿 G+0.5 |
| **8** | **`{}` absolute** | **原厂直通 / Stock Neutral** |
| 9 | `+0.5` | 偏品 M+0.5 |
| 10 | `+1.0` | 偏品 M+1 |
| 11 | `+1.5` | 偏品 M+1.5 |
| 12 | `+2.0` | 偏品 M+2 |
| 13 | `+2.5` | 偏品 M+2.5 |
| 14 | `+3.0` | 偏品 M+3 |
| 15 | `+3.5` | 偏品 M+3.5 |

全部 16 行 cfg 只含 `tint_gm`（0/8 除外），**无 gamma / contrast / saturation / hue / rgb_gain_q7**；`display == row index`；`raw = 15 − display`（`decode_live_state(encode_live_state(t,c,0))` 对 7×16=112 组合全成立）。

### 2.2 neutral boot 逐档 `compute_active_config(boot, 4, 15−display)` 实得

| d | gain (R,G,B) | flags | R/G | B/G | G 占比 | vs d8: R/G / B/G |
|---:|---|---|---:|---:|---:|---|
| 0 | 128,128,128 | 0xa1 | 1.0000 | 1.0000 | 0.3333 | 1.000 / 1.000 |
| 1 | 122,128,123 | 0xa9 | 0.9531 | 0.9609 | 0.3432 | 0.9531 / 0.9609 |
| 2 | 123,128,123 | 0xa9 | 0.9609 | 0.9609 | 0.3422 | 0.9609 / 0.9609 |
| 3 | 123,128,124 | 0xa9 | 0.9609 | 0.9688 | 0.3413 | 0.9609 / 0.9688 |
| 4 | 124,128,125 | 0xa9 | 0.9688 | 0.9766 | 0.3395 | 0.9688 / 0.9766 |
| 5 | 125,128,126 | 0xa9 | 0.9766 | 0.9844 | 0.3377 | 0.9766 / 0.9844 |
| 6 | 126,128,126 | 0xa9 | 0.9844 | 0.9844 | 0.3368 | 0.9844 / 0.9844 |
| 7 | 127,128,127 | 0xa9 | 0.9922 | 0.9922 | 0.3351 | 0.9922 / 0.9922 |
| **8** | **128,128,128** | **0xa1** | 1.0000 | 1.0000 | 0.3333 | **1.000 / 1.000** |
| 9 | 128,127,128 | 0xa9 | 1.0079 | 1.0079 | 0.3316 | 1.0079 / 1.0079 |
| 10 | 128,126,128 | 0xa9 | 1.0159 | 1.0159 | 0.3298 | 1.0159 / 1.0159 |
| 11 | 128,125,128 | 0xa9 | 1.0240 | 1.0240 | 0.3281 | 1.0240 / 1.0240 |
| 12 | 128,124,128 | 0xa9 | 1.0323 | 1.0323 | 0.3263 | 1.0323 / 1.0323 |
| 13 | 128,124,127 | 0xa9 | 1.0323 | **1.0242** | **0.3272** | 1.0323 / 1.0242 |
| 14 | 128,123,127 | 0xa9 | 1.0406 | 1.0325 | 0.3254 | 1.0406 / 1.0325 |
| 15 | 128,122,127 | 0xa9 | 1.0492 | 1.0410 | 0.3236 | 1.0492 / 1.0410 |

- 16 行与 REPORT §1.2 / RUNBOOK §4 的预测表**逐项一致**；`flags 0xa9 = 0xa0|GAIN(0x08)|THROUGH(0x01)`，无 `FLAG_MAT2`，matrix=identity，gamma=0；d8 `0xa1`，`inspect_cp_live` 的 `state` display 8/temp 4。
- **`d8 中性` 成立**：gain 128/128/128、gamma (0,0,0)、flags 0xA1、gain_en/gamma_en/mat2_en 全 false、through=1、identity。
- **单调性（逐档、精确 8-bit）**：
  - ✔ `tint_gm` 参数：d1..d15 严格 +0.5 阶梯（d1 −3.5 … d15 +3.5）。
  - ✔ **R/G 主轴**：d1 0.9531 → d15 1.0492 单调非降（14 步中 12 步严格，ties d2=d3、d12=d13）。
  - ✔ **G 绝值**：d1..d7=128；d8..d15 = 128,127,126,125,124,124,123,122 非增（d12=d13 并列）。
  - ✘ **G/(R+G+B) 占比**：d12→d13 由 0.32632 升到 0.32718（+0.09pp，量化）；其余非增。
  - ✘ **B/G**：d12→d13 由 1.03226 降到 1.02419，d14 回到 1.03252；其余非降。
  - 结论：按证据 `test_tables.py::test_tint_ladder_monotonic_and_relative_on_boot` 只断言「1–7 的 G 占比 > d0、9–15 < d0」、不要求 16 档逐档严格；**按 RUNBOOK 的采样档（1/4/7/8/9/12/15）R/G 与 B/G 都单调**。见 OBS-1。
- **全 boot × temp sweep**：4 个 boot preset（neutral、demo gamma+tint、warm+soft、contrast+srgb）× 7 个 temp × 16 档 = 448 config：**56/56 组合**满足「d1..d7 G 占比 > d0、d9..d15 < d0」；4 个 boot 在 temp 4 时 `d0==boot`、`d8==encode_boot_config(None)`（中性直通）全成立。
- **d8 非标准色温**：d8 只乘温轴 → temp0 (128,118,104)、temp1 (128,121,110)、temp2 (128,123,116)、temp3 (128,126,122)、temp5 (122,124,128)、temp6 (116,121,128)；故「d8 原厂直通」仅在 **色温标准 0** 成立（RUNBOOK §3.7 已要求；见 OBS-3）。

---

## 3. 验收项 2：默认 / state 语义（自算）

| 检查 | 实得 |
|---|---|
| `BOOT_PROFILE_RAW` / `BOOT_TEMP_RAW` | **7 / 4**（源码常量，也是 live code 立即数 7） |
| `bk4_wanted()` | `{0x02cf0476: 04, 0x02cf0477: 07}` |
| `decode_live_state(bytes(64))` | `temp_idx 4` (`Standard (0)`), `color_idx 7`, **`display 8`**, `profile_label_en Stock Neutral`, `zh 原厂直通`, `dirty 0 clean` |
| `decode_live_state(zeros) == decode_live_state(encode_live_state(4,7,0))` | ✓ |
| `compute_active_config(neutral_boot, 4, 7)` | `808080b1000000000000000100000000000000010000000000000001` = `encode_boot_config(neutral_boot)` → **== boot**（flags 0xA1, 128/128/128, gamma 0） |
| `compute_active_config(neutral_boot, 4, 8)` | gain **(127,128,127)** flags **0xA9**；`!= boot`（= d7 偏绿 G+0.5） |
| 旧不变量 `(boot,4,8)==boot` | demo boot 上 **false**（旧语义已废）；源码/测试 grep 无 `compute_active_config(...,4,8)==encode_boot_config` 形式断言 |
| demo boot 的 d8/d0/d15 | d8==neutral `encode_boot_config(None)`；d0==boot；d15!=boot（三者正确） |

---

## 4. 验收项 3：候选（studio / golden）

### 4.1 哈希/大小

| 项 | 实得 sha256 | 大小 |
|---|---|---:|
| stock (Studio) | `7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306` | 18,085,024 |
| **studio211 candidate** | **`5822a911677a986d492ebcba2780d0c4859680e3bd45aeb37a39b8e8cd31e69b`** | 18,085,024 |
| golden201 candidate | **`2ffa7bd2aac069c72d5985b419f0a5b47d256559f0ea699b94c2ef04d79d2a95`** | 18,085,024 |
| 上一版 V2-A (studio/golden) | `319411a9…` / `f269fec7…` | — |
| live_code neutral / demo | `2ee6ef3c…400bf` / `788f833d…de600` | 1044 B |
| anchors | `sha256_neutral` / `sha256_demo` 与上一致；`boot_profile_raw=7`、`default_display=8` | — |

`sha(cand)`、manifest `output.sha256`、`inspect_cp_live` 与上完全一致；`anchors` 两个 live_code sha 亦一致。

### 4.2 独立 diff 几何（stock vs candidate，自己逐字节扫）

| 区 | offset | 长度 | changed |
|---|---:|---:|---:|
| 7 hooks（`0xBC5EA, 0x4515A8, 0x4516E2, 0xAD975A, 0xAD9808, 0xAD9E60, 0xADA6FA`）| 各 4 | 28 | **25**（4+3+3+4+4+4+3）|
| cave | `0xB273E0` | 176 | **89** |
| live_code | `0xB274E0` | 1044 | **678** |
| live_state | `0x4800` | 64 | **0**（candidate==stock==64×0） |
| **合计** | | | **792 B / 157 最大连续段** |

- 所有 changed byte ⊂ 7 hooks ∪ cave ∪ live_code；`bad=[]`；两变体相同。
- **state 不动**：`cand[0x4800:0x4840] == stock[...] == bytes(64)`；`sha= f5a5fd42…`（零块）；allowed 9 区不含 state（`cp-driver` 的 `allowed_change_regions` = 7 hook + cave + live_code = 1248 B）。
- **revert**：`patch_cp_live(cand, enabled=False) == stock` 逐字节（两变体）。
- **rebuild**：`patch_cp_live(stock, {'in_camera_menu': True}) == cand` 逐字节（两变体）。
- **inspect**：flags `0xA1`、gain 128/128/128、gamma (0,0,0)、through=1、no MAT2、state display 8/temp 4/dirty 0。
- **V2-B vs V2-A**：仅 live_code 内 76 B 不同（2 B 机器码 + 74 B lookup 表）；hooks/cave/state 逐字节相同。两个变体同样。
- **机器码只 2 个立即数变**（capstone，Thumb-2，live_code+0x12 与 +0x98 处 32-bit 指令）：
  - `live_code+0x12`（立即数字节 +0x14，VA `0xC2F4F2`）：V2-A `eor r1, r1, #7`（`81f00701`）→ V2-B **`eor r1, r1, #8`**（`81f00801`）—— `compute_active` 的 `15^BOOT_PROFILE_RAW`：`15^8=7` → `15^7=8`。
  - `live_code+0x98`（立即数字节 +0x9a，VA `0xC2F578`）：V2-A `eor r3, r3, #8`（`83f00803`）→ V2-B **`eor r3, r3, #7`**（`83f00703`）—— IPC handler 的 `value ^ BOOT_PROFILE_RAW`：8→7。
  - 568 B code 里仅这 2 字节不同（`['0x14','0x9a']`）；其余 74 B 为 lookup 表（0x238 之后 temp/profile 表）。

---

## 5. 验收项 4：UXC

| 项 | EN | ZH |
|---|---|---|
| stock | `9609ba79…` 158,100 B | `35f7f7ed…` 138,300 B |
| **V2-B candidate** | **`c810ec672b5a16ce68c9936cdde48073ed140aad23b5675a97559512a75062fd`** **158,964 B** | **`611a4b73dfe5fbe173c37cbe2ddcc1eb2e8f46c408d02c8e65969de628069925`** **139,180 B** |

- 我用**自己写的 UXC-v7 解码器**（非模块 `decode_uxc`）：magic `uxc\x07…`，group=4，count=**3932**，base=7880；23 个 relabel ID 全部解出且等于 `UXC_LABELS_*`；两语言 studio==golden==stage2 candidates 逐字节。
- **0x02008790 新阶梯**：EN `0 Preset / 8 Stock / 1-7 Green: G+3.5, G+3, G+2.5, G+2, G+1.5, G+1, G+0.5 / 9-15 Magenta: M+0.5, M+1, M+1.5, M+2, M+2.5, M+3, M+3.5`；ZH `0固件预设 / 8原厂直通 / 1-7偏绿：G+3.5、G+3、G+2.5、G+2、G+1.5、G+1、G+0.5 / 9-15偏品：M+0.5、M+1、M+1.5、M+2、M+2.5、M+3、M+3.5`。**0=固件预设、8=原厂直通** 正确。
- **0x02008778**：ZH「…标准色温加**模式8**为原厂」/ EN「…profile **8** is stock」。
- **无旧残留**：23 个 relabel 串中无 `0原厂`/`7固件预设`/`模式0`/`0 Stock`/`7 Preset`/`profile 0` 等旧语义；无 `饱和度`/`saturation`/`伽马`/`gamma`/`对比度`/`contrast` 字样；旧 V2-A 三条原句（0x02008777/778/790）在候选文件中**字节级不存在**。
- **inverse == stock 逐字节**：把 23 个 index 指针（46 B，2 段：3836..3877 + 3886..3889）指回 before_pointer 并截到 158,100 / 138,300 → `sha==stock`；模块 `invert_uxc` 结果同。prefix 里除这 46 B 指针外无改动。
- 23 个新串（含沿用 P3a 的 20 条）都追加在尾部（+864 / +880 B）；与 stage2 windows 的 append 窗一致（§7）。

---

## 6. 验收项 5：CP driver

| 项 | 结果 |
|---|---|
| 驱动 sha | `fec1ff20…` ✓（`fec1ff2078f5d0f801aec61d4049d6cee8b45528180bbe76349fef97b39fbaa1`） |
| pin | `candidate_index.live_cp_v2b.sha256 == 5822a911…`；windows.json candidate sha 同；`changed_bytes=792`, `diff_span_count=157`, `window_count=10`, `window_bytes=1241` |
| windows 表 | 10 窗 / 1241 B：7 hook×4 + cave 176 + live_code 1020 + 17；changed = 4+3+3+4+4+4+3 + 89 + 675 + 3 = 792；uncovered allowed = 7 B；allowed 总 1248 |
| selftest（真目录，只读） | **113/113 PASS**（重跑） |
| run_tests（影子） | **unittest 42/42 + mock-session 41/41 → RESULT: PASS** |
| check ×3（--candidate / --candidate-name / --windows） | 全 PASS：`candidate=live_cp_v2b sha256=5822a911… windows=10 bytes=1241 diff_runs=157 diff_bytes=792` |
| request | 128 + 10×16 + 2×1241 = **2770 B**（install / rollback 都 2770）；expected before/after、逐窗、FNV 由 selftest 覆盖 |
| 越界拒（独立探针，6/6） | ① 候选 0x100 翻 1 bit → exit 2，`diff runs outside ALLOWED_CHANGE_REGIONS: 0x100+1`；② 候选 0x4820=1 → exit 2，`live_state file page 0x4800..0x4840 is not stock-zero`；③ 窗 offset→0x100 → exit 2 `windows_invalid`；④ after_hex 篡改 → exit 2 `window[0] after_sha256 mismatch`；⑤ candidate.sha→0 → exit 2；⑥ 真候选 → exit 0 PASS |
| 安全 | 无相机 IO（只读/离线自测）；所有写入仅 allowed 10 窗；state 不在 allowed |

---

## 7. 验收项 6：stage2 / AP（V2-B 新 UXC 重算窗口）

### 7.1 pin / 哈希

| 文件 | sha256 | 大小 |
|---|---|---:|
| `stage2_driver.py` | **`9b058bc1ee9f2bcca70953c27580b02047cfbea57c66a0db730281a1b3881f8b`** | — |
| `stage2_abi.py` | `90aefad32fbe85cda17b02731b2ecc6e0a503717f96a25d8b707191bafd30b99` | — |
| `stage2_manifest.json` | `f70da1a99ce1ad3e8d86ce018d8cb74fca63b229705a4100226323763d0da6f4` | — |
| `a7apwrite.so` / `a7remountprobe.so` | `8ee1254f…b6415` / `92b5a6c4…fd63d`（与 stage2-remount 同） | 17,056 / 9,560 |
| `candidates/uxc_en.uxc` / `uxc_zh.uxc` | 同 V2-B UXC（§5） | 158,964 / 139,180 |
| `stock/uxc_en.bin` / `uxc_zh.bin` | stock（§5） | 158,100 / 138,300 |
| appFw stock → candidate (studio) | `10eee311…` → `262977cd9ff7108452a9ffb9fb5724e7138b05b1315897134e527e447389c58c` | 99,960,744 |
| appFw golden | `6848096a…` → `205b1297…` | 99,960,744 |

`stage2_abi.TARGETS['appfw']` 的 studio/golden candidate sha 均未变；`stage2_abi` 中 UXC candidate sha/size == 上面 V2-B 值（158,964 / 139,180）；`manifest.v2b_cp_live.studio211.sha256 == 5822a911…`、golden == `2ffa7bd2…`，`v2b_uxc_sha256` 两件 == V2-B UXC。

### 7.2 windows（18 个 JSON，自算解析 + 自写 applier）

| variant/target | install | rollback | zero-change | 几何 |
|---|---|---|---|---|
| appFw | **14 窗 / 255 B** | 14 / 255 | 14 / 0 | sizes 99,960,744 不变；**6 个 appFw window JSON 与 `round7/stage2-remount/windows/` 逐字节相同** |
| uxc_en | **3 窗**：46 B 编辑（3836→42、3886→4）+ **864 B append @158,100**；after 910 / before 46 | 3 窗（910→46，truncate 864） | 2 窗 / 46 B / 0 | **158,100 → 158,964**（+1 ext2 块） |
| uxc_zh | **3 窗**：46 B 编辑（同址）+ **880 B append @138,300**；after 926 / before 46 | 3 窗（926→46，truncate 880） | 2 窗 / 46 B / 0 | **138,300 → 139,180**（块数不变） |

- 18 个 doc 全过 `stage2_abi.validate_windows_doc()`；我的自写结构检查（排序/不重叠/hex 长度/越界）也全过。
- **自写 applier**（不调用 `apply_windows`）重放 **18/18**：install → candidate/after_sha；rollback → stock；zero-change → stock；另 reverse(install) → stock；sha+size 全对。
- append 窗字节 == candidate 尾（EN 158,100:158,964 864 B；ZH 138,300:139,180 880 B）；23 个 UXC index 指针编辑全部落在两个编辑窗内（3836..3878 + 3886..3890）。
- appFw 六窗与 V2-A stage2-remount 逐字节相同 → **appFw 确实未变**；UXC 12 窗是 V2-B 新几何（V2-A 旧 pin `42e73a39…` 158,980 已被换掉）。
- **request 大小（`stage2_abi.build_request` 自算）**：安装/回滚：appFw **862**、uxc_en **1132**、uxc_zh **1148**（总 3,142 B）；zero-change 862/252/252（1,366 B）。与 `evidence/check.txt` L8–22/30 一致。

### 7.3 测试

| 套件 | 结果 | 备注 |
|---|---|---|
| `stage2_driver.py check` | **48/48 PASS** | 影子重跑；与 evidence 相同 |
| `stage2_driver.py selftest` | **96/96 PASS** | 影子重跑 |
| `tools/verify_roundtrip.py` | **70/70 PASS** | 影子重跑（写影子 evidence） |
| `tests/run_tests.py`（原 evidence） | **10/10 PASS** | 原 `evidence/run_tests.txt`：host_test 50/50、worker_host 183/183、remount_probe 34/34、driver_mock 92/92、ELF 57/57、roundtrip 70/70、SHA256SUMS-c |
| 影子重跑 `tests/run_tests.py` | **9/10**（仅 SHA256SUMS-c FAIL） | 原因＝影子绝对路径进入 evidence；见 §7.4 |

### 7.4 关于影子重跑 9/10 的说明（非缺陷）

`run_tests.py` 先把 `selftest.txt/check.txt/...` 等重写进 `evidence/`，再做 `SHA256SUMS -c`；这些 evidence 里**内嵌了当前工作树的绝对路径**（如 `manifest schema :: /private/tmp/r7v2bverify…/stage2_manifest.json`）。在影子目录重跑，内容与原件 diff 只在路径（把影子路径归一化后 **65/66** 个文件 sha 与原件 `stage2/SHA256SUMS` 完全相同；余下 1 个 `run_tests.txt` 只差 `SHA256SUMS -c` 的 PASS/FAIL 一行）。在原目录重跑不会变路径、内容确定性一致；原 evidence 的 10/10 与原件 `shasum -a 256 -c SHA256SUMS`（66/66 OK，我重跑过）可信。
→ 给 lead 的注意：**不要从副本/改名目录重跑 stage2 `run_tests.py` 后拿其 evidence 去对原 SHA**；在原目录重跑后请重生成 sums。

---

## 8. 验收项 7：RUNBOOK 完整性 / 合并（**FAIL — 4 项必改**）

已核实 **存在** 的正确内容（v2b/RUNBOOK.md）：CP 段命令全绝对路径、bash 块无 `...`/`$` 变量（doc 检查通过）；AP verify `--expect candidate` **必跑**（§3.6）；`回滚 AP → 回滚 CP` 的先后（§0 行 10 → §3.9/§3.10）；停手条件齐全（§6）；「**stored setting 不是 8 → 先把 色彩模式 设 8**」（§3.7）；`--wbi-drop`；不使用 `--force`/`--no-readback`（且这些 flag 不在任何 bash 块内）。stage2/RUNBOOK-STAGE2.md 的 AP 4 条命令全绝对路径、`--expect candidate` 必跑、判读/停手齐全。

**但合并没有发生（task-74 的交付没有被并进主 RUNBOOK）：**

1. **v2b/RUNBOOK.md 仍 16 处 `task-74`**（行 8,13,18,19,23,35,96,147,149,160,162,168,210,212,247,324）：
   - 行 13–19 状态表：「AP 部分待 task-74」「§3.4/3.6/3.9 用 task-74 的新 stage2_driver，本文件暂不写死其路径/命令」；
   - 行 147–151 §3.4 标题「AP install — 待 task-74 stage2 rebuild（现在不要执行）」；
   - 行 160–166 §3.6 / 行 210–214 §3.9 / 行 247 的 AP verify/rollback/rbv 仍是「用 task-74 的 stage2_driver.py …」的**占位文字，不是可照抄命令**；
   - 行 96 预检仍说 AP 的 `check` 待交付后加入；行 324 仍写「按 task-74 的 stage2 报告判读」。
2. **v2b/RUNBOOK.md 从未提到 `stage2/RUNBOOK-STAGE2.md`**（grep 0 命中）→ 无合并指针；读者无从知道 AP 命令在 `.../stage2/RUNBOOK-STAGE2.md`。
3. **AP `out` 目录冲突**：v2b RUNBOOK：`.../round7/v2b/out/v2b-ap-install-1`（L150/162/212/247/353）；stage2 RUNBOOK 所有命令用：`.../round7/v2b/stage2/out/v2b-ap-install-1`（L100/140/174/206/289）。照主 RUNBOOK 会得到与 AP 文档不同的 out 路径（**建议统一为 stage2 的路径**，因为 4 条完整命令都写死它）。
4. **回滚顺序自相矛盾**：stage2 RUNBOOK §0 行 41–43 写「6 AP rollback → **7 冷启动 #3** → 8 AP rollback-verify → 9 接 v2b §3.10–3.12：回滚 CP → **冷启** → CP rbv」；同一文件 §8 注（L221）却写「冷启动 #3 是 AP 与 CP **共用**的一次（AP rollback → CP rollback → 冷启动 → AP rbv + CP rbv）」，与 v2b RUNBOOK §0 行 40–42 / §3.9–3.12 一致。**以共用一次为准**：应先 AP rollback → CP rollback → 冷启动 #3 → 两边 rbv；行 41–43 与 L218「接着…→ §3.11 冷启动 #3」需要改写。
5. `v2b/REPORT.md` 亦陈旧：11 处 task-74（行 6,25,131,133,191,238,249,250,251,290,309），文件索引（§7）无 stage2，状态仍写「AP 部分待 task-74」；应补 stage2 交付段（driver/window/request/tests 数字）并移除占位。
6. （非阻断）注释：RUNBOOK 仍说「本轮只写 /cp/... 与（task-74 的）/usr 三件」等——随 1 一起清。

---

## 9. 验收项 8：跨一致性 / 顶层 SHA

### 9.1 内容一致性（PASS）

- candidate sha `5822a911…`：live manifest `output.sha256` == cp-index `live_cp_v2b.sha256` == cp windows `candidate.sha256` == stage2 manifest `v2b_cp_live.studio211.sha256` ✓；golden `2ffa7bd2…`：live golden manifest == stage2 manifest ✓。
- UXC EN `c810ec67…` / ZH `611a4b73…`：live manifest == stage2 abi `TARGETS` == stage2 manifest `v2b_uxc_sha256` == stage2 windows install `after_sha256` == stage2 candidates == live out UXC ✓。
- appFw candidate `262977cd…`：live manifest `appFw.candidate_sha256` == stage2 manifest appfw == stage2 abi `studio211_candidate_sha256` == stage2 windows == `deliveries/.../port/live-ap/out/studio211/appFw-menu.so` ✓；`stage2_abi` 本身**不** pin CP candidate（只 manifest 的 `v2b_cp_live` pin，元数据）——我已检查，不构成不一致。
- anchors `sha256_neutral`/`sha256_demo` == 候选 live_code / 重建 demo live_code 的 sha；`round7_policy` = 7/8 ✓。
- stage2 windows 的 UXC 编辑窗完整覆盖 23 个 index 指针（46 B）；append 字节 == candidate tail；appFw 六窗 == V2-A 逐字节（未变）✓。
- `stage2_manifest.driver.sha256/abi_sha256/worker/probe_worker` == 实际文件；`stage2_driver.py` `WS` 深度 `parents[4]` 与 v2b 位置匹配（check/selftest 在真实/影子均能跑通）。

### 9.2 顶层 `v2b/SHA256SUMS`（**FAIL — 必须 lead 重建**）

- 现状：**59 条**（`REPORT.md`, `RUNBOOK.md`, `measure_plate.py`, 20×cp-driver, 36×live）；**0 条 `stage2/`**。
- 实际 `v2b/` 下（除 `verify/`、`__pycache__`、`.DS_Store`）：缺 **77 个 stage2 文件** + `SHA256SUMS` 本身（它不覆盖自己）= 78；即 `stage2/` 整个目录（`README/REPORT/RUNBOOK-STAGE2/SHA256SUMS/windows/candidates/stock/tools/tests/evidence/...`）当前**不在顶层清单**。`stage2/SHA256SUMS` 自洽（66 条，`shasum -c` 全 OK）；`live`（35 文件 + 自身 = 36 顶层条目）、`cp-driver`（19 文件 + 自身 = 20 顶层条目）也自洽。
- 现有 59 条本身全 OK（我复核 rc=0）；所以是**覆盖缺失**，不是内容错。
- 重建时机：**在 MF-1..3 改完 REPORT/RUNBOOK 后**，顶层覆盖整个 v2b（至少 stage2；建议把 verify/ 也纳入），再 `cd round7/v2b && shasum -a 256 -c SHA256SUMS` 全 OK。若改了 stage2 的文档，要先重生成 `stage2/SHA256SUMS`。

---

## 10. 验收项 9：风险（如实）

1. **幅度很小**（核心）：neutral boot 下最大 d15 仅 R/G ×1.049（+4.9%）、B/G ×1.041、Y×0.966；d1 R/G ×0.953（−4.7%）、B/G ×0.961。两端 d1↔d15 R/G 相差 ~10.1%。**采样档步进**：d1→d4 +1.64%、d4→d7 +2.42%、d7→d8 +0.79%、d8→d9 −0.79%、d9→d12 +2.42%、d12→d15 +1.64%。**d7/d9 ~±0.8% 与照片噪声同量级**（RUNBOOK §4 已提醒量化；建议判读以 d1/d4 vs d12/d15 为主；d1≤0.97、d15≥1.03 的幅度门限合理）。
2. **量化**：见 OBS-1 —— 精确 8-bit 的 B/G、G 占比在 d12→d13 有小回落（0.8% / 0.09pp）；R/G 主轴与 G 绝值仍单调。若机主/lead 把「逐档 gain 单调」当硬门，应明确以 R/G 主轴为准（或改措辞），不需要改表。
3. **display 0 假设**：0=BOOT_DEFAULT（任务表 unspecified 保留旧「固件预设」语义）。neutral boot 下 d0==d8；非 neutral boot 时 d0==boot≠d8。**需机主签字**；若机主期望 0=原厂直通 → 重签表+重建（贵但低风险）。
4. **d8 中性依赖色温标准**：见 OBS-3。RUNBOOK §3.7 要求「色温 标准 0」；若误留非标准色温，d8 会带温偏（不是缺陷）。
5. **stored setting 残留**：AP helper 冷启后会把 stored 0x7d3 值发 CP 覆盖 state → 只有 stored(菜单)=8 才 display 8。RUNBOOK §3.7 已写「先设 8」；本轮无法离线证明 stored 值（需真机菜单确认）。
6. **`--force` / `--no-readback`**：driver 仍存在（`--force` 绕过 out 新鲜性/重复 rollback 保护；`--no-readback` 跳过同会话读回）。两 RUNBOOK 禁止且 bash 块不含；**上机前请 lead 再提醒机主不要加**。
7. **AP 写风险（沿用）**：`/usr` 全分区临时 remount rw（窗口内不要断电/拔线）；ext2 无 journal；UXC EN 需分配 **1 个新数据块**（155→156，i_blocks 312→314；free 59,908 块 / inode group 41 有 6,144 空块）；ZH 不分配；appFw 不变（14/255）。remount 失败 worker 返回 status 22/23 未写/已写后回 ro 失败——RUNBOOK 停手条件覆盖。
8. **G2 仍仅书面（D3）**：无 Pico→fastboot 演练；出问题只能 MSC 回滚/回 lead。**D5 异介质第二份备份**已完成（`D5-OFFMEDIA-BACKUP.md`：/Volumes/Samsung 1250/1250 OK）。
9. **全离线**：V2-B 未上真机、无 V2-B 照片；上一轮 G4-redo 只验了较早 P3a 候选（tint 方向一致但弱、gamma 类不明显、15 强红）。V2-B 改用全 tint 阶梯（走已验 gain 路径），但仍需真机照片量化才能确认方向/排序/幅度。
10. **EVF/HDMI/录制隔离**：未验（D5→P5）；本轮不宣称。
11. **文档陈旧**（MF-1..4）：机主若现在照 `v2b/RUNBOOK.md` 做，会卡在「待 task-74」的 AP 空位，或把 AP out 目录记错、回滚顺序理解不一致 → **必须先修再上机**。

---

## 11. 复现（我在 verify/ 里跑过的命令）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/verify"

/usr/local/bin/python3 recompute.py                  # 95/95 PASS → recompute.json
/usr/local/bin/python3 stage2_recompute.py           # 111/111 PASS → stage2_recompute.json
/usr/local/bin/python3 doc_checks.py                 # 44/50 PASS → doc_checks.json (6 条 FAIL = MF-1..4 的 5 条 doc + 1 条 sums)
/usr/local/bin/python3 negative_probes.py            # 6/6 PASS → evidence/cp-negative-probes.txt

# 影子副本（/tmp/r7v2bverify.WjyqrA/ws）内重跑，stdout 已存 evidence/：
#   live/run_tests.py → 64 tests OK
#   live/verify_candidate.py --dir out/{studio211,golden201} --rebuild  → 44 checks, 0 failed (×2 次)
#   cp-driver/run_tests.py  → unittest 42/42, mock 41/41, RESULT: PASS
#   cp-driver/cp_only_driver.py selftest → 113/113 PASS
#   stage2/stage2_driver.py check → 48/48 PASS; selftest → 96/96 PASS
#   stage2/tools/verify_roundtrip.py → 70/70
#   stage2/tests/run_tests.py → 9/10 (SHA256SUMS-c 影子路径伪差；见 §7.4)

cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b"
shasum -a 256 -c SHA256SUMS                                  # 59/59 OK (但缺 stage2，见 §9.2)
(cd live && shasum -a 256 -c SHA256SUMS)                     # 35/35 OK
(cd cp-driver && shasum -a 256 -c SHA256SUMS)                # 19/19 OK
(cd stage2 && shasum -a 256 -c SHA256SUMS)                   # 66/66 OK
```

**只读 / 不碰相机**：以上全部离线；无 `/dev/*`、无 USB、无 sudo。

---

## 12. 自产文件索引（`round7/v2b/verify/`）

```
verify/
├── VERIFY-REPORT.md            ← 本文件
├── verdict.json                ← 机器可读裁决
├── recompute.py / recompute.json            ← 95 断言：表/默认/候选/立即数/UXC
├── stage2_recompute.py / stage2_recompute.json  ← 111 断言：18 windows 自写重放/request/跨 pin
├── doc_checks.py / doc_checks.json          ← 50 断言：RUNBOOK 合并/跨一致性/SHA 覆盖
├── negative_probes.py                        ← CP driver 越界拒 6 探针
├── SHA256SUMS                                ← 本目录清单（生成于最后）
└── evidence/
    ├── recompute-stdout.txt, stage2-recompute-stdout.txt, doc-checks-stdout.txt
    ├── live-run-tests-rerun.txt, live-verify-{studio211,golden201}-rerun{1,2}.txt
    ├── cp-selftest-rerun.txt, cp-run-tests-rerun.txt, cp-check-{candidate,name,windows}-rerun.txt
    ├── cp-negative-probes.txt
    ├── stage2-check-rerun.txt, stage2-selftest-rerun.txt, stage2-roundtrip-rerun.txt,
    └── stage2-run-tests-rerun.txt
```

核验基线（复核开始/结束）：`v2b/SHA256SUMS` 59/59 OK；`stage2/SHA256SUMS` 66/66 OK；`live` 35/35；`cp-driver` 19/19；被审目录内容未变（唯一例外：见 §1.1 的 `stage2/__pycache__` 已清）。
