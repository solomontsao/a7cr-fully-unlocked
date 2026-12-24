# V3 验收记录 · 验收完成

> 2026-12-24 · 机主 / lead

## 结论

- **V3 验收完成** — 机主 2026-12-24 指示：「先跳过菜单测试（拍照），帮我把 V3 标记为验收完成」。
- **离线**：独立交叉验收 **206/206 PASS**（`verify/VERIFY-REPORT.md`；4 条文档同步（F01–F04）落实后复算）。
- **真机**：CP V3 write → 冷启 → verify **PASS**；AP V3 install → 冷启 → verify **PASS**。
- **菜单拍照测试：按机主要求跳过** → 无照片、无照片量化、无逐档肉眼记录。**不声称菜单测试 PASS**；
  V3 的 tint 阶梯幅度（0.914 … 1.085）只有离线预测，未做真机量化确认。
- **设备状态（记录时）**：**V3 candidate 已装、未回滚** —— CP `7e6b3763…`、appFw `262977cd…`、
  UXC `fdee59ba…` / `39b84476…`。回滚由机主自行执行（`RUNBOOK.md` §3.9–3.14）。
  起始状态（V3 之前）为 AP+CP stock（V2-B 已于 2026-12-24 09:35–09:41 CST 回滚）。
- **V3 之前的 V2-B**：已上机、菜单测量 PASS（有照片量化），已回滚；V3 构建后 V2-B 已废（历史见 git 与 v2b/）。

## 真机运行时间线（2026-12-24，UTC；CST = UTC+8）

| 步 | UTC 时段 | 结果 | 证据 |
|---|---|---|---|
| 0 | — | 起点 = AP+CP stock（0e86）；离线预检全 PASS（tests/selftest/check/SHA） | `v3/out/v3-menu-test-1/README.md`（前） |
| 1 | 02:33:13–02:33:42 | **CP V3 write PASS**：after **`7e6b3763…`**；10 窗 / 1241 B；`write PASS`、同会话 readback OK | `cp-driver/out/v3-cponly-run1/cponly-write.json` |
| 2 | 02:33:42–02:34:01 | **WBI drop PASS**（CP）| `cponly-wbi-drop.json` |
| 3 | — | 冷启动 #1 → 0e86 | — |
| 4 | 02:36:08–02:36:32 | **CP verify PASS**：readback `7e6b3763…`；`PASS / candidate` | `cponly-verify.json`、`cponly-result.json` |
| 5 | 02:37:50–02:39:02 | **AP V3 install PASS**：appFw `262977cd…` + UXC EN `fdee59ba…`（158,972 B）+ UXC ZH `39b84476…`（139,172 B）| `stage2/out/v3-ap-install-1/s2-write.json` |
| 6 | 02:39:02–02:39:20 | **WBI drop PASS**（AP）| `s2-wbi-drop.json` |
| 7 | — | 冷启动 #2 → 0e86 | — |
| 8 | 02:48:52–02:49:46 | **AP verify PASS**：三件 = candidate；`PASS / candidate` | `s2-verify.json`、`s2-result.json` |
| 9 | — | **菜单拍照测试：跳过**（机主指示）→ `out/v3-menu-test-1/photo/` **空** | 本文件 |
| 10 | — | **回滚：未执行**（rollback = null；机主自行执行）| `cponly-result.json` / `s2-result.json` |

## 复算 / 复核

- 离线：`live` 65/65、`verify_candidate --rebuild` 47×2×2、`cp-driver` 113/113 + 42/42 + 41/41、`stage2` 10/10 步 / 96/96 / 48/48 / roundtrip 70/70；`v3/verify/recompute.py` **206/206**。
- 独立交叉验收：`verify/VERIFY-REPORT.md`（PASS_WITH_REQUIRED_FIXES → 文档同步后 206/206；`verify/RESOLUTION.md`）。
- 候选：studio `7e6b3763…` / golden `d5c6cd49…`；vs stock 792 B / 157 runs；vs V2-B **16 B / 15 runs**（lookup 表）。
- SHA：root `v3/SHA256SUMS` 162 条（排除 out/）；live 36 / cp-driver 20 / stage2 66 / verify 27。

## 明确没做 / 别声称

- 没有菜单照片、没有 `measure_plate` 量化、没有逐档肉眼结论 → **不能声称「菜单测试 PASS」「实测幅度符合预测」**。
- 没有 rollback（记录时）；没有回滚后 readback。
- 没有对 EVF / HDMI / 录制做任何验证；没有仪器测色。
- 没有重测 G2/G3/G4；沿用 V2-B 时期证据（G3/CP-only/菜单等）。
