# `screen_color/` — A7CR 机内屏幕校色 **V3**（16 档 tint 阶梯 · 验收完成 · 产物快照）

> 2026-12-24 · round7 发布包（task-92 · R7-V3-PUB-B）· 适用：**仅 Studio 2.11 build pair** · 研究预发布（research preview）
> 来源：`work/screencolor-port/round7/v3/`（V3 构建 + 2026-12-24 真机 run）；设计上游：Jack PR #123（head `3a9b6f95`）的 A7CR 移植。
> 本目录是 **GitHub 产物快照**（可复算源码 + 候选 + 驱动 + 验收记录）；`publish-v3/MANIFEST.json` 为提交清单。
> **V3 是 V2-B 的升级替代**；V2-B 已废（仅保留在 git 与 `round7/v2b/` 历史中），**不要混用**。

---

## 0. 先读

| 你想知道 | 读 |
|---|---|
| 这是什么、怎么上机 / 回滚（完整操作 + 判读表 + 停手条件） | [`docs/SCREEN-COLOR.zh-CN.md`](../docs/SCREEN-COLOR.zh-CN.md) |
| 验证过什么、没验证什么（离线 + 真机 + 边界） | [`docs/SCREEN-COLOR-VALIDATION.zh-CN.md`](../docs/SCREEN-COLOR-VALIDATION.zh-CN.md) |
| 数学、state 布局、16 档表、取舍与历史 | [`research/screen-color/README.md`](../research/screen-color/README.md) |
| **最终验收记录**（真机时间线 / 未做清单） | [`ACCEPTANCE.md`](ACCEPTANCE.md) |
| 真机执行手册（含回滚步骤；本轮止于 AP verify） | [`RUNBOOK.md`](RUNBOOK.md) |
| 16 档离线预测表（**无 V3 实测**） | [`EXPECTED-TABLE.md`](EXPECTED-TABLE.md) |
| 独立交叉验收原件（V3，离线 206 checks） | [`verify/VERIFY-REPORT.md`](verify/VERIFY-REPORT.md) · [`verify/verdict.json`](verify/verdict.json) · [`verify/RESOLUTION.md`](verify/RESOLUTION.md) |
| 构建/验收长报告（含 sha 台账与复现） | [`REPORT.md`](REPORT.md) |

> ### ⚠️ 运行前提（重要，先看）
>
> **`screen_color/` 是 GitHub 产物快照，不是 clone 后可独立运行的工具链。**
> 两个写驱动（`cp-driver/cp_only_driver.py`、`stage2/stage2_driver.py`）与 `v3/` 源**逐字节一致**（sha 被钉死），
> 它们在 import 期按 `HERE.parents[4]` 解析**工作树根**，并 import **未随本仓库发布** 的：
> `work/live/orch/{protocol,backend,run_dump,...}.py`、`round3/g1/{g1_driver.py,g1write.so,wbi.so}`、
> `work/live/worker/a7cr-partdump.so`、`repo-a7c2/src/fl23/vendor`（pmca USB 库）、`work/screencolor-port/round2/g0`；
> 默认 `--stock` 也指向工作树 `work/screencolor-port/cp/cpapp-b.bin`（stock cpapp **不随包重分发**）。
> **因此从 clone 直接 `python3 screen_color/cp-driver/cp_only_driver.py ...` 会 ImportError**（实测：`No module named 'g1_driver'`；
> `stage2_driver.py` → `No module named 'protocol'`）。**真机执行请按 `docs/SCREEN-COLOR.zh-CN.md` 的完整工作树路径**
> （`.../work/screencolor-port/round7/v3/...`；同包内 [`RUNBOOK.md`](RUNBOOK.md) 是当时的实测命令原件，含工作树绝对路径）。
> 证据 JSON / 日志里保留的也是工作树路径（**原样收录，未改写**）。
>
> **连 `live/` 的测试/复算工具也依赖工作树**：`tests/_helpers.py`、`build_candidate.py`、`verify_candidate.py` 会向上找
> `analysis/a7cr_tar` + `work/screencolor-port`，并读 stock `work/screencolor-port/cp/cpapp-b.bin`、`work/live/out/parts/nflasha15.bin`；
> 从 GitHub clone 直接跑会 `A7CR workspace root not found`。**本包保证的是：sha 可校验、源码可读、候选字节可在完整工作树内复算。**
> 在完整工作树内（本包当前所在位置）实测：`live/verify_candidate.py --dir out/studio211` → **43 checks, 0 failed**；
> `--rebuild` → **47 checks, 0 failed**；`live/run_tests.py` → **65 tests, 7 errors**，7 个 error 全部是
> `FileNotFoundError: .../out/golden201/...`（**本包未收 golden201**；v3 原树 65/65 见 `live/evidence/test-results.txt`）。
> `cp-driver` / `stage2` 的 tests/selftest 另需工作树依赖与 `stage2/build/stock_cache/appfw.bin`（**build/ 不在本包**，见 §5）。

---

## 1. 最终状态（截至 2026-12-24 打包时）

| 项 | 状态 |
|---|---|
| **V3 真机** | **CP V3 write → 冷启 → verify PASS**；**AP V3 install → 冷启 → verify PASS**（2026-12-24 02:33–02:49 UTC；详见下表与 [`ACCEPTANCE.md`](ACCEPTANCE.md)） |
| **菜单拍照测试** | **按机主指示跳过** → 无照片、无 `measure_plate` 量化、无逐档肉眼记录；**不声称菜单测试 PASS**；tint 阶梯幅度未做真机量化确认 |
| **验收** | **V3 验收完成**（机主 2026-12-24 宣布）；离线独立交叉验收 206/206（`verify/VERIFY-REPORT.md`；4 条文档同步见 `verify/RESOLUTION.md`） |
| **设备状态（记录时）** | **V3 candidate 已装、未回滚** —— CP `7e6b3763…`、appFw `262977cd…`、UXC `fdee59ba…` / `39b84476…`；`rollback=null`（回滚由机主自行按 `RUNBOOK.md` §3.9–3.14 执行） |
| **写入前起点** | AP + CP 均 stock（V2-B 已于 2026-12-24 09:35–09:41 CST 回滚）；证据见 `RUNBOOK.md` 起点表（v2b out 不进本包） |
| **适用版本** | **仅 Studio 2.11 build pair**：stock `/cp/cpapp-b.bin` `7ae3e710…`、`/usr/lib/appFw.so` `10eee311…`、UXC EN `9609ba79…`（158,100 B）/ ZH `35f7f7ed…`（138,300 B）。**不要用于 2.70 / 其他版本** |
| **离线测试** | live **65/65**；`verify_candidate --rebuild` **47×2×2**；CP driver selftest **113/113** + unittest **42/42** + mock-session **41/41**；stage2 check **48/48** + selftest **96/96** + `tests/run_tests.py` **10/10 步** + roundtrip **70/70**；独立 verify **206/206** |
| **边界** | 不写 NOR / `/setting` / nflasha1 / live_state；Matrix2 永久停用（through=1，无 sat/hue/gamma 档）；d0 与 d8 在 neutral boot 下数值相同；EVF / HDMI / 录制未单独验证；无仪器测色；G2 仅纸面（D3=A 书面接受） |

### 1.1 V3 真机时间线（2026-12-24，UTC；CST = UTC+8）

| 步 | UTC 时段 | 结果 | 证据（本包内） |
|---|---|---|---|
| 1 | 02:33:13–02:33:42 | **CP V3 write PASS**：after **`7e6b3763…`**；10 窗 / 1241 B；`write PASS`、同会话 readback OK | `cp-driver/out/v3-cponly-run1/cponly-write.json` |
| 2 | 02:33:42–02:34:01 | **WBI drop PASS**（CP） | `cponly-wbi-drop.json` |
| 3 | — | 冷启动 #1 → 0e86 | — |
| 4 | 02:36:08–02:36:32 | **CP verify PASS**：readback `7e6b3763…`；`PASS / candidate` | `cponly-verify.json`、`cponly-result.json` |
| 5 | 02:37:50–02:39:02 | **AP V3 install PASS**：appFw `262977cd…` + UXC EN `fdee59ba…`（158,972 B）+ UXC ZH `39b84476…`（139,172 B） | `stage2/out/v3-ap-install-1/s2-write.json` |
| 6 | 02:39:02–02:39:20 | **WBI drop PASS**（AP） | `s2-wbi-drop.json` |
| 7 | — | 冷启动 #2 → 0e86 | — |
| 8 | 02:48:52–02:49:46 | **AP verify PASS**：三件 = candidate；`PASS / candidate` | `s2-verify.json`、`s2-result.json` |
| 9 | — | **菜单拍照测试：跳过**（机主指示）→ 无照片 | `out/v3-menu-test-1/README.md`、`ACCEPTANCE.md` |
| 10 | — | **回滚：未执行**（`rollback=null`；机主自行执行） | `cponly-result.json` / `s2-result.json` |

**实机 out 原样**：`cp-driver/out/v3-cponly-run1/` 与 `stage2/out/v3-ap-install-1/` 是实机 run 原件（JSON **未改**）。
两者 `verdict=PASS`、`final_state=candidate`、`rollback=null`；**回滚未执行 → 无 rollback 文件**。
`cp-driver/out/v3-cponly-run1/README.md`（打包补充的说明，第 10 个文件，非 run 产物）注明源目录 9 个 run 文件与缺 rollback 的原因。
**不要复用这两个 out 目录**：driver 会拒非新鲜 out 目录（`--force` 被 RUNBOOK 禁用）；新一次上机用新 out 名。

---

## 2. V3 是什么（一页）

A7CR 机内「色温 / 色彩模式」两行（复用 Setup → Accessibility 的 Screen Reader **Speed**/**Volume** 属性，**0x7d2/0x7d3**）经 AP helper → BB IPC `0x0164` → CP live 引擎（**7 hook + 176 B cave + 1044 B live_code + state 0x10C800**）实时生效：

- **色彩模式 16 档（V3 = 机主 2026-12-24 新映射；`display` = 菜单显示数字，内部 `raw = 15 − display`）**：

| d | 中文 / EN | cfg | neutral boot 实得 gain (R,G,B) |
|---:|---|---|---|
| **0** | 原厂直通 / Stock Neutral | absolute `{}` | (128,128,128) |
| 1 | 偏绿 G+6 / Tint Green G+6 | `tint_gm: -6.0` | (117,128,119) |
| 2 | 偏绿 G+5 / Tint Green G+5 | `tint_gm: -5.0` | (119,128,120) |
| 3 | 偏绿 G+4 / Tint Green G+4 | `tint_gm: -4.0` | (121,128,122) |
| 4 | 偏绿 G+3 / Tint Green G+3 | `tint_gm: -3.0` | (123,128,123) |
| 5 | 偏绿 G+2 / Tint Green G+2 | `tint_gm: -2.0` | (124,128,125) |
| 6 | 偏绿 G+1 / Tint Green G+1 | `tint_gm: -1.0` | (126,128,126) |
| 7 | 偏绿 G+0.5 / Tint Green G+0.5 | `tint_gm: -0.5` | (127,128,127) |
| **8** | **固件默认 / Firmware Default** | `BOOT_DEFAULT` | (128,128,128) |
| 9 | 偏品 M+0.5 / Tint Magenta M+0.5 | `tint_gm: +0.5` | (128,127,128) |
| 10 | 偏品 M+1 / Tint Magenta M+1 | `tint_gm: +1.0` | (128,126,128) |
| 11 | 偏品 M+2 / Tint Magenta M+2 | `tint_gm: +2.0` | (128,124,128) |
| 12 | 偏品 M+3 / Tint Magenta M+3 | `tint_gm: +3.0` | (128,123,127) |
| 13 | 偏品 M+4 / Tint Magenta M+4 | `tint_gm: +4.0` | (128,121,127) |
| 14 | 偏品 M+5 / Tint Magenta M+5 | `tint_gm: +5.0` | (128,119,127) |
| 15 | 偏品 M+6 / Tint Magenta M+6 | `tint_gm: +6.0` | (128,118,127) |

- **色温 7 档**（raw 0..6）：`temp_ab` = +10, +7.5, +5, +2.5, **0**, −2.5, −5；默认 `BOOT_TEMP_RAW=4`（标准），7 档未变。
- **默认 display 仍是 8**：`BOOT_PROFILE_RAW = 7` 未改 → state=0 → `color_idx 7` → **display 8 = 固件默认（BOOT_DEFAULT）**（本候选 boot 预设 neutral → 原厂观感）。
- **d0 与 d8 在本构建 neutral boot 下数值相同**（都是 128/128/128、gamma 0）：d0 是 absolute `{}` 原厂直通，d8 是 `BOOT_DEFAULT` 固件默认；只有换非 neutral boot 预设才分开。**不要拿「0 与 8 一样」判「表没生效」。**
- 全 16 行 **tint-only**：identity matrix、through=1、无 `FLAG_MAT2`、无 gamma/contrast/saturation 行；`gain_en` 仅 d0/d8 为 False。
- 幅度（neutral boot / 色温标准，相对 d8）：d1 R/G **0.9141**、B/G 0.9297、Y 0.9767；d4 0.9609/0.9609/0.9889；d7 0.9922；d9 1.0079；d12 1.0407/1.0325/0.9715；d15 1.0847/1.0763/0.9436。全表见 `EXPECTED-TABLE.md`。**以上是离线预测，V3 未做菜单量化。**
- **Matrix2 永久停用**（through=1；自 round4 起 6 个候选证明 through=0 → 整屏洋红；无 saturation/hue 档，D1=A）。
- 写入面：`/cp/cpapp-b.bin` **10 窗 / 1241 B**（157 diff runs / 792 B）；`/usr` appFw **14 窗 / 255 B** + 2 个 UXC（EN 3 窗 → 158,972；ZH 3 窗 → 139,172，**变长**）；**不改 live_state（0x4800..0x4840）、不写 NOR / setting / nflasha1**。

### 2.1 V3 vs V2-B（一页）

| 项 | V2-B（已废） | **V3（本包）** |
|---|---|---|
| 0 档语义 | 固件预设 `BOOT_DEFAULT` | **原厂直通 `{}` absolute** |
| 8 档语义 | 原厂直通 `{}` | **固件默认 `BOOT_DEFAULT`** |
| 1–7 | 偏绿 G+3.5 → G+0.5 | **偏绿 G+6 → G+0.5**（−6.0…−0.5） |
| 9–15 | 偏品 M+0.5 → M+3.5 | **偏品 M+0.5 → M+6**（+0.5…+6.0） |
| 默认 display（state=0） | 8 | **8（未改）** |
| 相同的 cfg | — | d6, d7, d9, d10（4 行）；其余 12 行变 |
| cpapp 差 | — | **16 B / 15 段**（全在 16 档 lookup 表 d1–d5、d11–d15；机器码 / cave / hook / state 0 差） |
| cpapp sha（studio / golden） | `5822a911…` / `2ffa7bd2…` | **`7e6b3763…` / `d5c6cd49…`**（golden 不随包） |
| UXC EN / ZH | `c810ec67…`（158,964 B）/ `611a4b73…`（139,180 B） | **`fdee59ba…`（158,972 B）/ `39b84476…`（139,172 B）**；2 条文案改（0 原厂直通 / 8 固件默认 / G+6…M+6） |
| live_code neutral / demo | `2ee6ef3c…` / `788f833d…` | **`f7b7d7e5…` / `49dcf691…`**（1044 B） |
| candidate manifest（studio / golden） | `7ab99ab0…` / `5c5a3a40…` | **`ab8a9417…` / `63d3ebe7…`** |
| CP windows | 10 / 1241 B；diff 157 / 792 B | **同**（10 / 1241；157 / 792） |
| CP driver | `fec1ff20…`（`live_cp_v2b`） | **`5bcaff10…`（`live_cp_v3`）** |
| stage2 driver / manifest | `9b058bc1…` / `f70da1a9…` | **`3251ede3…` / `974ffdd1…`** |
| appFw candidate | `262977cd…` | **`262977cd…`（未变）** |
| tests | live 64 / verify 44 / manifest 28 | **live 65 / verify 47 / manifest 30**；其余 driver/stage2 测试数同 |

> **旧 V2-B 的 cpapp / UXC / driver / out 一律不要用于本轮**；`v3/cp-driver`、`v3/stage2` 也只 pin V3。
> 详见 `REPORT.md` §1–§4（含逐档表、diff 来源、测试证据）。

---

## 3. 关键哈希（sha256）

| 对象 | sha256 | size | 位置 |
|---|---|---:|---|
| **V3 studio 候选 cpapp** | `7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7` | 18,085,024 | `live/out/studio211/cpapp-menu.bin` |
| candidate manifest（studio） | `ab8a9417100d4ae2493585238793d5c507a7e3567eaadb2ec94c14d687e7a229` | 50,455 | `live/out/studio211/candidate-manifest.json` |
| **V3 UXC EN** | `fdee59ba797f764c75d4a98ef8113a12cc9a349bd2e6301c8ecbac883a82626d` | 158,972 | `live/out/studio211/uxc/string_english_func_j.uxc`（=`stage2/candidates/uxc_en.uxc`） |
| **V3 UXC ZH** | `39b844764f3feef2ad96f7d81e8283ba0ddf2b894551686e632bf981e663429f` | 139,172 | `live/out/studio211/uxc/string_simplifiedchinese_func_j.uxc`（=`stage2/candidates/uxc_zh.uxc`） |
| **CP 写驱动** | `5bcaff101e47c9d85ec24fe6d7135d05520a625ad69cf48bf8ad8d4daa0d7818` | 167,146 | `cp-driver/cp_only_driver.py`（候选名 `live_cp_v3`） |
| **stage2 写驱动** | `3251ede39dd63997b6397d2f0574e3fe2b3883aca67da07b5c9bb1e39f4a6f9f` | 125,448 | `stage2/stage2_driver.py` |
| stage2 ABI | `a85acee3044c167950ad72fd1fb5fb034904b90ae2366e8178ea53772c8cac97` | 35,346 | `stage2/stage2_abi.py` |
| stage2 manifest | `974ffdd173481f4623ca082b07bffe5f2aa80322d86f9ee21c60f2b69aa76191` | 9,698 | `stage2/stage2_manifest.json` |
| stage2 layout | `c93c28d0573c3102c6f8add848ef00198e7d9c8adeaf26b3ba396f0d32df946b` | 9,235 | `stage2/layout.json` |
| AP worker（a7apwrite） | `8ee1254f59cd547d90589deb39d9ad9ccfc9df7be9bd6e1c84f8ccc1546b6415` | 17,056 | `stage2/a7apwrite.so` |
| 重挂载探针 | `92b5a6c4089bbe74cec2748a7a2a096fc6a413d242ac3246fe3e8d0bcf1fd63d` | 9,560 | `stage2/a7remountprobe.so` |
| 候选索引 | `ac6e8027124ce5fea0510ae3a55df85495e1668c59bec1603533e755656bc509` | 25,025 | `cp-driver/candidate_index.json` |
| CP 窗口 | `572c7dcfe780433f09bc1885c1c7a4b275a9a6918ffb8dd3340a2f6aa6548385` | 80,667 | `cp-driver/candidates/live_cp_v3/windows.json` |
| V3 verify 报告 | `49050458b6ebeab54cd5c8f4467adfff45d6c94f76ccb554083c6158df62ed08` | 29,817 | `verify/VERIFY-REPORT.md` |
| V3 verdict | `6f061a927c791f17a92bb4a4491d8f554359fbd09928e10a2fe991a7eb3459be` | 17,059 | `verify/verdict.json` |
| V3 RESOLUTION | `1aab511fb2d63ee25cb422a1d788ade50c9537175c8b388650b51697dc72478d` | 1,151 | `verify/RESOLUTION.md` |
| measure_plate.py | `bd31e0d503c6faa1cc921f6f42c7d23d2452f80339a16996805b1b7cf1f8a0dd` | 6,919 | `measure_plate.py` |

**stock 侧（不随包重分发；设备原文件）**

| 对象 | sha256 | size |
|---|---|---:|
| `/cp/cpapp-b.bin`（Studio 2.11 stock） | `7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306` | 18,085,024 |
| `/usr/lib/appFw.so`（stock） | `10eee311fd2561c81a8bd484d8aee10adedbf3188b85273fcf726f1d3a6dbc1a` | 99,960,744 |
| UXC EN（stock） | `9609ba795f4c19a2ab4f7b9f8c3c194d53c44e7f4b263665e4087cb5824aaaec` | 158,100 → `stage2/stock/uxc_en.bin` |
| UXC ZH（stock） | `35f7f7eda7f2257598c0e5680ec24787cec01e16423e885097e2693a19bfd3c2` | 138,300 → `stage2/stock/uxc_zh.bin` |

**appFw 候选 `262977cd…` 没有整文件**（100 MB 不重分发）：`262977cd9ff7108452a9ffb9fb5724e7138b05b1315897134e527e447389c58c`
——stage2 在机内 stock appFw 上按 **14 窗 / 255 B** 打补丁得到（`stage2/windows/studio211-appfw-install.json` 的 after_sha、`stage2/a7ap_sha256.h`、`stage2/stage2_manifest.json` 三处 pin；`stage2/out/v3-ap-install-1/s2-verify.json` 的 readback 也是该 sha）。

**2.01 golden 候选**（**不随包**；只收 Studio 2.11）：cpapp `d5c6cd4983b197dfca0acde83839089dca1c6a21984a09441bebfb8029d91a5a`；manifest `63d3ebe7cc3f3ec7d8363b7156e669cd459b898dcf0da6e9bd56ca5affc38565`。
golden 的小证据（`stage2/windows/golden201-*.json`、`live/evidence/verify-golden201-*.txt`）仍随包。

**源码 / 重建**（其余见 `SHA256SUMS`）：

| 文件 | sha256 |
|---|---|
| `live/a7cr_live_cp.py` | `513cf6b2c9cd475fb37eafc181e21663fe9cad87337a2a79b48631c61ea2d9c7` |
| `live/a7cr_sc_common.py` | `0921e9b0ec3cf04c4dd7fe87f6b3c2f5076b210c10431340fc32a3e5eebf44dd` |
| `live/build_candidate.py` | `c1d3f36086a98330db0f03550f9bf0e79f4ece22c5d572279ec76c65c53aea2b` |
| `live/verify_candidate.py` | `1ad037f3be26e1d5ed70707d31af7c7857983e0ee2968e706c80056dc3facd9a` |
| `live/anchors.json` | `03c745d4fb8aafb03e8e482286d15f726ee32c4df17b12a0215a239a460d0012` |
| `cp-driver/build_cp_only.py` | `039feaf8715e71349ab1186c4d6a47ada3a93d499d632a4650366053da8a5295` |
| `stage2/derive_stage2.py` | `712a0f365230a60f390cdd1038126a3c3909cd421f428d06e1b3522569747728` |

live_code 规范化 / demo 哈希：`f7b7d7e5be69a1bf6a7321e369020d1dab946901cfeb4569cecb00554a70b7ef` / `49dcf691bc0f82ff14afa31a12287daf3d6a6e7831aacc2ce8d230d96106d864`（1044 B）。
修改面：**157 diff runs / 792 B** = hooks 25 + cave 89 + live_code 678（10 窗 / 1241 B 含对齐间隙）；`live_state` 64 B 全零未动；`revert == stock` 逐字节。
窗口：CP 10/1241；stage2 appFw 14/255、UXC EN 3 窗（46 B 编辑 + 872 B append @158,100 → 158,972）、UXC ZH 3 窗（@138,300 → 139,172）；请求 862 / 1,140 / 1,140 B。

---

## 4. 目录索引

```
screen_color/
├── README.md                    ← 本文件（V3 包索引；2026-12-24 最终状态）
├── SHA256SUMS                   ← 覆盖本目录全部文件（相对本目录；shasum -a 256 -c SHA256SUMS）
├── REPORT.md                    ← V3 构建与验收报告（发布快照副本；已同步最终状态）
├── RUNBOOK.md                   ← V3 真机 RUNBOOK（发布快照副本；已同步最终状态；含未执行的回滚步骤）
├── EXPECTED-TABLE.md            ← V3 16 档离线预测表（无 V3 实测；已同步「菜单测试跳过」）
├── ACCEPTANCE.md                ← V3 验收记录（最终状态：write/verify PASS、菜单跳过、验收完成、未回滚）
├── measure_plate.py             ← 主菜单大灰板测量工具（原样；V3 未执行）
├── live/                        ← CP live 引擎（V3 源码 + 候选 + tests + evidence）
│   ├── a7cr_live_cp.py a7cr_sc_common.py build_candidate.py verify_candidate.py anchors.json run_tests.py
│   ├── README.md REPORT.md CANDIDATES.md
│   ├── tests/ (5) · tools/cpdis.py · evidence/ (13)
│   └── out/studio211/{cpapp-menu.bin, candidate-manifest.json, uxc/…}   ← 4 文件 18,433,623 B（**不含 golden201**）
├── cp-driver/                   ← CP-only 写/读回/回滚驱动（10 窗 / 1241 B）
│   ├── cp_only_driver.py candidate_index.json build_cp_only.py run_tests.py README.md REPORT.md
│   ├── candidates/live_cp_v3/windows.json
│   ├── tests/ (2) · tools/ (1) · evidence/ (9)
│   └── out/v3-cponly-run1/      ← 实机 run 原件（9 run 文件 + 本包新增 README.md；write/verify PASS；rollback=null）
├── stage2/                      ← AP 侧 worker + driver（appFw + 2×UXC；remount rw→ro）
│   ├── stage2_driver.py stage2_abi.py stage2_manifest.json derive_stage2.py layout.json layout_probe.json
│   ├── a7apwrite.so a7remountprobe.so + C/头文件 + build_a7apwrite.py
│   ├── windows/ (18) · stock/ (2 UXC) · candidates/ (2 UXC)
│   ├── tests/ (9) · tools/ (3) · evidence/ (19) · README.md REPORT.md RUNBOOK-STAGE2.md
│   └── out/v3-ap-install-1/     ← 实机 run 原件（16 文件；install/verify PASS；rollback=null）
├── verify/                      ← V3 离线独立交叉验收原件 + lead 的 RESOLUTION（3 文件）
│   ├── VERIFY-REPORT.md         ← 206 checks 的离线交叉验收（PASS_WITH_REQUIRED_FIXES → 文档同步后 206/206）
│   ├── verdict.json             ← PASS_WITH_REQUIRED_FIXES（原件，未改）
│   └── RESOLUTION.md            ← F01–F04 文档同步落实记录
└── out/v3-menu-test-1/          ← **菜单测试按机主指示跳过：无照片、无量化、无逐档记录**（仅 README.md）
```

**状态口径**：`verify/VERIFY-REPORT.md` / `verdict.json` 是**离线交叉验收**（run 前）的原件快照；4 条文档同步（F01–F04）见 `RESOLUTION.md`；
**最终验收状态**（含 2026-12-24 真机 write/verify PASS、菜单拍照跳过、验收完成、未回滚）以 [`ACCEPTANCE.md`](ACCEPTANCE.md) 为准。

---

## 5. 自检 / 复算 / 本包边界

```bash
cd screen_color
shasum -a 256 -c SHA256SUMS          # 全部 OK —— 唯一 clone 后可直接复算的自检

# 以下仅能在完整工作树内跑（需向上可达 analysis/a7cr_tar + work/screencolor-port；
# 需要 unicorn + capstone；本包未收 out/golden201，故 run_tests 有 7 个 golden201 相关 error）：
cd live
python3 verify_candidate.py --dir out/studio211            # 43 checks, 0 failed（本包内实测）
python3 verify_candidate.py --dir out/studio211 --rebuild  # 47 checks, 0 failed（本包内实测）
python3 run_tests.py                 # 65 tests, 7 errors（error 全因无 golden201）；v3 原树 65/65
```

- **staged ↔ v3 源**：`v3/` 208 文件 → 选入本包 **154 个源文件**（其中 **151 个逐字节一致**，`shutil.copy2` 保留 mode/mtime；**3 份文档** `REPORT.md` / `RUNBOOK.md` / `EXPECTED-TABLE.md` 按最终状态同步改写，合计 +6,255 B）；
  + 3 个新写文件（`README.md`、`out/v3-menu-test-1/README.md`、`cp-driver/out/v3-cponly-run1/README.md`）+ 1 个新生成 `SHA256SUMS` = **158 文件**。
  `ACCEPTANCE.md`、`measure_plate.py` 与 `live/`、`cp-driver/`、`stage2/`、`verify/` 全部原样。**被改写的只有那 3 份文档**（v3 源 sha 与包内不同是预期）；候选 / UXC / 驱动 / manifest / 窗口 / out JSON 全部与 v3 源逐字节一致。
- **未收（有意）**：`live/out/golden201/`（4 文件 18.43 MB；只收 studio 2.11）；`v3/stage2/build/` + `v3/cp-driver/build/`（7 文件 100.5 MB：`stock_cache/appfw.bin` 99.96 MB、`host_runner*` 等）；`v3/out/v3-menu-test-1/photo/`（空）+ 无照片；`verify/` 的 evidence / `recompute.py`（24 文件 674 KB；旧包 verify 只有 3 文件）；`v3/` 根 `README.md`、`OUT-INDEX.md`（已由本 README + ACCEPTANCE 取代）；**全部嵌套 `SHA256SUMS`**（live 36 / cp-driver 20 / stage2 66 / verify 27 / root 162；新布局下必失效 → 由本顶层 `SHA256SUMS` 取代）；`__pycache__` / `.pyc` / `.DS_Store`。
- **`stage2` 测试/重建的运行前提**：`stage2/tests/run_tests.py`、`derive_stage2.py` 需要 **stock appFw**（`/tmp/appFw.211.so` 或 `stage2/build/stock_cache/appfw.bin`，**本包不含**）以及 clang + 工作树依赖；`stage2/evidence/` 里是 v3 当时的运行输出（含绝对路径）。
- **`cp-driver` / `stage2` 的 selftest 等**同样依赖工作树（`work/live/orch`、`round3/g1`、worker、`repo-a7c2` vendor）——
  **本包只保证源码可读、sha 可验、候选字节可在完整工作树内复算**；完整离线复跑需回到 `work/screencolor-port/round7/v3/` 原树（含 `out/golden201/` 与 `build/`）。
- **包内 SHA 口径**：本 `SHA256SUMS` 是**按包布局**重算的（`shasum -a 256 -c` 全 OK；覆盖除自身外全部文件）；`v3/SHA256SUMS`（162 条）不随包。
- **本包不改候选字节**；`verify/` 是 v3 verify 的逐字节副本（未把后续修复追写进 verdict；修复见 `RESOLUTION.md`）；
  真机 out 是**只读证据**，`out` JSON 未改（`rollback=null` 如实保留）。

---

## 6. 安全边界（摘要）

- **仅 Studio 2.11 build pair**；stock 不符 → 驱动在 before/after sha 处拒写；不要用于 2.70 / 其他版本。
- 只写 `/cp/cpapp-b.bin`（10 窗 / 1241 B）与 `/usr` 三件（appFw 14 窗 / 255 B + 2 UXC）；**不写** live_state 页、NOR、nflasha1、setting；`--wbi-drop` 让 WBI 失效。
- 回滚 / 判读 / 停手条件以 `docs/SCREEN-COLOR.zh-CN.md` 与 `RUNBOOK.md` 为准；**禁用** `--force` / `--no-readback`。
- 设备记录时 = **V3 candidate 已装、未回滚**：回滚由机主按 `RUNBOOK.md` §3.9–3.14 执行（目标 = stock：CP `7ae3e710…`、appFw `10eee311…`、UXC `9609ba79…` / `35f7f7ed…`）。
- 研究预发布：仅供了解与复算；真机操作有风险（`/usr` ext2 无 journal、改长 UXC 会重分配块；G2 仅纸面）。自行评估并自担风险。
