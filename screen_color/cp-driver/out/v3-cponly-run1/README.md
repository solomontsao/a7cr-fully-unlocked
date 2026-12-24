# v3-cponly-run1 — V3 CP-only 实机 run 原件（9 个 run 产物 + 本说明）

> 2026-12-24 · CP V3 write → WBI drop → 冷启 #1 → CP verify
> 驱动：`cp_only_driver.py`（`5bcaff10…`）· 候选 `live_cp_v3` → `7e6b3763…`
> **本目录的 9 个 run 文件是 `v3/cp-driver/out/v3-cponly-run1/` 的逐字节原样副本（JSON 未改）。**
> 本 `README.md` 是发布包新增的说明文件（任务要求收 10 文件；源目录只有 9 个 run 产物），**不属于 run 证据**。

## 结果摘要（取自 `cponly-result.json` 原件）

| 项 | 值 |
|---|---|
| `verdict` / `final_state` / `verified_state` | **`PASS` / `candidate` / `candidate`** |
| `rollback` | **`null`**（回滚未执行；`rollback_status=0`） |
| 写入 | 10 窗 / 1241 B；`before=7ae3e710…` → `after=7e6b3763…`；`diff 157 runs / 792 B` |
| verify | `cponly-verify.json`：`status=PASS`、`expected_state=candidate`、readback `7e6b3763…`、`equal_expected=true`、`equal_stock=false` |

## 文件

| 文件 | 说明 |
|---|---|
| `cponly-write.json` | CP write 步骤原件（PASS；10 窗 / 1241 B；读回 OK） |
| `cponly-wbi-drop.json` | WBI drop 步骤原件（PASS） |
| `cponly-verify.json` | 冷启 #1 后的 CP verify 原件（PASS；readback = candidate） |
| `cponly-result.json` | 聚合结果：`PASS / candidate`、`rollback=null` |
| `cponly-request.bin` / `cponly-windows.json` | 写请求与 10 个窗口 |
| `cponly-worker-result.bin` / `cponly-wbi-result.bin` | worker / WBI 的原始结果 |
| `events.jsonl` | 逐事件日志 |

## 为什么没有 rollback 文件

本轮**回滚未执行**（机主自行执行）：`cponly-result.json` 的 `rollback=null`，因此没有 `cponly-rollback*.json` / `cponly-rollback-verify.json`。
回滚步骤见 `../../RUNBOOK.md` §3.12–3.14（未执行），回滚目标 = stock `7ae3e710…`。
