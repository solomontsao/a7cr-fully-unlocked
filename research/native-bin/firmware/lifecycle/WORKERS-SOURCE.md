# 原生任务、输入排他与排队恢复实验

> 此页保留早期受控回放。含六条伴随队列、尾部回调和晚期撤销的后续验证见[运行与恢复说明](../../../../docs/NATIVE-RUNTIME.zh-CN.md)。

受控离线测试已执行完整父任务，并通过原任务队列重新运行 Gamma 与色彩两项原生任务。只有在各阶段都就绪后，调度器才会安排主收集任务合并结果。所有并发队列共同正常运行时的进展、实际设备生命周期和硬件输出仍需验收。此实验不启用机身能力声明（capability），也未验证可安装的新 DAT。

固定输入为 A7CR 2.53 CP，SHA256 `1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c`。不分发 CP、设备参数备份或签名材料。

## 队列和回调

每次获得新输入时，调度器都会分配输入序号（source serial）。只要关联的原生任务仍在读取该输入，就保留它的独占权（source lease）。同一输入可能经历自定义和原生恢复两轮运算，每一轮都有自己的配方代号（epoch）。

| 原地址 | 本轮处理 | 验证范围 |
| --- | --- | --- |
| `4D6CB4` | 在第一条原 source/event 写入前，尝试获得 source lease。忙时返回原 recurring comparator 调度器 | 原 `4B74A2 → 7A75D6` 注册、`7A775E → 7A7596` 调度、保留 callback 的行为已回放。MMIO 是明确的寄存器输入模型 |
| `4D71DC` | 原 `51013C` 仍复制 descriptor。parent callback 持有按值传递的 source serial | 真正拒绝入队时转到原 IRQ epilogue，避免继续排 A0D8、companion 和 timer。没有假任务完成 |
| `4D71FA / 4D7228 / 4D7258 / 4D7286 / 4D72A4` | 同一 IRQ 的五个伴随任务随原队列记录携带 source serial | 区分已排队和正在运行，已接受的回调必须实际返回才允许排空。队列可为 `1A69478`、`1A694B8` 或 `1A69518` |
| `4D72E6 / 4DC6EC` | 仅帧存储联动版本在原 `7A7664` 定时器中传入租约与重排序号 | 原 `7A78EE` 过期入口、原 `4DC614` 及其三项子回调可分别验证。旧回调和已封口租约禁止重入 |
| `4D9C9E` | 原 `B2E73E` 建好新 vector 后、两个 recipe 子任务排队之前，调用实际 lifecycle admission 和 `nc_begin` | marker、slot、owner、epoch 来自这一代。不在 parent 入口读旧 snapshot 建代 |
| `8C6F72 / 74C486` | 原 Gamma/colour 队列记录改携带按值 epoch | 原 `510240 / 870A90` 接收和调用，完整 `351780 / 23CF10`、原 completion 都执行 |
| `4DCE08 / 4DDB24` | publication 全调用 wrapper 登记活跃 collector，并在真实 epilogue 返回后释放登记 | source lease 的成功释放在完整 callback 返回之后，不在较早的两个 apply 返回点 |

父任务的健康计数器、非色彩子任务及事件仍由原函数处理。延迟测试为每项任务使用单独的模拟栈，防止其它任务覆盖已暂停任务的栈帧。

完整父任务先从 `0x1659720` 复制 `0xD64` 字节到 master，后续把 `0xE18` 字节复制到 snapshot。六槽上游 marker 位于 `0x165A084`。模式和帧码由 `B1EFFE` 分别读取 `0x1A51854` 和 `0x1A51856`。在这个输入模式下，request 的 `+38` 与 `+18` 域不匹配会触发 `4D86CC → 328AE8 → 8C921E`，跳过 Gamma。负控保留该原生分支，测试不写原始 prepared 位。

只有尚未准入任何代且帧存储资源未就绪时，才可在同一个 source 租约内继续执行冷启动原生路线。此时生命周期第 31 号字的 bit 1 记录冷启动，真实 collector 返回后 bit 0 才有效。已进入受管代际后，资源不足只允许受管原生工作，不恢复旧的直通路径。该边界测试不证明所有设备启动序列均能取得资源。

完整 pack 在本次 CP 启动期间必须只读。只有整个 `0x11280` 字节窗口全零才走 v6/v7 的 never-admitted legacy 调度。首四字节为零但其它位置非零仍进入 managed gate。首次全窗口零检查可以缓存，严格 revision、schema、hash 与 recipe 校验仍在真正 admission 执行。全零包的正反例还验证原生首条与伴随提交，包括首条拒绝后仍由原生路径继续提交伴随任务。

## 排队恢复与失败边界

`cp_workers_recovery.c` 只通过原 `51013C` 排任务。原任务通过真实回调写入 `RETURNED`。调度器单独检验每个阶段的结果和排空条件。

1. 已绑定 parent 必须处于真实返回边界，两个 recipe callback 必须确实终结。原 IRQ 必须关闭，初始伴随任务和已经开始执行的定时器及其子任务必须排空。原 `4DE3AC` 管理的 13 个 busy 槽必须全零，且没有活跃 collector 或 publication writer。
2. `nc_generation_ready(epoch, 0)` 检查实际 stage、prepared、inner bank 和 source epoch。它不 claim 或 publish。内部 `nl_pair_returned` 对 request 不匹配仍会粘性撤销资格，故不是无副作用的普通内存查询。
3. 失败的 custom 代在原 parent queue 上执行 discard/retire，并建立一个 `native_only` 替代代。它保留原 requested slot，再调用原 Gamma 和 colour enqueue，最后结束 dispatch。
4. 两个替代 worker 真正返回且全部条件满足后，下一次原 recurring IRQ 在原 collector queue 上排完整 `4DCE08`。只有原 collector 完整返回并完成软件发布，才释放 source lease。
5. 若替代原生代仍不合格，例如 Gamma availability 为 0，下一次队列动作只丢弃未发布候选并保留 `recovery_pending`。通过排空校验后才释放 source。新的真实输入优先生成整套原生结果。没有修改旧选择器、制造 status 6 或在相同输入上无限重试。
6. 普通 collector 和恢复任务都要通过生命周期锁下的排空检查。封口后，尚未触发的旧定时器即使再次送达，也不能读取新 source。已进入的定时器从原回调开始到所有已接收子任务返回期间持有标记。每次 lease 最多登记 32 个定时器子任务，超出时拒绝新任务。硬件计时器重新编程和跨 CPU 极端负载没有真机覆盖。

第 1 步中的 13 个 busy 槽只是其它原任务的排空输入。它们不证明所有 callback 的完整尾部都已返回，更不能证明外部 frame reader 或硬件已经消费完 shared buffer。对进入 `COLLECTING` 的代，discard 不提供回滚。旧 epoch 的排队记录也不能清除新 epoch 的 action ticket。

## 完整 worker 与 collector 的证据边界

`cp_workers_recovery_probe.py` 回放中断、队列记录与接收、两轮完整的 Gamma 和色彩任务、Gamma 内层构建、原始完成回调、主收集、预备结果合并和两项应用函数。槽位 1 和 6 恢复后均保留原槽号。原生恢复五项状态按矩阵、主 CC1、次 CC1、Gamma、残差 LUT 的顺序记录为 `[6,6,0,6,6]`。availability 为 0 的负例记录 `[6,6,0,0,6]`，失败候选没有 collector/apply。后续新输入可恢复为 `[6,6,0,6,6]` 并完成原生双 apply。

恢复测试在原始首条队列提交处进入，完整执行 `4D76A4` 到父任务返回和原始队列 receiver，不再手工写入 parent phase。成功用例明确设置操作系统服务拒绝六项非配方子任务入队，原生拒绝处理和完成回调仍会执行。主收集任务所需的事件标志由测试调用原 SetFlag 提供。未隔离用例保留无关任务及伴随任务在途，验证禁止提前释放来源。初始完整 IRQ、正常运行下所有队列共同完成、所有等待与定时器的真实发生顺序仍未覆盖。

`test_native_cp_workers_parent.py` 在帧存储联动版本上验证槽位 6 的完整 parent、两项 worker、实际双 apply 和 `749C94` 读取。帧 epoch 与非均匀色表展开字节须同时匹配。定时器测试单独使用明确的计数器、只存取寄存器的 MMIO 模型和显式过期调用。原生子任务返回测试采用已变更的 request 来覆盖其自主拒绝分支。

算法输入是公开的人工 RAM fixture。原 allocator、原参数 decoder、原互斥和构造函数实际运行。BK4 仅含明确列出的人工调试参数与无温度通道的离线配置，未模拟传感器成功应答。队列、共享 buffer 服务和异步消息提交是严格声明的 OS 服务模型。异步消费者与硬件没有执行。所有当前 probe 都不访问相机或物理 SD。

各阶段成功标记只说明对应的处理函数已执行。单独的恢复测试中，旧结果和候选结果曾共用 `0x80100000`，因此需要进一步核对残差 LUT 的展开字节和旧帧的内容。帧存储联动版本在原生任务解锁前复制结果，再为需要保留的帧提供独立存储。容量、复用和读端的验证范围见[帧存储复核](../../../../docs/validation/native-runtime/frame-review.json)与[发布协议](../commit/PUBLICATION-PROTOCOL.md)。

## 复跑

需要项目的 Python 依赖、Zig 0.13.0 和 Unicorn。`CP` 指向已有离线素材，测试仅读取本地文件。

```sh
export A7CR_THUMB_ASSEMBLER=zig
export A7CR_NATIVE_CP_SOURCE="$CP"
python -m pytest -q tests/test_native_cp_source_adapters.py tests/test_native_cp_workers_recovery.py
python -m pytest -q tests/test_native_cp_workers_parent.py tests/test_native_cp_workers_timer.py
python -m tools.native_recipe.cp_workers_schedule_probe --help
python -m tools.native_recipe.cp_workers_recovery_probe --cp "$CP" --slot 6 --output recovery-slot6.json
python -m tools.native_recipe.cp_workers_recovery_probe --cp "$CP" --unavailable --output recovery-unavailable.json
python -m tools.native_recipe.cp_workers_parent_probe --cp "$CP" --output parent-development.json
```

probe 的输出文件使用独占创建，复跑时请用新文件名。正例不能覆盖负例报告。复核范围见 [队列与帧存储交叉记录](../../../../docs/validation/native-runtime/queue-review.json)。
