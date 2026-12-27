本次独立离线动态审阅通过了 route 1、参数 21 下“Gamma 两次不可用、终止清退、可用原生输入、自定义重新发布”的完整观察序列。真实原 collector 经超时后完整返回，源租约和 collector 只在其 body 实际返回后归还。随后真正的原生代次和下一自定义代次都完成发布与独立帧 oracle 检查。此结论不包含相机启动、硬件超时时长、ISP 完成或通知消费者完成。

[执行脚本](review_route1_terminal_ownership.py)的 SHA-256 为 `d6d4fbbeee05435712f5788933b3ebeebda1ed5a37e61c5469773d1c2ba6ea4a`；[完整结果](review-route1-terminal-ownership.json)的 SHA-256 为 `b2202cf745a2e021f6fa1f49075a5e072e7b16ab601671b420c1728d457c19a8`。脚本在冻结后的源码上独立执行，不计入主 pytest 的 20 项或 AP／CP 联测的 2 项。

| 实际阶段 | 动态结果 |
| --- | --- |
| 自定义代次 1 | 原父任务和两个工作者实际返回，阶段 `[1,1,0,0,1]`；Gamma 不可用，没有成功应用或发布 |
| 原生替代代次 2 | 经原 IRQ／handle 10／原接收器重排两个工作者，阶段 `[6,6,0,0,6]`；只重试一次 |
| 原生替代仍不可用后 | 再经真实恢复队列退役，`epoch=0/source_phase=5/recovery_pending=1`，源租约仍保留 |
| 真实被拒备用负控 | 原公开备用入口实际进入，未执行原 body、未发 `0x200`、未调用 `ns_collector_return`，状态与输出不变，不能借拒绝释放源租约 |
| 终止主 body | 原 `Wait(0x3A,0x1000200,ALL,4)` 真正阻塞、到期并返回 `-50`；原诊断完整执行；后续原 `Wait(0x3A,0x100,ALL,4)` 真实返回 `0`；body 及包装器真正返回后释放该源租约 |
| 新可用原生代次 3 | 真正新父任务与两个工作者生成阶段 `[6,6,0,6,6]`，备用／main 完成实际应用并发布；活动源、epoch 和 `recovery_pending` 归零 |
| 下一 5207 自定义代次 4 | 原准入把 `native_only` 从上代记录值 1 重置为 0；两个真实工作者产生 `[1,1,0,1,1]`，备用／main 发布，最终 `native_only=0/recovery_pending=0` |

超时观察不是宿主提供 Wait 返回。源绑定夹具执行原 `0x5F0498` 初始化计时堆；真实 Wait 把当前任务挂入原事件队列与计时堆，任务状态为 `0x2A`，待运行任务为空。模拟器在原 `0x5F5928` 入口让出执行，以明确声明的 `perCPU+0x40=1` 和保存的 IRQ 使能上下文给计时服务运行机会。五次原 `0x5F0950` 推进原堆与时钟，原 `0x5F462C` 到期回调在 **`0x5F46A8`** 写任务返回字 `0xFFFFFFCE`，并由原代码重新入 ready 队列；之后恢复原 switch 的真实指令和 Wait epilogue。中间没有提供事件 `0x200`、任务结果、ready 回执或 Wait 成功返回。

独立脚本另行设置只读代码与内存观察，不依赖实现方 `driver.report()` 的结论。它核对首个 switch 观察点的阻塞队列／堆状态、五次 tick 的输入与时钟、真实到期写入 PC、恢复时任务已 ready、原 switch restore、两个原 Wait 返回、诊断实际返回，以及 body 的实际控制流返回。`0x4DD55A` 的原栈中保存返回地址由观察器动态读取；只有原 `POP {...,pc}` 已转移到该真实返回地址，才允许 collector、publication source 与 lifecycle source lease 清零。三个归还字段的实际写入 PC 均在 JSON 中保留，未发现提前归还。

原有事件位完整保留。本次 SetFlag 之前为 `0x1004100`，外部明确输入为 `0x1000100`，真实 OR 后仍为 `0x1004100`；五次 tick 均保持该值。原 body 随后在返回地址 `0x4DD3C7`、`0x4DD4BB` 对应的真实 SetFlag 调用中分别加入 `0x800` 和 `0x1000`，最终为 `0x1005900`。这时 actual apply bits 和 publication epoch 都仍为 0；`0x800` 不能视为 ISP 完成或成功发布回执。独立观察还禁止终止主 body 访问两个当前 Colour 银行、两个外层 Gamma 银行及内层 Gamma 区域，本次没有发生这些读取或原消费者调用。

原生及自定义的完整 1,620 字节私有载荷均由原 `0x749C94` 实际复制，逐字节匹配独立 `compact_expansion_oracle`：

| 私有帧 | epoch | SHA-256 |
| --- | ---: | --- |
| 新可用原生 | 3 | `47d14c08aef25f743ac7b46303522a160f3c686edead3ea7e4be8065dfcccde9` |
| 恢复后的 5207 自定义 | 4 | `76511ac1931826e897a35220a6630119986fc0e73c6d710b2d564f7d570785e9` |

银行再次复用后，旧原生帧的独立私有载荷与 epoch 保持不变；旧帧因代次过期，在三个主入口和五个备用构建／上传调用点中全部被拒，均没有读取当前银行。两个当前新帧各有 generic reader、frame readiness 及真实 `0xB2BF54` 准备函数正控，取得和归还的读者计数逐项核对。正控的可选原生 helper 输入全部关闭，因此不把它描述成硬件上传。

源清退并不等于所有资源已释放。原 `0xB443D8` 诊断实际分配并通过原 `0x564D50` 将两块新增 62 字节缓冲提交到 descriptor `0x1CF7B80`。独立脚本记录真实分配、descriptor lookup 和提交返回，随后遍历该原生队列，确认这两块 node 实际在链上且载荷未变：

| 新增诊断缓冲 | 原生链节点 | 状态 |
| --- | --- | --- |
| `0x1C35918` | `0x1C35900` | queued，未消费、未释放 |
| `0x1C35898` | `0x1C35880` | queued，未消费、未释放 |

自定义代次 4 成功后再次核对，两块仍在该原生链中。队列还包含其他既有或后续节点，本审阅没有声称整个队列只含这两块。宿主 allocation tracker 对两块仍记作 `allocated`；报告的 `queued` 来自原生入队返回与实际链成员证明，没有改写 tracker 来制造完成。既有 20 字节外部通知也保持入队、消费者未执行。原生和自定义私有帧按审阅目的保留，因此 `all_notification_resources_returned=false`。

| 绑定源码 | SHA-256 |
| --- | --- |
| `tools/native_recipe/cp_route1.c` | `af74d5fbb8e0066f2bce4135102ecb9f30ea189c00c92d2d0c70876eb3ad6e01` |
| `tools/native_recipe/cp_route1.py` | `bd8459b5cdb34edd4833b322ca5fd10023c62ec72e5357ce9e7f5f92be4d3331` |
| `tests/sd260_route1_support.py` | `78eef0794bf1340450baf1451589c4cc0965c560da468007195f0259ad0c6c16` |
| `tests/sd260_route1_profile.py` | `308a2914384a84eb12fb0e358c00ccf690048e400f9b3d5379fcdad451378dc2` |
| `tools/native_recipe/cp_kernel_probe.py` | `6d7b3547c74cd8453e361b7072ca890ba9a15b6c9268c93a77e43370de5c43e5` |

执行前后全部绑定源码一致；原 CP、R2 BIN、普通 BK4 参数块与 24 个组件构建摘要均保留在 JSON 中。严格 R2 CP 组件与 `Route1Session.expected(raw)` 生成的 AP 数据窗口是本回放的已验证输入，脚本不执行 AP 文件事务或跨处理器传输。外部 route 输入在原初始化前提供；完整参数启动、完整冷启动、真正相机定时 IRQ 绑定和墙钟超时时长均未建立。没有相机、USB、SD、联网、安装包生成或硬件输出操作。

在主项目同一离线 Python／Zig 环境中，设置固定 CP、普通参数归档及 Zig 缓存环境后，可从仓库根目录运行：

```sh
PYTHONDONTWRITEBYTECODE=1 "$ROUTE1_PYTHON" -B \
  docs/validation/sd260-routing/review_route1_terminal_ownership.py \
  --output /tmp/route1-independent-terminal-ownership.json
```

本次是一个独立终态序列；其中的 tick、边界、负控、原生和自定义代次，以及旧帧的八次拒绝均不转换成主 pytest 用例数。route 3／0／2、全部视频读者、通知消费者和机身硬件仍须各自的证据。
