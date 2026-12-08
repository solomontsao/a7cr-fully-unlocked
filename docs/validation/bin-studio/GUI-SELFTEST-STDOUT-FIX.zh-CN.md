# 自测结果输出的 Windows 代码页修复

Windows 原生冻结程序已确认发生标准输出编码异常：失败构建生成了 `result.json`，其中 `ok=true`、十项交互检查通过、`qt_platform=windows`、`frozen=true`；但随后在 `gui.py:775` 打印结果时触发 `encodings/cp1252.py` 的 `UnicodeEncodeError`。验证器等待 180 秒后超时。这说明功能自测到结果落盘阶段成功，却未完成正常进程退出；该失败轮次不计为冻结包验收通过。

源代码中，UTF-8 结果文件写入后，`main` 还使用 `json.dumps(..., ensure_ascii=False)` 打印完整结果。结果包含中文输出路径。在重定向标准输出采用 CP1252 等旧代码页时，这一步会抛出 `UnicodeEncodeError`。独立源程序子进程先复现了同一路径：强制 `cp1252:strict`、使用中文目录，十项实际自测和结果文件均成功，随后精确在该打印语句异常退出。随后收集到的真实 Windows 冻结程序 stderr 与该复现吻合，根因已确认。

已核对的失败证据来自 [native run 48152388984](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48152388984)，source commit 为 `f9509f2e970de0be1ad085c625f0cacf2ee4aa0f`。诊断 artifact ID 为 `16211193351`，下载摘要为 `sha256:67d680c67caf8330f300f18774f8a5c1db3fc18bf99b94ea39e9a7ea28ccaaa5`；对应文件为 `package/frozen/frozen-self-test.stderr.txt` 与 `package/frozen/frozen-self-test.json`。

[PyInstaller 的解释器选项说明](https://pyinstaller.org/en/stable/spec-files.html#specifying-python-interpreter-options)明确指出，冻结程序使用隔离解释器，不能依靠 `PYTHONUTF8` 等环境变量控制其解释器选项。因此构建验证器设置 UTF-8 环境变量不足以保护这个输出路径。

最小修复仅把**标准输出**的 JSON 设置为 `ensure_ascii=True`。JSON 的中文字符以合法转义写出，任何 ASCII 兼容代码页均能表示；解析回来的路径和值保持不变。磁盘 `result.json` 继续以 UTF-8 保存可读中文。没有改变转换、BIN 数据、Qt 事件循环或对象销毁逻辑。

同时将 `main` 拒绝已有自测目录的命令行错误改成 ASCII 英文，保证错误输出本身不依赖中文代码页。原先标准 Python 的 CP1252 stderr 探针实际上已通过默认 `backslashreplace` 处理返回 `2`；不能把此项加固冒称另一个已经复现的 Windows 故障。直接 API 的中文 `ValueError` 保持不变。

新增真实子进程回归：在 `PYTHONIOENCODING=cp1252:strict`、`PYTHONUTF8=0` 下运行完整自测，输出目录包含中文。必须以 `0` 退出，stdout 必须是可解析的 ASCII JSON，解析结果须与 UTF-8 文件逐项相同，并指回实际 BIN 与项目路径。已有中文目录及普通文件的拒绝测试分别在 UTF-8 / CP1252 环境执行，要求退出 `2`、ASCII 可读错误、原内容不变；设置不存在的 Qt 插件验证这些错误在 Qt 初始化前处理。全部 GUI 测试现为 **24 项通过**，无失败、错误或跳过；该测试验证的是源程序，最终冻结程序仍须在新固定提交上重新执行原生 Windows / macOS 验收。

另做 Qt 生命周期探针：本机 Cocoa 源自测返回后无残留 QThread，窗口已隐藏，显式 DeferredDelete 能正常删除窗口并退出。它未证明 Windows 的析构行为，也不构成修改 Qt 退出逻辑的依据。

原有冻结源审查记录保持原样。本地原始证据在工作证据目录下的 `gui-cp1252-exit-probe/stderr.txt`（修复前）、`gui-selftest-encoding-final.xml`（回归通过）、`gui-qt-lifetime-probe/lifetime-probe.json`，以及 `windows-attempt4-diagnostics` 下的真实冻结诊断；失败轮次不能计入发布通过证据。
