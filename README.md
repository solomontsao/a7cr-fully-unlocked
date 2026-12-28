# A7CR Fully Unlocked

Sony ILCE-7CR 的桌面工具、版本说明与离线研究记录。

[查看保留的发布](https://github.com/solomontsao/a7cr-fully-unlocked/releases) · [Mac / Windows 通用提示词](docs/AI-AGENT-PROMPT.zh-CN.md) · [本地构建和验收](docs/LOCAL-RELEASE.zh-CN.md)

> [!CAUTION]
> **请勿安装或转发已撤下的文件。** 如果机身出现异常，请保持机身和存储卡现状，保留已有记录并联系售后。请勿用其他版本尝试降级、重刷或恢复。

## 版本与用途

| 目的 | 适用版本 | 资料 |
| --- | --- | --- |
| 为现有 SD 滤镜配置制作文件 | 2.53 对应 v6 / v7 | [BIN Studio 1.1.0-rc3](docs/BIN-STUDIO.zh-CN.md) · [版本说明](docs/FIRMWARE-2.53-SD.zh-CN.md) |
| 在电脑上核对新版样例 | 2.60 仅用 v8 revision 2 | [准备说明](docs/FIRMWARE-2.60.zh-CN.md) · [离线测试记录](docs/validation/sd260/README.md) · [本轮集成进展](docs/FIRMWARE-2.60-PROGRESS.zh-CN.md) |
| 调整参考图、生成色卡和分析 CSV 测量 | Display Studio 桌面源码 | [本地预览与测色](docs/DISPLAY-STUDIO.zh-CN.md) |
| 查看独立后屏色彩研究 | Screen Color V3 仅限指定的 Studio 2.11 组合 | [说明](docs/SCREEN-COLOR.zh-CN.md) · [验证边界](docs/SCREEN-COLOR-VALIDATION.zh-CN.md) |
| 查阅维修桌面软件的版本记录 | Firmware Studio 1.1.0-rc4 | [软件验收](docs/RC4-VALIDATION.zh-CN.md) · [本地构建](docs/BUILD.md) |

**目前没有可安装的 2.60 DAT。** 2.60 的样例只供电脑端检查。不要将其用于 2.53。导出时请核对文件修订号，不能只看制作工具的版本号。

## 构建与发布

固件和 BIN 制作工具只在本地构建、测试和打包。完成约定验收和独立交叉复核后，才将通过核验的原文件发布到 GitHub。旧版工作流保留，不用于新候选。

- [中英双语发布流程](docs/LOCAL-RELEASE.zh-CN.md)与 [BIN Studio 本地构建](docs/BIN-STUDIO-BUILD.zh-CN.md)
- [原生配方和 SD BIN 版本对应](docs/NATIVE-SD-BIN-STATUS.zh-CN.md)与 [2.80 研究进度](research/sd-lut/2.80/README.md)
- [BIN Studio 转换范围](docs/BIN-STUDIO-LIMITATIONS.zh-CN.md)与 [Screen Color 研究数据](research/screen-color/README.md)

## 早期版本资料

以下链接用于核对已有记录。不同版本的配套文件与测试范围各异。

[2.52](docs/RELEASE-FIRMWARE-2.52.zh-CN.md) · [2.51](docs/RELEASE-FIRMWARE-2.51.zh-CN.md) · [2.50](docs/RELEASE-FIRMWARE-2.50.zh-CN.md) · [2.49](docs/RELEASE-FIRMWARE-2.49.zh-CN.md) · [2.48](docs/RELEASE-FIRMWARE-2.48.zh-CN.md) · [2.47](docs/RELEASE-FIRMWARE-2.47.zh-CN.md)
