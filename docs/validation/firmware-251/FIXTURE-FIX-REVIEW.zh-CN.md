# 2.51 Windows CI 夹具修复独立验收

独立审阅者：`/root/disk2_design_review`。本报告只读取源码与 GitHub Actions 结果，不操作相机、不改发布内容。

首轮源提交 `853231737078566436fd6781a30b3b06463fe212` 的 run `48129186266` 未通过发布门禁。Windows 出现 105 个 setup error，根因是多个测试模块通过导入同一 fixture 函数，各注册了自己的 pytest FixtureDef；它们指向同一个 `A7CR_RUNTIME_BUILD`。首个 fixture 已经通过 ctypes 加载 `sync-core.dll` 后，后续 fixture 再次编译同一路径，Windows 链接器报告 Permission denied。发布 job 正确跳过。首轮 Mac 通过不能替代最终修复提交的重验。

修复提交 `cd14a2d4a368d23d7c569e4e154cad181297de14` 将唯一 `compiled` fixture 移到 `tests/conftest.py`，保持 session scope，并将构建及 Core 导入推迟到实际使用时。独立实际 pytest collection 得到 479 项测试；111 个使用 compiled 的项目来自 4 个测试模块，全部解析到同一个 FixtureDef 对象。没有通过跳过测试、忽略链接失败或重试覆盖来使旧失败通过。构建器、C worker/core/factory、语言表、链接脚本、AP patcher 与执行模型这 8 份源文件与首轮提交逐字节相同。

新的正式 run `48130362021` 中，Windows job `147704583363` 已通过。下载 artifact `16200191859`，完整 ZIP 为 342,895 字节，SHA-256 `34f0b6172160804d40ebee838fd92d478cec9b72c3a163d913d9edf80b8be0ca`，与 GitHub 提供的摘要一致。result.json 绑定修复提交及干净源码，平台是 Windows 2022 Server / AMD64；DLL 的实际 PE machine 为 `0x8664`。

实际 stdout 为 `479 passed, 26 subtests passed in 91.63s (0:01:31)`。JUnit 有 479 个 testcase 元素；testsuite 聚合值 505 包含 26 个子测试，failures/errors/skipped 都是 0。实际 ARM64 ELF 的 `.code` 与 `sync-worker.bin` 完全一致，共 23,644 字节，SHA-256 为 `05d19fe16e530be013ed176c471e53d9fe37561019a41dc642cf70aa10e54902`。

stderr 不是空文件：903,499 字节，包含 217 次 `Windows fatal exception: access violation`；逐段解析后，全部 217 个首栈位于 Unicorn 的 `unicorn.py:831:mem_map`。DLL 链接 Permission denied 已消失，测试进程实际成功并写出完整零失败结果。本报告保留该 stderr，不将“进程成功”写成“无异常日志”，也没有由这些日志推断 Unicorn 内部异常处理机制或相机运行状态。

依据：`attempt1-native-review.json`、`fixture-fix-review.json`、`251-windows-final-review.json`、相应原始 artifact ZIP 和 stdout/stderr/JUnit。当前结论仅覆盖该修复及最终 Windows 离线验收；最终 macOS、Linux、发布附件和真机状态另行核对。
