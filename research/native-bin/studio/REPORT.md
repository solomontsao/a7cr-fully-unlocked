# 共同源、完成标志与联合提交边界

输入固定为 README 所列 2.53 CP 摘要。本报告区分静态数据流追踪、原有 48 项字段/收集指令检查与新增 14 项 Gamma apply 标志检查。共 62 项检查的模拟器输入均为构造数据；未连接相机，未修改固件，也未安装任何运行时 hook。

## 两条路径具有共同源

静态追踪发现 `4D76A0` 调度任务先把 master 数据复制到 `0x1733C88`，再于 `4D9C90..4D9C9A` 经 `B2E73E` 构造 `0x1A6960C` 指针数组。同一调度函数的 `4D9CDE` 和 `4D9DA0` 分别把该数组交给 Gamma、colour 分派函数。

Gamma 经 `8C9A5E -> 8C6F1A` 把数组复制到 `0x186DA0C`；colour 的 `74C42E` 把数组复制到 `0x128A338`。两次复制均为 0xC8 字节的指针数组复制，不能冻结所指向的快照。

Gamma prepared-copy 函数 `32886C` 保存 source vector 于 `r8`、目标 prepared buffer 于 `fp`。`329856` 读取 `r0 = sourcevector[0]`；`329ADC/329AE0` 把 `snapshot +0x964` 复制到 `prepared +0xD10`。`8B42FE` 第七个参数是 prepared buffer，`8B45A4/8B45A8` 把该字段复制到局部 packet `+0x10`。随后 `ADB1FA -> AD4DE8 -> AD735A` 调用已注册的 `AD67EE` adapter；`AD6922/AD6924` 把 packet `+0x10` 复制到 Gamma input `+0xC`。Gamma consumer 的入口为 `42BE40`。

colour 经 `23CF10 -> 24D5E0` 构造上下文。`24D692` 在 `context[0] +4` 保存 source-vector 指针，`24D69C` 取得该 vector 的第零项，即 source snapshot。`24DA6A` 读取 snapshot `+0x964`，普通分支在 `24DAA6` 写入 colour root `+0x2E`。之后路径为 `772636 -> selected pipeline -> 74CD52`。

普通 colour 分支可保留 F9–FE，但当 `sourcevector[0xC] +0x128` 为 1 或 2 时，原生代码会依据 snapshot `+0xB04` 改为 `0x1C` 或 `0x1D`。本目录的 12 个 override case 将 `+0xB04` 置零，实际验证 `0x1C` 分支；`0x1D` 只属于静态追踪结论。另有零模式与 `0xFF` 的原生分支，不属于本组 42 个 case。

42 个 adapter case 包含 15 个 Gamma 字段传递、15 个普通 colour 字段传递、12 个 colour override。它们执行相应原固件指令，不执行完整 Gamma renderer 或完整 colour pipeline。

## 计算模式不是请求身份

另一条 native-master 路径中的 `AE5CD2` 将处理模式写入 `0x1A233BC +0x14`，由四组模式/优先级表和条件分支计算。`AEAF0C` 尾部还允许通过 `0x1AC3AF2 +0x60/+0x61` 覆盖该字段。`AEB976/AEB97A` 把该值写入 master 输出 subrecord `+0x1C`，`33F7AE/33F7B0` 可继续复制至 snapshot `+0x964`。

因此该模式字段不能直接充当 CL 槽位或捕获 epoch。历史 AP 自定义槽位转换器可以产生 F9–FE；本组证据没有验证该 AP 字节进入 live snapshot 的完整传输。`C2F500` 将 F9–FE 归一化为零供原 Gamma 查表使用；它不生产 marker。adapter 能保留 marker，也不等于每个真实请求都携带 marker。

## 完成与输出收集按组件执行

分派前，owner 设置 `0x1A695CC[2] = 1` 表示 Gamma busy，设置 `[3] = 1` 表示 colour busy。`4DE3AC` 接收小于 13 的索引，执行 `DMB SY` 后清除这一项，不携带 recipe bank、epoch 或 paired-output identity。

collector 将 13 个 busy flags 汇总到 master `0x172EC00 +0x19AC`。`4DD076` 单独检查 Gamma bit 2，完成时从 `8C9A5A` 取得指针并更新 output `+0x40` / master `+0x4E3C`。`4DD0C6` 单独检查 colour bit 3，完成时从 `74C408` 更新 output `+0x48` / master `+0x4E44`。busy 分支保留旧指针并增加计数。

4 个 collector case 执行该范围的原指令，仅替代两个 buffer getter，覆盖全部 busy 组合。结果明确包括 Gamma 新 / colour 旧及 Gamma 旧 / colour 新。它们证明 collector 的独立选择行为，不证明这些构造状态在相机上的发生频率或可达性。DMB 约束存储顺序，不会将两部分输出绑定为同一代。

## 入队失败也会清除 busy

`51013C` 将 28 字节任务记录发送至 `5ECD9C`。成功分支返回 1；错误日志分支返回 0。当 Gamma / colour 分派 wrapper 收到 0 时，会直接调用 completion descriptor，跳过 producer callback，也不翻转输出 buffer selector。`63728C` 从 descriptor `+8` 取得函数，将组件索引传给它，最终到达 `4DE3AC`。

2 个 queue-rejection case 令 `51013C` 返回 0，并用等长内存拷贝替代 `61E824`。wrapper、descriptor trampoline 和 completion 指令均真实执行。两项均确认 busy 清零、selector 保持原值，并且 `351780` / `23CF10` 未执行。因此 busy 清零不能单独证明本代结果已经生成。

## Gamma apply 标志有 busy 检查，但不是代际编号

静态数据流补充表明，`B2EA2C` 构造 `owner[0x10] = master +0x2950` 与 `owner[0x90] = master +0x3448`。因此 Gamma apply 所读 `owner[0x90] +0x4D2`，就是主输出对象 `master +0x2950` 的 `+0xFCA`。

Gamma 工作副本为 `0x2012838`（getter `877C0C`），持久状态为 `0x2018BD8`（`877CF2`）。`32886C` 先把持久状态的 `0x1350` 字节复制到工作副本；`8B42FE` 完成 `ADB228` 后，在 `8B4A0E` 将工作副本 `+0x5D` 置 1。

collector 的 `4DD23E -> 8C9A6A -> 8C7100 -> 8C7760 -> 89D9CC` 合并状态。`89D9F2..89DA02` 从 `owner[0xC] +0xB94 = master +0x19AC` 读取 Gamma busy bit 2，写入持久状态 `+0x1309`。正常 debug override（`0x1AD2E99 = 0`）下，busy 时跳过合并；空闲时经 `8A6FA2 -> 61E824` 将工作副本前 `0xF4C` 字节复制至持久状态，保留目标 `+0xA1F`。复制范围包含 `+0x5D`。负值 debug override 另有强制分支，本组 14 项未验证这些分支。

之后 `4DD2EE -> 8C9A72 -> 8C7266 -> 8C7904 -> 8A1092 -> 8B4A38` 将持久状态的 `+0x5D` 转成主输出 `+0xFCA`，然后清持久状态的 `+0x5D`。若 `+0x1309 == 1`，它先清输出 `FCA/FCB/FCC` 后退出，不消费旧状态。collector 在 `4DD3AC` 调 colour apply `74C830`，紧接 `4DD3B2` 调 Gamma apply `ADB18C -> AD4FF2`。`AD500E..AD5014` 在第一个 flag 非零时翻转 `0x206E198 +0x3F88` bank selector。两次调用邻接不证明它们接受的是同一代新结果。

新增 12 项 flag case 执行真实 vector constructor、flag producer 和 bank-toggle 前缀，覆盖 flag 0/1/255、skip 0/1、初始 bank 0/1。它们确认上述指针别名、flag 布尔化、skip 清 flag 和消费清零。不重新合并工作副本时，第二次 flag 生成不会再翻 bank。

另 2 项 relay case 执行真实 `89D9CC` 入口、`8A6FA2` 和 `61E824 memcpy`，构造工作副本 `+0x5D = 1`、持久状态 `+0x5D = 0`。连续两轮不运行新 worker，结果如下：

| 条件 | 第一轮 bank | 第二轮 bank | 指令结果 |
|---|---:|---:|---|
| busy = 1 | 0 | 0 | 工作状态未合并，apply flag 为 0 |
| busy = 0 | 1 | 0 | 两轮均重新复制工作副本中保留的 1，再次翻转 |

14 项均通过；`B269D8`、`8A392E` 次状态 helper 返回 0，`457A18` 硬件 helper 也仅模拟返回 0。apply 执行在 `AD5048` 停止，relay 在 `8A6FBE` 或 `89DC7C` 停止，没有覆盖完整 collector、硬件 apply 或相机时序。负控说明该 flag 本身不能区分是否刚完成一次新生产；它不证明相机上会出现两轮无 worker 的构造状态，也不把该状态作为已观测到的固件故障。

## 后续实现必须补足的关系

dispatch `4D76A0` 和 collector `4DCE08` 均会检查 `0x173DD98[4][0]` 的 request ID；dispatch 还在 `4D77F6..4D7802` 增加 `0x1A695A4` 计数。这里没有证明该计数随每个组件流转，也没有证明快照在异步任务期间不可被改写。

共同调度入口、`329ADC` 的 snapshot/prepared 同时可见位置、colour root 保存的 source-vector 指针和 collector 都是具体研究入口。生产联合处理仍需绑定不变的源快照及 native 参数域、记录实际 worker 成功完成的 epoch，并让已接受的 native recipe 与 residual bank 共同提交或共同保留。原有 48 项和新增 14 项检查没有安装或验证这些行为，也不能作为 A7CR 色彩标定或实机验收。
