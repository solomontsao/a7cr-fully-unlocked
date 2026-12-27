# A7CR 2.60 · 桌面成品包核验

本页供维护人员复测打包后的工具。日常制作请先解压工具包，打开 `Start-R2.html`，或直接阅读[制作与复核指南](prepare.zh-CN.md)。版本 2.60 只接受 v8 revision 2。本轮仅测试电脑文件，未提供可安装的 DAT，2.70 仍停用。

## 运行条件

从仓库根目录运行。测试只用 Python 标准库、Windows 自带的 PowerShell 或已安装的 PowerShell 7。无需相机、驱动、SD 卡和网络。请把 ZIP、代码和临时目录留在本机固定磁盘。

[Python 回归](../../../tests/test_sd260_firstframe_portable.py)读取 `docs/examples/sd260/A7CR-2.60-R2-firstframe.zip`，也可以用 `--kit` 指定同版 ZIP 的本地副本。它在独立临时目录运行包内的 `prepare-r2.pyz` 和 `R2-review.pyz`。测试进程不导入工作区的配方解析器，也不修改原 ZIP。

### macOS

```sh
python3.12 -I -B -S -X utf8 tests/test_sd260_firstframe_portable.py -v
```

### Windows

```powershell
$kit = '.\docs\examples\sd260\A7CR-2.60-R2-firstframe.zip'
py -3.12 -I -B -S -X utf8 .\tests\test_sd260_firstframe_portable.py --kit $kit -v
if ($LASTEXITCODE -ne 0) { throw 'Python checks failed' }
pwsh -NoProfile -NonInteractive -File .\scripts\check_sd260_powershell.ps1 -Kit $kit
if ($LASTEXITCODE -ne 0) { throw 'PowerShell checks failed' }
```

仅装有 Windows PowerShell 5.1 时将 `pwsh` 换成 `powershell.exe`。若机器上只有 Python 3.12 的 `python.exe`，可将第一条 Python 命令的 `py -3.12` 换成 `python`。[PowerShell 脚本](../../../scripts/check_sd260_powershell.ps1)会先检测 `py -3.12`，再检测 `python.exe` 是否为 3.12。脚本可以与 ZIP 一起复制到临时目录运行。运行时需要 `-Kit`，支持绝对路径和相对路径。

## 判定依据

两套回归都检查 ZIP 内的固定成员、`SHA256SUMS.txt`、两个程序和三份输入样本的已知摘要。完整资料与仓库是否逐字节一致，另由[打包校验](../../../scripts/verify_sd_260_firstframe.py)核对。更换程序版本后，应先复核新版本的实际行为，再更新测试中绑定的摘要。

| 成品目录 | 制作输入 | 预期结果 |
| --- | --- | --- |
| `set-01` | 随包工程 | 与原始 `A7CR6.BIN` 逐字节一致 |
| `set-02` | 将第 3 槽配方和残差导入第 5 槽，强度 75% | 第 5 槽仍显示 NC，只有它的残差发生改变 |
| `set-reset` | 从 `set-01` 全部清零 | 与 `six-reset-r2.BIN` 一致，六槽基底保留在工程中 |
| `set-restored` | 从 `set-reset` 恢复基底 | 与 `set-01` 一致 |

四个目录各执行一次制作和一次独立复核。每份 BIN 应为 191,452 字节，完整摘要见[指南](prepare.zh-CN.md)。示例的六套原生配方相同，所以示例换槽只能证明残差转移与标签保留。使用不同原生参数的独立对照见[配对记录](pairing.zh-CN.md)。

Python 回归还核对以下情况。

- 在执行程序前检查压缩包。缺少指南、摘要清单过期、制作程序与复核程序互换时均须拒绝，不能向测试目录写入任何成员。
- 从字节布局直接读取六槽记录、残差、标签和图像，按有符号数独立重算缩放后的每个系数。遇到恰好半个单位时取偶数。六槽反向换位并混合零强度、舍入边界、六位小数和完整强度，检查仅第 2 槽被报告为舍入归零，第 4 槽明确清零。
- 两份不同工程清零后会产生相同的空 BIN。逐一互换第 5 槽文件、工程或报告，复核都应拒绝。单独复制完好的清零工程和制作程序后，仍可恢复第 5 槽至 75%，或重建所有基底至 100%。
- 系统元数据须明确列为未核验。复核遇到额外 BIN、制作时对同一槽重复指定 `--slot` 或 `--strength`、混用整套操作和单槽参数、过高小数精度或整套意外量化归零时应报错。原始输入与拒绝前已有的成品保持不变。

PowerShell 另用 .NET 独立重算第 5 槽的全部 1,215 个系数。它还应拒绝重用输出目录、强度越界、混用复核与制作参数，以及第 5 槽文件与工程错配。成功时输出 JSON，预期为 `passed=true`、`commands=12`、`rejected=4`，并包含实际启动器、ZIP 和各成品摘要。脚本自身失败时退出码非零。所有改动仅发生在脚本新建的临时目录内。
