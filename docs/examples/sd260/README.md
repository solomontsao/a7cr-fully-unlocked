# A7CR 六槽滤镜准备包 · 2.60

**请先在电脑上备好并检查新的 v8 revision 2 文件，等 2.60 配套固件发布后再考虑升级。** 本包仅供离线使用，不含 DAT。已发布的 `firmware-v2.53` 无法加载 v8，请保留原卡和当前可用的旧 BIN。

- [下载离线准备包](https://github.com/solomontsao/a7cr-fully-unlocked/raw/research/sd260-r2-runtime/docs/examples/sd260/A7CR-2.60-offline-kit.zip)
- [下载 BIN Studio 1.1.0-rc3](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/bin-studio-v1.1.0-rc3)
- [Mac / Windows 完整说明](https://github.com/solomontsao/a7cr-fully-unlocked/blob/research/sd260-r2-runtime/docs/FIRMWARE-2.60.zh-CN.md)
- [测试结果与未完成项](https://github.com/solomontsao/a7cr-fully-unlocked/blob/research/sd260-r2-runtime/docs/FIRMWARE-2.60-RUNTIME.zh-CN.md)

## 解压后按顺序操作

1. 启动 BIN Studio 1.1.0-rc3，选择「文件 → 打开项目」打开 `six-slot-r2.a7crproject`，再选「项目另存为」保存个人副本。Mac 和 Windows 使用同一项目。
2. 逐槽编辑，选择「v8 · 原生配方 + 24 图（离线）」，点「导出六槽 BIN」，保存到电脑上的新目录。不要点击「启用参数 21」，它会把项目转为 revision 3。普通 DCP/CUBE 转换会移除目标槽原生配方。
3. 在浏览器本地打开 `A7CR-2.60-check.html`，拖入最终导出的 BIN。应当显示 v8 revision 2。核对六槽名称、短码、原生配方、残差与四种标签图。只选 v8 不能保证修订号正确。
4. 保存好项目和导出文件。当前不操作 SD 卡、不连接相机。R2 文件只写参数 0。2.60 的实验运行策略在核对 Gamma 域、矩阵和 CC1 系数组后，才允许参数 21 使用同一份配方。实机模式映射和 ISP 锁存尚未验收。

**已安装撤回版本的机身请遵循[项目安全提示](https://github.com/solomontsao/a7cr-fully-unlocked#readme)。** 保持机身和卡的现状。这里的复位示例没有固件恢复功能。

## 可选的记录核对工具

新增的 `isp_observation.py` 仅供研究人员在电脑上比对已有的归一化记录，普通制表不需要 Python。请参阅[记录格式和限制](https://github.com/solomontsao/a7cr-fully-unlocked/blob/research/sd260-r2-runtime/docs/FIRMWARE-2.60-OBSERVATION.zh-CN.md)。它不读取相机，不处理 BIN 或 DAT，也不能从 CPU 复制日志推断 ISP 已生效。

## 两个对照文件

| 文件 | 预期内容 |
| --- | --- |
| `A7CR6.BIN` | 六槽均含同一份参数 0 演示配方。六套不同残差和 24 张标签图沿用原 2.53 随包资产，未经逐槽联合拟合 |
| `six-reset-r2.BIN` | 六个槽位整套强度均为 0%，六个原生记录和六套残差均已清零，名称和标签保留 |

本示例的「清除原生配方」会保留残差。需要完整复位时逐槽将整套强度降至 0%。恢复强度须用保留配方基底的项目。单独导入复位 BIN 得到的仍为空表，即使界面显示 100% 也无法还原。复位 BIN 只针对滤镜参数，不恢复原厂固件。

检查页在浏览器本地运行，无需联网和 Python。包内 `SHA256SUMS.txt` 可用来比较下载前后的文件。
