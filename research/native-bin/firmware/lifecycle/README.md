# 原生任务生命周期：队列代号与失败代保留

本目录记录真实 CP 指令上的局部生命周期实现。它解决旧队列消息借用新代状态、重复入队覆写静态 descriptor，以及子任务结束时提前切换外层 bank 的问题。它**尚未闭合生产者、收集器和上传读取者的排他关系，也未证明失败后自动重排完整原生 generation**。没有可安装的完整固件、capability descriptor 或新 DAT。

固定素材为 A7CR 2.53 `cpapp-b.bin`，SHA-256：

`1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c`

测试不访问相机、SD 卡或签名材料。公开仓库不包含这份固件。需要本地 Python 环境中的 Zig 0.13.0、Unicorn、Capstone、pyelftools 和 pytest。

```sh
python -m tools.native_recipe.cp_lifecycle_probe --cp /path/to/cpapp-b.bin --output /tmp/lifecycle.json
A7CR_NATIVE_CP_SOURCE=/path/to/cpapp-b.bin python -m pytest -q tests/test_native_cp_lifecycle.py
```

输出路径必须尚不存在。也可用 `A7CR_NATIVE_CP_SOURCE` 代替 `--cp`。冻结结果见 [instruction-probe.json](instruction-probe.json) 和 [tests.xml](tests.xml)。35 组 probe 场景包含在 3 项 pytest 中，不能将两者相加计数。

## 实际入口与请求身份

| 边界 | 固定来源中的事实 | 实现或验收范围 |
|---|---|---|
| 父任务 `4D76A0` | 实参是 `owner=173DD98` 的 `owner[+4]` 所指结构首个 u32；`4D76D4` 比较后才接受请求 | `nl_dispatch` 始终调用原父函数；只有不同且当前有效的 request 才撤销旧 custom 资格 |
| 健康计数 | 有效路径 `4D77F6..4D7802` 递增 `1A695A4` | first、相同 request、有效新 request、已有 native busy 四种入口均执行真实计数指令；前缀测试在 `4D7804` 停止 |
| 陈旧父请求 | 原函数走拒绝日志与 epilogue | 测试实际执行原拒绝分支和返回；不将它改成新请求 |
| 父任务队列 | `4D71B6..4D71DC` 向 `1A69478` 发送 `4D76A1` | request 与 descriptor 由原 `51013C` 按值复制 |
| 收集器队列 | `B2DEF0/B2DF42` 向 `1A694F8` 发送 `4DCE09` | 与父任务是不同队列；不能假设自然串行 |
| 周期重排 | `4DC614` 已定位路径重排 `4DA0D8`、`4DB378` | 该路径不重新调度 `4D76A0`；`recovery_pending` 本身无法保证恢复 |
| Gamma / colour 子任务 | 原 enqueue 为 `8C6F1A` / `74C42E`，原 body 为 `351780` / `23CF10` | 原 static descriptor、native queue copy、PMF 转发和 completion 都实际回放 |

相同 request 的重复父调用不会自行撤销一代；普通 WB、曝光等动态输入也没有被当作新 request。这里保护的是配方和代号资格。它没有宣称整个原生相机处理图被冻结。真实 marker、优先级、domain 或 override 资格仍由对应 consumer/commit 检查，缺少阶段则不能提交。

## 有界状态与接口

代码只分配在 `126100..127000`，没有 BSS 或隐含全局数据。外部可写 state 为 `111D00..111D80` 共 128 字节；其他组件不得复用。其源文件偏移为 `9D00..9D80`，原素材全零。相邻 pack 页的只读映射不会覆盖这段 ticket。

| u32 偏移 | 内容 |
|---|---|
| 0 / 4 / 8 | magic `314C524E`、单调 serial、当前 epoch |
| 12 / 16 / 20 | owner、native request、dispatch_open |
| 24 / 28 | Gamma / colour 状态 |
| 32 / 36 | 本代 inactive Gamma / colour bank |
| 40 / 44 | sticky failed、拒绝计数 |
| 48 / 52 | deferred request、陈旧回调计数 |
| 56 / 60 / 64 | recovery_pending、native_only、短临界区锁 |
| 68..127 | 保留，当前不使用 |

子任务状态为 `EMPTY=0`、`SUBMITTING=1`、`QUEUED=2`、`RUNNING=3`、`RETURNED=4`、`REJECTED=5`。`RETURNED` 只表示真实回调返回，**不是四阶段成功**。epoch 达到 `FFFFFFFE` 后拒绝继续分配，不循环复用。

- `nl_admit(request)` 只接受当前 native request，且两个旧 native busy 均为空。它不自动发任务。
- `nl_dispatch_end(epoch)` 关闭本次 dispatch；没有被派发的阶段记为拒绝，不伪造完成。
- `nl_pair_returned(epoch)` 要求两回调真实返回、dispatch 关闭、无取消，并复核当前 `owner[4][0]` 仍是本代 request。失配会永久撤销本代发布，恢复旧 request 也不能复活。collector 还必须独立核验真实阶段。
- `nl_cancel(epoch)` 撤销资格，保留仍排队或运行的任务及其存储。
- `nl_retire(epoch)` 只允许两任务均 terminal 后丢弃，并置 `recovery_pending=1`；不触发原生重排。
- `nl_commit_retire(epoch)` 只供完整 collector 验收后调用；目前没有证明该完整挂接。
- `nl_publish_banks(epoch)` 只在 pair 合格时写两个 selector。短锁保护状态决定，但两个字节写入对其他未持锁读取者不是一个原子发布。

锁只保护短状态读写；进入时保存并屏蔽本核 IRQ，退出时恢复。实际队列调用、原 worker、native completion 和父任务调用均发生在解锁后。probe 验证这些边界的锁为零，以及两种原 IRQ mask 均恢复。此 ABI 限于任务上下文，未证明 FIQ 调用安全或硬件多核活性。

## 真实指令与构造边界

原 `51013C` 将五个 descriptor words 与两个参数复制为 28 字节消息。新 descriptor 使用原 `870A90` thunk，将按值保存的 epoch 传到回调 r0；没有从可复用的静态 descriptor 中重新获取代号。延迟、入队拒绝、旧消息在新代期间到达均有负控。

Gamma 和 colour 的原 bank 尾部在 active/RUNNING 时延期 selector 写入；它们继续执行原 PMF completion。16 组组合覆盖两组件、两 selector 值、active/legacy、直接/虚成员调用。这里仅回放原尾部切片，**不把跳入尾部当作完整 worker 已运行**。

真实延迟队列测试经过原 receiver、thunk、callback，进入原 `351780` 或 `23CF10`，随后在 body 内暂停。其状态保持 RUNNING，不能 retire 或获得新 admission。没有 worker 返回 stub，也没有用 busy 归零代表阶段完成。

队列运输边界 `5ECD9C/5EDBB0` 建模为精确 28 字节复制或拒绝。父任务前缀另显式建模 `C2F044` event clear、`B0A2FE` eligibility；陈旧请求测试建模时钟与日志。它们都不是 worker 或成功 completion。全部边界写入 JSON，不能将前缀测试说成完整父任务验收。

另有 5 组完整执行 `4DA0D8..4DA188` 的实际前缀：mode 0、1、2 不等待 event 3A；mode 3 以 mask `800`、timeout 1 等待，返回非零时只记录诊断并继续。这里只建模 RTOS wait 返回与日志，验证了原事件路径不能充当 generation 完成屏障。

## 尚未闭合的安装条件

1. 收集器运行于另一个队列。原 event wait 不能替代从资格决定、两个 selector、prepared merge 到 reader 的完整排他证明。已开始发布后收到新请求不能靠 `nl_cancel` 撤销已有写入。
2. `recovery_pending` 没有已证明的真实重排入口。必须在旧两任务退出后触发新的实际 native generation，并证明 Gamma 跑完整 builder、colour 跑完整 consumer；不能复制旧 bank 或伪造返回。
3. 原生缓存/skip 路径若没有本代实际阶段记录，当前会保持不提交。尚无获准的 accepted-bank 复用协议。
4. 共享 snapshot `1733C88` 的基础区已是 `E18` 字节，且 200 字节 vector 引用更多对象。128 字节 ticket 不能容纳完整私有图。直接复制若干指针不等于冻结 referent。
5. 将六槽直接加入原生参数 bank 还需证明 marker→native parameter、各 domain/优先级和 native 调度覆盖；它不会自动解决异步 generation 的提交边界。当前 absolute consumer 已减少对 live bank 系数的依赖，但不能代替生命周期。

`prototype_patches()` 默认不包含父入口 hook。显式 `experimental_parent_guard=True` 只供上述 probe 使用；函数名保留兼容实验调用，它已经不再直接 return 跳过原父任务。所有片段都缺少完整安装资格，不能单独写入相机固件。

对 absolute、policy、MMU 与 commit/residual 的独立交叉审阅和已关闭的初始化/跨代 API 窗口见 [cross-review.md](cross-review.md)，精确来源及归档哈希见 [cross-review.json](cross-review.json)。
