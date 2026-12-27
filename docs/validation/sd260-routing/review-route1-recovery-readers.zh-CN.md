本次独立动态审阅通过了三种真实故障下，“备用已推进银行、main 资格失败并归还 writer、真正原生整套重新生成及提交”之间的读者隔离，并另行通过了同 epoch／request、不同实际入口栈的资源归属审阅。全部结果绑定最终冻结的 route 1 源码与支持夹具，不沿用早先单取消序列作为本轮验收。

[执行脚本](review_route1_recovery_readers.py)的 SHA-256 为 `1b1687ae778a62e89c183a0c50f23bfc7d5f7efcffbd36c82ed29e0e397bb521`；[完整结果](review-route1-recovery-readers.json)的 SHA-256 为 `4082804d99d4999f3c05f5505f7b12ef615cac7a3b8a6cd8d957d28d84053042`。这是三个各含七检查点的独立恢复序列，以及一个独立入口栈归属场景；不增加主 pytest 用例数，也不替代 AP／CP 联测或设备验收。

| 故障名 | 在完整真实备用返回之后提供的输入 | 七检查点 | 实际 consumer 拒绝调用 | 门控负控 |
| --- | --- | ---: | ---: | ---: |
| `cancel` | 调用真实 `nl_cancel(failed_epoch)` | 7 通过 | 56 | 2 检出 |
| `configuration` | 配置输入 `0x1AD2E99=0x80`，失败 main 返回后恢复原有效输入 | 7 通过 | 56 | 2 检出 |
| `route` | 原路由输入从 1 改为 3，失败 main 返回后恢复为 1 | 7 通过 | 56 | 2 检出 |

每个序列均先经完整原生父任务、两个工作者、备用和 main，发布 NC 代次 1，再由原始 `0x749C94` 复制并保留其私有帧。随后开始 5207 代次 2，等待真实工作者及备用完整返回才施加上述故障。原 IRQ 排入 handle 12，原接收器执行失败 main；之后 handle 10 的原生恢复父任务排入两个真正的工作者，创建 native-only 代次 3，再由真实备用、handle 12 接收器和 main 完成提交。没有写入 phase、writer、失败保留、成功回执、选择器或输出银行来推动这些步骤。

三种故障各自取得下列同一组动态结果，完整 JSON 按明确 fault 名分别保留记录：

| 检查点 | writer epoch | 失败保留代次 | 已发布代次 | 对旧代次 1 私有帧的八个入口 |
| --- | ---: | ---: | ---: | --- |
| 代次 2 备用已返回 | 2 | 0 | 1 | 全部拒绝 |
| 失败 main 完整返回，writer 已清除 | 0 | 2 | 1 | 全部拒绝 |
| 原生代次 3 已排入两个工作者 | 0 | 2 | 1 | 全部拒绝 |
| 第一个原生工作者已返回 | 0 | 2 | 1 | 全部拒绝 |
| 两个原生工作者均已返回 | 0 | 2 | 1 | 全部拒绝 |
| 原生代次 3 备用已返回 | 3 | 2 | 1 | 全部拒绝 |
| 原生代次 3 真正提交 | 0 | 0 | 3 | 旧帧因代次过期仍全部拒绝；新原生帧正控通过 |

前六个受保护窗口均直接验证 `np_read_try` 与旧帧 `np_frame_ready` 拒绝。writer 清除没有开放读者：真实失败 main 归还路径写入的 `P.reserved=2` 一直保留到代次 3 成功提交。新原生准入、工作者返回及备用返回均未提前清除该字段。每种故障的失败 main 也都没有进入原 Gamma／Colour getter 或两个实际 apply。

每个检查点实际执行三个主入口 `0xB2BFA4`、`0xB2BF1C`、`0xB2BF54`，以及五个备用构建／上传调用点 `0x486880`、`0xB1CC62`、`0xB1CC92`、`0xB1CAE4`、`0x4AB75A`。三个序列合计 168 次真实入口拒绝，其中故障及替代中的六窗口合计 144 次，提交后旧帧因代次过期被拒 24 次。主入口均到达原 readiness 与 publication 准入并采取原拒绝路径；备用调用点均经过原互斥与帧准入，未执行 builder／uploader。读者计数、拒绝／归还计数和互斥归属逐项校验。

这些拒绝调用期间，独立只读观察禁止任何目标 CPU 对当前两个 Colour 银行、两个外层 Gamma 银行及内层 Gamma 区域的读取，也禁止原 getter、构建器与上传器进入。本轮均未发生。因此结论来自实际 consumer 行为；writer 清零、旧帧载荷保持或 selector 不变都不是单独的通过依据。覆盖限定为上述八个入口，`all_reader_coverage=false`。

每种故障还各有两个独立门控负控，分别在 writer 仍持有，以及 writer 已清除但失败保留仍在的窗口中执行。它们只在私有模拟器临时把 `np_read_try` 的四个入口字节替换成立即返回 1 的 Thumb 指令，故意开放 generic reader；独立审阅必须在进入任何 native consumer 之前以“Generic reader crossed a failed or active publication”断言检出。六个负控全部检出，随后逐字节恢复原代码并清理对应翻译缓存；owner／reservation／success 字段从未被写入，原代码字节、状态和旧载荷均核对还原。负控产物不作为候选 CP 保存或导出。

三种故障均实际观察到代次 2 备用返回后的 Gamma／Colour selector 为 `[0,0]`，相对于先前发布的代次 1 已经推进；失败 main 保持该实际值。原生代次 3 的备用随后把两者推进为 `[1,1]`。脚本没有要求失败状态回零，也没有回滚任何 selector。

旧 NC 代次 1 的完整私有载荷和 epoch 在所有检查点及后续银行复用中保持不变。故障期间它没有绕过全局门；代次 3 提交后也因过期而被拒。新原生帧通过原 `0x749C94` 复制完整 1,620 字节，逐字节等于独立 native 展开 oracle，并与旧 NC 及失败 5207 的自定义载荷均不同：

| 实际私有载荷 | SHA-256 |
| --- | --- |
| 保留的 NC 代次 1 | `668df64f35b376ea9f54644cf6b26ec481778d89ef86ad980dbfa65642e84918` |
| 成功提交的原生代次 3 | `47d14c08aef25f743ac7b46303522a160f3c686edead3ea7e4be8065dfcccde9` |

每个序列在初次 NC 发布后和最终原生提交后，各有 generic reader、当前帧 readiness 和真实 `0xB2BF54` 准备函数的动态正控，分别观察读者取得与准确一次归还。正控的可选原生 helper 全部关闭，不声称硬件上传。拒绝场景则提供启用 helper 的输入，证明拒绝不是由输入关闭 helper 导致。帧 readiness 与原平台表就绪字节均是明确声明的外部输入，publication 归属字段由目标代码产生。

独立入口栈场景在真正备用任务的 `np_alternate_native` 入口暂停，此时 epoch／request 为实际代次 1／`0x1357`，writer 与 collector 均由真实代码持有，入口 SP 为 `0x300FE000`。在另一私有测试栈 `0x300AC000` 上，分别运行错误请求 main、相同 request／epoch 的 main，以及相同 request／epoch 的备用公开入口：三次调用均保持完整 G／P／L、saved busy、13 个 busy 字、selector、所选完整 Gamma／Colour 银行及 sealed 展开载荷不变；没有进入原 body、发事件或贡献 source-return，也没有读取当前银行。

同一另一栈的原 IRQ 也未排入任务或归还原任务的 writer／source。它只由真实 `nl_source_try` 记录 `source_pending_tick=0x1358`、`source_pending=1` 和 `source_denied+1`；脚本逐字核对仅这三项拒绝记录变化，其他资源和输出保持一致。随后恢复真正 owner 的原上下文，备用完整返回后仍保留 joint writer 和 source；真正 main 完整执行才发布并释放。原备用和 main body 各一次，完整 source-return 观察共两次，writer return 只增加一次。该场景提供的是模拟任务交错与实际 SP 身份检查，没有制造硬件 task ID，也不声称设备上的全部并行调度已验证。

三种恢复序列最终 epoch、source lease、recovery pending、writer、失败保留、readers、collector、frame-copy 和入口栈归属均归零，writer return 计数为两次真实成功发布的 2。`native_only=1` 在这些序列末尾仍记录上一 native 代次；本脚本不把该字段手工清零。后续真正新父任务恢复 custom 的独立证据见[终态归属审阅](review-route1-terminal-ownership.zh-CN.md)，其中原生代次 3 后由原准入重新设置自定义代次 4，`native_only=0`、阶段 `[1,1,0,1,1]`，实际 private frame 匹配 5207 oracle。

| 绑定源码 | SHA-256 |
| --- | --- |
| `tools/native_recipe/cp_route1.c` | `af74d5fbb8e0066f2bce4135102ecb9f30ea189c00c92d2d0c70876eb3ad6e01` |
| `tools/native_recipe/cp_route1.py` | `bd8459b5cdb34edd4833b322ca5fd10023c62ec72e5357ce9e7f5f92be4d3331` |
| `tests/sd260_route1_support.py` | `78eef0794bf1340450baf1451589c4cc0965c560da468007195f0259ad0c6c16` |
| `tests/sd260_route1_profile.py` | `308a2914384a84eb12fb0e358c00ccf690048e400f9b3d5379fcdad451378dc2` |

执行前后全部绑定源码一致；24 个组件构建摘要与终态独立回放逐项相同。原 CP、R2 BIN、普通 BK4 参数及所有直接依赖的摘要随 JSON 保留。运行只使用本地固定原 CP、严格 R2 BIN 与已经存在的明文普通参数成员，没有设备操作或安装包生成。`Route1Session.expected(raw)` 产生且逐字节核验的 CP 组件／AP 数据窗口是本审阅输入；AP 文件事务与跨处理器传输没有在本脚本运行。

每个场景仍保留一条 20 字节通知，宿主只在原有精确调用边界提供传输接收返回。消费者没有执行，通知未释放；旧／新私有帧也按审阅目的保留。因此 source lease 归零不等于所有通知或全部帧资源已归还，`all_notification_resources_returned=false`。不可用 Gamma 的真正原生超时清退、诊断环与后续 native→custom 恢复由[独立终态结果](review-route1-terminal-ownership.json)另行记录；两份独立序列不混入主 pytest 数量。

在与主项目相同的 Python／Zig 环境中，设置固定输入和 Zig 缓存环境后可从仓库根目录运行：

```sh
PYTHONDONTWRITEBYTECODE=1 "$ROUTE1_PYTHON" -B \
  docs/validation/sd260-routing/review_route1_recovery_readers.py \
  --output /tmp/route1-independent-recovery-readers.json
```

本报告没有验证 route 3／0／2、全部视频读者、完整参数启动、相机冷启动、实际硬件输出或全部通知服务。静态布局、正常等待窗口、主套件和 AP／CP 联测须各自取得对应源码的证据；本次通过不能代替它们，也不能作为安装许可或机身恢复证明。
