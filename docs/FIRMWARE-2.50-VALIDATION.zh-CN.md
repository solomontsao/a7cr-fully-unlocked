# A7CR 2.50 发布验收记录

日期：2026-12-09。三平台离线门禁已通过，2.50 已作为研究预发布公开；真机验收仍待执行。

本次固件与工具的受测源码为 `278d6f982a983ee7c09e8c7c0bb1b75fdf110081`。后续补充验收文档的提交不会改变该固件 tag 的身份。实际产物和服务端摘要见 [2.50 Release](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.50) 的 `PUBLICATION.json`、`SHA256SUMS.txt` 和 `VALIDATION.zip`。

| 验证 | 实际执行与结果 |
|---|---|
| macOS arm64 CI | macOS 15.8.2 / Darwin 24.6.0 / arm64、Python 3.12.10；380 passed + 26 subtests，零失败/错误/跳过；实际 dylib 为 Mach-O arm64，stderr 为空 |
| Windows x64 CI | Windows Server 2022 / AMD64、Python 3.12.10；380 passed + 26 subtests，零失败/错误/跳过；实际 DLL 为 AMD64 |
| 本机 Mac 补充 | Darwin 24.4.0 / arm64、Python 3.12.15；同一干净提交，380 passed + 26 subtests；与 CI 分开记录 |
| Linux 真实 ext2 | Ubuntu 22.04 的全新临时 128 MiB / 1 KiB 块 ext2 镜像：6 项真实文件系统原语测试通过，7 项隔离与清理检查均通过；没有访问相机或已有磁盘 |
| Linux 固件与运行时 | 380 passed + 26 subtests，零失败/错误/跳过；固定 2.30 → 2.49/2.50 精确重建、完整验签、独立内容审计、33 个真实资源 ARM64 模型案例通过，其中 5 项验证实际旧 2.49 与 2.50 的双向日志恢复 |
| GitHub 发布与附件 | [工作流 48108049998](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48108049998) 成功；2026-12-09 01:03:48（UTC+8）公开为 prerelease，8 个附件均 uploaded，服务端 SHA-256 与构建清单一致，tag 精确指向受测提交 |

pytest 的顶层用例与子测试分开报告。380 个顶层用例加 26 个子测试对应 JUnit `testsuite` 聚合值 406，不能称为 406 个独立 XML `testcase`。Mac/Windows 编译的 ARM64 worker 必须与 DAT 内嵌的 21,597 字节代码一致，SHA-256 为 `e5b71ff907c87c19505d815450f2d1d1a924fc2f4d000bb1fef8616e1d7f2595`。

DAT 为 1,140,252,120 字节，SHA-256 `0a797c10374813e54d4cf08cc91bc24565d40b291a7c0e448a5cb0ef2b22b676`。配套 v7 BIN 保持原字节，SHA-256 `56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3`。

公开的 [全部附件大小与 SHA-256](validation/firmware-250/published-assets.json) 绑定 Release ID `474057737`；[原生 CI 独立核验](validation/firmware-250/independent-native-ci-review.json) 检查了实际 DLL/dylib 架构、ELF 代码与源码摘要，而非仅引用任务的绿色状态。[Linux 真实 ext2 记录](validation/firmware-250/ext2-transactions.json) 保留了实际块回收、目录增长及隔离清理数据。

三个独立子代理分别检查容量与真实文件系统、ARM64 执行与入口、完整固件与发布门禁，并交叉复核主代理实现。最终下载证据、发布附件复建和全部 Linux 门禁的独立复核见 [发布交叉验收](validation/firmware-250/INDEPENDENT-RELEASE-REVIEW.zh-CN.md)。详细离线结论见 [容量审查](../research/sd-lut/2.50/CAPACITY-REVIEW.zh-CN.md)、[运行时与入口验收](../research/sd-lut/2.50/RUNTIME-REVIEW.zh-CN.md) 和 [独立内容审计](../research/sd-lut/2.50/content-audit.json)。

## 基础设施重试

[首轮 Mac 任务](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48108049998/job/147625107224) 在取得 runner 前被取消，GitHub 页面报告 hosted runner 分配失败、macOS arm64 容量紧张和内部错误。它没有执行测试，后续 publish 被跳过。随后只重试 Mac 及依赖，保留首轮实际执行成功的 Windows 任务与附件；继承的 success 不算再次执行 Windows 测试。

[第二轮 Mac 实际任务](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48108049998/job/147637328394) 已成功完成。Windows 实际执行为 [首轮任务 147625106263](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48108049998/job/147625106263)；第二轮任务列表中的继承记录不是一次新执行。两平台原始附件的 ZIP SHA-256 分别为 `f676db168132002ad96c842dc15a6d3ed566bf4b1a2a7769ba02dbba381f8f5b`（Mac）和 `090bba03c98c8425cb08b417f0dae22b2f82a5208feb49f2175c9f707783eb77`（Windows）。

## Windows 离线测试的诊断日志

Windows 原始 stderr 保留在 `VALIDATION.zip`，其中有 165 条 `Windows fatal exception: access violation`，首帧全部位于 Unicorn 2.1.4 的 `mem_map`。这些文字出现在电脑上的 ARM64 模拟依赖初始化阶段，不是相机 worker 或 rc4 GUI 的运行日志；测试进程退出码为 0，380 项测试及 26 项子测试全部完成。

独立审查核对了实际安装的 Unicorn 2.1.4、固定版本的内存预留/提交处理器，以及 CPython 3.12.10 的 faulthandler 顺序，结果与 [Unicorn 上游问题 2264 的定位](https://github.com/unicorn-engine/unicorn/issues/2264#issuecomment-4132660602) 一致：Python 先打印首次机会异常，Unicorn 后续处理器提交预留内存页后继续执行。参见 [Unicorn 固定版本源码](https://github.com/unicorn-engine/unicorn/blob/2.1.4/qemu/accel/tcg/translate-all.c) 和 [CPython 固定版本源码](https://github.com/python/cpython/blob/v3.12.10/Modules/faulthandler.c)。没有过滤 stderr 或关闭 faulthandler 来制造安静结果，也不据此声称所有 Windows 本机异常已排除。

## 尚未执行的验收

真实相机安装、第二次冷启动的实际日志与剩余空间、UI/CP 缓存、四视图、拍摄、物理掉电及完整原厂 2.01 恢复等待相机连接。当前离线反例证明了容量瓶颈，尚未取得用户原故障 BIN 和当次机身日志，不能把所有第二次启动失败归为同一原因。使用步骤见 [完整 2.50 指南](FIRMWARE-2.50-SD.zh-CN.md)。
