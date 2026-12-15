# A7CR 原生配方运行时验收记录

[返回运行与恢复指南](../../NATIVE-RUNTIME.zh-CN.md) · [完整开发说明](../../NATIVE-SD-BIN.zh-CN.md) · [桌面软件下载](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/bin-studio-v1.1.0-rc2)

## 当前验收对象

固件组件代码固定到 [8424ffc](https://github.com/solomontsao/a7cr-fully-unlocked/commit/8424ffcbdd7c3fe1e2374f6906ec64fc8ae759ad)，输入为已发布的 A7CR 2.53。归档附加的脚本独立于该提交的测试计数。桌面 RC2 另用 [c21612d](https://github.com/solomontsao/a7cr-fully-unlocked/commit/c21612d2ae7ed441e5e0d37527bc68a89877c8b6)。下列测试集合有重叠，不能相加。

**验收结论仅覆盖离线软件行为。** 已在受支持的参数 0 输入中使用整套配方，验证异步读取、部分应用时的取消和后续原生重算。参数 21 路由恢复原生，无法在那里应用参数 0 的自定义配方。仅通过测试不足以使未覆盖的视频域、热重启与异步上传获得安装许可。没有签发 CP 能力记录，没有生成或发布新的 DAT，没有连接机身。

## 自动回归和复核

- 本地 macOS arm64 使用固定 2.53 DAT 重新提取 AP、CP 和分区数据。33 个测试文件中 685 项通过，零失败、零错误、零跳过。受测的 125 份输入和源码在运行期间保持一致。独立[复核记录](reader-review-8424ffc.json)逐项核对 248 个 Git 文件对象，另跑 9 个文件的 191 项交叉测试。
- [最终双平台运行](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/49462977457)的 macOS arm64、Windows x64 及独立 Windows 对照均通过 685 项。各 33 个测试文件，零失败、零错误、零跳过。[三份原始 ZIP 的摘要与交叉核验](final-ci.json)确认三路的测试标识、125 份受测输入和源码、14 个组件的机器码及布局内容一致。已分别将原始 ZIP 的 SHA-256 与 GitHub 返回的存档摘要核对。
- [布局与机器码摘要](layout.json)列出 14 个组件、117 个写入片段、区间和各片段前后摘要。该记录只包含布局与校验值。各组件共 22,774 字节。26,752 字节分布在不同区域，空余空间不能合并看成一个区间。
- [桌面复核](desktop-review.json)包括 100 项独立测试、六份旧 BIN、跨平台构建归档、项目迁移、示例和强度恢复。桌面应用的双平台打包和验证是[另一次运行](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48968264589)。

## Windows 诊断解读

常规 Windows 运行保留默认异常诊断。标准错误流共 4,798,854 字节，出现 1,105 个访问异常诊断块。首个栈帧在模拟器 `mem_map` 的有 951 个，在 `emu_start` 的有 154 个。各测试进程成功结束。macOS 的标准错误流为空。

独立 `--windows-comparison` 对照先用两个新进程执行同一段模拟程序。开启 Python 异常诊断时出现 1 个诊断块，关闭时为 0 个。寄存器与内存摘要相同，两次均返回预期的模拟非法读取异常 `UcError`。随后仅在独立对照进程中关闭 pytest 的 `faulthandler` 插件，复跑同一组 685 项，标准错误流为空。这能复现特定条件下的诊断差异，无法逐一解释常规运行的 1,105 个诊断块。保留[历史对照](../../../research/native-bin/firmware/ci/README.md)供追溯。

## 验收记录如何解读

| 记录 | 实际检查 | 保留条件 |
| --- | --- | --- |
| [六槽原算法对照](six-slot-control.json) | 六槽各两种合成输入，比较行号和存储位置对应后的完整 Gamma 与颜色缓冲 | 两种输入均选择 Gamma 域 0。只在槽 1 对照额外共享内存写入 |
| [来源输入对照](profile-matrix.json) | 同一六槽文件、两种来源输入，观察参数编号、阶段结果与最终帧 | 测试文件中 4 个槽含原生配方，另有仅残差和整套复位各一槽。未映射到特定视频规格 |
| [独立观察](source-profile-review.json) · [观测数据](profile-trace-independent.json) | 第 6 槽原始回调，定位主 CC1 首次拒绝、参数 21 的整套恢复和参数 0 的正例 | 与不加观测的同一回放逐项核对。原生对照色表由测试输入提供 |
| [历史基底计数](historical-bases.json) | 比较历史参数 0、21、36 所选 CC1 和矩阵表 | 计数表示存储字节差异。没有读取当前机身，也没有测量色差 |
| [逐槽帧](slots-1-to-6.json) · [连续换槽与故障回放](joint-frames.json) | 保留帧、同槽再次生效、换槽、指针异常、原生整套重算和重新应用 | 显式提供接纳和调度边界。计算回放与父任务回放分别验收 |
| [容量审计](frame-capacity.json) | 原始分配表、帧池及共享工作区预算 | 实际分配结果和持续运行中的资源压力仍需测量 |
| [启动顺序](startup-order.json) | 启动表中的调度条件与强制重复激活 | 没有执行完整开机。已知启动路径未见循环激活，不排除间接调度 |

上述观测脚本位于[固件研究目录](../../../research/native-bin/firmware/commit/)，复跑步骤见[运行指南](../../NATIVE-RUNTIME.zh-CN.md)。原始三路 CI ZIP 的 GitHub Actions 保留期设为 14 天。下载后先核对存档摘要，再比较源码清单、测试标识及组件机器码。换行符不同会改变文件摘要，布局 JSON 按解析后的内容比较。

## 早期对照及已修正的缺口

[0656499 的双平台运行](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/49458977946)两平台各 657 项通过。[对照记录](baseline-ci.json)确认 116 份受测输入及源码、14 份机器码、测试标识和布局内容一致。另一个本地工作副本多了帧池测试，得到 658 项，不能混作该提交的 CI 计数。原 Windows 标准错误流中有 1,014 个访问异常诊断块，顶层位于模拟器的内存映射或执行函数。保留诊断单独复核。

[队列 85 项](queue-review.json)、[帧存储 75 项](frame-review.json)和[读者 201 项](reader-review.json)是不同开发快照的初次交叉记录，按各份清单中的文件摘要解释。后续源码覆盖了六条伴随队列完整接收、较晚的取消窗口、延迟尾部回调、帧构造器全程登记和备用入口重新检查。旧评审中提及的缺口以[最新证据](reader-review-8424ffc.json)为准。
