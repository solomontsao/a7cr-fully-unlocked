# Gamma 消费者包装独立交叉审阅

结论：当前 66 字节 Gamma wrapper 在已回放上下文中的五参数 ABI、原 selector
返回值及阶段内 fallback 均通过独立核对。完整 `0x42BE40` Gamma builder 和
所有 Gamma callee 执行原指令，没有用 callee stub 产生输出。该结论仍是组件
验收，不接受共同 producer、统一提交、实际安装或能力描述符发布。

## 实际执行和来源

- 完整 CP SHA256 固定为
  `1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c`。
- `tests/test_native_cp_gamma.py`：**2 通过，0 跳过、失败或错误**。
- `cp-gamma-cross-probe.py` 重新运行 **94 次**完整 builder：12 组自定义路径
  分别与原生指令数据路由 oracle、原始默认路径比较；29 组拒绝路径分别与
  原始路径比较。总计 **12 正例 + 29 fallback**。
- 在全部 **41 次 wrapper 调用**上独立记录真实寄存器和栈边界，而非仅阅读
  汇编字符串。来源哈希及全部结果见 `cp-gamma-cross-probe.json`。

## ABI 与写入范围

wrapper 的 `push {r0-r8,lr}` 为 40 字节，再留 8 字节，合计 48 字节。原调用的
第五参数仍在当前 `sp+48`，调用原 selector 前复制到新的 `[sp]`。逐调用证据
确认原四个寄存器参数与第五个输出指针不变，原 selector 和 callback 入口都
维持 8 字节栈对齐，返回后 SP 与 r4–r11 精确恢复。

原 selector 的 r0 返回值保存在 `[sp+4]`，callback 结束后写回即将弹出的 r0
位置；41 项原指令回放均确认 caller 取得原返回值。callback 实际收到原 Gamma
input、domain、auxiliary 和 stage 4。仅当它返回有效路由指针，wrapper 才按
domain 读取新行号并同时更新两个输出指针。

本次实际写入主输出的最大范围为 **1142 字节**，aux 为 **64 字节**；原有各
4096 字节逐字节比较覆盖全部观察到的输出写入。另捕获 native 全局地址
`0x206E194`、`0x206E195` 的单字节写入序列和值，正例与数据路由 oracle 相同，
全部拒绝例也与原始 fallback 相同。该观察没有扩展为所有未测试输入的容量承诺。

## Patch 范围

输出恰为 **15 个片段**：file `0x1D000` 的 66 B wrapper、`0x3235D0` 的 4 B BL、
五对 table 地址 MOVW/MOVT，以及三处 2 B `cmp r0,#64`。后者对应原先严格
source-pin 的 `cmp r0,#52`，新增 12 行正好覆盖六槽 × 两个 domain。片段长度
和位置均与声明相符，不写 pack 数据窗口或 64 B capability descriptor。

`prototype_patches` 只返回离线片段，先验证完整源文件摘要和相关布局，并约束
wrapper 位于已审阅代码区域。Gamma 本次采用 `0x125000` 的测试地址，早期颜色
probe 也使用过该地址；这些独立 probe 的地址不能直接拼接成联合安装布局。

## 仍需成立的外部条件

1. gate 仍绑定人工固定的 input/request/token 地址。回放没有证明真实 owner、
   epoch 或 AP marker 到 live CP 的完整传输，也没有安装共同调度 hook。
2. accepted 正例固定使用 builder 首参数 0、selector auxiliary 0；`mode_34`
   两项负控还覆盖 auxiliary 1，并因 input+0x34 的保守检查而拒绝。当前测试 gate
   没有单独拒绝所有非零 auxiliary，不能据此暗示任意 auxiliary 已受支持。
   input/priority 状态均明确构造。两种内部 domain 不能解释为全部照片、视频或帧率路径；
   回放也不宣称覆盖 14 列在所有运行状态下的选择。
3. wrapper 依赖可信 callback 返回已验证的两行路由，并拒绝不支持的 domain、
   auxiliary/priority 与上下文。当前测试 gate 的 domain/basis/override/token
   负控成立，不等于它可以直接用作生产 callback。
4. 一次 Gamma fallback 不能撤回此前已生成的矩阵、CC1 或 residual。原生收集器
   仍可分别采用各阶段结果，必须完成共同预检、生命周期及整套提交/丢弃策略。
5. 指令探针的内存映射便于执行；真实代码页映射已有单独初始化证据，但后续
   所有权、硬件 cache/TLB、实际安装组合与机身验证仍未完成。

因此 `joint_producer_activation_accepted=false`、
`capability_descriptor_release_allowed=false` 保持不变。本组新增研究不属于
已验收的 `c9b0e8b` BIN Studio 构建来源，也不改变其桌面包审阅记录。
