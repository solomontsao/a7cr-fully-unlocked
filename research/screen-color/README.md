# Screen Color 研究摘要（V4）

本项目研究 A7CR 后屏色温与偏色的组合。**V4** 适用范围限于指定的 **Studio 2.11** 组合。

## V4 与 V3 的关系

- **V4**（当前）：`设置 → 取景器/显示屏` 末尾 **3 行** —— 屏幕校色（真开/关）、屏幕色温（7 档）、屏幕色调（15 档：偏绿 G+6…G+0.5 / 标准 / 偏品 M+0.5…M+6）。中文文案 = A7C2 合体版原文，英文文案 = V4 补全。CP 仍 V3 不动，`_f` 安装、func_j 保持 stock。
- **V3**（被 V4 取代，历史）：复用 Screen Reader 两行、16 档（含 display 0 原厂直通）、无真开关。其 CP 表（display 1..15 的 tint 阶梯）被 V4 复用。
- **V2-B**（更早，已废）：0/8 语义换位、幅度约 V3 的 1/1.8；只作历史。

## V4 关键点

- **真开关**：关（默认）→ AP helper 发 `0xA0|4` + `0xB0|15` → CP display 0 = `absolute {}` 原厂直通（中性）；开 → 发当前色温/色调。持久化走 BK4 `0x02CF0475/0476/0477`。
- **色调 15 档**：菜单 value 14..0 → `display = 15 − value` = 1..15；display 1..15 的 gain 与 V3 逐项相同（见 `data/v3-table.json` / `data/v4-table.json`）。
- **色温 7 档**：A4/A3/A2/A1/标准/B1/B2 → `temp_ab` +10/+7.5/+5/+2.5/0/−2.5/−5。
- **无饱和度/色相/gamma**：A7CR Matrix2 不可用（`through=0` → 整屏洋红），只走已验的 gain 路径。

## 读表注意

- 表格每一行都是**离线预测**（neutral boot、gain 128/128/128、gamma 0、色温标准），不是照片量化。
- 真机自动证据仅 write/verify（01–04）PASS；**菜单无照片/逐项记录**（机主口头验收）；**回滚未确认**（rollback=null）。
- 比较相对变化时，固定色温、以色调「标准 (0)」（display 8）为参照。

[数据索引](data/README.md) · [验证记录](../../docs/SCREEN-COLOR-VALIDATION.zh-CN.md) · [菜单说明](../../docs/SCREEN-COLOR.zh-CN.md)
