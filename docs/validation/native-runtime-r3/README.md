# A7CR 原生配方 revision 3 离线验收

**可下载 [BIN Studio 1.1.0-rc3](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/bin-studio-v1.1.0-rc3)。当前不发布可刷写的 v8 DAT。** 机身仍运行 2.53 时请使用 v6/v7。本文所称“提交”指把本次计算结果交给软件读取者。真实 ISP 锁存、机身显示及录像结果另行验收。

[双平台制作说明](../../BIN-STUDIO.zh-CN.md) · [迁移与强度](../../NATIVE-CONTRACT-MIGRATION.zh-CN.md) · [生效、恢复和故障排查](../../NATIVE-RUNTIME.zh-CN.md)

## 结论与证据

| 关切 | 可复查结果 | 证据 |
| --- | --- | --- |
| 颜色参数 21 整套回退 | 旧 revision 2 合法地拒绝了不适用的参数。revision 3 在域 1 且两份基底匹配时接纳参数 21，六槽逐槽对照，402 组算术检查和 8 种拒绝与恢复。没有更改旧包语义 | [原算法对照](profile21.json) · [两轮复位](reset-pair.json) |
| 热重启 | 同一会话的启动入口排他。非空 v8 包在首次准入前不复用旧回执，全零包保留旧路径。独立检查 12 组输入 | [启动负控与保护](../../../tests/test_native_cp_hot_init.py) · [独立复核](ack-restart-review.json) |
| 跨队列 | 先暂停 Gamma，再独立暂停颜色。另一任务先返回，收集器仍等待。辅助任务忙碌时，即使外部聚合值为零也不允许提交。未强填任务完成位 | [Gamma 抢占](../../../tests/test_native_cp_irq_schedule.py) · [颜色抢占](colour-schedule.json) · [额外故障注入](irq-review.json) |
| 整套恢复 | 收集前改变 CC1 后，首代没有发布。第二代重算结果与经过同样两次计算的复位对照逐字节相同，比较 Gamma 2,708 字节、颜色 6,652 字节和帧残差 1,620 字节 | [调度脚本](colour_schedule.py) · [独立复位脚本](compare_reset.py) |
| 保留帧与重试 | 六槽、失效、原生重建、重新启用，共九代。175 次有效入口、175 次过期读取拒绝，36 次 CPU 上传包含 288 次原生复制。第 5 槽恢复前后哈希相同 | [九代回放](six-ack-profile21.json) · [脚本](six-ack-profile21.py) |
| 视频读取 | 已知 3 处主入口、8 处准备入口、4 处条件入口、10 个队列回调。另一轮 5 代回放检查 24 次 CPU 传输、192 次复制和 100 次过期拒绝。五组备用入口另作域检查 | [主入口记录](receipt.json) · [备用入口及异常测试](../../../tests/test_native_cp_publication_ack.py) |
| 三核心应答 | 每轮先让 0、1、2 个同伴核心应答，再注入故障，共 18 次，覆盖 10 种不完整次序。6 种完整次序全部成功。在一个模拟器内切换上下文，共执行原始同伴处理函数 54 次 | [回放脚本](upload_peers.py) · [分次结果](upload-peers.json) · [复核](peers-review.json) |

[跨代迟到响应测试](late-peer.json)再分别暂停核心 1、2、3 的上一轮处理函数，等新请求已经发出、其他两个核心已响应后才让旧函数退出。响应掩码分别保留在 13、11、7。额外唤醒发起者也不会复制，直到新一轮对应核心响应后才完成上传。新中断的实际送达仍由测试输入决定，未验证自动超时和真实控制器的进度。见[复跑脚本](late_peer.py)。

每行描述各自的实验。不同实验共享部分数据和路径，不能将这些数字相加作为测试总数。普通回执用例显式提供同伴应答。最后一行的补充实验由各同伴处理函数写入应答位，外部仍需给定核心编号、事件和中断投递次序。

## 组件与工具的版本

[固件候选 54a8dc4](https://github.com/solomontsao/a7cr-fully-unlocked/commit/54a8dc4807b90de6f465db12f32a321d96f77925) · [GitHub 三路运行](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/49470625755) · [逐主机比对记录](final-ci.json)

各次运行使用相同的 134 份输入和源码，36 个测试模块、760 个用例标识及 16 个组件的机器码摘要均一致。三份原始归档的 SHA-256 已与 GitHub 元数据逐一核对。本机 macOS 另一次完整运行也与这三份结果一致。

| GitHub 运行环境 | 通过 | 失败 / 错误 / 跳过 | 标准错误流记录 | 归档 ID |
| --- | ---: | --- | --- | ---: |
| macOS arm64 | 760 | 0 / 0 / 0 | 空 | 16849691414 |
| Windows x64 常规 | 760 | 0 / 0 / 0 | 1,304 段访问异常诊断 | 16849361534 |
| Windows x64 独立对照 | 760 | 0 / 0 / 0 | 测试进程为空 | 16848787035 |

Windows 常规运行的标准错误流有 5,672,801 字节。按调用栈首个函数统计，`mem_map` 1,058 段，`emu_start` 246 段。保留了原始日志。Windows 对照在两个独立进程中先核对寄存器、内存和无效操作报告，再关闭 pytest 的 faulthandler 插件跑同一组用例。它说明两组用例与输出可复现，尚未对这些诊断逐条完成归因。这些记录来自固件指令模拟测试。Windows 桌面程序的安装和运行使用单独的原生构建流程。

候选提交的 AP 构建报告遗漏了修订 3。本次在报告中列全 3 个版本，并另加一条遍历 9 种组合的回归。新版本的 [AP 兼容性独立复核](ap-metadata-review.json)记录了两个文件的前后摘要、独立执行的 18 种输入及相同的 32,424 字节 AArch64 机器码。能力 1 接受修订 1，能力 2 接受修订 2，能力 3 接受修订 2 和 3。本机另跑[全部 184 项 AP 测试](ap-tests.json)，包含原有 183 项和新增回归，全部通过。它们不与三路结果相加。三路运行覆盖的源码以候选提交为准。

[桌面源码 c5f7a60](https://github.com/solomontsao/a7cr-fully-unlocked/commit/c5f7a6005c05de6b303a0288039f427de999debb)在 [macOS 和 Windows 构建](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/49470044596)中各通过 315 项测试。Mac、Windows 便携版及安装后版本各通过 25 项界面检查，6 种 BIN 在三个程序间分别一致。源包的 169 个文件均按 Git 对象核对。复核结果覆盖 [Mac](../bin-studio/1.1.0-rc3/native-macos-review.json)、[Windows](../bin-studio/1.1.0-rc3/native-windows-review.json) 和 [整数、槽图与残差](../bin-studio/1.1.0-rc3/native-recipe-contract-review.json)。[九项发布附件](../bin-studio/1.1.0-rc3/published-assets.json)与原始归档记录相符。Mac 使用临时签名，未经公证。Windows x64 程序和安装器均未签名。

使用发布的源码 ZIP 和附件中实际的八条示例命令重新执行。示例的首槽激活，revision 2 与 revision 3 的包各 191,452 字节。分别通过项目和 BIN 迁移到 revision 3 后，文件逐字节一致，SHA-256 为 `518163a3d23d0fadebcdb57c5c801702d8545ce5580b3a81373a2fcd7fd6707a`。此摘要只适用于[说明中的单槽示例](../../BIN-STUDIO.zh-CN.md#制作-v8-原生配方项目)。

## 快速核对和重跑

在完整仓库根目录执行以下命令。首行只检查存档内的结果是否一致。第二行还检查下载的九个发布附件，参数换成解压后文件夹的真实路径。两项都只需 Python 3.10 或更新版本的标准库。

```text
python docs/validation/native-runtime-r3/check_evidence.py
python docs/validation/native-runtime-r3/check_evidence.py --app-dir ../BIN-Studio-1.1.0-rc3
```

重跑固件指令需要 Python 3.12 和 [固定依赖](../../../requirements-sd-lut.txt)。在 Git 检出目录按[双平台环境说明](../../NATIVE-RUNTIME.zh-CN.md#mac-和-windows-复跑)执行 `scripts/verify_native_firmware.py`。需要重现上表的测试数时检出上方候选提交。后续提交增加了 AP 报告的回归项。固定文件哈希不同、跳过用例或依赖缺失时，应查明原因再比较。

下列命令从仓库根目录分别复跑补充实验。把 `target-cp.bin` 换成离线验收输出目录中 `inputs/target-cp.bin` 的路径。使用新的输出文件名。为保持代码摘要一致，请设环境变量 `A7CR_THUMB_ASSEMBLER=zig`。最后一条命令读取的 `A7CR_NATIVE_CP_SOURCE` 也指向同一份 CP，`PYTHONPATH` 设为仓库根目录。

```text
python -m tools.native_recipe.cp_absolute_profile_probe --cp target-cp.bin --output profile21-new.json
python docs/validation/native-runtime-r3/compare_reset.py --cp target-cp.bin --output reset-new.json
python docs/validation/native-runtime-r3/colour_schedule.py --cp target-cp.bin --output schedule-new.json
python -m tools.native_recipe.cp_publication_ack_probe --cp target-cp.bin --contract 3 --output receipt-new.json
python docs/validation/native-runtime-r3/upload_peers.py --cp target-cp.bin --output peers-new.json
python docs/validation/native-runtime-r3/late_peer.py --cp target-cp.bin --output late-new.json
python docs/validation/native-runtime-r3/six-ack-profile21.py six-new.json
```

## 未完成的机身验收

- [五组备用显影入口](alternate-paths.json)涉及一般显影、检测显影和预览显影。三组域 3 在测试输入下取到空描述符，另两组域 1 和域 2 读取各自的原生数据。以同一合成帧强制执行主路径、备用路径、主路径时，五组均撤回原帧代次，最后一次主读取被拒绝。实际顺序仍未知。需要把入口、工作域和实际视频规格对应起来。强行把主域数据复制到它们可能混用不同的颜色参数。
- 尚无覆盖全部动态间接调用的证据，也未完成整套冷启动、同伴核心同时执行、外设独立复位和持续负载检查。重复任务再次进入同一会话和实际硬件复位需要分别验收。
- CPU 回执只说明原始传输路径完成了锁、八段复制、解锁和清除状态。实际设备是否锁存、哪一帧开始生效、监看与录制是否一致仍需实测。模拟器附加写观察器时曾出现条件执行差异，见 [IRQ 复核的限制](irq-review.json)，结果未使用该观察器推断机身行为。
- 连接相机后先只读确认当前版本、基底与备份，再核对六槽、旧 BIN、复位、不同卡及重新冷启动。重点复测 4K/60、S35 关闭、NC 槽的机身屏幕和原始视频。当前未连接或写入机身和 SD 卡，未生成可安装的 v8 镜像。
