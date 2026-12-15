# A7CR 六槽原生配方的运行、恢复与验收

> [2.60 当前目标](FIRMWARE-2.60.zh-CN.md)仅接收 v8 revision 2。下文跨版本兼容表、参数 21 的 revision 3 实验及旧 BIN 切换均保留作历史对照。R2 专项结果见[交叉验收记录](validation/sd260/README.md)。尚未发布可刷的 2.60 DAT。

**给正在使用 2.53 的用户**　请继续导出 v7 或 v6。BIN Studio RC3 支持在电脑上制作和迁移 v8，2.53 及更早的机身固件均无法加载 v8。没有通过运行时验收的 DAT 时，请保留原卡、机身版本和可用的旧 BIN。本文的固件测试在电脑上运行，不会连接相机。

[工具下载](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/bin-studio-v1.1.0-rc3) · [桌面安装及六槽制作](BIN-STUDIO.zh-CN.md) · [v8 迁移](NATIVE-CONTRACT-MIGRATION.zh-CN.md) · [2.53 旧卡使用步骤](FIRMWARE-2.53-SD.zh-CN.md)

**此前 revision 3 的对照结果**　[候选 54a8dc4](https://github.com/solomontsao/a7cr-fully-unlocked/commit/54a8dc4807b90de6f465db12f32a321d96f77925)的 revision 3 在指定参数 21 输入上完成四个阶段的同代计算、收集、帧保留和 CPU 上传。收集前改变 CC1，故障代不会生效，下一代会重新计算整套原生结果。参数 0 继续使用原来的路径。以下区分已通过的[离线验收](validation/native-runtime-r3/README.md)、早期反例和机身待验项目。

| 使用场景 | 本轮可核对的结果 |
| --- | --- |
| 同一会话收到重复初始化 | 六个入口按顺序准入，在途生产或已发布内容不被第二次初始化清空。外设单独复位后仍缺少重建证据 |
| 中断发生在 Gamma 或颜色任务中间 | 独立栈交错回放通过。先完成的任务不能单独发布。硬件多核调度和连续负载待测 |
| 已识别的视频路径 | 核对 15 处直接调用、10 个队列回调、5 组备用构造入口和四个目标。另有未覆盖的动态派发 |
| 真实画面 | 没有读取或写入相机。无法认定所有域已应用滤镜，也未验证编码视频或屏幕输出 |

## 选择导出格式

| 目的 | 使用方式 | 结果 |
| --- | --- | --- |
| 在 2.53 上继续使用现有滤镜 | 打开旧项目，选 v7 的 24 图或 v6 的 12 图 | 旧网格和标签。v7 文件 136,026 字节，v6 文件 83,802 字节 |
| 保留已有 v8 的数值和版本 | 打开 revision 1 并另存，未迁移时保留原契约 | 旧配方仍要求实际基底相等 |
| 使用新版绝对参数契约 | 先选“文件 → 项目另存为…”新建副本，核对路径，再执行“迁移旧 v8 原生配方契约…”并保存副本 | v8 revision 2，191,452 字节。使用配方系数，保留原生动态行和及本次用户调整 |
| 离线启用参数 21 | 在 revision 2 的工程副本中，选择“文件 → 启用参数 21（v8 revision 3）…”，确认并另存 | 保留整数及残差，启用额外的基底核对。不会强制机身选择参数 21 |
| 测试整套复位和恢复 | 在项目副本中把所选槽的“整套参数强度”设为 0%，再恢复到 100% 并导出比较 | 0% 清除生效配方及残差。只有项目保留原配方。重新导入零强度 BIN 无法找回原配方 |
| 从含原生配方的项目导出旧格式 | 先另存项目，逐一清除所有含原生基准的槽的原生配方，然后选择 v6/v7 | 保留当时残差，丢弃该副本的原生历史。仅调低强度不能降级格式 |

在 Mac 或 Windows 上安装 [RC3](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/bin-studio-v1.1.0-rc3) 后，先在电脑上保存项目，再逐槽导入配方 JSON、设置短码和强度。保存 `.a7crproject` 便于恢复基准。导出后重新打开，检查六槽、标签视图、目标格式、契约和文件大小。原生项目仅用于离线验证。DCP/CUBE 当前提供旧网格拟合，完整原生联合拟合及照片预览仍缺经标定的 A7CR 像素模型。

源码用户可在安装同版桌面依赖后使用以下命令。请换用自己的输入路径和新的输出文件名，保留旧文件。

```text
python -m bin_studio --cli inspect old-v8.BIN
python scripts/inspect_sd_lut.py migrate-native old-v8.BIN absolute-v8.BIN
python -m bin_studio --cli inspect absolute-v8.BIN
python -m bin_studio --cli migrate-native old-native.a7crproject --output absolute.a7crproject
python -m bin_studio --cli enable-profile21 absolute.a7crproject --output profile21.a7crproject
python scripts/inspect_sd_lut.py enable-profile21 absolute-v8.BIN profile21-v8.BIN
python -m bin_studio --cli inspect profile21-v8.BIN
```

文件迁移保留配方整数、残差和标签。revision 变更会改变适用条件，不能据此推断两者实拍颜色完全相同。当前 2.53 只应使用其支持的旧格式，根目录文件名为 `A7CR6.BIN`。换卡前备份可用版本并核对 SHA-256，实际制卡和冷启动请遵循[对应固件指南](FIRMWARE-2.53-SD.zh-CN.md)。删除卡上 BIN 不会自动清除已持久化的数据。

## 六槽实测范围和参数适用条件

[RC3 桌面验收](validation/bin-studio/1.1.0-rc3/native-recipe-contract-review.json)包含 2.47 的 v6 和 2.49 至 2.53 的五份 v7 样本，共两种不同的文件内容。导出与原件逐字节相同。RC3 源码 ZIP 的 `docs/examples/` 内含 [revision 2](examples/recipe-v8-r2.json) 及 [revision 3](examples/recipe-v8-r3.json) 的示例。请在新工程试用，保留可恢复的原工程。

### 六个槽位的原始计算能否复现

[六槽算法对照](validation/native-runtime/six-slot-control.json)为每个槽位分别使用两种输入码，共 12 组。参照组使用原始算法和相同的目标表数据，未安装自定义参数消费者。逐一校对四个 Gamma 行号字段及一处残差表指针所指的实际内容，按相同位置比较后，2,708 字节 Gamma 输出和 6,652 字节颜色输出逐字节一致。两边各 1,215 字节的残差表也一致。两种输入码 `0x302` 和 `0x307` 都选择工作域 0。

该项在收集前读取软件输出。额外检查槽 1 两次回放的共享写入区，除输出缓冲和协议状态外，当次各观察到 9 个不同字节。其中两个选择器等待共同提交，三个字节为 Gamma 行号，其余四个来自计时器。这里只核对指定内存范围，无法证明所有读取者都已隔离，也不是实拍色差测量。

### 参数 21 的修正和早期回退对照

新版 revision 3 使用参数 0 的创作基底。原始算法选择参数 21 时，必须选中 Gamma 域 1，并分别核对矩阵与 CC1 的第 1 组选择器和参考系数。任一项不符或在收集前发生变化，整代失效。核对通过时，把作者的绝对系数带入机身算法，保留本次动态行和、调节量和选择逻辑。创作基底与机身实际选择可能不同。0% 是完整复位，1% 从文件中的创作基底插值，两者可能出现色彩跳变。

[本轮六槽对照](validation/native-runtime-r3/profile21.json)在每个槽上独立运行原算法，交替改变两个任务的先后顺序。六组均在第一代提交。每组核对 2,708 字节 Gamma、6,652 字节颜色和展开后的 1,620 字节残差。原始计算中槽号、行号和临时地址的对齐规则见[对照实现](../tools/native_recipe/cp_absolute_profile_probe.py)。这是软件数据对照，不能把这些数量换算成实拍色差。

[恢复对照](validation/native-runtime-r3/reset-pair.json)在第 6 槽两条生产任务返回后改变 CC1，并与第 5 槽复位后再计算一次的对照比较。两组均走完两次计算后，全部三个缓冲逐字节相同，未屏蔽或重定位任何字节。只将初次计算与第二次计算比较时，颜色缓冲的 `0x634`、`0x66b` 有差异，尚未确认字段用途。

#### 旧 revision 2 的拒绝原因

以下表格是上一版的对照。revision 2 沿用该约束。请勿将这张表读成 revision 3 的验收结果。

[来源输入对照](validation/native-runtime/profile-matrix.json)在原始父任务执行前设置输入，随后由原始算法决定参数编号与 Gamma 域。输入字段相对主输入区加 `0xE18` 的位置计算。该对照只按偏移描述 `+0x3C`、`+0xA8`、`+0xB4` 三个输入。它们没有与具体录制规格建立真机对应关系。下表使用合成六槽文件，槽位分工与 2.53 默认 BIN 不同。

| 测试槽位 | 输入 (1, 2, 0) | 输入 (0, 2, 0) |
| --- | --- | --- |
| 1、2、3、6 含原生配方和残差 | 颜色参数 0、Gamma 域 0，首代整套提交 | 颜色参数 21、Gamma 域 1，拒绝首代，第二代重算原生并提交 |
| 4 仅有残差 | 原生参数配合该槽残差 | 原生参数配合该槽残差 |
| 5 整套复位 | 原生参数和原生网格 | 原生参数和原生网格 |

[第 6 槽的独立复核](validation/native-runtime/source-profile-review.json)和[原始观测](validation/native-runtime/profile-trace-independent.json)显示，参数 21 的拒绝点在颜色处理。Gamma 域 1 已被接纳，第一条主 CC1 回调收到参数 21，无法使用仅声明参数 0 的绝对配方，记录内部失败码 14。该代没有发布。重新调度后参数仍为 21，双 worker 重新计算完整原生结果。帧读取的全部 1,620 字节与单独计算的原生网格吻合。内部失败码与 SD 事务错误码分开记录。测试在这组对照中显式控制非配方传输的拒绝结果。

[历史基底对照](validation/native-runtime/historical-bases.json)核实了参数 0 与参数 21 的选择器。两套基底的 64 字节 CC1 有 24 字节不同，576 字节矩阵有 367 字节不同。当前仅使用[共用系数参考](../tools/native_recipe/assets/parameter21.json)，不能推断为某台相机的个体标定。

## 一次变化怎样生效

1. AP 先检查文件、包摘要、契约、记录和空间预算。模拟能力 3 接受 revision 2 和 3，保留各自的资格规则。revision 1 需显式迁移。测试描述符只用于合成文件系统，未写入已发布的 DAT。
2. AP 按原事务保存资源和 CP 窗口，最后提交 CP。重启时优先处理日志。用有效 v6/v7 切回时会恢复旧六槽网格并清空 70,272 字节原生包。数据区之外的默认 Gamma 表、锁和状态初始值须保持原样。
3. CP 将每个请求关联到独立代次。获取新输入之前先排除未完成的任务。父任务、两个 worker、伴随队列和定时器的执行或拒绝分别记账。入队返回、busy 清零和真实算法执行有不同的意义。
4. 原生矩阵、CC1、Gamma 和残差分别留下本代处理结果。两条 CC1 路径择一生效。全部必需阶段匹配，且生产者已返回、无未结束的源任务，主收集器才允许推进两个选择器。备用收集器不能单独推进 Gamma。
5. Gamma 的外层输入令牌和内层系数均可能命中旧缓存。受管请求保留原始可用性和优先级判据，重新运行需要的计算。原生输入不可用时不得补写成功状态。
6. 残差由 1,215 字节展开成 405 个 32 位字。颜色 worker 在归还共享工作区之前保存本代结果。收集时重新核实原始指针、标记、所有者和代次。图像帧按引用持有独立快照，最后一个持有者归还前不能复用。
7. 主收集器分别记录两次原始应用函数的返回。软件发布状态还要求内部 Gamma 的选择器实际切换。相机 ISP 实际锁存的时间和视频编码结果须单独验收。

## 从 AP 事务到 CP 消费者

[跨格式回放](../tests/test_native_cp_joint_frames.py)先在合成文件系统中运行实际编译的 AP worker，依次写入 v8 revision 2、v7、v6、同一份 v8。每轮都再执行一次相同输入，验证没有二次换写。每次写后按整个文件比对，保留锁和代次的初始值。最后把 AP 产生的 78,464 字节数据窗口交给带帧存储的 CP 组合，依次应用槽 6、槽 5 的整套复位、槽 6 的原配方，并验证已持有的帧。

[中断与队列回放](../tests/test_native_cp_irq_schedule.py)又执行 revision 3 → v7 → v6 → revision 3，将最终 AP 数据窗口直接交给 CP。它经过比较器入口、父任务、两个主要和六个辅助处理任务、定时器、收集器、帧构造、尾部回调及 CPU 上传。暂停 Gamma 后触发下一次中断，颜色先返回，收集仍被拒绝。相反顺序及晚期失配见[颜色任务抢占](validation/native-runtime-r3/colour-schedule.json)。

两个场景均固定给 AP 一份合成能力记录。CP 数据窗口不含该记录和合成文件系统的可执行组件。中断时间、外部事件、其他核心应答及部分存储由离线环境提供，实际硬件时序仍需测量。

## 恢复与排查

| 观察 | 处理及验收依据 |
| --- | --- |
| 损坏、契约不同或历史记录不完整 | 拒绝将 revision 1 解释为 revision 2。保留原文件和版本，检查迁移报告及匹配的能力记录。不要手工修改版本字节 |
| AP 中途断电 | 离线测试覆盖资源换名、部分 CP 写入和提交记录写入前后。下次先根据日志恢复整套旧内容或完成提交，保留无法确认的日志与备份 |
| worker 被取消、缺阶段、任务被拒绝 | 等持有输入的任务都返回，调度两个原生 worker 重算整套结果。原生输入仍不可用时等待新来源，不能让单个阶段冒充整套成功 |
| 读者仍在使用或快照已满 | 保留旧帧和新候选，等待可用条件再提交。禁止覆盖仍在引用的内存 |
| 同槽复用或切回原生后颜色异常 | 同时检查紧凑数据、原生指针、展开数据、上传标记与帧代次。只观察四阶段状态不足以发现旧缓存 |
| 视频疑似闪线 | 保留当次 BIN、版本、SD 诊断、录制规格、槽位及相机原片。分别观察屏幕和原片，记录出现时间。离线覆盖不能证明闪线已消失 |

原生恢复是重新生成本代的原生处理结果。0% 是项目的整套复位操作。AP 日志处理文件事务。三者均不执行机身固件降级或恢复出厂 updater。出现无法辨认的恢复证据时保留原件，不要清空日志反复重试。

## 容量和真实队列

[静态分配审计](validation/native-runtime/frame-capacity.json)核对 2.53 的两份 FAT、CP 资源打开指令、DMMCFG 映射及分配项。主池配置 13,107,200 字节，保留 490 帧和原有 26,552 字节步长。剩余 96,720 字节中使用 93,360 字节保存关联和 56 个快照槽，余量 3,360 字节。多个帧可以引用同一代。第 57 个仍需新槽的请求必须等待。资源 0x39D 配置 6,480 字节，只够四份原始展开数据。两个候选缓冲的快照另用独立数据页。启动时仍检查实际服务返回的长度和所有权。

[顺序切槽](validation/native-runtime/slots-1-to-6.json)逐槽检查本代发布和上一代持有的帧。[连续切换与失败回放](validation/native-runtime/joint-frames.json)使用非均匀有符号网格，对照固件置换表独立计算全部 405 个字。连续槽位为 1、6、3、3、4、5、1，其中 4 仅有残差，5 为整套复位。恢复序列在第二代故意偏移展开指针。两次应用的返回掩码依次为 3、0、3、3，已发布代次为 1、1、3、4。另有用例在解锁后覆盖临时内存，检查已捕获的完整结果。此项使用显式准入与退役边界。

[真实父任务测试](../tests/test_native_cp_workers_parent.py)从原始队列接收、输入复制、两条 worker 的原始计算一直跟到收集和帧复制。正例明确控制其他任务的传输结果和原始事件输入，负例保留待处理的伴随任务，验证主收集器不能抢先提交。独立测试分别覆盖定时器重复调度、被取代的回调、拒绝入队、跨任务锁交接和前代仍有读者。单独通过的路径不能合并声称已在同一次启动中完成所有任务的真实并发运行。

## 容易发生混用的三个时刻

### 两个 worker 已返回，其他任务仍未完成

[伴随队列测试](../tests/test_native_cp_companions.py)从父任务首条发送指令开始，使用六条伴随队列各自的构造器、接收端和原始处理函数。父任务的后续处理结束前，两组选择器保持原值。该场景共有 12 条队列记录。传输采用按值复制的离线模型，首段调度和事件输入 `0x1000100`、`0x8080` 明确给定。

原顺序中，尾部回调可在来源归还后读取 Gamma。暂停第一代回调、允许第二代成功发布，再恢复第一代，会读到第二代缓冲。两次对应字段恰好都等于零，不能据此断言存在可见色差或视频闪线。

受管路径把尾部请求保留到主收集成功后再发送。队列接受消息就保留来源，直到回调真正返回。测试在读取前暂停，下一次来源接纳、写入及重复回调都被挡住，恢复后仍读取第一代，正常归还后可接纳下一代。另有[发送拒绝与重复消息测试](../tests/test_native_cp_workers_post.py)。定时器状态占 80 字节，尾部队列占另外 32 字节，最多 6 条在途记录。超额拒绝，发送失败归还登记，全零旧包沿用原时机。该上限和滤镜的六个槽位互相独立。

### 已调用一次或两次应用函数，随后发生取消

[晚期取消](../tests/test_native_cp_workers_parent.py)分别停在第一次调用前、颜色返回后和两路都返回后。若本次提交被撤销，读者保持隔离。只有另一个代次通过两个原生 worker 的重新计算、收集和提交，才解除隔离。两次连续撤销后会等待新来源。[旧帧仍在复制时的负控](../tests/test_native_cp_workers_late_recovery.py)在入队与实际执行两个时刻核对复制计数，防止重算覆盖尚未复制完的旧数据。这些结论覆盖软件读取顺序，不承诺撤销已经送入硬件的画面。

### 同一帧可能经过主路径与备用路径

| 入口 | 本次检查 | 验证范围 |
| --- | --- | --- |
| 帧构造与复制 | 进入整个构造器时登记，内层复制也单独登记。若参数切换跨过构造起点，返回前取消该帧的代次资格 | [外层构造器测试](../tests/test_native_cp_joint_frames.py)使用 3840 × 2160 的输入尺寸，不能推断帧率、编码器或录制状态 |
| 主上传和两条准备路径 | 先尝试获取互斥锁，再检查原生就绪与帧代次，返回时归还。超时设为 0 | 在同一工作区有其他任务时会走原有拒绝路径。争用对帧率的影响仍需测量 |
| 五组备用构造与上传 | 取锁后复核代次，整组结束才归还。拒绝时跳过该对调用 | 三组域 3 收到空描述符，域 1、2 各一组使用自己的原生数据。未给这些传输发放主域回执 |
| 状态缓存和残差回执 | 核对代次、稳定快照地址和完整目标地址。原始获取锁、八段复制、释放锁及清门状态完成后才允许复用 | 失败、撤销、重复完成、地址复用、目标变化和强制上传均有负控。真实 ISP 锁存和输出仍待验 |

两个颜色描述符过去可能分别指向稳定快照和已归还的临时区。新实现使两处指针和标记对应同一代。在已发布快照与另一帧共存时，旧帧不能获取新一代回执。非空 v8 包在首次准入前禁止使用旧缓存。空包的 v6/v7 路线保留原有行为。

[入口及回执测试](../tests/test_native_cp_publication_ack.py)对照[指令清单生成器](../tools/native_recipe/cp_publication_trace.py)，覆盖本次观察到的入口。[九代复验](validation/native-runtime-r3/six-ack-profile21.json)使用六槽合成输入。第 7 代注入损坏指针，保留第 6 代。第 8 代整套复位。第 9 代恢复第 5 槽，与先前同槽哈希一致。此槽位与 NC 实拍没有等价关系。

[五组备用显影入口](validation/native-runtime-r3/alternate-paths.json)分别关联一般显影、检测显影和预览显影。对同一合成帧先调用主入口，再调用备用入口，最后再进主入口，五次对照中的最后一次主读取都被拒绝。备用计算会更新残差指针，使旧代次失效。这是保护机制在指定顺序下的表现，无法据此断定相机会按该次序执行。需要能关联同一帧的拍摄参数、帧编号、调用顺序、目标通道和相机屏幕或原片结果，才能决定应保留独立原生处理还是适用同一套配方。

### 三个同伴核心的中断应答

主路径回归用给定的同伴应答检查接收器和失败处理。新增的[中断应答回放](validation/native-runtime-r3/upload_peers.py)再运行三个同伴核心各自的原始处理函数。模拟器只提供核心编号、调度顺序、事件唤醒、目标寄存器存储和故障输入，不直接填充成功掩码。六个槽分别采用三核心排列的六种顺序。收到全部应答后才能完成八段复制。每次先测试零个、一个、两个核心响应后出现故障，故障输入触发的 18 次退出均返回 `-41`，没有复制或可复用的回执。迟到处理函数不会恢复已清空的状态，重试使用新的票据。详见[结果](validation/native-runtime-r3/upload-peers.json)。

[跨代迟到响应实验](validation/native-runtime-r3/late-peer.json)进一步暂停上一轮的同伴处理函数，等下一轮已经发出请求后才让其退出。三个同伴核心分别测试，旧函数退出都没有给本轮记账，必须等待本轮新的应答。

同一解释器按顺序切换寄存器上下文。它可以验证先后关系，不能测量真实的多核延迟、缓存一致性、总线完成时刻、实际中断路由或 ISP 采用了哪一帧。

## 为什么还不能生成新的可安装 DAT

[初始化对照](../tests/test_native_cp_hot_init.py)复现了旧版强制重启清空颜色缓冲、帧代次依然有效的情况。现在用同一生命周期锁约束六个启动入口，只允许匹配原生顺序的首次初始化。重复任务、错序、在途与取消状态不会重置正在使用的缓冲。两条初始化函数完整执行，其余覆盖入口或注册片段。

[历史启动表对照](validation/native-runtime/startup-order.json)覆盖 4 个处理器编号与 3 个启动模式。强制重复激活是测试输入，没有证据说明正常机身一定发生该事件。尚未完成整机冷启动或 ISP 在 CP 存活时单独复位的恢复验证。

[独立复核](validation/native-runtime-r3/ack-restart-review.json)确认同会话重复激活受到保护。三个同伴核心的应答及模拟寄存器无法证明 ISP 锁存。备用域尚未确认适用的色彩逻辑，间接读取和持续并发没有完整证据。布局报告保持 `installable=false`、`all_reader_entries_covered=false`、`joint_runtime_accepted=false`，没有发行安装能力记录。

## Mac 和 Windows 复跑

请使用 Git 克隆[完整仓库](https://github.com/solomontsao/a7cr-fully-unlocked)，保留 `.git` 目录。脚本会在结束时读取提交标识和工作树状态。离线包的 `repo` 目录可供查阅或单项回放，不能直接生成完整的 Git 验收记录。准备 Python 3.12 和数 GB 临时空间，在仓库根目录执行本平台命令并指定新的输出路径。

没有指定本机文件时脚本从同一仓库下载已发布的 2.53 DAT，核对固定 SHA-256 后在临时目录读取 AP、CP 和内存分配表。脚本不访问 USB 和物理 SD 卡。测试输出中的 `inputs` 含从个人测试固件提取的组件，留在本机。

macOS 可执行以下命令。

```bash
python3.12 -m venv .venv-native
.venv-native/bin/python -m pip install -r requirements-sd-lut.txt
.venv-native/bin/python scripts/verify_native_firmware.py --output ../a7cr-offline-mac
```

Windows x64 PowerShell 可执行以下命令。

```powershell
py -3.12 -m venv .venv-native
.\.venv-native\Scripts\python.exe -m pip install -r requirements-sd-lut.txt
.\.venv-native\Scripts\python.exe scripts\verify_native_firmware.py --output ..\a7cr-offline-win
```

已有完整 2.53 DAT 时，在最后一条命令追加 `--source-dat <本地路径>`。已提取原始输入时可改用 `--cp <cpapp-b.bin> --ap <appFw.so> --n8 <n8.img>`。只提供 CP 和分区时不会执行完整 AP 组件组。用包含空格的路径时请加引号。

查看 `verification.json` 的提交、源码摘要、依赖版本、测试文件和失败或跳过计数，再与 `layout.json` 的机器码摘要核对。原始结果在 `tests.xml`。输入哈希不符、测试被跳过、构建期间源码变化或缺少组件时均不得据此签发能力记录。若需单独回放连续切槽，使用同一虚拟环境执行以下命令。

```text
python -m tools.native_recipe.cp_joint_frames_probe --cp <cpapp-b.bin> --output frames.json
python -m tools.native_recipe.cp_frame_pool_capacity --n8 <n8.img> --output capacity.json
```

## 复跑六槽与来源对照

以下命令在已安装依赖的环境中运行。把 `<CP>` 替换为本轮输出目录中的 `inputs/target-cp.bin`，或同一 SHA-256 的已提取文件。输出文件使用新路径。A7CR 六槽表格和来源对照独立于常规 pytest 计数。

```text
python research/native-bin/firmware/commit/six-slot-control.py --cp "<CP>" --output paired.json
python research/native-bin/firmware/commit/profile-matrix.py --cp "<CP>" --output profiles.json
python research/native-bin/firmware/commit/source-profile-observer.py --cp "<CP>" --output observed.json
python research/native-bin/firmware/commit/startup-order.py --cp "<CP>"
```

第一条把每个槽位和同一算法的参照输出比较。第二条在父任务上比较两组输入，记录首代结果、恢复代次与已有帧的实际网格。第三条在第 6 槽对同一组失败输入分别进行普通回放和只读观测，另有一组成功对照。最后一条只打印调度记录。

可选的历史基底复核仅在已保存本人历史资料时运行。目录中需有 `unit-02a40001.bin` 与 `unit-02a4000d.bin`。脚本只读取两个本地文件，若参数 0 与仓库参考不匹配就停止。请勿公开机身原始资料。

```text
python research/native-bin/firmware/commit/compare-profile-bases.py --units "<历史表目录>" --output basis-check.json
```

## 验收归档与交叉校验

[当前三路对照与复核](validation/native-runtime-r3/README.md)单列本次源码、机器码与验证范围。[历史版本 8424ffc](validation/native-runtime/final-ci.json)的 685 项测试和 14 个组件只对应上一次提交。

复查时以[验收索引](validation/native-runtime-r3/README.md)为准。下载同一轮 GitHub Actions 的三份原始 ZIP 并对照索引中的存档 SHA-256。以下命令中的文件名请换成下载的实际名称。

```text
python scripts/compare_native_runs.py mac.zip windows.zip windows-comparison.zip --output comparison.json
```

该工具比较两平台的输入摘要、受测源码清单、测试标识和各组件机器码，单独保留诊断差异。若只对比常规 Mac 和 Windows，可省略第三个 ZIP。常规测试保留 Python 的异常诊断。Windows 独立对照先在两个新进程核对开启和关闭诊断时的寄存器、内存及模拟错误，再在单独的测试进程中复跑同一套用例。对照进程的标准错误流必须为空。若需本地复跑对照，使用 Windows 普通命令，另选全新的输出路径并加 `--windows-comparison`。不能据此忽略其他异常。

## 真机验收保留项

待连接机身后，先只读核实机型、固件版本、现有资料和可恢复备份。后续需要分别验证六槽基底、0% 与 100%、旧 BIN 切回、同槽冷启动和换卡第二次冷启动。视频单列 4K/60、S35 关闭、NC 槽，同时核对屏幕和录制原片，并对照其他槽、原生、静态照片与持续录制。还需要核对实际分配、锁等待、丢帧、热重启、异常后整套回读和原始画面对比。当前没有连接或写入相机。
