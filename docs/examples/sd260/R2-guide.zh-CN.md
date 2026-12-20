# A7CR 2.60 R2 电脑端准备包

本包供 Mac 和 Windows 电脑验证，**没有 DAT，也不对相机、实体卡或 USB 执行操作**。已经安装 2.70 的机身请保持原状，遵守[停用公告](https://github.com/solomontsao/a7cr-fully-unlocked#readme)，不要为测试开机或操作卡。

## 准备六槽 BIN

1. 备份电脑上已有的项目和 BIN。使用 [BIN Studio 1.1.0-rc3](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/bin-studio-v1.1.0-rc3) 打开 `six-slot-r2.a7crproject`，先另存个人副本。Mac 选择 Apple Silicon 的 DMG，Windows x64 选择便携 ZIP 或安装 EXE。只用这个工具制作文件无需安装相机驱动。
2. 核对六槽短码 X1D、5207、TEL、M9、NC、RN。编辑时选择同修订的原生槽位配方。导入裸配方会清空该槽残差，普通 DCP 或 CUBE 导入会移除该槽原生配方。**不要在编辑器中启用参数 21**，那会转成 revision 3。
3. 选“v8 · 原生配方 + 24 图（离线）”，导出六槽 BIN 到一个新文件夹。在本地浏览器中打开 `A7CR-2.60-check.html`，拖入刚导出的文件。必须显示 **v8 revision 2**。逐一检查六个短码、名称、原生配方、残差和 24 张标签。保留项目、导出文件和 SHA-256。
4. 默认工程原样导出应与包中 `A7CR6.BIN` 一致。六槽强度均为 0% 的结果应与 `six-reset-r2.BIN` 一致。这份文件只用于对照空配方，无法恢复机身。保留有配方基底的原工程。
5. 本次到电脑端验证为止。未来升级前请先重制并验证 BIN。候选 2.60 只接收 v8 revision 2。不能给 v6、v7 或 v8 revision 1、3 改名使用，也不能把 R2 配给已发布的 2.53。

## 可选的独立记录核对

`isp_capture.py` 使用 Python 标准库。示例仅生成模拟数据，在电脑上新建一个空目录，将脚本放入该目录并在此打开终端。下列命令会在当前目录写入三个示例文件，请与原始记录隔离。无需相机。测试环境为 Python 3.12。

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

实测资料须另存为 UTF-8 无 BOM，每份不超过 32 MiB。分别提供独立计划、CPU 请求及完成、实际消费时的活动 LUT 与复位记录。不要从两份日志的交集生成计划。旧版 `isp_observation.py` 仍可核对历史单文件记录，其输入不能直接用于三文件比较。包中的 `SHA256SUMS.txt` 给出其余七个文件的校验值。

[版本配套和研究边界](https://github.com/solomontsao/a7cr-fully-unlocked/blob/research/sd260-r2-runtime/docs/FIRMWARE-2.60-STREAM.zh-CN.md) · [BIN Studio 操作细节](https://github.com/solomontsao/a7cr-fully-unlocked/blob/research/sd260-r2-runtime/docs/FIRMWARE-2.60.zh-CN.md)
