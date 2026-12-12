# 固件组件的双平台 CI 与独立复核

2026-12-12 的交付范围是固件组件源码、离线复跑工具及原始证据。**四阶段共同生产、统一发布、完整原生恢复尚未验收，没有新的可安装 v8 DAT。** 宿主系统为真实 macOS / Windows，ARM 固件指令由 Unicorn 执行；这不是机身、ISP/DMA 或物理 MMU 验收。

## 固定来源与结果

固件受测源码是 [`535e6e309440bea3d90076238e61ee8eb582fbe9`](https://github.com/solomontsao/a7cr-fully-unlocked/commit/535e6e309440bea3d90076238e61ee8eb582fbe9)，源码树为 `f3c45aef5e61bf5b71ccb6322f3ef36d9e3caf6c`。43 份受测文件、依赖、精确 2.53 CP 摘要和七个组件机器码摘要均记录在各平台 `verification.json` 中；没有将后续文档提交伪称为原 CI 提交。

| 执行 | 固定来源 | 结果 | 独立复核 |
| --- | --- | --- | --- |
| macOS 15 arm64 | [run 48942274846 / job 150529829420](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48942274846/job/150529829420) | 207 项、10 个模块，零失败／错误／跳过；stderr 为空 | [报告](macos/peer-review.json) |
| Windows Server 2022 x64 | [同一 run / job 150529829591](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48942274846/job/150529829591) | 207 项、10 个模块，零失败／错误／跳过；有 461 条宿主异常诊断，见下文 | [报告](windows/peer-review.json) |
| Windows 独立诊断 | [run 48944052531 / job 150535573682](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48944052531/job/150535573682) | on/off 对照通过；同一 207 项复跑通过，stderr 为空 | [报告](windows/diagnostic/peer-review.json) |

两个平台的 43 份源码和七个组件代码摘要完全一致；七个组件共 10,658 字节，联合布局包含 46 个片段。每次测试覆盖相同 207 个唯一用例，不将重复平台执行相加宣称新增覆盖。两份原始 layout JSON 仅换行编码不同，解析结果相同。

诊断提交 [`805879a0875f9277888826f7d0478b85df24850c`](https://github.com/solomontsao/a7cr-fully-unlocked/commit/805879a0875f9277888826f7d0478b85df24850c) 只在受测提交之上加入诊断脚本和工作流，没有修改这 43 份文件、默认验证器或依赖版本。其树为 `72c32814aed4e98af5be822221392cc7e5e4123e`。发布时增加的文档和证据也不改变受测固件源码，逐文件核对结果见 [汇总收据](receipt.json)。

## Windows 异常日志的核查

原 Windows 测试进程退出码为 0，全部断言通过，但 stderr 有 2,005,326 字节，包含 461 个 `Windows fatal exception: access violation` 块：450 个首帧在 `unicorn.py` 的 `mem_map`，11 个在 `emu_start`。原始日志保存在 [Windows 原始 artifact ZIP](windows/artifact.zip) 内的 `tests.stderr.txt`，未删除或覆盖；不能把这次原始 stderr 说成干净。

固定版本 Unicorn 2.1.4 使用 Windows 异常处理器处理 JIT 预留内存的按需提交；CPython 3.12.10 的 faulthandler 更早输出访问异常，再让其他处理器继续处理。这提供了可检验的机制解释，具体源码链接、字节数和摘要见 [上游来源记录](windows/upstream-references.json)，相关上游讨论见 [Unicorn issue 2264](https://github.com/unicorn-engine/unicorn/issues/2264)。

新的诊断使用真实 Windows x64、Python 3.12.10 和相同 Unicorn 2.1.4，在两个独立进程中运行相同 Thumb 程序，每个进程仅一个 Uc 实例：

- 开启 faulthandler：1 条访问异常诊断，进程成功退出；关闭：0 条，进程成功退出。
- 全部寄存器与 64 字节内存逐值相同，并与程序的明确预期值一致。
- 另行执行的非法模拟内存读取，在两种模式下均抛出 `UcError 6 / UC_ERR_READ_UNMAPPED`，没有绕过模拟访问错误。
- 同一 43 份源文件及七份组件机器码不变，直接以 `pytest -p no:faulthandler` 完整执行原 207 项测试，零失败／错误／跳过、stderr 0 字节；诊断脚本与工作流本身也在前后核对。

完整证据见 [diagnostic.json](windows/diagnostic/diagnostic.json)、[开关对照](windows/diagnostic/probe-comparison.json) 与 [独立复核](windows/diagnostic/peer-review.json)。这确认了受控程序中的诊断干扰与同源码复跑结果；原 461 条日志没有故障地址，**未将它们逐条归因，也不据此允许忽略任意访问异常**。默认验证器仍保留原设置，诊断是单独的复现入口。

## 原始产物与保存方式

下列 ZIP 是 GitHub Actions 下载的原始字节，下载后逐项核对 API digest、大小、ZIP CRC、文件与报告摘要，再由另一位智能体复核。GitHub 临时 artifact 过期后仍可从本目录取得这些原始证据。

| 文件 | Artifact ID | 字节数 | SHA-256 |
| --- | --- | ---: | --- |
| [macos/artifact.zip](macos/artifact.zip) | 16603292444 | 15322 | `944fbede6d4e8aa7ad5db2704cb9cbbb576f5ea3ff0860ce56af80942c17e251` |
| [windows/artifact.zip](windows/artifact.zip) | 16603380450 | 32249 | `306f02e9c82f80c7c3f0aa742a31cd9313475d261bfc14f1ff6e47c367a0ad03` |
| [windows/diagnostic/artifact.zip](windows/diagnostic/artifact.zip) | 16604232303 | 30244 | `1676a2c9c38a4650d0337bc235e54eb3524aa4dff9978adfd4a8861538265766` |

便于浏览的 JSON、XML、stdout 直接按原字节展开。原 CI 的 `inputs/inputs.json` 在浏览目录中平放为 `inputs.json`；完整 stderr 均保留在各自 ZIP 内。诊断目录还展开全部原始诊断文件，包括 on/off stderr。独立审阅与汇总收据是后加文件，不冒称 CI 产物。目录内 `.gitattributes` 禁止换行转换，以保留 Windows 原始 CRLF 和文件摘要。

完整组件复跑命令和固定输入要求见 [开发说明](../../../../docs/NATIVE-FIRMWARE-COMPONENTS.zh-CN.md)。若要单独复现 Windows 诊断，需要包含上述提交历史的完整 Git checkout、Python **3.12.10 x64**，在仓库根目录运行：

```powershell
py -3.12 -m venv .venv-firmware
.\.venv-firmware\Scripts\python.exe -m pip install -r requirements-sd-lut.txt
.\.venv-firmware\Scripts\python.exe scripts/diagnose_native_windows.py --output build/native-windows-diagnostic
```

输出目录必须不存在。完整诊断会下载并校验固定公开 DAT 后重建 CP，需要网络及足够临时磁盘空间。它固定原受测提交的 43 文件；未来开发修改这些文件后会拒绝运行，不能为获得 PASS 而修改来源检查。`--probe-only` 仅用于移植性开发，不能替代真实 Windows 完整诊断。

剩余工作仍是实际 worker／恢复重排、跨队列排他、全部读取入口和运行时契约迁移。组件布局的 `installable=false`、`joint_runtime_accepted=false` 保持不变；相机与物理 SD 验收等待用户连接后另行执行。
