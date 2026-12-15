# 2.60 及更早原生 SD BIN：历史状态存档

> [2.60 当前目标](FIRMWARE-2.60.zh-CN.md)仅接收 v8 revision 2。下文跨版本兼容表、参数 21 的 revision 3 实验及旧 BIN 切换均保留作历史对照。R2 专项结果见[交叉验收记录](validation/sd260/README.md)。尚未发布可刷的 2.60 DAT。

**当前可下载 BIN Studio 1.1.0-rc3。已发布的 2.53 DAT 继续使用 v6/v7，v8 仅供桌面制作和离线回放。** DCP/CUBE 的联合优化内核仍需 A7CR 实测标定。真机验收留待连接相机后进行。

[当前固件运行、恢复与双平台验收](NATIVE-RUNTIME.zh-CN.md)记录了共用代次、原始 worker、跨队列收集、帧持有与重算。早期[组件检查点](NATIVE-FIRMWARE-COMPONENTS.zh-CN.md)及下文 c9、RC1 数据仅对应当时的源码。

## 当前桌面工具 1.1.0-rc3

[下载 Mac 与 Windows 软件](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/bin-studio-v1.1.0-rc3) · [使用说明](BIN-STUDIO.zh-CN.md) · [v8 契约与迁移](NATIVE-CONTRACT-MIGRATION.zh-CN.md) · [九项附件摘要](validation/bin-studio/1.1.0-rc3/published-assets.json)

[源码 c5f7a60](https://github.com/solomontsao/a7cr-fully-unlocked/commit/c5f7a6005c05de6b303a0288039f427de999debb)在[双平台原生构建](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/49470044596)中各通过 315 项测试。三个打包程序各有 25 项界面检查，导出的六种 BIN 分别完全相同。独立复核覆盖 [macOS](validation/bin-studio/1.1.0-rc3/native-macos-review.json)、[Windows](validation/bin-studio/1.1.0-rc3/native-windows-review.json) 和[配方契约](validation/bin-studio/1.1.0-rc3/native-recipe-contract-review.json)。[发布程序](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/49471164671)核对受审归档后原样取出软件包。

使用工程副本迁移。revision 1 的文件先经“迁移旧 v8 原生配方契约…”转成 revision 2，再显式启用参数 21 并另存成 revision 3。首个配方可决定空项目的修订，已有基础配方时禁止通过替换最后一个槽来切换修订。旧版文件不会自动重写。BIN Studio 不会安装或更新机身固件。

## 可以使用的功能

- 六槽项目可保存 Gamma、CC1、矩阵和残差，导入/导出原生配方 JSON，复制、交换槽位。原生参数有固定 ABI、数值范围及基底约束，不能填写任意地址或执行代码。
- 选中槽的统一强度同时作用于配方及残差。0% 编码为原生复位加零残差，100% 从仍保存基准的项目中恢复原始值。从已复位的 BIN 单独导入不能找回基准。
- v6/v7 旧 BIN 继续可读写；旧 v1 项目可打开，重新保存使用 v2 项目格式，不保证旧版软件能重开。原生项目不能静默导出为旧 BIN。即使当前强度为 0%，也须明确“清除原生配方”后才能导出 v6/v7，以免丢失可恢复的原生基准。清除保留当前残差。
- 旧网格模型的 DCP/CUBE 导入、色表拟合与预览继续可用。原生模式没有经过验证的模型时，拟合拒绝执行且保留原项目，界面明确说明原生照片预览不可用。
- v8 产物当前用于离线编辑、验证和后续固件开发。现有 2.53 研究固件使用 v6/v7；更早研究版本按对应指南选择其支持的旧格式，2.53 及以前版本均不支持 v8。

操作步骤、CLI、模型输入检查及源码构建分别见 [工具使用说明](BIN-STUDIO.zh-CN.md)、[原生配方说明](NATIVE-SD-BIN.zh-CN.md)、[构建说明](BIN-STUDIO-BUILD.zh-CN.md)。桌面工具不使用相机 USB，无需安装 Sony/WinUSB 驱动。

## 历史版本 1.1.0-rc1 的来源与测试

桌面候选源码固定为 [`c9b0e8baebdc907a60d23b97a59d4b7501f0ce97`](https://github.com/solomontsao/a7cr-fully-unlocked/commit/c9b0e8baebdc907a60d23b97a59d4b7501f0ce97)，原生构建为 [run 48932767329](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48932767329)。该固定提交之后新增的 Gamma 探针与研究报告不属于这次桌面包的构建源码。

**[BIN Studio 1.1.0-rc1 已预发布](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/bin-studio-v1.1.0-rc1)**，共九项附件，包括 Mac DMG、Windows 安装版/便携版、源码、双平台验证包、使用说明、发布收据及摘要清单。文件名、大小、服务器摘要与下载链接见 [正式附件清单](validation/bin-studio/1.1.0-rc1/published-assets.json)。

首轮 [发布 run 48934386044](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48934386044) 在成功验证、创建 tag 和上传草稿后，因按 tag 查询未公开草稿返回 404 而停止。[完成 run 48935266783](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48935266783) 重新核对固定源码、三份 review、两平台完整构建包及原收据，再下载九项服务器附件验证，最后仅按 release ID 将原草稿设为公开预发布。没有重新编译、替换附件或移动 tag，结果见 [完成收据](validation/bin-studio/1.1.0-rc1/completion-receipt.json) 与 [原始发布收据](validation/bin-studio/1.1.0-rc1/PUBLICATION.json)。后续 `main` 另外修复了新建草稿的查询方式；该维护改动不冒称属于 c9 的已发布包。

| 范围 | 已执行结果 | 不能据此推断 |
| --- | --- | --- |
| macOS arm64 | 273 项测试零失败、错误、跳过；16 项冻结 GUI 检查；独立运行实际 CI DMG 中的 App；530 项包清单和 213 个原生运行时文件核对 | Intel Mac、Developer ID 签名、Apple 公证或相机行为 |
| Windows x64 | 273 项测试零失败、错误、跳过；便携及安装后各 16 项冻结 GUI 检查；安装/卸载；413 个文件与 218 个 AMD64 PE 核对 | 独立本地 Windows 执行、所有 Windows 版本或相机行为；运行证据来自 Windows Server 2022 原生 CI |
| 跨平台文件契约 | 三位智能体独立审阅；Mac、Windows 便携和 Windows 安装后三份冻结自检 v8 BIN，以及各自编译的 CP pack，分别逐字节一致；0/50/100%、复位、恢复、降级拒绝及损坏输入检查 | CP pack 已安装或相机四阶段已统一启用 |
| AP/格式/恢复 | 590 项测试；另有固定真实 71 目标素材上的六项 AArch64 回放；v8 切回旧 BIN 清原生；新候选恢复 journal v2/v3 | 存储系统及掉电硬件验收；旧 worker 不能据此承担 v3 恢复；能力描述符只在回放内存中合成 |
| CP 矩阵/CC1 | 252 个真实消费者指令用例、68 项控制器/内存测试 | 完整异步生产者、输入独占或统一回退 |
| CP Gamma | 12 个正例与 29 个精确原生回退例，共 41 项完整 builder 回放；独立复核 94 次 builder 执行与 41 次 wrapper ABI；控制器/内存/Gamma 三组 pytest 合计 70 项通过 | 所有模式/帧率、14 列的所有选择路径或真实调度 |
| 调度/应用 | 原有 48 项指令检查加 14 项 Gamma prepared/apply 检查；定位真实 worker 及相邻 apply 边界 | 构造的负控时序已经在相机出现，或两次 apply 在硬件上原子生效 |

这些数值采用不同计数单位，不能相加作为独立覆盖率。Mac 与 Windows 的 273 项是同一套测试在两个平台的运行；70 项包含原 68 项及新增 2 项 Gamma pytest，其中一项会运行上述 41 个用例。94 次执行包含同一组用例的自定义、参考与原始路径：`12×3 + 29×2 = 94`，不是新增 94 个用例；41 次 ABI 采样也是这组回放的附加观测。

三份桌面审阅记录见 [macOS](validation/bin-studio/1.1.0-rc1/native-macos-review.json)、[Windows](validation/bin-studio/1.1.0-rc1/native-windows-review.json)、[原生文件契约](validation/bin-studio/1.1.0-rc1/native-recipe-contract-review.json)。其来源、构建 run、artifact ID/name/digest 完全相同。详细原指令结果和复跑入口见 [研究索引](../research/native-bin/README.md)。

## 当前固件候选的边界

[固件候选 54a8dc4](https://github.com/solomontsao/a7cr-fully-unlocked/commit/54a8dc4807b90de6f465db12f32a321d96f77925)将 Gamma、CC1、矩阵、残差与同一代次绑定。revision 3 在选中颜色参数 21、Gamma 域 1 且基底匹配时允许应用。旧 revision 2 保持原有选择约束。参数不符或收集前发生变化，将放弃该代并整套重算。

[运行与恢复记录](NATIVE-RUNTIME.zh-CN.md)涵盖重复初始化、跨队列中断、帧代次与四通道 CPU 上传回执。热重入保护适用于同一会话。外设另行复位、其他工作域的实际用途、动态间接派发与 ISP 硬件生效仍未验证。[验收记录](validation/native-runtime-r3/README.md)区分原始指令、合成输入和机身验收。

目前没有可安装的 v8 DAT。请继续按机身对应版本导出旧格式，保留已知可用的 BIN、项目和备份。已发布的 2.53 不会通过安装新桌面工具获得 v8 支持。

## 联合拟合与后续机身验收

有界整数联合优化已经对实际编码后的配方和残差进行评价，并区分训练与留出样本。当前缺失的是经过审查的 A7CR 全阶段像素前向模型：原生参数结构、其他机型矩阵或合成数学模型都不能证明真实颜色表达。`model-check` 给出上下文、阶段回放、配对样本和独立留出样本的输入契约；校验文件完整性本身不会启用生产模型。

连接相机后，先保留只读机身版本、CP/参数基底和当前备份身份，再收集必要调度轨迹与颜色样本。等统一事务固件实际完成，才进行安装及恢复验收。需要单列六槽切换、0%/100%、复位、v8→v7→v8、冷启动、无卡、视频与照片，以及用户既有的 NC、4K/60、S35 关闭场景。AP 文件回读、机身输出、实际掉电恢复与完整原厂恢复分别记录。
