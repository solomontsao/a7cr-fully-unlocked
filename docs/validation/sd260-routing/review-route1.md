# 路由 1 候选独立审阅

**状态：最终冻结源码在本报告限定的离线 CPU 组件范围内通过。** 主回归为 20 项通过，AP 关联回放为 2 项通过，均为零失败／错误／跳过；下列独立场景另外列示，不混入这 22 项。CP 双源码未变，support 冻结为 `78eef079…`。独立布局、原页表、体内取消和有限等待均已在冻结后实际重建／重跑，并核对执行前后源码；[绑定检查](review-route1-final-binding.json)还确认其与最终两项等待窗口的 24 个组件地址、长度及字节摘要全等。真实 AP／CP IPC、独立 ISP 完成／复位、全部视频入口、SDK 阻塞取消及机身恢复仍未验收。审阅没有运行相机、USB、联网或制作安装产物；已冻结的 AP 体积结论与本项 CP 路由审阅分别绑定。

| 当前审阅源码 | SHA-256 |
| --- | --- |
| `tools/native_recipe/cp_route1.py` | `bd8459b5cdb34edd4833b322ca5fd10023c62ec72e5357ce9e7f5f92be4d3331` |
| `tools/native_recipe/cp_route1.c` | `af74d5fbb8e0066f2bce4135102ecb9f30ea189c00c92d2d0c70876eb3ad6e01` |
| `tests/sd260_route1_support.py` | `78eef0794bf1340450baf1451589c4cc0965c560da468007195f0259ad0c6c16` |
| `tests/sd260_route1_profile.py` | `308a2914384a84eb12fb0e358c00ccf690048e400f9b3d5379fcdad451378dc2` |

当前设计由实际备用 collector 先取得完整阶段与写权限，再由实际主 collector 继续同一代；两者之间保留源租约及写票据。备用的原生 getter、前处理、merge、relay 必须各自真实返回，主流程仍须完成两个原生 apply 与最终发布检查。函数返回只代表软件执行经过相应边界，不是 ISP 硬件完成。

## 已核对的原始来源

本轮直接读取的原 CP SHA-256 为 `1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c`。下表为原始应用指令的静态核对，不等于候选已动态通过。

| 来源 | 可核对结论 |
| --- | --- |
| `0x4DDB24` 原备用入口 | 原函数栈帧共 48 B；`0x4DDB2E` 把实际入参 `r0` 保存到 `r8`，`r9` 绑定 `0x173DD98` |
| `0x4DCE08` 原主入口 | 原函数栈帧共 64 B；主 getter 调用点的 `r5` 为 `0x173DD98` |
| [原发布包装器](../../../tools/native_recipe/cp_publication.py) | 原包装器另用 32 B；当前布局下，备用忙位局部包装的入口 SP 差值为 `32+48+32=112`，备用 getter 返回观察为 `32+48+8=88`，无局部压栈的 stage 入口为 `32+48=80`，主忙位包装为 `32+64+32=128` |
| `0x4DDC44/0x4DDC8C/0x4DDC98/0x4DDCF6` | 分别调用原 Gamma getter、前处理、merge、relay；前处理 `0x8C9A6A→0x8C7100` 会改写工作状态及计数，不能当成无副作用查询 |
| `0x4DDB6E..0x4DDBBE` | 备用请求不匹配仅进入诊断后再合流，并不退出原函数；身份拒绝不能只依赖这个比较 |
| `0x4DDBBE/0x4DDD20/0x4DDD26` | 原备用会清 event `0x2B/0x40`、设置 `0x3A/0x200` 并再次设置 `0x2B/0x40`；完整原 body 的重复执行具有可观察副作用 |
| [原生命周期](../../../tools/native_recipe/cp_lifecycle.c)、[恢复](../../../tools/native_recipe/cp_workers_recovery.c) | 普通恢复检查实际父返回、双 worker 返回、13 项真实 busy、活动 collector、写者与 frame copy；它不会把 `busy=0` 当作阶段成功 |

本轮已把实际生成的主／备用包装器与对应汇编逐字节比对：进入原 body 前的栈帧仍为 32 B；实际原入口 SP 分别由备用局部门 `+112`、getter 返回观察 `+88`、stage 桥接 `+80` 和主忙位门 `+128` 还原。备用原前处理消费 `r0`，merge／relay 保存并消费 `r0/r1`，当前 stage 桥接没有漏掉原第三、第四参数。入口 SP 是调用作用域的一部分，仍需配合实际 request、epoch、唯一 collector 和写权限；这些静态计算不替代跨任务动态验证。

普通参数初始化来源已单独冻结在[接口证据清单](interfaces.zh-CN.md)中。当前 `sd260_route1_profile.py` 的参数块摘要、九个原构造器位置、四项 initializer 和 RAM 范围与保存来源相符；对象由原 `A900A2` 构造。其 route 是夹具在初始化前提供的条件，并在初始化后恢复原参数数据库；这不构成完整参数启动、设备启动或实际机身路由选择证明。

## 独立静态产物核对

本次重新执行仓库内的[独立布局脚本](review_route1_layout.py)，分别调用原严格 R2 组件构建器和当前 route 1 组合构建器，捕获编译器产生的真实 ELF 后用 section／symbol 表及 Capstone 核对；没有依靠实现方报告中的长度作为唯一证据。编译前后相关源文件摘要一致。[完整结果](review-route1-layout.json) SHA-256 为 `078c32589ec38ab76d0117f5c9c0660365713a3a47844e1cf5db7ef0507622e1`，保留构建参数、逐段与逐组件摘要、原汇编迁移和入口 SP 的独立指令核对。八段起址、limit、alignment 由审阅脚本独立固定，并检查整个固定 gap 的原字节均为零。

| 新增段 | 实际起址 | 含填充字节数 | 实际对齐 | 区间剩余 |
| --- | --- | ---: | ---: | ---: |
| C 公共函数 | `0xC2FCF0` | 494 | 4 | 34 B |
| 汇编及迁移函数 | `0x125D20` | 440 | 2 | 40 B |
| 主忙位门 | `0x124B70` | 138 | 2 | 6 B |
| 主入口门 | `0x12478E` | 110 | 2 | 4 B |
| 等待主流程资格 | `0x124CA4` | 182 | 2 | 22 B |
| stage 桥接 | `0x10D4A0` | 94 | 2 | 2 B |
| 等待资格收尾 | `0x1260D0` | 46 | 2 | 2 B |
| 原 residual reuse 桥接 | `0x125FB0` | 42 | 2 | 38 B |

`0x12478E` 是最终 ELF 的实际 section 起址，`sh_addralign=2`；110 B 代码确实装入 114 B 区间，没有额外的四字节对齐损耗。全部组件共 26,438 B，原同条件构建为 24,768 B，既有代码预留共 26,752 B；314 B 总余量分布在多个位置，不能视作一段可连续使用的空间。段内填充、旧入口跳板和迁移函数均已计入。143 个补丁碎片没有重叠，所有 image 的完整字节都存在于对应碎片中。原组件的 172 个命名入口全部保留，当前另有 `nc_claim`；该检查证明入口存在，不单独证明所有行为等价。

三项 publication adapter 与 Gamma builder 都从原始源文件的指令表达式重建，使用候选当前 callback 表在新地址重新汇编，逐字节匹配产物；旧入口的 `B.W` 目标也独立反汇编核对：

| 原函数 | 当前旧入口 | 迁移目标 | 完整迁移字节数 |
| --- | --- | --- | ---: |
| `np_prepare_no_tail` | `0x10DDB4` | `0x125E20` | 36 |
| `np_upload_return` | `0x10DDA0` | `0x125E50` | 16 |
| `np_residual_reuse_branch` | `0x10DDB8` | `0x125FB0` | 42 |
| `nc_gamma_builder` | `0x127F90` | `0x125E70` | 46 |

所有新增代码位于原文件零区、既有 RX 页内；ELF 没有新增可写运行时 section、未解析重定位或越出所属 section 的函数。本次还重新执行原启动／页表生成回放，共记录 414,400 条指令，得到[原页表回放结果](review-route1-mmu.json)，SHA-256 为 `c908dee38e0749e57674b600cf0b3efd31cdc3dc8cf731187825359a40c98c69`。候选的两个映射碎片与此次生成所用碎片逐项匹配，全部新增代码所在页的结果为 `AP=7、XN=false`。原描述符分配、注册和页表写入实际执行；启动锁、硬件准备及缓存／TLB 边界仍由宿主建模。共享可写状态／快照页继续为 XN。该离线检查保留硬件 MMU、真实缓存／TLB 与初始化后长期存续未验收的边界。

## 已完成的窗口验证与平台前提

根审阅者在最终 support 上重新独立执行并冻结了[两项等待窗口测试](review-route1-pending.zh-CN.md)：完整双 worker 返回后，BUILDING main 先到被整 body 拒绝，再由实际 IRQ／handle 12／原接收器执行备用与主；备用已完整返回的窗口中，错误主请求、重复备用和 foreign 备用分别保持状态与输出，再由同一真实队列路径只执行主。每个成功场景原备用和主 body 各一次、source 完整返回各一次、writer return 只加一次，实际 `0x749C94` 帧载荷与独立 1,620 B 展开 oracle 全等。这是两个独立场景，不加入主 pytest 用例计数；它们不覆盖取消、资格改变或不可用 Gamma 终态。最终结果 SHA-256 为 `7292a74866c7ef69db26bcdc52a7c4fc6cae7fd721e1370992eac2f636ab0133`，source before／after 均绑定 `78eef079…`。其 24 个组件的地址、长度及代码摘要与本轮独立静态重建逐项一致。

本审阅在最终 support 上重新执行了[一项半套结果体内取消场景](review-route1-active.json)，SHA-256 为 `1eacbfb1bded8b42e2e63406151685b5b52e4deda4785c1282b6208c41d31f74`。执行脚本为 [review_route1_active.py](review_route1_active.py)，摘要为 `730dd4113ae58ab503e241d3cbba9ecd417fdee2079de401c2c119872c1d35c3`，执行前后源码一致，24 个组件也与上述报告全等。该场景同样单列，不计入主 pytest 数量：

1. 参数 21、NC 的实际父任务和双 worker 返回后，执行真实备用并在 `n1_return(component=1)` 入口暂停。原 Gamma getter 已返回 `0x203FBF8`，传来的真实入口 SP 为 `0x300FE000`，观察回执尚未写入；此时两银行 selector 的实值为 `[1,1]`。
2. 在另一实际测试栈 `0x300AC010` 上执行同请求备用、同请求主及 foreign 备用，分别核对 G／P／L、busy、两 Colour 银行、两外层 Gamma 银行、两内层 Gamma 银行与两 sealed 银行的完整字节不变，未执行相应原 body、完整 source-return 或事件。没有把相同 epoch／request 当作同一次调用。
3. 通过原取消 API 撤销资格后，writer、源租约和活动入口仍持有；取消前后对原 IRQ 入口的实际调用都没有排入恢复。恢复原暂停上下文，让真实备用完整返回，才看到 writer 清退、活动入口清零和首错 42。源租约仍保留，selector 仍为暂停时 `[1,1]`，余下前处理／merge／relay 均未执行，旧代没有发布。
4. 后续原 handle 10 队列完整重跑两个 worker，实际执行顺序为 Colour→Gamma，得到原生阶段 `[6,6,0,6,6]`；原 handle 12 再执行真实备用和主，epoch 2 发布后归还源租约。实际 `0x749C94` 帧复制的 1,620 B 载荷与独立原生展开 oracle 全等，SHA-256 为 `47d14c08aef25f743ac7b46303522a160f3c686edead3ea7e4be8065dfcccde9`，并确认它不同于已取消的自定义 NC 载荷。

这项场景的 source 完整返回共三次，分别来自失败备用、恢复备用和恢复主；成功 writer return 只加一次。失败 writer 撤销到恢复提交之间的读者隔离没有在此场景主动探测，不能从最终帧正确反推该间隙已经安全。初稿曾在审阅脚本中错误假定 Colour selector 未推进；该次退出单独留档为审阅断言错误，未计通过或归因于候选。最终场景仅比较实际暂停值，不回滚任何 selector。

最终[独立恢复读者审阅](review-route1-recovery-readers.zh-CN.md)已在 support `78eef079…` 上重跑，结果 SHA-256 为 `4082804d99d4999f3c05f5505f7b12ef615cac7a3b8a6cd8d957d28d84053042`。本审阅实际逐项核对其 source before／after／current 与 24 个组件，均和本轮构建一致。范围为 route 1、参数 21、已有 NC 旧帧，再分别对 5207 备用完整返回后的代次注入真实取消、配置变化和 route 变化；这些是三个独立场景。

三个场景各有七个检查点：备用返回而 writer 持有、失败 main 返回而 writer 清除、replacement 排队、首个 worker 返回、双 worker 返回、新备用返回及新 main 提交。失败保留在恢复提交前维持；七点各实际调用三个主读者入口和五个备用构建／上传调用点。每个场景 56 次、合计 168 次旧帧调用均被拒，未执行原 consumer body，也未读取当前 Colour、外层 Gamma 或内层 Gamma 区域。第七点的拒绝来自旧帧已过期。旧私有帧载荷保持不变，新原生代次 3 的 1,620 B 实际帧与独立 oracle 全等，并有当前帧及原 `0xB2BF54` 的正控开放。

报告另有六项开门负控，证明去掉相关门控后观察器能检测当前 bank 读取；这些负控不能算作候选正常通过路径。独立 owner 场景则在原 getter 返回前暂停，于另一实际测试栈分别执行错误主请求、同请求主与同请求备用，确认原 body／source-return 没有执行，writer 和源租约没有被归还。它没有制造硬件 task identity。这些场景及调用次数不折算进主 pytest 数量，也不扩大为全部读者或真实多核调度覆盖。

本轮条件回放沿用已存在的精确宿主队列边界：`LR=0xA48CEB、identity=0x807A0020`，原 20 B 分配由 `allocated` 变为 `queued`，宿主提供返回 0。报告逐条确认 payload 不变且仍为 `queued`，明确写出 `native_service_contract_verified=false`、`consumer_executed=false`、`service_completion_supplied=false`、`freed=false`。真实消费者及释放路径没有执行。源租约和 writer 归还不能代表这类通知已完成，更不能据此宣称真实 AP／CP 服务、完整启动、全系统静止或 ISP 完成。

## 原有限等待终态的独立动态验证

最终 support 没有修改 CP 候选，而是补齐原有限等待所需的时间堆和明确的离线调度输入。本审阅额外实际执行[终态观察脚本](review_route1_terminal.py)，[结果](review-route1-terminal.json) SHA-256 为 `b79b2f5ceda1349c0b11f2e0a92a5dbde7b72bbfda7be4463084a7988e332d3a`，执行脚本 SHA-256 为 `4ca21e7c02f9d51240c2b601f0cc144f2f3c3fc76c48d6ff3c9031ae954b9071`。该项为 route 1、运行时参数 21 的一个独立场景，执行前后源码一致，不增加主 pytest 用例数。

1. 原父任务及双 worker 两次返回不可用 Gamma：首次阶段为 `[1,1,0,0,1]`，唯一原生 replacement 为 `[6,6,0,0,6]`。进入 `epoch=0/source_phase=5` 后，备用公开入口仍被拒，未执行原 body、未贡献 source-return，源租约保持持有。
2. 外层只读观察器从调用前开始核对原 `0x5F0498` 实际执行一次，perCPU 时间堆指针由零变为原静态堆，原 initializer 产生 `[0,0,1,0,0x1B2A00C]`。原 main 的第一 Wait 实际为 `(0x3A,0x1000200,ALL,4)`，原堆插入一次；在第一次 `0x5F5928` 到达时，原任务已经挂入事件等待链、未就绪，collector 和 source lease 均仍持有。
3. 既有事件实值为 `0x1004100`，原 SetFlag 接收外部 `0x1000100` 后仍为 `0x1004100`，没有清掉 worker 原有的 `0x4000`，全程也没有补入 `0x200`。离线夹具只额外声明一次模拟中断嵌套 `perCPU+0x40=1`，使用保存的 I-clear 上下文运行五次原 `0x5F0950`，随后恢复该字段为零及原 Wait 上下文。它没有写入时间堆节点、task 结果、候选回执或输出。
4. 五次原 tick 期间，事件位和全部 source／collector／writer／reader／frame-copy 资源保持原等待时实值。第五次经原 `0x5F1858→0x5F462C` 生成 `-50`，原 `0x5E8F10` 就绪入队各一次。第二次到达 `0x5F5928` 时原任务已就绪，随后原 switch 与 Wait epilogue 实际继续执行；没有跳过原 switch 或伪造 Wait 返回。
5. 原 main 看到真实 `-50` 后执行一次原 `0xB443D8` 诊断并真正返回原 body。第二次 Wait 实际为 `(0x3A,0x100,ALL,4)`，返回 `0`。原 body 随后保留 `0x800`（LR=`0x4DD3C7`）及 `0x1000`（LR=`0x4DD4BB`）两次 SetFlag，最终事件实值为 `0x1005900`。三个真实 SetFlag 入口及两个真实 Wait 均由外层独立观察器核对。
6. 原 body 完整返回后才到达一次真实 source-return，源租约、collector、writer、reader 及 frame-copy 归属归零；publication epoch 与 CPU actual-apply bits 始终为零。**原 `0x800` 在 apply bits 为零时仍会发出，不能作为独立 ISP 完成回执。** 诊断 ring 的消费者没有运行，通知资源、真实 AP／CP 服务和物理时间仍未验收。

这个场景在明确的离线调度模型内关闭了此前未初始化时间堆导致的终态回放缺口。它不提供 tick 的物理单位、真实 IRQ 绑定、设备调度保证或整机恢复结论。

另一个[独立终态归属审阅](review-route1-terminal-ownership.zh-CN.md)继续验证该终态后的完整帧与资源归属，结果 SHA-256 为 `b2202cf745a2e021f6fa1f49075a5e072e7b16ab601671b420c1728d457c19a8`。我已实际核对该报告的最终 source before／after／current 和 24 个组件。它在原终态完整返回后，经实际父任务与双 worker 发布原生代次 3，再由普通 5207 槽发布自定义代次 4；两次实际 `0x749C94` 的 1,620 B 帧分别与独立 oracle 全等，旧原生私有帧仍保留，过期读者被拒。此为独立归属序列，不增加主用例数量。

该序列还核对了两块 62 B 诊断缓冲确实链接在原生 ring 中：原 native submit 返回 0，但消费者未执行、两块均未释放；宿主 tracker 的 `allocated` 与原生 ring 的 `queued` 分开记录。即使新的自定义代次已经成功，诊断 ring 消费与资源回收仍不能由 source lease／writer 已归还推导。


本审阅直接读取最终 `route1-final.xml` 与 `route1-link-final.xml`，分别确认实际 20／2 个 testcase、零失败／错误／跳过。主回归耗时 536.932 秒，原 JUnit SHA-256 为 `637c2ebbe7d1372c1043aeecedd4f626efba3ebc0dd3107fa26076916e208ab1`；关联回放耗时 197.761 秒，原 JUnit SHA-256 为 `e266a060eaab6d75d61ab2a94f8e6ce2be98ded7e09fc6b7a812314b98af8a71`。最终归档路径和压缩字节摘要由发布 manifest 另行绑定。

历史开发轮的 11 通过／9 失败，以及随后 `route1.xml` 的 19 通过／1 失败，仅保留为开发记录，不描述当前冻结结果。后者原 `0x5F4D28` 的有限模型缺口已经由最终主回归和上述独立终态序列实际关闭，没有通过注入 `0x200` 或制造 Wait 成功返回关闭。


## 可移植复跑入口与原等待源检查

[布局／MMU](review_route1_layout.py)、[半套结果体内取消](review_route1_active.py)和[终态等待观察](review_route1_terminal.py)均已作为独立脚本放入仓库。输入通过环境变量提供，不含绝对本机路径或原始固件数据。使用项目相同依赖及 Zig 0.13.0，设置 `A7CR_NATIVE_CP_SOURCE`、`A7CR_ROUTE1_PARAMETER_ARCHIVE`、`A7CR_THUMB_ASSEMBLER=zig` 及 Zig 缓存目录后，从仓库根目录运行：

```sh
PYTHONDONTWRITEBYTECODE=1 "$ROUTE1_PYTHON" -B \
  docs/validation/sd260-routing/review_route1_layout.py \
  --output /tmp/route1-independent-layout.json \
  --mmu-output /tmp/route1-independent-mmu.json
PYTHONDONTWRITEBYTECODE=1 "$ROUTE1_PYTHON" -B \
  docs/validation/sd260-routing/review_route1_active.py \
  --output /tmp/route1-independent-active.json
PYTHONDONTWRITEBYTECODE=1 "$ROUTE1_PYTHON" -B \
  docs/validation/sd260-routing/review_route1_terminal.py \
  --output /tmp/route1-independent-terminal.json
```

[原等待源检查](review_route1_wait_source.py)及[57 条原指令断言结果](review-route1-wait-source.json)已经独立执行通过，但属于静态证据：原 `0x5F0498` 不消费调用参数，通过 `MPIDR & 3` 建立 perCPU `+0x38` 的时间堆；CPU 0 才初始化计数及空堆。原 `0x5F0950` 同样不消费调用参数，每次依其堆计数推进一次，由 `0x5F1858` 调用节点中的 `0x5F462C`，后者生成 `-50` 并执行原 `0x5E8F10` 就绪入队。Wait 与 tick 要求的 perCPU `+0x40` 状态相反，且都要求各自入口 I 位清零；离线驱动必须分别声明调度上下文并恢复它。这里没有查明 tick 的物理时间单位，不能把原第五参数 4 写作毫秒，静态链本身不能代替上述实际动态序列。

## 路由 1 的验收约束与覆盖范围

1. **同代调用身份。** 实际 request、源租约、epoch、写票据和真实入口 SP 必须共同限制可执行的原 body；`collectors==1/2` 或相同 request 单独都不足以证明调用身份。完成备用后进入的错误主请求只能归还自己的引用，不得撤销等待主流程的写票据。
2. **资格拒绝完整传播。** 持久 busy 只保存真实 worker 状态。主阶段再次检查 ready、route 或源身份失败时，独立 getter、prepared 与 apply 门也必须关闭，不能丢弃局部 hold 后继续消费。验证应比较拒绝前后所有 getter/apply 计数及 selector，而不只检查最终 published epoch。
3. **备用不得重复副作用。** 同代重复、晚到、foreign 备用不得再次消费或改写 Gamma，也不能重复执行候选新引入的事件、通知与原前处理。须统计实际原函数及外发边界，不能只观察返回位不变。
4. **两段间隙可继续或清退。** 实际备用完整返回、主缺席时，真实 IRQ 与原队列必须能继续主流程；取消、准备失效、请求变化或主失败时，应在全部真实 body 返回后隔离旧代并进行原双 worker 的整套恢复。不能以长期保留 writer 绕过恢复，也不能提前清 selector 或租约伪装恢复。
5. **拒绝不是完成。** 新 wrapper 若在入口拒绝而跳过原 body，必须分别处理自身 collector 引用归还和 source 完整返回回执。不得无条件进入 `ns_collector_return(completed=1)`。尤其要在 native-only 第二次失败后的 `epoch=0/source_phase=5` 窗口，证明被拒备用仍保留租约，真实完整主返回才释放。
6. **保留原非 1 路径及完整数据。** route 3 等原主路径必须保持正确，Gamma/Colour、展开数据、sealed 快照和真实 frame payload 要有独立输出对照；NC→5207 两代只检查 stage/epoch 不能证明颜色内容和旧 frame 保留。
7. **分段代码完整计账。** 新增 RX 尾部必须按最终 ELF 的真实地址、`sh_addralign`、填充及 section 长度计账，不能把未对齐声明起点当作实际可用起点。迁移的原 adapter 要在新地址重新汇编其 PC 相对指令，并核对旧入口的转发目标、全部原入口、零区、碎片互不覆盖和既有映射权限。分拆不能漏计 padding、stub 或原函数语义。

上述条目是验收约束，不能把条目数折算为测试数量。最终冻结的布局／原 MMU、两项等待窗口、半套结果体内取消及原有限等待终态已取得明确范围的实际证据，组件和源码绑定由 [review_route1_binding.py](review_route1_binding.py) 在不需要私有输入或 CPU 回放的条件下核对。已通过的完整主套件、关联回放和其他恢复场景仍各用自身结果计数；上述独立报告不扩大为全部视频读者、真实多核服务、ISP、SDK 取消或设备恢复验收。
