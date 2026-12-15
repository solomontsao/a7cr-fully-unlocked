# 原生配方＋残差 SD BIN：交付状态与验收边界

**当前可下载 BIN Studio 1.1.0-rc2。已发布的 2.53 DAT 继续使用 v6/v7，v8 仅供桌面制作和离线回放。** DCP/CUBE 的联合优化内核仍需 A7CR 实测标定。真机验收留待连接相机后进行。

[当前固件运行、恢复与双平台验收](NATIVE-RUNTIME.zh-CN.md)记录了共用代次、原始 worker、跨队列收集、帧持有与重算。早期[组件检查点](NATIVE-FIRMWARE-COMPONENTS.zh-CN.md)及下文 c9、RC1 数据仅对应当时的源码。

## 当前桌面工具 1.1.0-rc2

[下载 Mac 与 Windows 软件](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/bin-studio-v1.1.0-rc2) · [使用说明](BIN-STUDIO.zh-CN.md) · [v8 契约与迁移](NATIVE-CONTRACT-MIGRATION.zh-CN.md) · [九项附件摘要](validation/bin-studio/1.1.0-rc2/published-assets.json)

[固定源码 c21612d](https://github.com/solomontsao/a7cr-fully-unlocked/commit/c21612d2ae7ed441e5e0d37527bc68a89877c8b6)在 [macOS 和 Windows 原生构建](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48968264589)中各通过 304 项测试、22 项打包后 GUI 检查，均无跳过。核对了 [Mac DMG 中的 App](validation/bin-studio/1.1.0-rc2/native-macos-review.json)、[Windows 便携及安装结果](validation/bin-studio/1.1.0-rc2/native-windows-review.json)和[六槽格式与数值](validation/bin-studio/1.1.0-rc2/native-recipe-contract-review.json)。[发布任务](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/49455161162)已完成，标签指向该固定源码。Mac 要求 macOS 14+、Apple Silicon，采用临时签名，未公证。Windows x64 包未签名。

RC2 支持显式迁移 revision 1 到 revision 2。请先用“项目另存为…”复制旧工程，核对路径后迁移并检查契约。只想继续在 2.53 使用滤镜的用户请选择 v7 或 v6。BIN Studio 是制作工具，v8 是文件格式，Firmware Studio 1.1.0-rc4 用于维护 updater。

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

[运行时源码](https://github.com/solomontsao/a7cr-fully-unlocked/commit/8424ffcbdd7c3fe1e2374f6906ec64fc8ae759ad)已将四阶段的代次、双 worker 整套重算、收集器排他、异步回调和帧读取连接起来。v8 revision 2 的绝对系数契约已覆盖制作端、AP 事务和 CP 组件。原始协议及早期风险见[统一更新设计](../research/native-bin/native/joint-update-design.md)。

[最新回放和限制](NATIVE-RUNTIME.zh-CN.md)包含一个反例。在已有有效代次时强制重新执行初始化，原帧内容仍在，两个颜色缓冲却会被清空。已知静态启动顺序未显示正常运行时会再次走这一路径。还需要核对完整启动、定时器并发、其他间接视频读取及不同工作域的上传和回执。模拟器里的 AP 测试文件系统使用合成的能力描述符，发布用安装文件尚未取得该能力。

目前没有可安装的 v8 DAT。请继续按机身对应版本导出旧格式，保留已知可用的 BIN、项目和备份。已发布的 2.53 不会通过安装新桌面工具获得 v8 支持。

## 联合拟合与后续机身验收

有界整数联合优化已经对实际编码后的配方和残差进行评价，并区分训练与留出样本。当前缺失的是经过审查的 A7CR 全阶段像素前向模型：原生参数结构、其他机型矩阵或合成数学模型都不能证明真实颜色表达。`model-check` 给出上下文、阶段回放、配对样本和独立留出样本的输入契约；校验文件完整性本身不会启用生产模型。

连接相机后，先保留只读机身版本、CP/参数基底和当前备份身份，再收集必要调度轨迹与颜色样本。等统一事务固件实际完成，才进行安装及恢复验收。需要单列六槽切换、0%/100%、复位、v8→v7→v8、冷启动、无卡、视频与照片，以及用户既有的 NC、4K/60、S35 关闭场景。AP 文件回读、机身输出、实际掉电恢复与完整原厂恢复分别记录。
