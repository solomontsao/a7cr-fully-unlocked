# A7CR 2.60 R2：路由与代码预算验证

[完整使用说明](../../SD260-ROUTE1-STATUS.zh-CN.md) · [本轮报告](../../FIRMWARE-2.60-ROUTING.zh-CN.md) · [Mac / Windows 指南](../../examples/sd260/R2-routing.zh-CN.md) · [汇总](summary.json) · [清单](manifest.json) · [平台接口边界](interfaces.zh-CN.md) · [电脑工具审阅](review-tools.zh-CN.md)

**这是电脑端验证记录，没有可安装 DAT。** 只接收 v8 revision 2；真实 AP / CP 平台通信、独立 ISP 硬件回执、全部视频服务、完整冷启动和阻塞 SDK 退出仍未验证。2.70 共性风险尚未排除，遵守[主分支公告](https://github.com/solomontsao/a7cr-fully-unlocked#readme)。

## CP 源码及验证证据索引

- [路由 C 实现](../../../tools/native_recipe/cp_route1.c)、[构建器](../../../tools/native_recipe/cp_route1.py)、[参数夹具](../../../tests/sd260_route1_profile.py)、[调度夹具](../../../tests/sd260_route1_support.py)、[参考计算](../../../tests/sd260_route1_oracle.py)、[主测试](../../../tests/test_sd260_route1.py)和[联测](../../../tests/test_sd260_route1_link.py)。
- [布局与可执行页](review-route1-layout.json)、[MMU 页表与映射](review-route1-mmu.json)、[原等待指令检查](review-route1-wait-source.json)、[绑定结果](review-route1-final-binding.json)和[本地重建方法](RUN-ROUTE1.zh-CN.md)。
- 五份独立 CPU 记录分别覆盖[等待主任务](review-route1-pending.json)、[执行中取消](review-route1-active.json)、[超时终态](review-route1-terminal.json)、[恢复期读取](review-route1-recovery-readers.json)和[终态资源归属](review-route1-terminal-ownership.json)。
- [归档审阅原始结果的公开副本](review-archive.json)、[47 项篡改测试与操作步骤](review-archive.zh-CN.md)、[路由 pytest 输出](route1-final.log)和[联测 pytest 输出](route1-link-final.log)。

## 路由与整套恢复最终验收

[路由主结果](route1-run.zh-CN.md)对应一次 fresh-build 完整运行：**20 项通过，0 失败、0 错误、0 跳过，536.932 秒**。[实际 AP 输出联测](tests-route1-link.xml.gz)另有 **2 项通过**。本阶段新执行 22 项；AP 组 90 项沿用相同冻结代码的完整结果，原始主结果和本阶段结果分别保存。

| 本阶段主回归 | 项数 | 实际范围 |
| --- | ---: | --- |
| 完整父任务、双 worker、两代发布 | 4 | route 1 / 3 × 参数 0 / 21，NC → 5207；完整 Gamma / Colour、sealed 与两私有帧 oracle |
| 未完成 worker 与持有读者 | 4 | 两路拒绝后，真实 worker / 读者归还再发布 |
| 同代、同请求、不同栈 | 2 | 正常与取消，不借用原 body 的 writer / source-return |
| 等待主任务窗口 | 4 | 正常、取消、配置变化、route 变化，原 IRQ / receiver 再生 |
| 一般整套恢复 | 4 | 两路真实取消或坏展开指针；原生替代后恢复下一代 custom |
| Gamma 不可用终态 | 2 | 两路有限重试、实际完整主返回、native → 5207 custom 与旧帧留存 |
| 实际 AP 输出联测 | 2 | 文件始终 R2，运行时参数 0 / 21；同 AP CPU 发布与分片，原样 CP 输入 |
| 本阶段合计 | **22** | 与既有 AP 组 90 项分别统计 |

[归档负控审阅](review-archive.zh-CN.md)、[机器汇总](route1-summary.json)、[完整清单](route1-manifest.json)、[源码冻结](route1-source-freeze.json)与[源和产物元数据](route1-metadata.json)绑定同一版本。主 JUnit 为 [tests-route1.xml.gz](tests-route1.xml.gz)，联测为 [tests-route1-link.xml.gz](tests-route1-link.xml.gz)。压缩归档移除了机器名、启动时间、文件位置和行号，保留用例身份、业务属性及耗时。原始与公开文件各自的 SHA-256 见[归档审阅](review-archive.zh-CN.md)及下表。

| 公开文件 | SHA-256 |
| --- | --- |
| `tests-route1.xml.gz` | `cc4498a47d6aee007946eb9ecc1b229ce59f4f842c622572927a5b79737c2831` |
| `tests-route1-link.xml.gz` | `31e389c06cfee2fc0967bd1f5c0d686fab8a20a66f625394aaee021e12aab1e6` |

[独立布局与调用域审阅](review-route1.md)、[等待窗口](review-route1-pending.zh-CN.md)、[恢复读者](review-route1-recovery-readers.zh-CN.md)和[终态资源归属](review-route1-terminal-ownership.zh-CN.md)分别统计独立场景，不增加上述 pytest 数量。三种资格失败各 7 检查点、每点 8 个真实 consumer，共 168 次调用均被拒且无当前银行读取；6 个临时开放门控的负控均被检测并恢复。独立终态还验证真实两次 Wait、五个 tick、完整 body 后归还、native 代次 3 → custom 代次 4 和未消费的诊断链缓冲。

原 timer IRQ nesting 和入口上下文是明确模拟输入。原主 Wait 实际返回 -50、0；原事件按 external 1000100、native 800、native 1000 的完整 OR 语义保留，未注入 200。**apply 回执为零仍可出现原 800 事件**，不能把它当独立 ISP 完成。当前 CPU 组件范围通过；真实时钟、平台中断绑定、AP 消费者、全部异步入口及 SDK 阻塞取消仍未完成。

标准库完整核对：

~~~sh
python -I -B -S docs/validation/sd260-routing/check_route1.py
python -I -B -S docs/validation/sd260-routing/review_route1_binding.py --output local-route1-binding.json
~~~

首条应显示 current_route_cases=22、current_application_cases=90、latest_fresh_cpu_cases=22、application_suite_rerun=false、independent_cpu_reports=5，全部硬件和 DAT 字段为 false。独立 binding 核对 24 组件的 VA / 长度 / SHA、原映射回放与实际审阅的 source before/after；不执行 CPU 或读取原始夹具。[本地 CPU 复现步骤](RUN-ROUTE1.zh-CN.md)说明必需参数归档和两平台环境变量。

## 发布快照的第二次独立执行

在 macOS ARM64 上从[发布快照](https://github.com/solomontsao/a7cr-fully-unlocked/commit/58439dc1d7cc7c22b76f707588384dc2bc92418f)重新运行[主回归](replay-tests-route1.xml.gz)和[实际 AP 输出联测](replay-tests-route1-link.xml.gz)，分别耗时 431.777 秒和 104.663 秒。20 项和 2 项均通过，业务证据与首轮归档一致。两次运行覆盖相同的 22 个用例，按 22 项统计。原有 AP 组 90 项没有重跑。

从仓库根目录使用下列命令，比较两次运行的公开归档。macOS 可将 `python` 换成 `python3.12`，Windows 可换成 `py -3.12`。CI 执行同一对照。命令读取两份已有的重跑归档，不启动模拟器。

```sh
python -I -B -S docs/validation/sd260-routing/check_route1.py --junit docs/validation/sd260-routing/replay-tests-route1.xml.gz docs/validation/sd260-routing/replay-tests-route1-link.xml.gz
```

[复验摘要](route1-replay.json)列出两组结果与独立报告的核对范围。[双目录 ELF 对照](review-route1-elf-paths.json)解释完整编译容器为何会随目录改变。比较组件时应核对实际运行段、地址、长度与摘要。

本次复跑的 MMU、57 条等待指令检查、等待主任务、执行中取消、终态超时和恢复期读者共六份报告与首次记录逐字节相同。[首轮终态归属](review-route1-terminal-ownership.json)与[第二轮终态归属](replay-route1-terminal-ownership.json)只有两块 62 字节诊断缓冲的摘要不同。每块在同一轮中的入队与恢复后摘要一致，两次运行的其他字段也一致。原始两轮只保存摘要，无法从中逐字节还原变化。

为定位差异，另做了两组各两次的终态回放。初次观察变化落在偏移 16–19。[带计数器观察的复核](review-route1-diagnostic-clock.json)中，变化落在偏移 16–20，均属于偏移 16–23 的 8 字节计数器字段。四次实际写入均与计数器读数右移一位后的值、入队内容及回放结束时的内容相符。每块其余 54 字节不变。以上是新增观察能证明的范围，无法据此确认设备时钟单位或未运行的消费者行为。

运行 `python -I -B -S docs/validation/sd260-routing/review_route1_replay.py` 会核对两次原归档的所有业务属性、每轮各自的缓冲摘要、其余全部终态字段和新观察证据。[独立重跑方法](RUN-ROUTE1.zh-CN.md)提供计数器观察脚本的用法。以上额外回放不增加 pytest 用例数。

## 已冻结的完整 AP 应用验收

保留的完整 AP 组件最终整组运行 **90 项通过，0 失败、0 跳过**；本阶段该组源码与机器码未变，没有再次运行这 90 项。不是从中间试跑拼接成功项。候选将 worker、撤销与恢复、快照发布和全部六个 AP 通信入口放入同一 ELF：无 LTO 32,344 B，32 KiB 窗口剩余 424 B；LTO 对照为 32,636 B。所有 15 个保留入口都在同一应用代码段，没有额外应用 BSS 或可分配数据段。

测试包括 213 条路径、71 项事务、提交标记前后恢复、取消与缺失上下文；正常往返和协议故障均从已经执行 worker 的同一 AP CPU、同一 ELF 调用通信函数。正常传输直接绑定实际 publisher 缓冲。迟到回执、期限、回绕、坏帧、分片校验正确但完整 Offer 已损坏、消费者超期、旧状态不得跨启动复用均有负控。

[独立审阅](review-size.zh-CN.md)另外核对 4 个构建、16 种字节偏移和跨页条件，共 **128 次摆放、1,536 帧、1,536 回执**。这些不加进 90 项 pytest 数量。[源码冻结](size-freeze.json)记录四个新增源文件和 16 个原编译输入；原输入保持不变。[构建资源](size-plain.json)记录实际代码、配置和内存边界。动态事务工作区为 33,812,912 B，完整 SDK 服务栈上界仍未知。

[上一阶段 184 项](../sd260-platform/README.md)与[此前 565 项](../sd260-handoff/README.md)本轮只核对历史文件和完整记录，**没有重新运行，不计入本轮测试数量**。

## 电脑端复核

在仓库根目录运行 Python 3.12。macOS 可用 python3，Windows 可用 py -3.12。命令不访问相机、SD 卡、USB 或网络：

~~~sh
python -I -B -S docs/validation/sd260-routing/check_routing.py
python -I -B -S docs/validation/sd260-routing/check_routing.py --list
python -I -B -S scripts/verify_sd_260_routing_tools.py
~~~

检查器逐项验证文件摘要、历史归档、用例身份和业务属性、候选体积、保留入口、共享 ELF 及工具包内容。全部硬件验收字段仍为 false。工具脚本检查 10 个文件、9 条摘要和 28 项命令，含错误输入与 Unicode 目录。

[Mac / Windows 工作流](../../../.github/workflows/sd260-routing-tools.yml)在研究分支每次 push 和手动运行时检查 macOS ARM64 / Windows x64，固定 Python 3.12.10。它重跑电脑工具、归档核对、独立绑定检查和 47 项负控，**不重跑需要本地原始夹具的 CPU 组件模拟**。结果应按源码提交查看 [Actions](https://github.com/solomontsao/a7cr-fully-unlocked/actions/workflows/sd260-routing-tools.yml)，不同提交的状态不能替代当前源码验证。 已发布核心提交 [900415e](https://github.com/solomontsao/a7cr-fully-unlocked/commit/900415ec95fe4c0a0e2e33c6ed82d259a1d4cc49) 的 [两平台 CI](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/50644553565) 已通过，两端各完成 28 项命令和 90 项归档核对；固定 Python 3.12.10、准备包摘要一致。[CI 摘录](ci-core.json)明确这不是在 CI 重跑组件模拟。

## 归档与重跑

[tests-size.xml.gz](tests-size.xml.gz)是完整 JUnit 的 gzip 归档，保留全部用例名、业务属性和耗时，只移除宿主名、绝对文件位置及启动时间。解压只需 Python 标准库。保留本轮路由和联测的精简 pytest 输出。原始固件、机身参数镜像、编译中间产物和包含本机身份的运行环境数据不随仓库分发。

重跑需要已经获准使用且已在本机的原 2.53 夹具；不从相机提取。环境和固定依赖见[上一阶段](../sd260-platform/README.md)。完整应用新增的测试模块为 tests/test_sd260_size.py。在设置该文档所列环境变量后执行：

~~~sh
python -B -m pytest -q -p no:cacheprovider -o junit_family=legacy --junitxml=local-size.xml tests/test_sd260_size.py
python -I -B -S docs/validation/sd260-routing/check_routing.py --junit local-size.xml
~~~

检查器按用例身份、全部业务属性比较，不以宿主耗时或机器名要求逐字节相同。失败、跳过、重复用例或改变的组件证据均拒绝。源码 pin、归档摘要与独立 CPU 回放用于复现，不能认证机身状态或硬件实际完成。

新版清单继续绑定历史证据。根 README 更新时，仅顺序更新旧清单中的入口文件摘要；检查器代回原值并核对旧清单整体摘要，保证历史记录没有被改写为本轮结果。

## 准备包

~~~sh
python -I -B -S scripts/package_sd_260_routing.py --output local-routing-kit.zip
~~~

输出路径必须不存在。脚本核对原准备包，保留其中八个文件，更新指南与摘要清单。BIN Studio 仍为 1.1.0-rc3，从随包 R2 工程另存导出。不要启用会将文件迁移到 revision 3 的参数 21 选项。本轮没有重新打包桌面安装器。
