# 2.60 单卡读取、任务退出和视频通知

本页记录桌面应用实验。只接受 **v8 revision 2**。本次没有访问相机、实体 SD 卡或 USB。测试的文件、操作时钟、启动续接、任务交错与外部服务由本地夹具提供。没有生成可安装 DAT，也未验证实际开机时限、ISP 完成、录像画面或机身故障恢复。

## 介质就绪与读取上限

上游固定在 [Hearts-Ace 的 a6dec4b](https://github.com/Hearts-Ace/sony-a7r5-custom-firmware/tree/a6dec4bce5acfb8f12c6cd87169fda7704564b2a/firmware/r5/ap)。[扫描状态](https://github.com/Hearts-Ace/sony-a7r5-custom-firmware/blob/a6dec4bce5acfb8f12c6cd87169fda7704564b2a/firmware/r5/ap/shared/r5_scan_gate.c)与[上电读取](https://github.com/Hearts-Ace/sony-a7r5-custom-firmware/blob/a6dec4bce5acfb8f12c6cd87169fda7704564b2a/firmware/r5/ap/r5_filter_boot.c#L85-L161)支持两个物理卡槽，按槽检查检测、扫描和盘符，再对每槽最多尝试打开三次。15 秒读取预算在调用之间检查，无法中断已经阻塞的同步操作。[文件适配器](https://github.com/Hearts-Ace/sony-a7r5-custom-firmware/blob/a6dec4bce5acfb8f12c6cd87169fda7704564b2a/firmware/r5/ap/shared/r5_fsys_adapter.c#L31-L60)每次请求上限 1,024 字节，全程最多 128 次，容量上界 131,072 字节，比本项目固定 191,452 字节的 R2 包少 60,380 字节。

本次[单卡读取器](../../../tools/sd_lut/runtime/firstframe_stream_read.c)和[生成器](../../../tools/sd_lut/runtime/firstframe_stream.py)保留原有文件名 `A7CR6.BIN`、事务、空间校验和整包检查。启动先处理旧事务，再读一个已经独立确认的卷。卡槽的挂载请求、检测请求或应用线程已启动都不足以证明卡已就绪。没有盘符轮询或第二卷回退。原[无卡实验](../../../tests/test_sd260_continuity_sdk.py)会尝试 31 轮 × 26 个盘符，共 806 次打开。本次未取得介质凭据时为 0 次。已确认盘符但无法打开时最多尝试 3 次，两次间隔各请求等待 1 秒。出现读取错误、归属不明或关闭失败立即停止，不重开或重复关闭。

| 读取情景 | 打开次数 | 读取次数 | 实际得到的字节 | 结果 |
| --- | ---: | ---: | ---: | --- |
| 未确认介质或无有效代次 | 0 | 0 | 0 | `-204` |
| 已确认卷但连续打开失败 | 3 | 0 | 0 | `-206` |
| 打开返回值与句柄不一致 | 1 | 0 | 0 | `-205`，保持隔离 |
| 正常读取 | 1 | 26 | 191,452 | 单次最大请求 8,192 字节 |
| 接口每次最多返回 1,024 字节 | 1 | 189 | 191,452 | 通过 |
| 接口每次最多返回 1,008 字节 | 1 | 192 | 191,452 | 通过 |
| 接口每次最多返回 1,007 字节 | 1 | 192 | 191,452 | `-207`，无法再检查文件结尾 |
| 接口每次仅返回 1 字节 | 1 | 192 | 192 | `-207`，达到读取上限 |
| v6、v7、v8 revision 0、1、3 的测试头 | 1 | 1 | 64 | `-90`，不读正文 |

读取上限包含 64 字节头、正文和最后一字节的 EOF 探测。遇到短读时缩小下一次请求，保留 1,024 字节的请求窗口下限，最后的剩余段按实际长度读取。`requested_bytes` 是申请字节总量，`bytes_observed` 是文件实际返回字节数。两者不能代替 AP／CP 或 ISP 总线传输计量。

两个构建都保留 15 个应用入口。非 LTO 使用 32,000 / 32,768 字节，余 768。LTO 使用 32,204 字节，余 564。另需完整、对齐且独占的 **40 字节**外部状态，旧 36 字节存储不能直接复用。末字保存 24 位不复用的介质代次与 8 位大写盘符。只有本次启动、持有者和工作代次三个非零 32 位标识均匹配，检测、挂载、扫描和拍摄空闲均为真，才可生成该字。启动器应在进入线程前固定快照，介质撤销后必须向匹配的工作线程发出停止请求。验证当前盘符所对应物理介质的服务仍由宿主代替。

## SDK 阻塞、退出及上一笔事务

[服务检查](../../../tools/sd_lut/runtime/firstframe_stream_services.py)逐字节比较 Studio 2.11、留存 2.53 和 2.70 三份应用的 `libInfraFsys.so`、`libInfraInterchipDatatrans.so`、`libInfraMediaMount.so`。每个库在三份样本中都相同。对比使用的镜像目录标注为 2.01，本次按实际 Studio 2.11 样本处理。三个应用本身的摘要不同。结果及方法限定见[服务摘要](stream-services.json)。

- 在被筛选的九个接口中，三个应用都静态导入同步打开、读取、关闭及三个卷信息接口。没有看到 `Fsys_ReadAsync` 或两个取消开关的静态导入。动态加载和所有间接调用仍未穷尽。
- `Fsys_Open`、`Fsys_Read` 和 `Fsys_Close` 各有两个间接调用点。同步读取包含设备加锁路径，设备锁调用 `pthread_mutex_lock`。异步读取的入队函数也包含分配、互斥锁和执行调用。静态调用点不能证明每次都会阻塞，亦不能证明具有硬截止时间。
- `Fsys_SetCancelFlag` 和 `Fsys_ClearCancelFlag` 重置入口参数并共用同一函数体。在日志服务正常返回的前提下，两条静态分支得到 `0x80000010` 或 `0x80000011`。未得到指定句柄已取消、缓冲区已释放或关闭有时限的凭据。没有执行这些镜像中的服务。

[桌面退出控制器](../../../tools/sd_lut/runtime/firstframe_stream_lease.py)由单个控制线程轮询。截止时刻、时钟回退、介质移除或相同盘符换卡都会锁存停止请求。调用方仍须转交停止请求给同一工作代次。原先的关闭调用由原线程持有。任意长的无回复期间都不强制释放资源。即使文件调用已返回，只要线程未退出，也不再启动另一个读取者。实际准入同时要求线程退出、身份一致、没有在途操作、原始关闭返回值为 0、句柄和映射清理完成、挂载及持久内容验证通过。

[七组关闭实验](../../../tests/test_sd260_firstframe_stream_retire.py)用本地操作系统管道阻塞服务，每组连续 10,000 次检查均拒绝新任务。实验结束时由外部测试程序单独释放管道。四组迟返在完整退出并更换工作和介质代次后重新发布一次。关闭失败、先前读取失败遮蔽关闭失败、退出凭据缺失三组持续隔离。这里的 70,000 是检查次数，不代表毫秒数，也没有证明机内能中止永不返回的服务。

另四组在 71 项事务更新至一半、CP 只写入 40,000 字节的模拟断点重启。`run_launch` 观察到应用进入且没有媒体就绪凭据后，宿主回调先复原 71 项，再以 `-204` 停止，全程未调用 SD 服务。正常读取和关闭失败两组也先复原全部文件，只有前者发布。备份损坏时保留日志、维持重启前文件状态，拒绝读取 SD 和发布。所有组恢复原始只读挂载。该实验覆盖旧事务回放，完整物理断电和镜像内的线程启动仍待验证。

## 队列 34 的共享数据

[上一轮对照](../sd260-continuity/video-queue34.zh-CN.md)已比较 2.53、2.70 及联合 2.60 的生产、读取、提交、接收和两项任务描述。六个范围相同。本轮核对器会重新验证这些对照记录，并要求本次队列实验的完整 CP 摘要与原联合版本相同。这仅支持三份样本有共同的软件路径，不能单凭相同代码判断故障根因。

在路由 1、第五槽、颜色参数 21 的离线时序中，任务 147 向任务 99 送入 28 字节控制记录，接收者另读 48 字节共享参数。队列本身传递成功仍可能得到跨代次快照。[C11 组件](../../../tools/native_recipe/firstframe_stream_copy.c)提供一次尝试的读写排他。宿主只允许持有当前代次和当前操作票据的任务继续执行，繁忙时保留原任务稍后重试。释放必须使用相同票据，未能确认结束时永久隔离该对象，计数耗尽时拒绝回绕。没有在机身内安装该组件。

[交错实验](../../../tests/test_sd260_firstframe_stream_copy.py)使用同一 AArch64 读取器的 R2 输出。测试程序决定定时器到期和任务切换时机，实际入队、出队、读写、回调返回和忙标志变化均来自解释器中的原应用。两次更新之间观测到偏移 0、8、36 的字节变化。生产者写入了 45 个不同字节，读取者每次复制 48 字节。

| 测试时序 | 本地读取结果 | 受阻后续动作 | 结束时队列和忙标志 |
| --- | --- | --- | --- |
| 允许读到一半时写入 | 前 24 字节旧、后 24 字节新 | 对照组不仲裁 | 0 / 0 |
| 读先获得票据 | 完整旧值、随后完整新值 | 写入推迟至第一次读回调结束，原任务再次入队 | 0 / 0 |
| 写先获得票据 | 完整新值 | 读操作在写回调结束后开始 | 0 / 0 |

两条宿主线程还同时争用同一对象 256 轮，每轮只放行一方，拒绝 1,280 次错误票据。实验没有穷举所有核间时序。仲裁提供的是读取前后版本一致性，尚无全部队列的接线、平台重新调度或中断延迟证据。这里的 48 字节属于该控制路径，不能等同为视频像素、ISP 上载数据或滤镜色表。不能由本实验认定机身闪线或 2.70 故障已复现或消除。

## 发送事件与消息所有权

[发送端实验](../../../tools/native_recipe/firstframe_stream_video.py)使用另一份本地 CP 夹具。第 195 号原发送任务先从 8 条已入队的通知中取走一条，再从 32、4、4 字节三个片段形成含结束项的 96 字节软件描述。此处停在提交服务入口，未执行硬件服务。下表的返回值和回调时机均为单元测试输入。原发送者、事件函数和等待函数由解释器执行。

| 宿主输入 | 本地观察 | 能否确认对端消费 |
| --- | --- | --- |
| 返回 0，无回调 | 原等待进入任务切换，尚未返回 | 否 |
| 返回 -1，无回调 | 失败分支也触发相同事件，随后等待返回 | 否 |
| 返回 0，等待前调原回调 | 本地事件先到，随后等待返回 | 否 |
| 返回 0，等待后调原回调 | 原任务进入等待，收到事件后恢复并返回 | 否 |

**本地等待返回不足以证明送达。** 四种情景都保留七个在队节点和八份分配，536 字节消息正文未观测到后续 CPU 访问或释放。后两项使用发送者所在逻辑核的独立软件回调。另一次跨核尝试停在当前模拟器没有提供的写入目标，不计为通过。尚未确认对端实际接收、消费、资源归还以及其余异步视频入口。发送夹具和队列 34 夹具共享 AP 构建，CP 变体各有独立摘要，不能拼作一次连续开机或一帧录像。

## 复核方式

以下命令在仓库根目录运行。公开核对使用 Python 3.12 标准库、[规范化测试记录](stream-tests.json)、[服务摘要](stream-services.json)及仓库中已有的队列对照。无需设备或私有镜像。记录只含选定测试属性，不含机器名、用户路径、原始跟踪或固件字节。读取记录可以检查证据的一致性，不会重新执行 ARM 代码。

```sh
python3.12 -B -S -m tools.native_recipe.firstframe_stream_audit
python3.12 -B -S -m unittest tests.test_sd260_firstframe_stream_controls
```

完整实验需仓库既有的获准本地应用及参数夹具、Python 测试环境、C11 编译器和 Zig 0.13.0。本次使用 pytest 9.2、Unicorn 2.1.4、Capstone 5.0.6 及 pyelftools。按既有夹具设置 `A7CR_NATIVE_CP_SOURCE`、`A7CR_NATIVE_N15_SOURCE`、`A7CR_NATIVE_N8_SOURCE`、`A7CR_NATIVE_AP_SOURCE`、`A7CR_ROUTE1_PARAMETER_ARCHIVE` 和 `A7CR_THUMB_ASSEMBLER=zig`。测试仅接受指定样本。请选择本地临时目录存放完整 JUnit，勿直接上传它。

```sh
check=$(mktemp -d) || exit 1
python -B -m pytest -p no:cacheprovider -o junit_family=legacy \
  --junitxml="$check/sd260-firstframe-stream.xml" \
  tests/test_sd260_firstframe_stream_reader.py \
  tests/test_sd260_firstframe_stream_retire.py \
  tests/test_sd260_firstframe_stream_video.py \
  tests/test_sd260_firstframe_stream_copy.py
python -B -S -m tools.native_recipe.firstframe_stream_audit "$check/sd260-firstframe-stream.xml"
```

[核对器](../../../tools/native_recipe/firstframe_stream_audit.py)拒绝失败、跳过、缺项、重复或与公开属性不符的运行。44 项应用实验含 1 项构建、24 项读取、7 项关闭与退出、4 项事务恢复、4 项通知事件、3 项队列读写和 1 项双线程争用。另有 6 项纯标准库检查。可使用 `python -B tools/sd_lut/runtime/firstframe_stream_services.py "$STUDIO_LIB" "$N15_253" "$N15_270"` 独立重取三份文件服务证据，依次传入 Studio 样本的 lib 目录、2.53 与 2.70 的 n15 归档路径。缺少私有输入不会被当作通过。

### 可选的本地竞争测试

[双线程测试](../../../tests/sd260_firstframe_stream_stress.c)用 12 个 32 位数字构造 48 字节数据，读写线程各尝试 1,000,000 次。读者检查所有字段都属于同一代，已观察的代次不会倒退。本机分别启用地址与未定义行为检查、线程竞争检查，两次运行均完成且未报告错误。每次放行及推迟的具体次数受系统调度影响。这两次本地压测不计入 44 项应用实验。

以下命令适用于支持 pthread 与相应检测器的本地编译环境，输出只写入新建的临时目录。

```sh
check=$(mktemp -d) || exit 1
for mode in address,undefined thread; do
  cc -std=c11 -pthread -O1 -g -Wall -Wextra -Werror -fno-omit-frame-pointer \
    -fsanitize="$mode" -Itools/native_recipe \
    tools/native_recipe/firstframe_stream_copy.c tests/sd260_firstframe_stream_stress.c \
    -o "$check/stream-$mode" || exit 1
  "$check/stream-$mode" || exit 1
done
```

## 发布条件

本页成果用于验证软件约束。尚需平台提供匹配代次的挂载及扫描凭据、工作线程退出和文件调用终止证据、跨核排他调度、视频对端消费及归还、独立 ISP 完成与复位确认。2.70 共性风险保持开放。请勿将这些应用测试代码或证据文件作为刷机载荷。
