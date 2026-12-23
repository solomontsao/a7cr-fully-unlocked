# round7/v2b/live — A7CR CP live 引擎 **V2-B**（16 档 tint 阶梯，原厂直通 → 8）

> **V2-B**（task-73 / R7-W）：`round7/live` 的副本 + V2-B 16 档 tint 阶梯 + `BOOT_PROFILE_RAW` 7 + UXC 新文案。
> studio `5822a911…` / golden `2ffa7bd2…`（792 B / 157 段）；UXC EN `c810ec67…`（158,964 B）/ ZH `611a4b73…`（139,180 B）。
> 完整台账与 runbook 见 `../REPORT.md`、`../RUNBOOK.md`。

只写 `work/screencolor-port/round7/v2b/live/`，全离线；未上真机、未改 delivery。

## 快速入口

- 结论 / 新 sha / 测试 / 边界：`REPORT.md`
- sha 台账（当前 / 已废）：`CANDIDATES.md`
- `out/studio211/`、`out/golden201/`：`cpapp-menu.bin` + `uxc/*.uxc` + `candidate-manifest.json`
- `evidence/`：test 输出、verify 输出（rebuild ×2）、7×16 全表、facts、grep、appFw 未变
- 源码：`a7cr_sc_common.py`（round5 语义 config 层，未改）、`a7cr_live_cp.py`（CP live 引擎 V2-B）、`build_candidate.py`、`verify_candidate.py`
- 测试：`tests/`（64 项）；`run_tests.py`

## V2-B 表（display → cfg）

| display | 中文 | cfg |
|---:|---|---|
| 0 | 固件预设 | `BOOT_DEFAULT`（假设，见 REPORT） |
| 1..7 | 偏绿 G+3.5 … G+0.5 | `tint_gm` −3.5, −3, −2.5, −2, −1.5, −1, −0.5 |
| 8 | **原厂直通** | absolute `{}` |
| 9..15 | 偏品 M+0.5 … M+3.5 | `tint_gm` +0.5, +1, +1.5, +2, +2.5, +3, +3.5 |

`BOOT_PROFILE_RAW = 7` → state=0 时 `color_idx 7` → `display = 15 − 7 = 8` = 原厂直通。

## 复现（本目录下）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev/work/screencolor-port/round7/v2b/live"
python3 build_candidate.py --variant both
python3 run_tests.py
python3 verify_candidate.py --dir out/studio211 --rebuild
python3 verify_candidate.py --dir out/golden201 --rebuild
python3 evidence/build_evidence.py
```

需要 Python ≥ 3.9；Unicorn 测试需要 unicorn + capstone（本机用 `/usr/local/bin/python3` 或 `python3` 均可）。
