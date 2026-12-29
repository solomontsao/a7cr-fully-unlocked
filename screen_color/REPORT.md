# round7/v4 — 完整合体版菜单移植 · 最终状态报告（V4 发布包）

> 2026-12-29 · round7 V4（V4-A…V4-G 由 lead 接续/集成）· **真机 CP+AP write/verify 全 PASS（01–04）** · 机主口头表示人工验收完毕（无照片/逐项记录）· **回滚未确认**
> 来源：`work/screencolor-port/round7/v4/`（README/RUNBOOK + 各子目录 REPORT）与真机证据（`v3/cp-driver/out/v3-cponly-v4-run1/`、`v4/stage2/out/v4-ap-install-1/`、`v4/out/live-ops/logs/01–04`）。
> 本文件是 V4 发布快照的顶层报告；子目录权威细节见 `ap-switch/REPORT.md`、`uxc/REPORT.md`、`menu-edits/REPORT.md`、`appfw/REPORT.md`、`stage2/REPORT.md`、`verify/VERIFY-REPORT.md`。

## 0. TL;DR

V4 = **R′ 菜单搬家 + S-A 真开关 + 合体版 `_f` 文案/15 档命名**：

- `设置 → 取景器/显示屏`（Finder/Monitor）末尾 3 行：**屏幕校色（关/开，默认关）· 屏幕色温（7 档）· 屏幕色调（15 档：偏绿 G+6…G+0.5 / 标准 / 偏品 M+0.5…M+6）**。
- 中文文案 = A7C2 合体版原文；英文文案 = V4 补全 31 条；CP 仍 V3（`7e6b3763…`）不动；`_f` 安装、func_j 保持 stock。
- 开关语义：**关** → AP helper 发 `0xA0|4` + `0xB0|15` → CP display 0 = `absolute {}` 原厂直通（中性）；**开** → 发当前色温/色调 getter。持久化走原厂 BK4 `0x02CF0475/0476/0477`。

## 1. 候选与写入面

| 目标 | stock（必须精确匹配） | V4 候选 | 写入 |
|---|---|---|---|
| `/cp/cpapp-b.bin` | `7ae3e710…`（18,085,024） | **`7e6b3763…`**（V3 复用） | 10 窗 / 1,241 B（157 diff runs / 792 B） |
| `/usr/lib/appFw.so` | `10eee311…`（99,960,744） | **`26ca5183…`**（大小不变） | **64 窗 / 697 B**（105 raw runs / 527 B 合并） |
| `/usr/share/app/string_english_f.uxc` | `1474d39e…`（145,660） | **`81887923…`**（146,472） | 3 窗：2 edits 62 B + append 812 B |
| `/usr/share/app/string_simplifiedchinese_f.uxc` | `64530df8…`（125,912） | **`37e982c8…`**（126,640） | 3 窗：2 edits 62 B + append 728 B |
| func_j EN / ZH | `9609ba79…` / `35f7f7ed…` | **不写，保持 stock** | — |

- appFw 候选 95 MB **不重分发**（按 V3 先例：只入窗口/manifest/pin/out 证据）。CP 候选 18 MB 随包（V3 已有同文件可复用）；`_f` 候选 ~146 KB/126 KB 随包。
- stage2 驱动 `15eda934…`、ABI `1c943093…`、worker `bc9a6ccb…`（17,048 B）、probe `92b5a6c4…`。

## 2. 真机证据（2026-12-29 CST/UTC+8；**仅自动步骤 01–04**）

| 步 | 脚本 | 结果 |
|---|---|---|
| 01 | `out/live-ops/01-cp-write.sh` | CP V3 write **PASS**：before `7ae3e710…` → after `7e6b3763…`；10 窗/1,241 B；WBI drop PASS |
| 02 | `out/live-ops/02-cp-verify.sh` | CP verify **PASS**：readback `7e6b3763…`；`cponly-result.json` = PASS/candidate |
| 03 | `out/live-ops/03-ap-write.sh` | AP V4 install **PASS**：appFw `26ca5183…`（64/697）+ `_f` EN `81887923…`（3/874）+ `_f` ZH `37e982c8…`（3/790）；WBI drop PASS |
| 04 | `out/live-ops/04-ap-verify.sh` | AP verify **PASS**：`s2-verify.json` `readback.all_ok=true`，三件 = candidate、func_j 仍 stock |
| 05–08 | `out/live-ops/{05,06,07,08}-*.sh` | **未执行**（无日志） |

- `cponly-result.json`：`verdict=PASS`、`final_state=candidate`、`rollback=null`；`s2-result.json`：`verdict=PASS`、`final_state=candidate`、`rollback=null`。
- 相机当前**未连接**；设备记录时 = **V4 candidate**。

## 3. 验收 / 回滚口径（如实）

- **机主口头表示「已人工验收完毕」**（2026-12-29），但**没有提供照片 / 逐项记录 / 量化** → 只能写 **owner-reported acceptance complete**；**不得写「菜单测试 PASS」或声称逐项已验证**。
- **回滚/恢复 stock 未经本轮证据确认**：日志只有 01–04，无 05–08；`v4/out/v4-menu-test-1` 无证据。需机主重连相机执行 05→08（AP rollback → rbv → CP rollback → rbv）或确认已手动回滚，才可写「已回滚 / ROLLED_BACK」。

## 4. 离线验收（先于真机）

- V4 独立交叉验收（task-114）：**81/81 PASS（0 FAIL / 0 WARN）**；仅 1 处非阻塞文档小错（stage2 worker 大小 17,056→17,048，已修）。
- appFw `verify_v4` 158/158、S-A 逻辑 26/26 + Unicorn 19/19、menu-edits 503/503；UXC 15/15 + audit 67/67 + ext2 hints 30/30 + run_tests 4/4；stage2 check 67/67、selftest 91/91、tests 10/10、roundtrip 39/39、mock 离线 PASS。
- 这些离线通过**不覆盖**：3 行菜单呈现/可点、真开关生效、持久化、非语音读屏副作用、`_f` 长描述换行——全部待真机验证。

## 5. 边界 / 未决

- 仅 Studio 2.11；golden201 不支持；EVF/录制/HDMI 未单独验证；G2（Pico→fastboot）恢复仅纸面。
- S-A 非语音读屏副作用、旧 stored raw 15、loader RELACOUNT、SR stale children、`ui_type=0x3f4` 呈现 → 未真机验证；异常即停手回滚。
- 完整风险/判读见 `out/menu-analysis/VERDICT-GUIDE.md` 与 `EXPECTED-TABLE.md`。
