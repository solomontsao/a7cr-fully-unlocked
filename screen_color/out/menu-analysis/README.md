# V4 菜单测试取证与判读工具（menu-analysis）

> task-116（V4-LIVE-B）· v4-menu-analyst · 2026-12-29 · 纯离线 · 未碰相机
> 本目录只写取证/判读工具与期望表；**不执行任何相机操作**；所有预期是离线预测，待 V4 真机 1 发验证。

| 文件 | 用途 |
|---|---|
| `EXPECTED.md` | 人读期望表：3 行标题/描述/选项、0x7d1 开关值、7 色温、15 色调（菜单序/label/value/display/CP tag）、S1–S6、SR 页、持久化、关键 shas、量化口径 |
| `expected.json` | 机读版同一期望表（schema `a7cr-v4-menu-analysis-expected/v1`） |
| `PHOTO-PLAN.md` | 最少必需照片清单 + 命名 + 固定 WB/曝光 + 3 行新增影响灰板 ROI 的提醒 |
| `analyze_measurements.py` | 读取 `v3/measure_plate.py` 的 JSON 或 CSV 实测值，算相对基线的 ΔR/G、ΔB/G、ΔY 与简单通过/异常判定（stdlib only；不造假数据） |
| `VERDICT-GUIDE.md` | 通过/不通过/停手判读 + 各失败类（ui_type/关不中性/开不生效/持久化/非语音/旧 raw15/WBI 超时/回滚 shas）+ 机主回报清单 |

## 快速用法（真机出片后）

```bash
cd "/Users/solomoncao/Documents/deepseek-harness/A7CR firmware dev"

# 先跑灰板测量（沿用 V3 脚本；基线取「标准」）
/usr/local/bin/python3 "…/round7/v3/measure_plate.py" \
    --dir "…/v4/out/v4-menu-test-1/photo/color" \
    --base "…/v4/out/v4-menu-test-1/photo/color/c07_std.jpg" \
    --json "…/v4/out/v4-menu-test-1/plate-measurements.json"

# 再判读（本工具；只读实测 JSON，不补数）
/usr/local/bin/python3 "…/v4/out/menu-analysis/analyze_measurements.py" \
    --json "…/v4/out/v4-menu-test-1/plate-measurements.json" --kind tint \
    --out "…/v4/out/v4-menu-test-1/tint-verdict.json"

# 色温同理 --kind temp，--index-col / --base / --csv 用法见脚本 --help
```

> ROI 注意：3 行新增后 Finder/Monitor 有 12 行，灰板可能变小/移位；先照常跑，自动检测失败才加 `--box`（详见 `PHOTO-PLAN.md` §2 与 `measure_plate.py`）。
