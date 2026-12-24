# round7/v3/live — A7CR CP live 引擎 **V3**（16 档：0 原厂直通 / 1–7 偏绿 G+6..G+0.5 / 8 固件默认 / 9–15 偏品 M+0.5..M+6）

> **V3**（task-87 / R7-V3A，机主 2026-12-24）：`round7/v2b/live` 的源码副本 + V3 16 档 tint 表 + UXC 文案。
> studio `7e6b3763…` / golden `d5c6cd49…`（792 B / 157 段；10 窗口 / 1241 B）；UXC EN `fdee59ba…`（158,972 B）/ ZH `39b84476…`（139,172 B）。
> 完整台账与 runbook 见本目录 `REPORT.md`、`CANDIDATES.md`，以及 `../REPORT.md`、`../RUNBOOK.md`（lead/docs）。

只写 `work/screencolor-port/round7/v3/live/`，全离线；未上真机、未改 delivery、未改 `v2b`。

## 快速入口

- 结论 / 新 sha / 预测表 / 测试 / 边界：`REPORT.md`
- sha 台账（当前 / 已废，含 V2-B 关系）：`CANDIDATES.md`
- `out/studio211/`、`out/golden201/`：`cpapp-menu.bin` + `uxc/*.uxc` + `candidate-manifest.json`
- `evidence/`：test 输出、verify 输出（rebuild ×2）、7×16 全表、预测表、facts、grep、appFw 未变
- 源码：`a7cr_sc_common.py`（round5 语义 config 层，未改）、`a7cr_live_cp.py`（CP live 引擎 V3）、`build_candidate.py`、`verify_candidate.py`
- 测试：`tests/`（65 项）；`run_tests.py`

## V3 表（display → cfg，neutral boot 实得 gain）

| display | 中文 / EN | cfg | gain (R,G,B) |
|---:|---|---|---|
| **0** | **原厂直通 / Stock Neutral** | absolute `{}` | (128,128,128) |
| 1..7 | 偏绿 G+6, G+5, G+4, G+3, G+2, G+1, G+0.5 | `tint_gm` −6, −5, −4, −3, −2, −1, −0.5 | (117,128,119) … (127,128,127) |
| **8** | **固件默认 / Firmware Default** | `BOOT_DEFAULT` | (128,128,128)（= boot） |
| 9..15 | 偏品 M+0.5, M+1, M+2, M+3, M+4, M+5, M+6 | `tint_gm` +0.5, +1, +2, +3, +4, +5, +6 | (128,127,128) … (128,118,127) |

`BOOT_PROFILE_RAW = 7`（未改）→ state=0 时 `color_idx 7` → `display = 15 − 7 = 8` = **固件默认**。
`BOOT_TEMP_RAW = 4` 未改；Matrix2 永久停用（through=1、identity、无 FLAG_MAT2）。
默认 boot 为 neutral：display 0 与 display 8 观感相同（都 128/128/128）；语义差别仅在非 neutral boot 时（8 跟随 boot，0 永远 stock）。
完整 16 行 gain / Δ% / R/G / B/G / Y 预测见 `REPORT.md` §2（或 `evidence/v3-prediction-table.json`）。

## 复现（本目录下）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v3/live"
python3 build_candidate.py --variant both
python3 run_tests.py
python3 verify_candidate.py --dir out/studio211 --rebuild
python3 verify_candidate.py --dir out/golden201 --rebuild
python3 evidence/build_evidence.py
shasum -a 256 -c SHA256SUMS
```

需要 Python ≥ 3.9；Unicorn 测试需要 unicorn + capstone（本机用 `/usr/local/bin/python3` 或 `python3` 均可）。
