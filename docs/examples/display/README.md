# Display Studio 示例

- `relative-preview.a7crdisplay`：可直接打开的相对调色工程，仅用于电脑预览。
- `synthetic-srgb.csv`：RGB/CMY 六原色经数学转换生成的 XYZ，**不是 A7CR 实测**。导入时选择“合成数据”。
- `synthetic-evaluation.json`：以上合成 CSV 的评估结果。有限小数产生的微小误差只是数值舍入，不是机身色准。
- `measurement-template.csv`：同一组色块的空测量模板。XYZ 为空时会被拒绝；请填写仪器输出并按参考白统一归一化为相对 Y=100，再声明为实测。

这些文件不会应用到相机，不能复制或更名为 `A7CR6.BIN`、BODYDATA.DAT 或显示校正固件。
