# 原创合成输入样例

这里的三份文件由本项目的 [generate.py](generate.py) 确定性生成，用来验证 BIN Studio 的导入、拟合、强度、保存和导出流程。它们不来自商业 preset 或用户滤镜，也不是经过实拍标定的推荐调色。

原创样例与生成代码适用 [BIN Studio 的 MIT 许可](../LICENSE.txt)；这里的“非商业 preset”是来源说明，不是限制商业用途的附加条款。

| 文件 | 内容 | 导入选择 |
| --- | --- | --- |
| `identity.cube` | 2×2×2 RGB 恒等表，输出等于输入 | 输入 sRGB，输出 sRGB |
| `mild-warm.cube` | 9×9×9 合成的轻微通道斜率和偏置 | 输入 sRGB，输出 sRGB |
| `appearance-look-tone.dcp` | 6 个色相、3 个饱和度、1 个 Value 分层的 LookTable，加三点 ToneCurve | DCP 固定参考；不使用 CUBE 空间选项 |

`identity.cube` 应拟合为 1215 个零修正字节。零修正不会关闭机身已有基础色彩处理，不能据此称为“传感器原色”或 Sony ST 的精确逆变换。

`mild-warm.cube` 的 RGB 输出为：

```text
R' = 0.98 × R + 0.012
G' = 0.99 × G + 0.004
B' = 0.97 × B + 0.008
```

这是刻意简单、可检查的 sRGB 数值例子，不包含照明、曝光或肤色保护设计。样例名中的 warm 只是便于区分的名称，不构成实拍外观保证。

`appearance-look-tone.dcp` 是本工具可读取的最小 TIFF/DCP 外观测试容器，不包含任何机型的传感器矩阵或 RAW 校准，也不应替换 Lightroom / Camera Raw 中的完整相机配置文件。LookTable 的色相修正幅度最多 2°、饱和度倍率最多 1.04，Value 倍率恒为 1；ToneCurve 为 `(0,0) → (0.5,0.53) → (1,1)`。输入参考仍是色度学 sRGB → 线性 ProPhoto D50，机身网格拟合是近似。

## 在 Mac 或 Windows 使用

从发布的 source ZIP 中打开 `bin_studio/examples/`。在 BIN Studio 选中一个槽位，导入任一文件；CUBE 选择 sRGB → sRGB，转换后查看报告和近似预览，调整强度并保存项目，再导出整组六槽 BIN。转换应用只影响当前槽位，其他五槽保持原有内容并一并导出。

这些输入也随应用资源打包；无需为了测试输入而连接相机、安装驱动或写卡。把样例导入已有项目之前，可另存项目保留原始六槽。示例生成、转换通过不代表真机加载或实拍验收通过。

## 重新生成与校验

在源码根目录执行，输出目录必须尚不存在：

```sh
python -m bin_studio.examples.generate ../new-synthetic-examples
```

相同脚本在 Mac / Windows 生成相同的三个输入文件，摘要见 [SHA256SUMS.txt](SHA256SUMS.txt)。生成器仅使用 Python 标准库，不读取其他滤镜或照片。

实质检查在 `tests/test_bin_studio_examples.py`：固定 RGB 已知答案、DCP 中性灰与色相节点、恒等输入生成零表、两个非恒等样例拟合后低于零修正基线，以及 60% 强度的真实六槽 BIN 导出回读。具体模型限制请参阅 [转换范围与误差](../../docs/BIN-STUDIO-LIMITATIONS.zh-CN.md)。
