# 原生配方＋残差 SD BIN：交付状态与验收边界

本轮完成 v8 六槽文件、Mac/Windows 离线制作工具、AP 原生持久化与恢复实现，并补齐矩阵、两路 CC1、Gamma 的原指令组件验证。**相机运行时四阶段统一生效与整套回退尚未打通，因此没有发布新的 v8 DAT。原生 DCP/CUBE 联合拟合内核已实现，但产品入口仍等待 A7CR 像素模型与标定证据。** 真机验收依用户要求留待连接相机后进行。

后续固件侧更新已加入绝对矩阵／CC1、实际接纳／取值调用点、独立 Gamma 默认表、代次队列、残差 descriptor 与收集前检查，并提供共同链接和双平台复跑工具。完整实现、最新证据与明确阻断见 [固件侧更新说明](NATIVE-FIRMWARE-COMPONENTS.zh-CN.md)。这些代码不属于下文固定 c9 源码的桌面包，也没有替换 2.53 DAT；下文原有 CP 测试数字保留为上一检查点的历史结果，不能当作最新总数。

## 当前桌面工具 1.1.0-rc2

[下载 Mac 与 Windows 软件](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/bin-studio-v1.1.0-rc2) · [使用说明](BIN-STUDIO.zh-CN.md) · [v8 契约与迁移](NATIVE-CONTRACT-MIGRATION.zh-CN.md) · [九项附件摘要](validation/bin-studio/1.1.0-rc2/published-assets.json)

[固定源码 c21612d](https://github.com/solomontsao/a7cr-fully-unlocked/commit/c21612d2ae7ed441e5e0d37527bc68a89877c8b6)在 [macOS 和 Windows 原生构建](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48968264589)中各通过 304 项测试、22 项打包后 GUI 检查，均无跳过。核对了 [Mac DMG 中的 App](validation/bin-studio/1.1.0-rc2/native-macos-review.json)、[Windows 便携及安装结果](validation/bin-studio/1.1.0-rc2/native-windows-review.json)和[六槽格式与数值](validation/bin-studio/1.1.0-rc2/native-recipe-contract-review.json)。[发布任务](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/49455161162)已完成，标签指向该固定源码。Mac 要求 macOS 14+、Apple Silicon，采用临时签名，未公证。Windows x64 包未签名。

RC2 支持显式迁移 revision 1 到 revision 2。请保留旧文件，迁移后另存并重新检查契约。只想继续在 2.53 使用滤镜的用户请选择 v7 或 v6。BIN Studio 是制作工具，v8 是文件格式，Firmware Studio 1.1.0-rc4 用于维护 updater。

## 可以使用的功能

- 六槽项目可保存 Gamma、CC1、矩阵和残差，导入/导出原生配方 JSON，复制、交换槽位。原生参数有固定 ABI、数值范围及基底约束，不能填写任意地址或执行代码。
- 统一强度作用于完整配方和残差：0% 编码为原生复位及零残差；100% 精确恢复导入的基准数据；恢复原强度后 BIN 逐字节一致。此结论属于编辑器和文件契约，尚不等于相机运行时恢复。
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

## 为什么没有直接发新固件

原指令的构造输入回放显示，收集器分别取得 Gamma 与颜色结果，允许一侧用新结果、另一侧保留旧结果。入队失败同样会清掉 busy；构造的空闲收集序列还会再次归并 Gamma 工作副本中的旧 apply 标志。这些是代码行为证据，不是已观测到的相机故障。因此，清零 busy、撤销 token 或在最后两个调用前加条件，都不足以撤回此前已经写出的自定义矩阵、CC1 或内部 Gamma 状态。

共同输入向量的复制也是浅复制：两项任务可以指向同一份、但随后被修改的输入。事件回调还会更新全局矩阵/CC1 基底。组件前后校验能发现部分变化，却不能证明整个生成过程没有发生检查与使用之间的变化。

下一步固件实现必须同时解决：

1. 给两路真实 worker 分配同一代、不可复用的事务票据，固定输入与包的生命周期；入队失败、过期回调、取消及重新调度不能完成新一代票据。
2. 记录实际运行过的 Gamma、矩阵、CC1 与残差阶段及其输出地址；原生 skip/override 分支必须明确分类，不能把 worker 返回当作四阶段成功。
3. 在结果指针收集、Gamma prepared 归并、内部 bank 及最终 apply 之前统一判断提交或丢弃；失败时有一整套已生成的原生默认输出可用，或有经过证明不会产生额外副作用的完整重生成。
4. 证明硬件锁存/任务排队边界与排他关系，随后组合互不重叠的补丁布局、缓存和生命周期约束；仅在完整验证后写能力描述符、构建新的 DAT。

早期组件探针分别选择过相同测试地址；新 `cp_bundle` 已给实际组件分配共同、不重叠的布局并链接真实 callbacks，但这不等于生产安装通过。最新仍缺真实强制恢复调度、跨队列收集排他及全部读取入口约束，还需明确绝对消费者与现有 v8 ABI 的运行时语义迁移。具体地址和可执行证据见 [最新固件侧说明](NATIVE-FIRMWARE-COMPONENTS.zh-CN.md)，原方案见 [统一更新设计](../research/native-bin/native/joint-update-design.md)。若静态分析与完整原指令回放仍不能证明输入所有权或硬件提交顺序，需要连接后的只读运行轨迹来确认，不能以测试桩代替这些条件。

## 联合拟合与后续机身验收

有界整数联合优化已经对实际编码后的配方和残差进行评价，并区分训练与留出样本。当前缺失的是经过审查的 A7CR 全阶段像素前向模型：原生参数结构、其他机型矩阵或合成数学模型都不能证明真实颜色表达。`model-check` 给出上下文、阶段回放、配对样本和独立留出样本的输入契约；校验文件完整性本身不会启用生产模型。

连接相机后，先保留只读机身版本、CP/参数基底和当前备份身份，再收集必要调度轨迹与颜色样本。等统一事务固件实际完成，才进行安装及恢复验收。需要单列六槽切换、0%/100%、复位、v8→v7→v8、冷启动、无卡、视频与照片，以及用户既有的 NC、4K/60、S35 关闭场景。AP 文件回读、机身输出、实际掉电恢复与完整原厂恢复分别记录。
