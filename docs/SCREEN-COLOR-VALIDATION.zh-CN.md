# A7CR 机内屏幕校色（V3）· 验证记录

> 记录日期：2026-12-24（Asia/Shanghai）· 适用：**仅 Studio 2.11 build pair** · **研究预发布**
> 配套：[使用与上机说明](SCREEN-COLOR.zh-CN.md) · [方案与研究](../research/screen-color/README.md) · [数据](../research/screen-color/data/README.md) · [screen_color 包索引](../screen_color/README.md) · [V3 独立交叉验收原件](../screen_color/verify/VERIFY-REPORT.md) · [V3 验收记录](../screen_color/ACCEPTANCE.md)

这份记录回答三个问题：**V3 离线验了什么、真机验了什么、哪些没有验**。全部数字可回到 `research/screen-color/data/` 的 JSON 与 `screen_color/` 的原始证据。

> **两条最容易被误读的事实（先读）**：
> 1. **V3 的菜单拍照测试已按机主指示跳过** → 没有 V3 照片、没有 `measure_plate` 量化、没有逐档肉眼记录。**V3 的色度/亮度数字全部是离线预测，不是实测**；**不得写「菜单测试 PASS」或声称 V3 实测幅度**。
> 2. **V3 的真机写入 + verify 是 PASS；验收完成（机主 2026-12-24 宣布）；回滚尚未执行** → 设备记录时 = **V3 candidate**（`rollback=null`、`final_state=candidate`），回滚由机主自行执行。

---

## 0. 结论摘要

| 范围 | 结果 |
|---|---|
| **V3 离线**（候选 / 表 / UXC / 窗口 / 驱动 / 测试） | **PASS** — live `65/65`；`verify_candidate --rebuild` `47 × 2 变体 × 2 次`（0 failed）；manifest checks `30/30`；CP driver `113/113` + `42/42` + `41/41`；stage2 `check 48/48` + `selftest 96/96` + `tests 10/10 步` + `roundtrip 70/70`；全表 `336/336`；根 `v3/SHA256SUMS` 162 条 `shasum -c` 全 OK |
| **V3 独立交叉验收**（`screen_color/verify/` 原件） | **206/206 PASS**。报告快照是 `PASS_WITH_REQUIRED_FIXES`（205/206，唯一 FAIL = D-15 文档同步）；F01–F04 是**文档/清单层**必改（不改候选字节），lead 已按 `RESOLUTION.md` 处置并复跑 → **206/206, 0 FAIL** |
| **V3 真机（2026-12-24 CST）** | **CP V3 write → 冷启 → CP verify = PASS**（readback `7e6b3763…`）；**AP V3 install → 冷启 → AP verify = PASS**（三件 candidate）；**菜单拍照测试按机主指示跳过**；**验收完成**（机主 2026-12-24）；**回滚尚未执行**（`rollback=null`；设备 = **V3 candidate**） |
| 更早真机（历史，非 V3 证据） | V2-B（已被 V3 取代）曾有 write/verify + 滑块页 7 档照片量化，并已回滚 stock；G3 探针 PASS（青屏）、CP-only PASS、G4-redo（色温/强红生效；gamma 争议未裁决）、首次 G4 FAIL。这些**不是 V3 的验证结果**，V3 未重测 |

**一句话**：V3 的 16 档表、候选字节、UXC、窗口与驱动已离线验证 + 独立复核（206/206）；真机已完成 CP + AP 的 write → 冷启 → verify 并读回 candidate；**菜单拍照测试按机主指示跳过**（无 V3 实测颜色数字）；**验收完成**（机主 2026-12-24）；**回滚未执行、设备记录时仍是 V3 candidate**；G2 恢复仅纸面，EVF/HDMI/录制未单独验证。

---

## 1. 对象与 build pair

| 项 | 值 |
|---|---|
| 机身 | ILCE-7CR（A7CR），机身固件 **Studio 2.11** |
| 工作树 | `work/screencolor-port/round7/v3/`（V3 构建、写驱动、verify）；仓库快照 `screen_color/`（158 文件 / 21.46 MB） |
| 上游 | Jack（QAQLeonard/a7c2-tools）PR #123 head `3a9b6f9569ddaac17707aec5c056b212c0b30977` 的 A7CR 移植 |
| 生效面 | 后屏 LCD（slot 0），机内实时菜单；不改 EVF 目标、不改 NOR、不写 `/setting` |
| 菜单 | `设置 > ★可访问性 > 屏幕色彩调节`：开关（`0x7d1`，voice lock 恒关）+ 色温（`0x7d2` 7 档）+ 色彩模式（`0x7d3` 16 档，**V3 新映射**）；第 4 行 `长按切换`（`0x7d4`）无关 |
| V3 映射 | **0 原厂直通**（absolute `{}`）· 1–7 偏绿 G+6…G+0.5 · **8 固件默认**（`BOOT_DEFAULT`）· 9–15 偏品 M+0.5…M+6；`BOOT_PROFILE_RAW=7` → 默认 display 8；色温 7 档不变（`BOOT_TEMP_RAW=4`） |

**V3 写入 / 候选（Studio 2.11）**：

- `cpapp-menu.bin` **`7e6b37639f009c4496f18b1724b8274adde11af570b492ecb8651e2010d9b9e7`**（18,085,024 B）；golden 2.01 `d5c6cd4983b197dfca0acde83839089dca1c6a21984a09441bebfb8029d91a5a`；**10 窗 / 1,241 B**，**157 diff runs / 792 B**（hooks 25 + cave 89 + live_code 678），`live_state` 64 B 全零未动，`revert == stock` 逐字节。
- appFw `10eee311…` → `262977cd…`（**14 窗 / 255 B**，与 V2-B 时期相同）；UXC EN `9609ba79…` → **`fdee59ba797f764c75d4a98ef8113a12cc9a349bd2e6301c8ecbac883a82626d`**（158,972 B；3 窗 = 46 B 编辑 + 872 B append @158,100）；UXC ZH `35f7f7ed…` → **`39b844764f3feef2ad96f7d81e8283ba0ddf2b894551686e632bf981e663429f`**（139,172 B；3 窗 = 46 B 编辑 + 872 B append @138,300）。
- **V3 相对已被取代的 V2-B（历史）**：cpapp 仅 **16 B / 15 段**（全在 16 档 lookup 表 d1–d5、d11–d15；机器码/cave/hook/state 0 差），UXC 2 条文案变（`0x02008778` 模式 0 原厂直通、`0x02008790` V3 阶梯）；V2-B 的产物已废。**V3 相对 stock 的 diff 仍是 792 B / 157 段**。
- 完整哈希见 [hashes.json](../research/screen-color/data/hashes.json)。

---

## 2. 离线验证（V3）

### 2.1 独立交叉验收（verifier；先 `PASS_WITH_REQUIRED_FIXES` → 文档同步后 206/206）

独立复核者（`v3-verifier`）从原始字节与源码重算，不采信 builder 报告。检查计数 **206 = T13 + E29 + C54 + U28 + P37 + D18 + S6 + N6 + L15**。

| 验收项 | 结论 | 关键数字（自算） |
|---|---|---|
| 16 档表 / boot 语义 | PASS | 逐行 = 机主规格（0 absolute `{}` / 8 `BOOT_DEFAULT` / 1–7 G+6…G+0.5 / 9–15 M+0.5…M+6）；`BOOT_PROFILE_RAW=7`、`BOOT_TEMP_RAW=4`；`decode_live_state(0)` → temp 4 / color_idx 7 / **display 8 / Firmware Default**；d0 块 == d8 块（neutral boot）；全 16 行 tint-only / identity / through=1 / 无 MAT2 / gamma 0 |
| 候选 / diff / 重建 | PASS | studio `7e6b3763…`、golden `d5c6cd49…`；**157 runs / 792 B**（hooks 25 + cave 89 + live_code 678 + state 0）；所有改动在声明 region 内；`patch_cp_live(stock, cfg) == candidate`；`patch_cp_live(candidate, enabled=False) == stock`；temp 重建 == 交付候选 + manifest 逐字段相等；`verify_candidate --rebuild` **47×2×2**；manifest checks **30/30** |
| V3 vs V2-B（历史对照） | PASS | **15 runs / 16 B**（`0xB27750..0xB278D9`，lookup 表 10 个 tint 行）；hook / cave / 机器码（除该表）/ state 逐字节相同；`live_code` 因 16 B 换 sha（`f7b7d7e5…`） |
| 全表 / 不变量 | PASS | 3 boot × 7 temp × 16 display = **336/336**：through=1 / 无 MAT2 / identity / gain ∈ [32,240]；独立 `white_point_gains` 复算 == 16 档 gain 表；`compute_active_config(boot,4,7) == boot`、`(boot,4,15) == encode_boot_config(None)` |
| UXC | PASS | EN `fdee59ba…` 158,972 B / ZH `39b84476…` 139,172 B；独立 UXC-v7 解码（count 3932 / 2531 entries）；23 条 label 全对；**相对 V2-B 只变 2 条**（`0x02008778` / `0x02008790`）；旧映射词无残留；`invert_uxc == stock` 逐字节；几何 46 B 编辑 + 872 B append |
| pins / stage2 | PASS | cp-driver + stage2 全自洽（candidate / manifest / windows / live engine / driver / abi / appFw `262977cd…` / UXC / 10+14+3+3 窗 / 1,140+1,140+862 B）；UXC 往返 `install/rollback/zero/reverse` 逐字节；roundtrip 70/70 |
| SHA256SUMS | PASS | 子目录 live 36 / cp-driver 20 / stage2 66 / verify 27 条全 OK；根 `v3/SHA256SUMS` 当前 **162 条**全 OK（覆盖除 `out/`、`__pycache__` 外全部，含 `verify/`） |
| 负例探针 | PASS | **6/6**：翻 d1 gain 字节 → `inspect_cp_live` 抛错；through 清 0 → `decode_live_cfg` 拒绝；置 `FLAG_MAT2` → 拒绝；篡改候选 → `verify_candidate` exit 1（43 checks, 4 failed）；dirty 单独变化不改 display；state 字节未被 candidate diff 触及 |

**必改项 F01–F04 的如实说明**：`verify/VERIFY-REPORT.md` 与 `verdict.json` 是**修复前快照**（`PASS_WITH_REQUIRED_FIXES`，205 PASS / 1 FAIL = D-15 文档同步），不是 206/206 的版本。4 条必改全是文档/清单层、**不改候选字节**：F01 root SHA 旧状态文案、F02 `measure_plate.py` docstring 已升级、F03 「独立 verifier 未做」的过时表述、F04 lead 重建 root SHA 纳入 `verify/`。lead 在 `verify/RESOLUTION.md` 记录了处置，之后复跑 `recompute.py` → **206/206, 0 FAIL**（工作树 `v3/verify/evidence/recompute.json` 是这次 02:21Z 的快照）。**没有发现代码/字节/pin/测试缺陷。**

> 独立验收在 **10:16–10:21 CST（02:16–02:21Z）** 完成，**早于**真机 run（10:33–10:49 CST）；它覆盖的是离线对象（表/候选/UXC/pins/文档/测试），**不覆盖真机读回**。真机 PASS 由 driver 自己的 readback JSON 证明（§3）。

### 2.2 测试套件（V3 工作树自测 + 独立复核）

| 套件 | 结果 | 证据（`screen_color/` 内） |
|---|---|---|
| `live/run_tests.py` | **65/65 OK**（anchors 11 + live_engine 22 + tables 17 + contract 15） | `live/evidence/test-results.txt` |
| `live/verify_candidate.py --rebuild` | **47 checks / 0 failed**，× 2 变体（studio211 / golden201）× 2 次（共 4 次）；不带 `--rebuild` 43/0 ×2 | `live/evidence/verify-{studio211,golden201}-run{1,2}.txt` |
| manifest checks | **30/30 true**（`changed_bytes_total=792`、`changed_ranges_count=157`） | `live/out/studio211/candidate-manifest.json` |
| `cp-driver/cp_only_driver.py selftest` | **113/113 PASS** | `cp-driver/evidence/selftest.txt` |
| `cp-driver/run_tests.py` | unittest **42/42** + mock-session **41/41** → **RESULT: PASS** | `cp-driver/evidence/run-tests.txt` |
| `cp-driver check`（candidate / name / windows） | 全 PASS：`windows=10 bytes=1241 diff_runs=157 diff_bytes=792` | `cp-driver/evidence/check-*.txt` |
| `stage2/stage2_driver.py check` | **48/48 PASS** | `stage2/evidence/check.txt` |
| `stage2/stage2_driver.py selftest` | **96/96 PASS** | `stage2/evidence/selftest.txt` |
| `stage2/tests/run_tests.py` | **10/10 步 PASS**（含 SHA256SUMS -c） | `stage2/evidence/run_tests.txt` |
| `stage2/tools/verify_roundtrip.py` | **70/70 PASS**（apply/rollback/zero-change/reverse） | `stage2/evidence/roundtrip.txt` |
| `stage2` 其它 | host_test 50/50、worker host-shim 183/183、probe 34/34、driver mock 92/92、ELF 审计 57/57 | `stage2/evidence/*` |
| 独立 verifier 重算 | **206/206**（见 §2.1） | 工作树 `v3/verify/evidence/recompute.json`（21 个重跑日志另在 `v3/verify/evidence/logs/`；`screen_color/` 快照只收 3 个 verify 文档） |
| `v3/SHA256SUMS` | 当前 **162 条** `shasum -a 256 -c` 全 OK；子目录 live 36 / cp-driver 20 / stage2 66 / verify 27 | 各目录 `SHA256SUMS` |
| `screen_color/SHA256SUMS` | **157 条**全 OK（包级，覆盖除自身外 158 文件） | `screen_color/SHA256SUMS` |

**边界**：以上全部是离线/软件层。它们证明候选字节、窗口、哈希、引擎数学与驱动安全校验正确，**不等于** ISP 对每个字段的解释都被证明；V3 的菜单实测**没有做**（§3.3），所以 V3 没有「真机验收信号」这类实测幅度数据。

### 2.3 候选 / 表 / UXC 的要点（离线自算）

- **V3 16 档 neutral boot 实得 gain**：d0 `(128,128,128)` · d1 `(117,128,119)` · d2 `(119,128,120)` · d3 `(121,128,122)` · d4 `(123,128,123)` · d5 `(124,128,125)` · d6 `(126,128,126)` · d7 `(127,128,127)` · d8 `(128,128,128)` · d9 `(128,127,128)` · d10 `(128,126,128)` · d11 `(128,124,128)` · d12 `(128,123,127)` · d13 `(128,121,127)` · d14 `(128,119,127)` · d15 `(128,118,127)`。
- **单调**：R/G ×d8 = d1 0.9141 < d4 0.9609 < d7 0.9922 < d8 1.0000 < d9 1.0079 < d12 1.0407 < d15 1.0847；B/G 同向（d1 0.9297 … d15 1.0763）。16 行两两不同（仅 d0==d8）；无 8-bit 量化重复。
- **d0 == d8** 只在 neutral boot（本候选默认）成立：0 = absolute `{}`（不套 boot）、8 = `BOOT_DEFAULT`（套 boot）；两者都是 128/128/128、gamma 0、through=1、无 MAT2。
- **V3 vs V2-B（历史）**：0/8 语义换位；1–7 幅度加大到 G+6…G+0.5；9–15 到 M+0.5…M+6；cfg 相同 4 行（6/7/9/10）；磁盘上 cpapp 只差 16 B / 15 段。
- **UXC 文案（相对 V2-B）只改 2 条**：`0x02008778` → 「模式 0 为原厂直通」（EN `profile 0 is stock`）；`0x02008790` → V3 阶梯（0 原厂直通 / 8 固件默认 / G+6…G+0.5 / M+0.5…M+6）。EN 158,972 B（+872）、ZH 139,172 B（+872）。
- **负例探针 6/6** 见 §2.1 表；完整清单：工作树 `v3/verify/evidence/recompute.json` 的 `N-01..N-06`。

---

## 3. 真机验证（2026-12-24 CST）

起点：**AP + CP 均 stock**（V2-B 已于当日上午 09:35–09:41 CST 回滚 stock；V3 从 CP write 开始）。本次 run 的 out：`cp-driver/out/v3-cponly-run1/`、`stage2/out/v3-ap-install-1/`（**原件未改**，`screen_color/` 原样收录）。

| 阶段 | UTC | CST（UTC+8） | 结果 | 关键读回 |
|---|---|---|---|---|
| CP V3 write（`--wbi-drop`） | 02:33:13–02:33:42 | 10:33:13–10:33:42 | **PASS** | before `7ae3e710…` → after **`7e6b3763…`**；writes=10、readback=10/1,241 B、rollback_status=0；request 2,770 B |
| CP WBI drop | 02:33:42–02:34:01 | 10:33:42–10:34:01 | **PASS** | `wbi.before_mode "2\n"` → `after_mode "0\n"`；`fresh_drop_log=1` |
| 冷启动 #1 | — | — | 完成 | 回 MSC `054c:0e86` |
| CP verify | 02:36:08–02:36:32 | 10:36:08–10:36:32 | **PASS** | readback = **`7e6b3763…`**、`equal_expected=true`、`equal_stock=false`；`cponly-result.json` → `verdict=PASS`、`final_state=candidate` |
| AP V3 install（`--wbi-drop`） | 02:37:50–02:39:02 | 10:37:50–10:39:02 | **PASS** | appFw `262977cd…`（14/255 B）；UXC EN `fdee59ba…` 158,972（3 窗 918 B）；UXC ZH `39b84476…` 139,172（3 窗 918 B）；3 个 remount `status=0`、rw/ro verified=1；i_blocks 314/274 |
| AP WBI drop | 02:39:02–02:39:20 | 10:39:02–10:39:20 | **PASS** | `wbi.before_mode "2\n"` → `after_mode "0\n"`；`fresh_drop_log=1` |
| 冷启动 #2 | — | — | 完成 | 回 MSC `054c:0e86` |
| AP verify `--expect candidate` | 02:48:52–02:49:46 | 10:48:52–10:49:46 | **PASS** | 三件 readback = candidate（sha/size 全对、`equal_expected=true`）；`s2-result.json` → `verdict=PASS`、`final_state=candidate` |
| 菜单拍照测试 | — | — | **SKIPPED**（机主指示） | `out/v3-menu-test-1/README.md`；`photo/` 空；无量化 |
| 验收 | — | — | **完成**（机主 2026-12-24 宣布） | `ACCEPTANCE.md` |
| 回滚 | — | — | **未执行** | `rollback=null`；`final_state=candidate`；无 rollback run |

### 3.1 CP V3 write → 冷启 → CP verify（PASS）

- write：`cponly-write.json` `status=PASS`、`stop_reason=OK`；request `window_count=10`、`window_bytes=1241`、`flags=0`、`bytes=2770`；`result.before_sha256=7ae3e710…` → `after_sha256=7e6b3763…`；`writes=10`、`readback_windows_ok=10`、`readback_bytes=1241`、`rollback_status=0`；同会话 `readback.sha256=7e6b3763…`、`equal_expected=true`。
- verify：`cponly-verify.json` `status=PASS`；`readback.sha256=7e6b3763…`、`size=18,085,024`、`equal_expected=true`、`equal_stock=false`、`windows_all_equal_expected=true`；`cponly-result.json` `verdict=PASS`、`final_state=candidate`、`verified_state=candidate`、`rollback=null`。
- 期望旁证：state=0 → display 8 固件默认 →（neutral boot）应保持 stock 观感。**没有该阶段的照片量化**（菜单拍照测试跳过）。

### 3.2 AP V3 install → 冷启 → AP verify（PASS）

- `s2-write.json` `status=PASS`：三件 after = candidate；`plan_summary`：appFw 14 窗 / 255 B / request 862 B；UXC EN 3 窗 / 918 B（46 编辑 + 872 追加 @158,100）/ request 1,140 B；UXC ZH 3 窗 / 918 B（@138,300）/ request 1,140 B；`file_size_after` 158,972 / 139,172；readback bytes 255 / 918 / 918；`uxc_en.i_blocks_sectors=314`（+2，1 新块）、`uxc_zh=274`；三件 `remount.<t>.status=0`、`rw_verified=1`、`ro_verified=1`。
- `s2-verify.json` `status=PASS`、`expected_state=candidate`：`readback.targets` 三件 `equal_expected=true`（appFw `262977cd…` 99,960,744 B；UXC EN `fdee59ba…` 158,972 B；UXC ZH `39b84476…` 139,172 B）；`s2-result.json` `verdict=PASS`、`final_state=candidate`、`step_status={write:PASS, wbi_drop:PASS, verify:PASS, rollback:null, rollback_wbi_drop:null, rollback_verify:null}`。
- WBI drop：`s2-wbi-drop.json` PASS（`"2\n"`→`"0\n"`，`fresh_drop_log=1`）。

### 3.3 菜单拍照测试：**按机主指示跳过**（不是 PASS，也不是 FAIL）

- 机主 2026-12-24 指示：**「先跳过菜单测试（拍照），帮我把 V3 标记为验收完成」**（`ACCEPTANCE.md`）。
- 因此：**没有 V3 照片、没有 `measure_plate` 量化、没有逐档肉眼结论**；`out/v3-menu-test-1/photo/` 为空。
- **不声称菜单测试 PASS，不声称 V3 实测幅度**。V3 的 16 档幅度（d1 0.914 … d15 1.085）只有离线预测；3.1/3.2 的 PASS 只证明**文件写入/读回 = 候选 sha**，不证明菜单值→屏幕颜色的实际链路。
- 将来若要复测：步骤与判读表见[使用说明](SCREEN-COLOR.zh-CN.md) §5.7–5.8、§6（V3 预测），数据见 `data/v3-prediction-table.json` 的 `sample_plan`。

### 3.4 验收完成 & 回滚未执行（设备 = V3 candidate）

- **验收完成**：机主 2026-12-24 宣布（`ACCEPTANCE.md` 记录了原话与时间线）。验收是在「跳过菜单拍照」的前提下完成的——**验收完成 ≠ 菜单测量通过**。
- **回滚未执行**：`cponly-result.json` 的 `verdict=PASS`、`final_state=candidate`、`rollback=null`；`s2-result.json` 的 `final_state=candidate`、`step_status.rollback*=null`；**没有 rollback run 记录**。
- **设备记录时 = V3 candidate**：CP `7e6b3763…`、appFw `262977cd…`、UXC `fdee59ba…` / `39b84476…`。回滚由机主自行执行（步骤见[使用说明](SCREEN-COLOR.zh-CN.md) §5.8–5.14）。**不要写「已回滚 / ROLLED_BACK」**，除非你亲自看到两个 result JSON 变成 `ROLLED_BACK / stock`。

---

## 4. 量化表（V3 预测，**非实测**）

neutral boot、色温标准、相对 d8 固件默认（`d8=1.000`）；由 V3 引擎重算，完整表见 [v3-table.json](../research/screen-color/data/v3-table.json) / [v3-prediction-table.json](../research/screen-color/data/v3-prediction-table.json)。

| d | 设定 | cfg | gain (R,G,B) | R/G ×d8 | B/G ×d8 | Y ×d8 |
|---:|---|---|---|---:|---:|---:|
| 0 | 原厂直通 | absolute `{}` | 128,128,128 | 1.0000 | 1.0000 | 1.0000 |
| 1 | 偏绿 G+6 | `tint_gm −6.0` | 117,128,119 | 0.9141 | 0.9297 | 0.9767 |
| 2 | 偏绿 G+5 | `tint_gm −5.0` | 119,128,120 | 0.9297 | 0.9375 | 0.9805 |
| 3 | 偏绿 G+4 | `tint_gm −4.0` | 121,128,122 | 0.9453 | 0.9531 | 0.9850 |
| 4 | 偏绿 G+3 | `tint_gm −3.0` | 123,128,123 | 0.9609 | 0.9609 | 0.9889 |
| 5 | 偏绿 G+2 | `tint_gm −2.0` | 124,128,125 | 0.9688 | 0.9766 | 0.9917 |
| 6 | 偏绿 G+1 | `tint_gm −1.0` | 126,128,126 | 0.9844 | 0.9844 | 0.9955 |
| 7 | 偏绿 G+0.5 | `tint_gm −0.5` | 127,128,127 | 0.9922 | 0.9922 | 0.9978 |
| **8** | **固件默认** | `BOOT_DEFAULT` | 128,128,128 | 1.0000 | 1.0000 | 1.0000 |
| 9 | 偏品 M+0.5 | `tint_gm +0.5` | 128,127,128 | 1.0079 | 1.0079 | 0.9944 |
| 10 | 偏品 M+1 | `tint_gm +1.0` | 128,126,128 | 1.0159 | 1.0159 | 0.9888 |
| 11 | 偏品 M+2 | `tint_gm +2.0` | 128,124,128 | 1.0323 | 1.0323 | 0.9777 |
| 12 | 偏品 M+3 | `tint_gm +3.0` | 128,123,127 | 1.0407 | 1.0325 | 0.9715 |
| 13 | 偏品 M+4 | `tint_gm +4.0` | 128,121,127 | 1.0579 | 1.0496 | 0.9603 |
| 14 | 偏品 M+5 | `tint_gm +5.0` | 128,119,127 | 1.0756 | 1.0672 | 0.9491 |
| 15 | 偏品 M+6 | `tint_gm +6.0` | 128,118,127 | 1.0847 | 1.0763 | 0.9436 |

（全 16 档 + 7 档色温见 `v3-table.json`；7×16=112 格见 `v3-grid-7x16.json`（gain 97..128，0 clamp）；`Δ%` 与采样阈值见 `v3-prediction-table.json` 的 `rows`/`sample_plan`。）

**必须注明**：**这不是照片实测**。V3 菜单拍照测试已跳过 → 本表仅为 neutral boot 的零噪声预测；**没有 V3 实测 R/G、B/G 或 Y**。V2-B 的历史实测（滑块页 7 档）属于 V2-B 的旧表，不是 V3 证据，**不要混用**。

---

## 5. 验证状态表（V3，截至记录时）

| 项目 | 状态 | 证据 |
|---|---|---|
| 离线候选 / 表 / UXC / 窗口 / 驱动 | **PASS** | §2；`screen_color/verify/VERIFY-REPORT.md`（修复前快照）+ `RESOLUTION.md` |
| 独立交叉验收（verifier） | **PASS 206/206**（快照 `PASS_WITH_REQUIRED_FIXES` → F01–F04 文档同步已处置） | `screen_color/verify/{VERIFY-REPORT.md,RESOLUTION.md}`；`v3/verify/evidence/recompute.json` |
| CP V3 write → 冷启 → CP verify | **PASS**（10:36:08–10:36:32 CST；readback `7e6b3763…`） | `screen_color/cp-driver/out/v3-cponly-run1/` |
| AP V3 install → 冷启 → AP verify | **PASS**（10:48:52–10:49:46 CST；三件 candidate） | `screen_color/stage2/out/v3-ap-install-1/` |
| 菜单拍照测试 | **SKIPPED（机主指示；无照片、无量化、无逐档肉眼）** | `screen_color/out/v3-menu-test-1/README.md`、`ACCEPTANCE.md` |
| 验收 | **完成**（机主 2026-12-24 宣布） | `screen_color/ACCEPTANCE.md` |
| 回滚（AP rollback → 冷启 → AP rbv → CP rollback → 冷启 → CP rbv） | **未执行**（`rollback=null`、`final_state=candidate`；设备 = V3 candidate） | 步骤见[使用说明](SCREEN-COLOR.zh-CN.md) §5.8–5.14；完成判据：两个 result → `ROLLED_BACK` / `final_state=stock`，readback = stock 四个 sha |

---

## 6. 诚实边界（逐条）

1. **菜单拍照测试已按机主指示跳过**：V3 没有照片、没有 `measure_plate` 量化、没有逐档肉眼结论。**不得写「菜单测试 PASS」或「V3 实测幅度符合预测」**；V3 的 tint 阶梯幅度只有离线预测。
2. **回滚未执行**：`cponly-result.json` / `s2-result.json` 是 `verdict=PASS`、`final_state=candidate`、`rollback=null`；**没有 `ROLLED_BACK` 记录**。**设备记录时 = V3 candidate**；回滚由机主随后执行。
3. **独立验收报告是修复前快照**：`VERIFY-REPORT.md` / `verdict.json` 写 `PASS_WITH_REQUIRED_FIXES`（205/206，唯一 FAIL = D-15 文档同步）。F01–F04 全在文档/清单层（不改候选字节），lead 的 `RESOLUTION.md` 记录已处置，复跑 → **206/206**。工作树 `v3/verify/evidence/recompute.json` 是 206/206 的 02:21Z 快照，早于 `RESOLUTION.md` 的加入。**没有任何代码/字节/pin/测试缺陷。**
4. **独立验收是离线的、run 前的**（10:16–10:21 CST vs 真机 10:33–10:49 CST）：它不覆盖真机读回；真机 PASS 来自 driver 的 readback JSON。
5. **无仪器 / V3 无实测颜色数字**：V2-B 时期（2026-12-23）的滑块页照片量化是历史，不是 V3 证据；本轮 V3 没有任何照片级数据。所有 V3 色度/亮度数字是零噪声预测。
6. **`d0 == d8` 只在 neutral boot 成立**（0 原厂直通 `{}` / 8 固件默认 `BOOT_DEFAULT`；本候选都是 128/128/128、gamma 0）。**不能拿「0 与 8 一样」判「表没生效」**；要区分只能改 boot 预设后重算。
7. **stored setting 残留**：V2-B 菜单测试最后停在 display 15（raw 0）→ 装 V3 AP 后 AP helper 重发 stored → V3 下 **display 15 = M+6**（整屏偏品，预期、不是故障）。本轮未做菜单测试，**没有 stored 值复位的记录**。上机/复测前先把 `色彩模式` 设 8、`色温` 标准。
8. **`0x7d1` 开关仍恒关**（voice lock）；总开关 S-A 分析完成但**未 build、未上机**。
9. **G2 仅纸面**（D3=A）：没有已验证的 Pico→fastboot 恢复路径。**EVF / HDMI / 录制未单独验证**（V3 也没有菜单观察）。G3/G4 的路径证据来自 V2-B 时期，V3 未重测。
10. **只适用 Studio 2.11 build pair**（stock cpapp `7ae3e710…` / appFw `10eee311…` / UXC `9609ba79…` `35f7f7ed…`）；不要用于 2.70 或其他版本。
11. **离线 ≠ ISP**：窗口/哈希/数学/自测正确不等价于 ISP 对每个字段的解释；V3 缺少菜单实测信号（已跳过）。
12. **V3 vs V2-B**：V3 相对已被取代的 V2-B 只差 16 B / 15 段（lookup 表）+ 2 条 UXC 文案，但 **0/8 语义是换位的**；V2-B 的产物/实测不能当 V3 使用或证据。旧 V2-B sha 只在 `hashes.json → superseded_history`（历史）。
13. **快照 vs 工作树**：`screen_color/` 是产物快照（158 文件 / 21.46 MB，`SHA256SUMS` 157 条 OK）；clone 里只能只读校验与读源码。`live/` 的 tests/verify_candidate 需完整工作树（`analysis/a7cr_tar` + stock cpapp/nflasha15）。快照**未收 golden201** → 在完整工作树内从快照 `live/` 跑 `run_tests.py` 是 **65 tests / 7 errors**（全是 golden201 缺失）；`verify_candidate --dir out/studio211` 43/43、`--rebuild` 47/47；完整 **65/65** 请回 `v3/live/` 原树。driver 不能从 clone 跑（ImportError，见使用说明 §1）。
14. **8-bit 量化**：V3 的 16 行在 neutral boot 下两两不同（除 d0==d8）；全 336 行 gain 在 [32,240]（中性 112 格 97..128，0 clamp）。
15. **验收 = 机主在跳过菜单拍照的前提下宣布完成**；验收完成不等于菜单测量通过。请把「验收完成」「write/verify PASS」「菜单测试跳过」「未回滚」四件事分开陈述。

---

## 7. 复现与数据索引

- 机器可读摘要：[validation-summary.json](../research/screen-color/data/validation-summary.json)（离线计数、真机时间线、状态、验收、边界）。
- 预测表：[v3-table.json](../research/screen-color/data/v3-table.json)（16 档 + 7 色温）、[v3-grid-7x16.json](../research/screen-color/data/v3-grid-7x16.json)（112 格）、[v3-prediction-table.json](../research/screen-color/data/v3-prediction-table.json)（判读 + 采样计划；`measurement_status: SKIPPED_BY_OWNER`）。
- 哈希：[hashes.json](../research/screen-color/data/hashes.json)（含 `superseded_history` 历史）。
- 原件：`screen_color/verify/VERIFY-REPORT.md`（修复前快照）+ `RESOLUTION.md` + `verdict.json`（独立交叉验收）；`screen_color/cp-driver/out/v3-cponly-run1/`、`screen_color/stage2/out/v3-ap-install-1/`（实机 run 的 JSON/events/result）；`screen_color/out/v3-menu-test-1/README.md`（菜单测试跳过）；`screen_color/ACCEPTANCE.md`；`screen_color/live/evidence/`、`cp-driver/evidence/`、`stage2/evidence/`（测试输出）。
- 照片：**V3 无照片**（菜单拍照测试跳过）。
- 数据读表说明：[data/README.md](../research/screen-color/data/README.md)。

**clone 后只读复算**：`cd screen_color && shasum -a 256 -c SHA256SUMS`（157/157 OK）—— 这是 clone 里唯一可直接跑的检查。`live/` 的 verify/tests 需完整工作树（`analysis/a7cr_tar` + stock cpapp/nflasha15）；从快照 `live/` 在完整工作树内：`verify_candidate.py --dir out/studio211` = 43/43（`--rebuild` 47/47）、`run_tests.py` = 65 tests / 7 errors（缺 golden201；原树 65/65，见 `live/evidence/test-results.txt`）。driver 不能从 clone 跑（见[使用说明](SCREEN-COLOR.zh-CN.md) §1）。完整预检/真机命令见[使用说明](SCREEN-COLOR.zh-CN.md) §4–§5（工作树路径）。

工作树复跑（只读）：

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/live"
/usr/local/bin/python3 run_tests.py
/usr/local/bin/python3 verify_candidate.py --dir out/studio211 --rebuild
/usr/local/bin/python3 verify_candidate.py --dir out/golden201 --rebuild

cd "../cp-driver" && /usr/local/bin/python3 run_tests.py
cd "../stage2" && /usr/local/bin/python3 tests/run_tests.py
cd ".." && shasum -a 256 -c SHA256SUMS
```

> `stage2/tests/run_tests.py` 会重写 `stage2/evidence/`；重建/重跑请成套重跑并重建相应 `SHA256SUMS`（不要只改一半）。工作树 `v3/verify/recompute.py` 的 206/206 快照为 `v3/verify/evidence/recompute.json`。
