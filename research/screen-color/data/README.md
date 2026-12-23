# screen-color 数据文件

这里放的是 A7CR 机内屏幕校色（V2-B）的**小而可复算**数据副本。照片、候选 `cpapp`、完整 UXC 与运行 JSON 不在本目录；它们的大小与路径见 `hashes.json`，或在工作树 `work/screencolor-port/round7/v2b/` 里。

| 文件 | 内容 | 来源 |
|---|---|---|
| `v2b-table.json` | V2-B 16 档（display → cfg → neutral boot 实得 gain、R/G、B/G、Y 比、flags）+ 7 档色温（raw → temp_ab → mired → CCT 标称值 → gain） | 从 V2-B live 引擎（`screen_color/live/a7cr_live_cp.py`）在 neutral boot 下重算 |
| `v2b-grid-7x16.json` | 7 色温 × 16 档 = 112 格 neutral boot gain（含是否触 clamp）；本表 0 格触 clamp | 同上，`compute_active_config(boot, temp_raw, 15 − display)` |
| `v2b-menu-test.json` | 2026-12-23 V2-B 真机滑块页测量（7 张照片：d0/d1/d4/d7/d9/d12/d15）的 R/G、B/G 实测 vs 预测、方法与局限 | 原 `round7/v2b/out/v2b-menu-test-1/{README.md,slider-measurements.json}` |
| `g4-redo-measurements.json` | 更早的 G4-redo 20 张固定 WB 照片摘要：色温 4 档、tint/gain 档、8 个 gamma/contrast 档的 Y 与预测、d15 强红、噪声底 | 原 `round7/g4-diag2/photo-analysis/REPORT.md`（单张 iPhone JPEG，无仪器） |
| `hashes.json` | 关键产物 SHA-256 与大小（stock、V2-B 候选、UXC、driver、worker、引擎源码、已废候选）+ 说明 | 实际文件现算 / 记录转录（stock 与 appFw 整文件不在仓库） |
| `validation-summary.json` | 离线测试计数、交叉验收结果、真机时间线与状态、诚实边界 | 原 `round7/v2b/{REPORT.md,verify/VERIFY-REPORT.md}`、`round7/{g3,cp-only,stage2-remount}` 及各 out JSON |

## 复算

`v2b-table.json` / `v2b-grid-7x16.json` 由 V2-B 引擎直接算出（neutral boot = `{"in_camera_menu": true}` → gain 128/128/128、gamma 0、identity）：

```bash
# 在工作树（完整 round7 树）里：
cd work/screencolor-port/round7/v2b/live
python3 -B -c "
import sys; sys.path.insert(0, '.')
import a7cr_live_cp as L, a7cr_sc_common as sc
boot = sc.normalize({'in_camera_menu': True})
for d in range(16):
    c = L.compute_active_config(boot, 4, 15 - d)
    print(d, list(c[:3]), hex(c[3]))
"
```

本目录的 JSON 由 `work/screencolor-port/round7/publish/tools/build_data.py` 生成（不在仓库内；生成脚本只读 `round7/v2b`，只写本目录）。数字口径：R/G、B/G 是 q7 **整数 gain** 之比（stock = 1.0）；`luma_ratio` 用 Rec.709 系数 `0.2126/0.7152/0.0722` 对 `gain/128` 加权，不含 tone 曲线——V2-B 全表 gamma 为 0，所以这就是全部亮度预测。CCT 是 `1e6/mired` 的**名义值**（同日光轨迹参数），不是仪器测得的色温。

## 读表注意

- **8-bit 量化**：V2-B 每档 `tint_gm` 0.5 严格，但 q7 gain 相邻档偶有相同分量（d2 与 d3 的 R 都是 123；d12 与 d13 的 G 都是 124；d12→d13 的 B/G 由 1.0323 回落到 1.0242）。采样档 d1/d4/d7/d8/d9/d12/d15 的 R/G、B/G 仍单调。不要按「每通道严格单调」判读。
- **d0 == d8** 只在 neutral boot 下成立（`display 0 = BOOT_DEFAULT` 假设；出厂 boot 为 neutral）；`d8` 是 absolute `{}`，`d0` 是 `BOOT_DEFAULT`，两者在本构建的 default config 下逐字节相同。
- `v2b-menu-test.json` 的基线是 **d0**（同 run 没有 d8 照片），不是 d8；B/G 噪声大，不作为主判据；d15 是整屏去滑块法，不是未填充格法。
- 照片是「色彩模式 (0-15)」**滑块页**，不是主菜单大灰板；`measure_plate.py`（主菜单灰板法）未用于这次 V2-B 测量。
