# A7CR 2.50 CI 与发布独立验收

验收结论：**通过离线发布验收，保持研究预发布，真机验收待完成。** 本次只读取 CI、固定源码对象和 GitHub 发布信息，没有操作相机或修改远程仓库。

源码固定为 `278d6f982a983ee7c09e8c7c0bb1b75fdf110081`；`firmware-v2.50` 标签指向同一提交。[GitHub Actions 48108049998](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48108049998) 的第二次尝试完成，macOS、Windows、Linux 发布三个任务均为 success。[发布 474057737](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.50) 已公开，`draft=false`、`prerelease=true`。服务器记录发布时间为 `2026-12-08T17:03:48Z`。

| 验证环境 | 实际平台 | 结果 |
| --- | --- | --- |
| macOS 原生 | Darwin 24.6.0、arm64、Python 3.12.10 | 380 个测试、26 个子测试通过；JUnit 汇总 406，失败/错误/跳过均为 0 |
| Windows 原生 | Windows Server 2022、AMD64、Python 3.12.10 | 380 个测试、26 个子测试通过；JUnit 汇总 406，失败/错误/跳过均为 0 |
| Linux 深度预检 | Linux x86_64 | 380 个测试、26 个子测试通过；JUnit 汇总 406，失败/错误/跳过均为 0 |
| Linux 真实 Ext2 | 新建 128 MiB 临时镜像、1 KiB 块 | 6 个文件系统语义用例全部通过；挂载归属、卸载、loop 分离、临时目录删除等 7 个隔离字段全部通过 |
| 固件真实资源 ARM64 离线执行 | 提取自固定 2.49/2.50 固件的资源及实际编译 worker | 33 个用例通过，其中包含 5 个实际 2.49 worker 与 2.50 的双向日志恢复用例 |

Windows 的实际执行任务为 `147625106263`；第二次尝试中的 `147637331601` 是继承的成功记录，没有据此宣称 Windows 被重新执行。macOS 的第二次尝试实际执行任务为 `147637328394`，Linux 发布任务为 `147641827291`。

两个原生平台的实际 ELF `.code` 段、单独 worker BIN 和 Linux 编译结果均绑定同一段 21,597 字节代码，SHA-256 为 `e5b71ff907c87c19505d815450f2d1d1a924fc2f4d000bb1fef8616e1d7f2595`。原生结果均绑定上述提交，`source_dirty=false`。测试数来自 JUnit testsuite 汇总属性，包含子测试，不按 testcase 节点计数。

Linux 从公开固定 2.30 基础文件重建出精确 2.49 与 2.50 DAT，重新验证并解密。2.50 DAT 为 1,140,252,120 字节，SHA-256 为 `0a797c10374813e54d4cf08cc91bc24565d40b291a7c0e448a5cb0ef2b22b676`；明文为 `e87fd0279c606d13f6886892642374b3e55b67dc2f5c2e77a12b9475a26e0047`。内容审计确认：142 个 tar 成员中仅 n15 与分区摘要变更；n15 的 1,031 个文件中仅 `/lib/appFw.so` 变化；71 个默认资源、n8 及 n15 中 AP 允许补丁对应物理范围以外的全部字节保持一致。新 AP 可由固定 2.49 AP 和当前 worker 精确重建。68 个语言文件、408 个名称、24 张图标和 6 份色表均匹配配套 BIN。

Ext2 实测确认硬链接不额外分配数据块或 inode、同 inode 的 rename 保留两个名称、rename 后旧文件描述符仍指向旧 inode、unlink 后被持有 inode 不立即回收、最后关闭后回收，以及目录扩展后空目录项可复用；只读描述符上的 fsync 也完成实测。这一组是在 Linux 内核的临时镜像上验证文件系统基本操作，不是相机固件写入测试。

33 个资源执行用例覆盖默认/重复载入、v6/v7 切换、40,000 空闲块且旧资源 inode 被持有时的极值 BIN 替换、下一次冷启动模型、5 个事务中断恢复、5 个旧版兼容恢复，以及空间不足和 remount 拒绝。当前 worker 与目标 AP、71 个目标资源逐字节绑定，CRC 加速关闭。旧 worker 采用 SHA 固定的已发布 2.49 ELF，并与原 AP 绑定，没有用新源码重新编译旧版本来替代历史实现。

Windows 的 stderr 保留了 165 段 `access violation` 首次机会异常诊断（680,559 字节）；所有首帧都位于 Unicorn 的 `mem_map` 初始化路径。独立核对固定 Unicorn 2.1.4 与 CPython 3.12.10 源码：Python 的高优先级异常观察器先输出诊断并继续搜索，Unicorn 的处理器随后在自身 JIT 保留区域内提交内存页并继续执行。结合实际进程退出 0、完整测试继续通过以及上游已记录机制，可归类为本次已处理初始化异常的诊断输出；这不构成“所有 Windows 原生故障都被排除”的结论。原始 stderr 完整保留在 `VALIDATION.zip`，未关闭 faulthandler。[Unicorn 既有问题记录](https://github.com/unicorn-engine/unicorn/issues/2264#issuecomment-4132660602)、[固定 Unicorn 异常处理源码](https://github.com/unicorn-engine/unicorn/blob/2.1.4/qemu/accel/tcg/translate-all.c)、[固定 CPython faulthandler 源码](https://github.com/python/cpython/blob/v3.12.10/Modules/faulthandler.c)。

第一次尝试的 macOS 任务在测试开始前因 GitHub 托管 runner 分配失败而取消；重试没有改动源码，第二次尝试成功。[首轮任务的失败记录](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48108049998/job/147625107224) 不计作测试通过。

本次独立下载并校验了 3 个 GitHub Actions ZIP，包括两个原生结果及 Linux publication 证据，SHA 均与服务器一致。8 个发布附件的名称、长度和服务器 SHA 与发布清单一致。通过固定 Git 对象及已校验 CI 证据，额外在本地重新生成了全部 7 个小附件，包含三个 ZIP、BIN、使用说明和两份摘要清单，7 个文件均与发布服务器的字节摘要精确一致。1.14 GB DAT 未在本次 CI 复核中再次下载；其服务器摘要与此前独立全量验证的本地签名 DAT 及本次 Linux 精确重建结果一致。直接访问公开附件链接的下载尝试因本机到 github.com 的连接超时而没有收到字节，不把它描述成下载完成。

完整机器可读结论见 [独立验收 JSON](independent-ci-release-acceptance.json)。发布附件 `VALIDATION.zip` 内的 `preflight.json`、`ext2-transactions.json`、`ci-content-audit.json` 和 `ci-runtime-validation.json` 是 Linux 原始证据；同样内容也位于 Actions artifact `firmware-250-publication`（ID `16190283798`）内的 `a7cr-250/validation/` 目录。发布清单位于该 Actions ZIP 内的 `a7cr-250/published-assets.json`。这些报告均保留 `camera_io=false`、`hardware_acceptance=pending`。内存文件系统模型不覆盖真实闪存撕裂写入、相机权限、实际挂载状态、UI/CP 缓存、冷启动 hook 时机、拍摄结果或原厂恢复的真机验收。
