# A7CR Display Studio 本地预览与测色

在电脑上调整 sRGB 参考图、保存工程、生成色卡，并用 CSV 测量数据计算色差。程序只处理本地文件，不连接相机。预览结果受电脑显示器和环境光影响，不能据此判断 A7CR 后屏的实际色准。

## 从源码启动

在仓库根目录使用 Python 3.12 创建独立环境。以下命令包含图形界面依赖。首次安装依赖后，可离线运行。

**macOS**

```sh
python3.12 -m venv .venv-display
.venv-display/bin/python -m pip install -r requirements-display-studio.txt
.venv-display/bin/python -m display_studio
```

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv-display
.\.venv-display\Scripts\python.exe -m pip install -r requirements-display-studio.txt
.\.venv-display\Scripts\python.exe -m display_studio
```

## 先用示例走一遍

1. 点击“打开工程”，选择[暖色示例](examples/display/relative-preview.a7crdisplay)。在“相对参数预览”中，左侧是参考图，右侧是调整结果。尝试改变色温，观察灰阶和色块的变化。
2. 点击“工程另存为”，保存到新的 `.a7crdisplay` 文件。重开该文件可继续编辑。更新已打开的工程时，程序会检查原文件是否被其他程序修改。“恢复工程中性参数”只重置当前工程的调节值。
3. 在“测量与对比”里选择“合成数据”，把[示例 CSV](examples/display/synthetic-srgb.csv) 导入“基线 / 调整前”，然后点击“评估基线”。六个色块的平均 ΔE2000 接近零，因为这些 XYZ 来自 sRGB 理论值。
4. 在“报告与范围”导出 JSON，核对色块数量和逐项结果。示例工程的调节参数不会自动作用于测量数据。工程、CSV 和报告请分别保存。

## 怎样读预览控件

| 控件 | 中性值 | 用法 |
|---|---:|---|
| 色温偏移 | 0 mired | 正值偏暖，负值偏冷 |
| 色调偏移 | 0 Δuv | 正值偏绿，负值偏品红 |
| 饱和度倍率 | 1 | 增大可加强色彩，超出 sRGB 的部分会被裁切 |
| 色相偏移 | 0° | 在参考色度平面内旋转 |
| 相对 Gamma | 1 | 调整相对曲线，无法推断面板的绝对 Gamma |
| 相对对比度 | 0 | 保持曲线端点，改变中间区域的对比度 |
| RGB 通道倍率 | 1 / 1 / 1 | 各通道可独立衰减至 0.25 |

## 如何比较两次测量

在“生成测试色卡”选择标准 30 色块、17 级灰阶或 RGB / CMY 六色，指定一个尚不存在的输出文件夹。程序生成 640 × 480 的 PNG、JPEG 和 `manifest.json`。色卡始终使用原始参考 RGB。两次测量请使用相同的输入图像、亮度和测量条件。

按[测量模板](examples/display/measurement-template.csv)填写数据。首行须为 `patch_id,r,g,b,X,Y,Z`。每个色块有唯一 ID，RGB 是 0 到 255 的整数。XYZ 使用 D65 参考白，按白色 Y = 100 归一化。模板中的空值需要先填完。使用其他色卡组合时，请根据对应清单调整行数、色块 ID 和 RGB。

在“测量与对比”选择“仪器实测”，填写仪器信息，分别导入调整前后的 CSV，点击“对比两组测量”。两组数据必须使用相同的来源类型、参考白、色块 ID 和 RGB。程序不直接采集仪器读数。

报告列出每个色块相对 sRGB 参考值的 ΔE76 和 ΔE2000。对比报告中的 `change_mean_delta_e_2000` 等于调整后的平均值减去调整前的平均值。负值表示这组色块的平均误差下降，个别色块仍可能变差。

## 命令行与本地检查

仅需命令行时，安装 [requirements-display-core.txt](../requirements-display-core.txt) 即可。下面的 `python` 代表上述虚拟环境中的解释器。请给每次输出选择新的文件或目录。

```sh
python -m display_studio inspect docs/examples/display/relative-preview.a7crdisplay
python -m display_studio patches --preset gray17 --output gray-patches
python -m display_studio evaluate docs/examples/display/synthetic-srgb.csv --source-kind synthetic --output evaluation.json
```

图形环境可用 `python -m display_studio --self-test --output display-check` 执行本地自检。自检只使用合成测量，会生成示例工程、报告、界面截图和 `result.json`。

[示例文件说明](examples/display/README.md) · [应用许可](../display_studio/LICENSE.txt) · [依赖说明](../licenses/display-studio/NOTICE.md)
