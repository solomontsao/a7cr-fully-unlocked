# A7CR 2.60 · SD BIN v8 revision 2 离线验证

> [!CAUTION]
> **A7CR 固件 2.70 停止安装**  
> 已收到多起严重真机反馈，停止推荐安装；已安装用户先停手、保留证据，等待更新。
>
> 已有机身在安装后出现冷启动后不认卡、菜单与关机无响应、电脑无法识别或屏幕切换异常。根因仍在调查，真机验收未通过。**不要新装、重刷或为对照安装 2.70。**
>
> 已安装请停止使用，保持机身与 SD 卡原状。不要为取证再开机，不要换卡或插拔卡、换删 BIN、运行 `six-reset`、清理日志、格式化、反复开关机、拔电池、断电或重连 USB，也不要尝试服务模式。仅保留已有记录。
>
> **目前没有已验证的 2.70 回滚或救砖路径。** 不要尝试 2.53 DAT/BIN、旧 v8、原厂 2.01 或通过 USB 服务身份恢复。下方及历史文档中的安装、换表、复位与试机步骤对 2.70 全部暂停。原文件仅作历史存档。

**本分支仅用于电脑端验证，没有可刷的 2.60 DAT。** 不操作相机、SD 卡或 USB。2.70 的停用说明以[主分支](https://github.com/solomontsao/a7cr-fully-unlocked)为准。下方其他版本的发布资料保留用于对照。

## 2.60 本轮交付

**先在电脑上准备新 BIN。** 2.60 仅接受 **v8 revision 2**。本次没有发布可安装的 DAT。请保持相机和卡片现状。2.70 停用警告和原有处置范围保持有效。

- [下载 macOS 与 Windows 共用的六槽离线工具包](docs/examples/sd260/A7CR-2.60-R2-firstframe.zip) · [完整使用说明](docs/FIRMWARE-2.60-FIRSTFRAME.zh-CN.md) · [解压后的三步操作](docs/examples/sd260/R2-firstframe.zh-CN.md)
- [从启动到第一代软件发布](docs/validation/sd260-firstframe/cold.zh-CN.md) · [与 A7R5 方案对照](docs/validation/sd260-firstframe/exchange.zh-CN.md) · [第四代与视频队列](docs/validation/sd260-firstframe/continuous.zh-CN.md) · [首次视频无传输与后续 Gamma 缺席](docs/validation/sd260-firstframe/fields.zh-CN.md)
- [独立进程交接与主辅读取](docs/validation/sd260-firstframe/relay.zh-CN.md) · [六槽双向通信计量](docs/validation/sd260-firstframe/bus.zh-CN.md) · [离线视频时间线](docs/validation/sd260-firstframe/timeline.html)
- [从选槽到接收的三进程联测](docs/validation/sd260-firstframe/chain.zh-CN.md) · [ARM 回放与资源复核](docs/validation/sd260-firstframe/arm.zh-CN.md)
- [复核清单与命令](docs/validation/sd260-firstframe/README.md) · [公开结果](docs/validation/sd260-firstframe/summary.json) · [上一轮通信验证](docs/validation/sd260-continuity/README.md)

新增的电脑队列等待同代四段输入齐备，核对所选槽的整套记录，再分别交给主辅读者。六槽自定义和清零共 12 组桌面交接通过。独立桌面接收进程实测六槽稳态消息总量从 169,188 B 降至 73,884 B，减少 56.33%。4.25 倍仅指整表写出，不可推断机内帧率或真实带宽。从主辅实际读回的副本取表后，计入 AP 与 CP 的交接，六槽两条信道合计从 186,252 B 降至 90,948 B，减少 51.17%。接收端往返从每槽 19 次升至 67 次。每槽独立启动，清零只核对 CPU 副本。电脑程序的验证和下述连续启动回放分开计算。

本轮 168 个处理器组件用例全部通过。连续启动的 10 份 2.60 记录中，4 份收到了第一代软件进度，均未收到最终消费结果。另行安排调度的 50 项中 40 项完成软件返回。延长观察后，自定义和清零各自发布到第 4 代，归还首批视频节点，均未见 LUT 传输。下一代起 Gamma 阶段未完成，最后仍有 6 个视频节点。**实际 AP／CP 通信、ISP 独立完成与复位、全部视频读者、阻塞 SDK 回收和 2.70 故障共因仍未验收。** 模型中的传输降幅不能当作实机成绩。

ZIP 的 SHA-256 为 `2c77cc429c176f7a42ec8b6e76b8c39c82ba010dc22860801b0c34a7d2771e5a`。下方保留上一轮路由资料。

<details>
<summary>上一轮路由与通信验证记录</summary>

[完整使用说明与离线核验](docs/SD260-ROUTE1-STATUS.zh-CN.md) · [Mac / Windows 制作六槽 BIN](docs/examples/sd260/R2-routing.zh-CN.md) · [下载电脑准备包](https://github.com/solomontsao/a7cr-fully-unlocked/raw/research/sd260-r2-runtime/docs/examples/sd260/A7CR-2.60-R2-routing.zip)

本分支公开了本轮 [CP 路由 C 源码](tools/native_recipe/cp_route1.c)、[构建器](tools/native_recipe/cp_route1.py)、[MMU 页表与映射](docs/validation/sd260-routing/review-route1-mmu.json)、[执行区地址与布局](docs/validation/sd260-routing/review-route1-layout.json)及[全部验收记录](docs/validation/sd260-routing/README.md)。无需原始固件即可核对归档和 47 项负控。具备本地测试输入时，可按[复现说明](docs/validation/sd260-routing/RUN-ROUTE1.zh-CN.md)重跑目标 CPU 指令。

### 2.60 上一轮进展

**只接收 v8 revision 2；没有可刷的 2.60 DAT。** 升级前先从随包 R2 六槽工程另存、重新制作并核验 BIN。现阶段只在电脑上准备。制作器沿用 BIN Studio 1.1.0-rc3。

完整 AP 应用沿用冻结代码的 **90 项组件测试通过记录**。包含 worker、恢复、快照发布和全部通信入口的代码从 33,504 B 降至 **32,344 B，剩余 424 B**，解决此前最小合编超出 668 B 的代码窗口问题。正常协议回放与 worker 使用同一 AP CPU、同一 ELF。独立审阅另验证 128 次缓冲摆放和 1,536 帧 / 回执。上一阶段 184 项与此前 565 项只核对归档，不计为本轮重跑。

原生路由 1 已在限定 CPU 回放范围打通两段同代发布与恢复：保留真实 busy，独立判断发布资格；不同请求或调用栈不能借用写权。**完整路由回归 20 项、实际 AP 输出联测 2 项全部通过。** 不可用 Gamma 经原内核真实超时、完整原生恢复后，还验证了下一代 5207 自定义槽及私有帧。原参数初始化、外发宿主队列和 timer IRQ 均按明确夹具条件记录。

AP 组 90 项是同一冻结代码的既有完整结果，本阶段重新执行路由 20 项和联测 2 项；独立多智能体场景另列，不拼入 pytest 数量。对应源码、实际结果与复现入口见[本轮验收](docs/validation/sd260-routing/README.md)。

**2.70 共性风险尚未排除。** 机内 IPC、ISP 独立完成与复位回执、全部视频消费者、阻塞 SDK 的退出、完整冷启动恢复仍缺少实现或证据。机身实际 4.25 倍传输开销尚未测量或消除。本轮交付研究源码、电脑工具及说明，未发布新 DAT 或新桌面安装器。

[技术报告](docs/FIRMWARE-2.60-ROUTING.zh-CN.md) · [平台接口证据](docs/validation/sd260-routing/interfaces.zh-CN.md) · [路由汇总](docs/validation/sd260-routing/route1-summary.json) · [AP 汇总](docs/validation/sd260-routing/summary.json) · [上一阶段](docs/FIRMWARE-2.60-PLATFORM.zh-CN.md)

</details>

## 历史项目概览

Sony **ILCE-7CR** updater 与自定义固件升级研究，以及 macOS / Windows 桌面维修测试应用。

**1.1.0-rc4** 面向 macOS Apple Silicon 和 Windows 原生 x64，继承 rc3 三项修复，并将新收到的 rc1 真机报告纳入精确回归：空 boot_id、UAC 后旧 jobs 权限、DAT2/DAT3 四字节 FAT 时间差异。报告完整 updater SHA 已通过四个字节的离线重建精确复现。原生构建另发现 DAT 最后阶段失败信息不够明确，本版补充文件稳定性诊断，保留全部身份和内容检查。

**[下载 macOS / Windows 1.1.0-rc4](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/v1.1.0-rc4)** · **[下载自定义固件 2.30](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.30)**

已发布并核对全部 10 项附件：[Mac DMG](https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/v1.1.0-rc4/A7CR-Firmware-Studio-1.1.0-rc4-macOS-arm64.dmg) · [Windows 安装版](https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/v1.1.0-rc4/A7CR-Firmware-Studio-1.1.0-rc4-Windows-x64-Setup.exe) · [Windows 便携版](https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/v1.1.0-rc4/A7CR-Firmware-Studio-1.1.0-rc4-Windows-x64-portable.zip) · [SHA256SUMS](https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/v1.1.0-rc4/SHA256SUMS.txt)。完整大小和摘要见 [公开附件清单](docs/validation/rc4/published-assets.json)。

[逐项定位与修复说明](docs/RC4-FIELD-REPORT.zh-CN.md) · [本版软件验收](docs/RC4-VALIDATION.zh-CN.md) · [Windows 使用与详细驱动安装](docs/WINDOWS.zh-CN.md) · [macOS 使用说明](docs/USAGE.zh-CN.txt) · [Mac / Windows 通用 AI agent 提示词](docs/AI-AGENT-PROMPT.zh-CN.md)

## 准备新版 2.60 的滤镜文件

**升级 2.60 前，建议先在电脑上用 BIN Studio 1.1.0-rc3 重新制作并检查 v8 revision 2 的 BIN。** 2.60 即 2.6，候选加载器只接收这一种格式。v6、v7、v8 revision 1 和 revision 3 均不进入新事务。旧事务日志仍能恢复。

[本轮电脑核验包](docs/examples/sd260/A7CR-2.60-R2-continuity.zip) · [新版两平台说明](docs/FIRMWARE-2.60-CONTINUITY.zh-CN.md) · [六槽项目](docs/examples/sd260/six-slot-r2.a7crproject) · [成品示例](docs/examples/sd260/A7CR6.BIN) · [浏览器检查页](docs/tools/A7CR-2.60-check.html) · [R2 联合验收](docs/validation/sd260-continuity/README.md)

**尚无可刷的 2.60 DAT。** 已发布的 [firmware-v2.53](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.53) 仍使用 v6/v7。请保留原卡。在本分支的实验策略下，六槽在参数 0 和经过核对的参数 21 环境均可在首代提交。文件仍按 R2 写参数 0。请勿在制作器中点「启用参数 21」。完整开机、全部视频入口及 ISP 硬件回执仍未验收。

## BIN Studio：制作自己的六槽滤镜

**[下载 A7CR BIN Studio 1.1.0-rc3](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/bin-studio-v1.1.0-rc3)** · **[使用说明](docs/BIN-STUDIO.zh-CN.md)** · [v8 迁移指南](docs/NATIVE-CONTRACT-MIGRATION.zh-CN.md) · [验收范围](docs/NATIVE-SD-BIN-STATUS.zh-CN.md) · [转换范围与误差](docs/BIN-STUDIO-LIMITATIONS.zh-CN.md) · [源码复现与打包](docs/BIN-STUDIO-BUILD.zh-CN.md) · [保留的 1.0 发布](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/bin-studio-v1.0.0-rc1)

独立的 macOS Apple Silicon / Windows x64 桌面工具，无需 Python、相机连接或 USB 驱动。六个槽位可分别选择 CUBE 或支持的 DCP，设置名称、短码与强度，预览模型效果，保存可独立重开的项目，再导出 `A7CR6.BIN`。短码同步生成普通、选中、紧凑与竖屏四种标签；默认导出 24 图 v7，也支持旧 12 图 v6。给原发布版 2.53 使用时选择 v7 或 v6。准备 2.60 时从上方六槽项目另存副本，再导出 v8 revision 2。

现有 DCP/CUBE 转换采用固定 1215 字节色彩修正网格拟合。DCP 提取受支持的 LookTable / ToneCurve，不包含完整 Adobe RAW 处理；强烈色调、HDR 和需要矩阵或其他管线阶段的效果有明确限制。预览与误差属于软件模型，不能替代 A7CR 实拍验收。BIN Studio 是独立制作工具，不刷写固件；硬件效果验收仍待连接相机完成。

1.1.0-rc3 提供 macOS 14+ Apple Silicon DMG、Windows x64 便携 ZIP 与安装 EXE、源码和验证附件。[同一源码](https://github.com/solomontsao/a7cr-fully-unlocked/commit/c5f7a6005c05de6b303a0288039f427de999debb)在[两平台](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/49470044596)各通过 315 项测试。Mac、Windows 便携版和安装版各通过 25 项打包后界面检查。Mac 使用临时签名，未经 Apple 公证。Windows 包未签名。请核对[九项附件与摘要](docs/validation/bin-studio/1.1.0-rc3/published-assets.json)。

## 原生配方与残差 SD BIN 的历史研究

[运行、恢复与双平台验收](docs/NATIVE-RUNTIME.zh-CN.md) · [版本记录](docs/NATIVE-SD-BIN-STATUS.zh-CN.md) · [开发说明](docs/NATIVE-SD-BIN.zh-CN.md) · [v8 格式契约](tools/native_recipe/FORMAT.md) · [原指令与交叉审阅证据](research/native-bin/README.md)

**在 2.53 上请继续使用 v7 或 v6。2.53 及以前版本不能加载 v8，本次没有发布新 DAT。** BIN Studio RC3 支持三种 v8 修订。原工程保留原修订。**以下步骤仅供历史 revision 3 研究，2.60 请跳过。** 需要离线试验参数 21 时，先另存副本，按顺序从 revision 1 迁移到 revision 2，再用“文件 → 启用参数 21（v8 revision 3）…”并另存。

[固件候选 54a8dc4](docs/validation/native-runtime-r3/README.md)在指定参数 21 输入上通过六槽原始算法对照。队列中断时等候全部工作完成，重复初始化不会清除正在使用的颜色缓冲。注入后期错误后，下一代重算整套原生结果。四阶段的同代提交与恢复范围见[运行说明](docs/NATIVE-RUNTIME.zh-CN.md)。

[macOS、Windows 与 Windows 独立对照](docs/validation/native-runtime-r3/README.md)各通过 760 项，16 个组件机器码一致。常规 Windows 模拟器运行记录了 1,304 段访问异常诊断，对照组测试标准错误流为空，尚未逐条归因。

视频侧核对了 15 个直接调用点、10 个队列回调和 5 组备用入口。主路径有与代次和目标地址绑定的 CPU 传输回执。备用工作域仍需确认用途和相应配方，模拟器无法确认真实 ISP 是否已采用数据。当前不签发可安装的 v8 能力记录。[上一版验收](docs/validation/native-runtime/README.md)保留参数 21 回退及重复初始化的原始对照。

上一阶段的 `535e6e3` 在 macOS arm64 与 Windows x64 各通过 207 项测试。[历史 CI 与证据归档](research/native-bin/firmware/ci/README.md)保留该版的 Windows 异常诊断。请按源码提交查看对应的验收数据。

联合优化内核已实现，原生 DCP/CUBE 自动拟合与照片预览仍需经验证的 A7CR 全阶段像素模型。当前界面不会把旧网格转换显示成原生联合拟合。源码测试、原生安装包验收、固件指令回放与真实机身验收分别记录；真机验收待连接相机后进行。

## 已发布的 2.53（v6/v7）自定义滤镜视频 LUT 上传时序修复

**[下载 2.53 固件与配套工具](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.53)** · **[完整 Mac / Windows 使用说明](docs/FIRMWARE-2.53-SD.zh-CN.md)** · [视频问题与上游对照](research/sd-lut/2.53/VIDEO-ANALYSIS.zh-CN.md) · [发布验收记录](docs/FIRMWARE-2.53-VALIDATION.zh-CN.md)

针对用户确认的 **2.52 + 默认 BIN、NC 槽、4K/60、S35 关闭**、机身屏幕和原视频均有底部闪线的现场问题，恢复 A7CR 原生 LUT 上传条件，并在四个硬件目标完成上传后确认当前 bank，避免重复上传、提前消费或误用旧状态。只在通过校验的自定义外观接管后结束对应原生更新状态；无效输入保留原生路径。实际指令、旧版负控、上传/解锁顺序及独立交叉审阅支持本修复方向。

默认六槽色表、BIN、70 项 UI 资源不变；无需降低 NC 强度或重新制作合规 BIN。CP 代码使用固定审阅窗口，AP 仅更新诊断版本标识，继承 2.52 的 SD 启动/CP 暂存修复和现有事务、容量与恢复机制。日志解析工具兼容 2.51 / 2.52 / 2.53。2.53 发布时配套版本为 Firmware Studio 1.1.0-rc4 与 BIN Studio 1.0.0-rc1；新版 BIN Studio 1.1 仍须导出 v6/v7 供该固件使用。机身代码修复通过 **2.53 DAT** 交付。

**研究预发布；横线是否在真机消失、快速切槽、监看与原始录制画面仍待复验。** 指令仿真没有模拟真实 ISP/DMA 或帧边界，不能以离线通过替代画质验收。已有指定 updater pin 的 2.52 机身，重新读取备份并核验后按指南升级；2.52 及更早 Release 保留。

## 2.52：修复换 BIN 的 CP 暂存失败与 SD 启动加载

**[下载 2.52 固件与配套工具](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.52)** · **[完整 Mac / Windows 使用说明](docs/FIRMWARE-2.52-SD.zh-CN.md)** · [现场报告核对](research/sd-lut/2.52/FIELD-ANALYSIS.zh-CN.md) · [启动与阶段日志](docs/SD-DIAGNOSTICS.zh-CN.md) · [发布验收记录](docs/FIRMWARE-2.52-VALIDATION.zh-CN.md)

本版以 2.51 为基础，合并两份现场报告的修复。针对换 BIN 时 `stage_files / target 70 / -147`，移除 CP 暂存阶段没有目录项变更却调用的 `/cp` 目录同步；只同步真正存放备份和暂存文件的 `/usr/share/app`。CP 普通文件写入后的 fsync、完整窗口回读、最后提交和失败恢复全部保留。详见 [2.51 CP 暂存分析与负控](research/sd-lut/2.52/CP-STAGING-ANALYSIS.zh-CN.md)。

同时修复线程创建失败后永久锁定、SD 只扫描一次和临时日志依赖 `/tmp/jiritsu` 的问题。启动状态改为 ELF 明确独占的零初始化尾部区域；仅找不到 BIN 时最多额外等待 30 次，每次请求 1 秒，等待前恢复原挂载。无效 BIN、未知挂载、资源/空间/恢复错误仍停止。

新增 64B 线程启动快照和阶段中的 `/tmp` 快照；卡上的 `A7CRSYN.LOG` 保留最终诊断，工具兼容 2.51 日志。默认 71 项资源、六槽 BIN、事务、容量预算及 CP 最后提交保持不变；仍支持 v6 12 图和 v7 24 图。现场报告不足以确定唯一根因，新版用于修复可复现缺陷并补足下一次真机定位证据。

Mac / Windows Firmware Studio 保持 1.1.0-rc4，BIN Studio 保持 1.0.0-rc1。已有指定 updater pin 且实时版本低于 2.52（含 2.50 / 2.51），重新读取备份核验后按指南制卡。**研究预发布；真机 SD 时序、菜单刷新、实拍与完整恢复待连接相机后验收。** 旧版本附件保留。

## 2.51：SD 诊断快照与分阶段状态

**[下载 2.51 固件与配套工具](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.51)** · **[完整 Mac / Windows 使用说明](docs/FIRMWARE-2.51-SD.zh-CN.md)** · [日志解析与字段](docs/SD-DIAGNOSTICS.zh-CN.md) · [源码和离线证据](research/sd-lut/2.51/README.md) · [发布验收记录](docs/FIRMWARE-2.51-VALIDATION.zh-CN.md)

三平台最终验证均为 479 项测试与 26 项子测试通过，另有实际资源与恢复专项检查。[文档修订包 r1](https://github.com/solomontsao/a7cr-fully-unlocked/releases/download/firmware-v2.51/A7CR-2.51-documentation-r1.zip) 同步本页链接的完整指南、日志格式、AI agent 提示词与验收记录，修正 Python 环境和复现输出目录说明；不含固件或程序。原始八项附件保持发布时摘要，离线阅读请以修订包中的说明为准。

以 2.50 为基底，借鉴 d3 的 SD 诊断思路，加入卡根目录 `A7CRSYN.LOG` 与 18 个阶段结果，记录首个失败阶段/目标、原始错误、回滚与挂载恢复结果、BIN 格式/长度/CRC、块及 inode 需求与可用量。配套 ZIP 含 Mac / Windows 可运行的 Python 标准库日志解析工具。

事务、容量公式、70 个资源的硬链接备份、CP 独立备份与最后提交、旧 journal 恢复机制保持不变；v6 的 12 图与 v7 的 24 图继续兼容，默认资源和随包 BIN 与 2.50 逐字节相同。原 32B 结果仍可读。日志仅在事务退出、挂载恢复尝试之后覆盖写出，SD 写入返回错误不改变事务结果；它不是实时掉电日志，旧文件也不能证明本次启动成功。

App 保持 1.1.0-rc4。已有指定 pin 且版本低于 2.51（包括 2.50）按指南重新读取备份核验，再制卡；rc4 只复制 DAT，BIN 另复制并回读。**真机安装、SD SDK 时序、菜单缓存、拍摄与完整原厂恢复等待连接相机后验收。**旧 tag 与发布附件全部保留。

## 2.50：降低外置 SD 资源事务的空间需求

**[下载 2.50 固件与配套工具](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.50)** · **[完整 Mac / Windows 使用说明](docs/FIRMWARE-2.50-SD.zh-CN.md)** · [源码与离线验证](research/sd-lut/2.50/README.md) · [三平台最终验收记录](docs/FIRMWARE-2.50-VALIDATION.zh-CN.md)

2.50 修复 2.49 完整换 BIN 时复制备份与暂存的空间叠加：70 个 `/usr` 资源使用同文件系统硬链接保留旧 inode，CP 仍独立复制；全部新内容仍先暂存、回读，CP 最后提交。默认资源完整 71 目标变化时门槛从 58072 降至 29579 个 1KiB 块，保留目录/inode、日志与余量检查。相同 BIN 的 no-op 不进入完整替换，不能把限制说成所有第二次冷启动都失败。

相对 2.49，只修改 AP 与分区校验。71 个默认资源、配套 v7 BIN 和 n8 完全不变；继续支持 v6 大图与派生小图、v7 四视图 24 图。六槽为 **X1D / 5207 / TEL / M9 / NC / RN**，没有新增色彩算法或品牌等效承诺。Mac/Windows 工具支持检查、RAW/PNG 导出、显式四图打包与对照图。

App 保持 1.1.0-rc4。已有指定 pin 且实时版本低于 2.50（包括 2.49）先重新读取备份核验，再制卡；不重复仅支持 2.01 的 pin 安装/修正。rc4 制卡只复制 DAT，**BIN 另复制到 SD 根目录并回读**；换 BIN 要关机换卡、核验当次日志、再冷启动看各槽视图。取卡不自动恢复原厂，不承诺热插即时刷新。

**研究预发布，真机验收待完成。** Mac arm64 / Windows x64 原生离线测试、Linux 新临时 Ext2 镜像、精确 DAT 重建与真实资源 ARM64 模型分别记录。实际提交、计数口径、环境与摘要见同版 `VALIDATION.zip` / `PUBLICATION.json`。相机安装、缓存、实拍、物理掉电和完整 2.01 恢复尚未完成。

[2.49 已知限制](docs/FIRMWARE-2.49-SD.zh-CN.md)、[2.48](research/sd-lut/2.48/README.md) 与 [2.47](research/sd-lut/2.47/README.md) 历史资产保留。复现旧源码必须用相应 tag，不能用当前 runtime 编译并冒称旧 worker。2.49 的已有离线证据不等于所有设备空间状态或完整硬件验收通过。

## 报告核对结果

| 问题 | 当前处理与回归 |
|---|---|
| procfs boot_id 返回 0 字节 | 仅作为可选诊断，记为 unavailable 后继续；真实 USB、协议、机型、序列号与版本错误仍停止 |
| UAC 后旧 jobs ACL 锁死 | 新任务显式保留实际用户 SID；Windows 提供“说明与记录 → 修复旧任务目录权限”，独立修复历史目录，保留原文件和执行标记 |
| 原厂 2.01 与参考镜像仅四字节不同 | 精确核对 0x82ae / 0x82b6 / 0x82ee / 0x82f6 的 45 → 52；完整 SHA 命中报告 8b5ae0ac…6c63，其余字节仍须符合完整镜像校验 |

兼容范围仍限于 DAT2/DAT3 四个有效的 16 位创建/写入时间字；没有采用报告建议的每目录项 11 字节宽泛归一化。原始备份、写前绑定和写后整分区回读始终使用原始字节。

本案例保留原时间字段后的 pin 写入为 **145 个窗口 / 9,351,168 字节**，比报告旧补丁的 146 个窗口少写 0x8000 的 4 KiB FAT 目录块；其余窗口内容相同，0xf80000 校验块仍最后写入。原始 pin SHA 为 24506fed…09b0，canonical SHA 为既有 266479f9…9fdb3。完整值、断言与证据见[分析报告](docs/RC4-FIELD-REPORT.zh-CN.md)。

用户报告记录了 rc1 加本地补丁后的备份、pin 写入、2.01 冷启动读回和菜单升级至 2.30；未测试完整恢复 2.01。这些是**用户报告的历史真机结果**，新 rc4 原生软件验收与待做的相机验收分别记录。

## Windows 安装

下载 A7CR-Firmware-Studio-1.1.0-rc4-Windows-x64-Setup.exe 或完整 portable ZIP，先与同版 SHA256SUMS.txt 核对。无需另装 Python。便携版解压到新目录；安装版正常卸载旧版、保留任务数据，再安装到空目录。启动后运行“软件自检”，确认版本为 1.1.0-rc4。

GUI 以普通用户运行，设备维护通过可见 UAC 执行。若旧 jobs 拒绝访问，使用原用户普通启动新版，从“说明与记录”执行权限修复；不要删除旧 jobs 或重放任务。修复只处理本机目录，不连接相机。

普通相机与临时服务身份 **054C:0336** 分别需要 WinUSB。报告观察到普通身份 **054C:0E86**、单个 USBSTOR 接口，无 MI_xx；这是该机身当时的观察，识别仍需真实产品名 ILCE-7CR、MSC 接口和稳定序列号。使用“驱动诊断”和“准备服务模式驱动”，按 [Windows 详细说明](docs/WINDOWS.zh-CN.md)通过 Zadig 绑定实际目标。安装程序不自动替换驱动。

包包含运行时、USB 库、两种 updater、验证公钥和 Sony 原始 2.01 DAT。Windows 包未进行 Authenticode 签名。任务记录在用户 LocalAppData 的 A7CR Firmware Studio/jobs；卸载保留备份和用户新增文件。

## macOS 安装

适用于 **Apple Silicon、macOS 14+**。下载 A7CR-Firmware-Studio-1.1.0-rc4-macOS-arm64.dmg 并核对同版清单，将 App 拖入“应用程序”，推出 DMG 后启动，运行“软件自检”。包已包含运行时与 Sony 原始 2.01 DAT，无需安装 Python 或 Homebrew。

本版采用 ad-hoc 签名、未 Apple 公证。若系统拦截，对已经核验的本应用在“系统设置 → 隐私与安全性”选择“仍要打开”。Mac 使用可见 Terminal/sudo 和 POSIX 所有权路径；共享 boot_id 与 FAT 兼容逻辑相同，Windows ACL 修复入口不适用于 Mac。

## 功能与固件

| 功能 | 实现范围 |
|---|---|
| 识别与备份 | 实时绑定机身，保存两份完整 updater 原始备份与操作证据 |
| 安装或修正研究 updater | 均要求实时版本 2.01 与已审阅的源镜像；安装时另校验所选研究 DAT；按变化窗口写入并整分区回读 |
| 已有 pin 后升级 | 重新读取确认指定 pin、实时版本低于目标后制卡；例如 2.20 → 2.30，不再重复 2.01 限定的安装操作 |
| 准备升级卡 | 验证机型、区域、签名、BCD 版本与全部加密块；独立读卡器复制并回读 |
| 恢复原厂 2.01 | 恢复原厂 updater、准备版本标记、Sony 原始 DAT 制卡，再由机身菜单更新 |
| 核验原厂文件 | 比较 /system、/cp、/usr 共 1,050 个官方普通文件，整机功能另行验收 |

自定义 **2.30**（用户称 2.3）单独发布为 firmware-v2.30，适用于 ILCE-7CR / region 0。DAT 大小 **1,140,252,120 字节**，SHA-256：

248f4032381a81dd64796dabc6a1cf3f44d339856f5dd0bd603b7c7ab2e311d7

研究说明标为 GR3X Positive/Negative cube 版，槽 3/4 为 Ricoh Negative / Positive；签名和离线检查不证明画面效果，详见 [2.30 使用说明](docs/FIRMWARE-2.30.zh-CN.md)。软件更新不修改该 DAT 或包内 Sony 原始 2.01 DAT。

再次连接时以实时版本为准。若已是 2.30，不能沿直接升级路径重刷同版，也不能重复仅允许 2.01 的 pin 安装/修正。恢复 updater、修改 dat4、复制卡或匹配普通文件，均不单独代表完成原厂 2.01 恢复。

## rc4 App 源码与验证

rc4 App 的发布候选为 [5597eb186095e1cebbdc67838d828fa598219599](https://github.com/solomontsao/a7cr-fully-unlocked/commit/5597eb186095e1cebbdc67838d828fa598219599)，[两平台原生构建](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48046949260)和三智能体验收通过：Mac **290 passed / 12 skipped**，Windows **301 passed / 1 skipped**，各 **105 subtests passed**。Mac 实际 DMG 与 Windows 1,171 文件安装卸载通过，两平台 174 项源码和固定资产一致。详见验收记录中的原始证据、跳过范围和首轮失败记录。

两平台由同一源码构建。完整平台 source ZIP 包含 Git checkout 省略的三项固定大资产；GitHub 自动生成的 Source code ZIP 不包含它们。构建方法、固定输入和依赖见 [BUILD.md](docs/BUILD.md)。本版原生构建结果、实际测试计数、跳过项及多智能体复核见 [rc4 验收记录](docs/RC4-VALIDATION.zh-CN.md)及同版 validation ZIP。

新 rc4 未进行相机 USB、真实 UAC/sudo 人工交互、卡升级或完整恢复验收。原生 OS 进程与权限测试、模拟协议、报告离线重建和用户历史真机结果均分别标注。[rc3 历史验收](docs/RC3-VALIDATION.zh-CN.md)与既有 Release 保留。

技术路径参考 [QAQLeonard/a7c2-tools](https://github.com/QAQLeonard/a7c2-tools)，A7CR 资产与协议边界以本仓库实际检查为准。见 [第三方许可说明](licenses/NOTICE.txt)及随包许可证。
