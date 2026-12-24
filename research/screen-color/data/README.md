# screen-color 数据文件（V3）

这里放的是 A7CR 机内屏幕校色 **V3**（16 档 tint 阶梯）的**小而可复算**数据副本。照片、候选 `cpapp`、完整 UXC 与运行 JSON 不在本目录；它们的大小与路径见 `hashes.json`，或在 `screen_color/` 快照 / 工作树 `work/screencolor-port/round7/v3/` 里。

| 文件 | 内容 | 来源 |
|---|---|---|
| `v3-table.json` | V3 16 档（display → cfg → tint_gm → neutral boot 实得 gain、flags、R/G、B/G、Y、Δ%）+ 7 档色温（raw → temp_ab → mired → CCT 标称值 → gain） | 从 V3 live 引擎（`screen_color/live/a7cr_live_cp.py`）在 neutral boot 下重算 |
| `v3-grid-7x16.json` | 7 色温 × 16 档 = 112 格 neutral boot gain（含是否触 clamp）；本表 0 格触 clamp（gain 范围 97..128） | 同上，`compute_active_config(boot, temp_idx, 15 − display)` |
| `v3-prediction-table.json` | 判读用预测表：相对 d8 的 R/G、B/G、Y、Δ%；9 张采样计划与阈值；**明确标注 `measurement_status: SKIPPED_BY_OWNER`、无实测行** | `v3/EXPECTED-TABLE.md` 的机器可读版（逐项 = 引擎） |
| `hashes.json` | 关键产物 SHA-256 与大小（stock、V3 候选、UXC、driver、worker、引擎、真机 run JSON、证据）+ `superseded_history`（V2-B 旧 sha，**仅历史**） | 实际文件现算 / 记录转录（stock 与 appFw 整文件不在仓库） |
| `validation-summary.json` | 离线测试计数、独立复核 206/206、真机时间线与读回、**菜单拍照测试跳过**、**验收完成**、设备记录时=candidate、诚实边界 | `v3/{ACCEPTANCE,REPORT}.md`、`v3/verify/`、真机 run JSON |

> **V3 没有实测颜色数字。** 2026-12-24 的 V3 真机运行完成 CP+AP write/verify 后，机主指示跳过菜单拍照测试 → 没有 V3 照片、没有 `measure_plate` 量化、没有逐档肉眼结论。`v3-prediction-table.json` 是**零噪声预测**，不是实测。
>
> V2-B 已是被 V3 取代的上一版，它的 `v2b-*.json` 数据文件**没有**带进本目录；V2-B 旧 sha 只保留在 `hashes.json` 的 `superseded_history`（历史）组里，V2-B 的菜单照片量化（历史）不是 V3 证据。

## 复算

`v3-table.json` / `v3-grid-7x16.json` / `v3-prediction-table.json` 由 V3 引擎直接算出（neutral boot = `{"in_camera_menu": true}` → gain 128/128/128、gamma 0、identity）：

```bash
# 在工作树（完整 round7 树）里：
cd work/screencolor-port/round7/v3/live
python3 -B - <<'PY'
import sys; sys.path.insert(0, '.')
import a7cr_live_cp as L, a7cr_sc_common as sc
boot = sc.normalize({'in_camera_menu': True})       # neutral boot
for d in range(16):
    c = L.compute_active_config(boot, 4, 15 - d)    # temp 标准(4) → display d
    print(d, list(c[:3]), hex(c[3]))
PY
```

- 本目录的 JSON 由发布数据生成脚本从 `round7/v3/` 只读重算（不写 v3 源树）；生成口径与 `v3/live/evidence/v3-prediction-table.json`、`full-table-7x16.json` 一致。
- 数字口径：R/G、B/G 是 q7 **整数 gain** 之比（stock = 1.0）；`y_vs_d8` 用 Rec.709 系数 `0.2126/0.7152/0.0722` 对 `gain/128` 加权（V3 全表 gamma 为 0，所以这就是全部亮度预测）；CCT 是 `1e6/mired` 的**名义值**（同日光轨迹参数），不是仪器测得的色温。
- `v3-table.json` 的 `cfg`：`0` 是 absolute `{}`（原厂直通），`8` 是字符串 `BOOT_DEFAULT`（固件默认），`1–7` / `9–15` 是 `{"tint_gm": ±x}`（相对 boot 预设）。
- 相对 d8 的 Δ% 与 `EXPECTED-TABLE.md` §3 一致；`d0 ≡ d8` 只是本构建 neutral boot 下两者都是 128/128/128。

## 读表注意

- **`d0` 与 `d8` 在 neutral boot 下逐字节相同**（都 128/128/128、gamma 0）：`d0` 是绝对 `{}`（原厂直通），`d8` 是 `BOOT_DEFAULT`（固件默认）。语义不同、本构建数值相同；**不能拿「0 与 8 一样」判「表没生效」**，判据看 1–7 / 9–15 相对 0/8 的差。
- **V3 vs V2-B 的 0/8 语义是换位的**：V2-B 是 0=固件预设、8=原厂直通；V3 是 **0=原厂直通、8=固件默认**。两版默认都显示 **8**（`BOOT_PROFILE_RAW=7` 未改）。别按 V2-B 的旧档名读 V3。
- V3 全 16 行在 neutral boot 下两两不同（仅 d0 与 d8 相同）；`cfg` 是严格阶梯（`tint_gm` −6…−0.5 / +0.5…+6.0），8-bit 量化使相邻档常有一个分量相同（如 d1–d8 的 G 都是 128；d12–d15 的 R、B 相同）——属正常量化，不是表错。
- 预测幅度：`d1` R/G ×0.914（R −8.6%、B −7.0%）、`d15` R/G ×1.085（G −7.8%）、B/G ×1.076。仍建议照片量化（`measure_plate.py`，判读按 `EXPECTED-TABLE.md` / `RUNBOOK.md` §4），不要只用亮度 Y 判读。
- **本轮 V3 没有菜单照片**：`v3-prediction-table.json` 的 `rows` / `sample_plan` 都是预测与将来复测的目标；不是实测值，不构成「菜单测试 PASS」。
