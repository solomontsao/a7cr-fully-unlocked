# A7CR 2.60 应用与视频回归索引

**当前边界为 v8 revision 2 离线研究。不要据此安排安装。** 2.70 仍停用。电脑用户请先看[使用指南](../../FIRMWARE-2.60-FIRSTFRAME.zh-CN.md)。下表按证据类型查阅，所有“节拍”只代表回放调度，不能当作摄像帧数、毫秒或机身性能。

## 三种结果如何解读

- **连续回放**。给定主机提供的虚拟设备和启动输入，10 份 2.60 记录中 4 份到达首代诊断，0 份取得匹配的最终消费结果。后续延长观察中，发布到第 4 代后主辅节点归还，未见色表上传。 [冷启动](cold.zh-CN.md) · [延长观察](continuous.zh-CN.md)
- **组件回归**。引导和消息 74 项、两端联测 50 项、流式介质 44 项，共 168 项。每项按既定结果核验。拒绝迟到请求、阻止发布和保持未知状态都是可能的预期结果。50 项中 40 项产生了匹配的软件结果。 [消息记录](messages-tests.xml.gz) · [联测记录](joint-tests.xml.gz) · [流式读取记录](stream-tests.xml.gz)
- **硬件验收**。未使用相机或实体卡。机内通信、持续视频、ISP 独立完成与复位和 SDK 真正退出仍待验证。2.70 的故障共因未排除。禁止把软件发布、回调返回、无输出或恢复意图写成硬件成功。

## 新的桌面实现

[队列与两端交接](relay.zh-CN.md) · [四段输入](planes.zh-CN.md) · [独立进程与超时](isolate.zh-CN.md) · [接收端计量](bus.zh-CN.md) · [可在本地打开的交互时间线](timeline.html)

四段联测中，两个独立进程重放主机实验的清单和选择消息。第 5 槽不得使用第 6 槽的材料，即使来源与对照都拿错了也要拒绝。另用独立进程接收色表，实测稳态总帧量为强制刷新的 43.67%。这些结果独立于连续启动记录，既不补写其历史结果，也不改变 DAT 发布状态。

[三进程联测](chain.zh-CN.md)随后把队列的两份真实输出与接收端放到同一次桌面运行中。在六槽各启动一次的条件下，计入应用交接和接收端双向消息后减少 51.17%。[ARM 复核](arm.zh-CN.md)提供两种独立构建、70 组双端结果和另行运行的 120 组三进程结果。接收端依然是桌面程序。

## 按问题查找

| 要查的问题 | 记录与验证方法 |
|---|---|
| 2.11 全量资料与 2.53、2.70 的来源区别及如何参考 A7R5 | [引导和消息契约](exchange.zh-CN.md) · [用户态依赖与请求](launch.zh-CN.md) · [媒体尚未就绪的反例](appready.zh-CN.md) |
| 首代发布、两端交接、恢复和诊断 | [启动和输入撤销](cold.zh-CN.md) · [独立消息审阅](exchange-review.zh-CN.md) · [进度与消费的区别](progress-review.zh-CN.md) · [嵌套通知](notify.zh-CN.md) |
| 文件服务会否在返回后仍使用缓冲区 | [流式读取和恢复](stream.zh-CN.md) · [回调和租约](fsys.zh-CN.md) · [再次取锁](quiescence.zh-CN.md) · [回收判断](drain.zh-CN.md) |
| 早期 POST、两个视频节点和此前的空回调 | [POST 和队深](activity.zh-CN.md) · [调用点分类](video-pair.zh-CN.md) · [两节点的归还](video-returns.zh-CN.md) |
| 第四代为什么在较短窗口仍未提交 | [调度观测](dispatch.zh-CN.md) · [计时器子任务独立回归](timer-hold.zh-CN.md) |
| 使用未就绪测试输入，继续等待后发生什么 | [第 4 代与积压](continuous.zh-CN.md) · [视频批次处理](batch.zh-CN.md) · [Gamma 输入区间](gamma-input.zh-CN.md) · [字段的读写次序](fields.zh-CN.md) |
| 可否节省传输和代码空间 | [405 字表和回执](colour.zh-CN.md) · [复位边界](colour-edge.zh-CN.md) · [暂停策略](colour-budget.zh-CN.md) · [代码和工作区](resources.zh-CN.md) |
| 如何制作、换槽、清零和恢复 | [macOS 与 Windows 实操](prepare.zh-CN.md) · [匹配与回读](pairing.zh-CN.md) · [隔离环境检查](portable.zh-CN.md) |

## 在自己的电脑复核

请使用完整的研究分支检出，在仓库根目录运行。只想制作 BIN 时只需[电脑 ZIP](../../examples/sd260/A7CR-2.60-R2-firstframe.zip)。首次检查需要 Python 3.12 标准库。它不重新执行原厂程序。

```sh
python3.12 -I -B -S -X utf8 docs/validation/sd260-firstframe/check.py
python3.12 -I -B -S -X utf8 scripts/verify_sd_260_firstframe.py
python3.12 -B -S -X utf8 -m tools.native_recipe.firstframe_continuous
python3.12 -B -S -X utf8 -m tools.native_recipe.firstframe_fields
```

Windows 用 `py -3.12` 替换上述 `python3.12`。核对 `actual_hardware_verified=false`、`dat_released=false`、`kit_members=11` 和 `cpu_cases`。工具包复核会在临时目录生成四套示例并确认拒绝用例。不要把输出目录指向相机或存储卡。

[完整工作流](../../../.github/workflows/sd260-firstframe.yml)固定了公共测试模块、Python 版本、两页浏览器回归和 C 编译命令。主机 C11 检查需要本机 C 编译器。Windows 组合链接检查还需要 Clang 和 Windows SDK。未提供本地授权记录或 ARM 解释器依赖时，相关用例明确跳过，不计入通过数。需要查看组合检验时，可单独执行以下命令。

```sh
python3.12 -B -S -X utf8 -m unittest -v tests.test_sd260_firstframe_link
python3.12 -B -S -X utf8 -m unittest -v tests.test_sd260_firstframe_continuous tests.test_sd260_firstframe_fields
```

## 数据出处与完整性

[总表](summary.json)来自[核验程序](../../../tools/native_recipe/firstframe_validation.py)。[文件清单](manifest.json)列出其自身以外的交付文件和摘要。首页在本轮加入导航，之前六份索引只更新对首页及上一级变更的摘要绑定。[原始绑定记录](legacy-binding.json)用于复原先前字节并核验摘要。原停用范围、历史判定和既有测试约束不变。完整检查还会调用[上一轮检查](../sd260-continuity/check.py)。

公开材料保留项目自有代码、生成条件、数值与脱敏结果。原始分区、设备专属数据、程序镜像、完整低层跟踪和机器路径没有随包上传。使用公开材料能检查已交付结果的一致性、重建电脑成品、重放合成测试。自行重做原始 CPU 回放还需要对应的合法输入与本地环境。不同长度的回放有独立终止条件，不得拼成一次无中断的设备运行。
