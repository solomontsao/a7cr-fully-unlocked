# `screen_color/` — A7CR 机内屏幕校色 **V2-B**（研究预发布 · 产物快照）

> 2026-12-24 · round7 发布包 · 适用：**仅 Studio 2.11 build pair** · **研究预发布（research preview），不是稳定版**
> 来源：`work/screencolor-port/round7/v2b/`（V2-B 构建）；设计上游：Jack PR #123（head `3a9b6f95`）的 A7CR 移植。
> 本目录是 **GitHub 产物快照**（可复算源码 + 候选 + 驱动 + 验收记录）；`publish/MANIFEST.json` 为提交清单。

---

## 0. 先读

| 你想知道 | 读 |
|---|---|
| 这是什么、怎么上机（完整操作 + 判读表 + 停手条件） | [`docs/SCREEN-COLOR.zh-CN.md`](../docs/SCREEN-COLOR.zh-CN.md) |
| 验证过什么、没验证什么（离线 + 真机 + 边界） | [`docs/SCREEN-COLOR-VALIDATION.zh-CN.md`](../docs/SCREEN-COLOR-VALIDATION.zh-CN.md) |
| 数学、state 布局、16 档表、取舍与历史 | [`research/screen-color/README.md`](../research/screen-color/README.md) |
| 独立交叉验收原件（V2-B） | [`verify/VERIFY-REPORT.md`](verify/VERIFY-REPORT.md) · [`verify/verdict.json`](verify/verdict.json) |
| MF-1..4 处置 + 后续真机 V2-B 结果 | [`verify/MF-RESOLUTION.md`](verify/MF-RESOLUTION.md)（lead 写，2026-12-23） |

> ### ⚠️ 运行前提（重要，先看）
>
> **`screen_color/` 是 GitHub 产物快照，不是 clone 后可独立运行的工具链。**
> 两个写驱动（`cp-driver/cp_only_driver.py`、`stage2/stage2_driver.py`）与 v2b 源**逐字节一致**（sha 被钉死），
> 它们在 import 期按 `Path(__file__).resolve().parents[4]` 解析工作树，并 import **未随本仓库发布** 的：
> `work/live/orch/{protocol,backend,run_dump,g0_read}.py`、`round3/g1/{g1_driver.py,g1write.so,wbi.so}`、
> `work/live/worker/a7cr-partdump.so`、`repo-a7c2/src/fl23/vendor`（pmca USB 库）、`work/screencolor-port/round2/g0`；
> 默认 `--stock` 也指向工作树 `work/screencolor-port/cp/cpapp-b.bin`（stock cpapp **不随包重分发**）。
> **因此从 clone 直接 `python3 screen_color/cp-driver/cp_only_driver.py write ...` 会 ImportError。**
> **真机执行请按 `docs/SCREEN-COLOR.zh-CN.md` 的完整工作树路径**
> （`work/screencolor-port/round7/v2b/...`；同包内 [`RUNBOOK.md`](RUNBOOK.md) 是当时的实测命令原件，含工作树绝对路径）。
> 证据 JSON / 日志里保留的也是工作树路径（原样收录，未改写）。
>
> **连 `live/` 的测试/复算工具也依赖工作树**：`tests/_helpers.py`、`build_candidate.py`、`verify_candidate.py` 会向上找
> `analysis/a7cr_tar` + `work/screencolor-port`，并读 stock `work/screencolor-port/cp/cpapp-b.bin`、`work/live/out/parts/nflasha15.bin`；
> 从 GitHub clone 直接跑会 `A7CR workspace root not found`。**本包保证的是：sha 可校验、源码可读、候选字节可在完整工作树内复算。**
> 在完整工作树内（本包当前所在位置）：`live/verify_candidate.py --dir out/studio211` → 40/40 PASS（`--rebuild` 44/44 PASS）；
> `live/run_tests.py` → 57 pass + 7 error，**7 个 error 全部因未收 `out/golden201/`**（v2b 原树 64/64，见 `live/evidence/test-results.txt`）。
> `cp-driver` / `stage2` 的测试另需工作树依赖与 `stage2/build/stock_cache/appfw.bin`（**build/ 不在本包**，见 §5）。

---

## 1. 状态（截至 2026-12-24 打包时）

| 项 | 状态 |
|---|---|
| V2-B 离线交叉验收（原件） | **`PASS_WITH_REQUIRED_FIXES`**，`release_gate = HOLD_UNTIL_REQUIRED_FIXES`（`verify/verdict.json`，未改动）。95/95 recompute、111/111 stage2、64/64 live、44×2×2 verify_candidate、113/113 driver selftest、42+41 driver tests、48/48 check、96/96 stage2 selftest、70/70 roundtrip、18/18 replay、6/6 negative probes |
| 4 项 required fixes（MF-1..4） | **全部是文档/清单层，不涉及候选字节**：RUNBOOK 合并 stage2、AP out 路径统一、回滚顺序统一、顶层 SHA 重建。lead 已在验收后完成（RUNBOOK 已合并；`v2b/SHA256SUMS` 重算为 164 条、`shasum -c` 全 OK）。落实记录 + 后续真机结果见 [`verify/MF-RESOLUTION.md`](verify/MF-RESOLUTION.md) |
| V2-B 真机 | **CP-only write+verify PASS** → **AP install+verify PASS** → **菜单测量（7 档）PASS**；**回滚尚未执行**（`cponly-result.json` / `s2-result.json`：`final_state=candidate`、`rollback=null`，无 rollback run 记录 → 回滚由机主随后按 docs 执行） |
| 适用版本 | **仅 Studio 2.11 build pair**：stock `/cp/cpapp-b.bin` `7ae3e710…`、`/usr/lib/appFw.so` `10eee311…`、UXC EN `9609ba79…`（158,100 B）/ ZH `35f7f7ed…`（138,300 B）。**不要用于 2.70 / 其他版本** |
| 边界 | 不写 NOR / setting；`0x7d1` 开关仍恒关（voice lock）；display 0 = **固件预设（假设；neutral boot 下 d0==d8）**；d8 只在色温=标准时中性；tint ±0.5 档幅度小（d7/d9 约 ±0.8%，近照片噪声）；EVF / HDMI / 录制未单独验；G2 仅纸面（D3=A 书面接受）；无仪器测色（照片量化） |

真机菜单测量（2026-12-23 23:42–23:43 CST，滑块页照片量化；摘要见 [`out/v2b-menu-test-1/`](out/v2b-menu-test-1/README.md) 与 [`../research/screen-color/data/v2b-menu-test.json`](../research/screen-color/data/v2b-menu-test.json)；照片原件在 staging `v2b/out/v2b-menu-test-1/photo/`，未随包）：

| display | 设定 | 实测 R/G ×d0 | 预测 R/G | 实测 B/G ×d0 | 预测 B/G |
|---:|---|---:|---:|---:|---:|
| 1 | 偏绿 G+3.5 | 0.9451 | 0.953 | 0.9802 | 0.961 |
| 4 | 偏绿 G+2 | 0.9574 | 0.969 | 0.9971 | 0.977 |
| 7 | 偏绿 G+0.5 | 0.9924 | 0.992 | 1.0224 | 0.992 |
| 0 | 固件预设（=d8） | 1.0000 | 1.000 | 1.0000 | 1.000 |
| 9 | 偏品 M+0.5 | 1.0173 | 1.008 | 1.0121 | 1.008 |
| 12 | 偏品 M+2 | 1.0354 | 1.032 | 1.0512 | 1.032 |
| 15 | 偏品 M+3.5 | 1.0431（整屏去滑块） | 1.049 | 1.0170 | 1.041 |

→ R/G 顺序单调（d1 < d4 < d7 < d0 < d9 < d12 < d15）；B/G 方向对但噪声大（±2pp），不作主判据。

---

## 2. V2-B 是什么（一页）

A7CR 机内「色温 / 色彩模式」两行（复用 Setup → Accessibility 的 Screen Reader **Speed**/**Volume** 属性，**0x7d2/0x7d3**）经 AP helper → BB IPC `0x0164` → CP live 引擎（**7 hook + 176 B cave + 1044 B live_code + state 0x10C800**）实时生效：

- **色温 7 档**（raw 0..6）：`temp_ab` = +10, +7.5, +5, +2.5, **0**, −2.5, −5；默认 `BOOT_TEMP_RAW=4`（标准）
- **色彩模式 16 档（V2-B，全 tint 阶梯）**：
  - 0 = 固件预设（`BOOT_DEFAULT`，**假设**；neutral boot 下与 8 等价）
  - 1–7 = 偏绿 G+3.5 → G+0.5（`tint_gm` −3.5 … −0.5）
  - **8 = 原厂直通（absolute `{}`）**
  - 9–15 = 偏品 M+0.5 → M+3.5（`tint_gm` +0.5 … +3.5）
- `BOOT_PROFILE_RAW=7` → state=0 → `color_idx 7` → `display = 15−7 = 8` = 原厂直通（默认中性）
- **Matrix2 永久停用**（through=1；无 saturation/hue/gamma 档，D1=A）；色温/档位只经 gain（`white_point_gains`）
- 写入面：`/cp/cpapp-b.bin` **10 窗 / 1241 B**（157 diff runs / 792 B）；`/usr` appFw **14 窗 / 255 B** + 2 个 UXC（EN +864 B → 158,964；ZH +880 B → 139,180，**变长**）；**不改 live_state（0x4800..0x4840）、不写 NOR / setting / nflasha1**

---

## 3. 关键哈希（sha256）

| 对象 | sha256 | size | 位置 |
|---|---|---:|---|
| **V2-B studio 候选 cpapp** | `5822a911677a986d492ebcba2780d0c4859680e3bd45aeb37a39b8e8cd31e69b` | 18,085,024 | `live/out/studio211/cpapp-menu.bin` |
| 候选 manifest | `7ab99ab0b27186aeca0075db28687c87295bb6d505b4d0cdb33e4266fb2f6c3c` | 49,541 | `live/out/studio211/candidate-manifest.json` |
| UXC EN（V2-B） | `c810ec672b5a16ce68c9936cdde48073ed140aad23b5675a97559512a75062fd` | 158,964 | `live/out/studio211/uxc/string_english_func_j.uxc`（=`stage2/candidates/uxc_en.uxc`） |
| UXC ZH（V2-B） | `611a4b73dfe5fbe173c37cbe2ddcc1eb2e8f46c408d02c8e65969de628069925` | 139,180 | `live/out/studio211/uxc/string_simplifiedchinese_func_j.uxc`（=`stage2/candidates/uxc_zh.uxc`） |
| CP 写驱动 | `fec1ff2078f5d0f801aec61d4049d6cee8b45528180bbe76349fef97b39fbaa1` | 167,104 | `cp-driver/cp_only_driver.py` |
| stage2 写驱动 | `9b058bc1ee9f2bcca70953c27580b02047cfbea57c66a0db730281a1b3881f8b` | 125,467 | `stage2/stage2_driver.py` |
| CP worker（a7apwrite） | `8ee1254f59cd547d90589deb39d9ad9ccfc9df7be9bd6e1c84f8ccc1546b6415` | 17,056 | `stage2/a7apwrite.so` |
| 重挂载探针 | `92b5a6c4089bbe74cec2748a7a2a096fc6a413d242ac3246fe3e8d0bcf1fd63d` | 9,560 | `stage2/a7remountprobe.so` |
| 候选索引 | `29c63945cec8140ecda7c33804e9a8f7fc3030009186fc33149f0c14a8134306` | 24,904 | `cp-driver/candidate_index.json` |
| CP 窗口 | `4f8f99338de685b794a876e7aed19c780cc9d3b303d4feb1f2b8b955f48870ed` | 80,670 | `cp-driver/candidates/live_cp_v2b/windows.json` |
| stage2 ABI | `90aefad32fbe85cda17b02731b2ecc6e0a503717f96a25d8b707191bafd30b99` | 35,358 | `stage2/stage2_abi.py` |
| stage2 manifest | `f70da1a99ce1ad3e8d86ce018d8cb74fca63b229705a4100226323763d0da6f4` | 9,714 | `stage2/stage2_manifest.json` |
| stage2 layout | `c93c28d0573c3102c6f8add848ef00198e7d9c8adeaf26b3ba396f0d32df946b` | 9,235 | `stage2/layout.json` |
| V2-B verify 报告 | `2e81651573f6a1ae6b2760c3f27085f8745a0c6944f4dd0b3cffaa648c6cb1d6` | 37,534 | `verify/VERIFY-REPORT.md` |
| V2-B verdict | `bde04b3ff3ec592096908853b74b07c55a66674ed4302cf245d12d62966992a2` | 36,567 | `verify/verdict.json` |

**stock 侧（不随包重分发；设备原文件）**

| 对象 | sha256 | size |
|---|---|---:|
| `/cp/cpapp-b.bin`（Studio 2.11 stock） | `7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306` | 18,085,024 |
| `/usr/lib/appFw.so`（stock） | `10eee311fd2561c81a8bd484d8aee10adedbf3188b85273fcf726f1d3a6dbc1a` | 99,960,744 |
| UXC EN（stock） | `9609ba795f4c19a2ab4f7b9f8c3c194d53c44e7f4b263665e4087cb5824aaaec` | 158,100 → `stage2/stock/uxc_en.bin` |
| UXC ZH（stock） | `35f7f7eda7f2257598c0e5680ec24787cec01e16423e885097e2693a19bfd3c2` | 138,300 → `stage2/stock/uxc_zh.bin` |

**appFw 候选 `262977cd…` 没有整文件**（100 MB 不重分发）：`262977cd9ff7108452a9ffb9fb5724e7138b05b1315897134e527e447389c58c`
——stage2 在机内 stock appFw 上按 **14 窗 / 255 B** 打补丁得到（`stage2/windows/studio211-appfw-install.json` 的 after_sha、`stage2/a7ap_sha256.h`、`stage2/stage2_manifest.json` 三处 pin；`out/v2b-ap-install-1/s2-verify.json` 的 readback 也是该 sha）。

**源码 / 重建**（其余见 `SHA256SUMS`）：

| 文件 | sha256 |
|---|---|
| `live/a7cr_live_cp.py` | `f55973d7ea4936591cc214a2089756648f7105e588bd91ab064ca11402c64032` |
| `live/a7cr_sc_common.py` | `0921e9b0ec3cf04c4dd7fe87f6b3c2f5076b210c10431340fc32a3e5eebf44dd` |
| `live/build_candidate.py` | `2dca4425a95d30b73744cec946b4e2eff7fdc05bf72fb6527f90aca7718d3d83` |
| `live/verify_candidate.py` | `8c512b290aab16e6fef70404d2fc190c877e8aa8913240dae19aea0ec450714e` |
| `live/anchors.json` | `42a7b73e033bd5d7945a5fc524cc8ff2fcae1fdb335e31c2b4d9e2ed4be5074a` |
| `cp-driver/build_cp_only.py` | `5e70a19e20486bcebd776151efdc794227e29d99bb65b8b6130df3b5e0b9b48e` |
| `stage2/derive_stage2.py` | `0fc67d39d371e711e470e31bd3fbc4144bc0ed744d25bda386ae869b4aa445a0` |

live_code 规范化 / demo 哈希：`2ee6ef3c5fd5f284090cc13a41dba5d2e32b347c59825a31a59dca10074400bf` / `788f833dce6c89b838c1b2c6c4a1eed96cba3d8e5ad04f388ad8a9966f7de600`
（1044 B；V2-B 相对 V2-A 只差 2 个 `eor` 立即数 + 74 B 表字节）。
修改面：**157 diff runs / 792 B** = hooks 25 + cave 89 + live_code 678（10 窗 / 1241 B 含对齐间隙）；`live_state` 64 B 全零未动；`revert == stock` 逐字节。
窗口：CP 10/1241；stage2 appFw 14/255、UXC EN 3 窗（46+864 @158,100 → 158,964）、UXC ZH 3 窗（46+880 @138,300 → 139,180）；请求 862 / 1132 / 1148 B。

---

## 4. 目录索引

```
screen_color/
├── README.md                    ← 本文件（V2-B 包索引）
├── SHA256SUMS                   ← 覆盖本目录全部文件（相对本目录；shasum -a 256 -c SHA256SUMS）
├── REPORT.md                    ← v2b 构建报告（原样；含工作树绝对路径与 staging 台账）
├── RUNBOOK.md                   ← v2b 真机 RUNBOOK（原样；含工作树绝对路径、判读表、停手条件）
├── measure_plate.py             ← 主菜单大灰板测量工具（原样；V2-B 滑块页测量不适用它）
├── live/                        ← CP live 引擎（V2-B 源码 + 候选 + tests + evidence）
│   ├── a7cr_live_cp.py a7cr_sc_common.py build_candidate.py verify_candidate.py anchors.json run_tests.py
│   ├── README.md REPORT.md CANDIDATES.md
│   ├── tests/ (5) · tools/cpdis.py · evidence/ (12)
│   └── out/studio211/{cpapp-menu.bin, candidate-manifest.json, uxc/…}
├── cp-driver/                   ← CP-only 写/读回/回滚驱动（10 窗 / 1241 B）
│   ├── cp_only_driver.py candidate_index.json build_cp_only.py run_tests.py README.md
│   ├── candidates/live_cp_v2b/windows.json
│   ├── tests/ (2) · tools/ · evidence/ (9)
│   └── out/v2b-cponly-run1/     ← 实机 run 原件（write PASS → verify PASS；rollback=null）
├── stage2/                      ← AP 侧 worker + driver（appFw + 2×UXC；remount rw→ro）
│   ├── stage2_driver.py stage2_abi.py stage2_manifest.json derive_stage2.py layout.json layout_probe.json
│   ├── a7apwrite.so a7remountprobe.so + C/头文件 + build_a7apwrite.py
│   ├── windows/ (18) · stock/ (2 UXC) · candidates/ (2 UXC)
│   ├── tests/ (9) · tools/ (3) · evidence/ (19) · README.md REPORT.md RUNBOOK-STAGE2.md
│   └── out/v2b-ap-install-1/    ← 实机 run 原件（write PASS → verify PASS；rollback=null）
├── verify/                      ← v2b 独立交叉验收原件 + lead 的 MF 处置记录（3 文件）
│   ├── VERIFY-REPORT.md
│   ├── verdict.json             ← PASS_WITH_REQUIRED_FIXES / HOLD_UNTIL_REQUIRED_FIXES（原件，未改）
│   └── MF-RESOLUTION.md         ← lead 写：MF-1..4 如何落实 + 后续 V2-B 真机结果（非 v2b 拷贝）
└── out/v2b-menu-test-1/         ← V2-B 真机菜单测量摘要（README.md + slider-measurements.json；**不含照片**）
```

**实机状态证据（原样）**：`cp-driver/out/v2b-cponly-run1/cponly-{write,verify,result}.json`、`stage2/out/v2b-ap-install-1/s2-{write,verify,result}.json`、`out/v2b-menu-test-1/slider-measurements.json`。
两者 `step_status` 只到 `write/wbi_drop/verify`，`final_state=candidate`、`rollback=null`；**回滚未执行**。回滚命令/顺序在 docs（预期 `verdict=ROLLED_BACK` / `final_state=stock`）。
**不要复用这两个 out 目录**：driver 会拒非新鲜 out 目录（`--force` 被 RUNBOOK 禁用）；新一次上机用新 out 名（如 `v2b-cponly-run2`、`v2b-ap-install-2`）。

---

## 5. 自检 / 复算 / 本包边界

```bash
cd screen_color
shasum -a 256 -c SHA256SUMS          # 153/153 OK —— 唯一 clone 后可直接复算的自检

# 以下仅能在完整工作树内跑（需向上可达 analysis/a7cr_tar + work/screencolor-port；
# 需要 unicorn + capstone；本包已删 out/golden201，故 run_tests 有 7 个 golden201 相关 error）：
cd live
python3 verify_candidate.py --dir out/studio211            # 40/40（不 rebuild）
python3 verify_candidate.py --dir out/studio211 --rebuild  # 44/44
python3 run_tests.py                 # 57 pass + 7 error（error 全因无 golden201）；v2b 原树 64/64
```

- **staged ↔ v2b 源**：151 个拷贝文件逐一 sha 比对 v2b 源（0 差异）；其中 124 个在 `v2b/SHA256SUMS` 有记录且一致，27 个（v2b 实机 out 25 个 = CP-only 9 + AP-install 16；菜单摘要 2 个）v2b 顶层未收、直接与源文件逐字节比对一致。复制用 `shutil.copy2`（保留 mode/mtime）。另有 3 个非 v2b 拷贝：本 `README.md`、`SHA256SUMS`、lead 新增的 `verify/MF-RESOLUTION.md`（均计入本目录 `SHA256SUMS`）。
- **未收（有意）**：`golden201` 候选（18.3 MB；只收 studio 2.11）；`v2b/out` 的 74 MB 照片（仅摘要收在 `out/v2b-menu-test-1/`；照片原件在 staging `v2b/out/v2b-menu-test-1/photo/`，未随包）；全部 `build/`（`stage2/build/stock_cache/appfw.bin` 99.9 MB、`host_runner*` 等）；嵌套 `SHA256SUMS`（旧布局引用 golden201/build，在新布局必然失效——由顶层 `SHA256SUMS` 取代）；`verify/` 的 evidence / recompute 脚本；`__pycache__` / `.pyc`。
- **`stage2` 测试/重建的运行前提**：`stage2/tests/run_tests.py`、`derive_stage2.py` 需要 **stock appFw**（`/tmp/appFw.211.so` 或 `stage2/build/stock_cache/appfw.bin`，**本包不含**）以及 clang + 工作树依赖；`stage2/evidence/` 里是 v2b 当时的运行输出（含绝对路径）。
- **`cp-driver/run_tests.py` / `stage2` 的 selftest 等**同样依赖工作树（`work/live/orch`、`round3/g1`、worker、`repo-a7c2` vendor）——**本包只保证源码可读、sha 可验、候选字节可在完整工作树内复算**；完整离线复跑需回到 `work/screencolor-port/round7/v2b/` 原树（含 `out/golden201/` 与 `build/`）。
- 本包不改候选字节，也不改 v2b 原件；`verify/` 是 v2b verify 的逐字节副本（**未**把后续修复追写进 verdict）。

---

## 6. 安全边界（摘要）

- **仅 Studio 2.11 build pair**；stock 不符 → 驱动在 before/after sha 处拒写；不要用于 2.70/其他版本。
- 只写 `/cp/cpapp-b.bin`（10 窗/1241 B）与 `/usr` 三件（appFw 14 窗/255 B + 2 UXC）；**不写** live_state 页、NOR、nflasha1、setting；`--wbi-drop` 让 WBI 失效。
- 四步回滚 / 判读 / 停手条件以 `docs/SCREEN-COLOR.zh-CN.md` 与 `RUNBOOK.md` 为准；**禁用** `--force` / `--no-readback`。
- 研究预发布：仅供了解与复算；真机操作有风险（`/usr` ext2 无 journal、改长 UXC 会重分配块；G2 仅纸面）。自行评估并自担风险。
