# 生命周期侧独立交叉验收

本轮结论是：absolute consumer、policy、页表保护、commit/residual 的局部组件验证通过；**完整异步生产者与共同提交仍不具备安装资格**。本报告由生命周期实现方独立审阅与复跑，使用固定 CP SHA-256 `1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c`。

独立五模块测试结果为 **120 passed、0 skipped、0 failed**，见 [cross-review-tests.xml](cross-review-tests.xml)。其中 commit/residual 的 82 项另按源码清单执行前后哈希一致的复跑，见 [peer-component-review.json](../commit/peer-component-review.json) 与 [peer-component-tests.xml](../commit/peer-component-tests.xml)。82 是 120 的子集，不能相加。生命周期自身 3 项 pytest 包含 35 组 probe；absolute 的 596 组场景及 44 组实际 admission/acquire 场景也属于对应 pytest 内部，不能与 pytest 数量相加。

公开 XML 的 hostname 已统一为 `offline-review-host`，文件哈希在规范化后计算。

## Absolute consumer

- 矩阵重建先取得原 consumer 的三组动态 row sums，再以编译 record 的 basis/delta 计算 authored 系数。后处理不重新读取 live coefficient bank。
- CC1 clone 保留实际 `7515DA` 调整调用，只捕获那次真实返回的数据。检查了 clone 的内部 branch 重定位、r10 所有权、primary override 捕获、scratch 寄存器恢复和原 r0 返回。测试保留原 native/adjustment callees。
- status `6` 表示实际 native consumer 执行后的 native-only 结果；`7` 表示同一 result word 混合 candidate/native-only。旧失败与 mode conflict 不被后续成功覆盖。
- 54 次 whole-bank rewrite 注入、12 个真实 caller patch 和完整输出/备用输出比较通过。另独立扫描整个固定 CP 的所有半字对齐 Thumb BL 编码，指向三 native entry 的编码恰好是声明的 12 个位置，见 [direct-call-cross-review.json](direct-call-cross-review.json)。这不证明所有间接调用图均已覆盖。
- consumer 的构造 lease、RUNNING 或 RETURNED 边界不被当作完整异步 worker 成功。实际 admission/acquire 整合也没有代替最终 colour 派生、硬件上传或完整共同提交。

独立 caller 检查可复跑：

```sh
python research/native-bin/firmware/lifecycle/verify_direct_callers.py --cp /path/to/cpapp-b.bin --output /tmp/direct-call-review.json
```

## Policy 与页表保护

policy 只有在整个 native pack 窗口全零、旧 A7L6 magic/version、六个 FNV 与值域全部有效时才允许 LEGACY。非零但损坏的 native pack 不会退回旧残差。RESET、RESIDUAL_ONLY、NATIVE 与 INVALID 具有独立语义，清空上一份 admission 输出，slot 验证发生在索引前。

原始 mapper 指令的前后完整页表比较通过：L1 不变，七个 L2 中只有目标 22 页改变；18 页数据变为 AP7/RO/XN，4 页代码变为 AP7/RO/X，ticket 页仍为 RW/XN。原寄存器和 flags 保持，源零区与初始化期写入范围检查通过。该结果只证明模拟执行得到的软件页表，不是硬件 MMU 强制执行或后续生命周期验收。

## Commit/residual 修复与验收

交叉审阅发现并关闭了以下组件 API 窗口：

1. 重复 `nc_begin` 可以清掉本代失败记录。现在先以 CAS 获取 INITIALIZING，初始化清零跳过 phase word；相同 epoch 重入会恢复原 phase 并拒绝。
2. 初始化过程中第二个 begin/discard 可能同时进入。现在 INITIALIZING 和 CLAIM_DISCARD 互斥，phase 使用 acquire/release；真实指令在 claim、清零中途和 classify 后暂停，第二任务使用独立 stack 尝试进入，随后恢复首任务继续执行。
3. 旧 caller 的 admission 条件可能在等待 claim 时过期。现在 claim 后复核 LIFE magic、epoch、owner、dispatch_open 与 failed；陈旧 epoch 拒绝后保留原 phase、全状态和上代 published 基线。
4. collector 在检查条件后、CAS 前可能遇到 discard→新 begin，phase 再次变成 BUILDING。现在捕获 epoch，在 CLAIM_COLLECTING 内再次检查同一个 epoch 的 pair、真实 stage statuses、bank/prepared 资格，再调用 `nl_publish_banks(epoch)`。实际交错负控通过。

collector ABA 负控中的 matrix、primary CC1、Gamma 与 residual statuses 来自实际组件执行；两个完整 worker 的 RETURNED 状态和 prepared 入口条件仍明确构造。它证明旧 collector 不能发布新代，并不证明完整异步任务已经完成。

残差 adapter 保持原 A7L6 priority/fallback 与 descriptor 三次写入的顺序；completed 在真实 pointer 和两个 tag 字节存储之后才执行。FNV、规范值域、slot/source/marker/epoch 与 recovery 负控通过。实际 Gamma 的完整 builder 与原 callees 执行，缺失阶段的 collector mask 保持 `busy | 0xC`，包括 prepared debug bypass 的阻断。

可严格复跑这 82 项并绑定前后源码与编译 code：

```sh
python research/native-bin/firmware/lifecycle/cross_review_components.py \
  --cp /path/to/cpapp-b.bin \
  --junit /tmp/peer-component-tests.xml \
  --output /tmp/peer-component-review.json
```

## 仍然阻断安装

- `nl_publish_banks` 的两个 selector 写入之后，若新 native request 导致取消，后续 prepared gate 可以拒绝继续，但不能回撤已经写出的 selector。短状态锁和 phase CAS 只覆盖 API 状态，不覆盖完整 collector、上传 reader 或硬件。
- producer `1A69478` 与 collector `1A694F8` 是不同队列。原 event 3A 路径有 mode bypass，且 bounded wait 失败仍继续，不能充当共同完成屏障。
- 尚无已证明的失败代真实重排入口。`recovery_pending` 和 `native_only` 不会自行调度两个 worker；缓存 copy、busy 归零或跳入尾部均不是原生恢复。
- 尚未证明完整 `351780` / `23CF10` 返回及两阶段后续派生。`nc_finish` 仍是接口，未安装于已证明的完整 collector 成功尾边界。
- LEGACY grid 所在页仍可写。读取与 descriptor 时的 FNV 验证不能表述为之后永久不可变；只读映射覆盖的是 native pack/curve/capability 数据页。

因此本轮允许发布的是离线组件源码和可复跑证据；不允许发出 activation capability、相机安装许可、签名 DAT 或真机效果结论。
