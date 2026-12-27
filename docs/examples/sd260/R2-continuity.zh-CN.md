# A7CR 2.60 · 六槽 R2 电脑工具

**仅在电脑使用。当前没有可安装的 2.60 DAT。** 本包不操作相机、USB 或 SD 卡。已经安装 2.70 的用户请遵守[停用公告](https://github.com/solomontsao/a7cr-fully-unlocked#readme)，保持机身和卡的原状，不开机、不换卡、不重刷。

## 先确认对应关系

| 项目 | 本次适用范围 |
| --- | --- |
| 目标固件 | A7CR 2.60 研究版，仅接受 v8 revision 2，简称 R2 |
| 成品格式 | 191,452 字节，六槽，24 张内嵌图片 |
| 制作工具 | [BIN Studio 1.1.0-rc3](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/bin-studio-v1.1.0-rc3)，从随包 R2 工程另存 |
| 旧版文件 | v6、v7、v8 revision 1 与 revision 3 均拒绝。改名不能转换格式 |
| 2.53 历史发布版 | 使用 v6 / v7，不能读取本包 R2 |
| 参数 21 | 工程保持参数 0 配方。不要开启制作器的参数 21 选项，否则会生成 revision 3。实验中的运行参数 21 由回放环境提供 |

请在未来升级 2.60 **之前**重新制作并核对 BIN，保存个人工程和摘要。现阶段文件只留在电脑上。包中的空配方不能修复或恢复机身。

## 制作与目视核对

1. 解压到新的本地文件夹。Mac 选 Apple Silicon DMG，Windows x64 选便携 ZIP 或安装 EXE。只制作 BIN 无需相机驱动。这个 ZIP 增加了核验工具和实验数据，没有另发制作器。
2. 在 BIN Studio 打开 `six-slot-r2.a7crproject`，先另存副本。依次核对 X1D、5207、TEL、M9、NC、RN 的长名、短码、强度、原生配方和残差。原样导出时应与随包 `A7CR6.BIN` 完全相同。
3. 只向新目录导出“v8 · 原生配方 + 24 图（离线）”。浏览器离线打开 `A7CR-2.60-check.html`，拖入导出文件，确认显示 **v8 revision 2**。逐槽目视核对普通、选中、紧凑和竖向图。图像归属检查无法识别图片里实际写的字。
4. 导入普通 DCP / CUBE 会移除该槽原生配方，导入裸原生配方会清除该槽残差。新建工程和导入后都要复核版本与槽位模式。[制作器限制](https://github.com/solomontsao/a7cr-fully-unlocked/blob/research/sd260-r2-runtime/docs/BIN-STUDIO-LIMITATIONS.zh-CN.md)中的原生联合拟合限制仍然适用。
5. 如需测试全空对照，在另一个副本中把六槽强度都设为 0%，导出后与 `six-reset-r2.BIN` 比较。两个随包 BIN 切勿覆盖。

## 逐项比对与传输复算

仅用浏览器可以核对图片和查看 `A7CR-2.60-traffic.html`。以下命令另需 Python 3.12，全部使用标准库。打开终端或 PowerShell，进入解压后包含 `R2-review.pyz` 的目录。先用样例验证。

### macOS

```sh
shasum -a 256 -c SHA256SUMS.txt
python3 -I -B -S -X utf8 R2-review.pyz check A7CR6.BIN --expect pair
python3 -I -B -S -X utf8 R2-review.pyz check six-reset-r2.BIN --expect empty --compare A7CR6.BIN
python3 -I -B -S -X utf8 R2-review.pyz traffic
```

### Windows x64 PowerShell

```powershell
Get-Content -LiteralPath .\SHA256SUMS.txt | ForEach-Object {
    $expected, $name = $_ -split '  ', 2
    if ((Get-FileHash -LiteralPath $name -Algorithm SHA256 -ErrorAction Stop).Hash -ne $expected) { throw $name }
    Write-Output "OK  $name"
}
py -3.12 -I -B -S -X utf8 .\R2-review.pyz check .\A7CR6.BIN --expect pair
py -3.12 -I -B -S -X utf8 .\R2-review.pyz check .\six-reset-r2.BIN --expect empty --compare .\A7CR6.BIN
py -3.12 -I -B -S -X utf8 .\R2-review.pyz traffic
```

### 换成个人工程

在第二条核验命令中把 `six-reset-r2.BIN` 换成个人文件的带引号路径，按用途把 `empty` 换成 `valid`、`native` 或 `pair`。保留 `--compare A7CR6.BIN` 可以显示相对随包文件的变化。添加 `--json` 获取各槽的完整 SHA-256。

| 条件 | 通过的含义 |
| --- | --- |
| `valid` | 结构、校验和、修订、六槽与 24 张图符合契约，允许混合模式 |
| `native` | 六槽均含原生配方 |
| `pair` | 六槽均含原生配方和非零残差 |
| `empty` | 六槽均无原生配方且残差全零 |

返回 0 代表选定条件通过，1 代表读取或核验失败，2 代表命令参数有误。`changed` 中列出的字段是相对基准的变化。Gamma、CC1、矩阵、基准信息、残差与四图分别比较。行尾填充和完全透明像素的 RGB 变化单列于 `nonvisual_only`。短码已变而可见像素未变时，`inspect_unchanged_views` 会列出需要人工确认的图。即使四图都改变，也请核对实际字形。

`traffic` 复算随包固定文件的六槽记录，与个人 BIN 无关。17 次与 4 次完整写入相差 4.25 倍。计入服务与读回后，稳定保留共 55,680 B，逐次全传 165,240 B，连续丢失 168,552 B。接收服务由软件模拟，不能从这里得出真机带宽、帧率、ISP 完成或复位结论。

如果校验文件摘要不符，请停止使用这份解压目录。若版本不符，重新打开 R2 工程副本导出。若 `valid` 通过但 `pair` 未通过，按输出检查缺少配方或残差的槽。请保留导出的文件、工程副本和核验 JSON，以便后续复核。

[完整技术说明与验收边界](https://github.com/solomontsao/a7cr-fully-unlocked/blob/research/sd260-r2-runtime/docs/FIRMWARE-2.60-CONTINUITY.zh-CN.md) · [验证归档](https://github.com/solomontsao/a7cr-fully-unlocked/tree/research/sd260-r2-runtime/docs/validation/sd260-continuity)
