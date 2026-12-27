本次独立审阅的两项离线动态验证均通过。范围是 route 1、运行时参数 21、NC 槽位的一代完整父任务／工作者，以及收集器入口拒绝、等待 main 和真实队列推进；不代表完整冷启动、全部视频路由或机身验收。

执行脚本为 [review_route1_pending.py](review_route1_pending.py)，完整结果为 [review-route1-pending.json](review-route1-pending.json)。结果文件 SHA-256 为 `7292a74866c7ef69db26bcdc52a7c4fc6cae7fd721e1370992eac2f636ab0133`；脚本 SHA-256 为 `657046b1ec5b8c67c5109fc951e97cb79623ebefb39aea206ed2630812aae8e7`。该脚本独立执行两个场景，不是主 pytest 套件的重跑，不增加其 JUnit 用例数。

| 场景 | 直接动态检查 | 随后的真实推进 |
| --- | --- | --- |
| main 先于备用到达 | 完整工作者返回后，正确请求的 main 在 BUILDING 阶段被拒；G／P／L 全块、原生 busy／saved、银行选择器、完整 Gamma／Colour 银行及封存展开数据均保持不变；未执行原生 main body、未调用 source-return、未发事件 | 原 IRQ `0x4D6CB4` 排入 handle 12 的 28 字节记录；原接收器 `0x510240` 经队列 `0x1A694F8` 执行一次真实备用和一次真实 main |
| 备用已返回、等待 main | 当前 writer 保留时，错误请求 main、重复备用、外来备用逐次进入公开回调；每次均保持上述状态和输出，且无原生 body、source-return 或事件副作用；新读者被拒 | 同一原 IRQ／队列／接收器执行真实 main，备用原生 body 总次数保持为一次 |

两个场景都没有写入候选的成功回执、phase、writer、选择器或输出。原生父任务与两个工作者实际执行，source lease 和代次由被测代码产生。脚本只提供既有的外部调度事件 `0x1000100`；route 1 所需的 `0x200` 均观察到由真实备用收集器产生。队列记录由被测 IRQ 路径写入，脚本只把实际记录交给原接收器。阶段输入、模拟任务切换和平台服务仍属于离线夹具。

每个场景最终均观察到真实备用和 main body 各执行一次，各自到达完整 body 的 source-return 边界，合计两次。writer return 计数只增加一次，epoch／source lease／recovery pending、publication 中的读者／writer／待处理代次／source／collector／frame-copy 归属及活动入口栈归属均归零，13 个原生 busy 字与 saved busy 也均为零。被拒入口不贡献这些完整返回观察。

这里没有采用“备用返回后两个银行都回零”的假设。拒绝前后的选择器以当时实值逐项比较；真实备用已经推进的银行状态不被脚本回滚。两个成功场景均经原始 `0x749C94` 复制实际帧，再验证帧的 epoch 与完整 1,620 字节私有载荷。实际载荷和独立 `compact_expansion_oracle` 的 SHA-256 均为 `668df64f35b376ea9f54644cf6b26ec481778d89ef86ad980dbfa65642e84918`。

源租约归还与外部通知的完成分开记录。每个场景仍有一条 20 字节通知，分配记录保持 `queued`，其内容未变；宿主只在既有精确调用边界提供传输接收返回 0。消费者没有执行、通知没有释放、原生跨任务服务契约没有得到验证。两项通过不能解释为全部资源已归还、全系统静止或硬件完成。

执行前已逐项核对实现方提供的冻结摘要，执行后脚本再次确认所绑定源码未变：

| 源码 | SHA-256 |
| --- | --- |
| `tools/native_recipe/cp_route1.c` | `af74d5fbb8e0066f2bce4135102ecb9f30ea189c00c92d2d0c70876eb3ad6e01` |
| `tools/native_recipe/cp_route1.py` | `bd8459b5cdb34edd4833b322ca5fd10023c62ec72e5357ce9e7f5f92be4d3331` |
| `tests/sd260_route1_support.py` | `78eef0794bf1340450baf1451589c4cc0965c560da468007195f0259ad0c6c16` |
| `tests/sd260_route1_profile.py` | `308a2914384a84eb12fb0e358c00ccf690048e400f9b3d5379fcdad451378dc2` |

结果还绑定原始 CP、R2 BIN、普通 BK4 参数块、完整组件构建摘要，以及直接调用的恢复、帧和审阅脚本。输入是本地固定原始 CP 与已经存在的明文普通参数归档成员；运行未连接设备，也未构造安装包。`Route1Session.expected` 构造并逐字节验证的 CP 组件输入是本审阅的明确前置条件；本脚本不执行 AP 文件事务或 AP／CP 传输，其结果不能替代独立联测。

在已安装原项目依赖与 Zig 0.13.0 的 Python 环境中，设置 `A7CR_NATIVE_CP_SOURCE`、`A7CR_ROUTE1_PARAMETER_ARCHIVE`、`A7CR_THUMB_ASSEMBLER=zig` 及项目使用的 Zig 缓存目录后，可从仓库根目录运行：

```sh
PYTHONDONTWRITEBYTECODE=1 "$ROUTE1_PYTHON" -B \
  docs/validation/sd260-routing/review_route1_pending.py \
  --output /tmp/route1-independent-pending.json
```

本次没有独立重跑取消、资格变化、不可用 Gamma 的终止释放、NC→5207 第二代完整数值 oracle、route 3 公共逻辑回归或 route 0／2；这些须由各自对应源码的动态结果支持。主套件中的尚未结束或失败检查不因本报告而变为通过。后续源码变动需重新绑定并复验受影响场景。

最终冻结后再次实际执行两项独立场景均通过，执行前后源码一致；本次绑定 support 78eef0794bf1340450baf1451589c4cc0965c560da468007195f0259ad0c6c16。最终完整结果 SHA-256 为 7292a74866c7ef69db26bcdc52a7c4fc6cae7fd721e1370992eac2f636ab0133。这次复跑替代此前夹具版本的动态绑定，场景数量仍单列为两项，不增加主 JUnit 数量。
