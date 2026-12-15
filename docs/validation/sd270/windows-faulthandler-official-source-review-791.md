CPython 3.12.10 的 Windows `faulthandler` 确实可能先打印 `Windows fatal exception: access violation`，而进程随后由其他处理器恢复执行。更精确的时序是“先记录异常，再继续处理器查找”；这条文本本身并不证明该异常最终未被处理或进程已经终止。其处理器打印异常与 Python 栈后返回 `EXCEPTION_CONTINUE_SEARCH`，注册时将自己放在处理器链前部。[CPython 3.12.10 源码](https://github.com/python/cpython/blob/v3.12.10/Modules/faulthandler.c#L334-L375)、[注册位置](https://github.com/python/cpython/blob/v3.12.10/Modules/faulthandler.c#L450-L453)

Microsoft 对这两个接口的定义支持上述解释：前置注册参数控制处理器优先次序；`EXCEPTION_CONTINUE_SEARCH` 继续寻找后续处理器，而 `EXCEPTION_CONTINUE_EXECUTION` 可以返回异常发生处继续运行。向量处理器会在系统开始展开异常栈之前收到通知。[AddVectoredExceptionHandler](https://learn.microsoft.com/en-us/windows/win32/api/errhandlingapi/nf-errhandlingapi-addvectoredexceptionhandler)、[处理器返回值](https://learn.microsoft.com/en-us/windows/win32/api/winnt/nc-winnt-pvectored_exception_handler)、[Windows 向量异常处理](https://learn.microsoft.com/en-us/windows/win32/debug/vectored-exception-handling)

本次锁定的 pytest 9.2.0 在 `pytest_configure` 中启用 `faulthandler` 并将输出指向 stderr。官方文档也说明它默认启用；独立 comparison 任务使用的插件开关属于其正式支持的运行选项。本次普通组的原始日志与默认行为保持不变。[pytest 9.2.0 源码](https://github.com/pytest-dev/pytest/blob/9.2.0/src/_pytest/faulthandler.py#L30-L42)、[pytest Fault Handler 文档](https://docs.pytest.org/en/stable/how-to/failures.html#fault-handler)

Unicorn 2.1.4 的对应 Windows 源码提供了一个具体的可恢复路径：代码缓存先保留虚拟地址空间；其处理器在确认访问异常的地址落入自身缓存范围后尝试提交内存，成功时请求继续执行。它的处理器注册在链后部。因此在上述组合中，Python 可以先输出诊断，Unicorn 再处理其拥有的缓存访问。[Unicorn 2.1.4 处理逻辑](https://github.com/unicorn-engine/unicorn/blob/2.1.4/qemu/accel/tcg/translate-all.c#L804-L838)、[注册及缓存分配](https://github.com/unicorn-engine/unicorn/blob/2.1.4/qemu/accel/tcg/translate-all.c#L922-L929)

Unicorn 官方仓库 issue #2264 也讨论了同一优先次序问题，并记录了单实例观察。它是补充的上游讨论证据；本审阅的机制判断以固定版本源码和 Microsoft 定义为依据，不把 issue 评论当成本次 1990 条日志的逐条诊断。[上游 issue #2264](https://github.com/unicorn-engine/unicorn/issues/2264)

本次 Windows regular 归档的实际事实是：固定源码 `791230c66b49ce367d17fa63d20a3cf08250e249`、run `49519706318`；1422 项测试完成、退出码 0、零失败/错误/跳过。stderr 完整保留 8,531,985 字节，SHA-256 为 `7a36f3cef2e2012e119ecbc852ed50c7ea2f680a546c5bf6dcb17b18b706a8c6`。1990 条诊断的首个 Python 帧中，1609 条在 Unicorn `mem_map`，381 条在 `emu_start`。这些是归档字节核对的结果。

谨慎结论：官方源码支持“fatal 文本与后续正常恢复执行可以同时存在”的机制，也支持开展独立的 faulthandler 开关对照。现有 Python 栈没有提供每个原生异常的故障地址、缓存归属或处理链返回值，故不能据此断言全部 1990 条都来自该按需提交路径，也不能排除其他原生问题。关闭诊断后没有输出本身不是正确性证据；仍须核对独立进程的寄存器/内存正向结果、无效模拟访问负向控制，以及完整比较组的相同 1422 项测试、产物摘要与 stderr。

此次工作仅查阅公开资料并读取已有归档，没有修改生产或测试代码、切换依赖版本、减少测试、改写 stderr、连接设备或批准发布。最终三份原生归档审阅和真机验收的边界保持不变。
