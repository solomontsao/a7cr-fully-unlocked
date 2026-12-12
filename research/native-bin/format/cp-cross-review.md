# CP 独立交叉审阅

结论：现有控制器、三种颜色消费者包装和页表补丁的独立组件证据成立，
**完整 CP 四阶段集成仍未通过验收，能力描述符不得发布**。本次没有用 AP
事务通过替代生产者挂接证明，没有相机、SD、签名或发布操作。

审阅绑定的完整源码、文档和证据 SHA256 见 `cp-cross-review.json`。
修复前结果保存在 `*-before-fixes.*`，当前结果单独记录，未覆盖早期发现。

## 已执行的独立核对

- 重新执行控制器和指定真实 CP 的 MMU 测试：**68 通过**，0 失败、错误、跳过。
- 重新执行真实 A7CR 原指令与 compiled joint controller 的消费者回放：
  **252 案例通过**，包括矩阵 216、primary CC1 12、secondary CC1 24。
- 运行 `cp-cross-probes.py` 的 **11 项边界观察**，含真实包装器的顺序失败负控。
- 对基线和映射补丁回放结果比较完整 16 KiB 一级页表及全部七张可达二级页表。
  一级页表逐字节相同；二级页表恰有四项变化，位于 VA `0x124000`、`0x125000`、
  `0x126000`、`0x127000`，仅清除 XN 位。包数据页没有变为可执行。

当前 Thumb 控制器为 **2174 字节**，位于四页专用区域内。编译器检查没有
未归属的可分配段、未解析重定位或额外运行时全局数据。实际 CP 来源仍为
SHA256 `1be9e75a2584849f1d905a4be4ce7d89c5cfb97054c85bb30ad7705cff730f7c`。

独立比较原指令后，parameter 0 下的矩阵 768 字节 bank 步长、`>55` 回零、
拒绝紧凑 bank `32..55`，以及 CC1 的 64 字节步长、`>39` 回零与实现一致。
primary CC1 的特殊 override 条件也与原指令一致：root[3]、`0x1794961`
bit 0、root+`0x1E0` 非零及 root[`0x6B`]==2。共同准入条件保守地禁止整个
自定义记录进入这种 override 路径。

## 本次发现并复验的修复

1. **拒绝后 token 可复活。** 原实现的 `nr_component` 在 request 不匹配时只
   返回 0；恢复旧 request 后仍能使用旧 token。现实现任何失败均清空 48 字节
   token，恢复旧 request 仍为零，必须重新成功 prepare。独立负控已通过。
2. **准备后动态 bank、基底或 override 变化。** 原实现只在 prepare 检查。
   现实现每次 component 使用前重查，并撤销 token。后续调用拒绝行为已复验；
   这项修复不等于已经回滚前面的输出。
3. **pack +68 的 native-table CRC 元数据漏检。** 原实现可接受改写该字段后
   重新计算整体 CRC 的包，虽然表内容本身仍逐字节比较。现实现同时检查表
   内容与声明 CRC，重新签算的相同负控已拒绝。

## 尚未闭合的阻塞

**实际共同生产者和生命周期。** 当前 252 案例使用固定 RAM 中的测试适配器，
固定槽位 0、人工 owner/epoch 和显式 request；没有执行真实 AP marker 到 CP
请求的完整链路、Gamma 生产者、残差消费挂接或原生调度。还需证明六个槽位
在所有目标上下文中如何创建、消费、结束同一次 token，以及它的实际内存
所有权和并发发布规则。非零的 owner/epoch 不是生产者来源证明。

**全阶段统一提交。** 新顺序负控先调用真实矩阵包装器生成定制矩阵，随后
打开特殊 override，再调用真实 primary CC1 包装器。后者已精确回退到原生
输出并清空 token，但矩阵缓冲仍保留之前的定制值。因此，需要真实生产者
在同一次预检与序列化更新中统一提交，或在任一失败后丢弃/恢复所有已生成
阶段。这里观察的是混合的生产者缓冲，没有执行 ISP 上传，不能据此声称
相机已经发生混合画面。

**旧残差路径与合法复位的区别。** 故意破坏旧 `A7L6` 窗口并不影响当前
controller 的 pack/prepare 接受结果；合法 mask 0、残差非零的 pack 与非法
pack 又都使 `nr_prepare` 返回 0。实际 LUT 挂接必须使用同一 token 内的 grid，
或明确校验旧路径绑定；还必须区别合法 legacy/reset 残差模式与无效原生记录，
避免 native 无效时仍只启用旧自定义 LUT。布尔 prepare 结果本身不能完成这个
模式选择。

**pack 不变性与真实上下文来源。** 消费时只比较准备时记录的 header CRC，
不重新计算全部载荷。准备后改坏 Gamma 数据、保留原 header CRC，仍能获得
组件指针；新的 prepare 会拒绝它。该方案因此依赖 pack 在本次 CP 生命周期
中保持不变。页表只证明数据页 privileged RW/XN，并未强制只读。非零对齐的
无映射 context 也会在解引用时异常；真实 owner hook 必须提供存活且可信的
原生对象，不能把“对齐且非空”描述为完整上下文验收。

**映射与后续使用期。** 原始指令和映射 trampoline 的软件页表结果、寄存器与
NZCVQ 保留已有证据。启动锁、硬件准备、cache/TLB 指令仍有明确模型边界；
初始化后的内存复用、实际指令取址/缓存效果及整段生产者调用链尚未验收。
四个代码页映射正确不能单独授权写入能力描述符。

## 文档交叉审阅

`docs/NATIVE-SD-BIN.zh-CN.md` 与 BIN Studio 文档已经明确旧固件不接受 v8、
AP 持久化不等于 CP 激活、模型完整性不等于颜色拟合验收、当前没有真机结果。
这些边界与实现一致。

本次指出的两处表述已由主实现方修改并重新阅读核对：token 段落现在明确
准备校验、生命周期不变性和先前输出不能自动撤销；强度 0% 现在明确清除
自定义原生记录并恢复机身原生处理，不再写成绕过或关闭机身 Gamma/CC1/矩阵。

还建议直接写明：AP 只修改 CP 文件，不在线替换或通知当前已加载的 CP pack；
后续 CP 冷启动的实际载入时序仍须独立验证。当前文档总体没有将组件测试
冒称已完成的新固件。

## 重现入口

在包含 Zig 0.13、Unicorn、pyelftools 的项目 Python 环境中运行：

```sh
python cp-cross-probes.py --repo <checkout> --cp <pinned-2.53-cpapp-b.bin> --output cp-cross-probes.json
A7CR_NATIVE_CP_SOURCE=<pinned-2.53-cpapp-b.bin> python -m pytest -q tests/test_native_cp_runtime.py tests/test_native_cp_memory.py --junitxml=cp-cross-tests.xml
```

脚本只读指定 CP 文件，并在模拟内存中构建候选包、修改负控状态和比较页表。
`cp-cross-review.json` 绑定最终脚本、回放结果和测试日志摘要；它的
`capability_descriptor_release_allowed` 保持 false。
