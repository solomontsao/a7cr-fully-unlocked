# 自测输出目录错误的命令行退出修复

初轮封包审查发现，`main --self-test --output <已有目录>` 会在 `run_self_test` 创建结果记录前抛出未捕获的 `ValueError`。Windows 的 PyInstaller windowed 程序可能把它显示为异常对话框，使自动重复目录检查无法及时结束。此记录描述源代码修正及本地回归，不把该风险推断写成已经观察到的 Windows 行为。

`main` 现于创建 `QApplication` 前检查输出是否已存在或为符号链接，以 argparse 的正常命令行错误退出，退出码为 `2`。直接调用 `run_self_test` 的 API 仍抛出 `ValueError`，保留调用方的异常处理约定。没有删除、覆盖已有输出。

`tests/test_bin_studio_gui.py` 新增三个回归案例：

- 子进程以已有中文目录运行，退出码必须为 `2`，保留已有证据字节。
- 子进程以已有普通文件作为输出，退出码必须为 `2`，原文件不变。
- 直接 API 对已有目录仍抛出 `ValueError`，目录保持为空。

前两个子进程故意设置不存在的 Qt 平台插件；正常以 `2` 退出且没有 traceback，说明错误在创建 Qt 应用前处理，而非依赖窗口关闭。全部 GUI 测试 **21 项通过**，无失败或跳过。修正后的原生 Cocoa 源程序以全新目录再次完成十项自测，`frozen=false`、`camera_io=false`。完整包仍须使用新的固定提交重新跑 macOS / Windows 原生构建及重复目录验证。

原有 `GUI-PROJECT-AGENT-REVIEW.zh-CN.md` 和 `gui-project-independent-review.json` 保持原样，继续记录先前六文件摘要；本次增量对应新的 native CI 来源，不覆盖历史证据。本地原始记录是工作证据目录中的 `gui-selftest-cli-fix.xml` 和 `gui-source-cli-fix-native/result.json`。
