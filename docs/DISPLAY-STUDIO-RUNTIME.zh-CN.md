# A7CR 全局后屏研究：原生消费者验证

本模块已经把独立实现的显示补偿消费者接入两份固定 A7CR CP 映像的普通显示上传路径，可生成**离线研究 CP 候选、完整源文件还原记录和验证报告**。原始指令回放覆盖参数上传、原生状态保持及共享通道整套恢复。尚未将候选安装到机身，没有生成可安装 DAT；物理后屏、EVF/HDMI 隔离、所有模式及色度计验收仍待完成。

## 已确认的 A7CR 通路

只读检查绑定两组完整 CP/AP 的 SHA-256，拒绝未知映像、混用版本以及任何字节变化。2.53 与 2.70 的 16 个显示函数和回调表区间逐字节一致。代码和数据位置另经原始启动、内存初始化和页表指令回放验证，不能仅凭空白字节判断可执行性。

| 原生参数 | 已验证的输入和消费方式 |
| --- | --- |
| RGB 增益 | 三个字节，经原生回调写入三个 8 位字段 |
| Matrix2 | 12 个 16 位输入字；前 9 个系数取低 10 位，按带符号 Q8 解释；后 3 个偏置字取低 8 位 |
| 显示曲线 | R/G/B 各 49 个 16 位样本，每个样本取低 11 位，共 147 点 |
| 刷新 | 原生显示参数选择函数汇合到 Matrix2 和 Gamma 上传，独立 RGB 获取及上传路径也已重新对应 |

这些结构来自 A7CR 的实际指令和原生回调表。上游 A7C II 的原位置不能直接套用。上游调色方案参见 [PR #123 固定提交](https://github.com/QAQLeonard/a7c2-tools/tree/44c6d7fcb0fbac0b39dfdd03c1c8574c662ad6ac/src/looks/looktool)；本模块没有复制其补丁、设备访问或部署实现。

已从 A7CR 本身的 PanelColor 子系统构造、公共枚举转换、队列命令、原生接收和参数处理函数闭合**逻辑后屏 slot 0**；EVF 两种选择对应逻辑 slot 2/4。slot 1 没有被认定为后屏。路由回放使用原始 CP 指令，RTOS 分配和消息队列边界以隔离内存建模，未声称完成整个实时调度器回放。

实际 channel 由原生 BK4 配置数据库的五个值动态选择，别名表由原生初始化器建立。两版各验证了全部 1024 种合成映射和反向切换；这些不是用户机身配置读回。已解码的 channel 0 是空回调，channel 1 上传这些显示字段，不能把 channel 1 自身命名为 LCD。新消费者只对“逻辑 slot 0、原生 channel 1、原生活跃状态为 1”的事件补偿，保留其余路由。未知物理映射和其他 channel 的实际显示效果仍需真机确认。

## 参数保持、相对调整与恢复

`tools.display_calibration.native.NativeParameters` 保存完整的原生参数快照：3 个增益字节、12 个矩阵输入字和 147 个曲线样本，共 321 字节。它是研究快照，既不是现有 SD BIN，也不是相机可加载格式。

`compose_parameters(baseline, parameters)` 从给定基线重新计算一次调整。相同参数反复应用不会累加；默认参数保持基线字节；矩阵的三个偏置输入字保持不变；超出原生带符号 10 位矩阵范围会报错，不静默截断。`NativeTransaction.restore()` 返回完整原始快照，计算失败保持当前快照及事务代数不变。

此处的相对矩阵在原生矩阵之前组合，曲线作用于归一化后的原生曲线输出码值。桌面预览则按 sRGB 解码、线性 RGB 调整、相对曲线、sRGB 编码处理。原生数据域、面板响应、处理顺序与桌面预览之间尚未完成标定，因此不能声称两者像素等效，也不能将桌面九个参数自动标为已在机身全部生效。

上面的 `NativeTransaction` 是参数层模型。实际 CP 消费者另使用固定 4176 字节配置：定点 RGB 倍率、3×3 相对矩阵和 2048 项原生码值曲线表，运行时不执行浮点拟合。Matrix2 和 Gamma 使用原始调用点已经生成的新鲜缓冲区，偏置字和原始缓冲区不被改写。RGB 在最终上传边界补偿，原始 getter、原生栈输出及后续状态回写均保留原值；不会把调整值写回原生基线。

消费者在第一次有效 Matrix2 事件保存完整 Matrix2、Gamma 和原生 RGB 快照。相同参数重复刷新从新鲜原生输入计算；系数超界则整套回退。非后屏接管同一 channel、后屏离开该 channel 或失活时，先经原生消费者恢复三个阶段，再执行当前原生事件，包含“新目标先只刷新 RGB”的情况。非后屏使用不同 channel 时不释放当前后屏快照。

状态中的 `baseline_prepared` 只表示已有完整可恢复快照，**不表示三阶段在同一帧同时锁存**。Matrix2、Gamma、RGB 仍遵循原生刷新顺序。没有自造跨核心帧围栏、物理寄存器锁存证明或持久化恢复日志。

## 离线候选与源 CP 还原

桌面第六页读取同版固定 CP/AP，生成一个全新输出目录：

- `cpapp-display-research.bin`：等长 CP 候选，接入六处普通显示上传调用。
- `RESTORE.json`：原始片段、候选及源文件完整 SHA-256、配置和消费者身份。
- `REPORT.json`：参数、所有允许修改片段、逻辑路由、原有组件保留及验收边界。

开发接口为 `build_candidate(cp_bytes, ap_bytes, parameters, enabled=True)`，返回 `image`、`restoration` 和 `report`。`restore_candidate(candidate_bytes, restoration)` 只接受完整摘要对应的候选和记录，输出必须与固定源 CP 逐字节一致。恢复到新文件 `cpapp-restored.bin`；此操作是**本地文件还原**，不是机身回刷或恢复原厂状态。

用户不需要编译器、Unicorn 或 Capstone。应用携带固定消费者资源并核对资源及 C/汇编源码摘要。可选开发构建使用 Zig 0.13.0 和 `python -m tools.display_calibration.build_consumer --help`，不包含设备访问或部署流程。

2.53 使用原始可执行文本尾部；2.70 使用固定映像中现有可执行代码的未使用尾部。部分位置位于旧构建器更宽的容量预留范围内，因此适用条件是**精确源映像锁定、实际代码及所有既有片段保留**，不能宣称这些宽预留窗口相互独立。构建器逐项保留 2.70 的 16 个已有组件和 129 个调用、映射、状态片段。BOOT 数据保持原有可写、不可执行属性；新代码位于既有只读可执行页，没有改变权限映射。

## 真实指令回放能证明什么

`NativeUploadReplay` 使用完整、固定 SHA-256 的原始 CP 映像及其回调表，在 Unicorn 的隔离内存中执行既有上传函数。没有替换原生函数，也没有修改 CP/AP 文件。显示寄存器使用普通模拟内存，未打开任何设备。

每组参数由原始指令产生 162 次原生回调：3 次增益、12 次矩阵及偏置、147 次曲线点。channel 1 的完整字段读回与输入低位逐项一致；channel 0 保持原生空实现。基线、调整、整套恢复三次上传后，整个模拟显示寄存器页与基线逐字节相同。测试使用明确标注的非对称合成参数，**不是用户相机的原厂校准读回**。

上述原始消费者验证之外，`ConsumerReplay` 使用实际组装候选执行六个原始上传调用点、完整 RGB 主函数及三个替代调用者的界定片段。94 项回归覆盖两版、全部五个逻辑 slot、四条 RGB 路径、非叠加、原生状态对照、共享 channel、失活、迁移、溢出和半阶段恢复。原始 CP 作为未修改对照，检查原生状态以及整页模拟寄存器的恢复；没有用预期结果替代消费者。

独立验收还执行原始启动和 Main MMU 初始化，核对所有新代码/数据存活及真实页表描述符，并逐项验证原有 2.70 组件没有变化。模拟器仍不能证明物理 LCD 刷新、色彩精度或 EVF/HDMI 隔离，也没有模拟所有工作模式的完整实时帧调度。不能把“原生回调通过”写成“真机验收通过”。

## 只读检查与复现

桌面“全局后屏研究适配”页面先只读核验本地 CP/AP 身份，再生成候选。必须是同版的两份文件：CP 大小为 18,085,024 字节，AP 大小为 99,960,744 字节，且完整摘要命中固定基线。核验报告不包含本机路径或设备标识。AP 只用于身份绑定，不被修改。

普通参数和错误输入测试不依赖固件、设备或模拟器：

```sh
python -m pytest tests/test_display_runtime.py tests/test_display_runtime_identity.py tests/test_display_runtime_candidate.py
```

原指令回放是单独的研究步骤，需已合法持有的完整本地映像和可选模拟器依赖。它不会下载固件或自动寻找相机：

```sh
python -m pip install -r requirements-display-research.txt
python -m tools.display_calibration.verify_native \
  --cp253 /path/to/2.53/cpapp-b.bin --ap253 /path/to/2.53/appFw.so \
  --cp270 /path/to/2.70/cpapp-b.bin --ap270 /path/to/2.70/appFw.so \
  --report /path/to/new-native-replay-report.json
```

把上面的模块名换为 `tools.display_calibration.verify_consumer` 可生成实际候选消费者报告。报告文件必须不存在；输入保持不变。报告分别记录软件逻辑 slot 已确认、`ordinary_display_adapter_connected:true`、`firmware_installed:false` 和 `hardware_acceptance:pending`。旧原始上传报告的 `lcd_identity_established:false` 特指物理输出绑定，新增逻辑字段明确记录 slot 0 已确认。

依赖原始固件的测试位于 `tests/research/test_display_native_firmware.py`、`test_display_routing.py`、`test_display_consumer.py` 和 `test_display_consumer_audit.py`，需显式提供 `A7CR_DISPLAY_CP253`、`A7CR_DISPLAY_AP253`、`A7CR_DISPLAY_CP270`、`A7CR_DISPLAY_AP270`。缺少必需输入会报错。只对固定 2.70 执行消费者测试时可用 `python -m pytest tests/research/test_display_consumer.py -k 270`，选中 47 项，无跳过；不应把未选中的 2.53 用例记为本次通过。

## 完成机身全局后屏适配还需要什么

1. 读回实际机身/模式的 BK4 channel 配置和活跃状态，验证逻辑后屏到物理显示输出的对应关系；不把合成 1024 映射当作真机值。
2. 验证照片、视频、回放、菜单、休眠唤醒等实际路径经过补偿，并检查所有切换时序、计算型/间接调用和原生刷新锁存。完整直接调用扫描已经覆盖已找到的六处上传，不能据此证明所有间接路径不存在。
3. 通过受支持的内部安装流程验收候选的真实生命周期和关闭/还原；本应用没有安装、签名、刷写或机内动态菜单入口。
4. 完成机身物理显示与色度计验收，检查后屏调整是否污染 EVF、HDMI 或实际记录文件，测量实际曲线、白点和色差。

本模块没有更改更新器、固件真实性校验、认证或签名机制，也不包含服务利用、设备注入或刷写入口。离线 CP 功能候选已连接普通显示消费者，物理机身验收仍单独保留。
