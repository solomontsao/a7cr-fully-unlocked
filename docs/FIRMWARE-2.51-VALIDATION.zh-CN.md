# 2.51 发布验收记录

本版固定输入为已发布 2.50，新增 SD 诊断快照，硬件验收保持 pending。实际发布源提交和同次 CI 的原始结果以 Release 的 `PUBLICATION.json` / `VALIDATION.zip` 为准；该文档在发布后补齐运行链接与最终摘要，后续文档提交不会移动固件 tag。

本地完整回归为 479 passed + 26 subtests passed，零失败/错误/跳过，其中包含实际 ARM64 的 113 项原有运行时/入口测试；另外真实 71 资源的 33 项事务案例、35 项诊断与 5 项 2.50↔2.51 恢复通过。新增诊断逐项检查 BIN、预算、首个失败、回滚与挂载结果；多智能体另独立检查 Sony SD ABI、可执行空间和包内日志工具。

发布工作流 `.github/workflows/firmware-251.yml` 要求：

- Mac arm64、Windows 原生 x64 执行所有必需测试，无失败/错误/跳过，编译出的 worker 与 DAT 内字节一致。
- Linux 在隔离临时 Ext2 镜像执行 6 个文件系统案例及全部隔离条件；重建固定 2.49/2.50/2.51，完整验签、所有加密块、tar/分区/AP 内容边界检查。
- 固件提取真实资源的 33 个事务案例，含 5 个 2.49 双向恢复；另 35 个诊断案例与 5 个 2.50↔2.51 恢复案例。CRC 不加速替换。
- 发布新不可变 tag，将附件上传 draft，完整核对 GitHub 服务端 size/digest 后才发布 research prerelease；保留旧发布物。

新 worker SHA-256 为 `05d19fe16e530be013ed176c471e53d9fe37561019a41dc642cf70aa10e54902`，DAT SHA-256 为 `c8fe5345a8240c5d071fba9b635c553454ec90fd0a7829b2c80bee938fc8ba0c`。容量/事务公式、默认资源、n8 和随包 BIN 保持 2.50 字节身份。

Windows 的 Unicorn 2.1.4 可能继续输出已知的首次机会异常诊断；应保留原始 stderr 并检查实际退出状态、pytest/JUnit 和每例断言，不以隐藏 stderr 冒充没有异常。此前背景见 [2.50 原生验收](FIRMWARE-2.50-VALIDATION.zh-CN.md)。

以上均为离线源代码/二进制/模拟接口或隔离宿主文件系统证据。没有访问相机或已有磁盘设备，没有把其写成相机安装、SD 延迟、菜单缓存、实际拍摄、物理掉电或完整恢复验收。
