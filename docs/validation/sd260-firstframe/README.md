# A7CR 2.60 应用与视频回归索引

**本目录记录 v8 revision 2 的离线研究。没有可安装的 2.60 DAT。** 需要在电脑上核对六槽样例时，请先看[使用与验证指南](../../FIRMWARE-2.60-FIRSTFRAME.zh-CN.md)。

这里的“发布”指软件生成并交出一代颜色数据。“节拍”来自宿主调度，不能换算为真实摄像帧或毫秒。

## 三种结果如何解读

| 证据 | 已经观察到的结果 | 仍需区分的情况 |
| --- | --- | --- |
| 连续启动 | [10 份记录](cold.zh-CN.md)中，5 份各发布 3 代，4 份有首代进度，0 份取得最终软件结果 | [延长观察](continuous.zh-CN.md)见到第 4 代发布、回调返回与节点归还，仍未见 LUT 写出 |
| 组件回归 | 引导和消息 74 项、分段联测 50 项、单卡读取等 44 项，共 168 项。联测中 40 项获得匹配的软件结果 | 预期的拒绝、停止或保持未知也可以符合用例要求。不能把这 40 项加到连续启动结果中 |
| 硬件验收 | 本组没有使用相机或实体卡 | 机内通信、持续视频、服务退出、硬件实际采纳与复位均待独立确认 |

## 新的桌面实现

[双进程队列](relay.zh-CN.md)分别核对六槽自定义与六槽清零，共 12 项。每项要求两个读者各自复制并归还数据。[四段输入](planes.zh-CN.md)与[独立进程检查](isolate.zh-CN.md)分别检验选槽一致性和超时后的资源归属。

只计算[接收端双向消息](bus.zh-CN.md)，稳态流量为强制刷新的 43.67%。[三进程联测](chain.zh-CN.md)另计入应用侧消息后，两条通道合计减少 51.17%，同时往返次数增加。[处理器复核](arm.zh-CN.md)记录两种独立构建、70 组双端结果和另行运行的 120 组三进程结果。接收端仍是桌面程序。

## 按问题查找

| 问题 | 相关记录 |
| --- | --- |
| 应用启动后能否直接读卡或选色 | [启动前提](launch.zh-CN.md) · [挂载与事件](appready.zh-CN.md) · [选槽与首代发布](exchange.zh-CN.md) |
| 如何区分诊断进度和最终结果 | [输入撤销](cold.zh-CN.md) · [会话复核](exchange-review.zh-CN.md) · [进度与消费](progress-review.zh-CN.md) · [嵌套通知](notify.zh-CN.md) |
| 服务返回后还能否使用缓冲区 | [读取与恢复](stream.zh-CN.md) · [迟返](fsys.zh-CN.md) · [静止条件](quiescence.zh-CN.md) · [回收判断](drain.zh-CN.md) |
| 回调返回时是否已有视频任务 | [回调与队深](activity.zh-CN.md) · [双节点身份](video-pair.zh-CN.md) · [回调和归还](video-returns.zh-CN.md) |
| 为什么较短窗口停在第 3 代 | [调度与截点](dispatch.zh-CN.md) · [计时器子任务](timer-hold.zh-CN.md) |
| 第 4 代发布后发生了什么 | [连续观察](continuous.zh-CN.md) · [视频批次](batch.zh-CN.md) · [Gamma 输入](gamma-input.zh-CN.md) · [准备状态](fields.zh-CN.md) · [交互时间线](timeline.html) |
| 如何看待传输量和资源预算 | [色表与回执](colour.zh-CN.md) · [复位边界](colour-edge.zh-CN.md) · [暂停策略](colour-budget.zh-CN.md) · [代码与工作区](resources.zh-CN.md) |
| 怎样核对电脑上的六槽样例 | [制作与复核](prepare.zh-CN.md) · [工程配对](pairing.zh-CN.md) · [成品包核验](portable.zh-CN.md) |

## 在自己的电脑复核

当前公开说明使用仓库根目录的 `scripts/verify_public_docs.py` 核对。历史整树校验清单只对应原始存档。文档核验不重做应用回放或硬件测试。

## 数据出处与完整性

以上数字来自已有的离线记录，本次整理没有重新测量。不同窗口有各自的输入和终止条件，即使观测对象相同，也不能将分段结果拼成一次完整启动。

[引导与消息记录](messages-tests.xml.gz) · [分段联测记录](joint-tests.xml.gz) · [单卡读取记录](stream-tests.xml.gz)
