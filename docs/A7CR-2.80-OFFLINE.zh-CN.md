# A7CR 2.80 离线滤镜库使用说明

> [!CAUTION]
> **2.70 已停推，2.80 尚无可安装固件。** 收到多起安装 2.70 后严重故障反馈。已安装用户请保持相机和 SD 原件现状，停止使用，不为取证开机。本页只处理电脑本地的已有副本或合成示例。没有经过验证的 2.70 回滚或救砖路径。

[下载离线源码 ZIP](https://github.com/solomontsao/a7cr-fully-unlocked/raw/main/docs/examples/sd280/A7CR-2.80-Offline.zip) · [校验值](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/examples/sd280/SHA256SUMS.txt) · [故障调查与 A7R V 对照](../research/sd-lut/2.80/README.md)

## 适用范围

2.80 是本轮研究版本号。工具包包含六槽滤镜库、修正强度输入的 Recipe Studio 源码、命令行工具、合成示例、离线轨迹判读与回归测试。没有 DAT、升级器、驱动、可刷写镜像、已签名的 App 或 EXE。无需连接相机。旧安装包不会自动得到这些修正。

| 输入 | 在本工具中的含义 |
| --- | --- |
| `.a7crrecipe` | A7CR 2.70 数据合同的六槽工程。保留原始配方、残差、强度、来源与拟合报告 |
| 已保存在电脑上的 v9 `.bin` 副本 | 严格核验 190,684 字节、目标 2.70、合同 4 与整包内容。只含有效值，无法反推作者强度。复位槽无可恢复的原始配方 |
| DCP、CUBE | 由 Recipe Studio 先用明确指定的实验响应模型拟合，再保存为工程。滤镜库不直接导入这两种文件 |
| A7R V、其他机型、v6/v7/v8、零字节或截断文件 | 拒绝导入。不会因文件名相同或文件为空而执行复位 |

所有结果均为离线数据。`hardware_acceptance=pending`。历史格式的版本、模型和色彩准确性状态均未自动升级。项目文件中可能保留来源信息，分享前先在电脑上检查。仅把可信来源的文件放入本地工作目录。

## 1　解压并启动

下载后可用 macOS 的 `shasum -a 256 A7CR-2.80-Offline.zip` 或 Windows PowerShell 的 `Get-FileHash .\A7CR-2.80-Offline.zip -Algorithm SHA256` 对照上方校验值。解压后在含 `recipe_studio`、`tools` 和 `requirements-bin-studio.txt` 的目录运行下列命令。使用 64 位 Python 3.12。命令行建库、校验和混合仅用标准库。桌面界面与实验拟合需要安装项目依赖，首次安装依赖通常需要联网。

### macOS

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-bin-studio.txt
.venv/bin/python -m recipe_studio.library_gui
```

### Windows x64 · PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-bin-studio.txt
.\.venv\Scripts\python.exe -m recipe_studio.library_gui
```

无需激活环境、管理员权限或 USB 驱动。下文的 `python` 可换成上述对应平台的虚拟环境解释器。只使用命令行且未安装依赖时，直接使用 `python3.12` 或 `py -3.12`。本轮测试使用 macOS 上的 Python 3.12 和 Qt 离屏环境，Windows 实机与签名安装包未验收。

## 2　组合六个滤镜

![六槽滤镜库的合成示例，展示第 4 槽与第 6 槽交换后的编号](examples/sd280/preview.png)

1. 新建电脑上的独立工作目录，使用“新建示例工程”开始，或选择“添加来源并核对清单”。添加时会在文件旁新建同名附加 `.json` 的清单，例如 `base.a7crrecipe.json`。已存在的清单只核对，不会覆盖。
2. 第一份来源填满六行，作为底稿。继续添加其他来源，每行下拉框可独立选择来源编号、文件、槽号和短码。目标行号决定最终位置。示例工程是参考值，名称不同也可能具有相同颜色摘要。
3. 预览显示普通标签。标准标签跨槽时会按目标槽号和短码重新绘制普通、选中、紧凑、纵向四个视图。任一视图属于非标准图片时只允许同位保留，避免静默换图。标签图不代表实拍颜色。
4. “核对并另存工程”会重新读取底稿和选中来源，校验打开时的摘要、清单、有效参数和新工程。输出只能是未占用的 `.a7crrecipe` 文件。相同来源可以选多次，读源和写目标分离，因此能交换槽位。
5. 要核对输出，请把新工程再添加为来源，或用下文的 `index` 和 `diff`。清空选择只移除界面中的来源。原文件、已有清单都保留。

“复位 · 有基底”表示完整工程仍保留可恢复值。“复位 · 无基底”表示对应数据已不存在。“仅有效值”提示输入来自 BIN。零残差也可以是完整有效配方，与整套复位有区别。

## 3　编辑强度、曲线与拟合

用 `python -m recipe_studio` 打开编辑器。编辑器内的“六槽滤镜库”读取磁盘副本，当前编辑要先另存。修改槽名与短码后应用名称。可以导入已有完整合同 4 配方，或在工程内复制、交换槽位。

- 新输入的十进制百分数在转换为比例前保留十进制含义。输入后按回车或切换焦点。桌面输入框支持一位小数，更细的值由命令行设置。界面会提示与显示精度不同的实际值。
- `0%` 同时复位 Gamma、CC1、矩阵和残差。完整作者工程仍能恢复到 `100%`。BIN 中已经复位的槽没有此能力。旧工程直接打开和另存时保留原值，不会自动重算。若要更正旧百分比，请在副本上用下面的 `strength` 命令明确重新指定。
- 既有的 v9 文件导出保留历史数据格式，仅供离线比较。不要将它用于相机、原卡或恢复。新滤镜库的组合输出仅为工程。
- 需要试验 DCP/CUBE 时，使用自己已有的纯数据响应模型，或用合成模型验证程序。先选择完整基底。实验结果不证明机身效果、跨模式一致性或色彩精度。[模型字段与限制](../recipe_studio/EXPERIMENTAL-MODEL.zh-CN.md)

以下用合成输入测试拟合流程。相对路径均从解压根目录开始。实际 DCP 可使用随包 `bin_studio/examples/appearance-look-tone.dcp` 作流程样例。更换输入时请另选输出名。

```sh
python -m recipe_studio new --output base.a7crrecipe
python -m recipe_studio example-model --output synthetic.json
python -m recipe_studio fit-experimental base.a7crrecipe --slot 1 --source bin_studio/examples/identity.cube --model synthetic.json --max-candidates 40 --output fit.a7crrecipe
python -m recipe_studio strength fit.a7crrecipe --slot 1 --percent 66.8 --output soft.a7crrecipe
```

## 4　无需界面的最小例子

以下可单独运行。在解压根目录的干净副本中执行。先生成参考工程和带复位槽的对照工程。命令 `--take 2:5 muted.a7crrecipe` 把来源第 5 槽放到目标第 2 槽。其余目标自动保留底稿，重复指定同一目标会拒绝。

```sh
python -m recipe_studio new --output ref.a7crrecipe
python -m recipe_studio strength ref.a7crrecipe --slot 5 --percent 0 --output muted.a7crrecipe
python -m recipe_studio.library index ref.a7crrecipe
python -m recipe_studio.library index muted.a7crrecipe
python -m recipe_studio.library verify muted.a7crrecipe
python -m recipe_studio.library mix --base ref.a7crrecipe --take 2:5 muted.a7crrecipe --take 5:2 ref.a7crrecipe -o mixed.a7crrecipe
python -m recipe_studio.library index mixed.a7crrecipe
python -m recipe_studio.library diff ref.a7crrecipe mixed.a7crrecipe
```

预期第 2 槽显示 `RESET`，第 5 槽来自底稿第 2 槽。`diff` 应只列出目标 2、5。下表说明清单和比较结果的含义。

| 字段 | 如何解读 |
| --- | --- |
| `source_sha256`、`same_source` | 输入源文件字节。标题、元数据或作者基底也会影响它 |
| `effective_sha256`、`same_effective` | 六槽有效数据的整包摘要，包含标签。两份工程有效数据相同也可能保留不同基底 |
| `color_sha256` | 单槽有效原生配方和残差，不含名称与槽号。仅用于比较数据，不能证明视觉等价 |
| `baseline_sha256` | 该文件能提供的基底及其残差摘要，可识别 0% 时隐藏的配方差别。BIN 的基底最多只有已生效的值 |
| `gamma_sha256`、`cc1_sha256`、`matrix_sha256`、`residual_sha256` | 分别定位有效曲线、CC1、矩阵与残差变化 |
| `views_sha256`、`standard_labels` | 四视图各自的摘要，以及能否通过标准绘图规则逐字节复现 |
| `same_source=false` 且未列出变化槽 | 可能仅有标题、来源、报告或 JSON 排版变化。`diff` 只列出指定的槽位字段 |

## 5　常见问题与验收边界

- 清单不匹配或选择后来源改变时，先停止组合，保留旧文件和清单。在另一个本地目录核实新副本来源，确认后重新建库。清单摘要只能发现变化，不验证作者身份。
- 遇到同名输出、旧清单或不允许跨槽的图片，请另选未占用的工程名，或保留自定义图片在原位。目录需对当前用户可写。程序不会为了通过检查而覆盖已有清单。
- 验证命令返回零只说明本次数据处理成功。若使用桌面版失败，确认运行的是同一虚拟环境，且 `python -m pip show PySide6-Essentials` 能列出依赖。
- 审阅者可在解压目录安装 `pytest` 后执行 `python -m pytest -q tests`。用 `python -B research/sd-lut/2.80/test_trace_review.py -v` 运行独立的轨迹回归。完整历史记录未随包公开，合成测试不能代替原始数据。
- 2.70 已安装机身请勿换卡、换表、复位、重刷、开机取证、操作服务模式、反复通断电或重连 USB。不要用任何旧版本尝试救砖。只保留已有记录和原件，等待经验证的安排。
