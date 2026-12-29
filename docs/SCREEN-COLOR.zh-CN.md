# A7CR 机内屏幕校色（V4）· 使用与上机说明

> 状态：**研究预发布**（2026-12-29）· 仅 **Studio 2.11 build pair**（stock CP `7ae3e710…` / appFw `10eee311…` / `_f` `1474d39e…`/`64530df8…`）· 无签名、无 DAT、不是固件升级。
> **V4 = 真开/关 + 7 档色温 + 15 档色调（合体版菜单）** · 真机 CP+AP write/verify **PASS**（01–04） · **机主口头表示人工验收完毕（无照片/逐项记录）** · **回滚未确认（rollback=null）**
> 配套：[验证记录](SCREEN-COLOR-VALIDATION.zh-CN.md) · [方案与研究](../research/screen-color/README.md) · [screen_color 包索引](../screen_color/README.md)

> [!IMPORTANT]
> **`screen_color/` 是 GitHub 产物快照，不是 clone 后可独立运行的上机工具链。**
> 写驱动（`cp-driver/cp_only_driver.py`、`stage2/stage2_driver.py`）运行期依赖未随仓库发布的工作树（`work/live/orch/*`、`round3/g1/*`、`work/live/worker/a7cr-partdump.so`、`repo-a7c2/src/fl23/vendor`(pmca)、stock `cpapp`/`appFw` 缓存）。**不要在仓库 clone 里执行 write（会 ImportError）。** 真机命令全部用完整工作树路径。

> **V3 已被 V4 取代（历史）。** V3（复用 Screen Reader 两行、16 档、无真开关）已完成自己的真机 write/verify；V4 把菜单搬到 Finder/Monitor 3 行并加了真开关；**V3 的 appFw/UXC/driver/out 不要用于本轮**。

---

## 0. 这是什么

A7CR **机背 LCD（slot 0）的机内实时校色菜单**：在 `设置 → 取景器/显示屏`（Setup → Finder/Monitor）页末尾放 **3 行**，把菜单值经 AP helper / `_f` UXC 与 CP live 引擎实时送到后屏 RGB gain。来源是 Jack 的 A7C2 屏幕校色 PR #123（head `3a9b6f95`）的 A7CR 移植。

| 菜单行 | 底层键 / BK4 | 取值 | 用途 |
|---|---|---|---:|---|
| **屏幕校色**（关/开） | `0x7d1` / BK4 `0x02CF0475` | 菜单 关=value1（默认）/ 开=value0 | **真开关**：关=原厂直通（中性），开=应用下方色温/色调 |
| **屏幕色温**（7 档） | `0x7d2` / BK4 `0x02CF0476` | value 0..6 | 暖 +4(A4) … 标准(0) … 冷 −2(B2) |
| **屏幕色调**（15 档） | `0x7d3` / BK4 `0x02CF0477` | value 14..0 → `display = 15 − value` = 1..15 | 偏绿 G+6…G+0.5 / 标准 / 偏品 M+0.5…M+6 |

- **开关语义**：**关**（stored=1，默认）→ AP helper 发 `0xA0|4` + `0xB0|15` → CP `color_idx=15 → display 0 = absolute {}` 原厂直通 + temp 标准 = 中性；**开**（stored=0）→ 发当前色温/色调 getter。
- **持久化**：开关/色温/色调都走原厂 BK4（`0x02CF0475/0476/0477`）；冷启后保持。
- **CP 仍 V3**（`7e6b3763…`，不动）；`_f`（`string_*_f.uxc`）安装、**func_j 保持 stock**。

### 7 档色温（未改）

| value | 菜单 | `temp_ab` | mired | gain (R,G,B) | R/G | B/G | 光感 |
|---:|---|---:|---:|---|---:|---:|---|
| 0 | 暖 +4 (A4) | +10.0 | 203.75 | 128,118,104 | 1.0847 | 0.8814 | 最暖 |
| 1 | 暖 +3 (A3) | +7.5 | 191.25 | 128,121,110 | 1.0579 | 0.9091 | 暖 |
| 2 | 暖 +2 (A2) | +5.0 | 178.75 | 128,123,116 | 1.0407 | 0.9431 | 微暖 |
| 3 | 暖 +1 (A1) | +2.5 | 166.25 | 128,126,122 | 1.0159 | 0.9683 | 很微暖 |
| **4** | **标准 (0)** | **0.0** | 153.75 | **128,128,128** | 1.0000 | 1.0000 | **中性（默认）** |
| 5 | 冷 −1 (B1) | −2.5 | 141.25 | 122,124,128 | 0.9839 | 1.0323 | 微冷 |
| 6 | 冷 −2 (B2) | −5.0 | 128.75 | 116,121,128 | 0.9587 | 1.0579 | 最冷 |

### 15 档色调（菜单序 value 14..0 → display 1..15）

`display = 15 − value`；neutral boot（gain 128/128/128、gamma 0）下实际 gain 与预测（相对标准=display 8）：

| value | 菜单序 | display | EN | cfg | gain (R,G,B) | R/G | B/G |
|---:|---|---|---|---|---|---:|---:|---:|
| 14 | 偏绿 G+6 | 1 | Tint Green G+6 | `tint_gm: −6.0` | 117,128,119 | 0.9141 | 0.9297 |
| 13 | 偏绿 G+5 | 2 | Tint Green G+5 | `tint_gm: −5.0` | 119,128,120 | 0.9297 | 0.9375 |
| 12 | 偏绿 G+4 | 3 | Tint Green G+4 | `tint_gm: −4.0` | 121,128,122 | 0.9453 | 0.9531 |
| 11 | 偏绿 G+3 | 4 | Tint Green G+3 | `tint_gm: −3.0` | 123,128,123 | 0.9609 | 0.9609 |
| 10 | 偏绿 G+2 | 5 | Tint Green G+2 | `tint_gm: −2.0` | 124,128,125 | 0.9688 | 0.9766 |
| 9 | 偏绿 G+1 | 6 | Tint Green G+1 | `tint_gm: −1.0` | 126,128,126 | 0.9844 | 0.9844 |
| 8 | 偏绿 G+0.5 | 7 | Tint Green G+0.5 | `tint_gm: −0.5` | 127,128,127 | 0.9922 | 0.9922 |
| **7** | **标准 (0)** | **8** | **Standard (0)** | `BOOT_DEFAULT` | **128,128,128** | 1.0000 | 1.0000 |
| 6 | 偏品 M+0.5 | 9 | Tint Magenta M+0.5 | `tint_gm: +0.5` | 128,127,128 | 1.0079 | 1.0079 |
| 5 | 偏品 M+1 | 10 | Tint Magenta M+1 | `tint_gm: +1.0` | 128,126,128 | 1.0159 | 1.0159 |
| 4 | 偏品 M+2 | 11 | Tint Magenta M+2 | `tint_gm: +2.0` | 128,124,128 | 1.0323 | 1.0323 |
| 3 | 偏品 M+3 | 12 | Tint Magenta M+3 | `tint_gm: +3.0` | 128,123,127 | 1.0407 | 1.0325 |
| 2 | 偏品 M+4 | 13 | Tint Magenta M+4 | `tint_gm: +4.0` | 128,121,127 | 1.0579 | 1.0496 |
| 1 | 偏品 M+5 | 14 | Tint Magenta M+5 | `tint_gm: +5.0` | 128,119,127 | 1.0756 | 1.0672 |
| 0 | 偏品 M+6 | 15 | Tint Magenta M+6 | `tint_gm: +6.0` | 128,118,127 | 1.0847 | 1.0763 |

- **display 1..15 与 A7C2/V3 的 tint 表逐字节相同**；display 0（原厂直通）不再是可选菜单项，而是「屏幕校色=关」的状态。
- **标准 (0)** = display 8 = 固件默认（neutral boot 下即中性）；**关 = display 0 = 原厂直通**（语义不同、数值同为中性）。
- **没有饱和度/色相/gamma 档**：A7CR Matrix2 不可用（`through=0` → 整屏洋红，round4 六候选证），V4 只走已验的 gain 路径。

---

## 1. 兼容性（硬前提）

**只适用于 Studio 2.11 build pair**（下述 stock 哈希必须精确匹配；driver 写入前逐窗核对 before 字节/整文件 SHA，不符拒绝）：

| 对象 | stock SHA-256 | 大小 |
|---|---|---:|
| `/cp/cpapp-b.bin` | `7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306` | 18,085,024 |
| `/usr/lib/appFw.so` | `10eee311fd2561c81a8bd484d8aee10adedbf3188b85273fcf726f1d3a6dbc1a` | 99,960,744 |
| `/usr/share/app/string_english_f.uxc` | `1474d39e6190b2c1117fc38ada8516ce47794e41f4f9d123e61a03cc422852cd` | 145,660 |
| `/usr/share/app/string_simplifiedchinese_f.uxc` | `64530df894a14221e37ec8bb5917c2241801b492a703a976a16144789621e482` | 125,912 |
| func_j EN / ZH（**不写，须保持 stock**） | `9609ba79…` / `35f7f7ed…` | 158,100 / 138,300 |

- **不要用于 2.70 / 2.53 / 2.01 或其它 build pair。** 设备身份由 driver 核验（`ILCE-7CR`、唯一 MSC `054c:0e86`）。
- 本方案不改 `nflasha1`/NOR，不碰签名、不做 DAT；`--wbi-drop` 只让 WBI 镜像失效，使冷启载入新代码。

---

## 2. 当前状态（截至 2026-12-29 记录）

**真机 CP V3 write/verify 与 AP V4 write/verify 已按顺序完成（01–04）；菜单测试无照片/逐项记录；验收为机主口头确认；回滚尚未执行。**

| 步骤 | 状态 | 证据 |
|---|---|---|
| CP V3 write → 冷启 → CP verify | **PASS**（readback `7e6b3763…`，`final_state=candidate`） | `screen_color/cp-driver/out/v3-cponly-v4-run1/cponly-{write,verify,result}.json` |
| AP V4 install → 冷启 → AP verify | **PASS**（appFw `26ca5183…` + `_f` EN/ZH，`final_state=candidate`） | `screen_color/stage2/out/v4-ap-install-1/s2-{write,verify,result}.json` |
| 菜单测试（3 行/开关/7 温/15 色调/持久化） | **无照片/无逐项记录** — 机主口头表示验收完毕 → **owner-reported**，不声称菜单测试 PASS | `screen_color/out/live-ops/logs/`（仅 01–04） |
| 回滚（AP rollback → rbv → CP rollback → rbv） | **尚未执行**（`rollback=null`；无 05–08 日志） | — |

> **接手时**：相机停在 **V4 candidate**（CP `7e6b3763…` + appFw `26ca5183…` + `_f` `81887923…`/`37e982c8…`）。**不要重新 write**；按 §4 回滚（用**同一个** out 目录）。回滚完成判据：两个 result JSON 都 `verdict=ROLLED_BACK`、`final_state=stock`，readback = stock 四个 sha。

---

## 3. 真机操作（完整顺序；逐条照抄）

> 约定：write/install 的 `--out` 必须是**尚不存在的新目录**；verify/rollback/rollback-verify 用**同一个** out。**绝不 `--force` / `--no-readback`**。任何一步 exit != 0 → 停手，不重试。写入事务期间不拔线/断电/关机。
> 下面用已存在证据的 out：`.../v3/cp-driver/out/v3-cponly-v4-run1`、`.../v4/stage2/out/v4-ap-install-1`（**已含本次 write/verify 证据 → 重做一轮请改新名**）。
> 简洁脚本：`screen_color/out/live-ops/{01…08}-*.sh`（每条 `sudo -E /bin/bash "<脚本绝对路径>"`）。

一页流程：

| # | 动作 | 输出/判定 | 本次记录 |
|---|---|---|---|
| 0 | precheck（只读） | 两 out 不存在 + 身份/stock 核对 | 已跑 |
| 1 | CP V3 write（`--wbi-drop`） | after `7e6b3763…` | **PASS** |
| 2 | 冷启 #1 → CP verify | readback `7e6b3763…`；屏幕应保持 stock 观感 | **PASS** |
| 3 | AP V4 install（`--wbi-drop`） | appFw `26ca5183…` + `_f` EN/ZH；`INCOMPLETE`（正常） | **PASS** |
| 4 | 冷启 #2 → AP verify `--expect candidate` | 三件 = candidate、func_j 仍 stock | **PASS** |
| 5 | 菜单测试（3 行/开关/7 温/15 色调/持久化/SR 页） | 无照片/无逐项记录 | **owner-reported**（未量化） |
| 6 | 回中性（校色=关、色温=标准、色调=标准） | 屏幕回 stock 中性 | 未记录 |
| 7–10 | AP rollback → 冷启 → rbv → CP rollback → 冷启 → rbv | 全回 stock | **未执行** |

### 3.1 菜单测试（将来复测方法；本次无照片）

进入 `设置 → 取景器/显示屏` 页末尾，应出现 3 行：
1. **屏幕校色 / Screen Color Calibration**：关(value1, 默认)/开(value0)。
2. **屏幕色温 / Screen Color Temp**：暖+4(A4)…标准(0)…冷−2(B2)，value 0..6。
3. **屏幕色调 / Screen Tint**：偏绿 G+6…G+0.5 / 标准(0) / 偏品 M+0.5…M+6，15 档。

真开关测试（S1–S6）：关时改色温/色调仍中性；开→生效；关→回中性；开/关冷启均持久化。判读表见 [EXPECTED-TABLE.md](../screen_color/EXPECTED-TABLE.md) 与 [VERDICT-GUIDE.md](../screen_color/out/menu-analysis/VERDICT-GUIDE.md)。**本次没有照片/量化。**

### 3.2 回滚（05–08；未执行，待机主）

按 `screen_color/out/live-ops/05-ap-rollback.sh` → 冷启 → `06-ap-rollback-verify.sh` → `07-cp-rollback.sh` → 冷启 → `08-cp-rollback-verify.sh`。期望三件回 stock（appFw `10eee311…`、`_f` `1474d39e…`/`64530df8…`、CP `7ae3e710…`）。

---

## 4. 停手条件

- 离线预检 FAIL；out 已存在；`sudo` 不可用/euid≠0；SN/身份不符；任一步 exit≠0；后屏整屏偏色/黑屏/花屏/0D68/0E86 不可达 → **停手，保留 out/logs，交 lead**。
- 3 行不出现/空白/错序/崩溃、开关不能切、关不中性、开不生效、开/关后语音/焦点/音频异常 → 停手回滚。
- WBI drop 超时：**不要重跑 write/rollback**，只补 `wbi-drop`（AP：`stage2_driver.py wbi-drop --after-step rollback --out <AP out>`；CP 按 `cp_only_driver.py wbi-drop --after-rollback`），再冷启 + 对应 verify。

---

## 5. 边界（没验证什么、别声称什么）

- **仅 Studio 2.11**；EVF/录制/HDMI 未单独验证；G2（Pico→fastboot）恢复仅纸面。
- **真机自动证据仅 01–04**；**回滚未确认**（rollback=null，无 05–08）——**不得写「已回滚 / ROLLED_BACK」**，除非亲自确认 result JSON 变为 `ROLLED_BACK / stock`。
- **机主口头表示验收完毕，但无照片/逐项记录/量化** → **不得写「菜单测试 PASS」或声称实测幅度**；V4 的 tint 阶梯幅度（d1 R/G 0.914 … d15 1.085）只有离线预测。
- 3 行呈现/可点、真开关生效、持久化、S-A 非语音读屏副作用、`_f` 长描述换行、loader RELACOUNT、SR stale children、`ui_type=0x3f4` → **全部待真机验证**。
- 独立交叉验收（81/81）是离线；真机 PASS 来自 driver readback JSON；无仪器测色。

## 6. 关键哈希速查

| 项 | SHA-256 |
|---|---|
| V4 appFw 候选 | `26ca51834dea961cc028ca42ce289dc228463d76fde7df565fb1fe5a11d8c7b2`（99,960,744 B，**不重分发**） |
| `_f` EN 候选 | `818879236d9388a51640ac121fc4a88320f42ea9c949a7e7772306486215e2f7`（146,472 B） |
| `_f` ZH 候选 | `37e982c881ae0550776750c57ee7073846c404bb2af6b9f30f1321233c175cb4`（126,640 B） |
| CP 候选（V3 复用） | `7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7`（18,085,024 B） |
| stock CP / appFw / `_f` EN / `_f` ZH | `7ae3e710…` / `10eee311…` / `1474d39e…` / `64530df8…` |
| func_j EN / ZH（不写） | `9609ba79…` / `35f7f7ed…` |

完整 sha 台账见 `screen_color/SHA256SUMS` 与 [research/screen-color/data/README.md](../research/screen-color/data/README.md)。
