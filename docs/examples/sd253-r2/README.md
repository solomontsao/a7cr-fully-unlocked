# A7CR 六槽滤镜准备包 · 2.53-R2

**请先在电脑上备好并检查新的 v8 revision 2 文件，等配套固件发布后再考虑升级。** 本包仅供离线使用，不含 DAT。已发布的 `firmware-v2.53` 无法加载 v8，请保留原卡和当前可用的旧 BIN。

- [下载离线准备包](https://github.com/solomontsao/a7cr-fully-unlocked/raw/main/docs/examples/sd253-r2/A7CR-2.53-R2-offline-kit.zip)
- [下载 BIN Studio 1.1.0-rc3](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/bin-studio-v1.1.0-rc3)
- [Mac / Windows 完整说明](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/FIRMWARE-2.53-R2.zh-CN.md)
- [测试结果与未完成项](https://github.com/solomontsao/a7cr-fully-unlocked/blob/main/docs/validation/sd253-r2/README.md)

## 解压后按顺序操作

1. 启动 BIN Studio 1.1.0-rc3，选择「文件 → 打开项目」打开 `six-slot-r2.a7crproject`，再选「项目另存为」保存个人副本。Mac 和 Windows 使用同一项目。
2. 逐槽编辑，选择「v8 · 原生配方 + 24 图（离线）」，点「导出六槽 BIN」，保存到电脑上的新目录。不要点击「启用参数 21」，它会把项目转为 revision 3。普通 DCP/CUBE 转换会移除目标槽原生配方。
3. 在浏览器本地打开 `A7CR-2.53-R2-check.html`，拖入最终导出的 BIN。应当显示 v8 revision 2。核对六槽名称、短码、原生配方、残差与四种标签图。只选 v8 不能保证修订号正确。
4. 保存好项目和导出文件。当前不操作 SD 卡、不连接相机。机内颜色参数为 21 时，R2 在离线回放中会整套恢复为原生。这不是参数 21 的自定义效果验收。

## 两个对照文件

| 文件 | 预期内容 |
| --- | --- |
| `A7CR6.BIN` | 六槽均含同一份参数 0 演示配方。六套不同残差和 24 张标签图沿用原 2.53 随包资产，未经逐槽联合拟合 |
| `six-reset-r2.BIN` | 六个槽位整套强度均为 0%，六个原生记录和六套残差均已清零，名称和标签保留 |

本示例的「清除原生配方」会保留残差。需要完整复位时逐槽将整套强度降至 0%。恢复强度须用保存过基底的项目。复位 BIN 只针对滤镜参数，不恢复原厂固件。

检查页在浏览器本地运行，无需联网和 Python。包内 `SHA256SUMS.txt` 可用来比较下载前后的文件。
