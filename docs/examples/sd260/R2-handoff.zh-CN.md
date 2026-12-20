# A7CR 2.60 R2 电脑端准备包与传输预算

本包供 Mac 和 Windows 电脑验证，**没有 DAT，也不对相机、实体卡或 USB 执行操作**。已经安装 2.70 的机身请保持原状，遵守[停用公告](https://github.com/solomontsao/a7cr-fully-unlocked#readme)，不要为测试开机或操作卡。

## 准备六槽 BIN

1. 备份电脑上已有的项目和 BIN。使用 [BIN Studio 1.1.0-rc3](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/bin-studio-v1.1.0-rc3) 打开 `six-slot-r2.a7crproject`，先另存个人副本。Mac 选择 Apple Silicon 的 DMG，Windows x64 选择便携 ZIP 或安装 EXE。只用这个工具制作文件无需安装相机驱动。
2. 核对六槽短码 X1D、5207、TEL、M9、NC、RN。编辑时选择同修订的原生槽位配方。导入裸配方会清空该槽残差，普通 DCP 或 CUBE 导入会移除该槽原生配方。**不要在编辑器中启用参数 21**，那会转成 revision 3。
3. 选“v8 · 原生配方 + 24 图（离线）”，导出六槽 BIN 到一个新文件夹。在本地浏览器中打开 `A7CR-2.60-check.html`，拖入刚导出的文件。必须显示 **v8 revision 2**。逐一检查六个短码、名称、原生配方、残差和 24 张标签。保留项目、导出文件和 SHA-256。
4. 默认工程原样导出应与包中 `A7CR6.BIN` 一致。六槽强度均为 0% 的结果应与 `six-reset-r2.BIN` 一致。这份文件只用于对照空配方，无法恢复机身。保留有配方基底的原工程。
5. 本次到电脑端验证为止。未来升级前请先重制并验证 BIN。候选 2.60 只接收 v8 revision 2。不能给 v6、v7 或 v8 revision 1、3 改名使用，也不能把 R2 配给已发布的 2.53。

编辑器的“参数 21”是写入文件的可选字段。报告中的 21 来自模拟的机身运行时输入，两者来源不同。RC3 新建工程或从旧文件重导可能得到其他修订，须以检查页识别的导出文件为准。

## 可选的独立记录核对

`isp_capture.py` 使用 Python 标准库。示例仅生成模拟数据，在电脑上新建一个空目录，将 `isp_capture.py` 与 `isp_budget.py` 一起复制到该目录并在此打开终端。下列命令会在当前目录写入三个示例文件，请与原始记录隔离。无需相机。测试环境为 Python 3.12。

### macOS 终端

```sh
python3 -I -B isp_capture.py --example manifest > plan.json
python3 -I -B isp_capture.py --example cpu > cpu.json
python3 -I -B isp_capture.py --example samples > samples.json
python3 -I -B isp_capture.py --manifest plan.json --cpu cpu.json --samples samples.json
```

### Windows PowerShell

```powershell
py -3.12 -I -B isp_capture.py --example manifest | Set-Content -Encoding ascii plan.json
py -3.12 -I -B isp_capture.py --example cpu | Set-Content -Encoding ascii cpu.json
py -3.12 -I -B isp_capture.py --example samples | Set-Content -Encoding ascii samples.json
py -3.12 -I -B isp_capture.py --manifest plan.json --cpu cpu.json --samples samples.json
```

正常示例显示 `consistent=true`、4 次传输、2 帧、通道 0 和 2、1 次复位、6,480 字节。硬件确认和回执复用始终为 false。输入错误时会返回非零退出码。该工具不会采集、补写、推导或认证外设回执。

实测资料须另存为 UTF-8 无 BOM，每份不超过 32 MiB。分别提供独立计划、CPU 请求及完成、实际消费时的活动 LUT 与复位记录。不要从两份日志的交集生成计划。旧版 `isp_observation.py` 仍可核对历史单文件记录，其输入不能直接用于三文件比较。包中的 `SHA256SUMS.txt` 给出其余八个文件的校验值。

## 用预算工具比较不同丢失率

如果刚生成了示例文件，请留在同一目录运行下面的命令，确认 `plan.json`、`cpu.json`、`samples.json` 与两个 Python 脚本放在一起。若只运行前三条演示命令，在解压后含 `isp_budget.py` 的目录直接执行即可。Python 3.12 即可，不用联网、安装依赖或连接相机。下面每条命令都只输出一行 JSON。前三条不需要示例文件，第四条沿用上一步生成的三份文件。

### macOS 终端

```sh
python3 -I -B -S isp_budget.py --demo
python3 -I -B -S isp_budget.py --demo --losses 25
python3 -I -B -S isp_budget.py --demo --losses 26
python3 -I -B -S isp_budget.py --manifest plan.json --cpu cpu.json --samples samples.json
```

### Windows PowerShell

```powershell
py -3.12 -I -B -S isp_budget.py --demo
py -3.12 -I -B -S isp_budget.py --demo --losses 25
py -3.12 -I -B -S isp_budget.py --demo --losses 26
py -3.12 -I -B -S isp_budget.py --manifest plan.json --cpu cpu.json --samples samples.json
```

`--demo` 对应六个独立槽位，每槽四个通道首发，最后一个通道再用 13 次。每次使用收发 52 字节，每次全传写入并回读各 1,620 字节。`--losses` 指原本可以保留、实际须重发的次数，允许 0 到 78。实际机身接口和每个方向的传输代价尚未确认。

| 假设 | 全传数 | 有效载荷合计 | 与 165,240 字节逐次刷新相比 |
| --- | ---: | ---: | --- |
| 全部保留 | 24 | 83,064 | 少 82,176 |
| 失效 25 次 | 49 | 164,064 | 少 1,176 |
| 失效 26 次 | 50 | 167,304 | 多 2,064 |
| 全部失效 | 102 | 335,784 | 多 170,544 |

三文件模式先做完整核验，再按通道对比最近一次的复位代次、发布代次与全部预期字节。上面的四次传输示例没有可保留项，预期合计 13,168 字节。它与六槽演示是两个不同输入。无法从日志确定固件是否支持保留，也不能据此判断当前帧已被 ISP 采用。

- 先看 `ok` 和退出码。0 表示完成，1 表示输入记录或预算不成立，2 表示参数错误。记录不一致时保留原始文件，先检查计划的范围、复位、序号、时间顺序、通道和字节内容。不要删掉不匹配的行。
- `baseline_bytes` 是逐次刷新写入量。`modeled_total_bytes` 合计写、回读和收发。`saves_bytes` 只表示按字节等权时是否严格省量，`max_losses_for_savings` 为 null 表示即使不发生丢失也不省。
- **任何结果都不允许跳过实际刷新。** `skip_authorized` 始终为 false。工具不写入 BIN，也不改变相机设置。若缺少模块，请重新完整解压，确认两个 Python 文件在同一目录。

## 核验文件

回到解压后含 `SHA256SUMS.txt` 的原始目录。macOS 可运行 `shasum -a 256 -c SHA256SUMS.txt`。Windows PowerShell 可运行以下命令。全部通过会显示八个文件名。校验清单只用于检查内容一致性。

```powershell
Get-Content .\SHA256SUMS.txt | ForEach-Object {
    $digest, $file = $_ -split '  ', 2
    $item = Get-FileHash -Algorithm SHA256 -LiteralPath $file -ErrorAction Stop
    if ($item.Hash -ne $digest) { throw "Hash mismatch $file" }
    Write-Output $file
}
```

[版本配套和研究边界](https://github.com/solomontsao/a7cr-fully-unlocked/blob/research/sd260-r2-runtime/docs/FIRMWARE-2.60-HANDOFF.zh-CN.md) · [BIN Studio 操作细节](https://github.com/solomontsao/a7cr-fully-unlocked/blob/research/sd260-r2-runtime/docs/FIRMWARE-2.60.zh-CN.md)
