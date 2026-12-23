# A7CR 机内屏幕校色（V2-B）· 验证记录

> 记录日期：2026-12-24（Asia/Shanghai）· 适用：**仅 Studio 2.11 build pair** · **研究预发布**
> 配套：[使用与上机说明](SCREEN-COLOR.zh-CN.md) · [方案与研究](../research/screen-color/README.md) · [数据](../research/screen-color/data/README.md) · [screen_color 包索引](../screen_color/README.md) · [V2-B 独立交叉验收原件](../screen_color/verify/VERIFY-REPORT.md)

这份记录回答三个问题：**V2-B 离线验了什么、真机验了什么、哪些没有验**。全部数字可回到 `research/screen-color/data/` 的 JSON 与 `screen_color/` 的原始证据；未做仪器测量，所有颜色数字都是照片相对比。

---

## 0. 结论摘要

| 范围 | 结果 |
|---|---|
| **V2-B 离线**（候选 / 表 / UXC / 窗口 / 驱动） | **PASS** — live `64/64`；`verify_candidate --rebuild` `44 × 2 变体 × 2 次`；CP driver `113/113` + `42/42` + `41/41`；stage2 `check 48/48` + `selftest 96/96` + `tests 10/10` + `roundtrip 70/70`；`v2b/SHA256SUMS` 164 条 `shasum -c` OK |
| **V2-B 独立交叉验收**（`v2b/verify/` 原件） | **`PASS_WITH_REQUIRED_FIXES` / `release_gate = HOLD_UNTIL_REQUIRED_FIXES`** — 重算 `95/95`、stage2 重算 `111/111`、负例探针 `6/6`；`doc_checks 44/50`。4 项必改（MF-1..4）**全是文档/清单层、不改候选字节**；lead 随后已修（RUNBOOK 合并、AP out 路径统一、回滚顺序统一、顶层 SHA 重建 164 条 OK），之后 V2-B 才上真机（`doc_checks` 未重数） |
| **V2-B 真机** | **写入 → CP verify → AP install → AP verify → 菜单测量 = PASS**；**回滚尚未执行**（`cponly-result.json` / `s2-result.json`：`verdict=PASS`、`final_state=candidate`、`rollback=null`、无 rollback run）；**回滚待机主执行**，步骤见使用说明 §5.8–5.14 |
| 更早真机（round7 前序） | **G3 探针 PASS**（整屏青）；**CP-only PASS**；**AP install PASS**；首次 G4 **FAIL**（复盘：CP 当时是 stock）；G4-redo **部分**（菜单/色温/强红生效；gamma 争议未裁决）；V2-A 建成但**未上机** |

**一句话**：V2-B 的候选字节、窗口、驱动与引擎表已经离线验证并被独立复核；真机已验证写/读回一致、菜单出现、色温 7 档与 V2-B 16 档 tint 阶梯可实时生效（R/G 顺序单调、幅度与预测差 ≤1.2pp）；**回滚尚未完成**，G2 恢复仅纸面，EVF/HDMI/录制未单独验证。

---

## 1. 对象与 build pair

| 项 | 值 |
|---|---|
| 机身 | ILCE-7CR（A7CR），机身固件 **Studio 2.11** |
| 工作树 | `work/screencolor-port/round7/v2b/`（V2-B 构建、写驱动、verify）；仓库快照 `screen_color/` |
| 上游 | Jack（QAQLeonard/a7c2-tools）PR #123 head `3a9b6f9569ddaac17707aec5c056b212c0b30977` 的 A7CR 移植 |
| 生效面 | 后屏 LCD（slot 0），机内实时菜单；不改 EVF 目标、不改 NOR、不写 `/setting` |
| 菜单 | `设置 > ★可访问性 > 屏幕色彩调节`：开关（`0x7d1`，voice lock 恒关）+ 色温（`0x7d2` 7 档）+ 色彩模式（`0x7d3` 16 档）；第 4 行 `长按切换`（`0x7d4`）无关 |

**V2-B 写入/候选（studio 2.11）**：
- `cpapp-menu.bin` `5822a911677a986d492ebcba2780d0c4859680e3bd45aeb37a39b8e8cd31e69b`（18,085,024 B）；golden 2.01 `2ffa7bd2…`；**10 窗 / 1,241 B**，**157 diff runs / 792 B**（hooks 25 + cave 89 + live_code 678），`live_state` 64 B 全零未动，`revert == stock` 逐字节。
- appFw `10eee311…` → `262977cd…`（**14 窗 / 255 B**）；UXC EN `9609ba79…` → `c810ec67…`（158,964 B，46+864 追加）；UXC ZH `35f7f7ed…` → `611a4b73…`（139,180 B，46+880 追加）。
- 完整哈希见 [hashes.json](../research/screen-color/data/hashes.json)。

---

## 2. 离线验证（V2-B）

### 2.1 候选 / 表 / UXC 的独立重算（verifier，`95/95`）

独立复核者从原始字节与源码重算（不采信 builder 的报告）：

| 验收项 | 结论 | 关键数字（自算） |
|---|---|---|
| 16 档 tint 阶梯表 | PASS | cfg 严格 `tint_gm` 0.5 阶梯；neutral boot 实得 gain 逐档与表一致；d8 = flags `0xB1` / 128,128,128 / gamma 0 / identity / through=1；R/G 主轴单调非降（tie d2=d3、d12=d13） |
| 默认 / state | PASS | `BOOT_PROFILE_RAW=7`、`BOOT_TEMP_RAW=4`；`decode_live_state(0)` → temp 4 / color_idx 7 / **display 8 / Stock Neutral**；`compute_active_config(boot,4,7) == boot`（`0xA1` 128/128/128）；`(boot,4,8)` → 127,128,127（= d7 偏绿 G+0.5） |
| 候选 / diff / revert | PASS | studio `5822a911…`、golden `2ffa7bd2…`；**157 runs / 792 B** 全在 7 hook + cave + live_code 内；state 64×0；`revert==stock`；`rebuild==candidate`；V2-A→V2-B 只 76 B（2 字节 `eor` 立即数 7↔8 + 74 B 表） |
| UXC | PASS | EN `c810ec67…` 158,964 B / ZH `611a4b73…` 139,180 B；独立 UXC-v7 解码（count 3932）；23 个标签全对；`0x02008790` 新阶梯、`0x02008778` 「模式 8 为原厂」；无 saturation/gamma 旧词；`inverse == stock` 逐字节 |
| CP driver | PASS | `fec1ff20…` pin `5822a911…`；windows 10 / 1,241 B、request 2,770 B；6 个独立负例探针（越界候选、state 烘焙、越界窗、改 after、改 sha、真候选）—— **6/6 PASS**（5 个 exit 2 拒绝、真候选 exit 0） |
| stage2 / AP | PASS | driver `9b058bc1…`；appFw 14/255（6 个 window JSON 与 stage2-remount 逐字节同）；UXC EN 3 窗（46+864 @158,100 → 158,964）、ZH 3 窗（46+880 @138,300 → 139,180）；request 862/1132/1148 B；自写 applier 重放 18/18；roundtrip 70/70 |
| 风险 | 已记录 | tint 最大 d15 R/G ×1.049（Y×0.966）；d1 R/G 0.953；d7/d9 仅 ±0.8%（近噪声）；d0 假设；d8 仅标准色温中性；`--force`/`--no-readback` 仍存在但 RUNBOOK 禁用 |

### 2.2 测试套件（V2-B 工作树自测 + 独立复核）

| 套件 | 结果 | 证据（`screen_color/` 内） |
|---|---|---|
| `live/run_tests.py` | **64/64 OK**（anchors 11 + live_engine 22 + tables 17 + contract 14） | `live/evidence/test-results.txt` |
| `live/verify_candidate.py --rebuild` | **44 checks / 0 failed**，× 2 变体（studio211 / golden201）× 2 次 | `live/evidence/verify-{studio211,golden201}-run{1,2}.txt` |
| `cp-driver/cp_only_driver.py selftest` | **113/113 PASS** | `cp-driver/evidence/selftest.txt` |
| `cp-driver/run_tests.py` | unittest **42/42** + mock-session **41/41** → PASS | `cp-driver/evidence/run-tests.txt` |
| `cp-driver check`（candidate / candidate-name / windows） | 全 PASS（`windows=10 bytes=1241 diff_runs=157 diff_bytes=792`） | `cp-driver/evidence/check-*.txt` |
| `stage2/stage2_driver.py check` | **48/48 PASS** | `stage2/evidence/check.txt` |
| `stage2/stage2_driver.py selftest` | **96/96 PASS** | `stage2/evidence/selftest.txt` |
| `stage2/tests/run_tests.py` | **10/10 步 PASS**（含 SHA256SUMS -c） | `stage2/evidence/run_tests.txt` |
| `stage2/tools/verify_roundtrip.py` | **70/70 PASS**（apply/rollback/zero-change/reverse） | `stage2/evidence/roundtrip.txt` |
| 独立 verifier 重算 | **95/95**（表/默认/候选/UXC/立即数）+ **111/111**（stage2 窗口/请求/跨 pin） | `screen_color/verify/VERIFY-REPORT.md` |
| 独立 verifier 负例探针 | **6/6** | 同上 §6 |
| `v2b/SHA256SUMS` | **164 条** `shasum -a 256 -c` 全 OK（含 77 条 stage2、28 条 verify） | 本次发布前只读复跑 |
| `v2b` 顶层 `verify` 原件 | `PASS_WITH_REQUIRED_FIXES` / `HOLD_UNTIL_REQUIRED_FIXES` | `screen_color/verify/verdict.json` |

**边界**：以上全部是离线/软件层。它们证明候选字节、窗口、哈希、引擎数学与驱动安全校验正确，**不等于** ISP 对每个字段的解释都被证明。真机菜单测量（§3.6）才是验收信号。

### 2.3 交叉验收的 4 项必改（MF-1..4）与处置（如实）

`v2b/verify/VERIFY-REPORT.md` 的结论是 **`PASS_WITH_REQUIRED_FIXES` / release_gate HOLD**，不是 PASS。4 项必改都**不涉及候选字节**：

| ID | 内容 | 处置 |
|---|---|---|
| MF-1 | `v2b/RUNBOOK.md` 未并入 stage2（16 处 task-74 占位、无 AP 命令）；REPORT 也陈旧 | lead 已合并（发布时为 0 处 task-74；引用 `RUNBOOK-STAGE2.md` 2 处） |
| MF-2 | 两份 RUNBOOK 的 AP out 目录不一致 | 统一为 `.../v2b/stage2/out/v2b-ap-install-1`（发布时 7 处） |
| MF-3 | 回滚顺序措辞冲突（冷启共用 vs 各自冷启） | 统一为「AP rollback → 冷启 #3 → AP rbv → CP rollback → 冷启 #4 → CP rbv」（G4-redo 实测过） |
| MF-4 | 顶层 `v2b/SHA256SUMS` 只 59 条、缺 stage2（77 文件） | lead 重建为 164 条（含 stage2 77 + verify 28），`shasum -c` 全 OK |

**诚实说明**：`doc_checks` 的 **44/50** 是修正前的审计快照（6 条 FAIL = 上面 4 项在文档/清单上的 5 条 + 1 条 SHA 覆盖）。lead 在 2026-12-23 23:01 修完后，**没有重新跑一遍 doc_checks 计数**；发布前本记录只读复核了：`task-74` 0 处、`RUNBOOK-STAGE2` 引用 2 处、统一 out 路径 7 处、顶层 SHA 164 条 `shasum -c` 全 OK（`v2b/verify/verdict.json` 保持原件未改，所以仍是 HOLD 字样）。**V2-B 真机是在这些修改之后进行的。** lead 的处理记录原件见 [`screen_color/verify/MF-RESOLUTION.md`](../screen_color/verify/MF-RESOLUTION.md)（原文 `VERIFY-REPORT.md` / `verdict.json` 保留、未重写）。

非阻断观察（verifier OBS，已在 §6 边界里体现）：8-bit 量化使 d12→d13 的 B/G 有 0.8% 回落、G 占比 +0.09pp；d7/d9 近噪声；d8 仅标准色温中性；d0 假设；driver 仍保留 `--force`/`--no-readback` 但 RUNBOOK 明令禁用。

---

## 3. 真机验证

### 3.1 G3 探针（state 页可写）— PASS（青屏）

- 候选 `g3_state_probe` `6e5c6e96704ac9f3a2190da5c068485cb52c2975234adc9f6342e10f5c080b98`（10 段 / 81 B，只写 4 个 gain hook + 0xC2F240 probe 块；写 `0x10C800+0x20 = 1`）。
- 2026-12-23 15:27–15:41 CST：write → wbi_drop → 冷启 → verify（readback = 候选）→ rollback → 冷启 → rollback-verify → **`ROLLED_BACK` / stock**。
- 判读：**读回 == 1 → 应用 gain (64,128,128) → 整屏变青**。照片 `IMG_6362/6363/6364.HEIC`（固定 WB）在候选态窗口内，亮区 (139,246,244) 强青。→ **`0x10C800` 运行期可写**（离线 MMU 推断得到真机确认）。

### 3.2 CP-only（live 引擎装上、state=0 中性）— PASS

- 候选 `live_cp_v2` = `66f3cf78769c85f114aaaac2475a84796afb621856b3fd0c293ee20ff1c4d117`（round7 P3a live；10 窗 / 1,241 B，826 changed bytes）。
- 2026-12-23 17:53–18:09 CST：write → wbi_drop → 冷启 → verify（readback = 候选）→ rollback → 冷启 → rollback-verify → **`ROLLED_BACK` / stock**。
- 结果：7-hook live 引擎装上、state=0 → 屏幕**保持 stock 观感**、无偏色/黑屏/崩溃。照片 `IMG_6376/6377/6378` 中性。→ 可进入 AP install。

### 3.3 首次 AP install + G4：菜单出现但无变化 → **FAIL**（复盘：CP 当时是 stock）

- 2026-12-23 19:05–19:26 CST：AP install PASS（appFw `262977cd…` + UXC `42e73a39…`/`62942a0f…`）；菜单出现、各值可改、`0x7d1` 无法打开（voice lock 预期）；**选 15 / 暖+4 / 冷−2 → 屏幕无变化** → **G4 FAIL**。
- 复盘（`round7/g4-diag/G4-DIAGNOSIS.md`，高置信）：CP-only 验收后 CP 已 **ROLLED_BACK 回 stock**，此后没有 CP 重装；这次 AP install 只写 nflasha15 的 3 个 AP 目标（appFw + 2×UXC）。**CP 是 stock 时，屏幕 gain 没有任何 live 引擎可改** → 「无变化」不能证明 AP→CP 链路断，是**流程/runbook 缺口**。此后 AP 也回滚了。
- 修正：**先 CP live 重新装上 → 冷启 → verify → 再 AP install → 冷启 → verify → 菜单**（即 G4-redo 与 V2-B 的顺序）。

### 3.4 G4-redo：菜单 / 色温 / 强红生效；gamma 争议 → 部分成功（20 张固定 WB 照片）

2026-12-23 20:0x–20:3x CST，out（工作树 `round7/` 下）`cp-only/out/cponly-run2` + `stage2-remount/out/s2-ap-install-2`；CP live `66f3cf78…` 重装 → 冷启 verify → AP install → 冷启（**本次 AP verify 未跑**，流程小疏漏）→ 菜单测试 → 回滚，两个 rollback-verify PASS → `ROLLED_BACK / stock`。20 张照片 `IMG_6389..6408`，iPhone 固定 WB（EXIF 20 张全同：1/46 s、ISO250、f/1.6、WhiteBalance=manual）。

**色温 4 张（灰板 ROI）— 生效**（相对标准）：

| 照片 | 菜单 | temp_ab | gain | R/G 绝对 | B/G 绝对 | R/G ×标准 实测 | 预测 | B/G ×标准 实测 | 预测 | 灰板 Y 绝对 | Y×标准 实测 | 预测 |
|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 6389 | 标准 | 0 | 128,128,128 | 0.8971 | 1.1711 | 1.000 | 1.000 | 1.000 | 1.000 | 88.76 | 1.000 | 1.000 |
| 6390 | 暖+2 (A2) | +5.0 | 128,123,116 | 0.9262 | 1.1262 | **1.0324** | 1.0407 | **0.9617** | 0.9431 | 86.08 | 0.9698 | 0.9653 |
| 6391 | 暖+4 (A4) | +10.0 | 128,118,104 | 0.9663 | 1.0606 | **1.0771** | 1.0847 | **0.9056** | 0.8814 | 84.08 | 0.9473 | 0.9306 |
| 6392 | 冷−2 (B2) | −5.0 | 116,121,128 | 0.8604 | 1.2417 | **0.9591** | 0.9587 | **1.0603** | 1.0579 | 82.93 | 0.9343 | 0.9410 |

→ 方向、序、幅度全对；R/G 误差 ≤1.4pp，B/G ≤2.5pp。

**tint / 绝对 gain 档（未填充灰格，P3a 表）— 生效，幅度即设计**：d1 0.9785 vs 0.9766；d2 0.9519 vs 0.9531；d3 1.0225 vs 1.0240；d4 1.0441 vs 1.0492；d12 1.0121 vs 1.0313（R/G 预测）。B/G 误差 ≤0.6pp。**d15 强红**：整屏 R/G 0.9195 vs 大灰板 0.8739（×1.052，被白字截断压扁）；标题/底部抗锯齿中调 R/G ×1.17–1.26（预测 1.455）→ 明显变红 ✓。

**gamma / contrast 8 档 — 与静态审计冲突（未裁决）**：用「未填充灰格」亮度 Y（等效码值≈444）相对 d0 实测：d5 `1.270`、d6 `1.047`、d8 `0.972`、d9 `1.003`、d10 `1.035`、d11 `0.884`、d13 `1.192`、d14 `0.858`；**8 档符号都与 v=196 预测一致，Spearman=1.000（v 300–504）**，幅度≈预测@v≈350–450（最佳 v≈350，rms log 3.1%）。而 `gamma-audit` 静态结论是「`display_parameter_dispatch` 在 G4-redo 菜单路径没被调用 → gamma 未应用」（中高置信，排除法）。两者未用主菜单灰板 1 发裁决；**用户此后选择全 tint 的 V2-B，不再依赖 gamma 路径**。
- 噪声底：d0 与 d7 两个中性档在未填充灰格上 d7/d0 = 0.9863（Y，−1.4%）、R/G 0.9103 vs 0.9037（−0.7%）→ 单张 JPEG 约 ±1–2%。
- 「整屏亮度 34.7→39.1 单调漂移」是**误读**：来自滑块填充格 0→15 个（≈106→225）；排除灰条后 39.3–41.3 平、桌面参考 ±2%、EXIF 20 张一致。→ 不能用整屏均值判 gamma。

### 3.5 诊断与取舍

- `g4-diag2/photo-analysis`：20 张照片定量（上文数字）。
- `g4-diag2/gamma-audit`：静态审计（gamma 唯一入口 `0x558D34` 未被 call；gain 有不经 dispatch 的路径）→ 给出 `gamma_at_gain` 等修复候选（未上机）。
- `g4-diag2/rebalance`：V2-A 强化表（tint ±5/±10、gamma/contrast 加强）→ `round7/v2` 建成（studio `319411a9…`、golden `f269fec7…`，UXC 不变）；**V2-A 从未上机**，被 V2-B 取代。
- `g4-diag2/menu-semantics`、`tint-asymmetry`：两轴语义、4 暖 2 冷由来、tint 参数、组合式（`compute_active_config`）。
- `g4-diag2/switch-0x7d1`：0x7d1 总开关分析（机理 + S-A 设计 + 交叉验证 `71/71` + Unicorn `13/13`；结论 `CONDITIONAL_GO`）；**未 build、未上机**，0x7d1 仍恒关。
- **V2-B 的决定**：用户要求「16 档 tint 阶梯、8=原厂直通、默认 8」→ `round7/v2b` 构建；`BOOT_PROFILE_RAW` 8→7；UXC 3 条文案改（新 sha/size）；V2-A 及其 UXC 标废。

### 3.6 V2-B 真机（核心）

2026-12-23（CST）23:27–23:46；out（工作树 `round7/v2b/` 下）：`cp-driver/out/v2b-cponly-run1/`、`stage2/out/v2b-ap-install-1/`；照片（工作树，未随仓库发布）：`out/v2b-menu-test-1/photo/IMG_6413..6419`。

| 阶段 | 时间（UTC / CST） | 结果 | 关键读回 |
|---|---|---|---|
| CP write（`--wbi-drop`） | 15:27:28–15:28:10Z / 23:27–23:28 | **PASS**（exit 0） | before `7ae3e710…` → after **`5822a911…`**；writes=10、readback=10/1241 B、rollback_status=0；request 2,770 B |
| 冷启动 #1 | — | 完成 | MSC `054c:0e86` |
| CP verify | 15:30:58–15:31:24Z / 23:30–23:31 | **PASS** | readback = `5822a911…`、`equal_expected=true`；`cponly-result.json` → `verdict=PASS`、`final_state=candidate`；**后屏仍 stock 观感**（state=0 → display 8） |
| AP install（`--wbi-drop`） | 15:31:47–15:33:03Z / 23:31–23:33 | **PASS**（exit 0） | appFw `262977cd…` 14/255 B；UXC EN `c810ec67…` 158,964（3 窗；readback 910 B）；UXC ZH `611a4b73…` 139,180（3 窗；926 B）；3 个 remount 均 `status=0`、rw/ro verified=1 |
| 冷启动 #2 | — | 完成 | MSC `054c:0e86` |
| AP verify `--expect candidate` | 15:40:59–15:41:56Z / 23:40–23:41 | **PASS** | 三件 readback = 候选（sha/size 全对）；`s2-result.json` → `verdict=PASS`、`final_state=candidate` |
| 菜单测量 | 23:42–23:43 CST | **PASS**（见下表） | 7 张滑块页照片 `IMG_6413..6419`；`slider-measurements.json` `verdict="V2-B tint ladder works"` |
| 回滚 | — | **尚未执行** | `cponly-result.json` / `s2-result.json` 的 `rollback` 字段为 `null`、`final_state=candidate`；**无 rollback run** |

**V2-B 菜单测量**（滑块页，7 张；未填充灰格位置归一化到 d0；同 run 没有 d8 照片，**基线 = d0**；d15 整屏去滑块）：

| d | 设定 | 实测 R/G ×d0 | 预测 R/G | Δ（pp） | 实测 B/G ×d0 | 预测 B/G | Δ（pp） |
|---:|---|---:|---:|---:|---:|---:|---:|
| 1 | 偏绿 G+3.5 | **0.9451** | 0.953 | −0.79 | 0.9802 | 0.961 | +1.92 |
| 4 | 偏绿 G+2 | **0.9574** | 0.969 | −1.16 | 0.9971 | 0.977 | +2.01 |
| 7 | 偏绿 G+0.5 | **0.9924** | 0.992 | +0.04 | 1.0224 | 0.992 | +3.04 |
| 0 | 固件预设（=d8） | 1.0000 | 1.000 | 0 | 1.0000 | 1.000 | 0 |
| 9 | 偏品 M+0.5 | **1.0173** | 1.008 | +0.93 | 1.0121 | 1.008 | +0.41 |
| 12 | 偏品 M+2 | **1.0354** | 1.032 | +0.34 | 1.0512 | 1.032 | +1.92 |
| 15 | 偏品 M+3.5 | **1.0431**（整屏去滑块） | 1.049 | −0.59 | 1.0170 | 1.041 | −2.40 |

- **R/G 顺序完全单调**：`d1 < d4 < d7 < d0 < d9 < d12 < d15` ✓；幅度与预测差 ≤1.16pp（d4 最大）→ **V2-B tint 阶梯生效**。
- **B/G**：方向在 d1/d4（绿侧 <1）与 d9/d12（品侧 >1）一致；**d7（1.0224）与 d15（1.0170）偏离预测方向**；偏差 0.41–3.04pp。**B/G 噪声大，仅作辅助，不作主判据**。
- d7/d9 步进只有 ~0.8%，在照片噪声底附近；d1/d4 与 d9/d12/d15 是主信号。
- 原始摘要：[out/v2b-menu-test-1/README.md](../screen_color/out/v2b-menu-test-1/README.md) · [slider-measurements.json](../screen_color/out/v2b-menu-test-1/slider-measurements.json) · 结构化副本：[v2b-menu-test.json](../research/screen-color/data/v2b-menu-test.json)。

---

## 4. 量化表（V2-B 预测）

neutral boot、相对 d8 原厂直通（`d8=1.000`）；由 V2-B 引擎重算，完整表见 [v2b-table.json](../research/screen-color/data/v2b-table.json)：

| d | 设定 | cfg | gain (R,G,B) | R/G | B/G | Y×d8 |
|---:|---|---|---|---:|---:|---:|
| 1 | 偏绿 G+3.5 | `tint_gm −3.5` | 122,128,123 | 0.9531 | 0.9609 | 0.9872 |
| 4 | 偏绿 G+2 | `tint_gm −2.0` | 124,128,125 | 0.9688 | 0.9766 | 0.9917 |
| 7 | 偏绿 G+0.5 | `tint_gm −0.5` | 127,128,127 | 0.9922 | 0.9922 | 0.9978 |
| **8** | **原厂直通** | `{}` absolute | 128,128,128 | 1.0000 | 1.0000 | 1.0000 |
| 9 | 偏品 M+0.5 | `tint_gm +0.5` | 128,127,128 | 1.0079 | 1.0079 | 0.9944 |
| 12 | 偏品 M+2 | `tint_gm +2.0` | 128,124,128 | 1.0323 | 1.0323 | 0.9777 |
| 15 | 偏品 M+3.5 | `tint_gm +3.5` | 128,122,127 | 1.0492 | 1.0410 | 0.9659 |

（全 16 档：d0=固件预设=d8；d2=d3 的 R 同为 123；d12→d13 B/G 回落 0.8%；clamp 全表未触发。）
色温 7 档的 gain/R/G/B/G 见 [v2b-table.json](../research/screen-color/data/v2b-table.json) 的 `temp_steps`；7×16 全 112 格见 [v2b-grid-7x16.json](../research/screen-color/data/v2b-grid-7x16.json)。

---

## 5. 验证状态表（V2-B，截至记录时）

| 项目 | 状态 | 证据 |
|---|---|---|
| 离线候选 / 表 / UXC / 窗口 / 驱动 | **PASS** | §2；`screen_color/verify/VERIFY-REPORT.md` |
| 独立交叉验收（verifier） | **PASS（带 4 项文档级必改，已由 lead 处置）** | `screen_color/verify/verdict.json` |
| CP write → 冷启 → CP verify | **PASS** | `screen_color/cp-driver/out/v2b-cponly-run1/` |
| AP install → 冷启 → AP verify | **PASS** | `screen_color/stage2/out/v2b-ap-install-1/` |
| 菜单测量（7 档 R/G） | **PASS** | `screen_color/out/v2b-menu-test-1/` |
| **回滚**（AP rollback → 冷启 → AP rbv → CP rollback → 冷启 → CP rbv） | **待执行**（`rollback=null`，`final_state=candidate`） | 步骤见[使用说明](SCREEN-COLOR.zh-CN.md) §5.8–5.14；完成判据：两个 result → `ROLLED_BACK` / `final_state=stock`，readback = stock |

---

## 6. 诚实边界（逐条）

1. **V2-B 回滚尚未执行**：记录止于菜单测量，`verdict=PASS`、`final_state=candidate`、`rollback=null`；没有 `ROLLED_BACK` 记录。**不要写「V2-B 已回滚」**；回滚由机主随后按使用说明执行，预期结果为 `ROLLED_BACK / stock`。
2. **菜单照片是滑块页，不是主菜单大灰板**：`measure_plate.py`（主菜单灰板法）**未用于这次 V2-B 测量**（找不到大灰板）；改用「色彩模式 slider 未填充灰格」位置归一化法。G4-redo 的色温用的是灰板 ROI（另一套口径）。两套口径不能混比。
3. **同 run 没有 d8 照片，基线用 d0**：d0（固件预设）在 neutral boot 下与 d8 逐字节相同，所以可用；但这是**依赖 d0 假设**的基线。
4. **无仪器测量**：单张 iPhone JPEG/档；G4-redo 20 张固定 WB/曝光（EXIF 已核对一致），**V2-B 7 张的 WB/EXIF 未在测量摘要里逐张记录**；屏幕有环境反射。所有色度是相对比，不是分光/色度计读数。
5. **B/G 噪声大**：V2-B 的 B/G 偏差 0.41–3.04pp，d7/d15 与预测方向不符 → 只用 R/G 主轴判读；d7/d9 仅 ±0.8% 步进，在噪声底附近。
6. **d15 方法特殊**：d15 没有未填充格，用「整屏去滑块」的 R/G = 1.0431（预测 1.049）；比 d1/d4/… 的未填充格法更粗。
7. **幅度小**：V2-B 全 tint 阶梯每档 0.5（最大 d15 R/G ×1.049、d1 ×0.953）；肉眼不一定「明显」，必须量化。这不是失败，是设计。
8. **`display 0 = 固件预设` 是假设**：机主未指定 0 的语义，按原「固件预设（BOOT_DEFAULT）」保留；neutral boot 下 d0==d8；若改 boot，只有 absolute 档（0/8）不变。需要机主签字确认。
9. **`0x7d1` 开关仍恒关**：voice lock（speech gate + 3 setter clamp + helper 占位）保持；总开关 S-A 分析完成（`71/71` + Unicorn `13/13`、`CONDITIONAL_GO`），**未 build、未上机**。
10. **G2 仅纸面**（D3=A 书面接受）：没有已验证的 Pico→fastboot 恢复演练/路径；除 MSC 回滚外没有已验证的恢复渠道。
11. **EVF 未单独验证；录制 / HDMI / 其他输出未验证**；只声称后屏 LCD（slot 0）在菜单内的实时变化。
12. **gamma 机制冲突未裁决**：photo-analysis（灰格 Y 同号、Spearman 1.0）与 gamma-audit（dispatch 未被调用）矛盾；未做「主菜单 d5 灰板」的 1 发裁决。V2-B 不用 gamma，只走 gain 路径。
13. **V2-A 从未上真机**：G4-redo 用的是 round7 P3a 表 `66f3cf78…`（不是 V2-A `319411a9…`）。V2-A 只是建成后被 V2-B 取代；不要把它当作已验候选。
14. **G4-redo 有流程疏漏**：AP verify `--expect candidate` 当时未跑（write 的 in-session readback 与 rollback-verify PASS 仍在）；G4 第一次 FAIL 是「CP 已回滚为 stock 就 AP install」的顺序错误，不是 AP→CP 链路断。
15. **交叉验收原件是 HOLD**：`v2b/verify` 的 verdict 是 `PASS_WITH_REQUIRED_FIXES` / `HOLD_UNTIL_REQUIRED_FIXES`；MF-1..4 已在验收后由 lead 以文档/清单方式修复（不改候选字节），但 `doc_checks` **未重数**（44/50 是修正前快照）；发布前只读复核了修复状态与 `shasum -c`（164/164 OK）。
16. **只适用于 Studio 2.11 build pair**（stock cpapp `7ae3e710…` / appFw `10eee311…` / UXC `9609ba79…` `35f7f7ed…`）；不要用于 2.70 或其他版本。
17. **离线验证 ≠ ISP 验收**：文件级/窗口级/数学级正确与真机菜单测量分别记录；电脑预览、模型、哈希都不替代机身实测。照片证据只覆盖 7 个采样档（1/4/7/0/9/12/15），其余 9 档是模型预测，未单独拍照。
18. **8-bit 量化**：相邻档的 gain 偶有同分量；按 R/G 主轴与采样档判读。全表无 clamp。
19. **工作树依赖**：`screen_color/` 是产物快照；driver 依赖工作树（`work/live/orch`、`round3/g1`、worker、pmca、stock cpapp、stage2 的 99.9MB stock appFw cache）未随仓库发布；`live/` 的 tests / `verify_candidate` 也向上找 `analysis/a7cr_tar` + `work/screencolor-port`（clone 里会报 `A7CR workspace root not found`）。**clone 后唯一可直接跑的是 `cd screen_color && shasum -a 256 -c SHA256SUMS`（153/153）**。完整工作树内 `live/run_tests.py` 64/64；在完整工作树内从本快照 `live/` 跑因未收 golden201 为 57 pass + 7 error，`verify_candidate --dir out/studio211` 40/40、`--rebuild` 44/44。

---

## 7. 复现与数据索引

- 机器可读摘要：[validation-summary.json](../research/screen-color/data/validation-summary.json)（离线计数、真机时间线、状态、边界）。
- 预测表：[v2b-table.json](../research/screen-color/data/v2b-table.json)、[v2b-grid-7x16.json](../research/screen-color/data/v2b-grid-7x16.json)。
- 实测：[v2b-menu-test.json](../research/screen-color/data/v2b-menu-test.json)、[g4-redo-measurements.json](../research/screen-color/data/g4-redo-measurements.json)。
- 哈希：[hashes.json](../research/screen-color/data/hashes.json)。
- 原件：`screen_color/verify/VERIFY-REPORT.md` + `verdict.json`（独立交叉验收）；`screen_color/cp-driver/out/v2b-cponly-run1/`、`screen_color/stage2/out/v2b-ap-install-1/`（实机 run 的 JSON/events/result）；`screen_color/out/v2b-menu-test-1/`（菜单测量摘要）；`screen_color/live/evidence/`、`cp-driver/evidence/`、`stage2/evidence/`（测试输出）。
- 照片：`IMG_6413..6419`（V2-B 滑块页）与 `IMG_6389..6408`（G4-redo）**未随仓库发布**；它们在原工作树 `round7/v2b/out/v2b-menu-test-1/photo/` 与 `round7/g4-redo-photos/`。

**clone 后只读复算**：`cd screen_color && shasum -a 256 -c SHA256SUMS`（153/153 OK）—— 这是 clone 里唯一可直接跑的检查。`live/` 的 verify/tests 需完整工作树（`analysis/a7cr_tar` + stock cpapp/nflasha15）；在工作树内 `verify_candidate.py --dir out/studio211` = 40/40（`--rebuild` 44/44）；`run_tests.py` 因本包未收 golden201 = 57 pass + 7 error（原树 64/64，见 `live/evidence/test-results.txt`）。driver 不能从 clone 跑（见[使用说明](SCREEN-COLOR.zh-CN.md) §1）。完整预检/真机命令见[使用说明](SCREEN-COLOR.zh-CN.md) §4–§5（工作树路径）。
