# Screen Color 数据索引（V4 + V3 历史）

| 文件 | 用途 |
| --- | --- |
| [V4 候选/哈希](v4-candidates.json) | V4 候选与 stock 的 sha/大小/窗口、驱动 sha、中间态 sha |
| [V4 菜单表](v4-table.json) | V4 3 行菜单映射（开关语义、7 色温、15 色调 menu value → display → gain） |
| [验证摘要](validation-summary.json) | V4 验证范围（离线 81/81、真机 01–04 PASS、无菜单照片、回滚未确认） |
| [V3 色彩与色温表](v3-table.json) | V3 16 个色彩模式与 7 档色温（历史；V4 复用其 display 1..15） |
| [V3 组合预测](v3-grid-7x16.json) | V3 中性初始条件下 112 种组合（历史） |
| [V3 相对预测](v3-prediction-table.json) | V3 以模式 8 为基准的相对变化（历史） |
| [V3 哈希台账](hashes.json) | V3 及被取代历史（V2-B）的 sha/size 台账（历史） |

> V4 的色调 gain 与 V3 `v3-table.json` 的 display 1..15 逐项相同；V4 只是换了菜单位置/命名、加了真开关、display 0（原厂直通）改为「开关=关」的状态。预测表中实测行为空，表示没有采集相应数据；请勿把空值当作零误差。

[研究摘要](../README.md) · [验证范围](../../../docs/SCREEN-COLOR-VALIDATION.zh-CN.md)
