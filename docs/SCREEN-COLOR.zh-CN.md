# A7CR 机内屏幕校色（V3）· 使用与上机说明

> 状态：**研究预发布**（2026-12-24）· 仅 **Studio 2.11 build pair**（stock CP `7ae3e710…` / appFw `10eee311…`）· 无签名、无 DAT、不是固件升级
> **V3 16 档新映射** · 真机 CP+AP write/verify **PASS** · **菜单拍照测试按机主指示跳过** · **验收完成**（机主 2026-12-24）· 设备记录时 = **V3 candidate、未回滚**
> 配套：[验证记录](SCREEN-COLOR-VALIDATION.zh-CN.md) · [方案与研究](../research/screen-color/README.md) · [screen_color 包索引](../screen_color/README.md) · [数据与读表说明](../research/screen-color/data/README.md)

> [!IMPORTANT]
> **`screen_color/` 是 GitHub 产物快照，不是 clone 后可独立运行的上机工具链。**
> 两个写驱动（`cp-driver/cp_only_driver.py`、`stage2/stage2_driver.py`）与 V3 工作树逐字节一致（sha 已钉死），运行期依赖**未随仓库发布**的 `work/live/orch/{protocol,backend,run_dump,...}.py`、`round3/g1/{g1_driver.py,g1write.so,wbi.so}`、`work/live/worker/a7cr-partdump.so`、`repo-a7c2/src/fl23/vendor`（pmca）、`work/screencolor-port/round2/g0`，以及工作树里的 stock `cpapp`（不重分发）与 `stage2/build/stock_cache/appfw.bin`（99.96 MB，不在包内）。
> **请不要在仓库里执行 `python3 screen_color/cp-driver/... write`（会 ImportError）。**
> 本说明的真机命令全部用**完整工作树路径**（`work/screencolor-port/round7/v3/...`，与 `v3/RUNBOOK.md` 的实测命令一致）；仓库 `screen_color/` 只能用于阅读、核对 SHA 与读源码。**所有运行（包括 `live/run_tests.py`、`verify_candidate.py`）都要完整工作树**——它们会向上找 `analysis/a7cr_tar` 与 `work/screencolor-port`，并读 stock cpapp / `nflasha15`。路径对照见 §10。

> **V2-B 已被 V3 取代（历史）。** V2-B（2026-12-23 的上一版：0=固件预设 / 8=原厂直通 / G+3.5…M+3.5）已完成过自己的真机写入、菜单照片量化与回滚，但它的映射与 UXC 已被 V3 换掉；**V2-B 的 cpapp / UXC / driver / out 一律不要用于本轮**，V2-B 的菜单测量数字也不是 V3 证据。旧 sha 只保留在 `research/screen-color/data/hashes.json` 的 `superseded_history`（历史）组里。

---

## 0. 这是什么

A7CR **机背 LCD（slot 0）的机内实时校色菜单**：复用 `设置 > ★可访问性 > 屏幕色彩调节` 页面（原本是 Sony 的 Screen Reader 两行），把菜单值经 AP helper / UXC 与 CP live 引擎实时送到后屏的 RGB gain。来源是 Jack 的 A7C2 屏幕校色 PR #123（head `3a9b6f95`）的 A7CR 移植，A7CR 侧重新定位了全部锚点。

页面上的可调行（V3）：

| 菜单行 | 复用/原名 | 底层键 | 取值 | 本方案用途 |
|---|---|---|---|---:|---|
| 屏幕色彩调节 开关 | Screen Reader 开关 | `0x7d1` / BK4 `0x02cf0475` | 0/1 | **voice lock：仍恒为「关」，不调色**；不要反复试 |
| **色温 (A-B)** | Screen Reader Speed | `0x7d2` / BK4 `0x02cf0476` | raw 0..6 | 7 档 A–B 白点（暖↔冷，V3 未改） |
| **色彩模式 (0-15)** | Screen Reader Volume | `0x7d3` / BK4 `0x02cf0477` | raw 0..15；`display = 15 − raw` | 16 档 profile（**V3 新映射**，见下） |
| 长按切换 | 另一 Sony 属性 | `0x7d4` / `0x02cf13c5` | — | 与调色无关，保持默认 |

**V3 的 16 档**（菜单数字 = `display`）：

| display | 名称 | cfg | 说明 |
|---:|---|---|---|
| **0** | **原厂直通 / Stock Neutral** | absolute `{}` | 不套 boot 预设的绝对中性 |
| 1 | 偏绿 G+6 | `tint_gm: −6.0` | 1–7 由强到弱 |
| 2 | 偏绿 G+5 | `tint_gm: −5.0` | |
| 3 | 偏绿 G+4 | `tint_gm: −4.0` | |
| 4 | 偏绿 G+3 | `tint_gm: −3.0` | |
| 5 | 偏绿 G+2 | `tint_gm: −2.0` | |
| 6 | 偏绿 G+1 | `tint_gm: −1.0` | |
| 7 | 偏绿 G+0.5 | `tint_gm: −0.5` | |
| **8** | **固件默认 / Firmware Default** | `BOOT_DEFAULT` | 套 boot 预设；本候选 boot = neutral → 与 d0 数值相同 |
| 9 | 偏品 M+0.5 | `tint_gm: +0.5` | 9–15 由弱到强 |
| 10 | 偏品 M+1 | `tint_gm: +1.0` | |
| 11 | 偏品 M+2 | `tint_gm: +2.0` | |
| 12 | 偏品 M+3 | `tint_gm: +3.0` | |
| 13 | 偏品 M+4 | `tint_gm: +4.0` | |
| 14 | 偏品 M+5 | `tint_gm: +5.0` | |
| 15 | 偏品 M+6 | `tint_gm: +6.0` | |

- `BOOT_PROFILE_RAW = 7` → state 零 → `color_idx 7` → **`display = 15 − 7 = 8` = 固件默认** → 本候选 boot 为 neutral，默认显示即原厂中性观感。`BOOT_TEMP_RAW = 4`（标准）。
- **7 档色温不变**：A4 / A3 / A2 / A1 / 标准 / B1 / B2 → `temp_ab` +10 / +7.5 / +5 / +2.5 / 0 / −2.5 / −5（每档 2.5，12.5 mired）；4 暖 2 冷来自原 7 槽与出厂默认 raw 4。
- **没有饱和度 / 色相 / gamma / 对比度档**：A7CR 的 Matrix2 不可用（`through=0` → 整屏洋红，round4 六候选证），D1=A 永久停用；V3 所有档只走已验的 gain 路径（同一套 `white_point_gains` 数学）。
- **`d0 ≡ d8`**：neutral boot 下两者都 128/128/128（gamma 0）；0 是 absolute `{}`（原厂直通），8 是 `BOOT_DEFAULT`（固件默认）——语义不同、数值相同。**不要拿「0 与 8 一样」判「表没生效」**；判据看 1–7 / 9–15 相对 0/8 的差。

写入面（只有这些）：

| 目标 | before（stock，必须精确匹配） | after（V3 候选） | 本次写入 |
|---|---|---|---|
| `/cp/cpapp-b.bin` | `7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306`（18,085,024 B） | **`7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7`** | **10 窗 / 1,241 B**（157 diff runs / 792 B；只含 7 hook 字 + 176 B cave + 1,044 B live_code） |
| `/usr/lib/appFw.so` | `10eee311fd2561c81a8bd484d8aee10adedbf3188b85273fcf726f1d3a6dbc1a`（99,960,744 B） | **`262977cd9ff7108452a9ffb9fb5724e7138b05b1315897134e527e447389c58c`**（未变） | **14 窗 / 255 B** |
| `/usr/share/app/string_english_func_j.uxc` | `9609ba795f4c19a2ab4f7b9f8c3c194d53c44e7f4b263665e4087cb5824aaaec`（158,100 B） | **`fdee59ba797f764c75d4a98ef8113a12cc9a349bd2e6301c8ecbac883a82626d`**（158,972 B） | 3 窗：46 B 编辑 + 872 B append @158,100 |
| `/usr/share/app/string_simplifiedchinese_func_j.uxc` | `35f7f7eda7f2257598c0e5680ec24787cec01e16423e885097e2693a19bfd3c2`（138,300 B） | **`39b844764f3feef2ad96f7d81e8283ba0ddf2b894551686e632bf981e663429f`**（139,172 B） | 3 窗：46 B 编辑 + 872 B append @138,300 |

- appFw 候选与 V2-B 时期相同（V3 只改 CP 表 + 2 个 UXC）；UXC 文案改 2 条：`0x02008778`（模式 0 为原厂直通）与 `0x02008790`（V3 16 档说明），其余 21 条同。
- **V3 相对 stock**：cpapp 792 B / 157 段（7 hook 25 B + cave 89 B + live_code 678 B；state 0）；**V3 相对已被取代的 V2-B**：cpapp 仅 **16 B / 15 段**（全在 16 档 lookup 表 d1–d5、d11–d15；机器码 / cave / hook / state 0 差），UXC 2 条文案变。两个 diff 不要混。
- **不写**：`live_state` 文件页（`0x4800..0x4840` 必须保持全零）、NOR、`nflasha1`、`/setting`、BK4（`0x7d2/0x7d3` 的声明值只随候选，不写 setting 记录层）。`--wbi-drop` 只让 WBI 镜像失效，使冷启载入新代码。

---

## 1. 当前状态（截至 2026-12-24 记录）

**V3 的真机写入 + verify 已按顺序完成；菜单拍照测试按机主指示跳过；验收完成；回滚尚未执行**（由机主随后执行）。

| 步骤 | 状态 | 证据（`screen_color/` 内） |
|---|---|---|
| CP V3 write（`--wbi-drop`）→ 冷启 → **CP verify** | **PASS**（readback = `7e6b3763…`，`final_state=candidate`） | `cp-driver/out/v3-cponly-run1/cponly-{write,verify,result}.json` |
| AP V3 install（`--wbi-drop`）→ 冷启 → **AP verify `--expect candidate`** | **PASS**（三件 = candidate，`final_state=candidate`） | `stage2/out/v3-ap-install-1/s2-{write,verify,result}.json` |
| 菜单拍照测试 | **按机主指示跳过** — 无照片、无 `measure_plate` 量化、无逐档肉眼记录；**不声称菜单测试 PASS** | `out/v3-menu-test-1/README.md`（`photo/` 空）；`ACCEPTANCE.md` |
| 验收 | **完成**（机主 2026-12-24 宣布） | `ACCEPTANCE.md` |
| 回滚（AP rollback → 冷启 → AP rbv → CP rollback → 冷启 → CP rbv） | **尚未执行** — `cponly-result.json` / `s2-result.json` 的 `verdict=PASS`、`final_state=candidate`、`rollback=null`；**没有 rollback run 记录** | — |

**真机时间线（2026-12-24 CST = UTC+8）**：

| 步 | CST 时段 | 结果 |
|---:|---|---|
| 1 | 10:33:13–10:33:42 | CP V3 write PASS：`7ae3e710…` → **`7e6b3763…`**；10 窗 / 1,241 B；同会话 readback OK |
| 2 | 10:33:42–10:34:01 | WBI drop PASS（CP） |
| 3 | — | 冷启动 #1 → MSC `054c:0e86` |
| 4 | 10:36:08–10:36:32 | CP verify PASS：readback `7e6b3763…`；`PASS / candidate` |
| 5 | 10:37:50–10:39:02 | AP V3 install PASS：appFw `262977cd…` + UXC EN `fdee59ba…`（158,972 B）+ UXC ZH `39b84476…`（139,172 B） |
| 6 | 10:39:02–10:39:20 | WBI drop PASS（AP） |
| 7 | — | 冷启动 #2 → MSC `054c:0e86` |
| 8 | 10:48:52–10:49:46 | AP verify PASS：三件 = candidate；`PASS / candidate` |
| 9 | — | **菜单拍照测试：跳过**（机主指示） |
| 10 | — | **回滚：未执行**（`rollback=null`；机主自行执行） |

> **如果你接手的是本轮 run**：**截至本记录（2026-12-24）**，相机停在 **candidate** 状态（CP `7e6b3763…` + AP appFw `262977cd…` + V3 UXC `fdee59ba…` / `39b84476…`）；回滚由机主随后执行（先读 `cponly-result.json` / `s2-result.json` 确认：若已是 `ROLLED_BACK / stock` 则无需再回滚）。若仍是 candidate：**不要重新 write**；按 §5.9–5.14 回滚（用**同一个** out 目录 `v3-cponly-run1` / `v3-ap-install-1`，它们是本次 write/verify 的原始 out）。回滚完成判据：两个 result JSON 都是 `verdict=ROLLED_BACK`、`final_state=stock`，readback = stock 四个 sha。
> **两个实机 out 目录已存在**（含本次 write/verify 证据）。**不要再拿它们做新的 write**；**如果你要重新做一轮完整上机**：整段把 out 换成**尚不存在**的新目录名（如 `v3-cponly-run2`、`v3-ap-install-2`），同一轮始终共用一个 out；已存在的 out 会被 driver 拒绝（不要 `--force`）。

---

## 2. 兼容性（硬前提）

**只适用于 Studio 2.11 的 build pair**（下述四个 stock 哈希必须精确匹配）：

| 对象 | stock SHA-256 | 大小 |
|---|---|---:|
| `/cp/cpapp-b.bin` | `7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306` | 18,085,024 |
| `/usr/lib/appFw.so` | `10eee311fd2561c81a8bd484d8aee10adedbf3188b85273fcf726f1d3a6dbc1a` | 99,960,744 |
| `/usr/share/app/string_english_func_j.uxc` | `9609ba795f4c19a2ab4f7b9f8c3c194d53c44e7f4b263665e4087cb5824aaaec` | 158,100 |
| `/usr/share/app/string_simplifiedchinese_func_j.uxc` | `35f7f7eda7f2257598c0e5680ec24787cec01e16423e885097e2693a19bfd3c2` | 138,300 |

- **不要用于 2.70 / 2.53 / 2.01 或其他版本/其他 build pair。** 版本号更大不表示兼容；driver 在写入前逐窗核对 before 字节/整文件 SHA，不符会拒绝（exit 2，不写）。
- 设备身份由 driver 核验：`ILCE-7CR`、唯一的 MSC 接口 `054c:0e86`；写事务进入服务模式 `054c:0336` 后回到正常模式。
- 本方案不改 `nflasha1`/NOR，不碰签名、不做 DAT；它**不是**固件更新。`--wbi-drop` 只让 WBI 镜像失效，使冷启载入新代码（V2-B 真机已验证过这条冷启加载路径；V3 的 CP verify 只读回 `/cp` 文件，未做菜单行为验证）。
- **G2 恢复演练仅纸面**（D3=A 书面接受）：没有已验证的 Pico→fastboot 恢复路径；能连 MSC 时用 §5.9–5.14 回滚是唯一已演练的退路。
- **不要混用 V2-B 的 driver/UXC/cpapp**：V3 的 driver 把 V3 新 sha 钉死了，旧产物会在 before/candidate 检查处被拒。

---

## 3. 两轴菜单

### 3.1 色温 (A-B)：7 档，4 暖 2 冷（V3 未改）

| raw（0x7d2） | 菜单 | `temp_ab` | mired | CCT（标称） | gain (R,G,B) | R/G | B/G | 光感 |
|---:|---|---:|---:|---:|---|---:|---:|---|
| 0 | 暖 +4 (A4) | +10.0 | 203.75 | 4908 K | 128, 118, 104 | 1.0847 | 0.8814 | 最暖 |
| 1 | 暖 +3 (A3) | +7.5 | 191.25 | 5229 K | 128, 121, 110 | 1.0579 | 0.9091 | 暖 |
| 2 | 暖 +2 (A2) | +5.0 | 178.75 | 5594 K | 128, 123, 116 | 1.0407 | 0.9431 | 微暖 |
| 3 | 暖 +1 (A1) | +2.5 | 166.25 | 6015 K | 128, 126, 122 | 1.0159 | 0.9683 | 很微暖 |
| **4** | **标准 (0)** | **0.0** | 153.75 | 6504 K | **128, 128, 128** | 1.0000 | 1.0000 | **中性**（默认） |
| 5 | 冷 −1 (B1) | −2.5 | 141.25 | 7080 K | 122, 124, 128 | 0.9839 | 1.0323 | 微冷 |
| 6 | 冷 −2 (B2) | −5.0 | 128.75 | 7767 K | 116, 121, 128 | 0.9587 | 1.0579 | 最冷 |

- 每档 **2.5 `temp_ab` = 12.5 mired**（`MIRED_PER_STEP = 5.0` 是 1 个 `temp_ab` 单位）。4 暖 2 冷来自 Sony 的 7 个原始档位与出厂默认 raw=4=标准。
- 暖：R 保 1.0，G 降、B 降得更多（R/G↑、B/G↓）；冷：B 保 1.0，R 降最多。每档是「最强通道保 1.0、其余压下去」的减光型白点。
- 色温预测值来自公式（与 V2-B 的表相同）；**本轮 V3 未做菜单量化**（色温档未重测）。上表里的 CCT 是 `1e6/mired` 的名义值，不是仪器读数。

### 3.2 色彩模式 (0-15)：V3 16 档 tint 阶梯

`display = 15 − raw`（菜单显示 0..15 就是 display；`0x7d3` 的 raw 是反序的）。neutral boot（gain 128/128/128、gamma 0）下实际 gain 与预测（相对 d8）：

| display | 中文 | EN | cfg | gain (R,G,B) | R/G ×d8 | B/G ×d8 | Y ×d8 |
|---:|---|---|---|---|---:|---:|---:|
| **0** | **原厂直通** | **Stock Neutral** | absolute `{}` | **128,128,128** | 1.0000 | 1.0000 | 1.0000 |
| 1 | 偏绿 G+6 | Tint Green G+6 | `tint_gm: −6.0` | 117,128,119 | **0.9141** | **0.9297** | 0.9767 |
| 2 | 偏绿 G+5 | Tint Green G+5 | `tint_gm: −5.0` | 119,128,120 | 0.9297 | 0.9375 | 0.9805 |
| 3 | 偏绿 G+4 | Tint Green G+4 | `tint_gm: −4.0` | 121,128,122 | 0.9453 | 0.9531 | 0.9850 |
| 4 | 偏绿 G+3 | Tint Green G+3 | `tint_gm: −3.0` | 123,128,123 | 0.9609 | 0.9609 | 0.9889 |
| 5 | 偏绿 G+2 | Tint Green G+2 | `tint_gm: −2.0` | 124,128,125 | 0.9688 | 0.9766 | 0.9917 |
| 6 | 偏绿 G+1 | Tint Green G+1 | `tint_gm: −1.0` | 126,128,126 | 0.9844 | 0.9844 | 0.9955 |
| 7 | 偏绿 G+0.5 | Tint Green G+0.5 | `tint_gm: −0.5` | 127,128,127 | 0.9922 | 0.9922 | 0.9978 |
| **8** | **固件默认** | **Firmware Default** | `BOOT_DEFAULT` | **128,128,128** | 1.0000 | 1.0000 | 1.0000 |
| 9 | 偏品 M+0.5 | Tint Magenta M+0.5 | `tint_gm: +0.5` | 128,127,128 | 1.0079 | 1.0079 | 0.9944 |
| 10 | 偏品 M+1 | Tint Magenta M+1 | `tint_gm: +1.0` | 128,126,128 | 1.0159 | 1.0159 | 0.9888 |
| 11 | 偏品 M+2 | Tint Magenta M+2 | `tint_gm: +2.0` | 128,124,128 | 1.0323 | 1.0323 | 0.9777 |
| 12 | 偏品 M+3 | Tint Magenta M+3 | `tint_gm: +3.0` | 128,123,127 | **1.0407** | **1.0325** | 0.9715 |
| 13 | 偏品 M+4 | Tint Magenta M+4 | `tint_gm: +4.0` | 128,121,127 | 1.0579 | 1.0496 | 0.9603 |
| 14 | 偏品 M+5 | Tint Magenta M+5 | `tint_gm: +5.0` | 128,119,127 | 1.0756 | 1.0672 | 0.9491 |
| 15 | 偏品 M+6 | Tint Magenta M+6 | `tint_gm: +6.0` | 128,118,127 | **1.0847** | **1.0763** | 0.9436 |

- 32..240 clamp、identity matrix、through=1、无 `FLAG_MAT2`；flags（live magic `0xB0`）：0/8 为 `0xB1`，其余 `0xB9`（`+0x08 gain_en`）；gamma poly 全 0。
- **d0 与 d8 同为 128/128/128**（本候选 boot = neutral）；两者语义不同：0 是 absolute 原厂直通，8 是固件默认（跟随 boot 预设）。**不能拿「0 与 8 一样」判「表没生效」。**
- **幅度比 V2-B 大近一倍**：d1 R/G 0.914（R −8.6%、B −7.0%）、d15 R/G 1.085（G −7.8%）、B/G 1.076。V3 的 16 行两两不同（除 0/8）；R/G、B/G 全表单调；全 336 行无 clamp。
- **V3 没有实测**：本轮菜单拍照测试已按机主指示跳过 → 上表是 **neutral boot 的零噪声预测**，不是照片量化结果；**不得写「菜单测试 PASS」或声称实测幅度**。将来复测判读按 §6。

### 3.3 组合：profile 28 B → gain × temp

- 每档 profile = 28 B：`rgb_gain_q7[3]`（**R,G,B**；128=1.0）、`flags`（1 B）、`gamma_poly_q10`（`i16×3`；V3 全 0）、`matrix2_q8`（`u16×9`；恒等）。
- 最终 config 由 `compute_active_config(boot, temp_idx, color_idx)`：
  1. `display = 15 − (color_idx & 0xf)`；取 `profile[display]` 的 28 B；
  2. **只把前 3 字节 gain** 逐通道乘色温表：`active.gain[i] = clamp((profile.gain[i] * temp.q7[i] + 64) >> 7, 32, 240)`；
  3. flags / gamma / matrix 字节原样保留（V3 全 0 / identity / through=1）。
- 所以两条轴独立但相乘：**色温 = 全局白点倍率**，**色彩模式 = 该档 tint**。要「只调 tint」→ 色温放标准 (0)。例：d1 @ 暖+4 = `(117×128+64)>>7, (128×118+64)>>7, (119×104+64)>>7` = `117, 118, 97`；d15 @ 冷−2 = `(128×116+64)>>7, (118×121+64)>>7, (127×128+64)>>7` = `116, 112, 127`（均经 `compute_active_config` 复核）。
- 全 7×16 = 112 格 gains 见 `research/screen-color/data/v3-grid-7x16.json`（V3 无任何格触 32/240 clamp；grid gain 范围 97..128）。
- 色温表由 **boot 的 tone 指数**算出；V3 的 boot 是 neutral（tone=1），所以这里没有 gamma 耦合。

### 3.4 state / 默认 / stored setting

`LIVE_STATE` = `0x10C800`，64 B（全零 = boot 态）：

| 偏移 | 含义 | 编码 | 零值解码 |
|---:|---|---|---|
| +5 | temp_idx | `temp_idx ^ 4`（0..6） | 4 → 标准（temp_ab 0） |
| +6 | color_idx | `color_idx ^ 7`（0..15） | 7 → `display = 15 − 7` = **8** → 固件默认 |
| +7 | dirty | 0 clean / 1 pending / 2 repeated | 0 |
| 其余 | 保留 | 0 | — |

- **默认 state=0 → temp 4 + display 8 = 固件默认**（本候选 neutral boot → 原厂中性观感）。候选文件里的 state 页仍是 64×0（不烘焙 state）；运行期 state 由 CP 启动清零 + AP stored 值决定。
- AP helper 冷启后会发 **stored `0x7d3`**（和 `0x7d2`）的值覆盖 state → **只有 stored=8 才对应 display 8**。**上机前/拍照前先把 `色彩模式` 设成 8、`色温` 设成 标准 (0)**，之后冷启会保持。
- **历史残留**：V2-B 菜单测试最后停在 display 15（raw 0）；装 V3 AP 后 AP helper 重发 stored → V3 解释成 **display 15 = 偏品 M+6**（整屏偏品，属预期、不是故障）。本轮 V3 未做菜单测试，**没有 stored 值复位的记录**——若你接手时屏幕偏品，先看菜单里 `色彩模式` 是不是 8，并按 §5.7 归位。
- IPC：AP→CP 走 `0x0164`（`dev=1`）；`value` 高 4 位是 tag：`0xA0|raw` = 色温 → state+5，`0xB0|raw` = 色彩模式 → state+6；比较旧值→不同才置 dirty，LCD active 时 request=1，tick tail 重发；dirty 清掉后才 apply。

---

## 4. 上机前准备

**需要的环境**（本次实测）：macOS（Apple Silicon）、完整工作树（不是 GitHub clone）、Python 3.9+ 与 `unicorn`/`capstone`（仅离线测试用）、`sudo -E`（进服务模式 / 读 `/dev/cnflasha*` 需要 euid 0）。工作树根本次为：

```text
/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev
```

下面的命令用这个路径（实测原样）；**若你的工作树在别处，把前缀整段替换成你的工作树根**。`--out` 里的 `v3-cponly-run1` / `v3-ap-install-1` 是本次实际用过的目录（里面已有 write/verify 证据）；**新一轮请改新名**。

### 4.1 离线预检（非 root；先跑，任何 FAIL → 不要开始真机）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/run_tests.py"

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/cp_only_driver.py" selftest

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/cp_only_driver.py" check \
    --candidate "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/live/out/studio211/cpapp-menu.bin"

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/live/run_tests.py"

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/stage2_driver.py" check

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/stage2_driver.py" selftest

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/tests/run_tests.py"

(cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/live"      && shasum -a 256 -c SHA256SUMS)
(cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver" && shasum -a 256 -c SHA256SUMS)
(cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2"    && shasum -a 256 -c SHA256SUMS)
(cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3"           && shasum -a 256 -c SHA256SUMS)
```

> 子目录的 `SHA256SUMS` 用的是**相对各自目录**的路径 → 必须 `cd` 到该目录再 `-c`（上面的 `(cd ... && shasum ...)` 写法）。`v3/SHA256SUMS` 是根，按 v3 根相对路径。
> 全部命令都是完整绝对路径（不使用 shell 变量）；若工作树不在 `/Users/solomoncao/.../A7CR firmware dev`，把前缀整段替换成你的工作树根。

期望（实测数）：

| 检查 | 期望 |
|---|---|
| `cp-driver/run_tests.py` | `unittest: ran=42 failures=0 errors=0` + `mock_session: 41/41 PASS` → `RESULT: PASS` |
| `cp_only_driver.py selftest` | `selftest: 113/113 PASS` |
| `cp_only_driver.py check --candidate …` | `PASS — candidate=live_cp_v3 sha256=7e6b3763… windows=10 bytes=1241 diff_runs=157 diff_bytes=792` |
| `live/run_tests.py` | `Ran 65 tests ... OK`（anchors 11 + live_engine 22 + tables 17 + contract 15） |
| `stage2_driver.py check` | `[s2] check: 48/48 PASS` |
| `stage2_driver.py selftest` | `[s2] selftest: 96/96 PASS` |
| `stage2/tests/run_tests.py` | **10/10 步 PASS**（含 SHA256SUMS -c） |
| `shasum -a 256 -c` 子目录 | live **36** / cp-driver **20** / stage2 **66** 条全 OK |
| `shasum -a 256 -c` 根 `v3/SHA256SUMS` | **162 条**全 OK（当前树；覆盖除 `out/`、`__pycache__` 外全部，含 `verify/`） |
| （可选）`.../v3/live/verify_candidate.py --dir .../out/studio211 --rebuild` | **47 checks / 0 failed**（golden 同 47；不带 `--rebuild` 43） |

**仓库侧（clone 之后）能做什么**：**只有只读校验**——`shasum -a 256 -c SHA256SUMS` 与读源码。`screen_color/` 是产物快照（158 文件 / 21.46 MB），包内 `SHA256SUMS` **157 条全 OK**。`live/` 的 `run_tests.py` / `verify_candidate.py` **同样需要完整工作树**：它们会向上找 `analysis/a7cr_tar` 与 `work/screencolor-port`，并读 stock cpapp / `nflasha15`；脱离工作树会报 `A7CR workspace root not found above …`。**不要在 clone 里跑它们。**

```bash
cd <repo>/screen_color
shasum -a 256 -c SHA256SUMS          # 157 条全 OK（clone 里唯一可直接跑的检查）
```

参考：**本包未收 golden201**。在完整工作树内从本快照的 `screen_color/live/` 跑：`run_tests.py` 为 **65 tests / 7 errors**（7 个 error 全是 `out/golden201/...` 缺失），`verify_candidate.py --dir out/studio211` 43/43、`--rebuild` 47/47。要 **65/65** 请回 `work/screencolor-port/round7/v3/live/` 原树。`cp-driver` / `stage2` 的 tests、`selftest`、`build_*` 也不能从 clone 跑（缺工作树依赖）；完整预检请用上面的工作树命令。

---

## 5. 真机操作（完整顺序；逐条照抄）

> 约定：**write / install** 的 `--out` 必须是**尚不存在的新目录**（若已存在 → 停手，不要复用，不要 `--force`）；同一轮的 **verify / rollback / rollback-verify** 必须使用与 write **同一个** out（driver 要从里面读前一步的证据）。
> **绝不加 `--force` / `--no-readback`**。**任何一步 exit != 0 → 停手，不重试**（先看 §7）。
> 写入事务期间（CP write / AP install / 两个 rollback）：**不要拔线、不要断电、不要关机**。
> 下面用本次记录的 out：`...cp-driver/out/v3-cponly-run1`、`...stage2/out/v3-ap-install-1`。**这两个目录已存在（含本次证据）→ 重做一轮请改成新名**（如 `v3-cponly-run2`、`v3-ap-install-2`）。
> **本次记录**：步骤 1–7 已执行且 PASS；步骤 8 按机主指示跳过；步骤 9（回中性）**没有记录**；步骤 10–15（回滚）**尚未执行**，由机主执行。

### 5.0 一页流程

| # | 动作 | 输出 / 判定 | 本次记录 |
|---:|---|---|---|
| 1 | 离线预检（§4） | 全 PASS | 已跑 |
| 2 | **CP V3 write**（`--wbi-drop`） | after = `7e6b3763…`；`cponly-result.json` = INCOMPLETE（正常） | **PASS**（10:33–10:34 CST） |
| 3 | **冷启动 #1** | 回 MSC `054c:0e86` | 完成 |
| 4 | **CP verify** | readback = `7e6b3763…`；屏幕应保持 stock 观感（state=0 → display 8 固件默认） | **PASS**（10:36 CST） |
| 5 | **AP install**（`--wbi-drop`） | 三件 = 候选；`s2-result.json` = INCOMPLETE | **PASS**（10:37–10:39 CST） |
| 6 | **冷启动 #2** | 回 MSC `054c:0e86` | 完成 |
| 7 | **AP verify `--expect candidate`**（必跑，不能省） | `s2-result.json` = PASS / candidate；三件 sha/size 对 | **PASS**（10:48–10:49 CST） |
| 8 | **菜单测试**（拍照） | 色彩模式 8 + 色温 标准 基线 → 0 → 1 → 4 → 7 → 9 → 12 → 15 → 8；R/G 单调、方向对 | **按机主指示跳过**（无照片/无量化） |
| 9 | **回中性** | 色彩模式 8、色温 标准 → 屏幕回 stock 中性 | 未记录（跳过） |
| 10 | **AP rollback**（`--wbi-drop`） | 三件回 stock | **未执行**（机主） |
| 11 | **冷启动 #3** | 回 MSC `054c:0e86` | **未执行** |
| 12 | **AP rollback-verify** | `s2-result.json` = **ROLLED_BACK / stock** | **未执行** |
| 13 | **CP rollback**（`--wbi-drop`） | before `7e6b3763…` → after `7ae3e710…` | **未执行** |
| 14 | **冷启动 #4** | 回 MSC `054c:0e86` | **未执行** |
| 15 | **CP rollback-verify** | `cponly-result.json` = **ROLLED_BACK / stock**；readback = `7ae3e710…` | **未执行** |

### 5.1 CP V3 write + WBI drop（sudo）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/cp_only_driver.py" write \
    --candidate "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/live/out/studio211/cpapp-menu.bin" \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/out/v3-cponly-run1" \
    --wbi-drop
```

期望：exit 0；`cponly-write.json`：`status=PASS`、`stop_reason=OK`、`request.window_count=10`、`window_bytes=1241`、`flags=0`、request **2,770 B**；`result.before_sha256=7ae3e710…` → `after_sha256=7e6b3763…`；`writes=10`、`readback_windows_ok=10`、`readback_bytes=1241`、`rollback_status=0`；同会话 readback = `7e6b3763…`；`cponly-wbi-drop.json` PASS；`cponly-result.json` 应为 `verdict=INCOMPLETE` / `stop_reason=awaiting_cold_boot_verify`（正常）。

**exit != 0 → 停手**（不重复写）；保留 out，回 lead。

### 5.2 冷启动 #1

```text
拔 USB → 关机 → 取电池 ≥60 s → 装回电池 → 开机 → 正常进入 → 接 USB → 确认电脑能看到 MSC 054c:0e86（唯一一台）
```

### 5.3 CP verify（只读；冷启后）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/cp_only_driver.py" verify \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/out/v3-cponly-run1"
```

期望：exit 0；`cponly-verify.json` `status=PASS`；`readback.sha256 == 7e6b3763…`、`equal_expected=true`、`equal_stock=false`；`cponly-result.json` `verdict=PASS`、`final_state=candidate`。
**马上看后屏**：此时 AP 还是 stock（菜单未变），state=0 → display 8 → **应保持 stock 观感**（无整屏偏色）。**verify FAIL / 整屏偏色 → 停手，不进入 AP install。**

### 5.4 AP install（sudo；`--wbi-drop`）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/stage2_driver.py" write --plan install --wbi-drop \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/out/v3-ap-install-1"
```

期望：exit 0；`s2-write.json` PASS；三件 after = 候选（appFw `262977cd…`、UXC EN `fdee59ba…` 158,972 B、UXC ZH `39b84476…` 139,172 B）；`readback` 的 `readback_bytes`：appFw **255**、UXC EN **918**、UXC ZH **918**；`i_blocks_sectors`：UXC EN **314**（+2，1 新块）、UXC ZH **274**（不变）；`file_size_after` 158,972 / 139,172；`remount.<t>` 三个 `status=0`（`rw_verified=1`、`ro_verified=1`）；`s2-wbi-drop.json` PASS；`s2-result.json` = INCOMPLETE（等冷启 verify）。

**FAIL → 停手**（看 `stop_reason`；`/usr` 可能留 rw 时不要继续写）。详见 `screen_color/stage2/RUNBOOK-STAGE2.md`。

### 5.5 冷启动 #2

```text
拔 USB → 关机 → 取电池 ≥60 s → 装回电池 → 开机 → 正常进入 → 接 USB → 确认 MSC 054c:0e86
```

### 5.6 AP verify `--expect candidate`（必做；不能跳过）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/stage2_driver.py" verify --expect candidate \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/out/v3-ap-install-1"
```

期望：exit 0；`s2-verify.json` PASS、`expected_state=candidate`；readback：`appfw.sha256=262977cd…` / 99,960,744 B、`uxc_en.sha256=fdee59ba…` / 158,972 B、`uxc_zh.sha256=39b84476…` / 139,172 B，三者 `equal_expected=true`；`s2-result.json` `verdict=PASS`、`final_state=candidate`。
**FAIL → 停手**，不进入菜单测试。

> **此时屏幕可能已经偏品（= display 15 / M+6）**：那是 V2-B 菜单测试留下的 stored 值（d15）被 AP helper 重发所致（见 §3.4）。**不是 verify 失败**，也**不是 V3 表错** → 直接进入 §5.7，先设 `色彩模式=8`、`色温=标准` 即回中性。

### 5.7 菜单测试（**本次已按机主指示跳过**；以下为将来复测的方法）

进入：`设置 > ★可访问性 > 屏幕色彩调节`。应看到四行：开关（`0x7d1`，**始终「关」是预期**——voice lock 设计，别反复试）、`色温 (A-B)`、`色彩模式 (0-15)`、`长按切换`（无关）。

> ⚠️ **先把 stored setting 归位到 8**：如果菜单里当前 `色彩模式` **不是 8**（历史残留，如 V2-B 测完留下的 15），**先把 `色彩模式` 设成 8（固件默认）、`色温` 设成 标准 (0)**；**之后冷启会保持 8**。
> **V3 文案核对**：菜单说明应显示 V3 新文案 —— `0原厂直通 / 8固件默认 / 1-7偏绿：G+6…G+0.5 / 9-15偏品：M+0.5…M+6`（EN：`0 Stock Neutral / 8 Firmware Default / 1-7 Green: G+6… / 9-15 Magenta: M+0.5…M+6`）。**若看到旧文案（「模式8为原厂」「G+3.5」「M+3.5」）→ 装错了 UXC（V2-B）→ 停手回滚、回 lead。**

- `色温` 放 **标准（0）**；**`色彩模式` = 8（固件默认）** → 按 MENU 回「屏幕色彩调节」**主菜单页**（整屏大灰板）→ 拍 **d8 基线**。
- 设 **`色彩模式` = 0（原厂直通）** → 回主菜单页 → 拍 **d0**（本构建应与 d8 同观感 / 同为中性）。
- 依次设 **d1 → d4 → d7 → d9 → d12 → d15**；**每档都按 MENU 回主菜单页**在大灰板前拍 1 张。
- 最后设回 **`色彩模式` 8 / `色温` 标准** → 主菜单页拍 **d8b**（回中性确认）。
- 拍照口径：固定 WB/曝光（参考 EXIF `1/46 s、ISO250、f/1.6、WhiteBalance=manual`），手机/相机固定不动，**同构图**；每次选档后等 ≥2 s 再拍；不要改缩放/对焦。每张记下「文件名 ↔ 菜单值 ↔ 时间」。
- 照片放（新目录；非 root 即可）：`.../round7/v3/out/v3-menu-test-1/photo/`（HEIC 可直接留档；量化前转 JPG）。**建议按固定文件名另存 JPG**：`d8.jpg`（基线）、`d0.jpg`、`d1.jpg`、`d4.jpg`、`d7.jpg`、`d9.jpg`、`d12.jpg`、`d15.jpg`、`d8b.jpg`（回中性）。
  - 转换 HEIC → JPG：`sips -s format jpeg "IMG_xxxx.HEIC" --out "d1.jpg"`（或从「照片」导出 JPG）。

```bash
mkdir -p "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/out/v3-menu-test-1/photo"
```

量化（非 root；要求 photo/ 里只有这 9 张 JPG；**基线 = d8**）：

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

/usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/measure_plate.py" \
    --dir "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/out/v3-menu-test-1/photo" \
    --base "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/out/v3-menu-test-1/photo/d8.jpg" \
    --json "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/out/v3-menu-test-1/plate-measurements.json"
```

> **本次 V3 没有做这一步。** 判读以相对 d8 的 `R/G` / `B/G` 比值为准（不要用整屏均值——会被白字/填充格稀释），按 §6 的 V3 预测表。
> **实测经验（上一轮 V2-B，历史）**：上一轮照片拍的是「色彩模式」**滑块页**（未拍主菜单大灰板），`measure_plate.py` 不适用；当时改用「未填充滑块灰格、位置归一化」法。V3 若只能拍滑块页：用同一套「未填充灰格」思路，但**旧脚本硬编码了 V2-B 的映射/路径，必须改成 V3（基线 d8、d0/d8 均中性；档位按 V3 数字）**，不要直接拿 V2-B 的旧数值/旧结论。

### 5.8 回中性

菜单里把 `色彩模式` 设回 **8（固件默认）**、`色温` 设回 **标准 (0)** → 按 MENU 回主菜单页 → 屏幕应回 stock 中性（若复测可拍 **d8b**，与 d8 差 <±3%）。

### 5.9 AP rollback（sudo；`--wbi-drop`）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/stage2_driver.py" rollback --wbi-drop \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/out/v3-ap-install-1"
```

期望：exit 0；`s2-rollback.json` PASS；三件 after 回 stock（appFw `10eee311…`、UXC EN `9609ba79…`、UXC ZH `35f7f7ed…`；size 99,960,744 / 158,100 / 138,300）；`uxc_en`/`uxc_zh` 各 `writes=2`（截断窗不 pwrite）、`appfw` `writes=14`；`file_size_after` 158,100 / 138,300；`remount.<t>` 三个 OK；`readback.all_ok=true`；`s2-rollback-wbi-drop.json` PASS；`s2-result.json` = INCOMPLETE / `awaiting_rollback_cold_boot_verify`（正常）。

### 5.10 冷启动 #3

```text
拔 USB → 关机 → 取电池 ≥60 s → 装回电池 → 开机 → 正常进入 → 接 USB → 确认 MSC 054c:0e86
```

### 5.11 AP rollback-verify（只读）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/stage2_driver.py" rollback-verify \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/out/v3-ap-install-1"
```

期望：exit 0；`s2-rollback-verify.json` PASS；`expected_state=stock`；`readback.all_ok=true`；三件 = stock sha/size；`s2-result.json` → **`verdict=ROLLED_BACK`、`final_state=stock`**（`step_status` 6 步全 PASS）。

### 5.12 CP rollback（sudo；`--wbi-drop`）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/cp_only_driver.py" rollback \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/out/v3-cponly-run1" \
    --wbi-drop
```

期望：exit 0；`cponly-rollback.json` PASS；`result.before_sha256=7e6b3763…` → `after_sha256=7ae3e710…`；同会话 readback = stock；`cponly-rollback-wbi-drop.json` PASS。

> **无论菜单测试结果如何都要回滚**（除非 §7 判「先取证停手」——那也不要让相机停在候选状态；能连 MSC 就先回滚）。

### 5.13 冷启动 #4

```text
拔 USB → 关机 → 取电池 ≥60 s → 装回电池 → 开机 → 正常进入 → 接 USB → 确认 MSC 054c:0e86
```

### 5.14 CP rollback-verify（只读；确认回到 stock）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/cp_only_driver.py" rollback-verify \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/cp-driver/out/v3-cponly-run1"
```

期望：exit 0；`cponly-rollback-verify.json` PASS；`readback.sha256 == 7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306`；`cponly-result.json` → **`verdict=ROLLED_BACK`、`final_state=stock`、`verified_state=stock`**。

---

## 6. 判读表（V3 **预测**；neutral boot；相对 d8 固件默认）

> ⚠️ **V3 的菜单拍照测试已按机主指示跳过：没有照片、没有量化、没有逐档肉眼结论。下表是离线预测 / 将来复测的判读目标，不是实测结果——不得写成「菜单测试 PASS」或「实测幅度符合预测」。**
> 表是 **neutral boot（gain 128/128/128、gamma 0、色温标准）** 的零噪声预测；口径：gain 是硬件乘性，通道相对比值 ≈ `gain_channel / 128`。

| d | 设定 | cfg | gain (R,G,B) | 预测 R/G ×d8 | 预测 B/G ×d8 | 预测 Y ×d8 | 应有观察 |
|---:|---|---|---|---:|---:|---:|---|
| **8** | **固件默认** | `BOOT_DEFAULT` | 128,128,128 | 1.000 | 1.000 | 1.000 | **基线**（stock 中性） |
| **0** | **原厂直通** | absolute `{}` | 128,128,128 | **1.000** | **1.000** | **1.000** | 与 d8 同中性（neutral boot 下等价） |
| 1 | 偏绿 G+6 | `tint_gm: −6.0` | 117,128,119 | **0.914** | **0.930** | 0.977 | 最绿：R、B 明显下降（R/G ↓8.6%） |
| 4 | 偏绿 G+3 | `tint_gm: −3.0` | 123,128,123 | **0.961** | **0.961** | 0.989 | 中等偏绿（R/G ↓3.9%） |
| 7 | 偏绿 G+0.5 | `tint_gm: −0.5` | 127,128,127 | 0.992 | 0.992 | 0.998 | 很轻的偏绿（R/G ↓0.8%） |
| 9 | 偏品 M+0.5 | `tint_gm: +0.5` | 128,127,128 | 1.008 | 1.008 | 0.994 | 很轻的偏品（G ↓0.8%） |
| 12 | 偏品 M+3 | `tint_gm: +3.0` | 128,123,127 | **1.041** | **1.033** | 0.972 | 明显偏品（R/G ↑4.1%） |
| 15 | 偏品 M+6 | `tint_gm: +6.0` | 128,118,127 | **1.085** | **1.076** | 0.944 | 最品（G ↓7.8%） |
| d8b | 回中性 | 同 d8 | 128,128,128 | 1.000 | 1.000 | 1.000 | 与 d8 差 <±3% |

**读法（按优先级）**：

1. **单调性**：R/G 相对 d8 应为
   **d1 (0.914) < d4 (0.961) < d7 (0.992) < d8 (1.000) < d9 (1.008) < d12 (1.041) < d15 (1.085)**；
   B/G 同向（0.930 → 1.076；d12 的 B/G 1.0325 略小于 R/G 1.0407）。**方向/顺序对**即说明 16 档 tint 阶梯生效。
2. **幅度**：d1 R/G **≤0.93**、d15 R/G **≥1.06** 为「幅度符合」；d4 ≤0.98、d12 ≥1.02 为符合。照片噪声/白平衡漂移 ±1–2% 属正常；若只在 ±0.5–1% 内动（且 d1/d15 也不动）→ 视为「没生效」（§7-B）。
3. **d8 基线**：应 = stock 中性观感；**d8b** 与 d8 差 <±3% → 回中性成功。
4. **d0**：本构建 boot = neutral，d0（原厂直通）与 d8（固件默认）**数值相同**（都 128/128/128）→ **不算失败**；不要拿 d0/d8 的差异作生效判据。若 d0 ≠ d8 且 d8 ≠ stock → 检查是否装错候选/旧 UXC（§7-B）。
5. **亮度 Y** 预期变化较小（d1 ×0.977、d15 ×0.944）——**不要用亮度作主判据**；本表只用色度 R/G、B/G。
6. V3 的档位名：**d1=G+6、d4=G+3、d7=G+0.5、d9=M+0.5、d12=M+3、d15=M+6**；不要再按 V2-B 的旧档名读。
7. **全 16 档**的完整预测（gain / R/G / B/G / Y / Δ%）见 `research/screen-color/data/v3-prediction-table.json` 与 `v3/EXPECTED-TABLE.md`。

**复测的 9 张采样**（d8 → d0 → d1 → d4 → d7 → d9 → d12 → d15 → d8b）与阈值见 `research/screen-color/data/v3-prediction-table.json` 的 `sample_plan` / `EXPECTED-TABLE.md` §4。**本次没有这些照片。**

---

## 7. 停手条件与失败处理

### 7-A 通用停手（任一触发即停，**不重试**）

- 离线预检任何 FAIL；out 目录已存在；`sudo` 不可用 / euid 非 0（driver 拒绝，未碰相机）；SN/身份不符（driver 自动拒绝）。
- 任一步 `exit != 0`：**不要重跑同一条命令**；保留该 `out/` 与 `events.jsonl`；看该步 JSON 的 `stop_reason`；回 lead。
- 后屏出现：**CP-only 阶段整屏偏色（不该有）、黑屏、花屏、不认卡、0D68、0E86 不可达** → 停手；先拍照/记录；能连 MSC 就照 §5.9–5.14 回滚，否则回 lead（G2 仅纸面）。
- AP install 的 remount 失败（`remount_rw_failed` / `remount_ro_failed` / `remount_report_*`）→ 停手；`/usr` 可能留 rw 时**不要继续写**。
- 写入事务期间：不要拔线、不要断电、不要关机。
- **绝不**：`--force`、`--no-readback`、手动改文件、重复发写、自行换 UXC/worker。

### 7-B 如果 V3 阶梯「没变化」（tint 未生效）

1. 先把 `色彩模式` 设回 8、`色温` 标准 → 回中性；2. 仍按 §5.9–5.14 完成 AP + CP 回滚与冷启 rbv（**不要让相机停在候选**）；3. 回 lead 排查（优先级）：stored setting 是否 8（V2-B 测完残留 d15 → V3 是 M+6）；AP/CP 版本是否配套（UXC 是否 `fdee59ba…`/`39b84476…`、CP 是否 `7e6b3763…`）；CP state 是否 0；0x0164 路由；4. 不要在本轮换表重打。

### 7-C stop_reason 速查（详见 `screen_color/stage2/RUNBOOK-STAGE2.md` §10 与 `screen_color/cp-driver/README.md`）

退出码：`0` OK · `2` preflight 拒绝（未写）· `3` 协议/传输/主机 IO 中断（结局未知）· `4` 校验不匹配/步骤 FAIL · `130` 中断。

| `stop_reason` | 含义 | 动作 |
|---|---|---|
| `euid_not_root` | 忘了 `sudo -E`（未碰相机） | 停手；用**新** out 前回 lead |
| `out_dir_not_empty` | out 已有旧证据 | 停手；不要 `--force`；回 lead 用新 out |
| `leftover_tmp_jiritsu` | 相机 `/tmp/jiritsu` 有残留（未写） | 停手；不要自行 clean；回 lead |
| `remount_rw_failed` | `/usr` remount rw 失败（EPERM…）；**未 open 目标、0 写入** | 停手；回 lead |
| `remount_ro_failed` | 写完成但回 ro 失败（`/usr` 可能留 rw） | **停手，不继续写**；冷启后再查；回 lead |
| `worker_result_not_ok` | worker 失败（多数已自动回滚） | 停手；看 result/`rollback_status`；回 lead |
| `readback_mismatch` | 同会话/冷启后读回与期望不符 | **停手**；不重写；回 lead |
| `request_staged_mismatch` / `result_missing` / `result_malformed` | 传输/结果问题（未确认写入） | 停手；保留 events；回 lead |
| `prior_write_evidence_missing` | 回滚缺前置证据 | 停手；回 lead |

AP install 部分成功（exit 4，某 target 已 `status=0`）→ 停手，**不要重跑 write**；保留 out 与 events；回 lead。若 lead 决定回滚，用 §5.9 的 `rollback --wbi-drop --out <同一 out>`（driver 会按 `s2-write.json.results` 里 `status=0` 的 target 做 partial rollback）。

### 7-D 已知事故：WBI drop 超时（V2-B 时期实际发生过）

**症状**：`rollback --wbi-drop` 或 `write --wbi-drop` 的**文件部分已成功**，但随后等 `054C:0336` 服务模式 90 s 超时 → exit != 0。
**分诊**：`s2-rollback.json` → `status=PASS` 且 `readback.all_ok=true` 且三件 after = stock → **文件回滚已成功**，失败只是 wbi-drop；**不要重跑 `rollback`**（三件已是 stock → 会 `BEFORE_SHA` 0 写入 → 把 `s2-rollback.json` 覆盖成 FAIL → `s2-result.json` 聚合假 FAIL）。只补做单独的 WBI drop（不写 `/usr`）：

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

sudo -E /usr/local/bin/python3 "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/stage2_driver.py" wbi-drop \
    --after-step rollback \
    --out "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/stage2/out/v3-ap-install-1"
```

期望：exit 0；`s2-rollback-wbi-drop.json` PASS（`wbi.before_mode "2\n"` → `after_mode "0\n"`；`fresh_drop_log=1`）。仍不行 → 回 lead。若因重跑导致 `s2-result.json` 聚合显示 FAIL：**以 `s2-rollback-verify.json` PASS + 三件 stock sha 为准**；不要手改 JSON。

---

## 8. 关键哈希速查

| 项 | SHA-256 |
|---|---|
| V3 studio `cpapp-menu.bin` | `7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7`（18,085,024 B） |
| V3 golden `cpapp-menu.bin`（不用于本机） | `d5c6cd4983b197dfca0acde83839089dca1c6a21984a09441bebfb8029d91a5a` |
| CP stock | `7ae3e7105cd6c6410b983370c6ec73c92c0f4b34912ffdb4e756a1d74d38f306` |
| appFw stock / V3 候选 | `10eee311…` / `262977cd9ff7108452a9ffb9fb5724e7138b05b1315897134e527e447389c58c` |
| UXC EN stock / V3 | `9609ba79…` / `fdee59ba797f764c75d4a98ef8113a12cc9a349bd2e6301c8ecbac883a82626d`（158,972 B） |
| UXC ZH stock / V3 | `35f7f7ed…` / `39b844764f3feef2ad96f7d81e8283ba0ddf2b894551686e632bf981e663429f`（139,172 B） |
| V3 CP 写驱动 `cp_only_driver.py` | `5bcaff101e47c9d85ec24fe6d7135d05520a625ad69cf48bf8ad8d4daa0d7818` |
| V3 stage2 写驱动 `stage2_driver.py` | `3251ede39dd63997b6397d2f0574e3fe2b3883aca67da07b5c9bb1e39f4a6f9f` |
| stage2 ABI / manifest | `a85acee3…` / `974ffdd1…` |
| V3 manifest studio / golden | `ab8a9417…` / `63d3ebe7…` |
| a7apwrite.so / a7remountprobe.so（未改） | `8ee1254f…` / `92b5a6c4…` |
| live_code neutral / demo | `f7b7d7e5…70b7ef` / `49dcf691…06d864`（1,044 B） |
| V3 `verify/VERIFY-REPORT.md` / `RESOLUTION.md` | `49050458…` / `1aab511f…` |

完整表（含 stock 全文、manifest、源码、driver 依赖、真机 run JSON、被取代的 V2-B 历史 sha）见 `research/screen-color/data/hashes.json`；完整 sha 台账见 `screen_color/REPORT.md` §2 与 `screen_color/SHA256SUMS`。

---

## 9. 边界（没验证什么、别声称什么）

- **只适用于 Studio 2.11 build pair**；不要用于 2.70 或任何其他版本/构建。
- **菜单拍照测试按机主指示跳过**（2026-12-24）：**没有 V3 照片、没有 `measure_plate` 量化、没有逐档肉眼结论**。**不得写「菜单测试 PASS」或声称 V3 实测幅度**；V3 的 tint 阶梯幅度（d1 0.914 … d15 1.085）只有离线预测。
- **设备状态（记录时）= V3 candidate、未回滚**：`cponly-result.json` / `s2-result.json` 是 `verdict=PASS`、`final_state=candidate`、`rollback=null`。**不要写「已回滚 / ROLLED_BACK」**，除非你亲自确认 result JSON 已变为 `ROLLED_BACK / stock`。回滚步骤见 §5.8–5.14，由机主随后执行。
- **独立交叉验收是离线**（2026-12-24 10:16–10:21 CST，早于 10:33–10:49 的真机 run）：覆盖表/候选/UXC/pins/文档/测试（206/206），**不覆盖真机读回**；真机 PASS 来自 driver 的 readback JSON。
- **G2（Pico→fastboot 恢复演练）仅纸面**（D3=A 书面接受）：没有已验证的恢复路径；除 MSC 回滚外不要假设有救砖手段。
- **EVF 未单独验证**；**录制 / HDMI / 其他输出未验证**。只声称后屏 LCD（slot 0）的校色路径。
- **`0x7d1` 开关仍恒关**（voice lock：speech gate + 3 clamp + helper 占位）；「总开关」方案分析已完成（S-A），**未 build、未上机**。
- **`d0` 与 `d8` 在 neutral boot 下数值相同**（0 原厂直通 / 8 固件默认）；若改 boot，只有 8 跟随；不要用 d0==d8 判「没生效」。
- **stored setting 残留**：V2-B 菜单测试最后停在 display 15（raw 0）→ 装 V3 AP 后 AP helper 重发 stored → V3 下 display 15 = M+6。本轮未做菜单测试，没有 stored 值复位记录；接手时先看菜单是否 8。
- **无仪器测量**：V3 没有任何实测颜色数字；V2-B 时期的照片相对比是历史，不是 V3 证据。
- **离线验证证明的是文件/窗口/哈希/引擎数学正确**，不等于 ISP 对每个字段的解释都被证明。不要用电脑模型/预览替代机身实测。
- 研究预发布，无签名、无 DAT、不是固件；`/usr` 为 ext2 无 journal、V3 UXC 仍会为 EN 重分配 1 个块（i_blocks 314）；写事务期间断电/拔线有风险；G2 仅纸面。
- 若将来启用总开关，`0x7d1=On` 的 Sony 读屏非语音副作用未证；不要宣传「已打开屏幕阅读器」。
- **V2-B 已废**：不要用 V2-B 的产物或把它的测量当 V3 证据。V3 相对 V2-B 只改 16 B 表 + 2 条 UXC 文案，但 0/8 语义是换位的。

---

## 10. repo 路径 ↔ 工作树路径对照

`screen_color/`（GitHub 快照，158 文件 / 21.46 MB）与本次实测工作树 `work/screencolor-port/round7/v3/` 的内容对应（候选字节一致；包内文档已按最终状态同步，见 `screen_color/README.md` §0/§5）：

| repo（`screen_color/`） | 工作树（`work/screencolor-port/round7/v3/`） | 说明 |
|---|---|---|
| `screen_color/live/out/studio211/cpapp-menu.bin` | `live/out/studio211/cpapp-menu.bin` | V3 studio 候选（`7e6b3763…`） |
| `screen_color/live/out/studio211/uxc/*.uxc` | `live/out/studio211/uxc/*.uxc` | V3 UXC EN/ZH |
| `screen_color/live/{a7cr_live_cp.py,a7cr_sc_common.py,…}` | `live/{…}` | 引擎源码（只读；`run_tests.py` 需完整工作树 + unicorn/capstone；本包未收 golden201 → 65 tests / 7 errors） |
| `screen_color/cp-driver/cp_only_driver.py` | `cp-driver/cp_only_driver.py` | **上机用工作树路径**（有依赖） |
| `screen_color/cp-driver/candidates/live_cp_v3/windows.json` | `cp-driver/candidates/live_cp_v3/windows.json` | 10 窗 / 1241 B |
| `screen_color/cp-driver/out/v3-cponly-run1/` | `cp-driver/out/v3-cponly-run1/` | 实机 run 证据（write/verify；rollback=null） |
| `screen_color/stage2/stage2_driver.py` | `stage2/stage2_driver.py` | **上机用工作树路径**（有依赖） |
| `screen_color/stage2/out/v3-ap-install-1/` | `stage2/out/v3-ap-install-1/` | 实机 run 证据（write/verify；rollback=null） |
| `screen_color/out/v3-menu-test-1/` | `out/v3-menu-test-1/` | 菜单测试跳过（唯一 README，无照片） |
| `screen_color/verify/{VERIFY-REPORT.md,verdict.json,RESOLUTION.md}` | `verify/{…}` | 独立交叉验收原件 + lead 的处理记录 |
| `screen_color/RUNBOOK.md` / `REPORT.md` / `EXPECTED-TABLE.md` / `ACCEPTANCE.md` | `RUNBOOK.md` / `REPORT.md` / `EXPECTED-TABLE.md` / `ACCEPTANCE.md` | 构建/上机原件；`REPORT.md` / `RUNBOOK.md` / `EXPECTED-TABLE.md` 已同步最终状态（真机/跳过菜单拍照），`ACCEPTANCE.md` 原样 |
| `screen_color/measure_plate.py` | `measure_plate.py` | 主菜单灰板测量工具（--help 已按 V3 预测更新） |
| `research/screen-color/data/*.json` | 工作树无原件 | 本仓库新增的精简 V3 数据（从 v3 引擎/报告重算整理） |
| `screen_color/SHA256SUMS`（157 条） | 无（`v3/SHA256SUMS` 162 条，按 v3 布局） | 包级清单按包布局重算；根清单不随包 |

**工作树里还需要的依赖**（不在 repo 快照）：`work/live/orch/{protocol,backend,run_dump,g0_read}.py`、`work/live/worker/a7cr-partdump.so`、`work/screencolor-port/round3/g1/{g1_driver.py,g1write.so,wbi.so}`、`repo-a7c2/src/fl23/vendor`（pmca）、`work/screencolor-port/round2/g0`、stock `work/screencolor-port/cp/cpapp-b.bin`、`work/live/out/parts/nflasha15.bin`、`stage2/build/stock_cache/appfw.bin`（99.96 MB，不在包内）。

---

## 11. 相关文件

- [验证记录](SCREEN-COLOR-VALIDATION.zh-CN.md) — 离线数、真机时间线、预测表、诚实边界。
- [方案与研究](../research/screen-color/README.md) — 数学、state、D1、7 档 4 暖 2 冷、V2-B → V3 取舍、失败史。
- [数据目录](../research/screen-color/data/README.md) — `v3-table.json`、`v3-grid-7x16.json`、`v3-prediction-table.json`、`hashes.json`、`validation-summary.json`。
- [screen_color 包索引](../screen_color/README.md) · [V3 验收记录](../screen_color/ACCEPTANCE.md) · [V3 RUNBOOK 原件](../screen_color/RUNBOOK.md) · [V3 独立验收报告](../screen_color/verify/VERIFY-REPORT.md) · [V3 数据 JSON](../research/screen-color/data/README.md)
