# Screen Color V3 数据索引

| 文件 | 用途 |
| --- | --- |
| [色彩与色温表](v3-table.json) | 对照 16 个色彩模式与 7 档色温 |
| [组合预测](v3-grid-7x16.json) | 查阅中性初始条件下的 112 种组合 |
| [相对预测](v3-prediction-table.json) | 以模式 8 为基准，比较颜色和亮度的相对变化 |
| [公开验证摘要](validation-summary.json) | 区分历史回读、离线复核、跳过项和未测项 |

预测表中实测行为空，表示没有采集相应数据。请勿把空值当作零误差。文件比对记录只用于确认文件一致性，无法证明实际屏幕颜色准确。

[研究摘要](../README.md) · [验证范围](../../../docs/SCREEN-COLOR-VALIDATION.zh-CN.md)
