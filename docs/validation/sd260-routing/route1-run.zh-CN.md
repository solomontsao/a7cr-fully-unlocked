Route1 当前冻结源码的完整统一主回归通过：20 项，0 failure、0 error、0 skip。

本报告只绑定一次从当前源码重新构建的 `route1-final.xml`；此前开发运行、缓存诊断和独立审阅均不并入本次 20 项计数。

JUnit SHA-256：`637c2ebbe7d1372c1043aeecedd4f626efba3ebc0dd3107fa26076916e208ab1`。执行用时 536.932 秒。

本轮修改限于 Route1 support、oracle 和主测试。CP Route1 C/Python 与参数初始化 profile 均保持原摘要，八个旧 sourcepins 逐项匹配。七个测试相关源码与 kernel 依赖在运行前后摘要一致，完整值见[源码冻结](route1-source-freeze.json)和[完整结果](route1-run.json)。

不可用 Gamma 的终态通过真实原生路径完成：`5F0498` 初始化原时间堆；原 Wait 以 ALL mask `0x1000200`、timeout 4 挂入事件／时间堆并把当前任务置为 `0x2A`。前四个原生 tick 保持阻塞，第五个经 `5F0950 → 5F1858 → 5F462C` 写出 `-50` 并重新入 ready 队列。随后恢复真正 `5F5928` switch、Wait、诊断和完整主 body，原 source-return 路径归还 source lease 与 collector。

timer IRQ slice 的 `perCPU+0x40=1` 与独立 I 清零上下文是明确声明的既有离线调度输入，恢复 Wait 前 nesting 已还原为 0。tick 的墙钟长度与相机 IRQ 绑定未验证。没有注入 `0x200`、Wait 返回、任务归还、stage、writer ticket 或硬件 ACK。

后续原 body 的第二个 ALL Wait（mask `0x100`）真实返回 0。外部 SetFlag mask `0x1000100`、原 body 的 `0x800` 和 `0x1000` 均记录实际 caller 与完整 flags；终态 flags 为 Wait 期间原值 OR `0x1800`，期间始终没有 `0x200`。原 `0x800` 事件不计为 ISP 成功回执：终态 actual apply bits 和 publication epoch 都仍为 0。

两种路由的不可用场景均先验证原生恢复代次的银行、sealed 数据和真实 `0x749C94` 私有帧等于独立原生展开 oracle，再以真实 5207／参数 21 输入发布下一自定义代次，并保留原生帧验证跨代内容不变。一般取消／输入指针错误四项也逐项验证原生替代及后继自定义帧。

当前组件构建为 24 个组件、143 个 fragments、26438 字节组件代码，未扩大原 RX 映射。范围和每个组件摘要均保留在 JUnit 与 JSON。

既有外发 host-queued 模型及原生诊断队列的消费者没有执行，也不声称其缓冲已经归还。本结果是严格 R2 的离线功能回归；不含设备操作、完整参数模板冷启动、真实 AP 服务闭合、硬件输出验收或 DAT 生成。独立审阅由 root 另行绑定与整合。
