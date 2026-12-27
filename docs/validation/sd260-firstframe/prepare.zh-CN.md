# 2.60 六槽制作与复核指南

用 `prepare-r2.pyz` 在电脑上制作 **v8 revision 2** 的 `A7CR6.BIN`。可以从随包工程开始，按槽导入含原生配方与残差的完整封装，调整强度，或制作六槽清零版本。原工程、名称、短码和 24 张图都会保留。建议先按下方示例复现一次，再用自己的封装改槽。

只需 Python 3.12 标准库。全程离线，无需安装驱动或连接相机。请把压缩包解到电脑本地磁盘，在含 `prepare-r2.pyz` 和 `input` 的目录打开终端。不要在 SD 卡、网络共享、同步占位目录或外接卷中工作。每次输出都用**新的目录名**，上级目录须已存在。下列命令只在本机生成和复核文件。这里没有可安装的 DAT，也没有验证机内加载、画面或恢复。

## macOS 终端

先复现示例，再换槽。第二条制作命令演示把第 3 槽的配方和残差导入第 5 槽，按基底取 75%。第 5 槽仍显示原来的 `NC`，请把槽号和自己使用的配方一起记录。

```sh
python3.12 -I -B -S -X utf8 prepare-r2.pyz --project input/six-slot-r2.a7crproject --output set-01
python3.12 -I -B -S -X utf8 prepare-r2.pyz --verify set-01
python3.12 -I -B -S -X utf8 prepare-r2.pyz --project set-01/Project.a7crproject --slot "5=set-01/Slots/slot-03.json" --strength 5=75 --output set-02
python3.12 -I -B -S -X utf8 prepare-r2.pyz --verify set-02
```

用原始工程制作清零文件，再单独从清零工程恢复六个基底。

```sh
python3.12 -I -B -S -X utf8 prepare-r2.pyz --project set-01/Project.a7crproject --reset-all --output set-reset
python3.12 -I -B -S -X utf8 prepare-r2.pyz --verify set-reset
python3.12 -I -B -S -X utf8 prepare-r2.pyz --project set-reset/Project.a7crproject --full-strength --output set-restored
python3.12 -I -B -S -X utf8 prepare-r2.pyz --verify set-restored
```

## Windows PowerShell

使用 Python 3.12 的 `py` 启动器。如果只装了对应版本的 `python.exe`，可将 `py -3.12` 替换为 `python`。下面与 macOS 使用相同的输入和槽号。

```powershell
py -3.12 -I -B -S -X utf8 .\prepare-r2.pyz --project .\input\six-slot-r2.a7crproject --output set-01
py -3.12 -I -B -S -X utf8 .\prepare-r2.pyz --verify set-01
py -3.12 -I -B -S -X utf8 .\prepare-r2.pyz --project .\set-01\Project.a7crproject --slot "5=.\set-01\Slots\slot-03.json" --strength 5=75 --output set-02
py -3.12 -I -B -S -X utf8 .\prepare-r2.pyz --verify set-02
py -3.12 -I -B -S -X utf8 .\prepare-r2.pyz --project .\set-01\Project.a7crproject --reset-all --output set-reset
py -3.12 -I -B -S -X utf8 .\prepare-r2.pyz --verify set-reset
py -3.12 -I -B -S -X utf8 .\prepare-r2.pyz --project .\set-reset\Project.a7crproject --full-strength --output set-restored
py -3.12 -I -B -S -X utf8 .\prepare-r2.pyz --verify set-restored
```

## 选择输入和强度

| 操作 | 参数 | 行为 |
| --- | --- | --- |
| 复现工程 | `--project 文件 --output 新目录` | 要求完整的 `a7cr-bin-studio-project/3` 工程、v8 revision 2、六槽基底与四种视图。旧版项目、R1、R3 和单独的 BIN 都不接受。 |
| 导入单槽 | `--slot "5=本地文件.json"` | 外层为 Studio 的 `a7cr-bin-studio-native-slot/1`，内层须为 `a7cr-native-recipe/2`。同时替换 Gamma、CC1、矩阵和残差的基底，沿用封装的强度。 |
| 调整强度 | `--strength 5=75` | 0 至 100 的百分数，最多六位小数，不带百分号。和导入同槽时覆盖封装强度。不同槽可重复传参，同类操作不能给同一槽指定两个值。 |
| 清零或单槽恢复 | `--strength 5=0` 或 `--strength 5=100` | 取 0 时移除该槽的活动原生记录并清零残差，取 100 时恢复其完整基底。 |
| 全部清零 | `--reset-all` | 六槽活动原生记录为空，残差全零，`active_mask=0` 且 `full_reset=true`。工程保留六套可恢复输入。 |
| 全部恢复到基底 | `--full-strength` | 按当前工程中保存的六套基底重建 100% 版本。若此前某槽设为 75%，要恢复到原来的 75%，请使用当时的工程或再指定该槽强度。 |
| 独立复核 | `--verify 目录` | 只读检查整个成品目录，不与制作参数混用。 |

`--reset-all` 和 `--full-strength` 各自单独使用，不能与单槽操作混用。要只启用清零工程的第 5 槽，用该工程配合 `--strength 5=100` 另存到新目录。保留导入前的工程，便于撤销整套配方替换。

槽封装必须带有载荷摘要、原生配方、`strength` 和显式的 `residual_table_base64`。残差解码后必须是合法的 1,215 字节色表，允许完整零表。裸配方 JSON、缺失或截短的残差、额外字段和摘要不符均拒绝。每份成品的 `Slots` 目录提供可再次导入的封装。此入口没有 DCP 或 CUBE 转换功能，也没有进行原生联合拟合或像素标定。

## 核对结果

`checks_passed=true` 表示文件检查通过。还要看 `warnings` 和 `changed_from_basis_slots`。`active_mask` 表示哪些原生记录存在，无法据此判断色彩改变量。`native_only_slots` 指有原生记录、残差全零的槽，其中可能有真正的原生参数调整。`empty_authored_slots` 指有记录，但相对制作时声明的基准没有原生差值且残差全零的槽。

**小强度会发生整数舍入。** 工具始终从完整基底计算，按最近整数取值，正好位于中点时取偶数。随包六个原生配方相对声明基准都没有数值差异，示例差异来自残差。在 0.5% 下，六槽残差都舍入为零。此时即使 `active_mask=63`，文件也没有相对基准的色彩改动。工具会拒绝生成这种整套文件。若仅部分槽归零，会在 `rounded_to_zero_slots` 和 `warnings` 列出槽号。可以调高强度，或用 `--reset-all` 明确生成清零文件。基准是制作数据，不能据此判定机内当前色彩或视觉效果。

按上面示例运行时，`A7CR6.BIN` 应为 191,452 字节。可将终端中的 `sha256` 与下表比较。

| 输出目录 | 预期 SHA-256 |
| --- | --- |
| `set-01`、`set-restored` | `c5588630336ee2585cd1d33421581933f1f42084a88626edae27d2956a8176f3` |
| `set-02` | `2e61d877841510a21856e12ad9cb864beee3f2bfeda1133e52fdc3e128d2600c` |
| `set-reset` | `30d3fadefcf063246b20c22e618e0f7fbc74ddef81a87113f2c685baaca0328e` |

每个成品目录都含 `Project.a7crproject`、`A7CR6.BIN`、`Slots/slot-01.json` 至 `slot-06.json` 以及最后写入的 `verification.json`。工程和槽封装保存基底与强度，可离开原始来源继续编辑。单独的 BIN 只包含生效数值，不能恢复被舍入的输入。

制作时重新读取工程、逐槽比较，并从磁盘上的工程再次生成 BIN 与成品逐字节比较。`inspect_bin` 和 `continuity_review.review` 校验格式、槽状态与 24 张内嵌标签，二者共用底层解析库。记录包含各阶段和图片的摘要。工具比较原图字节，不识别图中文字，也不会把导入配方的名称写到原有图上。摘要只能协助发现文件改动，无法证明来源。

`--verify` 会重算记录，拒绝文件缺失、损坏、错配、链接及额外文件，包括其它 BIN。只在只读复核时允许成品根目录和 `Slots` 中名为 `.DS_Store`、`Thumbs.db`、`desktop.ini` 的普通文件，并将它们列在 `unverified_metadata`。这些文件的内容没有纳入核验。若遇到写入中断、记录缺失或退出码非零，请保留原工程，改用全新的本机目录重新制作，复核通过前不要使用残留文件。

## 从仓库运行与测试

在仓库根目录，可将上面命令中的 `prepare-r2.pyz` 换为 `scripts/prepare_sd_260_r2.py`，随包示例换为 `docs/examples/sd260/six-slot-r2.a7crproject`。离线回归覆盖原样复现、四阶段替换、零强度基底保留、部分和全部量化归零、清零恢复、错误契约和损坏文件等。

```sh
python3.12 -B -S -X utf8 -m unittest -v tests.test_sd260_firstframe_prepare
```

```powershell
py -3.12 -B -S -X utf8 -m unittest -v tests.test_sd260_firstframe_prepare
```
