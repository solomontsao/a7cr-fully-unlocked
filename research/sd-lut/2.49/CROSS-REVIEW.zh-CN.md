# 2.49 多智能体实现与交叉复核

汇总日期：2026-12-09。以下是本轮实际完成的离线检查，发布时同一干净提交的 Mac / Windows / Linux 结果另存于 Release 的 `PUBLICATION.json` 和 `VALIDATION.zip`。

固定对象：DAT `1b691a51a09775358ae423b25f3626a92a5ecdf472c83c311315225aca5e0320`，ARM64 worker `3c628a9ac26f1773b46e31beb813db929a87fe8b58a72ae753a93d741830a3c0`，v7 BIN `56d9be3ca72224c391c71e294cd4431ad64587cccfbcd2ba5e747d182e65b9c3`。

| 参与者 | 实现与独立复核范围 | 实际结果 |
|---|---|---|
| 主代理 | worker 的挂载、容量、日志恢复；线程入口与 AP 补丁；固件构建和精确重建 | 完整 DAT 验签与加密块验证通过；公开 2.30 输入重建出逐字节相同的 2.49 |
| disk2_bin_audit | Python/C 双格式解析、CLI；反查 worker、发布归档依赖和使用说明 | BIN/core 241 项通过；v7 经 PNG 导出、打包、渲染、检查后 SHA 不变；无覆盖与路径逃逸检查通过 |
| disk2_design_review | 独立 OS/VFS 模型、资源 oracle 和故障注入；旧 2.48 与新代码行为对照 | runtime 89 项通过；实际资源 13 组通过；旧版/新版 8 组对照通过，含旧 worker 实际生成的 prepared/committed 日志由新 worker 恢复 |
| disk2_firmware_audit | 从最终签名 DAT 重新验签解密；独立分区/文件审计；发布门禁与完整指南 | 142 tar 成员仅 n15 与 sum 改变；1,031 个普通文件仅 AP 和两图像改变；n8 不变；408 名称/24 图/6 表对应；五分区 CRC 通过；目标 AP 与源代码重建的整份 AP 相同 |

本机 macOS arm64 的完整 SD 与固件回归为 **363 tests + 26 subtests**，JUnit 为 **389 条记录**，无失败、错误或跳过。这是提交前结果，`source_dirty=true` 如实保留在本地原始记录，不替代发布流水线的同提交验收。线程入口另有 10 项测试，包含两个旧 hook、ASLR、pthread 失败路径、寄存器与 once 行为；已包含在上述全集中，不重复相加。

交叉审查发现并修正了三个测试或实现盲点：

1. `/proc/mounts` 为符号链接，配合 `O_NOFOLLOW` 会失败；改读固定 `/proc/self/mounts`，按流读取，不能依赖 proc 的零字节 stat 大小。
2. 不能把任意短 `.prepare` 当作可删除残留；补充普通文件、所有者、0600 权限、已写前缀、状态和完整记录 CRC 检查，未知内容保留报错。
3. 原生测试收集须包含新增 C core 和 factory；改为收集全部 `test_sd_*.py`，发布端另强制要求核心套件、实际架构、零跳过、相同源码与 worker 摘要。

实际固件资源测试关闭 CRC 加速。完整换表/图/名称时，模型的暂存峰值为 57,004 个 1 KiB 块，初始空闲为 59,690 块；清理和切回后空闲回到初始值。模型不包含目录增长，worker 另预算目录空间与 1 MiB 余量。这个数字不是机身实时空间测量。

入口与线程工厂由另一代理追加终审，独立重放 AP 补丁、执行 10 项 factory 测试并扫描原始 ELF 引用，未发现发布阻塞；见 [入口终审报告](AP-FACTORY-REVIEW.zh-CN.md)。

详细证据见 [内容审计](content-audit.json)、[真实资源执行](runtime-validation.json)、[旧新版本对照](published-248-vs-candidate-249.json)、[构建绑定](build-report.json) 和 [完整 DAT 验证](firmware-validation.json)。

**真机验收待完成。** 本轮没有连接相机或写入 USB/SD。实际进程权限、挂载行为、hook 时机、UI/CP 缓存、实拍、真实闪存掉电以及完整原厂恢复须在相机连接后分别记录。模拟 syscall 中断恢复不能证明物理扇区撕裂安全。
