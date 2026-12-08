# BIN Studio 转换与接入交叉验收

验收日期：2026-12-09。执行者：转换核心智能体 `bin_conversion`。

结论：本文范围内的离线转换、Qt 接入、项目强度、原创样例与 BIN 载荷一致性检查通过。最终联合运行 **127 项测试全部通过**。该结论不代替 macOS / Windows 发布包各自的原生启动验证，也不证明机身实拍色彩与源滤镜等效；相机验收仍待连接实机。

## 路径与可表达范围

逐项核对了 [QAQLeonard/a7c2-tools 固定提交 af4228d](https://github.com/QAQLeonard/a7c2-tools/tree/af4228d38fb7aa0577d13b38fd986622dff9f009/src/looks) 的 `looktool/native.py`、`color.py`、`lutspaces.py`、`references.py`、编译入口和模型资源，并对照现有 `05-TOOLS/tools/fit_cube_slots.py` 的实际用法。

A7CR BIN 中每槽 1215 字节是三平面、405 节点、每系数 -64…63 的修正网格，不是可以直接写入任意 RGB 3D LUT 样本的容器。本工具继续使用既有研究的 BT.601 坐标假设和 A7C II 历史响应近似，单独拟合网格。上游完整 A7Look/2 流程的原生矩阵、CC1、Gamma 不能由此 BIN 表达，因此未将完整拟合输出裁掉其他字段后冒充完整移植。

CUBE 支持独立 1D、3D、明确阶段范围的 Resolve 1D shaper + 3D；3D 按红通道最快顺序、四面体插值解析。输入和输出空间由用户明确选择，文件名不会决定空间。支持 sRGB、线性 Rec.709、Rec.709、Gamma 2.4 / Rec.709、Display P3、Adobe RGB、Sony S-Log3 / S-Gamut3.Cine 和 S-Log3 / S-Gamut3。

DCP 只提取 ProfileLookTable 与 ProfileToneCurve 外观，以色度学 sRGB D65 → 线性 ProPhoto D50 为参考桥接。传感器矩阵、校准 HueSatMap、曝光/黑位/增益和 RGBTables 等未应用阶段会记录在报告中；并列出全部 present/applied/validated/unapplied/unknown tag ID。只包含校准矩阵的 DCP 明确拒绝。2.5D LookTable 按 DNG 规范忽略 Value 编码；曲线检查严格递增 x、单调 y、端点和自然样条的连续区间单调性。

HDR DCP 会改变 LookTable / ToneCurve 数学，本工具明确拒绝。ProfileDynamicRange（52551）只接受缺省 SDR，或 UNDEFINED、8 字节、版本 1、SDR、有限且 ≤1 的 hint。独立 payload 使用 ExifTool 的固定大端约定；历史 Adobe SDK 镜像存在随 TIFF 字节序读取的差异，本版不猜测反转字节序。错误信息会指出 ProfileDynamicRange 字段。这个兼容边界和出处详见 [转换 NOTICE](../../../bin_studio/conversion/NOTICE.md)。

## 上游逐字节比较

实际运行固定提交的原版 `native.py`，并与本工具比较：

| 检查 | 结果 |
| --- | --- |
| 10,000 个随机 RGB + 随机合法 signed7 系数的预览 | 最大浮点差 0，所有输出逐元素一致 |
| signed7 三平面打包 | 逐字节一致 |
| 17³ 仿射 CUBE 拟合，固定相同训练种子 | 最终 1215 字节逐字节一致 |
| 17³ sqrt 非线性 CUBE 拟合 | 最终 1215 字节逐字节一致 |
| 17³ 强反相 CUBE 拟合 | 最终 1215 字节逐字节一致 |

记录在 [conversion-crosscheck.json](conversion-crosscheck.json)，包含三个上游文件的 SHA-256 和完整量化表报告。可用 [compare_upstream_conversion.py](compare_upstream_conversion.py) 复现；脚本在载入上游模块前校验固定文件摘要，只执行审阅过的 `color.py` 与 `native.py`。

这些比较证明适配未改变既有代理模型，并不校准该模型。独立 holdout 包含 4096 个随机色、257 个灰阶与 8 个边界色，共 4361 色，不参与模型选择。100% 强度下的模型误差如下：

| 自造输入 | RGB MAE ×255 | P95 分量绝对误差 ×255 | 触界系数比例 |
| --- | ---: | ---: | ---: |
| 仿射 | 0.00113 | 约 0 | 0% |
| sqrt 非线性 | 1.67276 | 7.11425 | 2.798% |
| 强反相 | 75.34392 | 176.93587 | 60.658% |

强反相明确触发表达能力与系数触界警告，软件没有将不可表达效果标成高质量。此处是 RGB 分量误差，不是感知 ΔE，也未包含代理响应与 A7CR 真机之间的误差。

## 测试与独立接入复核

在 macOS arm64、Python 3.12、NumPy 2.5.5、SciPy 1.18.1 环境运行：

```sh
QT_QPA_PLATFORM=offscreen python -m pytest \
  tests/test_bin_conversion.py \
  tests/test_bin_conversion_integration.py \
  tests/test_bin_studio_examples.py \
  tests/test_bin_studio_gui.py \
  tests/test_bin_studio_project.py -q
```

结果：**127 passed**。其中转换格式与已知答案 69 项、独立真实转换 GUI 接入 2 项、原创样例 5 项、GUI 18 项、项目与 BIN 33 项。

覆盖内容包括坏头、截断、越界、重复字段、NaN/Inf、非法数字和曲线；CUBE 红通道顺序与六种四面体；DCP 大/小端容器、色相已知答案、2.5D 与编码 Value 轴；IEC sRGB / Rec.709 / Sony S-Log3 数值点；恒等表和确定性；真实仓库 2.51 BIN 替换槽后严格解析并重建。

独立 Qt 接入测试没有替换转换后端：从 1D CUBE 选择非默认的线性输入空间、真实线程拟合、37% 强度缩放，到 GUI 预览图像逐像素对比和导出 BIN 回读，均对应同一个最终 table。其他五槽逐字段保持不变。保存项目后删除原始 CUBE，仍能重开项目、改成 71% 强度和导出；报告仍明确针对 100% base_table。DCP 导入即使界面残留此前 Sony Log / Rec.709 选择，后端也使用固定 DCP 参考空间。

独立检查发现并已修复两个接入问题，修复后再次复现及回归：

1. 转换启动原本先提交尚未应用的标签，导致坏输入或取消后 BIN 仍改变。现先在副本校验，成功后将标签、四图、base_table 与当前 table 原子提交；失败/取消保留全部原 BIN 字节和 revision。
2. 项目中合法 JSON 的 `report.metrics` / `quality` 若不是对象，原界面会在读取 `.get` 时崩溃。现对报告子字段和数字做类型/有限值守卫，仍能显示和编辑项目。

## 原创样例与发布说明复核

独立核对了 `docs/BIN-STUDIO*.md` 四份说明中的支持格式、输入尺寸、8 种颜色空间、DCP 外观提取、HDR 拒绝、固定 BE 兼容边界、100% 报告与当前强度的区别、模型误差和真机验收边界。修正后的文字明确有 ICC 时转 sRGB、无配置按 sRGB 解释，并使用“模型误差很小”而非不存在的质量“通过”判定。软件许可引用范围限于新 `bin_studio/LICENSE.txt`，不扩展到历史固件或第三方资产。

新增 [原创合成样例](../../../bin_studio/examples/README.zh-CN.md)：恒等 CUBE、轻微通道仿射 CUBE、LookTable + ToneCurve DCP。全部可由标准库生成器逐字节复现，并附 SHA-256。DCP 明确是外观测试容器，无传感器标定，不能冒充商业调色或完整 RAW 相机配置。5 项测试包括固定 RGB / HSV / 中性灰答案、恒等零表、两个非恒等输入优于零修正基线，以及 60% 强度的六槽 BIN 导出回读。

实际 BIN 往返测试已改用 `bin_studio/assets/default-A7CR6.BIN`。现场核对其与仓库 2.51 研究 BIN 的 SHA-256 同为 `56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3`，因此保持真实格式验证，同时无需在 source ZIP 中捆绑完整固件研究目录。

## 验收边界

测试仅使用本机普通文件、自造 CUBE / DCP 夹具及仓库已有公开 BIN；没有连接相机、安装驱动、修改固件或写入实体 SD 卡。测试 DCP 夹具用于可复现的格式和外观运算检查，不冒充完整 Adobe 相机配置文件。实际用户滤镜的可拟合程度取决于内容；应检查每槽报告、近似预览，并在真机连接后拍摄样片验收。

MIT 改编来源和许可文件随转换模块打包；没有引入上游完整相机工具链，也没有打包第三方商业滤镜。
