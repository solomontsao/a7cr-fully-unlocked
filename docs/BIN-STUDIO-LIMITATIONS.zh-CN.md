# BIN Studio 转换范围与误差

本工具输出的是 **A7CR6.BIN 的单级色彩修正网格**。每槽 5×9×9×3 个有符号 7-bit 系数，共 1215 字节；程序在有限整数约束内拟合并量化。它没有把上游 A7Look/2 的原生矩阵、CC1、Gamma 等完整管线装进该格式。

## 参考路线与模型

颜色空间变换、网格响应与 DCP 外观渲染参考 [QAQLeonard/a7c2-tools 固定提交 af4228d](https://github.com/QAQLeonard/a7c2-tools/tree/af4228d38fb7aa0577d13b38fd986622dff9f009/src/looks)。引用文件、MIT 许可和适配范围记录于 [转换代码来源](../bin_studio/conversion/NOTICE.md)。这也承接已有 A7CR `fit_cube_slots.py` 的 grid-only 路线。

响应矩阵来自历史 A7C II 实验，坐标仍是临时 BT.601 limited-range 假设；本工具没有完成 A7CR 传感器或 ISP 的实测校准。DCP 路径不使用上游 C2 inverse-ST 曲线、逆矩阵或曝光偏移。文件结构与有界系数检查可以确定，画面近似和迁移到 A7CR 的误差需另行拍摄测量。

## CUBE

- 支持独立 1D、独立 3D，以及可明确解释的 Resolve shaper+3D 组合；3D 使用 red-fastest 排列和四面体插值。
- 输入、输出色彩空间显式选择：sRGB、线性 sRGB/Rec.709、Rec.709、Gamma 2.4/Rec.709、Display P3、Adobe RGB (1998)、Sony S-Log3/S-Gamut3.Cine、Sony S-Log3/S-Gamut3。
- 不通过扩展名或 TITLE 猜测输入/输出空间。缺少 LUT 作者的色彩空间说明时，转换“成功”仍可能得到错误颜色。
- 3D 边长限制 2–129；1D 长度限制 2–65536；源文件限制 64 MiB。数量不符、重复声明、非有限数、含糊 DOMAIN/组合范围等输入被拒绝。
- 强烈反相、饱和、大幅曝光/曲线改变及广色域到窄色域的复杂映射常超出单级网格能力。拟合不会把这些缺失阶段隐式塞入固件。

## DCP

仅提取 **ProfileLookTable 和/或 ProfileToneCurve**。颜色参考为 sRGB D65 → 线性 ProPhoto D50 → look/tone → sRGB。只有矩阵而无受支持外观数据的 DCP 会拒绝转换。

相机矩阵、HueSat 校准图、曝光偏移、黑位处理、增益图、RGBTables、局部处理和完整 Adobe RAW 流程均不会迁移。报告列出所有已出现、已应用、仅验证、未应用及未知标签；请阅读报告，不能仅看到后缀 `.dcp` 就认为全功能支持。ToneCurve 使用自然三次样条并检查单调性；违反 DNG 零饱和/value-scale 约束的表会拒绝。

DNG 1.7 ProfileDynamicRange 只接受未提供（默认 SDR）或 version-1 SDR；HDR、未知版本/范围、非有限或异常 SDR hint、错误 type/count 会拒绝。此 UNDEFINED 8-byte 标签采用 ExifTool 的显式大端兼容约定，不随 TIFF 字节序推测；逆序 payload 拒绝。DNG 1.7.1 描述未明确该字节序例外，这是一项可见的互操作边界，不宣称覆盖所有历史 DCP 生产器。

商业 DCP、相机厂家 RAW 处理和本程序的输出之间没有逐像素等价保证。含受限外观以外的处理标签时，报告保留未应用项并提示，不能把这些输入的完整效果当作已支持。

## 预览、报告与实拍验收

模型先在合成训练色样上拟合，再在独立合成样本上测量量化表的归一化 RGB MAE、RMSE、95% 分位/最大误差、超范围裁切和系数饱和。报告不含响应模型本身相对机身的误差，也不是色卡 ΔE。小误差仅说明“目标与软件模型近似”，不是实拍验收。

报告以 100% 拟合为基准。项目强度 0–100% 缩放保存的系数后重新量化，不重新拟合；BIN 模型预览跟随当前实际导出的系数。有限 7-bit 量化意味着非常小的调整可能落在同一个输出值。

预览照片通过 Qt 图像读取器解码；有有效 ICC 时转换到 sRGB，无色彩配置时按 sRGB 解释，必要时缩小以控制内存。它不是 RAW 显影或高精度软打样。机身的白平衡、曝光、Creative Look 其他参数、色彩模式、照明和真实 ISP 均可能产生差异。

真机验收时应保留原 BIN 与项目，记录机身固件/BIN SHA256/槽位/Creative Look 设置，以固定白平衡、固定曝光、同一光源拍摄色卡与常用场景，对比原图、目标参考与机内输出；同时检查六槽、普通/选中/紧凑/竖屏标签以及重复冷启动。该流程待用户连接机身后执行，软件自动验收没有替代它。
