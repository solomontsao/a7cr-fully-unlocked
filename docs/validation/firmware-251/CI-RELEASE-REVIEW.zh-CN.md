# A7CR 2.51 正式 CI 与原始八附件独立验收

独立审阅者：`/root/disk2_design_review`。结论：固定提交 `cd14a2d4a368d23d7c569e4e154cad181297de14` 的离线固件验收和原始 8 个发布附件完整性通过。文档 r1 修订作为新增附件另行验收；真机验收仍待进行。

依据来自实际下载的 GitHub Actions artifacts、原始 stdout/stderr/JUnit、ELF/原生库字节、公开 Release 资产与固定 Git 提交，不以仓库中写着 PASS 的旧报告代替本轮 CI。[正式 run 48130362021](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48130362021) 的最终 attempt 2 全部成功。

| 平台 | 实际 pytest 摘要 | JUnit 聚合 | stderr |
| --- | --- | --- | --- |
| macOS / arm64 | 479 passed, 26 subtests passed in 86.24s | 505；失败、错误、跳过均为 0 | 0 字节 |
| Windows 2022 / AMD64 | 479 passed, 26 subtests passed in 91.63s | 505；失败、错误、跳过均为 0 | 903,499 字节；217 条 Unicorn mem_map 异常标记 |
| Ubuntu 22.04 / x86_64 | 479 passed, 26 subtests passed in 93.37s | 505；失败、错误、跳过均为 0 | 0 字节 |

各平台 XML 实际有 479 个 testcase 元素，505 是包含 26 个子测试的聚合值。实际 Windows DLL 的 PE machine 为 `0x8664`；实际 macOS dylib 的 Mach-O CPU type 为 `0x100000c`。两平台下载的 ARM64 ELF `.code` 均与各自 `sync-worker.bin` 逐字节一致，都是 23,644 字节，SHA-256 为 `05d19fe16e530be013ed176c471e53d9fe37561019a41dc642cf70aa10e54902`。Linux 重新编译与签名 DAT 的提取审计也绑定同一 worker。

Windows stderr 的 217 条 `Windows fatal exception: access violation` 全部以 Unicorn `unicorn.py:831:mem_map` 为首栈。本次进程实际成功并完成全部断言，DLL Permission denied 已不再出现；原始 stderr 已保留。该事实不能写成“无异常日志”，也不足以证明 Unicorn 内部为什么能够继续执行。

Linux 实际重建后的门禁完整包含：33 个真实资源执行案例（含 5 个已发布 2.49 worker 日志恢复案例）、35 个诊断案例、5 个已发布 2.50 与 2.51 双向恢复案例，以及 6 个真实临时 Linux Ext2 文件系统原语案例。独立核对了案例数量、唯一名称、必要结果、源码/worker/旧 ELF 身份，ARM64 运行关闭 CRC 加速。Ext2 的 7 项隔离与清理检查均为 true，其脚本摘要等于固定提交中的文件摘要；该项使用新建临时镜像，未操作相机或用户存储设备。

内容审计确认：2.51 相对固定 2.50 只改变 n15 中 `/lib/appFw.so` 及分区校验表；n8、默认 71 个资源和旧 2.50 worker 保持相同。重建 DAT 为 1,140,252,120 字节，SHA-256 `c8fe5345a8240c5d071fba9b635c553454ec90fd0a7829b2c80bee938fc8ba0c`。提取后的 AP SHA-256 为 `69020e22819290cfe0c4d2b799ebd43089846325c0f3574a278061ccaef3956b`。

[公开固件 Release](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.51) 的原始 8 个附件已逐一固定 ID、大小和服务端 SHA-256。7 个非 DAT 附件另行下载并计算本地 SHA-256，全部匹配；1.14 GB DAT 使用 GitHub 服务端摘要与此前完整本地重建、本轮 Linux 完整重建及签名/提取验证交叉绑定，本审阅者没有再次从网络下载整个 DAT。PUBLICATION 的 6 个资产记录、SHA256SUMS 的 7 个条目均与服务端清单吻合；这些数字分别不含清单本身。

公开 `VALIDATION.zip` 的全部 42 个文件与下载的 CI artifact 完全一致。公开研究 ZIP 的 274 个文件均匹配固定提交中的 Git blob，包含修复 Windows 的 `tests/conftest.py` 和固定 2.49/2.50 ELF；两份归档 ELF 的完整摘要及 `.code` 摘要已再次核对。SD 配套 ZIP 的内部摘要、BIN、4 个独立解析工具文件全部正确；从解压目录使用隔离模式执行解析器入口成功。

`firmware-v2.51` 标签实际指向 `cd14a2d4a368d23d7c569e4e154cad181297de14`。GitHub API 的 `immutable` 为 false，因此本结论是已核对固定标签身份，不是声称服务端开启了不可变发布锁。对 2.50 发布前后再次查询，原标签仍为 `278d6f982a983ee7c09e8c7c0bb1b75fdf110081`，8 个旧附件的 ID、大小和摘要完全未变。

首轮提交 `853231737078566436fd6781a30b3b06463fe212` 的 Windows 105 个 setup errors 已按失败历史保留，原因与修复见 `FIXTURE-FIX-REVIEW.zh-CN.md`。修复后的 Mac 首次 allocation 一直排队且没有执行任何步骤，取消后重新申请 runner；attempt 2 的 Mac 真正执行并通过。Windows 仍复用相同修复提交的原成功 artifact，不计作两次独立通过。

完整可机读证据为 `ci-release-review.json`。本结论覆盖离线执行、原生环境、文件系统原语与交付字节，不证明真实相机 UI 刷新、拍摄效果、SD 写入落盘保证或任意断电时序。此次没有相机 I/O。
