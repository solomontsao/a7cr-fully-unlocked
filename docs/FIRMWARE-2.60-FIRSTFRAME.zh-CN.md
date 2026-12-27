# A7CR 2.60 六槽滤镜使用与验证指南

**当前交付适用于电脑上的制作、复核和离线回放。没有通过发布验收的 2.60 DAT。** 2.70 仍停用，已安装者按[仓库首页的停用提示](../README.md)保留现场。无需连接机身、插拔卡片、安装驱动或启动既有更新工具。请勿把工具包或其中的文件用于刷机、回退或清卡。

[下载 macOS 与 Windows 共用 ZIP](examples/sd260/A7CR-2.60-R2-firstframe.zip) · [制作与换槽的完整命令](validation/sd260-firstframe/prepare.zh-CN.md) · [验证目录](validation/sd260-firstframe/README.md) · [双平台工作流](../.github/workflows/sd260-firstframe.yml)

## 1. 确认版本和材料

| 项目 | 本轮要求 |
|---|---|
| 目标机型 | A7CR，2.60 研究分支，六个自定义槽 |
| 文件 | `A7CR6.BIN`，v8 revision 2，191,452 字节，24 个标签视图 |
| 制作输入 | 有六套原生基底的 `.a7crproject`。首次选随包的 `input/six-slot-r2.a7crproject` |
| 可替换的单槽输入 | 新包导出的 `Slots/slot-01.json` 至 `slot-06.json`，包含完整原生配方和残差 |
| 操作环境 | 本地 Python 3.12 和标准库。macOS 终端或 Windows PowerShell，支持离线运行 |

**后续如有获准安装的 2.60 版本，先备份原工程并同步制作、验证新的 R2 BIN。** v6、v7 和 v8 revision 1 均不接受。旧版 Studio 默认导出可能不符合目标，请检查实际产物。只改扩展名、版本字段或槽标签无法迁移旧配方。此包提供命令行制作器和浏览器引导页，本轮未新增原生安装器或从 DCP／CUBE 直接联合拟合四部分的功能。

先核对下载的 ZIP。假设在 ZIP 所在目录，macOS 用 `shasum -a 256 A7CR-2.60-R2-firstframe.zip`，Windows 用 `Get-FileHash .\A7CR-2.60-R2-firstframe.zip -Algorithm SHA256`。预期 SHA-256 如下，字母大小写不影响比较。

```text
2c77cc429c176f7a42ec8b6e76b8c39c82ba010dc22860801b0c34a7d2771e5a
```

## 2. 从零制作与复核

把整个 ZIP 解压到一个新的本机文件夹。确认 `prepare-r2.pyz`、`R2-review.pyz`、`Start-R2.html` 和 `input` 在同一层。双击 `Start-R2.html` 可按系统和操作生成相应命令。页面只显示命令，需要在这个文件夹中打开终端执行。只运行适合自己系统的一组。

### macOS

```sh
python3.12 -I -B -S -X utf8 prepare-r2.pyz --project input/six-slot-r2.a7crproject --output set-01
python3.12 -I -B -S -X utf8 prepare-r2.pyz --verify set-01
python3.12 -I -B -S -X utf8 R2-review.pyz check set-01/A7CR6.BIN --compare input/A7CR6.BIN --expect pair
```

### Windows PowerShell

```powershell
py -3.12 -I -B -S -X utf8 .\prepare-r2.pyz --project .\input\six-slot-r2.a7crproject --output set-01
py -3.12 -I -B -S -X utf8 .\prepare-r2.pyz --verify set-01
py -3.12 -I -B -S -X utf8 .\R2-review.pyz check .\set-01\A7CR6.BIN --compare .\input\A7CR6.BIN --expect pair
```

制作与复核均应显示 `checks_passed=true`、`format_version=8`、`native_contract=2`、`views=24`、`camera_io=false`、`install_authorized=false`。第三条命令中 `--expect pair` 要求每槽均带原生配方和残差表。`--compare` 逐槽列差异，原样复现时应为六槽相同。原始示例的 BIN SHA-256 为 `c5588630336ee2585cd1d33421581933f1f42084a88626edae27d2956a8176f3`。

## 3. 修改、恢复和排错

完整命令见[六槽制作与复核](validation/sd260-firstframe/prepare.zh-CN.md)。先做出 `set-01`，之后每次从保留的工程输入，换一个全新的输出目录。每次完成后用 `--verify` 加目录名核对整个目录。

| 意图 | 操作及核对 |
|---|---|
| 换入另一槽 | 选择 `set-01/Project.a7crproject`，使用 `--slot "5=set-01/Slots/slot-03.json" --strength 5=75 --output set-02`。第 3 槽的基底进入第 5 槽，目标槽保留自身名称和图像。确认 24 个视图仍符合命名意图 |
| 调整强度 | `--strength 5=75` 设置第 5 槽 75%。检查量化提示和各槽原生／残差状态。非零输入强度可能因舍入失去实际效果 |
| 保留基底并全部清零 | 从原工程用 `--reset-all --output set-reset`。预期 `active_mask=0`、`full_reset=true`。此时不使用 `--expect pair` 检查 |
| 恢复全部基底 | 从 `set-reset/Project.a7crproject` 用 `--full-strength --output set-restored`。此操作恢复到 100%。如需恢复原先的 75% 或撤销换槽，应直接使用换槽前保存的工程 |
| 只有 BIN | 用 `R2-review.pyz check` 或[单文件检查页](tools/A7CR-2.60-check.html)检查。单独 BIN 无法还原所有量化前的值 |
| 命令出错 | 确认使用 Python 3.12，已完整解压，在含两个 pyz 的目录运行。输出目录不能已存在。不要混用整套命令和单槽参数，同类参数对同一槽只写一次。保留中断目录，另建一次输出 |

分享自制工程前请检查标题、源文件名、转换记录和槽名。`--verify` 校验文件之间的一致性，不会自动隐藏个人信息。BIN 也包含标签。保留原始工程、槽封装、核对记录及校验值。清零文件只能说明生成的六个活动槽为空，无法证明机身恢复到任何固件版本。

## 4. 从开机到视频回调，进展到哪一步

[全量镜像与 A7R5 参考方案的差异](validation/sd260-firstframe/exchange.zh-CN.md) · [完整验证清单](validation/sd260-firstframe/README.md)

提供的分区资料中，应用属于 **A7CR Studio 2.11**。本轮把它与项目已有 2.53 和停用的 2.70 分开比对。参考 A7R5 将发送、接管和显示状态分层，保留 A7CR 的原始选色消息和六槽 R2 契约。所有实验均在电脑上完成，镜像和设备专属资料没有打进工具包。

| 路径 | 可以复核的结果 | 仍需验证 |
|---|---|---|
| 应用引导 | 逐版比对 13 个组件。联通到应用初始化，记录服务顺序和消息。能区分服务返回与真正出现媒体事件 | 机内调度、内核队列接收者、挂载实际就绪、完整 UI 启动 |
| 交付快照 | AP 在虚拟介质核验 R2、构建独立快照。CP 就绪后，测试通道交付提案，原选色消息仍为 12 字节 | 同一机身两端的启动顺序、实际 IPC、异常关闭和重开 |
| 首次软件发布 | 10 份连续启动基准中 4 份有首代进度，0 份有最终消费结果。另行调度的 50 项联测中 40 项完成软件返回 | 机内持有、实际消费及独立 ISP 结果。不能拼接两组计算“真机成功率” |
| 后续视频 | 延长观察下，自定义和清零各发布到第 4 代。首次主辅节点归还，均未见 LUT 写出。其后 3 批共 6 个节点未归还 | 视频主体与真实快照归属、第 5 代 Gamma、所有异步入口、长期无积压 |
| 恢复 | 分离超时、退出和可安全复用的状态。迟到回调、未归还引用和未知回执均不触发成功 | 被阻塞 SDK 的实际退出证明、机内异常切换、断电恢复与无卡回退 |

完整的 168 项处理器回归由 74 项消息与进度、50 项两端联测及 44 项流式读取组成。通过表示程序对给定输入表现符合预期，包括正确拒绝和未完成的情形。连续启动发生在测试提供的外设和调度条件下。详见[第四代与视频](validation/sd260-firstframe/continuous.zh-CN.md)、[字段追踪](validation/sd260-firstframe/fields.zh-CN.md)、[批次归属](validation/sd260-firstframe/batch.zh-CN.md)和[阻塞回收](validation/sd260-firstframe/drain.zh-CN.md)。

## 5. 怎样看待 4.25 倍传输

使用包内 `evidence.html` 在本地改变场景。固定六槽负载下强制刷新写 102 张表，最低裸写 24 张，每张 1,620 字节，因此比值是 4.25。带独立接收、持有、撤销和复位记录的稳态模型，计入额外核验后从 165,240 B 降至 59,760 B，减少 63.83%。连续复位时核验本身可能使总量增加。

**机内端尚无独立 ISP 完成与复位回执，当前不能启用该复用策略。** 缺少独立接收能力时，模型仍需要完整的 165,240 B。延长视频实验中实际写出为零，不能算作节省。工作区哈希、队列返回和软件代号均不能代替硬件回执。[成本计算与反例](validation/sd260-firstframe/colour.zh-CN.md)

## 6. 发布条件

2.70 的排队现象只提供了风险线索。其对照中首批消息未见出队，队深到 8，和 2.60 的路径有差异。尚未排除引导、媒体、队列或退出问题的共同影响。**不要通过复装 2.70 进行对照。**

在批准新的 DAT 前，还需完成真实机内适配并独立复核以下项目。

- 确认同一启动会话的机内 IPC、介质所有权、所有读取者和原生选色的实际消费顺序。用整套链接图、栈峰值和常驻内存验证预算。
- 分别证明主辅视频对象的生命周期和颜色快照归属，验证迟到、重复、错代、撤销、第二次冷启动、换槽、清零与恢复。不以复制或事件返回替代消费。
- 由接收端证明上传完成、保持、静默丢失、复位、重新上传与隔离。测量包含回读和复位的实际传输量。
- 在经批准的测试条件下另行验收阻塞、缺卡、读卡失败、关机和异常恢复，核对菜单、显示、拍摄和文件。现场验证保留用户报告的 4K/60、非 S35、NC 槽条件，分别检查屏幕与原始录像。

本阶段到电脑验证为止。请勿依据较早版本的安装说明自行推断 2.60 的刷入、恢复或救援步骤。
