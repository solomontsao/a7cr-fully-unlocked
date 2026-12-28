# A7CR 2.60 · 六槽 SD BIN 离线研究

**仅面向电脑端的 v8 revision 2 文件。当前没有可安装的 2.60 DAT。** 真机启动、拍摄效果和恢复仍待验证。请勿安装已撤下的文件，或使用此处的样例尝试恢复机身。

## 从哪里开始

1. 阅读[六槽准备说明](docs/FIRMWARE-2.60-FIRSTFRAME.zh-CN.md)，确认制作目标和导出修订号。2.53 使用的是 v6 或 v7，请勿混用。
2. 在电脑上解压[现有的 R2 工具包](docs/examples/sd260/A7CR-2.60-R2-firstframe.zip)，打开其中的 Start-R2.html。使用 [macOS 与 Windows 操作说明](docs/examples/sd260/R2-firstframe.zh-CN.md)核对六个槽位。原工程和导出结果应分别保存。
3. 查看[离线验证概览](docs/validation/sd260-firstframe/README.md)与[时序对照](docs/validation/sd260-firstframe/timeline.html)。工具包中的工程复位只覆盖电脑文件，无法恢复机身。

## 目前观察到什么

离线记录中，部分任务出现了第一代软件进度。延长观察时，自定义和清零两组都到达第 4 代。第 14 拍的视频对象准备、后续读取和第 5 代 Gamma 是不同的观察点。现有记录没有证明实际硬件消费或完成复位。

| 查阅范围 | 对应资料 |
| --- | --- |
| 启动条件和恢复 | [启动风险摘要](docs/FIRMWARE-2.60-BOOT-RISKS.zh-CN.md) |
| 连续多代和传输量 | [连续验证](docs/FIRMWARE-2.60-CONTINUITY.zh-CN.md) |
| 平台与接收结果 | [平台范围](docs/FIRMWARE-2.60-PLATFORM.zh-CN.md) |
| 软件交接 | [阶段衔接](docs/FIRMWARE-2.60-HANDOFF.zh-CN.md) |
| 项目发布要求 | [本地构建和验收](docs/LOCAL-RELEASE.zh-CN.md) |

## 核对当前公开副本

从完整检出的仓库根目录运行下面的只读检查。使用 Python 3.12 标准库，不下载资料，不构建程序，不访问相机或存储卡。

**macOS**

~~~sh
python3.12 -I -B -S scripts/verify_public_docs.py
~~~

**Windows PowerShell**

~~~powershell
py -3.12 -I -B -S .\scripts\verify_public_docs.py
~~~

现行说明按[公开文档变更清单](docs/validation/public-docs.json)核对。归档时的清单、观测数据和七个 R2 电脑包均保持原字节。历史整树校验依赖当时的原文，用于对应的本地存档。现行检查只核对清单所列文件，使用存档摘要作为基准，不检查未列出的额外文件，也不会重新执行历史实验。旧包内可能仍显示当时的停用提醒。

固件、配套 BIN 和制作工具只在本地构建与打包，完成约定验收及交叉复核后再上传通过验收的原件。历史复验流程与本次公开文档核对分开执行。
