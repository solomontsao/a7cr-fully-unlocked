# Display Studio 示例

在[本地预览与测色指南](../../DISPLAY-STUDIO.zh-CN.md)中查看操作步骤。

- [暖色工程](relative-preview.a7crdisplay)用于试调参数、另存和重开工程。
- [合成测量](synthetic-srgb.csv)包含黑、灰、白、红、绿、蓝六个色块。XYZ 由理论 sRGB 值计算，导入时选择“合成数据”。
- [示例报告](synthetic-evaluation.json)给出这六个色块的参考结果。接近零的色差来自计算与舍入，无法说明真实面板的色准。
- [测量模板](measurement-template.csv)留空了 XYZ 列。请在副本中填入相对 XYZ 数据，以参考白 Y = 100 归一化。实测数据还需注明仪器信息。
