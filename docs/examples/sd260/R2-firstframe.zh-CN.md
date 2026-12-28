# A7CR 2.60 六槽滤镜离线工具包

**先在电脑上制作并核对新文件。2.60 只接受 v8 revision 2。** 这里的版本号表示制作目标，包内没有 DAT。请勿安装已撤下的文件。请保留机身和卡片现状，不要把本包复制到卡上或用它进行更新、回退、清卡或修复机身。

## 三步复现六槽示例

1. 把整个 ZIP 解压到新的本机文件夹。建议保留原 ZIP 和原工程。在 Windows 上先选“全部提取”。确认可同时看到 `Start-R2.html`、`prepare-r2.pyz` 和 `input` 文件夹。
2. 双击 [Start-R2.html](Start-R2.html)，先选择系统和原始示例，按页上提示复制命令。在此文件夹打开终端或 PowerShell。使用本机 Python 3.12 和标准库，无需安装驱动或第三方包。页面只显示命令，程序在终端运行。
3. 按 [六槽制作与复核指南](../../validation/sd260-firstframe/prepare.zh-CN.md) 复核 `set-01`，再尝试换槽、清零和恢复。每次制作都使用新目录。下面两组命令只需选适合本机的一组。

### macOS

```sh
python3.12 -I -B -S -X utf8 prepare-r2.pyz --project input/six-slot-r2.a7crproject --output set-01
python3.12 -I -B -S -X utf8 prepare-r2.pyz --verify set-01
python3.12 -I -B -S -X utf8 R2-review.pyz check set-01/A7CR6.BIN --compare input/A7CR6.BIN --expect pair
```

### Windows PowerShell

```powershell
py -3.12 -I -B -S -X utf8 .\prepare-r2.pyz --project .\input\six-slot-r2.a7crproject --output set-01
py -3.12 -I -B -S -X utf8 .\prepare-r2.pyz --verify set-01
py -3.12 -I -B -S -X utf8 .\R2-review.pyz check .\set-01\A7CR6.BIN --compare .\input\A7CR6.BIN --expect pair
```

## 核对结果

| 示例 | 预期 |
|---|---|
| 原样制作 `set-01` | 与 `input/A7CR6.BIN` 完全一致，SHA-256 为 `c5588630336ee2585cd1d33421581933f1f42084a88626edae27d2956a8176f3` |
| 换槽 `set-02` | 第 3 槽的配方导入第 5 槽，强度 75%，第 5 槽原有名称和标签图片保留。摘要为 `2e61d877841510a21856e12ad9cb864beee3f2bfeda1133e52fdc3e128d2600c` |
| 清零 `set-reset` | 与 `input/six-reset-r2.BIN` 完全一致，六槽均无自定义配方输出。把它留在电脑上 |
| 恢复 `set-restored` | 从清零工程恢复到满强度，随包示例可还原 `set-01` 的完整 BIN。自定义工程原来低于满强度时，请另存并使用原始工程 |

前两条 `prepare-r2.pyz` 命令的 JSON 输出应包含 `checks_passed=true`、`format_version=8`、`native_contract=2`、`views=24`、`camera_io=false`、`install_authorized=false`。第三条 `R2-review.pyz check` 输出中文摘要。在 `set-01` 示例中，六个槽的比较结果都应为“相同”。若在这条命令末尾加 `--json`，请确认 `ok=true`、`installable=false`。

BIN 大小固定为 191,452 字节。`--expect pair` 要求六个槽均为原生配方加残差 LUT。`--compare` 列出差异，比较时还应核对上表中的完整摘要。请用 `--verify` 再核对工程、槽封装、成品和记录的对应关系。`active_mask` 只表示启用情况，极低强度可能量化到零，请留意逐槽提示。

## 如何换用自己的配方

本包读取已具备六套原生基底的 R2 工程和完整单槽封装。不能直接把旧 BIN 改名、把旧工程改版本号，或把单个 DCP／CUBE 当作完整的 Gamma、CC1、矩阵和残差表。`--slot` 保留目标槽的名称和图像，需自行确认图文与创作意图一致。保留 `Project.a7crproject` 与 `Slots` 以便继续修改。独立 BIN 不能还原舍入前的数值。

发生报错时先看退出信息并保留原工程。不要复用中途中断的目录。若只有 BIN，可打开 [文件检查页](../../tools/A7CR-2.60-check.html) 进行只读检查。也可以在 macOS 运行 `python3.12 -I -B -S -X utf8 R2-review.pyz check "文件名"`，在 Windows 运行 `py -3.12 -I -B -S -X utf8 .\R2-review.pyz check "文件名"`，把引号内的文字替换为 BIN 路径。`SHA256SUMS.txt` 记录本包各文件摘要，可检查意外变化。

## 研究进展

打开[证据与传输成本](evidence.html)查看冷启动时序和不同条件下的数据量。进度消息代表受控实验里看到第一代软件数据。机内通信、真实视频时序、独立 ISP 完成与复位以及阻塞调用退出仍需验证。启动故障的共性风险尚未排除。工具不会启动相机或访问 USB。
