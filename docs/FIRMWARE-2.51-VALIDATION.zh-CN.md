# A7CR 2.51 发布验收记录

日期：2026-12-09（UTC+8）。三平台离线检查通过，2.51 已于 03:00:31 作为研究预发布公开；真机验收仍待连接相机。

受测固件与工具源码为 `cd14a2d4a368d23d7c569e4e154cad181297de14`，[工作流 48130362021](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48130362021) 最终成功。`firmware-v2.51` 标签精确指向该提交。后续文档提交不移动固件标签、不改 DAT/BIN 或原始八项发布附件；固定身份由提交与摘要核验，未声称 GitHub 为此 Release 启用了服务端 immutable 设置。

## 实际执行结果

| 验证 | 结果与范围 |
|---|---|
| Mac arm64 | Darwin 24.6.0 / arm64、Python 3.12.10；479 passed + 26 subtests passed，零失败、错误和跳过；86.24 秒；实际 dylib 为 Mach-O arm64，stderr 为空 |
| Windows 原生 x64 | Windows Server 2022 / AMD64、Python 3.12.10；479 passed + 26 subtests passed，零失败、错误和跳过；91.63 秒；实际 DLL 为 AMD64；原始 stderr 保留，见下文 |
| Linux 回归 | Ubuntu 22.04 runner、Python 3.12.10；479 passed + 26 subtests passed，零失败、错误和跳过；93.37 秒；与原生任务绑定同一干净提交 |
| Linux 真实 Ext2 | 全新临时 128 MiB / 1 KiB 块镜像：6 项文件系统原语测试通过，7 项隔离与清理检查均通过；没有使用相机或已有磁盘 |
| 固件重建与内容边界 | 从固定公开 2.30 精确重建 2.49、2.50、2.51，完整签名与加密块校验通过；2.50→2.51 的 tar、分区和 AP 变化边界通过；71 个默认资源、n8 和配套 BIN 保持原字节 |
| 真实固件资源 ARM64 执行 | 33 项事务案例通过，其中 5 项使用实际归档的 2.49 worker 验证双向恢复；另 35 项诊断案例与 5 项实际 2.50↔2.51 恢复案例通过，CRC 加速关闭 |
| 发布附件 | Release ID `474196232`；原始八项附件均 uploaded，服务端大小与 SHA-256 和发布构建清单一致，固件标签绑定受测提交 |

479 个顶层用例与 26 个子测试分别报告，JUnit `testsuite` 聚合值为 505；不能写成 505 个独立 XML `testcase`。不同集合存在重叠，表内数量也不能相加冒称独立场景总数。Mac/Windows 的 ELF 代码段与 worker BIN 逐字节一致，并绑定 DAT 中的 23,644 字节 worker。

| 产物 | SHA-256 |
|---|---|
| BODYDATA.DAT，1,140,252,120 字节 | `c8fe5345a8240c5d071fba9b635c553454ec90fd0a7829b2c80bee938fc8ba0c` |
| A7CR6.BIN，136,026 字节 | `56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3` |
| worker 代码，23,644 字节 | `05d19fe16e530be013ed176c471e53d9fe37561019a41dc642cf70aa10e54902` |

公开证据：

- [原始八项附件清单](validation/firmware-251/published-assets.json)、[发布独立复核](validation/firmware-251/ci-release-review.json)。
- [Mac 原生产物复核](validation/firmware-251/251-macos-final-review.json)、[Windows 原生产物复核](validation/firmware-251/251-windows-final-review.json)。
- [真实 Ext2 记录](validation/firmware-251/ext2-transactions.json)、[说明与提示词复核](validation/firmware-251/final-guide-review.json)。
- [Release](https://github.com/solomontsao/a7cr-fully-unlocked/releases/tag/firmware-v2.51) 的 `PUBLICATION.json`、`SHA256SUMS.txt` 与 `VALIDATION.zip` 保存源码绑定、平台结果和原始日志，不依赖短期 Actions artifact 永久可用。

三个子智能体分别实现并交叉检查诊断格式与工具、Sony SD ABI/可执行空间/恢复兼容，以及发布脚本/实际 CI/附件。独立诊断重放包含 35 个具名场景、38 次 ARM64 执行、69 份快照与 53 次 BIN 比对；独立 ABI 测试使用实际 SDK 包装器进行 20 项探测。报告见 [诊断复核](../research/sd-lut/2.51/validation/independent-diagnostics-review.zh-CN.md)和 [AP 空间与 SDK ABI 复核](../research/sd-lut/2.51/validation/AP-SPACE-SD-ABI.zh-CN.md)。

## 首轮 Windows 发现的问题与修复

首轮提交 `853231737078566436fd6781a30b3b06463fe212` 的 [工作流 48129186266](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48129186266) 中，Mac 为 479 passed + 26 subtests；Windows 为 374 passed、105 个 setup errors、26 subtests，发布被阻止。

多个测试模块导入 `compiled` fixture 后，pytest 创建不同的 fixture 定义，重复编译固定路径。首个测试经 ctypes 加载 `sync-core.dll` 后，Windows 链接器无法覆盖已加载 DLL，明确报 `Permission denied`。该错误需要修复，不能归入可忽略的模拟器诊断。

最终提交将 fixture 放到唯一的 `tests/conftest.py`，同一会话只构建并加载一次，移除模块间 fixture 导入，并将 conftest 纳入研究 ZIP。实际收集到 111 个使用者，均指向同一会话 fixture。固件源代码、worker 与 DAT 字节未因该测试修复改变。最终三平台重新验证受测提交，没有借用首轮 Mac 结果代替新提交执行。见 [首轮结果](validation/firmware-251/attempt1-native-review.json)和 [修复复核](validation/firmware-251/fixture-fix-review.json)。

## Mac runner 调度重试

最终提交的首个 Mac 任务 `147704582803` 长时间 queued、尚无执行步骤。仅在确认 Windows 已成功、Mac 尚未执行且没有其他活动任务后，取消未开始的分配，再重试 Mac 及其依赖。

实际成功的 Mac 任务为 [147714076798](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48130362021/job/147714076798)。Windows 实际执行为 [147704583363](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48130362021/job/147704583363)；第二次尝试列表中的 `147714081652` 是继承结果，时间与原附件相同，不算再次执行。Linux 发布任务为 [147719109858](https://github.com/solomontsao/a7cr-fully-unlocked/actions/runs/48130362021/job/147719109858)。

原生 artifact ZIP SHA-256：Mac `50e0e40798624cf163025028f8090ae598fd448c3db34a2bd868ffd6bb35a1b1`；Windows `34f0b6172160804d40ebee838fd92d478cec9b72c3a163d913d9edf80b8be0ca`。

## Windows 模拟器的原始 stderr

本轮 Windows stderr 为 903,499 字节，SHA-256 `5b710e40971e636c93b7db87418d9a954b9d64dbe28a57a514487eaf37bd8adc`。其中保留 217 条 `Windows fatal exception: access violation`，对应首帧均为 Unicorn 的 `unicorn/unicorn_py3/unicorn.py:831:mem_map`。测试进程退出码为 0，全部测试完成，JUnit 零失败、错误和跳过；没有 DLL 覆盖失败。

这些是电脑端 ARM64 模拟依赖的诊断，不能当作相机或 rc4 GUI 日志；也不能用测试通过声称 stderr 为空，或仅凭此证明 Unicorn 内部异常处理机制。原始 stderr 未过滤，完整保存在 `VALIDATION.zip`。既有背景见 [2.50 验收](FIRMWARE-2.50-VALIDATION.zh-CN.md#windows-离线测试的诊断日志)。

## 文档修订与交付边界

最后一次说明复核修正了 Mac 裸 `python` 命令的环境前提，并将提示词中的 SD I/O 哨兵、恢复字段改为解析器的确切名称。修订后的 [完整指南](FIRMWARE-2.51-SD.zh-CN.md)与 [AI agent 提示词](AI-AGENT-PROMPT.zh-CN.md)随 main 发布；追加的 `A7CR-2.51-documentation-r1.zip` 以 `DOCUMENTATION.json` 绑定文档提交与内部摘要。原始八项附件保留为受测源码的发布快照，文档修订包不含 DAT、BIN 或可执行程序，也不构成新一轮固件验收。

2.51 在事务结束并尝试恢复挂载后才导出 256 字节快照，阶段记录先保存在 RAM。日志没有启动 UUID 或时间戳，不是实时进度或掉电持久 journal；旧文件 CRC 正确也不能证明属于本次启动。SD 返回错误不覆盖原事务结果，实际 SDK 阻塞时延与物理落盘尚未验证。

本轮没有访问相机或已有磁盘，没有执行相机安装、真实 SD SDK 时序、第二次冷启动、菜单缓存/四视图、实拍、物理掉电或完整 Sony 2.01 恢复验收。App 保持 1.1.0-rc4；新配套工具为 Mac/Windows 通用日志解析与研究工具，未重打包旧 DMG/EXE。后续按 [完整指南](FIRMWARE-2.51-SD.zh-CN.md)连接相机后逐项记录。
